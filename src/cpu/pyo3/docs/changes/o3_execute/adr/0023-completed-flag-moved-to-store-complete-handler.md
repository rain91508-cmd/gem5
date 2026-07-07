# ADR 0023: Store `completed` Flag Moved to store_complete_handler

> **Status:** Accepted
> **Date:** 2026-07-07
> **Round:** 10
> **Resolves:** C7/C10 coupling — `completed` flag set at send time breaks split-store completion
> **Builds on:** ADR 0021 C7 (store retirement via batch-pop), C10 (split D-Cache access)

## Context

The SQ entry's `completed` flag is load-bearing for the `up_ff_store_complete` batch-pop (ADR 0021 C7): the batch-pop scans consecutive SQ head entries where `completed=1` and pops up to `WritebackWidth` per cycle.

The current implementation sets `completed=True` in `up_once_writeback_stores` at **send time** — immediately after issuing `dcache_store_pa_req` to the D-Cache. This is functionally harmless for aligned stores under TSO because the batch-pop is gated by `pending_store_complete` (the D-Cache acknowledgment must arrive before the pop runs).

However, for **split stores** (ADR 0021 C10), the store issues TWO `dcache_store_pa_req` calls (frag0 + frag1), and the store is only truly complete when BOTH D-Cache acknowledgments arrive. If `completed=True` is set at send time (after issuing both requests), the batch-pop would prematurely pop the SQ entry after only ONE fragment's `store_complete` fires — corrupting the store writeback for the other fragment.

The spec (SQStoreCL_SubBlock_Spec.md §3.11) explicitly says `store_complete_handler` should set `completed=True`, not the writeback engine.

## Decision

Move `completed=True` from `up_once_writeback_stores` (send time) to the `store_complete_handler` (D-Cache acknowledgment time).

### Aligned stores (single fragment)

```python
# store_complete_handler (called when D-Cache ack arrives):
entry["completed"] = True
entry["has_stale_translation"] = False  # C3: clear stale flag
```

### Split stores (two fragments)

```python
# store_complete_handler (called per fragment ack):
if entry["split"] is not None:
    if is_frag1:
        entry["split"]["frag1_done"] = True
        entry["split"]["frag1_in_flight"] = False
    else:
        entry["split"]["frag0_done"] = True
        entry["split"]["frag0_in_flight"] = False
    if entry["split"]["frag0_done"] and entry["split"]["frag1_done"]:
        entry["completed"] = True
        entry["has_stale_translation"] = False
else:
    entry["completed"] = True
    entry["has_stale_translation"] = False
```

### What stays at send time

- `committed = True` — set at send time (marks the store as written to D-Cache, for writeback engine bookkeeping)
- `fsm = "committed"` — set at send time
- `storeInFlight = True` — set at send time (TSO single-store-in-flight gate)
- `frag0_in_flight` / `frag1_in_flight` — set at send time for split stores (tracks which fragments are pending)

## Rationale

1. **Spec compliance** — the spec (SQStoreCL_SubBlock_Spec.md §3.11) explicitly assigns `completed=True` to `store_complete_handler`.
2. **Split-store correctness** — only the handler knows when BOTH fragments are acknowledged; the writeback engine cannot know this at send time.
3. **No behavior change for aligned stores** — under TSO, the batch-pop is gated by `pending_store_complete` regardless of when `completed` is set. Moving `completed` to the handler doesn't change the pop timing for aligned stores.
4. **Clearer semantics** — `completed` means "D-Cache has acknowledged the write," not "D-Cache request has been issued." This matches the gem5 `_status = StoreComplete` semantics.

## Alternatives Considered

1. **Dual-path (aligned vs split)** — keep `completed=True` at send time for aligned stores, add separate split-store tracking. Rejected because it creates two completion semantics and is error-prone at the batch-pop boundary.

2. **Keep send-time `completed`, add split-store gating** — keep `completed=True` at send time but gate the batch-pop with a separate `both_fragments_done` flag for split stores. Rejected because it duplicates the completion signal and creates a race between `completed` and `both_fragments_done`.

## Consequences

- `up_once_writeback_stores` no longer sets `completed=True` (only `committed`, `fsm`, `storeInFlight`, and split-in-flight flags).
- `store_complete_handler` (triggered by `store_complete(tid, sq_idx, is_frag1)`) sets `completed=True` for aligned stores, or tracks frag0_done/frag1_done and sets `completed=True` only when both arrive for split stores.
- The `has_stale_translation` flag is also cleared in `store_complete_handler` (C3 requirement: clear on D-Cache response).
- ADR 0021 C7's `up_ff_store_complete` batch-pop logic is unchanged — it still scans consecutive `completed=1` entries from the SQ head.
