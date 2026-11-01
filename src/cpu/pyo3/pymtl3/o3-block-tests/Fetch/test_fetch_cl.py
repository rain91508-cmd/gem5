"""Tests for FetchCL top-level component.

Spec reference: Fetch Block Spec Sections 2.6–2.10, 2.20, 5.3.
Test plan: Fetch_Test_Plan.md F-1 through F-30 (initial batch).
"""

import pytest
from o3.decode_cl import DecodeSquashToFetchReq
from o3.fetch_cl import (
    FetchCL,
    FetchGlobalStatus,
    InvalidThreadID,
    StallFlags,
)
from o3.interfaces.backward_ctrl_ifc import (
    CommitInfo,
)
from o3.interfaces.fetch_decode_ifc import FetchToDecodeReq
from o3.interfaces.icache_flush_ifc import FLUSH_INVALIDATE_ALL
from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickResp
from o3.interfaces.types import TermKind
from o3.per_thread_fetch_cl import FetchStatus, _AB0

from .conftest import (
    make_backward_ctrl_bus,
    make_fetch,
    make_per_thread_fetch,
    make_per_thread_tick_req,
)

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
        assert fetch._state_seq_num_counter == 1

    def test_f3_initial_global_status_inactive(self):
        """F-3: Initial global status is Inactive (Section 5.3)."""
        fetch = make_fetch()
        assert fetch._state_global_status == FetchGlobalStatus.Inactive

    def test_f4_initial_per_thread_components(self):
        """F-4: PerThreadFetchCL sub-components are instantiated."""
        fetch = make_fetch()
        assert len(fetch._cfg_per_thread) == 1  # Default max_threads=1

    def test_f5_initial_priority_list(self):
        """F-5: Initial priority list contains all threads (Section 2.10)."""
        fetch = make_fetch(cfg_max_threads=2)
        assert fetch._state_priority_list == [0, 1]

    def test_f6_initial_stalls_clear(self):
        """F-6: Initial stall flags are clear (Section 2.9)."""
        fetch = make_fetch()
        for stall in fetch._state_stalls:
            assert stall.decode is False

    def test_f7_initial_num_inst_zero(self):
        """F-7: Initial num_inst is 0 (Section 2.20 step 1)."""
        fetch = make_fetch()
        assert fetch._state_num_inst == 0

    def test_f8_custom_max_threads(self):
        """F-8: Construction with custom max_threads."""
        fetch = make_fetch(cfg_max_threads=4)
        assert len(fetch._cfg_per_thread) == 4
        assert len(fetch._state_stalls) == 4

    def test_f9_custom_fetch_width(self):
        """F-9: Construction with custom fetch_width."""
        fetch = make_fetch(cfg_fetch_width=4)
        assert fetch._cfg_fetch_width == 4

    def test_f10_custom_decode_width(self):
        """F-10: Construction with custom decode_width."""
        fetch = make_fetch(cfg_decode_width=4)
        assert fetch._cfg_decode_width == 4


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
        fetch = make_fetch(cfg_max_threads=2)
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

    def test_f21_stall_flags_set_decode(self):
        """F-21: StallFlags decode can be set."""
        sf = StallFlags()
        sf.decode = True
        assert sf.decode is True    # f22 removed 2026-10-01: StallFlags.drain deleted (dead-interface sweep).

class TestGetFetchingThread:
    """F-30 through F-40: SMT thread selection tests (Section 2.10)."""

    def test_f30_single_thread_running(self):
        """F-30: Single Running thread is selected (Section 2.10)."""
        fetch = make_fetch(cfg_max_threads=1)
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.Running
        fetch._next_thread_skip[0] = False  # Reset skip flag from sim_reset
        tid = fetch.get_fetching_thread()
        assert tid == 0

    def test_f31_single_thread_idle(self):
        """F-31: Idle thread is eligible for selection (Section 2.10)."""
        fetch = make_fetch(cfg_max_threads=1)
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.Idle
        fetch._next_thread_skip[0] = False  # Reset skip flag from sim_reset
        tid = fetch.get_fetching_thread()
        assert tid == 0

    def test_f32_no_eligible_thread(self):
        """F-32: Returns InvalidThreadID when no thread eligible."""
        fetch = make_fetch(cfg_max_threads=1)
        # Squashing is now an eligible state (must be ticked to transition out).
        # Use QuiescePending — a truly ineligible state.
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.QuiescePending
        fetch._next_thread_skip[0] = False
        tid = fetch.get_fetching_thread()
        assert tid == InvalidThreadID

    def test_f33_round_robin_rotation(self):
        """F-33: RoundRobin rotates priority after selection (Section 2.10)."""
        fetch = make_fetch(cfg_max_threads=2)
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.Running
        fetch._cfg_per_thread[1]._pending_status = FetchStatus.Running
        fetch._next_thread_skip[0] = False  # Reset skip flags from sim_reset
        fetch._next_thread_skip[1] = False
        # First selection
        tid1 = fetch.get_fetching_thread()
        # Selected thread moves to back of priority list
        tid2 = fetch.get_fetching_thread()
        # Should alternate
        assert tid1 != tid2

    def test_f34_eligible_states(self):
        """F-34: Running, IcacheAccessComplete, Idle, Squashing are eligible.

        Restated for ADR-0052 D9.4: `FtqWait` is deleted as a state (a
        thread-wide veto was closing the request port on the one cycle the
        prefetch had), so the fourth arm of this pin is now `Squashing`, which
        the RoundRobin selector must tick so Priority 6 can resolve the
        transient — the eligibility list the model documents is Running,
        IcacheAccessComplete, Idle, Squashing, TrapPending.
        """
        fetch = make_fetch(cfg_max_threads=1)
        # Running
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.Running
        fetch._next_thread_skip[0] = False  # Reset skip flag from sim_reset
        assert fetch.get_fetching_thread() == 0
        # Reset skip flag for next test
        fetch._next_thread_skip[0] = False
        # IcacheAccessComplete
        fetch._cfg_per_thread[0]._pending_status = (
            FetchStatus.IcacheAccessComplete
        )
        assert fetch.get_fetching_thread() == 0
        # Reset skip flag for next test
        fetch._next_thread_skip[0] = False
        # Idle
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.Idle
        assert fetch.get_fetching_thread() == 0
        # Reset skip flag for next test
        fetch._next_thread_skip[0] = False
        # Squashing (was FtqWait): a thread in the squash transient must be
        # ticked or it never leaves it.
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.Squashing
        assert fetch.get_fetching_thread() == 0

    def test_f35_ineligible_states(self):
        """F-35: Wait states are not eligible for selection."""
        fetch = make_fetch(cfg_max_threads=1)
        for status in [
            # REMOVED: FetchStatus.Squashing — now eligible (must be ticked to
            #   transition out of the Squashing transient, avoiding deadlock)
            # REMOVED: FetchStatus.Blocked — drain stall now goes to Idle
            # REMOVED: FetchStatus.TrapPending — now eligible (10aeb168: a
            #   TrapPending thread must be ticked so it can take the
            #   Priority-3a TrapPending->Running transition when the trap
            #   clears; otherwise rv64ui-p-sd deadlocks)
            FetchStatus.QuiescePending,
            # REMOVED: FetchStatus.ItlbWait — ITLB handling moved to I-cache
            # REMOVED: FetchStatus.IcacheWaitResponse — I-cache wait now external
            # REMOVED: FetchStatus.IcacheWaitRetry — I-cache retry now external
            # FtqWait removed from the enum outright (ADR-0052 D9.4 ruling (1)):
            #   there is no parked state to be eligible or ineligible for
            FetchStatus.QuiescePending,
        ]:
            fetch._cfg_per_thread[0]._pending_status = status
            fetch._next_thread_skip[0] = False  # Reset skip flag
            assert fetch.get_fetching_thread() == InvalidThreadID


# ======================================================================
# F-40: update_fetch_status()
# ======================================================================


class TestUpdateFetchStatus:
    """F-40 through F-45: Global fetch status tests (Section 5.3)."""

    def test_f40_active_when_running(self):
        """F-40: Global status is Active when any thread is Running."""
        fetch = make_fetch()
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.Running
        fetch.update_fetch_status()
        assert fetch._next_global_status == FetchGlobalStatus.Active

    def test_f41_active_when_icache_access_complete(self):
        """F-41: Global status is Active when IcacheAccessComplete."""
        fetch = make_fetch()
        fetch._cfg_per_thread[0]._pending_status = (
            FetchStatus.IcacheAccessComplete
        )
        fetch.update_fetch_status()
        assert fetch._next_global_status == FetchGlobalStatus.Active

    def test_f42_inactive_when_all_idle(self):
        """F-42: Global status is Inactive when all threads are Idle."""
        fetch = make_fetch()
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.Idle
        fetch.update_fetch_status()
        assert fetch._next_global_status == FetchGlobalStatus.Inactive

    def test_f43_active_when_all_squashing(self):
        """F-43: Global status is Active when all threads are in the squash transient.

        Restated for ADR-0052 D9.4, which deleted `FtqWait`: this pin used to
        record that an FTQ-dependent fetch wait still counts as fetching, so a
        thread parked there could not make the stage read Inactive and stall the
        pipeline.  There is no parked state any more — a cycle that cannot
        assemble writes no status and the thread simply stays where it is — and
        the state that must keep the stage Active is `Squashing`, which Priority
        6 can only resolve if the thread keeps being ticked.
        """
        fetch = make_fetch()
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.Squashing
        fetch.update_fetch_status()
        assert fetch._next_global_status == FetchGlobalStatus.Active


# ======================================================================
# F-50: reset_stage() and clear_states()
# ======================================================================


class TestResetClear:
    """F-50 through F-55: Reset and clear_states tests."""

    def test_f50_reset_stage(self):
        """F-50: reset_stage() resets all global state."""
        fetch = make_fetch()
        fetch._state_seq_num_counter = 100
        fetch._state_global_status = FetchGlobalStatus.Active
        fetch._state_priority_idx = 5
        fetch.reset_stage()
        assert fetch._next_seq_num_counter == 1
        assert fetch._next_global_status == FetchGlobalStatus.Inactive
        assert fetch._next_priority_idx == 0

    def test_f51_reset_stage_per_thread(self):
        """F-51: reset_stage() resets all per-thread state."""
        fetch = make_fetch()
        fetch._cfg_per_thread[0]._state_status = FetchStatus.Running
        # ADR-0052 D16: the position a reset clears is the assembly POINTER.
        fetch._cfg_per_thread[0]._pending_ptr = 8
        fetch.reset_stage()
        assert fetch._cfg_per_thread[0].get_status() == FetchStatus.Idle
        assert fetch._cfg_per_thread[0].get_pc() == 0

    def test_f52_clear_states(self):
        """F-52: clear_states() resets per-thread state.

        Restated for ADR-0052 D14 rule 1: the rotating "active" buffer index is
        deleted — `_AB0` is the slot holding the target being assembled, by
        fixed role, and `get_fetch_buffer_*()` answers from it.
        """
        fetch = make_fetch()
        fetch._cfg_per_thread[0]._pending_fetch_buf_pc[_AB0] = 0x1000
        fetch._cfg_per_thread[0]._pending_fetch_buf_valid[_AB0] = True
        fetch._state_stalls[0].decode = True
        fetch.clear_states(0)
        assert fetch._cfg_per_thread[0].get_fetch_buffer_pc() == 0
        assert fetch._cfg_per_thread[0].get_fetch_buffer_valid() is False
        assert fetch._next_stalls_decode[0] is False

    def test_f53_clear_states_preserves_other_threads(self):
        """F-53: clear_states(tid) only affects specified thread."""
        fetch = make_fetch(cfg_max_threads=2)
        fetch._cfg_per_thread[1]._pending_fetch_buf_pc[_AB0] = 0x2000
        fetch._cfg_per_thread[1]._pending_fetch_buf_valid[_AB0] = True
        fetch.clear_states(0)
        assert fetch._cfg_per_thread[1].get_fetch_buffer_pc() == 0x2000
        assert fetch._cfg_per_thread[1].get_fetch_buffer_valid() is True


# ======================================================================
# F-60: wake_from_quiesce()
# ======================================================================


class TestWakeFromQuiesce:
    """F-60 through F-65: wake_from_quiesce() tests (Section 7.10)."""

    def test_f60_wake_sets_running(self):
        """F-60: wake_from_quiesce() sets thread to Running."""
        fetch = make_fetch()
        fetch._cfg_per_thread[0]._state_status = FetchStatus.QuiescePending
        fetch.wake_from_quiesce(0)
        assert fetch._cfg_per_thread[0].get_status() == FetchStatus.Running

    def test_f61_wake_adds_to_priority_list(self):
        """F-61: wake_from_quiesce() adds thread to priority list (Section 2.10)."""
        fetch = make_fetch(cfg_max_threads=2)
        fetch._state_priority_list = [1]  # Thread 0 not in list
        fetch._next_priority_list = [1]
        fetch.wake_from_quiesce(0)
        assert 0 in fetch._next_priority_list

    def test_f62_wake_no_duplicate_in_priority(self):
        """F-62: wake_from_quiesce() doesn't duplicate in priority list."""
        fetch = make_fetch(cfg_max_threads=2)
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
        """F-80: Returns 0 when all threads in truly inactive wait states
        (Squashing counts as fetching; FtqWait is deleted, ADR-0052 D9.4)."""
        fetch = make_fetch()
        # Squashing is now an eligible/fetching state (must be ticked).
        # Use QuiescePending for a truly inactive state.
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.QuiescePending
        assert fetch._count_fetching_threads() == 0

    def test_f81_one_when_running(self):
        """F-81: Returns 1 when one thread is Running."""
        fetch = make_fetch()
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.Running
        assert fetch._count_fetching_threads() == 1

    def test_f82_counts_eligible_states(self):
        """F-82: Counts Running, IcacheAccessComplete, Idle, Squashing threads.

        Restated for ADR-0052 D9.4: the fourth arm was `FtqWait`, a state the
        enum no longer has; `Squashing` is the eligible wait state today (it has
        to be ticked for Priority 6 to resolve it), so the count is unchanged.
        """
        fetch = make_fetch(cfg_max_threads=4)
        fetch._cfg_per_thread[0]._pending_status = FetchStatus.Running
        fetch._cfg_per_thread[1]._pending_status = (
            FetchStatus.IcacheAccessComplete
        )
        fetch._cfg_per_thread[2]._pending_status = FetchStatus.Idle
        fetch._cfg_per_thread[3]._pending_status = FetchStatus.Squashing
        assert fetch._count_fetching_threads() == 4


# ======================================================================
# F-90: _build_per_thread_tick_req()
# ======================================================================


class TestBuildPerThreadTickReq:
    """F-90 through F-95: _build_per_thread_tick_req() tests."""

    def test_f90_builds_request(self):
        """F-90: Builds a valid PerThreadFetchTickReq."""
        fetch = make_fetch()
        fetch._pending_bc = None
        fetch._pending_bc_valid = False
        req = fetch._build_tick_req(0)
        assert req is not None

    def test_f91_includes_stall_flags(self):
        """F-91: Includes stall flags in request."""
        fetch = make_fetch()
        fetch._next_stalls_decode[0] = True
        fetch._pending_bc = None
        fetch._pending_bc_valid = False
        req = fetch._build_tick_req(0)
        assert req.pt_stalls_decode is True

    def test_f92_includes_interrupt_from_bc(self):
        """F-92: Includes interrupt from backward ctrl bus commit_info."""
        fetch = make_fetch()
        bc = make_backward_ctrl_bus()
        bc.commit_info[0].interruptPending = True
        fetch.backward_ctrl(bc)
        req = fetch._build_tick_req(0)
        assert req.pt_interrupt_pending is True


# ======================================================================
# F-100: Squash handling at FetchCL level
# ======================================================================


class TestSquashAtFetchCL:
    """F-100 through F-115: Squash handling tests at FetchCL level (Section 2.11)."""

    def test_f100_commit_squash_calls_do_squash(self):
        """F-100: When commit_info[tid].squash is True, FetchCL.tick() calls pt.do_squash() with commit_info[tid].pc."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        bc = make_backward_ctrl_bus()
        bc.commit_info[0].squash = True
        bc.commit_info[0].pc = 0x2000
        fetch.backward_ctrl(bc)
        fetch.sim_tick()
        # ADR-0052 D16/D17: Fetch stores no PC any more, so a squash is not pinned
        # by the address it left behind but by the position it DESTROYS: the pointer
        # goes un-seated and `get_pc()` reports nothing.  The re-anchored address
        # arrives with the next target's fill (the seating law), pinned by
        # `test_no_assembly_position_survives_a_squash` in the per-thread suite.
        assert pt._pending_ptr == -1
        assert pt.get_pc() == 0
        # do_squash() sets _next_status=Squashing immediately (combinational).
        assert pt.get_status() == FetchStatus.Squashing
        # Squashing -> Running (Priority 6) requires _tick_dispatch.
        # FetchCL only ticks eligible threads (Running, IcacheAccessComplete,
        # Idle, Squashing, TrapPending), so we trigger the transition directly
        # on the per-thread component.
        # After sim_tick(), @update_ff committed the pre-squash _next_status
        # (Idle) to _status, while do_squash set _next_status=Squashing.
        # _check_signals_and_update Priority 6 gates on _status (committed),
        # so we must manually commit Squashing to _status to simulate the
        # next @update_ff cycle.
        # ADR-0052 D9.4 deleted Priority 7 and with it the `FtqWait` this leg
        # used to land in: the squash transient resolves straight to Running,
        # and a cycle with nothing staged simply assembles nothing (D14 rule 1).
        pt._state_status = FetchStatus.Squashing
        fetch._pending_bc = None
        fetch._pending_bc_valid = False
        req = fetch._build_tick_req(0)
        pt._tick_dispatch(req)
        assert pt.get_status() == FetchStatus.Running

    def test_f101_decode_squash_calls_do_squash(self):
        """F-101: DecodeSquashToFetchReq via decode_squash_to_fetch calls pt.do_squash() with dec_squash_next_pc."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        ds_req = DecodeSquashToFetchReq(
            dec_squash_valid=True,
            dec_squash_next_pc=0x3000,
            dec_squash_tid=0,
        )
        fetch.decode_squash_to_fetch.method(ds_req)
        fetch.sim_tick()
        # ADR-0052 D16/D17: Fetch stores no PC any more, so a squash is not pinned
        # by the address it left behind but by the position it DESTROYS: the pointer
        # goes un-seated and `get_pc()` reports nothing.  The re-anchored address
        # arrives with the next target's fill (the seating law), pinned by
        # `test_no_assembly_position_survives_a_squash` in the per-thread suite.
        assert pt._pending_ptr == -1
        assert pt.get_pc() == 0
        assert pt.get_status() == FetchStatus.Squashing
        # Squashing -> Running (Priority 6) via _tick_dispatch (see f100:
        # ADR-0052 D9.4 deleted the `FtqWait` recovery arm this leg used to land
        # in).  Must manually commit Squashing to _status to simulate @update_ff.
        pt._state_status = FetchStatus.Squashing
        fetch._pending_bc = None
        fetch._pending_bc_valid = False
        req = fetch._build_tick_req(0)
        pt._tick_dispatch(req)
        assert pt.get_status() == FetchStatus.Running

    def test_f102_trap_pending_sets_flag(self):
        """F-102: When commit_info[tid].trapPending is True, FetchCL.tick() calls pt.set_trap_pending(True)."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        bc = make_backward_ctrl_bus()
        bc.commit_info[0].trapPending = True
        fetch.backward_ctrl(bc)
        fetch.sim_tick()
        # set_trap_pending(True) is called, which causes the per-thread
        # status to transition to TrapPending (processed and cleared in tick)
        assert pt.get_status() == FetchStatus.TrapPending

    def test_f103_decode_block_removed(self):
        """F-103: bc_decode_block_to_fetch is removed (Spec Change 6)."""
        bc = make_backward_ctrl_bus()
        assert not hasattr(bc, "bc_decode_block_to_fetch")

    def test_f104_decode_unblock_removed(self):
        """F-104: bc_decode_unblock_to_fetch is removed (Spec Change 6)."""
        bc = make_backward_ctrl_bus()
        assert not hasattr(bc, "bc_decode_unblock_to_fetch")

    def test_f105_commit_squash_priority_over_decode(self):
        """F-105: Both commit and decode squash in the same cycle: commit
        squash (Priority 2) takes priority over decode squash (Priority 4,
        "if not already squashing").  The decode squash is SKIPPED when a
        commit squash already fired for the same thread this cycle, so the
        fetch PC is the commit redirect (not the decode redirect).

        Regression for rv64ui-p-jal: without this priority guard, the
        decode squash overwrote the commit serializeAfter redirect
        (mret), skipping the JAL test block and deadlocking.
        """
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        bc = make_backward_ctrl_bus()
        bc.commit_info[0].squash = True
        bc.commit_info[0].pc = 0x2000
        fetch.backward_ctrl(bc)
        ds_req = DecodeSquashToFetchReq(
            dec_squash_valid=True,
            dec_squash_next_pc=0x3000,
            dec_squash_tid=0,
        )
        fetch.decode_squash_to_fetch.method(ds_req)
        fetch.sim_tick()
        # Commit squash (Priority 2) wins: decode squash (Priority 4) is
        # skipped because the thread is already squashing from commit.
        # ADR-0052 D16/D17: Fetch stores no PC any more, so a squash is not pinned
        # by the address it left behind but by the position it DESTROYS: the pointer
        # goes un-seated and `get_pc()` reports nothing.  The re-anchored address
        # arrives with the next target's fill (the seating law), pinned by
        # `test_no_assembly_position_survives_a_squash` in the per-thread suite.
        assert pt._pending_ptr == -1
        assert pt.get_pc() == 0
        assert pt.get_status() == FetchStatus.Squashing
        # Squashing -> Running (Priority 6) via _tick_dispatch (see f100:
        # ADR-0052 D9.4 deleted the `FtqWait` recovery arm this leg used to land
        # in).  Must manually commit Squashing to _status to simulate @update_ff.
        pt._state_status = FetchStatus.Squashing
        fetch._pending_bc = None
        fetch._pending_bc_valid = False
        req = fetch._build_tick_req(0)
        pt._tick_dispatch(req)
        assert pt.get_status() == FetchStatus.Running

    def test_f106_squash_redirects_pc(self):
        """F-106: After commit squash, per-thread PC is updated to commit_info[tid].pc."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        bc = make_backward_ctrl_bus()
        bc.commit_info[0].squash = True
        bc.commit_info[0].pc = 0x5000
        fetch.backward_ctrl(bc)
        fetch.sim_tick()
        # ADR-0052 D16/D17: Fetch stores no PC any more, so a squash is not pinned
        # by the address it left behind but by the position it DESTROYS: the pointer
        # goes un-seated and `get_pc()` reports nothing.  The re-anchored address
        # arrives with the next target's fill (the seating law), pinned by
        # `test_no_assembly_position_survives_a_squash` in the per-thread suite.
        assert pt._pending_ptr == -1
        assert pt.get_pc() == 0


    def test_f107_squash_clears_fetch_queue(self):
        """F-107: After commit squash, per-thread fetch queue is empty."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        pt.build_inst(pc=0x1004, next_pc=0x1008)
        # build_inst writes to _next_fetch_queue_count; get_fetch_queue_size
        # reads from _next_fetch_queue_count, so no sim_tick needed.
        assert pt.get_fetch_queue_size() == 2
        bc = make_backward_ctrl_bus()
        bc.commit_info[0].squash = True
        bc.commit_info[0].pc = 0x2000
        fetch.backward_ctrl(bc)
        fetch.sim_tick()
        assert pt.get_fetch_queue_size() == 0

    def test_f108_squash_sets_delayed_commit(self):
        """F-108: After commit squash, per-thread delayed_commit is set then cleared when Priority 6 resolves the Squashing transient (ADR-0052 D9.4 deleted the Squashing→FtqWait arm; it now goes straight to Running)."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        assert pt.get_delayed_commit() is False
        bc = make_backward_ctrl_bus()
        bc.commit_info[0].squash = True
        bc.commit_info[0].pc = 0x2000
        fetch.backward_ctrl(bc)
        fetch.sim_tick()
        # do_squash() sets delayed_commit=True
        assert pt.get_delayed_commit() is True
        # Squashing -> Running (Priority 6) clears delayed_commit.
        # FetchCL only ticks eligible threads, so we trigger the
        # transition directly via _tick_dispatch.
        # Must manually commit Squashing to _status to simulate @update_ff
        # (see f100 for explanation).
        pt._state_status = FetchStatus.Squashing
        fetch._pending_bc = None
        fetch._pending_bc_valid = False
        req = fetch._build_tick_req(0)
        pt._tick_dispatch(req)
        assert pt.get_delayed_commit() is False


# ======================================================================
# F-120: the Fetch -> BAC resteer leg, deleted on both sides
# ======================================================================


# F-120 / F-121 (`TestBACResteer`) were DELETED with ADR-0052 D16's ownership
# transfer: the Fetch -> BAC resteer leg — `pt_bac_resteer_req_valid/_pc/_bb_idx` on
# the per-thread response, `FetchCL._process_per_thread_resp`'s buffering of
# `FetchToBACResteerReq`, the `bac_resteer_to_bac` caller and its dispatch arm — no
# longer exists, so there is nothing left for these two pins to exercise.  A control
# miss is Decode's Case 1 alone (`decode_cl._initiate_decode_squash(...,
# is_branch_mispredict=False)`), and the general catcher is the continuity check
# (`decode_continuity_squashes`, want 0).
#
# #116 finished the leg: BAC's `bac_resteer_from_fetch` input, its
# `_pending_bac_resteer` buffer, the P0 consume leg, the ack response and THIS
# component's receiving half (`bac_resteer_from_bac` and its ack buffer) are gone,
# as is `o3/interfaces/fetch_bac_ifc.py`.  What remains here is not a test of the
# protocol but a test that the protocol cannot be half-resurrected, because that is
# the shape that hides a defect: an input with no producer stays green forever
# (#55's `btb_flush_req` is the same class, filed as a defect).


class TestResteerLegIsDeleted:
    """Each leg member is asserted absent by name, at the surface that would hold it."""

    def test_fetch_has_no_resteer_ports(self):
        fetch = make_fetch()
        for name in (
            "bac_resteer_to_bac",
            "bac_resteer_from_bac",
            "_pending_bac_resteer_ack",
            "_state_bac_resteer_ack_buf",
        ):
            assert not hasattr(fetch, name), f"{name} reappeared on FetchCL"

    def test_per_thread_fetch_has_no_resteering_state(self):
        pt = make_per_thread_fetch()
        for name in (
            "get_resteering",
            "_state_resteering",
            "_pending_resteering",
        ):
            assert not hasattr(pt, name), f"{name} reappeared on PerThreadFetchCL"

    def test_the_tick_response_carries_no_resteer_fields(self):
        resp = PerThreadFetchTickResp()
        for name in (
            "pt_new_resteering",
            "pt_bac_resteer_req_valid",
            "pt_bac_resteer_req_pc",
            "pt_bac_resteer_req_bb_idx",
        ):
            assert not hasattr(resp, name), f"{name} reappeared on the response"
            assert name not in resp.to_dict(), f"{name} reappeared in to_dict"

    def test_the_resteer_message_module_is_gone(self):
        """The module held nothing but the two resteer messages, so it goes with
        them — a file of dead dataclasses reads like a protocol that exists."""
        with pytest.raises(ModuleNotFoundError):
            import o3.interfaces.fetch_bac_ifc  # noqa: F401


class TestNoCacheLineSurfaceOnTheResponse:
    """#111: `pt_new_cache_line_valid` / `_pc` were the response's last
    "cache line" names, and both were written a constant at every assembly
    site.  The getters that used to read them returned literals and were
    deleted as false statements about live state (three Fetch tests then
    asserted those literals); the fields outlived the getters.  A field that
    can report exactly one value is not a fact about the machine."""

    def test_the_response_has_no_cache_line_fields(self):
        resp = PerThreadFetchTickResp()
        for name in ("pt_new_cache_line_valid", "pt_new_cache_line_pc"):
            assert not hasattr(resp, name), f"{name} reappeared on the response"
            assert name not in resp.to_dict(), f"{name} reappeared in to_dict"
            assert name not in PerThreadFetchTickResp.__dataclass_fields__

    def test_nothing_in_the_model_writes_a_cache_line_field_any_more(self):
        import inspect

        from o3 import per_thread_fetch_cl as ptmod

        src = inspect.getsource(ptmod)
        assert "pt_new_cache_line" not in src, (
            "the response fields are gone; a writer left behind would be "
            "silently dropped, which is worse than a compile error"
        )


# ======================================================================
# F-140: _drain_fetch_queues()
# ======================================================================


class TestDrainFetchQueues:
    """F-140 through F-150: _drain_fetch_queues() tests (Section 2.7)."""

    def test_f140_drain_assigns_seqnum(self):
        """F-140: Drained instructions get global sequence numbers."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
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
            # Commit pending FQ push before next iteration (Layer 4 → 5)
            fetch.up_fetch()
        decode_req = FetchToDecodeReq(fd_tid_sel=0, fd_tid_sel_valid=True)
        fetch._drain_fetch_queues(decode_req)
        # Check the buffered request (dispatched by up_dispatch)
        assert fetch._next_caller_fetch_to_decode_valid is True
        req = fetch._next_caller_fetch_to_decode_req
        assert req.fd_insts[0].fd_inst_seqnum == 1
        assert req.fd_insts[1].fd_inst_seqnum == 2

    def test_f141_drain_respects_decode_width(self):
        """F-141: At most decode_width instructions drained per cycle."""
        fetch = make_fetch(cfg_decode_width=2)
        pt = fetch._cfg_per_thread[0]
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
            # Commit pending FQ push before next iteration (Layer 4 → 5)
            fetch.up_fetch()
        decode_req = FetchToDecodeReq(fd_tid_sel=0, fd_tid_sel_valid=True)
        fetch._drain_fetch_queues(decode_req)
        assert fetch._next_caller_fetch_to_decode_valid is True
        assert fetch._next_caller_fetch_to_decode_req.fd_size == 2

    def test_f142_drain_respects_decode_stall(self):
        """F-142: No drain when decode stall is set."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._next_status = FetchStatus.Running
        pt._next_pc = 0x1000
        pt.build_inst(pc=0x1000, next_pc=0x1004)
        # Move from per-thread ring buffer to shared pool
        while pt.get_fetch_queue_size() > 0:
            insts = pt.drain_fetch_queue(1)
            for inst in insts:
                fetch._fq_push_tail(0, inst)
        fetch._next_stalls_decode[0] = True
        decode_req = FetchToDecodeReq(fd_tid_sel=0, fd_tid_sel_valid=True)
        fetch._drain_fetch_queues(decode_req)
        assert fetch._next_caller_fetch_to_decode_valid is False    # f143 removed 2026-10-01: drain-stall gating deleted with the drain FSM.

# ======================================================================
# F-160: _drain_fetch_queues() — Pull model (Spec Change 7)
# ======================================================================


class TestDrainFetchQueuesPullModel:
    """F-160 through F-175: _drain_fetch_queues() pull model tests (Spec Change 7).

    Drain is now pull-based: Decode selects thread via fd_tid_sel +
    fd_tid_sel_valid. Fetch drains that thread's queue in response.
    All instructions in one beat are from the same thread.
    """

    def _push_insts_to_fq(self, fetch, tid, count, base_pc=0x1000):
        """Helper: push instructions to shared fetchQueue for a thread."""
        pt = fetch._cfg_per_thread[tid]
        for i in range(count):
            pt.build_inst(pc=base_pc + i * 4, next_pc=base_pc + (i + 1) * 4)
        # Move from per-thread ring buffer to shared pool
        while pt.get_fetch_queue_size() > 0:
            insts = pt.drain_fetch_queue(1)
            for inst in insts:
                fetch._fq_push_tail(tid, inst)
            # Commit pending FQ push before next iteration (Layer 4 → 5)
            fetch.up_fetch()

    def test_f160_no_drain_without_tid_sel_valid(self):
        """F-160: No drain when fd_tid_sel_valid is False (pull model)."""
        fetch = make_fetch()
        self._push_insts_to_fq(fetch, 0, 3)
        # Call drain WITHOUT decode selecting a thread
        fetch._drain_fetch_queues()
        # No request should be buffered (pull model: Decode must select)
        assert fetch._next_caller_fetch_to_decode_valid is False

    def test_f161_drain_when_tid_sel_valid(self):
        """F-161: Drain occurs when fd_tid_sel_valid is True (pull model)."""
        fetch = make_fetch()
        self._push_insts_to_fq(fetch, 0, 3)
        # Decode selects thread 0
        decode_req = FetchToDecodeReq(fd_tid_sel=0, fd_tid_sel_valid=True)
        fetch._drain_fetch_queues(decode_req)
        assert fetch._next_caller_fetch_to_decode_valid is True
        req = fetch._next_caller_fetch_to_decode_req
        assert req.fd_size == 3
        assert req.fd_tid == 0

    def test_f162_all_insts_same_thread(self):
        """F-162: All instructions in one beat are from the same thread."""
        fetch = make_fetch(cfg_max_threads=2)
        self._push_insts_to_fq(fetch, 0, 2, base_pc=0x1000)
        self._push_insts_to_fq(fetch, 1, 2, base_pc=0x2000)
        # Decode selects thread 0
        decode_req = FetchToDecodeReq(fd_tid_sel=0, fd_tid_sel_valid=True)
        fetch._drain_fetch_queues(decode_req)
        assert fetch._next_caller_fetch_to_decode_valid is True
        req = fetch._next_caller_fetch_to_decode_req
        assert req.fd_tid == 0
        for i in range(req.fd_size):
            assert req.fd_insts[i].fd_inst_tid == 0

    def test_f163_drain_only_selected_thread(self):
        """F-163: Only the selected thread's queue is drained."""
        fetch = make_fetch(cfg_max_threads=2)
        self._push_insts_to_fq(fetch, 0, 2, base_pc=0x1000)
        self._push_insts_to_fq(fetch, 1, 2, base_pc=0x2000)
        # Decode selects thread 1
        decode_req = FetchToDecodeReq(fd_tid_sel=1, fd_tid_sel_valid=True)
        fetch._drain_fetch_queues(decode_req)
        assert fetch._next_caller_fetch_to_decode_valid is True
        req = fetch._next_caller_fetch_to_decode_req
        assert req.fd_tid == 1
        assert req.fd_size == 2
        for i in range(req.fd_size):
            assert req.fd_insts[i].fd_inst_tid == 1
        # Thread 0's queue should still have its instructions
        assert fetch._fq_not_empty(0) is True

    def test_f164_drain_respects_decode_width(self):
        """F-164: At most decode_width instructions drained per beat."""
        fetch = make_fetch(cfg_decode_width=2)
        self._push_insts_to_fq(fetch, 0, 5)
        decode_req = FetchToDecodeReq(fd_tid_sel=0, fd_tid_sel_valid=True)
        fetch._drain_fetch_queues(decode_req)
        assert fetch._next_caller_fetch_to_decode_valid is True
        assert fetch._next_caller_fetch_to_decode_req.fd_size == 2

    def test_f165_drain_empty_selected_thread(self):
        """F-165: No drain when selected thread has empty queue."""
        fetch = make_fetch(cfg_max_threads=2)
        self._push_insts_to_fq(fetch, 0, 2)
        # Decode selects thread 1 which has no instructions
        decode_req = FetchToDecodeReq(fd_tid_sel=1, fd_tid_sel_valid=True)
        fetch._drain_fetch_queues(decode_req)
        assert fetch._next_caller_fetch_to_decode_valid is False

    def test_f166_per_thread_status_always_provided(self):
        """F-166: Per-thread status (not_empty, count, not_full) is always in the request."""
        fetch = make_fetch(cfg_max_threads=2)
        self._push_insts_to_fq(fetch, 0, 2)
        # Verify per-thread status is populated in the drain request
        decode_req = FetchToDecodeReq(fd_tid_sel=0, fd_tid_sel_valid=True)
        fetch._drain_fetch_queues(decode_req)
        assert fetch._next_caller_fetch_to_decode_valid is True
        req = fetch._next_caller_fetch_to_decode_req
        # Per-thread status should be present
        assert len(req.fd_tid_not_empty) == 2
        assert len(req.fd_tid_count) == 2
        assert len(req.fd_tid_not_full) == 2
        # Thread 0 was drained, so it's now empty
        assert req.fd_tid_not_empty[0] is False
        assert req.fd_tid_count[0] == 0
        # Thread 1 was never populated
        assert req.fd_tid_not_empty[1] is False
        assert req.fd_tid_count[1] == 0

    def test_f167_drain_assigns_seqnum(self):
        """F-167: Drained instructions get global sequence numbers (pull model)."""
        fetch = make_fetch()
        self._push_insts_to_fq(fetch, 0, 2)
        decode_req = FetchToDecodeReq(fd_tid_sel=0, fd_tid_sel_valid=True)
        fetch._drain_fetch_queues(decode_req)
        assert fetch._next_caller_fetch_to_decode_valid is True
        req = fetch._next_caller_fetch_to_decode_req
        assert req.fd_insts[0].fd_inst_seqnum == 1
        assert req.fd_insts[1].fd_inst_seqnum == 2

    def test_f168_no_drain_priority_counter(self):
        """F-168: _drain_priority_counter is removed (pull model)."""
        fetch = make_fetch()
        # The old round-robin drain counter should not exist
        assert not hasattr(fetch, "_drain_priority_counter")

    def test_f169_drain_respects_decode_stall_pull(self):
        """F-169: No drain when decode stall is set (pull model)."""
        fetch = make_fetch()
        self._push_insts_to_fq(fetch, 0, 2)
        fetch._next_stalls_decode[0] = True
        decode_req = FetchToDecodeReq(fd_tid_sel=0, fd_tid_sel_valid=True)
        fetch._drain_fetch_queues(decode_req)
        assert fetch._next_caller_fetch_to_decode_valid is False    # f170 removed 2026-10-01: drain-stall gating deleted with the drain FSM.

# ======================================================================
# F-200: Spec change 4 — Signal renames
# ======================================================================


class TestSignalRenames:
    """F-200 through F-205: Signal renames fq_count→fd_tid_count etc (Change 4)."""

    def test_f200_fetch_to_decode_has_fd_tid_count(self):
        """F-200: FetchToDecodeReq has fd_tid_count (new name)."""
        from o3.interfaces.fetch_decode_ifc import FetchToDecodeReq

        req = FetchToDecodeReq()
        assert hasattr(req, "fd_tid_count")

    def test_f201_fetch_to_decode_no_fq_count(self):
        """F-201: FetchToDecodeReq no longer has fq_count (old name removed)."""
        from o3.interfaces.fetch_decode_ifc import FetchToDecodeReq

        req = FetchToDecodeReq()
        assert not hasattr(
            req, "fq_count"
        ), "fq_count should be removed, renamed to fd_tid_count"

    def test_f202_fetch_to_decode_no_fq_not_empty(self):
        """F-202: FetchToDecodeReq no longer has fq_not_empty (old name removed)."""
        from o3.interfaces.fetch_decode_ifc import FetchToDecodeReq

        req = FetchToDecodeReq()
        assert not hasattr(
            req, "fq_not_empty"
        ), "fq_not_empty should be removed, renamed to fd_tid_not_empty"

    def test_f203_fetch_to_decode_no_fq_not_full(self):
        """F-203: FetchToDecodeReq no longer has fq_not_full (old name removed)."""
        from o3.interfaces.fetch_decode_ifc import FetchToDecodeReq

        req = FetchToDecodeReq()
        assert not hasattr(
            req, "fq_not_full"
        ), "fq_not_full should be removed, renamed to fd_tid_not_full"


# ======================================================================
# F-300: Spec Change 6 — Backward bus restructure
# ======================================================================


class TestCommitInfo:
    """F-300 through F-310: CommitInfo dataclass tests (Spec Change 6)."""

    def test_f300_commit_info_defaults(self):
        """F-300: CommitInfo has correct default values."""
        ci = CommitInfo()
        assert ci.squash is False
        assert ci.pc == 0
        assert ci.mispredictInst is None
        assert ci.doneSeqNum == 0
        assert ci.branchTaken is False
        assert ci.interruptPending is False
        assert ci.clearInterrupt is False
        assert ci.trapPending is False

    def test_f301_commit_info_squash_and_pc(self):
        """F-301: CommitInfo squash and pc can be set."""
        ci = CommitInfo(squash=True, pc=0x2000)
        assert ci.squash is True
        assert ci.pc == 0x2000

    def test_f302_commit_info_interrupt_flags(self):
        """F-302: CommitInfo interrupt/trap flags can be set."""
        ci = CommitInfo(
            interruptPending=True, trapPending=True, clearInterrupt=True
        )
        assert ci.interruptPending is True
        assert ci.trapPending is True
        assert ci.clearInterrupt is True

    def test_f303_commit_info_to_dict(self):
        """F-303: CommitInfo serializes to dict correctly."""
        ci = CommitInfo(squash=True, pc=0x1000)
        d = ci.to_dict()
        assert d["squash"] is True
        assert d["pc"] == 0x1000
        assert d["mispredictInst"] is None

    def test_f304_commit_info_from_dict(self):
        """F-304: CommitInfo deserializes from dict correctly."""
        d = {"squash": True, "pc": 0x2000, "interruptPending": True}
        ci = CommitInfo.from_dict(d)
        assert ci.squash is True
        assert ci.pc == 0x2000
        assert ci.interruptPending is True


class TestBackwardCtrlBusRestructure:
    """F-320 through F-340: BackwardCtrlBus restructure tests (Spec Change 6)."""

    def test_f320_bc_has_commit_info(self):
        """F-320: BackwardCtrlBus has commit_info list."""
        bc = make_backward_ctrl_bus()
        assert hasattr(bc, "commit_info")
        assert isinstance(bc.commit_info, list)

    def test_f321_bc_no_dec_to_fetch(self):
        """F-321: BackwardCtrlBus no longer has dec_to_fetch (decode squash via decode_squash_to_fetch interface)."""
        bc = make_backward_ctrl_bus()
        assert not hasattr(bc, "dec_to_fetch")

    def test_f323_bc_no_old_flat_arrays(self):
        """F-323: BackwardCtrlBus no longer has old flat arrays."""
        bc = make_backward_ctrl_bus()
        assert not hasattr(bc, "bc_fetch_squash")
        assert not hasattr(bc, "bc_fetch_next_pc")
        assert not hasattr(bc, "bc_commit_pc")
        assert not hasattr(bc, "bc_mispredict_inst")
        assert not hasattr(bc, "bc_squash_inst")
        assert not hasattr(bc, "bc_branch_taken")
        assert not hasattr(bc, "bc_interrupt_pending")
        assert not hasattr(bc, "bc_clear_interrupt")
        assert not hasattr(bc, "bc_trap_pending")
        assert not hasattr(bc, "bc_decode_squash_to_fetch")
        assert not hasattr(bc, "bc_decode_squash_inst_to_fetch")
        assert not hasattr(bc, "bc_decode_next_pc")
        assert not hasattr(bc, "bc_decode_block_to_fetch")
        assert not hasattr(bc, "bc_decode_unblock_to_fetch")

    def test_f324_bc_commit_info_per_thread(self):
        """F-324: BackwardCtrlBus commit_info has per-thread CommitInfo entries."""
        bc = make_backward_ctrl_bus()
        for ci in bc.commit_info:
            assert isinstance(ci, CommitInfo)

    def test_f325_bc_no_dec_to_fetch_per_thread(self):
        """F-325: BackwardCtrlBus no longer has dec_to_fetch (decode squash via decode_squash_to_fetch interface)."""
        bc = make_backward_ctrl_bus()
        assert not hasattr(bc, "dec_to_fetch")

    def test_f327_bc_commit_info_squash_triggers_squash(self):
        """F-327: Setting commit_info[tid].squash triggers do_squash in FetchCL."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        bc = make_backward_ctrl_bus()
        bc.commit_info[0] = CommitInfo(squash=True, pc=0xABCD)
        fetch.backward_ctrl(bc)
        fetch.sim_tick()
        # ADR-0052 D16/D17: Fetch stores no PC any more, so a squash is not pinned
        # by the address it left behind but by the position it DESTROYS: the pointer
        # goes un-seated and `get_pc()` reports nothing.  The re-anchored address
        # arrives with the next target's fill (the seating law), pinned by
        # `test_no_assembly_position_survives_a_squash` in the per-thread suite.
        assert pt._pending_ptr == -1
        assert pt.get_pc() == 0


    def test_f328_decode_squash_to_fetch_triggers_squash(self):
        """F-328: DecodeSquashToFetchReq via decode_squash_to_fetch interface triggers do_squash in FetchCL."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        ds_req = DecodeSquashToFetchReq(
            dec_squash_valid=True,
            dec_squash_next_pc=0xBEEF,
            dec_squash_tid=0,
        )
        fetch.decode_squash_to_fetch.method(ds_req)
        fetch.sim_tick()
        # ADR-0052 D16/D17: Fetch stores no PC any more, so a squash is not pinned
        # by the address it left behind but by the position it DESTROYS: the pointer
        # goes un-seated and `get_pc()` reports nothing.  The re-anchored address
        # arrives with the next target's fill (the seating law), pinned by
        # `test_no_assembly_position_survives_a_squash` in the per-thread suite.
        assert pt._pending_ptr == -1
        assert pt.get_pc() == 0
        # f329 removed 2026-10-01: drain-stall gating deleted with the drain FSM.

    def test_f330_bc_commit_info_interrupt(self):
        """F-330: commit_info[tid].interruptPending triggers set_interrupt_pending.

        CL discipline: @update_once (up_dispatch) processes the backward ctrl
        bus and calls set_interrupt_pending(True), which writes
        _pending_interrupt_pending. @update_ff commits this to
        _state_interrupt_pending on the NEXT sim_tick. After one sim_tick,
        check _pending_interrupt_pending for same-cycle visibility.
        """
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        bc = make_backward_ctrl_bus()
        bc.commit_info[0] = CommitInfo(interruptPending=True)
        fetch.backward_ctrl(bc)
        fetch.sim_tick()
        assert pt._pending_interrupt_pending is True

    def test_f331_bc_commit_info_clear_interrupt(self):
        """F-331: commit_info[tid].clearInterrupt clears interrupt."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        pt._state_status = FetchStatus.Running
        pt._pending_ptr = 8  # D16: a seated assembly position
        pt._state_interrupt_pending = True
        bc = make_backward_ctrl_bus()
        bc.commit_info[0] = CommitInfo(clearInterrupt=True)
        fetch.backward_ctrl(bc)
        fetch.sim_tick()
        assert pt._state_interrupt_pending is False

    def test_f332_bc_to_dict_roundtrip(self):
        """F-332: BackwardCtrlBus to_dict/from_dict roundtrip preserves new fields."""
        bc = make_backward_ctrl_bus()
        bc.commit_info[0] = CommitInfo(
            squash=True, pc=0x1000, interruptPending=True
        )
        d = bc.to_dict()
        bc2 = type(bc).from_dict(d)
        assert bc2.commit_info[0].squash is True
        assert bc2.commit_info[0].pc == 0x1000
        assert bc2.commit_info[0].interruptPending is True


# ======================================================================
# F-9: Design parameters maxFTPerCycle and maxTakenPredPerCycle (Spec Change 9)
# ======================================================================


class TestDesignParameters:
    """Spec Change 9: maxFTPerCycle and maxTakenPredPerCycle params."""

    def test_f340_max_ft_per_cycle_exists(self):
        """F-340: O3Params has maxFTPerCycle attribute."""
        from o3.params import O3Params

        assert hasattr(O3Params, "maxFTPerCycle")

    def test_f341_max_ft_per_cycle_default(self):
        """F-341: O3Params.maxFTPerCycle defaults to 1.

        Amended with ADR-0021 Step 2 (ruling S18): BAC v2 §9 generates one FT
        per cycle, and that value was already asserted by
        BACV2/test_bac_v2_cl.py while this test pinned the stale v1 number 4.
        """
        from o3.params import O3Params

        assert O3Params.maxFTPerCycle == 1

    def test_f342_max_taken_pred_per_cycle_exists(self):
        """F-342: O3Params has maxTakenPredPerCycle attribute."""
        from o3.params import O3Params

        assert hasattr(O3Params, "maxTakenPredPerCycle")

    def test_f343_max_taken_pred_per_cycle_default(self):
        """F-343: O3Params.maxTakenPredPerCycle defaults to 1."""
        from o3.params import O3Params

        assert O3Params.maxTakenPredPerCycle == 1


# ======================================================================
# Mark ① must not depend on BTB residency (BAC v2 §0 OPEN DECISION,
# resolved 2026-09-22; requirement 4)
# ======================================================================


class TestFTExitPreDecodeFacts:
    """The facts Fetch's pre-decode supplies per instruction, now that the
    block-end mark built on top of them is gone.

    The deleted mark ① was `is_exit ∧ ftq_is_branch` (plus Fetch's own
    `is_branch`, BAC v2 §0 candidate (c)); Fix 6 (plan-set remove-v1 step 3)
    removed the whole chain, so `fd_inst_end_of_bb` no longer exists on the
    interface.  What MUST survive is the pre-decode itself, because every
    remaining consumer reads it:

    * `fd_inst_is_branch` — the per-instruction control-transfer fact, set for
      every instruction from Fetch's own pyisa pre-decode.  It drives the
      §2.3 control-miss re-expression (`pred_taken ∧ ¬is_branch`, which is the
      one that replaced the old always-false `¬is_branch ∧ end_of_bb ∧
      pred_taken`);
    * `fd_inst_pred_taken` — exit-scoped (delta §2.1): ONLY the FT's exit
      instruction inherits the FT-level prediction, which is what makes the
      `>=` exit test (delta §5.2, the F-29 ruling) load-bearing.

    These are the facts the deleted tests were standing on; the assertions are
    about the pre-decode rather than about a bit that no longer rides the bus.
    """

    # `c.j 0` — a 16-bit compressed unconditional jump (all-immediate-zero).
    C_J = 0xA001
    # `addi x1, x1, 0` — a plain non-control instruction (0x00008093).
    ADDI = 0x00008093

    def _inst_at_ft_exit(self, pt, insn, **kw):
        """Build the FT's EXIT instruction from real encoding bytes."""
        # ADR-0052 D16: the exit is stated as a POSITION (window 0x1000, last
        # granule slot 0), not as an address this stage compares its PC against.
        return pt.build_inst(
            pc=0x1000, next_pc=0x1002, machInst=insn,
            stamp_window_base=0x1000, stamp_term_slot=0, **kw
        )

    def test_a_non_resident_control_transfer_at_the_ft_exit_is_a_branch(self):
        """`stamp_is_branch=0` (the BTB has no record) but the exit instruction
        IS a control transfer: the pre-decode fact must still be there."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        inst = self._inst_at_ft_exit(pt, self.C_J, stamp_is_branch=False)
        assert inst.fd_inst_is_branch is True, (
            "pre-decode must see a control transfer in c.j"
        )

    def test_a_plain_instruction_at_the_ft_exit_is_not_a_branch(self):
        """The negative control: the same FT shape with a non-control exit."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        inst = self._inst_at_ft_exit(pt, self.ADDI, stamp_is_branch=False)
        assert inst.fd_inst_is_branch is False

    def test_the_ft_prediction_is_exit_scoped(self):
        """Exit-scoping is preserved: a control transfer that is NOT the FT's
        exit (`is_exit` false) must not inherit the FT-level prediction."""
        fetch = make_fetch()
        pt = fetch._cfg_per_thread[0]
        inst = pt.build_inst(
            pc=0x1000, next_pc=0x1002, machInst=self.C_J,
            stamp_window_base=0x1000, stamp_term_slot=3,
            stamp_is_branch=False,
            stamp_term_kind=int(TermKind.TAKEN),
        )
        assert inst.fd_inst_is_branch is True
        assert inst.fd_inst_pred_taken is False, (
            "a mid-FT control transfer must not inherit the FT prediction "
            "(delta §2.1: the prediction is exit-scoped)"
        )


# ======================================================================
# Assertion A — no BB is left unmarked (BAC v2 §0.1 requirement 4)
# ======================================================================


def _hist_is_reachable(bac, bb_idx):
    """The BPU's LIST-POSITION assertion-A predicate, read from the live DUT.

    `not is_reachable(tid, bb_idx)` IS assertion A (review §11 F-57/F-65): the
    `hist` list is in age order (head = oldest) and `is_reachable` walks it, so
    this is the same function the counter is built from -- not a re-derivation.
    """
    return bool(bac.bpu.hist_is_reachable(0, bb_idx))


def _rv64ui_p_add_elf():
    import os

    # Fetch/ -> o3-block-tests/ -> pymtl3/ -> pyo3/
    pyo3 = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..")
    )
    elf = os.path.join(pyo3, "riscv-tests", "isa", "rv64ui-p-add")
    return elf if os.path.isfile(elf) else None


class TestAssertionANoBBLeftUnmarked:
    """**The §3.3 release rule, end to end.**  Every row the commit stream
    advances past must be reachable from the hist head at the moment it is
    named -- the LIST-POSITION form of assertion A (BAC v2 §0.1 req 4,
    re-specified per review §11 F-57/F-65) -- so the `bb_idx`-disagreement
    release rule (req 2) can never free a row that is still live.

    **This guard used to be a MARK guard and is not one any more.**  Fix 6
    (2026-09-22, plan-set remove-v1 step 3) deleted the whole
    `end_of_bb` chain: Fetch's mark (1), the `fd_inst`/`dr_inst`/`ri_inst`
    propagation, the ROB bit, and the BAC/BPU carriers.  The `!=` rule keys
    on the `bb_idx` disagreement ALONE -- no end-of-BB discriminator
    participates -- so "was this row marked?" is no longer a question the
    design asks, and a guard that spells the rule the old way is dead code
    as a measurement (its predicate could only ever be trivially true).
    What is measured here instead is the row-IDENTITY transition the release
    rule actually consumes: for every commit-to-commit `bb_idx` change, the
    superseded row must still have been on the live list when it was named.

    **REPAIRED 2026-09-22 (review §11 F-61; corrects F-55).**  The guard used
    to `break` its loop on `dut.halted` while the BPU's `_pending_update` slot
    drains only at `sim_tick`, so the entire tail after the halt -- where most
    of the row transitions happen -- was never observed.  Measured:

        no post-halt flush : 470 events, distinct rows [0, 1, 2]   <- 3 rows
        flush of 200 cycles: 575 events, distinct rows [0..3, 9..16] <- 12

    So the old guard's horizon was an artifact of the PROBE, not a property of
    the design, and "every superseded row was marked" was trivially satisfied
    on a 3-row premise.  `POST_HALT_FLUSH` closes that gap: the guard now
    measures the same quantity the counter does, over a horizon that reaches
    more than three rows.

    **Both of the numbers this class used to quote are WITHDRAWN** (review §11
    F-58/F-59): "22 of 31" / "18 of 32" rested on `assertion_a_unmarked`, whose
    mark register was never assigned, and on the row-transition form's index
    proxy, which the pool's slot reuse makes unsound.  The `xfail(strict)`
    marker is gone with them: it claimed XPASS while describing a plan (Part 1)
    that rulings I2/I3 had already DELETED, so it was wrong in both directions.
    What survives is the `marked` set this guard computes from its own probe --
    a direct measurement, independent of both withdrawn counters.
    """

    MAX_CYCLES = 12000
    #: Post-halt cycles to keep ticking.  The BPU's `_pending_update` slot
    #: drains at `sim_tick`, so the halt boundary must not truncate the
    #: observation window (F-61).  Measured: 200 takes the horizon from 3
    #: distinct rows to 12; the row set is already closed by ~60.
    POST_HALT_FLUSH = 200

    def test_rv64ui_p_add_leaves_no_bb_unmarked(self):
        elf = _rv64ui_p_add_elf()
        if elf is None:
            pytest.skip("riscv-tests ELF rv64ui-p-add not built")

        import os
        import sys

        # The core tree this block-test dir's conftest already put on sys.path.
        from o3_testbench.o3_core_bare_metal_tb_cl import (  # noqa: E402
            O3CoreBareMetalTbCL,
            read_elf_entry,
        )
        from pymtl3 import DefaultPassGroup  # noqa: E402

        os.environ.pop("PYO3_V1_FRONTEND", None)
        dut = O3CoreBareMetalTbCL(
            exit_addr=0x80001000, max_threads=1, mem_latency=0,
            tlb_latency=0, max_cycles=self.MAX_CYCLES,
            cfg_initial_pc=read_elf_entry(elf),
        )
        dut.apply(DefaultPassGroup())
        bac = dut.core.frontend.bac
        rob = dut.core.control.rob
        commit = dut.core.control.commit

        events = []
        orig_tick = bac.tick_req_ifc.method.method

        def wrapped(req):
            bb = req.bc_commit_bb_idx[0]
            # Fix 6: the event is `{valid, tid, bb_idx}` -- the former
            # `bc_commit_end_of_bb` BB-end mark is removed from the carrier.
            # What the guard records is which ROW the commit named, and
            # whether that row was live at the moment it was named (the
            # list-position form of assertion A).
            if bb is not None:
                events.append((bb, bool(_hist_is_reachable(bac, bb))))
            return orig_tick(req)

        bac.tick_req_ifc.method.method = wrapped
        dut.sim_reset()
        dut.wire_handlers()
        dut.load_elf(elf)

        commits = []
        prev = commit._state_last_committed_seqnum[0]

        def sample():
            """The retiring head ROB entry, if one retired this cycle."""
            if rob._state_count[0] <= 0:
                return None
            hp = rob._state_head_ptr[0] % rob._cfg_rob_size
            e = rob._state_rob_entries[hp]
            return (e.pc, e.bb_idx)

        last_sn = prev
        for _ in range(self.MAX_CYCLES):
            if dut.halted:
                break
            head = sample()
            dut.sim_tick()
            sn = commit._state_last_committed_seqnum[0]
            if sn != last_sn and head is not None:
                commits.append(head)
                last_sn = sn

        # F-61: the halt does NOT end the observation window -- `_pending_update`
        # drains at `sim_tick`, so keep ticking and keep sampling.
        for _ in range(self.POST_HALT_FLUSH):
            head = sample()
            dut.sim_tick()
            sn = commit._state_last_committed_seqnum[0]
            if sn != last_sn and head is not None:
                commits.append(head)
                last_sn = sn

        assert commits, "the core committed nothing"

        # --- assertion A, LIST-POSITION form, measured on the EVENT ---------
        # Every commit event that carried a `bb_idx` must have named a row that
        # was ON the live list.  This is the SAME predicate the BPU's counter
        # is built from (`not is_reachable`), read here at the whole-core
        # level -- the only level that sees a row the commit stream supersedes
        # after the pool has recycled its slot.
        named_events = [(bb, ok) for bb, ok in events if ok is not None]
        violations = [
            (bb, hex(commits[i][0]) if i < len(commits) else "?")
            for i, (bb, ok) in enumerate(named_events)
            if not ok
        ]

        # --- non-degeneracy (F-61), on the row transitions ------------------
        # The rule's own quantity: every commit-to-commit `bb_idx` CHANGE
        # supersedes the previous row, and every row the stream supersedes
        # must be one the events named (otherwise the rule is consuming a
        # transition it never saw).  A 3-row premise would satisfy that
        # trivially, so the guard proves its horizon.
        transitions = [
            (i, commits[i - 1][1])
            for i in range(1, len(commits))
            if commits[i][1] != commits[i - 1][1]
        ]
        named_rows = set(bb for bb, _ in named_events)
        distinct = sorted(set(c[1] for c in commits))
        assert len(distinct) > 3, (
            f"the guard's horizon is degenerate: only {len(distinct)} distinct "
            f"rows ({distinct}) reached the commit stream -- the post-halt "
            f"flush is not doing its job (F-61)"
        )
        unnamed = [t for t in transitions if t[1] not in named_rows]
        assert not unnamed, (
            f"{len(unnamed)} of {len(transitions)} superseded rows were never "
            f"named by a commit event (the commit carries no valid bb_idx): "
            f"req 4 requires every ROB commit to carry one. First: "
            f"{[(i, row) for i, row in unnamed[:5]]}"
        )
        assert not violations, (
            f"ASSERTION A violated: {len(violations)} of "
            f"{len(named_events)} commit events named a row NOT reachable from "
            f"the hist head -- the release rule can free a live row. First: "
            f"{violations[:5]}"
        )


class TestHeldIcacheRequestClear:
    """Plan-set 2026-10-25 #129: the held request is cleared per THREAD.

    The one pending caller-request slot carries the tid it was requested for
    (`icache_req_tid`).  A squash destroys ONLY that thread's ledger, so the
    clear must match on tid: an unconditional clear would drop a live request
    for another thread, orphaning its still-Allocated entry (txn_id = index)
    and the cursor advance that named it.
    """

    @staticmethod
    def _fetch_with_held_request(tid):
        from o3.interfaces.fetch_icache_ifc import FetchToICacheReq

        fetch = make_fetch(cfg_max_threads=2)
        fetch._pending_caller_icache_req = FetchToICacheReq(
            icache_req_valid=True,
            icache_req_vaddr=0x1000,
            icache_req_tid=tid,
            icache_req_txn_id=3,
        )
        fetch._pending_caller_icache_req_valid = True
        return fetch

    def test_a_commit_squash_of_another_thread_keeps_the_hold(self):
        fetch = self._fetch_with_held_request(tid=0)

        fetch._clear_held_icache_req(1)

        assert fetch._pending_caller_icache_req_valid is True, (
            "a squash of tid 1 dropped the request held for tid 0"
        )
        assert fetch._pending_caller_icache_req.icache_req_txn_id == 3

    def test_a_squash_of_the_naming_thread_clears_the_hold(self):
        fetch = self._fetch_with_held_request(tid=1)

        fetch._clear_held_icache_req(1)

        assert fetch._pending_caller_icache_req_valid is False
        assert fetch._pending_caller_icache_req is None

    def test_a_squash_of_the_naming_thread_frees_the_unsent_entry(self):
        """The held request was never sent, so no response will drain it.

        `_icache_buf_squash` marks an Allocated entry Discarded and relies on
        its response to free the slot.  A held request has no response coming;
        dropping it without freeing the entry leaks a PDB slot until reset.
        """
        from o3.per_thread_fetch_cl import _ICacheBufState

        fetch = self._fetch_with_held_request(tid=1)
        pt = fetch._cfg_per_thread[1]
        txn = fetch._pending_caller_icache_req.icache_req_txn_id
        # The state the thread's squash leaves for an unsent request.
        pt._pending_next_icache_buf_state[txn] = _ICacheBufState.Discarded
        pt._pending_next_icache_buf_next[txn] = 0
        pt._pending_next_icache_buf_head = 0
        pt._pending_next_icache_buf_tail = 0
        pt._pending_next_icache_buf_count = 0

        fetch._clear_held_icache_req(1)

        assert (
            pt._pending_next_icache_buf_state[txn] == _ICacheBufState.Free
        ), (
            "the held request's unsent ledger entry leaked: the squash marked "
            "it Discarded and no response will ever drain it"
        )
        assert pt._pending_next_icache_free_list_head == txn, (
            "the freed entry is not back on the free list"
        )


# ======================================================================
# Q12: the fence.i flush raise — the Fetch leg
# (ICache_Block_Spec §3.8/§5.6; plan-set 2026-10-31)
# ======================================================================


class TestFenceIFlushRaiseAtFetch:
    """The Fetch leg of the Q12 flush wiring.

    A backward-bus beat carrying `CommitInfo.icacheFlush` (the one-beat
    event Commit raises on a fence.i squash fire) must produce exactly ONE
    `ICacheFlushReq` with type `FLUSH_INVALIDATE_ALL` on `icache_flush`.
    The raise is keyed on the FLAG, not on `commit_info.squash`, so
    repeated squash signals for the same fence cannot re-raise it, and a
    non-fence.i squash / a retiring store produce no request at all.
    """

    @staticmethod
    def _fetch_with_flush_recorder(ready=None):
        fetch = make_fetch()
        calls = []

        def _rec(req):
            calls.append(req)

        # A bare FetchCL leaves `icache_flush` unwired and the dispatch
        # guard (`rdy.method is not None`) makes the raise a silent no-op;
        # bind a recorder + a rdy to observe it at the boundary.
        fetch.icache_flush.method.method = _rec
        if ready is None:
            fetch.icache_flush.rdy.method = lambda: True
        else:
            fetch.icache_flush.rdy.method = lambda: ready["v"]
        return fetch, calls

    def test_fence_i_beat_forwards_exactly_one_flush_req(self):
        fetch, calls = self._fetch_with_flush_recorder()
        bc = make_backward_ctrl_bus()
        bc.commit_info[0].squash = True
        bc.commit_info[0].pc = 0x2004  # the fence.i squash-after redirect PC
        bc.commit_info[0].icacheFlush = True
        fetch.backward_ctrl(bc)
        fetch.sim_tick()
        assert len(calls) == 1, (
            "the fence.i squash must forward exactly one flush request, "
            f"got {len(calls)}"
        )
        req = calls[0]
        assert req.flush_req_valid is True
        assert req.flush_req_type == FLUSH_INVALIDATE_ALL
        assert req.flush_req_tid == 0
        # Fire-and-forget: the send clears the hold — nothing is retried
        # and nothing waits for flush_ack.
        assert fetch._pending_caller_icache_flush_valid is False
        assert fetch._pending_caller_icache_flush is None
        fetch.sim_tick()
        fetch.sim_tick()
        assert len(calls) == 1, "the raise re-fired on later cycles"

    def test_repeated_squash_signals_do_not_re_raise(self):
        """One raise per fence.i squash even when the squash signal repeats.

        The one-beat `icacheFlush` event rides the fire cycle; the squash
        signal itself may appear on later beats (the ROBSquashing dwell /
        bus re-presentations) and must not re-raise.
        """
        fetch, calls = self._fetch_with_flush_recorder()
        for i in range(4):
            bc = make_backward_ctrl_bus()
            bc.commit_info[0].squash = True
            bc.commit_info[0].pc = 0x2004
            bc.commit_info[0].icacheFlush = i == 0  # only the fire beat
            fetch.backward_ctrl(bc)
            fetch.sim_tick()
        assert len(calls) == 1, (
            f"re-raise storm: {len(calls)} flush requests for one fence.i squash"
        )

    def test_non_fence_i_squash_and_plain_beats_raise_nothing(self):
        """No raise for a non-fence.i squash, and none without a squash."""
        fetch, calls = self._fetch_with_flush_recorder()
        for with_squash in (True, False):
            bc = make_backward_ctrl_bus()
            bc.commit_info[0].squash = with_squash
            bc.commit_info[0].pc = 0x2000
            fetch.backward_ctrl(bc)
            fetch.sim_tick()
        assert calls == [], (
            "a squash beat without CommitInfo.icacheFlush must not raise a "
            "flush (the raise is keyed on the flag, not on ci.squash)"
        )

    def test_refused_flush_port_holds_the_raise_and_delivers_once(self):
        """Fire-and-forget ≠ drop-on-refusal: a refused `icache_flush` port
        delays the request (the #129 hold discipline) instead of losing it,
        and the delivered request is still exactly one.
        """
        ready = {"v": False}
        fetch, calls = self._fetch_with_flush_recorder(ready=ready)
        bc = make_backward_ctrl_bus()
        bc.commit_info[0].squash = True
        bc.commit_info[0].pc = 0x2004
        bc.commit_info[0].icacheFlush = True
        fetch.backward_ctrl(bc)
        fetch.sim_tick()
        assert calls == []
        assert fetch._pending_caller_icache_flush_valid is True, (
            "a refused flush request was dropped instead of held"
        )
        for _ in range(2):
            fetch.sim_tick()
        assert calls == []
        ready["v"] = True
        fetch.sim_tick()
        assert len(calls) == 1
        assert calls[0].flush_req_type == FLUSH_INVALIDATE_ALL
        assert fetch._pending_caller_icache_flush_valid is False
        fetch.sim_tick()
        assert len(calls) == 1

