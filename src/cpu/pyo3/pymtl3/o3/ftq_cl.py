import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.ftq_ctrl_ifc import FTQInsertReq
from .interfaces.ftq_pop_head_ifc import PopHeadReq, PopHeadResp
from .interfaces.ftq_read_head_ifc import FTQHeadEntry, ReadHeadResp
from .interfaces.ftq_fetch_ifc import FtqToFetchReq
from .params import O3Params as P


class FTQEntry:
    """Single FTQ entry storing fetch target data.

    Spec reference: Section 2.1 FTQ Entry Structure, Section 3.1 bac_to_ftq signals.
    Minimal storage per Section 9.2 (Option A compatible).
    Note: seqnum is NOT stored in SRAM (Section 9.2 bypass design).
    """

    __slots__ = [
        "seqnum",              # FTSeqNumWidth=16 (bypassed, not in SRAM)
        "tid",                 # ThreadIdWidth (log2(MaxThreads))
        "start_pc",            # AddrWidth=64
        "end_pc",              # AddrWidth=64
        "pred_target",         # AddrWidth=64
        "is_branch",           # 1 bit
        "branch_taken",        # 1 bit
        "bpred_hist",          # HistPtrWidth=8
        "branch_type",         # BranchTypeWidth=3
        "valid",               # 1 bit
        "actually_taken",      # 1 bit
        "bpu_history_valid",   # 1 bit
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

    Architecture:
    - Circular buffer with insert/pop/squash operations
    - Per-thread head register (FTQHeadEntry) for combinational read_head
    - SRAM read bubble: after pop, head_valid is deasserted for one cycle
      while the next entry is read from the SRAM into the head register
    - Per-thread status tracking (Valid, Invalid, Locked)
    - Pending operation buffers: all mutations go through @update_ff

    Interface contract:
    - insert(tid, req) -> bool: BAC pushes fetch targets; buffers the request,
      processed in @update_ff. Returns True if buffered (actual rejection
      happens in @update_ff if full or INVALID).
    - pop_head(req) -> PopHeadResp: Fetch requests to pop the head entry.
      Returns response immediately (combinational check of current state).
      Two failure cases:
        Case 1 (fail_reason=0): bpu_history_valid=True → entry NOT removed,
          FTQ→INVALID, head_valid deasserted
        Case 2 (fail_reason=1): FTQ is LOCKED → entry IS removed,
          FTQ→INVALID
    - read_head(tid) -> ReadHeadResp: Combinational read from head register.
    - squash(tid): Invalidate all entries for tid, compact, set VALID.
    - lock(tid) / unlock(): Lock/unlock FTQ for complex instructions.
      unlock() is a no-op per spec Section 2.6.2.
    - invalidate(tid): Set INVALID if non-empty; prevents dequeue.
    - reset_state(tid): Clear entries for tid, compact, unlock, set VALID.
    - is_full() -> bool: Back-pressure signal (global).
    - is_empty(tid) -> bool: True if no valid entries for tid.
    - size(tid) -> int: Per-thread entry count.
    - num_free_entries() -> int: Global free entry count.
    - is_head_ready(tid) -> bool: status != INVALID and has entries.
    - find_entry_by_seqnum(seqnum, tid) -> (idx, entry): For preDecode.
    - for_all_backward(tid, func): Iterate tail-to-head for BPU rollback.

    State invariants:
    - 0 <= _head, _tail < _ftq_entries
    - _count == number of valid entries in the circular buffer
    - After any mutating operation, entries are compacted so that all valid
      entries are contiguous from _head to _head+_count-1 (mod _ftq_entries).
    - _ftq_status[tid] in {VALID, INVALID, LOCKED} for all tid
    - ftq_entries is a power of 2 (required for modulo indexing)
    - _head_reg[tid] stores a copy (FTQHeadEntry) of the head entry for tid
    - _head_valid[tid] is True when _head_reg[tid] has valid data
    - _sram_read_pending[tid] is True when waiting for SRAM read to resolve

    Sim tick / sim reset interface:
    - sim_tick() drives @update_once then @update_ff blocks automatically
    - sim_reset() sets reset=True, runs update blocks, then reset=False
    - Components must NOT define their own tick() function

    RTL convertibility notes:
    - _pending_inserts, _pending_pop, _pending_squash, _pending_invalidate,
      _pending_lock, _pending_reset_state are dynamic Python lists/sets;
      must be converted to fixed-size arrays with valid flags for RTL.
    - _compact() uses a temporary list; RTL will use shift/compact logic.
    - for_all_backward() callback pattern; RTL will inline per-caller.
    - ftq_to_fetch (CallerIfcCL): CL model uses direct read_head() calls;
      RTL conversion must wire this to send FtqToFetchReq each cycle.
    - ftq_full (CallerIfcCL): Back-pressure signal to BAC; future use.
      CL model uses direct is_full() calls instead.

    Spec reference: Section 2.1-2.10, Section 3.1-3.6, Section 9.2.
    """

    # FTQ status enum per thread (Section 5.3 HW recommendation)
    INVALID = 0  # Prevents Fetch consumption; entries not cleared
    VALID = 1    # Normal operation
    LOCKED = 2   # Complex instruction; BAC halted

    def construct(s, ftq_entries=P.FTQEntries, max_threads=P.MaxThreads):
        s._ftq_entries = ftq_entries
        s._max_threads = max_threads

        if ftq_entries & (ftq_entries - 1) != 0:
            raise ValueError(
                f"ftq_entries must be a power of 2 for modulo indexing, got {ftq_entries}"
            )

        # --- Circular buffer storage ---
        s._entries = [FTQEntry() for _ in range(ftq_entries)]
        s._head = 0  # Next entry to dequeue (Fetch reads from here)
        s._tail = 0  # Next entry to insert (BAC writes here)
        s._count = 0  # Number of valid entries

        # --- Per-thread FTQ status ---
        s._ftq_status = [FTQCL.VALID] * max_threads

        # --- Per-thread head register (combinational read path) ---
        s._head_valid = [False] * max_threads
        s._head_reg = [None] * max_threads  # FTQHeadEntry or None
        s._sram_read_pending = [False] * max_threads

        # --- Pending operation buffers ---
        # RTL convertibility: must be fixed-size arrays with valid flags
        s._pending_inserts = []       # list of (tid, FTQInsertReq)
        s._pending_pop = {}           # tid -> PopHeadReq (at most 1/tid/cycle)
        s._pending_pop_resp = {}      # tid -> PopHeadResp (computed combinationally)
        s._pending_squash = set()     # set of tids
        s._pending_invalidate = set() # set of tids
        s._pending_lock = set()       # set of tids
        s._pending_reset_state = set() # set of tids

        # --- External interfaces ---
        def bac_to_ftq_method(req):
            """Handle BAC insert request (Section 3.1).

            Wires directly to insert() so that callers using the
            CalleeIfcCL interface (e.g., BAC via //= connection)
            get the same buffered-insert behavior.
            """
            return s.insert(req.ftq_tid, req)

        def bac_to_ftq_rdy():
            return True

        s.bac_to_ftq = CalleeIfcCL(
            method=bac_to_ftq_method, rdy=bac_to_ftq_rdy
        )
        # ftq_to_fetch: sends FtqToFetchReq to Fetch each cycle.
        # CL model uses direct read_head() calls instead; this interface
        # exists for RTL conversion where data must flow through wires.
        s.ftq_to_fetch = CallerIfcCL(Type=FtqToFetchReq)
        # ftq_full: back-pressure signal to BAC (future use).
        # CL model uses direct is_full() calls instead.
        s.ftq_full = CallerIfcCL(Type=None)

        # ----------------------------------------------------------------
        # Internal helpers
        # ----------------------------------------------------------------

        def _compact():
            """Remove invalid (gap) entries and re-pack the circular buffer.

            WHY: The Fetch stage consumes entries sequentially from head.
            Gaps from squashed entries would require Fetch to scan/skip,
            so we compact to maintain sequential access from head.

            After clearing entries for a specific tid, the circular buffer
            may have gaps (invalid entries between valid ones).  This helper
            collects all remaining valid entries, writes them back starting
            at index 0, and updates head/tail/count accordingly.

            RTL convertibility: temporary list must be replaced with
            shift/compact logic in hardware.
            """
            # Parallel scan: OK for small FTQ (N<=64 entries)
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

        def _find_head_for_tid(tid):
            """Find the first valid FTQEntry matching tid (head of that thread).

            Returns the FTQEntry object (reference, not copy) or None.
            Used by pop_head to check bpu_history_valid.
            """
            # Parallel scan: OK for small FTQ (N<=64 entries)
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

        def _ftqentry_to_head_entry(entry, seqnum=None):
            """Convert an FTQEntry to an FTQHeadEntry for the head register.

            Spec reference: Section 9.2 - seqnum is bypassed from bac_to_ftq,
            not stored in SRAM. After SRAM read bubble, seqnum=0.
            """
            return FTQHeadEntry(
                ft_seqnum=seqnum if seqnum is not None else 0,
                start_pc=entry.start_pc,
                end_pc=entry.end_pc,
                pred_target=entry.pred_target,
                is_branch=entry.is_branch,
                branch_taken=entry.branch_taken,
                bpred_hist=entry.bpred_hist,
                bpu_history_valid=entry.bpu_history_valid,
            )

        s._ftqentry_to_head_entry = _ftqentry_to_head_entry

        def _count_for_tid(tid):
            """Count valid entries for a specific thread.

            Parallel scan: OK for small FTQ (N<=64 entries).
            """
            if s._count == 0:
                return 0
            count = 0
            idx = s._head
            for _ in range(s._count):
                entry = s._entries[idx]
                if entry.valid and entry.tid == tid:
                    count += 1
                idx = (idx + 1) % s._ftq_entries
            return count

        s._count_for_tid = _count_for_tid

        # ----------------------------------------------------------------
        # Public methods (combinational reads / operation buffers)
        # ----------------------------------------------------------------

        def insert(tid, ftq_req):
            """Buffer an insert request for processing in @update_ff.

            Spec reference: Section 3.5 ftq_insert_valid.
            Returns True (request is buffered). Actual validation
            (full check, INVALID check) happens in @update_ff.
            """
            s._pending_inserts.append((tid, ftq_req))
            return True

        s.insert = insert

        def pop_head(req):
            """Pop head request from Fetch.

            Spec reference: Section 3.4 pop_head Interface.
            Returns PopHeadResp immediately (combinational check).
            The actual state change is buffered and processed in @update_ff.

            Failure cases:
            - Case 1 (fail_reason=0): bpu_history_valid=True on head entry.
              Entry NOT removed, FTQ→INVALID.
            - Case 2 (fail_reason=1): FTQ is LOCKED.
              Entry IS removed, FTQ→INVALID.
            """
            tid = req.tid
            # Find the head entry for this tid
            head_entry = s._find_head_for_tid(tid)

            if head_entry is None:
                # No entry for this tid
                resp = PopHeadResp(valid=True, success=False, fail_reason=0)
                s._pending_pop[tid] = req
                s._pending_pop_resp[tid] = resp
                return resp

            # Check failure conditions (combinational)
            # LOCKED check takes priority over bpu_history_valid
            # (Spec Section 2.3.2: Case 2 is a control-signal failure)
            if s._ftq_status[tid] == FTQCL.LOCKED:
                # Case 2: FTQ is LOCKED
                resp = PopHeadResp(valid=True, success=False, fail_reason=1)
            elif head_entry.bpu_history_valid:
                # Case 1: bpu_history_valid is True
                resp = PopHeadResp(valid=True, success=False, fail_reason=0)
            else:
                # Success
                resp = PopHeadResp(valid=True, success=True, fail_reason=0)

            s._pending_pop[tid] = req
            s._pending_pop_resp[tid] = resp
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
                s._ftq_status[tid] != FTQCL.INVALID
                and s._count_for_tid(tid) > 0
            )
            entry_count = s._count_for_tid(tid)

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
            Clears entries for the specified tid only, then compacts.
            Sets ftq_status[tid] = Valid.
            """
            s._pending_squash.add(tid)

        s.squash = squash

        def lock(tid):
            """Buffer a lock request for processing in @update_ff.

            Spec reference: Section 2.5 FTQ locking, Section 3.5 ftq_lock_valid.
            """
            s._pending_lock.add(tid)

        s.lock = lock

        def unlock():
            """unlock() is a no-op per spec Section 2.6.2.

            The FTQ is not explicitly unlocked. The lock resolves through
            the popHead() failure path: popHead on locked FTQ sets INVALID,
            then BAC calls squash() to restore VALID.
            """
            pass

        s.unlock = unlock

        def invalidate(tid):
            """Buffer an invalidate request for processing in @update_ff.

            Spec reference: Section 3.6 bac_resteer_req_invalidate_ftq.
            Sets ftq_status[tid] = Invalid if non-empty (prevents Fetch
            consumption but does not clear entries).
            """
            s._pending_invalidate.add(tid)

        s.invalidate = invalidate

        def reset_state(tid):
            """Buffer a reset_state request for processing in @update_ff.

            Spec reference: Section 2.10 clearStates(), Section 3.5 ftq_reset_valid.
            Clears entries for the specified tid only, then compacts.
            Unlocks and sets Valid status.
            """
            s._pending_reset_state.add(tid)

        s.reset_state = reset_state

        def is_full():
            """Check if FTQ is full (back-pressure).

            Spec reference: Section 3.5 ftq_is_full.
            Global check (not per-thread).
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

        def is_head_ready(tid):
            """Check if head is ready (status != INVALID and has entries).

            Spec reference: Section 3.5 ftq_is_head_ready.
            """
            return (
                s._ftq_status[tid] != FTQCL.INVALID
                and s._count_for_tid(tid) > 0
            )

        s.is_head_ready = is_head_ready

        def is_empty(tid):
            """Check if FTQ is empty for a given thread.

            Spec reference: Section 3.5 ftq_is_empty.
            """
            return s._count_for_tid(tid) == 0

        s.is_empty = is_empty

        def size(tid):
            """Get per-thread entry count.

            Spec reference: Section 3.5 ftq_size.
            """
            return s._count_for_tid(tid)

        s.size = size

        def num_free_entries():
            """Get number of free entries (global).

            Spec reference: Section 3.5 ftq_num_free_entries.
            """
            return s._ftq_entries - s._count

        s.num_free_entries = num_free_entries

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
            # Parallel scan: OK for small FTQ (N<=64 entries)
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
            # Parallel scan: OK for small FTQ (N<=64 entries)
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

        # ----------------------------------------------------------------
        # @update_ff: Sequential state update
        # ----------------------------------------------------------------

        @update_ff
        def up_ftq():
            if s.reset:
                # Reset all state
                for entry in s._entries:
                    entry.valid = False
                    entry.seqnum = 0
                    entry.tid = 0
                    entry.start_pc = 0
                    entry.end_pc = 0
                    entry.pred_target = 0
                    entry.is_branch = False
                    entry.branch_taken = False
                    entry.bpred_hist = 0
                    entry.branch_type = 0
                    entry.actually_taken = False
                    entry.bpu_history_valid = False
                s._head = 0
                s._tail = 0
                s._count = 0
                for tid in range(s._max_threads):
                    s._ftq_status[tid] = FTQCL.VALID
                    s._head_valid[tid] = False
                    s._head_reg[tid] = None
                    s._sram_read_pending[tid] = False
                # Clear pending operations
                s._pending_inserts = []
                s._pending_pop = {}
                s._pending_pop_resp = {}
                s._pending_squash = set()
                s._pending_invalidate = set()
                s._pending_lock = set()
                s._pending_reset_state = set()
            else:
                # --- Resolve SRAM read bubble from previous cycle ---
                # If sram_read_pending was set, read the next head entry
                # into head_reg and deassert sram_read_pending.
                #
                # NOTE (Checklist Section 1 - multi-phase dependency):
                # The phases below (inserts, pops, status control) run
                # sequentially within this @update_ff.  Phase 2 (pops)
                # reads _count and _entries which Phase 1 (inserts) may
                # have modified.  This is acceptable because:
                #   1. BAC inserts at tail, Fetch pops from head — they
                #      target different entries unless the FTQ has only
                #      one entry for that tid.
                #   2. In hardware, insert and pop are simultaneous; the
                #      CL model's sequential ordering within @update_ff
                #      is a modeling convenience that doesn't affect
                #      cycle-accurate behavior for the test scenarios.
                #   3. If strict phase independence is needed for RTL
                #      conversion, restructure to snapshot state before
                #      processing or move to @update combinational logic.
                for tid in range(s._max_threads):
                    if s._sram_read_pending[tid]:
                        s._sram_read_pending[tid] = False
                        head_entry = s._find_head_for_tid(tid)
                        if head_entry is not None:
                            # Section 9.2: seqnum is NOT stored in SRAM,
                            # so after SRAM read bubble, ft_seqnum=0
                            s._head_reg[tid] = s._ftqentry_to_head_entry(
                                head_entry, seqnum=0
                            )
                            s._head_valid[tid] = True
                        else:
                            s._head_reg[tid] = None
                            s._head_valid[tid] = False

                # --- Phase 1: Process inserts ---
                # Insert into circular buffer; bpu_history_valid is implicit
                # True at insertion (Section 2.1).
                for tid, ftq_req in s._pending_inserts:
                    if s._ftq_status[tid] == FTQCL.INVALID:
                        # Reject: thread status is INVALID
                        continue
                    if s._count >= s._ftq_entries:
                        # Reject: FTQ is full
                        continue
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
                    # Section 2.1: bpu_history_valid is implicit True at
                    # insertion ("Written by BAC at enqueue, bpu_history_valid = 1")
                    entry.bpu_history_valid = True
                    s._tail = (s._tail + 1) % s._ftq_entries
                    s._count += 1

                    # Forward path: if head_valid was False and no
                    # sram_read_pending, set head_reg directly (no bubble)
                    if not s._head_valid[tid] and not s._sram_read_pending[tid]:
                        s._head_reg[tid] = s._ftqentry_to_head_entry(
                            entry, seqnum=ftq_req.ftq_seqnum
                        )
                        s._head_valid[tid] = True

                # --- Phase 2: Process pops ---
                for tid, req in s._pending_pop.items():
                    resp = s._pending_pop_resp.get(tid)
                    if resp is None:
                        continue

                    if resp.success:
                        # Success: remove the head entry for this tid
                        head_entry = s._find_head_for_tid(tid)
                        if head_entry is not None:
                            head_entry.valid = False
                            s._compact()
                        # Deassert head_valid, set sram_read_pending
                        # (SRAM read bubble: one cycle to read next entry)
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = True
                    elif resp.fail_reason == 0:
                        # Case 1: bpu_history_valid=True
                        # Entry NOT removed, FTQ→INVALID
                        s._ftq_status[tid] = FTQCL.INVALID
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = False
                    elif resp.fail_reason == 1:
                        # Case 2: FTQ is LOCKED
                        # Entry IS removed, FTQ→INVALID
                        head_entry = s._find_head_for_tid(tid)
                        if head_entry is not None:
                            head_entry.valid = False
                            s._compact()
                        s._ftq_status[tid] = FTQCL.INVALID
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = False

                # --- Phase 3: Status control with priority arbitration ---
                # Priority: squash > lock > invalidate > reset_state
                # Each tid gets exactly one winner; lower-priority operations
                # for the same tid are suppressed.
                # Squash and reset_state also clear entries; lock and invalidate
                # do not.
                for tid in range(s._max_threads):
                    if tid in s._pending_squash:
                        # Squash: clear entries, compact, set VALID
                        for entry in s._entries:
                            if entry.valid and entry.tid == tid:
                                entry.valid = False
                        s._compact()
                        s._ftq_status[tid] = FTQCL.VALID
                        s._head_valid[tid] = False
                        s._head_reg[tid] = None
                        s._sram_read_pending[tid] = False
                    elif tid in s._pending_lock:
                        # Lock: set LOCKED (entries preserved)
                        s._ftq_status[tid] = FTQCL.LOCKED
                    elif tid in s._pending_invalidate:
                        # Invalidate: set INVALID if non-empty
                        if s._count_for_tid(tid) > 0:
                            s._ftq_status[tid] = FTQCL.INVALID
                            s._head_valid[tid] = False
                    elif tid in s._pending_reset_state:
                        # Reset state: clear entries, compact, set VALID
                        for entry in s._entries:
                            if entry.valid and entry.tid == tid:
                                entry.valid = False
                        s._compact()
                        s._ftq_status[tid] = FTQCL.VALID
                        s._head_valid[tid] = False
                        s._head_reg[tid] = None
                        s._sram_read_pending[tid] = False

                # --- Clear pending operations ---
                s._pending_inserts = []
                s._pending_pop = {}
                s._pending_pop_resp = {}
                s._pending_squash = set()
                s._pending_invalidate = set()
                s._pending_lock = set()
                s._pending_reset_state = set()

        # Expose for test harness (mock environment calls this directly;
        # real PyMTL3 runtime invokes @update_ff automatically)
        s.up_ftq = up_ftq
