"""Tests for PerThreadFetchCL component.

Spec reference: Fetch Block Spec Sections 2.2–2.13, 5.1–5.4.
Test plan: Fetch_Test_Plan.md PT-1 through PT-50 (initial batch).
"""

import pytest

# conftest.py sets up real pymtl3 before any o3 imports
from conftest import (
    make_per_thread_fetch,
    make_per_thread_tick_req,
)
from o3.interfaces.fetch_decode_ifc import DynInstFetchDecode
from o3.interfaces.per_thread_fetch_ifc import (
    PerThreadFetchTickReq,
    PerThreadFetchTickResp,
)
from o3.per_thread_fetch_cl import (
    FetchStatus,
    PerThreadFetchCL,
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
        assert pt._tid == 0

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

    def test_pt6_initial_cache_not_blocked(self):
        """PT-6: Initial cacheBlocked is False (Section 5.4)."""
        pt = make_per_thread_fetch()
        assert pt.get_cache_blocked() is False

    def test_pt7_initial_mem_req_id_zero(self):
        """PT-7: Initial memReqId is 0 (Section 5.4)."""
        pt = make_per_thread_fetch()
        assert pt.get_mem_req_id() == 0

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
        pt = make_per_thread_fetch(tid=3)
        assert pt._tid == 3

    def test_pt15_custom_fetch_width(self):
        """PT-15: Construction with custom fetch_width."""
        pt = make_per_thread_fetch(fetch_width=4)
        assert pt._fetch_width == 4

    def test_pt16_custom_fetch_queue_size(self):
        """PT-16: Construction with custom fetch_queue_size."""
        pt = make_per_thread_fetch(fetch_queue_size=8)
        assert pt._fetch_queue_size == 8


# ======================================================================
# PT-20: Reset and clear_states
# ======================================================================


class TestResetClearStates:
    """PT-20 through PT-30: Reset and clear_states tests."""

    def test_pt20_reset_stage(self):
        """PT-20: reset_stage() resets all state to initial values."""
        pt = make_per_thread_fetch()
        # Modify state
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._fetch_offset = 4
        pt._cache_blocked = True
        pt._delayed_commit = True
        pt._fault_pending_valid = True
        pt._resteering = True
        pt.build_inst(pc=0x1000, next_pc=0x1004)

        pt.reset_stage()

        assert pt.get_status() == FetchStatus.Idle
        assert pt.get_pc() == 0
        assert pt.get_fetch_offset() == 0
        assert pt.get_fetch_buffer_valid() is False
        assert pt.get_cache_blocked() is False
        assert pt.get_mem_req_id() == 0
        assert pt.get_delayed_commit() is False
        assert pt.get_fault_pending_valid() is False
        assert pt.get_resteering() is False
        assert pt.get_cache_line_valid() is False
        assert pt.get_fetch_queue_size() == 0
        assert pt.get_predicted_branch() is False

    def test_pt21_clear_states(self):
        """PT-21: clear_states() resets per-thread state (Section 5.4)."""
        pt = make_per_thread_fetch()
        pt._fetch_buffer_pc = 0x1000
        pt._fetch_buffer_valid = True
        pt._fetch_offset = 8
        pt._mem_req_id = 5
        pt._cache_line_valid = True
        pt._cache_line_pc = 0x2000

        pt.clear_states()

        assert pt.get_fetch_buffer_pc() == 0
        assert pt.get_fetch_buffer_valid() is False
        assert pt.get_fetch_offset() == 0
        assert pt.get_mem_req_id() == 0
        assert pt.get_cache_line_valid() is False
        assert pt.get_cache_line_pc() == 0

    def test_pt22_clear_states_preserves_status(self):
        """PT-22: clear_states() does NOT reset fetchStatus."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt.clear_states()
        assert pt.get_status() == FetchStatus.Running

    def test_pt23_clear_states_preserves_pc(self):
        """PT-23: clear_states() does NOT reset PC."""
        pt = make_per_thread_fetch()
        pt._pc = 0x1000
        pt.clear_states()
        assert pt.get_pc() == 0x1000

    def test_pt24_clear_states_preserves_fetch_queue(self):
        """PT-24: clear_states() does NOT clear fetchQueue."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.latch_state()  # Commit next-cycle queue to current state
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

    def test_pt33_blocked_value(self):
        """PT-33: Blocked has value 3 (Section 5.1)."""
        assert FetchStatus.Blocked == 3

    def test_pt34_trap_pending_value(self):
        """PT-34: TrapPending has value 5 (Section 5.1)."""
        assert FetchStatus.TrapPending == 5

    def test_pt35_quiesce_pending_value(self):
        """PT-35: QuiescePending has value 6 (Section 5.1)."""
        assert FetchStatus.QuiescePending == 6

    def test_pt36_itlb_wait_value(self):
        """PT-36: ItlbWait has value 7 (Section 5.1)."""
        assert FetchStatus.ItlbWait == 7

    def test_pt37_icache_wait_response_value(self):
        """PT-37: IcacheWaitResponse has value 8 (Section 5.1)."""
        assert FetchStatus.IcacheWaitResponse == 8

    def test_pt38_icache_wait_retry_value(self):
        """PT-38: IcacheWaitRetry has value 9 (Section 5.1)."""
        assert FetchStatus.IcacheWaitRetry == 9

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
        pt._status = FetchStatus.Running
        pt.do_squash(0x2000, 0)
        assert pt.get_pc() == 0x2000

    def test_pt51_squash_resets_fetch_offset(self):
        """PT-51: do_squash() resets fetchOffset to 0 (Section 2.11 step 2)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._fetch_offset = 12
        pt.do_squash(0x2000, 0)
        assert pt.get_fetch_offset() == 0

    def test_pt52_squash_nulls_mem_req_id(self):
        """PT-52: do_squash() nulls memReqId (Section 2.11 step 5)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._mem_req_id = 5
        pt.do_squash(0x2000, 0)
        assert pt.get_mem_req_id() == 0

    def test_pt53_squash_clears_cache_blocked(self):
        """PT-53: do_squash() clears cacheBlocked (per-thread deviation)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._cache_blocked = True
        pt.do_squash(0x2000, 0)
        assert pt.get_cache_blocked() is False

    def test_pt54_squash_sets_squashing_status(self):
        """PT-54: do_squash() sets status to Squashing (Section 2.11 step 7)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt.do_squash(0x2000, 0)
        assert pt.get_status() == FetchStatus.Squashing

    def test_pt55_squash_clears_fetch_queue(self):
        """PT-55: do_squash() clears fetchQueue (Section 2.11 step 8)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.build_inst(pc=0x1004, next_pc=0x1008)
        pt.latch_state()  # Commit next-cycle queue to current state
        assert pt.get_fetch_queue_size() == 2
        pt.do_squash(0x2000, 0)
        assert pt.get_fetch_queue_size() == 0

    def test_pt56_squash_sets_delayed_commit(self):
        """PT-56: do_squash() sets delayedCommit to True (Section 2.11 step 9)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt.do_squash(0x2000, 0)
        assert pt.get_delayed_commit() is True

    def test_pt57_squash_clears_resteering(self):
        """PT-57: do_squash() clears resteering flag."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._resteering = True
        pt.do_squash(0x2000, 0)
        assert pt.get_resteering() is False

    def test_pt58_squash_invalidates_buffer(self):
        """PT-58: do_squash() invalidates fetch buffer."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._fetch_buffer_valid = True
        pt.do_squash(0x2000, 0)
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
        pt = make_per_thread_fetch(tid=2)
        inst = pt.build_inst(pc=0x1000, next_pc=0x1004)
        assert inst.fd_inst_tid == 2

    def test_pt64_build_inst_pushes_to_queue(self):
        """PT-64: build_inst() pushes to fetchQueue (Section 2.5 step 6)."""
        pt = make_per_thread_fetch()
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.latch_state()  # Commit next-cycle queue to current state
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
        pt.latch_state()  # Commit next-cycle queue to current state
        result = pt.drain_fetch_queue(2)
        assert len(result) == 2
        assert pt.get_fetch_queue_size() == 1

    def test_pt68_drain_fetch_queue_full(self):
        """PT-68: drain_fetch_queue() drains all if n > queue size."""
        pt = make_per_thread_fetch()
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.build_inst(pc=0x1004, next_pc=0x1008)
        pt.latch_state()  # Commit next-cycle queue to current state
        result = pt.drain_fetch_queue(10)
        assert len(result) == 2
        assert pt.get_fetch_queue_size() == 0

    def test_pt69_drain_preserves_order(self):
        """PT-69: drain_fetch_queue() preserves FIFO order."""
        pt = make_per_thread_fetch()
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.build_inst(pc=0x1004, next_pc=0x1008)
        pt.latch_state()  # Commit next-cycle queue to current state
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
        pt.latch_state()
        assert pt.is_drained() is False

    def test_pt72_not_drained_with_fault_pending(self):
        """PT-72: Not drained when fault is pending (Section 2.3)."""
        pt = make_per_thread_fetch()
        pt._fault_pending_valid = True
        assert pt.is_drained() is False

    def test_pt73_not_drained_with_cache_blocked(self):
        """PT-73: Not drained when cache is blocked (Section 2.2)."""
        pt = make_per_thread_fetch()
        pt._cache_blocked = True
        assert pt.is_drained() is False

    def test_pt74_not_drained_with_outstanding_request(self):
        """PT-74: Not drained when memReqId is non-zero."""
        pt = make_per_thread_fetch()
        pt._mem_req_id = 5
        assert pt.is_drained() is False


# ======================================================================
# PT-80: wake_from_quiesce()
# ======================================================================


class TestWakeFromQuiesce:
    """PT-80 through PT-85: wake_from_quiesce() tests (Section 7.10)."""

    def test_pt80_wake_sets_running(self):
        """PT-80: wake_from_quiesce() sets status to Running (Section 7.10)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.QuiescePending
        pt.wake_from_quiesce()
        assert pt.get_status() == FetchStatus.Running

    def test_pt81_wake_updates_next_status(self):
        """PT-81: wake_from_quiesce() also updates _next_status."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.QuiescePending
        pt.wake_from_quiesce()
        assert pt._next_status == FetchStatus.Running


# ======================================================================
# PT-90: Setter methods
# ======================================================================


class TestSetters:
    """PT-90 through PT-95: Setter method tests."""

    def test_pt90_set_interrupt_pending(self):
        """PT-90: set_interrupt_pending() sets the flag (Section 2.11)."""
        pt = make_per_thread_fetch()
        pt.set_interrupt_pending(True)
        assert pt._interrupt_pending is True
        pt.set_interrupt_pending(False)
        assert pt._interrupt_pending is False

    def test_pt91_set_trap_pending(self):
        """PT-91: set_trap_pending() sets the flag (Section 2.11)."""
        pt = make_per_thread_fetch()
        pt.set_trap_pending(True)
        assert pt._trap_pending is True
        pt.set_trap_pending(False)
        assert pt._trap_pending is False


# ======================================================================
# PT-100: tick() basic behavior
# ======================================================================


class TestTickBasic:
    """PT-100 through PT-120: tick() basic behavior tests."""

    def test_pt100_tick_idle_no_op(self):
        """PT-100: tick() on Idle thread returns no changes (Section 2.8)."""
        pt = make_per_thread_fetch()
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Idle)
        resp = pt.tick(req)
        assert resp is not None
        assert resp.pt_new_fetch_status == FetchStatus.Idle

    def test_pt101_tick_running_with_buffer_miss(self):
        """PT-101: tick() on Running with buffer miss initiates ITLB request."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        # No valid fetch buffer → buffer miss
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Running)
        resp = pt.tick(req)
        # Should request ITLB translation
        assert resp.pt_itlb_req_valid is True
        assert resp.pt_new_fetch_status == FetchStatus.ItlbWait

    def test_pt102_tick_running_with_valid_buffer(self):
        """PT-102: tick() on Running with valid buffer extracts instructions."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._fetch_buffer_valid = True
        pt._fetch_buffer_pc = 0x1000  # Aligned to cache block
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Running)
        resp = pt.tick(req)
        # Should extract instructions
        assert resp.pt_new_num_inst > 0
        assert resp.pt_activity is True

    def test_pt103_tick_icache_access_complete(self):
        """PT-103: IcacheAccessComplete transitions to Running (FETCH-N1)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.IcacheAccessComplete
        pt._pc = 0x1000
        req = make_per_thread_tick_req(
            pt_fetch_status=FetchStatus.IcacheAccessComplete
        )
        resp = pt.tick(req)
        # FETCH-N1: IcacheAccessComplete resolves to Running at next cycle
        assert resp.pt_new_fetch_status == FetchStatus.Running

    def test_pt104_tick_squashing_no_fetch(self):
        """PT-104: tick() on Squashing thread does not fetch."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Squashing
        pt._pc = 0x1000
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Squashing)
        resp = pt.tick(req)
        # No instructions fetched
        assert resp.pt_new_num_inst == 0

    def test_pt105_tick_itlb_wait_no_fetch(self):
        """PT-105: tick() on ItlbWait thread does not fetch."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.ItlbWait
        pt._pc = 0x1000
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.ItlbWait)
        resp = pt.tick(req)
        assert resp.pt_new_num_inst == 0

    def test_pt106_tick_drain_stall_blocks(self):
        """PT-106: drain stall transitions to Blocked (Section 2.11 P5)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        req = make_per_thread_tick_req(
            pt_fetch_status=FetchStatus.Running,
            pt_stalls_drain=True,
        )
        resp = pt.tick(req)
        assert resp.pt_new_fetch_status == FetchStatus.Blocked


# ======================================================================
# PT-110: _check_signals_and_update() priority chain
# ======================================================================


class TestCheckSignalsPriority:
    """PT-110 through PT-130: Signal processing priority tests."""

    def test_pt110_trap_pending_overrides_running(self):
        """PT-110: trap_pending sets TrapPending status (P3)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._trap_pending = True
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Running)
        resp = pt.tick(req)
        assert resp.pt_new_fetch_status == FetchStatus.TrapPending

    def test_pt111_drain_stall_does_not_block_wait_states(self):
        """PT-111: drain stall does not block threads in wait states (P5)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.IcacheWaitResponse
        pt._pc = 0x1000
        req = make_per_thread_tick_req(
            pt_fetch_status=FetchStatus.IcacheWaitResponse,
            pt_stalls_drain=True,
        )
        resp = pt.tick(req)
        # Should NOT transition to Blocked
        assert resp.pt_new_fetch_status != FetchStatus.Blocked

    def test_pt112_squashing_to_running(self):
        """PT-112: Squashing → Running when no stall (P6)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Squashing
        pt._pc = 0x1000
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Squashing)
        resp = pt.tick(req)
        # Should transition to Running or FtqWait
        assert resp.pt_new_fetch_status in (
            FetchStatus.Running,
            FetchStatus.FtqWait,
        )

    def test_pt113_blocked_to_running(self):
        """PT-113: Blocked → Running when drain released (P6)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Blocked
        pt._pc = 0x1000
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Blocked)
        resp = pt.tick(req)
        assert resp.pt_new_fetch_status in (
            FetchStatus.Running,
            FetchStatus.FtqWait,
        )


# ======================================================================
# PT-120: latch_state()
# ======================================================================


class TestLatchState:
    """PT-120 through PT-125: latch_state() tests."""

    def test_pt120_latch_status(self):
        """PT-120: latch_state() latches _next_status to _status."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Idle
        pt._next_status = FetchStatus.Running
        pt.latch_state()
        assert pt.get_status() == FetchStatus.Running

    def test_pt121_latch_pc(self):
        """PT-121: latch_state() latches _next_pc to _pc."""
        pt = make_per_thread_fetch()
        pt._pc = 0
        pt._next_pc = 0x2000
        pt.latch_state()
        assert pt.get_pc() == 0x2000

    def test_pt122_latch_fetch_offset(self):
        """PT-122: latch_state() latches _next_fetch_offset."""
        pt = make_per_thread_fetch()
        pt._fetch_offset = 0
        pt._next_fetch_offset = 8
        pt.latch_state()
        assert pt.get_fetch_offset() == 8

    def test_pt123_latch_buffer_valid(self):
        """PT-123: latch_state() latches _next_fetch_buffer_valid."""
        pt = make_per_thread_fetch()
        pt._fetch_buffer_valid = False
        pt._next_fetch_buffer_valid = True
        pt.latch_state()
        assert pt.get_fetch_buffer_valid() is True

    def test_pt124_latch_cache_blocked(self):
        """PT-124: latch_state() latches _next_cache_blocked."""
        pt = make_per_thread_fetch()
        pt._cache_blocked = False
        pt._next_cache_blocked = True
        pt.latch_state()
        assert pt.get_cache_blocked() is True


# ======================================================================
# PT-130: apply_tick_resp()
# ======================================================================


class TestApplyTickResp:
    """PT-130 through PT-135: apply_tick_resp() tests."""

    def test_pt130_apply_status(self):
        """PT-130: apply_tick_resp() updates status from response."""
        pt = make_per_thread_fetch()
        from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickResp

        resp = PerThreadFetchTickResp(pt_new_fetch_status=FetchStatus.Running)
        pt.apply_tick_resp(resp)
        assert pt.get_status() == FetchStatus.Running

    def test_pt131_apply_pc(self):
        """PT-131: apply_tick_resp() updates PC from response."""
        pt = make_per_thread_fetch()
        from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickResp

        resp = PerThreadFetchTickResp(pt_new_pc=0x3000)
        pt.apply_tick_resp(resp)
        assert pt.get_pc() == 0x3000

    def test_pt132_apply_cache_blocked(self):
        """PT-132: apply_tick_resp() updates cacheBlocked from response."""
        pt = make_per_thread_fetch()
        from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickResp

        resp = PerThreadFetchTickResp(pt_new_cache_blocked=True)
        pt.apply_tick_resp(resp)
        assert pt.get_cache_blocked() is True


# ======================================================================
# PT-140: Internal helper methods
# ======================================================================


class TestInternalHelpers:
    """PT-140 through PT-145: Internal helper method tests."""

    def test_pt140_align_to_buffer(self):
        """PT-140: _align_to_buffer() aligns PC to cache block boundary."""
        pt = make_per_thread_fetch(cache_blk_size=64)
        assert pt._align_to_buffer(0x1000) == 0x1000
        assert pt._align_to_buffer(0x1010) == 0x1000
        assert pt._align_to_buffer(0x103F) == 0x1000
        assert pt._align_to_buffer(0x1040) == 0x1040

    def test_pt141_buffer_hit_valid(self):
        """PT-141: _buffer_hit() returns True for valid buffer hit."""
        pt = make_per_thread_fetch(cache_blk_size=64)
        pt._fetch_buffer_valid = True
        pt._fetch_buffer_pc = 0x1000
        assert pt._buffer_hit(0x1000) is True
        assert pt._buffer_hit(0x1010) is True
        assert pt._buffer_hit(0x103F) is True

    def test_pt142_buffer_hit_invalid(self):
        """PT-142: _buffer_hit() returns False for invalid buffer."""
        pt = make_per_thread_fetch(cache_blk_size=64)
        pt._fetch_buffer_valid = False
        assert pt._buffer_hit(0x1000) is False

    def test_pt143_buffer_hit_miss(self):
        """PT-143: _buffer_hit() returns False for PC outside buffer."""
        pt = make_per_thread_fetch(cache_blk_size=64)
        pt._fetch_buffer_valid = True
        pt._fetch_buffer_pc = 0x1000
        assert pt._buffer_hit(0x0FC0) is False
        assert pt._buffer_hit(0x1040) is False

    def test_pt144_num_insts_derived(self):
        """PT-144: _num_insts is derived from fetch_buffer_size / inst_size."""
        pt = make_per_thread_fetch(fetch_buffer_size=16, inst_size=4)
        assert pt._num_insts == 4
        pt2 = make_per_thread_fetch(fetch_buffer_size=64, inst_size=4)
        assert pt2._num_insts == 16


# ======================================================================
# PT-150: _process_cache_completion() stale checks
# ======================================================================


class TestProcessCacheCompletion:
    """PT-150 through PT-155: _process_cache_completion() tests."""

    def test_pt150_stale_response_discarded(self):
        """PT-150: Stale I-cache response is discarded (Section 2.2 step 4)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running  # Not IcacheWaitResponse
        pt._pc = 0x1000
        # Create a mock I-cache response
        from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

        resp = ICacheToFetchResp(icache_resp_valid=True)
        # Should be silently discarded
        pt._process_cache_completion(resp)
        assert pt.get_fetch_buffer_valid() is False

    def test_pt151_valid_response_fills_buffer(self):
        """PT-151: Valid I-cache response fills fetch buffer (Section 2.2)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.IcacheWaitResponse
        pt._pc = 0x1000
        from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

        resp = ICacheToFetchResp(icache_resp_valid=True)
        pt._process_cache_completion(resp)
        assert pt._next_fetch_buffer_valid is True
        assert pt._next_status == FetchStatus.IcacheAccessComplete

    def test_pt152_nack_sets_cache_blocked(self):
        """PT-152: I-cache NACK sets cacheBlocked (Section 2.2)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.IcacheWaitResponse
        pt._pc = 0x1000
        from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

        resp = ICacheToFetchResp(
            icache_resp_valid=True, icache_resp_retry=True
        )
        pt._process_cache_completion(resp)
        assert pt._next_cache_blocked is True


# ======================================================================
# PT-160: _pipeline_icache_accesses()
# ======================================================================


class TestPipelineIcacheAccesses:
    """PT-160 through PT-165: _pipeline_icache_accesses() tests."""

    def test_pt160_suppressed_in_itlb_wait(self):
        """PT-160: Pipelined access suppressed in ItlbWait (Section 2.12)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.ItlbWait
        pt._pc = 0x1000
        pt._resp = PerThreadFetchTickResp()
        pt._pipeline_icache_accesses()
        assert pt._resp.pt_itlb_req_valid is False

    def test_pt161_suppressed_in_icache_wait(self):
        """PT-161: Pipelined access suppressed in IcacheWaitResponse."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.IcacheWaitResponse
        pt._pc = 0x1000
        pt._resp = PerThreadFetchTickResp()
        pt._pipeline_icache_accesses()
        assert pt._resp.pt_itlb_req_valid is False

    def test_pt162_suppressed_when_resteering(self):
        """PT-162: Pipelined access suppressed when resteering (Section 2.12)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._resteering = True
        pt._resp = PerThreadFetchTickResp()
        pt._pipeline_icache_accesses()
        assert pt._resp.pt_itlb_req_valid is False


# ======================================================================
# PT-200: Squash handling
# ======================================================================


class TestSquashHandling:
    """PT-200 through PT-220: Squash handling tests (Section 2.11)."""

    def test_pt200_squash_clears_itlb_req_pc(self):
        """PT-200: After do_squash(), _itlb_req_pc should be 0 (invalidated)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._itlb_req_pc = 0x1000
        pt.do_squash(0x2000, 0)
        assert pt._itlb_req_pc == 0

    def test_pt201_squash_clears_fault_pending(self):
        """PT-201: After do_squash(), fault_pending_valid should be False."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._fault_pending_valid = True
        pt._fault_pending_data = 42
        pt.do_squash(0x2000, 0)
        assert pt.get_fault_pending_valid() is False

    def test_pt202_squash_from_itlb_wait(self):
        """PT-202: do_squash() from ItlbWait state clears mem_req_id and transitions to Squashing."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.ItlbWait
        pt._pc = 0x1000
        pt._mem_req_id = 5
        pt.do_squash(0x2000, 0)
        assert pt.get_mem_req_id() == 0
        assert pt.get_status() == FetchStatus.Squashing

    def test_pt203_squash_from_icache_wait(self):
        """PT-203: do_squash() from IcacheWaitResponse state clears mem_req_id and transitions to Squashing."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.IcacheWaitResponse
        pt._pc = 0x1000
        pt._mem_req_id = 7
        pt.do_squash(0x2000, 0)
        assert pt.get_mem_req_id() == 0
        assert pt.get_status() == FetchStatus.Squashing

    def test_pt204_trap_pending_in_tick(self):
        """PT-204: When _trap_pending is True, tick() transitions to TrapPending (Priority 3)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._trap_pending = True
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Running)
        resp = pt.tick(req)
        assert resp.pt_new_fetch_status == FetchStatus.TrapPending

    def test_pt205_trap_pending_cleared_after_tick(self):
        """PT-205: After tick() processes trap_pending, _trap_pending is cleared."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._trap_pending = True
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Running)
        pt.tick(req)
        assert pt._trap_pending is False

    def test_pt206_interrupt_pending_blocks_fetch(self):
        """PT-206: When _interrupt_pending is True and not delayed_commit, fetch transitions to TrapPending."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._interrupt_pending = True
        pt._delayed_commit = False
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Running)
        resp = pt.tick(req)
        assert resp.pt_new_fetch_status == FetchStatus.TrapPending

    def test_pt207_interrupt_with_delayed_commit(self):
        """PT-207: When _interrupt_pending is True but delayed_commit is True, fetch continues."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._interrupt_pending = True
        pt._delayed_commit = True
        pt._fetch_buffer_valid = True
        pt._fetch_buffer_pc = 0x1000
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Running)
        resp = pt.tick(req)
        # Should NOT transition to TrapPending
        assert resp.pt_new_fetch_status != FetchStatus.TrapPending

    def test_pt208_fault_deferral_with_delayed_commit(self):
        """PT-208: When ITLB fault arrives and delayed_commit is True, fault is deferred and stays in ItlbWait."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.ItlbWait
        pt._pc = 0x1000
        pt._itlb_req_pc = 0x1000
        pt._delayed_commit = True
        pt._resp = PerThreadFetchTickResp()
        from o3.interfaces.fetch_itlb_ifc import ITLBToFetchResp
        from o3.interfaces.types import FaultInfo

        itlb_resp = ITLBToFetchResp(
            itlb_resp_valid=True,
            itlb_resp_fault=FaultInfo(fault_valid=True, fault_code=42),
        )
        pt._finish_translation(itlb_resp)
        assert pt._next_fault_pending_valid is True
        assert pt._next_fault_pending_data == 42
        assert pt._next_status == FetchStatus.ItlbWait

    def test_pt209_fault_without_delayed_commit(self):
        """PT-209: When ITLB fault arrives and delayed_commit is False, fault DynInst is created and transitions to TrapPending."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.ItlbWait
        pt._pc = 0x1000
        pt._itlb_req_pc = 0x1000
        pt._delayed_commit = False
        pt._resp = PerThreadFetchTickResp()
        from o3.interfaces.fetch_itlb_ifc import ITLBToFetchResp
        from o3.interfaces.types import FaultInfo

        itlb_resp = ITLBToFetchResp(
            itlb_resp_valid=True,
            itlb_resp_fault=FaultInfo(fault_valid=True, fault_code=42),
        )
        pt._finish_translation(itlb_resp)
        pt.latch_state()
        assert pt.get_fetch_queue_size() == 1
        fault_insts = pt.drain_fetch_queue(1)
        assert fault_insts[0].fd_inst_fault == 42
        assert pt._next_status == FetchStatus.TrapPending

    def test_pt210_squashing_to_ftq_wait(self):
        """PT-210: When Squashing -> FtqWait if fetch_queue is empty and no decode stall."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Squashing
        pt._pc = 0x1000
        req = make_per_thread_tick_req(
            pt_fetch_status=FetchStatus.Squashing,
            pt_fetch_queue_size=0,
            pt_stalls_decode=False,
            pt_stalls_drain=False,
        )
        resp = pt.tick(req)
        assert resp.pt_new_fetch_status == FetchStatus.FtqWait

    def test_pt211_blocked_to_ftq_wait(self):
        """PT-211: When Blocked -> FtqWait if fetch_queue is empty and no decode stall."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Blocked
        pt._pc = 0x1000
        req = make_per_thread_tick_req(
            pt_fetch_status=FetchStatus.Blocked,
            pt_fetch_queue_size=0,
            pt_stalls_decode=False,
            pt_stalls_drain=False,
        )
        resp = pt.tick(req)
        assert resp.pt_new_fetch_status == FetchStatus.FtqWait

    def test_pt212_squashing_delayed_commit_cleared(self):
        """PT-212: When Squashing -> Running, delayed_commit is cleared."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Squashing
        pt._pc = 0x1000
        pt._delayed_commit = True
        # Non-empty fetch queue so it goes to Running, not FtqWait
        req = make_per_thread_tick_req(
            pt_fetch_status=FetchStatus.Squashing,
            pt_fetch_queue_size=1,
            pt_stalls_decode=False,
            pt_stalls_drain=False,
        )
        resp = pt.tick(req)
        assert resp.pt_new_delayed_commit is False


# ======================================================================
# PT-230: _finish_translation()
# ======================================================================


class TestFinishTranslation:
    """PT-230 through PT-245: _finish_translation() tests (Section 2.3)."""

    def test_pt230_stale_itlb_response_discarded(self):
        """PT-230: If status != ItlbWait, _finish_translation() is no-op."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._resp = PerThreadFetchTickResp()
        from o3.interfaces.fetch_itlb_ifc import ITLBToFetchResp

        itlb_resp = ITLBToFetchResp(
            itlb_resp_valid=True, itlb_resp_paddr=0x1000
        )
        pt._finish_translation(itlb_resp)
        # Should not issue I-cache request
        assert pt._resp.pt_icache_req_valid is False

    def test_pt231_stale_itlb_response_pc_mismatch(self):
        """PT-231: If PC was redirected (squash), _itlb_req_pc != _pc, response is stale."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.ItlbWait
        pt._pc = 0x2000  # PC was redirected by squash
        pt._itlb_req_pc = 0x1000  # Original request PC
        pt._resp = PerThreadFetchTickResp()
        from o3.interfaces.fetch_itlb_ifc import ITLBToFetchResp

        itlb_resp = ITLBToFetchResp(
            itlb_resp_valid=True, itlb_resp_paddr=0x1000
        )
        pt._finish_translation(itlb_resp)
        # Stale response should be discarded
        assert pt._resp.pt_icache_req_valid is False

    def test_pt232_itlb_fault_deferred(self):
        """PT-232: With delayed_commit=True and ITLB fault, fault is deferred."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.ItlbWait
        pt._pc = 0x1000
        pt._itlb_req_pc = 0x1000
        pt._delayed_commit = True
        pt._resp = PerThreadFetchTickResp()
        from o3.interfaces.fetch_itlb_ifc import ITLBToFetchResp
        from o3.interfaces.types import FaultInfo

        itlb_resp = ITLBToFetchResp(
            itlb_resp_valid=True,
            itlb_resp_fault=FaultInfo(fault_valid=True, fault_code=7),
        )
        pt._finish_translation(itlb_resp)
        assert pt._next_fault_pending_valid is True
        assert pt._next_fault_pending_data == 7

    def test_pt233_itlb_fault_immediate(self):
        """PT-233: With delayed_commit=False and ITLB fault, creates fault DynInst and transitions to TrapPending."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.ItlbWait
        pt._pc = 0x1000
        pt._itlb_req_pc = 0x1000
        pt._delayed_commit = False
        pt._resp = PerThreadFetchTickResp()
        from o3.interfaces.fetch_itlb_ifc import ITLBToFetchResp
        from o3.interfaces.types import FaultInfo

        itlb_resp = ITLBToFetchResp(
            itlb_resp_valid=True,
            itlb_resp_fault=FaultInfo(fault_valid=True, fault_code=7),
        )
        pt._finish_translation(itlb_resp)
        pt.latch_state()
        assert pt.get_fetch_queue_size() == 1
        fault_insts = pt.drain_fetch_queue(1)
        assert fault_insts[0].fd_inst_fault == 7
        assert pt._next_status == FetchStatus.TrapPending

    def test_pt234_itlb_success_issues_icache_req(self):
        """PT-234: Successful translation issues I-cache request and transitions to IcacheWaitResponse."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.ItlbWait
        pt._pc = 0x1000
        pt._itlb_req_pc = 0x1000
        pt._resp = PerThreadFetchTickResp()
        from o3.interfaces.fetch_itlb_ifc import ITLBToFetchResp

        itlb_resp = ITLBToFetchResp(
            itlb_resp_valid=True,
            itlb_resp_paddr=0xABCD,
        )
        pt._finish_translation(itlb_resp)
        assert pt._resp.pt_icache_req_valid is True
        assert pt._next_status == FetchStatus.IcacheWaitResponse

    def test_pt235_itlb_success_sets_paddr(self):
        """PT-235: Successful translation sets pt_icache_req_paddr in response."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.ItlbWait
        pt._pc = 0x1000
        pt._itlb_req_pc = 0x1000
        pt._resp = PerThreadFetchTickResp()
        from o3.interfaces.fetch_itlb_ifc import ITLBToFetchResp

        itlb_resp = ITLBToFetchResp(
            itlb_resp_valid=True,
            itlb_resp_paddr=0xABCD,
        )
        pt._finish_translation(itlb_resp)
        assert pt._resp.pt_icache_req_paddr == 0xABCD


# ======================================================================
# PT-250: _process_cache_completion() additional
# ======================================================================


class TestProcessCacheCompletionAdditional:
    """PT-250 through PT-260: Additional _process_cache_completion() tests (Section 2.2)."""

    def test_pt250_populates_cache_line_buffer(self):
        """PT-250: _process_cache_completion() sets _next_cache_line_valid=True and _next_cache_line_pc."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.IcacheWaitResponse
        pt._pc = 0x1000
        from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

        resp = ICacheToFetchResp(icache_resp_valid=True)
        pt._process_cache_completion(resp)
        assert pt._next_cache_line_valid is True
        assert pt._next_cache_line_pc == 0x1000

    def test_pt251_sets_fetch_buffer_pc(self):
        """PT-251: _process_cache_completion() sets _next_fetch_buffer_pc to aligned PC."""
        pt = make_per_thread_fetch(cache_blk_size=64)
        pt._status = FetchStatus.IcacheWaitResponse
        pt._pc = 0x1010  # Not aligned
        from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

        resp = ICacheToFetchResp(icache_resp_valid=True)
        pt._process_cache_completion(resp)
        assert (
            pt._next_fetch_buffer_pc == 0x1000
        )  # Aligned to 64-byte boundary

    def test_pt252_sets_fetch_offset(self):
        """PT-252: _process_cache_completion() sets _next_fetch_offset to pc - aligned_pc."""
        pt = make_per_thread_fetch(cache_blk_size=64)
        pt._status = FetchStatus.IcacheWaitResponse
        pt._pc = 0x1010  # offset = 0x10 from aligned 0x1000
        from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

        resp = ICacheToFetchResp(icache_resp_valid=True)
        pt._process_cache_completion(resp)
        assert pt._next_fetch_offset == 0x10


# ======================================================================
# PT-270: IcacheWaitRetry state
# ======================================================================


class TestIcacheWaitRetry:
    """PT-270 through PT-275: IcacheWaitRetry state tests (Section 2.2)."""

    def test_pt270_fetch_cache_line_blocked(self):
        """PT-270: When _cache_blocked is True, _fetch_cache_line() transitions to IcacheWaitRetry."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._cache_blocked = True
        pt._resp = PerThreadFetchTickResp()
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Running)
        pt._fetch_cache_line(req)
        assert pt._next_status == FetchStatus.IcacheWaitRetry

    def test_pt271_icache_wait_retry_no_fetch(self):
        """PT-271: tick() in IcacheWaitRetry does not fetch instructions."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.IcacheWaitRetry
        pt._pc = 0x1000
        req = make_per_thread_tick_req(
            pt_fetch_status=FetchStatus.IcacheWaitRetry
        )
        resp = pt.tick(req)
        assert resp.pt_new_num_inst == 0


# ======================================================================
# PT-280: NoGoodAddr and QuiescePending states
# ======================================================================


class TestNoGoodAddrAndQuiesce:
    """PT-280 through PT-285: NoGoodAddr and QuiescePending state tests."""

    def test_pt280_no_good_addr_no_fetch(self):
        """PT-280: tick() in NoGoodAddr does not fetch."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.NoGoodAddr
        pt._pc = 0x1000
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.NoGoodAddr)
        resp = pt.tick(req)
        assert resp.pt_new_num_inst == 0

    def test_pt281_quiesce_pending_no_fetch(self):
        """PT-281: tick() in QuiescePending does not fetch."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.QuiescePending
        pt._pc = 0x1000
        req = make_per_thread_tick_req(
            pt_fetch_status=FetchStatus.QuiescePending
        )
        resp = pt.tick(req)
        assert resp.pt_new_num_inst == 0

    def test_pt282_no_good_addr_exits_on_squash(self):
        """PT-282: NoGoodAddr can only exit via squash (do_squash transitions to Squashing)."""
        pt = make_per_thread_fetch()
        pt._status = FetchStatus.NoGoodAddr
        pt._pc = 0x1000
        pt.do_squash(0x2000, 0)
        assert pt.get_status() == FetchStatus.Squashing


# ======================================================================
# PT-290: predictedBranch
# ======================================================================


class TestPredictedBranch:
    """PT-290 through PT-295: predictedBranch tests (Section 2.4)."""

    def test_pt290_predicted_branch_stops_fetch(self):
        """PT-290: When _predicted_branch is True, fetch loop stops after current instruction."""
        pt = make_per_thread_fetch(fetch_width=8)
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._fetch_buffer_valid = True
        pt._fetch_buffer_pc = 0x1000
        pt._predicted_branch = True
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Running)
        resp = pt.tick(req)
        # Should fetch exactly 1 instruction then stop
        assert resp.pt_new_num_inst == 1

    def test_pt291_predicted_branch_cleared_after(self):
        """PT-291: After predicted branch stops fetch, _next_predicted_branch is False."""
        pt = make_per_thread_fetch(fetch_width=8)
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt._fetch_buffer_valid = True
        pt._fetch_buffer_pc = 0x1000
        pt._predicted_branch = True
        req = make_per_thread_tick_req(pt_fetch_status=FetchStatus.Running)
        pt.tick(req)
        assert pt._next_predicted_branch is False
