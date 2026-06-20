"""Tests for StorageManagerCL — unified linked-list storage Component.

Spec reference: Frontend_Block_Spec.md Section 2.2

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.

CL discipline: alloc() only reserves; sim_tick() auto-commits pending
allocations via @update_ff.
"""

import pytest
from pymtl3 import DefaultPassGroup
from o3.storage_manager_cl import StorageManager
from conftest import make_storage_manager


def _make_entry():
    return {"valid": False, "tid": 0, "ghr": 0}


class TestStorageManagerBasic:
    """Basic alloc/release operations."""

    def test_alloc_returns_index(self):
        sm = make_storage_manager(depth=64, num_threads=1, entry_factory=_make_entry)
        idx = sm.alloc(0)
        sm.sim_tick()
        assert idx >= 0
        assert sm.head(0) != sm.INVALID

    def test_alloc_until_full(self):
        sm = make_storage_manager(depth=4, num_threads=1, entry_factory=_make_entry)
        for i in range(4):
            idx = sm.alloc(0)
            sm.sim_tick()
            assert idx >= 0
        with pytest.raises(RuntimeError):
            sm.alloc(0)

    def test_release_head_fifo(self):
        sm = make_storage_manager(depth=4, num_threads=1, entry_factory=_make_entry, max_releases_per_cycle=2)
        sm.alloc(0)
        sm.sim_tick()
        sm.alloc(0)
        sm.sim_tick()
        assert sm.head(0) != sm.INVALID
        sm.release_head(0)
        sm.release_head(0)
        sm.sim_tick()
        assert sm.head(0) == sm.INVALID

    def test_is_full_and_empty(self):
        sm = make_storage_manager(depth=2, num_threads=1, entry_factory=_make_entry)
        assert sm.is_empty(0)
        sm.alloc(0)
        sm.sim_tick()
        sm.alloc(0)
        sm.sim_tick()
        assert sm.is_full()
        sm.release_head(0)
        sm.sim_tick()
        assert not sm.is_full()

    def test_get_oldest_returns_head(self):
        sm = make_storage_manager(depth=4, num_threads=1, entry_factory=_make_entry)
        sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 42})
        sm.sim_tick()
        sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 99})
        sm.sim_tick()
        entry = sm.get_oldest(0)
        assert entry is not None
        assert entry["ghr"] == 42

    def test_get_by_index(self):
        sm = make_storage_manager(depth=4, num_threads=1, entry_factory=_make_entry)
        idx = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 77})
        sm.sim_tick()
        entry = sm.get_by_index(idx)
        assert entry["ghr"] == 77


class TestStorageManagerSquash:
    """Bulk squash_to() operations per Section 2.2.2."""

    def test_squash_to_bulk(self):
        sm = make_storage_manager(depth=8, num_threads=1, entry_factory=_make_entry, max_squashes_per_cycle=2)
        indices = []
        for i in range(5):
            idx = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": i})
            sm.sim_tick()
            indices.append(idx)
        # Squash to index 2 (keep entries 0, 1, 2; free 3, 4)
        sm.squash_to(0, anchor_idx=indices[2])
        sm.sim_tick()
        # Oldest should still be index 0
        entry = sm.get_oldest(0)
        assert entry["ghr"] == 0
        # Tail should be indices[2]
        assert sm.tail(0) == indices[2]
        # Freed entries should be in free list
        assert sm.free_head != sm.INVALID

    def test_squash_to_head_keeps_all(self):
        """squash_to to the tail (newest entry) should keep all."""
        sm = make_storage_manager(depth=4, num_threads=1, entry_factory=_make_entry)
        indices = []
        for _ in range(3):
            idx = sm.alloc(0)
            sm.sim_tick()
            indices.append(idx)
        sm.squash_to(0, anchor_idx=indices[2])
        sm.sim_tick()
        assert sm.tail(0) == indices[2]

    def test_squash_to_invalid_anchor_asserts(self):
        """squash_to with unreachable anchor should raise AssertionError."""
        sm = make_storage_manager(depth=4, num_threads=1, entry_factory=_make_entry)
        idx = sm.alloc(0)
        sm.sim_tick()
        # anchor_idx=99 is not reachable from head
        # Assertion is deferred to @update_ff (buffered operation)
        sm.squash_to(0, anchor_idx=99)
        with pytest.raises(AssertionError):
            sm.sim_tick()


class TestStorageManagerMultiThread:
    """Multi-thread isolation per Section 2.2.4."""

    def test_multi_thread_isolation(self):
        sm = make_storage_manager(depth=4, num_threads=2, entry_factory=_make_entry)
        sm.alloc(0)
        sm.sim_tick()
        sm.alloc(0)
        sm.sim_tick()
        sm.alloc(1)
        sm.sim_tick()
        assert sm.head(0) != sm.INVALID
        assert sm.head(1) != sm.INVALID

    def test_thread_independent_heads(self):
        sm = make_storage_manager(depth=4, num_threads=2, entry_factory=_make_entry)
        sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 10})
        sm.sim_tick()
        sm.alloc(1, data={"valid": True, "tid": 1, "ghr": 20})
        sm.sim_tick()
        e0 = sm.get_oldest(0)
        e1 = sm.get_oldest(1)
        assert e0["ghr"] == 10
        assert e1["ghr"] == 20

    def test_thread_reset_isolated(self):
        sm = make_storage_manager(depth=4, num_threads=2, entry_factory=_make_entry)
        sm.alloc(0)
        sm.sim_tick()
        sm.alloc(1)
        sm.sim_tick()
        sm.reset_storage(0)
        sm.sim_tick()
        assert sm.head(0) == sm.INVALID
        assert sm.head(1) != sm.INVALID


class TestStorageManagerReset:
    """Reset operations."""

    def test_reset_clears_all(self):
        sm = make_storage_manager(depth=4, num_threads=2, entry_factory=_make_entry)
        sm.alloc(0)
        sm.sim_tick()
        sm.alloc(1)
        sm.sim_tick()
        sm.reset_storage()  # Reset all threads
        sm.sim_tick()
        assert sm.head(0) == sm.INVALID
        assert sm.head(1) == sm.INVALID

    def test_reset_tid_none(self):
        sm = make_storage_manager(depth=4, num_threads=1, entry_factory=_make_entry)
        sm.alloc(0)
        sm.sim_tick()
        sm.reset_storage()  # tid=None means all
        sm.sim_tick()
        assert sm.head(0) == sm.INVALID


class TestStorageManagerPowerOfTwoConstraint:
    """Depth must be power of 2."""

    def test_non_power_of_two_raises(self):
        sm = StorageManager(depth=3, num_threads=1, entry_factory=_make_entry)
        with pytest.raises(ValueError):
            sm.apply(DefaultPassGroup())

    def test_power_of_two_ok(self):
        sm = make_storage_manager(depth=8, num_threads=1, entry_factory=_make_entry)
        assert sm.depth() == 8


class TestStorageManagerPendingAllocs:
    """Pending allocation mechanism per CL discipline."""

    def test_alloc_reserves_but_does_not_write(self):
        """alloc() should reserve an index but not write to SRAM until sim_tick()."""
        sm = make_storage_manager(depth=4, num_threads=1, entry_factory=_make_entry)
        idx = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 42})
        # Before tick: index is reserved but not in the linked list
        assert sm._is_reserved(idx)
        assert sm.head(0) == sm.INVALID
        # After tick: index is in the linked list
        sm.sim_tick()
        assert sm.head(0) != sm.INVALID
        assert sm.get_by_index(idx)["ghr"] == 42

    def test_alloc_prevents_double_reservation(self):
        """Two alloc() calls in the same cycle should get different indices."""
        sm = make_storage_manager(depth=4, num_threads=1, entry_factory=_make_entry, max_allocs_per_cycle=2)
        idx0 = sm.alloc(0)
        idx1 = sm.alloc(0)
        assert idx0 != idx1
        sm.sim_tick()
        assert sm.head(0) != sm.INVALID

    def test_is_full_accounts_for_reserved(self):
        """is_full() should account for reserved but not yet committed entries."""
        sm = make_storage_manager(depth=2, num_threads=1, entry_factory=_make_entry, max_allocs_per_cycle=2)
        sm.alloc(0)
        sm.alloc(0)
        assert sm.is_full()  # reserved entries count toward capacity
        sm.sim_tick()
        assert sm.is_full()  # still full after commit

    def test_reset_clears_pending(self):
        """reset() should clear pending allocations and reservations."""
        sm = make_storage_manager(depth=4, num_threads=1, entry_factory=_make_entry, max_allocs_per_cycle=2, max_resets_per_cycle=1)
        sm.alloc(0)
        sm.alloc(0)
        sm.reset_storage()
        sm.sim_tick()
        assert sm._pending_pa_count == 0
        assert sm._state_reserved_count == 0
        assert sm.head(0) == sm.INVALID


class TestStorageManagerInsertAfter:
    """Insert-after operations — splice new entry at a given anchor_idx."""

    def test_insert_after_mid_list(self):
        """Insert between two entries: A -> NEW -> B"""
        sm = make_storage_manager(depth=8, num_threads=1, entry_factory=_make_entry)
        idx_a = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 1})
        sm.sim_tick()
        idx_b = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 3})
        sm.sim_tick()
        assert sm.head(0) == idx_a
        assert sm.tail(0) == idx_b
        assert sm.next_ptr(idx_a) == idx_b
        assert sm.next_ptr(idx_b) == sm.INVALID

        # Insert after A: A -> NEW -> B
        idx_new = sm.insert_after(0, anchor_idx=idx_a,
                                  data={"valid": True, "tid": 0, "ghr": 2})
        sm.sim_tick()

        # Verify links: A -> NEW -> B
        assert sm.next_ptr(idx_a) == idx_new
        assert sm.next_ptr(idx_new) == idx_b
        assert sm.next_ptr(idx_b) == sm.INVALID
        # Tail unchanged (A was not tail)
        assert sm.tail(0) == idx_b

        # Verify data in program order
        assert sm.get_oldest(0)["ghr"] == 1
        assert sm.get_by_index(idx_new)["ghr"] == 2
        assert sm.get_by_index(idx_b)["ghr"] == 3

    def test_insert_after_tail(self):
        """Insert after tail -> new entry becomes new tail"""
        sm = make_storage_manager(depth=8, num_threads=1, entry_factory=_make_entry)
        idx_a = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 1})
        sm.sim_tick()
        idx_b = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 2})
        sm.sim_tick()

        # Insert after B (tail): A -> B -> NEW
        idx_new = sm.insert_after(0, anchor_idx=idx_b,
                                  data={"valid": True, "tid": 0, "ghr": 3})
        sm.sim_tick()

        # Verify links
        assert sm.next_ptr(idx_a) == idx_b
        assert sm.next_ptr(idx_b) == idx_new
        assert sm.next_ptr(idx_new) == sm.INVALID
        # Tail updated to new entry
        assert sm.tail(0) == idx_new

    def test_insert_after_head_as_new_head(self):
        """Insert with INVALID anchor -> new entry becomes new head"""
        sm = make_storage_manager(depth=8, num_threads=1, entry_factory=_make_entry)
        idx_existing = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 2})
        sm.sim_tick()

        # Insert at head: NEW -> existing
        idx_new = sm.insert_after(0, anchor_idx=sm.INVALID,
                                  data={"valid": True, "tid": 0, "ghr": 1})
        sm.sim_tick()

        assert sm.head(0) == idx_new
        assert sm.next_ptr(idx_new) == idx_existing
        assert sm.next_ptr(idx_existing) == sm.INVALID
        assert sm.get_oldest(0)["ghr"] == 1

    def test_insert_after_empty_list(self):
        """Insert with INVALID anchor into empty list -> creates head+tail"""
        sm = make_storage_manager(depth=8, num_threads=1, entry_factory=_make_entry)
        assert sm.head(0) == sm.INVALID

        idx_new = sm.insert_after(0, anchor_idx=sm.INVALID,
                                  data={"valid": True, "tid": 0, "ghr": 42})
        sm.sim_tick()
        assert sm.head(0) == idx_new
        assert sm.tail(0) == idx_new
        assert sm.next_ptr(idx_new) == sm.INVALID
        assert sm.get_oldest(0)["ghr"] == 42

    def test_insert_after_preserves_other_thread(self):
        """Insert after in one thread doesn't affect other thread"""
        sm = make_storage_manager(depth=8, num_threads=2, entry_factory=_make_entry)
        idx_t0 = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 10})
        sm.sim_tick()
        idx_t1 = sm.alloc(1, data={"valid": True, "tid": 1, "ghr": 20})
        sm.sim_tick()

        # Insert in thread 0 only
        idx_new = sm.insert_after(0, anchor_idx=idx_t0,
                                  data={"valid": True, "tid": 0, "ghr": 15})
        sm.sim_tick()

        assert sm.head(0) != sm.INVALID
        assert sm.head(1) != sm.INVALID
        assert sm.next_ptr(idx_t0) == idx_new
        # Thread 1 unchanged
        assert sm.next_ptr(idx_t1) == sm.INVALID
        assert sm.tail(1) == idx_t1

    def test_insert_after_no_capacity(self):
        """Insert when full raises RuntimeError"""
        sm = make_storage_manager(depth=2, num_threads=1, entry_factory=_make_entry)
        idx_a = sm.alloc(0)
        sm.sim_tick()
        sm.alloc(0)
        sm.sim_tick()
        assert sm.is_full()

        with pytest.raises(RuntimeError):
            sm.insert_after(0, anchor_idx=idx_a)

    def test_insert_after_reserves_but_does_not_write(self):
        """insert_after() reserves but doesn't write until sim_tick() (CL discipline)"""
        sm = make_storage_manager(depth=4, num_threads=1, entry_factory=_make_entry)
        idx_a = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 1})
        sm.sim_tick()

        idx_new = sm.insert_after(0, anchor_idx=idx_a,
                                  data={"valid": True, "tid": 0, "ghr": 99})

        # Before tick: reserved but not in list
        assert sm._is_reserved(idx_new)
        assert sm.next_ptr(idx_a) == sm.INVALID  # A still points to nowhere

        # After tick: inserted
        sm.sim_tick()
        assert sm.next_ptr(idx_a) == idx_new
        assert sm.next_ptr(idx_new) == sm.INVALID
        assert sm.get_by_index(idx_new)["ghr"] == 99

    def test_insert_after_combined_with_alloc(self):
        """alloc + insert_after in same cycle, both committed together"""
        sm = make_storage_manager(depth=8, num_threads=1, entry_factory=_make_entry)

        # Setup: A and C allocated in previous cycles
        idx_a = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 1})
        sm.sim_tick()
        idx_c = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 3})
        sm.sim_tick()
        assert sm.next_ptr(idx_a) == idx_c

        # Same cycle: alloc D at tail + insert B after A
        idx_d = sm.alloc(0, data={"valid": True, "tid": 0, "ghr": 4})
        idx_b = sm.insert_after(0, anchor_idx=idx_a,
                                data={"valid": True, "tid": 0, "ghr": 2})
        sm.sim_tick()

        # Expected order: A -> B -> C -> D
        assert sm.head(0) == idx_a
        assert sm.tail(0) == idx_d
        assert sm.next_ptr(idx_a) == idx_b
        assert sm.next_ptr(idx_b) == idx_c
        assert sm.next_ptr(idx_c) == idx_d
        assert sm.next_ptr(idx_d) == sm.INVALID

        # Verify data
        assert sm.get_oldest(0)["ghr"] == 1
        assert sm.get_by_index(idx_b)["ghr"] == 2
        assert sm.get_by_index(idx_c)["ghr"] == 3
        assert sm.get_by_index(idx_d)["ghr"] == 4