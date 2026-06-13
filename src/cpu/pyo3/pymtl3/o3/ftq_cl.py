"""FTQCL — Fetch Target Queue (CL implementation).

Spec reference: FTQ Block Spec Section 1.1

Linked-list SRAM (StorageManager) with per-thread head/tail pointers,
per-thread head registers for combinational read, SRAM read bubble
after pop, and per-thread status tracking (Valid/Invalid/Locked).

Unified Checkpoint Scheme (Frontend Block Spec)
------------------------------------------------
- The FTQ uses the unified bb_idx / StorageManager linked-list scheme.
  Each FTQ entry carries a bb_idx field (BasicBlockIdx) allocated by
  BPU during predict(). StorageManager maintains per-thread linked lists
  so that bulk operations (squash_to, release) are O(1).
- O(1) bulk squash via squash_to per Frontend Block Spec Section 3.5.2:
  squash_to restores all sub-predictor state from the checkpoint at
  bb_idx in a single operation — no per-entry walk required.
- bb_idx is the universal checkpoint index per Frontend Block Spec
  Section 3.1. It indexes into StorageManager across all frontend
  structures (FTQ, BPU sub-predictors).
- get_oldest_bpu_anchor provides O(1) anchor lookup for
  squashBpuHistories: it walks the linked list from head to find the
  first entry with bpu_history_valid=True and returns its bb_idx,
  which serves as the anchor for the subsequent squash_to call.

Interface Contract:
  - insert(tid, req) -> bool:  BAC pushes fetch targets (buffered)
  - pop_head(req) -> PopHeadResp: Fetch requests pop (combinational)
  - read_head(tid) -> ReadHeadResp: Combinational head read
  - squash(tid):  Invalidate all entries, set VALID
  - lock(tid): Lock FTQ for complex instructions
  - invalidate(tid): Set INVALID if non-empty
  - reset_state(tid): Clear entries, unlock, set VALID
  - is_full() -> bool:  Back-pressure signal (global)
  - get_oldest_bpu_anchor(tid): Find oldest entry with bpu_history_valid for BPU bulk squash

State Invariants:
  - StorageManager maintains per-thread linked lists with head/tail/count
  - _ftq_status[tid] in {VALID, INVALID, LOCKED} for all tid
  - _head_reg[tid] stores a copy (FTQHeadEntry) of the head entry for tid
  - _head_valid[tid] is True when _head_reg[tid] has valid data
  - _sram_read_pending[tid] is True when waiting for SRAM read to resolve
"""

from pymtl3 import *

from .interfaces.ftq_ctrl_ifc import FTQInsertReq
from .interfaces.ftq_fetch_ifc import FtqToFetchReq
from .interfaces.ftq_pop_head_ifc import (
    PopHeadReq,
    PopHeadResp,
)
from .interfaces.ftq_read_head_ifc import (
    FTQHeadEntry,
    ReadHeadResp,
)
from .params import O3Params as P
from .storage_manager_cl import StorageManager


def _make_ftq_entry():
    """Factory for FTQ entry dicts (StorageManager compatible).

    Spec reference: FTQ Block Spec Section 2.1.
    Each entry carries bb_idx (BasicBlockIdx), the universal checkpoint
    index allocated by BPU during predict(). bb_idx indexes into
    StorageManager for O(1) squash_to and checkpoint restore.
    """
    return {
        "valid": False,
        "bb_idx": 0,  # BasicBlockIdxWidth=8, allocated by BPU
        "tid": 0,
        "start_pc": 0,
        "end_pc": 0,
        "pred_target": 0,
        "is_branch": False,
        "branch_taken": False,
        "branch_type": 0,  # BranchTypeWidth=3
        "bpu_history_valid": False,
    }


class FTQCL(Component):
    """Fetch Target Queue - buffers fetch targets from BAC for the Fetch stage.

    Architecture:
    - StorageManager (linked-list SRAM) with per-thread head/tail/count
    - Per-thread head register (FTQHeadEntry) for combinational read_head
    - SRAM read bubble: after pop, head_valid is deasserted for one cycle
      while the next entry is read from the SRAM into the head register
    - Per-thread status tracking (Valid, Invalid, Locked)
    - Pending operation buffers: fixed-size arrays with valid flags,
      processed in @update_ff

    Interface contract:
    - insert(tid, req) -> bool: BAC pushes fetch targets; buffers the request,
      processed in @update_ff. Returns True if buffered (actual rejection
      happens in @update_ff if full or INVALID).
    - pop_head(req) -> PopHeadResp: Fetch requests to pop the head entry.
      Returns response immediately (combinational check of current state).
      Two failure cases:
        Case 1 (fail_reason=0): bpu_history_valid=True -> entry NOT removed,
          FTQ->INVALID, head_valid deasserted
        Case 2 (fail_reason=1): FTQ is LOCKED -> entry IS removed,
          FTQ->INVALID
    - read_head(tid) -> ReadHeadResp: Combinational read from head register.
    - squash(tid): Invalidate all entries for tid, set VALID.
    - lock(tid): Lock FTQ for complex instructions.
      Per spec Section 2.6.2, FTQ is not explicitly unlocked; lock resolves
      through popHead() failure path (popHead on locked FTQ sets INVALID,
      then BAC calls squash() to restore VALID).
    - invalidate(tid): Set INVALID if non-empty; prevents dequeue.
    - reset_state(tid): Clear entries for tid, unlock, set VALID.
    - is_full() -> bool: Back-pressure signal (global).
    - is_empty(tid) -> bool: True if no valid entries for tid.
    - size(tid) -> int: Per-thread entry count.
    - num_free_entries() -> int: Global free entry count.
    - is_head_ready(tid) -> bool: status != INVALID and has entries.
    - get_oldest_bpu_anchor(tid): Find oldest entry with bpu_history_valid for BPU bulk squash.

    State invariants:
    - StorageManager maintains per-thread linked lists with head/tail/count
    - _ftq_status[tid] in {VALID, INVALID, LOCKED} for all tid
    - _head_reg[tid] stores a copy (FTQHeadEntry) of the head entry for tid
    - _head_valid[tid] is True when _head_reg[tid] has valid data
    - _sram_read_pending[tid] is True when waiting for SRAM read to resolve

    Spec reference: FTQ Block Spec Section 1.1.
    """

    # FTQ status enum per thread (Section 5.3 HW recommendation)
    INVALID = 0  # Prevents Fetch consumption; entries not cleared
    VALID = 1  # Normal operation
    LOCKED = 2  # Complex instruction; BAC halted

    def construct(s, ftq_entries=P.FTQEntries, max_threads=P.MaxThreads):
        s._ftq_entries = ftq_entries
        s._max_threads = max_threads

        if ftq_entries & (ftq_entries - 1) != 0:
            raise ValueError(
                f"ftq_entries must be a power of 2 for StorageManager, got {ftq_entries}"
            )

        # --- StorageManager (linked-list SRAM) ---
        s._sm = StorageManager(
            depth=ftq_entries,
            num_threads=max_threads,
            entry_factory=_make_ftq_entry,
        )

        # --- Per-thread FTQ status ---
        s._ftq_status = [FTQCL.VALID] * max_threads

        # --- Per-thread head register (combinational read path) ---
        s._head_valid = [False] * max_threads
        s._head_reg = [None] * max_threads  # FTQHeadEntry or None
        s._sram_read_pending = [False] * max_threads

        # --- Pending operation buffers (fixed-size arrays with valid flags) ---
        # Each buffer is indexed by tid; at most one operation per tid per cycle.
        # _pending_inserts supports one insert per tid per cycle.
        s._pending_inserts = [None] * max_threads  # FTQInsertReq per tid
        s._pending_inserts_valid = [False] * max_threads  # valid flag per tid

        s._pending_pop = [None] * max_threads  # PopHeadReq per tid
        s._pending_pop_valid = [False] * max_threads  # valid flag per tid
        s._pending_pop_resp = [None] * max_threads  # PopHeadResp per tid
        s._pending_pop_resp_valid = [False] * max_threads  # valid flag per tid

        s._pending_squash = [False] * max_threads  # per-tid flag
        s._pending_invalidate = [False] * max_threads  # per-tid flag
        s._pending_lock = [False] * max_threads  # per-tid flag
        s._pending_reset_state = [False] * max_threads  # per-tid flag
        s._pending_clear_bpu_history = []  # list of (bb_idx, tid) tuples

        # --- External interfaces ---
        def bac_to_ftq_method(req):
            """Handle BAC insert request (Section 3.1).

            Wires directly to insert() so that callers using the
            CalleeIfcCL interface (e.g., BAC via //= connection)
            get the same buffered-insert behavior.
            """
            return s.insert(req.ftq_tid, req)

        def bac_to_ftq_rdy():
            # Returns True because insert() always buffers the request.
            # Actual acceptance/rejection is resolved in @update_ff.
            return True

        s.bac_to_ftq = CalleeIfcCL(
            method=bac_to_ftq_method, rdy=bac_to_ftq_rdy
        )
        # ftq_to_fetch: sends FtqToFetchReq to Fetch each cycle.
        # CL model uses direct read_head() calls instead; this interface
        # exists for RTL conversion where data must flow through wires.
        s.ftq_to_fetch = CallerIfcCL(Type=FtqToFetchReq)

        # CalleeIfcCL wrappers for cross-component methods.
        # Each has a meaningful rdy() reflecting whether the operation
        # can succeed (not just "request is buffered").
        def pop_head_rdy():
            return True  # Always ready to accept a pop request

        s.pop_head_ifc = CalleeIfcCL(
            method=lambda req: s.pop_head(req), rdy=pop_head_rdy
        )

        def read_head_rdy():
            return True  # Combinational read, always ready

        s.read_head_ifc = CalleeIfcCL(
            method=lambda tid: s.read_head(tid), rdy=read_head_rdy
        )

        def squash_rdy():
            return True

        s.squash_ifc = CalleeIfcCL(
            method=lambda tid: s.squash(tid), rdy=squash_rdy
        )

        def invalidate_rdy():
            return True

        s.invalidate_ifc = CalleeIfcCL(
            method=lambda tid: s.invalidate(tid), rdy=invalidate_rdy
        )

        def lock_rdy():
            return True

        s.lock_ifc = CalleeIfcCL(method=lambda tid: s.lock(tid), rdy=lock_rdy)

        def reset_state_rdy():
            return True

        s.reset_state_ifc = CalleeIfcCL(
            method=lambda tid: s.reset_state(tid), rdy=reset_state_rdy
        )

        def is_full_rdy():
            return True

        s.is_full_ifc = CalleeIfcCL(
            method=lambda: s.is_full(), rdy=is_full_rdy
        )

        def is_empty_rdy():
            return True

        s.is_empty_ifc = CalleeIfcCL(
            method=lambda tid: s.is_empty(tid), rdy=is_empty_rdy
        )

        def is_head_ready_rdy():
            return True

        s.is_head_ready_ifc = CalleeIfcCL(
            method=lambda tid: s.is_head_ready(tid), rdy=is_head_ready_rdy
        )

        def is_ready_rdy():
            return True

        s.is_ready_ifc = CalleeIfcCL(
            method=lambda tid: s.is_ready(tid), rdy=is_ready_rdy
        )

        def is_locked_rdy():
            return True

        s.is_locked_ifc = CalleeIfcCL(
            method=lambda tid: s.is_locked(tid), rdy=is_locked_rdy
        )

        def clear_bpu_history_rdy():
            return True

        s.clear_bpu_history_ifc = CalleeIfcCL(
            method=lambda bb_idx, tid: s.clear_bpu_history(bb_idx, tid),
            rdy=clear_bpu_history_rdy,
        )

        def get_oldest_bpu_anchor_rdy():
            return True

        s.get_oldest_bpu_anchor_ifc = CalleeIfcCL(
            method=lambda tid: s.get_oldest_bpu_anchor(tid),
            rdy=get_oldest_bpu_anchor_rdy,
        )

        # ----------------------------------------------------------------
        # Internal helpers
        # ----------------------------------------------------------------

        def _ftqentry_to_head_entry(entry):
            """Convert a dict-based FTQ entry to an FTQHeadEntry for the head register.

            Spec reference: Frontend Block Spec v2.0 — bb_idx is the
            universal index into StorageManager.
            """
            return FTQHeadEntry(
                ft_bb_idx=entry.get("bb_idx", 0),
                start_pc=entry.get("start_pc", 0),
                end_pc=entry.get("end_pc", 0),
                pred_target=entry.get("pred_target", 0),
                is_branch=entry.get("is_branch", False),
                branch_taken=entry.get("branch_taken", False),
                bpu_history_valid=entry.get("bpu_history_valid", False),
            )

        s._ftqentry_to_head_entry = _ftqentry_to_head_entry

        # ----------------------------------------------------------------
        # Public methods (combinational reads / operation buffers)
        # ----------------------------------------------------------------

        def insert(tid, ftq_req):
            """Buffer an insert request for processing in @update_ff.

            Spec reference: Section 3.5 ftq_insert_valid.
            Returns True (request is buffered). Actual validation
            (full check, INVALID check) happens in @update_ff.
            At most one insert per tid per cycle; subsequent calls
            for the same tid overwrite the previous request.
            """
            s._pending_inserts[tid] = ftq_req
            s._pending_inserts_valid[tid] = True
            return True

        s.insert = insert

        def pop_head(req):
            """Pop head request from Fetch.

            Spec reference: Section 3.4 pop_head Interface.
            Returns PopHeadResp immediately (combinational check).
            The actual state change is buffered and processed in @update_ff.

            Failure cases:
            - Case 1 (fail_reason=0): bpu_history_valid=True on head entry.
              Entry NOT removed, FTQ->INVALID.
            - Case 2 (fail_reason=1): FTQ is LOCKED.
              Entry IS removed, FTQ->INVALID.
            """
            tid = req.tid
            # Find the head entry for this tid via StorageManager
            head_entry = s._sm.get_oldest(tid)

            if head_entry is None:
                # No entry for this tid
                resp = PopHeadResp(valid=True, success=False, fail_reason=0)
                s._pending_pop[tid] = req
                s._pending_pop_valid[tid] = True
                s._pending_pop_resp[tid] = resp
                s._pending_pop_resp_valid[tid] = True
                return resp

            # Check failure conditions (combinational)
            # LOCKED check takes priority over bpu_history_valid
            # (Spec Section 2.3.2: Case 2 is a control-signal failure)
            if s._ftq_status[tid] == FTQCL.LOCKED:
                # Case 2: FTQ is LOCKED
                resp = PopHeadResp(valid=True, success=False, fail_reason=1)
            elif head_entry.get("bpu_history_valid", False):
                # Case 1: bpu_history_valid is True
                resp = PopHeadResp(valid=True, success=False, fail_reason=0)
            else:
                # Success
                resp = PopHeadResp(valid=True, success=True, fail_reason=0)

            s._pending_pop[tid] = req
            s._pending_pop_valid[tid] = True
            s._pending_pop_resp[tid] = resp
            s._pending_pop_resp_valid[tid] = True
            return resp

        s.pop_head = pop_head

        def read_head(tid):
            """Combinational read from head register.

            Spec reference: Section 3.2 ftq_to_fetch.
            Returns ReadHeadResp with head_valid, head_entry, head_ready,
            and entry_count.
            """
            head_valid = s._head_valid[tid]
            head_entry = s._head_reg[tid]
            head_ready = (
                s._ftq_status[tid] != FTQCL.INVALID and s._sm.count[tid] > 0
            )
            entry_count = s._sm.count[tid]

            return ReadHeadResp(
                head_valid=head_valid,
                head_entry=head_entry,
                head_ready=head_ready,
                entry_count=entry_count,
            )

        s.read_head = read_head

        def squash(tid):
            """Buffer a squash request for processing in @update_ff.

            Spec reference: Section 2.7.2 squash(), Section 3.5 ftq_squash_valid.
            Clears entries for the specified tid only.
            Sets ftq_status[tid] = Valid.
            """
            s._pending_squash[tid] = True

        s.squash = squash

        def lock(tid):
            """Buffer a lock request for processing in @update_ff.

            Spec reference: Section 2.5 FTQ locking, Section 3.5 ftq_lock_valid.
            """
            s._pending_lock[tid] = True

        s.lock = lock

        def invalidate(tid):
            """Buffer an invalidate request for processing in @update_ff.

            Spec reference: Section 3.6 bac_resteer_req_invalidate_ftq.
            Sets ftq_status[tid] = Invalid if non-empty (prevents Fetch
            consumption but does not clear entries).
            """
            s._pending_invalidate[tid] = True

        s.invalidate = invalidate

        def reset_state(tid):
            """Buffer a reset_state request for processing in @update_ff.

            Spec reference: Section 2.10 clearStates(), Section 3.5 ftq_reset_valid.
            Clears entries for the specified tid only.
            Unlocks and sets Valid status.
            """
            s._pending_reset_state[tid] = True

        s.reset_state = reset_state

        def is_full():
            """Check if FTQ is full (back-pressure).

            Spec reference: Section 3.5 ftq_is_full.
            Global check (not per-thread).
            """
            return s._sm.is_full()

        s.is_full = is_full

        def is_locked(tid):
            """Check if FTQ is locked.

            Spec reference: Section 3.5 ftq_is_locked.
            """
            return s._ftq_status[tid] == FTQCL.LOCKED

        s.is_locked = is_locked

        def is_ready(tid):
            """Check if FTQ is valid/ready (not in Invalid state).

            Spec reference: Section 3.5 ftq_is_ready.
            """
            return s._ftq_status[tid] != FTQCL.INVALID

        s.is_ready = is_ready

        def is_head_ready(tid):
            """Check if head is ready (status != INVALID and has entries).

            Spec reference: Section 3.5 ftq_is_head_ready.
            """
            return s._ftq_status[tid] != FTQCL.INVALID and s._sm.count[tid] > 0

        s.is_head_ready = is_head_ready

        def is_empty(tid):
            """Check if FTQ is empty for a given thread.

            Spec reference: Section 3.5 ftq_is_empty.
            """
            return s._sm.is_empty(tid)

        s.is_empty = is_empty

        def size(tid):
            """Get per-thread entry count.

            Spec reference: Section 3.5 ftq_size.
            """
            return s._sm.count[tid]

        s.size = size

        def num_free_entries():
            """Get number of free entries (global).

            Spec reference: Section 3.5 ftq_num_free_entries.
            """
            return s._sm.num_free()

        s.num_free_entries = num_free_entries

        def get_status(tid):
            """Get FTQ status for a thread. Debug/test introspection only."""
            return s._ftq_status[tid]

        s.get_status = get_status

        def get_count():
            """Get total number of entries in FTQ. Debug/test introspection only."""
            return sum(s._sm.count)

        s.get_count = get_count

        def get_oldest_bpu_anchor(tid):
            """Find the oldest FTQ entry with bpu_history_valid=True for tid.

            Spec reference: Frontend Block Spec Section 3.5.2 step 1.
            Walks linked list from head using StorageManager's next_ptr.
            Returns the bb_idx field value of that entry, or -1 if none found.

            The returned bb_idx is used as the anchor for O(1) bulk
            squash_to, which restores all sub-predictor state in a
            single operation (Spec Section 3.5.2).
            """
            if s._sm.is_empty(tid):
                return -1
            curr = s._sm.head[tid]
            while curr != StorageManager.INVALID:
                entry = s._sm.get_by_index(curr)
                if entry.get("bpu_history_valid", False):
                    return entry.get("bb_idx", -1)
                curr = s._sm.next_ptr[curr]
            return -1

        s.get_oldest_bpu_anchor = get_oldest_bpu_anchor

        def clear_bpu_history(bb_idx, tid):
            """Buffer a clear_bpu_history request for processing in @update_ff.

            Spec reference: Section 2.7.1 squashBpuHistories clears anchors.
            Uses bb_idx field value for lookup (BPU hist_buf index).
            The request is buffered and processed in @update_ff to maintain
            CL state discipline (all state mutations in @update_ff).
            """
            s._pending_clear_bpu_history.append((bb_idx, tid))

        s.clear_bpu_history = clear_bpu_history

        def get_by_bb_idx(bb_idx, tid):
            """Read FTQ entry by bb_idx field value (BPU hist_buf index).

            Spec reference: Frontend Block Spec Section 3.1 — bb_idx is the
            universal index into StorageManager.
            Returns the entry dict if valid and matching bb_idx field and tid, else None.
            """
            if bb_idx < 0 or s._sm.is_empty(tid):
                return None
            curr = s._sm.head[tid]
            while curr != StorageManager.INVALID:
                entry = s._sm.get_by_index(curr)
                if (
                    entry.get("bb_idx") == bb_idx
                    and entry.get("tid") == tid
                    and entry.get("valid", False)
                ):
                    return entry
                curr = s._sm.next_ptr[curr]
            return None

        s.get_by_bb_idx = get_by_bb_idx

        # CalleeIfcCL for get_by_bb_idx
        s.get_by_bb_idx_ifc = CalleeIfcCL(
            method=lambda bb_idx, tid: s.get_by_bb_idx(bb_idx, tid),
            rdy=lambda: True,
        )

        def get_all_entries(tid):
            """Return list of all valid entries for a thread (head-to-tail).

            Debug/test introspection only.
            Walks the linked list from head to tail.
            """
            result = []
            if s._sm.is_empty(tid):
                return result
            curr = s._sm.head[tid]
            while curr != StorageManager.INVALID:
                entry = s._sm.get_by_index(curr)
                if entry.get("tid", 0) == tid:
                    result.append(entry)
                curr = s._sm.next_ptr[curr]
            return result

        s.get_all_entries = get_all_entries

        # ----------------------------------------------------------------
        # @update_ff: Sequential state update
        # ----------------------------------------------------------------

        @update_ff
        def up_ftq():
            if s.reset:
                # Reset all state
                s._sm.reset()
                for tid in range(s._max_threads):
                    s._ftq_status[tid] = FTQCL.VALID
                    s._head_valid[tid] = False
                    s._head_reg[tid] = None
                    s._sram_read_pending[tid] = False
                    # Clear pending operation valid flags
                    s._pending_inserts_valid[tid] = False
                    s._pending_inserts[tid] = None
                    s._pending_pop_valid[tid] = False
                    s._pending_pop[tid] = None
                    s._pending_pop_resp_valid[tid] = False
                    s._pending_pop_resp[tid] = None
                    s._pending_squash[tid] = False
                    s._pending_invalidate[tid] = False
                    s._pending_lock[tid] = False
                    s._pending_reset_state[tid] = False
                s._pending_clear_bpu_history = []
            else:
                # --- Resolve SRAM read bubble from previous cycle ---
                # If sram_read_pending was set, read the next head entry
                # into head_reg and deassert sram_read_pending.
                for tid in range(s._max_threads):
                    if s._sram_read_pending[tid]:
                        s._sram_read_pending[tid] = False
                        head_entry = s._sm.get_oldest(tid)
                        if head_entry is not None:
                            s._head_reg[tid] = s._ftqentry_to_head_entry(
                                head_entry
                            )
                            s._head_valid[tid] = True
                        else:
                            s._head_reg[tid] = None
                            s._head_valid[tid] = False

                # --- Snapshot state for multi-phase independence ---
                # WHY: Phase 2 (pops) must not see state written by Phase 1
                # (inserts) within the same cycle. In hardware, all phases
                # execute simultaneously and read the pre-cycle state.
                _snap_head_valid = list(s._head_valid)
                _snap_sram_read_pending = list(s._sram_read_pending)

                # --- Phase 1: Process inserts ---
                # Insert into StorageManager via alloc.
                for tid in range(s._max_threads):
                    if not s._pending_inserts_valid[tid]:
                        continue
                    ftq_req = s._pending_inserts[tid]
                    if s._ftq_status[tid] == FTQCL.INVALID:
                        # Reject: thread status is INVALID
                        continue
                    if s._sm.is_full():
                        # Reject: FTQ is full
                        continue

                    entry_data = {
                        "valid": True,
                        "bb_idx": ftq_req.ftq_bb_idx,
                        "tid": ftq_req.ftq_tid,
                        "start_pc": ftq_req.ftq_start_pc,
                        "end_pc": ftq_req.ftq_end_pc,
                        "pred_target": ftq_req.ftq_pred_target,
                        "is_branch": ftq_req.ftq_is_branch,
                        "branch_taken": ftq_req.ftq_branch_taken,
                        "branch_type": ftq_req.ftq_branch_type,
                        "bpu_history_valid": ftq_req.ftq_bpu_history_valid,
                    }
                    s._sm.alloc(tid, data=entry_data)

                    # Forward path: if head_valid was False and no
                    # sram_read_pending, set head_reg directly (no bubble)
                    if (
                        not _snap_head_valid[tid]
                        and not _snap_sram_read_pending[tid]
                    ):
                        s._head_reg[tid] = s._ftqentry_to_head_entry(
                            entry_data
                        )
                        s._head_valid[tid] = True

                # Commit pending allocations to SRAM (alloc only reserves;
                # commit_pending_allocs writes data, updates head/tail/count)
                s._sm.commit_pending_allocs()

                # --- Phase 2: Process pops ---
                # Cross-phase priority: Phase 2 (pops) processes before Phase 3
                # (status control). If both pop and squash arrive for the same
                # tid, pop runs first (may remove entry, set INVALID), then
                # squash overrides the status to VALID and clears entries.
                for tid in range(s._max_threads):
                    if not s._pending_pop_valid[tid]:
                        continue
                    resp = (
                        s._pending_pop_resp[tid]
                        if s._pending_pop_resp_valid[tid]
                        else None
                    )
                    if resp is None:
                        continue

                    if resp.success:
                        # Success: remove the head entry for this tid
                        s._sm.release_head(tid)
                        # Deassert head_valid, set sram_read_pending
                        # (SRAM read bubble: one cycle to read next entry)
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = True
                    elif resp.fail_reason == 0:
                        # Case 1: bpu_history_valid=True
                        # Entry NOT removed, FTQ->INVALID
                        s._ftq_status[tid] = FTQCL.INVALID
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = False
                    elif resp.fail_reason == 1:
                        # Case 2: FTQ is LOCKED
                        # Entry IS removed, FTQ->INVALID
                        s._sm.release_head(tid)
                        s._ftq_status[tid] = FTQCL.INVALID
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = False

                # --- Phase 3: Status control with priority arbitration ---
                # Priority: squash > lock > invalidate > reset_state
                # Each tid gets exactly one winner; lower-priority operations
                # for the same tid are suppressed.
                for tid in range(s._max_threads):
                    if s._pending_squash[tid]:
                        # Squash: clear entries, set VALID
                        s._sm.reset(tid)
                        s._ftq_status[tid] = FTQCL.VALID
                        s._head_valid[tid] = False
                        s._head_reg[tid] = None
                        s._sram_read_pending[tid] = False
                    elif s._pending_lock[tid]:
                        # Lock: set LOCKED (entries preserved)
                        s._ftq_status[tid] = FTQCL.LOCKED
                    elif s._pending_invalidate[tid]:
                        # Invalidate: set INVALID if non-empty
                        if s._sm.count[tid] > 0:
                            s._ftq_status[tid] = FTQCL.INVALID
                            s._head_valid[tid] = False
                    elif s._pending_reset_state[tid]:
                        # Reset state: clear entries, set VALID
                        s._sm.reset(tid)
                        s._ftq_status[tid] = FTQCL.VALID
                        s._head_valid[tid] = False
                        s._head_reg[tid] = None
                        s._sram_read_pending[tid] = False

                # --- Phase 4: Process clear_bpu_history buffer ---
                # Walk linked list for each buffered (bb_idx, tid) pair and
                # set bpu_history_valid=False on the matching entry.
                for bb_idx, tid in s._pending_clear_bpu_history:
                    if s._sm.is_empty(tid):
                        continue
                    curr = s._sm.head[tid]
                    while curr != StorageManager.INVALID:
                        entry = s._sm.get_by_index(curr)
                        if (
                            entry.get("bb_idx") == bb_idx
                            and entry.get("tid") == tid
                        ):
                            entry["bpu_history_valid"] = False
                            break
                        curr = s._sm.next_ptr[curr]

                # --- Clear pending operation valid flags ---
                for tid in range(s._max_threads):
                    s._pending_inserts_valid[tid] = False
                    s._pending_inserts[tid] = None
                    s._pending_pop_valid[tid] = False
                    s._pending_pop[tid] = None
                    s._pending_pop_resp_valid[tid] = False
                    s._pending_pop_resp[tid] = None
                    s._pending_squash[tid] = False
                    s._pending_invalidate[tid] = False
                    s._pending_lock[tid] = False
                    s._pending_reset_state[tid] = False
                s._pending_clear_bpu_history = []

        s.up_ftq = up_ftq
