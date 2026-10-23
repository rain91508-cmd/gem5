"""Tests for PerThreadFetchCL component.

Spec reference: Fetch Block Spec Sections 2.2-2.13, 5.1-5.4.
Test plan: Fetch_Test_Plan.md PT-1 through PT-50 (initial batch).
"""

import pytest
from o3.interfaces.fetch_decode_ifc import DynInstFetchDecode
from o3.interfaces.per_thread_fetch_ifc import (
    PerThreadFetchTickReq,
    PerThreadFetchTickResp,
)
from o3.interfaces.types import TermKind
from o3.per_thread_fetch_cl import (
    _AB0,
    _AB1,
    FetchStatus,
    FetchTargetStamp,
    PerThreadFetchCL,
)

# conftest.py sets up real pymtl3 before any o3 imports
from .conftest import (
    make_per_thread_fetch,
    make_per_thread_tick_req,
)

#: A 32-byte window of `addi x0,x0,x0` (0x00000013) — the fetch unit since
#: ADR-0052 D1, so a fixture that wants "a stage with bytes in hand" fills one.
_NOP_WINDOW = int("00000013" * 8, 16)


def _term_slot(end_pc, window_base):
    """The producer's own position expression (ADR-0052 D16).

    A fixture that stages a fetch target is playing BAC's part, so it states the
    terminal's slot the way BAC does -- `(end_pc - window_base)/2 - 1` -- rather
    than inventing a position the producer would never derive.
    """
    return -1 if not end_pc else (end_pc - window_base) // 2 - 1


def _park(
    pt,
    pc,
    end_pc,
    data=_NOP_WINDOW,
    is_branch=False,
    taken=False,
    target=0,
    row=1,
):
    """Stage the fetch target the walk assembles, the way a FILL would.

    ADR-0052 D13 ruling 1 deleted the cached FTQ head and with it every
    `pt_ftq_head_*`/`pt_ftq_start_pc`/`pt_ftq_end_pc` field on the tick request:
    the fetch target a cycle assembles is the STAMP of `_AB0`, the fixed-role
    slot holding the older bytes, created when that target was requested
    (ADR-0052 D9.1).  A fixture that wants a walk with bytes in hand therefore
    stamps `_AB0`; the tick request carries the cursor (the peek) only, and a
    fixture that wants no request at all leaves the peek un-presented.
    """
    ft = FetchTargetStamp(
        start_pc=pc,
        end_pc=end_pc,
        bb_idx=row,
        window_base=pc & ~(pt._cfg_fetch_window - 1),
        slots_valid=0,
        pred_target=target,
        is_branch=is_branch,
        term_kind=(
            int(TermKind.TAKEN) if taken else int(TermKind.NO_TERMINAL)
        ),
        term_slot=_term_slot(
            end_pc, pc & ~(pt._cfg_fetch_window - 1)
        ),
    )
    pt._pending_fetch_buf_valid[_AB0] = True
    pt._pending_fetch_buf_pc[_AB0] = pc & ~(pt._cfg_fetch_window - 1)
    pt._pending_fetch_buf[_AB0] = data
    pt._pending_fetch_buf_ft[_AB0] = ft
    # ADR-0052 D16: staging a target the way a FILL does includes SEATING the pointer on
    # the target's own first granule — the fill is what seats it, so a fixture that fills
    # by hand must seat by hand too.  `pc` above the window base is the mid-window target.
    pt._pending_ptr = (pc - ft.window_base) // 2
    return pt

# ======================================================================
# PT-1: Construction and initial state
# ======================================================================


class TestConstruction:
    """PT-1 through PT-5: Construction and initial state tests."""

    def test_pt1_default_construction(self):
        """PT-1: PerThreadFetchCL constructs with default parameters."""
        pt = make_per_thread_fetch()
        assert pt is not None
        assert pt._cfg_tid == 0

    def test_pt2_initial_status_idle(self):
        """PT-2: Initial fetch status is Idle (Section 5.4)."""
        pt = make_per_thread_fetch()
        assert pt.get_status() == FetchStatus.Idle

    def test_pt3_initial_pc_zero(self):
        """PT-3: Initial PC is 0 (Section 5.4)."""
        pt = make_per_thread_fetch()
        assert pt.get_pc() == 0

    def test_pt4_initial_fetch_offset_zero(self):
        """PT-4: Initial fetchOffset is 0 (Section 5.4)."""
        pt = make_per_thread_fetch()
        assert pt.get_fetch_offset() == 0

    def test_pt5_initial_buffer_invalid(self):
        """PT-5: Initial fetchBufferValid is False (Section 5.4)."""
        pt = make_per_thread_fetch()
        assert pt.get_fetch_buffer_valid() is False

    # REMOVED: PT-6 initial_cache_not_blocked — get_cache_blocked() removed
    # (cache_blocked concept removed; I-cache retry handled by linked buffer)

    # REMOVED: PT-7 initial_mem_req_id_zero — get_mem_req_id() removed
    # (mem_req_id replaced by I-cache linked buffer txn_id system)

    def test_pt8_initial_no_delayed_commit(self):
        """PT-8: Initial delayedCommit is False (Section 5.4)."""
        pt = make_per_thread_fetch()
        assert pt.get_delayed_commit() is False

    def test_pt9_initial_no_fault_pending(self):
        """PT-9: Initial faultPendingValid is False (Section 2.3)."""
        pt = make_per_thread_fetch()
        assert pt.get_fault_pending_valid() is False

    def test_pt11_initial_stages_are_empty(self):
        """PT-11 (restated for ADR-0052 D14): the fetch buffer's "cacheLineValid"
        getter was a stub returning a constant, so this pinned a fiction. Both
        assemble stages start `E` -- an empty slot holds no valid information."""
        pt = make_per_thread_fetch()
        assert pt.get_stage_valid(_AB0) is False
        assert pt.get_stage_valid(_AB1) is False

    def test_pt12_initial_empty_fetch_queue(self):
        """PT-12: Initial fetchQueue is empty (Section 5.4)."""
        pt = make_per_thread_fetch()
        assert pt.get_fetch_queue_size() == 0

    def test_pt13_initial_not_predicted_branch(self):
        """PT-13: Initial predictedBranch is False."""
        pt = make_per_thread_fetch()
        assert pt.get_predicted_branch() is False

    def test_pt14_custom_tid(self):
        """PT-14: Construction with custom tid."""
        pt = make_per_thread_fetch(cfg_tid=3)
        assert pt._cfg_tid == 3

    def test_pt15_custom_fetch_width(self):
        """PT-15: Construction with custom fetch_width."""
        pt = make_per_thread_fetch(cfg_fetch_width=4)
        assert pt._cfg_fetch_width == 4

    def test_pt16_custom_fetch_queue_size(self):
        """PT-16: Construction with custom fetch_queue_size."""
        pt = make_per_thread_fetch(cfg_fetch_queue_size=8)
        assert pt._cfg_fetch_queue_size == 8


# ======================================================================
# PT-20: Reset and clear_states
# ======================================================================


class TestResetClearStates:
    """PT-20 through PT-30: Reset and clear_states tests."""

    def test_pt20_reset_stage(self):
        """PT-20: reset_stage() resets all state to initial values."""
        pt = make_per_thread_fetch()
        # Modify state
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        pt._state_delayed_commit = True
        pt._state_fault_pending_valid = True
        pt.build_inst(pc=0x1000, next_pc=0x1004)

        pt.reset_stage()

        assert pt.get_status() == FetchStatus.Idle
        assert pt.get_pc() == 0
        assert pt.get_fetch_offset() == 0
        assert pt.get_fetch_buffer_valid() is False
        assert pt.get_delayed_commit() is False
        assert pt.get_fault_pending_valid() is False
        assert pt.get_stage_valid(_AB0) is False
        assert pt.get_stage_valid(_AB1) is False
        assert pt.get_fetch_queue_size() == 0
        assert pt.get_predicted_branch() is False

    def test_pt21_clear_states(self):
        """PT-21: clear_states() resets per-thread state (Section 5.4).

        Restated for ADR-0052 D14 rule 1: there is no rotating "active" buffer
        index any more — the two slots have FIXED roles, so the pin names `_AB0`
        (the older bytes, the target being assembled).  The poke also moved from
        `_state_*` to the `_pending_*` working copy the getters read, which is
        what gives the assertion its teeth.
        """
        pt = make_per_thread_fetch()
        pt._pending_fetch_buf_pc[_AB0] = 0x1000
        pt._pending_fetch_buf_valid[_AB0] = True
        pt._pending_ptr = 4  # D16: the position clear_states does NOT own
        pt._pending_fetch_buf_valid[_AB0] = True
        pt._pending_fetch_buf_valid[_AB1] = True
        pt._pending_fetch_buf_pc[_AB0] = 0x2000
        pt._pending_fetch_buf_pc[_AB1] = 0x2020

        pt.clear_states()

        assert pt.get_fetch_buffer_pc() == 0
        assert pt.get_fetch_buffer_valid() is False
        # ADR-0052 D16: `get_fetch_offset()` is a VIEW of the pointer, and `clear_states`
        # owns the stages, not the pointer (`test_pt23` pins that), so there is no stored
        # offset here to zero.  What the clear does own is the stage the view reads its
        # base from, and that is the assertion above.
        assert pt.get_stage_valid(_AB0) is False
        assert pt.get_stage_valid(_AB1) is False
        assert pt.get_stage_pc(_AB0) == 0
        assert pt.get_stage_pc(_AB1) == 0

    def test_pt22_clear_states_preserves_status(self):
        """PT-22: clear_states() does NOT reset fetchStatus."""
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        pt.clear_states()
        assert pt.get_status() == FetchStatus.Running

    def test_pt23_clear_states_preserves_position(self):
        """PT-23: clear_states() does NOT reset the assembly position.

        ADR-0052 D16: the position IS the pointer, and `clear_states` is a partial reset
        of the stages and the ledger, not of the thread's place in them — only
        `do_squash` and the reset un-seat it.  The pin therefore names the pointer: the
        window whose base turned it into an address is gone with the clear, which is
        precisely why the assembly carries a pointer and not an address.
        """
        pt = make_per_thread_fetch()
        _park(pt, 0x1000, 0x1020)
        pt._pending_ptr = 3
        assert pt.get_pc() == 0x1006
        pt.clear_states()
        assert pt._pending_ptr == 3

    def test_pt24_clear_states_preserves_fetch_queue(self):
        """PT-24: clear_states() does NOT clear fetchQueue."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.sim_tick()  # Commit next-cycle queue to current state
        pt.clear_states()
        assert pt.get_fetch_queue_size() == 1


# ======================================================================
# PT-30: FetchStatus enum
# ======================================================================


class TestFetchStatus:
    """PT-30 through PT-40: FetchStatus enum tests."""

    def test_pt30_running_value(self):
        """PT-30: Running has value 0 (Section 5.1)."""
        assert FetchStatus.Running == 0

    def test_pt31_idle_value(self):
        """PT-31: Idle has value 1 (Section 5.1)."""
        assert FetchStatus.Idle == 1

    def test_pt32_squashing_value(self):
        """PT-32: Squashing has value 2 (Section 5.1)."""
        assert FetchStatus.Squashing == 2

    # REMOVED: PT-33 Blocked value — FetchStatus.Blocked removed
    # (drain stall now transitions to Idle instead of Blocked)

    def test_pt34_trap_pending_value(self):
        """PT-34: TrapPending has value 5 (Section 5.1)."""
        assert FetchStatus.TrapPending == 5

    def test_pt35_quiesce_pending_value(self):
        """PT-35: QuiescePending has value 6 (Section 5.1)."""
        assert FetchStatus.QuiescePending == 6

    # REMOVED: PT-36 ItlbWait value — FetchStatus.ItlbWait removed
    # (ITLB handling moved to I-cache)

    # REMOVED: PT-37 IcacheWaitResponse value — FetchStatus.IcacheWaitResponse removed
    # (I-cache wait handling now external to Fetch)

    # REMOVED: PT-38 IcacheWaitRetry value — FetchStatus.IcacheWaitRetry removed
    # (I-cache retry handling now external to Fetch)

    def test_pt39_icache_access_complete_value(self):
        """PT-39: IcacheAccessComplete has value 10 (Section 5.1)."""
        assert FetchStatus.IcacheAccessComplete == 10

    def test_pt40_ftq_wait_is_deleted(self):
        """PT-40: there is no `FtqWait` state (ADR-0052 D9.4 ruling (1), D13).

        A release used to park the thread here so the request port could not
        re-ask the target whose pair pop was still in flight.  D9.4 deleted the
        parking and moved the refusal to the port; D13 deleted the refusal too,
        because the pair is released AT the fill, so there is no window in which
        Fetch names a target it has already freed.  What is left is the absence:
        slot 11 is not in the enum, and a cycle that cannot assemble simply does
        not assemble and writes no status.
        """
        assert not hasattr(FetchStatus, "FtqWait"), (
            "a wait state that no release can enter is a dead FSM arm; D9.4/D13 "
            "removed it and the refusal lives at the port"
        )
        assert 11 not in [v.value for v in set(FetchStatus)], (
            "value 11 must stay retired, so a re-introduced state cannot silently "
            "reuse the deleted encoding"
        )

    def test_pt41_no_good_addr_value(self):
        """PT-41: NoGoodAddr has value 12 (Section 5.1)."""
        assert FetchStatus.NoGoodAddr == 12

    def test_pt42_no_fetching_state(self):
        """PT-42: Fetching (value 4) is NOT in the enum (dead code)."""
        values = set(FetchStatus)
        assert 4 not in [v.value for v in values]


# ======================================================================
# PT-50: do_squash()
# ======================================================================


class TestDoSquash:
    """PT-50 through PT-60: do_squash() tests (Section 2.11)."""

    def test_pt50_squash_unseats_the_pointer(self):
        """PT-50 restated for ADR-0052 D16: do_squash() DESTROYS the assembly position.

        Fetch keeps no PC, so a squash has no address to set: it un-seats the pointer and
        the redirected address arrives with the re-anchored target's own fill (the seating
        law).  `test_no_assembly_position_survives_a_squash` pins the whole handover; this
        is the state-level half.
        """
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        _park(pt, 0x1000, 0x1020)
        pt.do_squash(0x2000)
        assert pt._pending_ptr == -1
        assert pt.get_pc() == 0
        assert pt.get_fetch_offset() == 0

    def test_pt51_squash_resets_fetch_offset(self):
        """PT-51: do_squash() leaves no byte offset (Section 2.11 step 2).

        ADR-0052 D16: the offset is a VIEW of the pointer, so the squash produces it by
        un-seating the pointer rather than by clearing a stored offset.
        """
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        _park(pt, 0x1000, 0x1020)
        pt._pending_ptr = 6
        assert pt.get_fetch_offset() == 12
        pt.do_squash(0x2000)
        assert pt.get_fetch_offset() == 0

    # REMOVED: PT-52 squash_nulls_mem_req_id — _mem_req_id removed
    # (replaced by I-cache linked buffer txn_id system)

    # REMOVED: PT-53 squash_clears_cache_blocked — _cache_blocked removed
    # (I-cache retry handling now external to Fetch)

    def test_pt54_squash_sets_squashing_status(self):
        """PT-54: do_squash() sets status to Squashing (Section 2.11 step 7)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt.do_squash(0x2000)
        assert pt.get_status() == FetchStatus.Squashing

    def test_pt55_squash_clears_fetch_queue(self):
        """PT-55: do_squash() clears fetchQueue (Section 2.11 step 8)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.build_inst(pc=0x1004, next_pc=0x1008)
        pt.sim_tick()  # Commit next-cycle queue to current state
        assert pt.get_fetch_queue_size() == 2
        pt.do_squash(0x2000)
        assert pt.get_fetch_queue_size() == 0

    def test_pt56_squash_sets_delayed_commit(self):
        """PT-56: do_squash() sets delayedCommit to True (Section 2.11 step 9)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt.do_squash(0x2000)
        assert pt.get_delayed_commit() is True

    def test_no_assembly_position_survives_a_squash(self):
        """ADR-0052 D16: the whole handover the squash pins above point at.

        A squash CARRIES a PC and Fetch keeps none, so what a squash does to the
        assembly is destroy its position; the address the thread fetches next is not
        taken from the squash at all — it arrives with the re-anchored target's own
        FILL, and that fill seats the pointer on the target's first granule. The
        asserted value is therefore a position derived from a STAGED TARGET, which is
        the only form the deleted `get_pc() == new_pc` pins can take: the squash's
        argument is not readable back out of Fetch, and the redirected path names the
        position instead.
        """
        pt = make_per_thread_fetch(cfg_fetch_width=2)
        pt._pending_status = FetchStatus.Running
        _park(pt, 0x1000, 0x1020)
        pt._pending_ptr = 6
        assert pt.get_pc() == 0x100C  # a description of the staged window
        pt.do_squash(0x2000)
        assert pt._pending_ptr == -1
        assert pt.get_pc() == 0, "an un-seated pointer describes an address"
        assert pt._pending_fetch_buf_pc == [0, 0]
        assert pt._pending_fetch_buf_valid == [False, False]

        # The redirect's path reaches Fetch the way every target does: a stamped,
        # responded ledger entry — deliberately mid-window, so "first granule" and
        # "window base" are different answers — taken by the cycle's fill.
        ft = FetchTargetStamp(
            start_pc=0x2008,
            end_pc=0x2020,
            bb_idx=11,
            window_base=0x2000,
            slots_valid=0,
            term_slot=_term_slot(0x2020, 0x2000),
        )
        idx = pt._icache_buf_allocate(0x2000, ft)
        assert idx != 0
        assert pt._icache_buf_write_response(idx, _NOP_WINDOW, 0) is True
        pt._pending_status = FetchStatus.Running
        resp = pt.tick(make_per_thread_tick_req())
        assert resp.pt_new_num_inst == 0, (
            "the walk assembled the cycle that had nothing staged (D14 rule 1)"
        )
        assert resp.pt_ftq_pop_req is True, "the fill is the only pop"
        assert pt._pending_fetch_buf_ft[_AB0] is ft
        assert pt._pending_ptr == (0x2008 - 0x2000) // 2, (
            f"the fill did not seat on the re-anchored target's first granule: "
            f"ptr={pt._pending_ptr}"
        )
        pt.tick(make_per_thread_tick_req())
        emitted = [int(i.fd_inst_pc) for i in pt.drain_fetch_queue(16)]
        assert emitted[:1] == [0x2008], (
            f"the assembly resumed somewhere other than the staged target: "
            f"{[hex(p) for p in emitted]}"
        )
        assert 0x2000 not in emitted and 0x2004 not in emitted, (
            f"granules before the target's first were assembled: "
            f"{[hex(p) for p in emitted]}"
        )

    def test_pt58_squash_invalidates_buffer(self):
        """PT-58: do_squash() invalidates BOTH assembly slots.

        ADR-0052 D14 rule 2: a squash is the only event outside the clock-edge
        commit that forces a slot to `E` directly (a used slot empties through
        `_service_stages`), and it forces both — `_AB1` holds the successor of a
        target the squash just destroyed, so it is not a byte source for the
        redirected path.
        """
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        _park(pt, 0x1000, 0x1020)
        pt._pending_fetch_buf_valid[_AB1] = True
        pt.do_squash(0x2000)
        assert pt.get_fetch_buffer_valid() is False
        assert pt._pending_fetch_buf_valid == [False, False]


# ======================================================================
# PT-60: build_inst() and drain_fetch_queue()
# ======================================================================


class TestBuildInstAndDrain:
    """PT-60 through PT-70: build_inst() and drain_fetch_queue() tests."""

    def test_pt60_build_inst_creates_dyninst(self):
        """PT-60: build_inst() creates a DynInstFetchDecode (Section 2.5)."""
        pt = make_per_thread_fetch()
        inst = pt.build_inst(pc=0x1000, next_pc=0x1004)
        assert isinstance(inst, DynInstFetchDecode)

    def test_pt61_build_inst_sets_pc(self):
        """PT-61: build_inst() sets fd_inst_pc (Section 2.5)."""
        pt = make_per_thread_fetch()
        inst = pt.build_inst(pc=0x1000, next_pc=0x1004)
        assert inst.fd_inst_pc == 0x1000

    def test_pt62_build_inst_sets_pred_pc(self):
        """PT-62: build_inst() sets fd_inst_pred_pc (Section 2.5)."""
        pt = make_per_thread_fetch()
        inst = pt.build_inst(pc=0x1000, next_pc=0x1004)
        assert inst.fd_inst_pred_pc == 0x1004

    def test_pt63_build_inst_sets_tid(self):
        """PT-63: build_inst() sets fd_inst_tid (Section 2.5)."""
        pt = make_per_thread_fetch(cfg_tid=2)
        inst = pt.build_inst(pc=0x1000, next_pc=0x1004)
        assert inst.fd_inst_tid == 2

    def test_pt64_build_inst_pushes_to_queue(self):
        """PT-64: build_inst() pushes to fetchQueue (Section 2.5 step 6)."""
        pt = make_per_thread_fetch()
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.sim_tick()  # Commit next-cycle queue to current state
        assert pt.get_fetch_queue_size() == 1

    def test_pt65_build_inst_with_fault(self):
        """PT-65: build_inst() with fault sets fd_inst_fault (Section 2.13)."""
        pt = make_per_thread_fetch()
        inst = pt.build_inst(pc=0x1000, next_pc=0x1004, fault=42)
        assert inst.fd_inst_fault == 42

    def test_pt66_drain_fetch_queue_empty(self):
        """PT-66: drain_fetch_queue() on empty queue returns empty list."""
        pt = make_per_thread_fetch()
        result = pt.drain_fetch_queue(4)
        assert result == []

    def test_pt67_drain_fetch_queue_partial(self):
        """PT-67: drain_fetch_queue() drains up to n instructions."""
        pt = make_per_thread_fetch()
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.build_inst(pc=0x1004, next_pc=0x1008)
        pt.build_inst(pc=0x1008, next_pc=0x100C)
        pt.sim_tick()  # Commit next-cycle queue to current state
        result = pt.drain_fetch_queue(2)
        assert len(result) == 2
        assert pt.get_fetch_queue_size() == 1

    def test_pt68_drain_fetch_queue_full(self):
        """PT-68: drain_fetch_queue() drains all if n > queue size."""
        pt = make_per_thread_fetch()
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.build_inst(pc=0x1004, next_pc=0x1008)
        pt.sim_tick()  # Commit next-cycle queue to current state
        result = pt.drain_fetch_queue(10)
        assert len(result) == 2
        assert pt.get_fetch_queue_size() == 0

    def test_pt69_drain_preserves_order(self):
        """PT-69: drain_fetch_queue() preserves FIFO order."""
        pt = make_per_thread_fetch()
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.build_inst(pc=0x1004, next_pc=0x1008)
        pt.sim_tick()  # Commit next-cycle queue to current state
        result = pt.drain_fetch_queue(2)
        assert result[0].fd_inst_pc == 0x1000
        assert result[1].fd_inst_pc == 0x1004


# ======================================================================
# PT-70: is_drained()
# ======================================================================


class TestIsDrained:
    """PT-70 through PT-75: is_drained() tests (Section 2.9)."""

    def test_pt70_drained_initially(self):
        """PT-70: Thread is drained after reset (empty queue, no pending)."""
        pt = make_per_thread_fetch()
        assert pt.is_drained() is True

    def test_pt71_not_drained_with_queue(self):
        """PT-71: Not drained when fetchQueue has entries."""
        pt = make_per_thread_fetch()
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.sim_tick()
        assert pt.is_drained() is False

    def test_pt72_not_drained_with_fault_pending(self):
        """PT-72: Not drained when fault is pending (Section 2.3)."""
        pt = make_per_thread_fetch()
        pt._pending_fault_pending_valid = True
        assert pt.is_drained() is False

    # REMOVED: PT-73 not_drained_with_cache_blocked — _cache_blocked removed
    # (I-cache retry handling now external to Fetch)

    # REMOVED: PT-74 not_drained_with_outstanding_request — _mem_req_id removed
    # (replaced by I-cache linked buffer txn_id system)


# ======================================================================
# PT-80: wake_from_quiesce()
# ======================================================================


class TestWakeFromQuiesce:
    """PT-80 through PT-85: wake_from_quiesce() tests (Section 7.10)."""

    def test_pt80_wake_sets_running(self):
        """PT-80: wake_from_quiesce() sets status to Running (Section 7.10)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.QuiescePending
        pt.wake_from_quiesce()
        assert pt.get_status() == FetchStatus.Running

    def test_pt81_wake_updates_pending_status(self):
        """PT-81: wake_from_quiesce() also updates _pending_status."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.QuiescePending
        pt.wake_from_quiesce()
        assert pt._pending_status == FetchStatus.Running


# ======================================================================
# PT-90: Setter methods
# ======================================================================


class TestSetters:
    """PT-90 through PT-95: Setter method tests."""

    def test_pt90_set_interrupt_pending(self):
        """PT-90: set_interrupt_pending() sets the flag (Section 2.11).

        CL discipline: set_interrupt_pending() writes _pending_interrupt_pending
        (callee writes pending_, @update_ff commits to _state_). Same-cycle
        readers must check _pending_*, not _state_*.
        """
        pt = make_per_thread_fetch()
        pt.set_interrupt_pending(True)
        assert pt._pending_interrupt_pending is True
        pt.set_interrupt_pending(False)
        assert pt._pending_interrupt_pending is False

    def test_pt91_set_trap_pending(self):
        """PT-91: set_trap_pending() sets the flag (Section 2.11).

        CL discipline: set_trap_pending() writes _pending_trap_pending
        (callee writes pending_, @update_ff commits to _state_). Same-cycle
        readers must check _pending_*, not _state_*.
        """
        pt = make_per_thread_fetch()
        pt.set_trap_pending(True)
        assert pt._pending_trap_pending is True
        pt.set_trap_pending(False)
        assert pt._pending_trap_pending is False


# ======================================================================
# PT-100: tick() basic behavior
# ======================================================================


class TestTickBasic:
    """PT-100 through PT-120: tick() basic behavior tests."""

    def test_pt100_tick_idle_no_op(self):
        """PT-100: tick() on Idle thread returns no changes (Section 2.8)."""
        pt = make_per_thread_fetch()
        # _pending_status is Idle after sim_reset
        req = make_per_thread_tick_req()
        resp = pt.tick(req)
        assert resp is not None
        assert resp.pt_new_fetch_status == FetchStatus.Idle

    # REMOVED: PT-101 tick_running_with_buffer_miss — tested ITLB request
    # behavior; ITLB handling moved to I-cache

    def test_pt102_tick_running_with_valid_buffer(self):
        """PT-102: tick() on Running with a filled `_AB0` extracts instructions.

        Restated for ADR-0052 D13 ruling 1: the covering fetch target is no
        longer handed over on the tick request (those `pt_ftq_*` HEAD fields are
        deleted); `_ensure_ab0` settles on `_AB0`'s own stamp, so the fixture
        stages the target it wants assembled and sends a request carrying no
        cursor — which also leaves the requester nothing to ask for.
        """
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        # D16: the assembly stands on the staged window's first granule.
        pt._pending_ptr = 0
        _park(pt, 0x1000, 0x1020)
        resp = pt.tick(make_per_thread_tick_req())
        # Should extract instructions
        assert resp.pt_new_fetch_status == FetchStatus.Running
        assert resp.pt_new_num_inst > 0
        assert resp.pt_activity is True

    def test_pt103_tick_icache_access_complete(self):
        """PT-103: IcacheAccessComplete transitions to Running (FETCH-N1).

        The transition is written in `_fetch` before any stage is consulted, so
        no target has to be staged for it: ADR-0052 D13/D14 removed the
        head-valid gate that used to decide whether `_fetch` ran at all, and a
        cycle that cannot assemble simply does not assemble.
        """
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.IcacheAccessComplete
        # D16: the assembly stands on the staged window's first granule.
        pt._pending_ptr = 0
        resp = pt.tick(make_per_thread_tick_req())
        # FETCH-N1: IcacheAccessComplete resolves to Running at next cycle
        assert resp.pt_new_fetch_status == FetchStatus.Running

    def test_pt104_tick_squashing_no_fetch(self):
        """PT-104: tick() on Squashing thread does not fetch."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Squashing
        pt._pending_status = FetchStatus.Squashing
        pt._pending_ptr = 8  # D16: a seated assembly position
        req = make_per_thread_tick_req()
        resp = pt.tick(req)
        # No instructions fetched
        assert resp.pt_new_num_inst == 0

    # REMOVED: PT-105 tick_itlb_wait_no_fetch — FetchStatus.ItlbWait removed
    # (ITLB handling moved to I-cache)

    # test_pt106_tick_drain_stall_blocks REMOVED 2026-10-01: the Priority-5
    # drain-stall branch was deleted with the dead IEW drain FSM.

# ======================================================================
# PT-110: _check_signals_and_update() priority chain
# ======================================================================


class TestCheckSignalsPriority:
    """PT-110 through PT-130: Signal processing priority tests."""

    def test_pt110_trap_pending_overrides_running(self):
        """PT-110: trap_pending sets TrapPending status (P3)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt._pending_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        pt._state_trap_pending = True
        req = make_per_thread_tick_req()
        resp = pt._tick_dispatch(req)
        assert resp.pt_new_fetch_status == FetchStatus.TrapPending

    # REMOVED: PT-111 drain_stall_does_not_block_wait_states — tested
    # IcacheWaitResponse behavior; FetchStatus.IcacheWaitResponse removed
    # (I-cache wait handling now external to Fetch)

    def test_pt112_squashing_to_running(self):
        """PT-112: Squashing -> Running when no stall (P6).

        Restated for ADR-0052 D9.4: the pin used to allow `FtqWait` as the
        target of the transition, because a second recovery arm (Priority 7)
        parked a thread that had no head.  Both are deleted — P6 is the only
        arm that resolves `Squashing`, so the assertion is now exact.
        """
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Squashing
        pt._pending_ptr = 8  # D16: a seated assembly position
        req = make_per_thread_tick_req()
        resp = pt._tick_dispatch(req)
        assert resp.pt_new_fetch_status == FetchStatus.Running

    # REMOVED: PT-113 blocked_to_running — FetchStatus.Blocked removed
    # (drain stall now transitions to Idle instead of Blocked)


# ======================================================================
# PT-120: latch_state()
# ======================================================================


class TestLatchState:
    """PT-120 through PT-125: latch_state() tests."""

    def test_pt120_latch_status(self):
        """PT-120: latch_state() latches _pending_status to _status."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Idle
        pt._pending_status = FetchStatus.Running
        pt.sim_tick()
        assert pt.get_status() == FetchStatus.Running

    def test_pt121_latch_pointer(self):
        """PT-121 restated for ADR-0052 D16: the edge commits _pending_ptr to _state_ptr.

        The assembly PC this pin used to latch is deleted; what the clock edge owns now is
        the POINTER, and the address `get_pc()` answers with is a view of it against the
        stage the pointer names.
        """
        pt = make_per_thread_fetch()
        _park(pt, 0x1000, 0x1020)
        pt._pending_ptr = 5
        pt.sim_tick()
        assert pt._state_ptr == 5
        assert pt.get_pc() == 0x100A

    def test_pt122_fetch_offset_is_a_view(self):
        """PT-122 restated for ADR-0052 D16: the offset is not latched state at all.

        `_state_fetch_offset` is deleted (it was write-only); what a reader sees is
        `2 * (pointer % granules)` of the stage the pointer names, so the edge latches
        only the pointer and the offset follows it.
        """
        pt = make_per_thread_fetch()
        _park(pt, 0x1000, 0x1020)
        pt._pending_ptr = 4
        assert pt.get_fetch_offset() == 8
        pt.sim_tick()
        assert pt._state_ptr == 4
        assert pt.get_fetch_offset() == 8

    def test_pt123_latch_buffer_valid(self):
        """PT-123: the edge commits `_pending_fetch_buf_valid` into `_state_*`.

        ADR-0052 D14 rule 1: the slots are the fixed-role pair `_AB0`/`_AB1`, so
        the pin names `_AB0` instead of reading a rotating "active" index that no
        longer exists, and it reads the REGISTERED copy — the getter answers from
        the same-cycle working copy, which would make the pin vacuous.
        """
        pt = make_per_thread_fetch()
        pt._state_fetch_buf_valid[_AB0] = False
        pt._pending_fetch_buf_valid[_AB0] = True
        pt.sim_tick()
        assert pt._state_fetch_buf_valid[_AB0] is True, (
            "the edge did not commit the slot's valid bit"
        )
        assert pt.get_fetch_buffer_valid() is True

    # REMOVED: PT-124 latch_cache_blocked — _pending_cache_blocked removed
    # (cache_blocked concept removed; I-cache retry handled by linked buffer)


# ======================================================================
# PT-130: apply_tick_resp()
# ======================================================================


# REMOVED: TestApplyTickResp class (PT-130 through PT-135)
# — apply_tick_resp() removed; state commits handled by @update_ff.


# ======================================================================
# PT-140: Internal helper methods
# ======================================================================


class TestInternalHelpers:
    """PT-140 through PT-145: Internal helper method tests."""

    def test_pt140_align_to_buffer(self):
        """PT-140: _align_to_buffer() aligns PC to the FETCH WINDOW.

        ADR-0052 D1/D7: the buffer boundary is the window boundary, not the cache
        line's. The line survives in this component only as the raise that a window
        must fit inside one.
        """
        from o3.params import O3Params as P

        w = P.FtSize
        pt = make_per_thread_fetch(cfg_cache_blk_size=64)
        assert pt._align_to_buffer(0x1000) == 0x1000
        assert pt._align_to_buffer(0x1000 + w - 1) == 0x1000
        assert pt._align_to_buffer(0x1000 + w) == 0x1000 + w
        assert pt._align_to_buffer(0x1000 + 2 * w) == 0x1000 + 2 * w

    def test_pt141_buffer_hit_valid(self):
        """PT-141: `_buffer_hit()` answers from `_AB0`, the assembly's own slot.

        ADR-0052 D14 rule 1: the rotating "active" index is gone — `_buffer_hit`
        reads the fixed slot `_AB0` (the target being assembled) and the
        `_pending_*` working copy, so the fixture pokes exactly those.
        """
        pt = make_per_thread_fetch(cfg_cache_blk_size=64)
        pt._pending_fetch_buf_valid[_AB0] = True
        from o3.params import O3Params as P

        pt._pending_fetch_buf_pc[_AB0] = 0x1000
        assert pt._buffer_hit(0x1000) is True
        assert pt._buffer_hit(0x1010) is True
        # The last byte of the window is in range; the first byte past it is the
        # SUCCESSOR window's, and a window-sized buffer cannot answer for it.
        assert pt._buffer_hit(0x1000 + P.FtSize - 1) is True
        assert pt._buffer_hit(0x1000 + P.FtSize) is False

    def test_pt142_buffer_hit_invalid(self):
        """PT-142: `_buffer_hit()` is False when `_AB0` is `E` (no valid slot)."""
        pt = make_per_thread_fetch(cfg_cache_blk_size=64)
        pt._pending_fetch_buf_valid[_AB0] = False
        assert pt._buffer_hit(0x1000) is False

    def test_pt143_buffer_hit_miss(self):
        """PT-143: `_buffer_hit()` is False for a PC outside `_AB0`'s window."""
        pt = make_per_thread_fetch(cfg_cache_blk_size=64)
        pt._pending_fetch_buf_valid[_AB0] = True
        pt._pending_fetch_buf_pc[_AB0] = 0x1000
        assert pt._buffer_hit(0x0FC0) is False
        assert pt._buffer_hit(0x1040) is False
        # The window itself does hit, so the two refusals above are the range
        # and not an unset valid bit.
        assert pt._buffer_hit(0x1000) is True

    def test_pt144_num_insts_derived(self):
        """PT-144: _num_insts is derived from fetch_buffer_size / inst_size."""
        pt = make_per_thread_fetch(cfg_fetch_buffer_size=16, cfg_inst_size=4)
        assert pt._cfg_num_insts == 4
        pt2 = make_per_thread_fetch(cfg_fetch_buffer_size=64, cfg_inst_size=4)
        assert pt2._cfg_num_insts == 16


# ======================================================================
# PT-150: _process_cache_completion()
# REMOVED: PT-150 through PT-152 — tested _process_cache_completion() with
# IcacheWaitResponse status; FetchStatus.IcacheWaitResponse removed.
# I-cache response handling now uses linked buffer txn_id system.
# ======================================================================

# REMOVED: TestProcessCacheCompletion class (PT-150 through PT-155)
# — FetchStatus.IcacheWaitResponse removed; _process_cache_completion()
# now uses I-cache linked buffer txn_id system instead of status-based checks.

# REMOVED: PT-150 stale_response_discarded — used IcacheWaitResponse status
# REMOVED: PT-151 valid_response_fills_buffer — used IcacheWaitResponse status
# REMOVED: PT-152 nack_sets_cache_blocked — used IcacheWaitResponse and
#   _pending_cache_blocked; both removed


# ======================================================================
# PT-160: _pipeline_icache_accesses()
# REMOVED: PT-160 through PT-165 — tested pipelined I-cache access
# suppression in ItlbWait/IcacheWaitResponse states; those states removed.
# ITLB handling moved to I-cache.
# ======================================================================

# REMOVED: TestPipelineIcacheAccesses class (PT-160 through PT-165)
# — FetchStatus.ItlbWait and IcacheWaitResponse removed;
# ITLB handling moved to I-cache.


# ======================================================================
# PT-200: Squash handling
# ======================================================================


class TestSquashHandling:
    """PT-200 through PT-220: Squash handling tests (Section 2.11)."""

    # REMOVED: PT-200 squash_clears_itlb_req_pc — _itlb_req_pc removed
    # (ITLB handling moved to I-cache)

    def test_pt201_squash_clears_fault_pending(self):
        """PT-201: After do_squash(), fault_pending_valid should be False."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt._state_fault_pending_valid = True
        pt._state_fault_pending_data = 42
        pt.do_squash(0x2000)
        assert pt.get_fault_pending_valid() is False

    # REMOVED: PT-202 squash_from_itlb_wait — FetchStatus.ItlbWait removed
    # (ITLB handling moved to I-cache)

    # REMOVED: PT-203 squash_from_icache_wait — FetchStatus.IcacheWaitResponse
    # removed (I-cache wait handling now external to Fetch)

    def test_pt204_trap_pending_in_tick(self):
        """PT-204: When _trap_pending is True, tick() transitions to TrapPending (Priority 3)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt._pending_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        pt._state_trap_pending = True
        req = make_per_thread_tick_req()
        resp = pt._tick_dispatch(req)
        assert resp.pt_new_fetch_status == FetchStatus.TrapPending

    def test_pt205_trap_pending_cleared_after_tick(self):
        """PT-205: After tick() processes trap_pending, _trap_pending is cleared.

        CL discipline: _check_signals_and_update clears _pending_trap_pending
        (not _state_trap_pending). @update_ff commits the clear to _state_*
        on the next sim_tick. Same-cycle readers must check _pending_*.
        """
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt._pending_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        pt._state_trap_pending = True
        req = make_per_thread_tick_req()
        pt._tick_dispatch(req)
        assert pt._pending_trap_pending is False

    def test_pt206_interrupt_pending_blocks_fetch(self):
        """PT-206: When _interrupt_pending is True and not delayed_commit, fetch transitions to TrapPending."""
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        # D16: the assembly stands on the staged window's first granule.
        pt._pending_ptr = 0
        pt._state_interrupt_pending = True
        pt._pending_delayed_commit = False
        # The interrupt check lives in `_fetch`, ahead of `_ensure_ab0`, so no
        # staged target is needed to reach it (ADR-0052 D13 deleted the head gate
        # that used to decide whether `_fetch` ran at all).
        resp = pt.tick(make_per_thread_tick_req())
        assert resp.pt_new_fetch_status == FetchStatus.TrapPending

    def test_pt207_interrupt_with_delayed_commit(self):
        """PT-207: When _interrupt_pending is True but delayed_commit is True, fetch continues."""
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        # D16: the assembly stands on the staged window's first granule.
        pt._pending_ptr = 0
        pt._state_interrupt_pending = True
        pt._pending_delayed_commit = True
        _park(pt, 0x1000, 0x1020)
        resp = pt.tick(make_per_thread_tick_req())
        # Should NOT transition to TrapPending
        assert resp.pt_new_fetch_status != FetchStatus.TrapPending

    # REMOVED: PT-208 fault_deferral_with_delayed_commit — tested ITLB fault
    # deferral via _finish_translation(); ITLB handling moved to I-cache

    # REMOVED: PT-209 fault_without_delayed_commit — tested ITLB fault
    # immediate handling via _finish_translation(); ITLB handling moved to I-cache

    # REMOVED: PT-210 squashing_to_ftq_wait — ADR-0052 D9.4 deleted Priority 7,
    # the Squashing -> FtqWait recovery arm, together with the state itself; the
    # only arm that resolves Squashing is Priority 6 (pinned by PT-112 above).

    # REMOVED: PT-211 blocked_to_ftq_wait — FetchStatus.Blocked removed
    # (drain stall now transitions to Idle instead of Blocked)

    def test_pt212_squashing_delayed_commit_cleared(self):
        """PT-212: When Squashing -> Running, delayed_commit is cleared."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Squashing
        pt._pending_ptr = 8  # D16: a seated assembly position
        pt._pending_delayed_commit = True
        # Add an instruction to make fetch_queue non-empty so it goes
        # to Running instead of FtqWait
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        req = make_per_thread_tick_req(
            pt_stalls_decode=False,
        )
        resp = pt._tick_dispatch(req)
        assert resp.pt_new_delayed_commit is False


# ======================================================================
# PT-230: _finish_translation()
# REMOVED: PT-230 through PT-245 — _finish_translation() removed.
# ITLB handling moved to I-cache.
# ======================================================================

# REMOVED: TestFinishTranslation class (PT-230 through PT-245)
# — _finish_translation() removed; ITLB handling moved to I-cache.
# REMOVED: PT-230 stale_itlb_response_discarded
# REMOVED: PT-231 stale_itlb_response_pc_mismatch
# REMOVED: PT-232 itlb_fault_deferred
# REMOVED: PT-233 itlb_fault_immediate
# REMOVED: PT-234 itlb_success_issues_icache_req
# REMOVED: PT-235 itlb_success_sets_paddr


# ======================================================================
# PT-250: _process_cache_completion() additional
# REMOVED: PT-250 through PT-252 — tested _process_cache_completion() with
# IcacheWaitResponse status; FetchStatus.IcacheWaitResponse removed.
# ======================================================================

# REMOVED: TestProcessCacheCompletionAdditional class (PT-250 through PT-260)
# — FetchStatus.IcacheWaitResponse removed; _process_cache_completion()
# now uses I-cache linked buffer txn_id system.


# ======================================================================
# PT-270: IcacheWaitRetry state
# REMOVED: PT-270 through PT-275 — FetchStatus.IcacheWaitRetry removed.
# I-cache retry handling now external to Fetch.
# ======================================================================

# REMOVED: TestIcacheWaitRetry class (PT-270 through PT-275)
# — FetchStatus.IcacheWaitRetry and _cache_blocked removed;
# I-cache retry handling now external to Fetch.


# ======================================================================
# PT-280: NoGoodAddr and QuiescePending states
# ======================================================================


class TestNoGoodAddrAndQuiesce:
    """PT-280 through PT-285: NoGoodAddr and QuiescePending state tests."""

    def test_pt280_no_good_addr_no_fetch(self):
        """PT-280: tick() in NoGoodAddr does not fetch."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.NoGoodAddr
        pt._pending_status = FetchStatus.NoGoodAddr
        pt._pending_ptr = 8  # D16: a seated assembly position
        req = make_per_thread_tick_req()
        resp = pt.tick(req)
        assert resp.pt_new_num_inst == 0

    def test_pt281_quiesce_pending_no_fetch(self):
        """PT-281: tick() in QuiescePending does not fetch."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.QuiescePending
        pt._pending_status = FetchStatus.QuiescePending
        pt._pending_ptr = 8  # D16: a seated assembly position
        req = make_per_thread_tick_req()
        resp = pt.tick(req)
        assert resp.pt_new_num_inst == 0

    def test_pt282_no_good_addr_exits_on_squash(self):
        """PT-282: NoGoodAddr can only exit via squash (do_squash transitions to Squashing)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.NoGoodAddr
        pt._pending_ptr = 8  # D16: a seated assembly position
        pt.do_squash(0x2000)
        assert pt.get_status() == FetchStatus.Squashing


# ======================================================================
# PT-290: predictedBranch
# ======================================================================


class TestPredictedBranch:
    """PT-290 through PT-295: predictedBranch tests (Section 2.4)."""

    def test_pt290_predicted_branch_stops_fetch(self):
        """PT-290: When _predicted_branch is True, fetch loop stops after current instruction.

        Restated for ADR-0052 D13 ruling 1: the walk needs the target it is
        assembling to come from `_AB0`'s stamp, not from the tick request's head
        fields, so the fixture fills the slot (`_park`) and sends a request with
        no cursor.  The stop-and-jump is untouched: `pred_target` is 0 in the
        stamp, so the single instruction here stops on `predictedBranch`, not on
        the terminal.
        """
        pt = make_per_thread_fetch(cfg_fetch_width=8)
        pt._pending_status = FetchStatus.Running
        # D16: the assembly stands on the staged window's first granule.
        pt._pending_ptr = 0
        _park(pt, 0x1000, 0x1020)
        pt._pending_predicted_branch = True
        resp = pt.tick(make_per_thread_tick_req())
        # Should fetch exactly 1 instruction then stop
        assert resp.pt_new_fetch_status == FetchStatus.Running
        assert resp.pt_new_num_inst == 1

    def test_pt291_predicted_branch_cleared_after(self):
        """PT-291: After predicted branch stops fetch, _pending_predicted_branch is False."""
        pt = make_per_thread_fetch(cfg_fetch_width=8)
        pt._pending_status = FetchStatus.Running
        # D16: the assembly stands on the staged window's first granule.
        pt._pending_ptr = 0
        _park(pt, 0x1000, 0x1020)
        pt._pending_predicted_branch = True
        pt.tick(make_per_thread_tick_req())
        assert pt._pending_predicted_branch is False


# ======================================================================
# PT-300/PT-310: ADR-0052 D13 item 6 deleted the pop's failure vocabulary
# ======================================================================


class TestPopHasNoFailureVocabulary:
    """The pop's refusal and the clear that armed it are both gone.

    PT-300/PT-301 pinned `PopHeadResp.fail_reason`'s width and PT-310..315
    pinned the `pt_ftq_clear_head_history` signal that delta section 5.3 /
    F-30 required to fire in the same cycle as a pop.  Both existed to serve
    the one refusal a pop could make -- on the head's `bpu_history_valid`
    bit -- and that refusal was unreachable: the bit was set by every insert
    and only the paired clear could drop it.  ADR-0052 D13 deletes the bit,
    the clear and the response type together, so what is left to pin is the
    absence.
    """

    def test_pt300_pop_head_response_type_is_gone(self):
        import o3.interfaces.ftq_pop_head_ifc as mod

        assert not hasattr(mod, "PopHeadResp"), (
            "D13 made the pop unconditional, so a response type has nothing "
            "left to report"
        )
        assert hasattr(mod, "PopHeadReq")

    def test_pt310_tick_resp_has_no_clear_head_history(self):
        from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickResp

        resp = PerThreadFetchTickResp()
        assert not hasattr(resp, "pt_ftq_clear_head_history"), (
            "the clear was the pop's arming half; with the refusal deleted it "
            "must not come back to chase a row-attribution bug"
        )


# ======================================================================
# PT-320: Spec change 5 — fd_inst_is_branch from Fetch
# ======================================================================


class TestIsBranchFromFetch:
    """PT-320 through PT-325: fd_inst_is_branch is set by Fetch (Change 5)."""

    def test_pt320_ft_level_branch_fact_rides_the_stage_stamp(self):
        """PT-320: the FT-level facts on a DynInst come from the stage it assembled.

        Restated for ADR-0052 D13 ruling 1 (the head copy, and the
        `pt_ftq_head_valid`/`pt_ftq_predicted_taken` fields that fed it, are
        deleted) onto D13 ruling 4, which is the law today: the row and the
        FT-level prediction on an assembled instruction are the ones the target
        was REQUESTED with, carried into `_AB0` together with its bytes by the
        fill.  So the fixture stamps the slot and the pin names what actually
        reaches the DynInst: `fd_inst_ftq_is_branch` (the FT's own branch-ness,
        which survives mark ①'s deletion) and the exit-scoped prediction pair.
        """
        pt = make_per_thread_fetch(cfg_fetch_width=8)
        pt._pending_status = FetchStatus.Running
        # D16: the assembly stands on the staged window's first granule.
        pt._pending_ptr = 0
        # 0x1000 is a BEQ so the FT-level prediction rides the instruction that
        # IS its terminal (no control miss), and the FT is exactly that one
        # granule: [0x1000, 0x1004).
        _park(
            pt,
            0x1000,
            0x1004,
            data=(_NOP_WINDOW & ~0xFFFFFFFF) | 0x00000463,
            is_branch=True,
            taken=True,
            target=0x2000,
        )
        pt.tick(make_per_thread_tick_req())
        insts = pt.drain_fetch_queue(16)
        assert [i.fd_inst_pc for i in insts] == [0x1000], (
            f"the terminal was not the single instruction emitted: {[hex(i.fd_inst_pc) for i in insts]}"
        )
        inst = insts[0]
        assert inst.fd_inst_ftq_is_branch is True, (
            "the FT's branch-ness did not travel with the stage's stamp"
        )
        assert inst.fd_inst_pred_taken is True
        assert inst.fd_inst_pred_pc == 0x2000, (
            "the prediction PAIR that steered fetch is the stamp's, not a "
            "fall-through invented downstream"
        )
        assert inst.fd_inst_bb_idx == 1, (
            "D13 ruling 4: the row is the request-time row of the target that "
            "was asked for"
        )

    def test_pt321_is_branch_default_false_without_ftq(self):
        """PT-321: Without FTQ head, fd_inst_is_branch defaults to False in build_inst."""
        pt = make_per_thread_fetch()
        inst = pt.build_inst(pc=0x1000, next_pc=0x1004)
        # Without FTQ head info, is_branch should be False
        assert inst.fd_inst_is_branch is False


class TestDecodeErrorHandling:
    """PTF-1: TypeError from pyisa decoder must NOT be silently swallowed.

    Hard constraint (project_memory): "Error handling must not silently
    swallow TypeErrors via try/except blocks". The current `except Exception`
    in build_inst() catches ALL exceptions including TypeError, masking
    decoder bugs. It should only catch expected decode-failure exceptions
    (e.g., KeyError, ValueError, AttributeError), letting TypeError propagate.
    """

    def test_typeerror_from_decoder_propagates(self, monkeypatch):
        """PTF-1 RED: TypeError in decode_opClass must propagate, not be swallowed."""
        import o3.per_thread_fetch_cl as pt_module

        def _raise_typeerror(_machInst):
            raise TypeError("simulated decoder bug — wrong argument type")

        monkeypatch.setattr(pt_module, "decode_opClass", _raise_typeerror)
        pt = make_per_thread_fetch()
        with pytest.raises(TypeError, match="simulated decoder bug"):
            pt.build_inst(pc=0x1000, next_pc=0x1004, machInst=0x1234)

    def test_keyerror_from_decoder_does_not_propagate(self, monkeypatch):
        """PTF-1: KeyError (expected decode failure) should be handled gracefully.

        The narrowed except clause should still catch expected decode-failure
        exceptions (KeyError, ValueError, AttributeError) so that a malformed
        instruction doesn't crash the pipeline — fields stay at defaults.
        """
        import o3.per_thread_fetch_cl as pt_module

        def _raise_keyerror(_machInst):
            raise KeyError("unknown opcode")

        monkeypatch.setattr(pt_module, "decode_opClass", _raise_keyerror)
        pt = make_per_thread_fetch()
        # Should NOT raise — KeyError is an expected decode failure
        inst = pt.build_inst(pc=0x1000, next_pc=0x1004, machInst=0x1234)
        assert isinstance(inst, DynInstFetchDecode)
        # Fields should be at defaults (decode failed gracefully)
        assert inst.fd_inst_num_srcs == 0
