# ADR 0003: Checkpoint Save Atomicity via Registered FreeList Save + Rename Stall

## Status: Accepted

The CL specs require checkpoint save/restore in RenameMap and FreeList to be **atomic** — both snapshots must capture identical architectural state. However, the two specs disagreed on save timing:

- **FreeList §4.3**: save is combinational (cycle N).
- **RenameMap §2.3**: `rmap_checkpoint_save_ack` is registered (one-cycle pulse, N+1).

If any rename/commit/free operation occurs between cycle N and N+1, the two snapshots diverge — FreeList captures pre-mutation state, RenameMap captures post-mutation state. This breaks the atomicity invariant.

CONTEXT.md item 21 also noted that checkpoint restore timing spec said N+2 but impl uses N+1 — related but separate (restore, not save).

## Considered Options

- **Option A — Registered FreeList save + Rename stall (adopted).** Make FreeList save registered (1-cycle) to match RenameMap. Rename is stalled during the save cycle so both observe identical state. Document the stall in §2.4/§4.3. Most robust — both snapshots commit at the same clock edge.
- **Option B — Combinational FreeList save + Rename stall (rejected).** Keep FreeList save combinational (cycle N), RenameMap save registered (cycle N+1). Rename is stalled for both cycles so state is identical. Slightly less clean (different capture instants) but no FreeList spec change to registered save.
- **Option C — Multi-cycle background with snapshot-and-hold (rejected).** FreeList takes a registered snapshot at save-request cycle, holds it until RenameMap completes its (potentially multi-cycle) background save. Most complex but allows non-stalled rename during save. Overkill for the current CL model.

## Decision

Adopt **Option A (registered FreeList save + Rename stall).**

- FreeList save becomes a 1-cycle registered operation (matches RenameMap).
- Rename is stalled during the save cycle (no new renames, no commits, no frees) so both snapshots observe identical state.
- Restore timing aligned to N+1 (1-cycle registered restore) — symmetric with the registered save decision. Resolves CONTEXT.md item 21.

## Consequences

### Positive
- Both snapshots commit at the same clock edge — atomicity is structurally guaranteed.
- Symmetric save/restore timing (both 1-cycle registered) is cleaner than asymmetric.
- Aligns spec to impl (CONTEXT.md item 21 resolved).

### Negative
- Rename stall during save costs 1 cycle of rename throughput per checkpoint save. For typical `SquashCheckpointInterval` (16-32 branches), this is a ~3-6% rename throughput tax — acceptable.
- FreeList §4.3 must change from combinational to registered (small spec edit; impl already uses registered pattern per Pure Pending-Process in CONTEXT.md).
- Requires Rename to recognize the save cycle and stall (Rename FSM must add a stall condition).

### Risks
- The Rename stall must be asserted early enough in the cycle to prevent any rename/commit/free from mutating state. This requires the checkpoint-save-request signal to be visible to Rename at the start of the cycle (registered from the previous cycle's branch-detection / interval-counter decision).
- If the checkpoint trigger is conditional (branch type, interval counter), the stall must only fire when a save is actually requested (not every cycle).

### Spec Changes Required
- **FreeList §4.3**: Change save from combinational to registered (1-cycle). Pseudocode assignments marked with `<=`.
- **FreeList §2.4**: Add note that Rename is stalled during save for atomicity.
- **FreeList §5.3**: Split save/restore timing tables; align restore to N+1 (matches impl, CONTEXT.md item 21 resolved).
- **FreeList §2.4**: Optionally add `fl_ckpt_save_done` (currently only `fl_ckpt_restore_done`) for symmetry with RenameMap's `rmap_ckpt_save_done`.
- **RenameMap §2.3**: No save-timing change (already registered). Confirm `rmap_ckpt_save_ack` → `rmap_ckpt_save_done` per ADR-naming convention.
- **Rename §3.9**: Document the stall condition during checkpoint save.

### Resolved CONTEXT.md Gaps
- Item 21 (checkpoint timing): Resolved — spec aligned to N+1.
