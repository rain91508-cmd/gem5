"""FTQCL tests (BAC block test suite).

Spec reference: Section 3.5 BAC <-> FTQ Control.
"""

import os
import sys

# Ensure conftest is loaded for mock pymtl3
sys.path.insert(0, os.path.dirname(__file__))

from conftest import (
    make_ftq,
    make_ftq_insert_req,
    tick_ftq,
)
from o3.interfaces.ftq_pop_head_ifc import PopHeadReq


class TestFTQConstruction:
    """Group 1: FTQ construction and initialization."""

    def test_ftq_construct(self):
        """FTQCL constructs with default parameters."""
        ftq = make_ftq()
        assert ftq is not None
        assert ftq._ftq_entries == 8
        assert ftq._max_threads == 1

    def test_ftq_initial_state(self):
        """After construction: empty, not full, not locked, ready."""
        ftq = make_ftq()
        assert ftq.is_empty(0) is True
        assert ftq.is_full() is False
        assert ftq.is_locked(0) is False
        assert ftq.is_ready(0) is True
        assert ftq.get_count() == 0


class TestFTQInsert:
    """Group 10.1: FTQ insert operations."""

    def test_ftq_insert_single(self):
        """Insert a single entry, check not empty."""
        ftq = make_ftq()
        req = make_ftq_insert_req(
            ftq_entry_valid=True,
            ftq_seqnum=1,
            ftq_tid=0,
            ftq_start_pc=0x1000,
            ftq_end_pc=0x1010,
            ftq_is_branch=True,
        )
        result = ftq.insert(0, req)
        assert result is True
        tick_ftq(ftq)
        assert ftq.is_empty(0) is False
        assert ftq.get_count() == 1

    def test_ftq_insert_multiple(self):
        """Insert multiple entries up to capacity."""
        ftq = make_ftq(ftq_entries=4)
        for i in range(4):
            req = make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=i + 1,
                ftq_tid=0,
                ftq_start_pc=0x1000 + i * 0x20,
            )
            result = ftq.insert(0, req)
            assert result is True
            tick_ftq(ftq)
        assert ftq.get_count() == 4
        assert ftq.is_full() is True

    def test_ftq_insert_full_rejected(self):
        """Insert when FTQ is full is rejected by @update_ff."""
        ftq = make_ftq(ftq_entries=2)
        for i in range(2):
            req = make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=i + 1)
            ftq.insert(0, req)
            tick_ftq(ftq)
        assert ftq.is_full() is True

        # Insert returns True (buffers), but @update_ff rejects it
        req = make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=3)
        result = ftq.insert(0, req)
        assert result is True
        tick_ftq(ftq)
        # Count should still be 2
        assert ftq.get_count() == 2


class TestFTQSquash:
    """Group 10.2: FTQ squash operations."""

    def test_ftq_squash_clears_entries(self):
        """Squash clears all entries and sets Valid status."""
        ftq = make_ftq()
        req = make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=1)
        ftq.insert(0, req)
        tick_ftq(ftq)
        assert ftq.get_count() == 1

        ftq.squash(0)
        tick_ftq(ftq)
        assert ftq.is_empty(0) is True
        assert ftq.get_count() == 0
        assert ftq.is_ready(0) is True


class TestFTQLockUnlock:
    """Group 10.3: FTQ lock/unlock operations."""

    def test_ftq_lock(self):
        """Lock sets FTQ to Locked status."""
        ftq = make_ftq()
        ftq.lock(0)
        tick_ftq(ftq)
        assert ftq.is_locked(0) is True
        assert ftq.is_ready(0) is True  # Locked != Invalid

    def test_ftq_unlock_is_noop(self):
        """unlock() is a no-op per spec Section 2.6.2."""
        ftq = make_ftq()
        ftq.lock(0)
        tick_ftq(ftq)
        assert ftq.is_locked(0) is True
        # unlock is a no-op; lock resolves through popHead failure path
        ftq.unlock()
        assert ftq.is_locked(0) is True

    def test_ftq_unlock_not_locked(self):
        """Unlock when not locked is a no-op."""
        ftq = make_ftq()
        ftq.unlock()  # Should not raise
        assert ftq.is_locked(0) is False


class TestFTQInvalidate:
    """Group 10.4: FTQ invalidate operations."""

    def test_ftq_invalidate(self):
        """Invalidate sets Invalid status, preventing Fetch consumption."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=1))
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)
        assert ftq.is_ready(0) is False  # Invalid means not ready
        assert ftq.is_locked(0) is False  # Invalid != Locked


class TestFTQResetState:
    """Group 10.5: FTQ reset_state operations."""

    def test_ftq_reset_state(self):
        """ResetState clears entries, unlocks, and sets Valid."""
        ftq = make_ftq()
        req = make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=1)
        ftq.insert(0, req)
        tick_ftq(ftq)
        ftq.lock(0)
        tick_ftq(ftq)
        assert ftq.is_locked(0) is True

        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.is_empty(0) is True
        assert ftq.is_locked(0) is False
        assert ftq.is_ready(0) is True
        assert ftq.get_count() == 0


class TestFTQStatus:
    """Group 10.6-7: FTQ status queries."""

    def test_ftq_full_status(self):
        """isFull() returns correct status as entries are added."""
        ftq = make_ftq(ftq_entries=2)
        assert ftq.is_full() is False

        ftq.insert(0, make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=1))
        tick_ftq(ftq)
        assert ftq.is_full() is False

        ftq.insert(0, make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=2))
        tick_ftq(ftq)
        assert ftq.is_full() is True

    def test_ftq_ready_status(self):
        """isReady() reflects Valid/Invalid status."""
        ftq = make_ftq()
        assert ftq.is_ready(0) is True

        ftq.insert(0, make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=1))
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)
        assert ftq.is_ready(0) is False

        ftq.reset_state(0)
        tick_ftq(ftq)
        assert ftq.is_ready(0) is True


class TestFTQPopHead:
    """FTQ pop_head operations (replaces old dequeue)."""

    def test_ftq_pop_head(self):
        """pop_head removes head entry and advances."""
        ftq = make_ftq()
        req = make_ftq_insert_req(
            ftq_entry_valid=True,
            ftq_seqnum=42,
            ftq_start_pc=0x1000,
            ftq_end_pc=0x1010,
        )
        ftq.insert(0, req)
        tick_ftq(ftq)

        # Clear bpu_history_valid so pop succeeds
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        resp = ftq.pop_head(PopHeadReq(tid=0))
        assert resp.success is True
        tick_ftq(ftq)
        assert ftq.is_empty(0) is True

    def test_ftq_pop_head_empty(self):
        """pop_head on empty FTQ returns success=False."""
        ftq = make_ftq()
        resp = ftq.pop_head(PopHeadReq(tid=0))
        assert resp.success is False

    def test_ftq_fifo_order(self):
        """Entries are popped in FIFO order."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_entry_valid=True, ftq_seqnum=1, ftq_start_pc=0x1000
            ),
        )
        tick_ftq(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_entry_valid=True, ftq_seqnum=2, ftq_start_pc=0x2000
            ),
        )
        tick_ftq(ftq)

        # Clear bpu_history_valid so pops succeed
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        resp1 = ftq.pop_head(PopHeadReq(tid=0))
        assert resp1.success is True
        tick_ftq(ftq)
        tick_ftq(ftq)  # Resolve SRAM read bubble

        # Check head is now the second entry
        head = ftq.read_head(0)
        assert head.head_valid is True
        assert head.head_entry.start_pc == 0x2000


class TestFTQReadHead:
    """FTQ read_head operations (replaces old peek_head)."""

    def test_ftq_read_head(self):
        """read_head returns the head entry for a thread."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=10,
                ftq_tid=0,
                ftq_start_pc=0x1000,
            ),
        )
        tick_ftq(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry is not None
        assert resp.head_entry.start_pc == 0x1000

    def test_ftq_read_head_empty(self):
        """read_head on empty FTQ returns head_valid=False."""
        ftq = make_ftq()
        resp = ftq.read_head(0)
        assert resp.head_valid is False
        assert resp.head_entry is None


class TestFTQBackwardIteration:
    """FTQ backward iteration for squashBpuHistories."""

    def test_for_all_backward(self):
        """Iterate entries from tail to head (youngest to oldest)."""
        ftq = make_ftq(ftq_entries=4)
        for i in range(3):
            ftq.insert(
                0,
                make_ftq_insert_req(
                    ftq_entry_valid=True,
                    ftq_seqnum=i + 1,
                    ftq_bpred_hist=(i + 1) * 10,
                ),
            )
            tick_ftq(ftq)

        seqnums = []

        def collect(entry):
            seqnums.append(entry.seqnum)

        ftq.for_all_backward(0, collect)
        # Should be in reverse insertion order: 3, 2, 1
        assert seqnums == [3, 2, 1]

    def test_for_all_backward_empty(self):
        """Backward iteration on empty FTQ does nothing."""
        ftq = make_ftq()
        called = []
        ftq.for_all_backward(0, lambda e: called.append(e))
        assert len(called) == 0


class TestFTQSMT:
    """SMT-correctness tests: per-thread isolation in a shared FTQ.

    All tests use num_threads=2 to exercise multi-thread scenarios.
    """

    def test_squash_preserves_other_thread_entries(self):
        """Squashing tid=0 must not clear tid=1 entries."""
        ftq = make_ftq(ftq_entries=8, max_threads=2)
        # Insert entries for both threads
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=1,
                ftq_tid=0,
                ftq_start_pc=0x1000,
            ),
        )
        tick_ftq(ftq)
        ftq.insert(
            1,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=2,
                ftq_tid=1,
                ftq_start_pc=0x2000,
            ),
        )
        tick_ftq(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=3,
                ftq_tid=0,
                ftq_start_pc=0x3000,
            ),
        )
        tick_ftq(ftq)
        ftq.insert(
            1,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=4,
                ftq_tid=1,
                ftq_start_pc=0x4000,
            ),
        )
        tick_ftq(ftq)

        ftq.squash(0)
        tick_ftq(ftq)

        # tid=0 entries should be gone
        assert ftq.is_empty(0) is True
        # tid=1 entries must remain
        assert ftq.is_empty(1) is False
        tid1_entries = ftq.get_all_entries(1)
        assert len(tid1_entries) == 2
        assert tid1_entries[0].seqnum == 2
        assert tid1_entries[1].seqnum == 4

    def test_pop_head_returns_correct_thread_entry(self):
        """pop_head for tid must return the first entry matching that tid."""
        ftq = make_ftq(ftq_entries=8, max_threads=2)
        # Insert interleaved entries
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=10,
                ftq_tid=0,
                ftq_start_pc=0x1000,
            ),
        )
        tick_ftq(ftq)
        ftq.insert(
            1,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=20,
                ftq_tid=1,
                ftq_start_pc=0x2000,
            ),
        )
        tick_ftq(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=11,
                ftq_tid=0,
                ftq_start_pc=0x1100,
            ),
        )
        tick_ftq(ftq)

        # Clear bpu_history_valid for tid=0 so pop succeeds
        def clear_history(entry):
            entry.bpu_history_valid = False

        ftq.for_all_backward(0, clear_history)

        # Pop tid=0 should remove seqnum=10 (first tid=0 entry)
        resp = ftq.pop_head(PopHeadReq(tid=0))
        assert resp.success is True
        tick_ftq(ftq)

        # tid=1 entry should still be present
        assert ftq.is_empty(1) is False

        # Next head for tid=0 should be seqnum=11
        tick_ftq(ftq)  # Resolve SRAM read bubble
        head = ftq.read_head(0)
        assert head.head_valid is True

        # tid=0 still has one entry, tid=1 still has one
        assert ftq.size(0) == 1
        assert ftq.size(1) == 1

    def test_is_empty_per_thread(self):
        """is_empty(tid) should reflect only that thread's entries."""
        ftq = make_ftq(ftq_entries=8, max_threads=2)
        # Insert only for tid=1
        ftq.insert(
            1,
            make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=1, ftq_tid=1),
        )
        tick_ftq(ftq)

        # tid=0 should be empty, tid=1 should not
        assert ftq.is_empty(0) is True
        assert ftq.is_empty(1) is False

    def test_is_full_global(self):
        """is_full should reflect global buffer capacity (shared buffer)."""
        ftq = make_ftq(ftq_entries=2, max_threads=2)
        # Fill buffer entirely with tid=0 entries
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=1, ftq_tid=0),
        )
        tick_ftq(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=2, ftq_tid=0),
        )
        tick_ftq(ftq)

        # Buffer is full globally
        assert ftq.is_full() is True

    def test_insert_rejected_when_invalid(self):
        """Insert should be rejected when FTQ status is INVALID for that tid."""
        ftq = make_ftq(ftq_entries=8, max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=1, ftq_tid=0))
        tick_ftq(ftq)
        ftq.invalidate(0)
        tick_ftq(ftq)

        # Insert for tid=0 should be buffered but rejected in @update_ff
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=2, ftq_tid=0),
        )
        tick_ftq(ftq)
        # tid=0 count should not have increased
        assert ftq.size(0) == 1

        # tid=1 should still accept inserts
        ftq.insert(
            1,
            make_ftq_insert_req(ftq_entry_valid=True, ftq_seqnum=3, ftq_tid=1),
        )
        tick_ftq(ftq)
        assert ftq.size(1) == 1

    def test_reset_state_preserves_other_thread(self):
        """reset_state(tid) should only clear that thread's entries."""
        ftq = make_ftq(ftq_entries=8, max_threads=2)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=1,
                ftq_tid=0,
                ftq_start_pc=0x1000,
            ),
        )
        tick_ftq(ftq)
        ftq.insert(
            1,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=2,
                ftq_tid=1,
                ftq_start_pc=0x2000,
            ),
        )
        tick_ftq(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=3,
                ftq_tid=0,
                ftq_start_pc=0x3000,
            ),
        )
        tick_ftq(ftq)

        ftq.reset_state(0)
        tick_ftq(ftq)

        # tid=0 should be cleared
        assert ftq.is_empty(0) is True
        assert ftq.is_ready(0) is True

        # tid=1 entries must remain
        assert ftq.is_empty(1) is False
        tid1_entries = ftq.get_all_entries(1)
        assert len(tid1_entries) == 1
        assert tid1_entries[0].seqnum == 2

    def test_read_head_returns_correct_thread_entry(self):
        """read_head(tid) should return the first entry matching that tid."""
        ftq = make_ftq(ftq_entries=8, max_threads=2)
        ftq.insert(
            1,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=20,
                ftq_tid=1,
                ftq_start_pc=0x2000,
            ),
        )
        tick_ftq(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_entry_valid=True,
                ftq_seqnum=10,
                ftq_tid=0,
                ftq_start_pc=0x1000,
            ),
        )
        tick_ftq(ftq)

        # read_head for tid=0 should find start_pc=0x1000
        resp0 = ftq.read_head(0)
        assert resp0.head_valid is True
        assert resp0.head_entry.start_pc == 0x1000

        # read_head for tid=1 should find start_pc=0x2000
        resp1 = ftq.read_head(1)
        assert resp1.head_valid is True
        assert resp1.head_entry.start_pc == 0x2000
