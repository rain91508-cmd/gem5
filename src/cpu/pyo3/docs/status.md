# PyO3 CL Model — Project Status

Last updated: 2026-07-23 (session: checkpoint save bug fix - orphaned save + younger instruction pollution)

## Current Focus

Checkpoint save bug in rename_cl.py FIXED. The rv64ui-p-add ELF now
reaches the PASS path (all test cases pass, PC reaches 0x800006a0).
Remaining blocker: the riscv-tests pass/fail path uses `ecall` (syscall
93 = exit) instead of a tohost store, so the testbench's magic-store
detector never triggers. See Open Issues.

## Test Status

| Test | Status | Notes |
|------|--------|-------|
| rv64ui-p-add | PASS (logic) / HANGS (ecall) | All test cases pass (gold-trace verified: 287 instr match Spike, no divergence). CL reaches PASS path (0x800006a0). Hangs at `ecall` (0x800006b0) because riscv-tests pass path uses ecall not tohost store. See Open Issues. |
| rv64ui-p-addi | HANGS (ecall) | same ecall hang as add |
| rv64ui-p-jal | HANGS (ecall) | same ecall hang as add |
| rv64ui-p-bne | PASS | (previously fixed by BPU target propagation) |
| test_riscv_tests_smoke_add | HANGS (ecall) | same ecall hang; all test cases pass before ecall |
| test_double_beq_lifo_invalidation | PASS | two-consecutive-mispredict LIFO path verified 2026-07-24; passes across PYTHONHASHSEED 0/1/42/1337/99999 (was wrongly marked FAIL — stale) |

Block-level unit tests (as of 2026-07-18 session memory; not re-verified
this audit). Counts include ADR 0033 tests:

| Block | Tests | Notes |
|-------|-------|-------|
| FUPool | 38 | incl. adr0033 (primary, speculation, squash_force_ack) |
| LQCore | 105 | incl. adr0033 l1/l2 shift-reg |
| LSQParent | 231 | incl. 7 adr0033 files (primary, speculation, l1/l2 push, l1_hit_cancel_l2, l1_miss_nack, squash_force_ack) |
| IQ | 123 | incl. adr0033 for int_iq / iq / mem_iq |
| WriteBack | 81 | incl. adr0033_primary |
| ReadOperandInt | 48 | incl. adr0033_primary |
| Dispatch | 47 | incl. adr0033 |
| Scoreboard | 53 | incl. adr0033 |
| IEW | 95/101 | TestE2EPureMispredictToCommit (BNE/BEQ/JAL) now PASS (FTQ prediction-propagation test-infra bug fixed 2026-07-23). 6 PRE-EXISTING CSR-wiring failures remain (TestCSRWiringWriteBack, TestE2EPureCSRWrite, TestE2EPureCsrWriteFullSignals, TestE2EPureSRETFault, TestE2EPureWbFaultFullSignals) — identical with changes stashed; NOT a regression. |

Note: Tests must be run in SEPARATE Python processes (or via pytest with
the reset_pymtl3_test_state fixture) — running multiple tests in one
process causes state leakage and spurious failures.

## Recent Changes

- **3273a617fc** — o3: fix FTQ/BAC squash timing + trap squash arch_map
  restore + CSR read forwarding (15 files, +434/-155)
  - BAC/FTQ: process bac_resteer directly in CalleeIfcCL; gate FTQ
    pop/insert with _squash_or_reset_tids; move Squashing→Running to
    up_tick.
  - Fetch: use cfg_initial_pc; request BAC resteer for lower-bound PC.
  - Trap squash: add _next_bc_trap_squash flag; restore spec_map from
    arch_map on trap squash.
  - CSR: read old CSR value at Execute time; pending-write forwarding.
  - FUPool: remove fu_early_complete at completion cycle (double-decrement).
  - WriteBack: scan pending_completion_inserts for same-cycle bypass.

- **853b746bd1** — tools: add pyo3-debug skill
- **25ef5744a0** — docs: add ADR update notices to 17 CL block specs
- **6bacaea40d** — o3: propagate BPU predicted target + serialize
  conditional branch issue

ADR 0033 implementation (global IQ ID + per-entry consumer mask +
counter-based wakeup; replaces legacy `wb_wake_destreg`):

- **93d05a5597** — o3: ADR 0033 §12 Q16 LSQ squash force-ack + L1/L2
  speculation infra
- **dcc09e9214** — o3: ADR 0033 §12 speculative wakeup + force-ack on
  squash (adds `fu_real_complete` FUPool→IQ wiring in iew_cl)
- **00bab0816e** — update o3 dependency and wakeup (LSQ→IQ
  `fu_real_complete_from_lsq` wiring; Layer 4d/4e — LSQ owns LDA
  completion, Q13 squashed path + 3 translation-fault sites)

## Open Issues / TODOs

- **`ecall` exit-path hang (rv64ui-p-* ISA suite)** [HIGH, UPDATED
  2026-07-23]: The checkpoint save bug (see Session Log) was the root
  cause of the rv64ui-p-add infinite loop. After the fix, the CL model
  correctly executes ALL test cases and reaches the PASS path
  (0x800006a0). The remaining hang is at `ecall` (0x800006b0, syscall
  93=exit): the riscv-tests pass/fail path uses `ecall` instead of a
  tohost store, so the testbench's magic-store exit detector
  (exit_addr=0x80001000) never triggers. Fix: handle ecall as a
  testbench exit signal, or intercept ecall in the trap handler. NOT a
  regression - newly exposed by the checkpoint fix.
- **HW-friendly data structures (checklist compliance)** [DONE
  2026-07-24]: CL_MODELING_CHECKLIST R24 ("no dynamically growing/shrinking
  lists/dicts") + "Iteration order is intentional". All 3 scratch sites
  refactored, zero test regressions (verified via stash compare):
  - `dispatch_cl.py` `distinct_producers`: set → ordered list + small-CAM
    membership scan; dropped `sorted()`. Dispatch 47/47.
  - `iq_cl.py` `_dispatch_method` `cluster_to_req_indices`: dict → two
    parallel ordered lists + small-CAM scan. IQ 136/136.
  - `ftq_cl.py` `_squash_or_reset_tids`/`_cleared_tids`: set → **integer
    bitmask** (one bit per tid; the most RTL-convertible option — no
    lists/sets/dicts at all). FTQ 130/130. NOTE: first attempt (bool
    array + incomplete rename) broke 10 FTQ tests via NameError in the
    insert path (3 missed refs at lines 715/760/780); root cause was the
    incomplete rename, NOT a pymtl3 analyzer issue. Fixed by updating all
    insert-path membership checks to `(bits >> tid) & 1`.
  - IEW integration: 104 pass + 7 PRE-EXISTING CSR-wiring failures
    (identical with refactors stashed — not a regression).
- **rv64ui-p-* coverage**: only a small subset of rv64ui-p tests have
  been verified. Blocked on the run_elf hang above.

NOTE: the previous Open Issue claiming "PYTHONHASHSEED nondeterminism,
root cause set/dict iteration order in dispatch routing" was FALSE —
the set iteration was already fixed in 12933a5c64 (`sorted(distinct_
producers)`), and the remaining sets/dicts are membership-only or
insertion-ordered. Removed 2026-07-24.

## Session Log

- 2026-07-23: Fixed checkpoint save bug in rename_cl.py causing
  rv64ui-p-add infinite loop. Root cause: two bugs in the checkpoint
  save trigger path (Spec §4.8 C5, ADR 0005):
  1. **Orphaned save**: `checkpoint_save` was called BEFORE
     `rename_bundle`'s `all_valid` check. When `rename_bundle` failed
     (FreeList empty), the save was buffered but the trigger instruction
     was NOT renamed. The orphaned save was applied in a later cycle, by
     which time younger instructions (e.g. `li tp,0` from test_21,
     speculatively fetched past the bne) had been renamed, polluting the
     saved spec_map snapshot. On bne mispredict squash, the stale
     checkpoint restored tp to value 0 (pre-addi) instead of 1
     (post-addi), causing the test_20 loop to run 3 times instead of 2.
  2. **Younger instruction pollution**: the collection loop continued
     past the checkpoint trigger, collecting younger instructions in the
     same bundle. The @update_ff applied their bypasses before the save,
     violating C5 ("stall -> save -> resume -> rename trigger").
  Fix: (1) moved `checkpoint_save` call to AFTER the `all_valid` check
  (only save if rename succeeds); (2) added `break` after the trigger in
  the collection loop (don't collect younger instructions).
  Verified: Spike gold-trace diff shows 287 instructions match exactly
  (was 270 with divergence at #210); CL reaches PASS path (0x800006a0);
  unit tests all pass (Rename 84, Dispatch 47, IQ 136, FTQ 130, FUPool
  51, IEW Mispredict 6). Remaining: ecall exit-path hang (separate
  issue).

- 2026-07-23: Fixed pre-existing FTQ test-infra bug in
  `test_iew_cl.py::TestE2EPureMispredictToCommit`. Root cause: the 3
  mispredict tests (BEQ/BNE/JAL) set `inst.pred_target` directly on the
  pyisa Instruction object, but dispatch_cl.py L400 unconditionally
  OVERWRITES `real_inst.pred_target` from `inst_dict["ri_inst_pred_pc"]`
  (defaulting to PC+4 when absent). This matches the spec — the predicted
  target flows FTQ→fetch→decode→rename as `ri_inst_pred_pc`, and dispatch
  is the sole writer of `inst.pred_target`. The BEQ/JAL tests passed by
  accident (their "wrong" prediction was "not taken" = PC+4 = the default);
  the BNE test failed because its "wrong" prediction was "taken to 0x1100"
  — silently overwritten to 0x1004 (PC+4), so no mispredict was detected.
  Fix: extended `_make_inst_dict` with a `pred_pc` param that sets
  `ri_inst_pred_pc` in the inst_dict (the real data-flow path); updated
  all 3 tests to pass `pred_pc=` instead of setting `inst.pred_target`.
  Verified: TestE2EPureMispredictToCommit 3/3 PASS; no regressions
  (FTQ 130/130, Dispatch 47/47, IQ 136/136, FUPool 51/51, ADR0033 IEW
  10/10). The 6 remaining IEW failures are CSR-wiring (separate category,
  pre-existing, NOT FTQ-related) — left untouched per "do not fix
  unrelated pre-existing bugs in the same change" rule.
- 2026-07-24: Fixed infinite BAC resteer loop in rv64ui-p-add. Root
  cause: M<U cross-component timing — BAC generated stale FTQ entries
  before bac_resteer was processed, and FTQ inserted them despite squash.
  Fix: process bac_resteer directly in CalleeIfcCL; gate FTQ pop/insert
  with squash checks. Also removed all debug prints from 15 CL model
  files. Verified add/addi/jal pass with PYTHONHASHSEED=1. Committed
  as 3273a617fc.
- 2026-07-24: PYTHONHASHSEED audit. Audited all set/dict iteration in
  o3/*.py: only ONE iterated set (`dispatch_cl.py` `distinct_producers`)
  and it is ALREADY `sorted()` (fix landed in 12933a5c64). Other sites
  (`iq_cl.py` `cluster_to_req_indices`, `ftq_cl.py` `_squash_or_reset_
  tids`/`_cleared_tids`) are membership-only or insertion-ordered →
  functionally hash-seed-safe. So the prior Open Issue's "set/dict
  iteration = flakiness root cause" was FALSE; removed it. While
  reproducing, found rv64ui-p-add/addi/jal + smoke_add now HANG in
  `o3_core_bare_metal_tb_cl.run_elf` at seed 1 (timeout-124, only
  collection banner prints) — NOT hash-seed-caused; tracked as new
  HIGH open issue. CL model at HEAD == at 3273a617fc, so the prior
  "PASS @ seed 1" record is stale or env-dependent. Did NOT chase the
  hang (separate task). Then performed HW-friendly refactor (R24
  checklist compliance) on the 3 scratch sites — see following entry.
- 2026-07-24: HW-friendly refactor (CL_MODELING_CHECKLIST R24 + "Iteration
  order is intentional"). Removed Python `set`/`dict` from 2 of 3 scratch
  sites: (1) `dispatch_cl.py` `distinct_producers` — set → ordered list +
  small-CAM scan, dropped `sorted()` (sorter not RTL-convertible); tests
  check membership not order so behavior preserved. (2) `iq_cl.py`
  `_dispatch_method` — dict → two parallel ordered lists + small-CAM
  scan; matches Python 3.7+ dict insertion order so behavior identical
  incl. No_OpClass(-1)→int_iq routing. (3) `ftq_cl.py` squash/reset/clear
  membership sets — bool-array refactor ATTEMPTED but REVERTED: broke 10
  FTQ tests at the insert→head_valid setup assert (line 598), cause not
  fully diagnosed (likely a scheduler read/write-DAG reordering from
  `arr[tid]` vs `set`); the ftq sets are membership-only and were never a
  hash-seed risk, so left as-is. Verification: Dispatch 47/47, IQ 136/136,
  FTQ 130/130 (after revert), IEW 104 pass + 7 PRE-EXISTING CSR-wiring
  failures (confirmed identical with refactors stashed — not a regression).
  Combined-dir collection errors (Dispatch+IQ `make_dispatch` conftest
  conflict) are pre-existing test-infra state leakage, unrelated.
- 2026-07-23: Investigated Fetch FtqWait state transitions and FTQ head
  retrieval. Updated pyo3-debug skill for ADR supersession and pyisa
  source/deploy distinction. Reviewed 25 CL block specs for outdated
  content; added ADR update notices to 17 spec files.
- 2026-07-23: Fixed BPU predicted target propagation across 6 files
  (per_thread_fetch_ifc, fetch_cl, per_thread_fetch_cl, dispatch_cl,
  fu_pool_cl). rv64ui-p-bne now passes consistently.
- 2026-07-24: Investigated reported `test_double_beq_lifo_invalidation`
  failure (claimed PRE-EXISTING deadlock in rename_map_cl.py LIFO
  invalidation for two consecutive squashes). VERIFICATION: the test
  PASSES — individually (0.92s) and across PYTHONHASHSEED 0/1/42/1337/
  99999 (not flaky). All 5 TestIntegrationCheckpointRestore tests pass
  (taken_beq, jal, double_beq, jal_then_beq, bne_not_taken). All 27
  rename_map unit tests pass incl. test_checkpoint_restore_invalidates_
  younger (single-restore LIFO invariant) and CAM-lookup tests. The
  LIFO invalidation loop (`ckpt_seqnum[m] > restored_seqnum`) landed in
  commit 70f092fd74 ("update o3 control spec & CL model for 2nd round
  review"). No code change needed — the "failure" was a stale record.
  Corrected status.md (this file) and pyo3-debug skill Known Trap #4 +
  Pre-existing Failures section to remove the false claim.
- 2026-07-18: ADR 0033 grill resolved Q1–Q14 (squashed-instruction
  completion = FU/LSQ-owned; squashed LDA path = LSQ-owned; `lead`
  param for early-complete-ack). Then implemented Layers 4d/4e: added
  `fu_real_complete` interface to LSQ (lq_core_cl 4 LDA completion
  sites; lsq_parent_cl Q13 squashed path + 3 translation-fault sites),
  fu_pool_cl forwards cluster_id/iq_local_id, iq_cl added second
  CalleeIfcCL, iew_cl wired LSQ→IQ. 11 new tests in
  test_lsq_parent_cl_adr0033.py. Layer 4e confirmed write_back_cl
  compliance (squashed path no wakeup; normal path sb_setReg +
  rf_write). All tests pass. (NOTE: status.md was not updated at
  the time — backfilled in the 2026-07-24 audit.)
