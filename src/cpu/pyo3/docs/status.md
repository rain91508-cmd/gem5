# PyO3 CL Model — Project Status

Last updated: 2026-07-24 (session: FTQ/BAC squash timing fix + skill update)

## Current Focus

Fixing rv64ui-p-add/addi/jal test regressions caused by FTQ synchronization
issues, trap squash register corruption, and CSR read forwarding gaps.
The immediate regression is resolved (commit 3273a617fc). Next focus is
broadening rv64ui-p-* coverage and addressing the pre-existing
PYTHONHASHSEED nondeterminism.

## Test Status

| Test | Status | Notes |
|------|--------|-------|
| rv64ui-p-add | PASS | tohost=1; needs PYTHONHASHSEED=1 for stability |
| rv64ui-p-addi | PASS | tohost=1; needs PYTHONHASHSEED=1 for stability |
| rv64ui-p-jal | PASS | tohost=1; needs PYTHONHASHSEED=1 for stability |
| rv64ui-p-bne | PASS | (previously fixed by BPU target propagation) |
| test_double_beq_lifo_invalidation | FAIL | PRE-EXISTING deadlock — LIFO invalidation in rename_map_cl.py broken for two consecutive squashes |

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

## Open Issues / TODOs

- **PYTHONHASHSEED nondeterminism**: add, addi, jal pass reliably with
  PYTHONHASHSEED=1 but can timeout/fail with other seeds. Root cause is
  set/dict iteration order in dispatch routing. Fix: audit all
  producer-iteration sites for `sorted()` usage.
- **test_double_beq_lifo_invalidation**: LIFO invalidation in
  rename_map_cl.py is broken for two consecutive squashes. Block-level
  rename_map tests pass but don't exercise the full squash→restore→replay
  pipeline path. Needs integration-level fix.
- **rv64ui-p-* coverage**: only a small subset of rv64ui-p tests have
  been verified. Need to run the full suite to find new failures.
- **Spike gold traces**: spike-trace-generation.md documents the setup,
  but no gold traces have been generated yet for cross-referencing
  (see pyo3-debug skill section D).

## Session Log

- 2026-07-24: Fixed infinite BAC resteer loop in rv64ui-p-add. Root
  cause: M<U cross-component timing — BAC generated stale FTQ entries
  before bac_resteer was processed, and FTQ inserted them despite squash.
  Fix: process bac_resteer directly in CalleeIfcCL; gate FTQ pop/insert
  with squash checks. Also removed all debug prints from 15 CL model
  files. Verified add/addi/jal pass with PYTHONHASHSEED=1. Committed
  as 3273a617fc.
- 2026-07-23: Investigated Fetch FtqWait state transitions and FTQ head
  retrieval. Updated pyo3-debug skill for ADR supersession and pyisa
  source/deploy distinction. Reviewed 25 CL block specs for outdated
  content; added ADR update notices to 17 spec files.
- 2026-07-23: Fixed BPU predicted target propagation across 6 files
  (per_thread_fetch_ifc, fetch_cl, per_thread_fetch_cl, dispatch_cl,
  fu_pool_cl). rv64ui-p-bne now passes consistently.
