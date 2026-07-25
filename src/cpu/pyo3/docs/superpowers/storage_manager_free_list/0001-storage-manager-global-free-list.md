# ADR-0001: StorageManager Global Free List (Eliminate Background FSM)

The original Frontend Block Spec specified a background FSM for `squash_to()` that walks freed entries over multiple cycles to clear `valid` bits. During CL modeling, we determined this FSM is unnecessary: the `next_ptr` array serves dual purpose as both per-thread linked-list pointer and free-list link pointer, so freed entries can be appended to a global free list in O(1) without any background walk.

## Context

The StorageManager manages fixed-depth SRAM pools for FTQ, hist_buf, and predictor checkpoints using singly-linked lists. The original spec (Section 2.2.2) described `squash_to()` as:

```
1. saved_next = next[bb_idx]         // O(1) tail update
2. tail[tid] = bb_idx
3. next[bb_idx] = INVALID
4. count[tid] -= freed_count
5. // Background FSM (multi-cycle):
   curr = saved_next
   while curr != INVALID:
       valid[curr] = 0
       curr = next[curr]
```

In the CL model, step 5 was implemented as an immediate O(N) loop rather than a multi-cycle FSM, since the CL model abstracts timing.

The key insight: the freed chain (from `saved_next` to old tail) is already a valid linked list via the existing `next_ptr` links. There is no need to walk it — the chain can be appended to a global free list head in O(1).

## Decision

Replace the per-entry `valid[N]` array and background FSM with a **global free list**:

- `free_head`: head of free list (INVALID if empty)
- `free_tail`: tail of free list (INVALID if empty)
- `next_ptr` serves as both per-thread link (when entry is allocated) and free-list link (when entry is free)

### Operations

| Operation | Before | After |
|-----------|--------|-------|
| `alloc(tid)` | Priority encoder scan O(N) | Pop from `free_head` O(1) |
| `release_head(tid)` | Set `valid[old]=0` | Push entry to `free_head` O(1) |
| `squash_to(tid, bb_idx)` | O(1) tail update + O(N) valid clear | O(1) tail update + O(1) chain append to `free_head` |
| `is_full()` | `sum(count) + pending >= depth` | `free_head == INVALID` |
| `is_empty(tid)` | `count[tid] == 0` | `head[tid] == INVALID` |

### Invariants

- `head[tid] == INVALID` iff thread tid has zero entries (previously: `count[tid] == 0`)
- `free_head == INVALID` iff all entries are allocated (previously: `is_full()` based on `sum(count)`)
- An entry is either in exactly one per-thread linked list (reachable from `head[tid]`) or in the free list (reachable from `free_head`), never both
- `next_ptr` links are always valid for traversal within whichever list the entry belongs to

### Removed Fields

- `valid[N]` — ownership determined by list membership
- `count[tid]` — replaced by `head[tid] == INVALID` for empty check; `free_head == INVALID` for full check

### FTQ Per-Thread Quota

FTQ's `is_full(tid)` (per-thread quota check) is replaced with global `free_head == INVALID`. Per-thread soft quota (spec Section 2.2.4) is an RTL optimization note, not modeled in CL.

## Rationale

1. **`next_ptr` already links everything** — the freed chain from `squash_to()` is a valid linked list suitable for free list consumption. No walk needed.

2. **O(1) all operations** — alloc, release_head, and squash_to are all O(1) pointer updates. No priority encoder, no O(N) loop, no background FSM.

3. **No background FSM complexity** — no state machine, no multi-cycle cleanup, no timing edge cases.

4. **Simpler CL model** — fewer state variables, no `valid`/`count` arrays to maintain.

5. **Equal RTL cost** — the global free list head/tail registers cost the same as the `valid` array's write logic. The `next` SRAM already exists.

## Considered Options

- **Background FSM (original spec)**: multi-cycle valid-bit clearing. More complex, adds FSM state registers, and provides no benefit over the free list approach since `next_ptr` links are already valid for free list reuse.

- **Combined valid+free list** (rejected): keeping `valid` alongside the free list as debug-only cross-check. The invariant "entry is in exactly one list" is self-policing by the operations — no separate `valid` bit needed.

## Consequences

- `FTQCL.StorageManager` (ftq_cl.py) should also be updated to use this global free list pattern for consistency, though it currently uses a per-structure free list.
- The `_is_reachable()` method is replaced with a debug assertion in the caller (BPredUnitCL guarantees `bb_idx` validity before calling `squash_to()`).
- Debug tracing (`line_trace()`) that previously read `count[tid]` must walk the linked list to compute entry count — acceptable since tracing is not on the timing-critical path.
- The `valid[i] == 1 iff entry i is reachable` invariant is replaced by: entry i is in exactly one list (free list or a thread list).
