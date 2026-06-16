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


class TestStorageManagerInsertAfter:
    """Insert-after operations — splice new entry at a given anchor_idx."""

    def test_insert_after_mid_list(self):
        """Insert between two entries: A → NEW → B"""
        sm = StorageManager(depth=8, num_threads=1, entry_factory=_make_entry)
        idx_a = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 1})
        sm.commit_pending_allocs()
        idx_b = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 3})
        sm.commit_pending_allocs()
        assert sm.count[0] == 2
        assert sm.head[0] == idx_a
        assert sm.tail[0] == idx_b
        assert sm.next_ptr[idx_a] == idx_b
        assert sm.next_ptr[idx_b] == sm.INVALID

        # Insert after A: A → NEW → B
        idx_new = sm.insert_after(tid=0, anchor_idx=idx_a,
                                  data={"valid": True, "tid": 0, "ghr": 2})
        sm.commit_pending_allocs()
        assert sm.count[0] == 3

        # Verify links: A → NEW → B
        assert sm.next_ptr[idx_a] == idx_new
        assert sm.next_ptr[idx_new] == idx_b
        assert sm.next_ptr[idx_b] == sm.INVALID
        # Tail unchanged (A was not tail)
        assert sm.tail[0] == idx_b

        # Verify data in program order
        assert sm.get_oldest(0)["ghr"] == 1
        assert sm.get_by_index(idx_new)["ghr"] == 2
        assert sm.get_by_index(idx_b)["ghr"] == 3

    def test_insert_after_tail(self):
        """Insert after tail → new entry becomes new tail"""
        sm = StorageManager(depth=8, num_threads=1, entry_factory=_make_entry)
        idx_a = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 1})
        sm.commit_pending_allocs()
        idx_b = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 2})
        sm.commit_pending_allocs()

        # Insert after B (tail): A → B → NEW
        idx_new = sm.insert_after(tid=0, anchor_idx=idx_b,
                                  data={"valid": True, "tid": 0, "ghr": 3})
        sm.commit_pending_allocs()
        assert sm.count[0] == 3

        # Verify links
        assert sm.next_ptr[idx_a] == idx_b
        assert sm.next_ptr[idx_b] == idx_new
        assert sm.next_ptr[idx_new] == sm.INVALID
        # Tail updated to new entry
        assert sm.tail[0] == idx_new

    def test_insert_after_head_as_new_head(self):
        """Insert with INVALID anchor → new entry becomes new head"""
        sm = StorageManager(depth=8, num_threads=1, entry_factory=_make_entry)
        idx_existing = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 2})
        sm.commit_pending_allocs()

        # Insert at head: NEW → existing
        idx_new = sm.insert_after(tid=0, anchor_idx=sm.INVALID,
                                  data={"valid": True, "tid": 0, "ghr": 1})
        sm.commit_pending_allocs()
        assert sm.count[0] == 2

        assert sm.head[0] == idx_new
        assert sm.next_ptr[idx_new] == idx_existing
        assert sm.next_ptr[idx_existing] == sm.INVALID
        assert sm.get_oldest(0)["ghr"] == 1

    def test_insert_after_empty_list(self):
        """Insert with INVALID anchor into empty list → creates head+tail"""
        sm = StorageManager(depth=8, num_threads=1, entry_factory=_make_entry)
        assert sm.count[0] == 0

        idx_new = sm.insert_after(tid=0, anchor_idx=sm.INVALID,
                                  data={"valid": True, "tid": 0, "ghr": 42})
        sm.commit_pending_allocs()
        assert sm.count[0] == 1
        assert sm.head[0] == idx_new
        assert sm.tail[0] == idx_new
        assert sm.next_ptr[idx_new] == sm.INVALID
        assert sm.get_oldest(0)["ghr"] == 42

    def test_insert_after_preserves_other_thread(self):
        """Insert after in one thread doesn't affect other thread"""
        sm = StorageManager(depth=8, num_threads=2, entry_factory=_make_entry)
        idx_t0 = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 10})
        sm.commit_pending_allocs()
        idx_t1 = sm.alloc(tid=1, data={"valid": True, "tid": 1, "ghr": 20})
        sm.commit_pending_allocs()

        # Insert in thread 0 only
        idx_new = sm.insert_after(tid=0, anchor_idx=idx_t0,
                                  data={"valid": True, "tid": 0, "ghr": 15})
        sm.commit_pending_allocs()

        assert sm.count[0] == 2
        assert sm.count[1] == 1
        assert sm.next_ptr[idx_t0] == idx_new
        # Thread 1 unchanged
        assert sm.next_ptr[idx_t1] == sm.INVALID
        assert sm.tail[1] == idx_t1

    def test_insert_after_no_capacity(self):
        """Insert when full raises RuntimeError"""
        sm = StorageManager(depth=2, num_threads=1, entry_factory=_make_entry)
        idx_a = sm.alloc(tid=0)
        sm.commit_pending_allocs()
        sm.alloc(tid=0)
        sm.commit_pending_allocs()
        assert sm.is_full()

        with pytest.raises(RuntimeError):
            sm.insert_after(tid=0, anchor_idx=idx_a)

    def test_insert_after_reserves_but_does_not_write(self):
        """insert_after() reserves but doesn't write until commit (CL discipline)"""
        sm = StorageManager(depth=4, num_threads=1, entry_factory=_make_entry)
        idx_a = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 1})
        sm.commit_pending_allocs()

        idx_new = sm.insert_after(tid=0, anchor_idx=idx_a,
                                  data={"valid": True, "tid": 0, "ghr": 99})

        # Before commit: reserved but not in list
        assert idx_new in sm._alloc_reserved
        assert sm.count[0] == 1
        assert sm.valid[idx_new] is False
        assert sm.next_ptr[idx_a] == sm.INVALID  # A still points to nowhere

        # After commit: inserted
        sm.commit_pending_allocs()
        assert sm.count[0] == 2
        assert sm.valid[idx_new] is True
        assert sm.next_ptr[idx_a] == idx_new
        assert sm.next_ptr[idx_new] == sm.INVALID
        assert sm.get_by_index(idx_new)["ghr"] == 99

    def test_insert_after_combined_with_alloc(self):
        """alloc + insert_after in same cycle, both committed together"""
        sm = StorageManager(depth=8, num_threads=1, entry_factory=_make_entry)

        # Setup: A and C allocated in previous cycles
        idx_a = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 1})
        sm.commit_pending_allocs()
        idx_c = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 3})
        sm.commit_pending_allocs()
        assert sm.next_ptr[idx_a] == idx_c

        # Same cycle: alloc D at tail + insert B after A
        idx_d = sm.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 4})
        idx_b = sm.insert_after(tid=0, anchor_idx=idx_a,
                                data={"valid": True, "tid": 0, "ghr": 2})
        sm.commit_pending_allocs()

        # Expected order: A → B → C → D
        assert sm.count[0] == 4
        assert sm.head[0] == idx_a
        assert sm.tail[0] == idx_d
        assert sm.next_ptr[idx_a] == idx_b
        assert sm.next_ptr[idx_b] == idx_c
        assert sm.next_ptr[idx_c] == idx_d
        assert sm.next_ptr[idx_d] == sm.INVALID

        # Verify data
        assert sm.get_oldest(0)["ghr"] == 1
        assert sm.get_by_index(idx_b)["ghr"] == 2
        assert sm.get_by_index(idx_c)["ghr"] == 3
        assert sm.get_by_index(idx_d)["ghr"] == 4
