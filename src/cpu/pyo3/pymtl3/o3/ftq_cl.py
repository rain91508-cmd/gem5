"""FTQCL — Fetch Target Queue (CL level).

Per-thread StorageManager linked-list storage with shared SRAM.
Buffers fetch targets from BAC for the Fetch stage.

Spec reference: FTQ Block Spec Sections 2-3, 9.
Design decisions: Grilling session (see ADR).

State Invariants:
  - _sm manages per-thread linked lists in a shared SRAM
  - _sm.valid[idx] == True  <=>  entry is allocated to some thread
  - _ftq_status[tid] in {INVALID, VALID, LOCKED}
  - _head_valid[tid] == True   <=>  _head_reg[tid] holds valid data
  - _sram_read_pending[tid]    <=>  1-cycle bubble after popHead
  - All state mutations occur only in @update_ff (via pending buffers)

Interface Contract:
  - CalleeIfcCL (read): read_head, is_full, is_ready, is_locked,
    is_head_ready, size, num_free_entries, is_empty
  - CalleeIfcCL (write): insert, pop_head, squash, invalidate, lock,
    reset_state
  - CallerIfcCL (output): ftq_to_fetch, ftq_full (placeholders, required by
    spec Sections 3.2 and 3.6, pending Fetch/BAC component implementation)
  - Direct: clear_head_history, get_oldest_bpu_anchor
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.ftq_ctrl_ifc import (
    FTQInsertReq,
    FTQStatusResp,
)
from .interfaces.ftq_fetch_ifc import (
    FtqHeadEntry,
    FtqToFetchReq,
)
from .interfaces.ftq_iter_ifc import IterEntryResp
from .interfaces.ftq_pop_head_ifc import (
    PopHeadReq,
    PopHeadResp,
)
from .interfaces.ftq_read_head_ifc import (
    FTQHeadEntry,
    ReadHeadReq,
    ReadHeadResp,
)
from .params import O3Params as P

# ---------------------------------------------------------------------------
# FTQEntry — internal storage (Section 2.1, Section 9.2)
# ---------------------------------------------------------------------------


class FTQEntry:
    """Single FTQ entry storing fetch target data.

    Spec reference: Section 2.1 FTQ Entry Structure.
    Design decisions:
      - NO seqnum field (bypassed per spec Section 9.2)
      - NO actually_taken field (stored in BPU metadata per spec Section 7.1)
      - NO branch_type field (not in spec's FTQ entry structure, Section 9.3)
      - bpu_history_valid is implicit True at insertion (Section 2.1)
    """

    __slots__ = [
        "tid",
        "start_pc",
        "end_pc",
        "pred_target",
        "is_branch",
        "branch_taken",
        "bb_idx",
        "bpu_history_valid",
        "valid",
    ]

    def __init__(self):
        self.tid = 0
        self.start_pc = 0
        self.end_pc = 0
        self.pred_target = 0
        self.is_branch = False
        self.branch_taken = False
        self.bb_idx = 0
        self.bpu_history_valid = False
        self.valid = False


# ---------------------------------------------------------------------------
# StorageManager — per-thread linked-list storage in shared SRAM
# ---------------------------------------------------------------------------


class StorageManager:
    """Per-thread StorageManager with linked-list pointers in shared SRAM.

    Spec reference: Section 9.6 - StorageManager with per-thread
    head/tail/count and free list.
    """

    INVALID = -1

    def __init__(self, ftq_entries, max_threads):
        self.entries = [FTQEntry() for _ in range(ftq_entries)]
        self.head = [self.INVALID] * max_threads
        self.tail = [self.INVALID] * max_threads
        self.count = [0] * max_threads
        self.next = [self.INVALID] * ftq_entries
        self.valid = [False] * ftq_entries
        # Free list: initially all entries are free, linked 0->1->...->N-1
        self.free_head = 0
        for i in range(ftq_entries - 1):
            self.next[i] = i + 1
        self.next[ftq_entries - 1] = self.INVALID

    def allocate(self):
        """Pop from free list, return index. Returns INVALID if full."""
        if self.free_head == self.INVALID:
            return self.INVALID
        idx = self.free_head
        self.free_head = self.next[idx]
        self.valid[idx] = True
        self.next[idx] = self.INVALID
        return idx

    def free(self, idx):
        """Push to free list."""
        self.valid[idx] = False
        self.entries[idx].valid = False
        self.next[idx] = self.free_head
        self.free_head = idx

    def push_back(self, tid):
        """Allocate a slot, link it to tid's tail, return the index.

        Entry data must be written by the caller after this call.
        Returns INVALID if no free slot.
        """
        idx = self.allocate()
        if idx == self.INVALID:
            return self.INVALID
        if self.tail[tid] == self.INVALID:
            self.head[tid] = idx
        else:
            self.next[self.tail[tid]] = idx
        self.tail[tid] = idx
        self.count[tid] += 1
        return idx

    def pop_front(self, tid):
        """Remove and return head entry for tid. Returns None if empty."""
        if self.count[tid] == 0:
            return None
        idx = self.head[tid]
        entry = self.entries[idx]
        self.head[tid] = self.next[idx]
        if self.head[tid] == self.INVALID:
            self.tail[tid] = self.INVALID
        self.count[tid] -= 1
        self.free(idx)
        return entry

    def peek_front(self, tid):
        """Return head entry for tid without removing. Returns None if empty."""
        if self.count[tid] == 0:
            return None
        return self.entries[self.head[tid]]

    def clear(self, tid):
        """Free all entries for tid, reset head/tail/count."""
        idx = self.head[tid]
        while idx != self.INVALID:
            next_idx = self.next[idx]
            self.free(idx)
            idx = next_idx
        self.head[tid] = self.INVALID
        self.tail[tid] = self.INVALID
        self.count[tid] = 0

    def find_oldest_bpu_anchor(self, tid):
        """Walk from head, find first entry with bpu_history_valid=True,
        return its bb_idx. Returns INVALID (-1) if none found."""
        idx = self.head[tid]
        while idx != self.INVALID:
            entry = self.entries[idx]
            if entry.bpu_history_valid:
                return entry.bb_idx
            idx = self.next[idx]
        return self.INVALID


# ---------------------------------------------------------------------------
# FTQCL — Fetch Target Queue Component
# ---------------------------------------------------------------------------


class FTQCL(Component):
    """Fetch Target Queue — buffers fetch targets from BAC for the Fetch stage.

    Per-thread StorageManager linked-lists in shared SRAM.
    Per-thread status tracking (VALID, INVALID, LOCKED).

    Spec reference: Sections 2-3, 9.
    """

    # FTQ status enum per thread (Section 5.3)
    # HW encoding: Invalid=0, Valid=1, Locked=2
    INVALID = 0  # Prevents Fetch consumption; entries not cleared
    VALID = 1  # Normal operation
    LOCKED = 2  # Complex instruction; BAC halted

    def construct(
        s,
        ftq_entries=P.FTQEntries,
        max_threads=P.MaxThreads,
        ft_seqnum_width=48,
    ):
        # Power-of-2 check: modulo indexing requires power-of-2 for
        # efficient RTL conversion (Section 9.6)
        assert (
            ftq_entries > 0 and (ftq_entries & (ftq_entries - 1)) == 0
        ), f"ftq_entries={ftq_entries} must be power of 2 for modulo indexing"

        s._ftq_entries = ftq_entries
        s._max_threads = max_threads
        s._ft_seqnum_width = ft_seqnum_width

        # --- StorageManager (Section 9.6) ---
        s._sm = StorageManager(ftq_entries, max_threads)
        # Alias for test compatibility: _entries points to same list
        s._entries = s._sm.entries

        # --- Per-thread FTQ status ---
        s._ftq_status = [FTQCL.VALID] * max_threads

        # --- Per-thread registered head buffer (Section 2.3.1) ---
        s._head_reg = [None] * max_threads  # FTQHeadEntry or None
        s._head_valid = [False] * max_threads  # Head valid flag
        s._sram_read_pending = [
            False
        ] * max_threads  # SRAM read bubble after popHead

        # --- Per-thread seqnum forwarding register (Section 9.2) ---
        # ft_seqnum is bypassed: not stored in SRAM, forwarded from bac_to_ftq
        # to ftq_to_fetch. Stored in a per-thread register for head_reg.
        s._head_seqnum = [0] * max_threads

        # --- Pending state-update signals (processed in @update_ff) ---
        # All state mutations go through these pending variables,
        # then processed in _process_update_ff(). This ensures no state
        # mutation occurs outside @update_ff (CL modeling discipline).
        s._pending_insert = None  # FTQInsertReq or None
        s._pending_pop_tid = None  # int or None: tid of pending pop request
        s._pending_squash = [False] * max_threads
        s._pending_lock = [False] * max_threads
        s._pending_invalidate = [False] * max_threads
        s._pending_reset_state = [False] * max_threads

        # ------------------------------------------------------------------
        # Internal helpers
        # ------------------------------------------------------------------

        def _entry_to_head_entry(entry, seqnum=0):
            """Convert an FTQEntry to an FTQHeadEntry for the head register.

            Spec reference: Section 2.1, Section 9.2 (seqnum bypass).
            seqnum is forwarded from the pending insert, not from SRAM.
            bb_idx is wired to ft_bb_idx (Section 9.2).
            Note: FTQHeadEntry does not have ft_seqnum; seqnum is stored
            separately in _head_seqnum[tid].
            """
            return FTQHeadEntry(
                ft_bb_idx=entry.bb_idx,
                start_pc=entry.start_pc,
                end_pc=entry.end_pc,
                pred_target=entry.pred_target,
                is_branch=entry.is_branch,
                branch_taken=entry.branch_taken,
                bpu_history_valid=entry.bpu_history_valid,
            )

        s._entry_to_head_entry = _entry_to_head_entry

        def _entry_to_ftq_head_entry(entry, seqnum=0):
            """Convert an FTQEntry to a FtqHeadEntry for ftq_to_fetch interface.

            Spec reference: Section 2.1, Section 9.2 (seqnum bypass).
            bb_idx is wired to ft_bb_idx (Section 9.2).
            Note: FtqHeadEntry does not have ft_seqnum; seqnum is stored
            separately in _head_seqnum[tid].
            """
            return FtqHeadEntry(
                ft_bb_idx=entry.bb_idx,
                start_pc=entry.start_pc,
                end_pc=entry.end_pc,
                pred_target=entry.pred_target,
                is_branch=entry.is_branch,
                branch_taken=entry.branch_taken,
                bpu_history_valid=entry.bpu_history_valid,
            )

        s._entry_to_ftq_head_entry = _entry_to_ftq_head_entry

        # ------------------------------------------------------------------
        # External interfaces (CalleeIfcCL / CallerIfcCL)
        # ------------------------------------------------------------------

        def bac_to_ftq_method(req):
            """Handle BAC insert request — buffers for @update_ff processing."""
            s._pending_insert = req
            return True

        def bac_to_ftq_rdy():
            return s._sm.free_head != StorageManager.INVALID

        s.bac_to_ftq = CalleeIfcCL(
            method=bac_to_ftq_method, rdy=bac_to_ftq_rdy
        )

        # ftq_to_fetch: Required by spec Section 3.2 (FTQ -> Fetch output).
        s.ftq_to_fetch = CallerIfcCL(Type=None)

        # ftq_full: Required by spec Section 3.6 (FTQ -> BAC status signal).
        s.ftq_full = CallerIfcCL(Type=None)

        # ------------------------------------------------------------------
        # Combinational read interfaces (CalleeIfcCL, always ready)
        # ------------------------------------------------------------------

        def read_head_method(tid):
            """Read head entry from _head_reg[tid].

            Spec reference: Section 2.3.1, Section 3.2.
            Returns ReadHeadResp.
            """
            head_valid = (
                s._head_valid[tid] and s._ftq_status[tid] != FTQCL.INVALID
            )
            head_ready = (
                s._ftq_status[tid] != FTQCL.INVALID and s._sm.count[tid] > 0
            )
            entry_count = s._sm.count[tid]
            return ReadHeadResp(
                head_valid=head_valid,
                head_entry=s._head_reg[tid],
                head_ready=head_ready,
                entry_count=entry_count,
            )

        s.read_head = CalleeIfcCL(method=read_head_method)

        def is_full_method(tid):
            """Check if FTQ is full for a given thread (back-pressure).

            Per-thread fullness based on _sm.count[tid].
            Spec reference: Section 2.8, Section 3.6.
            """
            return s._sm.count[tid] >= s._ftq_entries

        s.is_full = CalleeIfcCL(method=is_full_method)

        def is_ready_method(tid):
            """Check if FTQ is valid/ready (not in Invalid state).

            Spec reference: Section 2.8.
            """
            return s._ftq_status[tid] != FTQCL.INVALID

        s.is_ready = CalleeIfcCL(method=is_ready_method)

        def is_locked_method(tid):
            """Check if FTQ is locked.

            Spec reference: Section 2.8.
            """
            return s._ftq_status[tid] == FTQCL.LOCKED

        s.is_locked = CalleeIfcCL(method=is_locked_method)

        def is_head_ready_method(tid):
            """Check if head entry is ready for consumption.

            Returns True if status != INVALID and there are entries for tid.
            Spec reference: Section 2.8.
            """
            return s._ftq_status[tid] != FTQCL.INVALID and s._sm.count[tid] > 0

        s.is_head_ready = CalleeIfcCL(method=is_head_ready_method)

        def size_method(tid):
            """Count of entries for tid.

            Spec reference: Section 2.8.
            """
            return s._sm.count[tid]

        s.size = CalleeIfcCL(method=size_method)

        def num_free_entries_method(tid):
            """Number of free entries for a given thread.

            Per-thread based on _sm.count[tid].
            Spec reference: Section 2.8.
            """
            return s._ftq_entries - s._sm.count[tid]

        s.num_free_entries = CalleeIfcCL(method=num_free_entries_method)

        def is_empty_method(tid):
            """Check if FTQ is empty for a given thread.

            Spec reference: Section 2.8.
            """
            return s._sm.count[tid] == 0

        s.is_empty = CalleeIfcCL(method=is_empty_method)

        # ------------------------------------------------------------------
        # State-update interfaces (CalleeIfcCL, buffered for @update_ff)
        # ------------------------------------------------------------------

        def insert_method(tid, ftq_req):
            """Buffer an insert request for @update_ff processing.

            Spec reference: Section 2.2.
            Returns True if request was buffered (will be processed next cycle
            if not full and not INVALID for that tid).
            """
            s._pending_insert = ftq_req
            return True

        def insert_rdy():
            return s._sm.free_head != StorageManager.INVALID

        s.insert = CalleeIfcCL(method=insert_method, rdy=insert_rdy)

        def pop_head_method(req):
            """Buffer a pop_head request for @update_ff processing.

            Spec reference: Section 2.3.2.
            Returns PopHeadResp indicating success/failure.
            """
            tid = req.tid
            s._pending_pop_tid = tid
            # Return immediate response based on current state
            if s._sm.count[tid] == 0:
                return PopHeadResp(valid=True, success=False, fail_reason=0)
            head_entry = s._sm.peek_front(tid)
            if head_entry is None:
                return PopHeadResp(valid=True, success=False, fail_reason=0)
            # Failure Case 2: LOCKED -> set INVALID, entry IS removed
            # Spec reference: Section 2.3.2 - Case 2 takes priority over Case 1
            if s._ftq_status[tid] == FTQCL.LOCKED:
                return PopHeadResp(valid=True, success=False, fail_reason=1)
            # Failure Case 1: bpu_history_valid=1 -> set INVALID, entry NOT removed
            if head_entry.bpu_history_valid:
                return PopHeadResp(valid=True, success=False, fail_reason=0)
            # Success
            return PopHeadResp(valid=True, success=True, fail_reason=0)

        def pop_head_rdy():
            return True

        s.pop_head = CalleeIfcCL(method=pop_head_method, rdy=pop_head_rdy)

        def squash_method(tid):
            """Buffer a squash request for @update_ff processing.

            Spec reference: Section 2.4.
            """
            s._pending_squash[tid] = True

        def squash_rdy():
            return True

        s.squash = CalleeIfcCL(method=squash_method, rdy=squash_rdy)

        def invalidate_method(tid):
            """Buffer an invalidate request for @update_ff processing.

            Only sets INVALID if non-empty for that tid (matches spec Section 2.5).
            Spec reference: Section 2.5.
            """
            s._pending_invalidate[tid] = True

        def invalidate_rdy():
            return True

        s.invalidate = CalleeIfcCL(
            method=invalidate_method, rdy=invalidate_rdy
        )

        def lock_method(tid):
            """Buffer a lock request for @update_ff processing.

            Spec reference: Section 2.6.1.
            """
            s._pending_lock[tid] = True

        def lock_rdy():
            return True

        s.lock = CalleeIfcCL(method=lock_method, rdy=lock_rdy)

        def reset_state_method(tid):
            """Buffer a reset_state request for @update_ff processing.

            Clears entries for tid, sets VALID.
            Spec reference: Section 2.9.
            """
            s._pending_reset_state[tid] = True

        def reset_state_rdy():
            return True

        s.reset_state = CalleeIfcCL(
            method=reset_state_method, rdy=reset_state_rdy
        )

        # ------------------------------------------------------------------
        # Direct methods (not CalleeIfcCL)
        # ------------------------------------------------------------------

        def clear_head_history(tid):
            """Clear bb_idx and bpu_history_valid on the head entry for tid.

            Spec reference: Section 2.11 - clear_head_history clears bb_idx
            and bpu_history_valid on the head entry.
            """
            if s._sm.count[tid] > 0:
                idx = s._sm.head[tid]
                s._sm.entries[idx].bpu_history_valid = False
                s._sm.entries[idx].bb_idx = 0
                # Also update head_reg if it matches
                if s._head_valid[tid] and s._head_reg[tid] is not None:
                    s._head_reg[tid].bpu_history_valid = False
                    s._head_reg[tid].ft_bb_idx = 0

        s.clear_head_history = clear_head_history

        def get_oldest_bpu_anchor(tid):
            """Return bb_idx of oldest entry with bpu_history_valid=True.

            Returns INVALID (-1) if none found.
            Spec reference: Section 2.11 - get_oldest_bpu_anchor.
            """
            return s._sm.find_oldest_bpu_anchor(tid)

        s.get_oldest_bpu_anchor = get_oldest_bpu_anchor

        # ------------------------------------------------------------------
        # @update_ff — sequential state updates
        # ------------------------------------------------------------------

        @update_ff
        def up_ftq():
            if s.reset:
                # Reset all state — every variable gets an explicit reset value
                for i in range(s._ftq_entries):
                    s._sm.entries[i].valid = False
                    s._sm.valid[i] = False
                    s._sm.next[i] = (
                        (i + 1)
                        if i < s._ftq_entries - 1
                        else StorageManager.INVALID
                    )
                s._sm.free_head = 0
                for tid in range(s._max_threads):
                    s._sm.head[tid] = StorageManager.INVALID
                    s._sm.tail[tid] = StorageManager.INVALID
                    s._sm.count[tid] = 0
                    s._ftq_status[tid] = FTQCL.VALID
                    s._head_reg[tid] = None
                    s._head_valid[tid] = False
                    s._sram_read_pending[tid] = False
                    s._head_seqnum[tid] = 0
                    s._pending_squash[tid] = False
                    s._pending_lock[tid] = False
                    s._pending_invalidate[tid] = False
                    s._pending_reset_state[tid] = False
                s._pending_insert = None
                s._pending_pop_tid = None
            else:
                s._process_update_ff()

        # ------------------------------------------------------------------
        # _process_update_ff — resolve pending state updates
        # ------------------------------------------------------------------

        def _process_update_ff():
            """Process pending state updates with arbitration priority.

            Phase order: SRAM bubble → control signals → pop → insert.
            Control signal arbitration: reset_state > squash > lock > invalidate.
            When squash/lock/invalidate is pending for a tid, insert is skipped
            for that tid (priority: squash > lock > invalidate > popHead > insert).

            Spec reference: Section 2.10 - control signal arbitration priority.
            """
            # --- Phase 1: Resolve SRAM read bubble ---
            for tid in range(s._max_threads):
                if s._sram_read_pending[tid]:
                    s._sram_read_pending[tid] = False
                    head_entry = s._sm.peek_front(tid)
                    if head_entry is not None:
                        s._head_reg[tid] = _entry_to_head_entry(head_entry)
                        s._head_valid[tid] = True
                    else:
                        s._head_reg[tid] = None
                        s._head_valid[tid] = False

            # --- Phase 2: Apply pending control signals ---
            # Arbitration priority: reset_state > squash > lock > invalidate
            # Track which tids had control signals so insert can be skipped
            _control_signal_tids = set()
            for tid in range(s._max_threads):
                if s._pending_reset_state[tid]:
                    _control_signal_tids.add(tid)
                    s._pending_reset_state[tid] = False
                    # reset_state supersedes all other pending signals
                    s._pending_squash[tid] = False
                    s._pending_lock[tid] = False
                    s._pending_invalidate[tid] = False
                    # Clear all entries for tid, set VALID
                    s._sm.clear(tid)
                    s._ftq_status[tid] = FTQCL.VALID
                    s._head_valid[tid] = False
                    s._sram_read_pending[tid] = False
                    s._head_reg[tid] = None
                    # No re-read head — queue is empty after reset
                elif s._pending_squash[tid]:
                    _control_signal_tids.add(tid)
                    s._pending_squash[tid] = False
                    s._pending_lock[tid] = False
                    s._pending_invalidate[tid] = False
                    # Clear all entries for tid, set VALID
                    s._sm.clear(tid)
                    s._ftq_status[tid] = FTQCL.VALID
                    s._head_valid[tid] = False
                    s._sram_read_pending[tid] = False
                    s._head_reg[tid] = None
                elif s._pending_lock[tid]:
                    _control_signal_tids.add(tid)
                    s._pending_lock[tid] = False
                    s._ftq_status[tid] = FTQCL.LOCKED
                elif s._pending_invalidate[tid]:
                    _control_signal_tids.add(tid)
                    s._pending_invalidate[tid] = False
                    # Only set INVALID if non-empty for that tid (spec Section 2.5)
                    if s._sm.count[tid] > 0:
                        s._ftq_status[tid] = FTQCL.INVALID
                        s._head_valid[tid] = False

            # --- Phase 3: Process pending pop_head ---
            if s._pending_pop_tid is not None:
                tid = s._pending_pop_tid
                s._pending_pop_tid = None
                head_entry = s._sm.peek_front(tid)
                if head_entry is not None:
                    # Failure Case 2: LOCKED
                    # -> set INVALID, entry IS removed
                    # Spec reference: Section 2.3.2 Failure Case 2.
                    # Case 2 takes priority over Case 1 (LOCKED check first)
                    if s._ftq_status[tid] == FTQCL.LOCKED:
                        s._sm.pop_front(tid)
                        s._ftq_status[tid] = FTQCL.INVALID
                        s._head_valid[tid] = False
                        # No _sram_read_pending (Section 2.3.2 Case 2:
                        # FTQ transitions to INVALID, no further head read needed)
                    # Failure Case 1: bpu_history_valid=1
                    # -> set INVALID, entry NOT removed
                    # Spec reference: Section 2.3.2 Failure Case 1.
                    elif head_entry.bpu_history_valid:
                        s._ftq_status[tid] = FTQCL.INVALID
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = False
                    # Success: remove entry, set _sram_read_pending
                    else:
                        s._sm.pop_front(tid)
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = True

            # --- Phase 4: Process pending insert ---
            # Insert is skipped for tids that had control signals
            # (priority: squash > lock > invalidate > popHead > insert)
            if s._pending_insert is not None:
                req = s._pending_insert
                s._pending_insert = None
                tid = req.ftq_tid
                if tid not in _control_signal_tids:
                    if (
                        s._ftq_status[tid] != FTQCL.INVALID
                        and s._sm.free_head != StorageManager.INVALID
                    ):
                        idx = s._sm.push_back(tid)
                        if idx != StorageManager.INVALID:
                            entry = s._sm.entries[idx]
                            entry.tid = req.ftq_tid
                            entry.start_pc = req.ftq_start_pc
                            entry.end_pc = req.ftq_end_pc
                            entry.pred_target = req.ftq_pred_target
                            entry.is_branch = req.ftq_is_branch
                            entry.branch_taken = req.ftq_branch_taken
                            entry.bb_idx = req.ftq_bb_idx
                            # bpu_history_valid is implicit True at insertion
                            # (Spec Section 2.1)
                            entry.bpu_history_valid = True
                            entry.valid = True
                            # If inserting into empty queue for this tid,
                            # forward data to _head_reg immediately
                            if (
                                s._sm.count[tid] == 1
                                and not s._head_valid[tid]
                            ):
                                s._head_reg[tid] = _entry_to_head_entry(
                                    entry, seqnum=req.ftq_seqnum
                                )
                                s._head_seqnum[tid] = req.ftq_seqnum
                                s._head_valid[tid] = True

        s._process_update_ff = _process_update_ff
