"""Conditional predictor base class and _CheckpointSRAM utility.

Spec reference: BPredUnit Block Spec Section 5.2
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .params import O3Params as P


class _CheckpointSRAM:
    """Circular buffer SRAM for predictor checkpoint storage.

    Replaces gem5's heap-allocated void* pointers with a fixed-depth
    circular buffer.  Each prediction allocates a checkpoint entry;
    squash restores from it; commit releases it.

    Spec reference: Section 5.2 (Checkpoint Circular Buffer)
    """

    def __init__(self, depth, entry_factory):
        self.depth = depth
        self.entry_factory = entry_factory
        self.entries = [entry_factory() for _ in range(depth)]
        self.head = 0
        self.tail = 0
        self.count = 0

    def alloc(self, tid, data):
        """Allocate a new checkpoint entry at tail.

        Returns the index where data was written.
        Raises RuntimeError if SRAM is full.
        """
        if self.count >= self.depth:
            raise RuntimeError("CheckpointSRAM is full")
        idx = self.tail
        self.entries[idx] = data
        self.tail = (self.tail + 1) % self.depth
        self.count += 1
        return idx

    def read(self, idx):
        """Read checkpoint entry at index."""
        return self.entries[idx]

    def release_head(self):
        """Release oldest entry (commit side). Advances head pointer."""
        if self.count == 0:
            return
        self.entries[self.head] = self.entry_factory()
        self.head = (self.head + 1) % self.depth
        self.count -= 1

    def release_tail(self):
        """Release newest entry (squash side). Decrements tail pointer."""
        if self.count == 0:
            return
        self.tail = (self.tail - 1) % self.depth
        self.entries[self.tail] = self.entry_factory()
        self.count -= 1

    def is_full(self):
        """Check if SRAM is full."""
        return self.count >= self.depth

    def is_empty(self):
        """Check if SRAM is empty."""
        return self.count == 0
