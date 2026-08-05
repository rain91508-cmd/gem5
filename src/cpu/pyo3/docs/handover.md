# PyO3 CL Model — Handover Document

> **Last updated:** 2026-08-05 (evening session)
> **Branch:** `pycpu` (tracks `mygithub/pycpu`)
> **HEAD:** latest commit `3c14edda96` (CSR validation refactor session)
> **IMPORTANT:** The current working tree has **6 files STAGED (git add), NOT yet committed** — see §1. Any new agent MUST continue from the staged state, not from HEAD.

---

## 1. Current Staged State (git add, NOT committed)

```
git diff --cached --stat:
  o3-block-tests/FUPool/test_fu_pool_cl_adr0033.py |  32 +--
  pymtl3/o3/free_list_cl.py                        |  44 +++
  pymtl3/o3/fu_pool_cl.py                          |  45 +--
  pymtl3/o3/mem_iq_cl.py                           |  15 ++
  pymtl3/o3/rename_cl.py                           | 139 +++--------
  pymtl3/o3/rename_map_cl.py                       | 103 ++++++
  6 files changed, 283 insertions(+), 95 deletions(-)
```

These staged changes form one coherent unit: **checkpoint-save timing fix (Fix C) + phys-reg double-alloc guard + store-wakeup fix (Fix B) + diagnostic assertions.** Verified on canonical (see §3).

### 1.1 Fix C — checkpoint_save moved after ROB insert + dispatch (`rename_cl.py`)

**Bug (root-caused 2026-08-05):** `checkpoint_save` was issued right after `rename_bundle` succeeded but BEFORE the ROB-insert check and the `rename_to_iew` dispatch check. When ROB insert failed (`num_accepted == 0`) or dispatch was not ready, `clear_bypass()` was called but the **pending checkpoint_save was NOT cancelled**, creating an orphaned checkpoint. Later, the trigger instruction (e.g. a JAL after a memory-violation squash) was re-renamed and its checkpoint saved AGAIN → CAM's strict-`>` lookup then picked the STALE (older) checkpoint on restore → wrong spec_map recovery → wrong branch → store-test failures.

**Fix:** The checkpoint_save block now sits AFTER both ROB insert and dispatch succeed. Guard changed from `ckpt_trigger_offset < num_renamed` to `ckpt_trigger_offset < num_accepted` (ensures the trigger was actually accepted into the ROB). Both failure paths (`num_accepted == 0` and dispatch-not-ready) still call `clear_bypass()`.

### 1.2 Phys-reg invariant + duplicate-checkpoint assertions (`rename_map_cl.py`, `free_list_cl.py`)

- **Duplicate checkpoint assertion (NEW, always on):** On `ckpt_save`, assert no OTHER valid slot has the same `(tid, seqnum)`. Fires as:
  `DUPLICATE CHECKPOINT: slot 32 already has (tid=0, seq=491) when saving to slot ...`
  Before Fix C, `rv64ui-p-sh` hit this. After Fix C it does NOT fire anymore (duplicate resolved).
- **Phys-reg leak invariant (now DEFAULT ON, FIP-gated):** In RenameMap, verify per phys-reg class: `in_flight = total - free_count - mapped_count >= 0`. Gated by `if not _has_pending_frees:` (skips when the FreeList has pending frees, which would make the check look "negative"). Was previously `BGE_DEBUG`-gated; user approved making it always-on.
- **`clear_alloc` CalleeIfcCL (`free_list_cl.py`):** New method that discards pending allocations (does NOT advance head / decrement count) so a dispatch-failure after a successful `rename_bundle` does not leak phys regs. Called via `RenameMap.clear_bypass`.

### 1.3 Fix B — FUPool no longer fires `fu_real_complete` for store STA/STD (`fu_pool_cl.py`, `mem_iq_cl.py`, `test_fu_pool_cl_adr0033.py`)

Store address/completion events for STA/STD were firing `fu_real_complete` (4 sites), which could mislead the trap-handler hang path. Now suppressed. Fixes trap-handler hang (Issue #3, old numbering).

---

## 2. Verification Status of the Staged Changes

Run on **canonical** (`/home/cp/gem5/src/cpu/pyo3/pymtl3`), before staging:

- Rename block tests: **84/84 PASS**
- FUPool block tests: **51/51 PASS**
- ROB block tests: **59/59 PASS**
- rv64ui-p: **add / jal / bne / lw PASS** (no regression)
- rv64ui-p-sh: **no longer crashes with the duplicate-checkpoint assertion** (duplicate resolved), but **TIMEOUTs at 5000 cycles** due to a SEPARATE pre-existing deadlock — see §4.

---

## 3. How to Re-run / Reproduce

```bash
cd /home/cp/gem5/src/cpu/pyo3

# Block tests (each directory SEPARATELY — conftest conflicts otherwise)
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/Rename/ -x -q
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/FUPool/ -x -q
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/ROB/ -x -q

# Single rv64ui-p test (deterministic)
PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 _run_one_test_worker.py --max-cycles 5000 rv64ui-p-sh

# Full regression
PYMTL3_SEED=0 bash run_all_rv64ui_p.sh 300 5000
```

Gotchas:
- Run tests in SEPARATE Python processes (state leakage otherwise).
- `run_all_rv64ui_p.sh` SUMMARY line is broken ("PASS: 0") — read the per-test `RESULT` lines.
- `BGE_DEBUG=1` enables extra debug prints in fenced files (env-gated, harmless).

---

## 4. THE NEXT TASK: IQ deadlock after squash (rv64ui-p-sh TIMEOUT)

**Symptom (verified post-Fix-C on canonical):** After a memory-violation squash recovery, **IQ cluster 0 fills up (free=0) and never drains**. A full cluster blocks the dispatch FIFO → `rename_to_iew.rdy()` is permanently False → rename is stuck in `Unblocking` state → deadlock → TIMEOUT at 5000 cycles.

**Store-path specific:** only store tests (sh/sb/sw) hit this; sd FAILs earlier (separate DEFECT B); all non-store tests pass.

### Known hypotheses (VERIFY — do not assume)

1. **DEFECT A (rv64ui-p-sh):** `mem_iq_cl.py` `paired_idx` STA→STD wakeup — check linkage (~lines 1182/1185), reset-to-`(-1)` on squash/realloc (~line 351), propagation firing (~1243/1342/1428). NOT in fenced `sq_store_cl.py` / `lsq_parent_cl.py`.
2. **Cluster never drains:** determine WHICH issue slots are stuck, WHAT they wait on (operands? wakeup? missing squash-clear?), and why squash did not free them. The IQ slot-recycling machinery (`producer_mask`/`producer_seqnums`, D1 in status.md) was verified for int_iq BEFORE Fix C — **re-verify after Fix C**.
3. The old "store failures are NOT from IQ wakeup" finding predates Fix C — treat as stale.

### What NOT to do

- **Do NOT repeat the `sh-finish` agent's CAM `>=`/duplicate-invalidation fix** — it was WRONG and caused a TIMEOUT regression.
- **Do NOT edit fenced files** (`sq_store_cl.py`, `lsq_parent_cl.py`, `free_list_cl.py`, `rename_cl.py`, `read_operand_base_cl.py` unless the fix is explicitly approved for them). DEFECT B instrumentation must be applied by an UN-FENCED owner.
- **Do NOT commit untracked `sa-*-pymtl3/` directories** (sub-agent checkpoint copies).

### Working copies

- `sa-iq-deadlock-pymtl3/` (at `src/cpu/pyo3/`) — full copy incl. Fix C; created 2026-08-05 for IQ-deadlock analysis. No analysis was written into it; two analyzer sub-agents produced nothing.
- Older copies (`sa-sh-fail7-pymtl3`, etc.) are STALE — the `sh-fail7` agent was killed mid-work with unverified rename edits; do NOT reuse its edits.

### Workflow (per pyo3-debug skill)

1. **Analyzer** (root cause) — read-only analysis + evidence in its own copy; report root cause + proposed mechanism.
2. **Grill gate** — human approves the mechanism before any code change.
3. **Implementer** (mechanism) — implement minimal, schedule-independent fix; verify on copy, then merge to canonical.
4. **Verify** — block tests + rv64ui-p regression; confirm sh TIMEOUT resolved and no regressions.

---

## 5. Background: where the store tests stand overall

| Test | Status (post-Fix-C, canonical) | Note |
|------|-------------------------------|------|
| rv64ui-p-sh | TIMEOUT (was: assertion crash) | IQ deadlock after squash (§4) — current focus |
| rv64ui-p-sb | TIMEOUT | same family as sh |
| rv64ui-p-sw | TIMEOUT | same family |
| rv64ui-p-sd | FAIL exit=5 @ ~513cy | DEFECT B — store sn=1912 wrong base; instrumentation ticket in `docs/reviews/sw-trap-semantics-residual.md` §8 |
| rv64ui-p-fence_i | TIMEOUT | pre-existing FENCE.i-flush race; non-speculative fix SOUND but HELD until checkpoint path stable |
| All others (42) | PASS | add/jal/bne/lw explicitly re-verified after Fix C |

mnstatus (0x744) is currently ALLOWED (not trapped) to match baseline; the trap handler has a pre-existing hang issue — separate task.

---

## 6. Key Files

| File | Role |
|------|------|
| `pymtl3/o3/rename_cl.py` | Rename — Fix C checkpoint timing; `clear_bypass` at failure paths |
| `pymtl3/o3/rename_map_cl.py` | RenameMap — duplicate-ckpt assertion, phys-reg invariant (default-on) |
| `pymtl3/o3/free_list_cl.py` | FreeList — `clear_alloc` CalleeIfcCL |
| `pymtl3/o3/fu_pool_cl.py` | FUPool — Fix B (no fu_real_complete for STA/STD) + CSR legality check |
| `pymtl3/o3/mem_iq_cl.py` | Mem IQ — paired_idx STA→STD wakeup (DEFECT A focus) |
| `pymtl3/o3/iq_cl.py`, `pymtl3/o3/int_iq_cl.py` | IQ clusters — deadlock focus (§4) |
| `docs/status.md` | Live status board (Current Focus = this deadlock) |
| `docs/reviews/defect_a_store_head_deadlock.md` | DEFECT A background |
| `docs/reviews/sw-trap-semantics-residual.md` | DEFECT B ticket (§8) |

---

## 7. Immediate Next Steps for the Continuing Agent

1. `git add` any needed staging updates; keep the 6 staged files as the working base. **Do NOT amend/commit them without explicit approval.**
2. Reproduce the sh TIMEOUT on canonical (or a fresh copy) with the staged changes.
3. Follow the workflow in §4: analyzer → grill gate → implementer → verify → merge.
4. After the IQ deadlock is fixed, re-run the FULL rv64ui-p regression (expect sb/sw to move too); then tackle sd (DEFECT B) and fence_i.
