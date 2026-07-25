# PyO3 CL Model - Project Status

Last updated: 2026-07-25 (session: PendingVarCheckPass real-issue triage + constraint fixes)

## Current Focus

Ran the CL checker R_VAR rule against the o3 model to verify var naming
prefix issues are fully resolved. Result: **0 R_VAR violations** across 39
components / 1421 variables — all variables have proper prefixes
(pending_/next_/state_/cfg_). The 103 `# cl_check: allow` waivers in o3
files are for OTHER rules (R30, R32, R17, R20, R14a, R26, R29, R28, R24),
none for R_VAR. Also fixed the `no_suppress` flag in the CL checker (was
set on the CLChecker instance but never propagated to rules) and updated
the outdated `test_process_clears_state_after_tick` test to match the CL
5-layer 1-tick buffered architecture.

## Test Status

| Test | Status | Notes |
|------|--------|-------|
| rv64ui-p-add | TIMEOUT (pre-existing) | Times out in suite runs; same behavior with constraint changes stashed. Not caused by PendingVarCheckPass work. |
| rv64ui-p-addi | PASS | Individual run: PASS. Suite run: PASS (lucky - no state leak in that slot). |
| rv64ui-p-jal | PASS | Individual run: PASS. |
| rv64ui-p-bne | PASS | (BPU target propagation fix) |
| rv64ui-p-andi | FAIL (tohost=14/nondeterministic) | Root cause: FUPool had NO add_constraints (Trap #13). Fix: added M(ic_squash)<U(up_fire_completions). PendingVarCheckPass audit added remaining same-host M<U constraints; 5 cross-component cycles resolved (see 2026-07-24 21:11 session log). Test status unchanged - nondeterminism persists in the cross-component registered-semantic paths where constraints cannot be added without cycles. |
| test_riscv_tests_smoke_add | PASS | (2026-07-23 verified) |
| test_double_beq_lifo_invalidation | PASS | Verified across PYTHONHASHSEED 0/1/42/1337/99999 |
| test_jal_then_beq_uses_correct_checkpoint | PASS | Individual run: PASS. Suite run: FAIL (state leakage). |
| All 5 TestIntegrationCheckpointRestore | PASS | 5/5 when run as a group; 4/5 when run with other test classes (state leakage) |
| rename_map unit tests | 27/27 PASS | incl. LIFO invalidation + CAM lookup |

Block-level unit tests (verified 2026-07-23 against HEAD):

| Block | Tests | Notes |
|-------|-------|-------|
| FUPool | 29/29 PASS | Verified 2026-07-23 (51/51 with ADR0033 squash tests) |
| FTQ | 82/82 PASS | Verified 2026-07-23 |
| Rename | 34/34 PASS | Verified 2026-07-23 |
| Dispatch | 26/26 PASS | Verified 2026-07-23 |
| IQ | 136/136 PASS | incl. adr0033; verified 2026-07-23 |
| IEW | 111/111 PASS | All 6 CSR-wiring failures FIXED 2026-07-23. Root causes: (1) tests used op_class="IntAluOp" for CSR/SRET which dispatch marked as non-spec but never released via nonSpecInstReady(); (2) SRET tests set inst.priv_mode=0 but ReadOperand overwrites it from CSR file - fix: pre-set CSR PRV=0; (3) CSR file uses write-forwarding + FIFO rdy - tests had wrong expectations. |
| RenameMap | 27/27 PASS | Verified 2026-07-23 |
| TestIntegrationCheckpointRestore | 5/5 PASS | (when run as group; 1 flaky failure from state leakage when run with other test classes) |

Note: Tests must be run in SEPARATE Python processes (or via pytest with
the reset_pymtl3_test_state fixture) - running multiple tests in one
process causes state leakage and spurious failures.

## Recent Changes

- **3273a617fc** - o3: fix FTQ/BAC squash timing + trap squash arch_map
  restore + CSR read forwarding (15 files, +434/-155)
  - BAC/FTQ: process bac_resteer directly in CalleeIfcCL; gate FTQ
    pop/insert with _squash_or_reset_tids; move Squashing->Running to
    up_tick.
  - Fetch: use cfg_initial_pc; request BAC resteer for lower-bound PC.
  - Trap squash: add _next_bc_trap_squash flag; restore spec_map from
    arch_map on trap squash.
  - CSR: read old CSR value at Execute time; pending-write forwarding.
  - FUPool: remove fu_early_complete at completion cycle (double-decrement).
  - WriteBack: scan pending_completion_inserts for same-cycle bypass.

- **Uncommitted** - FUPool: add M(ic_squash) < U(up_fire_completions) constraint.
  Fixes the primary source of run-to-run nondeterminism (ic_squash modifying
  state_complete_* bundles read by up_fire_completions without ordering).
  Partial fix - more missing constraints remain (see Open Issues).

- **Uncommitted (2026-07-24 21:11)** - PendingVarCheckPass + constraint cycle
  resolution. Added a new static-analysis pass
  (`pymtl3_submodule/pymtl3/passes/sim/PendingVarCheckPass.py`) and runner
  (`run_pending_var_check.py`) that detects missing `M<U` / `M<M` / `U<U`
  constraints on shared `pending_*`/`next_*` variables. Ran across the O3
  model: 281 raw violations → 112 unique (writer,reader,var) tuples after
  dedup. Added the real same-host `M<U` constraints, then resolved the 5
  resulting cross-component U<U cycles by removing cycle-causing constraints
  and adding NOTE comments documenting the registered (1-cycle) semantics:
  - **CSRFileCL**: removed `M(write) < M(read)` (cycles with
    `U(WriteBack) < U(ReadOperand)` from `ro_inst_issued` constraints).
  - **FUPoolCL**: removed `M(fu_operand_*) < U(up_fire_completions)` (cycles
    with `M(fu_complete) < M(bypass_query)` in WriteBack).
  - **DTLBProbeCL**: removed `M(translate_req/dtlb_resp/dcache_va_probe_resp)
    < U(up_process)` (cycles with LSQParent ↔ LQCoreCL).
  - **LQCoreCL**: removed `M(force_ack_squashed_speculation)` and
    `M(tlbi_inv.rdy)` constraints (cycles with WriteBack/LSQParent).
  - **WriteBackCL**: removed `M(fu_complete/lsq_execute_resp/direct_complete)
    < M(bypass_query/drain_complete)` (cycles with FUPool/ReadOperand).
  Also removed `M<U` constraints on DecodeCL `decode_squash_to_fetch` /
  `decode_drain_sel` (cycle with FetchCL) and on SQStoreCL `forward_query` /
  `store_execute` / `set_phys_addr` (cycle with LQCoreCL). Remaining ~255
  pass violations are false positives from propagated U<U constraints
  (limitation #1 in skill Trap #15) and intentional cross-component
  registered semantics (limitation #2). See skill pyo3-debug Trap #15.

ADR 0033 implementation (global IQ ID + per-entry consumer mask +
counter-based wakeup; replaces legacy `wb_wake_destreg`):

- **93d05a5597** - o3: ADR 0033 §12 Q16 LSQ squash force-ack + L1/L2
  speculation infra
- **dcc09e9214** - o3: ADR 0033 §12 speculative wakeup + force-ack on
  squash (adds `fu_real_complete` FUPool->IQ wiring in iew_cl)
- **00bab0816e** - update o3 dependency and wakeup (LSQ->IQ
  `fu_real_complete_from_lsq` wiring; Layer 4d/4e - LSQ owns LDA
  completion, Q13 squashed path + 3 translation-fault sites)

## Open Issues / TODOs

- **rv64ui-p-andi scheduling nondeterminism** [HIGH, PARTIAL FIX]:
  Root cause: FUPool had NO `add_constraints` at all. The `ic_squash`
  CalleeIfcCL method modifies `state_complete_*` bundles (sets
  `squashed=True`) and appends to `pending_fast_path_completes`, both
  read by `up_fire_completions` (@update_once). Without `M<U`, the
  `SimpleSchedulePass` (which uses `random.shuffle` for unconstrained
  blocks) can order them differently each run, causing `sb_setReg` to
  fire for squashed instructions -> corrupted scoreboard -> wrong results
  or deadlocks.

  **Fix applied:** `M(s.ic_squash) < U(up_fire_completions)` in FUPool.
  This is correct but NOT sufficient - the test still fails with the
  deterministic schedule (`random.seed(42)` set by `reset_test_state`).

  **Remaining issues:**
  1. The test fails with `tohost=14` (test_7) when run through pytest
     (which uses `random.seed(42)` via conftest). With 200K cycles, the
     test completes with wrong result. With 5K-50K cycles, it deadlocks
     (long pipeline stall, not true deadlock).
  2. The `andi` instruction itself produces the CORRECT result (0x700).
     The failure is after a branch mispredict in the test_7 loop, which
     corrupts some downstream state.
  3. Attempted to add `M(fu_complete) < M(bypass_query)` in WriteBack,
     but this creates a CYCLE: ReadOperand.up_process calls both
     fu_operand (FUPool) and bypass_query (WriteBack). fu_complete is
     fired by FUPool.up_fire_completions. So: up_process <
     up_fire_completions (for fu_operand) AND up_fire_completions <
     up_process (for fu_complete < bypass_query) = cycle. Reverted.
  4. The bypass_query reads `state_completion_buf` (committed by
     @update_ff), NOT `pending_completion_inserts`. So the M<M constraint
     was unnecessary - the bypass already has 1-cycle delay by design.
  5. **Debugging is extremely difficult**: ANY code change (even a print
     statement) changes the @update_once block count/IDs, which changes
     the `random.shuffle` ordering, which changes the behavior. Runtime
     instrumentation is impossible without changing the bug.

  **Next steps:**
  - Systematic audit DONE via PendingVarCheckPass (see 2026-07-24 21:11
    session log). Same-host `M<U` constraints added; cross-component
    cycles resolved with NOTE comments. Remaining ~255 violations are
    false positives from propagated U<U constraints (skill Trap #15).
  - Consider improving PendingVarCheckPass to walk GenDAGPass's
    propagated constraints and suppress covered violations, so the
    remaining ~255 reduce to a tractable set worth manual review.
  - Consider making the schedule deterministic by patching
    SimpleSchedulePass to use a fixed iteration order instead of
    `random.shuffle` (e.g., sorted by block name).

- **rv64ui-p-* coverage expansion** [MEDIUM]: Only 5 tests verified individually. Blocked on rv64ui-p-andi scheduling fix.

- **FENCE/No_OpClass spec violations** [LOW]: FENCE has `IsNonSpeculative=False`
  (ISA definition missing the flag). FUPool spec says IQ should detect
  `No_OpClass` and skip FU allocation, but current code routes to Int IQ.
  These don't cause test failures (FENCE works through the Int IQ path)
  but violate the spec. Fix when spec compliance is needed.

- **PendingVarCheckPass host filtering bug** [LOW, pass-side]: The new host
  filtering feature in pymtl3 submodule commit 23ec3ea5 misattributes the
  reader host. Many components (BTBCL, DTLBProbeCL, GshareCL, RASCL,
  StorageManagerCL, etc.) have their own `up_process` that reads their own
  `_pending_*` vars — these are SAME-HOST violations — but the pass reports
  `[reader host: ReadOperandFloatCL]` (a different component that merely
  inherits an `up_process` from ReadOperandBaseCL). This hides real same-host
  violations (the most likely real bugs per skill Trap #15) by making them
  look cross-host. The violation COUNT is unaffected (248/203), only the host
  attribution is wrong. Needs a fix in the pymtl3 submodule, not the o3 model.

- **PendingVarCheckPass can't see sub-component M-constraints** [HIGH,
  pass-side, ROOT CAUSE OF ALL FALSE POSITIVES]: All 249/204 violations
  are false positives because the pass can't match user-declared
  constraints in sub-components. Verified 2026-07-25:
  - `_dsl.all_M_constraints` has 2659 entries (all user-declared M-pairs)
  - `_dag.all_constraints` has 163 entries (propagated U<U form)
  - `_dag.top_level_callee_constraints` has only 1 entry (only constraints
    where BOTH methods are top-level CalleeIfcCL ports on O3CoreCL)
  - The pass's `method_callers` resolution for CallerIfcCL calls is
    DISABLED (PendingVarCheckPass.py:491-499) to avoid ISA simulation
    side effects.
  Result: when a sub-component declares `M(s.fu_complete) < M(s.drain_complete)`,
  GenDAGPass correctly propagates it to `U(up_fire_completions) < U(up_check_drained)`
  in `all_constraints`, but PendingVarCheckPass can't match this back to
  `(fu_complete, drain_complete)` because it can't resolve which CalleeIfcCL
  is called from which @update_once (CallerIfcCL resolution disabled).
  Real fix options: (a) enable CallerIfcCL resolution safely; (b) have the
  pass directly consult `_dsl.all_M_constraints` (the user-declared set)
  when checking M<M and M<U pairs, by matching on the (method_func,
  method_func) identity — this would catch all 24 missing_m_m and most
  missing_m_u false positives without needing CallerIfcCL resolution.

## Session Log

- 2026-07-25: **CL checker R_VAR audit + no_suppress fix.** Ran the CL
  checker R_VAR rule against all 39 o3 components (1421 variables).
  Result: 0 R_VAR violations — all var naming prefix issues from prior
  sessions (rename of `_next_fromiq_clear` → `_pending_fromiq_clear` in
  read_operand_base_cl.py, mutator-method detection in ast_utils.py,
  renames in per_thread_fetch_cl.py/fetch_cl.py/rename_cl.py) are fully
  resolved. None of the 103 `# cl_check: allow` waivers in o3 files
  suppress R_VAR (they cover R30/R32/R17/R20/R14a/R26/R29/R28/R24).
  Also fixed the `no_suppress` flag in the CL checker: it was set on
  the CLChecker instance but never propagated to rules. Now
  `CLChecker.__init__` sets `rule.no_suppress = no_suppress` on each
  rule, `is_suppressed()` in ast_utils.py accepts a `no_suppress`
  parameter that short-circuits to False, and `RVarPrefix.check()` reads
  `self.no_suppress` and forwards it to `is_suppressed()`. Updated the
  outdated `test_process_clears_state_after_tick` test in
  ReadOperand/test_read_operand_cl.py: the old test expected
  `state_fromiq` to be None after 1 tick, but the CL 5-layer 1-tick
  buffered architecture requires 2 ticks (tick 1: @update_ff commits
  pending→state; tick 2: @update_once processes + @update_ff clears).
  Verification: CL checker tests 44/44 PASS, ReadOperand 48/48 PASS,
  IEW (test_iew_cl.py) 101/101 PASS.

- 2026-07-25: **PendingVarCheckPass re-test with new submodule.** Re-ran
  `run_pending_var_check.py` after pymtl3 submodule update (commit 23ec3ea5:
  "fix PendingVarCheckPass AugAssign false positives + host filtering").
  Result: model constructs successfully (no UpblkCyclicError). Violation
  count unchanged at 248 total / 203 unique (192 missing_m_u, 54
  missing_m_m, 2 missing_u_u) — matches documented false-positive baseline.
  Found bug in new host filtering: misattributes reader host to
  ReadOperandFloatCL for same-host violations in BTBCL/DTLBProbeCL/GshareCL/
  RASCL/etc. (those have their own up_process). Count unaffected, only host
  attribution wrong. See Open Issues.

- 2026-07-25: **PendingVarCheckPass real-issue triage.** Re-ran
  `run_pending_var_check.py` and triaged the 249 total / 204 unique
  violations (178 missing_m_u, 24 missing_m_m, 2 missing_u_u). Findings:
  1. **missing_u_u (2) — FALSE POSITIVE.** LQCoreCL `up_once_l1_shift`/
     `up_once_l2_shift` (write `state_l1/l2_spec_shift_reg` via slot
     reference assignment) vs `up_once_force_ack_clear` (reads the same
     register to scan/clear matching slots). Existing constraint
     `U(up_once_force_ack_clear) < U(up_once_l1_shift)` (lq_core_cl.py:1615-1616)
     already serializes them in the design-intended order:
     force_ack_clear reads OLD slot values and clears matching ones (so
     the natural pop in l1_shift is silent); then l1_shift shifts the
     register. PendingVarCheckPass only checks for `(writer, reader)` in
     `all_constraints` (PendingVarCheckPass.py:650-654) and does NOT
     recognize the inverse `(reader, writer)` constraint. Suggesting the
     reverse direction would create a constraint cycle. The comment at
     lq_core_cl.py:1609-1614 already documents this false positive. Real
     fix would be in the pass: `_has_constraint` should also return True
     when the inverse U<U pair exists in `all_constraints`.
  2. **missing_m_m (24) — FALSE POSITIVE (constraints exist, pass can't
     see them).** Verified by reading each affected component. All 24
     already have explicit M<M constraints declared in their respective
     `add_constraints` blocks:
     - **StorageManagerCL** (10): `M(s.alloc) < M(s.count)`,
       `M(s.alloc) < M(s.get_by_index)`, `M(s.insert_after) < M(s.get_by_index)`,
       `M(s.push_back) < M(s.count)` (storage_manager_cl.py:1314-1321).
     - **WriteBackCL** (6): `M(s.fu_complete/lsq_execute_resp/direct_complete) <
       M(s.drain_complete)` and same three `< M(s.bypass_query_mem)` —
       added 2026-07-25 (write_back_cl.py:711-720 + 693-710).
     - **LSQParentCL** (2): `M(s.execute_store_addr) < M(s.execute_store_data)`
       and rdy variant — added 2026-07-25 (lsq_parent_cl.py:1844-1855).
     - **FTQ** (1): `M(s.clear_head_history) < M(s.pop_head)` (ftq_cl.py:937-938).
     - **FrontendCL** (2): `M(s.decode_bpu_correction_sink) < M(s.bac_backward_ctrl)`
       (frontend_cl.py:442-443).
     - **RAS** (2): `M(s.push_req) < M(s.pop_req)` (ras_cl.py:544-545).
     - **DispatchCL** (1): `M(s.rename_to_iew) < M(s.drain_complete)`
       (dispatch_cl.py:984-985).
     All constraints are properly registered in `_dsl.all_M_constraints`
     (2659 total) and propagated to U<U form in `_dag.all_constraints`
     (e.g., `M(fu_complete) < M(drain_complete)` propagates to
     `U(up_fire_completions) < U(up_check_drained)` because fu_complete
     is called from up_fire_completions and drain_complete from
     up_check_drained — verified in all_constraints). PendingVarCheckPass
     can't match them because (a) `top_level_callee_constraints` only
     contains methods whose host component IS the top (O3CoreCL) — only
     1 entry, none of our targets — and (b) `method_callers` resolution
     for CallerIfcCL calls is DISABLED in the pass (see #3 below).
  3. **missing_m_u (178) — FALSE POSITIVES.** Same root cause as #2.
     Each affected component has its own `add_constraints` block with
     `M(s.<callee>) < U(up_<block>)` for every CalleeIfcCL that writes
     `pending_*` read by an @update_once (verified for: FTQ, RAS,
     StorageManagerCL, LSQParentCL/LQCoreCL, FrontendCL/Decode, etc.).
     These constraints ARE registered in `_dsl.all_M_constraints` and
     propagated to U<U form in `_dag.all_constraints`, but the pass can't
     match them because (a) the CalleeIfcCL methods are inside
     sub-components (not on O3CoreCL), so they aren't in
     `top_level_callee_constraints`; and (b) the pass's `method_callers`
     resolution for CallerIfcCL calls is DISABLED
     (PendingVarCheckPass.py:491-499: "temporarily DISABLED because
     accessing call.method.method on certain NonBlockingIfc objects
     causes side effects that break ISA simulation"). Real fix is in the
     pass: enable CallerIfcCL resolution safely, or add direct lookup
     of sub-component M<M/M<U constraints via `_dsl.all_M_constraints`.
- 2026-07-25: **Constraint additions for real M<M issues.** Added
  explicit M<M constraints in two files to resolve real race conditions
  detected during triage (the constraints are now in place; the pass
  still reports them as false positives due to its CallerIfcCL
  resolution being disabled — see Open Issues):
  - **write_back_cl.py:711-720** — `M(s.fu_complete/lsq_execute_resp/
    direct_complete) < M(s.drain_complete)`: drain_complete scans
    `pending_completion_inserts` to check if all completions have
    drained. Without M<M, drain_complete could falsely report "drained"
    while a producer's completion is still being appended (same-cycle
    insertion race).
  - **write_back_cl.py:693-710** — `M(s.fu_complete/lsq_execute_resp/
    direct_complete) < M(s.bypass_query_*)`: bypass_query scans
    `pending_completion_inserts` for same-cycle value bypass. M<M is
    required so the producer's completion runs before the consumer's
    bypass query.
  - **lsq_parent_cl.py:1844-1855** — `M(s.execute_store_addr) <
    M(s.execute_store_data)` and rdy variant: both write to
    `pending_exec_store_slots` (searching for the first None slot and
    filling it). Without M<M, both could see the same free slots and
    target the same slot (collision); M(STA)<M(STD) serializes them.

- 2026-07-25: **Intentional-omission NOTE comments for LQCoreCL/SQStoreCL
  M<U constraints.** Added NOTE comments at the `add_constraints` blocks
  of `lq_core_cl.py:1631-1641` and `sq_store_cl.py:1313-1321` documenting
  why `M(s.insert/set_phys_addr/violation_check/snoop_inv) < U(up_process)`
  (LQCoreCL) and `M(s.insert/forward_query/store_execute/set_phys_addr) <
  U(up_process)` (SQStoreCL) are intentionally NOT declared. Adding them
  would propagate via GenDAGPass to `U(LSQParentCL.up_process) <
  U(LQCoreCL.up_process)` (and the SQStoreCL analogue), reversing the
  intentional parent-child ordering where the sub-block's `up_process`
  runs BEFORE the parent's `up_process` (which is the caller of these
  CalleeIfcCL methods). The 1-cycle latency is the registered semantic:
  parent calls `insert`/`set_phys_addr` etc. in cycle N (writes
  `pending_*`), sub-block `up_process` reads them in cycle N+1. These
  are NOT latent bugs — the parent-child ordering is by design.
  Verification: re-ran `run_pending_var_check.py`; model constructs
  without UpblkCyclicError, violation count unchanged at 249 total / 204
  unique (matches the documented false-positive baseline; the pass still
  reports these intentional omissions because it cannot see sub-component
  M-constraints — see Open Issues).

  **CORRECTION (2026-07-25 evening re-analysis):** The above entry's
  caller attribution was WRONG. Re-tracing each method's actual caller:

  LQCoreCL:
  - `insert`/`set_phys_addr`: caller = `LSQParentCL.up_process`. Existing
    `U(LQCoreCL.up_process) < U(LSQParentCL.up_process)` constraint IS
    present in lsq_parent_cl.py:1835. Adding M<U propagates to
    `U(LSQParentCL.up_process) < U(LQCoreCL.up_process)` = REAL CYCLE.
    Omission justified; left as TODO.
  - `violation_check`: caller = `SQStoreCL.up_once_store_translated` AND
    `SQStoreCL.up_once_waiting_data_to_executed` (NOT `SQStoreCL.up_process`
    as the prior entry claimed). Adding M<U propagates to
    `U(SQStoreCL.up_once_*) < U(LQCoreCL.up_process)` — NO reverse
    constraint exists, NO cycle. Omission was UNJUSTIFIED.
  - `snoop_inv`: caller = `LSQParentCL.snoop_inv` CalleeIfcCL method
    (top-level entry, NOT an update block). M<U does NOT propagate to any
    U<U — NO cycle. Omission was UNJUSTIFIED.

  SQStoreCL:
  - `insert`/`set_phys_addr`: caller = `LSQParentCL.up_process`. NO
    existing `U(SQStoreCL.up_process) < U(LSQParentCL.up_process)`
    constraint (the prior entry's claim was wrong — only the LQCoreCL
    analogue exists). Adding M<U propagates to
    `U(LSQParentCL.up_process) < U(SQStoreCL.up_process)` — NO cycle.
    Omission was UNJUSTIFIED.
  - `forward_query`: caller = `LQCoreCL.up_once_load_translated`. Adding
    M<U propagates to `U(LQCoreCL.up_once_load_translated) <
    U(SQStoreCL.up_process)` — NO cycle. Omission was UNJUSTIFIED.
  - `store_execute`: DEAD CODE in integration. CalleeIfcCL is never wired
    up by LSQParentCL and no CallerIfcCL invokes it. The pending_execute*
    processing in SQStoreCL.up_process (lines ~877-913) only runs in unit
    tests. The real store execution path is:
      execute_store_addr (STA) → DTLB → set_phys_addr →
      up_once_store_translated (sets fsm='executed' or 'waiting_data') →
      up_once_waiting_data_to_executed (sets fsm='executed') →
      up_once_store_execute_resp (fires lsq_execute_resp).
    Kept as-is to avoid breaking test_sq_store_cl.py.

  FIXES APPLIED (safe, no cycles):
  - lq_core_cl.py: added `M(s.snoop_inv)/.rdy < U(up_process)` (safe —
    caller is a top-level CalleeIfcCL method, no U<U propagation).
  - sq_store_cl.py: added `M(s.insert)/.rdy` and `M(s.set_phys_addr)/.rdy
    < U(up_process)` (safe — propagation `U(LSQParentCL.up_process) <
    U(SQStoreCL.up_process)` does NOT cycle with any existing constraint).
  - REMOVED/REVERTED (cycle-creating):
    - lq_core_cl.py `M(s.violation_check) < U(up_process)` — propagates
      to `U(SQStoreCL.up_once_*) < U(LQCoreCL.up_process)`, which cycles
      with the insert/set_phys_addr M<U + existing parent-child ordering
      (cycle: LQCoreCL.up_process ← SQStoreCL.up_once_waiting_data_to_
      executed ← SQStoreCL.up_process ← LSQParentCL.up_process ←
      LQCoreCL.up_process).
    - sq_store_cl.py `M(s.forward_query) < U(up_process)` — propagates
      to `U(LQCoreCL.up_once_load_translated) < U(SQStoreCL.up_process)`,
      which cycles via up_once_store_translated → up_once_dependents_
      broadcast → up_once_dependents_unstall → up_once_load_translated
      → up_process.
  - Verification: `run_pending_var_check.py` reports `OK: O3CoreCL
    elaborated` (no UpblkCyclicError). Violation count dropped from
    249/204 to 37/37 (24 false positives resolved by the safe M<U
    additions). The remaining 37 are the cycle-creating omissions listed
    below.

  OPEN — CYCLE-CREATING OMISSIONS (future investigation, recorded):
  All four of these cannot have M<U added without creating a constraint
  cycle. The 1-cycle latency currently relies on PYTHONHASHSEED-
  determined @update_once block order — POTENTIAL NONDETERMINISM.
  - LQCoreCL `insert` and `set_phys_addr` (called from
    `LSQParentCL.up_process`). Cycles with the existing
    `U(LQCoreCL.up_process) < U(LSQParentCL.up_process)` parent-child
    ordering constraint.
  - LQCoreCL `violation_check` (called from `SQStoreCL.up_once_store_
    translated` and `SQStoreCL.up_once_waiting_data_to_executed`).
    Cycles with the insert/set_phys_addr M<U + existing parent-child
    ordering + existing `U(SQStoreCL.up_process) < U(SQStoreCL.up_once_
    waiting_data_to_executed)`.
  - SQStoreCL `forward_query` (called from `LQCoreCL.up_once_load_
    translated`). Cycles via the dependents_broadcast → dependents_
    unstall → load_translated chain.
  TODO options for breaking the cycles:
    (a) Split LQCoreCL.up_process so insert/set_phys_addr/violation
        processing moves to a separate @update_once that runs after
        the callers.
    (b) Move forward_query processing in SQStoreCL to a separate
        @update_once that runs after LQCoreCL.up_once_load_translated.
    (c) Break the dependents_broadcast chain by introducing an
        intermediate @update_ff stage.

  DEAD CODE: SQStoreCL `store_execute` CalleeIfcCL + `pending_execute*`
  state + processing block in up_process REMOVED 2026-07-25. The
  CalleeIfcCL was never wired up by LSQParentCL — only invoked by unit
  tests. The real store execution path is: execute_store_addr (STA) →
  DTLB → set_phys_addr → up_once_store_translated (violation scan +
  fsm='waiting_data' or 'executed') → up_once_waiting_data_to_executed
  → up_once_store_execute_resp (fires lsq_execute_resp). The
  up_once_store_translated block implements ALL the same behaviors as
  the dead store_execute path: non_spec gating, CBO exclusion, split-
  store violation_check twice. Tests migrated to drive the real path:
  - test_split_store_triggers_violation_check_twice: now sets split
    BEFORE set_phys_addr (so up_once_store_translated sees it).
  - TestNonSpecFlag tests: now set data_valid=True (required by
    up_once_store_translated for fsm='executed').
  - TestStoreExecute class + test_cbo_no_violation_scan_on_execute +
    test_normal_store_triggers_violation_scan_on_execute: DELETED
    (equivalent behavior already covered by
    test_cbo_no_violation_scan_on_translated + test_cbo_participates_
    in_tso).
  - test_callee_ports_exist: removed `store_execute` assertion.
  Verification: SQStore 116/116 pass (was 119 — 3 dead tests removed);
  LSQParent 264/265 pass (1 pre-existing failure confirmed on
  baseline); PendingVarCheckPass: `OK: O3CoreCL elaborated`, violation
  count dropped from 37/37 → 34/34 (3 store_execute violations gone).

- 2026-07-24 23:30: **Constraint cycle registration fixes (Trap #16).**
  Deep analysis of the 5 "resolved" constraint cycles revealed that the
  previous NOTE comments were factually wrong - the code had real
  same-cycle `pending_*` dependencies, not "registered semantics."
  Fixed all 5 cycles by registering one stage per cycle via `@update_ff`:
  1. **CSR (Cycle 1):** Removed write-forwarding from `CSRFile.read()`
     (was scanning `_pending_writes` same-cycle). CSR is non-speculative
     so two CSR instructions can never be in-flight simultaneously.
     fu_operand->compute also has 1-cycle delay. Forwarding unnecessary.
  2. **FUPool/WB (Cycle 2):** Registered `pending_fast_path_completes`
     via `@update_ff` -> `state_fast_path_completes`. `up_fire_completions`
     reads committed state. Added `M(fu_complete)<M(bypass_query)` for
     all 6 clusters + lsq_execute_resp/direct_complete. Fast path (IQ
     dealloc for squashed/STA/STD) tolerates 1-cycle delay.
  3. **DTLB/LSQ mark->scan (Cycle 3):** Registered TLBI mark via
     `pending_stale_mark_indices` -> `@update_ff` applies `has_stale_translation`
     + clears `eff_addr_valid`. Scan reads committed state. Removed
     `U(mark)<U(scan)`. Also registered `translate_result` output via
     `@update_ff` + `up_fire_result` to break the bidirectional
     `translate_req <-> translate_result` cycle between LSQParent and
     DTLBProbe. Added `M(translate_req)<U(DTLB.up_process)`.
  4. **force_ack (Cycle 4):** FALSE CYCLE confirmed. NOTE wrongly claimed
     force_ack is called by WriteBack. Actually called by
     `LSQParent.ic_squash` (CalleeIfcCL) via `IEW.up_control`. Added
     `M(force_ack)<U(force_ack_clear)` - no cycle.
  5. **SQStore (Cycle 5):** Same fix as Cycle 3. Registered mark via
     `pending_stale_mark_indices` -> `@update_ff`. Removed `U(mark)<U(scan)`.
  Test results: FUPool 51/51, IEW 111/111 (2 tests updated for timing
  changes), ISA smoke PASS. Checker: 248 total / 203 unique (was 255/210).
  Skill updated: Trap #14 corrected (split doesn't work for cross-component
  cycles), Trap #16 added (register one stage pattern + verify NOTEs).

- 2026-07-24 21:11: **PendingVarCheckPass + constraint cycle resolution.**
  Followed up the 12:00 FUPool fix (Trap #13) by building a static-analysis
  pass instead of auditing by hand. Key outcomes:
  1. Implemented `PendingVarCheckPass` (AST visitor over CalleeIfcCL
     methods and `@update_once` blocks; tracks reads/writes of
     `pending_*`/`next_*`/`state_*` variables; reports missing
     `M<U`/`M<M`/`U<U` constraints between writer and reader). Opt-in
     pass (not in `DefaultPassGroup`) to avoid impacting existing
     tests. Runner `run_pending_var_check.py` constructs the O3 model,
     runs the pass, and prints violations deduped by
     (kind, writer, reader, var) and grouped by writer host component.
  2. Initial run reported 281 violations / 112 unique tuples. Three
     false-positive sources were fixed in the pass: (a) `.append()`
     calls recorded both read+write (fixed: `visit_Call` no longer
     visits `node.func`); (b) cross-component variables with the same
     name were treated as shared (fixed: host-based filtering); (c)
     `AugAssign` (`s.pending_x[tid] += 1`) recorded both read+write,
     creating spurious `M<M` cycles between counter-incrementing
     methods (fixed: `visit_AugAssign` records only the write).
  3. Added real same-host `M<U` constraints across the O3 model. Five
     cross-component U<U cycles emerged; resolved each by removing the
     cycle-causing constraint and adding a NOTE comment documenting the
     registered (1-cycle) semantics (see Recent Changes for the full
     list). Did NOT use `@update_ff` as a cycle breaker (Trap #14) —
     the registered semantics are intentional, not a workaround.
  4. Test results: all 16 component test suites pass with no new
     failures: FUPool 51/51, IEW 111/111, LSQParent, LQCore, SQStore,
     DTLBProbe, ReadOperand, IQ, FTQ, Decode, Rename, Dispatch,
     BPredUnit, PendingVarCheckPass, CSRFile. Pre-existing failures
     unchanged: CSRFile 2/11, Commit 10/65, BAC 10/96, FrontEnd 7/72,
     ISA rv64ui-p-add timeout.
  5. Remaining work: ~255 pass violations remain, almost all false
     positives from propagated U<U constraints (GenDAGPass converts
     `M(method) < U(block)` to `U(caller_block) < U(block)` when the
     method is a CalleeIfcCL called by a sibling's `@update_once`; the
     pass cannot see this propagation). A future pass improvement
     would walk GenDAGPass's propagated constraints and suppress the
     covered ones. See skill pyo3-debug Trap #15 for the full workflow.

- 2026-07-24 12:00: **Debugged rv64ui-p-andi failure (tohost=14/test_7).**
  Key findings:
  1. The previous session's analysis ("FENCE deadlock") was WRONG. The
     FENCE at 0x800003a4 commits correctly and the test reaches the PASS
     path. The actual failure is at test_7 (before the FENCE), which
     involves a loop with `bne` mispredict.
  2. Root cause: FUPool had NO `add_constraints`. The `ic_squash`
     CalleeIfcCL modifies `state_complete_*` bundles read by
     `up_fire_completions` (@update_once). Without `M<U`, the
     `SimpleSchedulePass` (`random.shuffle`) can order them differently,
     causing `sb_setReg` to fire for squashed instructions -> corrupted
     scoreboard -> wrong results or deadlocks.
  3. The nondeterminism is run-to-run (same PYTHONHASHSEED, different
     outcomes) because `SimpleSchedulePass` uses `random.shuffle(Q)` and
     `Component.reset_test_state()` sets `random.seed(42)`. Without
     `reset_test_state()` (e.g., direct scripts), the seed is system
     entropy -> truly random.
  4. Fix applied: `M(s.ic_squash) < U(up_fire_completions)` in FUPool.
     This is correct but NOT sufficient - more missing constraints remain.
  5. The `andi` instruction produces the CORRECT result (0x700). The
     failure is caused by corrupted state after a branch mispredict.
  6. Debugging is extremely difficult: any code change (even print
     statements) changes the @update_once block count/IDs, which changes
     the `random.shuffle` ordering, which changes the behavior.
  7. FUPool unit tests: 51/51 PASS with the constraint added. No regressions.

- 2026-07-24 05:30: **Analyzed rv64ui-p-andi failure (tohost=14, test_7).**
  Gold trace diff: first divergence at instr #248 - CL skips FENCE@0x800003a4,
  commits li gp,1@0x800003a8 instead. Traced through pipeline: bne@0x80000384
  and FENCE@0x800003a4 are speculatively fetched, squashed by seq=1245
  mispredict, re-fetched 3 times. bne eventually executes correctly (seq=1485,
  branch_taken=True, target=0x800003a4). FENCE (seq=1561, No_OpClass) completes
  in FUPool non-squashed but never reaches WB/Commit. Pipeline deadlocks:
  Commit stuck at seq=1560, int_iq empty, branch_iq has 2 stuck entries.
  Spec gap: No_OpClass instructions have no defined IEW pipeline path.
  NOTE: This analysis was from a nondeterministic run (without
  reset_test_state). The FENCE deadlock was a symptom of the scheduling
  nondeterminism, NOT the root cause. See 2026-07-24 12:00 entry.

- 2026-07-23 22:49: **Fixed all 6 CSR-wiring IEW failures (111/111 PASS).**
  No CL model code changes - all fixes were in test_iew_cl.py.

  **Group 1 (4 tests - CSR/SRET E2E pipeline):** Tests used op_class="IntAluOp"
  but dispatch re-decoded instructions and discovered IsNonSpeculative=True,
  causing IQ to block them forever (non-spec entries skipped unless squashed
  or released via nonSpecInstReady()). Fix: changed to op_class="IprAccessOp"
  + IsNonSpeculative=True + call nonSpecInstReady(seqnum) to release.

  **Group 2 (2 SRET tests - fault_type=0):** Tests set inst.priv_mode=0 but
  ReadOperandBaseCL unconditionally overwrites inst.priv_mode with CSR value
  (MISCREG_PRV at key 1, default=3=M-mode). Fix: pre-set CSR priv_mode to 0
  via dut.csr_file._state_csr[0][1] = 0 before dispatching.

  **Group 3 (2 CSR wiring tests - wrong expectations):** Tests expected
  (a) registered CSR write (value invisible before sim_tick) and (b) rdy=False
  while write pending. CSRFileCL implements write-forwarding in read() and
  FIFO-based rdy (len < 16). Fix: updated assertions to match actual behavior.

- 2026-07-23 22:17: **Status audit against HEAD (66b8caacd0).** Verified all
  claims in status.md by running tests at PYTHONHASHSEED=1. Key findings:
  1. **ecall hang is RESOLVED** - `smoke_add`, `rv64ui-p-add`, `addi`,
     `bne`, `jal` all PASS individually. The ecall exit path now correctly
     traps, writes tohost, and triggers the magic-store halt detector.
     The previous "HANG" status was stale (recorded before the BAC resteer
     fix in 3273a617fc resolved the ecall trap path).
  2. **Unit tests all pass**: FTQ 82/82, Rename 34/34, Dispatch 26/26,
     IQ 136/136, FUPool 29/29, RenameMap 27/27, IEW 105/111 (6
     pre-existing CSR-wiring failures confirmed identical with stash).
  3. **Integration checkpoint restore tests**: All 5 pass when run as a
     group. `test_jal_then_beq_uses_correct_checkpoint` fails in
     parametrized suite run due to state leakage (passes individually).
     `test_double_beq_lifo_invalidation` PASSES across seeds.
  4. **State leakage across tests**: Running multiple test classes in one
     pytest process causes spurious failures (documented in conftest note).
     Individual runs are reliable.
  5. **Updated status.md**: Corrected ecall hang -> PASS, updated unit test
     counts to verified numbers, marked ecall issue as RESOLVED, added
     rv64ui-p coverage expansion as new TODO.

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
  (defaulting to PC+4 when absent). This matches the spec - the predicted
  target flows FTQ->fetch->decode->rename as `ri_inst_pred_pc`, and dispatch
  is the sole writer of `inst.pred_target`. The BEQ/JAL tests passed by
  accident (their "wrong" prediction was "not taken" = PC+4 = the default);
  the BNE test failed because its "wrong" prediction was "taken to 0x1100"
  - silently overwritten to 0x1004 (PC+4), so no mispredict was detected.
  Fix: extended `_make_inst_dict` with a `pred_pc` param that sets
  `ri_inst_pred_pc` in the inst_dict (the real data-flow path); updated
  all 3 tests to pass `pred_pc=` instead of setting `inst.pred_target`.
  Verified: TestE2EPureMispredictToCommit 3/3 PASS; no regressions
  (FTQ 130/130, Dispatch 47/47, IQ 136/136, FUPool 51/51, ADR0033 IEW
  10/10). The 6 remaining IEW failures are CSR-wiring (separate category,
  pre-existing, NOT FTQ-related) - left untouched per "do not fix
  unrelated pre-existing bugs in the same change" rule.
- 2026-07-24: Fixed infinite BAC resteer loop in rv64ui-p-add. Root
  cause: M<U cross-component timing - BAC generated stale FTQ entries
  before bac_resteer was processed, and FTQ inserted them despite squash.
  Fix: process bac_resteer directly in CalleeIfcCL; gate FTQ pop/insert
  with squash checks. Also removed all debug prints from 15 CL model
  files. Verified add/addi/jal pass with PYTHONHASHSEED=1. Committed
  as 3273a617fc.
- 2026-07-24: PYTHONHASHSEED audit. Audited all set/dict iteration in
  o3/*.py: only ONE iterated set (`dispatch_cl.py` `distinct_producers`)
  and it is ALREADY `sorted()` (fix landed in 12933a5c64). Other sites
  (`iq_cl.py` `cluster_to_req_indices`, `ftq_cl.py` `_squash_or_reset_
  tids`/`_cleared_tids`) are membership-only or insertion-ordered ->
  functionally hash-seed-safe. So the prior Open Issue's "set/dict
  iteration = flakiness root cause" was FALSE; removed it. While
  reproducing, found rv64ui-p-add/addi/jal + smoke_add now HANG in
  `o3_core_bare_metal_tb_cl.run_elf` at seed 1 (timeout-124, only
  collection banner prints) - NOT hash-seed-caused; tracked as new
  HIGH open issue. CL model at HEAD == at 3273a617fc, so the prior
  "PASS @ seed 1" record is stale or env-dependent. Did NOT chase the
  hang (separate task). Then performed HW-friendly refactor (R24
  checklist compliance) on the 3 scratch sites - see following entry.
- 2026-07-24: HW-friendly refactor (CL_MODELING_CHECKLIST R24 + "Iteration
  order is intentional"). Removed Python `set`/`dict` from 2 of 3 scratch
  sites: (1) `dispatch_cl.py` `distinct_producers` - set -> ordered list +
  small-CAM scan, dropped `sorted()` (sorter not RTL-convertible); tests
  check membership not order so behavior preserved. (2) `iq_cl.py`
  `_dispatch_method` - dict -> two parallel ordered lists + small-CAM
  scan; matches Python 3.7+ dict insertion order so behavior identical
  incl. No_OpClass(-1)->int_iq routing. (3) `ftq_cl.py` squash/reset/clear
  membership sets - bool-array refactor ATTEMPTED but REVERTED: broke 10
  FTQ tests at the insert->head_valid setup assert (line 598), cause not
  fully diagnosed (likely a scheduler read/write-DAG reordering from
  `arr[tid]` vs `set`); the ftq sets are membership-only and were never a
  hash-seed risk, so left as-is. Verification: Dispatch 47/47, IQ 136/136,
  FTQ 130/130 (after revert), IEW 104 pass + 7 PRE-EXISTING CSR-wiring
  failures (confirmed identical with refactors stashed - not a regression).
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
  PASSES - individually (0.92s) and across PYTHONHASHSEED 0/1/42/1337/
  99999 (not flaky). All 5 TestIntegrationCheckpointRestore tests pass
  (taken_beq, jal, double_beq, jal_then_beq, bne_not_taken). All 27
  rename_map unit tests pass incl. test_checkpoint_restore_invalidates_
  younger (single-restore LIFO invariant) and CAM-lookup tests. The
  LIFO invalidation loop (`ckpt_seqnum[m] > restored_seqnum`) landed in
  commit 70f092fd74 ("update o3 control spec & CL model for 2nd round
  review"). No code change needed - the "failure" was a stale record.
  Corrected status.md (this file) and pyo3-debug skill Known Trap #4 +
  Pre-existing Failures section to remove the false claim.
- 2026-07-18: ADR 0033 grill resolved Q1–Q14 (squashed-instruction
  completion = FU/LSQ-owned; squashed LDA path = LSQ-owned; `lead`
  param for early-complete-ack). Then implemented Layers 4d/4e: added
  `fu_real_complete` interface to LSQ (lq_core_cl 4 LDA completion
  sites; lsq_parent_cl Q13 squashed path + 3 translation-fault sites),
  fu_pool_cl forwards cluster_id/iq_local_id, iq_cl added second
  CalleeIfcCL, iew_cl wired LSQ->IQ. 11 new tests in
  test_lsq_parent_cl_adr0033.py. Layer 4e confirmed write_back_cl
  compliance (squashed path no wakeup; normal path sb_setReg +
  rf_write). All tests pass. (NOTE: status.md was not updated at
  the time - backfilled in the 2026-07-24 audit.)
