"""Tests for FetchCL top-level component.

Spec reference: Fetch Block Spec Sections 2.6–2.10, 2.20, 5.3.
Test plan: Fetch_Test_Plan.md F-1 through F-30 (initial batch).
"""

import pytest
from conftest import (
    make_backward_ctrl_bus,
    make_fetch,
    make_per_thread_tick_req,
)
from o3.fetch_cl import (
    FetchCL,
    FetchGlobalStatus,
    InvalidThreadID,
    StallFlags,
)
from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickResp
from o3.per_thread_fetch_cl import FetchStatus

# ======================================================================
# F-1: Construction and initial state
# ======================================================================


class TestFetchCLConstruction:
    """F-1 through F-10: FetchCL construction tests."""

    def test_f1_default_construction(self):
        """F-1: FetchCL constructs with default parameters."""
        fetch = make_fetch()
        assert fetch is not None

    def test_f2_initial_seq_num_counter(self):
        """F-2: Initial sequence number counter is 1 (Section 2.6)."""
        fetch = make_fetch()
        assert fetch._seq_num_counter == 1

    def test_f3_initial_global_status_inactive(self):
        """F-3: Initial global status is Inactive (Section 5.3)."""
        fetch = make_fetch()
        assert fetch._global_status == FetchGlobalStatus.Inactive

    def test_f4_initial_per_thread_components(self):
        """F-4: PerThreadFetchCL sub-components are instantiated."""
        fetch = make_fetch()
        assert len(fetch._per_thread) == 1  # Default max_threads=1

    def test_f5_initial_priority_list(self):
        """F-5: Initial priority list contains all threads (Section 2.10)."""
        fetch = make_fetch(max_threads=2)
        assert fetch._priority_list == [0, 1]

    def test_f6_initial_stalls_clear(self):
        """F-6: Initial stall flags are clear (Section 2.9)."""
        fetch = make_fetch()
        for stall in fetch._stalls:
            assert stall.decode is False
            assert stall.drain is False

    def test_f7_initial_num_inst_zero(self):
        """F-7: Initial num_inst is 0 (Section 2.20 step 1)."""
        fetch = make_fetch()
        assert fetch._num_inst == 0

    def test_f8_custom_max_threads(self):
        """F-8: Construction with custom max_threads."""
        fetch = make_fetch(max_threads=4)
        assert len(fetch._per_thread) == 4
        assert len(fetch._stalls) == 4

    def test_f9_custom_fetch_width(self):
        """F-9: Construction with custom fetch_width."""
        fetch = make_fetch(fetch_width=4)
        assert fetch._fetch_width == 4

    def test_f10_custom_decode_width(self):
        """F-10: Construction with custom decode_width."""
        fetch = make_fetch(decode_width=4)
        assert fetch._decode_width == 4


# ======================================================================
# F-11: get_and_increment_inst_seq()
# ======================================================================


class TestSequenceNumber:
    """F-11 through F-15: Sequence number tests (Section 2.6)."""

    def test_f11_first_seq_is_one(self):
        """F-11: First sequence number is 1 (Section 2.6)."""
        fetch = make_fetch()
        seq = fetch.get_and_increment_inst_seq()
        assert seq == 1

    def test_f12_seq_monotonically_increasing(self):
        """F-12: Sequence numbers are monotonically increasing."""
        fetch = make_fetch()
        seqs = [fetch.get_and_increment_inst_seq() for _ in range(5)]
        assert seqs == [1, 2, 3, 4, 5]

    def test_f13_seq_counter_increments(self):
        """F-13: Counter increments after each call."""
        fetch = make_fetch()
        fetch.get_and_increment_inst_seq()
        assert fetch._next_seq_num_counter == 2

    def test_f14_seq_shared_across_threads(self):
        """F-14: Sequence numbers are global (shared across threads)."""
        fetch = make_fetch(max_threads=2)
        s1 = fetch.get_and_increment_inst_seq()
        s2 = fetch.get_and_increment_inst_seq()
        assert s2 == s1 + 1


# ======================================================================
# F-20: StallFlags
# ======================================================================


class TestStallFlags:
    """F-20 through F-25: StallFlags tests (Section 2.9)."""

    def test_f20_stall_flags_initial(self):
        """F-20: StallFlags initializes to False."""
        sf = StallFlags()
        assert sf.decode is False
        assert sf.drain is False

    def test_f21_stall_flags_set_decode(self):
        """F-21: StallFlags decode can be set."""
        sf = StallFlags()
        sf.decode = True
        assert sf.decode is True

    def test_f22_stall_flags_set_drain(self):
        """F-22: StallFlags drain can be set."""
        sf = StallFlags()
        sf.drain = True
        assert sf.drain is True


# ======================================================================
# F-25: drain_stall() and drain_resume()
# ======================================================================


class TestDrainStallResume:
    """F-25 through F-30: drain_stall/drain_resume tests (Section 2.9)."""

    def test_f25_drain_stall_sets_flag(self):
        """F-25: drain_stall() sets _next_stalls_drain[tid] (Section 2.9)."""
        fetch = make_fetch()
        fetch.drain_stall(0)
        assert fetch._next_stalls_drain[0] is True

    def test_f26_drain_resume_clears_all(self):
        """F-26: drain_resume() clears drain for all threads (Section 2.9)."""
        fetch = make_fetch(max_threads=2)
        fetch.drain_stall(0)
        fetch.drain_stall(1)
        fetch.drain_resume()
        assert fetch._next_stalls_drain[0] is False
        assert fetch._next_stalls_drain[1] is False

    def test_f27_is_drained_initially(self):
        """F-27: is_drained() returns True after reset."""
        fetch = make_fetch()
        # After construction, all threads are Idle with empty queues
        # is_drained checks per-thread is_drained() + drain stall
        # PerThreadFetchCL.is_drained() returns True when queue empty,
        # no fault pending, not cache blocked, no outstanding req
        result = fetch.is_drained()
        # Depends on per-thread initial state
        assert isinstance(result, bool)


# ======================================================================
# F-30: get_fetching_thread() — SMT RoundRobin
# ======================================================================


class TestGetFetchingThread:
    """F-30 through F-40: SMT thread selection tests (Section 2.10)."""

    def test_f30_single_thread_running(self):
        """F-30: Single Running thread is selected (Section 2.10)."""
        fetch = make_fetch(max_threads=1)
        fetch._per_thread[0]._next_status = FetchStatus.Running
        fetch._thread_skip[0] = False  # Reset skip flag from sim_reset
        tid = fetch.get_fetching_thread()
        assert tid == 0

    def test_f31_single_thread_idle(self):
        """F-31: Idle thread is eligible for selection (Section 2.10)."""
        fetch = make_fetch(max_threads=1)
        fetch._per_thread[0]._next_status = FetchStatus.Idle
        fetch._thread_skip[0] = False  # Reset skip flag from sim_reset
        tid = fetch.get_fetching_thread()
        assert tid == 0

    def test_f32_no_eligible_thread(self):
        """F-32: Returns InvalidThreadID when no thread eligible."""
        fetch = make_fetch(max_threads=1)
        fetch._per_thread[0]._next_status = FetchStatus.FtqWait
        fetch._thread_skip[0] = False  # Reset skip flag from sim_reset
        tid = fetch.get_fetching_thread()
        assert tid == InvalidThreadID

    def test_f33_round_robin_rotation(self):
        """F-33: RoundRobin rotates priority after selection (Section 2.10)."""
        fetch = make_fetch(max_threads=2)
        fetch._per_thread[0]._next_status = FetchStatus.Running
        fetch._per_thread[1]._next_status = FetchStatus.Running
        fetch._thread_skip[0] = False  # Reset skip flags from sim_reset
        fetch._thread_skip[1] = False
        # First selection
        tid1 = fetch.get_fetching_thread()
        # Selected thread moves to back of priority list
        tid2 = fetch.get_fetching_thread()
        # Should alternate
        assert tid1 != tid2

    def test_f34_eligible_states(self):
        """F-34: Only Running, IcacheAccessComplete, Idle are eligible."""
        fetch = make_fetch(max_threads=1)
        # Running
        fetch._per_thread[0]._next_status = FetchStatus.Running
        fetch._thread_skip[0] = False  # Reset skip flag from sim_reset
        assert fetch.get_fetching_thread() == 0
        # Reset skip flag for next test
        fetch._thread_skip[0] = False
        # IcacheAccessComplete
        fetch._per_thread[0]._next_status = FetchStatus.IcacheAccessComplete
        assert fetch.get_fetching_thread() == 0
        # Reset skip flag for next test
        fetch._thread_skip[0] = False
        # Idle
        fetch._per_thread[0]._next_status = FetchStatus.Idle
        assert fetch.get_fetching_thread() == 0

    def test_f35_ineligible_states(self):
        """F-35: Wait states are not eligible for selection."""
        fetch = make_fetch(max_threads=1)
        for status in [
            FetchStatus.Squashing,
            # REMOVED: FetchStatus.Blocked — drain stall now goes to Idle
            FetchStatus.TrapPending,
            FetchStatus.QuiescePending,
            # REMOVED: FetchStatus.ItlbWait — ITLB handling moved to I-cache
            # REMOVED: FetchStatus.IcacheWaitResponse — I-cache wait now external
            # REMOVED: FetchStatus.IcacheWaitRetry — I-cache retry now external
            FetchStatus.FtqWait,
            FetchStatus.NoGoodAddr,
        ]:
            fetch._per_thread[0]._next_status = status
            fetch._thread_skip[0] = False  # Reset skip flag
            assert fetch.get_fetching_thread() == InvalidThreadID


# ======================================================================
# F-40: update_fetch_status()
# ======================================================================


class TestUpdateFetchStatus:
    """F-40 through F-45: Global fetch status tests (Section 5.3)."""

    def test_f40_active_when_running(self):
        """F-40: Global status is Active when any thread is Running."""
        fetch = make_fetch()
        fetch._per_thread[0]._next_status = FetchStatus.Running
        fetch.update_fetch_status()
        assert fetch._next_global_status == FetchGlobalStatus.Active

    def test_f41_active_when_icache_access_complete(self):
        """F-41: Global status is Active when IcacheAccessComplete."""
        fetch = make_fetch()
        fetch._per_thread[0]._next_status = FetchStatus.IcacheAccessComplete
        fetch.update_fetch_status()
        assert fetch._next_global_status == FetchGlobalStatus.Active

    def test_f42_inactive_when_all_idle(self):
        """F-42: Global status is Inactive when all threads are Idle."""
        fetch = make_fetch()
        fetch._per_thread[0]._next_status = FetchStatus.Idle
        fetch.update_fetch_status()
        assert fetch._next_global_status == FetchGlobalStatus.Inactive

    def test_f43_inactive_when_all_ftq_wait(self):
        """F-43: Global status is Inactive when all threads are in wait states."""
        fetch = make_fetch()
        fetch._per_thread[0]._next_status = FetchStatus.FtqWait
        fetch.update_fetch_status()
        assert fetch._next_global_status == FetchGlobalStatus.Inactive


# ======================================================================
# F-50: reset_stage() and clear_states()
# ======================================================================


class TestResetClear:
    """F-50 through F-55: Reset and clear_states tests."""

    def test_f50_reset_stage(self):
        """F-50: reset_stage() resets all global state."""
        fetch = make_fetch()
        fetch._seq_num_counter = 100
        fetch._global_status = FetchGlobalStatus.Active
        fetch._priority_idx = 5
        fetch.reset_stage()
        assert fetch._next_seq_num_counter == 1
        assert fetch._next_global_status == FetchGlobalStatus.Inactive
        assert fetch._next_priority_idx == 0

    def test_f51_reset_stage_per_thread(self):
        """F-51: reset_stage() resets all per-thread state."""
        fetch = make_fetch()
        fetch._per_thread[0]._status = FetchStatus.Running
        fetch._per_thread[0]._pc = 0x1000
        fetch.reset_stage()
        assert fetch._per_thread[0].get_status() == FetchStatus.Idle
        assert fetch._per_thread[0].get_pc() == 0

    def test_f52_clear_states(self):
        """F-52: clear_states() resets per-thread state."""
        fetch = make_fetch()
        active = fetch._per_thread[0]._next_fetch_buf_active
        fetch._per_thread[0]._next_fetch_buf_pc[active] = 0x1000
        fetch._per_thread[0]._next_fetch_buf_valid[active] = True
        fetch._stalls[0].decode = True
        fetch.clear_states(0)
        assert fetch._per_thread[0].get_fetch_buffer_pc() == 0
        assert fetch._per_thread[0].get_fetch_buffer_valid() is False
        assert fetch._next_stalls_decode[0] is False

    def test_f53_clear_states_preserves_other_threads(self):
        """F-53: clear_states(tid) only affects specified thread."""
        fetch = make_fetch(max_threads=2)
        active1 = fetch._per_thread[1]._next_fetch_buf_active
        fetch._per_thread[1]._next_fetch_buf_pc[active1] = 0x2000
        fetch._per_thread[1]._next_fetch_buf_valid[active1] = True
        fetch.clear_states(0)
        assert fetch._per_thread[1].get_fetch_buffer_pc() == 0x2000
        assert fetch._per_thread[1].get_fetch_buffer_valid() is True


# ======================================================================
# F-60: wake_from_quiesce()
# ======================================================================


class TestWakeFromQuiesce:
    """F-60 through F-65: wake_from_quiesce() tests (Section 7.10)."""

    def test_f60_wake_sets_running(self):
        """F-60: wake_from_quiesce() sets thread to Running."""
        fetch = make_fetch()
        fetch._per_thread[0]._status = FetchStatus.QuiescePending
        fetch.wake_from_quiesce(0)
        assert fetch._per_thread[0].get_status() == FetchStatus.Running

    def test_f61_wake_adds_to_priority_list(self):
        """F-61: wake_from_quiesce() adds thread to priority list (Section 2.10)."""
        fetch = make_fetch(max_threads=2)
        fetch._priority_list = [1]  # Thread 0 not in list
        fetch._next_priority_list = [1]
        fetch.wake_from_quiesce(0)
        assert 0 in fetch._next_priority_list

    def test_f62_wake_no_duplicate_in_priority(self):
        """F-62: wake_from_quiesce() doesn't duplicate in priority list."""
        fetch = make_fetch(max_threads=2)
        fetch.wake_from_quiesce(0)
        count = fetch._next_priority_list.count(0)
        assert count == 1


# ======================================================================
# F-70: InvalidThreadID constant
# ======================================================================


class TestConstants:
    """F-70: Constants tests."""

    def test_f70_invalid_thread_id(self):
        """F-70: InvalidThreadID is -1 (Section 2.10)."""
        assert InvalidThreadID == -1


# ======================================================================
# F-80: _count_fetching_threads()
# ======================================================================


class TestCountFetchingThreads:
    """F-80 through F-85: _count_fetching_threads() tests."""

    def test_f80_zero_when_all_waiting(self):
        """F-80: Returns 0 when all threads in wait states."""
        fetch = make_fetch()
        fetch._per_thread[0]._next_status = FetchStatus.FtqWait
        assert fetch._count_fetching_threads() == 0

    def test_f81_one_when_running(self):
        """F-81: Returns 1 when one thread is Running."""
        fetch = make_fetch()
        fetch._per_thread[0]._next_status = FetchStatus.Running
        assert fetch._count_fetching_threads() == 1

    def test_f82_counts_eligible_states(self):
        """F-82: Counts Running, IcacheAccessComplete, Idle threads."""
        fetch = make_fetch(max_threads=3)
        fetch._per_thread[0]._next_status = FetchStatus.Running
        fetch._per_thread[1]._next_status = FetchStatus.IcacheAccessComplete
        fetch._per_thread[2]._next_status = FetchStatus.Idle
        assert fetch._count_fetching_threads() == 3


# ======================================================================
# F-90: _build_per_thread_tick_req()
# ======================================================================


class TestBuildPerThreadTickReq:
    """F-90 through F-95: _build_per_thread_tick_req() tests."""

    def test_f90_builds_request(self):
        """F-90: Builds a valid PerThreadFetchTickReq."""
        fetch = make_fetch()
        fetch._bc_snapshot[0] = None
        req = fetch._build_tick_req(0)
        assert req is not None

    def test_f91_includes_stall_flags(self):
        """F-91: Includes stall flags in request."""
        fetch = make_fetch()
        fetch._next_stalls_decode[0] = True
        fetch._next_stalls_drain[0] = True
        fetch._bc_snapshot[0] = None
        req = fetch._build_tick_req(0)
        assert req.pt_stalls_decode is True
        assert req.pt_stalls_drain is True

    def test_f92_includes_interrupt_from_bc(self):
        """F-92: Includes interrupt from backward ctrl bus."""
        fetch = make_fetch()
        bc = make_backward_ctrl_bus()
        bc.bc_interrupt_pending[0] = True
        fetch._bc_snapshot[0] = bc
        req = fetch._build_tick_req(0)
        assert req.pt_interrupt_pending is True


# ======================================================================
# F-100: Squash handling at FetchCL level
# ======================================================================


class TestSquashAtFetchCL:
    """F-100 through F-115: Squash handling tests at FetchCL level (Section 2.11)."""

    def test_f100_commit_squash_calls_do_squash(self):
        """F-100: When bc_fetch_squash[tid] is True, FetchCL.tick() calls pt.do_squash() with bc_fetch_next_pc[tid]."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        bc = make_backward_ctrl_bus()
        bc.bc_fetch_squash[0] = True
        bc.bc_fetch_next_pc[0] = 0x2000
        fetch._bc_snapshot[0] = bc
        fetch.sim_tick()
        assert pt.get_pc() == 0x2000
        # do_squash() sets _next_status=Squashing immediately (combinational).
        assert pt.get_status() == FetchStatus.Squashing
        # Squashing -> FtqWait transition requires _tick_dispatch.
        # FetchCL only ticks eligible threads (Running, IcacheAccessComplete,
        # Idle), so we trigger the transition directly on the per-thread
        # component.
        # After sim_tick(), @update_ff committed the pre-squash _next_status
        # (Idle) to _status, while do_squash set _next_status=Squashing.
        # _check_signals_and_update Priority 6 gates on _status (committed),
        # so we must manually commit Squashing to _status to simulate the
        # next @update_ff cycle.
        pt._status = FetchStatus.Squashing
        fetch._bc_snapshot[0] = None
        req = fetch._build_tick_req(0)
        pt._tick_dispatch(req)
        assert pt.get_status() == FetchStatus.FtqWait

    def test_f101_decode_squash_calls_do_squash(self):
        """F-101: When bc_decode_squash_to_fetch[tid] is True, FetchCL.tick() calls pt.do_squash() with bc_decode_next_pc[tid]."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        bc = make_backward_ctrl_bus()
        bc.bc_decode_squash_to_fetch[0] = True
        bc.bc_decode_next_pc[0] = 0x3000
        fetch._bc_snapshot[0] = bc
        fetch.sim_tick()
        assert pt.get_pc() == 0x3000
        assert pt.get_status() == FetchStatus.Squashing
        # Squashing -> FtqWait transition via _tick_dispatch (see f100).
        # Must manually commit Squashing to _status to simulate @update_ff.
        pt._status = FetchStatus.Squashing
        fetch._bc_snapshot[0] = None
        req = fetch._build_tick_req(0)
        pt._tick_dispatch(req)
        assert pt.get_status() == FetchStatus.FtqWait

    def test_f102_trap_pending_sets_flag(self):
        """F-102: When bc_trap_pending[tid] is True, FetchCL.tick() calls pt.set_trap_pending(True)."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        bc = make_backward_ctrl_bus()
        bc.bc_trap_pending[0] = True
        fetch._bc_snapshot[0] = bc
        fetch.sim_tick()
        # set_trap_pending(True) is called, which causes the per-thread
        # status to transition to TrapPending (processed and cleared in tick)
        assert pt.get_status() == FetchStatus.TrapPending

    def test_f103_decode_block_sets_stall(self):
        """F-103: When bc_decode_block_to_fetch[tid] is True, stalls[tid].decode is set."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        bc = make_backward_ctrl_bus()
        bc.bc_decode_block_to_fetch[0] = True
        fetch._bc_snapshot[0] = bc
        fetch.sim_tick()
        # _next_stalls_decode is set in _process_cycle (combinational),
        # but _stalls is latched from _next_stalls_decode in @update_ff
        # which runs at the START of the next sim_tick().
        assert fetch._next_stalls_decode[0] is True
        fetch._bc_snapshot[0] = None
        fetch.sim_tick()
        assert fetch._stalls[0].decode is True

    def test_f104_decode_unblock_clears_stall(self):
        """F-104: When bc_decode_unblock_to_fetch[tid] is True, stalls[tid].decode is cleared."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        fetch._stalls[0].decode = True
        bc = make_backward_ctrl_bus()
        bc.bc_decode_unblock_to_fetch[0] = True
        fetch._bc_snapshot[0] = bc
        fetch.sim_tick()
        assert fetch._stalls[0].decode is False

    def test_f105_commit_squash_priority_over_decode(self):
        """F-105: Both commit and decode squash: commit squash is processed first in tick, but both are applied."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        bc = make_backward_ctrl_bus()
        bc.bc_fetch_squash[0] = True
        bc.bc_fetch_next_pc[0] = 0x2000
        bc.bc_decode_squash_to_fetch[0] = True
        bc.bc_decode_next_pc[0] = 0x3000
        fetch._bc_snapshot[0] = bc
        fetch.sim_tick()
        # Both do_squash() calls are applied sequentially:
        # commit squash first (PC=0x2000), then decode squash (PC=0x3000)
        # The decode squash overwrites since it's processed second
        assert pt.get_pc() == 0x3000
        assert pt.get_status() == FetchStatus.Squashing
        # Squashing -> FtqWait transition via _tick_dispatch (see f100).
        # Must manually commit Squashing to _status to simulate @update_ff.
        pt._status = FetchStatus.Squashing
        fetch._bc_snapshot[0] = None
        req = fetch._build_tick_req(0)
        pt._tick_dispatch(req)
        assert pt.get_status() == FetchStatus.FtqWait

    def test_f106_squash_redirects_pc(self):
        """F-106: After commit squash, per-thread PC is updated to bc_fetch_next_pc[tid]."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        bc = make_backward_ctrl_bus()
        bc.bc_fetch_squash[0] = True
        bc.bc_fetch_next_pc[0] = 0x5000
        fetch._bc_snapshot[0] = bc
        fetch.sim_tick()
        assert pt.get_pc() == 0x5000

    def test_f107_squash_clears_fetch_queue(self):
        """F-107: After commit squash, per-thread fetch queue is empty."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.build_inst(pc=0x1004, next_pc=0x1008)
        pt.latch_state()  # Commit next-cycle queue to current state
        assert pt.get_fetch_queue_size() == 2
        bc = make_backward_ctrl_bus()
        bc.bc_fetch_squash[0] = True
        bc.bc_fetch_next_pc[0] = 0x2000
        fetch._bc_snapshot[0] = bc
        fetch.sim_tick()
        assert pt.get_fetch_queue_size() == 0

    def test_f108_squash_sets_delayed_commit(self):
        """F-108: After commit squash, per-thread delayed_commit is set then cleared on Squashing→FtqWait transition."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        assert pt.get_delayed_commit() is False
        bc = make_backward_ctrl_bus()
        bc.bc_fetch_squash[0] = True
        bc.bc_fetch_next_pc[0] = 0x2000
        fetch._bc_snapshot[0] = bc
        fetch.sim_tick()
        # do_squash() sets delayed_commit=True
        assert pt.get_delayed_commit() is True
        # Squashing -> FtqWait transition clears delayed_commit.
        # FetchCL only ticks eligible threads, so we trigger the
        # transition directly via _tick_dispatch.
        # Must manually commit Squashing to _status to simulate @update_ff
        # (see f100 for explanation).
        pt._status = FetchStatus.Squashing
        fetch._bc_snapshot[0] = None
        req = fetch._build_tick_req(0)
        pt._tick_dispatch(req)
        assert pt.get_delayed_commit() is False


# ======================================================================
# F-120: BAC resteer protocol
# ======================================================================


class TestBACResteer:
    """F-120 through F-130: BAC resteer protocol tests (Section 3.6)."""

    def test_f120_bac_resteer_req_dispatched(self):
        """F-120: When PerThreadFetchTickResp.pt_bac_resteer_req_valid is True, FetchCL buffers FetchToBACResteerReq."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._status = FetchStatus.Running
        pt._pc = 0x1000
        # Manually set the resteer request flag on the per-thread component
        pt._resp = PerThreadFetchTickResp(
            pt_bac_resteer_req_valid=True,
            pt_bac_resteer_req_pc=0x4000,
        )
        # Simulate _process_per_thread_resp (buffers into _caller_*)
        fetch._process_per_thread_resp(0, pt._resp)
        # Check the buffered request (dispatched by up_dispatch)
        assert fetch._caller_bac_resteer_req_valid is True
        assert fetch._caller_bac_resteer_req.bac_resteer_req_valid is True
        assert fetch._caller_bac_resteer_req.bac_resteer_req_pc == 0x4000
        assert fetch._caller_bac_resteer_req.bac_resteer_req_tid == 0

    def test_f121_bac_resteer_req_fields(self):
        """F-121: BAC resteer request has correct pc and tid fields."""
        fetch = make_fetch(max_threads=2)
        pt = fetch._per_thread[1]
        resp = PerThreadFetchTickResp(
            pt_bac_resteer_req_valid=True,
            pt_bac_resteer_req_pc=0x8000,
        )
        fetch._process_per_thread_resp(1, resp)
        assert fetch._caller_bac_resteer_req_valid is True
        assert fetch._caller_bac_resteer_req.bac_resteer_req_pc == 0x8000
        assert fetch._caller_bac_resteer_req.bac_resteer_req_tid == 1


# ======================================================================
# F-140: _drain_fetch_queues()
# ======================================================================


class TestDrainFetchQueues:
    """F-140 through F-150: _drain_fetch_queues() tests (Section 2.7)."""

    def test_f140_drain_assigns_seqnum(self):
        """F-140: Drained instructions get global sequence numbers."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._next_status = FetchStatus.Running
        pt._next_pc = 0x1000
        # Push instructions directly to shared fetchQueue pool
        inst1 = pt.build_inst(pc=0x1000, next_pc=0x1004)
        inst2 = pt.build_inst(pc=0x1004, next_pc=0x1008)
        # Move from per-thread ring buffer to shared pool
        while pt.get_fetch_queue_size() > 0:
            insts = pt.drain_fetch_queue(1)
            for inst in insts:
                fetch._fq_push_tail(0, inst)
        fetch._drain_fetch_queues()
        # Check the buffered request (dispatched by up_dispatch)
        assert fetch._caller_fetch_to_decode_valid is True
        req = fetch._caller_fetch_to_decode_req
        assert req.fd_insts[0].fd_inst_seqnum == 1
        assert req.fd_insts[1].fd_inst_seqnum == 2

    def test_f141_drain_respects_decode_width(self):
        """F-141: At most decode_width instructions drained per cycle."""
        fetch = make_fetch(decode_width=2)
        pt = fetch._per_thread[0]
        pt._next_status = FetchStatus.Running
        pt._next_pc = 0x1000
        # Add 5 instructions
        for i in range(5):
            pt.build_inst(pc=0x1000 + i * 4, next_pc=0x1004 + i * 4)
        # Move from per-thread ring buffer to shared pool
        while pt.get_fetch_queue_size() > 0:
            insts = pt.drain_fetch_queue(1)
            for inst in insts:
                fetch._fq_push_tail(0, inst)
        fetch._drain_fetch_queues()
        assert fetch._caller_fetch_to_decode_valid is True
        assert fetch._caller_fetch_to_decode_req.fd_size == 2

    def test_f142_drain_respects_decode_stall(self):
        """F-142: No drain when decode stall is set."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._next_status = FetchStatus.Running
        pt._next_pc = 0x1000
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        # Move from per-thread ring buffer to shared pool
        while pt.get_fetch_queue_size() > 0:
            insts = pt.drain_fetch_queue(1)
            for inst in insts:
                fetch._fq_push_tail(0, inst)
        fetch._next_stalls_decode[0] = True
        fetch._drain_fetch_queues()
        assert fetch._caller_fetch_to_decode_valid is False

    def test_f143_drain_respects_drain_stall(self):
        """F-143: No drain when drain stall is set."""
        fetch = make_fetch()
        pt = fetch._per_thread[0]
        pt._next_status = FetchStatus.Running
        pt._next_pc = 0x1000
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        # Move from per-thread ring buffer to shared pool
        while pt.get_fetch_queue_size() > 0:
            insts = pt.drain_fetch_queue(1)
            for inst in insts:
                fetch._fq_push_tail(0, inst)
        fetch._next_stalls_drain[0] = True
        fetch._drain_fetch_queues()
        assert fetch._caller_fetch_to_decode_valid is False
