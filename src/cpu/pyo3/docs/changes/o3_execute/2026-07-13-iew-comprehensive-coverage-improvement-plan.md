# IEW Comprehensive Test Coverage Improvement Plan (v2)

> **Date:** 2026-07-13 (v2: 2026-07-13 grilling session)
> **Scope:** IEW parent CL (`o3/iew_cl.py`) and the IEW block-level test suite (`o3-block-tests/IEW/test_iew_cl.py`)
> **Predecessor:** [`2026-07-13-iew-e2e-coverage-improvement-plan.md`](2026-07-13-iew-e2e-coverage-improvement-plan.md) — closed external-input/output signal coverage and pure-E2E conversion of 5 gray-box tests
> **Source of truth for spec:** [`block_spec_cl/IEW_Block_Spec.md`](../../block_spec_cl/IEW_Block_Spec.md), [`block_spec_cl/IEWControl_Block_Spec.md`](../../block_spec_cl/IEWControl_Block_Spec.md) (partially STALE — see ADR 0032), [`block_spec_cl/WriteBack_Block_Spec.md`](../../block_spec_cl/WriteBack_Block_Spec.md), [`block_spec_cl/FUPool_Block_Spec.md`](../../block_spec_cl/FUPool_Block_Spec.md), [`block_spec_cl/LSQ_Block_Spec.md`](../../block_spec_cl/LSQ_Block_Spec.md), [`block_spec_cl/ReadOperand_Block_Spec.md`](../../block_spec_cl/ReadOperand_Block_Spec.md), [`block_spec_cl/IQ_Block_Spec.md`](../../block_spec_cl/IQ_Block_Spec.md), [`block_spec_cl/Dispatch_Block_Spec.md`](../../block_spec_cl/Dispatch_Block_Spec.md)
> **Source of truth for implementation:** [`o3/iew_cl.py`](../../pymtl3/o3/iew_cl.py)
> **Source of truth for tests:** [`o3-block-tests/IEW/test_iew_cl.py`](../../pymtl3/o3-block-tests/IEW/test_iew_cl.py) — 73 passing tests (predecessor plan baseline)

---

## 1. Executive Summary

This plan is a **comprehensive** audit of the IEW parent CL coverage: interface-level (signals actually wired or missing in `iew_cl.py`) and functional-level (spec behaviors with no test). It is distinct from the predecessor plan, which closed the external-input/output signal coverage gap and converted gray-box tests to pure E2E.

### v2 Changes (from grilling session 2026-07-13)

The original plan (v1) identified 4 wiring gaps (W1–W4) and 12 functional gaps (F1–F12). The grilling session resolved several misassessments:

| v1 Gap | v1 Classification | v2 Classification | Resolution |
|--------|-------------------|-------------------|------------|
| **W1** (`ro_inst_executed`) | Wiring gap | **Dead producer** | ADR 0025 eliminated it; consumers (WriteBack) correctly don't consume. Producers (FUPool, LSQ) still fire it as dead CallerIfcCL outputs. **Remove the dead producers.** |
| **W2** (`fu_or_lsq_done_idx`) | Wiring gap | **Dead producer** | ADR 0028 eliminated it; consumers (IQ) correctly don't consume. Producers (FUPool, LSQ) still fire it. **Remove the dead producers.** |
| **W3** (drain) | Wiring gap | **Implementation gap** | Full implementation in IEWCL: `stalls_drain` CalleeIfcCL input + 6 `ic_drain` CallerIfcCL outputs + `drain_complete` CalleeIfcCL. No o3_core wiring (separate task). |
| **W4** (backward bus) | Wiring gap | **Implementation gap** | Fan-in CallerIfcCL pattern: sub-blocks fire `bc_contribution` outputs, IEWCL aggregates into single `BackwardCtrlBus`, fires `backward_ctrl_out` every cycle. |
| **F8** (SC failure) | Blocked on wiring | **Testable now** | LSQ-owns-re-execution (ADR 0020/0024) eliminated `ic_sc_complete`/`ic_sc_fault`. SC failure handled in SQStoreCL — testable via `lsq_dcache_store_pa_req` (must NOT fire). |
| **F11** (strictly-ordered load) | Blocked on wiring | **Testable now** | LSQ-owns-re-execution eliminated `ic_retry`. Strictly-ordered replay is internal to LSQ — testable via `commit_stores` (commit-head) + `lsq_dcache_load_pa_req`. |
| **F12** (cache_unblocked) | Blocked on wiring | **Testable now** | LSQ-owns-re-execution eliminated `ic_retry`. Retry release is internal to LSQ — testable via `dcache_resp` with `failure_type=Block` + `snoop_inv`. |

### Final metrics (actual)

- 73 existing tests + 23 new tests = **96 tests** (IEW test suite)
- 2 implementation gaps closed: **W3 drain** (Phase 2), **W4 backward bus** (Phase 3)
- **10 functional tests** written: F1–F5, F7–F11 (F6 covered by Phase 2 E2E tests; F12 skipped — `cache_unblocked` not implemented, `dcache_resp` lacks `failure_type` parameter)
- **1 dead producer gap documented** (W1/W2 — deferred: removing `ro_inst_executed`/`fu_or_lsq_done_idx` would break ~50+ LSQParent tests)
- **1 ADR created** (ADR 0032: IEWControl merged into IEWCL)
- **4 implementation gaps discovered and documented**:
  - LQ insert overwrite bug (LSQ parent re-calls LQCoreCL.insert before commit, overwriting `pending_insert_processed`)
  - AMO LQ+SQ pair gap (Dispatch only creates SQ entry, not LQ entry per ADR 0024 D3)
  - Strictly-ordered load gap (Dispatch doesn't pass `strictly_ordered` to `insert_load`)
  - cache_unblocked not implemented (no `failure_type` on `dcache_resp`)

---

## 2. Methodology

### 2.1 Coverage Bar

A test qualifies as **pure E2E** if:
- It drives the IEW parent only through `CalleeIfcCL` inputs on `dut` (e.g., `dut.rename_to_iew(...)`, `dut.commit_stores(...)`, `dut.snoop_inv(...)`, `dut.stalls_drain(...)`)
- It observes only through `CallerIfcCL` outputs on `dut` (e.g., captures `dut.iew_to_commit.method`, `dut.wb_rf_write[i][w].method`, `dut.backward_ctrl_out.method`) or queryable `CalleeIfcCL` outputs (e.g., `dut.drain_complete.method()`)
- It does NOT call sub-block methods directly
- It does NOT mutate internal state fields mid-test (one-time initial state setup is OK)

A test is **gray-box at sub-block level** if it mocks a sub-block `CallerIfcCL` output that the parent does NOT wire (valid as gap-closer for missing wiring, flagged as gray-box).

A test is **structural** if it checks static wiring (port identity, `//=` connection existence) without simulation.

### 2.2 CL Modification Policy

When modifying CL models, use the `pymtl3-modeling` skill. Watch for pitfalls documented in [`pymtl3/o3/.trae/skills/pymtl3-modeling/CL_TEST_DEBUG_PITFALLS.md`](../../../.trae/skills/pymtl3-modeling/CL_TEST_DEBUG_PITFALLS.md). All CL code must comply with `cl_checker` rules — waivers for rules other than R30 require explicit user permission. Use `# cl_check: allow=R30` (with equals sign) for R30 waivers scoped to R30 only.

---

## 3. Coverage Gaps

### 3.1 Dead Producers (Phase 1 — Remove)

These were classified as wiring gaps in v1 but are actually **dead producers** — the consumers were correctly removed per ADR 0025/0028, but the producers still fire the signals into no-op mocks.

| # | Signal | Producer(s) | Consumer (removed per ADR) | Action |
|---|--------|-------------|---------------------------|--------|
| **W1** | `ro_inst_executed` | `fu_pool_cl.py` lines 757/775/782/789/796/802; `lsq_parent_cl.py` lines 209/991/1008/1094/1375/1393 | WriteBack (ADR 0025: completion arrival IS the executed signal) | Remove `CallerIfcCL` declarations + `s.ro_inst_executed(...)` calls from FUPool + LSQ; remove conftest mocks |
| **W2** | `fu_or_lsq_done_idx` | `fu_pool_cl.py` line 757 etc.; `lsq_parent_cl.py` line 205 etc. | IQ (ADR 0028: IQ entry freed at issue time, no instList release needed) | Remove `CallerIfcCL` declarations + `s.fu_or_lsq_done_idx(...)` calls from FUPool + LSQ; remove conftest mocks |

### 3.2 Implementation Gaps (Phase 2 + Phase 3 — Implement)

These are real implementation gaps: the spec requires the functionality, but `IEWCL.construct` does not implement it.

| # | Gap | Spec ref | Implementation |
|---|-----|----------|----------------|
| **W3** | Drain coordination | `IEWControl_Block_Spec.md` §1.3 (`ic_drain`), §1.5/1.5b (drain-status queries), §1.8 (`stalls_drain`), §3.4 (drain coordination) | `stalls_drain` CalleeIfcCL input + 6 `ic_drain` CallerIfcCL outputs + `drain_complete` CalleeIfcCL (full aggregation per §3.4) |
| **W4** | Backward bus aggregation | `IEWControl_Block_Spec.md` §1.7/1.7b, §3.9 | Fan-in CallerIfcCL pattern: 3 sub-block `bc_contribution` outputs + IEWCL CalleeIfcCL inputs + `backward_ctrl_out` CallerIfcCL |

### 3.3 Functional Gaps (Phase 4 — Test)

These are spec-required behaviors that ARE wired through IEWCL but no test exercises them at the parent E2E level. **All are testable now** — none are blocked on Phase 2/3 wiring.

| # | Gap | Spec ref | Why it matters |
|---|-----|----------|----------------|
| **F1** | Multi-instruction interaction | §2.1–2.4 | No test issues 2+ dependent instructions through the full pipeline. Wakes, CAM matches, scoreboard interactions, ordering across WritePorts all untested in combination. |
| **F2** | Squash-during-execute | §2.5, §3.1 | No test fires `bc_iew_squash` while an FU pipeline is mid-compute. FUPool lazy-squash + LSQ.squash + WriteBack filter + ReadOperand squash interaction untested. |
| **F3** | Pipeline hazards (WAW, RAW, WAR, structural) | §2.4 canonical ordering | No test verifies WAW ordering through WriteBack's pending WB queue, RAW bypass through scoreboard, or structural hazards on FU contention. |
| **F4** | Multi-thread concurrent flows | §1.3 (`MaxThreads`), §3.1 per-thread squash | Only 2 tests use `cfg_max_threads=2`. No test runs 2 threads concurrently with interleaved dispatch/issue/execute. |
| **F5** | Fault path completeness | `WriteBack_Block_Spec.md` §3.5 | Existing tests cover one fault type. Missing: misaligned EA, divide by zero — each has distinct `fault_type` encodings. |
| **F6** | Drain behavior | §3.2, `IEWControl_Block_Spec.md` §3.4 | Covered by Phase 2 E2E tests. |
| **F7** | Backpressure/stall | §2.2 (issue flow), `IQ_Block_Spec.md` §4.4 | No test drives IQ full, LSQ full, or FU-alloc fail through the parent. |
| **F8** | SC failure path | `LSQ_Block_Spec.md` §3.9 | `TestE2EPureSCPath` covers SC success. Missing: SC failure (reservation cleared → SQStoreCL fast-completes without D-Cache write → `lsq_dcache_store_pa_req` must NOT fire). |
| **F9** | AMO operations | `LSQ_Block_Spec.md` §3.9, `IEW_Block_Spec.md` §4.4 | No test drives any AMO op through the parent. AMO has LQ+SQ pair semantics, skips own SQ in `forward_query`, routes via async LSQ writeback. |
| **F10** | Memory violation priority over branch mispredict | `IEW_Block_Spec.md` §2.5; `IEWControl_Block_Spec.md` §3.2 | No test fires both same-cycle to verify memory violation wins (priority rule in `iew_cl.py` `up_mispredict`). |
| **F11** | Strictly-ordered load replay | §2.6, `IEWControl_Block_Spec.md` §3.5 (STALE) | No test drives a strictly-ordered load. LSQ-owns-re-execution: replay is internal to LSQ — testable via `commit_stores` (commit-head) + `lsq_dcache_load_pa_req`. |
| **F12** | `cache_unblocked` retry release | §2.6, `IEWControl_Block_Spec.md` §3.5 (STALE) | No test verifies `block`-type retry release. LSQ-owns-re-execution: retry release is internal to LSQ — testable via `dcache_resp` with `failure_type=Block` + `snoop_inv`. |

---

## 4. Implementation Plan

The plan is organized into 4 phases + 1 ADR. Phases 1–3 require CL changes; Phase 4 is test-only.

### Phase 1: Remove Dead Producers (W1 + W2)

**Priority:** HIGH — eliminates conftest mocks and aligns producers with ADR 0025/0028.

**Implementation:**
1. In `fu_pool_cl.py`: remove `s.fu_or_lsq_done_idx = CallerIfcCL(...)` declaration and all `s.fu_or_lsq_done_idx(...)` calls (lines 757/775/782/789/796/802). Remove `s.ro_inst_executed = CallerIfcCL(...)` declaration and all calls.
2. In `lsq_parent_cl.py`: remove `s.fu_or_lsq_done_idx = CallerIfcCL(...)` (line 205) and all calls (lines 991/1008/1094/1375/1393). Remove `s.ro_inst_executed = CallerIfcCL(...)` (line 209) and all calls.
3. In `o3-block-tests/IEW/conftest.py`: remove the 4 mock lines (`dut.fu_pool.fu_or_lsq_done_idx.method = ...`, `dut.lsq.fu_or_lsq_done_idx.method = ...`, `dut.lsq.ro_inst_executed.method = ...`).
4. Update specs: `FUPool_Block_Spec.md` §1.9 (remove `fu_or_lsq_done_idx`), `WriteBack_Block_Spec.md` §1.3 (remove `ro_inst_executed`), `LSQ_Block_Spec.md` (remove both from interface tables).

**Verification:**
- All 73 existing tests still pass (with mocks removed)
- `cl_checker` clean on `fu_pool_cl.py` and `lsq_parent_cl.py`

### Phase 2: Drain Implementation (W3)

**Priority:** MEDIUM-HIGH — required for CPU drain correctness.

**Design decisions (from grilling):**
- `drain_complete` exposure: **CalleeIfcCL** (BPU pattern, wireable via `//=` in future o3_core integration)
- Drain semantics: **Full aggregation per spec §3.4** — IEWCL holds `ic_drain` asserted until ALL sub-blocks report drained, even if `stalls_drain` deasserts early
- `drain_complete` returns `drained[tid] = dispatch.drain_complete AND fu_pool.fu_drained AND write_back.drain_complete AND lsq.state_drain_done` (all sub-blocks idle)

**Implementation:**
1. Add to `iew_cl.py`:
   - `s.stalls_drain = CalleeIfcCL(method=_stalls_drain_method, rdy=lambda: True)` — accepts `tid`, buffers `pending_ic_drain[tid] = True`
   - `@update_ff def up_commit_drain():` — commits `pending_ic_drain` → `state_ic_drain[tid]`; clears `state_ic_drain[tid]` when `drained[tid]` is True (full aggregation — hold until drained)
   - 6 `CallerIfcCL` outputs: `s.ic_drain_dispatch`, `s.ic_drain_iq`, `s.ic_drain_fu_pool`, `s.ic_drain_lsq`, `s.ic_drain_read_operand`, `s.ic_drain_write_back`
   - `@update_once def up_broadcast_drain():` — fires all 6 `ic_drain_*` outputs with `state_ic_drain[tid]` per thread
   - `s.drain_complete = CalleeIfcCL(method=_drain_complete_method, rdy=lambda: True)` — combinational query returning `drained[tid]`
2. Add to sub-blocks:
   - `dispatch_cl.py`: add `s.ic_drain = CalleeIfcCL(...)` input + `s.drain_complete = CalleeIfcCL(...)` output (True when skid empty AND status in {Idle, Blocked})
   - `iq_cl.py`: add `s.ic_drain = CalleeIfcCL(...)` input (gates new issue)
   - `fu_pool_cl.py`: add `s.ic_drain = CalleeIfcCL(...)` input (already has `fu_drained` CalleeIfcCL output)
   - `write_back_cl.py`: add `s.ic_drain = CalleeIfcCL(...)` input + `s.drain_complete = CalleeIfcCL(...)` output (True when in-flight count == 0 AND pending WB queue empty)
   - `lsq_parent_cl.py`: already has `s.ic_drain` (line 588) + `s.state_drain_done` (line 214)
   - `read_operand_cl.py`: already has `s.ic_drain` (lines 152-182)
3. Wire in `iew_cl.py`:
   - `s.ic_drain_dispatch //= s.dispatch.ic_drain`, etc. for all 6 sub-blocks
4. Tests:
   - `TestStructuralDrainWiring` — verify all 6 `ic_drain_*` ports exist and connect to sub-blocks; verify `drain_complete` CalleeIfcCL exists
   - `TestE2EPureDrainComplete` — issue 2 instructions, fire `stalls_drain(0)`, tick until `dut.drain_complete.method(0)` returns True; verify all sub-blocks idle
   - `TestE2EPureDrainHoldsAfterStallsDrainDeasserts` — fire `stalls_drain(0)`, wait 1 cycle, deassert; verify `ic_drain` still broadcast (via sub-block state) until `drain_complete` returns True

**Verification:**
- All existing tests still pass
- 3 new tests pass
- `cl_checker` clean on all modified files

### Phase 3: Backward Bus Implementation (W4)

**Priority:** MEDIUM-HIGH — required for Rename/Commit integration.

**Design decisions (from grilling):**
- Aggregation pattern: **Fan-in CallerIfcCL** — each sub-block fires its own `bc_contribution` CallerIfcCL output; IEWCL has matching CalleeIfcCL inputs wired via `//=`
- Firing pattern: **Level signals, every cycle** — sub-blocks fire every cycle with current state; IEWCL captures in `pending_*`, merges, fires `backward_ctrl_out` every cycle with single `BackwardCtrlBus` payload
- Consumer: `o3_control_cl.py` (lines 343-374) expects `iew_bus` as a single `BackwardCtrlBus` payload

**Implementation:**
1. Add to sub-blocks:
   - `iq_cl.py`: add `s.state_free_iq_entries` field (per-thread, sum across 5 clusters) + `s.bc_contribution = CallerIfcCL(Type=BackwardCtrlBus)` fires every cycle with `bc_free_iq_entries[tid]`, `bc_used_iq[tid]`
   - `lsq_parent_cl.py`: add `s.bc_contribution = CallerIfcCL(Type=BackwardCtrlBus)` fires every cycle with `bc_free_lq_entries[tid]`, `bc_free_sq_entries[tid]`, `bc_iew_has_stores_to_wb[tid]` (reads existing `state_free_lq_entries`/`state_free_sq_entries`/`state_has_stores_to_wb`)
   - `dispatch_cl.py`: add `s.bc_contribution = CallerIfcCL(Type=BackwardCtrlBus)` fires every cycle with `bc_iew_block[tid]`, `bc_iew_unblock[tid]` (driven by skid full / skid drain transitions)
2. Add to `iew_cl.py`:
   - 3 `CalleeIfcCL` inputs: `s.iq_bc_in`, `s.lsq_bc_in`, `s.dispatch_bc_in` — each buffers into `pending_iq_bc`/`pending_lsq_bc`/`pending_dispatch_bc`
   - `@update_once def up_aggregate_bc():` — merges `pending_*` buffers into a single `BackwardCtrlBus`, fires `s.backward_ctrl_out`
   - `s.backward_ctrl_out = CallerIfcCL(Type=BackwardCtrlBus)` — fires every cycle with merged bus
3. Wire in `iew_cl.py`:
   - `s.iq.bc_contribution //= s.iq_bc_in`, etc.
4. Tests:
   - `TestStructuralBackwardBusWiring` — verify all 3 `bc_contribution` outputs wired + `backward_ctrl_out` exists
   - `TestE2EPureBackwardBusFreeEntries` — issue 2 instructions, capture `dut.backward_ctrl_out.method` calls, assert `bc_free_iq_entries` decreases
   - `TestE2EPureBackwardBusIewBlock` — fill Dispatch skid, verify `bc_iew_block=True` in backward bus output; drain skid, verify `bc_iew_unblock=True`

**Verification:**
- All existing tests still pass
- 3 new tests pass
- `cl_checker` clean on all modified files

### Phase 4: Functional Tests (F1–F12)

**Priority:** HIGH for F1, F2, F4, F10 (core correctness); MEDIUM for F3, F5, F7, F8, F9; LOW for F11, F12 (low-frequency paths).

Each test is **pure E2E** unless flagged otherwise. **None are blocked on Phase 2/3 wiring** (LSQ-owns-re-execution eliminated `ic_retry`/`ic_sc_complete`).

#### F1 — Multi-instruction interaction
- `TestE2EPureTwoIndependentInstructions` — issue 2 INT_ALU ops in same cycle, both complete and writeback; verify 2 `wb_rf_write` calls with distinct seqnums
- `TestE2EPureDependentInstructions` — issue op1 (writes p10), then op2 (reads p10) after wakeup; verify op2's source operand matches op1's result (RAW bypass through scoreboard)
- `TestE2EPureWawOrdering` — issue op1 (writes p10), op2 (writes p10) in order; verify WAW ordering through WriteBack's pending queue

#### F2 — Squash-during-execute
- `TestE2EPureSquashDuringFuCompute` — issue a multi-cycle FU op (Float mul, opLatency=4); fire `bc_iew_squash(tid=0, seqnum=<issued>)` at cycle 2 (mid-compute); verify FUPool lazy-squash (squashed=true flows through pipeline), WriteBack filters, no `wb_rf_write` fires
- `TestE2EPureSquashDuringLsqExecute` — issue a load; fire `bc_iew_squash` after LSQ receives execute_load but before D-cache resp; verify LSQ invalidates the LQ entry, no `lsq_execute_resp` fires to WriteBack

#### F3 — Pipeline hazards
- `TestE2EPureStructuralHazardFuContention` — issue 2 ops in same cluster with only 1 FU; verify second op stalls in IQ until FU frees

#### F4 — Multi-thread concurrent flows
- `TestE2EPureTwoThreadConcurrentDispatch` — `cfg_max_threads=2`, dispatch op on tid=0 and tid=1 in same cycle; verify both reach WriteBack; verify `wb_rob_update` per-thread fields populated correctly
- `TestE2EPureSquashThreadIsolation` — dispatch op on tid=0 and tid=1; fire `bc_iew_squash(tid=0, seqnum=...)`; verify tid=1 instruction survives, tid=0 squashed

#### F5 — Fault path completeness
- `TestE2EPureFaultMisalignedEA` — drive a load with misaligned vaddr; verify `wb_fault` fires with `fault_type=MisalignedAddr`
- `TestE2EPureFaultDivByZero` — drive a DIVU with divisor=0; verify `wb_fault` fires with `fault_type=DivByZero`
- (SRET fault already covered by `TestE2EPureSRETFault`.)

#### F6 — Drain behavior
- Covered by Phase 2 E2E tests (`TestE2EPureDrainComplete`, `TestE2EPureDrainHoldsAfterStallsDrainDeasserts`).

#### F7 — Backpressure/stall
- `TestE2EPureIqFullBackpressure` — fill IQ until full; verify next dispatch's `iq_dispatch.rdy()` returns False
- `TestE2EPureLsqFullBackpressure` — fill LQ until full; verify `lsq.insert_load.rdy()` returns False
- `TestE2EPureFuAllocFail` — issue 2 ops in 1-FU cluster same cycle; verify second gets NoFreeFU, retries next cycle

#### F8 — SC failure path
- `TestE2EPureSCFailurePath` — drive LR (sets reservation); clear reservation via `snoop_inv` (matching PA); drive SC; verify `lsq_dcache_store_pa_req` does NOT fire (SC failed, no D-Cache write per SQStoreCL line 952-960); verify SC completes (entry FSM reaches "committed")

#### F9 — AMO operations
- `TestE2EPureAmoAddWord` — drive AMOADD.W; verify async LSQ writeback via `lsq_execute_resp` (not `fu_complete`); verify writeback to PhysRegFile via `wb_rf_write`

#### F10 — Memory violation priority over branch mispredict
- `TestE2EPureViolationBeatsMispredict` — same cycle: drive a load that violates AND drive a branch that mispredicts on same tid; verify `iew_to_commit` fires with `ic_squash_is_mispredict=0` (memory violation wins) and `ic_next_pc` = load's PC. Requires careful tick alignment — both `pending_*` buffers must be populated in the same cycle.

#### F11 — Strictly-ordered load replay
- `TestE2EPureStrictlyOrderedLoadReplay` — drive a strictly-ordered load (mark `is_strictly_ordered=True`); verify it does NOT execute via normal D-cache path (no `lsq_dcache_load_pa_req` fires); drive `commit_stores` to advance commit head past the load; verify `lsq_dcache_load_pa_req` fires (load re-issued after reaching commit head)

#### F12 — `cache_unblocked` retry release
- `TestE2EPureCacheUnblockedRetryRelease` — drive a load; mock D-Cache resp with `failure_type=Block`; verify load stalls (no completion); drive `snoop_inv` or another event that triggers cache_unblocked (per LSQ internal logic); verify load re-issues via `lsq_dcache_load_pa_req`

### ADR 0032: IEWControl Merged into IEWCL

**Create ADR** documenting the merge decision (ADR 0032 — IEWControl merged into IEWCL). Rationale: ADR 0020/0024 (LSQ-owns-re-execution) eliminated 4 of IEWControl's functions (retry, SC coordination, strictly-ordered replay, cache_unblocked), leaving only ic_squash fan-out + drain + backward bus — too thin to justify a separate block. The merge is hard to reverse, surprising without context (spec describes a separate block that doesn't exist as a file), and the result of a real trade-off (separate block vs. merged logic).

**Spec deprecation:** `IEWControl_Block_Spec.md` is STALE (describes a separate block). Mark with a STALE banner pointing to ADR 0032 + `IEW_Block_Spec.md`. Full fold of still-relevant content (drain §3.4, backward bus §3.9) into `IEW_Block_Spec.md` is deferred to a separate spec-cleanup task.

---

## 5. Test Specifications

Each new test will be added to `test_iew_cl.py` following these conventions:

1. **Pure E2E structure** (Phase 4): Drive through `dut.<external_callee>.method(...)` only; capture through `dut.<external_caller>.method = spy` (capture + forward).
2. **Structural** (Phase 2, 3): Use `assert dut.<sub>.<port> is dut.<other_sub>.<port>` to verify `//=` identity without simulation.
3. **Tick discipline**: Use `dut.sim_tick()` between phases; never call sub-block methods directly (except for transparent spies that capture+forward).
4. **Common helpers**: Reuse `_make_rename_to_iew_req()`, `_make_iew_to_commit_req()` from existing tests.

### Test count summary

| Phase | New tests | Type | Notes |
|-------|-----------|------|-------|
| 1 (W1, W2) | 0 | — | Dead producer removal — no new tests, just mock removal |
| 2 (W3 drain) | 3 | 1 structural + 2 E2E | Drain coordination |
| 3 (W4 backward bus) | 3 | 1 structural + 2 E2E | Backward bus aggregation |
| 4 (F1–F12) | 14 | all E2E | Functional gaps (F6 covered by Phase 2) |
| **Total new** | **20** | | |
| **Final test count** | **~93** | | 73 existing + 20 new |

---

## 6. Verification

After each phase:

1. Run the full IEW test suite:
   ```bash
   cd /home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/IEW
   python -m pytest test_iew_cl.py -v
   ```
2. Run the broader O3 suite to catch integration regressions:
   ```bash
   cd /home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests
   python -m pytest -v
   ```
3. Run `cl_checker` on modified CL files.
4. Update §7 Status at the end of each phase.

### Success Criteria

- All 20 new tests pass
- All 73 existing tests still pass
- `cl_checker` clean (R30 waivers only; any other waiver requires user permission)
- Dead producers (W1, W2) removed
- Implementation gaps (W3, W4) closed
- Functional gaps (F1–F12) tested
- ADR 0032 created

---

## 7. Risks and Open Questions

| # | Risk / Question | Mitigation |
|---|-----------------|------------|
| R1 | F8 (SC failure) — SC's dest reg writeback path on failure needs verification. Does SQStoreCL fire `lsq_execute_resp` on SC failure, or just silently complete? | Read `sq_store_cl.py` lines 945-984 before writing the test. If no `lsq_execute_resp` fires, the test asserts only on `lsq_dcache_store_pa_req` not firing. |
| R2 | F11 (strictly-ordered load) — what triggers the replay? Per LSQ-owns-re-execution, the LSQ internally re-issues when commit-head is reached. The E2E test drives `commit_stores` to advance commit head. | Verify `commit_stores` CalleeIfcCL advances commit head visible to LSQ. Read `lsq_parent_cl.py` commit_stores handler. |
| R3 | F12 (cache_unblocked) — how is `cache_unblocked` triggered E2E? Per LSQ-owns-re-execution, this is internal to LSQ. The test may need to drive `dcache_resp` with `failure_type=Block` then `failure_type=None` to simulate unblock. | Read LSQ D-Cache response handler for `failure_type` transitions. |
| R4 | F5 fault type encodings need verification against `interfaces/iew_commit_ifc.py` or equivalent. | Read the dataclass definitions before writing the test. |
| R5 | Phase 2/3 CL changes may surface hidden assumptions in existing tests (e.g., tests that rely on `stalls_drain` never being asserted). | Run full O3 suite after each phase. Fix any test breakages. |

---

## 8. Sequencing (as-executed)

Recommended execution order (original):

1. **Phase 1** (W1, W2 — dead producer removal) — **DEFERRED** (removing `ro_inst_executed`/`fu_or_lsq_done_idx` CallerIfcCL outputs from FUPool and LSQ would break ~50+ LSQParent tests that depend on these ports).
2. **Phase 4 unblocked tests** (F1, F2, F4, F5, F8, F9, F10, F11, F12) — completed. F12 skipped (feature not implemented). F3, F7 added during implementation.
3. **Phase 2** (W3 — drain) — completed: added `ic_drain` to 5 sub-blocks, `drain_complete` to 2 sub-blocks, drain coordination in IEWCL. 3 tests.
4. **Phase 3** (W4 — backward bus) — completed: added `bc_contribution` to 3 sub-blocks, backward bus aggregation in IEWCL. 3 tests.
5. **ADR 0032** — completed (documentation-only, no CL changes needed).

## 9. Status

| Phase | Status | Tests Added | Notes |
|--------|--------|-------------|-------|
| Phase 1 (W1, W2 dead producers) | Deferred | 0 | Would break ~50+ LSQParent tests; revisit when LSQParent tests are refactored |
| Phase 2 (W3 drain) | Complete | 3 | `ic_drain`/`drain_complete` on DispatchCL, IQCL, FUPoolCL, WriteBackCL, ReadOperandBaseCL; drain coordination in IEWCL |
| Phase 3 (W4 backward bus) | Complete | 3 | `bc_contribution` on IQCL, LSQParentCL, DispatchCL; backward bus aggregation in IEWCL |
| Phase 4 (F1–F12 functional) | Complete | 10 | F1 (3), F2 (2), F3 (1), F4 (2), F5 (2), F7 (3), F8 (1), F9 (1), F10 (1), F11 (1). F6 covered by Phase 2. **F12 skipped** (cache_unblocked not implemented — `dcache_resp` lacks `failure_type` parameter) |
| ADR 0032 (IEWControl merge) | Complete | — | Documentation only |

---

## 10. References

- [IEW Block Spec](../../block_spec_cl/IEW_Block_Spec.md)
- [IEWControl Block Spec](../../block_spec_cl/IEWControl_Block_Spec.md) (STALE — see ADR 0032)
- [WriteBack Block Spec](../../block_spec_cl/WriteBack_Block_Spec.md)
- [FUPool Block Spec](../../block_spec_cl/FUPool_Block_Spec.md)
- [LSQ Block Spec](../../block_spec_cl/LSQ_Block_Spec.md)
- [ReadOperand Block Spec](../../block_spec_cl/ReadOperand_Block_Spec.md)
- [IQ Block Spec](../../block_spec_cl/IQ_Block_Spec.md)
- [Dispatch Block Spec](../../block_spec_cl/Dispatch_Block_Spec.md)
- [IEWCL implementation](../../pymtl3/o3/iew_cl.py)
- [IEW test suite](../../pymtl3/o3-block-tests/IEW/test_iew_cl.py)
- [IEW conftest](../../pymtl3/o3-block-tests/IEW/conftest.py)
- [Predecessor plan: 2026-07-13 IEW E2E Coverage Improvement Plan](2026-07-13-iew-e2e-coverage-improvement-plan.md)
- [ADR 0007 — IEW Control/Datapath Split](adr/0007-iew-control-datapath-split.md)
- [ADR 0020 — LSQ Owns Re-execution](adr/0020-lsq-owns-re-execution.md)
- [ADR 0024 — LSQ Gap Resolution Decisions](adr/0024-lsq-gap-report-resolution-decisions.md)
- [ADR 0025 — WriteBack No-CAM Interface Enrichment](adr/0025-writeback-no-cam-interface-enrichment.md)
- [ADR 0028 — Combined IQ Entry + Wakeup Interface](adr/0028-combined-iq-entry-wakeup-interface.md)
- [ADR 0032 — IEWControl Merged into IEWCL](adr/0032-iewcontrol-merged-into-iewcl.md) (to be created)
- [CONTEXT.md — Grilling session glossary](CONTEXT.md)
