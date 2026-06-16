# ADR 0002: Decode-Time BTB-Miss Placeholder via Unified Squash Interface

**Status:** Accepted

**Date:** 2026-06-15

## Context

When the BTB misses a branch during BAC's `generateFetchTargets()`, no `hist_buf`
entry and no sub-predictor checkpoints are allocated for that branch. When decode
later discovers the branch (via full instruction decode), the pipeline needs to:

1. Install the correct target in the BTB so subsequent scans find it.
2. Allocate a `hist_buf` entry so the commit-time corrective squash has a valid
   `bb_idx` to reference.
3. Allocate sub-predictor checkpoint placeholders (cPred, RAS, iPred) so the
   commit-time squash can restore speculative state to the correct point.

The challenge is that at decode time, the FTQ entries for subsequent fetch
targets (scanned after the BTB-miss branch) have already been allocated. The
placeholder `hist_buf` entry must be inserted at the correct program-order
position — after the previous prediction's entry but before the wrong-path
entries that were allocated later.

## Decision

We introduce a **new squash type `PlaceholderOnly` (type=2)** on the existing
unified `squash_req` interface. This type performs **no pipeline redirect**
— it only allocates placeholder entries in the BPU's storage structures.

### Key Design Properties

| Property | Choice | Rationale |
|----------|--------|-----------|
| **Timeline** | Decode: placeholder only → Commit: actual corrective squash | Matches HW: BTB update at decode, pipeline flush at commit |
| **Interface** | `type=2` on existing `squash_req` | Reuses unified interface for all three operations |
| **Storage** | `insert_after()` on hist_buf + sub-predictor checkpoints | Places entry at correct program-order position |
| **Anchor** | FTQ-derived `anchor_bb_idx` → BPU reads `hist_buf[anchor]["condBbIdx"]` | No new BAC tracking registers needed |
| **GHR** | Clone from anchor cpred checkpoint | Ensures commit squash restores correct GHR |
| **BTB update** | At decode time via `btb.update_req()` | Installs correct target immediately |
| **Sub-predictors** | Clone cpred checkpoint for conditional branches | Match C++ O3 behavior per branch type |
| **Response** | New `squash_resp` CalleeIfcCL returns allocated `bb_idx` | Test/pipeline carries bb_idx to commit stage |

### StorageManager Extension

The `StorageManager` gains an `insert_after(tid, anchor_idx, data)` method that
splices a new entry into the linked list after `anchor_idx`:

```
Before:  head → ... → anchor_idx ──next_ptr──→ NEXT → ... → tail
After:   head → ... → anchor_idx ──next_ptr──→ NEW ──next_ptr──→ NEXT → ... → tail
```

This follows the same CL discipline as `alloc()` — reserves in `@update_once`,
commits in `@update_ff`. The `anchor_idx=INVALID` case inserts at the head.

### cpred Extension

The `cpred.squash_to_req` interface gains a `clone` flag. When `clone=True`,
the handler reads the checkpoint at `bb_idx`, clones its GHR value, and calls
`insert_after()` on the checkpoint SRAM instead of performing a squash.

### Timeline

```
Cycle N+K (decode discovers BTB-miss branch):
  BAC: bpu_squash_req(type=2, anchor_bb_idx=anchor, pc=X, target=0x2000, ...)
  BPU: ① hist_buf[anchor]["condBbIdx"] → anchor_cond
       ② cpred.squash_to_req(clone=True, bb_idx=anchor_cond) → new_cond_idx
       ③ hist_buf.insert_after(tid, anchor, {condBbIdx=new_cond_idx, ...}) → new_bb_idx
       ④ btb.update_req(pc=X, target=0x2000, ...)
       ⑤ Store BPUSquashResp(bb_idx=new_bb_idx)
       ⑥ NO redirect, NO ftq flush

Cycle N+M (branch reaches commit):
  BAC: bc_commit_squash[tid]=True, bc_bb_idx[tid]=new_bb_idx
       s._squash(redirect_pc, tid)    ← Actual pipeline redirect
       bpu_squash_req(type=1, bb_idx=new_bb_idx, ...)  ← Corrective (finds valid entry!)
  BPU: squash_to(new_bb_idx) → restores GHR from cloned checkpoint
       Corrects entry → trains cPred, updates BTB
```

## Consequences

### Positive

1. **No new top-level interface.** The `squash_req` interface handles all three
   operations (simple, corrective, placeholder) with a type discriminator.
2. **Commit-time squash works unchanged.** The placeholder hist_buf entry is
   valid with a proper `condBbIdx`, so the existing corrective squash flow
   finds it and works normally.
3. **No pipeline stall at decode.** Type=2 does no redirect, no FTQ flush.
   The BAC keeps running.
4. **Program order preserved.** `insert_after()` places the placeholder at the
   correct position in the linked list, maintaining squash_to semantics.
5. **BTB installed speculatively.** If the branch turns out not-taken, the BTB
   entry is eventually overwritten — harmless.

### Negative

1. **Two squashes for BTB-miss branches.** Type=2 at decode + type=1 at commit.
   The type=2 is lightweight (no redirect), but adds one cycle of BPU processing.
2. **No cPred training for the first occurrence.** The cloned checkpoint has the
   anchor's GHR, not the BTB-miss branch's actual GHR. Full predictor training
   happens on the second occurrence (after BTB hits on the next scan).
3. **Requires `updateBTBAtSquash=True`** for the BTB to be installed at decode
   time. With the default `False`, the BTB entry is only installed at commit
   via `_do_update` — but `_do_update` sets `btb_update_target=0` (target not
   stored in hist_buf). For correct BTB entries, `updateBTBAtSquash=True` is
   required.

### Risks

- **StorageManager depth.** The placeholder consumes one entry in hist_buf and
  each sub-predictor checkpoint SRAM. If the BTB-miss rate is high, the
  effective depth decreases. Mitigation: `MaxBPUHistoryDepth` must account for
  placeholder entries.
- **Double BTB update.** The commit-time corrective squash may call
  `btb.update_req()` again with the same target. This is idempotent but wastes
  a write port cycle. Mitigation: skip BTB update in commit-time squash when
  `updateBTBAtSquash=True` and the entry was already installed at decode.

## Alternatives Considered

### Alternative 1: Separate `placeholder_req` Interface

A dedicated `placeholder_req` interface separate from `squash_req`. Rejected
because it adds interface complexity without benefit — the placeholder
operation is structurally a squash (it allocates entries and updates BTB),
just without the redirect.

### Alternative 2: Full Squash at Decode

Perform the full pipeline redirect at decode time (as the current CL model
does for BTB-hit branches). Rejected because it adds unnecessary pipeline
bubbles — the actual squash can be deferred to commit time, matching hardware
behavior where the execution stage confirms the mispredict.

### Alternative 3: `predict()` for BTB-Miss Branches

Call `predict()` directly for BTB-miss branches instead of a separate
placeholder path. Rejected because `predict()` allocates at the tail of the
linked list, not at the correct program-order position. The `insert_after()`
mechanism is needed regardless of the interface used.

## References

- [Frontend_Block_Spec.md](../block_spec_cl/Frontend_Block_Spec.md)
- [BPredUnit_Block_Spec.md](../block_spec_cl/BPredUnit_Block_Spec.md)
- [BAC_Block_Spec.md](../block_spec_cl/BAC_Block_Spec.md)
- [placeholder_allocation_for_btb_correction.md](placeholder_allocation_for_btb_correction.md)
