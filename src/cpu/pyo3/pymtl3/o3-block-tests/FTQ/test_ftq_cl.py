"""Comprehensive tests for FTQCL component.

Tests cover all 17 groups: construction/reset, insert, readHead, popHead,
squash, invalidate, lock/unlock, resetState, status queries, backward
iteration, control signal arbitration, head register / SRAM read bubble,
SMT multi-thread, recovery timing, FTQ entry computed properties,
concurrent operations, and edge cases.

Spec reference: FTQ Block Spec Sections 2-3, 9.
"""

import os
import sys

# Ensure conftest is loaded for mock pymtl3
sys.path.insert(0, os.path.dirname(__file__))

from conftest import (
    make_ftq,
    make_ftq_insert_req,
    make_pop_head_req,
    make_read_head_req,
    tick_ftq,
)
from o3.ftq_cl import FTQCL
from o3.interfaces.ftq_read_head_ifc import FTQHeadEntry

# =====================================================================
# Group 1: Construction and Reset
# =====================================================================


class TestConstructionAndReset:
    """Group 1: FTQ construction, initial state, and reset."""

    def test_construct_default(self):
        """FTQCL constructs with default parameters."""
        ftq = make_ftq()
        assert ftq._ftq_entries == 8
        assert ftq._max_threads == 1

    def test_construct_custom(self):
        """FTQCL constructs with custom parameters."""
        ftq = make_ftq(ftq_entries=16, max_threads=2)
        assert ftq._ftq_entries == 16
        assert ftq._max_threads == 2

    def test_initial_state(self):
        """After construction: empty, not full, ready, not locked."""
        ftq = make_ftq()
        assert ftq.size(0) == 0
        assert ftq.is_full() is False
        assert ftq.is_ready(0) is True
        assert ftq.is_locked(0) is False
        assert ftq.is_head_ready(0) is False
        assert ftq.get_count() == 0
        assert ftq.num_free_entries() == 8
        assert ftq.get_status(0) == FTQCL.VALID

    def test_reset_clears_all(self):
        """Reset clears all entries and state."""
        ftq = make_ftq()
        req = make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000)
        ftq.insert(0, req)
        tick_ftq(ftq)
        assert ftq.get_count() == 1

        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.size(0) == 0
        assert ftq.get_count() == 0

    def test_reset_initial_signals(self):
        """After reset_state: valid, not locked, head not valid."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)

        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.is_locked(0) is False
        assert ftq.is_ready(0) is True
        assert ftq._head_valid[0] is False

    def test_status_enum_values(self):
        """Status enum values match spec Section 5.3 HW recommendation.

        Spec reference: Section 5.3 - Invalid=0, Valid=1, Locked=2.
        The C++ Full=2 is omitted (dead code), Locked remapped from 3 to 2.
        """
        assert FTQCL.INVALID == 0
        assert FTQCL.VALID == 1
        assert FTQCL.LOCKED == 2


# =====================================================================
# Group 2: Insert Operations
# =====================================================================


class TestInsertOperations:
    """Group 2: FTQ insert operations."""

    def test_insert_single(self):
        """Insert a single entry successfully."""
        ftq = make_ftq()
        req = make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000)
        result = ftq.insert(0, req)
        assert result is True
        tick_ftq(ftq)
        assert ftq.size(0) == 1
        assert ftq.get_count() == 1

    def test_insert_multiple(self):
        """Insert multiple entries up to capacity."""
        ftq = make_ftq(ftq_entries=4)
        for i in range(4):
            req = make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1000 + i * 0x20
            )
            result = ftq.insert(0, req)
            assert result is True
            tick_ftq(ftq)
        assert ftq.size(0) == 4
        assert ftq.get_count() == 4

    def test_insert_full_fails(self):
        """Insert when FTQ is full is rejected by _process_update_ff."""
        ftq = make_ftq(ftq_entries=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_ftq(ftq)
        assert ftq.is_full() is True

        # Insert returns True (buffers the request), but _process_update_ff
        # will reject it because the queue is full
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x3000))
        tick_ftq(ftq)
        # Count should still be 2
        assert ftq.get_count() == 2

    def test_insert_invalid_fails(self):
        """Insert when FTQ status is INVALID is rejected."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.INVALID

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_ftq(ftq)
        # Should not have increased
        assert ftq.get_count() == 1

    def test_insert_fields(self):
        """Inserted entry has correct field values."""
        ftq = make_ftq()
        req = make_ftq_insert_req(
            ftq_tid=0,
            ftq_start_pc=0x1000,
            ftq_end_pc=0x1010,
            ftq_pred_target=0x2000,
            ftq_is_branch=True,
            ftq_branch_taken=True,
            ftq_bpred_hist=5,
        )
        ftq.insert(0, req)
        tick_ftq(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        entry = resp.head_entry
        assert entry.start_pc == 0x1000
        assert entry.end_pc == 0x1010
        assert entry.pred_target == 0x2000
        assert entry.is_branch is True
        assert entry.branch_taken is True
        assert entry.bpred_hist == 5
        # bpu_history_valid is implicit True at insertion (Section 2.1)
        assert entry.bpu_history_valid is True

    def test_insert_empty_makes_head_valid(self):
        """Inserting into empty queue makes head_valid True (forward path)."""
        ftq = make_ftq()
        assert ftq._head_valid[0] is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True

    def test_insert_full_status(self):
        """is_full returns True when all entries are used."""
        ftq = make_ftq(ftq_entries=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq.is_full() is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq.is_full() is True

    def test_insert_locked_accepted(self):
        """Insert when FTQ is LOCKED is accepted (LOCKED != INVALID).

        Spec reference: Section 2.6.1 - BAC prevents insertion via FTQLocked
        state, but the FTQ itself does not reject inserts in LOCKED state.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.LOCKED

        # Insert should be accepted (LOCKED is not INVALID)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_ftq(ftq)
        assert ftq.get_count() == 2

    def test_insert_bpu_history_valid_implicit(self):
        """bpu_history_valid is always True at insertion (Section 2.1).

        Spec reference: Section 2.1 - "Written by BAC at enqueue,
        bpu_history_valid = 1". This is implicit and not carried on
        the bac_to_ftq interface.
        """
        ftq = make_ftq()
        # Insert without bpred_hist - bpu_history_valid should still be True
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.bpu_history_valid is True

    def test_insert_seqnum_forwarding(self):
        """ft_seqnum is forwarded from bac_to_ftq to head register.

        Spec reference: Section 9.2 - seqnum bypass: not stored in SRAM,
        forwarded from bac_to_ftq pipeline register to ftq_to_fetch output.
        """
        ftq = make_ftq()
        req = make_ftq_insert_req(
            ftq_tid=0, ftq_start_pc=0x1000, ftq_seqnum=42
        )
        ftq.insert(0, req)
        tick_ftq(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.ft_seqnum == 42


# =====================================================================
# Group 3: ReadHead Operations
# =====================================================================


class TestReadHeadOperations:
    """Group 3: FTQ read_head operations."""

    def test_read_head_returns_entry(self):
        """read_head returns the head entry after insert."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1000, ftq_end_pc=0x1010
            ),
        )
        tick_ftq(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry is not None
        assert resp.head_entry.start_pc == 0x1000
        assert resp.head_entry.end_pc == 0x1010

    def test_read_head_empty(self):
        """read_head on empty queue returns head_valid=False."""
        ftq = make_ftq()
        resp = ftq.read_head(0)
        assert resp.head_valid is False
        assert resp.head_entry is None
        assert resp.head_ready is False
        assert resp.entry_count == 0

    def test_read_head_invalid(self):
        """read_head when INVALID returns head_valid=False."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)

        resp = ftq.read_head(0)
        # head_valid requires status != INVALID
        assert resp.head_valid is False
        assert resp.head_ready is False

    def test_read_head_locked(self):
        """read_head when LOCKED returns head_valid=True (LOCKED != INVALID)."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry is not None

    def test_read_head_correct_thread(self):
        """read_head returns the correct thread's head entry."""
        ftq = make_ftq(max_threads=2)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000),
        )
        tick_ftq(ftq)
        ftq.insert(
            1,
            make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000),
        )
        tick_ftq(ftq)

        resp0 = ftq.read_head(0)
        resp1 = ftq.read_head(1)
        assert resp0.head_entry.start_pc == 0x1000
        assert resp1.head_entry.start_pc == 0x2000

    def test_read_head_not_valid_after_pop(self):
        """After popHead, head_valid is False until bubble resolves."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        req = make_pop_head_req(tid=0)
        ftq.pop_head(req)
        tick_ftq(ftq)

        # head_valid should be False (queue is empty)
        resp = ftq.read_head(0)
        assert resp.head_valid is False

    def test_head_ready_signal(self):
        """head_ready is True when status != INVALID and count > 0."""
        ftq = make_ftq()
        # Empty: head_ready is False
        assert ftq.is_head_ready(0) is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        # Has entry: head_ready is True
        assert ftq.is_head_ready(0) is True

        ftq.invalidate(0)
        tick_ftq(ftq)
        # INVALID: head_ready is False
        assert ftq.is_head_ready(0) is False


# =====================================================================
# Group 4: PopHead Operations
# =====================================================================


class TestPopHeadOperations:
    """Group 4: FTQ pop_head operations."""

    def test_pop_head_success(self):
        """pop_head succeeds when head entry is valid and not locked."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        # Clear bpu_history_valid so pop can succeed
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        req = make_pop_head_req(tid=0)
        resp = ftq.pop_head(req)
        assert resp.valid is True
        assert resp.success is True
        assert resp.fail_reason == 0

        tick_ftq(ftq)
        assert ftq.size(0) == 0

    def test_pop_head_failure_case1(self):
        """pop_head fails with reason 0 when bpu_history_valid=1.

        Spec reference: Section 2.3.2 Failure Case 1.
        Entry is NOT removed, FTQ transitions to INVALID.
        """
        ftq = make_ftq()
        # bpu_history_valid is implicit True at insertion
        req = make_ftq_insert_req(
            ftq_tid=0,
            ftq_start_pc=0x1000,
            ftq_bpred_hist=5,
        )
        ftq.insert(0, req)
        tick_ftq(ftq)

        pop_req = make_pop_head_req(tid=0)
        resp = ftq.pop_head(pop_req)
        assert resp.valid is True
        assert resp.success is False
        assert resp.fail_reason == 0

        tick_ftq(ftq)
        # Entry should NOT be removed (Case 1)
        assert ftq.size(0) == 1
        # Status should be INVALID
        assert ftq.get_status(0) == FTQCL.INVALID
        # head_valid should be deasserted (Gap 1a fix)
        assert ftq._head_valid[0] is False
        # sram_read_pending should be cleared (Gap 1b fix)
        assert ftq._sram_read_pending[0] is False

    def test_pop_head_failure_case2(self):
        """pop_head fails with reason 1 when FTQ is LOCKED.

        Spec reference: Section 2.3.2 Failure Case 2.
        Entry IS removed, FTQ transitions to INVALID.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)

        pop_req = make_pop_head_req(tid=0)
        resp = ftq.pop_head(pop_req)
        assert resp.valid is True
        assert resp.success is False
        assert resp.fail_reason == 1

        tick_ftq(ftq)
        # Entry IS removed (Case 2)
        assert ftq.size(0) == 0
        # Status should be INVALID
        assert ftq.get_status(0) == FTQCL.INVALID

    def test_pop_head_fail_reason(self):
        """Verify fail_reason encoding: 0=bpu_history_valid, 1=Locked."""
        ftq = make_ftq()
        # Case 1: bpu_history_valid (implicit True at insertion)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_bpred_hist=3),
        )
        tick_ftq(ftq)
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.fail_reason == 0
        tick_ftq(ftq)

        # Reset and test Case 2: Locked
        ftq.reset_state(0)
        tick_ftq(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.fail_reason == 1

    def test_pop_head_advances_head(self):
        """pop_head removes the head and next read_head returns the next entry."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000),
        )
        tick_ftq(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000),
        )
        tick_ftq(ftq)

        # Clear bpu_history_valid on first entry so pop succeeds
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        # Pop first entry
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)  # Process pop, sets _sram_read_pending
        tick_ftq(ftq)  # Resolve SRAM read bubble

        # After bubble resolves, head should be the second entry
        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x2000

    def test_pop_head_empty_queue(self):
        """pop_head on empty queue returns success=False."""
        ftq = make_ftq()
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.valid is True
        assert resp.success is False
        assert resp.fail_reason == 0

    def test_pop_head_bubble(self):
        """After popHead, head_valid is False for one cycle (SRAM read bubble)."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000),
        )
        tick_ftq(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000),
        )
        tick_ftq(ftq)

        # Clear bpu_history_valid so pop succeeds
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        # Pop head
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)  # Process pop, sets _sram_read_pending

        # head_valid is False during the bubble cycle
        assert ftq._head_valid[0] is False
        assert ftq._sram_read_pending[0] is True

        tick_ftq(ftq)  # Resolve SRAM read bubble

        # After bubble resolves, head_valid is True with the next entry
        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x2000

    def test_pop_head_empties_queue(self):
        """Popping the last entry empties the queue."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        # Clear bpu_history_valid so pop succeeds
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)

        assert ftq.size(0) == 0
        assert ftq.get_count() == 0

    def test_pop_head_fifo_order(self):
        """Entries are popped in FIFO order."""
        ftq = make_ftq()
        for i in range(3):
            ftq.insert(
                0,
                make_ftq_insert_req(
                    ftq_tid=0, ftq_start_pc=0x1000 + i * 0x100
                ),
            )
            tick_ftq(ftq)

        # Clear bpu_history_valid so pops succeed
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        for i in range(3):
            resp = ftq.read_head(0)
            assert resp.head_valid is True
            assert resp.head_entry.start_pc == 0x1000 + i * 0x100
            ftq.pop_head(make_pop_head_req(tid=0))
            tick_ftq(ftq)  # Process pop
            tick_ftq(ftq)  # Resolve SRAM read bubble

    def test_pop_head_case1_deasserts_head_valid(self):
        """popHead Case 1 deasserts _head_valid (Gap 1a fix).

        Spec reference: Section 2.7 truth table - popHead failure
        deasserts head_valid (FTQ → Invalid, consumption blocked).
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        assert ftq._head_valid[0] is True

        # popHead Case 1: bpu_history_valid=True (implicit at insertion)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)

        # _head_valid should be deasserted
        assert ftq._head_valid[0] is False
        assert ftq._sram_read_pending[0] is False

    def test_pop_head_case1_clears_sram_read_pending(self):
        """popHead Case 1 clears _sram_read_pending (Gap 1b fix).

        No SRAM read is needed since the entry is not removed.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        # popHead Case 1
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)

        assert ftq._sram_read_pending[0] is False


# =====================================================================
# Group 5: Squash Operations
# =====================================================================


class TestSquashOperations:
    """Group 5: FTQ squash operations."""

    def test_squash_clears_entries(self):
        """Squash clears all entries for the thread."""
        ftq = make_ftq()
        for i in range(3):
            ftq.insert(
                0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000 + i)
            )
            tick_ftq(ftq)
        assert ftq.size(0) == 3

        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq.size(0) == 0
        assert ftq.get_count() == 0

    def test_squash_sets_valid(self):
        """Squash sets status to VALID."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.INVALID

        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.VALID

    def test_squash_resets_pointers(self):
        """Squash compacts the buffer and resets head/tail."""
        ftq = make_ftq()
        for i in range(3):
            ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
            tick_ftq(ftq)

        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq._head == 0
        assert ftq._tail == 0
        assert ftq._count == 0

    def test_squash_from_invalid(self):
        """Squash from INVALID state sets VALID and clears entries."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.INVALID

        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.size(0) == 0

    def test_squash_from_locked(self):
        """Squash from LOCKED state sets VALID and clears entries."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.LOCKED

        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.size(0) == 0

    def test_squash_preserves_other_thread(self):
        """Squashing one thread preserves entries of another thread."""
        ftq = make_ftq(max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_ftq(ftq)

        ftq.squash(0)
        tick_ftq(ftq)

        assert ftq.size(0) == 0
        assert ftq.size(1) == 1

    def test_squash_deasserts_head_valid(self):
        """Squash deasserts head_valid for the thread."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq._head_valid[0] is True

        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq._head_valid[0] is False

    def test_squash_single_cycle(self):
        """Squash takes effect in a single cycle."""
        ftq = make_ftq()
        for i in range(3):
            ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
            tick_ftq(ftq)

        ftq.squash(0)
        tick_ftq(ftq)
        # All cleared in one tick
        assert ftq.size(0) == 0
        assert ftq.get_status(0) == FTQCL.VALID

    def test_squash_preserves_other_thread_head_reg(self):
        """Squashing one thread preserves the other thread's head_reg.

        Spec reference: Section 2.7 - per-thread state is independent.
        After squash+compact, the other thread's head_reg should still
        be valid and point to the correct entry.
        """
        ftq = make_ftq(max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_ftq(ftq)

        # Verify both heads are valid
        assert ftq._head_valid[0] is True
        assert ftq._head_valid[1] is True
        assert ftq._head_reg[1].start_pc == 0x2000

        ftq.squash(0)
        tick_ftq(ftq)

        # tid=1 head_reg should still be valid
        assert ftq._head_valid[1] is True
        assert ftq._head_reg[1].start_pc == 0x2000
        assert ftq.size(1) == 1


# =====================================================================
# Group 6: Invalidate Operations
# =====================================================================


class TestInvalidateOperations:
    """Group 6: FTQ invalidate operations."""

    def test_invalidate_non_empty(self):
        """Invalidate on non-empty queue sets INVALID status."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)

        ftq.invalidate(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.INVALID
        assert ftq.is_ready(0) is False

    def test_invalidate_empty_noop(self):
        """Invalidate on empty queue is a no-op (spec: only if non-empty)."""
        ftq = make_ftq()
        ftq.invalidate(0)
        tick_ftq(ftq)
        # Should remain VALID since queue is empty
        assert ftq.get_status(0) == FTQCL.VALID

    def test_invalidate_preserves_entries(self):
        """Invalidate does NOT remove entries (only blocks consumption)."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        ftq.invalidate(0)
        tick_ftq(ftq)
        # Entries still exist
        assert ftq.size(0) == 1
        assert ftq.get_count() == 1

    def test_invalidate_blocks_read_head(self):
        """Invalidate makes read_head return head_valid=False."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)

        ftq.invalidate(0)
        tick_ftq(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is False

    def test_invalidate_idempotent(self):
        """Calling invalidate twice is idempotent."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)

        ftq.invalidate(0)
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)

        assert ftq.get_status(0) == FTQCL.INVALID
        assert ftq.size(0) == 1

    def test_invalidate_deasserts_head_valid(self):
        """Invalidate deasserts _head_valid when non-empty (Gap 3a/3b fix).

        Spec reference: Section 2.7 truth table - invalidate deasserts
        head_valid if non-empty.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq._head_valid[0] is True

        ftq.invalidate(0)
        tick_ftq(ftq)

        # _head_valid should be deasserted
        assert ftq._head_valid[0] is False

    def test_invalidate_empty_does_not_deassert_head_valid(self):
        """Invalidate on empty queue does not affect _head_valid."""
        ftq = make_ftq()
        assert ftq._head_valid[0] is False

        ftq.invalidate(0)
        tick_ftq(ftq)

        # Should remain False (no change)
        assert ftq._head_valid[0] is False
        assert ftq.get_status(0) == FTQCL.VALID


# =====================================================================
# Group 7: Lock/Unlock Operations
# =====================================================================


class TestLockUnlockOperations:
    """Group 7: FTQ lock/unlock operations."""

    def test_lock_sets_locked(self):
        """Lock sets FTQ status to LOCKED."""
        ftq = make_ftq()
        ftq.lock(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.LOCKED
        assert ftq.is_locked(0) is True

    def test_lock_head_accessible(self):
        """Head entry is still accessible when LOCKED."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        ftq.lock(0)
        tick_ftq(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry is not None
        assert resp.head_entry.start_pc == 0x1000

    def test_lock_is_ready(self):
        """LOCKED status means is_ready returns True (LOCKED != INVALID)."""
        ftq = make_ftq()
        ftq.lock(0)
        tick_ftq(ftq)
        assert ftq.is_ready(0) is True

    def test_unlock_is_noop(self):
        """unlock() is a no-op per spec Section 2.6.2.

        The FTQ is not explicitly unlocked. The lock resolves through
        the popHead() failure path: popHead on locked FTQ sets INVALID,
        then BAC calls squash() to restore VALID.
        Spec reference: Section 2.6.2.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)
        assert ftq.is_locked(0) is True

        # unlock is a no-op per spec
        ftq.unlock()
        # Status should remain LOCKED (unlock does nothing)
        assert ftq.is_locked(0) is True
        assert ftq.get_status(0) == FTQCL.LOCKED

    def test_unlock_not_locked_noop(self):
        """Unlock when not locked is a no-op."""
        ftq = make_ftq()
        ftq.unlock()
        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.is_locked(0) is False

    def test_lock_pop_head_failure(self):
        """pop_head when LOCKED fails with fail_reason=1."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)

        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.success is False
        assert resp.fail_reason == 1

    def test_lock_resolves_via_pop_head_squash(self):
        """Lock resolves through popHead failure → squash path.

        Spec reference: Section 2.6.2 - The lock resolves through
        the popHead() failure path.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.LOCKED

        # popHead on locked FTQ fails, sets INVALID
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.INVALID

        # Squash restores VALID
        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.size(0) == 0


# =====================================================================
# Group 8: ResetState Operations
# =====================================================================


class TestResetStateOperations:
    """Group 8: FTQ reset_state operations."""

    def test_reset_state_clears_entries(self):
        """reset_state clears all entries for the thread."""
        ftq = make_ftq()
        for i in range(3):
            ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
            tick_ftq(ftq)

        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.size(0) == 0
        assert ftq.get_count() == 0

    def test_reset_state_sets_valid(self):
        """reset_state sets status to VALID."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)

        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.is_ready(0) is True

    def test_reset_state_unlocks(self):
        """reset_state unlocks if LOCKED."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)

        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.is_locked(0) is False
        assert ftq.get_status(0) == FTQCL.VALID

    def test_reset_state_preserves_other_thread(self):
        """reset_state for one thread preserves other thread's entries."""
        ftq = make_ftq(max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_ftq(ftq)

        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.size(0) == 0
        assert ftq.size(1) == 1


# =====================================================================
# Group 9: Status Queries
# =====================================================================


class TestStatusQueries:
    """Group 9: FTQ status query methods."""

    def test_is_full(self):
        """is_full reflects global buffer capacity."""
        ftq = make_ftq(ftq_entries=2)
        assert ftq.is_full() is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq.is_full() is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq.is_full() is True

    def test_is_ready(self):
        """is_ready returns True when status != INVALID."""
        ftq = make_ftq()
        assert ftq.is_ready(0) is True

        # Must have entries for invalidate to take effect (spec Section 2.5)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)
        assert ftq.is_ready(0) is False

        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.is_ready(0) is True

    def test_is_locked(self):
        """is_locked returns True when status == LOCKED."""
        ftq = make_ftq()
        assert ftq.is_locked(0) is False

        ftq.lock(0)
        tick_ftq(ftq)
        assert ftq.is_locked(0) is True

        # unlock is a no-op, so we use reset_state
        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.is_locked(0) is False

    def test_is_head_ready(self):
        """is_head_ready is True when status != INVALID and count > 0."""
        ftq = make_ftq()
        assert ftq.is_head_ready(0) is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq.is_head_ready(0) is True

        ftq.invalidate(0)
        tick_ftq(ftq)
        assert ftq.is_head_ready(0) is False

    def test_num_free_entries(self):
        """num_free_entries returns correct count."""
        ftq = make_ftq(ftq_entries=4)
        assert ftq.num_free_entries() == 4

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq.num_free_entries() == 3

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq.num_free_entries() == 2

    def test_size(self):
        """size returns per-thread entry count."""
        ftq = make_ftq(max_threads=2)
        assert ftq.size(0) == 0
        assert ftq.size(1) == 0

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq.size(0) == 1
        assert ftq.size(1) == 0

        ftq.insert(1, make_ftq_insert_req(ftq_tid=1))
        tick_ftq(ftq)
        assert ftq.size(0) == 1
        assert ftq.size(1) == 1

    def test_is_empty(self):
        """isEmpty returns True when no entries for tid.

        Spec reference: Section 2.8, Section 9.6.
        """
        ftq = make_ftq()
        assert ftq.is_empty(0) is True

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq.is_empty(0) is False

        # Clear bpu_history_valid before popHead (implicit True at insertion)
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)
        # After pop, queue is empty
        assert ftq.is_empty(0) is True

    def test_is_empty_per_thread(self):
        """isEmpty is per-thread.

        Spec reference: Section 2.8.
        """
        ftq = make_ftq(max_threads=2)
        assert ftq.is_empty(0) is True
        assert ftq.is_empty(1) is True

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq.is_empty(0) is False
        assert ftq.is_empty(1) is True


# =====================================================================
# Group 10: Backward Iteration
# =====================================================================


class TestBackwardIteration:
    """Group 10: FTQ for_all_backward iteration."""

    def test_for_all_backward_order(self):
        """Iterates from tail to head (youngest to oldest)."""
        ftq = make_ftq(ftq_entries=4)
        for i in range(3):
            ftq.insert(
                0,
                make_ftq_insert_req(
                    ftq_tid=0, ftq_start_pc=0x1000 + i * 0x100
                ),
            )
            tick_ftq(ftq)

        pcs = []
        ftq.for_all_backward(0, lambda e: pcs.append(e.start_pc))
        # Reverse order: 0x1200, 0x1100, 0x1000
        assert pcs == [0x1200, 0x1100, 0x1000]

    def test_for_all_backward_empty(self):
        """Backward iteration on empty FTQ does nothing."""
        ftq = make_ftq()
        called = []
        ftq.for_all_backward(0, lambda e: called.append(e))
        assert len(called) == 0

    def test_for_all_backward_single(self):
        """Backward iteration with single entry calls func once."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        pcs = []
        ftq.for_all_backward(0, lambda e: pcs.append(e.start_pc))
        assert pcs == [0x1000]

    def test_for_all_backward_clears_bpu_history(self):
        """Backward iteration can clear bpu_history_valid on entries.

        Note: The head_reg stores a copy (FTQHeadEntry), so modifying
        the underlying FTQEntry does not update _head_reg. The entry
        in the circular buffer IS modified, which affects future
        pop_head behavior.
        """
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_bpred_hist=5,
            ),
        )
        tick_ftq(ftq)

        def clear_history(entry):
            entry.bpu_history_valid = False
            entry.bpred_hist = 0

        ftq.for_all_backward(0, clear_history)

        # The underlying FTQEntry is modified (affects pop_head behavior)
        head_ftq_entry = ftq._find_head_for_tid(0)
        assert head_ftq_entry.bpu_history_valid is False
        assert head_ftq_entry.bpred_hist == 0

        # pop_head should now succeed (bpu_history_valid cleared)
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.success is True

    def test_for_all_backward_correct_thread(self):
        """Backward iteration only visits entries for the specified thread."""
        ftq = make_ftq(max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_ftq(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1100))
        tick_ftq(ftq)

        pcs = []
        ftq.for_all_backward(0, lambda e: pcs.append(e.start_pc))
        # Only tid=0 entries
        assert 0x2000 not in pcs
        assert pcs == [0x1100, 0x1000]


# =====================================================================
# Group 11: Control Signal Arbitration
# =====================================================================


class TestControlSignalArbitration:
    """Group 11: Control signal arbitration priority: squash > lock > invalidate."""

    def test_squash_overrides_invalidate(self):
        """Squash takes priority over invalidate."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)

        ftq.invalidate(0)
        ftq.squash(0)
        tick_ftq(ftq)

        # Squash wins: status is VALID, entries cleared
        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.size(0) == 0

    def test_squash_overrides_lock(self):
        """Squash takes priority over lock."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)

        ftq.lock(0)
        ftq.squash(0)
        tick_ftq(ftq)

        # Squash wins: status is VALID, not LOCKED
        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.is_locked(0) is False
        assert ftq.size(0) == 0

    def test_lock_overrides_invalidate(self):
        """Lock takes priority over invalidate."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)

        ftq.invalidate(0)
        ftq.lock(0)
        tick_ftq(ftq)

        # Lock wins: status is LOCKED
        assert ftq.get_status(0) == FTQCL.LOCKED
        # Entries preserved
        assert ftq.size(0) == 1

    def test_squash_from_any_state(self):
        """Squash transitions to VALID from any state."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)

        # From INVALID
        ftq.invalidate(0)
        tick_ftq(ftq)
        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.VALID

        # From LOCKED
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)
        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.VALID


# =====================================================================
# Group 12: Head Register and SRAM Read Bubble
# =====================================================================


class TestHeadRegisterAndBubble:
    """Group 12: Head register and SRAM read bubble behavior."""

    def test_head_reg_initially_invalid(self):
        """Head register is initially invalid."""
        ftq = make_ftq()
        assert ftq._head_valid[0] is False
        assert ftq._head_reg[0] is None

    def test_head_reg_set_on_insert(self):
        """Head register is set when inserting into empty queue."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        assert ftq._head_valid[0] is True
        assert ftq._head_reg[0] is not None
        assert ftq._head_reg[0].start_pc == 0x1000

    def test_head_reg_bubble_after_pop(self):
        """After popHead, head_valid is deasserted, then set after bubble resolves."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000),
        )
        tick_ftq(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000),
        )
        tick_ftq(ftq)

        # Clear bpu_history_valid so pop succeeds
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)  # Process pop, sets _sram_read_pending

        # During bubble: head_valid is False
        assert ftq._head_valid[0] is False
        assert ftq._sram_read_pending[0] is True

        tick_ftq(ftq)  # Resolve SRAM read bubble

        # After bubble resolves: head_valid is True with next entry
        assert ftq._head_valid[0] is True
        assert ftq._head_reg[0].start_pc == 0x2000

    def test_head_reg_valid_next_cycle(self):
        """Head register becomes valid in the next cycle after insert."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True

    def test_head_reg_deasserted_on_invalidate(self):
        """Head register is deasserted on invalidate (non-empty FTQ).

        Spec reference: Section 2.7 truth table - invalidate deasserts
        head_valid if non-empty.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq._head_valid[0] is True

        ftq.invalidate(0)
        tick_ftq(ftq)

        # _head_valid should be deasserted
        assert ftq._head_valid[0] is False

    def test_head_reg_deasserted_on_squash(self):
        """Head register is deasserted on squash."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        assert ftq._head_valid[0] is True

        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq._head_valid[0] is False

    def test_head_reg_forward_on_insert_empty(self):
        """Inserting into empty queue forwards data to head_reg immediately."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1000, ftq_end_pc=0x1010
            ),
        )
        tick_ftq(ftq)

        # No SRAM read bubble: head_reg set directly
        assert ftq._head_valid[0] is True
        assert ftq._head_reg[0].start_pc == 0x1000
        assert ftq._head_reg[0].end_pc == 0x1010

    def test_head_reg_seqnum_forwarded(self):
        """ft_seqnum is forwarded to head_reg on insert into empty queue.

        Spec reference: Section 9.2 - seqnum bypass from bac_to_ftq.
        """
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000, ftq_seqnum=99),
        )
        tick_ftq(ftq)

        assert ftq._head_valid[0] is True
        assert ftq._head_reg[0].ft_seqnum == 99


# =====================================================================
# Group 13: SMT Multi-Thread
# =====================================================================


class TestSMTMultiThread:
    """Group 13: SMT multi-thread tests."""

    def test_squash_preserves_other_thread(self):
        """Squashing one thread preserves the other thread's entries."""
        ftq = make_ftq(max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_ftq(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1100))
        tick_ftq(ftq)

        ftq.squash(0)
        tick_ftq(ftq)

        assert ftq.size(0) == 0
        assert ftq.size(1) == 1
        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.get_status(1) == FTQCL.VALID

    def test_dequeue_correct_thread(self):
        """pop_head for a thread removes only that thread's head entry."""
        ftq = make_ftq(max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_ftq(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1100))
        tick_ftq(ftq)

        # Clear bpu_history_valid for tid=0
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)

        assert ftq.size(0) == 1
        assert ftq.size(1) == 1

    def test_is_empty_per_thread(self):
        """size(tid) returns per-thread count."""
        ftq = make_ftq(max_threads=2)
        assert ftq.size(0) == 0
        assert ftq.size(1) == 0

        ftq.insert(1, make_ftq_insert_req(ftq_tid=1))
        tick_ftq(ftq)

        assert ftq.size(0) == 0
        assert ftq.size(1) == 1

    def test_is_full_global(self):
        """is_full is based on global buffer capacity."""
        ftq = make_ftq(ftq_entries=2, max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)

        # Buffer is full globally
        assert ftq.is_full() is True
        assert ftq.is_full() is True

    def test_insert_rejected_when_invalid(self):
        """Insert is rejected when FTQ status is INVALID for that tid."""
        ftq = make_ftq(max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        # tid=0 rejected (INVALID), count stays at 1
        assert ftq.size(0) == 1

        # tid=1 should still accept inserts
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1))
        tick_ftq(ftq)
        assert ftq.size(1) == 1

    def test_reset_state_preserves_other_thread(self):
        """reset_state for one thread preserves the other thread's entries."""
        ftq = make_ftq(max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_ftq(ftq)

        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.size(0) == 0
        assert ftq.size(1) == 1

    def test_per_thread_status(self):
        """Each thread has independent status."""
        ftq = make_ftq(max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1))
        tick_ftq(ftq)

        ftq.invalidate(0)
        tick_ftq(ftq)

        assert ftq.get_status(0) == FTQCL.INVALID
        assert ftq.get_status(1) == FTQCL.VALID

    def test_per_thread_head_reg(self):
        """Each thread has an independent head register."""
        ftq = make_ftq(max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_ftq(ftq)

        resp0 = ftq.read_head(0)
        resp1 = ftq.read_head(1)
        assert resp0.head_entry.start_pc == 0x1000
        assert resp1.head_entry.start_pc == 0x2000


# =====================================================================
# Group 14: Recovery Timing
# =====================================================================


class TestRecoveryTiming:
    """Group 14: Recovery timing scenarios."""

    def test_bac_initiated_squash_recovery(self):
        """BAC-initiated squash clears entries and recovers to VALID."""
        ftq = make_ftq()
        for i in range(3):
            ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
            tick_ftq(ftq)

        ftq.squash(0)
        tick_ftq(ftq)

        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.size(0) == 0
        # Can accept new inserts
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x5000))
        tick_ftq(ftq)
        assert ftq.size(0) == 1

    def test_fetch_initiated_recovery(self):
        """Fetch-initiated recovery via reset_state clears and sets VALID."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.INVALID

        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.size(0) == 0
        # Can accept new inserts
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x5000))
        tick_ftq(ftq)
        assert ftq.size(0) == 1

    def test_lock_squash_recovery(self):
        """Lock followed by squash recovers to VALID."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.LOCKED

        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.VALID
        assert ftq.size(0) == 0

    def test_pop_head_failure_triggers_invalidate(self):
        """pop_head failure (Case 1 or 2) sets INVALID, then recovery."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_bpred_hist=5,
            ),
        )
        tick_ftq(ftq)

        # bpu_history_valid is implicit True at insertion
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.success is False
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.INVALID

        # Recovery via reset_state
        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.VALID


# =====================================================================
# Group 15: FTQ Entry Computed Properties
# =====================================================================


class TestFTQEntryComputedProperties:
    """Group 15: FTQHeadEntry computed properties."""

    def _make_entry(self, **kwargs):
        """Helper to create an FTQHeadEntry."""
        defaults = {
            "start_pc": 0x1000,
            "end_pc": 0x1010,
            "pred_target": 0x2000,
            "is_branch": True,
            "branch_taken": True,
            "bpred_hist": 0,
            "bpu_history_valid": False,
        }
        defaults.update(kwargs)
        return FTQHeadEntry(**defaults)

    def test_entry_start_address(self):
        """start_address returns start_pc."""
        entry = self._make_entry(start_pc=0x1000)
        assert entry.start_address() == 0x1000

    def test_entry_end_address(self):
        """end_address returns end_pc."""
        entry = self._make_entry(end_pc=0x1010)
        assert entry.end_address() == 0x1010

    def test_entry_size(self):
        """size returns end_address - start_address."""
        entry = self._make_entry(start_pc=0x1000, end_pc=0x1010)
        assert entry.size() == 0x10

    def test_entry_in_range(self):
        """in_range returns True when addr is within [start, end]."""
        entry = self._make_entry(start_pc=0x1000, end_pc=0x1010)
        assert entry.in_range(0x1000) is True
        assert entry.in_range(0x1005) is True
        assert entry.in_range(0x1010) is True
        assert entry.in_range(0x0FFF) is False
        assert entry.in_range(0x1011) is False

    def test_entry_is_exit_inst(self):
        """is_exit_inst returns True when addr == end_address."""
        entry = self._make_entry(end_pc=0x1010)
        assert entry.is_exit_inst(0x1010) is True
        assert entry.is_exit_inst(0x1000) is False

    def test_entry_is_exit_branch(self):
        """is_exit_branch returns True when addr is exit AND is_branch."""
        entry = self._make_entry(end_pc=0x1010, is_branch=True)
        assert entry.is_exit_branch(0x1010) is True
        assert entry.is_exit_branch(0x1000) is False

        entry_no_branch = self._make_entry(end_pc=0x1010, is_branch=False)
        assert entry_no_branch.is_exit_branch(0x1010) is False

    def test_entry_has_exceeded(self):
        """has_exceeded returns True when addr > end_address."""
        entry = self._make_entry(end_pc=0x1010)
        assert entry.has_exceeded(0x1011) is True
        assert entry.has_exceeded(0x1010) is False
        assert entry.has_exceeded(0x1000) is False


# =====================================================================
# Group 16: Concurrent Operations
# =====================================================================


class TestConcurrentOperations:
    """Group 16: Concurrent operations in the same cycle."""

    def test_concurrent_insert_pop(self):
        """Insert and pop in the same cycle: pop processes first (insert buffered)."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_ftq(ftq)

        # Clear bpu_history_valid so pop succeeds
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        # Insert and pop in same cycle
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x3000))
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)

        # Both should be processed
        assert ftq.size(0) == 2  # Was 2, -1 pop, +1 insert

    def test_concurrent_insert_squash(self):
        """Insert and squash in same cycle: squash wins (clears all)."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        ftq.squash(0)
        tick_ftq(ftq)

        # Insert is processed first (Phase 2), then squash (Phase 4)
        # Squash clears everything including the just-inserted entry
        assert ftq.size(0) == 0
        assert ftq.get_status(0) == FTQCL.VALID

    def test_concurrent_pop_invalidate(self):
        """Pop and invalidate in same cycle: pop processes first."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_ftq(ftq)

        # Clear bpu_history_valid so pop succeeds
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        ftq.pop_head(make_pop_head_req(tid=0))
        ftq.invalidate(0)
        tick_ftq(ftq)

        # Pop removes one entry, invalidate sets INVALID on remaining
        assert ftq.get_status(0) == FTQCL.INVALID
        assert ftq.size(0) == 1


# =====================================================================
# Group 17: Edge Cases
# =====================================================================


class TestEdgeCases:
    """Group 17: Edge case tests."""

    def test_single_entry_queue(self):
        """FTQ with capacity 1 works correctly."""
        ftq = make_ftq(ftq_entries=1)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)

        assert ftq.size(0) == 1
        assert ftq.is_full() is True

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x1000

        # Clear bpu_history_valid so pop succeeds
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)
        assert ftq.size(0) == 0

    def test_wrap_around(self):
        """Circular buffer wraps around correctly."""
        ftq = make_ftq(ftq_entries=4)
        # Fill the buffer
        for i in range(4):
            ftq.insert(
                0,
                make_ftq_insert_req(
                    ftq_tid=0, ftq_start_pc=0x1000 + i * 0x100
                ),
            )
            tick_ftq(ftq)

        # Clear bpu_history_valid so pops succeed
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        # Pop all entries
        for _ in range(4):
            ftq.pop_head(make_pop_head_req(tid=0))
            tick_ftq(ftq)

        assert ftq.size(0) == 0

        # Insert again - should wrap around
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x4000),
        )
        tick_ftq(ftq)

        assert ftq.size(0) == 1
        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x4000

    def test_insert_after_squash(self):
        """Insert works correctly after squash."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_ftq(ftq)
        ftq.squash(0)
        tick_ftq(ftq)

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_ftq(ftq)

        assert ftq.size(0) == 1
        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x2000

    def test_multiple_squashes(self):
        """Multiple consecutive squashes are handled correctly."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_ftq(ftq)

        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq.size(0) == 0

        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq.size(0) == 0
        assert ftq.get_status(0) == FTQCL.VALID

    def test_bpu_history_valid_lifecycle(self):
        """bpu_history_valid lifecycle: implicit True at insert, cleared by backward iter, triggers pop failure."""
        ftq = make_ftq()
        # Insert with bpred_hist (bpu_history_valid implicit True)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
                ftq_bpred_hist=5,
            ),
        )
        tick_ftq(ftq)

        # Pop should fail (Case 1) because bpu_history_valid is True
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.success is False
        assert resp.fail_reason == 0
        tick_ftq(ftq)
        assert ftq.get_status(0) == FTQCL.INVALID

        # Clear bpu_history via backward iteration
        ftq.reset_state(0)
        tick_ftq(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
                ftq_bpred_hist=5,
            ),
        )
        tick_ftq(ftq)

        # Clear history via backward iteration
        def clear_history(entry):
            entry.bpu_history_valid = False
            entry.bpred_hist = 0

        ftq.for_all_backward(0, clear_history)

        # Now pop should succeed
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.success is True
        tick_ftq(ftq)
        assert ftq.size(0) == 0

    def test_seqnum_not_stored_in_sram(self):
        """ft_seqnum is not stored in SRAM entries (Section 9.2 bypass).

        After pop+SRAM-read-bubble, the new head's seqnum should be 0
        because seqnum is only forwarded on insert, not stored in SRAM.
        """
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000, ftq_seqnum=10),
        )
        tick_ftq(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000, ftq_seqnum=20),
        )
        tick_ftq(ftq)

        # First entry has seqnum=10 (forwarded on insert)
        resp = ftq.read_head(0)
        assert resp.head_entry.ft_seqnum == 10

        # Clear bpu_history_valid so pop succeeds
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        # Pop first entry
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_ftq(ftq)  # Process pop
        tick_ftq(ftq)  # Resolve SRAM read bubble

        # Second entry's seqnum is 0 (not stored in SRAM, bypass design)
        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.ft_seqnum == 0  # seqnum bypassed, not in SRAM
