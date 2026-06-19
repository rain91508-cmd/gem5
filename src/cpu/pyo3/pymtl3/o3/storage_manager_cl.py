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

Design decision: see docs/adr/0004-storage-manager-pending-buffer-all.md.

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
max_squashes_per_cycle : int
    Maximum number of squash_to calls per cycle (fixed buffer size).
    Default 1.  Only relevant when support_squash_at_idx=True.
max_releases_per_cycle : int
    Maximum number of release_head calls per cycle (fixed buffer size).
    Default 1.
max_pops_per_cycle : int
    Maximum number of pop_front calls per cycle (fixed buffer size).
    Default 1.  Only relevant when support_squash_at_idx=False.
max_clears_per_cycle : int
    Maximum number of clear calls per cycle (fixed buffer size).
    Default 1.  Only relevant when support_squash_at_idx=False.
max_resets_per_cycle : int
    Maximum number of reset calls per cycle (fixed buffer size).
    Default 1.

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

Write (buffered for @update_ff — all operations go through pending buffers):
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
  - ALL CalleeIfcCL methods only buffer requests to pending variables.
    They NEVER modify persistent state (free_head, data[], _head[], _tail[],
    _next_ptr[], _count[]).
  - The @update_ff block processes all pending operations in order:
    cancel allocs for squashed threads -> commit remaining allocs ->
    execute squashes -> execute release_heads -> execute pop_fronts ->
    execute clears -> execute resets.
  - Host components do NOT call _commit_pending_allocs() or any other
    internal processing method. All operations are auto-committed by
    StorageManager's own @update_ff.
  - write_entry() is a direct combinational write to data[idx].
"""

from pymtl3 import *


class StorageManagerCL(Component):
    """Fixed-depth linked-list SRAM manager with per-thread head/tail pointers.

    Spec reference: Frontend Block Spec Section 2.2.1, 2.2.2

    CL state-update discipline:
        ALL CalleeIfcCL methods only buffer requests to pending variables.
        The @update_ff block processes all pending operations in order.
        Host components do NOT call _commit_pending_allocs().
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
        max_squashes_per_cycle=1,
        max_releases_per_cycle=1,
        max_pops_per_cycle=1,
        max_clears_per_cycle=1,
        max_resets_per_cycle=1,
    ):
        if depth & (depth - 1) != 0:
            raise ValueError(
                f"StorageManager depth must be a power of 2, got {depth}"
            )
        if entry_factory is None:
            entry_factory = lambda: {}
        if not support_squash_at_idx:
            max_inserts_per_cycle = 0
            max_squashes_per_cycle = 0

        s._depth = depth
        s._num_threads = num_threads
        s.entry_factory = entry_factory
        s.support_squash_at_idx = support_squash_at_idx
        s._max_allocs = max_allocs_per_cycle
        s._max_inserts = max_inserts_per_cycle
        s._max_squashes = max_squashes_per_cycle
        s._max_releases = max_releases_per_cycle
        s._max_pops = max_pops_per_cycle
        s._max_clears = max_clears_per_cycle
        s._max_resets = max_resets_per_cycle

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

        # --- Pending squash buffer (BPU mode) ---
        s._ps_tid = [0] * max_squashes_per_cycle
        s._ps_anchor = [s.INVALID] * max_squashes_per_cycle
        s._ps_count = 0

        # --- Pending release_head buffer ---
        s._pr_tid = [0] * max_releases_per_cycle
        s._pr_count = 0

        # --- Pending pop_front buffer (FTQ mode) ---
        s._pp_tid = [0] * max_pops_per_cycle
        s._pp_result = [None] * max_pops_per_cycle
        s._pp_count = 0

        # --- Pending clear buffer (FTQ mode) ---
        s._pc_tid = [0] * max_clears_per_cycle
        s._pc_count = 0

        # --- Pending reset buffer ---
        # None = reset all, otherwise tid
        s._prst_tid = [None] * max_resets_per_cycle
        s._prst_count = 0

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
        # Internal: process pending operations (called from @update_ff)
        # ------------------------------------------------------------------

        def _process_pending():
            """Process all pending operations in order.

            Order: cancel allocs for squashed threads -> commit remaining
            allocs -> execute squashes -> execute release_heads ->
            execute pop_fronts -> execute clears -> execute resets.
            """
            # --- Step 0: Cancel allocs/inserts for squashed threads ---
            for si in range(s._ps_count):
                squashed_tid = s._ps_tid[si]
                # Cancel pending allocs for this thread
                new_pa_count = 0
                for ai in range(s._pa_count):
                    if s._pa_tid[ai] == squashed_tid:
                        # Remove reservation for this alloc
                        reserved_idx = s._pa_idx[ai]
                        for ri in range(s._reserved_count):
                            if s._reserved_idx[ri] == reserved_idx:
                                s._reserved_idx[ri] = s.INVALID
                                break
                        # Clear the pending alloc slot
                        s._pa_idx[ai] = s.INVALID
                        s._pa_data[ai] = None
                    else:
                        if new_pa_count != ai:
                            s._pa_tid[new_pa_count] = s._pa_tid[ai]
                            s._pa_idx[new_pa_count] = s._pa_idx[ai]
                            s._pa_data[new_pa_count] = s._pa_data[ai]
                        new_pa_count += 1
                s._pa_count = new_pa_count

                # Cancel pending inserts for this thread
                new_pi_count = 0
                for ii in range(s._pi_count):
                    if s._pi_tid[ii] == squashed_tid:
                        reserved_idx = s._pi_idx[ii]
                        for ri in range(s._reserved_count):
                            if s._reserved_idx[ri] == reserved_idx:
                                s._reserved_idx[ri] = s.INVALID
                                break
                        s._pi_anchor[ii] = s.INVALID
                        s._pi_idx[ii] = s.INVALID
                        s._pi_data[ii] = None
                    else:
                        if new_pi_count != ii:
                            s._pi_tid[new_pi_count] = s._pi_tid[ii]
                            s._pi_anchor[new_pi_count] = s._pi_anchor[ii]
                            s._pi_idx[new_pi_count] = s._pi_idx[ii]
                            s._pi_data[new_pi_count] = s._pi_data[ii]
                        new_pi_count += 1
                s._pi_count = new_pi_count

            # --- Step 1: Commit pending allocs (append at tail) ---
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

            # --- Step 2: Commit pending inserts (splice at anchor_idx) ---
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

            # Clear pending inserts
            for i in range(s._pi_count):
                s._pi_anchor[i] = s.INVALID
                s._pi_idx[i] = s.INVALID
                s._pi_data[i] = None
            s._pi_count = 0

            # Clear reserved set (all pending ops have been processed)
            for i in range(s._reserved_count):
                s._reserved_idx[i] = s.INVALID
            s._reserved_count = 0

            # --- Step 3: Execute pending squashes ---
            for i in range(s._ps_count):
                tid = s._ps_tid[i]
                anchor_idx = s._ps_anchor[i]

                if s._head[tid] == s.INVALID or anchor_idx == s.INVALID:
                    continue

                # Debug assertion: anchor_idx must be reachable from _head[tid]
                assert s._is_reachable(tid, anchor_idx), (
                    f"squash_to: anchor_idx={anchor_idx} not reachable from "
                    f"_head[{tid}]={s._head[tid]}"
                )

                saved_next = s._next_ptr[anchor_idx]
                if saved_next == s.INVALID:
                    continue  # Nothing to free (anchor is already the tail)

                old_tail = s._tail[tid]

                # O(1) tail update: anchor becomes new tail
                s._tail[tid] = anchor_idx
                s._next_ptr[anchor_idx] = s.INVALID

                # O(1) free list append: link freed chain to free list head
                s._next_ptr[old_tail] = s.free_head
                s.free_head = saved_next

            # Clear pending squashes
            for i in range(s._ps_count):
                s._ps_anchor[i] = s.INVALID
            s._ps_count = 0

            # --- Step 4: Execute pending release_heads ---
            for i in range(s._pr_count):
                tid = s._pr_tid[i]
                if s._head[tid] == s.INVALID:
                    continue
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

            # Clear pending release_heads
            s._pr_count = 0

            # --- Step 5: Execute pending pop_fronts ---
            for i in range(s._pp_count):
                tid = s._pp_tid[i]
                if s._head[tid] == s.INVALID:
                    s._pp_result[i] = None
                    continue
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
                s._pp_result[i] = entry

            # Clear pending pop_fronts
            for i in range(s._pp_count):
                s._pp_tid[i] = 0
                s._pp_result[i] = None
            s._pp_count = 0

            # --- Step 6: Execute pending clears ---
            for i in range(s._pc_count):
                tid = s._pc_tid[i]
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

            # Clear pending clears
            s._pc_count = 0

            # --- Step 7: Execute pending resets ---
            for i in range(s._prst_count):
                tid = s._prst_tid[i]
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

            # Clear pending resets
            for i in range(s._prst_count):
                s._prst_tid[i] = None
            s._prst_count = 0

        s._process_pending = _process_pending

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

            Checks pending alloc/insert data first for same-cycle visibility,
            since data writes are deferred to @update_ff per CL discipline.
            Spec reference: Section 2.2.2 get_by_index(idx)
            """
            # Search pending allocs for a same-cycle write to this index
            for i in range(s._pa_count):
                if s._pa_idx[i] == idx and s._pa_data[i] is not None:
                    return s._pa_data[i]
            # Search pending inserts for a same-cycle write to this index
            for i in range(s._pi_count):
                if s._pi_idx[i] == idx and s._pi_data[i] is not None:
                    return s._pi_data[i]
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
            (auto-commit).  However, the data is written immediately to
            s.data[idx] so that combinational reads (same-cycle) see the
            correct payload.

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

            # NOTE: data write is deferred to _process_pending Step 1
            # (@update_ff), following CL discipline that persistent state
            # is only modified inside @update_ff blocks.
            # Same-cycle readers will see the old entry until the next cycle.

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
            """Buffer a release_head request for thread tid.

            Spec reference: Section 2.2.2 release_head(tid)
            Buffered for @update_ff processing.
            """
            assert s._pr_count < s._max_releases, (
                f"StorageManager: release_head buffer full "
                f"(max_releases_per_cycle={s._max_releases})"
            )
            s._pr_tid[s._pr_count] = tid
            s._pr_count += 1

        def release_head_rdy():
            return s._pr_count < s._max_releases

        s.release_head = CalleeIfcCL(
            method=release_head_method, rdy=release_head_rdy
        )

        def squash_to_method(tid, anchor_idx):
            """Buffer a squash_to request for thread tid.

            Spec reference: Frontend Block Spec Section 2.2.2 squash_to(tid, bb_idx)
            Buffered for @update_ff processing.

            Only available when support_squash_at_idx=True (BPU mode).
            """
            assert s.support_squash_at_idx, (
                "squash_to is only available when support_squash_at_idx=True"
            )
            assert s._ps_count < s._max_squashes, (
                f"StorageManager: squash buffer full "
                f"(max_squashes_per_cycle={s._max_squashes})"
            )
            s._ps_tid[s._ps_count] = tid
            s._ps_anchor[s._ps_count] = anchor_idx
            s._ps_count += 1

        def squash_to_rdy():
            return s.support_squash_at_idx and s._ps_count < s._max_squashes

        s.squash_to = CalleeIfcCL(
            method=squash_to_method, rdy=squash_to_rdy
        )

        def reset_method(tid=None):
            """Buffer a reset request.

            If tid is None, reset all threads.
            Spec reference: Frontend Block Spec Section 2.2.2 reset(tid)
            Buffered for @update_ff processing.
            """
            assert s._prst_count < s._max_resets, (
                f"StorageManager: reset buffer full "
                f"(max_resets_per_cycle={s._max_resets})"
            )
            s._prst_tid[s._prst_count] = tid
            s._prst_count += 1

        def reset_rdy():
            return s._prst_count < s._max_resets

        s.reset_storage = CalleeIfcCL(
            method=reset_method, rdy=reset_rdy
        )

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
            """Buffer a pop_front request for thread tid.

            FTQ mode: decrements count[tid].
            Buffered for @update_ff processing.
            Returns None (result available next cycle via _pp_result).
            """
            assert s._pp_count < s._max_pops, (
                f"StorageManager: pop buffer full "
                f"(max_pops_per_cycle={s._max_pops})"
            )
            s._pp_tid[s._pp_count] = tid
            s._pp_count += 1
            # Result will be available in _pp_result after @update_ff
            return None

        def pop_front_rdy():
            return s._pp_count < s._max_pops

        s.pop_front = CalleeIfcCL(
            method=pop_front_method, rdy=pop_front_rdy
        )

        def peek_front_method(tid):
            """Return head entry for tid without removing. Returns None if empty."""
            if s._head[tid] == s.INVALID:
                return None
            return s.data[s._head[tid]]

        s.peek_front = CalleeIfcCL(method=peek_front_method)

        def clear_method(tid):
            """Buffer a clear request for thread tid.

            FTQ mode: frees all entries for tid, resets head/tail/count.
            Buffered for @update_ff processing.
            """
            assert s._pc_count < s._max_clears, (
                f"StorageManager: clear buffer full "
                f"(max_clears_per_cycle={s._max_clears})"
            )
            s._pc_tid[s._pc_count] = tid
            s._pc_count += 1

        def clear_rdy():
            return s._pc_count < s._max_clears

        s.clear = CalleeIfcCL(
            method=clear_method, rdy=clear_rdy
        )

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
        # @update_ff — process all pending operations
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
                for i in range(s._max_squashes):
                    s._ps_anchor[i] = s.INVALID
                s._ps_count = 0
                s._pr_count = 0
                for i in range(s._max_pops):
                    s._pp_tid[i] = 0
                    s._pp_result[i] = None
                s._pp_count = 0
                s._pc_count = 0
                for i in range(s._max_resets):
                    s._prst_tid[i] = None
                s._prst_count = 0
            else:
                # Process all pending operations in order
                s._process_pending()

        s.up_storage_manager = up_storage_manager


# Backward-compatible alias
StorageManager = StorageManagerCL
