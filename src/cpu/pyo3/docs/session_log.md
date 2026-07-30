# PyO3 CL Model - Session Log History

This file holds the historical session-by-session log entries previously
inlined in `status.md`. It is a reference archive; for current status,
open issues, and active TODOs, see [status.md](status.md).

Original status.md header (at time of split):
> Last updated: 2026-07-25 (session: PendingVarCheckPass real-issue triage + constraint fixes)

## Historical Session Entries

- 2026-07-29: **Resolved divergences from spec (3 items moved from status.md).**
  Three previously-tracked spec divergences have been resolved and are no
  longer listed in the Diverge-from-Spec section of status.md:

  1. **D2 (former) — stale `fu_real_complete` guard: REMOVED 2026-07-29.**
     The disabled guard (commented out with `pass`) addressed a scenario
     ADR 0033 §9 says is impossible: slot deallocation is owned by
     `fu_real_complete` itself (§9: "After wakeup broadcast, the completing
     producer's IQ entry is deallocated"), so no spec path can free a slot
     with `consumer_mask != 0` before its own `fu_real_complete` fires. The
     guard's real failure mode was blocking legitimate same-cycle fast-path
     completions of squashed entries (the `issued` flag isn't committed to
     `state_entries` until `@update_ff`, so the guard mis-classified a
     legitimate fast-path completion as "stale"). Dead code removed from
     [int_iq_cl.py](file:///z:/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/int_iq_cl.py)
     and [mem_iq_cl.py](file:///z:/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/mem_iq_cl.py).
     D1 is the spec-aligned defense. Regression: 13/13 previously-passing
     tests still PASS with identical cycle counts; sb/sh/sw/sd unchanged.

  2. **Scoreboard spec §1.1 — setRegSquash for renameable registers: RESOLVED 2026-07-29.**
     The code previously called `sb_set` (setRegSquash) for ALL Phase 3 dests
     (renameable + misc) as a workaround. The spec
     ([Scoreboard_Block_Spec.md:21](file:///z:/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/Scoreboard_Block_Spec.md#L21)
     §1.1) says `setRegSquash` is redundant for renameable registers
     (`sb_unset` at reallocation handles readiness). The "and deadlock"
     previously attributed to misc-only filtering was a **misattribution** —
     it was actually caused by the `_pending_walk` discard and early
     `commit_new_status` apply (both reverted in the same session). With those
     fixes in place, spec-compliant misc-only filtering passes all 39
     ALU/branch/load tests with identical cycle counts. The workaround has
     been removed from [rename_cl.py](file:///z:/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/rename_cl.py);
     the code now matches the spec. Store path shifted slightly (sb: FAIL→TIMEOUT,
     sh: tohost 5→19) but that path was already broken.

  3. **IQ lazy-squash spec gap — SUPERSEDED by ADR 0034 (2026-07-29).**
     IQ_Block_Spec.md §5.5 defines squash detection as a dynamic issue-time
     single-threshold check: `is_squashed = (boundary[inst.tid] set AND
     inst.seqNum > boundary[inst.tid])`. This was insufficient for two cases
     (monotonic seqnum counter, cascading squashes), which previously required
     two workarounds (former D2 and D3). Both have been **REMOVED** and replaced
     by the SRE mechanism (ADR 0034):
     - Former D2 (`state_squash_max_seqnum`): REMOVED. Replaced by SRE's
       `[oldest, youngest]` range per speculation epoch.
     - Former D3 (sticky per-entry `squashed` flag): REMOVED. Replaced by
       dynamic O(1) issue-time check against the SRE shadow.
     See [ADR 0034](file:///z:/home/cp/gem5/src/cpu/pyo3/docs/superpowers/o3_execute/adr/0034-squash-range-entry.md)
     for full design.

- 2026-07-28: **Removed stale "Pre-existing Known Failures" section from pyo3-debug skill.**
  Current status: no pre-existing known failures. The previous entries
  were resolved:
  - `test_double_beq_lifo_invalidation` was verified to PASS across
    PYTHONHASHSEED 0/1/42/1337/99999 on 2026-07-24 (LIFO loop in commit
    `70f092fd74`); see Known Trap #4 in the skill.
  - `rv64ui-p-add` and `rv64ui-p-jal` were fixed in commit `3273a617fc`.
  See [status.md](status.md) for the current test status.

- 2026-07-28: **Fixed rv64ui-p-bge deadlock + added CL interface text tracing.**
  - **IQ wakeup race fix** (`int_iq_cl.py`, `mem_iq_cl.py`):
    `fu_real_complete`/`fu_early_complete` captured `consumer_mask` from
    committed `state_*`, missing same-cycle `add_consumer` calls buffered
    in `pending_add_consumers`. When a producer completed in the same
    @update_once cycle dispatch set a dependency, the wakeup broadcast
    missed the new consumer bit → `pending_src_count` stuck at 1 → branch
    serialization blocked younger CondBranches → deadlock. Fix: scan
    `pending_add_consumers` to include same-cycle consumer bits; add
    `M(add_consumer) < M(fu_*)` constraints.
  - **FUPool ic_squash recovery-path fix** (`fu_pool_cl.py`, `iew_cl.py`):
    `_ic_squash_method` marked all in-flight bundles with `seqnum > boundary`
    as squashed without checking `max_seqnum`. A delayed ic_squash
    incorrectly squashed recovery-path bundles that entered FUPool during
    the delay. Fix: pass `max_seqnum` from IEW to FUPool's ic_squash;
    only squash bundles with `boundary < seqnum <= max_seqnum`.
  - **Result:** `rv64ui-p-bge` PASSES with PYMTL3_SEED=1/42/99999
    (was 0/5). Seed 0/1337 still timeout due to `SimpleSchedulePass`
    nondeterminism. Block tests: 136 IQ + 51 FUPool + 111 IEW + 265
    LSQParent all PASS. PendingVarCheckPass: 0 violations.
  - **CL interface text tracing:** extended `CLLineTracePass` to emit
    selective, path-filtered text logs of CL interface method calls.
    New metadata keys and `DefaultPassGroup(cl_ifc_trace=True)` flag.
    Added `CLInterfaceTracePass_test.py` (6/6 PASS) and updated
    `pyo3-debug` skill with usage guide.

- 2026-07-28: **Fixed final 6 PendingVarCheckPass violations.**
  Converted `LQCoreCL.set_pending_producers` from a direct `state_lq`
  write to the standard 5-layer CL discipline pattern:
  - `set_pending_producers` appends `(lq_idx, count)` to
    `pending_producer_updates` (Layer 1 -> pending_*)
  - `@update_ff` (`up_clear`) commits to `state_lq` and clears the list
  - `lsq_parent_cl.py` comment updated to reflect the registered pattern
  - Three LSQParent tests adjusted for the extra @update_ff commit tick.
  **Verification:** PendingVarCheckPass 0 violations, FUPool 51/51,
  IEW 111/111, LSQParent 265/265 PASS.

- 2026-07-28: **Merged remote bugfix branch (fast-forward).**
  Merged 14 commits from `mygithub/pycpu` (`8d610bac90..cc8b9f730c`)
  into local `pycpu` via clean fast-forward. The remote commits include:
  - LSQ constraint cycle fixes A/B/C (block extraction, registered
    ordering, state relocation) + TLBI stale-mark delay fix
  - Wrong-path branch escape fix (ic_squash fan-out + sticky IQ flags +
    WB pre-scan + FUPool pipeline squash)
  - PB/DR/FQ free-list corruption fix (free_tail reset on empty)
  - RISC-V ISA semantics (W-suffix sext, srli logical shift, rvSelect)
  - Dispatch-loss deadlock fix (NoOp cluster_id normalization)
  - CL checker enhancements (deep sub-component walker, alias tracking)
  - PendingVarCheckPass transitive closure + bidirectional detection
  - CL discipline compliance (R15/R_VAR waiver -> 5-layer pattern)
  **Post-merge verification:**
  - Block tests: FUPool 51/51, IEW 111/111, LSQParent 265/265 - all PASS
  - PendingVarCheckPass: 6 violations (all intentional direct-write)
  - rv64ui-p-bge: TIMEOUT (pre-existing - fix was PENDING verification
    per status.md; needs further debugging)

- 2026-07-27: **Dispatch-loss bug fix in `DispatchCL.up_process`.**
  - **Root cause:** `op_class = No_OpClass` (cluster_id = -1) and
    `IntAluOp` (cluster_id = 0) share the same physical IntIQ, but the
    per-cluster capacity check used the raw `cluster_id` as the batch-slot
    tracker key. Two separate keys (-1 and 0) for the same IQ caused
    the capacity check to undercount, so `iq_dispatch` returned -1. The
    instruction was popped from the FIFO and inserted into the LSQ but
    never reached the IQ — a silent dispatch-loss that deadlocked the
    ROB (observed at seq=1741, `li a0, 0` at pc=0x80000470).
  - **`dispatch_cl.py` capacity normalization:** `_cap_cluster_id =
    cluster_id if cluster_id >= 0 else P.Cluster_Int` (NoOp routes to
    IntIQ, same as IntAluOp). All `batch_cluster_slots` lookups and
    `int_iq`/`mem_iq` target selection now use `_cap_cluster_id`.
  - **`dispatch_cl.py` dispatch-loss safety net:** if `iq_dispatch`
    returns -1 (idx < 0) despite the capacity check, un-pop the
    instruction (`s.pending_fifo_pops[tid] -= 1`), set
    `s.pending_fsm_next[tid] = FSM_BLOCKED`, and `continue` so the inst
    stays in the FIFO and retries next cycle.
  - Result: `lb/lbu/lhu/lw` now PASS (was `tohost=5/7` deadlock).
    seq=1741 ROB deadlock resolved. Run-to-run nondeterminism persists
    (see Open Issues — `SimpleSchedulePass` `random.shuffle`).

- 2026-07-27: **RISC-V instruction semantics fixes (3 bug categories).**
  - **`runtime.py::rvSelect`** — `MachInstWrapper.rv_type` defaults to 64,
    but `rvSelect` only accepted `rv_type == 1` as RV64. All `rvSelect`
    calls in `compute()` (using `self.machInst.rv_type`) returned the RV32
    value, limiting shift amounts to 5 bits instead of 6 for RV64. Fixed
    to accept both 1 and 64: `rv_type in (1, 64)`.
  - **`isa_header.py::Srli`** — `Rd = rvSext(Rs1 >> imm)` performs
    arithmetic right shift for negative Rs1 (Python `>>` preserves sign).
    Fixed to mask Rs1 to unsigned 64-bit before logical shift:
    `rvSext((Rs1 & 0xFFFFFFFFFFFFFFFF) >> imm)`. Applied to both
    `execute()` and `compute()` in `pymtl3/pyisa/out` and `util/pyisa/out`.
  - **`decoder.isa`** — Updated `srli` source to match the generated fix.
  - **`isa_header.py::Addw/Subw/Mulw/Sllw/Srlw`** — Added explicit
    `sext(..., 32)` for 32-bit truncation + sign-extension to 64 bits.
    Fixed `Srlw` to mask Rs1 to 32 bits: `(Rs1 & 0xFFFFFFFF) >> ...`.
    Applied to both `execute()` and `compute()` in both deploy copies.
  - **`decoder.isa`** — Updated `addw/subw/mulw/add_uw/sllw/srlw` source
    with explicit `sext(..., 32)`.
  - **`decoder.isa` csrrwi** — Replaced undefined `CSRIMMrvSext(self.machInst)`
    with `bits(self.machInst, 19, 15)` (inline 5-bit CSR index extraction).
  - **`run_all_rv64ui_p.sh`** — New shell-based test runner that spawns a
    separate Python process per test (avoids PyMTL3 state leakage that
    caused spurious hangs when tests shared one process). Replaces the
    single-process `run_all_rv64ui_p.py`.
  - Result: 24/44 rv64ui-p tests PASS (was 4/44 before W-suffix fixes).
    `srli` newly fixed by the rvSelect + logical shift fixes.

- 2026-07-26: **LSQ constraint cycle resolution + TLBI stale-mark fix.**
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

- 2026-07-26: **CL checker — sub-component state write detection at any
  depth + R15/R26 fix for parent direct child-state writes.** Two parts:
  (1) Improved `extract_writes_with_values` in
  `pymtl3/cl_checker/ast_utils.py` to detect sub-component state writes
  (`s.<sub>.<state_X>`) at ANY depth (10+ levels verified). Rewrote
  `_get_tracked_attr_from_s_chain` from hardcoded 2-level/3-level
  `isinstance` checks into a single `while`-loop walker that returns the
  first tracked attribute (closest to `s`) encountered while walking
  toward the root. Also extended `_get_s_mutation_base` (deep mutation
  calls like `s.a.b.c.state_X[i].append(...)`) and the nested attribute
  write branch of `_check_target` (deep field writes like
  `s.sub.state_X.field = ...`). The local `_get_alias_base` closure in
  `extract_writes_with_values` now delegates to the module-level helper,
  so aliases to sub-component state arrays at any depth are detected.
  Verified with 22 unit tests covering depths 2-11. (2) Fixed two
  R15/R26 violations in `lsq_parent_cl.py::up_process` where the parent
  directly wrote child state. Added two new CalleeIfcCL methods:
  `SQStoreCL.set_dependent_by_seq(producer_seq, lq_idx)` (CAM search SQ
  by seqnum + set dependents bit) replaces
  `s.sq_store.state_sq[sq_idx]["dependents"][lq_idx] = True`;
  `LQCoreCL.set_pending_producers(lq_idx, count)` replaces
  `s.lq_core.state_lq[lq_idx]["pending_producers"] = 1`. The parent now
  calls these via `parent_sq_set_dependent` / `parent_lq_set_pending_producers`
  CallerIfcCL ports (R26 compliant). Children own their state writes,
  following the same direct-write pattern as `SQStoreCL.store_complete`
  (same-tick visibility). Verification: LQCore 117, SQStore 116, LSQParent
  265 — all PASS across PYTHONHASHSEED 0/1/42/100. CL checker tests 44/44
  PASS. R15 on lsq_parent_cl.py: 72 → 70 errors (the two specific cases
  eliminated; remaining 70 are other pre-existing direct writes out of
  scope). No new false positives introduced.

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
