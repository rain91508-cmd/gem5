# PyO3 CL Model - Project Status

Last updated: 2026-07-26 (session: CL checker — sub-component state write detection at any depth + R15/R26 fix for parent direct child-state writes)

## Current Focus

CL checker improvement + CL model R15/R26 fix. The CL checker's
`extract_writes_with_values` (in `ast_utils.py`) now detects sub-component
state writes of ANY depth — `s.<sub>.<state_X>` and arbitrary chains like
`s.a.b.c.d.e.f.g.h.state_X`. Previously only 2-level (`s.state_X`) and
hardcoded 3-level patterns were detected. The fix is a single attribute-chain
walker (`_get_tracked_attr_from_s_chain`) that returns the first tracked
attribute (closest to `s`) encountered while walking toward the root.

Two R15/R26 violations in `lsq_parent_cl.py::up_process` (parent directly
writing child state) are now FIXED via two new CalleeIfcCL methods:
- `SQStoreCL.set_dependent_by_seq(producer_seq, lq_idx)` — replaces
  parent's `s.sq_store.state_sq[sq_idx]["dependents"][lq_idx] = True`
- `LQCoreCL.set_pending_producers(lq_idx, count)` — replaces parent's
  `s.lq_core.state_lq[lq_idx]["pending_producers"] = 1`

Children now own their state writes via CalleeIfcCL, following the same
direct-state-write pattern as `SQStoreCL.store_complete` (same-tick visibility).

## Test Status

Run tests in SEPARATE Python processes (or with the `reset_pymtl3_test_state`
fixture) — sharing one process causes state leakage and spurious failures.

| Test | Status | Notes |
|------|--------|-------|
| rv64ui-p-add | PASS | Verified with PYTHONHASHSEED 0/1/42/100. |
| rv64ui-p-addi | PASS | Individual + suite. |
| rv64ui-p-jal | PASS | |
| rv64ui-p-bne | PASS | Verified with PYTHONHASHSEED 0/1/42/100. |
| rv64ui-p-andi | FAIL (tohost=14, nondeterministic) | See Open Issues. |
| test_riscv_tests_smoke_add | PASS | |
| test_double_beq_lifo_invalidation | PASS individually; FAIL in TestIntegrationCheckpointRestore suite (state leakage) | Pre-existing, not from LSQ fixes. |
| test_jal_then_beq_uses_correct_checkpoint | PASS individually; FAIL in suite (state leakage) | |
| TestIntegrationCheckpointRestore (5) | 5/5 PASS individually; 3/5 as a group (state leakage) | |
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
| LQCore | 117/117 PASS | incl. ADR0033 L1/L2 shift reg tests |
| SQStore | 116/116 PASS | (was 119 — 3 dead `store_execute` tests removed) |
| LSQParent | 265/265 PASS | `test_e2e_tlbi_full_flow` FIXED 2026-07-26 (stale-mark direct-write) |

## Recent Changes

- **2026-07-26** — CL checker: sub-component state write detection at any depth + R15/R26 fix.
  - **`ast_utils.py::_get_tracked_attr_from_s_chain`** — rewrote from hardcoded
    2-level/3-level `isinstance` checks to a single `while`-loop walker that
    supports arbitrary depth (10+ levels verified). Returns the FIRST tracked
    attribute (closest to `s`) in the chain. Non-`s`-rooted chains return None.
  - **`ast_utils.py::_get_s_mutation_base`** — added fallbacks to
    `_get_s_sub_state_base` / `_get_tracked_attr_from_s_chain` so deep
    mutation calls like `s.a.b.c.state_X[i].append(...)` are detected.
  - **`ast_utils.py::_check_target`** (nested attribute write branch) — added
    fallback to `_get_tracked_attr_from_s_chain` for deep field writes like
    `s.sub.state_X.field = ...`.
  - **`ast_utils.py::extract_writes_with_values`** — local `_get_alias_base`
    closure now delegates to the module-level helper, so aliases to sub-component
    state arrays (e.g. `sq_entry = s.sq_store.state_sq[sq_idx]` then
    `sq_entry["dependents"][lq_idx] = True`) are detected at any depth.
  - **`sq_store_cl.py`** — added `set_dependent_by_seq` CalleeIfcCL method
    (CAM search SQ by seqnum + set dependents bit). Direct state write,
    same-tick visibility, same pattern as `store_complete`.
  - **`lq_core_cl.py`** — added `set_pending_producers` CalleeIfcCL method
    (set LQ entry's pending_producers counter). Direct state write.
  - **`lsq_parent_cl.py`** — added `parent_sq_set_dependent` and
    `parent_lq_set_pending_producers` CallerIfcCL ports (wired to the new
    child CalleeIfcCL methods). Replaced parent's direct writes to
    `s.sq_store.state_sq[...]["dependents"][...]` and
    `s.lq_core.state_lq[...]["pending_producers"]` in `up_process` with
    calls through these ports.
  - Tests: LQCore 117, SQStore 116, LSQParent 265 — all PASS across
    PYTHONHASHSEED 0/1/42/100. CL checker tests 44/44 PASS.
  - R15 on lsq_parent_cl.py: 72 → 70 errors (the two specific cases eliminated;
    remaining 70 are other pre-existing direct writes not in scope of this fix).
  - Verified: no new false positives introduced; child components sq_store_cl.py
    and lq_core_cl.py still pass R15 cleanly (24 waivers applied for
    intentional same-tick direct writes, same as before).
- **2026-07-26** — LSQ constraint cycle resolution + TLBI stale-mark fix.
  - **Cycle A (A1):** Split `LQCoreCL.up_process` into phase1 (insert/set_phys_addr
    processing) and phase2 (violation/force_complete continuation). Added
    `force_complete` CalleeIfcCL so parent's squashed/predicated LDA paths
    can mark `completed=True` AFTER insert (parent runs BEFORE child).
  - **Cycle B (B1+B3):** Symmetric parent-child ordering for SQStoreCL
    (`U(SQStoreCL.up_process) < U(LSQParentCL.up_process)`, mirroring LQCoreCL).
  - **Cycle C (C10):** Replaced SQ `dependents` bitvector mutations (R15
    violation) with LQ `waiting_sq_idx` field. SQ broadcasts unconditionally;
    LQ un-stalls by matching `waiting_sq_idx == sq_idx`.
  - **C1:** Round-robin cursor in `up_once_dependents_broadcast` limits
    broadcasts per cycle to `cfg_load_ports` (LoadPorts=4). Full queue scan
    is OK, but per-cycle broadcasts are capped to match issue width.
  - **TLBI stale-mark:** Moved from @update_ff (1-cycle delay via
    `pending_stale_mark_indices`) to direct @update_once writes in
    `up_once_tlbi_stale_mark`. Added `U(up_once_tlbi_stale_scan) < U(up_once_tlbi_stale_mark)`
    so scan reads OLD `has_stale_translation` (False), preventing the
    cross-component cycle through DTLB→parent.
  - Tests: LQCore 117, SQStore 116, LSQParent 265 (all pass). rv64ui-p-add
    and rv64ui-p-bne pass with PYTHONHASHSEED 0/1/42/100. TestIntegrationCheckpointRestore
    5/5 pass individually; 2 fail in-suite (pre-existing state leakage).
  - PendingVarCheckPass: 36 violations (all pre-existing, no new).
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

### RESOLVED — LSQ constraint cycles (2026-07-26)

All three LSQ constraint cycles are RESOLVED. See pyo3-debug skill Trap #17
for the three patterns used:

- **Cycle A (LQ insert/set_phys_addr):** RESOLVED via A1 — split
  `LQCoreCL.up_process` into ordered phases (insert processing before
  violation/continuation), added `force_complete` CalleeIfcCL for parent's
  squashed/predicated LDA paths.
- **Cycle B (LQ violation_check):** RESOLVED via B1+B3 — split
  `up_process` (B1) + symmetric parent-child ordering for SQStoreCL (B3).
- **Cycle C (SQ forward_query):** RESOLVED via C10 — moved dependency
  tracking from SQ `dependents` bitvector (R15 violation) to LQ
  `waiting_sq_idx` field. C1 bounds per-cycle broadcasts to `cfg_load_ports`.

Pre-existing NOTE comments in `lq_core_cl.py` and `sq_store_cl.py` about
"intentional omission" are now STALE — the constraints have been added.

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
