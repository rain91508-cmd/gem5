# PyO3 CL Model - Project Status

Last updated: 2026-07-25 (session: PendingVarCheckPass constraint fixes + dead code removal)

## Current Focus

Constraint-correctness work on the O3 CL model: added safe `M<U` / `M<M`
constraints identified by `PendingVarCheckPass`, removed dead `store_execute`
CalleeIfcCL from `SQStoreCL`, and documented 4 cycle-creating omissions as
open TODOs (see below). Violation count dropped from 249/204 → 34/34.

## Test Status

Run tests in SEPARATE Python processes (or with the `reset_pymtl3_test_state`
fixture) — sharing one process causes state leakage and spurious failures.

| Test | Status | Notes |
|------|--------|-------|
| rv64ui-p-add | TIMEOUT (pre-existing) | Same behavior with constraint changes stashed. |
| rv64ui-p-addi | PASS | Individual + suite. |
| rv64ui-p-jal | PASS | |
| rv64ui-p-bne | PASS | (BPU target propagation fix) |
| rv64ui-p-andi | FAIL (tohost=14, nondeterministic) | See Open Issues. |
| test_riscv_tests_smoke_add | PASS | |
| test_double_beq_lifo_invalidation | PASS | Across PYTHONHASHSEED 0/1/42/1337/99999. |
| test_jal_then_beq_uses_correct_checkpoint | PASS individually; FAIL in suite (state leakage) | |
| TestIntegrationCheckpointRestore (5) | 5/5 PASS as a group; 4/5 with other classes (state leakage) | |
| rename_map unit tests | 27/27 PASS | incl. LIFO invalidation + CAM lookup |

Block-level unit tests (verified 2026-07-23 against HEAD):

| Block | Tests | Notes |
|-------|-------|-------|
| FUPool | 51/51 PASS | incl. ADR0033 squash tests |
| FTQ | 82/82 PASS | |
| Rename | 34/34 PASS | |
| Dispatch | 26/26 PASS | |
| IQ | 136/136 PASS | incl. adr0033 |
| IEW | 111/111 PASS | 6 CSR-wiring failures FIXED 2026-07-23. |
| RenameMap | 27/27 PASS | |
| SQStore | 116/116 PASS | (was 119 — 3 dead `store_execute` tests removed) |
| LSQParent | 264/265 PASS | 1 pre-existing `test_e2e_tlbi_full_flow` failure (confirmed on baseline) |

## Recent Changes

- **e22a9bd661** — cpu-o3: fix LSQ constraint violations + remove dead `store_execute`.
  Added safe M<U/M<M constraints (snoop_inv, insert, set_phys_addr, STA<STD,
  drain_complete races). Removed dead `store_execute` CalleeIfcCL + all
  `pending_execute*` state and processing. Migrated tests to drive the real
  `up_once_store_translated` path. PendingVarCheckPass: 249/204 → 34/34.
- **70f8909485** — cpu-o3: fix constraint cycles by registering stages.
- **3273a617fc** — o3: fix FTQ/BAC squash timing + trap squash arch_map
  restore + CSR read forwarding.
- ADR 0033 implementation: 93d05a5597, dcc09e9214, 00bab0816e (global IQ
  ID + per-entry consumer mask + counter-based wakeup; LSQ-owned LDA
  completion).

Older history: see [session_log.md](session_log.md).

## Open Issues / TODOs

### HIGH — LSQ constraint cycles (potential nondeterminism)

Four `M<U` constraints cannot be added without creating constraint cycles.
Their 1-cycle latency currently relies on PYTHONHASHSEED-determined
`@update_once` block order — **potential nondeterminism**. Documented
in `lq_core_cl.py:1631+` and `sq_store_cl.py:1313+` NOTE comments.

- **LQCoreCL `insert` / `set_phys_addr`** — called from
  `LSQParentCL.up_process`. Cycles with the existing
  `U(LQCoreCL.up_process) < U(LSQParentCL.up_process)` parent-child
  ordering constraint in [lsq_parent_cl.py](../pymtl3/o3/lsq_parent_cl.py#L1835).
- **LQCoreCL `violation_check`** — called from
  `SQStoreCL.up_once_store_translated` and `up_once_waiting_data_to_executed`.
  Cycles via: `LQCoreCL.up_process` ← `SQStoreCL.up_once_waiting_data_to_
  executed` ← `SQStoreCL.up_process` ← `LSQParentCL.up_process` ←
  `LQCoreCL.up_process`.
- **SQStoreCL `forward_query`** — called from
  `LQCoreCL.up_once_load_translated`. Cycles via the
  `up_once_store_translated` → `up_once_dependents_broadcast` →
  `up_once_dependents_unstall` → `up_once_load_translated` → `up_process` chain.

TODO options for breaking the cycles (full analysis in
[session_log.md](session_log.md) "Intentional-omission" entry):

(a) Split `LQCoreCL.up_process` so `insert`/`set_phys_addr`/`violation`
    processing moves to a separate `@update_once` that runs after the
    callers.
(b) Move `forward_query` processing in `SQStoreCL` to a separate
    `@update_once` that runs after `LQCoreCL.up_once_load_translated`.
(c) Break the `dependents_broadcast` chain by introducing an
    intermediate `@update_ff` stage.

### HIGH — rv64ui-p-andi scheduling nondeterminism [PARTIAL FIX]

FUPool had NO `add_constraints`. `ic_squash` CalleeIfcCL modifies
`state_complete_*` bundles read by `up_fire_completions` (@update_once).
Without `M<U`, `SimpleSchedulePass` (`random.shuffle`) can order them
differently per run → `sb_setReg` fires for squashed instructions →
corrupted scoreboard → wrong results / deadlocks.

Fix applied: `M(s.ic_squash) < U(up_fire_completions)` in FUPool.
Correct but NOT sufficient — test still fails with `tohost=14` (test_7)
even under `random.seed(42)`. The `andi` instruction itself produces the
correct result (0x700); failure is after a branch mispredict.

Debugging is hard: any code change (even print statements) changes the
`@update_once` block count/IDs → `random.shuffle` ordering → behavior.

Next steps:
- Audit DONE via PendingVarCheckPass (see Open Issues below for pass
  limitations). Same-host M<U constraints added.
- Consider patching `SimpleSchedulePass` to use fixed iteration order
  instead of `random.shuffle` (e.g., sorted by block name).

### HIGH — PendingVarCheckPass can't see sub-component M-constraints

All 34/34 remaining violations are false positives because the pass can't
match user-declared M-constraints in sub-components. Verified 2026-07-25:

- `_dsl.all_M_constraints` has 2659 entries (all user-declared M-pairs).
- `_dag.all_constraints` has 163 entries (propagated U<U form).
- `_dag.top_level_callee_constraints` has only 1 entry (constraints where
  BOTH methods are top-level CalleeIfcCL ports on `O3CoreCL`).
- CallerIfcCL resolution is DISABLED
  ([PendingVarCheckPass.py:491-499](../../../../pymtl3_submodule/pymtl3/passes/sim/PendingVarCheckPass.py#L491-L499))
  to avoid ISA simulation side effects.

Result: when a sub-component declares `M(s.fu_complete) < M(s.drain_complete)`,
GenDAGPass correctly propagates it to `U(up_fire_completions) < U(up_check_drained)`,
but the pass can't match this back to `(fu_complete, drain_complete)`.

Fix options:
(a) Enable CallerIfcCL resolution safely.
(b) Have the pass directly consult `_dsl.all_M_constraints` (the
    user-declared set) when checking M<M and M<U pairs, matching on
    `(method_func, method_func)` identity.

### MEDIUM — rv64ui-p-* coverage expansion

Only 5 tests verified individually. Blocked on rv64ui-p-andi fix.

### LOW — PendingVarCheckPass host filtering bug

pymtl3 submodule commit `23ec3ea5` misattributes the reader host. Same-host
violations (BTBCL, DTLBProbeCL, GshareCL, RASCL, StorageManagerCL, etc.
reading their own `_pending_*` vars) are reported with `[reader host:
ReadOperandFloatCL]` (a different component that inherits `up_process`).
This hides real same-host violations. Count unaffected (34/34), only host
attribution is wrong. Needs a fix in the pymtl3 submodule, not the o3 model.

### LOW — FENCE / No_OpClass spec violations

FENCE has `IsNonSpeculative=False` (ISA definition missing the flag). FUPool
spec says IQ should detect `No_OpClass` and skip FU allocation, but current
code routes to Int IQ. No test failures (FENCE works through the Int IQ
path) but spec is violated. Fix when spec compliance is needed.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
- Skill: `pyo3-debug` (Traps #13–#16 cover constraint cycles and
  PendingVarCheckPass workflow).
- Runner: `src/cpu/pyo3/run_pending_var_check.py` — constructs the O3
  model and runs the PendingVarCheckPass with debug logging.
