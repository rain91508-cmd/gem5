"""Comprehensive tests for FTQCL component.

Tests cover all 15 groups: construction/reset, insert, head view, popHead,
squash, invalidate, resetState, status queries,
control signal arbitration, the head view and the surfaces ADR-0052 D13 deleted,
SMT multi-thread, recovery timing, FTQ entry computed properties,
concurrent operations, and edge cases.

Spec reference: FTQ Block Spec Sections 2-3, 9.
ADR-0052 D13 ruling 1 (2026-10-18) deleted the FTQ's head register and its
SRAM-read bubble: `FTQCL._state_head_reg` / `_state_head_valid` /
`_state_sram_read_pending` / `_pending_push_to_fetch` / the `ftq_to_fetch` send
port.  Every head assertion below therefore reads the surviving view -- the
storage manager's chain (`sm_peek_front`, via the test-only `read_head_view`
helper) -- or pins the deletion.
"""

import pytest

from .conftest import (
    make_ftq,
    make_ftq_insert_req,
    make_pop_head_req,
    read_head_view,
    tick_commit,
)
from o3.ftq_cl import FTQCL
from o3.interfaces.types import TermKind
from o3.interfaces.ftq_head_entry_ifc import FTQHeadEntry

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
        """After reset_state: valid, and no head view at all.

        Restated 2026-10-19 for ADR-0052 D13 ruling 1 ("no cached FTQ head in
        Fetch", and with it `_head_valid`/`_head_reg`): the queue's only head view
        IS the storage manager's chain (`ftq_cl.py` State Invariants), so a
        per-thread reset deasserts the head by freeing the chain, and there is no
        register left to clear alongside it.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)

        ftq.reset_state(0)
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.VALID
        assert ftq.is_ready(0) is True
        assert ftq.is_empty(0) is True
        resp = read_head_view(ftq, 0)
        assert resp.head_valid is False
        assert resp.head_entry is None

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
        # Set INVALID via ftq.invalidate_ifc(0) -- after ADR-0052 D13 this is
        # the ONLY driver of INVALID (the pop_head refusal that used to set it
        # is deleted).  Entries are not cleared by the invalidate.
        ftq.invalidate_ifc(0)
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
            ftq_term_kind=int(TermKind.TAKEN),
            ftq_term_slot=7,
        )
        ftq.insert(0, req)
        tick_commit(ftq)

        resp = read_head_view(ftq, 0)
        assert resp.head_valid is True
        entry = resp.head_entry
        assert entry.start_pc == 0x1000
        assert entry.end_pc == 0x1010
        assert entry.pred_target == 0x2000
        assert entry.is_branch is True
        assert entry.term_kind == int(TermKind.TAKEN)
        assert entry.term_slot == 7

    def test_insert_empty_makes_head_valid(self):
        """Inserting into an empty queue makes the head view valid.

        Restated 2026-10-19 for ADR-0052 D13 ruling 1: there is no head register
        to be "made valid by the forward path" -- the chain head is the same
        `sm_peek_front` the peek port and the pop read, so the head view appears
        with the entry's commit and nothing precedes it.  The "empty queue first"
        half of the pin is now the absence of a head view, read off the same port.
        """
        ftq = make_ftq()
        assert read_head_view(ftq, 0).head_valid is False, (
            "an empty queue presents no head: the chain is the only head view"
        )

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        resp = read_head_view(ftq, 0)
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

    def test_insert_bb_idx_forwarding(self):
        """`ft_bb_idx` reaches the head view that the SM chain publishes.

        Spec reference: Section 9.2 -- bb_idx is the universal index into the
        StorageManager.  The v1 continuation of that sentence ("forwarded from
        the bac_to_ftq pipeline register to the ftq_to_fetch output") is gone:
        ADR-0052 D13 deleted `ftq_to_fetch`, and `_entry_to_head_entry` now
        converts the SM's own head entry for the surviving readers (BAC's read
        port and these block tests).
        """
        ftq = make_ftq()
        req = make_ftq_insert_req(
            ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=42
        )
        ftq.insert(0, req)
        tick_commit(ftq)

        resp = read_head_view(ftq, 0)
        assert resp.head_valid is True
        assert resp.head_entry.ft_bb_idx == 42


# =====================================================================
# Group 3: Head View Operations
# =====================================================================


class TestHeadViewOperations:
    """Group 3: FTQ head-view operations (the deleted read port's restatement)."""

    def test_head_view_returns_entry(self):
        """The head view returns the head entry after insert."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1000, ftq_end_pc=0x1010
            ),
        )
        tick_commit(ftq)

        resp = read_head_view(ftq, 0)
        assert resp.head_valid is True
        assert resp.head_entry is not None
        assert resp.head_entry.start_pc == 0x1000
        assert resp.head_entry.end_pc == 0x1010

    def test_head_view_empty(self):
        """The head view on an empty queue returns head_valid=False."""
        ftq = make_ftq()
        resp = read_head_view(ftq, 0)
        assert resp.head_valid is False
        assert resp.head_entry is None
        assert resp.head_ready is False
        assert resp.entry_count == 0

    def test_head_view_invalid(self):
        """The head view when INVALID returns head_valid=False."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        # Set INVALID via ftq.invalidate_ifc(0), the sole remaining driver of
        # INVALID after ADR-0052 D13.
        ftq.invalidate_ifc(0)
        tick_commit(ftq)

        resp = read_head_view(ftq, 0)
        # head_valid requires status != INVALID
        assert resp.head_valid is False
        assert resp.head_ready is False

    def test_head_view_correct_thread(self):
        """The head view returns the correct thread's head entry."""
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

        resp0 = read_head_view(ftq, 0)
        resp1 = read_head_view(ftq, 1)
        assert resp0.head_entry.start_pc == 0x1000
        assert resp1.head_entry.start_pc == 0x2000

    def test_head_view_not_valid_after_pop(self):
        """After the last entry is popped the queue presents no head (ADR-0052 D13
        ruling 1: the head view is the chain, and the chain is empty)."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        req = make_pop_head_req(tid=0)
        ftq.pop_head(req)
        tick_commit(ftq)

        # head_valid should be False (queue is empty)
        resp = read_head_view(ftq, 0)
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

        # Set INVALID via ftq.invalidate_ifc(0), the sole remaining driver of
        # INVALID after ADR-0052 D13.
        ftq.invalidate_ifc(0)
        tick_commit(ftq)
        # INVALID: head_ready is False
        assert ftq.is_head_ready(0) is False


# =====================================================================
# Group 4: PopHead Operations
# =====================================================================


class TestPopHeadOperations:
    """Group 4: FTQ pop_head operations."""

    def test_pop_head_is_unconditional(self):
        """pop_head removes the head with no response to read (ADR-0052 D13).

        The request is buffered in _pending_pop_tid and applied at the next
        clock edge, so the effect is observed after tick_commit.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        assert ftq.pop_head(make_pop_head_req(tid=0)) is None

        tick_commit(ftq)
        assert ftq.size(0) == 0

    def test_pop_head_no_head_raises_caller_bug(self):
        """A pop against a thread with no head is a CALLER BUG: AssertionError.

        Pins ADR-0052 D13 item 6 (the refusal is deleted), whose observable form
        is item 2: popping a thread that has no head raises with a message
        starting "FTQCL.pop_head: thread %d has no head".
        The pop used to refuse (Case 1,
        fail_reason=0) whenever the head's bpu_history_valid was set, which was
        every freshly inserted entry; the only event that could clear that bit
        was clear_head_history, which delta 5.3 / F-30 required in the SAME
        cycle as the pop, so the refusal was unreachable by construction and
        both the bit and the refusal are deleted.  With nothing left to absorb,
        popping a thread that was never filled is a bug in the caller and must
        raise, not be swallowed.
        """
        ftq = make_ftq()
        # No insert at all: thread 0 has no head.  (Read off the head VIEW --
        # ADR-0052 D13 ruling 1 deleted the head register, so the SM chain is
        # the only way to say "no head".)
        assert ftq.size(0) == 0
        assert read_head_view(ftq, 0).head_valid is False

        with pytest.raises(AssertionError) as excinfo:
            ftq.pop_head(make_pop_head_req(tid=0))

        assert str(excinfo.value).startswith(
            "FTQCL.pop_head: thread 0 has no head"
        ), f"unexpected message: {str(excinfo.value)!r}"

    def test_pop_head_leaves_no_refusal_state(self):
        """The pop has nothing left to refuse with.

        Pins ADR-0052 D13 item 6: `clear_head_history` no longer exists at all
        and `pop_head` returns None, so there is no resp.valid / resp.success /
        resp.fail_reason any caller could read.  Non-vacuous by construction:
        if the callee still existed, or the pop still answered with a response
        object, these assertions fail.
        """
        ftq = make_ftq()
        assert not hasattr(ftq, "clear_head_history"), (
            "clear_head_history was deleted with bpu_history_valid "
            "(ADR-0052 D13 item 6); it must not exist on FTQCL"
        )

        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        resp = ftq.pop_head(make_pop_head_req(tid=0))
        assert resp is None, (
            f"pop_head must return None -- the response type is deleted, "
            f"got {resp!r}"
        )

    def test_pop_head_advances_head(self):
        """pop_head removes the head and the next head view returns the next entry."""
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

        ftq.pop_head(make_pop_head_req(tid=0))
        # ADR-0052 D13 ruling 1: one commit cycle is enough -- the SRAM read
        # bubble the second pair of ticks used to wait for is deleted with the
        # head register.  The extra commit is kept only as settle margin.
        tick_commit(ftq, n=2)

        # After bubble resolves, head should be the second entry
        resp = read_head_view(ftq, 0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x2000

    def test_pop_head_leaves_no_bubble(self):
        """A pop needs no repair cycle: the head view is the chain the SAME cycle
        the pop commits.

        Replaces the deleted `test_pop_head_bubble` (its subject was
        `_state_head_valid`/`_state_sram_read_pending`, both deleted by ADR-0052
        D13 ruling 1).  The surviving half of what it pinned -- the successor
        becomes the head -- is asserted here against the SM chain, and its
        no-bubble clause is the point: the register existed only to present a head
        one cycle BEFORE the SM's commit made it peekable, so with the register
        gone the queue has no cycle in which it holds entries and presents no
        head.
        """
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
        assert read_head_view(ftq, 0).head_entry.start_pc == 0x1000

        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)  # one commit is enough: there is nothing to re-read

        resp = read_head_view(ftq, 0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x2000
        # The head view and the chain are one and the same object's fields
        # (ruling 1: "the queue's only head view is the SM chain").
        assert resp.head_entry.end_pc == ftq.sm.peek_front(0).end_pc

    def test_pop_head_empties_queue(self):
        """Popping the last entry empties the queue."""
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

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
            resp = read_head_view(ftq, 0)
            assert resp.head_valid is True
            assert resp.head_entry.start_pc == 0x1000 + i * 0x100
            ftq.pop_head(make_pop_head_req(tid=0))
            # pop_head needs 4 ticks: 2 for commit + 2 for SRAM read bubble
            tick_commit(ftq, n=2)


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
        # Set INVALID via ftq.invalidate_ifc(0), the sole remaining driver of
        # INVALID after ADR-0052 D13.
        ftq.invalidate_ifc(0)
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
        # Set INVALID via ftq.invalidate_ifc(0), the sole remaining driver of
        # INVALID after ADR-0052 D13.
        ftq.invalidate_ifc(0)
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
        """A squash leaves the queue with no head view.

        Restated 2026-10-19 for ADR-0052 D13 ruling 1: what deasserts the head is
        the chain being freed (`sm_clear`), not a head-register bit; the queue has
        no other head view to leave stale.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        assert read_head_view(ftq, 0).head_valid is True

        ftq.squash(0)
        tick_commit(ftq)
        resp = read_head_view(ftq, 0)
        assert resp.head_valid is False
        assert resp.head_entry is None
        assert ftq.sm.peek_front(0) is None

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

    def test_squash_preserves_other_thread_head_view(self):
        """Squashing one thread leaves the other thread's head view intact.

        Restated 2026-10-19 for ADR-0052 D13 ruling 1: the per-thread
        independence this pinned is a property of the SM chains now, not of a
        per-thread head register (which is deleted).  Spec reference: Section 2.7
        -- per-thread state is independent; each thread's chain head is its own,
        so a flush of tid 0 must not rename or void tid 1's head.
        """
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_commit(ftq)

        # Verify both head views name their own thread's entry.
        assert read_head_view(ftq, 0).head_entry.start_pc == 0x1000
        assert read_head_view(ftq, 1).head_entry.start_pc == 0x2000

        ftq.squash(0)
        tick_commit(ftq)

        assert read_head_view(ftq, 0).head_valid is False, (
            "the flushed thread presents no head"
        )
        resp1 = read_head_view(ftq, 1)
        assert resp1.head_valid is True
        assert resp1.head_entry.start_pc == 0x2000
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
        # Set INVALID via ftq.invalidate_ifc(0), the sole remaining driver of
        # INVALID after ADR-0052 D13.
        ftq.invalidate_ifc(0)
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

        # Reach INVALID (via invalidate_ifc, the sole driver after D13) with an
        # entry queued.
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0))
        tick_commit(ftq)
        ftq.invalidate_ifc(0)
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

        # Set INVALID via ftq.invalidate_ifc(0), the sole remaining driver of
        # INVALID after ADR-0052 D13.
        ftq.invalidate_ifc(0)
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

        # From INVALID (set via invalidate_ifc, the sole driver after D13)
        ftq.invalidate_ifc(0)
        tick_commit(ftq)
        ftq.squash(0)
        tick_commit(ftq)
        assert ftq._state_ftq_status[0] == FTQCL.VALID


# =====================================================================
# Group 12: THE HEAD VIEW, AND THE SURFACES D13 DELETED
# ---------------------------------------------------------------------
# This group used to pin the FTQ's head REGISTER and its 1-cycle SRAM read
# bubble.  ADR-0052 D13 ruling 1 deleted both (`_state_head_reg`,
# `_state_head_valid`, `_state_sram_read_pending`, `_pending_push_to_fetch`,
# `_push_ftq_to_fetch`, `ftq_to_fetch`): the register existed to hand Fetch's
# head CACHE a head one cycle before the SM's commit made it peekable, and with
# no copy downstream there is nothing to hide and nothing to bubble.  What
# survives, and what is asserted below, is the queue's single head view --
# `sm_peek_front(tid)` -- plus the deletion itself, so the removed surfaces
# cannot be quietly reintroduced.
# =====================================================================


class TestHeadViewAndDeletedSurfaces:
    """Group 12: the SM-chain head view, and no head register to be pending."""

    def test_head_view_initially_absent_and_no_head_surface_exists(self):
        """ADR-0052 D13 ruling 1: at reset the queue presents no head, and the
        head-copy machinery is not merely idle, it is absent.

        Restated from `test_head_reg_initially_invalid`, whose two assertions were
        reads of `_state_head_valid` / `_state_head_reg`.  The "no head at reset"
        law survives as the chain being empty; the registers themselves are gone,
        so the pin is now `hasattr` rather than a bit read.
        """
        ftq = make_ftq()
        resp = read_head_view(ftq, 0)
        assert resp.head_valid is False
        assert resp.head_entry is None
        assert ftq.is_empty(0) is True
        for deleted in (
            "_state_head_reg",
            "_state_head_valid",
            "_state_sram_read_pending",
            "ftq_to_fetch",
        ):
            assert not hasattr(ftq, deleted), (
                f"{deleted} was deleted by ADR-0052 D13 ruling 1 and must not "
                f"exist on FTQCL"
            )

    def test_head_view_is_the_sm_chain_after_insert(self):
        """ADR-0052 D13 ruling 1: the queue's only head view IS the storage
        manager's chain -- the test helper converts the same `sm_peek_front`
        entry the peek port and the pop read, so the two can no longer disagree,
        and there is no SRAM-read bubble between an insert and a head.

        Restated from `test_head_reg_set_on_insert` and the deleted
        `test_head_reg_forward_on_insert_empty` (the "forward path" it named was
        the register being loaded without a re-read; the chain has no such fork).
        """
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1000, ftq_end_pc=0x1010, ftq_bb_idx=99
            ),
        )
        tick_commit(ftq)

        resp = read_head_view(ftq, 0)
        entry = ftq.sm.peek_front(0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x1000
        assert resp.head_entry.end_pc == 0x1010
        assert entry is not None, (
            "the chain itself names the head: the test view is a conversion of "
            "it, not a second copy"
        )
        assert (resp.head_entry.start_pc, resp.head_entry.end_pc) == (
            entry.start_pc,
            entry.end_pc,
        )
        # Section 9.2: the row the BPU returned rides the same entry (this is the
        # surviving `ft_bb_idx` forwarding, no `ftq_to_fetch` output).
        assert resp.head_entry.ft_bb_idx == 99

    def test_head_view_appears_on_the_commit_cycle(self):
        """ADR-0052 D13 ruling 1: the head view appears with the entry's commit and
        never earlier -- the register's whole purpose was to present a head BEFORE
        the SM commit, so the surviving timing law is a single commit cycle with no
        second "bubble resolves" tick pair after it.

        (Was `test_head_reg_valid_next_cycle`; unchanged in substance, renamed with
        the surface it now reads.)
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        assert read_head_view(ftq, 0).head_valid is False, (
            "the request alone is not a head: nothing is peekable until the "
            "insert commits"
        )
        tick_commit(ftq)

        resp = read_head_view(ftq, 0)
        assert resp.head_valid is True

    def test_head_view_has_no_pending_state_after_a_pop(self):
        """ADR-0052 D13 ruling 1: a pop leaves no "head pending" -- the successor
        is the head as soon as the pop commits, in the same single commit cycle as
        every other SM operation.

        Restated from the deleted `test_head_reg_bubble_after_pop`, whose subject
        was `_state_sram_read_pending` being armed by a pop.  That arm is gone, so
        what is pinned here is the positive form of the same claim: after ONE
        commit the view is the successor, and there is no pending/in-flight head
        surface left to read.
        """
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

        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)  # one commit: the pop is applied like any SM operation

        assert read_head_view(ftq, 0).head_entry.start_pc == 0x2000
        assert not hasattr(ftq, "_push_ftq_to_fetch"), (
            "the push that used to repair a popped head is deleted with the "
            "head register (ADR-0052 D13 ruling 1)"
        )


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
        # Set INVALID via ftq.invalidate_ifc(0), the sole remaining driver of
        # INVALID after ADR-0052 D13.
        ftq.invalidate_ifc(0)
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

        # Set INVALID for tid=0 via ftq.invalidate_ifc(0) (sole driver of
        # INVALID after ADR-0052 D13); tid=1 is untouched.
        ftq.invalidate_ifc(0)
        tick_commit(ftq)

        assert ftq._state_ftq_status[0] == FTQCL.INVALID
        assert ftq._state_ftq_status[1] == FTQCL.VALID

    def test_per_thread_head_view(self):
        """Each thread's head view is its own chain head (ADR-0052 D13 ruling 1:
        there is one view per thread, and it is `sm_peek_front(tid)`).

        Renamed from `test_per_thread_head_reg`, which named the deleted register.
        """
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_commit(ftq)

        resp0 = read_head_view(ftq, 0)
        resp1 = read_head_view(ftq, 1)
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
        # Set INVALID via ftq.invalidate_ifc(0), the sole remaining driver of
        # INVALID after ADR-0052 D13.
        ftq.invalidate_ifc(0)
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
            "term_kind": int(TermKind.TAKEN),
            "term_slot": 7,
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

        # Insert and pop in the same cycle: the pop is unconditional (ADR-0052
        # D13), so no arming event is needed -- exactly what Fetch issues.
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x3000))
        assert ftq.pop_head(make_pop_head_req(tid=0)) is None

        # pop_head needs 4 ticks: 2 for commit + 2 for SRAM read bubble
        tick_commit(ftq, n=2)

        # Cumulative count updates: pop (-1) then insert (+1) = net 0
        # Expected: size = 2 (was 2, net zero change)
        assert ftq.size(0) == 2
        # Pop still removes the head entry (0x1000)
        resp = read_head_view(ftq, 0)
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

        resp = read_head_view(ftq, 0)
        assert resp.head_valid is True
        assert resp.head_entry.start_pc == 0x1000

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

        # Pop all entries -- the pop is unconditional (ADR-0052 D13), so each
        # iteration just pops.  Two commit cycles per pop: the pop deasserts
        # the head register for the SRAM read bubble, and popping again before
        # that bubble resolves would be a caller bug (no head), not a refusal.
        for _ in range(4):
            ftq.pop_head(make_pop_head_req(tid=0))
            tick_commit(ftq, n=2)

        assert ftq.size(0) == 0

        # Insert again - should wrap around
        ftq.insert(
            0,
            make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x4000),
        )
        tick_commit(ftq)

        assert ftq.size(0) == 1
        resp = read_head_view(ftq, 0)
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
        resp = read_head_view(ftq, 0)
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
        resp = read_head_view(ftq, 0)
        assert resp.head_entry.ft_bb_idx == 10

        ftq.pop_head(make_pop_head_req(tid=0))
        # ADR-0052 D13 ruling 1: one commit cycle is enough -- the SRAM read
        # bubble the second pair of ticks used to wait for is deleted with the
        # head register.  The extra commit is kept only as settle margin.
        tick_commit(ftq, n=2)

        # Second entry's bb_idx is correctly read from SRAM
        resp = read_head_view(ftq, 0)
        assert resp.head_valid is True
        assert resp.head_entry.ft_bb_idx == 20  # bb_idx stored in SRAM
