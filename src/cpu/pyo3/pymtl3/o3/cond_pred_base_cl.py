"""Conditional predictor base class and _CheckpointSRAM utility.

Spec reference: BPredUnit Block Spec Section 5.2

_CheckpointSRAM — Circular buffer for predictor checkpoint storage.
===================================================================

State invariants
----------------
- head points to the oldest valid entry (or matches tail when empty).
- tail points to the next free slot for allocation.
- count == number of valid entries in [head, tail).
- All entries outside [head, tail) are reset to entry_factory().

Interface contract
------------------
alloc(data)          → idx    : allocate at tail, return index. Raises on full.
read(idx)            → entry  : read entry at index (no side effects).
release_head()                : release oldest entry (commit side).
release_tail()                : release newest entry (squash side, single-entry).
squash_to(hist_idx)           : invalidate from hist_idx to tail, set tail=hist_idx.
invalidate_entry(idx)         : invalidate one entry and advance head as needed.
is_full()            → bool   : SRAM is at capacity.
is_empty()           → bool   : SRAM has zero valid entries.

Usage contract (CL state-update discipline)
-------------------------------------------
This is a utility class used inside PyMTL3 CL Components. Mutating methods
(alloc, release_head, release_tail, squash_to, invalidate_entry) MUST be
called from @update_ff blocks of the hosting Component.

Depth requirement (RTL-convertibility)
---------------------------------------
depth MUST be a power of 2 so that modulo wrapping becomes a simple AND mask
in RTL (no hardware divider).  All existing callers use hist_depth=64.
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *


class _CheckpointSRAM:
    """Circular buffer SRAM for predictor checkpoint storage.

    Replaces gem5's heap-allocated void* pointers with a fixed-depth
    circular buffer.  Each prediction allocates a checkpoint entry;
    squash restores from it; commit releases it.

    Spec reference: Section 5.2 (Checkpoint Circular Buffer)

    Entry contract
    --------------
    entry_factory() MUST produce entries that support **key-based invalidity**:
    either a dict with a ``"valid"`` key, or an object with a ``valid``
    attribute.  Methods ``squash_to`` and ``invalidate_entry`` rely on this
    convention to detect which entries are live.

    Because entries are pre-allocated (fixed-size array), the ``"valid"``
    flag distinguishes live entries from dead slots without requiring
    Python ``None`` sentinels.  All callers (bimodal, gshare, tage,
    indirect_pred, ras) follow this contract.

    Fields:
        head:     int — index of oldest valid entry.
        tail:     int — index of next free slot.
        count:    int — number of valid entries.
        depth:    int — total capacity (must be a power of 2).
        entries:  list — pre-allocated list created by entry_factory.

    CL state-update discipline
    --------------------------
    alloc() is called from combinational CalleeIfcCL methods (accepted
    exception — see alloc() docstring for rationale).  All other mutating
    methods (release_head, release_tail, squash_to, invalidate_entry,
    reset) MUST be called from @update_ff blocks.
    """

    def __init__(self, depth, entry_factory):
        # depth must be power of 2 for RTL convertibility (modulo → AND mask)
        if depth & (depth - 1) != 0:
            raise ValueError(
                f"_CheckpointSRAM depth must be a power of 2, got {depth}"
            )
        self.depth = depth          # constant — total capacity (power of 2)
        self.entry_factory = entry_factory  # constant — factory for default entries
        self.entries = [entry_factory() for _ in range(depth)]
        self.head = 0    # Bits( log2(depth) ), index of oldest valid entry
        self.tail = 0    # Bits( log2(depth) ), index of next free slot
        self.count = 0   # Bits( log2(depth)+1 ), number of valid entries [0, depth]

    def reset(self):
        """Restore all state to initial values.

        Resets entries to factory defaults, and head/tail/count to zero.
        Must be called from @update_ff.
        """
        self.entries = [self.entry_factory() for _ in range(self.depth)]
        self.head = 0
        self.tail = 0
        self.count = 0

    # ------------------------------------------------------------------
    # Allocate / Read
    # ------------------------------------------------------------------

    def alloc(self, data):
        """Allocate a new checkpoint entry at tail.

        Returns the index where data was written.
        Raises RuntimeError if SRAM is full.

        CL state-update discipline exception:
        alloc() is called from combinational CalleeIfcCL methods
        (lookup_req, placeholder_req) because the caller needs the
        checkpoint index immediately in the combinational response.
        This is an accepted exception to the "all state mutation in
        @update_ff" rule because:

        1. _CheckpointSRAM is a private utility within the component,
           not a cross-component interface.
        2. The allocation index must be available combinationally for
           the predictor to return it to the caller in the same cycle.
        3. Adding one cycle of latency (buffer-then-alloc in @update_ff)
           would break the single-cycle prediction pipeline.
        4. The checkpoint SRAM state is consistent at cycle boundaries
           because release operations (release_head, release_tail) are
           called from @update_ff blocks.

        All other mutating methods (release_head, release_tail, squash_to,
        invalidate_entry, reset) MUST be called from @update_ff blocks.
        """
        if self.count >= self.depth:
            raise RuntimeError("CheckpointSRAM is full")
        idx = self.tail
        self.entries[idx] = data
        self.tail = (self.tail + 1) % self.depth
        self.count += 1
        return idx

    def read(self, idx):
        """Read checkpoint entry at index (no side effects).
        
        Returns a shallow copy so callers cannot mutate internal state
        outside of @update_ff blocks.
        """
        entry = self.entries[idx]
        if isinstance(entry, dict):
            return entry.copy()
        return entry

    # ------------------------------------------------------------------
    # Release (commit / squash)
    # ------------------------------------------------------------------

    def release_head(self):
        """Release oldest entry (commit side). Advances head pointer.

        Must be called from @update_ff.
        """
        if self.count == 0:
            return
        self.entries[self.head] = self.entry_factory()
        self.head = (self.head + 1) % self.depth
        self.count -= 1

    def release_tail(self):
        """Release newest entry (squash side, single-entry). Decrements tail.

        Must be called from @update_ff.

        Edge case: when tail wraps past head (tail == 0 after decrement
        from 0), the entry at depth-1 is released.  This is correct:
        the most-recently-allocated entry is always at (tail-1) % depth.
        """
        if self.count == 0:
            return
        self.tail = (self.tail - 1) % self.depth
        self.entries[self.tail] = self.entry_factory()
        self.count -= 1

    def squash_to(self, hist_idx):
        """Invalidate entries from hist_idx (inclusive) to tail (exclusive),
        then set tail back to hist_idx.  Used for multi-entry squash.

        Must be called from @update_ff.
        """
        # Iterate from hist_idx to tail (oldest→youngest within the
        # invalidated span).  Order matters so we don't miss entries when
        # head < hist_idx (cross-wrap case).
        # We must iterate and clear valid flags rather than simply moving
        # tail, because invalidate_entry()'s head-advancement logic relies
        # on valid flags being cleared to correctly skip over dead entries.
        invalidated = 0
        idx = hist_idx
        # Parallel scan: OK for small N (depth=64)
        for _ in range(self.depth):
            if idx == self.tail:
                break
            if self.entries[idx].get("valid", False):
                self.entries[idx] = self.entry_factory()
                invalidated += 1
            idx = (idx + 1) % self.depth
        self.tail = hist_idx
        self.count -= invalidated

    def invalidate_entry(self, idx):
        """Invalidate a single checkpoint entry and advance head past any
        newly-consecutive invalid entries.

        Must be called from @update_ff.
        """
        if not self.entries[idx].get("valid", False):
            return
        self.entries[idx] = self.entry_factory()
        self.count -= 1
        # Advance head past invalidated entries (bounded loop).
        # When count reaches 0, reset head to match tail (empty-state invariant).
        # Parallel scan: OK for small N (depth=64)
        for _ in range(self.depth):
            if self.count == 0:
                self.head = self.tail
                break
            if self.entries[self.head].get("valid", False):
                break
            self.head = (self.head + 1) % self.depth

    # ------------------------------------------------------------------
    # Status queries (no side effects)
    # ------------------------------------------------------------------

    def is_full(self):
        """Check if SRAM is at capacity."""
        return self.count >= self.depth

    def is_empty(self):
        """Check if SRAM has zero valid entries."""
        return self.count == 0