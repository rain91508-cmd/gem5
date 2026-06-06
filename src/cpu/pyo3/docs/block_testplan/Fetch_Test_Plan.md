# Fetch Block Test Plan

> **Spec reference:** [Fetch_Block_Spec.md](../block_spec/Fetch_Block_Spec.md)
>
> **Implementation approach:** Simplified decomposition (PerThreadFetchCL as sub-component, DynInstPoolCL/SMTArbiterCL as internal logic within FetchCL). RISC-V 64-bit target (fixed 4-byte instructions, no macro-ops, no micro-op ROM). Decoupled front-end only.

---

## 1. Test Infrastructure

### 1.1 Test Directory Structure

```
o3-block-tests/Fetch/
    __init__.py
    conftest.py          # Mock infrastructure + factory helpers
    pytest.ini           # Pytest configuration
    test_fetch_cl.py     # FetchCL top-level tests
    test_per_thread_fetch_cl.py  # PerThreadFetchCL sub-component tests
```

### 1.2 conftest.py Mock Infrastructure

- Mock `pymtl3` module with `_Component`, `_CalleeIfcCL`, `_CallerIfcCL`, `_update_once`, `_update_ff`, `_update`
- Mock `pymtl3` sub-modules (passes, stdlib, dsl, etc.)
- Mock `o3` package to prevent full pipeline import
- Factory helpers: `make_fetch()`, `make_per_thread_fetch()`, `make_ftq_head_entry()`, `make_dyn_inst()`, `make_backward_ctrl_bus()`, `make_icache_req()`, `make_icache_resp()`, `make_itlb_req()`, `make_itlb_resp()`, `make_fetch_to_decode_req()`

### 1.3 Test Patterns

- **Direct state access**: Tests freely access internal state since mock `Component` has no encapsulation
- **Tick-based testing**: Tests call `fetch.tick()` or `per_thread.tick()` and assert on post-cycle state
- **Spec cross-referencing**: Test docstrings reference specific spec sections
- **Gap-driven testing**: Dedicated test classes for spec-to-implementation gaps

---

## 2. PerThreadFetchCL Tests

### 2.1 Construction and Reset (Spec Section 5.4)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-1 | test_construction | 5.4 | PerThreadFetchCL constructs with correct default state |
| PT-2 | test_initial_fetch_status | 5.4 | fetchStatus = Running after construction |
| PT-3 | test_initial_pc | 5.4 | pc = 0 (or reset vector) after construction |
| PT-4 | test_initial_fetch_offset | 5.4 | fetchOffset = 0 after construction |
| PT-5 | test_initial_fetch_buffer | 5.4 | fetchBufferPC = 0, fetchBufferValid = false |
| PT-6 | test_initial_cache_blocked | 5.4 | cacheBlocked = false after construction |
| PT-7 | test_initial_mem_req | 5.4 | memReq = None after construction |
| PT-8 | test_initial_stalls | 5.4 | stalls.decode = false, stalls.drain = false |
| PT-9 | test_initial_delayed_commit | 5.4 | delayedCommit = false after construction |
| PT-10 | test_initial_interrupt_pending | 5.4 | interruptPending = false after construction |
| PT-11 | test_initial_fetch_queue | 5.4 | fetchQueue is empty after construction |
| PT-12 | test_initial_cache_line_state | 8.2 | cacheLineValid = false, cacheLinePC = 0 |
| PT-13 | test_initial_fault_pending | 8.6 | fault_pending_valid = false |
| PT-14 | test_initial_resteering | 8.5 | resteering = false |
| PT-15 | test_reset_clears_all_state | 5.4 | Reset sets all state to initial values |

### 2.2 FSM States and Transitions (Spec Section 5.1, 5.2)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-16 | test_fsm_running_state | 5.1 | Running state encoding = 0 |
| PT-17 | test_fsm_idle_state | 5.1 | Idle state encoding = 1 |
| PT-18 | test_fsm_squashing_state | 5.1 | Squashing state encoding = 2 |
| PT-19 | test_fsm_blocked_state | 5.1 | Blocked state encoding = 3 |
| PT-20 | test_fsm_trap_pending_state | 5.1 | TrapPending state encoding = 5 |
| PT-21 | test_fsm_quiesce_pending_state | 5.1 | QuiescePending state encoding = 6 |
| PT-22 | test_fsm_itlb_wait_state | 5.1 | ItlbWait state encoding = 7 |
| PT-23 | test_fsm_icache_wait_response_state | 5.1 | IcacheWaitResponse state encoding = 8 |
| PT-24 | test_fsm_icache_wait_retry_state | 5.1 | IcacheWaitRetry state encoding = 9 |
| PT-25 | test_fsm_icache_access_complete_state | 5.1 | IcacheAccessComplete state encoding = 10 |
| PT-26 | test_fsm_ftq_wait_state | 5.1 | FtqWait state encoding = 11 |
| PT-27 | test_fsm_no_good_addr_state | 5.1 | NoGoodAddr state encoding = 12 |
| PT-28 | test_fetching_state_omitted | 7.1 | Fetching state is not in FSM (dead code) |

### 2.3 FSM Transitions (Spec Section 5.2)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-29 | test_running_to_itlb_wait | 5.2 | I-cache buffer miss triggers ItlbWait |
| PT-30 | test_running_to_icache_wait_response | 5.2 | ITLB success + I-cache request sent |
| PT-31 | test_running_to_icache_wait_retry | 5.2 | ITLB success + I-cache NACK |
| PT-32 | test_running_to_trap_pending | 5.2 | ITLB translation fault |
| PT-33 | test_running_to_no_good_addr | 5.2 | Physical address out of range |
| PT-34 | test_running_to_quiesce_pending | 5.2 | Quiesce instruction detected |
| PT-35 | test_running_to_squashing_commit | 5.2 | Commit squash arrives |
| PT-36 | test_running_to_squashing_decode | 5.2 | Decode squash arrives |
| PT-37 | test_running_to_blocked | 5.2 | Drain stall |
| PT-38 | test_icache_wait_response_to_icache_access_complete | 5.2 | processCacheCompletion() fires |
| PT-39 | test_icache_wait_response_to_blocked | 5.2 | Completion + drain stall |
| PT-40 | test_icache_wait_response_to_squashing | 5.2 | Squash during I-cache wait |
| PT-41 | test_icache_wait_retry_to_icache_wait_response | 5.2 | Retry succeeds |
| PT-42 | test_icache_wait_retry_to_squashing | 5.2 | Squash during I-cache retry wait |
| PT-43 | test_itlb_wait_to_icache_wait_response | 5.2 | Translation callback + I-cache request sent |
| PT-44 | test_itlb_wait_to_trap_pending | 5.2 | Translation fault |
| PT-45 | test_itlb_wait_to_no_good_addr | 5.2 | Bad physical address |
| PT-46 | test_itlb_wait_deferred_fault | 5.2 | Translation fault + fetchQueue full |
| PT-47 | test_itlb_wait_to_squashing | 5.2 | Squash during ITLB wait |
| PT-48 | test_icache_access_complete_to_running | 5.2 | Single-phase FSM update (FETCH-N1) |
| PT-49 | test_squashing_to_running | 5.2 | Next cycle, no squash/block signal |
| PT-50 | test_squashing_to_ftq_wait | 5.2 | Next cycle, FTQ empty (decoupled) |
| PT-51 | test_blocked_to_running | 5.2 | Drain stall released |
| PT-52 | test_blocked_to_ftq_wait | 5.2 | Drain released + FTQ empty |
| PT-53 | test_ftq_wait_to_running | 5.2 | FTQ becomes non-empty |
| PT-54 | test_trap_pending_to_squashing | 5.2 | Commit squash overrides trap |
| PT-55 | test_quiesce_pending_to_running | 5.2 | wakeFromQuiesce(tid) called |
| PT-56 | test_no_good_addr_to_squashing | 5.2 | Squash arrives |
| PT-57 | test_idle_to_running | 5.2 | Thread activated |
| PT-58 | test_any_to_trap_pending | 5.2 | bc_trap_pending from Commit |

### 2.4 Single-Phase FSM Update (Spec Section 8.6, FETCH-N1)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-59 | test_single_phase_fsm_update | 8.6 | IcacheAccessComplete resolves to Running at next cycle boundary |
| PT-60 | test_icache_access_complete_not_running_same_cycle | 8.6 | checkSignalsAndUpdate does not see Running in same cycle as IcacheAccessComplete |

### 2.5 I-Cache Access Flow (Spec Section 2.2)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-61 | test_buffer_miss_detection | 2.2 | fetchBufferValid=false or PC mismatch triggers I-cache request |
| PT-62 | test_fetch_buffer_alignment | 2.2 | Fetch address aligned to fetchBufferAlignPC |
| PT-63 | test_icache_request_construction | 2.2 | Request has correct paddr, tid, size |
| PT-64 | test_icache_response_accepted | 2.2 | processCacheCompletion copies data to fetchBuffer |
| PT-65 | test_stale_icache_response_discarded | 2.2 | Response with wrong fetchStatus or memReq discarded |
| PT-66 | test_stale_response_after_squash | 2.2 | Squash sets memReq=null, stale response discarded |
| PT-67 | test_fetch_buffer_pc_updated_on_translation | 2.2 | fetchBufferPC set before I-cache request |
| PT-68 | test_fetch_buffer_valid_cleared_on_request | 2.2 | fetchBufferValid=false when new request issued |
| PT-69 | test_fetch_buffer_valid_set_on_completion | 2.2 | fetchBufferValid=true after processCacheCompletion |
| PT-70 | test_per_thread_cache_blocked | 8.2 | cacheBlocked[tid] is per-thread, not global |
| PT-71 | test_cache_blocked_cleared_on_squash | 8.2 | Per-thread cacheBlocked[tid] cleared on squash |
| PT-72 | test_icache_nack_path | 2.2 | NACK saves retryPkt, sets cacheBlocked, enters IcacheWaitRetry |
| PT-73 | test_icache_retry_success | 2.2 | Retry succeeds, cacheBlocked cleared, enters IcacheWaitResponse |
| PT-74 | test_icache_retry_trap_pending | 2.2 | TrapPending during retry discards retryPkt |
| PT-75 | test_icache_retry_squash_deletes_retry | 2.2 | Squash during retry deletes retryPkt |

### 2.6 Full Cache Line Buffering (Spec Section 8.2)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-76 | test_cache_line_valid_flag | 8.2 | cacheLineValid tracks if full line is buffered |
| PT-77 | test_cache_line_pc_register | 8.2 | cacheLinePC tracks which line is buffered |
| PT-78 | test_segment_served_from_buffer | 8.2 | Multiple segments served from same cache line |
| PT-79 | test_new_cache_line_request | 8.2 | New I-cache request when PC crosses cache line boundary |
| PT-80 | test_cache_line_valid_cleared_on_squash | 8.2 | Squash invalidates cached line |

### 2.7 ITLB Translation (Spec Section 2.3)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-81 | test_itlb_request_construction | 2.3 | Request has correct vaddr, tid, mode=Execute |
| PT-82 | test_itlb_hit_path | 2.3 | ITLB hit completes in 1 cycle |
| PT-83 | test_itlb_miss_path | 2.3 | ITLB miss stalls in ItlbWait |
| PT-84 | test_three_way_stale_check | 2.3 | Stale translation discarded (status/memReq/vaddr) |
| PT-85 | test_stale_translation_after_squash | 2.3 | Squash sets memReq=null, stale check catches it |
| PT-86 | test_stale_translation_after_supersede | 2.3 | New fetchCacheLine replaces memReq, stale check catches it |
| PT-87 | test_itlb_fault_path | 2.3 | Fault creates NOP DynInst, enters TrapPending |
| PT-88 | test_itlb_fault_deferral | 2.3 | Fault + fetchQueue full defers via fault_pending_valid |
| PT-89 | test_fault_pending_retry | 2.3 | fault_pending_valid retried when queue has room |
| PT-90 | test_fault_pending_priority | 2.3 | Fault injection has priority over normal fetch |
| PT-91 | test_no_good_addr_path | 2.3 | Invalid physical address enters NoGoodAddr |

### 2.8 Instruction Extraction - RISC-V (Spec Section 2.4)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-92 | test_fixed_width_extraction | 2.4 | Each iteration consumes 4 bytes (RISC-V) |
| PT-93 | test_blk_offset_increment | 2.18 | blkOffset incremented by 1 per instruction |
| PT-94 | test_num_insts_calculation | 2.18 | numInsts = fetchBufferSize / instSize |
| PT-95 | test_buffer_exhaustion_detection | 2.4 | blkOffset >= numInsts breaks loop |
| PT-96 | test_buffer_boundary_crossing | 2.4 | Outer loop breaks when buffer exhausted |
| PT-97 | test_no_macroop_handling | 2.14 | curMacroop always null for RISC-V |
| PT-98 | test_no_inrom_handling | 2.14 | inRom always false for RISC-V |
| PT-99 | test_no_variable_width | 2.4 | No needMoreBytes() for RISC-V |

### 2.9 DynInst Creation (Spec Section 2.5)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-100 | test_build_inst_creates_dyninst | 2.5 | buildInst() creates DynInst with correct fields |
| PT-101 | test_seq_num_assignment | 2.6 | Sequence number allocated from global counter |
| PT-102 | test_seq_num_monotonically_increasing | 2.6 | Sequence numbers increase across calls |
| PT-103 | test_dyninst_thread_association | 2.5 | DynInst has correct tid |
| PT-104 | test_dyninst_pc_field | 2.5 | DynInst has correct PC |
| PT-105 | test_dyninst_pred_pc_field | 2.5 | DynInst has predicted next PC |
| PT-106 | test_dyninst_fault_embedding | 2.13 | Fault embedded in DynInst (not sideband) |
| PT-107 | test_dyninst_not_an_inst_flag | 2.13 | Fault-carrying NOP has notAnInst=true |
| PT-108 | test_dyninst_delayed_commit_tracking | 2.5 | delayedCommit[tid] set from instruction |
| PT-109 | test_fetch_tick_omitted | 8.4 | fd_inst_fetch_tick not included |

### 2.10 Fetch Queue (Spec Section 2.7)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-110 | test_fetch_queue_enqueue | 2.7 | buildInst() pushes to fetchQueue |
| PT-111 | test_fetch_queue_dequeue | 2.7 | Up to decodeWidth instructions drained per cycle |
| PT-112 | test_fetch_queue_overflow_prevention | 2.7 | Loop checks fetchQueue.size() < fetchQueueSize |
| PT-113 | test_fetch_queue_squash_clear | 2.7 | doSquash() clears entire fetchQueue |
| PT-114 | test_fetch_queue_depth | 2.7 | Queue depth configurable (default 32) |
| PT-115 | test_decode_backpressure | 2.7 | decodeBlock stops drain, decodeUnblock resumes |
| PT-116 | test_decode_block_does_not_stop_fill | 2.7 | Decode stall does not prevent fetchQueue fill |

### 2.11 Loop Termination (Spec Section 2.8)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-117 | test_num_inst_limit | 2.8 | numInst >= fetchWidth terminates loop |
| PT-118 | test_fetch_queue_full_limit | 2.8 | fetchQueue.size() >= fetchQueueSize terminates |
| PT-119 | test_predicted_branch_limit | 2.8 | predictedBranch terminates loop |
| PT-120 | test_buffer_exhausted_limit | 2.8 | blkOffset >= numInsts terminates |
| PT-121 | test_ftq_exhausted_limit | 2.8 | FTQ exhausted terminates (decoupled) |
| PT-122 | test_icache_miss_limit | 2.8 | Buffer miss terminates |
| PT-123 | test_interrupt_pending_limit | 2.8 | Interrupt + !delayedCommit terminates |
| PT-124 | test_quiesce_limit | 2.8 | Quiesce instruction detected |
| PT-125 | test_no_op_states | 2.8 | fetch() no-ops for non-Running states |

### 2.12 Squash Handling (Spec Section 2.11)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-126 | test_commit_squash | 2.11 | fromCommit squash triggers squashFromCommit() |
| PT-127 | test_decode_squash | 2.11 | fromDecode squash triggers squashFromDecode() |
| PT-128 | test_commit_squash_priority | 2.11 | Commit squash > Decode squash |
| PT-129 | test_do_squash_updates_pc | 2.11 | doSquash() sets pc to new PC |
| PT-130 | test_do_squash_resets_fetch_offset | 2.11 | doSquash() resets fetchOffset to 0 |
| PT-131 | test_do_squash_clears_fetch_queue | 2.11 | doSquash() clears fetchQueue |
| PT-132 | test_do_squash_nulls_mem_req | 2.11 | doSquash() sets memReq=null in wait states |
| PT-133 | test_do_squash_deletes_retry_pkt | 2.11 | doSquash() deletes retryPkt if retryTid==tid |
| PT-134 | test_do_squash_clears_cache_blocked | 8.2 | Per-thread cacheBlocked[tid] cleared on squash |
| PT-135 | test_do_squash_sets_squashing | 2.11 | fetchStatus = Squashing after doSquash() |
| PT-136 | test_do_squash_sets_delayed_commit | 2.11 | delayedCommit[tid] = true after doSquash() |
| PT-137 | test_squash_during_itlb_wait | 2.11 | Squash during ItlbWait nulls memReq |
| PT-138 | test_squash_during_icache_wait | 2.11 | Squash during IcacheWaitResponse nulls memReq |
| PT-139 | test_squash_during_icache_retry | 2.11 | Squash during IcacheWaitRetry deletes retryPkt |

### 2.13 BAC Resteer (Spec Section 2.9)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-140 | test_bac_resteer_sets_squash | 2.9 | bacResteer() sets bc_fetch_squash=true |
| PT-141 | test_bac_resteer_sets_next_pc | 2.9 | bacResteer() sets bc_fetch_next_pc |
| PT-142 | test_bac_resteer_invalidates_ftq | 2.9 | bacResteer() calls ftq.invalidate(tid) |
| PT-143 | test_resteer_dedicated_bundle | 8.5 | Uses dedicated bundle with ack protocol |
| PT-144 | test_resteering_flag | 8.5 | resteering[tid] tracks outstanding resteer |
| PT-145 | test_resteer_blocked_while_outstanding | 8.5 | Cannot issue new resteer while resteering[tid] |
| PT-146 | test_resteer_ack_clears_flag | 8.5 | bac_resteer_ack clears resteering[tid] |
| PT-147 | test_resteer_pc_out_of_range | 2.9 | PC outside FTQ range triggers bacResteer() |
| PT-148 | test_resteer_pop_head_failure | 2.9 | popHead() failure triggers bacResteer() |

### 2.14 CheckSignalsAndUpdate Priority (Spec Section 2.11)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-149 | test_priority_decode_block | 2.11 | Priority 1: decodeBlock sets stalls.decode=true |
| PT-150 | test_priority_decode_unblock | 2.11 | Priority 1: decodeUnblock clears stalls.decode |
| PT-151 | test_priority_commit_squash | 2.11 | Priority 2: Commit squash processed first |
| PT-152 | test_priority_trap_pending | 2.11 | Priority 3: TrapPending from Commit |
| PT-153 | test_priority_decode_squash | 2.11 | Priority 4: Decode squash (if not already squashing) |
| PT-154 | test_priority_drain_stall | 2.11 | Priority 5: checkStall() transitions to Blocked |
| PT-155 | test_priority_blocked_to_running | 2.11 | Priority 6: Blocked/Squashing to Running |
| PT-156 | test_priority_ftq_wait_to_running | 2.11 | Priority 7: FtqWait to Running |
| PT-157 | test_commit_squash_skips_decode_squash | 2.11 | Commit squash returns immediately, decode squash skipped |

### 2.15 Interrupt Handling (Spec Section 2.20, 3.6)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-158 | test_interrupt_pending_sets_flag | 2.20 | bc_interrupt_pending sets interruptPending |
| PT-159 | test_clear_interrupt_clears_flag | 2.20 | bc_clear_interrupt clears interruptPending |
| PT-160 | test_interrupt_check_gated_by_delayed_commit | 2.5 | delayedCommit=true suppresses interrupt |
| PT-161 | test_per_thread_interrupt | 3.6 | bc_interrupt_pending[tid] is per-thread |
| PT-162 | test_interrupt_terminates_fetch_loop | 2.8 | checkInterrupt() returns true terminates loop |

### 2.16 Drain Stall (Spec Section 2.19)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-163 | test_drain_stall_sets_flag | 2.19 | drainStall() sets stalls[tid].drain=true |
| PT-164 | test_drain_resume_clears_flag | 2.19 | drainResume() clears stalls[tid].drain for all |
| PT-165 | test_drain_stall_transitions_to_blocked | 2.19 | checkStall() transitions to Blocked |
| PT-166 | test_drain_stall_not_in_wait_states | 2.19 | Drain stall skipped in IcacheWait/ItlbWait/etc. |
| PT-167 | test_is_drained_check | 2.19 | isDrained() verifies all conditions |
| PT-168 | test_is_drained_checks_fault_pending | 2.19 | isDrained() checks fault_pending_valid==0 |

### 2.17 Pipelined I-Cache Access (Spec Section 2.12)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-169 | test_pipelined_prefetch_on_boundary | 2.12 | issuePipelinedIfetch set when buffer boundary crossed |
| PT-170 | test_pipelined_prefetch_suppressed_icache_wait | 2.12 | Suppressed in IcacheWaitResponse |
| PT-171 | test_pipelined_prefetch_suppressed_itlb_wait | 2.12 | Suppressed in ItlbWait |
| PT-172 | test_pipelined_prefetch_suppressed_ftq_wait | 2.12 | Suppressed in FtqWait |
| PT-173 | test_pipelined_prefetch_suppressed_retry | 2.12 | Suppressed in IcacheWaitRetry |
| PT-174 | test_pipelined_prefetch_suppressed_quiesce | 2.12 | Suppressed in QuiescePending |
| PT-175 | test_pipelined_prefetch_suppressed_macroop | 2.12 | Suppressed with pending macroop (N/A for RISC-V) |

### 2.18 2-Cycle updatePC (Spec Section 8.5)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-176 | test_updatepc_pipeline_register | 8.5 | Prediction result arrives 1 cycle after instruction decode |
| PT-177 | test_updatepc_delayed_predicted_branch | 8.5 | predictedBranch detection delayed by 1 cycle |
| PT-178 | test_updatepc_instructions_on_mispredicted_path | 8.5 | Up to fetchWidth instructions fetched before redirect |
| PT-179 | test_updatepc_prediction_valid_register | 8.5 | Pipeline register holds prediction until consumed |

### 2.19 FTQ Consumption (Spec Section 2.1)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-180 | test_ftq_head_ready_check | 2.1 | ftqReady() gates entry into fetch loop |
| PT-181 | test_ftq_range_check | 2.1 | PC must be within curFT range |
| PT-182 | test_ftq_pc_out_of_range_resteer | 2.1 | PC out of range triggers bacResteer() |
| PT-183 | test_ftq_pop_head_on_exhaustion | 2.1 | popHead() when PC exceeds target range |
| PT-184 | test_ftq_pop_head_failure_mispredict | 2.1 | popHead() failure = mispredict |
| PT-185 | test_ftq_max_ft_per_cycle | 2.1 | maxFTPerCycle limits FTQ consumption |
| PT-186 | test_ftq_max_taken_pred_per_cycle | 2.1 | maxTakenPredPerCycle limits taken predictions |
| PT-187 | test_ftq_is_head_ready_vs_is_ready | 2.1 | isHeadReady() gates entry, isReady() gates iteration |

### 2.20 PC Update and Offset Semantics (Spec Section 2.17, 2.18)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-188 | test_fetch_offset_persistent | 2.17 | fetchOffset[tid] persists across cycles |
| PT-189 | test_fetch_offset_reset_on_squash | 2.17 | fetchOffset[tid] reset to 0 on squash |
| PT-190 | test_pc_offset_local | 2.17 | pcOffset is local within fetch() |
| PT-191 | test_pc_offset_reset_on_new_inst | 2.17 | pcOffset reset to 0 on new instruction |
| PT-192 | test_fetch_addr_computation | 2.17 | fetchAddr = (this_pc + pcOffset) & pc_mask |
| PT-193 | test_blk_offset_computation | 2.18 | blkOffset = (fetchAddr - fetchBufferPC) / instSize |
| PT-194 | test_blk_offset_increment | 2.18 | blkOffset += 1 per instruction |
| PT-195 | test_new_macro_flag | 2.15 | newMacro recalculates fetchAddr/blkOffset (always true for RISC-V) |

### 2.21 Fault Handling (Spec Section 2.13)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-196 | test_fault_embedded_in_dyninst | 2.13 | Fault embedded in instruction, not sideband |
| PT-197 | test_fault_nop_not_an_inst | 2.13 | Fault-carrying NOP has notAnInst=true |
| PT-198 | test_fault_nop_pred_targ | 2.13 | Fault-carrying NOP has predTarg=fetch_pc |
| PT-199 | test_no_sideband_fault_signals | 8.4 | fd_fetch_fault/fd_fault_seqnum omitted |

### 2.22 Wake from Quiesce (Spec Section 2.19)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| PT-200 | test_wake_from_quiesce | 2.19 | wakeFromQuiesce(tid) sets Running |
| PT-201 | test_wake_from_quiesce_per_thread | 2.19 | Accepts tid parameter (SMT fix) |

---

## 3. FetchCL Top-Level Tests

### 3.1 Construction and Wiring

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| F-1 | test_fetch_cl_construction | 8.8 | FetchCL constructs with correct sub-components |
| F-2 | test_per_thread_instances | 8.8 | PerThreadFetchCL instances created for each thread |
| F-3 | test_interface_ports | 8.8 | All interface ports correctly declared |
| F-4 | test_dyn_inst_pool | 8.6 | Global DynInst pool with credit-based allocation |

### 3.2 SMT Arbiter (RoundRobin) (Spec Section 2.10)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| F-5 | test_round_robin_selection | 2.10 | Threads selected in round-robin order |
| F-6 | test_round_robin_priority_rotation | 2.10 | Priority rotates after each selection |
| F-7 | test_only_eligible_threads | 2.10 | Only Running/IcacheAccessComplete/Idle threads eligible |
| F-8 | test_no_eligible_thread | 2.10 | Returns InvalidThreadID when no eligible threads |
| F-9 | test_single_thread_bypass | 2.10 | Single thread always selected if eligible |
| F-10 | test_activated_thread_in_priority_list | 2.10 | Activated thread always added to arbiter |

### 3.3 Sequence Number Management (Spec Section 2.6)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| F-11 | test_global_seq_num_counter | 2.6 | Single global counter, monotonically increasing |
| F-12 | test_seq_num_width | 2.6 | Counter sized >= 48 bits |
| F-13 | test_seq_num_shared_across_threads | 2.6 | SMT-shared counter |

### 3.4 Fetch-to-Decode Output (Spec Section 3.2, 3.3)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| F-14 | test_fetch_to_decode_valid_signals | 3.2 | fd_valid[MaxWidth] per-instruction valid bits |
| F-15 | test_fetch_to_decode_size | 3.2 | fd_size = number of valid instructions |
| F-16 | test_fetch_to_decode_dyninst_fields | 3.3 | All DynInst fields populated correctly |
| F-17 | test_fetch_to_decode_registered | 4.5 | 1-cycle pipeline register delay |
| F-18 | test_drain_round_robin | 2.7 | Round-robin drain across active threads |
| F-19 | test_drain_rotating_priority | 8.4 | Rotating priority for drain fairness |
| F-20 | test_drain_up_to_decode_width | 2.7 | Up to decodeWidth instructions per cycle |

### 3.5 Global Fetch Status (Spec Section 5.3)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| F-21 | test_active_status | 5.3 | Active when any thread in Running/Squashing/IcacheAccessComplete |
| F-22 | test_inactive_status | 5.3 | Inactive when all threads in wait states |
| F-23 | test_status_transitions | 5.3 | Transitions trigger activateStage/deactivateStage |

### 3.6 Tick Orchestration (Spec Section 2.20)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| F-24 | test_tick_resets_per_cycle_state | 2.20 | numInst=0, issuePipelinedIfetch=false, wroteToTimeBuffer=false |
| F-25 | test_tick_checks_signals | 2.20 | checkSignalsAndUpdate() called for each thread |
| F-26 | test_tick_fetch_loop | 2.20 | fetch() called for selected threads |
| F-27 | test_tick_pipelined_prefetch | 2.20 | pipelineIcacheAccesses() called |
| F-28 | test_tick_drain | 2.20 | fetchQueue drained to decode |
| F-29 | test_tick_activity_tracking | 2.20 | wroteToTimeBuffer tracked |
| F-30 | test_num_inst_global_budget | 2.8 | fetchWidth is total per-cycle budget across all threads |

### 3.7 Backward Bus Signal Processing

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| F-31 | test_from_commit_signals | 3.6 | Commit-originated signals processed |
| F-32 | test_from_decode_signals | 3.6 | Decode-originated signals processed |
| F-33 | test_no_rename_signals | 3.6 | fromRename wire omitted |
| F-34 | test_iew_signals_for_smt_only | 3.6 | IEW signals only for SMT policy |

### 3.8 BAC Resteer Interface (Spec Section 3.7)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| F-35 | test_resteer_dedicated_bundle | 8.5 | Uses dedicated bac_resteer bundle |
| F-36 | test_resteer_includes_ftq_invalidate | 3.7 | bac_resteer_req_invalidate_ftq included |
| F-37 | test_resteer_tid_signal | 3.7 | bac_resteer_req_tid included |
| F-38 | test_resteer_ack_protocol | 8.5 | Waits for ack before issuing new resteer |

---

## 4. Integration Tests

### 4.1 I-Cache Hit Path (Spec Section 2.22)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| I-1 | test_icache_hit_full_path | 2.22 | Running -> ItlbWait -> IcacheWaitResponse -> IcacheAccessComplete -> Running |
| I-2 | test_icache_hit_instruction_extraction | 2.22 | Instructions extracted after cache completion |
| I-3 | test_icache_hit_latency | 4.1 | 2-3 cycles from request to extraction |

### 4.2 I-Cache Miss Path (Spec Section 2.22)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| I-4 | test_icache_miss_full_path | 2.22 | Miss stalls thread until completion |
| I-5 | test_icache_miss_other_thread_independence | 2.22 | Other threads continue independently |
| I-6 | test_icache_nack_retry_full_path | 2.22 | NACK -> IcacheWaitRetry -> retry -> IcacheWaitResponse |

### 4.3 ITLB Miss Path (Spec Section 2.3a)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| I-7 | test_itlb_hit_full_path | 2.3a | 1-cycle ITLB hit |
| I-8 | test_itlb_miss_full_path | 2.3a | Variable-latency ITLB miss |
| I-9 | test_itlb_miss_with_squash | 2.3a | Squash during ITLB walk discards result |
| I-10 | test_itlb_miss_with_fault_and_full_queue | 2.3a | Fault deferral when queue full |

### 4.4 Fetch Redirect (Spec Section 2.24)

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| I-11 | test_commit_squash_redirect | 2.24 | Commit-originated squash redirect timeline |
| I-12 | test_decode_squash_redirect | 2.24 | Decode-originated squash redirect timeline |
| I-13 | test_fetch_resteer_redirect | 2.24 | Fetch-originated redirect timeline |
| I-14 | test_squash_to_resume_latency | 2.24 | 2 cycles minimum squash-to-resume |

### 4.5 SMT Scenarios

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| I-15 | test_smt_round_robin_fetch | 2.10 | Two threads fetch alternately |
| I-16 | test_smt_one_thread_miss_other_continues | 2.22 | Thread A misses, Thread B continues |
| I-17 | test_smt_squash_one_thread | 2.11 | Squash one thread, other continues |
| I-18 | test_smt_fetch_width_budget | 2.8 | fetchWidth shared across threads |

---

## 5. Spec Cross-Check Gap Tests

These tests verify that implementation gaps identified during review are addressed.

| Test ID | Test Name | Spec Reference | Description |
|---------|-----------|----------------|-------------|
| GAP-1 | test_per_thread_cache_blocked | FETCH-C1 | Per-thread cacheBlocked[tid] replaces global flag |
| GAP-2 | test_single_phase_fsm | FETCH-S1 | Single-phase FSM update, IcacheAccessComplete transient |
| GAP-3 | test_fd_size_optional | FETCH-S2 | fd_size derivable from fd_valid[] |
| GAP-4 | test_embedded_fault_only | FETCH-S3 | No sideband fault signals, embedded only |
| GAP-5 | test_wake_from_quiesce_tid | FETCH-M1 | wakeFromQuiesce(tid) accepts tid parameter |
| GAP-6 | test_no_rename_wire | 7.1 | fromRename wire omitted, renameToFetchDelay=0 |
| GAP-7 | test_activated_thread_in_arbiter | 7.2 | Activated thread always added to priority list |
| GAP-8 | test_per_thread_interrupt | FETCH-M4 | bc_interrupt_pending[tid] per-thread |
| GAP-9 | test_decode_branch_signals_not_consumed | FETCH-M5 | bc_decode_branch_mispredict/taken not consumed by Fetch |
| GAP-10 | test_no_fetching_state | 7.1 | Fetching state omitted from FSM |

---

## 6. Implementation Status and Gap Resolution

### 6.1 Implemented and Tested (180 tests passing)

The following test IDs from Sections 2–5 have been implemented in the test files:

**test_per_thread_fetch_cl.py** (121 tests):
- PT-1 through PT-16: Construction, initial state, custom parameters
- PT-20 through PT-24: Reset and clear_states
- PT-30 through PT-42: FetchStatus enum values
- PT-50 through PT-58: do_squash() behavior
- PT-60 through PT-69: build_inst() and drain_fetch_queue()
- PT-70 through PT-74: is_drained()
- PT-80 through PT-81: wake_from_quiesce()
- PT-90 through PT-91: Setter methods
- PT-100 through PT-106: tick() basic behavior
- PT-110 through PT-113: _check_signals_and_update() priority chain
- PT-120 through PT-124: latch_state()
- PT-130 through PT-132: apply_tick_resp()
- PT-140 through PT-144: Internal helpers (_align_to_buffer, _buffer_hit, _num_insts)
- PT-150 through PT-152: _process_cache_completion()
- PT-160 through PT-162: _pipeline_icache_accesses()
- PT-200 through PT-212: Squash handling (clears itlb_req_pc, fault_pending, from wait states, trap pending, interrupt, fault deferral, transitions)
- PT-230 through PT-235: _finish_translation() (stale checks, fault paths, success path)
- PT-250 through PT-252: _process_cache_completion() additional (cache line buffer, buffer PC, offset)
- PT-270 through PT-271: IcacheWaitRetry state
- PT-280 through PT-282: NoGoodAddr and QuiescePending states
- PT-290 through PT-291: predictedBranch

**test_fetch_cl.py** (59 tests):
- F-1 through F-10: Construction, initial state, custom parameters
- F-11 through F-14: Sequence numbers
- F-20 through F-22: StallFlags
- F-25 through F-27: drain_stall/resume
- F-30 through F-35: get_fetching_thread() RoundRobin
- F-40 through F-43: update_fetch_status()
- F-50 through F-53: reset_stage/clear_states
- F-60 through F-62: wake_from_quiesce()
- F-70: InvalidThreadID constant
- F-80 through F-82: _count_fetching_threads()
- F-90 through F-92: _build_per_thread_tick_req()
- F-100 through F-108: Squash handling at FetchCL level (commit squash, decode squash, trap pending, decode block/unblock, priority, PC redirect, queue clear, delayed_commit)
- F-120 through F-121: BAC resteer protocol
- F-140 through F-143: _drain_fetch_queues()

### 6.2 Gap Resolution Log

| Gap ID | Description | Status | Fix Applied |
|--------|-------------|--------|-------------|
| GAP-01 | Commit squash not processed | FIXED | Added backward bus signal processing in FetchCL.tick() step 2 |
| GAP-02 | Decode squash not processed | FIXED | Added bc_decode_squash_to_fetch handling in FetchCL.tick() |
| GAP-03 | Decode block/unblock not processed | FIXED | Added bc_decode_block/unblock_to_fetch in FetchCL.tick() |
| GAP-04 | FTQ consumption/range-checking | PARTIAL | Added FTQ range check in _fetch() (GAP-05), full FTQ pop/mispredict needs integration test |
| GAP-05 | BAC resteer protocol | FIXED | Added FTQ range check + BAC resteer request in _fetch() |
| GAP-06 | NoGoodAddr state entry | FIXED | Added _is_valid_paddr() check in _finish_translation() |
| GAP-07 | QuiescePending state entry | PLACEHOLDER | Added comment placeholder for decoder integration |
| GAP-08 | ITLB stale check incorrect | FIXED | Added _itlb_req_pc tracking for PC match stale check |
| GAP-09 | I-cache stale check incomplete | DOCUMENTED | mem_req_id check documented; FetchCL-level routing handles it |
| GAP-10 | Fault deferral wrong state transition | FIXED | TrapPending instead of Running after fault DynInst |
| GAP-12 | fetchBufferPC/Valid timing | FIXED | Set _next_fetch_buffer_pc in _fetch_cache_line() at ITLB request time |
| GAP-13 | Cache line buffer not populated | FIXED | Added _next_cache_line_valid/pc in _process_cache_completion() |
| GAP-15 | IcacheWaitRetry recovery | FIXED | Added process_icache_retry() method + pt_icache_retry field |
| GAP-17 | FtqWait/QuiescePending in drain stall exclusion | FIXED | Added to exclusion list in Priority 5 |
| GAP-24 | Global fetchWidth budget | FIXED | Changed _fetch() loop to use remaining_budget from global num_inst |
| GAP-27 | pipeline_icache_accesses bypasses fetchCacheLine | FIXED | Added cache_blocked guard |
| GAP-28 | FtqWait/QuiescePending in pipeline suppression | FIXED | Added to suppression list |
| GAP-35 | delayedCommit never cleared | FIXED | Added _next_delayed_commit=False on Squashing→Running |
| GAP-36 | predictedBranch never set | FIXED | Added set_predicted_branch() setter for BAC integration |
| GAP-XX | do_squash clears fault_pending | FIXED | do_squash() now clears _fault_pending_valid and _fault_pending_data |

### 6.3 Remaining Work

| Item | Description | Priority |
|------|-------------|----------|
| Integration tests | I-1 through I-18: Full pipeline path tests (I-cache hit/miss, ITLB, redirect, SMT) | HIGH |
| BAC resteer ack protocol | Full ack-based resteer with resteering flag tracking | MEDIUM |
| FTQ pop/mispredict detection | Full FTQ consumption with popHead failure detection | MEDIUM |
| Quiesce detection | Decoder integration for WFI/CSR quiesce instructions | LOW |
| Backward ctrl bus TimeBuffer | Shared TimeBuffer infrastructure for commit→fetch signals | MEDIUM |
| Full end-to-end simulation | Real PyMTL3 simulation with all stages connected | LOW |
