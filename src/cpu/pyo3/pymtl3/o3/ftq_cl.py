"""FTQCL — Fetch Target Queue (CL level).

Single shared circular buffer with tid filtering. Buffers fetch targets
from BAC for the Fetch stage.

Spec reference: FTQ Block Spec Sections 2-3, 9.
Design decisions: Grilling session (see ADR).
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
        "bpred_hist",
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
        self.bpred_hist = 0
        self.bpu_history_valid = False
        self.valid = False


# ---------------------------------------------------------------------------
# FTQCL — Fetch Target Queue Component
# ---------------------------------------------------------------------------


class FTQCL(Component):
    """Fetch Target Queue — buffers fetch targets from BAC for the Fetch stage.

    Single shared circular buffer with tid filtering (NOT per-thread banking).
    Per-thread status tracking (VALID, INVALID, LOCKED).

    Spec reference: Sections 2-3, 9.
    """

    # FTQ status enum per thread (Section 5.3)
    # HW encoding: Invalid=0, Valid=1, Locked=2
    # (C++ has Invalid=0, Valid=1, Full=2(dead), Locked=3;
    #  Full omitted, Locked remapped to 2)
    INVALID = 0  # Prevents Fetch consumption; entries not cleared
    VALID = 1  # Normal operation
    LOCKED = 2  # Complex instruction; BAC halted

    def construct(s, ftq_entries=P.FTQEntries, max_threads=P.MaxThreads):
        s._ftq_entries = ftq_entries
        s._max_threads = max_threads

        # --- Circular buffer storage (Section 9.6) ---
        s._entries = [FTQEntry() for _ in range(ftq_entries)]
        s._head = 0  # Next entry to dequeue (Fetch reads from here)
        s._tail = 0  # Next entry to insert (BAC writes here)
        s._count = 0  # Number of valid entries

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
        s._pending_insert = None  # FTQInsertReq or None
        s._pending_pop_tid = None  # int or None: tid of pending pop request
        s._pending_squash = [False] * max_threads
        s._pending_lock = [False] * max_threads
        s._pending_invalidate = [False] * max_threads

        # ------------------------------------------------------------------
        # Internal helpers
        # ------------------------------------------------------------------

        def _count_for_tid(tid):
            """Count valid entries matching tid in the circular buffer."""
            if s._count == 0:
                return 0
            n = 0
            idx = s._head
            for _ in range(s._count):
                if s._entries[idx].valid and s._entries[idx].tid == tid:
                    n += 1
                idx = (idx + 1) % s._ftq_entries
            return n

        s._count_for_tid = _count_for_tid

        def _find_head_for_tid(tid):
            """Find first valid entry matching tid from head. Returns FTQEntry or None."""
            if s._count == 0:
                return None
            idx = s._head
            for _ in range(s._count):
                entry = s._entries[idx]
                if entry.valid and entry.tid == tid:
                    return entry
                idx = (idx + 1) % s._ftq_entries
            return None

        s._find_head_for_tid = _find_head_for_tid

        def _compact():
            """Remove invalid (gap) entries and re-pack the circular buffer.

            After clearing entries for a specific tid, the circular buffer
            may have gaps. This helper collects all remaining valid entries,
            writes them back starting at index 0, and updates head/tail/count.
            """
            valid = []
            if s._count > 0:
                idx = s._head
                for _ in range(s._count):
                    entry = s._entries[idx]
                    if entry.valid:
                        copy = FTQEntry()
                        for attr in FTQEntry.__slots__:
                            setattr(copy, attr, getattr(entry, attr))
                        valid.append(copy)
                    idx = (idx + 1) % s._ftq_entries
            # Clear all slots
            for entry in s._entries:
                entry.valid = False
            # Write valid entries back contiguously from index 0
            for i, src in enumerate(valid):
                dst = s._entries[i]
                for attr in FTQEntry.__slots__:
                    setattr(dst, attr, getattr(src, attr))
            s._head = 0
            s._tail = len(valid)
            s._count = len(valid)

        s._compact = _compact

        def _entry_to_head_entry(entry, seqnum=0):
            """Convert an FTQEntry to an FTQHeadEntry for the head register.

            Spec reference: Section 2.1, Section 9.2 (seqnum bypass).
            seqnum is forwarded from the pending insert, not from SRAM.
            """
            return FTQHeadEntry(
                ft_seqnum=seqnum,
                start_pc=entry.start_pc,
                end_pc=entry.end_pc,
                pred_target=entry.pred_target,
                is_branch=entry.is_branch,
                branch_taken=entry.branch_taken,
                bpred_hist=entry.bpred_hist,
                bpu_history_valid=entry.bpu_history_valid,
            )

        s._entry_to_head_entry = _entry_to_head_entry

        def _entry_to_ftq_head_entry(entry, seqnum=0):
            """Convert an FTQEntry to a FtqHeadEntry for ftq_to_fetch interface.

            Spec reference: Section 2.1, Section 9.2 (seqnum bypass).
            """
            return FtqHeadEntry(
                ft_seqnum=seqnum,
                start_pc=entry.start_pc,
                end_pc=entry.end_pc,
                pred_target=entry.pred_target,
                is_branch=entry.is_branch,
                branch_taken=entry.branch_taken,
                bpred_hist=entry.bpred_hist,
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
            return s._count < s._ftq_entries and True  # not full

        s.bac_to_ftq = CalleeIfcCL(
            method=bac_to_ftq_method, rdy=bac_to_ftq_rdy
        )
        s.ftq_to_fetch = CallerIfcCL(Type=None)
        s.ftq_full = CallerIfcCL(Type=None)

        # ------------------------------------------------------------------
        # Combinational read methods (@update_once)
        # ------------------------------------------------------------------

        @update_once
        def read_head(tid):
            """Read head entry from _head_reg[tid].

            Spec reference: Section 2.3.1, Section 3.2.
            Returns ReadHeadResp.
            """
            head_valid = (
                s._head_valid[tid] and s._ftq_status[tid] != FTQCL.INVALID
            )
            head_ready = (
                s._ftq_status[tid] != FTQCL.INVALID and _count_for_tid(tid) > 0
            )
            entry_count = _count_for_tid(tid)
            return ReadHeadResp(
                head_valid=head_valid,
                head_entry=s._head_reg[tid],
                head_ready=head_ready,
                entry_count=entry_count,
            )

        s.read_head = read_head

        @update_once
        def is_full(tid):
            """Check if FTQ is full (back-pressure).

            Uses global _count (shared buffer), not per-tid count.
            Spec reference: Section 2.8.
            """
            return s._count >= s._ftq_entries

        s.is_full = is_full

        @update_once
        def is_ready(tid):
            """Check if FTQ is valid/ready (not in Invalid state).

            Spec reference: Section 2.8.
            """
            return s._ftq_status[tid] != FTQCL.INVALID

        s.is_ready = is_ready

        @update_once
        def is_locked(tid):
            """Check if FTQ is locked.

            Spec reference: Section 2.8.
            """
            return s._ftq_status[tid] == FTQCL.LOCKED

        s.is_locked = is_locked

        @update_once
        def is_head_ready(tid):
            """Check if head entry is ready for consumption.

            Returns True if status != INVALID and there are entries for tid.
            Spec reference: Section 2.8.
            """
            return (
                s._ftq_status[tid] != FTQCL.INVALID and _count_for_tid(tid) > 0
            )

        s.is_head_ready = is_head_ready

        @update_once
        def size(tid):
            """Count of entries for tid.

            Spec reference: Section 2.8.
            """
            return _count_for_tid(tid)

        s.size = size

        @update_once
        def num_free_entries(tid):
            """Number of free entries (global shared buffer).

            Spec reference: Section 2.8.
            """
            return s._ftq_entries - s._count

        s.num_free_entries = num_free_entries

        @update_once
        def get_status(tid):
            """Get FTQ status for a thread."""
            return s._ftq_status[tid]

        s.get_status = get_status

        @update_once
        def get_count():
            """Get total number of entries in FTQ."""
            return s._count

        s.get_count = get_count

        @update_once
        def is_empty(tid):
            """Check if FTQ is empty for a given thread.

            Spec reference: Section 2.8.
            """
            return _count_for_tid(tid) == 0

        s.is_empty = is_empty

        # ------------------------------------------------------------------
        # State-update methods (buffered, processed in @update_ff)
        # ------------------------------------------------------------------

        def insert(tid, ftq_req):
            """Buffer an insert request for @update_ff processing.

            Spec reference: Section 2.2.
            Returns True if request was buffered (will be processed next cycle
            if not full and not INVALID for that tid).
            """
            s._pending_insert = ftq_req
            return True

        s.insert = insert

        def pop_head(req):
            """Buffer a pop_head request for @update_ff processing.

            Spec reference: Section 2.3.2.
            Returns PopHeadResp indicating success/failure.
            """
            tid = req.tid
            s._pending_pop_tid = tid
            # Return immediate response based on current state
            if _count_for_tid(tid) == 0:
                return PopHeadResp(valid=True, success=False, fail_reason=0)
            head_entry = _find_head_for_tid(tid)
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

        s.pop_head = pop_head

        def squash(tid):
            """Buffer a squash request for @update_ff processing.

            Spec reference: Section 2.4.
            """
            s._pending_squash[tid] = True

        s.squash = squash

        def invalidate(tid):
            """Buffer an invalidate request for @update_ff processing.

            Only sets INVALID if non-empty for that tid (matches spec Section 2.5).
            Spec reference: Section 2.5.
            """
            s._pending_invalidate[tid] = True

        s.invalidate = invalidate

        def lock(tid):
            """Buffer a lock request for @update_ff processing.

            Spec reference: Section 2.6.1.
            """
            s._pending_lock[tid] = True

        s.lock = lock

        def unlock(tid):
            """No-op: FTQ is not explicitly unlocked per spec Section 2.6.2.

            The lock resolves through the popHead() failure path:
            popHead() on a locked FTQ sets INVALID, then BAC calls squash()
            to restore VALID. Direct Locked→Valid transition is not allowed.
            Spec reference: Section 2.6.2.
            """
            # Per spec Section 2.6.2: "The FTQ is not explicitly unlocked."
            # The lock resolves through popHead failure → invalidate → squash.
            # No direct Locked→Valid transition is permitted.
            pass

        s.unlock = unlock

        def reset_state(tid):
            """Clear entries for tid, compact, set VALID (immediate).

            Spec reference: Section 2.9.
            """
            for entry in s._entries:
                if entry.valid and entry.tid == tid:
                    entry.valid = False
            _compact()
            s._ftq_status[tid] = FTQCL.VALID
            s._head_valid[tid] = False
            s._sram_read_pending[tid] = False
            # Re-read head for this tid if entries remain
            head_entry = _find_head_for_tid(tid)
            if head_entry is not None:
                s._head_reg[tid] = _entry_to_head_entry(head_entry)
                s._head_valid[tid] = True
            else:
                s._head_reg[tid] = None

        s.reset_state = reset_state

        def for_all_backward(tid, func):
            """Iterate from tail to head for tid, apply func.

            Synchronous with register-stored state (Design Decision 4).
            Spec reference: Section 2.11.
            """
            if s._count == 0:
                return
            # Walk from tail-1 to head (reverse order: youngest to oldest)
            idx = (s._tail - 1) % s._ftq_entries
            for _ in range(s._count):
                entry = s._entries[idx]
                if entry.valid and entry.tid == tid:
                    func(entry)
                if idx == s._head:
                    break
                idx = (idx - 1) % s._ftq_entries

        s.for_all_backward = for_all_backward

        # ------------------------------------------------------------------
        # @update_ff — sequential state updates
        # ------------------------------------------------------------------

        @update_ff
        def up_ftq():
            if s.reset:
                # Reset all state
                for entry in s._entries:
                    entry.valid = False
                s._head <<= 0
                s._tail <<= 0
                s._count <<= 0
                for tid in range(s._max_threads):
                    s._ftq_status[tid] = FTQCL.VALID
                    s._head_reg[tid] = None
                    s._head_valid[tid] = False
                    s._sram_read_pending[tid] = False
                    s._head_seqnum[tid] = 0
                    s._pending_squash[tid] = False
                    s._pending_lock[tid] = False
                    s._pending_invalidate[tid] = False
                s._pending_insert = None
                s._pending_pop_tid = None
            else:
                s._process_update_ff()

        # ------------------------------------------------------------------
        # _process_update_ff — resolve pending state updates
        # ------------------------------------------------------------------

        def _process_update_ff():
            """Process pending state updates with arbitration priority.

            Control signal arbitration: squash > lock > invalidate.
            SRAM read bubble resolution: if _sram_read_pending, read new head.
            """
            # --- Phase 1: Resolve SRAM read bubble ---
            for tid in range(s._max_threads):
                if s._sram_read_pending[tid]:
                    s._sram_read_pending[tid] = False
                    head_entry = _find_head_for_tid(tid)
                    if head_entry is not None:
                        # Seqnum is 0 for entries read from SRAM (bypass design)
                        # Only the most recently inserted entry's seqnum is
                        # forwarded; older entries have seqnum=0 in head_reg.
                        s._head_reg[tid] = _entry_to_head_entry(head_entry)
                        s._head_valid[tid] = True
                    else:
                        s._head_reg[tid] = None
                        s._head_valid[tid] = False

            # --- Phase 2: Process pending insert ---
            if s._pending_insert is not None:
                req = s._pending_insert
                s._pending_insert = None
                tid = req.ftq_tid
                if (
                    s._ftq_status[tid] != FTQCL.INVALID
                    and s._count < s._ftq_entries
                ):
                    entry = s._entries[s._tail]
                    entry.valid = True
                    entry.tid = req.ftq_tid
                    entry.start_pc = req.ftq_start_pc
                    entry.end_pc = req.ftq_end_pc
                    entry.pred_target = req.ftq_pred_target
                    entry.is_branch = req.ftq_is_branch
                    entry.branch_taken = req.ftq_branch_taken
                    entry.bpred_hist = req.ftq_bpred_hist
                    # bpu_history_valid is implicit True at insertion
                    # (Spec Section 2.1: "Written by BAC at enqueue,
                    #  bpu_history_valid = 1")
                    entry.bpu_history_valid = True
                    s._tail = (s._tail + 1) % s._ftq_entries
                    s._count += 1
                    # If inserting into empty queue for this tid,
                    # forward data to _head_reg immediately (no SRAM read needed)
                    if _count_for_tid(tid) == 1 and not s._head_valid[tid]:
                        s._head_reg[tid] = _entry_to_head_entry(
                            entry, seqnum=req.ftq_seqnum
                        )
                        s._head_seqnum[tid] = req.ftq_seqnum
                        s._head_valid[tid] = True

            # --- Phase 3: Process pending pop_head ---
            if s._pending_pop_tid is not None:
                tid = s._pending_pop_tid
                s._pending_pop_tid = None
                head_entry = _find_head_for_tid(tid)
                if head_entry is not None:
                    # Failure Case 2: LOCKED
                    # -> set INVALID, entry IS removed
                    # Spec reference: Section 2.3.2 Failure Case 2.
                    # Case 2 takes priority over Case 1 (LOCKED check first)
                    if s._ftq_status[tid] == FTQCL.LOCKED:
                        head_entry.valid = False
                        _compact()
                        s._ftq_status[tid] = FTQCL.INVALID
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = True
                    # Failure Case 1: bpu_history_valid=1
                    # -> set INVALID, entry NOT removed
                    # Spec reference: Section 2.3.2 Failure Case 1.
                    elif head_entry.bpu_history_valid:
                        s._ftq_status[tid] = FTQCL.INVALID
                        # Deassert head_valid: FTQ is now Invalid,
                        # consumption is blocked (Section 2.7 truth table)
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = False
                    # Success: remove entry, advance head, set _sram_read_pending
                    else:
                        head_entry.valid = False
                        _compact()
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = True

            # --- Phase 4: Apply pending control signals ---
            # Arbitration priority: squash > lock > invalidate
            for tid in range(s._max_threads):
                if s._pending_squash[tid]:
                    s._pending_squash[tid] = False
                    s._pending_lock[tid] = False
                    s._pending_invalidate[tid] = False
                    # Clear all entries for tid, compact, set VALID
                    for entry in s._entries:
                        if entry.valid and entry.tid == tid:
                            entry.valid = False
                    _compact()
                    s._ftq_status[tid] = FTQCL.VALID
                    s._head_valid[tid] = False
                    s._sram_read_pending[tid] = False
                    s._head_reg[tid] = None
                elif s._pending_lock[tid]:
                    s._pending_lock[tid] = False
                    s._ftq_status[tid] = FTQCL.LOCKED
                elif s._pending_invalidate[tid]:
                    s._pending_invalidate[tid] = False
                    # Only set INVALID if non-empty for that tid (spec Section 2.5)
                    if _count_for_tid(tid) > 0:
                        s._ftq_status[tid] = FTQCL.INVALID
                        # Deassert head_valid when invalidating non-empty FTQ
                        # (Section 2.7 truth table: invalidate deasserts valid
                        # if non-empty)
                        s._head_valid[tid] = False

        s._process_update_ff = _process_update_ff
