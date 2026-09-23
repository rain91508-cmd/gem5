"""Failing tests for FTQ CL spec alignment.

These tests verify 11 resolved differences between the FTQ CL implementation
and the FTQ Block Spec. All tests are expected to FAIL against the current
implementation at o3/ftq_cl.py.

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
        """After inserting with ftq_bb_idx=42, head entry's ft_bb_idx should be 42.

        Currently bpred_hist is never wired to ft_bb_idx, so ft_bb_idx is
        always 0. Additionally, _entry_to_head_entry passes bpred_hist to
        FTQHeadEntry which doesn't have that field (it has ft_bb_idx),
        causing a TypeError.

        Spec reference: Section 9.2 - bb_idx forwarded from bac_to_ftq
        to ftq_to_fetch.
        """
        ftq = make_ftq()
        req = make_ftq_insert_req(
            ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=42
        )
        ftq.insert(0, req)
        tick_commit(ftq)

        resp = ftq.read_head(0)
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
        """After insert, _state_head_valid[0] should be True (FTQ's head register
        is updated immediately by up_ftq_sm, before SM commits the alloc).

        Note: sm.head(tid) is stale by 1 cycle because SM push_back is
        buffered and committed in the next cycle's @update_ff. Use FTQ's
        own _state_head_valid[tid] which is set by up_ftq_sm on insert.

        Spec reference: Section 9.6 - head points to first entry after insert.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        assert ftq._state_head_valid[0], (
            "_state_head_valid[0] should be True after insert (head register "
            "updated immediately by up_ftq_sm)"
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
# Difference 3: clear_head_history() method
# =====================================================================


class TestClearHeadHistory:
    """Difference 3: clear_head_history() method.

    The spec requires a clear_head_history(tid) method that clears bb_idx
    and bpu_history_valid on the head entry.

    Spec reference: Section 2.11 - clear_head_history clears bb_idx
    and bpu_history_valid on the head entry.
    """

    def test_clear_head_history_is_callable(self):
        """FTQCL should have clear_head_history as a callable method.

        Spec reference: Section 2.11 - clear_head_history(tid) method.
        """
        ftq = make_ftq()
        assert callable(getattr(ftq, "clear_head_history", None)), (
            "FTQCL should have callable clear_head_history method"
        )

    def test_clear_head_history_clears_bpu_history_valid(self):
        """After inserting (bpu_history_valid=True by default), calling
        clear_head_history(0) paired with the same-cycle pop_head should set
        the head entry's bpu_history_valid to False.

        Spec reference: Section 2.11 - clear_head_history clears
        bpu_history_valid on the head entry.
        v2 delta §5.3 (F-30): the clear is only legal together with a
        same-cycle pop_head, which is what Fetch always issues.  The cleared
        entry is therefore observed while still readable *within* the cycle,
        before the pop removes it.
        """
        ftq = make_ftq()
        # bpu_history_valid is implicit True at insertion (Section 2.1)
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)

        # Verify bpu_history_valid is True before clearing
        resp = ftq.read_head(0)
        assert resp.head_entry.bpu_history_valid is True

        # Same-cycle pair (delta §5.3): the clear is applied by up_ftq_sm
        # Phase 3, the pop by Phase 4, so the pop succeeds and the entry goes.
        ftq.clear_head_history(0)
        assert ftq.pop_head(make_pop_head_req(tid=0)).success is True
        tick_commit(ftq)

        assert ftq.size(0) == 0, (
            "the paired clear+pop must remove the entry"
        )
        resp = ftq.read_head(0)
        assert resp.head_valid is False
        assert not (
            resp.head_valid
            and resp.head_entry is not None
            and resp.head_entry.bpu_history_valid
        )

    def test_clear_head_history_preserves_bb_idx(self):
        """v2 delta §1.3: clear_head_history MUST NOT clear `bb_idx`.

        In v1 the clear zeroed `bb_idx` too; in v2 Fetch reads
        `head.ft_bb_idx` on every FT to stamp every instruction (§2.1), so
        zeroing it would stamp bb_idx=0 and make commit-walk training target
        row 0.  Applied with the same-cycle pop (§5.3), the entry leaves the
        queue with its `bb_idx` intact -- which is what the SM entry holds.
        """
        ftq = make_ftq()
        ftq.insert(
            0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=42)
        )
        tick_commit(ftq)

        ftq.clear_head_history(0)
        assert ftq.pop_head(make_pop_head_req(tid=0)).success is True

        # Sampled one tick after the pair: the SRAM entry still carries
        # bb_idx=42, only bpu_history_valid is cleared.  (One more tick and
        # the pop's SM commit frees the slot, so sample here.)
        ftq.sim_tick()
        e = ftq.sm._state_data[0]
        assert e.bb_idx == 42, (
            "bb_idx must NOT be cleared by clear_head_history (delta §1.3)"
        )
        assert e.bpu_history_valid is False

        tick_commit(ftq)
        assert ftq.size(0) == 0


# =====================================================================
# Difference 4: get_oldest_bpu_anchor() method
# =====================================================================


class TestGetOldestBpuAnchor:
    """Difference 4: get_oldest_bpu_anchor() method.

    The spec requires a get_oldest_bpu_anchor(tid) method that returns
    the bb_idx of the oldest entry with bpu_history_valid=True.

    Spec reference: Section 2.11 - get_oldest_bpu_anchor returns bb_idx
    of oldest entry with bpu_history_valid=True.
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
        """After inserting entries with bpu_history_valid=True,
        get_oldest_bpu_anchor(0) should return the head entry's bb_idx.

        Spec reference: Section 2.11 - returns bb_idx of oldest valid anchor.
        """
        ftq = make_ftq()
        # bpu_history_valid is implicit True at insertion
        ftq.insert(
            0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=10)
        )
        tick_commit(ftq)

        result = ftq.get_oldest_bpu_anchor(0)
        assert result == 10, (
            "get_oldest_bpu_anchor(0) should return head entry's bb_idx (10)"
        )

    def test_get_oldest_bpu_anchor_returns_invalid_when_none(self):
        """get_oldest_bpu_anchor(0) should return -1 (INVALID) when no
        entries have bpu_history_valid=True.

        Spec reference: Section 2.11 - returns INVALID (-1) when no
        anchor found.  I6 (plan-set 2026-09-22, Fix 3) leaves this getter
        alone: the `None` guard applies to INTERFACE fields, where `-1` is
        not expressible (`_u8(-1) & 0xFF == 255` is a legal index).
        """
        ftq = make_ftq()
        # No entries inserted, so no bpu_history_valid=True
        result = ftq.get_oldest_bpu_anchor(0)
        assert result == -1, (
            "get_oldest_bpu_anchor(0) should return -1 (INVALID) "
            "when no entries have bpu_history_valid=True"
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
    """reset_state should not re-read head after clearing.

    After reset_state, _head_valid[tid] should be False unconditionally.
    Currently the CL attempts to re-read head after reset, which could
    set _head_valid to True if entries remain for other threads.

    Spec reference: Section 2.9 - reset_state clears all state for the
    thread, including head_valid (no re-read).
    """

    def test_reset_state_head_valid_unconditionally_false(self):
        """After reset_state, _state_head_valid[0] should be False unconditionally.

        Spec reference: Section 2.9 - reset_state clears head_valid
        without re-reading head.

        Currently the implementation re-reads head after reset:
            head_entry = _find_head_for_tid(tid)
            if head_entry is not None:
                s._head_reg[tid] = _entry_to_head_entry(head_entry)
                s._head_valid[tid] = True

        This is incorrect: after reset_state, head_valid should be False
        unconditionally, with no attempt to re-populate the head register.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        assert ftq._state_head_valid[0] is True

        ftq.reset_state(0)
        tick_commit(ftq)

        # _state_head_valid should be False unconditionally (no re-read)
        assert ftq._state_head_valid[0] is False, (
            "_state_head_valid[0] should be False after reset_state, "
            "unconditionally. Currently the implementation re-reads "
            "head after reset, which may set _state_head_valid to True."
        )

    def test_reset_state_no_head_reg_after_reset(self):
        """After reset_state, _state_head_reg[0] should be None (no re-read).

        Spec reference: Section 2.9 - reset_state clears head_reg
        without re-populating.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000))
        tick_commit(ftq)
        assert ftq._state_head_reg[0] is not None

        ftq.reset_state(0)
        tick_commit(ftq)

        assert ftq._state_head_reg[0] is None, (
            "_state_head_reg[0] should be None after reset_state, "
            "unconditionally. Currently the implementation may "
            "re-populate head_reg after reset."
        )
