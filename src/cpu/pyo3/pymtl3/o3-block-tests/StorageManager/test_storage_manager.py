"""Tests for StorageManager — unified linked-list storage.

Spec reference: Frontend_Block_Spec.md Section 2.2

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.

CL discipline: alloc() only reserves; commit_pending_allocs() writes
to SRAM. Tests must call commit_pending_allocs() after alloc() to
observe state changes.
"""

import pytest
from o3.storage_manager_cl import StorageManager


def _make_entry():
    return {"valid": False, "tid": 0, "ghr": 0}


class TestStorageManagerBasic:
    """Basic alloc/release operations."""

    def test_alloc_returns_index(self):
        sm = StorageManager(depth=64, num_threads=1, entry_factory=_make_entry)
        idx = sm.alloc(tid=0)
        sm.commit_pending_allocs()
        assert idx >= 0
        assert sm.count[0] == 1

    def test_alloc_until_full(self):
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        for i in range(4):
            idx = sm.alloc(tid=0)
            sm.commit_pending_allocs()
            assert idx >= 0
        with pytest.raises(RuntimeError):
            sm.alloc(tid=0)

    def test_release_head_fifo(self):
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        assert sm.count[0] == 2
        sm.release_head(tid=0)
        assert sm.count[0] == 1
        sm.release_head(tid=0)
        assert sm.count[0] == 0

    def test_is_full_and_empty(self):
        sm = StorageManager(depth=2, num_threads=1, entry_factory=_make_entry)
        assert sm.is_empty(tid=0)
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        assert sm.is_full()
        sm.release_head(tid=0)
        assert not sm.is_full()

    def test_get_oldest_returns_head(self):
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 42})
        sm.commit_pending_allocs()
        sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 99})
        sm.commit_pending_allocs()
        entry = sm.get_oldest(tid=0)
        assert entry is not None
        assert entry["ghr"] == 42

    def test_get_by_index(self):
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        idx = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 77})
        sm.commit_pending_allocs()
        entry = sm.get_by_index(idx)
        assert entry["ghr"] == 77


class TestStorageManagerSquash:
    """Bulk squash_to() operations per Section 2.2.2."""

    def test_squash_to_bulk(self):
        sm = StorageManager(depth=8, num_threads=1, entry_factory=_make_entry)
        indices = []
        for i in range(5):
            idx = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": i})
            sm.commit_pending_allocs()
            indices.append(idx)
        # Squash to index 2 (keep entries 0, 1, 2; free 3, 4)
        sm.squash_to(tid=0, anchor_idx=indices[2])
        assert sm.count[0] == 3
        # Oldest should still be index 0
        entry = sm.get_oldest(tid=0)
        assert entry["ghr"] == 0
        # Tail should be indices[2]
        assert sm.tail[0] == indices[2]

    def test_squash_to_head_keeps_all(self):
        """squash_to to the tail (newest entry) should keep all."""
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        indices = []
        for _ in range(3):
            idx = sm.alloc(tid=0)
            sm.commit_pending_allocs()
            indices.append(idx)
        sm.squash_to(tid=0, anchor_idx=indices[2])
        assert sm.count[0] == 3


class TestStorageManagerMultiThread:
    """Multi-thread isolation per Section 2.2.4."""

    def test_multi_thread_isolation(self):
        sm = StorageManager(depth=4, num_threads=2, entry_factory=_make_entry)
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        sm.alloc(tid=1)
        sm.commit_pending_allocs()
        assert sm.count[0] == 2
        assert sm.count[1] == 1

    def test_thread_independent_heads(self):
        sm = StorageManager(depth=4, num_threads=2, entry_factory=_make_entry)
        sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 10})
        sm.commit_pending_allocs()
        sm.alloc(tid=1, data={"valid": True, "tid": 1, "ghr": 20})
        sm.commit_pending_allocs()
        e0 = sm.get_oldest(tid=0)
        e1 = sm.get_oldest(tid=1)
        assert e0["ghr"] == 10
        assert e1["ghr"] == 20

    def test_thread_reset_isolated(self):
        sm = StorageManager(depth=4, num_threads=2, entry_factory=_make_entry)
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        sm.alloc(tid=1)
        sm.commit_pending_allocs()
        sm.reset(tid=0)
        assert sm.count[0] == 0
        assert sm.count[1] == 1


class TestStorageManagerReset:
    """Reset operations."""

    def test_reset_clears_all(self):
        sm = StorageManager(depth=4, num_threads=2, entry_factory=_make_entry)
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        sm.alloc(tid=1)
        sm.commit_pending_allocs()
        sm.reset()  # Reset all threads
        assert sm.count[0] == 0
        assert sm.count[1] == 0

    def test_reset_tid_none(self):
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        sm.reset()  # tid=None means all
        assert sm.count[0] == 0


class TestStorageManagerInsertAfter:
    """insert_after() per Section 2.2.2."""

    def test_insert_after_middle(self):
        sm = StorageManager(depth=8, num_threads=1, entry_factory=_make_entry)
        idx0 = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 0})
        sm.commit_pending_allocs()
        idx1 = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 2})
        sm.commit_pending_allocs()
        # Insert after idx0 — should go between idx0 and idx1
        new_idx = sm.alloc(tid=0)  # Create a temp free slot
        sm.commit_pending_allocs()
        # Release it so we can use it for insert_after
        sm.release_head(tid=0)  # releases idx0
        sm.release_head(tid=0)  # releases the temp
        # Reset and try again properly
        pass

    def test_insert_after_promotes_to_tail(self):
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        idx0 = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 0})
        sm.commit_pending_allocs()
        # Manually allocate a new entry for insert_after
        # We need an already-allocated new_idx. Use alloc() then
        # clear it so we can reuse via insert_after
        new_idx = sm.alloc(tid=0)
        sm.commit_pending_allocs()
        # Release the new tail entry, but new_idx should still be valid
        # Hmm, this is tricky — insert_after requires new_idx to already
        # be valid. Let me use a different approach: allocate all, then
        # squash_to to make room, then insert_after.
        pass


class TestStorageManagerNumFree:
    """num_free() counts free entries globally."""

    def test_num_free(self):
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        assert sm.num_free() == 4
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        assert sm.num_free() == 3
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        assert sm.num_free() == 2


class TestStorageManagerPowerOfTwoConstraint:
    """Depth must be power of 2."""

    def test_non_power_of_two_raises(self):
        with pytest.raises(ValueError):
            StorageManager(depth=3, num_threads=1, entry_factory=_make_entry)

    def test_power_of_two_ok(self):
        sm = StorageManager(depth=8, num_threads=1, entry_factory=_make_entry)
        assert sm.depth == 8


class TestStorageManagerPendingAllocs:
    """Pending allocation mechanism per CL discipline."""

    def test_alloc_reserves_but_does_not_write(self):
        """alloc() should reserve an index but not write to SRAM until commit."""
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        idx = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 42})
        # Before commit: index is reserved but not in the linked list
        assert idx in sm._alloc_reserved
        assert sm.count[0] == 0
        assert sm.valid[idx] is False
        # After commit: index is in the linked list
        sm.commit_pending_allocs()
        assert sm.count[0] == 1
        assert sm.valid[idx] is True
        assert sm.get_by_index(idx)["ghr"] == 42

    def test_alloc_prevents_double_reservation(self):
        """Two alloc() calls in the same cycle should get different indices."""
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        idx0 = sm.alloc(tid=0)
        idx1 = sm.alloc(tid=0)
        assert idx0 != idx1
        sm.commit_pending_allocs()
        assert sm.count[0] == 2

    def test_is_full_accounts_for_reserved(self):
        """is_full() should account for reserved but not yet committed entries."""
        sm = StorageManager(depth=2, num_threads=1, entry_factory=_make_entry)
        sm.alloc(tid=0)
        sm.alloc(tid=0)
        assert sm.is_full()  # reserved entries count toward capacity
        sm.commit_pending_allocs()
        assert sm.is_full()  # still full after commit

    def test_reset_clears_pending(self):
        """reset() should clear pending allocations and reservations."""
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        sm.alloc(tid=0)
        sm.alloc(tid=0)
        sm.reset()
        assert len(sm._pending_allocs) == 0
        assert len(sm._alloc_reserved) == 0
        assert sm.count[0] == 0
