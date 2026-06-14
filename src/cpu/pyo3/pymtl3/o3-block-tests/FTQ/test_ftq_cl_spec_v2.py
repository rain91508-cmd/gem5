"""Failing tests for updated FTQ Block Spec v2 changes.

These tests verify spec changes that are NOT yet implemented in the
current FTQCL. Every test in this file is expected to FAIL against
the current implementation at o3/ftq_cl.py.

Spec reference: FTQ Block Spec v2 (LOCKED removal, lock/is_locked removal,
popHead Case 2 removal, ft_seqnum_width removal, MaxThreads default change,
control signal priority change, FSM encoding change).
"""

from conftest import (
    make_ftq,
    make_ftq_insert_req,
    make_pop_head_req,
    make_read_head_req,
)
from o3.ftq_cl import FTQCL


# =====================================================================
# Spec Change 1: LOCKED state removed — FSM is now 2-state (Invalid=0, Valid=1)
# =====================================================================


class TestLockedStateRemoved:
    """Spec Change 1: LOCKED state removed, FSM is 2-state (Invalid=0, Valid=1).

    The FTQ FSM should only have two states: Invalid (0) and Valid (1).
    The LOCKED state (previously 2) is removed entirely.
    """

    def test_locked_attribute_does_not_exist(self):
        """FTQCL.LOCKED should NOT exist as a class attribute.

        Spec reference: Spec v2 — LOCKED state removed from FSM.
        """
        assert not hasattr(FTQCL, "LOCKED"), (
            "FTQCL.LOCKED should not exist; FSM is now 2-state"
        )

    def test_ftq_status_never_value_2(self):
        """_ftq_status[tid] should never be 2 (LOCKED removed).

        Spec reference: Spec v2 — FSM is 2-state, only values 0 and 1.
        After any sequence of operations, _ftq_status should be in {0, 1}.
        """
        ftq = make_ftq()
        # Try to trigger any status change
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        ftq.sim_tick()
        # In the old impl, lock() would set status to 2 (LOCKED)
        # In the new spec, lock() doesn't exist, so status should stay 1
        for tid in range(ftq._max_threads):
            assert ftq._ftq_status[tid] in (0, 1), (
                f"_ftq_status[{tid}]={ftq._ftq_status[tid]}, "
                "expected only 0 or 1 (LOCKED removed)"
            )

    def test_initial_status_is_valid(self):
        """After construction, _ftq_status[0] should be FTQCL.VALID (1).

        Spec reference: Spec v2 — initial state is VALID=1.
        This test passes on current impl too, but confirms the invariant.
        """
        ftq = make_ftq()
        assert ftq._ftq_status[0] == FTQCL.VALID
        # Also confirm VALID == 1 (not 2 or anything else)
        assert FTQCL.VALID == 1


# =====================================================================
# Spec Change 2: lock() method removed
# =====================================================================


class TestLockMethodRemoved:
    """Spec Change 2: lock() method removed from FTQCL.

    The lock() method and its pending buffer _pending_lock should not exist.
    """

    def test_lock_method_does_not_exist(self):
        """ftq.lock should NOT exist as a callable method.

        Spec reference: Spec v2 — lock() method removed.
        """
        ftq = make_ftq()
        assert not hasattr(ftq, "lock") or not callable(getattr(ftq, "lock", None)), (
            "ftq.lock should not exist as a callable method"
        )

    def test_pending_lock_does_not_exist(self):
        """ftq._pending_lock should NOT exist as an attribute.

        Spec reference: Spec v2 — lock() removed, so pending buffer removed.
        """
        ftq = make_ftq()
        assert not hasattr(ftq, "_pending_lock"), (
            "ftq._pending_lock should not exist; lock() removed"
        )


# =====================================================================
# Spec Change 3: is_locked() method removed
# =====================================================================


class TestIsLockedMethodRemoved:
    """Spec Change 3: is_locked() method removed from FTQCL.

    Since LOCKED state is removed, is_locked() has no purpose.
    """

    def test_is_locked_method_does_not_exist(self):
        """ftq.is_locked should NOT exist as a callable method.

        Spec reference: Spec v2 — is_locked() method removed.
        """
        ftq = make_ftq()
        assert not hasattr(ftq, "is_locked") or not callable(
            getattr(ftq, "is_locked", None)
        ), "ftq.is_locked should not exist as a callable method"


# =====================================================================
# Spec Change 4: popHead Case 2 (LOCKED) removed
# =====================================================================


class TestPopHeadCase2Removed:
    """Spec Change 4: popHead Case 2 (LOCKED) removed.

    popHead should only have 1 failure case (bpu_history_valid==1),
    not 2. fail_reason=1 (Case 2: LOCKED) should never be returned.
    """

    def test_pop_head_only_one_failure_case(self):
        """popHead should only have 1 failure case, not 2.

        Spec reference: Spec v2 — Case 2 (LOCKED) removed.
        The only failure is bpu_history_valid=True -> fail_reason=0.
        """
        ftq = make_ftq()
        # Insert an entry (bpu_history_valid is implicit True)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        ftq.sim_tick()

        # In the old impl, we could trigger Case 2 by locking then popping.
        # In the new spec, lock() doesn't exist, so there's no way to get
        # fail_reason=1. Verify that popHead only returns fail_reason=0
        # on failure.
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.success is False
        assert resp.fail_reason == 0, (
            f"popHead fail_reason={resp.fail_reason}, expected 0 "
            "(Case 2 removed, only bpu_history_valid failure exists)"
        )

    def test_pop_head_valid_and_bpu_history_valid_returns_fail_reason_0(self):
        """When FTQ is VALID and head has bpu_history_valid=True, popHead
        returns fail_reason=0 (not 1).

        Spec reference: Spec v2 — only 1 failure case remains.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        ftq.sim_tick()

        # FTQ is VALID, head has bpu_history_valid=True (implicit)
        assert ftq._ftq_status[0] == FTQCL.VALID
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.valid is True
        assert resp.success is False
        assert resp.fail_reason == 0

    def test_pop_head_never_returns_fail_reason_1(self):
        """popHead should never return fail_reason=1 (Case 2 was removed).

        Spec reference: Spec v2 — Case 2 (LOCKED) removed entirely.
        fail_reason=1 should be impossible since LOCKED state doesn't exist.
        """
        ftq = make_ftq()
        # In the current implementation, lock() exists and can cause
        # fail_reason=1. In the new spec, this should be impossible.
        # We test by attempting the old path and asserting it should not
        # produce fail_reason=1.
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        ftq.sim_tick()

        # If lock() doesn't exist (Spec Change 2), we can't trigger Case 2.
        # But if lock() still exists in current impl, we can show it produces
        # fail_reason=1 — which is the bug we're testing for.
        if hasattr(ftq, "lock") and callable(ftq.lock):
            ftq.lock(0)
            ftq.sim_tick()
            resp = ftq.pop_head(make_pop_head_req(tid=0))
            # This WILL fail: current impl returns fail_reason=1
            # New spec says this should never happen
            assert resp.fail_reason != 1, (
                "popHead returned fail_reason=1 (LOCKED Case 2), "
                "but Case 2 is removed in spec v2"
            )


# =====================================================================
# Spec Change 5: ft_seqnum_width parameter removed
# =====================================================================


class TestFtSeqnumWidthRemoved:
    """Spec Change 5: ft_seqnum_width parameter removed from FTQCL.

    The ft_seqnum_width construct parameter, _ft_seqnum_width attribute,
    and _head_seqnum attribute should all be removed.
    """

    def test_construct_does_not_accept_ft_seqnum_width(self):
        """FTQCL.construct should NOT accept ft_seqnum_width parameter.

        Spec reference: Spec v2 — ft_seqnum_width parameter removed.
        """
        # Attempting to pass ft_seqnum_width should raise TypeError
        # (parameter no longer accepted)
        try:
            ftq = make_ftq(ft_seqnum_width=48)
            # If we get here, the parameter was accepted — that's the bug
            assert False, (
                "FTQCL.construct should not accept ft_seqnum_width parameter"
            )
        except TypeError:
            # Expected: parameter not accepted
            pass

    def test_ft_seqnum_width_attribute_does_not_exist(self):
        """_ft_seqnum_width attribute should NOT exist on FTQCL.

        Spec reference: Spec v2 — ft_seqnum_width removed entirely.
        """
        ftq = make_ftq()
        assert not hasattr(ftq, "_ft_seqnum_width"), (
            "ftq._ft_seqnum_width should not exist; parameter removed"
        )

    def test_head_seqnum_does_not_exist(self):
        """_head_seqnum attribute should NOT exist on FTQCL.

        Spec reference: Spec v2 — seqnum removed from FTQ entirely.
        """
        ftq = make_ftq()
        assert not hasattr(ftq, "_head_seqnum"), (
            "ftq._head_seqnum should not exist; seqnum removed from FTQ"
        )


# =====================================================================
# Spec Change 6: clear_head_history trigger changed from BAC to Fetch
# =====================================================================


class TestClearHeadHistoryTriggerChange:
    """Spec Change 6: clear_head_history trigger changed from BAC to Fetch.

    The clear_head_history method should reference Fetch (not BAC) in its
    description, since Fetch is now the caller.
    """

    def test_clear_head_history_mentions_fetch(self):
        """clear_head_history docstring should mention 'Fetch' not 'BAC'.

        Spec reference: Spec v2 — clear_head_history is triggered by Fetch.
        This is a soft test checking the method exists and its docstring
        references Fetch.
        """
        ftq = make_ftq()
        assert hasattr(ftq, "clear_head_history") and callable(
            ftq.clear_head_history
        ), "clear_head_history should exist and be callable"

        doc = ftq.clear_head_history.__doc__ or ""
        assert "Fetch" in doc, (
            f"clear_head_history docstring should mention 'Fetch', "
            f"got: {doc!r}"
        )
        assert "BAC" not in doc, (
            f"clear_head_history docstring should NOT mention 'BAC', "
            f"got: {doc!r}"
        )


# =====================================================================
# Spec Change 7: MaxThreads default changed from 4 to 1
# =====================================================================


class TestMaxThreadsDefaultChange:
    """Spec Change 7: MaxThreads default changed from 4 to 1.

    When constructing FTQCL without explicit max_threads, the default
    should be 1.
    """

    def test_default_max_threads_is_1(self):
        """When constructing FTQCL without explicit max_threads,
        _max_threads should be 1.

        Spec reference: Spec v2 — MaxThreads default is 1.
        Note: Current O3Params.MaxThreads is already 1, but the spec
        change is about the FTQ-level default, not the params default.
        The make_ftq helper uses max_threads=1 by default, so we test
        by constructing directly without passing max_threads.
        """
        from pymtl3 import DefaultPassGroup

        ftq = FTQCL(ftq_entries=8)
        ftq.apply(DefaultPassGroup())
        ftq.sim_reset()
        assert ftq._max_threads == 1, (
            f"Default max_threads should be 1, got {ftq._max_threads}"
        )


# =====================================================================
# Spec Change 8: Control signal priority — ftq_lock removed from priority chain
# =====================================================================


class TestControlSignalPriorityChange:
    """Spec Change 8: ftq_lock removed from priority chain.

    New priority: squash > invalidate > popHead > insert
    (lock removed from the chain entirely).
    """

    def test_priority_is_squash_invalidate_pop_insert(self):
        """Control signal priority should be: squash > invalidate > popHead > insert.

        Spec reference: Spec v2 — lock removed from priority chain.
        The _process_update_ff should not reference lock in priority.
        """
        ftq = make_ftq()
        # Check the _process_update_ff docstring for the priority chain
        doc = ftq._process_update_ff.__doc__ or ""
        # The old docstring says: "squash > lock > invalidate > popHead > insert"
        # The new spec says: "squash > invalidate > popHead > insert"
        assert "lock" not in doc.lower() or "squash > invalidate" in doc, (
            f"_process_update_ff priority should not include lock. "
            f"Docstring: {doc!r}"
        )

    def test_squash_wins_over_invalidate_same_cycle(self):
        """When squash and invalidate arrive same cycle, squash wins.

        Spec reference: Spec v2 — squash > invalidate in priority.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        ftq.sim_tick()

        # Both squash and invalidate in same cycle
        ftq.invalidate(0)
        ftq.squash(0)
        ftq.sim_tick()

        # Squash wins: status should be VALID, entries cleared
        assert ftq._ftq_status[0] == FTQCL.VALID, (
            "Squash should win over invalidate: status should be VALID"
        )
        assert ftq.size(0) == 0, "Squash should win: entries should be cleared"

    def test_invalidate_wins_over_insert_same_cycle(self):
        """When invalidate and insert arrive same cycle, invalidate wins
        (insert is blocked).

        Spec reference: Spec v2 — invalidate > insert in priority.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        ftq.sim_tick()

        # Both invalidate and insert in same cycle
        ftq.invalidate(0)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        ftq.sim_tick()

        # Invalidate wins: insert should be blocked
        # Status should be INVALID, and the new insert should NOT have gone through
        assert ftq._ftq_status[0] == FTQCL.INVALID, (
            "Invalidate should win over insert: status should be INVALID"
        )
        # The insert should have been blocked (control signal takes priority)
        # In current impl, invalidate is a control signal so insert is skipped
        # But let's verify the count hasn't increased from the insert
        assert ftq.size(0) == 1, (
            "Insert should be blocked when invalidate is pending same cycle"
        )


# =====================================================================
# Spec Change 9: ftq_locked signal removed from status outputs
# =====================================================================


class TestFtqLockedSignalRemoved:
    """Spec Change 9: ftq_locked signal removed from status outputs.

    Since LOCKED state is removed, the is_locked output signal is removed.
    This is already covered by Spec Change 3 (is_locked method removed).
    """

    def test_is_locked_does_not_exist(self):
        """ftq.is_locked should NOT exist (covered by Spec Change 3).

        Spec reference: Spec v2 — ftq_locked signal removed.
        """
        ftq = make_ftq()
        assert not hasattr(ftq, "is_locked") or not callable(
            getattr(ftq, "is_locked", None)
        ), "ftq.is_locked should not exist; ftq_locked signal removed"


# =====================================================================
# Spec Change 11: FSM encoding 2-bit → 1-bit
# =====================================================================


class TestFSMEncodingChange:
    """Spec Change 11: FSM encoding changed from 2-bit to 1-bit.

    INVALID == 0, VALID == 1, and LOCKED attribute should not exist.
    """

    def test_invalid_is_0(self):
        """FTQCL.INVALID should be 0.

        Spec reference: Spec v2 — FSM encoding: Invalid=0.
        """
        assert FTQCL.INVALID == 0

    def test_valid_is_1(self):
        """FTQCL.VALID should be 1.

        Spec reference: Spec v2 — FSM encoding: Valid=1.
        """
        assert FTQCL.VALID == 1

    def test_locked_attribute_does_not_exist(self):
        """FTQCL should NOT have a LOCKED class attribute.

        Spec reference: Spec v2 — LOCKED removed, FSM is 1-bit (2 states).
        """
        assert not hasattr(FTQCL, "LOCKED"), (
            "FTQCL.LOCKED should not exist; FSM is now 1-bit (2-state)"
        )
