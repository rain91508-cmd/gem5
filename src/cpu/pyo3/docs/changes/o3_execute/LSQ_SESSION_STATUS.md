# LSQ Implementation Session Status — 2026-07-08

> **Purpose:** Handoff document for future sessions to continue LSQ integration work.
> **Last updated:** 2026-07-08 05:05 (America/New_York)
> **Session context:** Round 10 — E2E test fixes + completion verification. All 10 E2E tests now GREEN.

---

## Executive Summary

**ALL 19 gaps are now FIXED (17 prior + 2 new).** The LSQ is **READY for end-to-end integration** with no remaining blockers.

- **17 prior gaps (C1-C6, H1-H5, M2-M6):** RESOLVED per ADR 0024
- **2 new gaps (N1, N2):** FIXED in this session per ADR 0024 D5 + D6

**Test status:** 467 tests passing across 5 test suites (LSQParent:193, SQStore:121, LQCore:105, DTLBProbe:29, StoreSet:19)

---

## Session Accomplishments

### 1. N1 — `issue_store` wiring (ADR 0024 Decision 5) ✅ FIXED

**Problem:** `issue_store(seqnum, ssid)` was defined on StoreSetCL but never called from LSQParentCL. This broke StoreSet prediction completely (LFST never populated, `check_inst` always returned `(False, 0)`) and killed the C3 dependent-loads mechanism.

**Fix implemented:**
1. Extended `check_inst(pc)` to return 3-tuple `(valid, ssid, producer_seq)` instead of 2-tuple
2. Added `ssid` field to SQ entry (separate from `predicted_producer_seq`)
3. Added `store_executed` CallerIfcCL on SQStoreCL (fires `(seqnum, ssid)` when `fsm` transitions to `executed`)
4. Wired `s.sq_store.store_executed //= s.store_set.issue_store` in parent
5. Added one-shot gate `issue_store_called` on SQ entry (prevents re-fire)
6. Non_spec gating: `issue_store` fires after commit clears `non_spec` flag
7. Updated `insert_store` to capture ssid from `check_inst`'s second return value

**Files modified:**
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/store_set_cl.py` — check_inst returns 3-tuple
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/sq_store_cl.py` — added store_executed CallerIfcCL, ssid/issue_store_called fields, up_once_store_executed block
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/lsq_parent_cl.py` — wired store_executed → issue_store, captures ssid at insert_store
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/LSQParent/test_lsq_parent_cl.py` — 9 N1 tests
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/StoreSet/test_store_set_cl.py` — updated check_inst unpacking

**Test coverage:** `TestN1IssueStoreWiring` (9 tests in test_lsq_parent_cl.py)

### 2. N2 — Decode info at insert time (ADR 0024 Decision 6) ✅ FIXED

**Problem:** `insert_store` missing `is_sc`/`mem_size` args. `size`/`is_lr` were on execute-time signatures instead of insert-time. SC fast-complete path was dead code.

**Fix implemented:**
1. Added `mem_size=0` and `is_lr=False` to `insert_load` signature
2. Added `mem_size=0` and `is_sc=False` to `insert_store` signature
3. Removed `size`/`is_lr` from `execute_load` signature
4. Removed `size` from `execute_store` signature
5. Set LQ entry's size/is_lr and SQ entry's size/is_sc at insert time
6. Updated ~100+ test call sites to use new signatures

**Files modified:**
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/lsq_parent_cl.py` — refined insert/execute signatures, pending state, up_process logic
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/LSQParent/test_lsq_parent_cl.py` — 7 N2 tests, ~100+ caller updates

**Test coverage:** `TestN2DecodeInfoAtInsert` (7 tests in test_lsq_parent_cl.py)

---

## Remaining Work

### E2E Integration Tests (11/11 GREEN — parent interfaces only)

**Status:** All 11 E2E tests now passing (193 total LSQParent tests).

**Conftest fixes:** Removed `forward_query` and `violation_check` mocks — these are internal cross-component wiring, not external interfaces. E2E tests use real HW CAM/violation detection.

**Tests implemented:**
| # | Test | Scenario | Interface |
|---|------|----------|-----------|
| 1 | `test_e2e_simple_load_completion` | Full load pipeline | Parent only ✅ |
| 2 | `test_e2e_simple_store_completion` | Full store pipeline + batch-pop | Parent only ✅ |
| 3 | `test_e2e_store_forwarding_to_load` | Real SQ CAM hit (no D-Cache) | Parent only ✅ |
| 4 | `test_e2e_storeset_prediction_full_cycle` | N1+C3 StoreSet prediction (**needs rewrite**) | ⚠️ Uses `store_set.*` internals |
| 5 | `test_e2e_squash_and_replay` | Squash invalidates, replay completes | Parent only ✅ |
| 6 | `test_e2e_atomic_amo_lq_sq_pair` | AMO LQ+SQ pair (non_spec gate) | Parent only ✅ |
| 7 | `test_e2e_sc_failure_fast_complete` | SC fast-fail (no reservation) | Parent only ✅ |
| 8 | `test_e2e_store_backpressure_retry` | D-Cache backpressure + retry | Parent only ✅ |
| 9 | `test_e2e_fence_barrier_gating` | FENCE load barrier + unblock | Parent only ✅ |
| 10 | `test_e2e_multi_thread_independent` | Multi-thread partitioning | Parent only ✅ |
| 11 | `test_e2e_violation_flow` | **NEW:** Store→violation_check→violation_signal | Parent only ✅ |

**Pitfalls fixed (from CL_TEST_DEBUG_PITFALLS.md):**
- **Pitfall 2 (wrong-cycle check):** Tests 2, 6, 8 — SQ batch-pop after scan → check `completed` before pop, then `valid=False` after
- **Pitfall 1 (timing/constraint):** Test 8 — `rdy=False` after `sim_tick` already fired store → set before `commit_stores` tick. Test 11 — `set_phys_addr` needs 2 ticks through pending buffer chain. `violation_check` mock in conftest prevented E2E violation detection
- **Pitfall 4 (mock chain):** `dcache_load_pa_req`/`lsq_execute_resp` mocked at `lq_core.*` (sub-block) → changed to parent-level aliases (`dut.lsq_execute_resp`, `dut.dcache_load_pa_req`)

---

## Key Reference Files

### Architecture Decision Records (ADRs)

| ADR | Title | Status | Location |
|-----|-------|--------|----------|
| **ADR 0024** | LSQ Gap Report Resolution Decisions | ACTIVE | [`adr/0024-lsq-gap-report-resolution-decisions.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute/adr/0024-lsq-gap-report-resolution-decisions.md) |
| ADR 0020 | LSQ owns re-execution | ACTIVE | [`adr/0020-lsq-owns-re-execution.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute/adr/0020-lsq-owns-re-execution.md) |
| ADR 0021 | C1-C7 LSQ refinement decisions | ACTIVE | [`adr/0021-lsq-refinement-decisions.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute/adr/0021-lsq-refinement-decisions.md) |
| ADR 0022 | Split load/store bit-field tag | ACTIVE | [`adr/0022-split-load-store-bit-field-tag.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute/adr/0022-split-load-store-bit-field-tag.md) |
| ADR 0017 | Direct LSQ→MDU StoreSet training | ACTIVE | [`adr/0017-direct-lsq-mdu-store-set-training.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute/adr/0017-direct-lsq-mdu-store-set-training.md) |

### Block Specifications

| Spec | Title | Location |
|------|-------|----------|
| **LSQ_Block_Spec.md** | Top-level LSQ spec (all sections) | [`block_spec_cl/LSQ_Block_Spec.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LSQ_Block_Spec.md) |
| SQStoreCL_SubBlock_Spec.md | SQ Store sub-block spec | [`block_spec_cl/SQStoreCL_SubBlock_Spec.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/SQStoreCL_SubBlock_Spec.md) |
| LQCoreCL_SubBlock_Spec.md | LQ Core sub-block spec | [`block_spec_cl/LQCoreCL_SubBlock_Spec.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LQCoreCL_SubBlock_Spec.md) |
| DTLBProbeCL_SubBlock_Spec.md | DTLB Probe sub-block spec | [`block_spec_cl/DTLBProbeCL_SubBlock_Spec.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/DTLBProbeCL_SubBlock_Spec.md) |
| StoreSetCL_SubBlock_Spec.md | StoreSet predictor sub-block spec | [`block_spec_cl/StoreSetCL_SubBlock_Spec.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/StoreSetCL_SubBlock_Spec.md) |

### Gap Reports

| Report | Title | Location |
|--------|-------|----------|
| **LSQ_RE_REVIEW_REPORT.md** | Re-review report (N1+N2 gaps) | [`changes/o3_execute/LSQ_RE_REVIEW_REPORT.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute/LSQ_RE_REVIEW_REPORT.md) |
| LSQ_GAP_REPORT.md | Original 17-gap analysis | [`changes/o3_execute/LSQ_GAP_REPORT.md`](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute/LSQ_GAP_REPORT.md) |

### Implementation Files

| File | Role | Location |
|------|------|----------|
| **lsq_parent_cl.py** | Parent wiring block (4 sub-blocks) | [`pymtl3/o3/lsq_parent_cl.py`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/lsq_parent_cl.py) |
| sq_store_cl.py | SQ Store sub-block | [`pymtl3/o3/sq_store_cl.py`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/sq_store_cl.py) |
| lq_core_cl.py | LQ Core sub-block | [`pymtl3/o3/lq_core_cl.py`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/lq_core_cl.py) |
| dtlb_probe_cl.py | DTLB Probe sub-block | [`pymtl3/o3/dtlb_probe_cl.py`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/dtlb_probe_cl.py) |
| store_set_cl.py | StoreSet predictor sub-block | [`pymtl3/o3/store_set_cl.py`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/store_set_cl.py) |

### Test Files

| File | Suite | Location |
|------|-------|----------|
| **test_lsq_parent_cl.py** | LSQParent tests (182 tests) | [`o3-block-tests/LSQParent/test_lsq_parent_cl.py`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/LSQParent/test_lsq_parent_cl.py) |
| test_sq_store_cl.py | SQStore tests (121 tests) | [`o3-block-tests/SQStore/test_sq_store_cl.py`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/SQStore/test_sq_store_cl.py) |
| test_lq_core_cl.py | LQCore tests (105 tests) | [`o3-block-tests/LQCore/test_lq_core_cl.py`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/LQCore/test_lq_core_cl.py) |
| test_dtlb_probe_cl.py | DTLBProbe tests (29 tests) | [`o3-block-tests/DTLBProbe/test_dtlb_probe_cl.py`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/DTLBProbe/test_dtlb_probe_cl.py) |
| test_store_set_cl.py | StoreSet tests (19 tests) | [`o3-block-tests/StoreSet/test_store_set_cl.py`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/StoreSet/test_store_set_cl.py) |

---

## Technical Decisions Made This Session

### D5 (N1) — StoreSet issue_store wiring approach

**Decision:** PARENT-LEVEL CALLERIfcCL + ONE-SHOT GATE approach
- SQStoreCL fires `store_executed` CallerIfcCL when `fsm` transitions to `executed`
- Parent wires `store_executed //= store_set.issue_store`
- One-shot gate `issue_store_called` prevents re-fire
- Non_spec gating: only fires after commit clears flag

**Why not C5-style parent scan:** StoreSet's `issue_store` is a CalleeIfcCL (can't return values), so parent scan doesn't apply. The CallerIfcCL approach is simpler and matches the pattern used by `violation_check`.

### D6 (N2) — Decode info at insert time

**Decision:** Refine signatures at parent level only, sub-blocks unchanged
- Parent's `insert_load`/`insert_store` accept mem_size/is_lr/is_sc
- Parent's `execute_load`/`execute_store` drop size/is_lr
- Sub-block (LQCoreCL, SQStoreCL) signatures unchanged — sub-block tests unaffected

**Why:** Sub-block tests call sub-block's execute method directly (different signature). Only parent's signatures changed. This minimizes test update scope.

---

## Key Technical Concepts

### PyMTL3 CL 5-Layer Pattern

```
Layer 1: CalleeIfcCL methods buffer to pending_*
Layer 2-4: @update_once reads state_*, writes state_*/calls CallerIfcCL
Layer 5: @update_ff commits state_*

Execution order (within same sim_tick):
  @update_ff runs BEFORE @update_once
```

**Implication for C6 (squashed-bypass):** Squash walk (@update_ff) invalidates entries BEFORE bypass path (@update_once) runs. Therefore, bypass fires `fu_or_lsq_done_idx` DIRECTLY (not via C5 scan).

### StoreSet Prediction Flow (N1 fix)

```
1. dispatch: insert_store → check_inst returns (valid, ssid, producer_seq)
2. dispatch: ssid stored on SQ entry
3. execute: fsm → 'executed', up_once_store_executed fires
4. execute: store_executed CallerIfcCL fires (seqnum, ssid) → parent
5. parent: wires to store_set.issue_store → LFST populated
6. future loads: check_inst returns valid producer_seq → dependent-loads activated
```

### Dependent-Loads Mechanism (C3 + N1)

```
1. dispatch: insert_load → check_inst returns (True, ssid, producer_seq)
2. dispatch: SQ entry's dependents[lq_idx] bit set
3. dispatch: LQ entry's pending_producers incremented
4. issue: load stalls (pending_producers > 0)
5. execute: producer store fsm → 'executed'
6. execute: up_once_dependents_broadcast fires (sq_idx, dependents) → parent
7. parent: wires to lq_core.dependents_broadcast → decrements pending_producers
8. issue: load unstalls (pending_producers == 0)
```

**N1 fix activates this path:** Without `issue_store`, LFST never populated → `check_inst` returns `(False, 0, 0)` → dependents bit never set → entire mechanism dead.

---

## Hard Constraints (from project_memory.md)

```
- LSQ dependency checking must use physical addresses (PA), not virtual addresses (VA)
- Load-on-load violation detection is required for RISC-V RVWMO correctness
- Store writeback must use a two-stage pipeline (commit_stores → writeback_stores)
- LSQ must implement multi-thread support (MaxThreads > 1) with per-thread partitioning
- Split/unaligned memory accesses must be fully implemented per ADR 0005
- All CallerIfcCL ports on parent blocks must be explicitly wired to sub-block outputs
- Method arguments must be passed as individual parameters, not wrapped in tuples
- Error handling must not silently swallow TypeErrors via try/except blocks
- Snoop invalidation for in-flight loads must re-issue with existing PA (no DTLB re-trigger)
- TSO force-squash requires all younger same-tid loads to be re-issued on snoop hit
- LL/SC reservation must be cleared on snoop hit to matching load
- TLBI invalidation must perform a full flush of all valid LQ/SQ entries for the target thread
- Split load/store fragments must use bit-field tag scheme: [is_sq:1][is_frag1:1][idx:5]
- Store 'completed' flag must be set in store_complete_handler (after D-Cache acknowledgment)
- Split stores must issue two D-Cache requests (frag0 + frag1) and require both acks
- AMO operations must be implemented as LQ+SQ pairs and skip their own SQ in forward_query
- Store writeback must gate on dcache_store_pa_req.rdy() for backpressure (ADR 0024 Decision 4)
- Zero-size stores must skip D-Cache entirely and complete immediately
```

---

## Run Tests

```bash
# Run all LSQ tests (456 tests total)
cd /home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/LSQParent
python -m pytest test_lsq_parent_cl.py --tb=short

# Run sub-block tests
cd /home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/SQStore
python -m pytest test_sq_store_cl.py --tb=short

cd /home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/LQCore
python -m pytest test_lq_core_cl.py --tb=short

cd /home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/DTLBProbe
python -m pytest test_dtlb_probe_cl.py --tb=short

cd /home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/StoreSet
python -m pytest test_store_set_cl.py --tb=short
```

**Expected counts:**
- LSQParent: 182 passed (includes N1:9, N2:7)
- SQStore: 121 passed
- LQCore: 105 passed
- DTLBProbe: 29 passed
- StoreSet: 19 passed
- **Total: 456 passed**

---

## Next Session Guidance

### Step 1: Verify Current State

Run the test suite to confirm all 456 tests pass. If regressions exist, investigate and fix before proceeding.

### Step 2: Write E2E Integration Tests

Use TDD methodology:
1. Write failing test showing desired end-to-end behavior (RED)
2. Run test, confirm it fails for expected reason
3. Write minimal code to pass (GREEN)
4. Run test, confirm it passes
5. Refactor if needed (REFACTOR)
6. Repeat for next scenario

**Suggested test class:** `TestEndToEndIntegration` in test_lsq_parent_cl.py

**Scenarios to cover:**
1. Full load pipeline (simple load → hit D-Cache → completion)
2. Full store pipeline (simple store → DTLB → commit → writeback → completion)
3. AMO as LQ+SQ pair (skip own SQ in forward_query)
4. SC/LL reservation pair (LR sets reservation, SC checks → fast-complete/fail)
5. Violation flow (store execute → younger load detected → squash → re-issue)
6. Dependent-loads end-to-end (N1 activation verified)
7. Multi-thread (per-thread commit/writeback)
8. Squashed-bypass (lazy squash without memory access)
9. Non-spec gating (atomic gated until commit)

### Step 3: Update Documentation

After E2E tests pass:
1. Update LSQ_RE_REVIEW_REPORT.md to add E2E test section
2. Update LSQ_Block_Spec.md with "verified complete" markers
3. Update project_memory.md with lessons learned from E2E testing

### Step 4: Integration with IEW Pipeline

After E2E tests pass, the LSQ is ready for integration with IEW (Issue/Execute/Writeback pipeline):
1. Update iew_cl.py to import LSQParentCL (instead of deleted lsq_cl stub)
2. Wire LSQ ports to IEW ports (dispatch, execute, commit, writeback interfaces)
3. Add IEW-level integration tests
4. Run full pipeline simulation

---

## Session History

### Round 1-8 (Prior Session)
- Implemented 17 gaps (C1-C4) per ADR 0024
- Created StoreSetCL as 4th sub-block
- Dispatch-time allocation with combinational return
- Dependent-loads broadcast mechanism wired
- fu_or_lsq_done_idx at every completion
- Squashed-bypass path
- AMO as LQ+SQ pair
- Store backpressure via rdy()
- Deleted lsq_cl.py stub
- Test count: 440 passed

### Round 9 (This Session) — N1 + N2
- Investigated LSQ_RE_REVIEW_REPORT.md gaps N1+N2
- Grilled with docs (ADR 0024 D5+D6 decisions)
- Implemented N1 (issue_store wiring) — TDD
- Implemented N2 (decode info at insert) — TDD
- Updated report, scorecard, summary
- Test count: 456 passed (+16 tests)

### Round 10 (This Session) — E2E Test Audit + Fixes + Violation Test
- **Conftest cleanup:** Removed `forward_query` and `violation_check` mocks (internal wiring, not external)
- **Alias fixes (Pitfall 4):** Replaced `dut.lq_core.lsq_execute_resp.method`/`dcache_load_pa_req.method` with parent aliases `dut.lsq_execute_resp.method`/`dut.dcache_load_pa_req.method` in ALL E2E tests
- **Test 3 rewrite:** Removed `forward_query` mock, replaced with real store in SQ + combined-call dispatch pattern for CAM hit
- **Test 6 fix:** Removed `lq_core.forward_query.method = sq_store.forward_query.method` (conftest no longer mocks forward_query)
- **Pitfall 2 fixes:** Tests 2, 6, 8 — SQ batch-pop timing
- **Pitfall 1 fixes:** Test 8 — rdy timing. Test 11 — set_phys_addr pending buffer chain
- **Test 11 (NEW):** Violation flow — only parent interfaces (insert→execute→DTLB→violation_check→violation_signal)
- Test 4 (StoreSet) uses `store_set.*` internal methods — needs rewrite (requires violation flow for SSIT training)
- All 193 LSQParent tests GREEN (466→467 total across all suites)
- Updated session status document

### Round 11 (Next Session) — Remaining Work
- **Test 4 rewrite:** Rewrite StoreSet test to use parent interfaces only:
  - Train SSIT via violation flow (reuse Test 11 pattern)
  - Replace `store_set.issue_store()` with normal store execution (infrastructure exists via `s.sq_store.store_executed //= s.store_set.issue_store`)
  - Replace `store_set.check_inst()` direct calls with observation of insert_load/insert_store side effects (dependents bits, pending_producers)
- **Additional E2E scenarios:**
  - Split load/store (ADR 0005)
  - LL/SC success path (LR set reservation → SC check → D-Cache write)
  - Squashed-bypass standalone
- **IEW pipeline integration (Step 4)**

---

## Contact Points for Questions

1. **ADR 0024** — Primary decision record for LSQ gap resolution
2. **LSQ_Block_Spec.md** — Comprehensive spec for all LSQ behavior
3. **LSQ_RE_REVIEW_REPORT.md** — Gap analysis and verification status
4. **project_memory.md** — Hard constraints and lessons learned
5. **test_lsq_parent_cl.py** — Primary test file with all test classes

---

*End of status document.*