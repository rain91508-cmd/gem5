# ADR 0006: Remove FreeList Checkpoints (FreeList Restored by Phase 3 addReg Only)

## Status: Accepted

ADR 0003 established atomic checkpoint save/restore between RenameMap and FreeList. ADR 0005 made checkpoints mandatory and adopted 3-phase forward replay (Phase 1: checkpoint restore, Phase 2: forward replay of survivors, Phase 3: free collection of squashed). Both ADRs assumed the FreeList needs checkpoint save/restore to correctly reconstruct its state after squash.

**This ADR reverses that assumption.** The FreeList does NOT need checkpoints. The FreeList state is correctly reconstructed by Phase 3 alone (freeing squashed registers via `addReg`). gem5's `UnifiedFreeList` has no checkpoint mechanism — squash recovery re-adds squashed `newPhysReg` values via `freeList->addReg()` (deferred through `freeingInProgress`).

## Motivation

A spec review (2026-07-05) identified a **correctness bug** in the FreeList checkpoint restore design:

1. **Phase 1** restores the FreeList to a stale pre-trigger checkpoint state. Survivors' registers (allocated between the checkpoint and the squash point) appear "free" in the restored FreeList but are actually in use by surviving in-flight instructions.
2. **Phase 2** (forward replay) only does `setEntry(arch, newPhysReg)` on the RenameMap — it does NOT re-allocate survivors' registers from the FreeList (no head advancement).
3. **Phase 3** frees squashed registers via `addReg`.
4. **Result:** the FreeList has extra free registers that are actually occupied — a future allocation could hand out a register still in use by a survivor. **Use-after-free hazard.**

### Why the FreeList is correct WITHOUT a checkpoint

If the FreeList is simply **not restored** (skip Phase 1 FreeList restore):

- **Before squash:** FreeList correctly reflects all allocations (both survivors' and squashed registers are "not free").
- **Phase 3:** frees squashed registers via `addReg` (push to FIP → FreeList).
- **Survivors' registers** remain correctly "not free" (never freed, never re-allocated).
- **Result:** correct FreeList state.

### Superseding squash edge case

The only scenario where a FreeList checkpoint might help: a superseding squash at a *younger* point (SQ2 > SQ1) after the first squash's FIP has already been drained to the FreeList. But this **cannot happen in practice**: once the first squash completes (`robSquashing == false`), all instructions younger than SQ1 are flushed. A second squash must be at SQ2 ≤ SQ1 to find any in-flight instructions. ~~If the superseding squash arrives *before* the first completes, the FIP hasn't been drained yet (FIP drain is gated on `!robSquashing`), so clearing FIP is safe. The FIP-clear-on-superseding-squash mechanism (FreeList §6.4, Rename §3.8) already handles this.~~

> **Correction (2026-09-07, plan-set M-C):** the struck premise ("cleared = drained, so clearing FIP is safe") was **wrong**. FIP drain is NOT gated on `!robSquashing` — the streaming drain (Commit §3.10) runs at full `N_free` bandwidth *during* `ROBSquashing`, and a ROB rev-6i squash walk marks each walked entry `reclaimed=True` at **beat production** (when its dest is handed to FIP), so the restarted walk never re-emits an already-handed entry. A clear on a superseding squash therefore discards not-yet-drained entries whose `newPhysReg`s strand permanently (Int free-list depletion → rename starvation → rv64ua-v-lrsc timeout; 39 clear events × ~5.9 regs in the traced run). **Resolution: FIP entries are carried across superseding squashes, not cleared** (Commit §3.10, M-C revision); the streaming drain + `cmt_fip_full` back-pressure (ADR 0002) empties the ring. This preserves — and now actually completes — the ADR's conclusion that no FreeList checkpoint is needed: conservation ("every allocation freed exactly once, nothing discarded in transit") holds without checkpoints once the destructive clear is removed.

## Considered Options

- **Option A — Remove FreeList checkpoints entirely (adopted).** Phase 1 restores RenameMap only. FreeList reconstructed by Phase 3 `addReg`. Matches gem5. Eliminates the correctness bug. Simplifies FreeList to a pure FIFO.
- **Option B — Keep FreeList checkpoints + add Phase 2 head-advance.** Phase 2 would re-allocate survivors' registers by advancing the FreeList head. More complex; requires Phase 2 to track per-class allocation counts; unnecessary given Option A works.
- **Option C — Keep as-is (known gap).** Accept the correctness bug and document it. Rejected — use-after-free is a correctness violation, not a performance optimization gap.

## Decision

Adopt **Option A (remove FreeList checkpoints entirely).**

### Bundled changes

1. **FreeList §2.4:** Remove `fl_ckpt_save_*`/`fl_ckpt_restore_*` signals.
2. **FreeList §3.1:** Revert per-class FIFO depth to `NumPhysRegs[c]` (remove `MaxPushesBetweenCheckpoints` oversizing). Remove `MaxPushesBetweenCheckpoints` parameter.
3. **FreeList §3.2:** Remove `ckpt_head`/`ckpt_tail`/`ckpt_count`/`ckpt_valid` storage.
4. **FreeList §4.3/§4.4:** Remove checkpoint save/restore functionality.
5. **FreeList §5.3:** Remove checkpoint timing tables.
6. **FreeList §7:** Remove `NumCheckpoints`/`MaxPushesBetweenCheckpoints`/`FreeListDepth` oversizing from parameters. FreeList depth = `NumPhysRegs[c]`.
7. **Rename §3.8 Phase 1:** Remove `fl_ckpt_restore_valid`/`fl_ckpt_restore_id` — Phase 1 restores ONLY the RenameMap.
8. **Rename §3.9:** Remove FreeList from the atomic save/restore pair. Checkpoint save/restore is RenameMap-only. The `fl_ckpt_save_valid` assertion is removed; only `rmap_ckpt_save_valid` remains.
9. **RenameMap §2.3:** Remove FreeList forwarding from `_checkpoint_save_method`/`_checkpoint_restore_method`. RenameMap checkpoint is no longer atomic with FreeList.
10. **ADR 0003:** Revised — checkpoint atomicity applies to RenameMap only. The "Registered FreeList Save + Rename Stall" decision is moot for FreeList. Rename stall during checkpoint save still applies (RenameMap registered save).
11. **ADR 0005:** Phase 1 revised — "Checkpoint Restore (RenameMap only; FreeList reconstructed by Phase 3 addReg)."

## Consequences

### Positive
- Eliminates the use-after-free correctness bug (survivors' registers no longer appear free).
- Simplifies FreeList to a pure FIFO (`getReg`/`addReg`/`numFreeRegs`) — matches gem5.
- Removes `NumCheckpoints × NumRegClasses × 3 × PointerWidth` bits of checkpoint SRAM per FreeList.
- Removes `MaxPushesBetweenCheckpoints × MaxDestRegs` bits of oversizing per class FIFO.
- Halves the checkpoint machinery (RenameMap only, not FreeList+RenameMap).
- Removes the FreeList checkpoint save/restore stall cycles.

### Negative
- Reverses ADR 0003's FreeList portion — cross-readers of ADR 0003 must be aware.
- FreeList state is not instantaneously restored on squash (must wait for Phase 3 walk to free squashed registers). This is acceptable — Phase 3 runs concurrently with Phase 2, and the FreeList is not accessed during squash recovery (Rename is stalled).

### Risks
- None identified. The FreeList is not accessed during squash recovery (Rename is in `Squashing` state, no allocations occur). By the time Rename resumes (`Running`), Phase 3 has freed all squashed registers. The FIP buffer + `cmt_fip_full` backpressure (ADR 0002) ensures Phase 3 completes before Rename resumes.

## Spec Changes Required

### FreeList_Block_Spec.md
- §2.4: Remove checkpoint save/restore signal table.
- §3.1: Revert FIFO depth to `NumPhysRegs[c]`; remove oversized depth paragraph.
- §3.2: Remove checkpoint storage table.
- §4.3/§4.4: Remove checkpoint save/restore sections.
- §5.3: Remove checkpoint timing tables.
- §7: Remove `NumCheckpoints`/`MaxPushesBetweenCheckpoints`/oversized `FreeListDepth` parameters.
- §8: Remove constraint #4 (checkpoint completeness).

### Rename_Block_Spec.md
- §1.4: Remove checkpoint interface note.
- §3.8 Phase 1: Remove `fl_ckpt_restore_valid`/`fl_ckpt_restore_id`.
- §3.9: Remove FreeList from atomic save/restore pair.

### RenameMap_Block_Spec.md
- §2.3: Remove FreeList forwarding notes from checkpoint save/restore.
- §4.3/§4.4: Remove FreeList atomicity notes.

### ADR 0003
- Add note: "FreeList checkpoint portion superseded by ADR 0006. RenameMap checkpoint save is still registered + Rename stall. FreeList has no checkpoint."

### ADR 0005
- Phase 1: Revise to "Checkpoint Restore (RenameMap only; FreeList reconstructed by Phase 3 addReg)."
- Remove "atomic with FreeList" from Phase 1 description.

## Cross-Reference

| ADR | Title | Status under ADR 0006 |
|-----|-------|----------------------|
| 0001 | ROB Owns `youngest_seqnum` | Unchanged. |
| 0002 | FIP Buffer Sizing and Walk Back-pressure | Unchanged. |
| 0003 | Checkpoint Save Atomicity | **Partially superseded.** RenameMap checkpoint save still registered + Rename stall. FreeList checkpoint portion removed. |
| 0004 | ROB WB→Commit Latency = 1 Cycle | Unchanged. |
| 0005 | Checkpoint Mandate + Forward Replay | **Phase 1 revised.** RenameMap checkpoint restore only; FreeList reconstructed by Phase 3. |
| **0006** | **Remove FreeList Checkpoints** | **This ADR.** |
