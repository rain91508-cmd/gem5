"""FTQCL — Fetch Target Queue (CL level).

Per-thread StorageManager linked-list storage with shared SRAM.
Buffers fetch targets from BAC for the Fetch stage.

Spec reference: FTQ Block Spec Sections 2-3, 9.
Design decisions: Grilling session (see ADR).

State Invariants:
  - _sm manages per-thread linked lists in a shared SRAM
  - _sm.valid[idx] == True  <=>  entry is allocated to some thread
  - _ftq_status[tid] in {INVALID, VALID}
  - _head_valid[tid] == True   <=>  _head_reg[tid] holds valid data
  - _sram_read_pending[tid]    <=>  1-cycle bubble after popHead
  - All state mutations occur only in @update_ff (via pending buffers)

Interface Contract:
  - CalleeIfcCL (read): read_head, is_full, is_ready,
    is_head_ready, size, num_free_entries, is_empty,
    get_oldest_bpu_anchor
  - CalleeIfcCL (write): insert, pop_head, squash, reset_state,
    clear_head_history
"""

from dataclasses import dataclass
import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.ftq_ctrl_ifc import (
    FTQInsertReq,
)
from .interfaces.ftq_fetch_ifc import (
    FtqToFetchReq,
)
from .interfaces.ftq_pop_head_ifc import (
    PopHeadReq,
    PopHeadResp,
)
from .interfaces.ftq_read_head_ifc import (
    FTQHeadEntry,
    ReadHeadReq,
    ReadHeadResp,
)
from .storage_manager_cl import StorageManagerCL
from .params import O3Params as P

# ---------------------------------------------------------------------------
# FTQEntry — internal storage (Section 2.1, Section 9.2)
# ---------------------------------------------------------------------------


@dataclass
class FTQEntry:
    """Single FTQ entry storing fetch target data.

    Bit widths:
      tid:              log2(max_threads) bits
      start_pc:         64 bits
      end_pc:           64 bits
      pred_target:      64 bits
      is_branch:        1 bit
      branch_taken:     1 bit
      bb_idx:           log2(ftq_entries) bits
      bpu_history_valid: 1 bit
      valid:            1 bit
    """
    tid: int = 0
    start_pc: int = 0
    end_pc: int = 0
    pred_target: int = 0
    is_branch: bool = False
    branch_taken: bool = False
    bb_idx: int = 0
    bpu_history_valid: bool = False
    valid: bool = False


# ---------------------------------------------------------------------------
# FTQCL — Fetch Target Queue Component
# ---------------------------------------------------------------------------


class FTQCL(Component):
    """Fetch Target Queue — buffers fetch targets from BAC for the Fetch stage.

    Per-thread StorageManager linked-lists in shared SRAM.
    Per-thread status tracking (VALID, INVALID).

    Spec reference: Sections 2-3, 9.
    """

    # FTQ status enum per thread (Section 5.3)
    # HW encoding: Invalid=0, Valid=1 (1-bit FSM)
    INVALID = 0  # Prevents Fetch consumption; entries not cleared
    VALID = 1  # Normal operation

    def construct(
        s,
        ftq_entries=P.FTQEntries,
        max_threads=P.MaxThreads,
    ):
        # Power-of-2 check: modulo indexing requires power-of-2 for
        # efficient RTL conversion (Section 9.6)
        assert (
            ftq_entries > 0 and (ftq_entries & (ftq_entries - 1)) == 0
        ), f"ftq_entries={ftq_entries} must be power of 2 for modulo indexing"

        s._ftq_entries = ftq_entries
        s._max_threads = max_threads

        # --- StorageManager (Section 9.6) — unified Component ---
        s.sm = StorageManagerCL(
            depth=ftq_entries,
            num_threads=max_threads,
            entry_factory=lambda: FTQEntry(),
            support_squash_at_idx=False,
        )
        # Note: s.sm.data is not available until after elaborate().
        # Tests that need direct entry access should use s.sm.data.

        # --- Per-thread FTQ status ---
        s._ftq_status = [FTQCL.VALID] * max_threads
        # FTQ's own per-thread count (updated immediately by up_ftq_sm,
        # not subject to SM's 1-cycle alloc/commit delay)
        s._ftq_count = [0] * max_threads

        # --- Per-thread registered head buffer (Section 2.3.1) ---
        s._head_reg = [None] * max_threads  # FTQHeadEntry or None
        s._head_valid = [False] * max_threads  # Head valid flag
        s._sram_read_pending = [
            False
        ] * max_threads  # SRAM read bubble after popHead

        # --- Pending state-update signals (processed in @update_ff) ---
        # All state mutations go through these pending variables,
        # then processed in _process_update_ff(). This ensures no state
        # mutation occurs outside @update_ff (CL modeling discipline).
        s._pending_insert = None  # FTQInsertReq or None
        s._pending_pop_tid = None  # int or None: tid of pending pop request
        s._pending_squash = [False] * max_threads
        s._pending_reset_state = [False] * max_threads
        s._pending_clear_head_history = [False] * max_threads  # tid buffer

        # ------------------------------------------------------------------
        # Internal helpers
        # ------------------------------------------------------------------

        def _entry_to_head_entry(entry):
            """Convert an FTQEntry to an FTQHeadEntry for the head register.

            Spec reference: Section 2.1.
            bb_idx is wired to ft_bb_idx (Section 9.2).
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

        # ------------------------------------------------------------------
        # External interfaces (CalleeIfcCL / CallerIfcCL)
        # ------------------------------------------------------------------

        def bac_to_ftq_method(req):
            """Handle BAC insert request — buffers for @update_ff processing."""
            s._pending_insert = req
            return True

        def bac_to_ftq_rdy():
            return not s.sm.is_full()

        s.bac_to_ftq = CalleeIfcCL(
            method=bac_to_ftq_method, rdy=bac_to_ftq_rdy
        )

        # ------------------------------------------------------------------
        # FTQ -> Fetch interface (CallerIfcCL — pushes head to Fetch)
        # ------------------------------------------------------------------

        s.ftq_to_fetch = CallerIfcCL(Type=FtqToFetchReq)

        s._pending_push_to_fetch = [False] * max_threads

        def _push_ftq_to_fetch(tid):
            """Push current head entry to Fetch via ftq_to_fetch CallerIfcCL.

            Must be called from @update_once (not @update_ff) since it
            uses CallerIfcCL, which dispatches to the callee's pending
            buffer. The callee's @update_ff then commits the buffer.
            """
            head_ready = (
                s._ftq_status[tid] != FTQCL.INVALID
                and s._ftq_count[tid] > 0
            )
            req = FtqToFetchReq(
                ftq_head_valid=s._head_valid[tid],
                ftq_head_entry=s._head_reg[tid],
                ftq_head_ready=head_ready,
                ftq_entry_count=s._ftq_count[tid],
                ftq_tid=tid,
            )
            # Only push if ftq_to_fetch CallerIfcCL is wired (standalone
            # tests may not wire it)
            if s.ftq_to_fetch.rdy.method is not None:
                rdy = s.ftq_to_fetch.rdy()
                if rdy:
                    s.ftq_to_fetch(req)

        s._push_ftq_to_fetch = _push_ftq_to_fetch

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
                s._ftq_status[tid] != FTQCL.INVALID and s._ftq_count[tid] > 0
            )
            entry_count = s._ftq_count[tid]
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
            return s._ftq_count[tid] >= s._ftq_entries

        s.is_full = CalleeIfcCL(method=is_full_method)

        def is_ready_method(tid):
            """Check if FTQ is valid/ready (not in Invalid state).

            Spec reference: Section 2.8.
            """
            return s._ftq_status[tid] != FTQCL.INVALID

        s.is_ready = CalleeIfcCL(method=is_ready_method)

        def is_head_ready_method(tid):
            """Check if head entry is ready for consumption.

            Returns True if status != INVALID and there are entries for tid.
            Spec reference: Section 2.8.
            """
            return s._ftq_status[tid] != FTQCL.INVALID and s._ftq_count[tid] > 0

        s.is_head_ready = CalleeIfcCL(method=is_head_ready_method)

        def size_method(tid):
            """Count of entries for tid.

            Spec reference: Section 2.8.
            """
            return s._ftq_count[tid]

        s.size = CalleeIfcCL(method=size_method)

        def num_free_entries_method(tid):
            """Number of free entries for a given thread.

            Per-thread based on _ftq_count[tid].
            Spec reference: Section 2.8.
            """
            return s._ftq_entries - s._ftq_count[tid]

        s.num_free_entries = CalleeIfcCL(method=num_free_entries_method)

        def is_empty_method(tid):
            """Check if FTQ is empty for a given thread.

            Spec reference: Section 2.8.
            """
            return s._ftq_count[tid] == 0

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
            return not s.sm.is_full() and s._pending_insert is None

        s.insert = CalleeIfcCL(method=insert_method, rdy=insert_rdy)

        def pop_head_method(req):
            """Buffer a pop_head request for @update_ff processing.

            Spec reference: Section 2.3.2.
            Returns PopHeadResp indicating success/failure.
            fail_reason is 1-bit: 0=bpu_history_valid (only failure case).
            Uses FTQ's _head_valid/_head_reg instead of SM peek_front/count,
            because SM allocs from up_ftq_sm (@update_once) are committed
            by up_storage_manager (@update_ff) one cycle later. CalleeIfcCL
            methods run before @update blocks, so SM state may be stale.
            """
            tid = req.tid
            s._pending_pop_tid = tid
            # Use FTQ's own head registers (updated immediately by up_ftq_sm)
            if not s._head_valid[tid] or s._head_reg[tid] is None:
                return PopHeadResp(valid=True, success=False, fail_reason=0)
            # Failure Case 1: bpu_history_valid=1 -> set INVALID, entry NOT removed
            # Check _pending_clear_head_history: if clear_head_history was called
            # before pop_head in the same cycle, treat bpu_history_valid as cleared.
            # Scheduling constraint: M(s.clear_head_history) < M(s.pop_head).
            if s._head_reg[tid].bpu_history_valid and not s._pending_clear_head_history[tid]:
                return PopHeadResp(valid=True, success=False, fail_reason=0)
            # Success
            return PopHeadResp(valid=True, success=True, fail_reason=0)

        def pop_head_rdy():
            return s._pending_pop_tid is None

        s.pop_head = CalleeIfcCL(method=pop_head_method, rdy=pop_head_rdy)

        def squash_method(tid):
            """Buffer a squash request for @update_ff processing.

            Spec reference: Section 2.4.
            """
            s._pending_squash[tid] = True

        def squash_rdy():
            return True

        s.squash = CalleeIfcCL(method=squash_method, rdy=squash_rdy)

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
        # CalleeIfcCL interfaces (formerly direct methods)
        # ------------------------------------------------------------------

        def clear_head_history_method(tid):
            """Buffer a clear_head_history request for @update_ff processing.

            Clears bb_idx and bpu_history_valid on the head entry for tid.
            Called by Fetch before popHead() on a correctly-predicted fetch target.
            Spec reference: Section 4.6.
            """
            s._pending_clear_head_history[tid] = True

        def clear_head_history_rdy():
            return True

        s.clear_head_history = CalleeIfcCL(
            method=clear_head_history_method, rdy=clear_head_history_rdy
        )

        def get_oldest_bpu_anchor_method(tid):
            """Return bb_idx of oldest entry with bpu_history_valid=True.

            Uses FTQ's own head register (_head_valid/_head_reg) instead of
            SM's head pointer, because SM state (head, peek_front) is
            committed 1 cycle after @update_once SM operations. The head
            register is updated immediately by up_ftq_sm on insert, so it
            reflects the current state without 1-cycle staleness.

            Non-branch entries inherit the most recent branch entry's bb_idx,
            so head entry's bb_idx is always the oldest anchor.
            Returns INVALID (-1) if no valid head entry.
            Spec reference: Section 2.11 - get_oldest_bpu_anchor.
            """
            if s._head_valid[tid] and s._head_reg[tid] is not None:
                return s._head_reg[tid].ft_bb_idx
            return -1

        s.get_oldest_bpu_anchor = CalleeIfcCL(method=get_oldest_bpu_anchor_method)

        # ------------------------------------------------------------------
        # @update_ff — sequential FTQ state updates
        # ------------------------------------------------------------------
        # CL discipline: @update_ff writes FTQ registers only.
        # SM CalleeIfcCL calls (clear, pop_front, push_back) are done in
        # @update_once below. _process_update_ff() handles all SM reads
        # (peek_front, count, head, is_full) and FTQ register writes,
        # and sets _pending_sm_* flags for SM mutations.

        @update_ff
        def up_ftq():
            if s.reset:
                # Reset FTQ state — SM handles its own reset.
                for tid in range(s._max_threads):
                    s._ftq_status[tid] = FTQCL.VALID
                    s._ftq_count[tid] = 0
                    s._head_reg[tid] = None
                    s._head_valid[tid] = False
                    s._sram_read_pending[tid] = False
                    s._pending_squash[tid] = False
                    s._pending_reset_state[tid] = False
                    s._pending_clear_head_history[tid] = False
                    s._pending_push_to_fetch[tid] = False
                s._pending_insert = None
                s._pending_pop_tid = None
            else:
                s._process_update_ff()

        # ------------------------------------------------------------------
        # @update_once — SM operations + dispatch to Fetch
        # ------------------------------------------------------------------

        @update_once
        def up_ftq_sm():
            """Execute SM operations based on pending flags.

            Reads _pending_reset_state, _pending_squash, _pending_pop_tid,
            and _pending_insert directly (set by CalleeIfcCL methods).
            Clears flags after consuming them. up_ftq (@update_ff) runs
            before this block and reads the same flags without clearing them.

            Phase order:
              1. Resolve SRAM read bubble (after SM @update_ff has committed
                 pop_front from the previous cycle, guaranteeing committed
                 SM state for peek_front)
              2. Apply control signals (squash, reset_state)
              3. Process clear_head_history
              4. Process pop_head
              5. Process insert
            """
            # --- Phase 1: Resolve SRAM read bubble ---
            # SM's @update_ff (up_storage_manager) has already run this
            # cycle, so pending pop_front/clear from the previous cycle
            # are committed.  peek_front() thus sees the correct head.
            for tid in range(s._max_threads):
                if s._sram_read_pending[tid]:
                    s._sram_read_pending[tid] = False
                    head_entry = s.sm.peek_front(tid)
                    if head_entry is not None:
                        s._head_reg[tid] = _entry_to_head_entry(head_entry)
                        s._head_valid[tid] = True
                    else:
                        s._head_reg[tid] = None
                        s._head_valid[tid] = False
                    s._pending_push_to_fetch[tid] = True

            # --- Phase 2: Control signals (squash, reset_state) ---
            _squash_or_reset_tids = set()
            for tid in range(s._max_threads):
                if s._pending_reset_state[tid] or s._pending_squash[tid]:
                    _squash_or_reset_tids.add(tid)
                    s.sm.clear(tid)
                    s._ftq_count[tid] = 0
                    # Clear head register: _process_update_ff (@update_ff)
                    # also handles this but cannot see the pending flags
                    # because we clear them below before @update_ff runs.
                    s._head_valid[tid] = False
                    s._sram_read_pending[tid] = False
                    s._head_reg[tid] = None
                    s._pending_push_to_fetch[tid] = True
                    if s._pending_reset_state[tid]:
                        s._pending_reset_state[tid] = False
                    if s._pending_squash[tid]:
                        s._pending_squash[tid] = False
            # Process clear_head_history before pop_head
            # Save which tids had clear_head_history for pop_head check
            _cleared_tids = set()
            for tid in range(s._max_threads):
                if s._pending_clear_head_history[tid]:
                    _cleared_tids.add(tid)
                    if s.sm.count(tid) > 0:
                        idx = s.sm.head(tid)
                        # Read current entry, modify fields, write back via CalleeIfcCL
                        entry = s.sm.peek_front(tid)
                        if entry is not None:
                            entry.bpu_history_valid = False
                            entry.bb_idx = 0
                            s.sm.write_entry(idx, entry)
                        if s._head_valid[tid] and s._head_reg[tid] is not None:
                            s._head_reg[tid].bpu_history_valid = False
                            s._head_reg[tid].ft_bb_idx = 0
                    s._pending_clear_head_history[tid] = False
            # Process pop_head: pop_front(tid) on success path
            if s._pending_pop_tid is not None:
                tid = s._pending_pop_tid
                s._pending_pop_tid = None
                head_entry = s.sm.peek_front(tid)
                bpu_valid = head_entry.bpu_history_valid if head_entry is not None else False
                if bpu_valid and tid in _cleared_tids:
                    bpu_valid = False
                if head_entry is not None and not bpu_valid:
                    s.sm.pop_front(tid)
                    s._ftq_count[tid] -= 1
                    s._head_valid[tid] = False
                    s._sram_read_pending[tid] = True
                    s._pending_push_to_fetch[tid] = True
                elif head_entry is not None and bpu_valid:
                    s._ftq_status[tid] = FTQCL.INVALID
                    s._head_valid[tid] = False
                    s._sram_read_pending[tid] = False
                    s._pending_push_to_fetch[tid] = True
            # Process insert: push_back(tid, req) — SM operation + data write.
            # Only insert if FTQ is VALID for this tid (not INVALID).
            # SM's push_back uses _pa_data[slot]=None, so _process_pending()
            # does NOT overwrite s.sm.data[idx]. Writing here is safe.
            if s._pending_insert is not None:
                req = s._pending_insert
                s._pending_insert = None  # Consumed by up_ftq_sm
                tid = req.ftq_tid
                if (
                    s._ftq_status[tid] != FTQCL.INVALID
                    and tid not in _squash_or_reset_tids
                ):
                    head_was_empty = not s._head_valid[tid]
                    idx = s.sm.push_back(tid)
                    if idx != StorageManagerCL.INVALID:
                        s._ftq_count[tid] += 1
                        # Use write_entry CalleeIfcCL instead of direct s.sm.data[idx]
                        entry = s.sm.data[idx].__class__(
                            tid=req.ftq_tid,
                            start_pc=req.ftq_start_pc,
                            end_pc=req.ftq_end_pc,
                            pred_target=req.ftq_pred_target,
                            is_branch=req.ftq_is_branch,
                            branch_taken=req.ftq_branch_taken,
                            bb_idx=req.ftq_bb_idx,
                            bpu_history_valid=True,
                            valid=True,
                        )
                        s.sm.write_entry(idx, entry)
                        if head_was_empty:
                            s._head_reg[tid] = _entry_to_head_entry(entry)
                            s._head_valid[tid] = True
                            s._pending_push_to_fetch[tid] = True
            # Dispatch pending head pushes to Fetch
            for tid in range(s._max_threads):
                if s._pending_push_to_fetch[tid]:
                    s._pending_push_to_fetch[tid] = False
                    _push_ftq_to_fetch(tid)

        # ------------------------------------------------------------------
        # _process_update_ff — resolve pending state updates
        # ------------------------------------------------------------------

        def _process_update_ff():
            """Process pending state updates with arbitration priority.

            Phase order: SRAM bubble → control signals → pop → insert.
            Control signal arbitration: reset_state > squash.
            When squash is pending for a tid, insert is skipped
            for that tid (priority: squash > popHead > insert).

            Spec reference: Section 2.10 - control signal arbitration priority.

            NOTE: Phase 1 (SRAM read bubble resolution) has been moved to
            up_ftq_sm (@update_once) because it reads SM state via
            peek_front(), which requires committed SM state.  @update_once
            runs after all @update_ff units (including SM's
            up_storage_manager), guaranteeing that pending SM operations
            (pop_front, clear) are committed before the bubble reads the
            new head entry from SRAM.
            """

            # --- Phase 2: Apply pending control signals ---
            # Arbitration priority: reset_state > squash
            # Track which tids had control signals so insert can be skipped
            # NOTE: flags are NOT cleared here — up_ftq_sm (@update_once)
            # clears them after consuming.
            _control_signal_tids = set()
            # Bounded by max_threads (small constant, power of 2)
            for tid in range(s._max_threads):
                if s._pending_reset_state[tid]:
                    _control_signal_tids.add(tid)
                    s._ftq_status[tid] = FTQCL.VALID
                    s._head_valid[tid] = False
                    s._sram_read_pending[tid] = False
                    s._head_reg[tid] = None
                    # No re-read head — queue is empty after reset
                    s._pending_push_to_fetch[tid] = True
                elif s._pending_squash[tid]:
                    _control_signal_tids.add(tid)
                    s._ftq_status[tid] = FTQCL.VALID
                    s._head_valid[tid] = False
                    s._sram_read_pending[tid] = False
                    s._head_reg[tid] = None
                    s._pending_push_to_fetch[tid] = True

            # --- Phase 3: Process pending pop_head (FTQ register updates) ---
            # pop_head SM operations (pop_front, FTQ status updates) are done
            # in up_ftq_sm (@update_once). _process_update_ff only reads
            # the pending flag without clearing it.
            if s._pending_pop_tid is not None:
                pass  # consumed by up_ftq_sm

            # --- Phase 4: Process pending insert (FTQ register updates) ---
            # Entry data is written in up_ftq_sm. Nothing to do here.
            pass

        s._process_update_ff = _process_update_ff

        # ------------------------------------------------------------------
        # Scheduling constraints
        # ------------------------------------------------------------------
        # CalleeIfcCL methods set _pending_* flags. up_ftq_sm reads them
        # and calls SM operations. up_ftq clears flags and writes FTQ regs.
        # @update_once (up_ftq_sm) naturally runs before @update_ff (up_ftq)
        # in PyMTL3's scheduler. Constraints ensure CalleeIfcCL methods run
        # before up_ftq_sm in the same cycle.
        s.add_constraints(
            M(s.insert) < U(up_ftq_sm),
            M(s.pop_head) < U(up_ftq_sm),
            M(s.squash) < U(up_ftq_sm),
            M(s.reset_state) < U(up_ftq_sm),
        )
