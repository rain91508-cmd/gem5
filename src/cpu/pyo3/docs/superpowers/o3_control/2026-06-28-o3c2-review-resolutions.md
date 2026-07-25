# O3C Round-2 Review Resolutions — Spec Change Inventory (2026-06-28)

> **Source reviews:** `docs/reviews/o3c_2/{Commit,FreeList,ROB,RenameMap,Rename}_Review.md`
> **Sub-agent responses:** `docs/reviews/o3c2_response/*_Review_Response.md`
> **ADRs:** `adr/0001`–`adr/0005` (ADR 0005 is new — records the checkpoint mandate + forward replay reversal)
> **CONTEXT.md:** "O3C Round-2 Review Resolutions (2026-06-28)" subsection
>
> **Scope:** This file enumerates the concrete section-level edits required per CL block spec to reconcile the specs with the round-2 resolutions. It is the authoritative spec-change inventory referenced from CONTEXT.md and ADR 0005.

**Verdict summary:** All 5 sub-agents returned **ACCEPT WITH MODIFICATION**. Of the ~80 review items across the 5 blocks, every claim was validated against gem5 C++ / gem5 ref / sibling CL specs / ADRs 0001–0004. The pivotal architectural reversal (checkpoints MANDATORY for ALL ROB sizes, forward replay only, `prev_phys_reg` removed) was resolved via ADR 0005 after grilling with the user. No review finding was rejected as invalid; the only corrections issued were to over-reaching framings (e.g., "backward undo is obsolete" softened to "backward undo is incompatible with checkpoint restore; forward replay is required for the checkpoint path").

---

## 0. Architectural Reversal (ADR 0005) — Cross-Block Edits

The following edits are mandated by ADR 0005 and affect ALL 5 block specs + O3_Control. They are the highest-priority changes.

### 0.1 O3_Control_Spec §3.4 (Squash and Speculative Restore Workflow)
- **REWRITE Stage 1** to 3-phase forward replay:
  - **Phase 1 — Checkpoint restore** (1 cycle, atomic with FreeList, same slot ID, per ADR 0003): CAM lookup → restore `spec_map` from `ckpt_map[slot]` + FreeList head/tail/count → invalidate bypass buffer → invalidate younger checkpoints (LIFO).
  - **Phase 2 — Forward replay of surviving entries** (`ckpt_seqNum < seqNum <= SQ`, oldest→youngest): `setEntry(arch, newPhysReg)` for each dest where `allocated_new == 1`. No FIP push, no scoreboard.
  - **Phase 3 — Free collection + invalidation** (`seqNum > SQ`, any direction): push `newPhysReg` to FIP where `allocated_new == 1`; mark `is_squashed = 1`; `scoreboard.setReg(newPhysReg)` (Rename-owned).
- **REMOVE** the backward-undo description (`setEntry(archReg, prevPhysReg)` + `freeingInProgress.push(newPhysReg)`).

### 0.2 ROB_Block_Spec — Forward Replay + `prev_phys_reg` Removal
- **§1.1**: Add `rob_insert_allocated_new[InsertWidth][MaxDestRegs]` input. State that `prev_phys_reg` is NOT passed to the ROB; Rename computes `allocated_new` and discards `prev_phys_reg`.
- **§1.3**: Update `rob_squash_walk_start_seqnum` description. Add `rob_squash_walk_ckpt_seqnum` input. Add walk initiation synchronization note (same-cycle as `rob_squash_req` per gem5 ref §2.7.5).
- **§1.4**: REMOVE `rob_squash_walk_prev_phys_reg`. ADD `rob_squash_walk_allocated_new[SquashWidth][MaxDestRegs]`. SPLIT `rob_squash_walk_done` into `rob_replay_walk_done` + `rob_free_walk_done`. Update `rob_squash_walk_abort` predicate.
- **§1.x (new)**: Add "Rename → ROB: Checkpoint Metadata Update" interface: `rob_ckpt_save_valid`/`rob_ckpt_save_seqnum`/`rob_ckpt_restore_valid`/`rob_ckpt_restore_seqnum`.
- **§2.1**: ADD `replay_walk_in_progress`, `free_walk_in_progress`, `replay_walk_ptr`, `free_walk_ptr`, `ckpt_seqNum[tid]`, `ckpt_slot_index[tid]`. REMOVE `walk_ptr` (split into two).
- **§2.2**: REMOVE `prev_phys_reg[MaxDestRegs]` row. ADD `allocated_new[MaxDestRegs]` (1 × MaxDestRegs) row. Add note to `serialize_after`: "CL addition; extracted from DynInst." Add cross-reference to `is_executed`.
- **§3.1**: Update insert pseudocode to set `rob_entry[slot].allocated_new[d] = rob_insert_allocated_new[i][d]`.
- **§3.5**: Add note that `rob_squash_done[tid]` is a one-cycle registered pulse on the `ROBSquashing → Running` transition.
- **§3.6 FULL REWRITE**: Split into §3.6.1 (Phase 2 forward replay, oldest→youngest, `ckpt_seqNum < seqNum <= SQ`), §3.6.2 (Phase 3 free collection, any direction, `seqNum > SQ`), with simultaneous walks. Remove "Same-direction walk correctness" paragraph. Add empty-ROB fast path. Update abort generation.
- **§4.2**: Remove inter-walk co-scheduling argument (M6). Retain WB-vs-clearCanCommit time-multiplexing. Add header note: "RTL reference; CL uses Pure Pending-Process Pattern."
- **§6.2**: Expand "Restart squash iterator" to enumerate all reset state on superseding squash.
- **§6.3**: Add reset rows for new state variables. Add note that valid seqnums start at 1.
- **§7**: Add `NumCheckpoints` parameter row. Update `SquashCheckpointInterval` row (remove "ROB does not implement checkpointing").

### 0.3 Commit_Block_Spec — M6 Option B + FIP Drain + Bug Fixes
- **§1.3**: Add `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` output (RenameMap → Commit). Keep `cmt_map_set_ack` as 1-bit.
- **§1.5**: Change `N_fip = SquashWidth × MaxDestRegs` to `N_fip = RmapSquashWidth × MaxDestRegs`.
- **§3.2 step 7**: Fix `noCapableFU` MCE path → standard fault path traversal (set `head_inst.completed = 1`, follow §3.6 fault path).
- **§3.4 step 3**: Rewrite as read-modify-write: `prevPhysReg = cmt_map_old_phys_reg[i]` (returned by write-with-acknowledgment); push `prevPhysReg` to FreeList.
- **§3.6**: Fix `trapCount = trapLatency` (not `trapLatency - 1`).
- **§3.7**: Append trap state cleanup: clear `trapPending`/`trapInFlight`/`trapSquash`/`noSquashFromTC`/`bc_trap_pending`.
- **§3.9**: Add ROB entry readability invariant during walk (entries remain readable until walk completes).
- **§3.10**: Enable FIP drain during `ROBSquashing` using full `N_free` bandwidth. Strict priority during `Running`.

### 0.4 RenameMap_Block_Spec — Checkpoint Mandate + Forward Replay
- **§1**: Remove "(optional, deferred to RTL)" from "Checkpoint maps" bullet.
- **§2.1**: Rephrase `rmap_can_rename_result`. Add `rmap_arch_verify_fail[MaxThreads]` (deferred-RTL diagnostic). Add note about implicit per-thread bank selection. Add note that `rmap_rename_new_phys_reg` is an OUTPUT.
- **§2.2**: Add `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` to write-with-acknowledgment response.
- **§2.3**: Remove "optional, deferred to RTL" from header. Add `rmap_ckpt_seqnum[NumCheckpoints]`/`rmap_ckpt_tid[NumCheckpoints]`/`rmap_ckpt_valid[NumCheckpoints]` outputs. Rename `rmap_ckpt_save_id` → `rmap_ckpt_save_done_id`, `rmap_ckpt_restore_id` → `rmap_ckpt_restore_done_id`. Add ADR 0003 note.
- **§2.4 (new)**: Add `fe_branch_confidence_high[MaxThreads]` Frontend→Rename input.
- **§3.2**: Clarify "safe read port for Commit" based on M6 Option B.
- **§3.3**: Add bypass buffer reset note.
- **§3.4**: Remove "optional, deferred to RTL" from header. Remove "for traceability only" from `ckpt_tid` note (ESSENTIAL for SMT CAM filtering).
- **§4.6 FULL REWRITE**: 3-phase forward replay (Phase 1 checkpoint restore + CAM lookup + invalidation-after-restore; Phase 2 forward replay oldest→youngest, no scoreboard; Phase 3 free collection, `scoreboard.setReg` Rename-owned, `allocated_new` gating).
- **§4.8 REWRITE**: Remove "optional, deferred to RTL". 4-condition save trigger list with confidence gating. Pre-rename capture timing. Circular-next-free slot allocation. `rmap_ckpt_overflow` pulses only on actual save wrap-around.
- **§5**: Add ADR 0003 note (1-cycle for BOTH RenameMap and FreeList).
- **§7**: Remove "optional, deferred to RTL" from `NumCheckpoints`/`SquashCheckpointInterval`.
- **§8**: Add checkpoint invalidation constraint. Add forward-replay direction constraint.

### 0.5 Rename_Block_Spec — Checkpoint Mandate + Forward Replay + `fe_branch_confidence_high`
- **§1.3**: Rename `rmap_ckpt_id` → remove; keep `rmap_ckpt_save_id`/`rmap_ckpt_restore_id`. Add note about per-slot checkpoint metadata.
- **§1.7**: Replace walk-direction text. Phase 2: `ckpt_seqNum+1 → SQ` (oldest→youngest). Phase 3: `SQ+1 → tail` (any direction). Remove `rob_squash_walk_prev_phys_reg`; add `rob_squash_walk_allocated_new`.
- **§1.10 (new)**: Add `fe_branch_confidence_high[MaxThreads]` Frontend→Rename input.
- **§2.2**: Add `wroteToTimeBuffer` assertion note during squash walk.
- **§3.1**: Add `stalls.iew` check (m2). Add checkpoint-save stall note.
- **§3.2**: Add `rmap_bypass_stall` pre-loop check (M1). Expand shadow-counter note. Add NOP IQ-bypass note.
- **§3.6**: Update SerializeStall exit to always `Unblocking`. Specify re-queue queue selection.
- **§3.8 FULL REWRITE**: 3-phase forward replay pseudocode. Add `resumeSerialize` seqNum check. Add `wroteToTimeBuffer` assertion.
- **§3.9 REWRITE**: Remove "Optional, deferred to RTL". Add CAM lookup, slot allocation (circular-next-free), invalidation-after-restore. 4-condition save triggers with confidence gating. Pre-rename capture timing. Add RTL port-budget note.
- **§4.2**: Add `fe_branch_confidence_high` timing row.
- **§6.3**: Update SerializeStall exit. Add `Blocked/Unblocking/SerializeStall → Squashing` rows. Add `Running → Idle` row.
- **§7**: Add `RmapSquashWidth` parameter. Add `RenameArbPolicy` parameter. Remove "Optional" from `NumCheckpoints`.

### 0.6 FreeList_Block_Spec — Bug Fixes + Checkpoint Mandate
- **§1/§2.4/§3.2**: Remove "optional, deferred to RTL" labels for checkpoint storage/save/restore.
- **§2.4**: Add Rename stall during checkpoint restore.
- **§4.1/§4.2**: Fix C1 count double-write — restructure into single unified commit loop with `count[c] = prev_count + pushes − pops`.
- **§4.2**: Add per-class write-port limits for reclamation (Commit serializes when demand exceeds ports).
- **§4.4**: Add N+1 availability qualification note (combinational FIFO read; registered-output SRAM adds one cycle). Add Rename stall during restore.
- **§6.4**: Reconcile with ADR 0002 (state backpressure design point; `ROBSize × MaxDestRegs` is no-backpressure worst case). Add near-full threshold + sufficiency proof.
- **§7**: Confirm `FreeInProgressBufDepth = 2 × SquashWidth × MaxDestRegs` per ADR 0002.
- **§8.8**: Add SMT FIP drain thread arbitration policy.

---

## 1. Commit Block Spec Changes (Detailed)

> Source: `docs/reviews/o3c2_response/Commit_Review_Response.md` (Issues M1–M7, m1–m9, C1-reduced, C2-reduced)

### 1.1 ADR 0005-Driven (see §0.3 above)
All edits in §0.3 are mandated by ADR 0005.

### 1.2 Internal Fixes (ACCEPT WITH FIX — Commit-only edits)

#### M1 — `cmt_fip_write_*` width mismatch
- **§1 notation**: Change `N_fip = SquashWidth × MaxDestRegs` to `N_fip = RmapSquashWidth × MaxDestRegs`. When `RmapSquashWidth < SquashWidth`, the skid buffer caps throughput.

#### M2 — `cmt_map_set_ack` width mismatch
- **§1.3**: Keep `cmt_map_set_ack` as 1-bit (atomic bundle ack). Add `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` output (per-slot data vector, not per-slot accept). Update RenameMap §2.2 to match.

#### M3 — `noCapableFU` MCE path underspecified
- **§3.2 step 7**: Replace "raise MCE and break" with: "Inject MCE fault on `head_inst`, set `head_inst.completed = 1`, follow §3.6 fault path (`cpu_trap`, `noSquashFromTC` critical section, `generateTrapEvent`, `TrapPending`). Break."

#### M4 — Missing trap state cleanup in §3.7
- **§3.7**: Append after `trapSquash` paragraph: clear `trapPending[tid]=0`, `trapInFlight[tid]=0`, `trapSquash[tid]=0`, `noSquashFromTC[tid]=0`, `bc_trap_pending[tid]=0`. (Matches C++ `squashFromTrap` at `commit.cc:544-549`.)

#### m3 — `trapCount` initialization
- **§3.6**: Fix `trapCount = trapLatency` (not `trapLatency - 1`). The authoritative latency is `trapLatency + 1` cycles per round-1 §4.2.

#### m1, m2, m5, m6 — Minor clarifications
- **§3.2**: Clarify `rob_retire_ack` semantics (m2: "request processed" not "at least one retired").
- **§3.10**: FIP drain during `ROBSquashing` (m5: full `N_free` bandwidth).
- **§3.7**: `bc_mispredict_inst` / `bc_squash_inst` timing (m6).
- **§3.9**: `bc_rob_empty` synthesis constraints (m1: `keep_combinational` directive, `set_max_delay = clock_period / 2`).

### 1.3 Clarifications (ACCEPT — no spec change needed)
- M7, m7, m8, m9: Documentation clarifications only.

---

## 2. FreeList Block Spec Changes (Detailed)

> Source: `docs/reviews/o3c2_response/FreeList_Review_Response.md` (Issues C1, C2, M1–M8, m1–m6)

### 2.1 ADR 0005-Driven (see §0.6 above)
Remove "deferred to RTL" labels; checkpoint storage/save/restore are now mandatory.

### 2.2 Bug Fixes

#### C1 — Count register double-write
- **§4.1/§4.2**: Restructure into single unified commit loop. Per-class `num_pops[c]` and `num_pushes[c]` accumulated first, then a single "Commit updated state" loop writes `head`, `tail`, and `count = prev_count + num_pushes − num_pops` atomically.

#### C2 — FIP buffer depth contradiction
- **§6.4**: Reconcile with ADR 0002. State: `FreeInProgressBufDepth = 2 × SquashWidth × MaxDestRegs` (with-backpressure design point per ADR 0002). `ROBSize × MaxDestRegs` is the no-backpressure worst case (not the chosen design). Add near-full threshold: `cmt_fip_full` asserted when `entries ≥ depth − SquashWidth × MaxDestRegs`. Add sufficiency proof.

#### M1 — Checkpoint restore availability timing
- **§4.4/§5.3b**: Keep N+1 (per ADR 0003, Pure Passive Pattern). Add qualification note: "N+1 assumes combinational FIFO read. RTL with registered-output SRAM incurs N+2; the Restore→forward-replay handoff must then be delayed by one cycle."

#### M2 — Missing Rename stall during checkpoint restore
- **§2.4/§4.4**: Add: "Rename is stalled from `fl_ckpt_restore_valid` assertion through `fl_ckpt_restore_done`, consistent with the save stall. Concurrent allocation/free during pointer restore is forbidden."

#### M3 — Per-class write-port limits for reclamation
- **§4.2**: Add paragraph mirroring §4.1: "When per-class reclamation demand exceeds available write ports, Commit is responsible for serializing across cycles."

#### M4 — SMT FIP drain thread arbitration policy
- **§8.8/§1.3**: Add: "When multiple threads' FIPs are ready, drain in round-robin order. A thread with a near-full FIP (`entries ≥ depth − SquashWidth × MaxDestRegs`) takes priority."

---

## 3. ROB Block Spec Changes (Detailed)

> Source: `docs/reviews/o3c2_response/ROB_Review_Response.md` (Issues C1–C7, M1–M6, m1–m8)

### 3.1 ADR 0005-Driven (see §0.2 above)
All edits in §0.2 are mandated by ADR 0005.

### 3.2 Bug Fixes

#### C1 — Missing `walk_in_progress` state variable
- **§2.1**: Add `replay_walk_in_progress[tid]` and `free_walk_in_progress[tid]` (1 bit each). Update abort predicate: `rob_squash_req && (replay_walk_in_progress[tid] || free_walk_in_progress[tid])`.

#### M2 — Recovery walk request synchronization
- **§1.3/§3.6**: Add note: "Rename issues `rob_squash_walk_req` in the same cycle Commit asserts `rob_squash_req` (per gem5 ref §2.7.5)."

#### M3 — Empty-ROB recovery walk completion
- **§3.6**: Add empty-ROB fast path: "When `count[tid] == 0` and `rob_squash_walk_req` is asserted, combinatorially assert `rob_replay_walk_done = 1` and `rob_free_walk_done = 1`."

#### m1 — `rob_squash_done` pulse vs level
- **§1.6/§3.5/§6.3**: Specify as one-cycle registered pulse on `ROBSquashing → Running` transition. Add reset row.

#### m2 — `rob_retire_ack` always asserted
- **§3.2**: Clarify: "means 'request processed' (always 1 when `rob_retire_req` asserted), not 'at least one retired.' Use `rob_retire_count_actual` for the latter."

#### m3 — `squashed_seqnum` reset to 0
- **§6.3**: Add note: "Valid seqnums start at 1; `squashed_seqnum[tid] = 0` is a 'no squash pending' sentinel."

#### m5 — Superseding squash resets both walk iterators
- **§6.2**: Enumerate all reset state: `squash_it`, `replay_walk_ptr`, `free_walk_ptr`, `squashed_seqnum`, `ckpt_seqNum`, `replay_walk_in_progress`, `free_walk_in_progress`.

---

## 4. RenameMap Block Spec Changes (Detailed)

> Source: `docs/reviews/o3c2_response/RenameMap_Review_Response.md` (Issues C1–C6, M1–M8, m1–m8)

### 4.1 ADR 0005-Driven (see §0.4 above)
All edits in §0.4 are mandated by ADR 0005.

### 4.2 Bug Fixes / Clarifications

#### C6 — Checkpoint invalidation after restore
- **§4.6 Phase 1**: Add: "After restoring checkpoint N, invalidate all slots `m` where `ckpt_valid[m] == 1 AND ckpt_tid[m] == tid AND ckpt_seqNum[m] > N.ckpt_seqNum` (set `ckpt_valid[m] = 0`). Required for nested mispredict recovery."

#### M1 — CAM lookup not specified
- **§4.6 Phase 1 step 1**: Specify: "Parallel CAM lookup across all `NumCheckpoints` slots: find the largest `ckpt_seqNum` such that `ckpt_valid[slot] == 1 AND ckpt_tid[slot] == tid AND ckpt_seqNum[slot] <= SQ`. If no match, this is an architectural impossibility (interval-counter safety net guarantees a match)."

#### M2 — `ckpt_tid` essential for SMT
- **§3.4**: Remove "for traceability only." Replace with: "`ckpt_tid[slot]` is ESSENTIAL for SMT correctness: the CAM lookup filters by `ckpt_tid[slot] == tid`."

#### M4 — Per-slot checkpoint arrays not exposed
- **§2.3**: Add outputs: `rmap_ckpt_seqnum[NumCheckpoints]`, `rmap_ckpt_tid[NumCheckpoints]`, `rmap_ckpt_valid[NumCheckpoints]`.

#### M6 — Allocation responsibility
- **§4.2**: Add note: "RenameMap internally calls `freeList.getReg()` (encapsulation hierarchy, matches gem5 `rename_map.cc:91`). `rmap_rename_new_phys_reg` is an OUTPUT."

#### M7 — Phase 2 write-port throttling
- **§4.6 Phase 2**: Add: "Throttled to `N_squash = RmapSquashWidth × MaxDestRegs` setEntry writes per cycle. Skid buffer from §7 buffers excess."

#### M8 — Slot allocation policy
- **§4.8**: Add: "Circular next-free pointer. On wrap-around past a still-valid slot, either stall or evict the oldest."

#### m1-m8 — Minor fixes
- m1: Pinned-counter restoration is IEW-owned (note in §4.6).
- m2: Rephrase `rmap_can_rename_result`.
- m3: Add `rmap_arch_verify_fail[MaxThreads]` (deferred-RTL).
- m4: Add SMT per-thread bank selection note.
- m5: Add arch_map read interface (linked to M6 Option B).
- m6: Align signal naming with gem5 ref.
- m7: Add bypass buffer reset note.
- m8: `rmap_ckpt_overflow` pulses only on actual save wrap-around.

---

## 5. Rename Block Spec Changes (Detailed)

> Source: `docs/reviews/o3c2_response/Rename_Review_Response.md` (Issues C1–C3, M1, m1–m12)

### 5.1 ADR 0005-Driven (see §0.5 above)
All edits in §0.5 are mandated by ADR 0005.

### 5.2 Bug Fixes

#### M1 — `rmap_bypass_stall` not checked in rename loop
- **§3.2**: Add as FIRST check: `if rmap_bypass_stall: blockThisCycle = true; block(tid); return`.

#### m1 — `RmapSquashWidth` undefined
- **§7**: Add `RmapSquashWidth | SquashWidth | RenameMap set_req width during squash. Defaults to SquashWidth.`

#### m2 — IEW block not in control flow
- **§3.1 Phase 1**: Add: "If `stalls[tid].iew` is asserted, enter `Blocked` and assert `bc_rename_block[tid]` (gem5 `rename.cc:1283`)."

#### m3 — `resumeSerialize` seqNum check
- **§3.8 step 2**: "Set `resumeSerialize[tid] = true` only if `serializeInst[tid]->seqNum <= squash_seq_num`; else clear and null (gem5 `rename.cc:387-399`)."

#### m4 — `SerializeStall` exit state
- **§6.3**: Change SerializeStall exit next-state to always `Unblocking`.

#### m5 — Shadow counters
- **§3.2**: Expand shadow-counter note: increment `instsInProgress`/`loadsInProgress`/`storesInProgress` on ROB insert; decrement by `bc_dispatched_to_*` from IEW.

#### m6 — `wroteToTimeBuffer`
- **§3.8**: Add `wroteToTimeBuffer = true` assertion during squash walk.

#### m7 — NOP IQ-bypass
- **§3.2**: Add note: "NOPs do not consume IQ entries. The `min_free` calculation conservatively counts all instructions."

#### m8 — FSM table transitions
- **§6.3**: Add rows: `Blocked → Squashing`, `Unblocking → Squashing`, `SerializeStall → Squashing`, `Running → Idle`.

#### m9 — Checkpoint signal naming
- **§1.3**: Standardize on `rmap_ckpt_save_id`/`rmap_ckpt_restore_id` (matches FreeList).

#### m10 — SMT thread arbitration
- **§7**: Add `RenameArbPolicy | RoundRobin | SMT thread selection policy. Masked by MaxThreads=1.`

#### m11 — SerializeInst re-queue
- **§3.6 step 5**: "Re-queue to `skidBuffer[tid].push_front()` if non-empty, else `insts[tid].push_front()` (gem5 `rename.cc:1435-1438`)."

#### m12 — `Running → Idle` transition
- **§6.3**: Add row: `Running | insts[tid] empty and no squash/block | Idle | —`.

---

## ADR Cross-Reference

| ADR | Title | Status under Round 2 |
|-----|-------|---------------------|
| 0001 | ROB Owns `youngest_seqnum` | Unchanged. |
| 0002 | FIP Buffer Sizing and Walk Back-pressure | Unchanged. `cmt_fip_full` back-pressures Phase 3. |
| 0003 | Checkpoint Save Atomicity | Unchanged. Applies to all checkpoint saves (now mandatory). |
| 0004 | ROB WB→Commit Latency = 1 Cycle | Unchanged. |
| **0005** | **Checkpoint Mandate + Forward Replay** | **NEW.** Supersedes round-1's deferral (CONTEXT.md #17) for all ROB sizes. Records: checkpoint mandate, forward replay, `prev_phys_reg` removal, `fe_branch_confidence_high` skip-on-high, simultaneous walks at CL, circular-next-free slot allocation, pre-rename capture, M6 Option B, Rename-owned scoreboard. |
