"""Comprehensive tests for FTQCL component.

Tests cover all 15 groups: construction/reset, insert, readHead, popHead,
squash, invalidate, resetState, status queries,
control signal arbitration, head register / SRAM read bubble,
SMT multi-thread, recovery timing, FTQ entry computed properties,
concurrent operations, and edge cases.

Spec reference: FTQ Block Spec Sections 2-3, 9.
"""

from .conftest import (
    make_ftq,
    make_ftq_insert_req,
    make_pop_head_req,
    make_read_head_req,
    tick_commit,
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
        assert ftq._cfg_ftq_entries == 8
        assert ftq._cfg_max_threads == 1

    def test_construct_custom(self):
        """FTQCL constructs with custom parameters."""
        ftq = make_ftq(cfg_ftq_entries=16, max_threads=2)
        assert ftq._cfg_ftq_entries == 16
        assert ftq._cfg_max_threads == 2

    def test_initial_state(self):
        """After construction: empty, not full, ready."""
        ftq = make_ftq()
        assert ftq.size(0) == 0
        assert ftq.is_full(0) is False
        assert ftq.is_ready(0) is True
        assert ftq.is_head_ready(0) is False
        assert ftq.size(0) == 0
        assert ftq.num_free_entries(0) == 8
        assert ftq._state_ftq_status[0] == FTQCL.VALID

    def test_reset_clears_all(self):
        """Reset clears all entries and state."""
        ftq = make_ftq()
        req = make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000)
        ftq.insert(0, req)
        tick_commit(ftq)
        assert ftq.size(0) == 1

        ftq.reset_state(0)
        tick_commit(ftq)
        assert ftq.size(0) == 0
        assert ftq.size(0) == 0

    def test_reset_initial_signals(self):
        """After reset_state: valid, head not valid."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)

        ftq.reset_state(0)
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.VALID
        assert ftq.is_ready(0) is True
        assert ftq._state_head_valid[0] is False

    def test_status_enum_values(self):
        """Status enum values match spec Section 5.3 HW recommendation.

        Spec reference: Section 5.3 - Invalid=0, Valid=1.
        FSM is 2-state (1-bit): LOCKED removed.
        """
        assert FTQCL.INVALID == 0
        assert FTQCL.VALID == 1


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
        tick_commit(ftq)
        assert ftq.size(0) == 1
        assert ftq.size(0) == 1

    def test_insert_multiple(self):
        """Insert multiple entries up to capacity."""
        ftq = make_ftq(cfg_ftq_entries=4)
        for i in range(4):
            req = make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1000 + i * 0x20
            )
            result = ftq.insert(0, req)
            assert result is True
            tick_commit(ftq)
        assert ftq.size(0) == 4
        assert ftq.size(0) == 4

    def test_insert_full_fails(self):
        """Insert when FTQ is full is rejected by _process_update_ff."""
        ftq = make_ftq(cfg_ftq_entries=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_commit(ftq)
        assert ftq.is_full(0) is True

        # Insert returns True (buffers the request), but _process_update_ff
        # will reject it because the queue is full
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x3000))
        tick_commit(ftq)
        # Count should still be 2
        assert ftq.size(0) == 2

    def test_insert_invalid_fails(self):
        """Insert when FTQ status is INVALID is rejected."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        # Set INVALID via pop_head Case 1 (bpu_history_valid=True, implicit at insertion)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.INVALID

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_commit(ftq)
        # Should not have increased
        assert ftq.size(0) == 1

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
        )
        ftq.insert(0, req)
        tick_commit(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        entry = resp.head_entry
        assert entry.start_pc == 0x1000
        assert entry.end_pc == 0x1010
        assert entry.pred_target == 0x2000
        assert entry.is_branch is True
        assert entry.branch_taken is True
        assert entry.bpu_history_valid is True

    def test_insert_empty_makes_head_valid(self):
        """Inserting into empty queue makes head_valid True (forward path)."""
        ftq = make_ftq()
        assert ftq._state_head_valid[0] is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True

    def test_insert_full_status(self):
        """is_full returns True when all entries are used."""
        ftq = make_ftq(cfg_ftq_entries=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq.is_full(0) is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq.is_full(0) is True

    def test_insert_bpu_history_valid_default(self):
        """bpu_history_valid is implicit True at insertion (Section 2.1).

        Spec reference: Section 2.1 - bpu_history_valid is implicit True
        at insertion. Use clear_head_history(tid) to clear it.
        """
        ftq = make_ftq()
        # Insert without setting bpu_history_valid - implicit True per Section 2.1
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.bpu_history_valid is True

    def test_insert_bb_idx_forwarding(self):
        """ft_bb_idx is forwarded from bac_to_ftq to head register.

        Spec reference: Section 9.2 - bb_idx is the universal index
        into StorageManager, forwarded from bac_to_ftq pipeline
        register to ftq_to_fetch output.
        """
        ftq = make_ftq()
        req = make_ftq_insert_req(
            ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=42
        )
        ftq.insert(0, req)
        tick_commit(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.ft_bb_idx == 42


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
        tick_commit(ftq)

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
        tick_commit(ftq)
        # Set INVALID via pop_head Case 1 (bpu_history_valid=True)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)

        resp = ftq.read_head(0)
        # head_valid requires status != INVALID
        assert resp.head_valid is False
        assert resp.head_ready is False

    def test_read_head_correct_thread(self):
        """read_head returns the correct thread's head entry."""
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000),
        )
        tick_commit(ftq)
        ftq.insert(
            1,
            make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000),
        )
        tick_commit(ftq)

        resp0 = ftq.read_head(0)
        resp1 = ftq.read_head(1)
        assert resp0.head_entry.start_pc == 0x1000
        assert resp1.head_entry.start_pc == 0x2000

    def test_read_head_not_valid_after_pop(self):
        """After popHead, head_valid is False until bubble resolves."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        req = make_pop_head_req(tid=0)
        ftq.pop_head(req)
        tick_commit(ftq)

        # head_valid should be False (queue is empty)
        resp = ftq.read_head(0)
        assert resp.head_valid is False

    def test_head_ready_signal(self):
        """head_ready is True when status != INVALID and count > 0."""
        ftq = make_ftq()
        # Empty: head_ready is False
        assert ftq.is_head_ready(0) is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        # Has entry: head_ready is True
        assert ftq.is_head_ready(0) is True

        # Set INVALID via pop_head Case 1 (bpu_history_valid=True)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)
        # INVALID: head_ready is False
        assert ftq.is_head_ready(0) is False


# =====================================================================
# Group 4: PopHead Operations
# =====================================================================


class TestPopHeadOperations:
    """Group 4: FTQ pop_head operations."""

    def test_pop_head_success(self):
        """pop_head succeeds when head entry is valid and bpu_history_valid is cleared."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        # v2 delta §5.3 (F-30): clear_head_history is only legal paired with a
        # same-cycle pop_head, which is what Fetch issues.
        ftq.clear_head_history(0)
        req = make_pop_head_req(tid=0)
        resp = ftq.pop_head(req)
        assert resp.valid is True
        assert resp.success is True
        assert resp.fail_reason == 0

        tick_commit(ftq)
        assert ftq.size(0) == 0

    def test_pop_head_failure_case1(self):
        """pop_head fails with reason 0 when bpu_history_valid=1.

        Spec reference: Section 2.3.2 Failure Case 1.
        Entry is NOT removed, FTQ transitions to INVALID.
        """
        ftq = make_ftq()
        # bpu_history_valid is implicit True at insertion (Section 2.1)
        req = make_ftq_insert_req(
            ftq_tid=0,
            ftq_start_pc=0x1000,
        )
        ftq.insert(0, req)
        tick_commit(ftq)

        pop_req = make_pop_head_req(tid=0)
        resp = ftq.pop_head(pop_req)
        assert resp.valid is True
        assert resp.success is False
        assert resp.fail_reason == 0

        tick_commit(ftq)
        # Entry should NOT be removed (Case 1)
        assert ftq.size(0) == 1
        # Status should be INVALID
        assert ftq._state_ftq_status[0] == FTQCL.INVALID
        # head_valid should be deasserted (Gap 1a fix)
        assert ftq._state_head_valid[0] is False
        # sram_read_pending should be cleared (Gap 1b fix)
        assert ftq._state_sram_read_pending[0] is False

    def test_pop_head_advances_head(self):
        """pop_head removes the head and next read_head returns the next entry."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000),
        )
        tick_commit(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000),
        )
        tick_commit(ftq)

        # v2 delta §5.3 (F-30): clear paired with the same-cycle pop.
        ftq.clear_head_history(0)
        ftq.pop_head(make_pop_head_req(tid=0))
        # pop_head needs 4 ticks: 2 for commit + 2 for SRAM read bubble
        tick_commit(ftq, n=2)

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
        tick_commit(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000),
        )
        tick_commit(ftq)

        # v2 delta §5.3 (F-30): clear paired with the same-cycle pop.
        ftq.clear_head_history(0)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)  # Commit pop state change

        # head_valid is False during the bubble cycle (after commit)
        # sram_read_pending is True during the bubble cycle
        assert ftq._state_sram_read_pending[0] is True

        ftq.sim_tick()  # Resolve SRAM read bubble
        ftq.sim_tick()  # Commit new head to _state_head_reg

        # After bubble resolves, head_valid is True with the next entry
        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x2000

    def test_pop_head_empties_queue(self):
        """Popping the last entry empties the queue."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        # v2 delta §5.3 (F-30): clear paired with the same-cycle pop.
        ftq.clear_head_history(0)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)

        assert ftq.size(0) == 0
        assert ftq.size(0) == 0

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
            tick_commit(ftq)

        for i in range(3):
            resp = ftq.read_head(0)
            assert resp.head_valid is True
            assert resp.head_entry.start_pc == 0x1000 + i * 0x100
            # v2 delta §5.3 (F-30): clear paired with the same-cycle pop.
            ftq.clear_head_history(0)
            ftq.pop_head(make_pop_head_req(tid=0))
            # pop_head needs 4 ticks: 2 for commit + 2 for SRAM read bubble
            tick_commit(ftq, n=2)

    def test_pop_head_case1_deasserts_head_valid(self):
        """popHead Case 1 deasserts _state_head_valid (Gap 1a fix).

        Spec reference: Section 2.7 truth table - popHead failure
        deasserts head_valid (FTQ → Invalid, consumption blocked).
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        assert ftq._state_head_valid[0] is True

        # popHead Case 1: bpu_history_valid=True (implicit at insertion)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)

        # _state_head_valid should be deasserted
        assert ftq._state_head_valid[0] is False
        assert ftq._state_sram_read_pending[0] is False

    def test_pop_head_case1_clears_sram_read_pending(self):
        """popHead Case 1 clears _state_sram_read_pending (Gap 1b fix).

        No SRAM read is needed since the entry is not removed.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        # popHead Case 1
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)

        assert ftq._state_sram_read_pending[0] is False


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
            tick_commit(ftq)
        assert ftq.size(0) == 3

        ftq.squash(0)
        tick_commit(ftq)
        assert ftq.size(0) == 0
        assert ftq.size(0) == 0

    def test_squash_sets_valid(self):
        """Squash sets status to VALID."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        # Set INVALID via pop_head Case 1 (bpu_history_valid=True)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.INVALID

        ftq.squash(0)
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.VALID

    def test_squash_resets_pointers(self):
        """Squash resets StorageManager head/tail/count for the thread."""
        ftq = make_ftq()
        for i in range(3):
            ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
            tick_commit(ftq)

        ftq.squash(0)
        ftq.sim_tick()  # Tick 1: FTQ processes squash, calls sm.clear(tid) (buffered)
        ftq.sim_tick()  # Tick 2: SM @update_ff commits the clear

        assert ftq.sm.head(0) == -1  # StorageManagerCL.INVALID
        assert ftq.sm.tail(0) == -1  # StorageManagerCL.INVALID
        assert ftq.sm.count(0) == 0

    def test_squash_from_invalid(self):
        """Squash from INVALID state sets VALID and clears entries."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        # Set INVALID via pop_head Case 1 (bpu_history_valid=True)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.INVALID

        ftq.squash(0)
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.VALID
        assert ftq.size(0) == 0

    def test_squash_preserves_other_thread(self):
        """Squashing one thread preserves entries of another thread."""
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_commit(ftq)

        ftq.squash(0)
        tick_commit(ftq)

        assert ftq.size(0) == 0
        assert ftq.size(1) == 1

    def test_squash_deasserts_head_valid(self):
        """Squash deasserts head_valid for the thread."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq._state_head_valid[0] is True

        ftq.squash(0)
        tick_commit(ftq)
        assert ftq._state_head_valid[0] is False

    def test_squash_single_cycle(self):
        """Squash takes effect in a single cycle."""
        ftq = make_ftq()
        for i in range(3):
            ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
            tick_commit(ftq)

        ftq.squash(0)
        tick_commit(ftq)
        # All cleared in one tick
        assert ftq.size(0) == 0
        assert ftq._state_ftq_status[0] == FTQCL.VALID

    def test_squash_preserves_other_thread_head_reg(self):
        """Squashing one thread preserves the other thread's _state_head_reg.

        Spec reference: Section 2.7 - per-thread state is independent.
        After squash+compact, the other thread's _state_head_reg should still
        be valid and point to the correct entry.
        """
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_commit(ftq)

        # Verify both heads are valid
        assert ftq._state_head_valid[0] is True
        assert ftq._state_head_valid[1] is True
        assert ftq._state_head_reg[1].start_pc == 0x2000

        ftq.squash(0)
        tick_commit(ftq)

        # tid=1 head_reg should still be valid
        assert ftq._state_head_valid[1] is True
        assert ftq._state_head_reg[1].start_pc == 0x2000
        assert ftq.size(1) == 1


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
            tick_commit(ftq)

        ftq.reset_state(0)
        tick_commit(ftq)
        assert ftq.size(0) == 0
        assert ftq.size(0) == 0

    def test_reset_state_sets_valid(self):
        """reset_state sets status to VALID."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        # Set INVALID via pop_head Case 1 (bpu_history_valid=True)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)

        ftq.reset_state(0)
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.VALID
        assert ftq.is_ready(0) is True

    def test_reset_state_preserves_other_thread(self):
        """reset_state for one thread preserves other thread's entries."""
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_commit(ftq)

        ftq.reset_state(0)
        tick_commit(ftq)
        assert ftq.size(0) == 0
        assert ftq.size(1) == 1


# =====================================================================
# Group 9: Status Queries
# =====================================================================


class TestStatusQueries:
    """Group 9: FTQ status query methods."""

    def test_is_full(self):
        """is_full reflects per-thread buffer capacity."""
        ftq = make_ftq(cfg_ftq_entries=2)
        assert ftq.is_full(0) is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq.is_full(0) is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq.is_full(0) is True

    def test_is_ready(self):
        """is_ready returns True when status != INVALID."""
        ftq = make_ftq()
        assert ftq.is_ready(0) is True

        # Set INVALID via pop_head Case 1 (bpu_history_valid=True)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)
        assert ftq.is_ready(0) is False

        ftq.reset_state(0)
        tick_commit(ftq)
        assert ftq.is_ready(0) is True

    def test_is_head_ready(self):
        """is_head_ready is True when status != INVALID and count > 0."""
        ftq = make_ftq()
        assert ftq.is_head_ready(0) is False

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq.is_head_ready(0) is True

        # Set INVALID via pop_head Case 1 (bpu_history_valid=True)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)
        assert ftq.is_head_ready(0) is False

    def test_num_free_entries(self):
        """num_free_entries returns correct count."""
        ftq = make_ftq(cfg_ftq_entries=4)
        assert ftq.num_free_entries(0) == 4

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq.num_free_entries(0) == 3

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq.num_free_entries(0) == 2

    def test_size(self):
        """size returns per-thread entry count."""
        ftq = make_ftq(cfg_max_threads=2)
        assert ftq.size(0) == 0
        assert ftq.size(1) == 0

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq.size(0) == 1
        assert ftq.size(1) == 0

        ftq.insert(1, make_ftq_insert_req(ftq_tid=1))
        tick_commit(ftq)
        assert ftq.size(0) == 1
        assert ftq.size(1) == 1

    def test_is_empty(self):
        """isEmpty returns True when no entries for tid.

        Spec reference: Section 2.8, Section 9.6.
        """
        ftq = make_ftq()
        assert ftq.is_empty(0) is True

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq.is_empty(0) is False

        # v2 delta §5.3 (F-30): clear paired with the same-cycle pop.
        ftq.clear_head_history(0)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)
        # After pop, queue is empty
        assert ftq.is_empty(0) is True

    def test_is_empty_per_thread(self):
        """isEmpty is per-thread.

        Spec reference: Section 2.8.
        """
        ftq = make_ftq(cfg_max_threads=2)
        assert ftq.is_empty(0) is True
        assert ftq.is_empty(1) is True

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq.is_empty(0) is False
        assert ftq.is_empty(1) is True


# =====================================================================
# Group 11: Control Signal Arbitration
# =====================================================================


class TestControlSignalArbitration:
    """Group 11: Control signal arbitration priority: reset_state > squash."""

    def test_squash_from_any_state(self):
        """Squash transitions to VALID from any state."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)

        # From INVALID (set via pop_head Case 1)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)
        ftq.squash(0)
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.VALID


# =====================================================================
# Group 12: Head Register and SRAM Read Bubble
# =====================================================================


class TestHeadRegisterAndBubble:
    """Group 12: Head register and SRAM read bubble behavior."""

    def test_head_reg_initially_invalid(self):
        """Head register is initially invalid."""
        ftq = make_ftq()
        assert ftq._state_head_valid[0] is False
        assert ftq._state_head_reg[0] is None

    def test_head_reg_set_on_insert(self):
        """Head register is set when inserting into empty queue."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        assert ftq._state_head_valid[0] is True
        assert ftq._state_head_reg[0] is not None
        assert ftq._state_head_reg[0].start_pc == 0x1000

    def test_head_reg_bubble_after_pop(self):
        """After popHead, head_valid is deasserted, then set after bubble resolves."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000),
        )
        tick_commit(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000),
        )
        tick_commit(ftq)

        # v2 delta §5.3 (F-30): clear paired with the same-cycle pop.
        ftq.clear_head_history(0)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)  # Commit pop state change

        # During bubble: sram_read_pending is True
        assert ftq._state_sram_read_pending[0] is True

        ftq.sim_tick()  # Resolve SRAM read bubble
        ftq.sim_tick()  # Commit new head to _state_head_reg

        # After bubble resolves: head_valid is True with next entry
        assert ftq._state_head_valid[0] is True
        assert ftq._state_head_reg[0].start_pc == 0x2000

    def test_head_reg_valid_next_cycle(self):
        """Head register becomes valid in the next cycle after insert."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        resp = ftq.read_head(0)
        assert resp.head_valid is True

    def test_head_reg_deasserted_on_squash(self):
        """Head register is deasserted on squash."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert ftq._state_head_valid[0] is True

        ftq.squash(0)
        tick_commit(ftq)
        assert ftq._state_head_valid[0] is False

    def test_head_reg_forward_on_insert_empty(self):
        """Inserting into empty queue forwards data to _state_head_reg immediately."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1000, ftq_end_pc=0x1010
            ),
        )
        tick_commit(ftq)

        # No SRAM read bubble: _state_head_reg set directly
        assert ftq._state_head_valid[0] is True
        assert ftq._state_head_reg[0].start_pc == 0x1000
        assert ftq._state_head_reg[0].end_pc == 0x1010

    def test_head_reg_bb_idx_forwarded(self):
        """ft_bb_idx is forwarded to _state_head_reg on insert into empty queue.

        Spec reference: Section 9.2 - bb_idx is the universal index
        into StorageManager, forwarded from bac_to_ftq.
        """
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=99),
        )
        tick_commit(ftq)

        assert ftq._state_head_valid[0] is True
        assert ftq._state_head_reg[0].ft_bb_idx == 99


# =====================================================================
# Group 13: SMT Multi-Thread
# =====================================================================


class TestSMTMultiThread:
    """Group 13: SMT multi-thread tests."""

    def test_squash_preserves_other_thread(self):
        """Squashing one thread preserves the other thread's entries."""
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_commit(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1100))
        tick_commit(ftq)

        ftq.squash(0)
        tick_commit(ftq)

        assert ftq.size(0) == 0
        assert ftq.size(1) == 1
        assert ftq._state_ftq_status[0] == FTQCL.VALID
        assert ftq._state_ftq_status[1] == FTQCL.VALID

    def test_dequeue_correct_thread(self):
        """pop_head for a thread removes only that thread's head entry."""
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_commit(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1100))
        tick_commit(ftq)

        # v2 delta §5.3 (F-30): clear paired with the same-cycle pop.
        ftq.clear_head_history(0)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)

        assert ftq.size(0) == 1
        assert ftq.size(1) == 1

    def test_is_empty_per_thread(self):
        """size(tid) returns per-thread count."""
        ftq = make_ftq(cfg_max_threads=2)
        assert ftq.size(0) == 0
        assert ftq.size(1) == 0

        ftq.insert(1, make_ftq_insert_req(ftq_tid=1))
        tick_commit(ftq)

        assert ftq.size(0) == 0
        assert ftq.size(1) == 1

    def test_is_full_per_thread(self):
        """is_full is per-thread based on per-thread count."""
        ftq = make_ftq(cfg_ftq_entries=2, max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)

        # tid=0 is full (2 entries for tid=0 in a 2-entry buffer)
        assert ftq.is_full(0) is True
        # tid=1 is NOT full (0 entries for tid=1)
        assert ftq.is_full(1) is False

    def test_insert_rejected_when_invalid(self):
        """Insert is rejected when FTQ status is INVALID for that tid."""
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        # Set INVALID via pop_head Case 1 (bpu_history_valid=True)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        # tid=0 rejected (INVALID), count stays at 1
        assert ftq.size(0) == 1

        # tid=1 should still accept inserts
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1))
        tick_commit(ftq)
        assert ftq.size(1) == 1

    def test_reset_state_preserves_other_thread(self):
        """reset_state for one thread preserves the other thread's entries."""
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_commit(ftq)

        ftq.reset_state(0)
        tick_commit(ftq)
        assert ftq.size(0) == 0
        assert ftq.size(1) == 1

    def test_per_thread_status(self):
        """Each thread has independent status."""
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1))
        tick_commit(ftq)

        # Set INVALID for tid=0 via pop_head Case 1 (bpu_history_valid=True)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)

        assert ftq._state_ftq_status[0] == FTQCL.INVALID
        assert ftq._state_ftq_status[1] == FTQCL.VALID

    def test_per_thread_head_reg(self):
        """Each thread has an independent head register."""
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_commit(ftq)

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
            tick_commit(ftq)

        ftq.squash(0)
        tick_commit(ftq)

        assert ftq._state_ftq_status[0] == FTQCL.VALID
        assert ftq.size(0) == 0
        # Can accept new inserts
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x5000))
        tick_commit(ftq)
        assert ftq.size(0) == 1

    def test_fetch_initiated_recovery(self):
        """Fetch-initiated recovery via reset_state clears and sets VALID."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        # Set INVALID via pop_head Case 1 (bpu_history_valid=True)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.INVALID

        ftq.reset_state(0)
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.VALID
        assert ftq.size(0) == 0
        # Can accept new inserts
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x5000))
        tick_commit(ftq)
        assert ftq.size(0) == 1

    def test_pop_head_failure_triggers_invalidate(self):
        """pop_head failure (bpu_history_valid) sets INVALID, then recovery."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
            ),
        )
        tick_commit(ftq)

        # bpu_history_valid is implicit True at insertion
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.success is False
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.INVALID

        # Recovery via reset_state
        ftq.reset_state(0)
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.VALID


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
        """Insert and pop in the same cycle: both are processed with
        cumulative count updates.

        Note: The implementation uses cumulative count updates
        (pop uses _next_ftq_count, insert uses _next_ftq_count), so
        pop (-1) followed by insert (+1) in the same cycle results in
        net zero change to the count. Size stays at 2.
        The pop still removes the head entry.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_commit(ftq)

        # Insert and pop in same cycle.  The head carries
        # bpu_history_valid=True, so the pop needs the same-cycle clear
        # (v2 delta §5.3 / F-30) -- exactly the pair Fetch issues.
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x3000))
        ftq.clear_head_history(0)
        pop_resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert pop_resp.success is True  # Pop should succeed

        # pop_head needs 4 ticks: 2 for commit + 2 for SRAM read bubble
        tick_commit(ftq, n=2)

        # Cumulative count updates: pop (-1) then insert (+1) = net 0
        # Expected: size = 2 (was 2, net zero change)
        assert ftq.size(0) == 2
        # Pop still removes the head entry (0x1000)
        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x2000  # Second entry is now head

    def test_concurrent_insert_squash(self):
        """Insert and squash in same cycle: squash wins (clears all)."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        ftq.squash(0)
        tick_commit(ftq)

        # Insert is processed first (Phase 2), then squash (Phase 4)
        # Squash clears everything including the just-inserted entry
        assert ftq.size(0) == 0
        assert ftq._state_ftq_status[0] == FTQCL.VALID


# =====================================================================
# Group 17: Edge Cases
# =====================================================================


class TestEdgeCases:
    """Group 17: Edge case tests."""

    def test_single_entry_queue(self):
        """FTQ with capacity 1 works correctly."""
        ftq = make_ftq(cfg_ftq_entries=1)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        assert ftq.size(0) == 1
        assert ftq.is_full(0) is True

        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x1000

        # v2 delta §5.3 (F-30): clear paired with the same-cycle pop.
        ftq.clear_head_history(0)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)
        assert ftq.size(0) == 0

    def test_wrap_around(self):
        """Circular buffer wraps around correctly."""
        ftq = make_ftq(cfg_ftq_entries=4)
        # Fill the buffer
        for i in range(4):
            ftq.insert(
                0,
                make_ftq_insert_req(
                    ftq_tid=0, ftq_start_pc=0x1000 + i * 0x100
                ),
            )
            tick_commit(ftq)

        # Pop all entries (clear head history before each pop)
        for _ in range(4):
            ftq.clear_head_history(0)
            ftq.pop_head(make_pop_head_req(tid=0))
            tick_commit(ftq)

        assert ftq.size(0) == 0

        # Insert again - should wrap around
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x4000),
        )
        tick_commit(ftq)

        assert ftq.size(0) == 1
        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x4000

    def test_insert_after_squash(self):
        """Insert works correctly after squash."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.squash(0)
        tick_commit(ftq)

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_commit(ftq)

        assert ftq.size(0) == 1
        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x2000

    def test_multiple_squashes(self):
        """Multiple consecutive squashes are handled correctly."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)

        ftq.squash(0)
        tick_commit(ftq)
        assert ftq.size(0) == 0

        ftq.squash(0)
        tick_commit(ftq)
        assert ftq.size(0) == 0
        assert ftq._state_ftq_status[0] == FTQCL.VALID

    def test_bpu_history_valid_lifecycle(self):
        """bpu_history_valid lifecycle: implicit True at insert, cleared by clear_head_history, triggers pop failure."""
        ftq = make_ftq()
        # Insert (bpu_history_valid implicit True at insertion per Section 2.1)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
            ),
        )
        tick_commit(ftq)

        # Pop should fail (Case 1) because bpu_history_valid is True
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.success is False
        assert resp.fail_reason == 0
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.INVALID

        # Clear bpu_history via clear_head_history
        ftq.reset_state(0)
        tick_commit(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
            ),
        )
        tick_commit(ftq)

        # Clear history via clear_head_history (paired with the same-cycle
        # pop per v2 delta §5.3 / F-30): the pop now SUCCEEDS where it failed
        # above.
        ftq.clear_head_history(0)
        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp.success is True, (
            "clear_head_history must unblock pop (v1 Section 2.3.2 Case 1)"
        )

        # The paired pop succeeded (bpu_history_valid was cleared first), so
        # the entry is gone -- the lifecycle's point: clear unblocks pop.
        tick_commit(ftq)
        assert ftq.size(0) == 0

    def test_bb_idx_stored_in_sram(self):
        """ft_bb_idx is stored in SRAM entries and read back after pop.

        Spec reference: Section 9.2 - bb_idx is the universal index
        into StorageManager, stored in each entry dict. After pop+
        SRAM-read-bubble, the new head's bb_idx is correctly read
        from SRAM into the head register.
        """
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=10),
        )
        tick_commit(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000, ftq_bb_idx=20),
        )
        tick_commit(ftq)

        # First entry has bb_idx=10 (forwarded on insert)
        resp = ftq.read_head(0)
        assert resp.head_entry.ft_bb_idx == 10

        # v2 delta §5.3 (F-30): clear paired with the same-cycle pop.
        ftq.clear_head_history(0)
        ftq.pop_head(make_pop_head_req(tid=0))
        # pop_head needs 4 ticks: 2 for commit + 2 for SRAM read bubble
        tick_commit(ftq, n=2)

        # Second entry's bb_idx is correctly read from SRAM
        resp = ftq.read_head(0)
        assert resp.head_valid is True
        assert resp.head_entry.ft_bb_idx == 20  # bb_idx stored in SRAM
