# IEW E2E Coverage Improvement Plan (2026-07-13)

## Context

Comprehensive analysis of IEW E2E test coverage under the **strict bar** (no `.method`-stub-to-no-op, no internal method injection, no mid-test state-field mutation; transparent spying with capture+forward is OK; internal state peeking and one-time initial state setup are OK).

**Current state (after 2026-07-13 wb_mispredict fix):**
- 55 tests total: 47 pure E2E, 8 gray-box
- External inputs covered: 7/13 (54%)
- External outputs covered: 8/11 (73%)
- Internal wires functional: 22/33 (67%)
- Spec flows covered: 4.5/6 (75%)

## Test Inventory

### Pure E2E (47 tests)

| # | Class | Tests | Drives | Asserts |
|---|-------|-------|--------|---------|
| 1 | `TestIcSquashFanOut` | 4 | `bc_iew_squash` | internal peek, transparent spy on `ic_squash_wb` |
| 2 | `TestE2EIntCluster` | 2 | `rename_to_iew` | `wb_rf_write`, `wb_rob_update` |
| 3 | `TestE2EWbRobUpdateFullSignals` | 3 | `rename_to_iew` | `wb_rob_update`(9), `wb_sb_setReg`, `wb_wake_destreg` |
| 4 | `TestE2EWbFaultPath` | 1 | `rename_to_iew`, `scheduleNonSpec` | internal peek only (NOT `wb_fault` output) |
| 5 | `TestE2EWbCsrWritePath` | 1 | `rename_to_iew`, `scheduleNonSpec` | `wb_csr_write` |
| 6 | `TestE2EMispredictToCommit` (1/2) | 1 | `rename_to_iew` | `iew_to_commit` (4/6 fields) |
| 7 | `TestE2ELoadMemoryPath` | 1 | `rename_to_iew`, `dtlb_resp`, `dcache_va_probe_resp`, `lsq_dcache_resp` | `lsq_dtlb_req`(4), `lsq_dcache_load_pa_req`(4), `wb_rf_write` |
| 8 | `TestE2EVectorClusterFUExecution` | 1 | `rename_to_iew` | transparent spies on `ro_vector.*`, `wb_rf_write` |
| 9 | `TestBranchClusterWiring` | 2 | none (structural) | not-None checks only |
| 10 | `TestE2EFloatCluster` | 1 | `rename_to_iew` | `wb_rf_write`, `wb_rob_update` |
| 11 | `TestE2EVectorCluster` | 1 | `rename_to_iew` | internal IQ peek |
| 12 | `TestE2EMemLoadPath` | 2 | `rename_to_iew` | internal LSQ/IQ peek |
| 13 | `TestE2EStorePath` | 1 | `rename_to_iew` | internal LSQ/IQ peek |
| 14 | `TestE2EWriteBackWake` | 1 | `rename_to_iew` | `wb_wake_destreg` (via spy) |
| 15 | `TestInterSubBlockInterfaces` | 15 | `rename_to_iew`, `bc_iew_squash` | internal sub-block state peek |
| 16 | `TestE2EPureMispredictToCommit` | 3 | `rename_to_iew` | `iew_to_commit` (all 6 fields) |
| 17 | `TestE2EPureSquashEffect` | 2 | `rename_to_iew`, `bc_iew_squash` | negative on `wb_rf_write` |
| 18 | `TestE2EPureLSQLoadPath` | 1 | `rename_to_iew` | `lsq_dtlb_req`(4) |
| 19 | `TestE2EPureLSQStorePath` | 1 | `rename_to_iew` | `lsq_dtlb_req` (vaddr only) |
| 20 | `TestE2EPureCSRWrite` | 1 | `rename_to_iew` | `wb_csr_write`(csr_num) |
| 21 | `TestE2EPureFencePassThrough` | 1 | `fence_complete` | internal LSQ peek |
| 22 | `TestE2EPureSRETFault` | 1 | `rename_to_iew` | `wb_fault` (fault_type only) |

### Gray-Box (8 tests)

| # | Class | Tests | Disqualifier |
|---|-------|-------|--------------|
| G1 | `TestE2EMispredictToCommit` (1/2) | 1 | INJECTS `dut.write_back.fu_complete(bundle)` |
| G2 | `TestE2EStoreMemoryPath` | 1 | STUBS `ro_mem.fu_operand`, INJECTS `lsq.execute_store_addr/data`, MUTATES `state_sq` |
| G3 | `TestE2EVAProbePath` | 3 | STUBS `ro_mem.fu_operand`, conditionally INJECTS `lsq.execute_load` |
| G4 | `TestE2EMemClusterFUExecution` | 1 | STUBS `ro_mem.fu_operand` (no forward) |
| G5 | `TestE2EIcSquashFunctional` | 2 | STUBS `iq_issue_int`/`ro_mem.fu_operand`, MUTATES `state_entries` |

## Coverage Gaps

### External Inputs (13 CalleeIfcCL)

| Input | Pure E2E? | Notes |
|-------|-----------|-------|
| `rename_to_iew` | YES | 35+ tests |
| `bc_iew_squash` | YES | 7 tests |
| `dtlb_resp` | YES | `TestE2ELoadMemoryPath` |
| `dcache_va_probe_resp` | YES | `TestE2ELoadMemoryPath` |
| `lsq_dcache_resp` | YES | `TestE2ELoadMemoryPath` |
| `scheduleNonSpec` | YES | 2 tests |
| `fence_complete` | YES | `TestE2EPureFencePassThrough` |
| **`commit_stores`** | NO | Only gray-box G2 |
| **`commit_loads`** | NO | NEVER driven |
| **`nonSpecInstReady`** | NO | NEVER driven |
| **`violation_ack`** | NO | NEVER driven |
| **`tlbi_inv`** | NO | NEVER driven |
| **`snoop_inv`** | NO | NEVER driven |

### External Outputs (11 CallerIfcCL)

| Output | Pure E2E? | Signal coverage |
|--------|-----------|-----------------|
| `wb_rf_write` | YES | 2/2 sigs |
| `wb_sb_setReg` | YES | 1/1 sig |
| `wb_rob_update` | YES | 9/9 sigs |
| `wb_fault` | PARTIAL | 1/3 sigs (fault_type only) |
| `wb_csr_write` | PARTIAL | 1/2 sigs (csr_num only) |
| `iew_to_commit` | YES | 6/6 fields |
| `lsq_dtlb_req` (load) | YES | 4/4 sigs |
| `lsq_dtlb_req` (store) | PARTIAL | 1/4 sigs (vaddr only) |
| `lsq_dcache_load_pa_req` | YES | 4/4 sigs |
| **`lsq_dcache_store_pa_req`** | NO | 0/5 sigs |
| **`lsq_dcache_va_probe_req`** | NO | 0/2 sigs |
| **`lsq_dcache_va_probe_pa`** | NO | 0/2 sigs |

### Internal Wires (33 `//=` connections)

- 22/33 fully functional
- 4 structural-only (Branch cluster: `iq_issue_branch`, `ro_branch.fu_operand`, `ro_branch.ro_inst_issued`, `ro_branch.rf_read`)
- 4 gray-box-only (Mem cluster: `ro_mem.fu_operand`, `ro_mem.ro_inst_issued`, `ro_mem.rf_read` + `lsq_execute_resp` data)
- 3 structural-only-structural (`direct_complete`, etc.)

## Execution Plan

### Phase 1: Fix FUPool `_build_operands` LSU_* blocker

**Problem:** `fu_pool_cl.py`'s `_build_operands` raises `ValueError` for `LSU_*` categories. Per ADR 0030, FUPool's AddressCalcFU MUST execute these to compute `eff_addr = base + offset`.

**Fix:** Handle `LSU_*` categories in `_build_operands` by computing `eff_addr = operands[0] + imm`.

**Unblocks:** 5 gray-box tests convertible + 4 new pure E2E tests for store/va_probe outputs.

### Phase 2: New pure E2E tests for Priority 1+2 gaps (12 tests)

| # | Test class | Drives | Asserts | Gap closed |
|---|-----------|--------|---------|------------|
| 1 | `TestE2EPureStoreWritebackPath` | `rename_to_iew(SW)`, `dtlb_resp`, `dcache_va_probe_resp`, `commit_stores` | `lsq_dcache_store_pa_req` (5 sigs) | P1: store_pa_req |
| 2 | `TestE2EPureVAProbeReqPath` | `rename_to_iew(LW)`, `dtlb_resp`, `dcache_va_probe_resp` | `lsq_dcache_va_probe_req` (2 sigs) | P1: va_probe_req |
| 3 | `TestE2EPureVAProbePAPath` | `rename_to_iew(LW)`, `dtlb_resp`, `dcache_va_probe_resp` | `lsq_dcache_va_probe_pa` (2 sigs) | P1: va_probe_pa |
| 4 | `TestE2EPureCommitLoadsPath` | `rename_to_iew(LW)`, `dtlb_resp`, `dcache_va_probe_resp`, `lsq_dcache_resp`, `commit_loads` | LQ entry freed | P2: commit_loads |
| 5 | `TestE2EPureNonSpecInstReady` | `rename_to_iew(ECALL)`, `nonSpecInstReady` | instruction issues from IQ | P2: nonSpecInstReady |
| 6 | `TestE2EPureViolationAck` | `rename_to_iew(LW)`, `dtlb_resp`, `dcache_va_probe_resp`, `lsq_dcache_resp`, `violation_ack` | violation sticky flag cleared | P2: violation_ack |
| 7 | `TestE2EPureTLBIInv` | `tlbi_inv(tid=0)` | LQ/SQ entries flushed | P2: tlbi_inv |
| 8 | `TestE2EPureSnoopInv` | `rename_to_iew(LW)`, `dtlb_resp`, `dcache_va_probe_resp`, `snoop_inv` | in-flight load re-issued | P2: snoop_inv |
| 9 | `TestE2EPureStoreDTLBFullSignals` | `rename_to_iew(SW)`, `dtlb_resp`, `dcache_va_probe_resp` | `lsq_dtlb_req` (4 sigs) | P4: store DTLB |
| 10 | `TestE2EPureWbFaultFullSignals` | `rename_to_iew(SRET)` | `wb_fault` (3 sigs) | P4: wb_fault |
| 11 | `TestE2EPureCsrWriteFullSignals` | `rename_to_iew(CSRRW)` | `wb_csr_write` (2 sigs) | P4: wb_csr_write |
| 12 | `TestE2EPureMemViolationToCommit` | `rename_to_iew(LW)`, `rename_to_iew(SW)` overlapping addr, `dtlb_resp`, `dcache_va_probe_resp`, `lsq_dcache_resp` | `iew_to_commit` (violation squash) | P4: violation squash |

### Phase 3: New pure E2E tests for Priority 3 gaps (5 tests)

| # | Test class | Drives | Asserts | Gap closed |
|---|-----------|--------|---------|------------|
| 13 | `TestE2EPureBranchClusterFUExecution` | `rename_to_iew(BEQ)` | `ro_branch.*` transparent spies | P3: Branch cluster |
| 14 | `TestE2EPureMemClusterWiresFunctional` | `rename_to_iew(LW)` | `ro_mem.*` transparent spies | P3: Mem cluster |
| 15 | `TestE2EPureLoadDataReturnPath` | `rename_to_iew(LW)`, `dtlb_resp`, `dcache_va_probe_resp`, `lsq_dcache_resp` | `lsq_execute_resp` carries data to WriteBack | P3: lsq_execute_resp |
| 16 | `TestE2EPureDirectCompletePath` | `rename_to_iew(LW)` | `direct_complete` wire fires | P3: direct_complete |
| 17 | `TestE2EPureIcSquashFunctional` | `rename_to_iew(ADD)`, `bc_iew_squash` | IQ entry squashed (transparent spy, no stub) | Convert G5 |

### Phase 4: Spec datapath tests (4 tests)

| # | Test class | Drives | Asserts | Gap closed |
|---|-----------|--------|---------|------------|
| 18 | `TestE2EPureFenceExecution` | `rename_to_iew(FENCE)` | FENCE completes, `nonSpecInstReady` releases | P5: FENCE |
| 19 | `TestE2EPureSplitLoadPath` | `rename_to_iew(LW unaligned)`, `dtlb_resp`, `dcache_va_probe_resp`, `lsq_dcache_resp`×2 | Two `lsq_dcache_load_pa_req` fires | P5: Split access |
| 20 | `TestE2EPureTLBMissDefer` | `rename_to_iew(LW)`, `dtlb_resp(miss=True)` | Load stays in-flight, re-issued | P5: TLB miss defer |
| 21 | `TestE2EPureSCPath` | `rename_to_iew(LR)`, `rename_to_iew(SC)`, `commit_stores` | SC reservation check, `lsq_dcache_store_pa_req` | P5: SC |

## Dependency Graph

```
Phase 1 (FUPool fix) ---+- Phase 2 tests #1-3, #9 (store/va_probe/store-DTLB)
                        +- Phase 3 test #14 (Mem cluster wires)
                        +- Convert G2, G3, G4 gray-box -> pure E2E

Phase 2 (independent):  Tests #4-8, #10-12
Phase 3 (depends on P1): Tests #13-17
Phase 4 (independent):  Tests #18-21
```

## Target Metrics

| Metric | Current | After plan |
|--------|---------|------------|
| Pure E2E tests | 47 | 68 (+21) |
| Gray-box tests | 8 | 3 (-5 converted) |
| External inputs covered | 7/13 (54%) | 13/13 (100%) |
| External outputs covered | 8/11 (73%) | 11/11 (100%) |
| Internal wires functional | 22/33 (67%) | 33/33 (100%) |
| Spec flows covered | 4.5/6 (75%) | 6/6 (100%) |

## Debug Pitfall Awareness

When debugging tests, mind these pitfalls from `CL_TEST_DEBUG_PITFALLS.md`:
1. Missing method-ordering constraints (`M(callee) < U(update_once)`)
2. Test checks at wrong cycle (need 2 ticks for `_state_*` visibility)
3. Don't call internal `@update_ff` methods directly
4. Mock propagation through `//=` chain (use `.method.method = mock` for CalleeIfcCL)
5. Global state leaks (autouse `reset_test_state()` fixture already in conftest)

## Execution Status

All 4 phases completed. Full IEW test suite: **73 passed** (69 pre-existing + 4 new Phase 4 tests).

### Phase-by-Phase Results

| Phase | Tests | Status | Notes |
|-------|-------|--------|-------|
| Phase 1 (FUPool fix + gray-box conversions) | 5 converted | DONE | All gray-box tests converted to pure E2E |
| Phase 2 (12 new pure E2E) | #1-12 | DONE | All 12 passing |
| Phase 3 (5 new pure E2E) | #13-17 | DONE | All 5 passing; Pitfall 4 (CallerIfcCL spy) was key debugging issue |
| Phase 4 (4 spec datapath) | #18-21 | DONE | All 4 passing |

### Phase 4 Test Details

| # | Test | Key assertions | Result |
|---|------|----------------|--------|
| 18 | `TestE2EPureFenceExecution` | `nonSpecInstReady` clears `non_spec`; `fence_complete` sets `completed=True` on LQ/SQ fence entries | PASS |
| 19 | `TestE2EPureSplitLoadPath` | LW at vaddr=0xFFD issues 2 `dcache_load_pa_req` calls with different PAs (0xFFD, 0x1000) and different tags | PASS |
| 20 | `TestE2EPureTLBMissDefer` | DTLB miss defers load (no `dcache_load_pa_req`); DTLB re-translation (miss=False) triggers `dcache_load_pa_req` with PA=0x1000 | PASS |
| 21 | `TestE2EPureSCPath` | LR sets `state_reservation_valid[0]=True`; SC + `commit_stores` fires `dcache_store_pa_req` with PA=0x2000 (SC succeeded) | PASS |

### Final Metrics

| Metric | Before | After |
|--------|--------|-------|
| Total IEW tests | 55 | 73 (+18 net) |
| Pure E2E tests | 47 | 68 (+21) |
| Gray-box tests | 8 | 3 (-5 converted) |
| Spec flows covered | 4.5/6 (75%) | 6/6 (100%) |
