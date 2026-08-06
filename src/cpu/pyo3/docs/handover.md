# PyO3 CL Model — Handover Document

> **Last updated:** 2026-08-05 (Problem 1+2+3 COMMITTED; Problem 4 OPEN)
> **Branch:** `pycpu` (tracks `mygithub/pycpu`)
> **Prev HEAD:** `ac45881925` (cpu-o3: update pyo3 session handover docs)
> **State:** Problem 1+2+3 (rv64ui-p-sh store family) COMMITTED in this
> change — `sh`/`sb`/`sw`/`sd` PASS under `det=1`. Problem 4 (det=0
> `lb`/`lbu`/`lhu`/`ld` latent missing-scheduling-constraint) is the OPEN
> follow-up. The authoritative live state is [`docs/status.md`](status.md).
> Working copies `sa-iq-*` / `sa-lq-ring-pymtl3` are untracked dev copies
> (NOT committed); delete once Problem 4 work is done.

---

> **POST-COMMIT NOTE (2026-08-05):** Problem 1+2+3 are now COMMITTED. The
> §1/§2 narrative below is the pre-commit analysis history (kept for
> context); treat `docs/status.md` as the source of truth. The active task
> is **Problem 4** (det=0 load latent nondeterminism) — see status.md
> "Open Issues / TODOs".

---

## 1. Committed State (Problem 1 + Problem 2 + Problem 3)

```
git diff --cached --stat (11 files):
  docs/status.md                                          | updated
  docs/superpowers/o3_execute/adr/0035-lfst-reverse-...md | NEW (ADR 0035)
  docs/superpowers/plans/2026-08-05-plan-set-iq-deadlock-sh.md | NEW
  pymtl3/o3-block-tests/LSQParent/test_lsq_parent_cl.py   | test-infra mechanics
  pymtl3/o3-block-tests/SQStore/conftest.py               | test-infra mechanics
  pymtl3/o3-block-tests/StoreSet/test_store_set_cl.py     | test-infra mechanics
  pymtl3/o3/lq_core_cl.py                                 | -44 (diagnostics only)
  pymtl3/o3/lsq_parent_cl.py                              | +199 (StoreSet wiring)
  pymtl3/o3/sq_store_cl.py                                | ±198 (clear_lfst, set_dependent)
  pymtl3/o3/store_set_cl.py                               | +210 (LFST redesign)
  pymtl3/pyisa/riscv/riscv_isa.py                         | -3 Smrnimi CSRs
```

These staged changes form **two coherent units** (both VERIFIED on canonical):

### 1.1 Problem 1 — mnstatus trap (riscv_isa.py)

`csrwi mnstatus,8` @0x800000e0 was NOT trapping in CL (commit `3c14edda96`
added Smrnimi CSRs 0x744/0x745/0x746 to `_CSR_INFO` based on a factually-wrong
comment). Spike `--isa=rv64gc` traps it as illegal_instruction. **Fix:**
removed the 3 Smrnimi CSRs (kept machine counters mcycle/minstret — Spike
implements those). Verified: `csrwi mnstatus` now traps → redirects to mtvec
0x800000e4 (matches Spike); first divergence eliminated. No regression
(add/jal/bne/lw PASS; FUPool 51 / Commit 65 / CSRFile 11 / IQ 132 PASS).

### 1.2 Problem 2 — StoreSet LFST redesign (ADR 0035, reverses ADR 0024 D5)

The `rv64ui-p-sh` correct-path LSQ deadlock root-caused to a stale StoreSet
prediction: ADR 0024 D5 populated the LFST at `fsm='executed'` and NEVER
cleared it, so a load's `check_inst` got a producer seqnum for a store that
had already fired its one-shot `dependents_broadcast` → `pending_producers=1`
forever → load parked → ROB head stalled → branch-IQ cluster filled → dispatch
blocked → TIMEOUT.

**Fix (5 parts, ADR 0035):**
1. LFST keyed by `sq_idx` (not `seqnum`) — O(1) direct index, no CAM.
2. LFST populate at store **dispatch** (`populate_lfst(ssid, sq_idx)` in
   `lsq_parent_cl.py` `insert_store` handler).
3. LFST clear at store **address translation** (`clear_lfst(ssid, sq_idx)`
   fired at `fsm='translated'` in `sq_store_cl.py`). CL refinement over gem5
   (gem5 clears at IQ-issue; CL clears at translation because CL forwards on PA).
4. In-flight check at `set_dependent(producer_sq_idx, producer_seqnum, lq_idx)`
   — sets `pending_producers=1` ONLY if the producer SQ entry is valid,
   same-seqnum, and NOT yet translated; else skips (forward_query + waiting_sq_idx
   own post-translation RAW).
5. Squash recompute carries `sq_idx` in `state_storeList_*`.

**Verified on canonical by sub-agent:** sh TIMEOUT(5000) → **FAIL@2277
(exit=45, test 22)** — deadlock broken; add/lw PASS (no regression); block
tests 100% (StoreSet 19, SQStore 116, LQCore 116, LSQParent 265, IEW 112).
The remaining sh FAIL + sb/sw TIMEOUT are NOT StoreSet regressions — they are
Problem 3.

---

## 2. THE NEXT TASK: Problem 3 — LQ ring head-stuck-at-hole (rv64ui-p-sh FAIL@2277 + sb/sw TIMEOUT)

**Symptom (verified on canonical, post-Problem-1+2):**
- `rv64ui-p-sh`: FAIL@2277 (exit=45 → test 22, `TEST_ST_SRC21_BYPASS`).
- `rv64ui-p-sb`, `rv64ui-p-sw`: TIMEOUT@5000.
- `rv64ui-p-add`/`lw`: PASS (regression sanity).

**Hypothesis (analyzer dispatched 2026-08-05 on `sa-lq-ring-pymtl3`; gold-trace-first):**
LQ ring mis-management in `lq_core_cl.py`. Three suspect sites flagged by a
prior analyzer (re-verify; do NOT assume):
1. Squash sets `valid=False` but does NOT advance `state_lq_head` → head parks
   on a hole.
2. `commit_loads` (~line 669) breaks on the invalid head entry instead of
   skipping past holes → head never advances → ROB-head load never commits.
3. `violation_check` (§3.3; ~line 581/1329) scans `[state_lq_head, state_lq_tail)`
   and misses live entries behind the stuck head → no violation detected → no
   SSIT training → StoreSet mechanism stays inactive → test 22 store-forwarding
   fails.

**Why StoreSet is inactive until this is fixed:** with fast DTLB, stores
translate before same-store-set loads dispatch, so the LFST is already cleared
when loads query it — the StoreSet mechanism correctly makes no prediction.
The mechanism becomes ACTIVE only once the violation detector catches
store-after-load ordering violations (which trains the SSIT). A stuck LQ head
shrinks `violation_check`'s scan window to nothing → no violations → no
training → StoreSet stays inactive. This is why ADR 0035's "Consequences"
section explicitly defers full PASS to this fix.

### Workflow (per pyo3-debug skill — DO NOT shortcut)

1. **Analyzer** (Phase 1, on `sa-lq-ring-pymtl3`) — root cause + proposed
   MECHANISM (functional spec, NOT code). Diagnostic-only, env-gated behind
   `BGE_DEBUG`, print-only, side-effect-free, in the COPY ONLY. **Currently
   running** (background).
2. **Grill gate** — main agent synthesizes the analyzer's mechanism into the
   plan-set doc; user approves the mechanism before any code change. A spec
   gap (LQCore spec silent on head-advance-on-squash) is a grill trigger.
3. **Implementer** (Phase 2, on the SAME `sa-lq-ring-pymtl3` copy) — realizes
   the authorized mechanism ONCE; stop rule on plan gap; hard budget 10 cycles.
4. **Verify** — sub-agent re-runs sh/sb/sw + block tests on canonical.
5. **Merge** — main agent cherry-picks fix-only code (strips diagnostics),
   stages, updates status.md.

### What NOT to do

- **Do NOT edit canonical directly.** All analyzer/implementer work happens in
  `sa-lq-ring-pymtl3/`. The main agent merges.
- **Do NOT mutate `@update_ff`/`@update_once` state for diagnostics** (a prior
  analyzer perturbed the schedule that way and could not reproduce). Print-only,
  env-gated, side-effect-free.
- **Do NOT commit the 11 staged files without explicit user approval** (handover
  §7 rule). Stage = OK (skill's "last known good" checkpoint); commit = ask.
- **Do NOT iterate the StoreSet mechanism** (Problem 2 is DONE + verified; the
  remaining failures are Problem 3, a separate root cause).
- **Do NOT reuse stale copies** (`sa-iq-defectA-pymtl3`, `sa-iq-drain-pymtl3`,
  `sa-iq-lsq-stall-pymtl3`) — they predate the merge and may hold abandoned
  edits. Delete them once Problem 3 is merged.

---

## 3. How to Reproduce / Re-run

```bash
cd /home/cp/gem5/src/cpu/pyo3

# Single rv64ui-p test on CANONICAL (deterministic). Do NOT set PYO3_PYMTL3_COPY.
PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 _run_one_test_worker.py --max-cycles 5000 rv64ui-p-sh
# Expected (current): FAIL exit=45 cycles=2277 (test 22)

# On the Problem 3 copy (analyzer/implementer):
export PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-lq-ring-pymtl3
PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 _run_one_test_worker.py --max-cycles 5000 rv64ui-p-sh

# Block tests (each directory SEPARATELY — conftest conflicts otherwise)
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/LQCore/ -x -q
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/LSQParent/ -x -q
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/StoreSet/ -x -q
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/SQStore/ -x -q

# Spike gold trace (sh only; sb/sw have no trace)
python3 tools/run_o3_trace.py --max-cycles 5000 rv64ui-p-sh   # see WORKFLOW.md §E for flags
python3 tools/diag/diff_spike.py <cl-trace> spike-traces/rv64ui-p-sh.trace

# Full regression
PYMTL3_SEED=0 bash run_all_rv64ui_p.sh 300 5000   # SUMMARY line broken; read per-test RESULT lines
```

Gotchas:
- Run tests in SEPARATE Python processes (state leakage otherwise).
- `BGE_DEBUG=1` enables extra debug prints in the copy (env-gated, harmless).
- Skill files live at `/home/cp/gem5/.trae/skills/pyo3-debug/` (IMPORTANT.md,
  WORKFLOW.md, TRAPS.md, STATUS_TRACKING.md) — NOT under `src/cpu/pyo3/.trae/`.

---

## 4. Background: where the store tests stand overall

| Test | Status (canonical, post-Problem-1+2) | Note |
|------|--------------------------------------|------|
| rv64ui-p-sh | FAIL @2277 (exit=45, test 22) | Problem 3 — current focus (was TIMEOUT 5000) |
| rv64ui-p-sb | TIMEOUT 5000 | Problem 3 (same family) |
| rv64ui-p-sw | TIMEOUT 5000 | Problem 3 (same family) |
| rv64ui-p-sd | FAIL @513 (exit=5) | DEFECT B — store sn=1912 wrong base; ticket `docs/reviews/sw-trap-semantics-residual.md` §8 |
| rv64ui-p-fence_i | TIMEOUT 5000 | pre-existing FENCE.i-flush race |
| All others (42) | PASS | add/jal/bne/lw re-verified after Problem 1+2 |

---

## 5. Key Files

| File | Role |
|------|------|
| `pymtl3/o3/lq_core_cl.py` | **Problem 3 target** — LQ ring, `state_lq_head`/`tail`, `commit_loads` (~669), `violation_check` (~581/1329), `squash_entry` (~765), `force_ack_squashed_speculation` (~786) |
| `pymtl3/o3/store_set_cl.py` | StoreSet — ADR 0035 LFST redesign (DONE) |
| `pymtl3/o3/sq_store_cl.py` | SQStore — `clear_lfst` at translation, `set_dependent` in-flight check (DONE) |
| `pymtl3/o3/lsq_parent_cl.py` | LSQParent — `populate_lfst` at dispatch (DONE) |
| `pymtl3/pyisa/riscv/riscv_isa.py` | pyisa — Smrnimi CSRs removed (Problem 1, DONE) |
| `docs/block_spec_cl/LQCoreCL_SubBlock_Spec.md` | LQCore spec — §2 state, §3.3 violation_check, §3.4 violation_ack, §3.7 snoop, §3.12 squashed-load |
| `docs/superpowers/o3_execute/adr/0035-lfst-reverse-0024-d5.md` | ADR 0035 (Problem 2, DONE) — Consequences § defers full PASS to Problem 3 |
| `docs/superpowers/plans/2026-08-05-plan-set-iq-deadlock-sh.md` | Plan-set doc — Problem 1+2 sections; Problem 3 section to be added after grill |
| `docs/status.md` | Live status board (Current Focus = Problem 3) |

---

## 6. Immediate Next Steps for the Continuing Agent

1. **Wait for the Problem 3 analyzer** (running on `sa-lq-ring-pymtl3`) to
   return its mechanism + evidence. Do NOT pre-empt it.
2. **Synthesize the analyzer's mechanism into the plan-set doc** (add a
   Problem 3 section to `docs/superpowers/plans/2026-08-05-plan-set-iq-deadlock-sh.md`).
3. **Grill the user** on the mechanism (one decision at a time, recommended
   answer each) via the `grill-with-docs` skill. Flag any spec gap
   (LQCore spec silent on head-advance-on-squash) as a grill trigger.
4. **Dispatch the implementer** on `sa-lq-ring-pymtl3` (same copy) with the
   authorized mechanism.
5. **Verify** on canonical via sub-agent: sh/sb/sw → PASS; block tests → no
   regression; full rv64ui-p regression → 45 PASS / sd FAIL / fence_i TIMEOUT.
6. **Merge + stage** the Problem 3 fix; update status.md.
7. **Commit decision:** ask the user whether to commit Problem 1+2+3 together
   (11 staged files + Problem 3 files) as one unit, or commit Problem 1+2 now
   and Problem 3 separately later. The handover §7 rule (no commit without
   explicit approval) applies until then.
8. **Cleanup:** delete stale copies (`sa-iq-defectA-pymtl3`,
   `sa-iq-drain-pymtl3`, `sa-iq-lsq-stall-pymtl3`) once Problem 3 is merged.
   Keep `sa-lq-ring-pymtl3` until its merge is verified.
