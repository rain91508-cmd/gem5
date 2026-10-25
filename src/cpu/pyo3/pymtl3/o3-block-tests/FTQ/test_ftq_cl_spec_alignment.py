"""Failing tests for FTQ CL spec alignment.

These tests verify 11 resolved differences between the FTQ CL implementation
and the FTQ Block Spec. All tests are expected to FAIL against the current
implementation at o3/ftq_cl.py.

Spec reference: FTQ Block Spec Sections 2-3, 9.
"""

from .conftest import (
    make_ftq,
    make_ftq_insert_req,
    read_head_view,
    tick_commit,
)
from o3.ftq_cl import FTQCL
from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq
from o3.interfaces.ftq_iter_ifc import IterEntryResp


# =====================================================================
# Difference 1: bb_idx vs bpred_hist rename
# =====================================================================


class TestBbIdxRename:
    """Difference 1: bb_idx vs bpred_hist rename.

    The FTQInsertReq has ftq_bpred_hist but should have ftq_bb_idx.
    The FTQEntry has bpred_hist but should have bb_idx.
    The IterEntryResp has bpred_hist but should have bb_idx.

    Spec reference: Section 9.2 - bb_idx is the universal index into
    StorageManager, replacing bpred_hist.
    """

    def test_ftq_insert_req_has_ftq_bb_idx(self):
        """FTQInsertReq should have ftq_bb_idx field, not ftq_bpred_hist.

        Spec reference: Section 9.2 - bb_idx replaces bpred_hist in the
        insert request interface.
        """
        assert "ftq_bb_idx" in FTQInsertReq.__dataclass_fields__, (
            "FTQInsertReq should have ftq_bb_idx field "
            "(currently has ftq_bpred_hist)"
        )

    def test_ftq_insert_req_no_ftq_bpred_hist(self):
        """FTQInsertReq should NOT have ftq_bpred_hist (renamed to ftq_bb_idx).

        Spec reference: Section 9.2 - bpred_hist renamed to bb_idx.
        """
        assert "ftq_bpred_hist" not in FTQInsertReq.__dataclass_fields__, (
            "FTQInsertReq should not have ftq_bpred_hist "
            "(renamed to ftq_bb_idx per spec)"
        )

    def test_ftq_entry_has_bb_idx(self):
        """FTQEntry should have bb_idx attribute, not bpred_hist.

        Spec reference: Section 9.2 - bb_idx replaces bpred_hist in the
        internal entry structure.
        """
        ftq = make_ftq()
        # Insert an entry first so _state_data has a populated FTQEntry
        req = make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=42)
        ftq.insert(0, req)
        tick_commit(ftq)
        # After insert+commit, _state_data has the FTQEntry
        entry = ftq.sm._state_data[0]
        assert hasattr(entry, "bb_idx"), (
            "FTQEntry should have bb_idx attribute "
            "(currently has bpred_hist)"
        )

    def test_ftq_entry_no_bpred_hist(self):
        """FTQEntry should NOT have bpred_hist (renamed to bb_idx).

        Spec reference: Section 9.2 - bpred_hist renamed to bb_idx.
        """
        ftq = make_ftq()
        # Insert an entry first so _state_data has a populated FTQEntry
        req = make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=42)
        ftq.insert(0, req)
        tick_commit(ftq)
        entry = ftq.sm._state_data[0]
        assert not hasattr(entry, "bpred_hist"), (
            "FTQEntry should not have bpred_hist attribute "
            "(renamed to bb_idx per spec)"
        )

    def test_iter_entry_resp_has_bb_idx(self):
        """IterEntryResp should have bb_idx field, not bpred_hist.

        Spec reference: Section 9.2 - bb_idx replaces bpred_hist in the
        iteration response.
        """
        assert "bb_idx" in IterEntryResp.__dataclass_fields__, (
            "IterEntryResp should have bb_idx field "
            "(currently has bpred_hist)"
        )

    def test_iter_entry_resp_no_bpred_hist(self):
        """IterEntryResp should NOT have bpred_hist (renamed to bb_idx).

        Spec reference: Section 9.2 - bpred_hist renamed to bb_idx.
        """
        assert "bpred_hist" not in IterEntryResp.__dataclass_fields__, (
            "IterEntryResp should not have bpred_hist field "
            "(renamed to bb_idx per spec)"
        )

    def test_insert_bb_idx_forwarded_to_head(self):
        """After inserting with ftq_bb_idx=42, the head view's ft_bb_idx is 42.

        Currently bpred_hist is never wired to ft_bb_idx, so ft_bb_idx is
        always 0. Additionally, _entry_to_head_entry passes bpred_hist to
        FTQHeadEntry which doesn't have that field (it has ft_bb_idx),
        causing a TypeError.

        Spec reference: Section 9.2 - bb_idx is forwarded with the entry that
        the head-view helper converts.  (The rest of that sentence used to read
        "to the ftq_to_fetch output"; ADR-0052 D13 deleted the FTQ -> Fetch
        push, and the row now travels to Fetch only on the peek cursor / the
        fill's stamp.)
        """
        ftq = make_ftq()
        req = make_ftq_insert_req(
            ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=42
        )
        ftq.insert(0, req)
        tick_commit(ftq)

        resp = read_head_view(ftq, 0)
        assert resp.head_valid is True
        assert resp.head_entry.ft_bb_idx == 42, (
            "ft_bb_idx should be 42 (forwarded from ftq_bb_idx), "
            "currently always 0 because bpred_hist is not wired to ft_bb_idx"
        )


# =====================================================================
# Difference 2: Per-thread StorageManager
# =====================================================================


class TestPerThreadStorageManager:
    """Difference 2: Per-thread StorageManager.

    The current implementation uses a single shared circular buffer with
    _head, _tail, _count (global). The spec requires per-thread
    StorageManager with sm.head[tid], sm.tail[tid], sm.count[tid].

    Spec reference: Section 9.6 - StorageManager with per-thread
    head/tail/count.
    """

    def test_sm_attribute_exists(self):
        """FTQCL should have sm attribute (StorageManager).

        Spec reference: Section 9.6 - StorageManager manages per-thread
        storage pointers.
        """
        ftq = make_ftq()
        assert hasattr(ftq, "sm"), (
            "FTQCL should have sm StorageManager attribute "
            "(currently uses flat _head, _tail, _count)"
        )

    def test_sm_has_per_thread_head(self):
        """StorageManager should have per-thread head array.

        Spec reference: Section 9.6 - sm.head[tid] per-thread head pointer.
        """
        ftq = make_ftq()
        assert hasattr(ftq, "sm"), "FTQCL should have sm StorageManager"
        sm = ftq.sm
        assert hasattr(sm, "head"), (
            "StorageManager should have head attribute (per-thread array)"
        )
        # head is a CalleeIfcCL method, verify it's callable
        assert callable(sm.head), "sm.head should be callable"

    def test_sm_has_per_thread_tail(self):
        """StorageManager should have per-thread tail array.

        Spec reference: Section 9.6 - sm.tail[tid] per-thread tail pointer.
        """
        ftq = make_ftq()
        assert hasattr(ftq, "sm"), "FTQCL should have sm StorageManager"
        sm = ftq.sm
        assert hasattr(sm, "tail"), (
            "StorageManager should have tail attribute (per-thread array)"
        )

    def test_sm_has_per_thread_count(self):
        """StorageManager should have per-thread count array.

        Spec reference: Section 9.6 - sm.count[tid] per-thread entry count.
        """
        ftq = make_ftq()
        assert hasattr(ftq, "sm"), "FTQCL should have sm StorageManager"
        sm = ftq.sm
        assert hasattr(sm, "count"), (
            "StorageManager should have count attribute (per-thread array)"
        )

    def test_sm_head_initially_invalid(self):
        """sm.head[0] should be -1 (INVALID) initially.

        Spec reference: Section 9.6 - head initialized to INVALID (-1)
        when no entries exist for the thread.
        """
        ftq = make_ftq()
        assert ftq.sm.head(0) == -1, (
            "sm.head(0) should be -1 (INVALID) initially"
        )

    def test_sm_head_valid_after_insert(self):
        """After insert, the head view and the chain name the SAME entry.

        Restated 2026-10-19 for ADR-0052 D13 ruling 1.  This test's whole point was
        a sampling asymmetry: "sm.head(tid) is stale by 1 cycle because SM
        push_back is buffered, so use FTQ's own _state_head_valid[tid]".  The head
        register is deleted, and the test-only view is now served by the very
        port the peek and the pop use (`sm_peek_front(tid)`), so the two views
        cannot be stale against each other -- they are one read.  What is
        asserted now is that identity, which is the law D13 replaced the
        asymmetry with.

        Spec reference: Section 9.6 - head points to first entry after insert.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        entry = ftq.sm.peek_front(0)
        resp = read_head_view(ftq, 0)
        assert entry is not None, (
            "the chain names the head after its commit (Section 9.6)"
        )
        assert resp.head_valid is True
        assert (resp.head_entry.start_pc, resp.head_entry.end_pc) == (
            entry.start_pc,
            entry.end_pc,
        ), (
            "the test view is a conversion of sm_peek_front, not a second copy "
            "(ADR-0052 D13 ruling 1: the queue's only head view is the chain)"
        )

    def test_sm_count_after_one_insert(self):
        """sm.count[0] should be 1 after one insert for tid=0.

        Spec reference: Section 9.6 - per-thread count tracking.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        assert ftq.sm.count(0) == 1, (
            "sm.count(0) should be 1 after one insert"
        )


# =====================================================================
# Difference 3 (clear_head_history) was DELETED by ADR-0052 D13 item 6: the
# `bpu_history_valid` bit, the `clear_head_history` callee and the pop_head
# refusal are gone, so the pop is unconditional and has no state to clear.
# The class that pinned that protocol is deleted with it; the surviving pop
# law is pinned in `test_ftq_cl.py::TestPopHeadOperations`.
# =====================================================================


# =====================================================================
# Difference 4: get_oldest_bpu_anchor() method
# =====================================================================


class TestGetOldestBpuAnchor:
    """Difference 4: get_oldest_bpu_anchor() method.

    The spec requires a get_oldest_bpu_anchor(tid) method that returns
    the bb_idx of the oldest queued entry.

    Spec reference: Section 2.11 - get_oldest_bpu_anchor returns the bb_idx
    of the oldest anchor.
    """

    def test_get_oldest_bpu_anchor_is_callable(self):
        """FTQCL should have get_oldest_bpu_anchor as a callable method.

        Spec reference: Section 2.11 - get_oldest_bpu_anchor(tid) method.
        """
        ftq = make_ftq()
        assert callable(getattr(ftq, "get_oldest_bpu_anchor", None)), (
            "FTQCL should have callable get_oldest_bpu_anchor method"
        )

    def test_get_oldest_bpu_anchor_returns_head_bb_idx(self):
        """After inserting an entry, get_oldest_bpu_anchor(0) should return the
        head entry's bb_idx.

        Spec reference: Section 2.11 - returns bb_idx of oldest valid anchor.
        """
        ftq = make_ftq()
        ftq.insert(
            0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=10)
        )
        tick_commit(ftq)

        result = ftq.get_oldest_bpu_anchor(0)
        assert result == 10, (
            "get_oldest_bpu_anchor(0) should return head entry's bb_idx (10)"
        )

    def test_get_oldest_bpu_anchor_returns_invalid_when_none(self):
        """get_oldest_bpu_anchor(0) should return -1 (INVALID) when the queue
        holds no row.

        Spec reference: Section 2.11 - returns INVALID (-1) when no
        anchor found.  I6 (plan-set 2026-09-22, Fix 3) leaves this getter
        alone: the `None` guard applies to INTERFACE fields, where `-1` is
        not expressible (`_u8(-1) & 0xFF == 255` is a legal index).
        """
        ftq = make_ftq()
        # No entries inserted, so there is no anchor row to name.
        result = ftq.get_oldest_bpu_anchor(0)
        assert result == -1, (
            "get_oldest_bpu_anchor(0) should return -1 (INVALID) "
            "when the queue holds no row"
        )


# =====================================================================
# Difference 5: for_all_backward removed
# =====================================================================


class TestForAllBackwardRemoved:
    """Difference 5: for_all_backward removed.

    The spec says for_all_backward should not exist (replaced by
    get_oldest_bpu_anchor + squash_to).

    Spec reference: Section 2.11 - for_all_backward replaced by
    get_oldest_bpu_anchor + squash_to.
    """

    def test_for_all_backward_does_not_exist(self):
        """FTQCL should NOT have for_all_backward method.

        Spec reference: Section 2.11 - for_all_backward removed,
        replaced by get_oldest_bpu_anchor + squash_to.
        """
        ftq = make_ftq()
        assert not hasattr(ftq, "for_all_backward"), (
            "FTQCL should not have for_all_backward "
            "(replaced by get_oldest_bpu_anchor + squash_to per spec)"
        )


# =====================================================================
# Difference 6: Control signal priority (squash > insert)
# =====================================================================


class TestControlSignalPriority:
    """Difference 6: Control signal priority.

    The spec says squash > popHead > insert.
    (invalidate removed, lock removed).

    Spec reference: Section 2.10 - control signal arbitration priority.
    """

    def test_squash_overrides_insert(self):
        """When insert and squash arrive in the same cycle, the insert
        should NOT be processed (squash wins).

        Spec reference: Section 2.10 - priority: squash > insert.

        In the current implementation, up_ftq_sm processes control signals
        (squash/reset_state) first, then checks _squash_or_reset_tids before
        processing insert. If the tid was squashed, the insert is skipped.

        We verify this by checking the size: if the insert was
        processed, size would be 1. If squash correctly takes
        priority, size should remain 0.

        Note: sm.count(tid) is stale by 1 cycle (SM allocs committed in
        next cycle's @update_ff), so we use ftq.size(tid) which is
        updated immediately by up_ftq_sm.
        """
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1000
            ),
        )
        ftq.squash(0)
        tick_commit(ftq)

        # Spec: insert not processed when squash is pending,
        # so size should remain 0
        assert ftq.size(0) == 0, (
            "Insert should not increment size when squash is pending "
            "(priority: squash > insert). up_ftq_sm now checks "
            "_squash_or_reset_tids before processing insert."
        )


# =====================================================================
# Difference 8: is_full per-thread
# =====================================================================


class TestIsFullPerThread:
    """Difference 9: is_full should be per-thread.

    The spec says is_full should accept a tid parameter and be based on
    per-thread count, not global count.

    Spec reference: Section 2.8 - is_full(tid) per-thread fullness.
    """

    def test_is_full_accepts_tid(self):
        """ftq.is_full(0) should accept a tid parameter.

        Spec reference: Section 2.8 - is_full(tid).
        """
        ftq = make_ftq()
        # Should not raise TypeError
        result = ftq.is_full(0)
        assert isinstance(result, bool), (
            "is_full(0) should return a bool"
        )

    def test_is_full_based_on_per_thread_count(self):
        """is_full(tid) should be based on per-thread count, not global.

        Spec reference: Section 2.8 - is_full is per-thread.

        With max_threads=2 and ftq_entries=2, if tid=0 fills both slots,
        is_full(1) should still return False (tid=1 has no entries).
        Currently is_full() uses global count, so it returns True for
        all threads when the shared buffer is full.
        """
        ftq = make_ftq(cfg_ftq_entries=2, max_threads=2)
        # Fill both slots with tid=0 entries
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_commit(ftq)

        # tid=0 is full (2 entries for tid=0 in a 2-entry buffer)
        assert ftq.is_full(0) is True, "is_full(0) should be True"

        # tid=1 is NOT full (0 entries for tid=1)
        # Currently is_full() uses global count, so is_full(1) would
        # also be True (incorrect)
        assert ftq.is_full(1) is False, (
            "is_full(1) should be False (no entries for tid=1). "
            "Currently is_full uses global count, returning True "
            "when the shared buffer is full regardless of per-thread usage."
        )


# =====================================================================
# Difference 10: unlock(), get_status(), get_count() removed
# =====================================================================


class TestRemovedMethods:
    """Difference 10: unlock(), get_status(), get_count() removed.

    The spec says these methods should not exist on the FTQ interface.

    Spec reference: Section 2.6.2 - unlock removed (lock resolves through
    popHead failure path). Section 9.3 - get_status and get_count removed
    from the interface.
    """

    def test_unlock_does_not_exist(self):
        """FTQCL should NOT have unlock method.

        Spec reference: Section 2.6.2 - The FTQ is not explicitly unlocked.
        The lock resolves through the popHead() failure path.
        """
        ftq = make_ftq()
        assert not hasattr(ftq, "unlock"), (
            "FTQCL should not have unlock method "
            "(removed per spec Section 2.6.2: lock resolves through "
            "popHead failure path, not explicit unlock)"
        )

    def test_get_status_does_not_exist(self):
        """FTQCL should NOT have get_status method.

        Spec reference: Section 9.3 - get_status removed from interface.
        """
        ftq = make_ftq()
        assert not hasattr(ftq, "get_status"), (
            "FTQCL should not have get_status method "
            "(removed per spec Section 9.3)"
        )

    def test_get_count_does_not_exist(self):
        """FTQCL should NOT have get_count method.

        Spec reference: Section 9.3 - get_count removed from interface.
        """
        ftq = make_ftq()
        assert not hasattr(ftq, "get_count"), (
            "FTQCL should not have get_count method "
            "(removed per spec Section 9.3)"
        )


# =====================================================================
# Bonus: reset_state does not re-read head
# =====================================================================


class TestResetStateNoReReadHead:
    """reset_state must leave the thread with no head, unconditionally.

    Restated 2026-10-19 for ADR-0052 D13 ruling 1: the v1/v2 defect this class was
    written against was the CL re-reading a head after the reset and possibly
    populating `_head_reg`/`_head_valid` from another thread's entry.  The register
    is deleted, so the unconditional absence is now a property of the chain: a
    per-thread clear frees that thread's chain, and the only head view
    (`sm_peek_front`) has nothing left to re-read.

    Spec reference: Section 2.9 - reset_state clears all state for the thread,
    including the head view (no re-read).
    """

    def test_reset_state_head_valid_unconditionally_false(self):
        """After reset_state the reset thread presents no head view at all, while
        another thread's chain is untouched (the case the old re-read could leak).

        Spec reference: Section 2.9 - reset_state clears the head without
        re-reading it.
        """
        ftq = make_ftq(cfg_max_threads=2)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.insert(1, make_ftq_insert_req(ftq_tid=1, ftq_start_pc=0x2000))
        tick_commit(ftq)
        assert read_head_view(ftq, 0).head_valid is True
        assert read_head_view(ftq, 1).head_valid is True

        ftq.reset_state(0)
        tick_commit(ftq)

        resp = read_head_view(ftq, 0)
        assert resp.head_valid is False, (
            "the reset thread has no head view: the chain it was read from is "
            "cleared, and there is no register to re-populate from another "
            "thread's entries"
        )
        assert resp.head_entry is None
        assert ftq.sm.peek_front(0) is None
        # The other thread's head is NOT what a re-read would have found.
        assert read_head_view(ftq, 1).head_entry.start_pc == 0x2000

    def test_reset_state_no_head_register_surface_exists(self):
        """There is no head register left to re-read into after reset_state.

        Restated from `test_reset_state_no_head_reg_after_reset`, which read
        `_state_head_reg[0]`.  D13 ruling 1 deleted that surface, so the pin is
        its absence -- a reintroduced register would silently restore the
        second-head-view defect this class exists to prevent.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        ftq.reset_state(0)
        tick_commit(ftq)

        for deleted in (
            "_state_head_reg",
            "_state_head_valid",
            "_next_head_reg",
            "_next_head_valid",
            "_state_sram_read_pending",
        ):
            assert not hasattr(ftq, deleted), (
                f"{deleted} was deleted by ADR-0052 D13 ruling 1; a head view "
                f"that outlives the chain it is read from is the defect class "
                f"this class pins"
            )
        assert read_head_view(ftq, 0).head_entry is None
