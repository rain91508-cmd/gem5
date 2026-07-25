# ADR 0029: FENCE Tracks via LQ/SQ Entries Instead of Separate Barrier SN Sets

> **Status:** Accepted
> **Date:** 2026-07-10
> **Supersedes:** ADR 0020 Decision 4 ("FENCE does NOT allocate an LQ/SQ entry")
> **Related:** [ADR 0020 (LSQ owns re-execution)](0020-lsq-owns-re-execution.md), [ADR 0024 (LSQ gap resolution)](0024-lsq-gap-report-resolution-decisions.md)

## Context

ADR 0020 Decision 4 states: "FENCE does NOT allocate an LQ/SQ entry. LSQ holds `loadBarrierSNs`/`storeBarrierSNs` CAMs (moved from MDU)." This design was inherited from gem5's O3 CPU, where FENCE instructions are dispatched as generic IQ entries — neither `isLoad()` nor `isStore()` — and thus never reach `ldstQueue.insertLoad()`/`ldstQueue.insertStore()`. The barrier effect is enforced at commit time via `isFullMemBarrier()` stalling.

However, gem5's **MinorCPU** (in-order model) does route FENCE through the LSQ via `lsq.issuedMemBarrierInst()`/`lsq.completeMemBarrierInst()`. The separate-CAM approach is a gem5 O3 implementation artifact, not a hardware requirement.

The current CL implementation uses Python `set()` objects for `state_loadBarrierSNs`/`state_storeBarrierSNs`, which:
1. Contradicts the CL checker's requirement for pre-allocated arrays (R_FV12)
2. Uses dynamic `.add()`/`.discard()` which are flagged by R24
3. Requires iteration via `for sn in set` rather than `for i in range(N)` (R23)
4. Adds separate storage and lifecycle management unrelated to LQ/SQ entries

FENCE instructions are rare (<0.1% of dynamic instruction mix), making the slot-consumption cost negligible.

## Decision

**FENCE instructions allocate dummy LQ/SQ entries with `is_fence_load`/`is_fence_store` flags, eliminating the separate `state_loadBarrierSNs`/`state_storeBarrierSNs` sets.**

### Entry allocation (2026-07-10 grilling refinement)

A full FENCE (`fence rw,rw`) with BOTH load-barrier AND store-barrier semantics allocates **TWO entries**: one in LQ (`is_fence_load=True`) and one in SQ (`is_fence_store=True`), both sharing the same seqnum. A load-only FENCE (`fence r,r`) allocates one LQ entry. A store-only FENCE (`fence w,w`) allocates one SQ entry. This keeps `is_load_barred` scanning LQ and `is_store_barred` scanning SQ, matching the ADR's field placement. Cost is negligible since FENCE is <0.1% of dynamic instructions.

### Entry fields added

**LQ entry** (in `_make_lq_entries`):
- `is_fence_load: bool = False` — this LQ entry is a FENCE for loads

**SQ entry** (in `_make_sq_entries`):
- `is_fence_store: bool = False` — this SQ entry is a FENCE for stores

### Barrier gating

Since LQ/SQ entries are allocated in program order, checking for an older FENCE becomes scanning prior entries within the same LQ/SQ:

- `is_load_barred(seqnum)` → scan LQ entries with `seqnum < entry.seqnum`; if any has `is_fence_load=True`, the load is barred.
- `is_store_barred(seqnum)` → scan SQ entries with `seqnum < entry.seqnum`; if any has `is_fence_store=True`, the store is barred.

### Lifecycle (2026-07-10 grilling refinement)

| Phase | Current (separate-CAM) | New (embedded in entries) |
|---|---|---|
| **Dispatch** | `insert_fence(seqnum, is_load, is_store)` → `pending_insert_fence` | `insert_load`/`insert_store` with `is_fence_load`/`is_fence_store=True` (a full FENCE calls BOTH insert_load and insert_store) |
| **FENCE arrives in LSQ** | `@update_ff`: `loadBarrierSNs.add(seqnum)` / `storeBarrierSNs.add(seqnum)` | `@update_ff`: allocate LQ/SQ slot, set `valid=True`, `is_fence_load/store=True` |
| **Gating younger ops** | `is_load_barred(seqnum)`: scan `loadBarrierSNs` for `sn < seqnum` | `is_load_barred(seqnum)`: scan prior LQ entries for `is_fence_load=True` |
| **FENCE completes** | `fence_complete(seqnum)` → `loadBarrierSNs.discard(seqnum)` / `storeBarrierSNs.discard(seqnum)` | `fence_complete(seqnum)` → mark the fence entry as `completed=True` (early barrier release); younger ops immediately unblock |
| **Entry freed** | (N/A — sets were the storage) | Entry physically freed at **commit-head pop** (normal LSQ commit path). FENCE entries skip D-Cache/store-writeback (no data/PA). `commit_loads` pops LQ fence entries as no-op; `commit_stores` pops SQ fence entries but `writeback_stores` skips them. |
| **Squash** | Reset both sets to empty | Squash LQ/SQ entries younger than boundary (existing mechanism) — fence entries naturally invalidated |

### Interface changes

**Eliminated:**
- `insert_fence` CalleeIfcCL (replaced by standard `insert_load`/`insert_store` with fence flags)
- `pending_insert_fence`, `pending_insert_fence_seqnum`, `pending_insert_fence_is_load`, `pending_insert_fence_is_store`
- `state_loadBarrierSNs`, `state_storeBarrierSNs`
- `_make_barrier_sns()` const_func

**Kept:**
- `fence_complete(seqnum)` CalleeIfcCL (unchanged interface, now marks fence entry `completed=True` for early barrier release instead of removing from set)
- `is_load_barred(seqnum)` / `is_store_barred(seqnum)` plain methods (same signature, changed implementation to scan entries)
- `pending_fence_complete`, `pending_fence_complete_seqnum`

**Modified:**
- `insert_load` / `insert_store` CalleeIfcCL methods now accept fence flags (extended interface, backward-compatible defaults)
- LQ entry struct gains `is_fence_load` field
- SQ entry struct gains `is_fence_store` field

## Alternatives Considered

### Option B: Keep separate CAM but use pre-allocated arrays

Use `[0] * SSITSize` arrays instead of Python `set()` to satisfy R_FV12/R24. Iteration becomes `for i in range(N)`.

**Rejected because:** merely replacing the data structure doesn't address the architectural issue — why track FENCEs separately when the LSQ already has in-order entries that naturally encode the barrier relationship?

### Option C: Keep as-is (suppress violations)

Add `# cl_check: allow` waivers on the `set()` usage.

**Rejected because:** the waiver count is proportional to usage (`.add()`, `.discard()`, iteration), and waivers hide structural problems rather than solving them.

### gem5 O3 model (keep separate CAM)

FENCE tracked in MemDepUnit (deleted per ADR 0020/0024), not in LSQ.

**Rejected because:** the gem5 O3 approach is a C++ artifact of the passive-LSQ model. Real hardware (and gem5 MinorCPU) tracks FENCE in the same pipeline as loads/stores.

## Consequences

### Eliminated
- `state_loadBarrierSNs`: `set()` of SeqNum → deleted
- `state_storeBarrierSNs`: `set()` of SeqNum → deleted
- `_make_barrier_sns()` const_func → deleted
- `pending_insert_fence` flags (4 scalars) → deleted
- `insert_fence` CalleeIfcCL → deleted
- `.add()`, `.discard()`, `for sn in set` patterns in `lsq_parent_cl.py`

### Added
- LQ entry field: `is_fence_load: bool` (1 bit per LQ entry)
- SQ entry field: `is_fence_store: bool` (1 bit per SQ entry)
- `insert_load`/`insert_store` fence flag parameters (backward-compatible defaults)

### Modified
- `is_load_barred(seqnum)`: scans LQ entries for `is_fence_load && seqnum > entry.seqnum`
- `is_store_barred(seqnum)`: scans SQ entries for `is_fence_store && seqnum > entry.seqnum`
- `fence_complete(seqnum)`: finds fence entry in LQ/SQ by seqnum and marks `completed=True`
- Squash: no longer needs to reset `loadBarrierSNs`/`storeBarrierSNs` — fence entries are squashed with normal LSQ entries

### CL checker impact
- Eliminates need for `set()` → cleanly passes R_FV12, R24, R23
- Eliminates 2 `# cl_check: allow` waiver candidates
- Reduces `lsq_parent_cl.py` by ~30 lines (sets + pending flags + CalleeIfcCL)

### Implementation order
1. Add `is_fence_load` to `_make_lq_entries()` in `lq_core_cl.py`
2. Add `is_fence_store` to `_make_sq_entries()` in `sq_store_cl.py`
3. Rewrite `_is_load_barred()` / `_is_store_barred()` to scan entries
4. Rewrite `fence_complete` handler to find and complete fence entries
5. Remove `state_loadBarrierSNs`/`state_storeBarrierSNs`/`insert_fence` from `lsq_parent_cl.py`
6. Redirect `insert_fence` callers to use `insert_load`/`insert_store` with fence flags
7. Update tests
