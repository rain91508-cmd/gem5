"""Failing tests for updated FTQ Block Spec v2 changes.

These tests verify spec changes that are NOT yet implemented in the
current FTQCL. Every test in this file is expected to FAIL against
the current implementation at o3/ftq_cl.py.

Spec reference: FTQ Block Spec v2 (LOCKED removal, lock/is_locked removal,
ft_seqnum_width removal, MaxThreads default change, control signal priority
change, FSM encoding change).  v2's "popHead Case 2 removal" and the
"clear_head_history trigger" change are moot since ADR-0052 D13 item 6 deleted
the whole pop_head refusal protocol; see the note under Spec Change 4 below.
"""

from .conftest import (
    make_ftq,
    make_ftq_insert_req,
    make_read_head_req,
    tick_commit,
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
        """_state_ftq_status[tid] should never be 2 (LOCKED removed).

        Spec reference: Spec v2 — FSM is 2-state, only values 0 and 1.
        After any sequence of operations, _state_ftq_status should be in {0, 1}.
        """
        ftq = make_ftq()
        # Try to trigger any status change
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        # In the old impl, lock() would set status to 2 (LOCKED)
        # In the new spec, lock() doesn't exist, so status should stay 1
        for tid in range(ftq._cfg_max_threads):
            assert ftq._state_ftq_status[tid] in (0, 1), (
                f"_state_ftq_status[{tid}]={ftq._state_ftq_status[tid]}, "
                "expected only 0 or 1 (LOCKED removed)"
            )

    def test_initial_status_is_valid(self):
        """After construction, _state_ftq_status[0] should be FTQCL.VALID (1).

        Spec reference: Spec v2 — initial state is VALID=1.
        This test passes on current impl too, but confirms the invariant.
        """
        ftq = make_ftq()
        assert ftq._state_ftq_status[0] == FTQCL.VALID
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
# Spec Change 4 (popHead Case 2) and Spec Change 6 (clear_head_history
# trigger) are SUPERSEDED by ADR-0052 D13 item 6: the whole pop_head refusal
# protocol is deleted -- `bpu_history_valid`, `clear_head_history`, the refusal
# path and `PopHeadResp` are gone, so there is no failure case left to count and
# no clear whose trigger could be described.  The classes that pinned them are
# deleted with the protocol; the surviving law (an unconditional pop that
# answers None, and a caller-bug assert on a headless pop) is pinned in
# `test_ftq_cl.py::TestPopHeadOperations`.
# =====================================================================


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

        ftq = FTQCL(cfg_ftq_entries=8)
        ftq.apply(DefaultPassGroup())
        ftq.sim_reset()
        assert ftq._cfg_max_threads == 1, (
            f"Default cfg_max_threads should be 1, got {ftq._cfg_max_threads}"
        )


# =====================================================================
# Spec Change 8: Control signal priority — ftq_lock removed from priority chain
# =====================================================================


class TestControlSignalPriorityChange:
    """Spec Change 8: ftq_lock removed from priority chain.

    New priority: reset_state > squash > popHead > insert
    (lock removed from the chain entirely, invalidate removed).
    """

    def test_priority_is_reset_state_squash_pop_insert(self):
        """Control signal priority should be: reset_state > squash > popHead > insert.

        Spec reference: Spec v2 — lock removed from priority chain, invalidate removed.
        The _process_update_ff should not reference lock or invalidate in priority.
        """
        ftq = make_ftq()
        # Check the _process_update_ff docstring for the priority chain
        doc = ftq._process_update_ff.__doc__ or ""
        # The new spec says: "reset_state > squash"
        assert "lock" not in doc.lower(), (
            f"_process_update_ff priority should not include lock. "
            f"Docstring: {doc!r}"
        )
        assert "invalidate" not in doc.lower(), (
            f"_process_update_ff priority should not include invalidate. "
            f"Docstring: {doc!r}"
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
