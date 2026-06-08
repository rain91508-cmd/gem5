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
from .params import O3Params as P


class FTQEntry:
    """Single FTQ entry storing fetch target data.

    Spec reference: Section 3.1 bac_to_ftq signals.
    Minimal storage per Section 9.2 (Option A compatible).
    """

    __slots__ = [
        "seqnum",
        "tid",
        "start_pc",
        "end_pc",
        "pred_target",
        "is_branch",
        "branch_taken",
        "bpred_hist",
        "branch_type",
        "valid",
        "actually_taken",
        "bpu_history_valid",
    ]

    def __init__(self):
        self.seqnum = 0
        self.tid = 0
        self.start_pc = 0
        self.end_pc = 0
        self.pred_target = 0
        self.is_branch = False
        self.branch_taken = False
        self.bpred_hist = 0
        self.branch_type = 0
        self.valid = False
        self.actually_taken = False
        self.bpu_history_valid = False


class FTQCL(Component):
    """Fetch Target Queue - buffers fetch targets from BAC for the Fetch stage.

    Minimal stub implementation with:
    - Circular buffer with insert/dequeue operations
    - Per-thread status tracking (Valid, Invalid, Locked)
    - Squash/lock/invalidate/reset operations

    Spec reference: Section 3.5 BAC <-> FTQ Control.
    """

    # FTQ status enum per thread (Section 3.5)
    VALID = 0  # Normal operation
    INVALID = 1  # Prevents Fetch consumption; entries not cleared
    LOCKED = 2  # Complex instruction; BAC halted

    def construct(s, ftq_entries=P.FTQEntries, max_threads=P.MaxThreads):
        s._ftq_entries = ftq_entries
        s._max_threads = max_threads

        # --- Circular buffer storage ---
        s._entries = [FTQEntry() for _ in range(ftq_entries)]
        s._head = 0  # Next entry to dequeue (Fetch reads from here)
        s._tail = 0  # Next entry to insert (BAC writes here)
        s._count = 0  # Number of valid entries

        # --- Per-thread FTQ status ---
        s._ftq_status = [FTQCL.VALID] * max_threads

        # --- External interfaces ---
        def bac_to_ftq_method(req):
            """Handle BAC insert request (Section 3.1)."""
            pass

        def bac_to_ftq_rdy():
            return True

        s.bac_to_ftq = CalleeIfcCL(
            method=bac_to_ftq_method, rdy=bac_to_ftq_rdy
        )
        s.ftq_to_fetch = CallerIfcCL(Type=None)
        s.ftq_full = CallerIfcCL(Type=None)

        # --- Public methods (called by BAC directly) ---

        def _compact():
            """Remove invalid (gap) entries and re-pack the circular buffer.

            After clearing entries for a specific tid, the circular buffer
            may have gaps (invalid entries between valid ones).  This helper
            collects all remaining valid entries, writes them back starting
            at index 0, and updates head/tail/count accordingly.
            """
            valid = []
            if s._count > 0:
                idx = s._head
                for _ in range(s._count):
                    entry = s._entries[idx]
                    if entry.valid:
                        # Copy data, not reference (entries may be overwritten)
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

        def insert(tid, ftq_req):
            """Insert a fetch target into the FTQ.

            Spec reference: Section 3.5 ftq_insert_valid.
            Returns True if insertion succeeded, False if FTQ full or
            the thread's FTQ status is INVALID.
            """
            if s._ftq_status[tid] == FTQCL.INVALID:
                return False
            if s._count >= s._ftq_entries:
                return False
            entry = s._entries[s._tail]
            entry.valid = True
            entry.seqnum = ftq_req.ftq_seqnum
            entry.tid = ftq_req.ftq_tid
            entry.start_pc = ftq_req.ftq_start_pc
            entry.end_pc = ftq_req.ftq_end_pc
            entry.pred_target = ftq_req.ftq_pred_target
            entry.is_branch = ftq_req.ftq_is_branch
            entry.branch_taken = ftq_req.ftq_branch_taken
            entry.bpred_hist = ftq_req.ftq_bpred_hist
            entry.branch_type = ftq_req.ftq_branch_type
            entry.actually_taken = ftq_req.ftq_actually_taken
            entry.bpu_history_valid = ftq_req.ftq_bpu_history_valid
            s._tail = (s._tail + 1) % s._ftq_entries
            s._count += 1
            return True

        s.insert = insert

        def dequeue(tid):
            """Dequeue the first entry matching tid for Fetch consumption.

            Returns the FTQEntry, or None if no entry for this tid.
            """
            if s._count == 0:
                return None
            # Scan from head for first entry matching tid
            idx = s._head
            for _ in range(s._count):
                entry = s._entries[idx]
                if entry.valid and entry.tid == tid:
                    result = FTQEntry()
                    for attr in FTQEntry.__slots__:
                        setattr(result, attr, getattr(entry, attr))
                    entry.valid = False
                    s._compact()
                    return result
                idx = (idx + 1) % s._ftq_entries
            return None

        s.dequeue = dequeue

        def peek_head(tid):
            """Peek at the first entry matching tid without dequeuing.

            Returns the FTQEntry, or None if no entry for this tid.
            """
            if s._count == 0:
                return None
            idx = s._head
            for _ in range(s._count):
                entry = s._entries[idx]
                if entry.valid and entry.tid == tid:
                    return entry
                idx = (idx + 1) % s._ftq_entries
            return None

        s.peek_head = peek_head

        def squash(tid):
            """Squash all entries for a thread.

            Spec reference: Section 2.7.2 squash(), Section 3.5 ftq_squash_valid.
            Clears entries for the specified tid only, then compacts.
            Sets ftq_status[tid] = Valid.
            """
            for entry in s._entries:
                if entry.valid and entry.tid == tid:
                    entry.valid = False
            s._compact()
            s._ftq_status[tid] = FTQCL.VALID

        s.squash = squash

        def lock(tid):
            """Lock the FTQ for a thread (complex instruction detected).

            Spec reference: Section 2.5 FTQ locking, Section 3.5 ftq_lock_valid.
            """
            s._ftq_status[tid] = FTQCL.LOCKED

        s.lock = lock

        def unlock(tid):
            """Unlock the FTQ for a thread.

            Called by resetState() after bacResteer() completes.
            """
            if s._ftq_status[tid] == FTQCL.LOCKED:
                s._ftq_status[tid] = FTQCL.VALID

        s.unlock = unlock

        def invalidate(tid):
            """Invalidate the FTQ for a thread.

            Spec reference: Section 3.6 bac_resteer_req_invalidate_ftq.
            Sets ftq_status[tid] = Invalid (prevents Fetch consumption
            but does not clear entries). Entries are cleared by resetState().
            """
            s._ftq_status[tid] = FTQCL.INVALID

        s.invalidate = invalidate

        def reset_state(tid):
            """Reset FTQ state for a thread.

            Spec reference: Section 2.10 clearStates(), Section 3.5 ftq_reset_valid.
            Clears entries for the specified tid only, then compacts.
            Unlocks and sets Valid status.
            """
            for entry in s._entries:
                if entry.valid and entry.tid == tid:
                    entry.valid = False
            s._compact()
            s._ftq_status[tid] = FTQCL.VALID

        s.reset_state = reset_state

        def is_full(tid):
            """Check if FTQ is full (back-pressure).

            Spec reference: Section 3.5 ftq_is_full.
            """
            return s._count >= s._ftq_entries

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

        def is_empty(tid):
            """Check if FTQ is empty for a given thread.

            Spec reference: Section 3.5 ftq_is_empty.
            """
            if s._count == 0:
                return True
            idx = s._head
            for _ in range(s._count):
                entry = s._entries[idx]
                if entry.valid and entry.tid == tid:
                    return False
                idx = (idx + 1) % s._ftq_entries
            return True

        s.is_empty = is_empty

        def get_status(tid):
            """Get FTQ status for a thread (for debugging)."""
            return s._ftq_status[tid]

        s.get_status = get_status

        def get_count():
            """Get number of entries in FTQ (for debugging)."""
            return s._count

        s.get_count = get_count

        def get_entry(idx):
            """Get entry at index (for updatePreDecode reconciliation)."""
            if 0 <= idx < s._ftq_entries:
                return s._entries[idx]
            return None

        s.get_entry = get_entry

        def find_entry_by_seqnum(seqnum, tid):
            """Find FTQ entry by sequence number.

            Used by updatePreDecode to locate the FTQ entry
            matching a pre-decoded branch.
            Returns (index, entry) or (None, None).
            """
            for i in range(s._ftq_entries):
                entry = s._entries[i]
                if entry.valid and entry.seqnum == seqnum and entry.tid == tid:
                    return i, entry
            return None, None

        s.find_entry_by_seqnum = find_entry_by_seqnum

        def for_all_backward(tid, func):
            """Iterate FTQ entries from tail to head (youngest to oldest).

            Spec reference: Section 2.7.1 squashBpuHistories() iterates
            in reverse order (tail-to-head) to revert BPU histories.
            """
            if s._count == 0:
                return
            # Walk from tail-1 to head (reverse order)
            idx = (s._tail - 1) % s._ftq_entries
            for _ in range(s._count):
                entry = s._entries[idx]
                if entry.valid and entry.tid == tid:
                    func(entry)
                if idx == s._head:
                    break
                idx = (idx - 1) % s._ftq_entries

        s.for_all_backward = for_all_backward

        def get_all_entries(tid):
            """Return list of all valid entries for a thread (head-to-tail).

            Used for testing and debugging.
            """
            result = []
            if s._count == 0:
                return result
            idx = s._head
            for _ in range(s._count):
                entry = s._entries[idx]
                if entry.valid and entry.tid == tid:
                    result.append(entry)
                idx = (idx + 1) % s._ftq_entries
            return result

        s.get_all_entries = get_all_entries

        @update_ff
        def up_ftq():
            if s.reset:
                # Reset all state
                for entry in s._entries:
                    entry.valid = False
                s._head = 0
                s._tail = 0
                s._count = 0
                for tid in range(s._max_threads):
                    s._ftq_status[tid] = FTQCL.VALID
            else:
                pass
