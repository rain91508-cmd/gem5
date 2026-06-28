# ADR 0005: Checkpoint Mandate + Forward Replay Recovery (Reversal of Round-1 Deferral)

## Status: Accepted

Round 1 (CONTEXT.md Known Gap #17; `2026-06-25-o3c-review-resolutions.md` §4.1 §4.8) explicitly deferred rename-map checkpointing to RTL: *"CL model does not initiate checkpoints (Known Gap #17). Spec to note checkpoint as a deferred RTL feature."* The round-2 review (`docs/reviews/o3c_2/`) reverses this position: checkpoints are MANDATORY for the CL model, and the recovery algorithm is forward replay (not gem5's backward undo). This ADR records the reversal and the bundled architectural changes that follow from it.

The reversal is motivated by an internal inconsistency the round-2 review exposed: `ROB_Block_Spec.md` §7 already stated *"rename-map checkpointing is mandatory for `ROBSize > 64`"* while the sibling RenameMap/FreeList/Rename specs marked checkpoints "optional, deferred to RTL." The CL spec family could not be reconciled without either (a) removing the ROB §7 mandate (rolling back) or (b) promoting checkpoints to mandatory across all specs. This ADR chooses (b) and goes further: checkpoints are mandatory for ALL ROB sizes, not just `ROBSize > 64`.

## Considered Options

- **Option A — Dual-path (mandatory for `ROBSize > 64`, backward-undo fallback for `ROBSize ≤ 64`).** Parameterizable by ROBSize. Retains `prev_phys_reg` in the ROB entry for the fallback path. Most conservative. Rejected because the parameterization doubles the spec's recovery-path surface area and forces Rename to maintain a gem5-style history buffer for the fallback.
- **Option B — Reverse fully (mandatory for ALL ROB sizes, forward replay only, no fallback) (adopted).** Single recovery path. `prev_phys_reg` removed unconditionally from the ROB entry; `allocated_new` 1-bit flag added per destination. Commit derives `prevPhysReg` from `arch_map[arch]` read-before-`setEntry`. Simplest spec; eliminates the internal inconsistency; maximizes hardware savings. The interval-counter checkpoint trigger (condition 3) guarantees a valid checkpoint always exists within `SquashCheckpointInterval` of any instruction, so CAM-miss is an architectural impossibility (correctly-configured) rather than a recoverable event.
- **Option C — Keep round-1 deferral (checkpoints optional/deferred to RTL).** No ADR 0005; no CL impl changes. Rejected because it leaves the CL spec family internally inconsistent (ROB §7 vs RenameMap §4.8) and forecloses the `prev_phys_reg` removal hardware optimization.

## Decision

Adopt **Option B (reverse fully).**

### Bundled architectural changes

1. **Checkpoints MANDATORY for ALL ROB sizes.** Remove "optional, deferred to RTL" labels from RenameMap §1/§2.3/§3.4/§4.8, FreeList §2.4, Rename §3.9. CONTEXT.md Known Gap #17 transitions from "deferred" to "spec correct, impl must add checkpoint initiation."

2. **Forward replay is the ONLY recovery path.** No backward-undo fallback. The 3-phase recovery is:
   - **Phase 1 — Checkpoint restore** (1 cycle, atomic with FreeList, same slot ID, per ADR 0003): CAM lookup → restore `spec_map` from `ckpt_map[slot]` + FreeList head/tail/count → invalidate bypass buffer → invalidate younger checkpoints (LIFO for nested mispredict).
   - **Phase 2 — Forward replay of surviving entries** (`ckpt_seqNum < seqNum <= SQ`, oldest→youngest): for each destination where `allocated_new == 1`, apply `setEntry(arch, newPhysReg)` to `spec_map`. No FIP push, no scoreboard interaction (surviving entries' `newPhysReg` stays in-flight). Throttle to `N_squash = RmapSquashWidth × MaxDestRegs` setEntry writes per cycle.
   - **Phase 3 — Free collection + invalidation** (`seqNum > SQ`, any direction): for each destination where `allocated_new == 1`, push `newPhysReg` to FIP via `cmt_fip_write_*`; mark `is_squashed = 1`; drive `scoreboard.setReg(newPhysReg)` (Rename-owned, per gem5 `rename.cc:976`).

3. **`prev_phys_reg` removed from ROB entry; `allocated_new` flag added.** The ROB entry no longer stores `prev_phys_reg[MaxDestRegs]`. A 1-bit `allocated_new[MaxDestRegs]` flag per entry, set at rename as `allocated_new[d] = (phys_dest_reg[d] != prev_phys_reg[d]) ? 1 : 0`, replaces it. The flag gates Phase 2 `setEntry` and Phase 3 FIP push / scoreboard `setReg` to skip pinned-register-reuse entries (matching gem5 `rename.cc:957`).

4. **Commit derives `prevPhysReg` from `arch_map[arch]` via write-with-acknowledgment (M6 Option B).** Commit sends `cmt_map_set_req` with `arch_reg + new_phys_reg`; RenameMap returns `cmt_map_set_ack` (1-bit bundle ack) + `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` (per-slot data vector). Single transaction, no dedicated read port, shorter critical path than Option A.

5. **`fe_branch_confidence_high[MaxThreads]` — skip-on-high polarity.** New point-to-point Frontend→Rename signal (NOT on the backward bus). Asserted when the current bundle's conditional branch is high-confidence. Rename skips the checkpoint save for conditional branches when this signal is asserted (spend limited checkpoint slots on branches likely to mispredict). Deviates from gem5 ref `SkipLowConfidence` (skip-on-low); documented as a conscious deviation.

6. **Two walks SIMULTANEOUS at CL; RTL port choice deferred.** Phase 2 and Phase 3 access disjoint entry regions and proceed simultaneously in the CL model (Pure Pending-Process Pattern — Python arrays, no port constraint). RTL derivation may choose: (a) dual-port 2R SRAM (~15-25% area overhead), (b) latch-based Phase 2 buffer, or (c) half-cycle time-multiplexed reads. The CL spec mandates simultaneous walks; the RTL port-budget choice is deferred to RTL derivation (consistent with ADR 0004).

7. **Checkpoint slot allocation — circular-next-free.** A slot pointer increments by 1 (modulo `NumCheckpoints`) after each save. On wrap-around past a still-valid slot, either stall or evict the oldest (implementation choice). `rmap_ckpt_overflow` pulses on wrap-around. Pairs naturally with invalidation-after-restore (LIFO consumption makes wrap-around rare). Replaces the previous "oldest evicted" language in RenameMap §4.8.

8. **Checkpoint capture timing — pre-rename (ADR 0003-aligned).** Save sequence: detect trigger → stall Rename → save (spec_map + FreeList atomic, per ADR 0003) → resume → rename trigger. `ckpt_seqNum = trigger.seqNum`, state captured BEFORE trigger's dest regs renamed. Phase 2 walk range is `(ckpt_seqNum, SQ]` (includes the trigger's rename). Consistent with gem5 ref §2.11.

9. **Checkpoint save triggers (4 conditions):**
   1. **Conditional branch** renamed — SKIP if `fe_branch_confidence_high[tid]` asserted.
   2. **Indirect branch** renamed — ALWAYS save.
   3. **Interval counter** reaches `SquashCheckpointInterval` — ALWAYS save (overrides confidence; safety net guaranteeing CAM never misses).
   4. **Serialization point** — ALWAYS save.

10. **Checkpoint metadata ownership (confirmed, per round-1):**
    - **ROB** stores only `ckpt_seqNum[tid]` (the bound for Phase 2 forward replay) + optional `ckpt_slot_index[tid]` (to skip seqnum-to-slot CAM at walk start).
    - **RenameMap** stores `ckpt_map[slot]` + `ckpt_seqNum[slot]` + `ckpt_tid[slot]` + `ckpt_valid[slot]` per slot.
    - **FreeList** stores `ckpt_head[c][slot]` + `ckpt_tail[c][slot]` + `ckpt_count[c][slot]` per slot.
    - Slot IDs are globally unique across threads; `ckpt_tid[slot]` is the thread-ownership record (ESSENTIAL for SMT CAM filtering, per M2).

11. **Scoreboard ownership — Rename-owned (reject review's M5 Phase 3 IEW-ownership).** `scoreboard.setReg(newPhysReg)` for squashed entries stays with Rename during Phase 3 (matches gem5 `rename.cc:976`). `DynInst::setSquashed()` (`dyn_inst.cc:339-341`) handles only pinned-counter restoration (`incrNumPinnedWrites`), NOT scoreboard. Phase 2 does NOT touch scoreboard (surviving entries stay in-flight).

12. **FIP buffer sizing — keep ADR 0002.** `FreeInProgressBufDepth = 2 × SquashWidth × MaxDestRegs` with `cmt_fip_full` backpressure. §6.4 reconciled with ADR 0002 (the `ROBSize × MaxDestRegs` bound is the no-backpressure worst case; ADR 0002's smaller buffer + backpressure is the chosen design point).

13. **FIP drain during `ROBSquashing`** (Commit M5). FIP drain proceeds whenever FIP is non-empty. During `ROBSquashing`, commit frees are zero, so the full `N_free` bandwidth is available for FIP drain. During `Running`, commit frees occupy `N_free` first; FIP drain fills leftover (strict priority per ADR 0002). With forward-replay recovery, FIP is only populated by Phase 3 (free collection); the common path does not push FIP entries.

## Consequences

### Positive
- Single recovery path — simpler spec, simpler FSM, simpler verification.
- `prev_phys_reg` removal saves `PhysRegIdWidth × MaxDestRegs × ROBSize` bits per thread of ROB SRAM (e.g., 9×2×128 = 2,304 bits = 288 bytes per thread for typical RISC-V parameters).
- Forward replay walks survivors bounded by `SquashCheckpointInterval` (default 32), not squashed entries up to `ROBSize` (default 128) — ~4× cheaper recovery for tail-of-ROB mispredicts.
- Uses `newPhysReg` only in the recovery walk — no second register field needed.
- Eliminates the CL spec family's internal inconsistency (ROB §7 vs RenameMap §4.8).
- M6 Option B (write-with-acknowledgment) avoids a dedicated arch_map read port.
- Simultaneous walks at CL reduce recovery latency; RTL port-budget flexibility preserved.

### Negative
- Reverses round-1's "deferred to RTL" decision — cross-readers of round-1 records must be aware of the reversal.
- Checkpoint SRAM cost: `NumCheckpoints × (NumArchRegs × PhysRegIdWidth + SeqNumWidth + ThreadIdWidth + 1)` bits per thread for RenameMap; `NumCheckpoints × NumRegClasses × (log2(NumPhysRegs) + log2(NumPhysRegs) + log2(NumPhysRegs+1))` bits per thread for FreeList. For typical parameters (N=8, 64 IntRegs, 7 classes, 128 PhysRegs): ~4.2 KB per thread total — modest.
- No backward-undo fallback means CAM-miss is unrecoverable. The interval-counter safety net (condition 3) must be correctly configured (`SquashCheckpointInterval` must be ≤ ROBSize) to guarantee a checkpoint always exists. The spec must state this invariant.
- `prev_phys_reg` removal forecloses any future backward-undo fallback without re-adding the field.
- `fe_branch_confidence_high` polarity (skip-on-high) deviates from gem5 ref `SkipLowConfidence` (skip-on-low) — documented deviation.
- Commit must derive `prevPhysReg` from `arch_map[arch]` — adds a read dependency on the architectural map at commit time (resolved via M6 Option B write-with-acknowledgment).

### Risks
- **CAM-miss on squash.** Mitigated by the interval-counter safety net (condition 3 forces a checkpoint every `SquashCheckpointInterval` instructions). The spec must state: "The interval counter guarantees that for any in-flight instruction with `seqNum = S`, there exists a valid checkpoint with `ckpt_seqNum >= S - SquashCheckpointInterval`. CAM-miss is therefore an architectural impossibility when the interval counter is correctly configured (`SquashCheckpointInterval ≤ ROBSize`)."
- **Checkpoint slot exhaustion.** Mitigated by circular-next-free allocation + invalidation-after-restore (LIFO consumption). On wrap-around past a still-valid slot, the implementation either stalls (preserving all checkpoints) or evicts the oldest (losing one checkpoint). The interval-counter safety net ensures eviction does not cause CAM-miss.
- **Nested mispredict recovery.** Mitigated by invalidation-after-restore (LIFO): after restoring checkpoint N, all younger checkpoints (for the same thread) are invalidated, preventing a nested mispredict from restoring a since-squashed path.

## Spec Changes Required

### Cross-block (5 specs + O3_Control)
- **O3_Control_Spec §3.4**: Rewrite Stage 1 to 3-phase forward replay (Phase 1 checkpoint restore + Phase 2 forward replay + Phase 3 free collection). Remove backward-undo description.
- **ROB §2.2**: Remove `prev_phys_reg[MaxDestRegs]` row; add `allocated_new[MaxDestRegs]` (1 bit × MaxDestRegs) row.
- **ROB §1.1**: Add `rob_insert_allocated_new[InsertWidth][MaxDestRegs]` input (Rename computes `allocated_new` at insert time).
- **ROB §1.4**: Remove `rob_squash_walk_prev_phys_reg`; add `rob_squash_walk_allocated_new`. Split `rob_squash_walk_done` into `rob_replay_walk_done` + `rob_free_walk_done`.
- **ROB §1.x (new)**: Add checkpoint metadata update interface (`rob_ckpt_save_valid`/`rob_ckpt_save_seqnum`/`rob_ckpt_restore_valid`/`rob_ckpt_restore_seqnum` from Rename).
- **ROB §2.1**: Add `replay_walk_in_progress`, `free_walk_in_progress`, `replay_walk_ptr`, `free_walk_ptr`, `ckpt_seqNum`, `ckpt_slot_index`. Remove `walk_ptr`.
- **ROB §3.6**: Full rewrite to 3-phase forward replay with simultaneous Phase 2 + Phase 3 walks. Remove "Same-direction walk correctness" paragraph.
- **Commit §1.3**: Add `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` output (RenameMap → Commit, per-slot data vector via M6 Option B).
- **Commit §3.4 step 3**: Rewrite as read-modify-write: `prevPhysReg = cmt_map_old_phys_reg[i]` (returned by the write-with-acknowledgment); push `prevPhysReg` to FreeList.
- **Commit §3.10**: Enable FIP drain during `ROBSquashing` using full `N_free` bandwidth.
- **Commit §3.2 step 7**: Fix `noCapableFU` MCE path → standard fault path traversal.
- **Commit §3.7**: Append trap state cleanup (clear `trapPending`, `trapInFlight`, `trapSquash`, `noSquashFromTC`, `bc_trap_pending`).
- **Commit §3.6**: Fix `trapCount = trapLatency` (not `trapLatency - 1`).
- **RenameMap §1/§2.3/§3.4/§4.8**: Remove "optional, deferred to RTL" labels.
- **RenameMap §4.6**: Rewrite to 3-phase forward replay.
- **RenameMap §3.4**: Remove "for traceability only" from `ckpt_tid` note (ESSENTIAL for SMT CAM filtering).
- **RenameMap §2.3**: Add `rmap_ckpt_seqnum[NumCheckpoints]`/`rmap_ckpt_tid[NumCheckpoints]`/`rmap_ckpt_valid[NumCheckpoints]` outputs (for CAM drive + verification).
- **RenameMap §2.2**: Add `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` to the write-with-acknowledgment response.
- **RenameMap §4.8**: Replace "oldest evicted" with circular-next-free allocation. Add 4-condition save trigger list with confidence gating.
- **Rename §3.9**: Remove "Optional, deferred to RTL". Add CAM lookup, slot allocation, invalidation-after-restore logic.
- **Rename §3.8**: Rewrite to 3-phase forward replay.
- **Rename §1.7**: Replace walk-direction text. Phase 2 walks `ckpt_seqNum+1 → SQ` (oldest→youngest); Phase 3 walks `SQ+1 → tail` (any direction).
- **Rename §1.10 (new)**: Add `fe_branch_confidence_high[MaxThreads]` Frontend→Rename input.
- **Rename §1.3**: Add `rmap_bypass_stall` pre-loop check (M1 bug fix).
- **FreeList §4.1/§4.2**: Fix C1 count double-write — restructure into single unified commit loop with `count[c] = prev_count + pushes − pops`.
- **FreeList §6.4**: Reconcile with ADR 0002 (state the backpressure design point; note `ROBSize × MaxDestRegs` is the no-backpressure worst case). Add near-full threshold + sufficiency proof.
- **FreeList §2.4/§4.4**: Add Rename stall during checkpoint restore. Add N+1 availability qualification note (combinational FIFO read; registered-output SRAM adds one cycle).
- **FreeList §1/§2.4/§3.2**: Remove "optional, deferred to RTL" labels for checkpoint storage/save/restore.

### CONTEXT.md
- **Known Gap #17**: Transition from "deferred to RTL" to "spec correct, impl must add checkpoint initiation in RenameCL."
- **Known Gap #18**: Transition from "incomplete" to "spec correct, impl must add per-slot `ckpt_seqNum`/`ckpt_tid`/`ckpt_valid` storage in RenameMapCL (already specified in §3.4)."
- **"O3C Review Resolutions (2026-06-25)" → "Checkpoint save trigger conditions"**: Update from "Deferred to RTL" to "Mandatory for all ROB sizes per ADR 0005."
- **Add "O3C Round-2 Review Resolutions (2026-06-28)" subsection** documenting the 13 bundled decisions above.

### Round-2 spec-change inventory
- Create `2026-06-28-o3c2-review-resolutions.md` enumerating all section-level edits per block spec, cross-referencing this ADR.

## Cross-Reference

| ADR | Title | Status under ADR 0005 |
|-----|-------|----------------------|
| 0001 | ROB Owns `youngest_seqnum` | Unchanged. |
| 0002 | FIP Buffer Sizing and Walk Back-pressure | Unchanged. `cmt_fip_full` back-pressures Phase 3. Phase 2 is NOT FIP-limited. |
| 0003 | Checkpoint Save Atomicity via Registered FreeList Save + Rename Stall | Unchanged. Applies to all checkpoint saves (now mandatory). |
| 0004 | ROB WB→Commit Latency = 1 Cycle | Unchanged. |
| **0005** | **Checkpoint Mandate + Forward Replay** | **This ADR.** Supersedes round-1's deferral (CONTEXT.md #17) for all ROB sizes. |
