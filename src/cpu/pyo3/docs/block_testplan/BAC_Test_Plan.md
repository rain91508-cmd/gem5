# BAC (Branch Address Calculator) Test Plan

> **Spec reference:** `docs/block_spec/BAC_Block_Spec.md`
> **Implementation mode:** Decoupled frontend only, RISC-V 64-bit, `requiresBTBHit=true`
> **Design choices:** Section 9 of BAC Block Spec

---

## 1. Test Scope

This test plan covers the BAC block in **decoupled frontend mode** only, following the design choices in Section 9 of the spec. Coupled mode is out of scope.

### In Scope
- BAC thread status FSM (Idle, Running, Squashing, FTQFull, FTQLocked)
- `tick()` per-cycle behavior
- `checkSignalsAndUpdate()` 13-priority signal chain
- `generateFetchTargets()` with inline BTB scan
- Branch prediction via BPredUnitCL split interfaces
- Squash handling: `squashBpuHistories()`, `squash()`, `bacResteer()`
- `updatePreDecode()` pre-decode reconciliation
- `updatePC()` combinational interface
- `clearStates()`, `deactivateThread()`, `drainComplete()`
- FTQ minimal stub operations
- Per-thread state management (tested with numThreads=1)
- Backward control bus signal processing

### Out of Scope
- Coupled mode (Section 2.11)
- `stalls[tid].bpu` / `stalls[tid].fetch` (dead code per spec Section 7.8)
- `toFetch` wire (dead code per spec Section 7.1)
- `wroteToTimeBuffer` (dead code per spec Section 7.7)
- `alignToCacheBlock()` (dead code per spec Section 7.9)
- `ThreadStatusMax` sentinel (omitted per spec Section 9.3)
- BACStats (simulation-only per spec Section 7.5)
- `bpu_squash_from_commit` (statistics-only, omitted per spec Section 9.5)
- `bc_fetch_squash` / `bc_fetch_next_pc` (replaced by `bac_resteer` per spec Section 9.5)

---

## 2. Test Groups

### Group 1: BAC Construction and Initialization

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 1.1 | `test_bac_construct` | BACCL constructs with default params, instantiates BPredUnitCL and FTQCL | 9.6 |
| 1.2 | `test_bac_initial_state` | After construction: bacStatus[tid]=Idle, bacPC[tid]=0, all stalls clear | 2.8 |
| 1.3 | `test_bac_reset_state` | After reset: bacStatus[tid]=Idle, bacPC[tid]=0, FTQ empty | 2.10 |

### Group 2: BAC Thread Status FSM

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 2.1 | `test_idle_to_running` | FTQ ready + Idle → Running | 2.2 (priority 13) |
| 2.2 | `test_running_to_squashing_commit` | Commit squash → Squashing | 2.2 (priority 1) |
| 2.3 | `test_running_to_squashing_decode` | Decode squash → Squashing | 2.2 (priority 3) |
| 2.4 | `test_running_to_squashing_fetch` | Fetch squash (via bac_resteer) → Squashing | 2.2 (priority 4) |
| 2.5 | `test_squashing_to_running` | Squashing auto-transitions to Running next cycle | 2.2 (priority 11) |
| 2.6 | `test_running_to_ftqfull` | FTQ full → FTQFull | 2.2 (priority 12) |
| 2.7 | `test_ftqfull_to_running` | FTQ not full → Running | 2.2 (priority 10) |
| 2.8 | `test_running_to_ftqlocked` | FTQ locked → FTQLocked | 2.2 (priority 8) |
| 2.9 | `test_ftqlocked_to_running` | FTQ unlocked → Running | 2.2 (priority 9) |
| 2.10 | `test_drain_to_idle` | Drain stall → Idle | 2.2 (priority 5) |
| 2.11 | `test_not_ready_to_idle` | FTQ not ready + not Idle → Idle | 2.2 (priority 7) |

### Group 3: checkSignalsAndUpdate() Priority Chain

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 3.1 | `test_commit_squash_corrective` | Commit squash with mispredict on control → corrective BPU squash | 2.2 (priority 1) |
| 3.2 | `test_commit_squash_simple` | Commit squash without mispredict → simple BPU squash | 2.2 (priority 1) |
| 3.3 | `test_commit_done_seqnum_update` | Commit doneSeqNum (no squash) → BPU update (training) | 2.2 (priority 2) |
| 3.4 | `test_decode_squash_corrective` | Decode squash with branchMispredict → corrective BPU squash | 2.2 (priority 3) |
| 3.5 | `test_decode_squash_simple` | Decode squash without mispredict → simple BPU squash | 2.2 (priority 3) |
| 3.6 | `test_fetch_squash_via_resteer` | Fetch squash via bac_resteer → no BPU squash call | 2.2 (priority 4) |
| 3.7 | `test_commit_over_decode_squash` | Commit + Decode squash same cycle → Commit wins | 2.7.3.1 |
| 3.8 | `test_decode_over_fetch_squash` | Decode + Fetch squash same cycle → Decode wins | 2.7.3.1 |
| 3.9 | `test_update_non_exclusive_with_squash` | Commit doneSeqNum + Decode squash same cycle → both processed | 2.2 (priority 2 non-exclusive) |
| 3.10 | `test_non_control_mispredict` | Non-control mispredict → simple squash | 2.2 note |

### Group 4: generateFetchTargets()

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 4.1 | `test_no_branch_ft` | No BTB hit within fetchTargetWidth → FT with no branch | 2.3 |
| 4.2 | `test_branch_not_taken_ft` | BTB hit + not-taken prediction → FT with branch, not taken | 2.3 |
| 4.3 | `test_branch_taken_ft` | BTB hit + taken prediction → FT with branch, taken | 2.3 |
| 4.4 | `test_bac_pc_advances` | After generating FT, bacPC advances to next_pc | 2.3 |
| 4.5 | `test_max_ft_per_cycle` | maxFTPerCycle=1 generates at most 1 FT per cycle | 2.3 |
| 4.6 | `test_max_taken_pred_per_cycle` | maxTakenPredPerCycle=1 limits taken predictions | 2.3 |
| 4.7 | `test_ftq_full_mid_cycle` | FTQ becomes full after insertion → FTQFull status | 2.3 |
| 4.8 | `test_ftq_full_no_generation` | FTQ already full → generateFetchTargets not called | 2.3 |
| 4.9 | `test_btb_scan_width_boundary` | BTB scan stops at fetchTargetWidth boundary | 2.3 |
| 4.10 | `test_multiple_ft_per_cycle` | maxFTPerCycle>1 generates multiple FTs | 2.3 |
| 4.11 | `test_not_running_no_generation` | bacStatus != Running → no FT generation | 2.1 |

### Group 5: Squash Handling

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 5.1 | `test_squash_bpu_histories` | squashBpuHistories reverts all FTQ-anchored histories | 2.7.1 |
| 5.2 | `test_squash_flushes_ftq` | squash() flushes FTQ and redirects bacPC | 2.7.2 |
| 5.3 | `test_squash_all_histories_commit` | Commit squash: squashBpuHistories + squash + bpu->squash | 2.7.3 |
| 5.4 | `test_squash_all_histories_decode` | Decode squash: squashBpuHistories + squash + bpu->squash | 2.7.3 |
| 5.5 | `test_squash_fetch_no_bpu_squash` | Fetch squash: squashBpuHistories + squash, NO bpu->squash | 2.7.3 |
| 5.6 | `test_squashing_one_cycle_transient` | Squashing auto-transitions to Running next cycle | 2.7.2 |
| 5.7 | `test_redirect_arbitration` | Commit squash wins over Fetch resteer | 2.7.3.1 |

### Group 6: bacResteer()

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 6.1 | `test_resteer_basic` | bacResteer redirects bacPC, sets Squashing | 3.6 |
| 6.2 | `test_resteer_invalidate_ftq` | bacResteer with invalidate_ftq invalidates FTQ | 3.6 |
| 6.3 | `test_resteer_ack` | BAC asserts ack after squash completes | 3.6 |
| 6.4 | `test_resteer_clear_states` | clearStates resets FTQ, sets Running, reloads PC | 2.10 |
| 6.5 | `test_resteer_protocol_timing` | Cycle N: request, N+1: Squashing+ack, N+2: Running | 3.6 |

### Group 7: updatePreDecode()

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 7.1 | `test_normal_match` | Branch types match → pop history, assign seqNum, insert | 2.5 |
| 7.2 | `test_branch_type_mismatch` | Type mismatch → push back, squashBpuHistories, lock FTQ | 2.5 |
| 7.3 | `test_multi_branch_microcoded` | Microop + !isLastMicroop → fresh prediction, lock FTQ | 2.5 |
| 7.4 | `test_no_history_btb_miss` | No history (BTB miss) → placeholder allocation | 2.5 |
| 7.5 | `test_non_exit_branch` | Branch not at FT exit → dummy history | 2.5 |
| 7.6 | `test_ftq_lock_unlock` | FTQ locked after mismatch, unlocked by bacResteer | 2.5 |

### Group 8: updatePC()

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 8.1 | `test_non_branch_advance` | Non-control instruction → advancePC | 2.6 |
| 8.2 | `test_branch_decoupled` | Control instruction in decoupled mode → updatePreDecode | 2.6 |
| 8.3 | `test_ft_consumed_exit_inst` | Exit instruction reached → ft_consumed=True | 2.6 |
| 8.4 | `test_ft_consumed_ftq_invalid` | FTQ not ready → ft_consumed=True | 2.6 |
| 8.5 | `test_pred_taken_return` | Returns taken prediction result | 2.6 |

### Group 9: BPU Interface Integration

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 9.1 | `test_predict_interface` | BAC calls bpu_predict_req with correct signals | 3.4.1 |
| 9.2 | `test_update_interface` | BAC calls bpu_update_req on commit doneSeqNum | 3.4.2 |
| 9.3 | `test_squash_interface_simple` | BAC calls bpu_squash_req with type=Simple | 3.4.3 |
| 9.4 | `test_squash_interface_corrective` | BAC calls bpu_squash_req with type=Corrective | 3.4.3 |
| 9.5 | `test_btb_lookup_interface` | BAC calls bpu_btb_lookup for BTB scan | 3.4.4 |
| 9.6 | `test_placeholder_interface` | BAC calls bpu_placeholder for BTB-miss branches | 3.4.5 |
| 9.7 | `test_insert_history_interface` | BAC calls bpu_insert_history for pre-decode | 3.4.5 |
| 9.8 | `test_squash_history_interface` | BAC calls bpu_squash_history for FTQ-anchored histories | 3.4.5 |

### Group 10: FTQ Minimal Stub

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 10.1 | `test_ftq_insert` | Insert entry, check not empty | 3.5 |
| 10.2 | `test_ftq_squash` | Squash clears all entries | 3.5 |
| 10.3 | `test_ftq_lock_unlock` | Lock and unlock FTQ | 3.5 |
| 10.4 | `test_ftq_invalidate` | Invalidate sets Invalid status | 3.5 |
| 10.5 | `test_ftq_reset_state` | ResetState clears and sets Valid | 3.5 |
| 10.6 | `test_ftq_full_status` | isFull() returns correct status | 3.5 |
| 10.7 | `test_ftq_ready_status` | isReady() returns correct status | 3.5 |

### Group 11: Backward Control Bus Signal Processing

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 11.1 | `test_commit_squash_signal` | bc_commit_squash triggers squash | 3.3.1 |
| 11.2 | `test_commit_done_seqnum_signal` | bc_done_seqnum triggers BPU update | 3.3.1 |
| 11.3 | `test_decode_squash_signal` | bc_decode_squash_to_fetch triggers squash | 3.3.2 |
| 11.4 | `test_decode_mispredict_signal` | bc_decode_branch_mispredict triggers corrective squash | 3.3.2 |
| 11.5 | `test_resteer_signal` | bac_resteer triggers squash (replaces bc_fetch_squash) | 3.6 |

### Group 12: Edge Cases and Integration

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| 12.1 | `test_deactivate_thread` | deactivateThread clears state, sets Idle | 7.10 |
| 12.2 | `test_clear_states` | clearStates resets all per-thread state | 2.10 |
| 12.3 | `test_drain_complete` | drainComplete returns True when no pending operations | 2.9 |
| 12.4 | `test_global_stage_status` | Active when any thread Running/Squashing, Inactive otherwise | 2.8.2 |
| 12.5 | `test_bpu_hist_full` | BPU history buffer full → BAC stalls prediction | 3.4.1 |
| 12.6 | `test_two_cycle_bpu_pipeline` | bpu_latency=2 → prediction takes 2 cycles | 5.3 |
| 12.7 | `test_status_change_flag` | status_change flag gates updateBACStatus() | 2.1 |

### Group 13: Spec Cross-Check Gap Fixes

Gaps identified during comprehensive spec-vs-implementation review.

| Test ID | Test Name | Description | Spec Ref | Gap |
|---------|-----------|-------------|----------|-----|
| 13.1 | `test_btb_branch_type_stored_in_ftq` | FTQ entry stores BTB branch type from prediction | 3.4.4 | GAP-1 |
| 13.2 | `test_update_pre_decode_type_mismatch` | Case 2: BTB type != pre-decoded type → squash + lock | 2.5 | GAP-1 |
| 13.3 | `test_squash_history_passes_tid` | bpu_squash_history call includes tid parameter | 3.4.5 | GAP-2 |
| 13.4 | `test_insert_history_passes_tid` | bpu_insert_req includes tid parameter | 3.4.5 | GAP-3 |
| 13.5 | `test_btb_lookup_passes_tid` | BPUBTBLookupReq includes tid; BPU uses it | 3.4.4 | GAP-8 |
| 13.6 | `test_placeholder_passes_tid` | BPU placeholder uses correct tid | 3.4.5 | GAP-8 |
| 13.7 | `test_status_change_on_ftq_full_in_generation` | generateFetchTargets sets FTQFull → status_change=True | 2.3 | GAP-4 |
| 13.8 | `test_update_bac_status_called_from_tick` | tick() calls updateBACStatus() when status_change | 2.1 | GAP-5 |
| 13.9 | `test_deactivate_thread_resets_ftq_state` | deactivate_thread uses ftq.reset_state() not ftq.squash() | 7.10 | GAP-6 |
| 13.10 | `test_deactivate_thread_as_callee_ifc` | deactivate_thread is exposed as CalleeIfcCL | 7.10 | GAP-7 |
| 13.11 | `test_btb_lookup_resp_has_is_uncond` | BPUBTBLookupResp includes is_uncond flag | 3.4.4 | GAP-8 |
| 13.12 | `test_param_validation_fetch_target_width` | fetchTargetWidth must be multiple of minInstSize | 6 | GAP-9 |
| 13.13 | `test_clear_states_requires_committed_pc` | clearStates() requires committed_pc (not optional) | 2.10 | GAP-10 |

### Group 14: Spec Cross-Check Round 2 Gap Fixes

Gaps identified during second round of spec-vs-implementation review.

| Test ID | Test Name | Description | Spec Ref | Gap |
|---------|-----------|-------------|----------|-----|
| 14.1 | `test_squash_preserves_other_thread_entries` | FTQ squash(tid) only clears that thread's entries | 3.5, 9.4 | FTQ-SMT |
| 14.2 | `test_dequeue_returns_correct_thread_entry` | FTQ dequeue(tid) returns matching thread's entry | 3.5, 9.4 | FTQ-SMT |
| 14.3 | `test_is_empty_per_thread` | FTQ is_empty(tid) checks per-thread count | 3.5 | FTQ-SMT |
| 14.4 | `test_is_full_per_thread` | FTQ is_full(tid) checks global capacity | 3.5 | FTQ-SMT |
| 14.5 | `test_insert_rejected_when_invalid` | FTQ insert returns False when Invalid | 3.5 | FTQ-M5 |
| 14.6 | `test_reset_state_preserves_other_thread` | FTQ reset_state(tid) only clears that thread | 3.5 | FTQ-SMT |
| 14.7 | `test_peek_head_returns_correct_thread_entry` | FTQ peek_head(tid) finds matching entry | 3.5 | FTQ-SMT |
| 14.8 | `test_pred_target_carries_next_pc_when_not_taken` | ftq_pred_target = next_pc for not-taken branch | 2.3, 3.7 | M1 |
| 14.9 | `test_resteer_ack_cleared_on_squashing_to_running` | pending_resteer_ack cleared only on Squashing→Running | 3.6 | M2 |
| 14.10 | `test_resteer_ack_not_cleared_if_squash_extends` | pending_resteer_ack stays if squash extends | 3.6 | M2 |
| 14.11 | `test_case5_is_uncond_from_branch_type` | Case 5 derives is_uncond from branch_type | 2.5 | M3 |
| 14.12 | `test_case3_squash_before_predict` | Case 3 calls squashBpuHistories before predict | 2.5 | M4 |
| 14.13 | `test_bpu_hist_buf_global_allocation` | BPU hist_buf uses global allocation, no SMT collision | 9.4 | BPU-SMT |
| 14.14 | `test_bpu_update_checks_valid` | BPU _do_update checks bpu_update_valid | 3.4.2 | BPU-VALID |
| 14.15 | `test_bpu_squash_checks_valid` | BPU _do_squash checks bpu_squash_valid | 3.4.3 | BPU-VALID |
| 14.16 | `test_ftq_entry_has_actually_taken` | FTQEntry has actually_taken field | 3.4.2.1 | FTQ-FIELD |
| 14.17 | `test_ftq_entry_has_bpu_history_valid` | FTQEntry has bpu_history_valid field | 3.4.2.1 | FTQ-FIELD |
| 14.18 | `test_squash_histories_uses_bpu_history_valid` | squashBpuHistories uses bpu_history_valid not bpred_hist!=0 | 2.7.1 | FTQ-FIELD |

### Group 15: Spec Cross-Check Round 3 Gap Fixes

Gaps identified during third round of spec-vs-implementation review.

| Test ID | Test Name | Description | Spec Ref | Gap |
|---------|-----------|-------------|----------|-----|
| 15.1 | `test_actually_taken_written_on_commit_done_seqnum` | BAC writes actuallyTaken to FTQ on commit doneSeqNum | 3.4.2.1 | GAP-1 |
| 15.2 | `test_actually_taken_false_on_commit_not_taken` | actuallyTaken=False when bc_branch_taken=False | 3.4.2.1 | GAP-1 |
| 15.3 | `test_case2_placeholder_has_tid` | Case 2 placeholder includes tid parameter | 3.4.5 | GAP-2 |
| 15.4 | `test_update_pre_decode_uses_seqnum_lookup` | updatePreDecode finds FTQ entry by seqnum | 2.5 | GAP-3 |
| 15.5 | `test_update_pc_forwards_is_call` | updatePC forwards is_call to updatePreDecode | 3.7 | GAP-5 |
| 15.6 | `test_update_pc_forwards_is_return` | updatePC forwards is_return to updatePreDecode | 3.7 | GAP-5 |
| 15.7 | `test_update_pc_forwards_is_uncond` | updatePC forwards is_uncond to updatePreDecode | 3.7 | GAP-5 |
| 15.8 | `test_update_pc_flags_default_false_for_conditional` | Conditional branch: all flags False | 3.7 | GAP-5 |
| 15.9 | `test_resteer_ack_not_visible_immediately` | bac_resteer_ack=False in same cycle as request | 3.6 | GAP-8 |
| 15.10 | `test_resteer_ack_visible_after_tick` | bac_resteer_ack=True one cycle after request | 3.6 | GAP-8 |
| 15.11 | `test_resteer_ack_cleared_second_tick` | bac_resteer_ack=False two cycles after request | 3.6 | GAP-8 |

---

## 3. Test Infrastructure

### Test Directory
`/home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/BAC/`

### Files
- `__init__.py` — Package init
- `conftest.py` — Shared fixtures (mock pymtl3, BACCL construction helpers, backward bus helpers)
- `pytest.ini` — Pytest configuration
- `test_bac_cl.py` — Main BACCL tests (Groups 1-9, 11-12)
- `test_ftq_cl.py` — FTQ minimal stub tests (Group 10)

### Test Helpers
- `make_backward_bus()` — Create BackwardCtrlBus with specific signal values
- `make_bac()` — Construct BACCL with given parameters
- `tick_bac()` — Run one BAC tick cycle
- `insert_btb_entry()` — Insert BTB entry for prediction testing
- `assert_bac_status()` — Assert BAC thread status
- `assert_ftq_state()` — Assert FTQ state (full, locked, ready, empty)

### Mocking Strategy
- BPredUnitCL: Use real implementation (already fully functional)
- FTQCL: Use minimal stub implementation
- Backward bus: Create BackwardCtrlBus dataclass instances directly
- No external dependencies beyond pymtl3 and the existing o3/ package

---

## 4. Execution Order

Tests should be implemented and run in this order to follow TDD:

1. **Group 10** (FTQ stub) — FTQ must exist before BAC can function
2. **Group 1** (Construction) — BAC must construct before anything works
3. **Group 2** (FSM) — State machine is the foundation
4. **Group 3** (Signal priority) — Signal processing drives FSM transitions
5. **Group 5** (Squash) — Squash handling is critical for correctness
6. **Group 6** (bacResteer) — Resteer is the Fetch redirect mechanism
7. **Group 4** (generateFetchTargets) — Core functionality
8. **Group 9** (BPU interface) — Verify BPU integration
9. **Group 7** (updatePreDecode) — Pre-decode reconciliation
10. **Group 8** (updatePC) — Combinational interface
11. **Group 11** (Backward bus) — Signal processing integration
12. **Group 12** (Edge cases) — Final coverage
