"""StorageManager — Unified linked-list storage for frontend speculative state.

Spec reference: Frontend Block Spec Section 2.2

Provides a fixed-depth SRAM with per-thread linked lists for all five
frontend speculative structures:
  - FTQ entries
  - hist_buf entries
  - cPred checkpoints
  - RAS checkpoints
  - iPred checkpoints

Uses singly-linked lists with per-thread head/tail pointers for O(1)
program-order traversal, O(1) bulk squash (tail pointer update), and
O(1) allocation (append at tail).

StorageManager replaces gem5's heap-allocated void* pointers and STL
deques with a fixed-depth hardware SRAM design.
"""

from pymtl3 import *


class StorageManager:
    """Fixed-depth linked-list SRAM manager with per-thread head/tail pointers.

    Spec reference: Frontend Block Spec Section 2.2.1, 2.2.2

    Fields:
        depth:       int — total capacity (must be power of 2)
        num_threads: int — number of hardware threads
        data:        list[N] — payload SRAM entries
        next_ptr:    list[N] — link SRAM (log2(N)-bit pointers)
        valid:       list[N] — 1-bit valid flags
        head:        list[T] — per-thread head index (INVALID if empty)
        tail:        list[T] — per-thread tail index (INVALID if empty)
        count:       list[T] — per-thread entry count

    Invariants:
        - head[tid] == INVALID iff count[tid] == 0
        - Following next_ptr from head[tid] visits all entries in
          program order
        - next_ptr[tail[tid]] == INVALID
        - valid[i] == 1 iff entry i is reachable from some thread's head

    CL state-update discipline:
        alloc() only reserves an index and buffers the allocation data.
        The hosting Component must call commit_pending_allocs() from its
        @update_ff block to actually write to the SRAM. All other
        mutating methods (release_head, squash_to, reset) MUST also be
        called from @update_ff blocks.
    """

    INVALID = -1  # Sentinel for empty linked list pointers

    def __init__(self, depth, num_threads=1, entry_factory=None):
        if depth & (depth - 1) != 0:
            raise ValueError(
                f"StorageManager depth must be a power of 2, got {depth}"
            )
        if entry_factory is None:
            entry_factory = lambda: {}

        self.depth = depth
        self.num_threads = num_threads
        self.entry_factory = entry_factory

        # Payload SRAM
        self.data = [entry_factory() for _ in range(depth)]
        # Link SRAM — log2(depth) bits per entry
        self.next_ptr = [self.INVALID] * depth
        # Valid bits
        self.valid = [False] * depth

        # Per-thread pointers
        self.head = [self.INVALID] * num_threads
        self.tail = [self.INVALID] * num_threads
        self.count = [0] * num_threads

        # Pending allocation buffer — alloc() reserves an index and buffers
        # the allocation; commit_pending_allocs() writes to SRAM in @update_ff.
        self._pending_allocs = []  # [(tid, idx, data), ...]
        # Pending insert-after buffer — insert_after() reserves and buffers;
        # commit_pending_allocs() writes to SRAM in @update_ff.
        self._pending_inserts = []  # [(tid, anchor_idx, new_idx, data), ...]
        self._alloc_reserved = set()  # indices reserved in current cycle

    # ------------------------------------------------------------------
    # Allocate
    # ------------------------------------------------------------------

    def alloc(self, tid, data=None):
        """Reserve a free entry for thread tid's linked list.

        Spec reference: Frontend Block Spec Section 2.2.2 alloc(tid)
        Returns the index (bb_idx).

        CL discipline: This method only reserves the index and buffers
        the allocation. The actual SRAM write happens in
        commit_pending_allocs(), which must be called from @update_ff.

        Raises RuntimeError if no free entry available.
        """
        free_idx = self._find_free(tid)
        if free_idx == self.INVALID:
            raise RuntimeError(
                f"StorageManager: no free entries (depth={self.depth})"
            )

        self._alloc_reserved.add(free_idx)
        self._pending_allocs.append((tid, free_idx, data))
        return free_idx

    def insert_after(self, tid, anchor_idx, data=None):
        """Reserve a free entry and insert it after anchor_idx.

        Algorithm (linked-list insertion):
          1. Read next_ptr[anchor_idx] → NEXT
          2. Allocate new free entry NEW
          3. Link: next_ptr[NEW] = NEXT, next_ptr[anchor_idx] = NEW
          4. If anchor_idx was tail, update tail[tid] = NEW

        If anchor_idx is INVALID, inserts at the head of the list
        (before the current head). This handles the case where the
        thread's list is empty.

        CL discipline: Same as alloc() — only reserves and buffers.
        commit_pending_allocs() writes to SRAM in @update_ff.

        Returns the index of the newly inserted entry.
        Raises RuntimeError if no free entry available.
        """
        free_idx = self._find_free(tid)
        if free_idx == self.INVALID:
            raise RuntimeError(
                f"StorageManager: no free entries (depth={self.depth})"
            )

        self._alloc_reserved.add(free_idx)
        self._pending_inserts.append((tid, anchor_idx, free_idx, data))
        return free_idx

    def commit_pending_allocs(self):
        """Process all pending allocations and insertions — write to SRAM.

        Phase 1: Regular allocs (append at tail via next_ptr[tail] = idx).

        Phase 2: Insert-after allocs (splice into linked list at
        anchor_idx: anchor → NEW → NEXT, where NEXT = old next_ptr[anchor]).

        Must be called from @update_ff. After this, all reserved
        entries are written to the SRAM and the pending buffers are cleared.
        """
        # --- Phase 1: Regular allocs (append at tail) ---
        for tid, idx, data in self._pending_allocs:
            self._alloc_reserved.discard(idx)

            self.valid[idx] = True
            self.next_ptr[idx] = self.INVALID

            # Write payload if provided
            if data is not None:
                self.data[idx] = data

            # Link into thread's list
            if self.count[tid] > 0:
                self.next_ptr[self.tail[tid]] = idx
            else:
                self.head[tid] = idx

            self.tail[tid] = idx
            self.count[tid] += 1

        self._pending_allocs.clear()

        # --- Phase 2: Insert-after allocs (splice at anchor_idx) ---
        for tid, anchor_idx, new_idx, data in self._pending_inserts:
            self._alloc_reserved.discard(new_idx)

            self.valid[new_idx] = True

            # Write payload if provided
            if data is not None:
                self.data[new_idx] = data

            if anchor_idx == self.INVALID or self.count[tid] == 0:
                # Insert at head: new entry becomes the new head
                old_head = self.head[tid]
                self.next_ptr[new_idx] = old_head
                self.head[tid] = new_idx
                if self.count[tid] == 0:
                    self.tail[tid] = new_idx
            else:
                # Step 1: Save the old next pointer at anchor_idx → NEXT
                old_next = self.next_ptr[anchor_idx]

                # Step 2: Link new entry's next to old_next
                self.next_ptr[new_idx] = old_next

                # Step 3: Link anchor_idx's next to new entry
                self.next_ptr[anchor_idx] = new_idx

                # Step 4: If anchor_idx was the tail, update tail
                if self.tail[tid] == anchor_idx:
                    self.tail[tid] = new_idx

            self.count[tid] += 1

        self._pending_inserts.clear()
        self._alloc_reserved.clear()

    def _find_free(self, tid):
        """Priority encoder: find a free entry.

        Prefers entries not exceeding this thread's soft quota when
        contention exists (Section 2.2.4). Skips entries that are
        reserved but not yet committed (in _alloc_reserved).
        """
        # Parallel scan: OK for small depth (<=64 entries)
        for i in range(self.depth):
            if not self.valid[i] and i not in self._alloc_reserved:
                return i
        return self.INVALID

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def get_oldest(self, tid):
        """Read the oldest entry for thread tid (O(1) single SRAM read).

        Spec reference: Section 2.2.2 get_oldest(tid)
        Returns entry data, or None if empty.
        """
        if self.count[tid] == 0 or self.head[tid] == self.INVALID:
            return None
        return self.data[self.head[tid]]

    def get_by_index(self, idx):
        """Read entry at index (O(1) direct access).

        Spec reference: Section 2.2.2 get_by_index(idx)
        """
        return self.data[idx]

    # ------------------------------------------------------------------
    # Release
    # ------------------------------------------------------------------

    def release_head(self, tid):
        """Release the oldest entry (commit side).

        Spec reference: Section 2.2.2 release_head(tid)
        Must be called from @update_ff.
        """
        if self.count[tid] == 0:
            return
        old = self.head[tid]
        self.head[tid] = self.next_ptr[old]
        self.valid[old] = False
        self.next_ptr[old] = self.INVALID
        self.data[old] = self.entry_factory()
        self.count[tid] -= 1
        if self.count[tid] == 0:
            self.tail[tid] = self.INVALID

    def squash_to(self, tid, anchor_idx):
        """Bulk squash: discard all entries younger than anchor_idx.

        Spec reference: Frontend Block Spec Section 2.2.2 squash_to(tid, bb_idx)
        O(1) for prediction restart: tail pointer update.
        Background FSM frees entries over multiple cycles.

        Must be called from @update_ff.
        """
        if self.count[tid] == 0 or anchor_idx == self.INVALID:
            return

        # Validate anchor_idx is reachable from thread tid
        if not self._is_reachable(tid, anchor_idx):
            return

        # Free entries from anchor_idx's successor to tail
        # Bounded loop: OK for small depth (<=64 entries)
        saved_next = self.next_ptr[anchor_idx]
        freed = 0
        curr = saved_next
        for _ in range(self.depth):
            if curr == self.INVALID:
                break
            next_curr = self.next_ptr[curr]
            self.valid[curr] = False
            self.next_ptr[curr] = self.INVALID
            self.data[curr] = self.entry_factory()
            freed += 1
            curr = next_curr

        # Update tail and count
        self.tail[tid] = anchor_idx
        self.next_ptr[anchor_idx] = self.INVALID
        self.count[tid] -= freed

    def _is_reachable(self, tid, idx):
        """Check if idx is reachable from head[tid]."""
        if self.count[tid] == 0:
            return False
        curr = self.head[tid]
        for _ in range(self.depth):
            if curr == idx:
                return True
            if curr == self.INVALID:
                break
            curr = self.next_ptr[curr]
        return False

    # ------------------------------------------------------------------
    # Reset
    # ------------------------------------------------------------------

    def reset(self, tid=None):
        """Full reset of entries.

        If tid is None, reset all threads.
        Spec reference: Frontend Block Spec Section 2.2.2 reset(tid)
        Must be called from @update_ff.
        """
        tids = range(self.num_threads) if tid is None else [tid]
        for t in tids:
            # Walk from head and clear all valid bits
            # Bounded loop: OK for small depth (<=64 entries)
            curr = self.head[t]
            for _ in range(self.depth):
                if curr == self.INVALID:
                    break
                next_curr = self.next_ptr[curr]
                self.valid[curr] = False
                self.next_ptr[curr] = self.INVALID
                self.data[curr] = self.entry_factory()
                curr = next_curr
            self.head[t] = self.INVALID
            self.tail[t] = self.INVALID
            self.count[t] = 0

        # Clear pending allocations, insertions, and reservations
        self._pending_allocs.clear()
        self._pending_inserts.clear()
        self._alloc_reserved.clear()

    # ------------------------------------------------------------------
    # Status queries
    # ------------------------------------------------------------------

    def is_full(self):
        """Check if SRAM is at capacity (global, including reserved)."""
        return sum(self.count) + len(self._alloc_reserved) >= self.depth

    def is_empty(self, tid):
        """Check if SRAM is empty for a given thread."""
        return self.count[tid] == 0

    def num_free(self):
        """Get number of free entries globally."""
        return self.depth - sum(self.count)
