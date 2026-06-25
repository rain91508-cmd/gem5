# O3 Control (ROB + Commit + Orchestrator) Implementation Plan

> **Specs:** O3_Control_Spec.md, ROB_Block_Spec.md, Commit_Block_Spec.md
> **Skills:** pymtl3-modeling, test-driven-development, writing-plans

**Goal:** Implement the ROB and Commit CL blocks (currently stubs) and create an `O3ControlCL` orchestrator that wires all control sub-blocks (Rename, Commit, RenameMap, FreeList, ROB) together per O3_Control_Spec.

**Architecture:** 5-layer PyMTL3 CL pattern (Layer 1: CalleeIfcCL → pending_*; Layer 4: @update_once → next_*; Layer 5: @update_ff → state_*). Full SMT support (parameterized MaxThreads). Trap/interrupt FSM modeled with hooks (no real ISA execution).

**Scope:** ROB + Commit + o3_control_cl. Rename/RenameMap/FreeList assumed complete; only fix integration bugs.

---

## File Structure

### New files
| File | Responsibility |
|------|----------------|
| `o3/o3_control_cl.py` | O3 Control orchestrator: instantiates Rename, Commit, RenameMap, FreeList, ROB; wires them |
| `o3-block-tests/ROB/__init__.py` | Package marker |
| `o3-block-tests/ROB/conftest.py` | ROB test fixtures and helpers |
| `o3-block-tests/ROB/pytest.ini` | Pytest config |
| `o3-block-tests/ROB/test_rob_cl.py` | ROB unit tests |
| `o3-block-tests/Commit/__init__.py` | Package marker |
| `o3-block-tests/Commit/conftest.py` | Commit test fixtures and helpers |
| `o3-block-tests/Commit/pytest.ini` | Pytest config |
| `o3-block-tests/Commit/test_commit_cl.py` | Commit unit tests |
| `o3-block-tests/O3Control/__init__.py` | Package marker |
| `o3-block-tests/O3Control/conftest.py` | O3Control test fixtures |
| `o3-block-tests/O3Control/pytest.ini` | Pytest config |
| `o3-block-tests/O3Control/test_o3_control_cl.py` | Integration tests |

### Modified files
| File | Change |
|------|--------|
| `o3/rob_cl.py` | Full ROB implementation (replace stub) |
| `o3/commit_cl.py` | Full Commit implementation (replace stub) |
| `o3/interfaces/commit_rob_ifc.py` | Add per-thread signals (rob_head_valid_per_thread, rob_squash_done, rob_entries_changed, rob_youngest_seqnum, etc.) |
| `o3/interfaces/rename_rob_ifc.py` | Add rob_is_full, rob_is_empty per-thread arrays if missing |
| `o3/params.py` | Add commitWidth, CommitPolicy, robPolicy, trapLatency if missing |

---

## Task 1: Interface Extensions

**Files:**
- Modify: `o3/interfaces/commit_rob_ifc.py`
- Modify: `o3/interfaces/rename_rob_ifc.py`
- Modify: `o3/params.py`

### Step 1: Add missing params
Add to `params.py`:
- `commitWidth = 8`
- `CommitPolicy = "RoundRobin"`
- `robPolicy = "Dynamic"`
- `smtROBThreshold = 0`
- `trapLatency = 1`
- `syscallRetryLatency = 10000`
- `partitionSize = ROBSize // MaxThreads` (computed)
- `NumPhysVecElemRegs = 32`

### Step 2: Extend ROBToCommitResp
Add per-thread fields to `commit_rob_ifc.py::ROBToCommitResp`:
- `rob_head_valid_per_thread: List[bool]`
- `rob_head_ready_per_thread: List[bool]`
- `rob_can_commit: bool`
- `rob_squash_done: List[bool]`
- `rob_free_entries_per_thread: List[int]`
- `rob_is_empty_per_thread: List[bool]`
- `rob_entries_changed: List[bool]`
- `rob_youngest_seqnum: List[int]`

### Step 3: Extend RenameROBInsertResp
Add to `rename_rob_ifc.py::RenameROBInsertResp`:
- `rob_is_full_per_thread: List[bool]`
- `rob_is_empty_per_thread: List[bool]`

### Step 4: Verify interfaces compile
Run: `python -c "from o3.interfaces.commit_rob_ifc import *; from o3.interfaces.rename_rob_ifc import *"`

---

## Task 2: ROB Block Implementation (TDD)

**Spec:** ROB_Block_Spec.md Sections 1-7
**Files:**
- Create: `o3-block-tests/ROB/__init__.py`, `conftest.py`, `pytest.ini`, `test_rob_cl.py`
- Modify: `o3/rob_cl.py`

### ROB Internal Data Structures (Spec Section 2.1, 2.2)

**State variables (per-thread):**
- `state_head_ptr[tid]`, `state_tail_ptr[tid]`, `state_count[tid]`
- `state_max_entries[tid]`
- `state_youngest_seqnum[tid]`
- `state_rob_status[tid]` (Idle/Running/ROBSquashing)
- `state_done_squashing[tid]`
- `state_squashed_seqnum[tid]`
- `state_squash_it[tid]`
- `state_walk_ptr[tid]`
- `state_rob_entries[]` - per-entry ROBEntry dataclass

**Pending buffers (Layer 1):**
- `pending_insert_req` (RenameROBInsertReq)
- `pending_commit_req` (CommitToROBReq)
- `pending_wb_update` (WBToROBUpdate)
- `pending_squash_walk_req` (RenameROBSquashWalkReq)

### Test Cases (test_rob_cl.py)

#### TestConstructionAndReset (Spec 6.3)
- test_reset_clears_all_per_thread_state
- test_reset_head_tail_count_zero
- test_reset_rob_status_idle
- test_reset_youngest_seqnum_zero
- test_max_entries_per_policy (Dynamic, Partitioned, Threshold)

#### TestInsert (Spec 3.1)
- test_single_insert
- test_multi_slot_insert_same_thread
- test_insert_when_full_returns_no_ack
- test_insert_advances_tail_and_count
- test_insert_updates_youngest_seqnum
- test_insert_ack_combinational
- test_insert_smt_dynamic_policy
- test_insert_smt_partitioned_policy

#### TestHeadRead (Spec 3.2)
- test_head_read_empty_returns_invalid
- test_head_read_returns_oldest_entry
- test_head_ready_reflects_can_commit
- test_head_valid_per_thread

#### TestRetire (Spec 3.2)
- test_retire_single
- test_retire_multiple_up_to_commit_width
- test_retire_squashed_drains_silently
- test_retire_advances_head_and_decrements_count
- test_retire_count_actual
- test_retire_entries_changed_pulse

#### TestWBUpdate (Spec 3.3)
- test_wb_set_completed
- test_wb_set_can_commit
- test_wb_fault_stored
- test_wb_discarded_if_squashed
- test_wb_misc_reg_val_stored

#### TestClearCanCommit (Spec 3.4)
- test_clear_can_commit_on_head
- test_clear_then_wb_reasserts

#### TestSquash (Spec 3.5)
- test_squash_empty_rob_fast_path
- test_squash_initiates_walk
- test_squash_marks_entries_younger_than_seqnum
- test_squash_walk_multi_cycle
- test_squash_done_signal
- test_squash_does_not_change_head_tail_count
- test_squash_new_request_restarts_walk

#### TestSquashRecoveryWalk (Spec 3.6)
- test_walk_returns_youngest_to_oldest
- test_walk_streaming_response
- test_walk_done_with_last_beat
- test_walk_abort_on_new_squash
- test_walk_arch_reg_and_phys_reg_fields

#### TestFindBySeqNum (Spec 3.7)
- test_find_existing
- test_find_not_found
- test_find_in_multi_entry

#### TestFreeEntryQuery (Spec 3.8)
- test_free_entries_dynamic_policy
- test_free_entries_partitioned_policy
- test_free_entries_threshold_policy
- test_is_full_per_thread
- test_is_empty_per_thread

#### TestSMTArbitration (Spec 2.3)
- test_dynamic_round_robin_insert
- test_empty_thread_priority

#### TestFSM (Spec 6.2)
- test_idle_to_running_on_insert
- test_running_to_squashing
- test_squashing_to_running_on_done

### Implementation Approach

**Layer 1 (CalleeIfcCL):** Three callee methods:
- `rob_insert` (from Rename) — buffers `RenameROBInsertReq`, returns `RenameROBInsertResp` combinationally
- `rob_commit` (from Commit) — buffers `CommitToROBReq`, returns `ROBToCommitResp` combinationally
- `rob_wb_update` (from WB) — buffers `WBToROBUpdate`
- `rob_squash_walk` (from Rename) — buffers `RenameROBSquashWalkReq`, returns `RenameROBSquashWalkResp` combinationally

**Layer 4 (@update_once `up_rob`):** Process pending ops in priority:
1. Squash walk (if active, advance walk_ptr, produce streaming response)
2. Squash invalidation (if active, advance squash_it)
3. WB updates (locate by seqnum, update entry fields)
4. Clear can_commit
5. Insert (allocate at tail)
6. Retire (advance head)

All writes go to `next_*` state variables.

**Layer 5 (@update_ff `up_rob_ff`):** Reset or commit `next_*` → `state_*`.

**Key design:** ROB entries stored as a flat array of `ROBEntry` dataclass objects, indexed by `(base[tid] + ptr) % ROBSize`. SeqNum→slot lookup via linear scan (bounded by ROBSize, using range loops).

---

## Task 3: Commit Block Implementation (TDD)

**Spec:** Commit_Block_Spec.md Sections 1-8
**Files:**
- Create: `o3-block-tests/Commit/__init__.py`, `conftest.py`, `pytest.ini`, `test_commit_cl.py`
- Modify: `o3/commit_cl.py`

### Commit Internal Data Structures (Spec Section 2)

**State variables:**
- Per-thread: `state_commit_status[tid]` (Running/ROBSquashing/TrapPending/SquashAfterPending)
- Per-thread: `state_pc[tid]`, `state_youngest_seqnum[tid]`, `state_last_committed_seqnum[tid]`
- Per-thread: `state_trap_in_flight[tid]`, `state_trap_pending[tid]`
- Per-thread: `state_committed_stores[tid]`, `state_check_empty_rob[tid]`
- Per-thread: `state_changed_rob_num_entries[tid]`
- Per-thread: `state_squash_after_seqnum[tid]`, `state_squash_after_pc[tid]`
- Per-thread: `state_no_squash_from_tc[tid]`
- Per-thread: `state_fip_fifo[tid]` (list of PhysRegId)
- Per-thread: `state_can_handle_interrupts[tid]`
- Per-thread: `state_avoid_quiesce_live_lock[tid]`
- Per-thread: `state_trap_squash[tid]`, `state_tc_squash[tid]`
- Global: `state_drain_pending`, `state_drain_imminent`
- Global: `state_interrupt[tid]`, `state_selected_thread`

**Pending buffers:**
- `pending_iew` (IEWToCommitReq)
- `pending_rob_resp` (ROBToCommitResp)
- `pending_backward_ctrl` (BackwardCtrlBus)
- `pending_fip_write` (RenameCommitFIPWriteReq)

**CallerIfcCL ports:**
- `rob_req` (→ ROB: CommitToROBReq → ROBToCommitResp)
- `cmt_rmap_req` (→ RenameMap: CommitRenameMapReq → CommitRenameMapResp)
- `cmt_fl_req` (→ FreeList: CommitFreeListReq)
- `cpu_trap` (→ CPU trap hook)
- `bc_out` (→ backward bus output)

### Test Cases (test_commit_cl.py)

#### TestConstructionAndReset (Spec 8)
- test_reset_commit_status_running
- test_reset_pc
- test_reset_seqnums_zero
- test_reset_trap_flags
- test_reset_fip_fifo_empty
- test_reset_drain_flags
- test_reset_can_handle_interrupts

#### TestNormalCommit (Spec 3.3, 3.4)
- test_commit_single_instruction
- test_commit_multiple_up_to_width
- test_commit_updates_renamemap
- test_commit_frees_prev_phys_reg_to_freelist
- test_commit_retires_rob_head
- test_commit_broadcasts_done_seqnum
- test_commit_store_sets_committed_stores
- test_commit_advances_pc
- test_commit_no_dest_no_freelist_update

#### TestSquashedHeadRetirement (Spec 3.2 step 6)
- test_squashed_head_silently_retired
- test_squashed_head_no_arch_effect

#### TestNonSpeculative (Spec 3.5)
- test_non_spec_broadcasts_seqnum
- test_non_spec_clears_can_commit
- test_non_spec_strictly_ordered_load
- test_non_spec_stalls_when_stores_pending
- test_non_spec_retries_after_wb

#### TestFaultTrap (Spec 3.6)
- test_fault_guard_not_met_stalls
- test_fault_guard_met_triggers_trap
- test_trap_sets_trap_pending
- test_trap_fsm_to_rob_squashing
- test_trap_latency_delay
- test_syscall_retry_latency

#### TestIEWSquash (Spec 3.7)
- test_iew_squash_validates_age
- test_iew_squash_too_young_ignored
- test_iew_squash_drives_rob_squash_req
- test_iew_squash_sets_bc_squash_inst
- test_iew_mispredict_sets_bc_mispredict_inst
- test_iew_squash_include_squash_inst

#### TestSquashAfter (Spec 3.8)
- test_squash_after_phase1_commits
- test_squash_after_phase2_squashes
- test_squash_after_drain_boundary

#### TestEmptyROB (Spec 3.9)
- test_empty_rob_four_way_conjunction
- test_empty_rob_requires_check_empty_rob
- test_empty_rob_stores_pending_blocks

#### TestFIPDrain (Spec 3.10)
- test_fip_writes_from_rename
- test_fip_drains_to_freelist
- test_fip_commit_frees_have_priority
- test_fip_min_reservation

#### TestInterrupt (Spec 3.11)
- test_interrupt_capture
- test_interrupt_process_when_rob_empty
- test_interrupt_bc_interrupt_pending
- test_drain_imminent_suppresses_interrupt

#### TestDrain (Spec 3.12)
- test_drain_request_sets_drain_pending
- test_drain_boundary_squash_after
- test_drain_imminent_disables_interrupts
- test_drain_resume_clears

#### TestSMTArbitration (Spec 2.4)
- test_round_robin_selection
- test_oldest_ready_selection
- test_exiting_thread_priority

#### TestBackwardBus (Spec 1.6)
- test_bc_squash_broadcast
- test_bc_done_seqnum
- test_bc_free_rob_entries
- test_bc_rob_empty_pulse
- test_bc_used_rob
- test_bc_serialize_after_active
- test_bc_non_spec_seqnum

### Implementation Approach

**Layer 1 (CalleeIfcCL):** Four callee methods:
- `iew_from` (IEWToCommitReq) — buffers squash/redirect
- `rob_resp` (ROBToCommitResp) — buffers ROB responses
- `backward_ctrl_in` (BackwardCtrlBus) — buffers incoming bus (for has_stores_to_wb etc.)
- `fip_write` (RenameCommitFIPWriteReq) — buffers FIP pushes from Rename

**Layer 4 (@update_once `up_commit`):** Per-cycle pipeline:
1. Clear per-cycle flags
2. Capture interrupt (if pending)
3. Process squash sources (trap > TC > squashAfter > IEW)
4. Continue ROB squash (if ROBSquashing)
5. If not all squashing: commitInsts() loop
   - SMT thread selection
   - Head read (via rob_req CallerIfcCL)
   - Eligibility check
   - commitHead() — RenameMap update, FreeList reclaim, ROB retire
   - Non-speculative handling
   - Fault/trap handling
6. FIP drain to FreeList
7. Broadcast backward bus

**Layer 5 (@update_ff `up_commit_ff`):** Reset or commit `next_*` → `state_*`.

---

## Task 4: O3ControlCL Orchestrator (TDD)

**Spec:** O3_Control_Spec.md Sections 1-5
**Files:**
- Create: `o3/o3_control_cl.py`
- Create: `o3-block-tests/O3Control/__init__.py`, `conftest.py`, `pytest.ini`, `test_o3_control_cl.py`
- Modify: `o3/o3_core_cl.py` (use O3ControlCL)

### O3ControlCL Structure

Instantiates:
- `s.rename = RenameCL(...)` (existing)
- `s.commit = CommitCL(...)` (new)
- `s.rename_map = RenameMapCL(...)` (existing)
- `s.free_list = FreeListCL(...)` (existing)
- `s.rob = ROBCL(...)` (new)

Wiring:
- Rename.rob_insert → ROB (insert)
- ROB → Rename.rob_squash_walk (walk response)
- Rename.cmt_fip_write → Commit.fip_write
- Commit.rob_req → ROB (read/retire/squash/find/clear)
- Commit.cmt_rmap_req → RenameMap.commit_set_req
- Commit.cmt_fl_req → FreeList.free_req
- Rename.rename_map → RenameMap (internal, already wired in RenameCL)
- RenameMap.free_list → FreeList (internal, already wired in RenameMapCL)

External interfaces (exported):
- `decode_from` (→ Rename.decode_from)
- `rename_to_iew` (← Rename.rename_to_iew)
- `iew_from` (→ Commit.iew_from)
- `rob_wb_update` (→ ROB.rob_wb_update)
- `backward_ctrl_in` / `backward_ctrl_out`

### Test Cases (test_o3_control_cl.py)

#### TestConstructionAndReset
- test_construction_instantiates_all_sub_blocks
- test_reset_clears_all_state

#### TestEndToEndRenameCommit
- test_instruction_flows_rename_to_commit
- test_renamed_instruction_inserted_into_rob
- test_committed_instruction_frees_phys_reg
- test_commit_updates_arch_map

#### TestSquashRecovery
- test_iew_squash_triggers_rename_map_restore
- test_squash_walk_restores_prev_phys_reg
- test_fip_drains_after_squash_complete

#### TestBackwardBusPropagation
- test_commit_squash_reaches_rename
- test_rob_empty_reaches_rename

---

## Task 5: cl_checker Validation

**Files:** All new/modified `.py` files

Run: `python -m cl_checker --exclude R30 o3/rob_cl.py o3/commit_cl.py o3/o3_control_cl.py`

Fix all violations except R30 (interface composition, waived).

---

## Task 6: Cross-Check and Gap Analysis

Review each spec section against implementation:
1. ROB_Block_Spec: all 8 functionalities (3.1-3.8) + timing + FSM
2. Commit_Block_Spec: all 12 functionalities (3.1-3.12) + FSM + timing
3. O3_Control_Spec: data flow (3.1-3.5) + key events (4.1-4.7) + backward bus

Add tests for any gaps found. Re-run cl_checker.
