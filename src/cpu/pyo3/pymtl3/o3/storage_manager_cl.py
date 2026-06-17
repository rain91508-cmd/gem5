"""StorageManagerCL — Unified linked-list storage for frontend speculative state.

Spec reference: Frontend Block Spec Section 2.2

Provides a fixed-depth SRAM with per-thread linked lists for all
frontend speculative structures:
  - FTQ entries
  - hist_buf entries
  - cPred checkpoints
  - RAS checkpoints
  - iPred checkpoints

Uses singly-linked lists with per-thread head/tail pointers for O(1)
program-order traversal, O(1) bulk squash (tail pointer update), and
O(1) allocation (pop from free list head).

Global free list:
  - free_head tracks all free entries in a singly-linked list.
  - _next_ptr doubles as free-list link when entry is free.
  - squash_to appends the freed chain to free_head in O(1) — no
    background FSM needed.  Per-entry valid bits are eliminated;
    list membership (free list vs. per-thread list) determines
    entry ownership.
  - is_full() = (free_head == INVALID), is_empty(tid) = (_head[tid] == INVALID).

Design decision: see docs/adr/0001-storage-manager-global-free-list.md.

Parameters
----------
depth : int
    Total capacity (must be power of 2).
num_threads : int
    Number of hardware threads.
entry_factory : callable
    Factory function returning a default entry (e.g., lambda: {"valid": False}).
support_squash_at_idx : bool
    If True (BPU mode): insert_after() and squash_to() are available.
    count[] is NOT maintained and NOT readable (assertion guards reads).
    If False (FTQ mode): count[] is maintained and readable.
    push_back(), pop_front(), peek_front(), clear(), find_oldest_bpu_anchor()
    are available.
max_allocs_per_cycle : int
    Maximum number of alloc/push_back calls per cycle (fixed buffer size).
    Default 1.  Must be >= 1.
max_inserts_per_cycle : int
    Maximum number of insert_after calls per cycle (fixed buffer size).
    Default 1.  Only relevant when support_squash_at_idx=True.

Interface Contract (CalleeIfcCL)
--------------------------------
Read (combinational):
  - get_oldest(tid) -> entry or None
  - get_by_index(idx) -> entry
  - is_full() -> bool
  - is_empty(tid) -> bool
  - head(tid) -> int (head index for tid)
  - next_ptr(idx) -> int (next pointer for idx)
  - tail(tid) -> int (tail index for tid)
  - depth() -> int
  - count(tid) -> int (FTQ mode only; assertion if support_squash_at_idx=True)
  - peek_front(tid) -> entry or None (FTQ mode)
  - find_oldest_bpu_anchor(tid) -> int (FTQ mode)
  - count_entries(tid) -> int (debug/trace: O(N) walk)

Write (buffered for @update_ff):
  - alloc(tid, data=None) -> int (index)
  - insert_after(tid, anchor_idx, data=None) -> int (BPU mode only)
  - release_head(tid) -> None
  - squash_to(tid, anchor_idx) -> None (BPU mode only)
  - reset(tid=None) -> None

Write (combinational, direct):
  - write_entry(idx, data) -> None

FTQ-specific (available when support_squash_at_idx=False):
  - push_back(tid) -> int (index; like alloc but increments count)
  - pop_front(tid) -> entry or None
  - clear(tid) -> None (like reset for one thread)

State Invariants
----------------
  - _head[tid] == INVALID iff thread tid has zero entries
  - Following _next_ptr from _head[tid] visits all entries in program order
  - _next_ptr[_tail[tid]] == INVALID
  - An entry is either in exactly one per-thread linked list
    (reachable from _head[tid]) or in the global free list
    (reachable from free_head), never both
  - free_head == INVALID iff all entries are allocated
  - When support_squash_at_idx=False: _count[tid] == number of entries in tid's list

CL state-update discipline:
  - alloc() / insert_after() / push_back() reserve an index and buffer the
    allocation data.  The @update_ff block auto-commits pending allocations
    by writing to the SRAM.
  - release_head(), squash_to(), reset(), pop_front(), clear() directly mutate
    state.  They MUST be called from the host's @update_ff block.
  - write_entry() is a direct combinational write to data[idx].
"""

from pymtl3 import *


class StorageManagerCL(Component):
    """Fixed-depth linked-list SRAM manager with per-thread head/tail pointers.

    Spec reference: Frontend Block Spec Section 2.2.1, 2.2.2

    CL state-update discipline:
        alloc() / insert_after() / push_back() only reserve an index and
        buffer the allocation data.  The @update_ff block auto-commits
        pending allocations by writing to the SRAM.  Host components no
        longer need to call commit_pending_allocs().
        release_head(), squash_to(), reset(), pop_front(), clear() directly
        mutate state and MUST be called from the host's @update_ff block.
    """

    INVALID = -1  # Sentinel for empty linked list pointers

    def construct(
        s,
        depth,
        num_threads=1,
        entry_factory=None,
        support_squash_at_idx=True,
        max_allocs_per_cycle=1,
        max_inserts_per_cycle=1,
    ):
        if depth & (depth - 1) != 0:
            raise ValueError(
                f"StorageManager depth must be a power of 2, got {depth}"
            )
        if entry_factory is None:
            entry_factory = lambda: {}
        if not support_squash_at_idx:
            max_inserts_per_cycle = 0

        s._depth = depth
        s._num_threads = num_threads
        s.entry_factory = entry_factory
        s.support_squash_at_idx = support_squash_at_idx
        s._max_allocs = max_allocs_per_cycle
        s._max_inserts = max_inserts_per_cycle

        # --- Payload SRAM ---
        s.data = [entry_factory() for _ in range(depth)]
        # --- Link SRAM — log2(depth) bits per entry ---
        s._next_ptr = [s.INVALID] * depth

        # --- Per-thread pointers ---
        s._head = [s.INVALID] * num_threads
        s._tail = [s.INVALID] * num_threads

        # --- Count (only meaningful when support_squash_at_idx=False) ---
        s._count = [0] * num_threads

        # --- Global free list: initially all entries linked 0->1->2->...->N-1 ---
        s.free_head = 0
        for i in range(depth - 1):
            s._next_ptr[i] = i + 1
        s._next_ptr[depth - 1] = s.INVALID

        # --- Pending allocation buffer (fixed-size arrays) ---
        # _pa = pending allocs: parallel arrays indexed by slot [0, max_allocs_per_cycle)
        s._pa_tid = [0] * max_allocs_per_cycle
        s._pa_idx = [s.INVALID] * max_allocs_per_cycle
        s._pa_data = [None] * max_allocs_per_cycle
        s._pa_count = 0  # number of valid entries

        # --- Pending insert-after buffer (fixed-size arrays) ---
        # _pi = pending inserts: parallel arrays indexed by slot [0, max_inserts_per_cycle)
        s._pi_tid = [0] * max_inserts_per_cycle
        s._pi_anchor = [s.INVALID] * max_inserts_per_cycle
        s._pi_idx = [s.INVALID] * max_inserts_per_cycle
        s._pi_data = [None] * max_inserts_per_cycle
        s._pi_count = 0  # number of valid entries

        # --- Reserved index tracking (fixed-size array + count) ---
        # Combined size: allocs + inserts can each reserve one index
        _max_reserved = max_allocs_per_cycle + max_inserts_per_cycle
        s._reserved_idx = [s.INVALID] * _max_reserved
        s._reserved_count = 0

        # ------------------------------------------------------------------
        # Internal helpers
        # ------------------------------------------------------------------

        def _is_reserved(idx):
            """Check if idx is in the reserved set (O(max_reserved) scan)."""
            for i in range(s._reserved_count):
                if s._reserved_idx[i] == idx:
                    return True
            return False

        s._is_reserved = _is_reserved

        def _add_reserved(idx):
            """Add idx to the reserved set."""
            s._reserved_idx[s._reserved_count] = idx
            s._reserved_count += 1

        s._add_reserved = _add_reserved

        def _find_free():
            """Walk the free list to find a non-reserved entry.

            Bounded by depth (<=64 entries).  Skips entries that are
            reserved but not yet committed.
            """
            curr = s.free_head
            for _ in range(s._depth):
                if curr == s.INVALID:
                    break
                if not s._is_reserved(curr):
                    return curr
                curr = s._next_ptr[curr]
            return s.INVALID

        s._find_free = _find_free

        def _commit_pending_allocs():
            """Process all pending allocations and insertions — write to SRAM.

            Phase 1: Regular allocs (pop from free list, append at tail).
            Phase 2: Insert-after allocs (pop from free list, splice into
            linked list at anchor_idx).
            """
            # --- Phase 1: Regular allocs (append at tail) ---
            for i in range(s._pa_count):
                tid = s._pa_tid[i]
                idx = s._pa_idx[i]
                data = s._pa_data[i]

                # Pop from free list
                assert idx == s.free_head, (
                    f"alloc: expected free_head={s.free_head}, got {idx}"
                )
                s.free_head = s._next_ptr[idx]

                # Write payload if provided
                if data is not None:
                    s.data[idx] = data

                # Link into thread's list
                s._next_ptr[idx] = s.INVALID
                if s._head[tid] != s.INVALID:
                    s._next_ptr[s._tail[tid]] = idx
                else:
                    s._head[tid] = idx
                s._tail[tid] = idx

                # Update count (FTQ mode)
                if not s.support_squash_at_idx:
                    s._count[tid] += 1

            # Clear pending allocs
            for i in range(s._pa_count):
                s._pa_idx[i] = s.INVALID
                s._pa_data[i] = None
            s._pa_count = 0

            # --- Phase 2: Insert-after allocs (splice at anchor_idx) ---
            for i in range(s._pi_count):
                tid = s._pi_tid[i]
                anchor_idx = s._pi_anchor[i]
                new_idx = s._pi_idx[i]
                data = s._pi_data[i]

                # Pop from free list
                assert new_idx == s.free_head, (
                    f"insert_after: expected free_head={s.free_head}, got {new_idx}"
                )
                s.free_head = s._next_ptr[new_idx]

                # Write payload if provided
                if data is not None:
                    s.data[new_idx] = data

                if anchor_idx == s.INVALID or s._head[tid] == s.INVALID:
                    # Insert at head: new entry becomes the new head
                    old_head = s._head[tid]
                    s._next_ptr[new_idx] = old_head
                    s._head[tid] = new_idx
                    if s._tail[tid] == s.INVALID:
                        s._tail[tid] = new_idx
                else:
                    # Step 1: Save the old next pointer at anchor_idx -> NEXT
                    old_next = s._next_ptr[anchor_idx]

                    # Step 2: Link new entry's next to old_next
                    s._next_ptr[new_idx] = old_next

                    # Step 3: Link anchor_idx's next to new entry
                    s._next_ptr[anchor_idx] = new_idx

                    # Step 4: If anchor_idx was the tail, update tail
                    if s._tail[tid] == anchor_idx:
                        s._tail[tid] = new_idx

                # Update count (FTQ mode)
                if not s.support_squash_at_idx:
                    s._count[tid] += 1

            # Clear pending inserts and reserved set
            for i in range(s._pi_count):
                s._pi_anchor[i] = s.INVALID
                s._pi_idx[i] = s.INVALID
                s._pi_data[i] = None
            s._pi_count = 0
            for i in range(s._reserved_count):
                s._reserved_idx[i] = s.INVALID
            s._reserved_count = 0

        s._commit_pending_allocs = _commit_pending_allocs

        def _is_reachable(tid, idx):
            """Check if idx is reachable from _head[tid].

            Debug-only: used in assertion in squash_to().  O(depth) walk,
            acceptable for debug assertion.
            """
            if s._head[tid] == s.INVALID:
                return False
            curr = s._head[tid]
            for _ in range(s._depth):
                if curr == idx:
                    return True
                if curr == s.INVALID:
                    break
                curr = s._next_ptr[curr]
            return False

        s._is_reachable = _is_reachable

        def _count_free_list_entries():
            """Count entries in the free list (debug/trace only)."""
            count = 0
            curr = s.free_head
            for _ in range(s._depth):
                if curr == s.INVALID:
                    break
                count += 1
                curr = s._next_ptr[curr]
            return count

        s._count_free_list_entries = _count_free_list_entries

        # ------------------------------------------------------------------
        # CalleeIfcCL interfaces — Read (combinational)
        # ------------------------------------------------------------------

        def get_oldest_method(tid):
            """Read the oldest entry for thread tid (O(1) single SRAM read).

            Spec reference: Section 2.2.2 get_oldest(tid)
            Returns entry data, or None if empty.
            """
            if s._head[tid] == s.INVALID:
                return None
            return s.data[s._head[tid]]

        s.get_oldest = CalleeIfcCL(method=get_oldest_method)

        def get_by_index_method(idx):
            """Read entry at index (O(1) direct access).

            Spec reference: Section 2.2.2 get_by_index(idx)
            """
            return s.data[idx]

        s.get_by_index = CalleeIfcCL(method=get_by_index_method)

        def is_full_method():
            """Check if SRAM is at capacity (global, including reserved)."""
            return s._find_free() == s.INVALID

        s.is_full = CalleeIfcCL(method=is_full_method)

        def is_empty_method(tid):
            """Check if SRAM is empty for a given thread."""
            return s._head[tid] == s.INVALID

        s.is_empty = CalleeIfcCL(method=is_empty_method)

        def head_method(tid):
            """Return head index for thread tid."""
            return s._head[tid]

        s.head = CalleeIfcCL(method=head_method)

        def next_ptr_method(idx):
            """Return _next_ptr at index."""
            return s._next_ptr[idx]

        s.next_ptr = CalleeIfcCL(method=next_ptr_method)

        def tail_method(tid):
            """Return tail index for thread tid."""
            return s._tail[tid]

        s.tail = CalleeIfcCL(method=tail_method)

        def depth_method():
            """Return depth."""
            return s._depth

        s.depth = CalleeIfcCL(method=depth_method)

        def count_method(tid):
            """Return count for thread tid (FTQ mode only).

            Includes pending allocations that haven't been committed yet
            (1-cycle pipeline delay in deferred allocation model).

            Assertion: only available when support_squash_at_idx=False.
            """
            assert not s.support_squash_at_idx, (
                "count[] is not available when support_squash_at_idx=True "
                "(BPU mode). Use count_entries() for debug/trace."
            )
            # Include pending allocs (not yet committed by @update_ff)
            pending = 0
            for i in range(s._pa_count):
                if s._pa_tid[i] == tid:
                    pending += 1
            return s._count[tid] + pending

        s.count = CalleeIfcCL(method=count_method)

        def count_entries_method(tid):
            """Count entries for thread tid by walking the linked list.

            O(N) walk — debug/trace only.
            """
            cnt = 0
            curr = s._head[tid]
            for _ in range(s._depth):
                if curr == s.INVALID:
                    break
                cnt += 1
                curr = s._next_ptr[curr]
            return cnt

        s.count_entries = CalleeIfcCL(method=count_entries_method)

        # ------------------------------------------------------------------
        # CalleeIfcCL interfaces — Write (buffered for @update_ff)
        # ------------------------------------------------------------------

        def alloc_method(tid, data=None):
            """Reserve a free entry for thread tid's linked list.

            Spec reference: Frontend Block Spec Section 2.2.2 alloc(tid)
            Returns the index (bb_idx).

            CL discipline: This method only reserves the index and buffers
            the allocation. The actual SRAM write happens in @update_ff
            (auto-commit).

            Raises RuntimeError if no free entry available or buffer full.
            """
            free_idx = s._find_free()
            if free_idx == s.INVALID:
                raise RuntimeError(
                    f"StorageManager: no free entries (depth={s._depth})"
                )
            assert s._pa_count < s._max_allocs, (
                f"StorageManager: alloc buffer full "
                f"(max_allocs_per_cycle={s._max_allocs})"
            )

            s._add_reserved(free_idx)
            slot = s._pa_count
            s._pa_tid[slot] = tid
            s._pa_idx[slot] = free_idx
            s._pa_data[slot] = data
            s._pa_count += 1
            return free_idx

        def alloc_rdy():
            return s._find_free() != s.INVALID

        s.alloc = CalleeIfcCL(method=alloc_method, rdy=alloc_rdy)

        def insert_after_method(tid, anchor_idx, data=None):
            """Reserve a free entry and insert it after anchor_idx.

            Algorithm (linked-list insertion):
              1. Read _next_ptr[anchor_idx] -> NEXT
              2. Allocate new free entry NEW
              3. Link: _next_ptr[NEW] = NEXT, _next_ptr[anchor_idx] = NEW
              4. If anchor_idx was tail, update _tail[tid] = NEW

            If anchor_idx is INVALID, inserts at the head of the list.

            Only available when support_squash_at_idx=True (BPU mode).

            CL discipline: Same as alloc() — only reserves and buffers.
            @update_ff auto-commits.

            Returns the index of the newly inserted entry.
            Raises RuntimeError if no free entry available or buffer full.
            """
            assert s.support_squash_at_idx, (
                "insert_after is only available when support_squash_at_idx=True"
            )
            free_idx = s._find_free()
            if free_idx == s.INVALID:
                raise RuntimeError(
                    f"StorageManager: no free entries (depth={s._depth})"
                )
            assert s._pi_count < s._max_inserts, (
                f"StorageManager: insert buffer full "
                f"(max_inserts_per_cycle={s._max_inserts})"
            )

            s._add_reserved(free_idx)
            slot = s._pi_count
            s._pi_tid[slot] = tid
            s._pi_anchor[slot] = anchor_idx
            s._pi_idx[slot] = free_idx
            s._pi_data[slot] = data
            s._pi_count += 1
            return free_idx

        def insert_after_rdy():
            return s.support_squash_at_idx and s._find_free() != s.INVALID

        s.insert_after = CalleeIfcCL(
            method=insert_after_method, rdy=insert_after_rdy
        )

        def release_head_method(tid):
            """Release the oldest entry (commit side).

            Spec reference: Section 2.2.2 release_head(tid)
            Must be called from @update_ff.
            """
            if s._head[tid] == s.INVALID:
                return
            old = s._head[tid]
            s._head[tid] = s._next_ptr[old]
            # Push to free list head, O(1)
            s._next_ptr[old] = s.free_head
            s.free_head = old
            s.data[old] = s.entry_factory()
            if s._head[tid] == s.INVALID:
                s._tail[tid] = s.INVALID
            # Update count (FTQ mode)
            if not s.support_squash_at_idx:
                s._count[tid] -= 1

        s.release_head = CalleeIfcCL(method=release_head_method)

        def squash_to_method(tid, anchor_idx):
            """Bulk squash: discard all entries younger than anchor_idx.

            Spec reference: Frontend Block Spec Section 2.2.2 squash_to(tid, bb_idx)
            O(1) for prediction restart: tail pointer update.
            Freed chain is appended to free list head in O(1).

            Only available when support_squash_at_idx=True (BPU mode).

            Caller MUST ensure anchor_idx is reachable from _head[tid].
            Debug assertion validates this in simulation.

            Must be called from @update_ff.
            """
            assert s.support_squash_at_idx, (
                "squash_to is only available when support_squash_at_idx=True"
            )
            if s._head[tid] == s.INVALID or anchor_idx == s.INVALID:
                return

            # Debug assertion: anchor_idx must be reachable from _head[tid]
            assert s._is_reachable(tid, anchor_idx), (
                f"squash_to: anchor_idx={anchor_idx} not reachable from "
                f"_head[{tid}]={s._head[tid]}"
            )

            # Save the chain to free before breaking the link
            saved_next = s._next_ptr[anchor_idx]
            if saved_next == s.INVALID:
                return  # Nothing to free (anchor is already the tail)

            old_tail = s._tail[tid]

            # O(1) tail update: anchor becomes new tail
            s._tail[tid] = anchor_idx
            s._next_ptr[anchor_idx] = s.INVALID

            # O(1) free list append: link freed chain to free list head
            s._next_ptr[old_tail] = s.free_head
            s.free_head = saved_next

        s.squash_to = CalleeIfcCL(method=squash_to_method)

        def reset_method(tid=None):
            """Full reset of entries.

            If tid is None, reset all threads.
            Spec reference: Frontend Block Spec Section 2.2.2 reset(tid)
            Must be called from @update_ff.
            """
            tids = range(s._num_threads) if tid is None else [tid]
            for t in tids:
                # Walk from head and push each entry to free list head
                curr = s._head[t]
                for _ in range(s._depth):
                    if curr == s.INVALID:
                        break
                    next_curr = s._next_ptr[curr]
                    s._next_ptr[curr] = s.free_head
                    s.free_head = curr
                    s.data[curr] = s.entry_factory()
                    curr = next_curr
                s._head[t] = s.INVALID
                s._tail[t] = s.INVALID
                if not s.support_squash_at_idx:
                    s._count[t] = 0

            # Clear pending allocations, insertions, and reservations
            for i in range(s._pa_count):
                s._pa_idx[i] = s.INVALID
                s._pa_data[i] = None
            s._pa_count = 0
            for i in range(s._pi_count):
                s._pi_anchor[i] = s.INVALID
                s._pi_idx[i] = s.INVALID
                s._pi_data[i] = None
            s._pi_count = 0
            for i in range(s._reserved_count):
                s._reserved_idx[i] = s.INVALID
            s._reserved_count = 0

        s.reset_storage = CalleeIfcCL(method=reset_method)

        def write_entry_method(idx, data):
            """Write entry data at index (post-allocation field update).

            Direct combinational write to data[idx].  Replaces direct
            s._sm.entries[idx].field = value access patterns.
            """
            s.data[idx] = data

        s.write_entry = CalleeIfcCL(method=write_entry_method)

        # ------------------------------------------------------------------
        # FTQ-specific CalleeIfcCL interfaces
        # (available when support_squash_at_idx=False)
        # ------------------------------------------------------------------

        def push_back_method(tid):
            """Allocate a slot, link it to tid's tail, return the index.

            FTQ mode: increments count[tid].
            Like alloc() but without data (caller writes via write_entry).

            Returns INVALID if no free slot or buffer full.
            """
            free_idx = s._find_free()
            if free_idx == s.INVALID:
                return s.INVALID
            if s._pa_count >= s._max_allocs:
                return s.INVALID

            s._add_reserved(free_idx)
            slot = s._pa_count
            s._pa_tid[slot] = tid
            s._pa_idx[slot] = free_idx
            s._pa_data[slot] = None
            s._pa_count += 1
            return free_idx

        def push_back_rdy():
            return s._find_free() != s.INVALID

        s.push_back = CalleeIfcCL(method=push_back_method, rdy=push_back_rdy)

        def pop_front_method(tid):
            """Remove and return head entry for tid. Returns None if empty.

            FTQ mode: decrements count[tid].
            Must be called from @update_ff.
            """
            if s._head[tid] == s.INVALID:
                return None
            idx = s._head[tid]
            entry = s.data[idx]
            s._head[tid] = s._next_ptr[idx]
            if s._head[tid] == s.INVALID:
                s._tail[tid] = s.INVALID
            # Push to free list
            s._next_ptr[idx] = s.free_head
            s.free_head = idx
            s.data[idx] = s.entry_factory()
            if not s.support_squash_at_idx:
                s._count[tid] -= 1
            return entry

        s.pop_front = CalleeIfcCL(method=pop_front_method)

        def peek_front_method(tid):
            """Return head entry for tid without removing. Returns None if empty."""
            if s._head[tid] == s.INVALID:
                return None
            return s.data[s._head[tid]]

        s.peek_front = CalleeIfcCL(method=peek_front_method)

        def clear_method(tid):
            """Free all entries for tid, reset head/tail/count.

            Bounded by depth (compile-time constant) for RTL convertibility.
            Must be called from @update_ff.
            Also clears pending allocs for this tid (same-cycle insert).
            """
            idx = s._head[tid]
            for _ in range(s._depth):
                if idx == s.INVALID:
                    break
                next_idx = s._next_ptr[idx]
                s._next_ptr[idx] = s.free_head
                s.free_head = idx
                s.data[idx] = s.entry_factory()
                idx = next_idx
            s._head[tid] = s.INVALID
            s._tail[tid] = s.INVALID
            if not s.support_squash_at_idx:
                s._count[tid] = 0
            # Clear pending allocs for this tid (same-cycle insert)
            # Compact: shift non-matching entries down
            new_count = 0
            for i in range(s._pa_count):
                if s._pa_tid[i] != tid:
                    if new_count != i:
                        s._pa_tid[new_count] = s._pa_tid[i]
                        s._pa_idx[new_count] = s._pa_idx[i]
                        s._pa_data[new_count] = s._pa_data[i]
                    new_count += 1
            # Clear vacated slots
            for i in range(new_count, s._pa_count):
                s._pa_idx[i] = s.INVALID
                s._pa_data[i] = None
            s._pa_count = new_count

        s.clear = CalleeIfcCL(method=clear_method)

        def find_oldest_bpu_anchor_method(tid):
            """Return head entry's bb_idx (O(1) lookup).

            Non-branch entries inherit the most recent branch entry's bb_idx,
            so head entry's bb_idx is always the oldest anchor.
            Returns INVALID (-1) if FTQ is empty.
            """
            if s._head[tid] == s.INVALID:
                return s.INVALID
            entry = s.data[s._head[tid]]
            return entry.bb_idx

        s.find_oldest_bpu_anchor = CalleeIfcCL(
            method=find_oldest_bpu_anchor_method
        )

        # ------------------------------------------------------------------
        # @update_ff — auto-commit pending allocations
        # ------------------------------------------------------------------

        @update_ff
        def up_storage_manager():
            if s.reset:
                # Reset all state — every variable gets an explicit reset value
                for i in range(s._depth):
                    s.data[i] = s.entry_factory()
                    s._next_ptr[i] = (
                        (i + 1) if i < s._depth - 1 else s.INVALID
                    )
                s.free_head = 0
                for tid in range(s._num_threads):
                    s._head[tid] = s.INVALID
                    s._tail[tid] = s.INVALID
                    s._count[tid] = 0
                for i in range(s._max_allocs):
                    s._pa_tid[i] = 0
                    s._pa_idx[i] = s.INVALID
                    s._pa_data[i] = None
                s._pa_count = 0
                for i in range(s._max_inserts):
                    s._pi_tid[i] = 0
                    s._pi_anchor[i] = s.INVALID
                    s._pi_idx[i] = s.INVALID
                    s._pi_data[i] = None
                s._pi_count = 0
                for i in range(s._max_allocs + s._max_inserts):
                    s._reserved_idx[i] = s.INVALID
                s._reserved_count = 0
            else:
                # Auto-commit pending allocations to SRAM
                s._commit_pending_allocs()

        s.up_storage_manager = up_storage_manager


# Backward-compatible alias
StorageManager = StorageManagerCL
