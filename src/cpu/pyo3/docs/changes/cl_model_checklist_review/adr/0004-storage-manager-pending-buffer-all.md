# ADR 0004: StorageManager Pending-Buffer-All Pattern

## Status: Implemented

This ADR was implemented in the CL model refactoring session. See `pending_tasks_and_design_choices.md` for implementation details.

## Implementation Summary

### New Pending Buffers Added

- `_ps_tid[]`, `_ps_anchor[]`, `_ps_count` — pending squash_to operations
- `_pr_tid[]`, `_pr_count` — pending release_head operations
- `_pp_tid[]`, `_pp_count` — pending pop_front operations
- `_pc_count` — pending clear operations
- `_prst_count` — pending reset operations

### @update_ff Processing Order

StorageManager's `@update_ff` processes pending operations in this order:

1. **Cancel allocs for squashed threads**: Scan `_pa_tid[]` and `_pi_tid[]` for entries matching threads in `_ps_tid[]`. Clear those entries (remove reservations, clear buffer slots).
2. **Commit remaining allocs**: Execute `_commit_pending_allocs()` for remaining (non-cancelled) pending allocs and inserts.
3. **Execute squashes**: Process `_ps_*` entries by executing `squash_to()` logic.
4. **Execute releases**: Process `_pr_*` entries (release_head).
5. **Execute pops**: Process `_pp_*` entries (pop_front).
6. **Execute clears**: Process `_pc_*` entries (clear).
7. **Execute resets**: Process `_prst_*` entries (reset).

### Host Changes

- Removed `_commit_pending_allocs()` calls from 7 host files
- Host `@update_ff` no longer calls `squash_to()`, `release_head()`, `pop_front()`, `clear()`, `reset()` explicitly
- All operations buffered through CalleeIfcCL methods

### Key Invariant

No same-cycle read-after-write: all reads (`get_by_index`, `peek_front`) access data committed in previous cycles.

## Context

StorageManagerCL's CalleeIfcCL methods use two different patterns:

1. **Pending buffer pattern** (for `alloc`, `insert_after`, `push_back`): These methods only reserve an index and buffer data in `_pa_*`/`_pi_*` arrays. The actual SRAM write and linked list update happen in `_commit_pending_allocs()` within `@update_ff`.

2. **Direct mutation pattern** (for `squash_to`, `release_head`, `pop_front`, `clear`, `reset`): These methods directly mutate persistent state (`free_head`, `data[]`, `_head[]`, `_tail[]`, `_next_ptr[]`). They are documented as "MUST be called from @update_ff."

This inconsistency creates a problem: when `alloc()` and `squash_to()` arrive in the same cycle, the host's `@update_ff` must call `_commit_pending_allocs()` BEFORE `squash_to()` to avoid creating orphan entries. This requires the host to know about StorageManager's internal ordering, which breaks encapsulation.

The root cause is that `@update_ff` execution order between components is undefined in PyMTL3. A child's `@update_ff` may run before or after the parent's `@update_ff`. Therefore, the host cannot rely on StorageManager's `@update_ff` to commit allocs before the host processes squashes.

## Key Insight: No Same-Cycle Read-After-Write

After analysis, we confirmed that **no host component needs to read StorageManager SRAM data in the same cycle it was written**:

- `get_by_index(bb_idx)` in RASCL/TAGECL reads OLDER checkpoints (committed in previous cycles), not the one just allocated
- `peek_front()` in FTQCL reads entries committed in previous cycles
- The host's `@update_ff` processes pending operations and reads SRAM for the NEXT cycle's combinational phase

This means StorageManager's `@update_ff` can handle ALL pending operations (commit allocs, execute squashes) without any ordering dependency on host `@update_ff` blocks.

## Decision

Convert ALL CalleeIfcCL methods to the pending buffer pattern:

### New Pending Buffers

Add `_ps_*` (pending squash) arrays to StorageManagerCL:

```
s._ps_tid = [0] * max_squashes_per_cycle     # thread ID for each pending squash
s._ps_anchor = [INVALID] * max_squashes_per_cycle  # anchor index for each pending squash
s._ps_count = 0                                # number of pending squashes
```

Similarly for `release_head`, `pop_front`, `clear`, `reset` — all become pending buffer methods.

### StorageManager @update_ff Processing Order

StorageManager's `@update_ff` processes pending operations in this order:

1. **Cancel allocs for squashed threads**: Scan `_pa_tid[]` and `_pi_tid[]` for entries matching threads in `_ps_tid[]`. Clear those entries (remove reservations, clear buffer slots). The entry was never removed from the free list (only reserved), so it naturally remains available.

2. **Commit remaining allocs**: Execute `_commit_pending_allocs()` for remaining (non-cancelled) pending allocs and inserts.

3. **Execute squashes**: Process `_ps_*` entries by executing `squash_to()` logic.

4. **Execute other mutations**: Process `release_head`, `pop_front`, `clear`, `reset` in order.

### Host @update_ff Changes

Host components no longer call `_commit_pending_allocs()`, `squash_to()`, `release_head()`, etc. explicitly. All operations are buffered through CalleeIfcCL methods and processed by StorageManager's `@update_ff`.

Host `@update_ff` blocks only:
1. Read SRAM via combinational interfaces (`get_by_index`, `peek_front`, etc.) — reads committed state from previous cycle
2. Call CalleeIfcCL methods to buffer new requests for the next cycle

### Bounds

Each pending buffer has a fixed maximum size:
- `max_allocs_per_cycle` (default 1): max alloc/push_back calls per cycle
- `max_inserts_per_cycle` (default 1): max insert_after calls per cycle
- `max_squashes_per_cycle` (default 1): max squash_to calls per cycle
- `max_releases_per_cycle` (default 1): max release_head calls per cycle

Assertions guard against buffer overflow (protocol violation by caller).

## Consequences

### Positive

- **Consistent CL discipline**: ALL CalleeIfcCL methods only buffer to pending state; `@update_ff` updates persistent state
- **No ordering dependency**: StorageManager's `@update_ff` handles everything; host `@update_ff` doesn't need to know internal ordering
- **No explicit `_commit_pending_allocs()` calls**: Host components are simpler
- **Cancel-on-squash is natural**: Same-cycle alloc + squash: alloc is cancelled before commit, no orphan entries

### Negative

- More pending buffer arrays (`_ps_*`, `_pr_*`, etc.)
- StorageManager's `@update_ff` becomes more complex (must process multiple operation types in order)
- All mutation operations gain 1 cycle of latency (buffered this cycle, executed next cycle)

### Risks

- The `@update_ff` processing order (cancel → commit → squash → release) must be carefully maintained. Any reordering could create inconsistencies.
- The "no same-cycle read-after-write" invariant must be maintained. If a future host component needs same-cycle read, this design breaks.
