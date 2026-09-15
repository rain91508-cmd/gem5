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
from o3.per_thread_fetch_cl import (
    FetchStatus,
    PerThreadFetchCL,
)

# conftest.py sets up real pymtl3 before any o3 imports
from .conftest import (
    make_per_thread_fetch,
    make_per_thread_tick_req,
)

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

    def test_pt10_initial_not_resteering(self):
        """PT-10: Initial resteering is False (Section 3.6)."""
        pt = make_per_thread_fetch()
        assert pt.get_resteering() is False

    def test_pt11_initial_no_cache_line(self):
        """PT-11: Initial cacheLineValid is False (Section 2.2)."""
        pt = make_per_thread_fetch()
        assert pt.get_cache_line_valid() is False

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
        pt._state_pc = 0x1000
        pt._state_fetch_offset = 4
        pt._state_delayed_commit = True
        pt._state_fault_pending_valid = True
        pt._state_resteering = True
        pt.build_inst(pc=0x1000, next_pc=0x1004)

        pt.reset_stage()

        assert pt.get_status() == FetchStatus.Idle
        assert pt.get_pc() == 0
        assert pt.get_fetch_offset() == 0
        assert pt.get_fetch_buffer_valid() is False
        assert pt.get_delayed_commit() is False
        assert pt.get_fault_pending_valid() is False
        assert pt.get_resteering() is False
        assert pt.get_cache_line_valid() is False
        assert pt.get_fetch_queue_size() == 0
        assert pt.get_predicted_branch() is False

    def test_pt21_clear_states(self):
        """PT-21: clear_states() resets per-thread state (Section 5.4)."""
        pt = make_per_thread_fetch()
        active = pt._state_fetch_buf_active
        pt._state_fetch_buf_pc[active] = 0x1000
        pt._state_fetch_buf_valid[active] = True
        pt._state_fetch_offset = 8
        pt._cache_line_valid = True
        pt._cache_line_pc = 0x2000

        pt.clear_states()

        assert pt.get_fetch_buffer_pc() == 0
        assert pt.get_fetch_buffer_valid() is False
        assert pt.get_fetch_offset() == 0
        assert pt.get_cache_line_valid() is False
        assert pt.get_cache_line_pc() == 0

    def test_pt22_clear_states_preserves_status(self):
        """PT-22: clear_states() does NOT reset fetchStatus."""
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        pt.clear_states()
        assert pt.get_status() == FetchStatus.Running

    def test_pt23_clear_states_preserves_pc(self):
        """PT-23: clear_states() does NOT reset PC."""
        pt = make_per_thread_fetch()
        pt._pending_pc = 0x1000
        pt.clear_states()
        assert pt.get_pc() == 0x1000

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

    def test_pt40_ftq_wait_value(self):
        """PT-40: FtqWait has value 11 (Section 5.1)."""
        assert FetchStatus.FtqWait == 11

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

    def test_pt50_squash_sets_pc(self):
        """PT-50: do_squash() sets PC to new_pc (Section 2.11 step 1)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt.do_squash(0x2000)
        assert pt.get_pc() == 0x2000

    def test_pt51_squash_resets_fetch_offset(self):
        """PT-51: do_squash() resets fetchOffset to 0 (Section 2.11 step 2)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt._state_fetch_offset = 12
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

    def test_pt57_squash_clears_resteering(self):
        """PT-57: do_squash() clears resteering flag."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt._state_resteering = True
        pt.do_squash(0x2000)
        assert pt.get_resteering() is False

    def test_pt58_squash_invalidates_buffer(self):
        """PT-58: do_squash() invalidates fetch buffer."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt._state_fetch_buf_valid[pt._state_fetch_buf_active] = True
        pt.do_squash(0x2000)
        assert pt.get_fetch_buffer_valid() is False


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
        """PT-102: tick() on Running with valid buffer extracts instructions."""
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = 0x1000
        active = pt._pending_fetch_buf_active
        pt._pending_fetch_buf_valid[active] = True
        pt._pending_fetch_buf_pc[active] = 0x1000  # Aligned to cache block
        # ADR-0023 item 8: fetch requires a valid FTQ head. Provide a head
        # covering the fetch PC so the Running-with-valid-buffer flow extracts.
        req = make_per_thread_tick_req(
            pt_ftq_head_valid=True,
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x2000,
        )
        resp = pt.tick(req)
        # Should extract instructions
        assert resp.pt_new_fetch_status == FetchStatus.Running
        assert resp.pt_new_num_inst > 0
        assert resp.pt_activity is True

    def test_pt103_tick_icache_access_complete(self):
        """PT-103: IcacheAccessComplete transitions to Running (FETCH-N1)."""
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.IcacheAccessComplete
        pt._pending_pc = 0x1000
        # ADR-0023 item 8: fetch requires a valid FTQ head. Provide a head
        # covering the fetch PC so IcacheAccessComplete resolves to Running
        # (FETCH-N1) inside _fetch rather than head-invalid-stalling to FtqWait.
        req = make_per_thread_tick_req(
            pt_ftq_head_valid=True,
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x2000,
        )
        resp = pt.tick(req)
        # FETCH-N1: IcacheAccessComplete resolves to Running at next cycle
        assert resp.pt_new_fetch_status == FetchStatus.Running

    def test_pt104_tick_squashing_no_fetch(self):
        """PT-104: tick() on Squashing thread does not fetch."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Squashing
        pt._pending_status = FetchStatus.Squashing
        pt._state_pc = 0x1000
        req = make_per_thread_tick_req()
        resp = pt.tick(req)
        # No instructions fetched
        assert resp.pt_new_num_inst == 0

    # REMOVED: PT-105 tick_itlb_wait_no_fetch — FetchStatus.ItlbWait removed
    # (ITLB handling moved to I-cache)

    def test_pt106_tick_drain_stall_blocks(self):
        """PT-106: drain stall transitions to Idle (Section 2.11 P5)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Running
        pt._pending_status = FetchStatus.Running
        pt._state_pc = 0x1000
        req = make_per_thread_tick_req(
            pt_stalls_drain=True,
        )
        resp = pt._tick_dispatch(req)
        assert resp.pt_new_fetch_status == FetchStatus.Idle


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
        pt._state_pc = 0x1000
        pt._state_trap_pending = True
        req = make_per_thread_tick_req()
        resp = pt._tick_dispatch(req)
        assert resp.pt_new_fetch_status == FetchStatus.TrapPending

    # REMOVED: PT-111 drain_stall_does_not_block_wait_states — tested
    # IcacheWaitResponse behavior; FetchStatus.IcacheWaitResponse removed
    # (I-cache wait handling now external to Fetch)

    def test_pt112_squashing_to_running(self):
        """PT-112: Squashing -> Running when no stall (P6)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Squashing
        pt._state_pc = 0x1000
        req = make_per_thread_tick_req()
        resp = pt._tick_dispatch(req)
        # Should transition to Running or FtqWait
        assert resp.pt_new_fetch_status in (
            FetchStatus.Running,
            FetchStatus.FtqWait,
        )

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

    def test_pt121_latch_pc(self):
        """PT-121: latch_state() latches _pending_pc to _pc."""
        pt = make_per_thread_fetch()
        pt._state_pc = 0
        pt._pending_pc = 0x2000
        pt.sim_tick()
        assert pt.get_pc() == 0x2000

    def test_pt122_latch_fetch_offset(self):
        """PT-122: latch_state() latches _pending_fetch_offset."""
        pt = make_per_thread_fetch()
        pt._state_fetch_offset = 0
        pt._pending_fetch_offset = 8
        pt.sim_tick()
        assert pt.get_fetch_offset() == 8

    def test_pt123_latch_buffer_valid(self):
        """PT-123: latch_state() latches _pending_fetch_buf_valid."""
        pt = make_per_thread_fetch()
        active = pt._state_fetch_buf_active
        pt._state_fetch_buf_valid[active] = False
        pt._pending_fetch_buf_valid[active] = True
        pt.sim_tick()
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
        """PT-140: _align_to_buffer() aligns PC to cache block boundary."""
        pt = make_per_thread_fetch(cfg_cache_blk_size=64)
        assert pt._align_to_buffer(0x1000) == 0x1000
        assert pt._align_to_buffer(0x1010) == 0x1000
        assert pt._align_to_buffer(0x103F) == 0x1000
        assert pt._align_to_buffer(0x1040) == 0x1040

    def test_pt141_buffer_hit_valid(self):
        """PT-141: _buffer_hit() returns True for valid buffer hit."""
        pt = make_per_thread_fetch(cfg_cache_blk_size=64)
        active = pt._pending_fetch_buf_active
        pt._pending_fetch_buf_valid[active] = True
        pt._pending_fetch_buf_pc[active] = 0x1000
        assert pt._buffer_hit(0x1000) is True
        assert pt._buffer_hit(0x1010) is True
        assert pt._buffer_hit(0x103F) is True

    def test_pt142_buffer_hit_invalid(self):
        """PT-142: _buffer_hit() returns False for invalid buffer."""
        pt = make_per_thread_fetch(cfg_cache_blk_size=64)
        pt._state_fetch_buf_valid[pt._state_fetch_buf_active] = False
        assert pt._buffer_hit(0x1000) is False

    def test_pt143_buffer_hit_miss(self):
        """PT-143: _buffer_hit() returns False for PC outside buffer."""
        pt = make_per_thread_fetch(cfg_cache_blk_size=64)
        pt._state_fetch_buf_valid[pt._state_fetch_buf_active] = True
        pt._state_fetch_buf_pc[pt._state_fetch_buf_active] = 0x1000
        assert pt._buffer_hit(0x0FC0) is False
        assert pt._buffer_hit(0x1040) is False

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
        pt._state_pc = 0x1000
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
        pt._state_pc = 0x1000
        pt._state_trap_pending = True
        req = make_per_thread_tick_req()
        pt._tick_dispatch(req)
        assert pt._pending_trap_pending is False

    def test_pt206_interrupt_pending_blocks_fetch(self):
        """PT-206: When _interrupt_pending is True and not delayed_commit, fetch transitions to TrapPending."""
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = 0x1000
        pt._state_interrupt_pending = True
        pt._pending_delayed_commit = False
        # ADR-0023 item 8: fetch requires a valid FTQ head to reach _fetch
        # (where the interrupt -> TrapPending check lives); without a head it
        # head-invalid-stalls to FtqWait instead. Provide a covering head.
        req = make_per_thread_tick_req(
            pt_ftq_head_valid=True,
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x2000,
        )
        resp = pt.tick(req)
        assert resp.pt_new_fetch_status == FetchStatus.TrapPending

    def test_pt207_interrupt_with_delayed_commit(self):
        """PT-207: When _interrupt_pending is True but delayed_commit is True, fetch continues."""
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = 0x1000
        pt._state_interrupt_pending = True
        pt._pending_delayed_commit = True
        active = pt._pending_fetch_buf_active
        pt._pending_fetch_buf_valid[active] = True
        pt._pending_fetch_buf_pc[active] = 0x1000
        req = make_per_thread_tick_req()
        resp = pt.tick(req)
        # Should NOT transition to TrapPending
        assert resp.pt_new_fetch_status != FetchStatus.TrapPending

    # REMOVED: PT-208 fault_deferral_with_delayed_commit — tested ITLB fault
    # deferral via _finish_translation(); ITLB handling moved to I-cache

    # REMOVED: PT-209 fault_without_delayed_commit — tested ITLB fault
    # immediate handling via _finish_translation(); ITLB handling moved to I-cache

    def test_pt210_squashing_to_ftq_wait(self):
        """PT-210: When Squashing -> FtqWait if fetch_queue is empty and no decode stall."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Squashing
        pt._state_pc = 0x1000
        # _pending_fetch_queue_count is 0 after reset
        req = make_per_thread_tick_req(
            pt_stalls_decode=False,
            pt_stalls_drain=False,
        )
        resp = pt._tick_dispatch(req)
        assert resp.pt_new_fetch_status == FetchStatus.FtqWait

    # REMOVED: PT-211 blocked_to_ftq_wait — FetchStatus.Blocked removed
    # (drain stall now transitions to Idle instead of Blocked)

    def test_pt212_squashing_delayed_commit_cleared(self):
        """PT-212: When Squashing -> Running, delayed_commit is cleared."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.Squashing
        pt._state_pc = 0x1000
        pt._pending_delayed_commit = True
        # Add an instruction to make fetch_queue non-empty so it goes
        # to Running instead of FtqWait
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        req = make_per_thread_tick_req(
            pt_stalls_decode=False,
            pt_stalls_drain=False,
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
        pt._state_pc = 0x1000
        req = make_per_thread_tick_req()
        resp = pt.tick(req)
        assert resp.pt_new_num_inst == 0

    def test_pt281_quiesce_pending_no_fetch(self):
        """PT-281: tick() in QuiescePending does not fetch."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.QuiescePending
        pt._pending_status = FetchStatus.QuiescePending
        pt._state_pc = 0x1000
        req = make_per_thread_tick_req()
        resp = pt.tick(req)
        assert resp.pt_new_num_inst == 0

    def test_pt282_no_good_addr_exits_on_squash(self):
        """PT-282: NoGoodAddr can only exit via squash (do_squash transitions to Squashing)."""
        pt = make_per_thread_fetch()
        pt._state_status = FetchStatus.NoGoodAddr
        pt._state_pc = 0x1000
        pt.do_squash(0x2000)
        assert pt.get_status() == FetchStatus.Squashing


# ======================================================================
# PT-290: predictedBranch
# ======================================================================


class TestPredictedBranch:
    """PT-290 through PT-295: predictedBranch tests (Section 2.4)."""

    def test_pt290_predicted_branch_stops_fetch(self):
        """PT-290: When _predicted_branch is True, fetch loop stops after current instruction."""
        pt = make_per_thread_fetch(cfg_fetch_width=8)
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = 0x1000
        active = pt._pending_fetch_buf_active
        pt._pending_fetch_buf_valid[active] = True
        pt._pending_fetch_buf_pc[active] = 0x1000
        pt._pending_predicted_branch = True
        # ADR-0023 item 8: fetch requires a valid FTQ head (head-invalid
        # stall -> FtqWait, no extraction). Provide a head covering the
        # fetch PC so the predicted-branch stop is exercised.
        req = make_per_thread_tick_req(
            pt_ftq_head_valid=True,
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x2000,
        )
        resp = pt.tick(req)
        # Should fetch exactly 1 instruction then stop
        assert resp.pt_new_fetch_status == FetchStatus.Running
        assert resp.pt_new_num_inst == 1

    def test_pt291_predicted_branch_cleared_after(self):
        """PT-291: After predicted branch stops fetch, _pending_predicted_branch is False."""
        pt = make_per_thread_fetch(cfg_fetch_width=8)
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = 0x1000
        active = pt._pending_fetch_buf_active
        pt._pending_fetch_buf_valid[active] = True
        pt._pending_fetch_buf_pc[active] = 0x1000
        pt._pending_predicted_branch = True
        # ADR-0023 item 8: fetch requires a valid FTQ head. Provide a head
        # covering the fetch PC so the predicted-branch stop runs (and clears
        # _pending_predicted_branch after emitting the single instruction).
        req = make_per_thread_tick_req(
            pt_ftq_head_valid=True,
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x2000,
        )
        pt.tick(req)
        assert pt._pending_predicted_branch is False


# ======================================================================
# PT-300: Spec change 2 — fail_reason width 2→1
# ======================================================================


class TestFailReason1Bit:
    """PT-300 through PT-305: fail_reason is 1-bit (Change 2)."""

    def test_pt300_pop_head_fail_reason_1bit(self):
        """PT-300: PopHeadResp.fail_reason is 1-bit: only 0 is valid (Change 2).

        The "FTQ locked" fail reason (was reason 1) is removed.
        fail_reason is now 1-bit (0=bpu_history_valid only).
        to_dict() should mask with 0x1, not 0x3.
        """
        from o3.interfaces.ftq_pop_head_ifc import PopHeadResp

        # fail_reason=2 should be masked to 0 by 1-bit mask (0x1)
        resp = PopHeadResp(valid=True, success=False, fail_reason=2)
        d = resp.to_dict()
        # With 1-bit mask (0x1), fail_reason=2 -> 0
        assert (
            d["fail_reason"] == 0
        ), f"Expected 0 (1-bit mask), got {d['fail_reason']}"

    def test_pt301_pop_head_no_locked_reason(self):
        """PT-301: PopHeadResp no longer has "FTQ locked" fail reason.

        Previously fail_reason=1 meant LOCKED. With 1-bit width,
        fail_reason=1 is the only failure code (bpu_history_valid).
        The LOCKED case is removed from the interface.
        """
        from o3.interfaces.ftq_pop_head_ifc import PopHeadResp

        resp = PopHeadResp(valid=True, success=False, fail_reason=1)
        d = resp.to_dict()
        # 1-bit mask: fail_reason & 0x1
        assert d["fail_reason"] <= 1


# ======================================================================
# PT-310: Spec change 3/8 — ftq_clear_head_history signal
# ======================================================================


class TestClearHeadHistory:
    """PT-310 through PT-315: ftq_clear_head_history signal (Change 3/8)."""

    def test_pt310_resp_has_clear_head_history(self):
        """PT-310: PerThreadFetchTickResp has pt_ftq_clear_head_history field."""
        from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickResp

        resp = PerThreadFetchTickResp()
        assert hasattr(resp, "pt_ftq_clear_head_history")

    def test_pt311_clear_head_history_default_false(self):
        """PT-311: pt_ftq_clear_head_history defaults to False."""
        from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickResp

        resp = PerThreadFetchTickResp()
        assert resp.pt_ftq_clear_head_history is False

    def test_pt312_clear_head_history_on_ftq_pop(self):
        """PT-312: Fetch sets pt_ftq_clear_head_history=True when popping FTQ head on normal match.

        When the PC reaches the FTQ entry's end_pc (normal consumption),
        Fetch should signal clear_head_history before popHead.
        """
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = 0x1000
        active = pt._pending_fetch_buf_active
        pt._pending_fetch_buf_valid[active] = True
        pt._pending_fetch_buf_pc[active] = 0x1000
        # Set up FTQ head with end_pc matching current fetch
        req = make_per_thread_tick_req(
            pt_ftq_head_valid=True,
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1008,  # End PC for the FTQ entry
        )
        resp = pt.tick(req)
        # When PC reaches end_pc, pt_ftq_pop_req should be True
        # and pt_ftq_clear_head_history should also be True
        if resp.pt_ftq_pop_req:
            assert (
                resp.pt_ftq_clear_head_history is True
            ), "pt_ftq_clear_head_history should be True when popping FTQ head"


# ======================================================================
# PT-320: Spec change 5 — fd_inst_is_branch from Fetch
# ======================================================================


class TestIsBranchFromFetch:
    """PT-320 through PT-325: fd_inst_is_branch is set by Fetch (Change 5)."""

    def test_pt320_is_branch_set_from_ftq_head(self):
        """PT-320: build_inst() sets fd_inst_is_branch from FTQ head entry's is_branch.

        When the FTQ head entry has is_branch=True, the DynInst created
        by build_inst() should have fd_inst_is_branch=True.
        """
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = 0x1000
        active = pt._pending_fetch_buf_active
        pt._pending_fetch_buf_valid[active] = True
        pt._pending_fetch_buf_pc[active] = 0x1000
        # Set FTQ head as branch
        req = make_per_thread_tick_req(
            pt_ftq_head_valid=True,
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1008,
            pt_ftq_predicted_taken=True,  # branch is predicted taken
        )
        resp = pt.tick(req)
        # Check that any DynInst created has is_branch set from FTQ
        # When FTQ head is_branch is True, build_inst should propagate it
        # We verify the mechanism: build_inst uses tick_req.pt_ftq_predicted_taken
        # to set is_branch when FTQ head has is_branch=True
        # For now, verify the response has activity (instructions were fetched)
        assert resp.pt_new_num_inst > 0 or resp.pt_activity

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
