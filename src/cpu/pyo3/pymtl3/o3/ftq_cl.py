"""FTQCL — Fetch Target Queue (CL level).

Per-thread StorageManager linked-list storage with shared SRAM.
Buffers fetch targets from BAC for the Fetch stage.

Spec reference: FTQ Block Spec Sections 2-3, 9.
v2 delta: docs/block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md §1 — the FTQ
is edited in place (not rebuilt), so the v1 spec above remains authoritative for
everything the delta does not list.  The delta changes:
  §1.1 three new entry fields (`window_base`, `slots_valid`, `slot_size`) and
       `is_branch` redefined as "this FT ENDS THE BB";
  §1.2 the bb_idx inheritance machinery and both propagation branches DELETED
       (every FT carries the index the BPU returned for it), so `bb_idx` is
       shared across a BB's FTs and is NOT a unique-row anchor;
  §1.3 `clear_head_history` clears ONLY `bpu_history_valid` — never `bb_idx`;
  §1.4 both insert paths copy the three fields verbatim.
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
    get_oldest_bpu_anchor (mechanism kept, squash-anchor role retired — §1.2),
    get_by_bb_idx_ifc (v1-dead; raises — §1.2)
  - CalleeIfcCL (write): insert, pop_head, squash, reset_state,
    clear_head_history (must be paired with a same-cycle pop_head — §5.3),
    invalidate_ifc
"""

import os
import sys
from dataclasses import dataclass
from typing import Optional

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
from .params import O3Params as P
from .storage_manager_cl import StorageManagerCL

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
      window_base:      AddrWidth
      slots_valid:      16 bits (2B slot granularity, absolutely indexed)
      slot_size:        32 bits (2 bits x 16 slots)
    """

    tid: int = 0
    start_pc: int = 0
    end_pc: int = 0
    pred_target: int = 0
    is_branch: bool = False
    branch_taken: bool = False
    # I6 (plan-set 2026-09-22, Fix 3): `None` = no known BB row.  The FTQ's
    # own `-1` sentinel collides with a legal index once masked
    # (`_u8(-1) & 0xFF == 255`), so validity rides out of band.
    bb_idx: Optional[int] = None
    bpu_history_valid: bool = False
    valid: bool = False
    # --- v2 delta (FTQ_Fetch_Decode_CL_v2_Delta_Spec.md §1.1) ---
    # `slots[]` is immutable after insert (§1.4): no field of the entry is
    # mutated post-insert except the `clear_head_history` targets.
    window_base: int = 0  # align_down(start_pc, FT_SIZE)
    slots_valid: int = 0  # 16-bit ABSOLUTE member bitmap (== BPU ft_bitmap)
    slot_size: int = 0  # 2 bits x 16 slot instruction sizes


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
    # HW encoding: Invalid=0, Valid=1, Locked=2
    INVALID = 0  # Prevents Fetch consumption; entries not cleared
    VALID = 1  # Normal operation

    def construct(
        s,
        cfg_ftq_entries=P.FTQEntries,
        cfg_max_threads=P.MaxThreads,
    ):
        # Power-of-2 check: modulo indexing requires power-of-2 for
        # efficient RTL conversion (Section 9.6)
        assert (
            cfg_ftq_entries > 0
            and (cfg_ftq_entries & (cfg_ftq_entries - 1)) == 0
        ), f"cfg_ftq_entries={cfg_ftq_entries} must be power of 2 for modulo indexing"

        s._cfg_ftq_entries = cfg_ftq_entries
        s._cfg_max_threads = cfg_max_threads

        # --- StorageManager (Section 9.6) — unified Component ---
        # Plan-set 2026-08-28 round 4: enable the optional 2nd (peek) read
        # port so the FTQ can expose the next-FT line to the fetch engine's
        # I-cache prefetch (FTQ-peek-driven I-cache request).  The peek port
        # is a second read of the head entry that advances at its own pace.
        s.sm = StorageManagerCL(  # cl_check: allow=R30
            cfg_depth=cfg_ftq_entries,
            cfg_num_threads=cfg_max_threads,
            cfg_entry_factory=lambda: FTQEntry(),
            cfg_max_write_entries_per_cycle=2,
            cfg_support_squash_at_idx=False,
            cfg_enable_peek_port=True,
            cfg_max_peek_advances=1,
        )
        # Note: s.sm.data is not available until after elaborate().
        # Tests that need direct entry access should use s.sm.data.

        # --- SM interface connections (CallerIfcCL for proper CL discipline) ---
        # Declare CallerIfcCL ports for SM operations used in up_ftq_sm
        s.sm_peek_front = CallerIfcCL()
        s.sm_clear = CallerIfcCL()
        s.sm_count = CallerIfcCL()
        s.sm_head = CallerIfcCL()
        s.sm_write_entry = CallerIfcCL()
        s.sm_pop_front = CallerIfcCL()
        s.sm_push_back = CallerIfcCL()
        s.sm_is_full = CallerIfcCL()
        s.sm_peek_peek = CallerIfcCL()
        s.sm_peek_advance = CallerIfcCL()
        s.sm_get_read_stall = CallerIfcCL()
        s.sm_peek_reset = CallerIfcCL()
        # Walk accessors for the squash-flush record (Phase 2 below):
        # distinct bb_idx of the entries this flush discards.
        s.sm_get_by_index = CallerIfcCL()
        s.sm_next_ptr = CallerIfcCL()
        # Connect to SM's CalleeIfcCL interfaces
        s.sm_peek_front //= s.sm.peek_front
        s.sm_clear //= s.sm.clear
        s.sm_count //= s.sm.count
        s.sm_head //= s.sm.head
        s.sm_write_entry //= s.sm.write_entry
        s.sm_pop_front //= s.sm.pop_front
        s.sm_push_back //= s.sm.push_back
        s.sm_is_full //= s.sm.is_full
        s.sm_peek_peek //= s.sm.peek_peek
        s.sm_peek_advance //= s.sm.peek_advance
        s.sm_get_read_stall //= s.sm.get_read_stall
        s.sm_peek_reset //= s.sm.peek_reset
        s.sm_get_by_index //= s.sm.get_by_index
        s.sm_next_ptr //= s.sm.next_ptr

        # --- Per-thread FTQ status ---
        s._state_ftq_status = [1] * cfg_max_threads
        # FTQ's own per-thread count (updated immediately by up_ftq_sm,
        # not subject to SM's 1-cycle alloc/commit delay)
        s._state_ftq_count = [0] * cfg_max_threads

        # --- Per-thread registered head buffer (Section 2.3.1) ---
        s._state_head_reg = [None] * cfg_max_threads  # FTQHeadEntry or None
        s._state_head_valid = [False] * cfg_max_threads  # Head valid flag
        s._state_sram_read_pending = [
            False
        ] * cfg_max_threads  # SRAM read bubble after popHead

        # --- Squash-flush record (F-72.1 detector, half 1) -----------------
        # At the site that actually DISCARDS entries for a flush (Phase 2 of
        # up_ftq_sm consumes `_pending_squash[tid]`; `squash_method` only
        # records the flag), record the DISTINCT `entry.bb_idx` of every
        # entry discarded — a bitmask (Python int, unbounded) plus a
        # per-tid event sequence so the BPU can pair this flush with the
        # hist truncation of the SAME squash (BAC's `_squash` issues both
        # together).  Committed by up_ftq (@update_ff) only.
        s._state_sq_flush_bits = [0] * cfg_max_threads
        s._state_sq_flush_seq = [0] * cfg_max_threads
        s._next_sq_flush_bits = [0] * cfg_max_threads
        s._next_sq_flush_seq = [0] * cfg_max_threads

        # --- bb_idx (v2 delta §1.2) ---
        # The v1 inheritance machinery (`_state_last_anchor_bb_idx` /
        # `_next_last_anchor_bb_idx`) is DELETED: every FT carries the index
        # the BPU returned for it, so a branch-less FT's `bb_idx` is the open
        # BB's row and needs no propagation.  Consequence: a BB's FTs share
        # one `bb_idx`, so it is NOT a unique-row anchor (BAC v2 §1.3).

        # --- Next-cycle shadow registers (CL discipline) ---
        # @update_once writes _next_*; @update_ff commits to _state_*
        # This ensures state updates follow proper CL modeling rules (R15)
        s._next_ftq_status = [1] * cfg_max_threads
        s._next_ftq_count = [0] * cfg_max_threads
        s._next_head_reg = [None] * cfg_max_threads
        s._next_head_valid = [False] * cfg_max_threads
        s._next_sram_read_pending = [False] * cfg_max_threads

        # --- Pending state-update signals (processed in @update_ff) ---
        # All state mutations go through these pending variables,
        # then processed in _process_update_ff(). This ensures no state
        # mutation occurs outside @update_ff (CL modeling discipline).
        s._pending_bac_insert = None  # FTQInsertReq or None (from BAC)
        s._pending_insert = None  # FTQInsertReq or None
        s._pending_pop_tid = None  # int or None: tid of pending pop request
        s._pending_squash = [False] * cfg_max_threads
        s._pending_reset_state = [False] * cfg_max_threads
        s._pending_clear_head_history = [False] * cfg_max_threads  # tid buffer
        s._pending_invalidate = [False] * cfg_max_threads

        # --- bb_idx-keyed entry lookup: DELETED (v2 delta §1.2) ---
        # `_state_entries_by_bb_idx` / `_next_entries_by_bb_idx` are gone.  In
        # v2 a BB's FTs share one `bb_idx`, so such a dict collides across
        # them (last insert wins) and nothing in v2 may key an FTQ lookup on
        # `bb_idx`.  The head read is served by the head register.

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
                # v2 delta §1.1: carried to Fetch for slot computation.
                window_base=entry.window_base,
                slots_valid=entry.slots_valid,
                slot_size=entry.slot_size,
            )

        s._entry_to_head_entry = _entry_to_head_entry

        def _make_ftq_entry(req, bpu_history_valid=True, valid=True):
            """Create an FTQEntry from an FTQInsertReq request."""
            return FTQEntry(
                tid=req.ftq_tid,
                start_pc=req.ftq_start_pc,
                end_pc=req.ftq_end_pc,
                pred_target=req.ftq_pred_target,
                is_branch=req.ftq_is_branch,
                branch_taken=req.ftq_branch_taken,
                bb_idx=req.ftq_bb_idx,
                bpu_history_valid=bpu_history_valid,
                valid=valid,
                # v2 delta §1.4: copied VERBATIM from the request — no
                # derivation, no filtering (BAC pre-filters sub-`start_pc`
                # slots, BAC A-1).
                window_base=req.ftq_window_base,
                slots_valid=req.ftq_slots_valid,
                slot_size=req.ftq_slot_size,
            )

        s._make_ftq_entry = _make_ftq_entry

        # ------------------------------------------------------------------
        # External interfaces (CalleeIfcCL / CallerIfcCL)
        # ------------------------------------------------------------------

        def bac_to_ftq_method(req):
            """Handle BAC insert request — buffers for @update_once processing."""
            s._pending_bac_insert = req
            return True

        def bac_to_ftq_rdy():
            return (
                not s.sm_is_full()
                and s._pending_bac_insert is None
                and s._pending_insert is None
            )

        s.bac_to_ftq = CalleeIfcCL(
            method=bac_to_ftq_method, rdy=bac_to_ftq_rdy
        )

        # ------------------------------------------------------------------
        # FTQ -> Fetch interface (CallerIfcCL — pushes head to Fetch)
        # ------------------------------------------------------------------

        s.ftq_to_fetch = CallerIfcCL(Type=FtqToFetchReq)

        s._pending_push_to_fetch = [False] * cfg_max_threads

        def _push_ftq_to_fetch(tid):
            """Push current head entry to Fetch via ftq_to_fetch CallerIfcCL.

            Must be called from @update_once (not @update_ff) since it
            uses CallerIfcCL, which dispatches to the callee's pending
            buffer. The callee's @update_ff then commits the buffer.

            Uses _next_* shadow registers because this push is triggered
            by head changes made in the same up_ftq_sm cycle; _state_*
            would still hold the stale head from the previous cycle.
            """
            head_ready = (
                s._next_ftq_status[tid] != FTQCL.INVALID
                and s._next_ftq_count[tid] > 0
            )
            req = FtqToFetchReq(
                ftq_head_valid=s._next_head_valid[tid],
                ftq_head_entry=s._next_head_reg[tid],
                ftq_head_ready=head_ready,
                ftq_entry_count=s._next_ftq_count[tid],
                ftq_tid=tid,
            )
            # Only push if ftq_to_fetch CallerIfcCL is wired (standalone
            # tests may not wire it).  Check the resolved method net via
            # the CallerPort's method reference rather than .rdy.method.
            if s.ftq_to_fetch.method.method is not None:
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
                s._state_head_valid[tid]
                and s._state_ftq_status[tid] != FTQCL.INVALID
            )
            head_ready = (
                s._state_ftq_status[tid] != FTQCL.INVALID
                and s._state_ftq_count[tid] > 0
            )
            entry_count = s._state_ftq_count[tid]
            return ReadHeadResp(  # cl_check: allow=R32
                head_valid=head_valid,
                head_entry=s._state_head_reg[tid],
                head_ready=head_ready,
                entry_count=entry_count,
            )

        s.read_head = CalleeIfcCL(method=read_head_method, rdy=lambda: True)

        def is_full_method(tid):
            """Check if FTQ is full for a given thread (back-pressure).

            Per-thread fullness based on _sm.count[tid].
            Spec reference: Section 2.8, Section 3.6.
            """
            return s._state_ftq_count[tid] >= s._cfg_ftq_entries

        s.is_full = CalleeIfcCL(method=is_full_method, rdy=lambda: True)

        def is_ready_method(tid):
            """Check if FTQ is valid/ready (not in Invalid state).

            Spec reference: Section 2.8.
            """
            return s._state_ftq_status[tid] != FTQCL.INVALID

        s.is_ready = CalleeIfcCL(method=is_ready_method, rdy=lambda: True)

        def is_head_ready_method(tid):
            """Check if head entry is ready for consumption.

            Returns True if status != INVALID and there are entries for tid.
            Spec reference: Section 2.8.
            """
            return (
                s._state_ftq_status[tid] != FTQCL.INVALID
                and s._state_ftq_count[tid] > 0
            )

        s.is_head_ready = CalleeIfcCL(
            method=is_head_ready_method, rdy=lambda: True
        )

        def size_method(tid):
            """Count of entries for tid.

            Spec reference: Section 2.8.
            """
            return s._state_ftq_count[tid]

        s.size = CalleeIfcCL(method=size_method, rdy=lambda: True)

        def num_free_entries_method(tid):
            """Number of free entries for a given thread.

            Per-thread based on _ftq_count[tid].
            Spec reference: Section 2.8.
            """
            return s._cfg_ftq_entries - s._state_ftq_count[tid]

        s.num_free_entries = CalleeIfcCL(
            method=num_free_entries_method, rdy=lambda: True
        )

        def is_empty_method(tid):
            """Check if FTQ is empty for a given thread.

            Spec reference: Section 2.8.
            """
            return s._state_ftq_count[tid] == 0

        s.is_empty = CalleeIfcCL(method=is_empty_method, rdy=lambda: True)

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
            return (
                not s.sm_is_full()
                and s._pending_insert is None
                and s._pending_bac_insert is None
            )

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
            if not s._state_head_valid[tid] or s._state_head_reg[tid] is None:
                # cl_check: allow=R32 -- message-dataclass constructor
                return PopHeadResp(valid=True, success=False, fail_reason=0)
            # Failure Case 1: bpu_history_valid=1 -> set INVALID, entry NOT removed
            # Check _pending_clear_head_history: if clear_head_history was called
            # before pop_head in the same cycle, treat bpu_history_valid as cleared.
            # Scheduling constraint: M(s.clear_head_history) < M(s.pop_head).
            hv = s._state_head_reg[tid].bpu_history_valid
            ch = s._pending_clear_head_history[tid]
            if hv and not ch:
                # cl_check: allow=R32 -- message-dataclass constructor
                return PopHeadResp(valid=True, success=False, fail_reason=0)
            # Success
            # cl_check: allow=R32 -- message-dataclass constructor
            return PopHeadResp(valid=True, success=True, fail_reason=0)

        def pop_head_rdy():
            return s._pending_pop_tid is None

        s.pop_head = CalleeIfcCL(method=pop_head_method, rdy=pop_head_rdy)

        def squash_method(tid):
            """Buffer a squash request for @update_ff processing.

            Spec reference: Section 2.4.
            """
            s._pending_squash[tid] = True

        def squash_rdy(tid):
            return not s._pending_squash[tid]

        s.squash = CalleeIfcCL(method=squash_method, rdy=squash_rdy)

        def reset_state_method(tid):
            """Buffer a reset_state request for @update_ff processing.

            Clears entries for tid, sets VALID.
            Spec reference: Section 2.9.
            """
            s._pending_reset_state[tid] = True

        def reset_state_rdy(tid):
            return not s._pending_reset_state[tid]

        s.reset_state = CalleeIfcCL(
            method=reset_state_method, rdy=reset_state_rdy
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL interfaces (formerly direct methods)
        # ------------------------------------------------------------------

        def clear_head_history_method(tid):
            """Buffer a clear_head_history request for @update_ff processing.

            Clears ONLY bpu_history_valid on the head entry for tid.

            v2 delta §1.3 (behaviour change, load-bearing): `bb_idx` is NOT
            cleared.  v1 cleared both; in v1 that was benign because a
            non-branch FT re-derived its index by inheritance and nothing
            downstream re-read the head's field.  In v2 Fetch reads
            `head.ft_bb_idx` on EVERY FT to stamp every instruction (§2.1), so
            clearing it would stamp `bb_idx = 0` and make commit-walk training
            target row 0 -- a silent, systemic wrong-row train.

            The caller MUST also issue `pop_head` for the same tid in the same
            cycle (delta §5.3 / F-30); the FTQ asserts this rather than
            silently leaving a readable entry behind.  Called by Fetch before
            popHead() on a correctly-predicted fetch target.
            Spec reference: Section 4.6 + delta §1.3/§5.3.
            """
            s._pending_clear_head_history[tid] = True

        def clear_head_history_rdy(tid):
            return not s._pending_clear_head_history[tid]

        s.clear_head_history = CalleeIfcCL(
            method=clear_head_history_method, rdy=clear_head_history_rdy
        )

        def get_oldest_bpu_anchor_method(tid):
            """Return the OLDEST queued entry's `bb_idx` (oldest BB row).

            **v2 delta §1.2 (role note, kept):** every FT carries the index
            the BPU returned for it, so a BB's branch-less FTs and its ending
            FT all share one `bb_idx` — the returned index identifies a *BB*,
            not a unique FTQ row.

            **2026-09-23 (user ruling / F-73): this IS the type-0 resteer's
            squash anchor.**  `hist_squash_to` frees rows STRICTLY YOUNGER than
            its anchor while `ftq_squash` discards EVERY FT of the thread, so
            the anchor must be the oldest row that flush discards — exactly
            what this getter returns — or every flushed row is stranded (the
            `rv64ui-p-sw` `hist_full` deadlock; F-73's orphans counter).
            BAC §1.4 / BPU §1.4 R14's "anchor = BPU.cur_bb_idx" (the list
            TAIL — frees nothing) is FLAGGED DEFECTIVE; the spec edit is a
            separate step (dispatch report).

            Implementation (CHANGED 2026-09-23): reads the SM's committed
            head — the SAME source Phase 2's F-72.1 flush recorder walks
            (`sm_head` + entry `bb_idx`), so the anchor and the flush set
            cannot disagree.  The former `_state_head_reg` read is wrong for
            this caller: after a `pop_head` the head register is invalid for
            the whole SRAM-read-bubble cycle (F-40) while the SM still holds
            entries, and a -1 read there would strand the flush.  Walks at
            most `sm_count` entries, skipping `bb_idx is None` (I6 absent),
            mirroring the flush walk bit-for-bit.

            Returns INVALID (-1) if the queue holds no row.

            I6 note (plan-set 2026-09-22, Fix 3): this `-1` is the only
            correct sentinel in the frontend, but it is NOT expressible on
            the wire — `_u8(-1) & 0xFF == 255` is also a legal allocated
            index.  Consumers that need "absent" across an interface must
            use the `None` guard, not this value.
            Spec reference: FTQ §2.11 (mechanism) + delta §1.2 (BB, not FT,
            identity) + the 2026-09-23 user ruling (resteer anchor).
            """
            _n = s.sm_count(tid)
            if _n <= 0:
                return -1
            _idx = s.sm_head(tid)
            # Same walk shape as Phase 2's flush recorder (cfg_ bound for
            # cl_checker --fv-strict R_FV02; per-entry countdown via _n).
            for _fi in range(cfg_ftq_entries):
                if _idx == StorageManagerCL.INVALID or _n <= 0:
                    break
                _e = s.sm_get_by_index(_idx)
                if _e is not None and _e.bb_idx is not None:
                    return int(_e.bb_idx)
                _idx = s.sm_next_ptr(_idx)
                _n = _n - 1
            return -1

        s.get_oldest_bpu_anchor = CalleeIfcCL(
            method=get_oldest_bpu_anchor_method, rdy=lambda: True
        )

        def bb_idx_covering_pc_method(tid, pc):
            """Return the `bb_idx` of the QUEUED entry covering `pc`.

            User ruling 2026-09-23 (PART 2, ruling 3): rung 2 of the type-0
            DECODE squash anchor — "the `bb_idx` of the FT that contains the
            resteer branch" when the decode bundle's stamped row is absent or
            stale (BPU v2 §1.4 flush-point rule).  BAC calls this with the
            resteer branch's PC (`dec_bpu_pc`) and falls back to
            `get_oldest_bpu_anchor` when no queued entry covers it.

            `end_pc` is EXCLUSIVE (`start_pc <= pc < end_pc` — the FT spans
            `[start, end)`, `end = start + FT_SIZE` at BAC §3.3).

            Absence convention (Fix 3 / I6): returns `None` when no entry
            covers the pc, when the queue is empty, or when the covering
            entry's own `bb_idx` is `None` (I6 absent).  NEVER a coerced
            `-1`/`0`: `-1` is not expressible across an interface
            (`_u8(-1) == 255` is also a legal row) and `0` is a legal row.

            Walks at most `cfg_ftq_entries` entries from the SM's committed
            head (same source as `get_oldest_bpu_anchor`, so the covering
            row and the flush set cannot disagree).
            """
            _n = s.sm_count(tid)
            if _n <= 0:
                return None
            _idx = s.sm_head(tid)
            _pc = int(pc)
            for _fi in range(cfg_ftq_entries):
                if _idx == StorageManagerCL.INVALID or _n <= 0:
                    break
                _e = s.sm_get_by_index(_idx)
                if _e is not None and _e.start_pc <= _pc < _e.end_pc:
                    if _e.bb_idx is None:
                        return None
                    return int(_e.bb_idx)
                _idx = s.sm_next_ptr(_idx)
                _n = _n - 1
            return None

        s.bb_idx_covering_pc = CalleeIfcCL(
            method=bb_idx_covering_pc_method, rdy=lambda: True
        )

        # ------------------------------------------------------------------
        # FTQ peek read interface (plan-set 2026-08-28 round 4)
        # Routed to the SM's 2nd (peek) read port — 0-cycle from committed
        # SM state, peek on the SM RAW head (NOT the registered _head_reg,
        # which has 1-cycle SRAM bubbles).  The fetch engine uses the peek
        # to issue the I-cache request for the NEXT FT's start_pc line.
        # ------------------------------------------------------------------

        def ftq_peek_peek_method(tid):
            """Return the peek entry as an FTQHeadEntry, or None if empty.

            Reads the SM's peek port (the entry at the peek cursor's
            position).  None when the peek is not positioned (no entries).
            """
            entry = s.sm_peek_peek(tid)
            if entry is None:
                return None
            return _entry_to_head_entry(entry)

        s.ftq_peek_peek = CalleeIfcCL(
            method=ftq_peek_peek_method, rdy=lambda: True
        )

        def ftq_peek_advance_method(tid):
            """Advance the peek cursor one entry forward (routed to SM)."""
            s.sm_peek_advance(tid)

        s.ftq_peek_advance = CalleeIfcCL(
            method=ftq_peek_advance_method, rdy=lambda: True
        )

        def ftq_peek_read_stall_method(tid):
            """Return whether the 1st port is read-stalled for tid (routed)."""
            return s.sm_get_read_stall(tid)

        s.ftq_peek_read_stall = CalleeIfcCL(
            method=ftq_peek_read_stall_method, rdy=lambda: True
        )

        def ftq_peek_valid_method(tid):
            """Return whether the peek port is positioned on an entry."""
            return s.sm_peek_peek(tid) is not None

        s.ftq_peek_valid = CalleeIfcCL(
            method=ftq_peek_valid_method, rdy=lambda: True
        )

        def ftq_peek_reset_method(tid):
            """Reset the peek to the current head + clear read-stall.

            Called by up_ftq_sm on squash/reset so the peek re-tracks the
            new head immediately (0-cycle), independent of the SM's
            clear/reset 1-cycle commit latency.
            """
            s.sm_peek_reset(tid)

        s.ftq_peek_reset = CalleeIfcCL(
            method=ftq_peek_reset_method, rdy=lambda: True
        )

        # ------------------------------------------------------------------
        # Lock/Invalidate interfaces (CalleeIfcCL, buffered for @update_ff)
        # ------------------------------------------------------------------

        def invalidate_method(tid):
            """Buffer an invalidate request for @update_ff processing.

            Sets FTQ status to INVALID for the given tid.
            """
            s._pending_invalidate[tid] = True

        def invalidate_rdy(tid):
            return not s._pending_invalidate[tid]

        s.invalidate_ifc = CalleeIfcCL(
            method=invalidate_method, rdy=invalidate_rdy
        )

        def _bb_idx_lookup_is_v1_dead_do_not_use(bb_idx, tid):
            """REMOVED PATH (v2 delta §1.2).

            `ftq_get_by_bb_idx` is deleted from v2 (BAC v2 §1.2 lists it as
            removed-as-v1-dead; `bac_cl.py` no longer carries a caller).  It
            was keyed on `bb_idx`, which in v2 is **shared by every FT of a
            BB** — a BB's branch-less FTs and its ending FT all carry the same
            index — so the dict collapsed them (last insert wins) and no FTQ
            lookup may be keyed on `bb_idx`.

            Raising here (rather than returning a stale dict entry) makes any
            resurrected caller loud.  The `_entries_by_bb_idx` state and its
            maintenance are deleted with this method.
            """
            assert False, (
                "get_by_bb_idx_ifc is deleted in v2 (delta §1.2): an FTQ "
                "lookup must not be keyed on bb_idx, which a BB's FTs share"
            )

        s.get_by_bb_idx_ifc = CalleeIfcCL(
            method=_bb_idx_lookup_is_v1_dead_do_not_use, rdy=lambda: True
        )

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
                s._state_ftq_status = [1] * cfg_max_threads
                s._state_ftq_count = [0] * cfg_max_threads
                s._state_head_reg = [None] * cfg_max_threads
                s._state_head_valid = [False] * cfg_max_threads
                s._state_sram_read_pending = [False] * cfg_max_threads
                s._state_sq_flush_bits = [0] * cfg_max_threads
                s._state_sq_flush_seq = [0] * cfg_max_threads
                # Reset shadow registers to match
                s._next_ftq_status = [1] * cfg_max_threads
                s._next_ftq_count = [0] * cfg_max_threads
                s._next_head_reg = [None] * cfg_max_threads
                s._next_head_valid = [False] * cfg_max_threads
                s._next_sram_read_pending = [False] * cfg_max_threads
                s._next_sq_flush_bits = [0] * cfg_max_threads
                s._next_sq_flush_seq = [0] * cfg_max_threads
                # Reset pending flags
                s._pending_squash = [False] * cfg_max_threads
                s._pending_reset_state = [False] * cfg_max_threads
                s._pending_clear_head_history = [False] * cfg_max_threads
                s._pending_invalidate = [False] * cfg_max_threads
                s._pending_push_to_fetch = [False] * cfg_max_threads
                # Reset entry lookup dict
                s._pending_insert = None
                s._pending_bac_insert = None
                s._pending_pop_tid = None
            else:
                # Commit shadow registers to state (CL discipline)
                # _next_* was updated by up_ftq_sm (@update_once) in previous cycle
                for tid in range(s._cfg_max_threads):
                    s._state_ftq_status[tid] = s._next_ftq_status[tid]
                    s._state_ftq_count[tid] = s._next_ftq_count[tid]
                    s._state_head_reg[tid] = s._next_head_reg[tid]
                    s._state_head_valid[tid] = s._next_head_valid[tid]
                    s._state_sram_read_pending[tid] = (
                        s._next_sram_read_pending[tid]
                    )
                    s._state_sq_flush_bits[tid] = s._next_sq_flush_bits[tid]
                    s._state_sq_flush_seq[tid] = s._next_sq_flush_seq[tid]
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
            after this block and commits _next_* to _state_*.

            Phase order:
              0. Initialize shadow registers from current state
              1. Resolve SRAM read bubble (after SM @update_ff has committed
                 pop_front from the previous cycle, guaranteeing committed
                 SM state for peek_front)
              2. Apply control signals (squash, reset_state)
              3. Process clear_head_history
              4. Process pop_head
              5. Process insert
            """
            # --- Phase 0: Initialize shadow registers from current state ---
            # This ensures unchanged state variables retain their values.
            # up_ftq (@update_ff) will commit _next_* to _state_* next cycle.
            for tid in range(s._cfg_max_threads):
                s._next_ftq_status[tid] = s._state_ftq_status[tid]
                s._next_ftq_count[tid] = s._state_ftq_count[tid]
                s._next_head_reg[tid] = s._state_head_reg[tid]
                s._next_head_valid[tid] = s._state_head_valid[tid]
                s._next_sram_read_pending[tid] = s._state_sram_read_pending[
                    tid
                ]
                s._next_sq_flush_bits[tid] = s._state_sq_flush_bits[tid]
                s._next_sq_flush_seq[tid] = s._state_sq_flush_seq[tid]

            # --- Phase 1: Resolve SRAM read bubble ---
            # SM's @update_ff (up_storage_manager) has already run this
            # cycle, so pending pop_front/clear from the previous cycle
            # are committed.  peek_front() thus sees the correct head.
            for tid in range(s._cfg_max_threads):
                if s._state_sram_read_pending[tid]:
                    s._next_sram_read_pending[tid] = False
                    head_entry = s.sm_peek_front(tid)
                    if head_entry is not None:
                        s._next_head_reg[tid] = _entry_to_head_entry(
                            head_entry
                        )
                        s._next_head_valid[tid] = True
                    else:
                        s._next_head_reg[tid] = None
                        s._next_head_valid[tid] = False
                    s._pending_push_to_fetch[tid] = True

            # --- Phase 2: Control signals (squash, reset_state) ---
            # HW-friendly membership tracking (CL_MODELING_CHECKLIST R24):
            # integer bitmask (one bit per tid) instead of a Python set.
            # A local int is used because pymtl3's update-block analyzer
            # mis-handles local-list subscript accesses (it treats them
            # as signal deps and mis-schedules this block, breaking the
            # insert→head_valid path). A local int has no such issue and
            # is directly RTL-convertible (a MaxThreads-wide bit vector).
            # MaxThreads ≤ 64 so a Python int bitmask is exact.
            _squash_or_reset_bits = 0
            for tid in range(s._cfg_max_threads):
                if s._pending_reset_state[tid] or s._pending_squash[tid]:
                    _squash_or_reset_bits |= 1 << tid
                    if s._pending_squash[tid]:
                        # --- F-72.1 detector, capture half -----------------
                        # Record the DISTINCT bb_idx of every entry this
                        # flush discards, BEFORE sm_clear.  Walks the
                        # committed queue (at Phase 2 no data op for this
                        # tick has been forwarded to the SM yet: inserts are
                        # gated by the squash bitmask below, pops land in
                        # Phase 4 — so head/next_ptr/count are settled).
                        # `bb_idx is None` (I6 absent) is not a row — skipped.
                        # Local int bitmask only (the update-block analyzer
                        # mishandles local-list subscripting — house rule,
                        # cf. `_squash_or_reset_bits`).
                        _flush_bits = 0
                        _flush_idx = s.sm_head(tid)
                        _flush_n = s.sm_count(tid)
                        for _fi in range(cfg_ftq_entries):
                            if (
                                _flush_idx == StorageManagerCL.INVALID
                                or _flush_n <= 0
                            ):
                                break
                            _fe = s.sm_get_by_index(_flush_idx)
                            if _fe is not None and _fe.bb_idx is not None:
                                _flush_bits |= 1 << int(_fe.bb_idx)
                            _flush_idx = s.sm_next_ptr(_flush_idx)
                            _flush_n -= 1
                        s._next_sq_flush_bits[tid] = _flush_bits
                        s._next_sq_flush_seq[tid] = (
                            s._state_sq_flush_seq[tid] + 1
                        )
                    s.sm_clear(tid)
                    # Plan-set 2026-08-28 round 4: reset the FTQ peek so it
                    # re-tracks the new head (empty) + clears the SM
                    # read-stall immediately (0-cycle), independent of the
                    # SM clear's 1-cycle commit latency.
                    s.sm_peek_reset(tid)
                    s._next_ftq_count[tid] = 0
                    s._next_ftq_status[tid] = (
                        FTQCL.VALID
                    )  # Reset to VALID state
                    # Clear head register
                    s._next_head_valid[tid] = False
                    s._next_sram_read_pending[tid] = False
                    s._next_head_reg[tid] = None
                    s._pending_push_to_fetch[tid] = True
                    if s._pending_reset_state[tid]:
                        s._pending_reset_state[tid] = False
                    if s._pending_squash[tid]:
                        s._pending_squash[tid] = False
            # Process clear_head_history before pop_head
            # Save which tids had clear_head_history (integer bitmask,
            # same HW-friendly pattern as _squash_or_reset_bits).
            _cleared_bits = 0
            for tid in range(s._cfg_max_threads):
                if s._pending_clear_head_history[tid]:
                    # F-30 (delta §5.3): a `clear_head_history` without a
                    # same-cycle `pop_head` leaves the head entry READABLE with
                    # `bb_idx` present, and it would be popped later by a
                    # different cycle.  The pairing is what makes the clear
                    # safe, so an unpaired clear is a PROTOCOL VIOLATION
                    # (R15's assert-no-fallback posture) -- never a silent
                    # no-op.  All six landed Fetch clear sites set
                    # `pt_ftq_pop_req` in the same response
                    # (`per_thread_fetch_cl.py:1141/1162/1356/1406/1430/1464`).
                    assert s._pending_pop_tid == tid, (
                        "clear_head_history without a same-cycle pop_head is a "
                        "protocol violation (delta §5.3 / F-30): the clear is "
                        "only safe because the entry never survives to be read"
                    )
                    _cleared_bits |= 1 << tid
                    if s.sm_count(tid) > 0:
                        idx = s.sm_head(tid)
                        # Read current entry, modify fields, write back via CalleeIfcCL
                        entry = s.sm_peek_front(tid)
                        if entry is not None:
                            # v2 delta §1.3: clear ONLY `bpu_history_valid`.
                            # `bb_idx` MUST NOT be cleared -- Fetch reads
                            # `head.ft_bb_idx` on every FT to stamp every
                            # instruction (delta §2.1), so zeroing it here
                            # would stamp bb_idx=0 and silently train row 0.
                            entry.bpu_history_valid = False
                            s.sm_write_entry(idx, entry)
                        if (
                            s._state_head_valid[tid]
                            and s._state_head_reg[tid] is not None
                        ):
                            s._next_head_reg[tid] = s._state_head_reg[
                                tid
                            ].__class__(**s._state_head_reg[tid].__dict__)
                            s._next_head_reg[tid].bpu_history_valid = False
                    s._pending_clear_head_history[tid] = False
            # Process pop_head: pop_front(tid) on success path
            # Skip pop when squash/reset is pending — the squash already
            # clears the FTQ (count=0), so popping would decrement count
            # to -1.  The stale SM entry from before sm_clear() commits
            # would still be returned by sm_peek_front().
            if s._pending_pop_tid is not None:
                tid = s._pending_pop_tid
                s._pending_pop_tid = None
                if not ((_squash_or_reset_bits >> tid) & 1):
                    head_entry = s.sm_peek_front(tid)
                    bpu_valid = (
                        head_entry.bpu_history_valid
                        if head_entry is not None
                        else False
                    )
                    if bpu_valid and ((_cleared_bits >> tid) & 1):
                        bpu_valid = False
                    if head_entry is not None and not bpu_valid:
                        s.sm_pop_front(tid)
                        # Cumulative count update: use _next (not _state)
                        # so pop+insert in the same cycle are both counted.
                        s._next_ftq_count[tid] = s._next_ftq_count[tid] - 1
                        s._next_head_valid[tid] = False
                        s._next_sram_read_pending[tid] = True
                        s._pending_push_to_fetch[tid] = True
                    elif head_entry is not None and bpu_valid:
                        s._next_ftq_status[tid] = FTQCL.INVALID
                        s._next_head_valid[tid] = False
                        s._next_sram_read_pending[tid] = False
                        s._pending_push_to_fetch[tid] = True
            # Process insert: push_back(tid, req) — SM operation + data write.
            # Only insert if FTQ is VALID for this tid (not INVALID).
            # SM's push_back uses _pa_data[slot]=None, so _process_pending()
            # does NOT overwrite s.sm.data[idx]. Writing here is safe.
            if s._pending_insert is not None:
                req = s._pending_insert
                s._pending_insert = None  # Consumed by up_ftq_sm
                tid = req.ftq_tid
                if s._state_ftq_status[tid] != FTQCL.INVALID and not (
                    (_squash_or_reset_bits >> tid) & 1
                ):
                    # head_was_empty must check _next_ftq_count (not
                    # _next_head_valid or _state_head_valid) because:
                    #   - After a pop in Phase 4, _next_head_valid=False
                    #     but the SM may still have entries.  The insert
                    #     must NOT claim head status in that case; the
                    #     SRAM read bubble (Phase 1, next cycle) will set
                    #     the correct head from sm_peek_front.
                    #   - Only when the SM is truly empty (count==0)
                    #     should the insert set the head.
                    head_was_empty = s._next_ftq_count[tid] == 0
                    idx = s.sm_push_back(tid)
                    if idx != StorageManagerCL.INVALID:
                        # Cumulative count update: use _next (not _state)
                        # so pop+insert in the same cycle are both counted.
                        s._next_ftq_count[tid] = s._next_ftq_count[tid] + 1
                        # Use write_entry CalleeIfcCL instead of direct s.sm.data[idx]
                        entry = _make_ftq_entry(req)
                        # v2 delta §1.2: no inheritance — the entry carries
                        # exactly the bb_idx the BPU returned for this FT.
                        s.sm_write_entry(idx, entry)
                        if head_was_empty:
                            s._next_head_reg[tid] = _entry_to_head_entry(entry)
                            s._next_head_valid[tid] = True
                            s._pending_push_to_fetch[tid] = True
            # Process bac_to_ftq insert (after regular insert)
            # bac_to_ftq inserts are gated by the squash/reset bitmask to prevent
            # stale entries from being re-inserted after a squash.  When a
            # bac_resteer triggers a squash (via _squash → ftq_squash), the
            # squash is pending in the same cycle.  However, due to cross-
            # component M<U timing (up_tick may run before bac_resteer is
            # called), BAC may generate a stale FTQ entry with the old PC
            # before the resteer is processed.  This gate drops that stale
            # entry.  Fresh entries generated in the NEXT cycle (after
            # Squashing → Running) are not affected because _pending_squash
            # was already consumed.
            if s._pending_bac_insert is not None:
                req = s._pending_bac_insert
                s._pending_bac_insert = None  # Consumed by up_ftq_sm
                tid = req.ftq_tid
                if s._state_ftq_status[tid] != FTQCL.INVALID and not (
                    (_squash_or_reset_bits >> tid) & 1
                ):
                    # See regular insert above for rationale on using
                    # _next_ftq_count instead of head_valid.
                    head_was_empty = s._next_ftq_count[tid] == 0
                    idx = s.sm_push_back(tid)
                    if idx != StorageManagerCL.INVALID:
                        s._next_ftq_count[tid] = s._next_ftq_count[tid] + 1
                        entry = _make_ftq_entry(req)
                        # v2 delta §1.2: no propagation (see regular insert).
                        s.sm_write_entry(idx, entry)
                        if head_was_empty:
                            s._next_head_reg[tid] = _entry_to_head_entry(entry)
                            s._next_head_valid[tid] = True
                            s._pending_push_to_fetch[tid] = True
            # Process pending invalidate status changes
            for tid in range(s._cfg_max_threads):
                if s._pending_invalidate[tid] and not (
                    (_squash_or_reset_bits >> tid) & 1
                ):
                    s._pending_invalidate[tid] = False
                    s._next_ftq_status[tid] = FTQCL.INVALID
            for tid in range(s._cfg_max_threads):
                # Idempotent head re-push.  `_pending_push_to_fetch` is armed by
                # the five HEAD-CHANGE events (squash, reset, clear_head_history,
                # pop, insert-into-empty), but a consumer that drops its cached
                # copy AFTER the one push would be left with an empty cache while
                # the FTQ holds a perfectly good head -- and never re-supplied
                # (measured: a decode-squash redirect leaves Fetch parked in
                # `FtqWait` with `_next_head_reg` valid and the count climbing).
                #
                # So ALSO push whenever a valid head is available.  The push is
                # idempotent: Fetch caches the entry, and its `ftq_from_method`
                # already discards the invalid-head pushes (head_valid=False or
                # head_entry=None), so this adds no spurious state change.
                #
                # The `_next_ftq_count > 0` guard keeps the push off a genuinely
                # empty FTQ; `_next_head_valid` keeps it off a cleared cache.
                if s._pending_push_to_fetch[tid] or (
                    s._next_head_valid[tid]
                    and s._next_ftq_count[tid] > 0
                ):
                    s._pending_push_to_fetch[tid] = False
                    _push_ftq_to_fetch(tid)

        # Expose up_ftq_sm so parent components (e.g. BAC) can add
        # cross-component scheduling constraints.
        s.up_ftq_sm = up_ftq_sm
        s.up_ftq = up_ftq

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
            for tid in range(s._cfg_max_threads):
                if s._pending_reset_state[tid]:
                    _control_signal_tids.add(tid)
                    # State updates handled in up_ftq_sm (@update_once)
                elif s._pending_squash[tid]:
                    _control_signal_tids.add(tid)
                    # State updates handled in up_ftq_sm (@update_once)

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
        # and calls SM operations. up_ftq commits _next_* to _state_*.
        # Constraints ensure CalleeIfcCL methods run before up_ftq_sm in
        # the same cycle so pending flags are set before up_ftq_sm consumes
        # them. CL scheduling runs @update_ff (up_ftq) before @update_once
        # (up_ftq_sm), so up_ftq_sm reads the previously committed _state_*
        # and writes _next_* for the next commit.
        s.add_constraints(
            M(s.insert) < U(up_ftq_sm),
            M(s.insert.rdy) < U(up_ftq_sm),
            M(s.pop_head) < U(up_ftq_sm),
            M(s.pop_head.rdy) < U(up_ftq_sm),
            M(s.squash) < U(up_ftq_sm),
            M(s.squash.rdy) < U(up_ftq_sm),
            M(s.reset_state) < U(up_ftq_sm),
            M(s.reset_state.rdy) < U(up_ftq_sm),
            M(s.clear_head_history) < U(up_ftq_sm),
            M(s.clear_head_history.rdy) < U(up_ftq_sm),
            M(s.bac_to_ftq) < U(up_ftq_sm),
            M(s.bac_to_ftq.rdy) < U(up_ftq_sm),
            M(s.invalidate_ifc) < U(up_ftq_sm),
            M(s.invalidate_ifc.rdy) < U(up_ftq_sm),
            # Plan-set 2026-08-28 round 4: the peek-advance (from Fetch's
            # Step-7 dispatch, routed to the SM) must be buffered BEFORE
            # up_ftq_sm consumes the same-cycle pop so the SM can perform
            # the same-cycle 3-action (pop + peek-advance) in _compute_next.
            M(s.ftq_peek_advance) < U(up_ftq_sm),
            M(s.ftq_peek_reset) < U(up_ftq_sm),
            # PendingVarCheckPass: missing constraint
            # M<M: clear_head_history must run before pop_head so the
            # bpu_history_valid flag is observed as cleared by pop_head
            # in the same cycle (see pop_head_method comment line ~443).
            M(s.clear_head_history) < M(s.pop_head),
            M(s.clear_head_history.rdy) < M(s.pop_head),
        )
