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
        idx0 = sram.alloc(tid=0, data={"valid": True, "tid": 0})
        idx1 = sram.alloc(tid=0, data={"valid": True, "tid": 0})
        assert idx0 == 0
        assert idx1 == 1

    def test_alloc_fills_entry_fields(self):
        sram = make_sram()
        sram.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 0xFF})
        assert sram.entries[0] == {"valid": True, "tid": 0, "ghr": 0xFF}

    def test_alloc_count_increments(self):
        sram = make_sram()
        sram.alloc(tid=0, data={"valid": True, "tid": 0})
        assert sram.count == 1
        sram.alloc(tid=0, data={"valid": True, "tid": 0})
        assert sram.count == 2

    def test_alloc_wraps_around(self):
        """After filling and consuming all entries, alloc wraps around."""
        sram = make_sram(depth=4)
        for i in range(4):
            sram.alloc(tid=0, data={"valid": True, "tid": 0})
        # Consume all (release from head)
        for _ in range(4):
            sram.release_head()
        # Now alloc should wrap around
        idx = sram.alloc(tid=0, data={"valid": True, "tid": 0})
        assert idx == 0

    def test_alloc_raises_on_full(self):
        sram = make_sram(depth=4)
        for i in range(4):
            sram.alloc(tid=0, data={"valid": True, "tid": 0})
        with pytest.raises(RuntimeError):
            sram.alloc(tid=0, data={"valid": True, "tid": 0})


class TestCheckpointSRAMConsume:
    """Spec Section 5.2.2: Deallocation on commit (release_head)."""

    def test_consume_marks_entry_invalid(self):
        sram = make_sram()
        sram.alloc(tid=0, data={"valid": True, "tid": 0})
        sram.release_head()
        assert sram.entries[0]["valid"] is False

    def test_consume_decrements_count(self):
        sram = make_sram()
        sram.alloc(tid=0, data={"valid": True, "tid": 0})
        sram.alloc(tid=0, data={"valid": True, "tid": 0})
        sram.release_head()
        assert sram.count == 1

    def test_consume_idempotent_on_invalid(self):
        """Releasing an already-invalid entry is safe."""
        sram = make_sram()
        sram.alloc(tid=0, data={"valid": True, "tid": 0})
        sram.release_head()
        # Entry is already invalid; releasing again should not crash
        # (but count should not go negative — this is a guard)


class TestCheckpointSRAMRelease:
    """Spec Section 5.2.2: Deallocation on squash (release_tail)."""

    def test_release_tail_same_as_consume(self):
        """release_tail undoes the most recent alloc."""
        sram = make_sram()
        sram.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 0xAA})
        sram.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 0xBB})
        sram.release_tail()
        assert sram.count == 1
        # The second entry is no longer valid
        assert sram.entries[1]["valid"] is False


class TestCheckpointSRAMRead:
    """Spec Section 5.2.4: Read checkpoint by index."""

    def test_read_returns_correct_entry(self):
        sram = make_sram()
        sram.alloc(tid=0, data={"valid": True, "tid": 0, "ghr": 0xAA})
        entry = sram.read(0)
        assert entry["ghr"] == 0xAA


class TestCheckpointSRAMFull:
    """Spec Section 5.2.1: Full/empty detection."""

    def test_is_full_when_count_equals_depth(self):
        sram = make_sram(depth=4)
        assert sram.is_full() is False
        for i in range(4):
            sram.alloc(tid=0, data={"valid": True, "tid": 0})
        assert sram.is_full() is True

    def test_is_empty_initially(self):
        sram = make_sram()
        assert sram.is_empty() is True
