# Plan — LQ staged per-writer buffer chain (remove R14b multi-writer on `next_lq`)

Status: DRAFT for review. No code changed yet.
Scope: `src/cpu/pyo3/pymtl3/o3/lq_core_cl.py` (+ its LQCore block tests), then mirror to `sq_store_cl.py`.

---

## Baseline (measured at HEAD, clean tree)

- LQCore block tests: **111 passed / 5 failed**.
- R14b checker on `lq_core_cl.py`: **1 error + 15 waivers** (the `next_lq` multi-writer dedup-by-function flag on `up_copy_lq_state_to_next`).

The 5 failures pre-exist at HEAD (no uncommitted change to `lq_core_cl.py`) and all lie on the paths this refactor touches, so we fix them **first** to get a clean 116/0 gate before refactoring.

---

## Phase 1 — Fix the 5 stale tests (code unchanged)

All 5 are **stale tests vs. intentionally-changed behavior**, empirically confirmed. Code is correct; tests encode obsolete flows.

### Root causes (verified by running the DUT)

**(a) 4 violation tests** — ADR-0034 semantics (commit `fd0a54db4e`) changed violation flagging. B (`up_once_violation_process`) now flags a violation ONLY when the overlapping load is:
1. `valid` + `eff_addr_valid`, AND
2. **younger than the store** (`load_seqnum > store_seqnum`, line 1351), AND
3. PA-overlaps, AND
4. **`completed`** (line 1357).
A `waiting_resp` (not-yet-completed) load is NOT flagged; instead its `fsm` is reset to `translated` (memory-ordering fix, no squash). The 4 tests set up `seqnum=1` load + `store_seqnum=2` (load OLDER than store) and never complete the load, so under current semantics no violation fires.

Affected tests + fix:
- `test_violation_detected_on_overlap` (line 45): load `seqnum=1`, store default. Fix: make load younger + completed (insert `seqnum=5`; `set_phys_addr`; `dcache_resp`; tick to `complete`), call `violation_check(store_seqnum=2)`, assert `pending_violation_detected` + `pending_violation_seqnum == 5`.
- `test_violation_sticky_until_ack` (line 90): same shape; make load younger+completed.
- `test_violation_dropped_if_already_valid` (line 115): same; second `violation_check(store_seqnum=5)` must have a completed younger load already; oldest-store-wins still holds.
- `test_violation_state_per_thread` (line 175): same; complete tid=0's load first.

Verified flow that DOES fire (measured):
```
insert(seq=5) → tick → set_phys_addr(0x1000) → tick(→waiting_resp) → dcache_resp(0xDEAD) → tick(→complete)
→ violation_check(store_pa=0x1000, store_seqnum=2) → tick: pending_violation_detected=True, seqnum=5
→ tick: state_violation_valid[tid]=True
```

**(b) `test_dcache_resp_completes_load`** (line 73) — two stale assumptions:
1. It never calls `set_phys_addr`, so the load stays `fsm=="idle"`; the non-split dcache_resp path (line 1073) completes ONLY `fsm=="waiting_resp"` loads → response is drained then dropped as stale, load never completes (verified: stays `idle` for 5+ ticks).
2. It predates the FIFO response buffer stage.

Fix (verified flow):
```
insert → tick → set_phys_addr(0x1000) → tick(→waiting_resp) → dcache_resp(idx=0,0xDEAD) → tick
→ state_lq[0]: completed=True, data=0xDEAD, fsm="complete"
```

### Phase 1 gate
Re-run LQCore tests → expect **116 passed / 0 failed**. Only the 5 test bodies change; `lq_core_cl.py` untouched.

---

## Phase 2 — Staged per-writer buffer chain (removes R14b, HW-implementable)

### Design (locked with user)

Single-writer-per-buffer pipeline; each stage reads the previous stage's buffer and writes only its own:

```
state_lq
  → [B]   up_once_violation_process   → next_lq_B
  → [A]   up_process                  → next_lq_A
  → [D]   up_once_unstall_partial_fwd → next_lq_D
  → [dep] up_once_dependents_unstall  → next_lq_dep
  → [tlbi]up_once_tlbi_stale_mark     → next_lq_tlbi
  → [G]   up_once_load_translated     → next_lq_G
  → @update_ff commits next_lq_G → state_lq
```

Rules:
- **First stage (B)** seeds base via `copy.deepcopy(s.state_lq)` (full isolation incl. nested `split` dict). *(per user)*
- **Each later stage** seeds `next_lq_X = [dict(e) for e in prev_buffer]` (per-entry shallow dict copy; sufficient because every mutated field is scalar and `split` is never mutated in place in the chain — only whole-key reassigned/read). *(per user)*
- Each stage writes ONLY its own `next_lq_X` → each buffer has exactly one `@update_once` writer → **R14b clean, no waiver**.
- **Interface calls stay inline** in each writer, reading/writing that writer's OWN buffer `next_lq_X` (so they see this writer's in-progress modifications). No compute/apply split. *(per user)*
- Same-cycle visibility preserved by chain order (constraints below).

### Ordering constraints (replace the old inter-writer `U<U`)
```
U(B) < U(A) < U(D) < U(dep) < U(tlbi) < U(G)
```
Keep all existing `M(callee) < U(writer)` input constraints (insert, set_phys_addr, violation_check, store_complete_notify, dependents_update, tlbi_inv, snoop_inv, force_complete, commit_loads). Keep the tlbi_scan `U(scan) < U(mark)` and the force_ack/shift constraints (those blocks stay outside the chain).

### Blocks that STAY OUTSIDE the chain (not `next_lq` writers — unchanged)
- `up_once_tlbi_stale_scan` (read-only + `translate_req`)
- `up_once_l1_shift`, `up_once_l2_shift`, `up_once_force_ack_clear` (shift-register only)
- `up_copy_lq_state_to_next` (staging) → **removed**; its role (seed base) folds into B's deepcopy.

### Layer-1 callees reading `next_lq`
`has_stale` (~line 803) and `force_ack_squashed_speculation` (line 751) currently read `s.next_lq`. After refactor `s.next_lq` no longer exists as a single running buffer. Decision: **point them at `state_lq`** (committed snapshot, deterministic). This is a small behavior change from reading a mid-build buffer; today's read is already nondeterministic w.r.t. call timing, so `state_lq` is cleaner. *(user OK'd option (a))*

### Internal readers of "other entries" within A
A reads other entries (`older = next_lq[loli_idx]` line 1143; `sn_entry = next_lq[sn_idx]` line 1209) for load-on-load / snoop scans. These become reads of A's own buffer `next_lq_A` (same-cycle correct — A already saw B's edits via its base copy from `next_lq_B`).

### `@update_ff` commit
Change `s.state_lq = s.next_lq` (line ~2133) → `s.state_lq = s.next_lq_G`.

### Risks / mitigations
- Large transcription of A (~450 lines) and G. Mitigation: mechanical var-rename `s.next_lq` → `s.next_lq_<stage>` per block; keep all interface calls in place; run tests after each stage wired.
- Buffer aliasing: enforced deepcopy (B) + per-entry dict copy (others).
- Constraint cycle risk: the new linear chain is a strict superset-simplification of existing order; verify no cycle via checker.

### Phase 2 gate
- LQCore tests remain **116/0**.
- R14b on `lq_core_cl.py`: **0 errors, 0 `next_lq` waivers** (other unrelated waivers may remain).

---

## Phase 3 — Mirror to `sq_store_cl.py`
Apply the identical staged-buffer chain pattern to the SQ writers of `next_sq`. Same gates: SQ block tests stay green + R14b `next_sq` clean.

---

## Verification commands
```
# tests
cd src/cpu/pyo3/pymtl3/o3-block-tests/LQCore && python -m pytest -q
# checker
cd src/cpu/pyo3/pymtl3 && python -m cl_checker o3/lq_core_cl.py --rule R14b
```
