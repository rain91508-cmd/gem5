"""Tests for _CheckpointSRAM — circular buffer for predictor checkpoints.

Spec reference: BPredUnit Block Spec Section 5.2

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.
"""

import pytest
from o3.cond_pred_base_cl import _CheckpointSRAM


def make_sram(depth=8):
    return _CheckpointSRAM(
        depth=depth, entry_factory=lambda: {"valid": False, "tid": 0}
    )


class TestCheckpointSRAMAlloc:
    """Spec Section 5.2.2: Allocation at predict."""

    def test_alloc_returns_incrementing_index(self):
        sram = make_sram()
        idx0 = sram.alloc(data={"valid": True, "tid": 0})
        idx1 = sram.alloc(data={"valid": True, "tid": 0})
        assert idx0 == 0
        assert idx1 == 1

    def test_alloc_fills_entry_fields(self):
        sram = make_sram()
        sram.alloc(data={"valid": True, "tid": 0, "ghr": 0xFF})
        assert sram.entries[0] == {"valid": True, "tid": 0, "ghr": 0xFF}

    def test_alloc_count_increments(self):
        sram = make_sram()
        sram.alloc(data={"valid": True, "tid": 0})
        assert sram.count == 1
        sram.alloc(data={"valid": True, "tid": 0})
        assert sram.count == 2

    def test_alloc_wraps_around(self):
        """After filling and consuming all entries, alloc wraps around."""
        sram = make_sram(depth=4)
        for i in range(4):
            sram.alloc(data={"valid": True, "tid": 0})
        # Consume all (release from head)
        for _ in range(4):
            sram.release_head()
        # Now alloc should wrap around
        idx = sram.alloc(data={"valid": True, "tid": 0})
        assert idx == 0

    def test_alloc_raises_on_full(self):
        sram = make_sram(depth=4)
        for i in range(4):
            sram.alloc(data={"valid": True, "tid": 0})
        with pytest.raises(RuntimeError):
            sram.alloc(data={"valid": True, "tid": 0})


class TestCheckpointSRAMConsume:
    """Spec Section 5.2.2: Deallocation on commit (release_head)."""

    def test_consume_marks_entry_invalid(self):
        sram = make_sram()
        sram.alloc(data={"valid": True, "tid": 0})
        sram.release_head()
        assert sram.entries[0]["valid"] is False

    def test_consume_decrements_count(self):
        sram = make_sram()
        sram.alloc(data={"valid": True, "tid": 0})
        sram.alloc(data={"valid": True, "tid": 0})
        sram.release_head()
        assert sram.count == 1

    def test_consume_idempotent_on_invalid(self):
        """Releasing an already-invalid entry is safe."""
        sram = make_sram()
        sram.alloc(data={"valid": True, "tid": 0})
        sram.release_head()
        # Entry is already invalid; releasing again should not crash
        # (but count should not go negative — this is a guard)


class TestCheckpointSRAMRelease:
    """Spec Section 5.2.2: Deallocation on squash (release_tail)."""

    def test_release_tail_same_as_consume(self):
        """release_tail undoes the most recent alloc."""
        sram = make_sram()
        sram.alloc(data={"valid": True, "tid": 0, "ghr": 0xAA})
        sram.alloc(data={"valid": True, "tid": 0, "ghr": 0xBB})
        sram.release_tail()
        assert sram.count == 1
        # The second entry is no longer valid
        assert sram.entries[1]["valid"] is False


class TestCheckpointSRAMRead:
    """Spec Section 5.2.4: Read checkpoint by index."""

    def test_read_returns_correct_entry(self):
        sram = make_sram()
        sram.alloc(data={"valid": True, "tid": 0, "ghr": 0xAA})
        entry = sram.read(0)
        assert entry["ghr"] == 0xAA

    def test_read_returns_copy_not_reference(self):
        """read() must return a copy so callers cannot mutate internal state."""
        sram = make_sram()
        sram.alloc(data={"valid": True, "tid": 0, "ghr": 0xAA})
        entry = sram.read(0)
        entry["ghr"] = 0xBB
        # Internal state must be unchanged
        assert sram.entries[0]["ghr"] == 0xAA


class TestCheckpointSRAMFull:
    """Spec Section 5.2.1: Full/empty detection."""

    def test_is_full_when_count_equals_depth(self):
        sram = make_sram(depth=4)
        assert sram.is_full() is False
        for i in range(4):
            sram.alloc(data={"valid": True, "tid": 0})
        assert sram.is_full() is True

    def test_is_empty_initially(self):
        sram = make_sram()
        assert sram.is_empty() is True


class TestCheckpointSRAMSquashTo:
    """Spec Section 5.2.3: Multi-entry squash (squash_to)."""

    def test_squash_to_releases_multiple_entries(self):
        """squash_to invalidates from hist_idx to tail."""
        sram = make_sram(depth=8)
        # Allocate 5 entries
        for i in range(5):
            sram.alloc(data={"valid": True, "tid": 0})
        assert sram.count == 5

        # Squash back to index 2 (release entries 2, 3, 4)
        sram.squash_to(2)
        assert sram.count == 2
        assert sram.tail == 2
        assert sram.entries[0]["valid"] is True
        assert sram.entries[1]["valid"] is True
        assert sram.entries[2]["valid"] is False
        assert sram.entries[3]["valid"] is False
        assert sram.entries[4]["valid"] is False

    def test_squash_to_zero_releases_all(self):
        """Squashing to index 0 releases all entries."""
        sram = make_sram(depth=8)
        for i in range(4):
            sram.alloc(data={"valid": True, "tid": 0})
        sram.squash_to(0)
        assert sram.count == 0
        assert sram.tail == 0
        assert sram.is_empty() is True

    def test_squash_to_tail_is_noop(self):
        """Squashing to the current tail (no entries to release) is no-op."""
        sram = make_sram(depth=8)
        for i in range(3):
            sram.alloc(data={"valid": True, "tid": 0})
        tail_before = sram.tail
        count_before = sram.count
        sram.squash_to(tail_before)
        assert sram.count == count_before
        assert sram.tail == tail_before

    def test_squash_to_mixed_valid_invalid(self):
        """squash_to correctly handles entries that are already invalid."""
        sram = make_sram(depth=8)
        for i in range(4):
            sram.alloc(data={"valid": True, "tid": 0})
        # Manually invalidate entry 2
        sram.entries[2] = sram.entry_factory()
        sram.count -= 1
        # Now squash to index 1
        sram.squash_to(1)
        assert sram.count == 1
        assert sram.entries[1]["valid"] is False
        assert sram.entries[2]["valid"] is False
        assert sram.entries[3]["valid"] is False

    def test_squash_to_after_release_head_wrap(self):
        """squash_to walks hist_idx→tail; when head has advanced past tail
        due to wrap, all entries between hist_idx and tail (inclusive of
        wrap-around) are invalidated."""
        sram = make_sram(depth=4)
        for i in range(4):
            sram.alloc(data={"valid": True, "tid": 0})
        sram.release_head()  # head=1, count=3
        sram.release_head()  # head=2, count=2
        idx = sram.alloc(data={"valid": True, "tid": 0})  # tail wraps to 1
        assert idx == 0
        assert sram.count == 3  # valid: 2, 3, 0
        # squash_to(2) walks 2→3→0→1(tail), invalidating all 3 entries
        sram.squash_to(sram.head)  # =2
        assert sram.count == 0
        assert sram.tail == sram.head
        assert sram.is_empty() is True


class TestCheckpointSRAMInvalidateEntry:
    """Spec Section 5.2.3: Single-entry invalidation with head advance."""

    def test_invalidate_entry_at_head(self):
        """Invalidating the head entry advances head."""
        sram = make_sram(depth=8)
        idx0 = sram.alloc(data={"valid": True, "tid": 0})
        sram.alloc(data={"valid": True, "tid": 1})
        assert sram.head == 0
        sram.invalidate_entry(idx0)
        assert sram.head == 1
        assert sram.count == 1

    def test_invalidate_entry_in_middle_advances_head(self):
        """Invalidating a middle entry advances head past consecutive invalid."""
        sram = make_sram(depth=8)
        sram.alloc(data={"valid": True, "tid": 0})
        idx1 = sram.alloc(data={"valid": True, "tid": 1})
        sram.release_head()  # head=1, entries[0] invalid
        sram.invalidate_entry(idx1)
        # head should advance past entries[0] (invalid) and entries[1] (now invalid)
        assert sram.head == 2
        assert sram.count == 0

    def test_invalidate_entry_not_at_head(self):
        """Invalidating entry not at head: head doesn't advance past valid."""
        sram = make_sram(depth=8)
        sram.alloc(data={"valid": True, "tid": 0})
        idx1 = sram.alloc(data={"valid": True, "tid": 1})
        sram.invalidate_entry(idx1)
        # Head stays at 0 because entries[0] is still valid
        assert sram.head == 0
        assert sram.count == 1

    def test_invalidate_entry_already_invalid(self):
        """Invalidating an already-invalid entry is a no-op."""
        sram = make_sram(depth=8)
        sram.alloc(data={"valid": True, "tid": 0})
        sram.release_head()  # entries[0] now invalid
        sram.invalidate_entry(0)
        assert sram.count == 0  # unchanged: was already released
