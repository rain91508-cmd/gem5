# FTQ (Fetch Target Queue) Test Plan

> **Spec reference:** `docs/block_spec/FTQ_Block_Spec.md`
> **gem5 reference:** `src/cpu/o3/ftq.hh`, `src/cpu/o3/ftq.cc`
> **Implementation:** `src/cpu/pyo3/pymtl3/o3/ftq_cl.py`
> **Test location:** `src/cpu/pyo3/pymtl3/o3-block-tests/FTQ/`

---

## 1. Test Scope

This test plan covers all functionality defined in the FTQ Block Spec, organized by spec section. Each test group maps to a specific spec section and verifies the documented behavior.

### Design Decisions (from grilling session)

| Decision | Choice | Spec Reference |
|----------|--------|---------------|
| Sub-block decomposition | Single FTQCL component | Section 9.6 |
| Interface style | CL interfaces with dataclasses | Section 3.1-3.6 |
| SRAM banking | Shared buffer with tid filtering | Section 7.1 (deviation) |
| popHead failure | Full failure semantics with fail_reason | Section 2.3.2 |
| Backward iteration | Synchronous for_all_backward() | Section 3.5.1 (deviation) |
| invalidate() | Only if non-empty | Section 2.5 |
| CL decorators | @update_once reads, @update_ff writes | Section 9.7 |
| ftq_head_reg | With 1-cycle bubble after popHead() | Section 2.7 |
| Control arbitration | squash > lock > invalidate | Section 4.2.1 |
| Dead code | Strict spec compliance (omit ftq_empty, forAllForward, Full status, actually_taken, seqnum bypass) | Section 9.3 |
| Interface files | Separate files per interface | Section 3.1-3.6 |

---

## 2. Test Groups

### Group 1: Construction and Reset (Spec Section 2.9)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T1.1 | test_construct_default | FTQCL constructs with default parameters (ftq_entries=8, max_threads=1) | Section 6 |
| T1.2 | test_construct_custom | FTQCL constructs with custom parameters | Section 6 |
| T1.3 | test_initial_state | After construction: empty, not full, not locked, ready, head not valid | Section 2.9 |
| T1.4 | test_reset_clears_all | Reset clears all entries, resets head/tail/count, sets all threads to Valid | Section 2.9 |
| T1.5 | test_reset_initial_signals | After reset: head_valid=0, head_ready=0, full=0, ready=1, locked=0 | Section 2.9 |
| T1.6 | test_status_enum_values | Status enum values match spec: Invalid=0, Valid=1, Locked=2 | Section 5.3 |

### Group 2: Insert Operations (Spec Section 2.2, 3.1)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T2.1 | test_insert_single | Insert a single entry, verify count=1, not empty | Section 2.2 |
| T2.2 | test_insert_multiple | Insert multiple entries up to capacity | Section 2.2 |
| T2.3 | test_insert_full_fails | Insert when FTQ is full returns False | Section 2.2 |
| T2.4 | test_insert_invalid_fails | Insert when FTQ status is INVALID returns False | Section 2.2 |
| T2.5 | test_insert_fields | Verify all fields are correctly stored in the entry | Section 2.1 |
| T2.6 | test_insert_empty_makes_head_valid | Insert into empty queue makes head_valid=1 immediately (data forwarding) | Section 2.7 |
| T2.7 | test_insert_full_status | After filling, is_full returns True | Section 2.8 |
| T2.8 | test_insert_locked_accepted | Insert when FTQ is Locked is accepted (BAC prevents this, FTQ does not reject) | Section 2.6.1 |
| T2.9 | test_insert_bpu_history_valid_implicit | bpu_history_valid is implicit True at insertion (not carried on bac_to_ftq) | Section 2.1 |
| T2.10 | test_insert_seqnum_forwarding | ft_seqnum is forwarded from bac_to_ftq to head_reg on insert into empty queue | Section 9.2 |

### Group 3: ReadHead Operations (Spec Section 2.3.1, 3.2)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T3.1 | test_read_head_returns_entry | readHead returns the head entry for a thread | Section 2.3.1 |
| T3.2 | test_read_head_empty | readHead returns None when queue is empty | Section 2.3.1 |
| T3.3 | test_read_head_invalid | readHead returns None when FTQ is Invalid | Section 2.3.1 |
| T3.4 | test_read_head_locked | readHead returns the head entry when FTQ is Locked (Locked != Invalid) | Section 2.3.1 |
| T3.5 | test_read_head_correct_thread | readHead returns the correct thread's head entry in SMT | Section 2.3.1 |
| T3.6 | test_read_head_not_valid_after_pop | readHead returns None during 1-cycle bubble after popHead | Section 2.7 |
| T3.7 | test_head_ready_signal | head_ready is True when Valid and non-empty, False otherwise | Section 3.2 |

### Group 4: PopHead Operations (Spec Section 2.3.2, 3.4)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T4.1 | test_pop_head_success | popHead succeeds when bpu_history_valid=0 and not Locked | Section 2.3.2 |
| T4.2 | test_pop_head_failure_case1 | popHead fails when bpu_history_valid=1; FTQ -> Invalid, entry NOT removed | Section 2.3.2 |
| T4.3 | test_pop_head_failure_case2 | popHead fails when Locked; FTQ -> Invalid, entry IS removed | Section 2.3.2 |
| T4.4 | test_pop_head_fail_reason | PopHeadResp.fail_reason correctly encodes 0 (bpu_history) or 1 (Locked) | Section 3.4 |
| T4.5 | test_pop_head_advances_head | Successful popHead advances head pointer | Section 2.3.2 |
| T4.6 | test_pop_head_empty_queue | popHead on empty queue returns failure (precondition violation) | Section 2.3.2 |
| T4.7 | test_pop_head_bubble | After successful popHead, head_valid is deasserted for 1 cycle | Section 2.7 |
| T4.8 | test_pop_head_empties_queue | popHead that empties the queue: head_valid stays deasserted | Section 2.7 |
| T4.9 | test_pop_head_fifo_order | Entries are consumed in FIFO order | Section 2.3.2 |
| T4.10 | test_pop_head_case1_deasserts_head_valid | popHead Case 1 (bpu_history_valid) deasserts head_valid | Section 2.7 |
| T4.11 | test_pop_head_case1_clears_sram_read_pending | popHead Case 1 clears sram_read_pending (no bubble) | Section 2.7 |

### Group 5: Squash Operations (Spec Section 2.4, 3.5)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T5.1 | test_squash_clears_entries | Squash clears all entries for the thread | Section 2.4 |
| T5.2 | test_squash_sets_valid | Squash restores FTQ to Valid state | Section 2.4 |
| T5.3 | test_squash_resets_pointers | Squash resets head/tail/count pointers | Section 2.4 |
| T5.4 | test_squash_from_invalid | Squash from Invalid state restores Valid | Section 5.4.6 |
| T5.5 | test_squash_from_locked | Squash from Locked state restores Valid | Section 5.4.6 |
| T5.6 | test_squash_preserves_other_thread | Squashing tid=0 does not affect tid=1 entries | Section 2.4 |
| T5.7 | test_squash_deasserts_head_valid | Squash deasserts head_valid | Section 2.7 |
| T5.8 | test_squash_single_cycle | Squash completes in a single cycle (pointer reset) | Section 2.4 |
| T5.9 | test_squash_preserves_other_thread_head_reg | Squashing one thread preserves another thread's head_reg | Section 2.7 |

### Group 6: Invalidate Operations (Spec Section 2.5, 3.3)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T6.1 | test_invalidate_non_empty | Invalidate on non-empty queue sets Invalid | Section 2.5 |
| T6.2 | test_invalidate_empty_noop | Invalidate on empty queue is a no-op | Section 2.5 |
| T6.3 | test_invalidate_preserves_entries | Invalidate does NOT clear entries | Section 2.5 |
| T6.4 | test_invalidate_blocks_read_head | After invalidate, readHead returns None | Section 2.5 |
| T6.5 | test_invalidate_idempotent | Calling invalidate when already Invalid is a no-op | Section 2.5 |
| T6.6 | test_invalidate_deasserts_head_valid | Invalidate deasserts head_valid when non-empty | Section 2.7 |
| T6.7 | test_invalidate_empty_does_not_deassert_head_valid | Invalidate on empty queue does not deassert head_valid | Section 2.7 |

### Group 7: Lock/Unlock Operations (Spec Section 2.6, 3.5)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T7.1 | test_lock_sets_locked | Lock sets FTQ to Locked state | Section 2.6.1 |
| T7.2 | test_lock_head_accessible | Head entry remains accessible via readHead when Locked | Section 2.6.1 |
| T7.3 | test_lock_is_ready | isReady returns True for Locked (Locked != Invalid) | Section 2.6.1 |
| T7.4 | test_unlock_is_noop | Unlock is a no-op per spec Section 2.6.2 | Section 2.6.2 |
| T7.5 | test_unlock_not_locked_noop | Unlock when not locked is a no-op | Section 2.6.2 |
| T7.6 | test_lock_pop_head_failure | popHead on Locked FTQ fails with fail_reason=1 (Case 2) | Section 2.6.2 |
| T7.7 | test_lock_resolves_via_pop_head_squash | Lock resolves through popHead failure → invalidate → squash path | Section 2.6.2 |

### Group 8: ResetState Operations (Spec Section 2.9)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T8.1 | test_reset_state_clears_entries | resetState clears entries for the thread | Section 2.9 |
| T8.2 | test_reset_state_sets_valid | resetState sets status to Valid | Section 2.9 |
| T8.3 | test_reset_state_unlocks | resetState unlocks if Locked | Section 2.9 |
| T8.4 | test_reset_state_preserves_other_thread | resetState only clears specified thread's entries | Section 2.9 |

### Group 9: Status Queries (Spec Section 2.8, 3.6)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T9.1 | test_is_full | isFull returns correct status as entries are added | Section 2.8 |
| T9.2 | test_is_ready | isReady reflects Valid/Invalid status | Section 2.8 |
| T9.3 | test_is_locked | isLocked reflects Locked status | Section 2.8 |
| T9.4 | test_is_head_ready | isHeadReady combines non-Invalid and non-empty | Section 2.8 |
| T9.5 | test_num_free_entries | numFreeEntries returns FTQSize - count | Section 2.8 |
| T9.6 | test_size | size returns current count | Section 2.8 |
| T9.7 | test_is_empty | isEmpty returns True when no entries for tid | Section 2.8 |
| T9.8 | test_is_empty_per_thread | isEmpty is per-thread | Section 2.8 |

### Group 10: Backward Iteration (Spec Section 2.11, 3.5.1)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T10.1 | test_for_all_backward_order | Iterates entries from tail to head (youngest to oldest) | Section 2.11 |
| T10.2 | test_for_all_backward_empty | Backward iteration on empty FTQ does nothing | Section 2.11 |
| T10.3 | test_for_all_backward_single | Backward iteration with single entry | Section 2.11 |
| T10.4 | test_for_all_backward_clears_bpu_history | Iteration callback can clear bpu_history_valid flags | Section 2.11 |
| T10.5 | test_for_all_backward_correct_thread | Only iterates entries for the specified thread | Section 2.11 |

### Group 11: Control Signal Arbitration (Spec Section 4.2.1)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T11.1 | test_squash_overrides_invalidate | Squash takes priority over invalidate when both asserted | Section 4.2.1 |
| T11.2 | test_squash_overrides_lock | Squash takes priority over lock when both asserted | Section 4.2.1 |
| T11.3 | test_lock_overrides_invalidate | Lock takes priority over invalidate when both asserted | Section 4.2.1 |
| T11.4 | test_squash_from_any_state | Squash restores Valid from any state (Invalid, Locked, Valid) | Section 5.4.6 |

### Group 12: Head Register and SRAM Read Bubble (Spec Section 2.7)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T12.1 | test_head_reg_initially_invalid | head_valid is 0 after construction/reset | Section 2.7 |
| T12.2 | test_head_reg_set_on_insert | Insert into empty queue sets head_valid=1 immediately | Section 2.7 |
| T12.3 | test_head_reg_bubble_after_pop | After successful popHead, head_valid=0 for 1 cycle | Section 2.7 |
| T12.4 | test_head_reg_valid_next_cycle | After 1-cycle bubble, head_valid=1 with new head data | Section 2.7 |
| T12.5 | test_head_reg_deasserted_on_invalidate | Invalidate deasserts head_valid | Section 2.7 |
| T12.6 | test_head_reg_deasserted_on_squash | Squash deasserts head_valid | Section 2.7 |
| T12.7 | test_head_reg_forward_on_insert_empty | Data forwarding from bac_to_ftq on insert into empty queue | Section 2.7 |
| T12.8 | test_head_reg_seqnum_forwarded | ft_seqnum is forwarded to head_reg on insert into empty queue | Section 9.2 |

### Group 13: SMT Multi-Thread (Spec Section 2.7)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T13.1 | test_squash_preserves_other_thread | Squashing tid=0 does not clear tid=1 entries | Section 2.7 |
| T13.2 | test_dequeue_correct_thread | Dequeue returns correct thread's entry | Section 2.7 |
| T13.3 | test_is_empty_per_thread | is_empty reflects per-thread state | Section 2.7 |
| T13.4 | test_is_full_global | is_full reflects global buffer capacity | Section 2.7 |
| T13.5 | test_insert_rejected_when_invalid | Insert rejected when specific thread is Invalid | Section 2.7 |
| T13.6 | test_reset_state_preserves_other_thread | resetState only clears specified thread | Section 2.7 |
| T13.7 | test_per_thread_status | Each thread has independent status | Section 2.7 |
| T13.8 | test_per_thread_head_reg | Each thread has independent head register | Section 2.7 |

### Group 14: Recovery Timing (Spec Section 4.3)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T14.1 | test_bac_initiated_squash_recovery | BAC squash: Invalid -> Valid in same cycle | Section 4.3.1 |
| T14.2 | test_fetch_initiated_recovery | Fetch invalidate -> BAC squash: Invalid -> Valid in next cycle | Section 4.3.2 |
| T14.3 | test_lock_squash_recovery | Lock -> popHead failure -> squash recovery | Section 4.3.3 |
| T14.4 | test_pop_head_failure_triggers_invalidate | popHead failure Case 1 sets Invalid, then BAC squash restores Valid | Section 4.3.2 |

### Group 15: FTQ Entry Computed Properties (Spec Section 2.1)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T15.1 | test_entry_start_address | startAddress() returns start_pc | Section 2.1 |
| T15.2 | test_entry_end_address | endAddress() returns end_pc | Section 2.1 |
| T15.3 | test_entry_size | size() returns end_pc - start_pc | Section 2.1 |
| T15.4 | test_entry_in_range | inRange(addr) checks both bounds inclusive | Section 2.1 |
| T15.5 | test_entry_is_exit_inst | isExitInst(addr) checks addr == end_pc | Section 2.1 |
| T15.6 | test_entry_is_exit_branch | isExitBranch(addr) checks addr == end_pc && is_branch | Section 2.1 |
| T15.7 | test_entry_has_exceeded | hasExceeded(addr) checks addr > end_pc | Section 2.1 |

### Group 16: Concurrent Operations (Spec Section 4.4)

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T16.1 | test_concurrent_insert_pop | Insert and popHead in same cycle: both succeed | Section 4.4 |
| T16.2 | test_concurrent_insert_squash | Insert and squash in same cycle: squash wins | Section 4.2.1 |
| T16.3 | test_concurrent_pop_invalidate | popHead and invalidate in same cycle | Section 4.2.1 |

### Group 17: Edge Cases

| Test ID | Test Name | Description | Spec Ref |
|---------|-----------|-------------|----------|
| T17.1 | test_single_entry_queue | FTQ with ftq_entries=1: insert, read, pop cycle | Section 6 |
| T17.2 | test_wrap_around | Circular buffer wraps around correctly | Section 7.1 |
| T17.3 | test_insert_after_squash | Insert works correctly after squash restores Valid | Section 2.4 |
| T17.4 | test_multiple_squashes | Multiple squash operations in sequence | Section 2.4 |
| T17.5 | test_bpu_history_valid_lifecycle | bpu_history_valid=1 at insert, cleared by squashBpuHistories | Section 2.1 |
| T17.6 | test_seqnum_not_stored_in_sram | ft_seqnum is not stored in FTQ SRAM entries (bypass design) | Section 9.2 |

---

## 3. Test Infrastructure

### Test Directory Structure

```
src/cpu/pyo3/pymtl3/o3-block-tests/FTQ/
├── __init__.py
├── conftest.py          # Mock pymtl3, factory helpers
├── pytest.ini           # Pytest configuration
├── test_ftq_cl.py       # Main FTQCL tests (Groups 1-17)
```

### Mock PyMTL3 Infrastructure

The conftest.py will provide:
- Mock pymtl3 module with Component, CalleeIfcCL, CallerIfcCL, update_once, update_ff, update
- Factory helpers: `make_ftq()`, `make_ftq_insert_req()`, `make_pop_head_req()`, `make_read_head_req()`
- Cycle simulation helper: `tick_ftq()` to advance one cycle (process @update_ff)

### Key Testing Patterns

1. **Combinational reads**: Test immediately after state changes (same cycle)
2. **Registered updates**: Test after tick (next cycle) for @update_ff changes
3. **Head register bubble**: Verify head_valid=0 during bubble cycle, then head_valid=1 next cycle
4. **SMT isolation**: Test with max_threads=2 to verify per-thread independence

---

## 4. Spec Coverage Matrix

| Spec Section | Test Group | Coverage |
|-------------|------------|----------|
| 2.1 FTQ Entry Structure | T2.5, T15.1-T15.7 | Full |
| 2.2 Enqueue (insert) | T2.1-T2.8 | Full |
| 2.3.1 readHead | T3.1-T3.7 | Full |
| 2.3.2 popHead | T4.1-T4.9 | Full |
| 2.4 Squash | T5.1-T5.8 | Full |
| 2.5 Invalidate | T6.1-T6.6 | Full |
| 2.6 Lock/Unlock | T7.1-T7.6 | Full |
| 2.7 Per-Thread State | T12.1-T12.7, T13.1-T13.8 | Full |
| 2.8 Query Operations | T9.1-T9.6 | Full |
| 2.9 Reset | T1.4-T1.5, T8.1-T8.4 | Full |
| 2.10 Drain | (Implicit via is_empty) | Partial |
| 2.11 Iterator | T10.1-T10.5 | Full |
| 3.1 bac_to_ftq | T2.1-T2.8 | Full |
| 3.2 ftq_to_fetch | T3.1-T3.7 | Full |
| 3.3 Fetch control | T6.1-T6.6 | Full |
| 3.4 pop_head interface | T4.1-T4.9 | Full |
| 3.5 BAC control | T5.1-T5.8, T7.1-T7.6 | Full |
| 3.5.1 Iteration | T10.1-T10.5 | Full |
| 3.6 Status signals | T9.1-T9.6 | Full |
| 4.2.1 Arbitration | T11.1-T11.4 | Full |
| 4.3 Recovery timing | T14.1-T14.4 | Full |
| 4.4 Concurrent ops | T16.1-T16.3 | Full |
| 5.2 State machine | T5.1-T5.8, T6.1-T6.6, T7.1-T7.6 | Full |
| 9.2 Design choices | All groups | Full |
| 9.3 Dead code | (Verified by absence) | Full |
