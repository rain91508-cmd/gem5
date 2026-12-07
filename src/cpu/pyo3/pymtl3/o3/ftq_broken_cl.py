# =====================================================================
# ftq_broken_cl.py - PLANTED-BUG FIXTURE for the FTQ equivalence
# pair (Part 2). A verbatim copy of o3/ftq_cl.py (FTQCL) with
# ONE bug: the plain-insert apply gate lost its same-cycle
# squash/reset conjunct, so an insert issued in the same cycle
# as a squash is applied instead of dropped (the F-07
# stale-entry contract). The directed sequence squash_races
# and the symbolic checker (insert + squash flag) must both
# SAT on this fixture, and the replay must reproduce the
# mismatch in the simulator. It lives in the o3 package
# because the model's imports are package-relative.
# =====================================================================

"""FTQCL — Fetch Target Queue (CL level).

Per-thread StorageManager linked-list storage with shared SRAM.
Buffers fetch targets from BAC for the Fetch stage.

Spec reference: FTQ Block Spec Sections 2-3, 9.
v2 delta: docs/block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md §1 — the FTQ
is edited in place (not rebuilt), so the v1 spec above remains authoritative for
everything the delta does not list.  The delta changes:
  §1.1 two new entry fields (`window_base`, `slots_valid`; `slot_size` was added
       and then deleted by ADR-0051's OQ-2 ruling — carried by four files, read by none) and
       `is_branch` redefined as "this FT ENDS THE BB";
  §1.2 the bb_idx inheritance machinery and both propagation branches DELETED
       (every FT carries the index the BPU returned for it), so `bb_idx` is
       shared across a BB's FTs and is NOT a unique-row anchor;
  §1.3 DELETED by ADR-0052 D13: `clear_head_history` and `bpu_history_valid`.
      Surviving law: an entry's `bb_idx` is NEVER cleared while it lives -- an
      earlier form of that clear zeroed it and silently trained row 0.
  §1.4 both insert paths copy the three fields verbatim.
Design decisions: Grilling session (see ADR).

State Invariants:
  - _sm manages per-thread linked lists in a shared SRAM
  - _sm.valid[idx] == True  <=>  entry is allocated to some thread
  - _ftq_status[tid] in {INVALID, VALID}
  - the queue's head IS what `sm_peek_front(tid)` returns.  ADR-0052 D13 deleted
    `_head_reg` / `_head_valid` / `_sram_read_pending`: the register existed to
    hide the SM's 1-cycle alloc latency from Fetch's head CACHE, and with no copy
    in Fetch there is nothing left to hide and nothing left to bubble.
  - All state mutations occur only in @update_ff (via pending buffers)

Interface Contract:
  - CalleeIfcCL (read): is_full, is_ready,
    is_head_ready, size, num_free_entries, is_empty,
    get_by_bb_idx_ifc (v1-dead; raises — §1.2)
  - CalleeIfcCL (write): insert, pop_head, squash, reset_state,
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
    TermKind,
)
from .interfaces.ftq_head_entry_ifc import FTQHeadEntry
from .interfaces.ftq_pop_head_ifc import (
    PopHeadReq,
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
      term_kind:        2 bits (TermKind)
      term_slot:        4 bits (absolute window slot of the terminal granule)
      bb_idx:           log2(ftq_entries) bits
      valid:            1 bit
      window_base:      AddrWidth
      slots_valid:      16 bits (2B slot granularity, absolutely indexed)
    """

    tid: int = 0
    start_pc: int = 0
    end_pc: int = 0
    pred_target: int = 0
    is_branch: bool = False
    # ADR-0052 D16: terminal-ness as ONE stated fact from the producer, never a
    # derived one.  `term_slot` is the FT's last granule in absolute window slots
    # (`is_branch` stays a separate fact: a BTB record was hit in this window).
    term_kind: int = 0
    term_slot: int = -1
    # I6 (plan-set 2026-09-22, Fix 3): `None` = no known BB row.  The FTQ's
    # own `-1` sentinel collides with a legal index once masked
    # (`_u8(-1) & 0xFF == 255`), so validity rides out of band.
    bb_idx: Optional[int] = None
    valid: bool = False
    # --- v2 delta (FTQ_Fetch_Decode_CL_v2_Delta_Spec.md §1.1) ---
    # `slots[]` is immutable after insert (§1.4), and after D13 so is every
    # other field: `clear_head_history` was the only post-insert mutation.
    window_base: int = 0  # align_down(start_pc, FT_SIZE)
    slots_valid: int = 0  # 16-bit ABSOLUTE member bitmap (== BPU ft_bitmap)


class FTQCL(Component):
    """Fetch Target Queue — buffers fetch targets from BAC for the Fetch stage.

    Per-thread StorageManager linked-lists in shared SRAM.
    Per-thread status tracking (VALID, INVALID).

    Spec reference: Sections 2-3, 9.
    """

    # FTQ status enum per thread (Section 5.3)
    # HW encoding: Invalid=0, Valid=1 (two states; Locked is deleted)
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
        s.sm_peek_reset //= s.sm.peek_reset
        s.sm_get_by_index //= s.sm.get_by_index
        s.sm_next_ptr //= s.sm.next_ptr

        # --- Per-thread FTQ status ---
        s._state_ftq_status = [1] * cfg_max_threads
        # FTQ's own per-thread count (updated immediately by up_ftq_sm,
        # not subject to SM's 1-cycle alloc/commit delay)
        s._state_ftq_count = [0] * cfg_max_threads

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
        # --- Pending state-update signals (processed in @update_ff) ---
        # All state mutations go through these pending variables,
        # then processed in _process_update_ff(). This ensures no state
        # mutation occurs outside @update_ff (CL modeling discipline).
        s._pending_bac_insert = None  # FTQInsertReq or None (from BAC)
        s._pending_insert = None  # FTQInsertReq or None
        s._pending_pop_tid = None  # int or None: tid of pending pop request
        # REPORTER ONLY (ADR-0052 D13): the target the pop was raised for.  The
        # pop itself is positional -- order is the invariant, the name only says
        # whether it held.
        s._pending_pop_end_pc = 0
        # Cycles on which the name the fill claimed disagreed with the queue head.
        # Expected to be nonzero: a re-formed target carries a newer prediction, so
        # `end_pc` legitimately differs.  It is counted, never gated.
        s._pending_perf_pop_name_mismatch = 0
        s._state_perf_pop_name_mismatch = 0
        # --- ADR-0052 D15 pairing counters ------------------------------
        # The queue's own accounting of its entries' lives, so that a leak, a
        # double pop, or a clear that destroys something the accounting does not
        # know about is a NUMBER and not a trace reading.  `inserts` counts every
        # entry accepted, `pops` every pop applied, `pops_suppressed` every pop
        # raised by a fill whose thread was squashed in the same cycle (that
        # cycle's clear freed the entry, so the pop has nothing to pop and that is
        # the legal outcome), `pops_dropped` every pop that reached the apply phase
        # with no head -- required to be 0 -- and `cleared` every entry a squash or
        # reset destroyed while still queued.  get_perf() evaluates
        # inserts - pops - cleared - live, which must be 0.
        s._pending_perf_ftq_inserts = 0
        s._pending_perf_ftq_pops = 0
        s._pending_perf_ftq_pops_suppressed = 0
        s._pending_perf_ftq_pops_dropped = 0
        s._pending_perf_ftq_cleared = 0
        # C-01/F-03: an insert consumed by the apply pass that the SM refuses
        # (no free slot) is a lost FT unless it is counted.  A control drop is
        # the F-07 contract for the plain test-only port (status Invalid or a
        # same-cycle squash/reset); it is counted separately so a refusal due
        # to capacity cannot hide among the deliberate drops.
        s._pending_perf_ftq_inserts_refused = 0
        s._pending_perf_ftq_inserts_dropped_control = 0
        # ADR-0052 D16: the witness that no entry states a taken terminal with no
        # target.  The producer demotes such a terminal before publishing the
        # triple (BPU v2 §1.8 step 4b, counted as `demote_no_target`), so the
        # assembly-side re-check that this counter replaces is a duplicate, not a
        # safeguard.  Want 0.
        s._pending_perf_ftq_term_no_target = 0
        s._state_perf_ftq_inserts = 0
        s._state_perf_ftq_pops = 0
        s._state_perf_ftq_pops_suppressed = 0
        s._state_perf_ftq_pops_dropped = 0
        s._state_perf_ftq_cleared = 0
        s._state_perf_ftq_inserts_refused = 0
        s._state_perf_ftq_inserts_dropped_control = 0
        s._state_perf_ftq_term_no_target = 0
        s._pending_squash = [False] * cfg_max_threads
        s._pending_reset_state = [False] * cfg_max_threads
        s._pending_invalidate = [False] * cfg_max_threads

        # --- bb_idx-keyed entry lookup: DELETED (v2 delta §1.2) ---
        # `_state_entries_by_bb_idx` / `_next_entries_by_bb_idx` are gone.  In
        # v2 a BB's FTs share one `bb_idx`, so such a dict collides across
        # them (last insert wins) and nothing in v2 may key an FTQ lookup on
        # `bb_idx`.  The queue has no head register; `sm_peek_front` is the head.

        # ------------------------------------------------------------------
        # Internal helpers
        # ------------------------------------------------------------------

        def _entry_to_head_entry(entry):
            """Convert an FTQEntry to the FTQHeadEntry BAC's read port exposes.

            Spec reference: Section 2.1.
            bb_idx is wired to ft_bb_idx (Section 9.2).
            """
            return FTQHeadEntry(
                ft_bb_idx=entry.bb_idx,
                start_pc=entry.start_pc,
                end_pc=entry.end_pc,
                pred_target=entry.pred_target,
                is_branch=entry.is_branch,
                term_kind=entry.term_kind,
                term_slot=entry.term_slot,
                # v2 delta §1.1: carried to Fetch for slot computation.
                window_base=entry.window_base,
                slots_valid=entry.slots_valid,
            )

        s._entry_to_head_entry = _entry_to_head_entry

        def _make_ftq_entry(req, valid=True):
            """Create an FTQEntry from an FTQInsertReq request."""
            # ADR-0052 D16: this is where a fetch target's stated terminal-ness
            # first becomes stored, so it is where a producer that failed to demote
            # a target-less taken terminal is caught.
            if (
                req.ftq_term_kind == int(TermKind.TAKEN)
                and req.ftq_pred_target == 0
            ):
                s._pending_perf_ftq_term_no_target += 1
            return FTQEntry(
                tid=req.ftq_tid,
                start_pc=req.ftq_start_pc,
                end_pc=req.ftq_end_pc,
                pred_target=req.ftq_pred_target,
                is_branch=req.ftq_is_branch,
                term_kind=req.ftq_term_kind,
                term_slot=req.ftq_term_slot,
                bb_idx=req.ftq_bb_idx,
                valid=valid,
                # v2 delta §1.4: copied VERBATIM from the request — no
                # derivation, no filtering (BAC pre-filters sub-`start_pc`
                # slots, BAC A-1).
                window_base=req.ftq_window_base,
                slots_valid=req.ftq_slots_valid,
            )

        s._make_ftq_entry = _make_ftq_entry

        # ------------------------------------------------------------------
        # External interfaces (CalleeIfcCL / CallerIfcCL)
        # ------------------------------------------------------------------

        def bac_to_ftq_method(req):
            """Handle BAC insert request — buffers for @update_once processing."""
            s._pending_bac_insert = req
            # D13-ANALYZER DIAGNOSTIC (env-gated, read-only): the push side.
            return True

        def _has_insert_capacity():
            """Can this apply pass take one insert?

            The SM applies ``push_back`` before ``pop_front`` (its Step 1b
            precedes Step 5), so a pop buffered for this pass does NOT free a
            slot the insert could use in the same pass.  Reporting room from a
            pending pop would make ``rdy`` true while the apply still refuses
            the entry; the pop's capacity appears one cycle later.
            """
            return not s.sm_is_full()

        def bac_to_ftq_rdy():
            return (
                _has_insert_capacity()
                and s._pending_bac_insert is None
                and s._pending_insert is None
            )

        s.bac_to_ftq = CalleeIfcCL(
            method=bac_to_ftq_method, rdy=bac_to_ftq_rdy
        )

        # ------------------------------------------------------------------
        # ------------------------------------------------------------------
        # FTQ -> Fetch: DELETED by ADR-0052 D13 (`ftq_to_fetch`,
        # `_pending_push_to_fetch`, `_push_ftq_to_fetch`).  The queue used to
        # hand Fetch a COPY of its head, and Fetch assembled against that copy.
        # The copy was the defect class: the FTQ pushes earlier in the
        # cycle than Fetch dispatches a squash, so a cache could name a target
        # the queue had already destroyed -- D11 was written to patch that and
        # the in-flight release refusal to hide it.  Fetch's assemble stage now
        # carries the stamp of the target it holds, and its requester reads the
        # queue only through the peek cursor, so no head view travels anywhere.
        # ------------------------------------------------------------------

        # Combinational read interfaces (CalleeIfcCL, always ready)
        # ------------------------------------------------------------------
        #
        # ADR-0052 D13 + task #109 deleted the `read_head` port.  Its only
        # model-side consumer was Fetch's head cache (deleted by D13); BAC's
        # `ftq_read_head` caller was wired and never called, and the FrontEnd's
        # `get_ftq_head` was a test/diagnostic wrapper.  The port also mixed the
        # SM chain's 0-cycle view (`sm_peek_front`) with `_state_ftq_count`, a
        # committed count one cycle behind -- the split #109 exists to remove.
        # The queue's ONE head view is `sm_peek_front(tid)`; the peek port below
        # converts that same entry to `FTQHeadEntry`.

        def _count_with_pending(tid):
            """Committed count plus this pass's buffered INSERT slots (C-01).

            This is the half that closes the blocker: the cycle whose buffered
            insert reaches capacity must latch FTQFull, or the next consume
            leg hands the SM an entry it cannot take.  The pop half is
            deliberately NOT subtracted: the SM applies ``push_back`` before
            ``pop_front``, so a buffered pop cannot make room for an insert in
            the same pass.  The pop's effect is visible one cycle later; that
            is the one-cycle full-release bubble the review already accepts.
            """
            n = s._state_ftq_count[tid]
            if (
                s._pending_insert is not None
                and s._pending_insert.ftq_tid == tid
            ):
                n += 1
            if (
                s._pending_bac_insert is not None
                and s._pending_bac_insert.ftq_tid == tid
            ):
                n += 1
            return n

        def is_full_method(tid):
            """Check if FTQ is full for a given thread (back-pressure).

            C-01: the answer is pending-inclusive.  The cycle whose buffered
            insert reaches the queue's capacity must latch FTQFull, or the
            next consume leg hands the SM an entry it cannot take.
            Spec reference: Section 2.8, Section 3.6, Section 4.9.
            """
            return _count_with_pending(tid) >= s._cfg_ftq_entries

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

            The complement of the pending-inclusive ``is_full`` (C-01): a
            buffered insert consumes a slot.  A buffered pop is counted only
            after it applies, because the SM cannot let an insert use its slot
            in the same pass.
            Spec reference: Section 2.8, Section 4.9.
            """
            return s._cfg_ftq_entries - _count_with_pending(tid)

        s.num_free_entries = CalleeIfcCL(
            method=num_free_entries_method, rdy=lambda: True
        )

        def is_empty_method(tid):
            """Check if FTQ is empty for a given thread.

            Spec reference: Section 2.8.
            """
            return s._state_ftq_count[tid] == 0

        s.is_empty = CalleeIfcCL(method=is_empty_method, rdy=lambda: True)

        def get_sq_flush_method(tid):
            """The committed squash-flush record: `(distinct bb_idx bits, seq)`.

            F-09/G6 contract (FTQ §4.4a).  The BPU pairs this record with its
            own squash-pair set; it is the only supported view of the record,
            so the BPU never reaches into `_state_sq_flush_*`.
            """
            return (
                s._state_sq_flush_bits[tid],
                s._state_sq_flush_seq[tid],
            )

        s.get_sq_flush = CalleeIfcCL(
            method=get_sq_flush_method, rdy=lambda: True, Type=None
        )

        # ------------------------------------------------------------------
        # State-update interfaces (CalleeIfcCL, buffered for @update_ff)
        # ------------------------------------------------------------------

        # TEST-ONLY (G8, ruled 2026-10-30): the plain `insert` port is
        # not a second composed producer. Its only callers are tests
        # (133 call sites across the FTQ and BPU suites, verified
        # 2026-10-30); the composed live path is `bac_to_ftq`, wired
        # in bac_v2_cl.py:355. Do not wire a second producer to this
        # port in composition: the spec's test-only documentation
        # (arbiter priority when both ports fire, refused-insert
        # behaviour) is the contract for it.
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
                _has_insert_capacity()
                and s._pending_insert is None
                and s._pending_bac_insert is None
            )

        s.insert = CalleeIfcCL(method=insert_method, rdy=insert_rdy)

        def pop_head_method(req):
            """Buffer a pop_head request for @update_ff processing.

            Spec reference: Section 2.3.2.
            The pop is UNCONDITIONAL (D13).  Its only failure case was
            `bpu_history_valid`, and the only event that cleared that bit was
            `clear_head_history`, which delta §5.3 / F-30 required to fire in the
            same cycle as this pop -- so a refusal was unreachable by
            construction, and it is deleted with the bit it read.
            Reads the SM's peek port for the diagnostic and the assert only.
            ADR-0052 D13 deleted `_head_reg`/`_head_valid`: the queue has one head
            view, and it is the one every other reader uses.
            """
            tid = req.tid
            s._pending_pop_tid = tid
            s._pending_pop_end_pc = req.ft_end_pc
            _h = s.sm_peek_front(tid)
            # D13-ANALYZER DIAGNOSTIC (env-gated, read-only): name the pop against
            # the queue count, the SM head index and the request cursor's seat.
            try:
                _hi = s.sm._next_head[tid]
                _pi = s.sm._next_peek_head[tid]
                _pe = (
                    s.sm._state_data[_pi]
                    if (
                        _pi != s.sm.INVALID
                        and s.sm._state_data[_pi] is not None
                    )
                    else None
                )
                _ce = (
                    s.sm._state_data[_hi]
                    if (
                        _hi != s.sm.INVALID
                        and s.sm._state_data[_hi] is not None
                    )
                    else None
                )
            except Exception:
                pass
            # D13: no refusal path exists, so a pop against a thread with no head
            # is a caller bug rather than a condition to absorb.
            assert _h is not None, (
                "FTQCL.pop_head: thread %d has no head; D13 made the pop "
                "unconditional, so the caller popped a target it never filled"
                % tid
            )
            return None

        def pop_head_rdy():
            # R20: the pop is a ONE-SLOT pending buffer and the slot is BOTH
            # fields the method writes -- the tid and the reported `end_pc`. A
            # guard that reads only one of them permits a silent overwrite of the
            # other, so the guard names the slot as a whole.
            return s._pending_pop_tid is None and s._pending_pop_end_pc == 0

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

        # D13: `clear_head_history` is deleted with the bit it cleared.

        def bb_idx_covering_pc_method(tid, pc):
            """Return the `bb_idx` of the QUEUED entry covering `pc`.

            User ruling 2026-09-23 (PART 2, ruling 3): rung 2 of the type-0
            DECODE squash anchor — "the `bb_idx` of the FT that contains the
            resteer branch" when the decode bundle's stamped row is absent or
            stale (BPU v2 §1.4 flush-point rule).  BAC calls this with the
            resteer branch's PC (`dec_bpu_pc`); when no queued entry covers
            it, this returns `None` and BAC FAILS the run in
            `_anchor_or_fail` — there is no oldest-row fallback (that rung
            was removed with the getter, and it has no BAC caller).

            `end_pc` is EXCLUSIVE (`start_pc <= pc < end_pc` — the FT spans
            `[start, end)`, `end = start + FT_SIZE` at BAC §3.3).

            Absence convention (Fix 3 / I6): returns `None` when no entry
            covers the pc, when the queue is empty, or when the covering
            entry's own `bb_idx` is `None` (I6 absent).  NEVER a coerced
            `-1`/`0`: `-1` is not expressible across an interface
            (`_u8(-1) == 255` is also a legal row) and `0` is a legal row.

            Walks at most `cfg_ftq_entries` entries from the SM's committed
            head, the same source as the squash-flush record, so the covering
            row and the flush set cannot disagree.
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
        # SM state, peek on the SM RAW head (there is no registered head,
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

        def ftq_peek_valid_method(tid):
            """Return whether the peek port is positioned on an entry."""
            _e = s.sm_peek_peek(tid)
            return _e is not None

        s.ftq_peek_valid = CalleeIfcCL(
            method=ftq_peek_valid_method, rdy=lambda: True
        )

        def ftq_peek_reset_method(tid):
            """Re-seat the request cursor on the current head.

            Called by up_ftq_sm on squash/reset so the cursor re-tracks the new
            head immediately (0-cycle), independent of the SM's clear/reset
            1-cycle commit latency, and -- since ADR-0052 D9 rule (i) -- by
            Fetch after a squash destroyed bytes the cursor had already
            walked past.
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
                s._state_sq_flush_bits = [0] * cfg_max_threads
                s._state_sq_flush_seq = [0] * cfg_max_threads
                # Reset shadow registers to match
                s._next_ftq_status = [1] * cfg_max_threads
                s._next_ftq_count = [0] * cfg_max_threads
                s._next_sq_flush_bits = [0] * cfg_max_threads
                s._next_sq_flush_seq = [0] * cfg_max_threads
                # Reset pending flags
                s._pending_squash = [False] * cfg_max_threads
                s._pending_reset_state = [False] * cfg_max_threads
                s._pending_invalidate = [False] * cfg_max_threads
                # Reset entry lookup dict
                s._pending_insert = None
                s._pending_bac_insert = None
                s._pending_pop_tid = None
                s._pending_pop_end_pc = 0
                s._state_perf_pop_name_mismatch = 0
                s._pending_perf_pop_name_mismatch = 0
                s._pending_perf_ftq_inserts = 0
                s._pending_perf_ftq_pops = 0
                s._pending_perf_ftq_pops_suppressed = 0
                s._pending_perf_ftq_pops_dropped = 0
                s._pending_perf_ftq_cleared = 0
                s._pending_perf_ftq_inserts_refused = 0
                s._pending_perf_ftq_inserts_dropped_control = 0
                s._pending_perf_ftq_term_no_target = 0
                s._state_perf_ftq_inserts = 0
                s._state_perf_ftq_pops = 0
                s._state_perf_ftq_pops_suppressed = 0
                s._state_perf_ftq_pops_dropped = 0
                s._state_perf_ftq_cleared = 0
                s._state_perf_ftq_inserts_refused = 0
                s._state_perf_ftq_inserts_dropped_control = 0
                s._state_perf_ftq_term_no_target = 0
            else:
                # Commit shadow registers to state (CL discipline)
                # _next_* was updated by up_ftq_sm (@update_once) in previous cycle
                for tid in range(s._cfg_max_threads):
                    s._state_ftq_status[tid] = s._next_ftq_status[tid]
                    s._state_ftq_count[tid] = s._next_ftq_count[tid]
                    s._state_sq_flush_bits[tid] = s._next_sq_flush_bits[tid]
                    s._state_sq_flush_seq[tid] = s._next_sq_flush_seq[tid]
                s._state_perf_ftq_inserts += s._pending_perf_ftq_inserts
                s._state_perf_ftq_pops += s._pending_perf_ftq_pops
                s._state_perf_ftq_pops_suppressed += (
                    s._pending_perf_ftq_pops_suppressed
                )
                s._state_perf_ftq_pops_dropped += (
                    s._pending_perf_ftq_pops_dropped
                )
                s._state_perf_ftq_cleared += s._pending_perf_ftq_cleared
                s._state_perf_ftq_inserts_refused += (
                    s._pending_perf_ftq_inserts_refused
                )
                s._state_perf_ftq_inserts_dropped_control += (
                    s._pending_perf_ftq_inserts_dropped_control
                )
                s._state_perf_ftq_term_no_target += (
                    s._pending_perf_ftq_term_no_target
                )
                s._state_perf_pop_name_mismatch += (
                    s._pending_perf_pop_name_mismatch
                )
                s._pending_perf_pop_name_mismatch = 0
                s._pending_perf_ftq_inserts = 0
                s._pending_perf_ftq_pops = 0
                s._pending_perf_ftq_pops_suppressed = 0
                s._pending_perf_ftq_pops_dropped = 0
                s._pending_perf_ftq_cleared = 0
                s._pending_perf_ftq_inserts_refused = 0
                s._pending_perf_ftq_inserts_dropped_control = 0
                s._pending_perf_ftq_term_no_target = 0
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
              3. Process pop_head
              4. Process pop_head
              5. Process insert
            """
            # --- Phase 0: Initialize shadow registers from current state ---
            # This ensures unchanged state variables retain their values.
            # up_ftq (@update_ff) will commit _next_* to _state_* next cycle.
            for tid in range(s._cfg_max_threads):
                s._next_ftq_status[tid] = s._state_ftq_status[tid]
                s._next_ftq_count[tid] = s._state_ftq_count[tid]
                s._next_sq_flush_bits[tid] = s._state_sq_flush_bits[tid]
                s._next_sq_flush_seq[tid] = s._state_sq_flush_seq[tid]

            # --- Phase 1: DELETED (ADR-0052 D13) ---
            # This phase resolved the 1-cycle SRAM-read bubble that a pop left
            # behind: re-read the SM head and re-publish it into `_head_reg` for
            # Fetch's cache.  With the register and the cache gone, a pop needs
            # no repair cycle -- `sm_peek_front` is the head, and the pop commits
            # it the same way it commits every other SM operation.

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
                    # The clear destroys every still-queued entry, so the pairing
                    # residual stays 0 across a squash instead of going negative.
                    # Read _next: it is the count this branch zeroes next.
                    s._pending_perf_ftq_cleared += s._next_ftq_count[tid]
                    s.sm_clear(tid)
                    # The cursor has no entry to name once the chain is cleared,
                    # so re-seat it here (0-cycle) rather than leaving it on a
                    # freed node -- independent of the SM clear's 1-cycle
                    # commit latency.
                    s.sm_peek_reset(tid)
                    s._next_ftq_count[tid] = 0
                    s._next_ftq_status[tid] = (
                        FTQCL.VALID
                    )  # Reset to VALID state
                    if s._pending_reset_state[tid]:
                        s._pending_reset_state[tid] = False
                    if s._pending_squash[tid]:
                        s._pending_squash[tid] = False
            # Process pop_head: pop_front(tid) on success path
            # Skip pop when squash/reset is pending — the squash already
            # clears the FTQ (count=0), so popping would decrement count
            # to -1.  The stale SM entry from before sm_clear() commits
            # would still be returned by sm_peek_front().
            if s._pending_pop_tid is not None:
                tid = s._pending_pop_tid
                pop_name = s._pending_pop_end_pc
                s._pending_pop_tid = None
                s._pending_pop_end_pc = 0
                if (_squash_or_reset_bits >> tid) & 1:
                    # ADR-0052 D14: the fill raised exactly one pop per target, and
                    # this thread's queue was cleared in the same cycle, so the
                    # target's entry is already gone with it.  Counted, because the
                    # fill<->pop equality is checked across blocks and this is its
                    # one legal difference.
                    s._pending_perf_ftq_pops_suppressed += 1
                if not ((_squash_or_reset_bits >> tid) & 1):
                    head_entry = s.sm_peek_front(tid)
                    # ADR-0052 D13: the pop frees the QUEUE HEAD, because the fill
                    # that raised it took the ledger's FIFO head and both advance in
                    # fetch-target order.  The name is a REPORTER, never a selector
                    # and never a gate: a fetch target's two endpoints are not stable
                    # identities.  D9.3 recorded `start_pc` moving across a redirect
                    # ("queue 0x800001a8->0x800001c0 against entry
                    # 0x800001a0->0x800001c0"), and ruling 4 accepted the row being
                    # the request-time generation; a re-form with a different
                    # prediction moves `end_pc` the same way (measured on `median`:
                    # entry 0x8000202a against queue head 0x80002040 -- the same
                    # window, a newer prediction).  So the ORDER is the invariant and
                    # the name can only say whether it held.
                    if (
                        head_entry is not None
                        and pop_name != 0
                        and head_entry.end_pc != pop_name
                    ):
                        s._pending_perf_pop_name_mismatch += 1
                    # D13: unconditional.  The refusal branch that followed was
                    # the one path where the queue could drop a target's pair
                    # without freeing it ("REFUSED-POP-entry-stays"); it could
                    # only be taken on a bit that only the same-cycle clear could
                    # clear, so it is gone with the bit.
                    if head_entry is None:
                        # The raise-side assert saw a head, so the queue lost it
                        # between the two without the squash gate accounting for
                        # it: a fill's pop that freed nothing. Required to be 0.
                        s._pending_perf_ftq_pops_dropped += 1
                    if head_entry is not None:
                        s.sm_pop_front(tid)
                        # Cumulative count update: use _next (not _state)
                        # so pop+insert in the same cycle are both counted.
                        s._next_ftq_count[tid] = s._next_ftq_count[tid] - 1
                        s._pending_perf_ftq_pops += 1
            # Process insert: push_back(tid, req) — SM operation + data write.
            # Only insert if FTQ is VALID for this tid (not INVALID).
            # SM's push_back uses _pa_data[slot]=None, so _process_pending()
            # does NOT overwrite s.sm.data[idx]. Writing here is safe.
            if s._pending_insert is not None:
                req = s._pending_insert
                s._pending_insert = None  # Consumed by up_ftq_sm
                tid = req.ftq_tid
                if s._state_ftq_status[tid] != FTQCL.INVALID:
                    # head_was_empty must check _next_ftq_count (not
                    # _next_head_valid or _state_head_valid) because:
                    #   - After a pop in Phase 4, _next_head_valid=False
                    #     but the SM may still have entries.  The insert
                    #     must NOT claim head status in that case; the
                    #     SRAM read bubble (Phase 1, next cycle) will set
                    #     the correct head from sm_peek_front.
                    #   - Only when the SM is truly empty (count==0)
                    #     should the insert set the head.
                    idx = s.sm_push_back(tid)
                    if idx != StorageManagerCL.INVALID:
                        # Cumulative count update: use _next (not _state)
                        # so pop+insert in the same cycle are both counted.
                        s._next_ftq_count[tid] = s._next_ftq_count[tid] + 1
                        s._pending_perf_ftq_inserts += 1
                        # Use write_entry CalleeIfcCL instead of direct s.sm.data[idx]
                        entry = _make_ftq_entry(req)
                        # v2 delta §1.2: no inheritance — the entry carries
                        # exactly the bb_idx the BPU returned for this FT.
                        s.sm_write_entry(idx, entry)
                    else:
                        # C-01/F-03: the SM had no slot.  This is the silent
                        # FT loss the review found on the full transition.
                        s._pending_perf_ftq_inserts_refused += 1
                else:
                    # F-07's stated test-only contract: Invalid status or a
                    # same-cycle squash/reset consumes the request without
                    # applying it.  Counted so it cannot be mistaken for a
                    # capacity refusal.
                    s._pending_perf_ftq_inserts_dropped_control += 1
            # Process bac_to_ftq insert (after regular insert)
            # bac_to_ftq inserts are gated by the squash/reset bitmask to prevent
            # stale entries from being re-inserted after a squash.  When a
            # corrective squash (Commit's or Decode's, issued by BAC) calls
            # `ftq_squash`, the squash is pending in the same cycle.  However,
            # due to cross-component M<U timing (up_tick may run before the
            # squash is issued), BAC may generate a stale FTQ entry with the
            # old PC before the squash is processed.  This gate drops that stale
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
                    idx = s.sm_push_back(tid)
                    if idx != StorageManagerCL.INVALID:
                        s._next_ftq_count[tid] = s._next_ftq_count[tid] + 1
                        s._pending_perf_ftq_inserts += 1
                        entry = _make_ftq_entry(req)
                        # v2 delta §1.2: no propagation (see regular insert).
                        s.sm_write_entry(idx, entry)
                    else:
                        s._pending_perf_ftq_inserts_refused += 1
                else:
                    s._pending_perf_ftq_inserts_dropped_control += 1
            # Process pending invalidate status changes
            for tid in range(s._cfg_max_threads):
                if s._pending_invalidate[tid] and not (
                    (_squash_or_reset_bits >> tid) & 1
                ):
                    s._pending_invalidate[tid] = False
                    s._next_ftq_status[tid] = FTQCL.INVALID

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
            # Arbitration priority: reset_state > squash. Nothing is
            # applied here: up_ftq_sm (@update_once) consumes the
            # _pending_reset_state / _pending_squash flags directly,
            # so the flags are NOT cleared in this block.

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
        )

    def get_perf(s):
        """The D15 pairing counters, and the residual they must satisfy.

        EVALUATED here rather than stored, so the printed value and the required
        one are the same expression.  `live` is the registered queue count, which
        commits in the same @update_ff that commits the counters, so the four
        terms are one instant.
        """
        live = 0
        for tid in range(s._cfg_max_threads):
            live += s._state_ftq_count[tid]
        return {
            "ftq_inserts": s._state_perf_ftq_inserts,
            "ftq_pops": s._state_perf_ftq_pops,
            "ftq_pops_suppressed": s._state_perf_ftq_pops_suppressed,
            "ftq_pops_dropped": s._state_perf_ftq_pops_dropped,
            "ftq_cleared": s._state_perf_ftq_cleared,
            "ftq_inserts_refused": s._state_perf_ftq_inserts_refused,
            "ftq_inserts_dropped_control": (
                s._state_perf_ftq_inserts_dropped_control
            ),
            "ftq_live": live,
            "ftq_pairing_residual": (
                s._state_perf_ftq_inserts
                - s._state_perf_ftq_pops
                - s._state_perf_ftq_cleared
                - live
            ),
            # The fill's name against the queue head, reported not gated (D13).
            "pop_name_mismatch": s._state_perf_pop_name_mismatch,
            # Want 0: no entry states a taken terminal with no target (D16).
            "ftq_term_taken_no_target": s._state_perf_ftq_term_no_target,
        }
