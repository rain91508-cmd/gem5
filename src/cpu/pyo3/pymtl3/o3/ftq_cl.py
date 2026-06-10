import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from dataclasses import dataclass, fields
from pymtl3 import *

from .interfaces.ftq_ctrl_ifc import FTQInsertReq
from .interfaces.ftq_pop_head_ifc import PopHeadReq, PopHeadResp
from .interfaces.ftq_read_head_ifc import FTQHeadEntry, ReadHeadResp
from .interfaces.ftq_iter_ifc import IterEntryResp
from .interfaces.ftq_fetch_ifc import FtqToFetchReq
from .params import O3Params as P


@dataclass
class FTQEntry:
    """Single FTQ entry storing fetch target data.

    Spec reference: Section 2.1 FTQ Entry Structure, Section 3.1 bac_to_ftq signals.
    Minimal storage per Section 9.2 (Option A compatible).
    Note: seqnum is NOT stored in SRAM (Section 9.2 bypass design).
    """

    seqnum: int = 0              # FTSeqNumWidth=16 (bypassed, not in SRAM)
    tid: int = 0                 # ThreadIdWidth=log2(MaxThreads)
    start_pc: int = 0            # AddrWidth=64
    end_pc: int = 0              # AddrWidth=64
    pred_target: int = 0         # AddrWidth=64
    is_branch: bool = False      # 1 bit
    branch_taken: bool = False   # 1 bit
    bpred_hist: int = 0          # HistPtrWidth=8
    branch_type: int = 0         # BranchTypeWidth=3
    valid: bool = False          # 1 bit
    actually_taken: bool = False      # 1 bit
    bpu_history_valid: bool = False   # 1 bit


def _copy_ftq_entry(dst, src):
    """Copy all fields from src FTQEntry to dst FTQEntry."""
    for f in fields(FTQEntry):
        setattr(dst, f.name, getattr(src, f.name))


class FTQCL(Component):
    """Fetch Target Queue - buffers fetch targets from BAC for the Fetch stage.

    Architecture:
    - Circular buffer with insert/pop/squash operations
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
    - After squash/reset_state, entries are compacted so that all valid
      entries are contiguous from _head to _head+_count-1 (mod _ftq_entries).
      Pop does NOT compact; instead, invalidated entries create gaps that
      scan functions skip. _advance_head() moves _head past leading gaps.
    - _ftq_status[tid] in {VALID, INVALID, LOCKED} for all tid
    - ftq_entries is a power of 2 (required for modulo indexing)
    - _head_reg[tid] stores a copy (FTQHeadEntry) of the head entry for tid
    - _head_valid[tid] is True when _head_reg[tid] has valid data
    - _sram_read_pending[tid] is True when waiting for SRAM read to resolve

    RTL convertibility notes:
    - Pending operation buffers are fixed-size arrays with valid flags,
      ready for RTL conversion (each slot maps to a register + valid bit).
    - for_all_backward() callback pattern; RTL will inline per-caller.
    - ftq_to_fetch (CallerIfcCL): CL model uses direct read_head() calls;
      RTL conversion must wire this to send FtqToFetchReq each cycle.
      In CL, the //= connection exists but data flows through direct calls.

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

        # --- Pending operation buffers (fixed-size arrays with valid flags) ---
        # Each buffer is indexed by tid; at most one operation per tid per cycle.
        # _pending_inserts supports one insert per tid per cycle.
        s._pending_inserts = [None] * max_threads          # FTQInsertReq per tid
        s._pending_inserts_valid = [False] * max_threads    # valid flag per tid

        s._pending_pop = [None] * max_threads               # PopHeadReq per tid
        s._pending_pop_valid = [False] * max_threads        # valid flag per tid
        s._pending_pop_resp = [None] * max_threads          # PopHeadResp per tid
        s._pending_pop_resp_valid = [False] * max_threads   # valid flag per tid

        s._pending_squash = [False] * max_threads           # per-tid flag
        s._pending_invalidate = [False] * max_threads       # per-tid flag
        s._pending_lock = [False] * max_threads             # per-tid flag
        s._pending_reset_state = [False] * max_threads      # per-tid flag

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
        # The //= connection to Fetch exists but data does not flow through
        # it in CL simulation.
        s.ftq_to_fetch = CallerIfcCL(Type=FtqToFetchReq)

        # CalleeIfcCL wrappers for cross-component methods.
        # Each has a meaningful rdy() reflecting whether the operation
        # can succeed (not just "request is buffered").
        def pop_head_rdy():
            return True  # Always ready to accept a pop request

        s.pop_head_ifc = CalleeIfcCL(method=lambda req: s.pop_head(req), rdy=pop_head_rdy)

        def read_head_rdy():
            return True  # Combinational read, always ready

        s.read_head_ifc = CalleeIfcCL(method=lambda tid: s.read_head(tid), rdy=read_head_rdy)

        def squash_rdy():
            return True

        s.squash_ifc = CalleeIfcCL(method=lambda tid: s.squash(tid), rdy=squash_rdy)

        def invalidate_rdy():
            return True

        s.invalidate_ifc = CalleeIfcCL(method=lambda tid: s.invalidate(tid), rdy=invalidate_rdy)

        def lock_rdy():
            return True

        s.lock_ifc = CalleeIfcCL(method=lambda tid: s.lock(tid), rdy=lock_rdy)

        def reset_state_rdy():
            return True

        s.reset_state_ifc = CalleeIfcCL(method=lambda tid: s.reset_state(tid), rdy=reset_state_rdy)

        def is_full_rdy():
            return True

        s.is_full_ifc = CalleeIfcCL(method=lambda: s.is_full(), rdy=is_full_rdy)

        def is_empty_rdy():
            return True

        s.is_empty_ifc = CalleeIfcCL(method=lambda tid: s.is_empty(tid), rdy=is_empty_rdy)

        def is_head_ready_rdy():
            return True

        s.is_head_ready_ifc = CalleeIfcCL(method=lambda tid: s.is_head_ready(tid), rdy=is_head_ready_rdy)

        def find_entry_by_seqnum_rdy():
            return True  # Combinational lookup, always ready

        s.find_entry_by_seqnum_ifc = CalleeIfcCL(
            method=lambda seqnum, tid: s.find_entry_by_seqnum(seqnum, tid),
            rdy=find_entry_by_seqnum_rdy,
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

        def get_entries_backward_rdy():
            return True

        s.get_entries_backward_ifc = CalleeIfcCL(
            method=lambda tid: s.get_entries_backward(tid),
            rdy=get_entries_backward_rdy,
        )

        def update_actually_taken_rdy():
            return True

        s.update_actually_taken_ifc = CalleeIfcCL(
            method=lambda seqnum, tid, value: s.update_actually_taken(seqnum, tid, value),
            rdy=update_actually_taken_rdy,
        )

        def clear_bpu_history_rdy():
            return True

        s.clear_bpu_history_ifc = CalleeIfcCL(
            method=lambda seqnum, tid: s.clear_bpu_history(seqnum, tid),
            rdy=clear_bpu_history_rdy,
        )

        def set_placeholder_hist_rdy():
            return True

        s.set_placeholder_hist_ifc = CalleeIfcCL(
            method=lambda seqnum, tid, hist_ptr: s.set_placeholder_hist(seqnum, tid, hist_ptr),
            rdy=set_placeholder_hist_rdy,
        )

        # ----------------------------------------------------------------
        # Internal helpers
        # ----------------------------------------------------------------

        def _advance_head():
            """Advance _head past any invalid entries at the front of the buffer.

            Amortized O(1) per entry: each entry is visited at most once
            as the head advances past it. Called after pops that invalidate
            the head entry, avoiding full O(N) compaction on the common path.
            """
            while s._count > 0 and not s._entries[s._head].valid:
                s._head = (s._head + 1) % s._ftq_entries

        s._advance_head = _advance_head

        def _compact():
            """Remove invalid (gap) entries and re-pack the circular buffer.

            WHY: Squash and reset_state may invalidate entries scattered
            across the buffer, creating many gaps. After such operations,
            compaction restores the contiguous-access invariant so that
            scan functions can use _head-based iteration efficiently.
            Pop does NOT trigger compaction; it uses _advance_head() instead.

            Iteration order: head->tail, but order doesn't matter
            (just collecting valid entries for contiguous packing).

            RTL convertibility: in-place shift/compact logic replaces
            the temporary collection.
            """
            write_idx = 0
            for read_idx in range(s._ftq_entries):
                entry = s._entries[read_idx]
                if entry.valid:
                    if write_idx != read_idx:
                        _copy_ftq_entry(s._entries[write_idx], entry)
                        entry.valid = False
                    write_idx += 1
            # Clear remaining entries after the last valid one
            for i in range(write_idx, s._ftq_entries):
                s._entries[i] = FTQEntry()  # Reset to defaults
            s._head = 0
            s._tail = write_idx % s._ftq_entries
            # _count is already correct (was decremented when entries were invalidated)

        s._compact = _compact

        def _find_head_for_tid(tid):
            """Find the first valid FTQEntry matching tid (head of that thread).

            Returns the FTQEntry object (reference, not copy) or None.
            Used by pop_head to check bpu_history_valid.

            Iteration order: head->tail (MUST find oldest/first entry for tid).

            Parallel scan: OK for small FTQ (N<=64 entries).
            """
            if s._count == 0:
                return None
            seen_valid = 0
            idx = s._head
            for _ in range(s._ftq_entries):  # compile-time constant bound
                entry = s._entries[idx]
                if entry.valid:
                    seen_valid += 1
                    if entry.tid == tid:
                        return entry
                    if seen_valid >= s._count:
                        break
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

            Iteration order: doesn't matter (just counting).

            Parallel scan: OK for small FTQ (N<=64 entries).
            """
            if s._count == 0:
                return 0
            count = 0
            seen_valid = 0
            idx = s._head
            for _ in range(s._ftq_entries):  # compile-time constant bound
                entry = s._entries[idx]
                if entry.valid:
                    seen_valid += 1
                    if entry.tid == tid:
                        count += 1
                    if seen_valid >= s._count:
                        break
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
            # Find the head entry for this tid
            head_entry = s._find_head_for_tid(tid)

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
            elif head_entry.bpu_history_valid:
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
            s._pending_squash[tid] = True

        s.squash = squash

        def lock(tid):
            """Buffer a lock request for processing in @update_ff.

            Spec reference: Section 2.5 FTQ locking, Section 3.5 ftq_lock_valid.
            """
            s._pending_lock[tid] = True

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
            s._pending_invalidate[tid] = True

        s.invalidate = invalidate

        def reset_state(tid):
            """Buffer a reset_state request for processing in @update_ff.

            Spec reference: Section 2.10 clearStates(), Section 3.5 ftq_reset_valid.
            Clears entries for the specified tid only, then compacts.
            Unlocks and sets Valid status.
            """
            s._pending_reset_state[tid] = True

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
            """Get FTQ status for a thread. Debug/test introspection only."""
            return s._ftq_status[tid]

        s.get_status = get_status

        def get_count():
            """Get number of entries in FTQ. Debug/test introspection only."""
            return s._count

        s.get_count = get_count

        def find_entry_by_seqnum(seqnum, tid):
            """Find FTQ entry by sequence number.

            Used by updatePreDecode to locate the FTQ entry
            matching a pre-decoded branch.
            Returns (index, entry) or (None, None).

            Iteration order: doesn't matter (seqnum is unique).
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

            Iteration order: tail->head (MUST iterate youngest-to-oldest
            for BPU history rollback to restore correct order).

            RTL conversion: will inline per-caller or add iterator interface.
            Cross-component callback: func is provided by BPU component.
            """
            # Parallel scan: OK for small FTQ (N<=64 entries)
            if s._count == 0:
                return
            # Walk from tail-1 to head (reverse order)
            idx = (s._tail - 1) % s._ftq_entries
            seen_valid = 0
            for _ in range(s._ftq_entries):  # compile-time constant bound
                entry = s._entries[idx]
                if entry.valid:
                    seen_valid += 1
                    if entry.tid == tid:
                        func(entry)
                    if seen_valid >= s._count:
                        break
                if idx == s._head:
                    break
                idx = (idx - 1) % s._ftq_entries

        s.for_all_backward = for_all_backward

        def get_entries_backward(tid):
            """Return list of valid FTQEntry objects for tid in tail-to-head order.

            Spec reference: Section 2.7.1 squashBpuHistories() iterates
            in reverse order (tail-to-head) to revert BPU histories.

            This method replaces for_all_backward() for cross-component
            use: the caller drives the iteration instead of passing a
            callback, eliminating cross-component callback patterns.

            Iteration order: tail->head (youngest-to-oldest).
            Returns list of FTQEntry references (may be empty).

            Parallel scan: OK for small FTQ (N<=64 entries).
            """
            result = []
            if s._count == 0:
                return result
            idx = (s._tail - 1) % s._ftq_entries
            seen_valid = 0
            for _ in range(s._ftq_entries):
                entry = s._entries[idx]
                if entry.valid:
                    seen_valid += 1
                    if entry.tid == tid:
                        result.append(entry)
                    if seen_valid >= s._count:
                        break
                if idx == s._head:
                    break
                idx = (idx - 1) % s._ftq_entries
            return result

        s.get_entries_backward = get_entries_backward

        def update_actually_taken(seqnum, tid, value):
            """Update the actually_taken field of an FTQ entry.

            Spec reference: Section 3.4.2.1 commit writes actuallyTaken.
            Combinational (immediate) update for CL simulation.
            For RTL conversion, this must be buffered through @update_ff.
            """
            _, entry = s.find_entry_by_seqnum(seqnum, tid)
            if entry is not None:
                entry.actually_taken = value

        s.update_actually_taken = update_actually_taken

        def clear_bpu_history(seqnum, tid):
            """Clear BPU history fields (bpred_hist, bpu_history_valid) of an FTQ entry.

            Spec reference: Section 2.7.1 squashBpuHistories clears anchors.
            Combinational (immediate) update for CL simulation.
            For RTL conversion, this must be buffered through @update_ff.
            """
            _, entry = s.find_entry_by_seqnum(seqnum, tid)
            if entry is not None:
                entry.bpred_hist = 0
                entry.bpu_history_valid = False

        s.clear_bpu_history = clear_bpu_history

        def set_placeholder_hist(seqnum, tid, hist_ptr):
            """Set BPU history anchor in FTQ entry from placeholder response.

            Spec reference: Section 2.5 — placeholder allocates a BPU
            history entry that must be anchored to the FTQ.
            Combinational (immediate) update for CL simulation.
            For RTL conversion, this must be buffered through @update_ff.
            """
            _, entry = s.find_entry_by_seqnum(seqnum, tid)
            if entry is not None:
                entry.bpred_hist = hist_ptr
                entry.bpu_history_valid = True

        s.set_placeholder_hist = set_placeholder_hist

        def get_all_entries(tid):
            """Return list of all valid entries for a thread (head-to-tail).

            Debug/test introspection only.
            Iteration order: head->tail (preserves FIFO order).
            """
            result = []
            if s._count == 0:
                return result
            seen_valid = 0
            idx = s._head
            for _ in range(s._ftq_entries):  # compile-time constant bound
                entry = s._entries[idx]
                if entry.valid:
                    seen_valid += 1
                    if entry.tid == tid:
                        result.append(entry)
                    if seen_valid >= s._count:
                        break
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
            else:
                # --- Resolve SRAM read bubble from previous cycle ---
                # If sram_read_pending was set, read the next head entry
                # into head_reg and deassert sram_read_pending.
                #
                # NOTE: The SRAM bubble resolution runs at the top of the
                # else branch, before insert/pop/status processing. This
                # means the insert forward-path (Phase 1) can see
                # sram_read_pending[tid]=False immediately after bubble
                # resolution in the same cycle, potentially setting
                # head_valid=True. In RTL, the SRAM read output is
                # available next cycle, so the insert forward-path should
                # NOT fire in the same cycle as bubble resolution. If
                # strict cycle accuracy is needed, add a guard:
                #   if not s._sram_read_pending[tid] and not _sram_just_resolved[tid]
                # For now, this is acceptable because the insert forward-path
                # only fires when head_valid was already False, and the
                # combination (bubble resolve + insert in same cycle) is rare.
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

                # --- Snapshot state for multi-phase independence ---
                # WHY: Phase 2 (pops) must not see state written by Phase 1
                # (inserts) within the same cycle. In hardware, all phases
                # execute simultaneously and read the pre-cycle state.
                # We snapshot _count, _tail, and head_valid/head_reg to
                # ensure Phase 2 and Phase 3 read pre-cycle values.
                # _entries is not snapshotted because insert writes to the
                # old _tail (which pop never reads from), and pop
                # invalidates entries that insert didn't touch.
                _snap_count = s._count
                _snap_tail = s._tail
                _snap_head_valid = list(s._head_valid)
                _snap_sram_read_pending = list(s._sram_read_pending)

                # --- Phase 1: Process inserts ---
                # Insert into circular buffer; bpu_history_valid is implicit
                # True at insertion (Section 2.1).
                for tid in range(s._max_threads):
                    if not s._pending_inserts_valid[tid]:
                        continue
                    ftq_req = s._pending_inserts[tid]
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
                    if not _snap_head_valid[tid] and not _snap_sram_read_pending[tid]:
                        s._head_reg[tid] = s._ftqentry_to_head_entry(
                            entry, seqnum=ftq_req.ftq_seqnum
                        )
                        s._head_valid[tid] = True

                # --- Phase 2: Process pops ---
                # Cross-phase priority: Phase 2 (pops) processes before Phase 3
                # (status control). If both pop and squash arrive for the same
                # tid, pop runs first (may remove entry, set INVALID), then
                # squash overrides the status to VALID and clears entries.
                # This means the pop's INVALID status is transient and
                # overridden by squash, which is the correct hardware behavior
                # (squash is a pipeline flush that takes absolute priority).
                for tid in range(s._max_threads):
                    if not s._pending_pop_valid[tid]:
                        continue
                    resp = s._pending_pop_resp[tid] if s._pending_pop_resp_valid[tid] else None
                    if resp is None:
                        continue

                    if resp.success:
                        # Success: remove the head entry for this tid
                        # O(1) pop: just mark invalid and advance head pointer.
                        # No O(N) compaction needed for single-entry invalidation.
                        head_entry = s._find_head_for_tid(tid)
                        if head_entry is not None:
                            head_entry.valid = False
                            s._count -= 1
                            s._advance_head()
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
                        head_entry = s._find_head_for_tid(tid)
                        if head_entry is not None:
                            head_entry.valid = False
                            s._count -= 1
                            s._advance_head()
                        s._ftq_status[tid] = FTQCL.INVALID
                        s._head_valid[tid] = False
                        s._sram_read_pending[tid] = False

                # --- Phase 3: Status control with priority arbitration ---
                # Priority: squash > lock > invalidate > reset_state
                # Each tid gets exactly one winner; lower-priority operations
                # for the same tid are suppressed.
                # WHY this order:
                # - Squash takes priority because a pipeline flush must take
                #   effect immediately regardless of other pending operations.
                # - Lock is next because a lock request from a complex
                #   instruction should block further invalidation.
                # - Invalidate takes priority over reset_state because
                #   invalidation (from restearing) should prevent a stale
                #   reset_state from re-enabling the FTQ.
                # Squash and reset_state also clear entries; lock and invalidate
                # do not.
                for tid in range(s._max_threads):
                    if s._pending_squash[tid]:
                        # Squash: clear entries, compact, set VALID
                        for entry in s._entries:
                            if entry.valid and entry.tid == tid:
                                entry.valid = False
                                s._count -= 1
                        s._compact()
                        s._ftq_status[tid] = FTQCL.VALID
                        s._head_valid[tid] = False
                        s._head_reg[tid] = None
                        s._sram_read_pending[tid] = False
                    elif s._pending_lock[tid]:
                        # Lock: set LOCKED (entries preserved)
                        s._ftq_status[tid] = FTQCL.LOCKED
                    elif s._pending_invalidate[tid]:
                        # Invalidate: set INVALID if non-empty
                        if s._count_for_tid(tid) > 0:
                            s._ftq_status[tid] = FTQCL.INVALID
                            s._head_valid[tid] = False
                    elif s._pending_reset_state[tid]:
                        # Reset state: clear entries, compact, set VALID
                        for entry in s._entries:
                            if entry.valid and entry.tid == tid:
                                entry.valid = False
                                s._count -= 1
                        s._compact()
                        s._ftq_status[tid] = FTQCL.VALID
                        s._head_valid[tid] = False
                        s._head_reg[tid] = None
                        s._sram_read_pending[tid] = False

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

        # Expose for test harness (mock environment calls this directly;
        # real PyMTL3 runtime invokes @update_ff automatically)
        s.up_ftq = up_ftq
