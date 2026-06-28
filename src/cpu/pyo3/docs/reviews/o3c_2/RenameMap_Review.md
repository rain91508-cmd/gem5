# RenameMap CL Block Spec — Review Report (Rev. 2)

**Spec reviewed:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/RenameMap_Block_Spec.md`
**References:**
- gem5 spec: `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_gem5/RenameMap_Block_Spec.md`
- Parent spec: `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/O3_Control_Spec.md`
- Sibling specs: `Rename_Block_Spec.md`, `FreeList_Block_Spec.md`, `Commit_Block_Spec.md`, `ROB_Block_Spec.md`
- C++ reference: `src/cpu/o3/rename_map.hh`, `src/cpu/o3/rename_map.cc`, `src/cpu/o3/rename.cc`

> **Revision note (Rev. 2):** This revision supersedes the prior review. The earlier draft treated checkpoints as "optional, deferred to RTL," recommended a youngest→oldest backward undo walk using `prevPhysReg`, and flagged pinned-write counter restoration as Critical. **All of these positions are now obsolete.** The CL model MUST implement multiple checkpoints, recovery uses a 3-phase forward replay over surviving entries (using `newPhysReg` only), and `prev_phys_reg` is REMOVED from the ROB entry format in favor of a 1-bit `allocated_new` flag. A new Frontend→Rename signal `fe_branch_confidence_high[MaxThreads]` is required to gate conditional-branch checkpoint saves.

---

## Executive Summary

The CL RenameMap spec provides a well-structured description of the register rename map for cycle-level hardware modeling. It correctly covers the core functionality: speculative map, architectural map, per-class SRAM banking, bypass write buffering, lookup/rename/setEntry operations, misc register handling, and FreeList-coordinated checkpoint save/restore.

**The spec's most significant deficiency is that it treats the checkpoint/squash subsystem as "optional, deferred to RTL."** This is incorrect: the CL model MUST implement multiple checkpoints exactly as RTL would, including the 3-phase forward-replay recovery mechanism (checkpoint restore → forward replay over surviving entries → free collection + invalidation over squashed entries). The spec must be updated to fully specify this mechanism. As written, the spec's §4.6 squash flow (backward undo walk using `prevPhysReg`) describes an OBSOLETE recovery approach that must be replaced end-to-end.

**Additional critical gaps:** (1) the new `fe_branch_confidence_high[MaxThreads]` Frontend→Rename signal used to gate conditional-branch checkpoint saves is entirely missing; (2) the ROB entry format still carries `prev_phys_reg` (which is no longer needed) and is missing the 1-bit `allocated_new` flag per destination (which is needed to skip pinned-register-reuse entries during free collection); (3) the checkpoint save conditions do not reflect the confidence-gating rule; (4) checkpoint invalidation of younger slots after restore is not specified.

On the positive side, the new understanding **simplifies** several previously Critical concerns. Pinned-write counter restoration during squash (former Critical issues C2/C3) is now a Minor concern: squashed instructions are SKIPPED (not undone) by the forward replay, and the pinned-counter increment-back is handled by gem5's `DynInst::setSquashed()` (an IEW/PhysRegFile concern, not a RenameMap concern). The forward replay uses `newPhysReg` only — `prevPhysReg` is no longer read from the ROB during recovery.

The spec is concise and appropriately scoped for CL modeling. Hardware-friendliness is good for the core map structures, but the checkpoint subsystem (a required hardware feature) needs much more rigorous specification.

**Overall assessment: The spec is a strong CL-level draft of the rename map storage and core operations, but its checkpoint/squash section is fundamentally underspecified and describes an obsolete recovery algorithm. It must be revised to mandate the multi-checkpoint forward-replay recovery mechanism, add the `fe_branch_confidence_high` signal, and replace `prev_phys_reg` with `allocated_new` in the ROB entry format.**

---

## 1. Coverage Analysis

### 1.1 Covered Functionality

| Feature | Covered? | Notes |
|---------|----------|-------|
| Per-class speculative map (7 renameable classes) | ✅ Yes | §3.1, per-class SRAM banking |
| Architectural (commit) shadow map | ✅ Yes | §3.2, separate SRAM, updated only on commit |
| Bypass write buffer for same-cycle RAW | ✅ Yes | §3.3, per-class CAM, priority encoding |
| `lookup()` — combinational read with bypass | ✅ Yes | §4.1 |
| `rename()` — allocate + remap with pinned-register handling | ✅ Yes | §4.2, includes pinned-reuse path |
| `setEntry()` — commit update (both maps) and squash update (spec only) | ✅ Yes | §4.3, with `cmt_map_is_commit` signal |
| Pinned-write counters (`numPinnedWrites`, `numPinnedWritesToComplete`) | ✅ Yes | §4.2, correctly identified as PhysRegFile metadata |
| `pinned` sticky flag | ✅ Yes | §4.2 note, correctly placed in PhysRegFile |
| Misc register identity mapping | ✅ Yes | §1.1, §4.4, `regFile.getMiscRegId()` path |
| FreeList capacity signals (`rmap_free_entries[]`, `rmap_can_rename_result`) | ✅ Yes | §2.1, §4.5 |
| Reset/initialization | ✅ Yes | §4.7, with FreeList ordering dependency |
| Atomic checkpoint save/restore with FreeList | ✅ Yes | §2.3, same-cycle assertion of rmap_ckpt_* + fl_ckpt_* |
| Bypass invalidation on checkpoint restore | ✅ Yes | §4.6 step 1 |
| SRAM write priority (commit > rename, squash never conflicts) | ✅ Yes | §3.3 note |
| Skid buffer for RmapSquashWidth < SquashWidth | ✅ Yes | §7 note |
| `rmap_bypass_stall` for buffer overflow | ✅ Yes | §2.1, §3.3 |

### 1.2 Gaps in Coverage

| Feature | Missing? | Severity |
|---------|----------|----------|
| **Multi-checkpoint support as a REQUIRED CL feature** | ❌ Missing | **Critical** — The spec treats checkpoints as optional/deferred to RTL. The CL model MUST implement multiple checkpoints exactly as RTL would. All "deferred to RTL" language for the checkpoint subsystem must be removed. |
| **3-phase forward-replay recovery mechanism** | ❌ Missing | **Critical** — Recovery must be: (1) checkpoint restore (atomic with FreeList, 1 cycle), (2) forward replay walking ROB from `ckpt_seqNum+1` to `SQ` (OLDEST→YOUNGEST), applying `setEntry(arch, newPhysReg)` to spec_map for each surviving instruction, (3) free collection + invalidation walking ROB entries with `seqNum > SQ` (any direction), pushing `newPhysReg` to FIP and marking `is_squashed=1`. The current §4.6 describes an obsolete backward undo walk using `prevPhysReg`. |
| **`fe_branch_confidence_high[MaxThreads]` Frontend→Rename signal** | ❌ Missing | **Critical** — New signal from Frontend indicating conditional-branch prediction confidence. Rename uses this to gate checkpoint save for conditional branches (high confidence = skip save). Required interface addition. |
| **Checkpoint save conditions with confidence gating** | ❌ Missing | **Critical** — Save conditions must be: (1) conditional branch renamed, BUT skip save if `fe_branch_confidence_high[tid]` is asserted; (2) indirect branch renamed (always save); (3) interval counter reaches `SquashCheckpointInterval` (always save, overrides confidence); (4) serialization point (always save). Not specified. |
| **Pre-rename capture timing for checkpoint save** | ❌ Missing | **Critical** — Checkpoint must capture state BEFORE the trigger instruction's destination registers are renamed. With ADR 0003: stall Rename → save (spec_map + FreeList, atomic) → resume Rename → rename trigger. `ckpt_seqNum` = trigger's seqNum. Not explicitly specified as pre-rename. |
| **`allocated_new` 1-bit flag per destination in ROB entry** | ❌ Missing | **Critical** — ROB entry currently stores `prev_phys_reg`; this must be REMOVED. Replace with 1-bit `allocated_new` flag set at rename: `newPhysReg != prevPhysReg ? 1 : 0`. Used during free collection to skip pinned-register reuse entries (no new register allocated). |
| **Checkpoint invalidation after restore** | ❌ Missing | **Critical** — After restoring checkpoint N, all checkpoints with `ckpt_seqNum > N.ckpt_seqNum` for the same thread must be invalidated (`ckpt_valid = 0`). Not specified. |
| **Checkpoint nearest-match CAM lookup** | ❌ Missing | Major — On squash, find checkpoint with largest `ckpt_seqNum` such that `ckpt_valid[slot] == 1 AND ckpt_tid[slot] == tid AND ckpt_seqNum[slot] <= SQ`. Parallel comparison across all slots. Not described. |
| **`rmap_ckpt_seqnum[NumCheckpoints]`, `rmap_ckpt_tid[NumCheckpoints]`, `rmap_ckpt_valid[NumCheckpoints]` per-slot arrays** | ❌ Missing | Major — Per-slot arrays needed for CAM lookup. Mentioned in §3.4 as internal state but not exposed in interface. |
| **Checkpoint trimming on commit (`bc_done_seqnum`)** | ❌ Missing | Minor — When Commit advances `doneSeqNum`, checkpoints with `seqNum <= doneSeqNum` are no longer needed. Trimming policy not specified. |
| **Per-thread ID for rename/lookup interfaces** | ⚠️ Partial | Minor — `rmap_set_thread` exists for squash, but rename/lookup interfaces lack an explicit thread selector signal. |
| **Architectural map read interface for Commit** | ❌ Missing | Minor — Spec states the arch map provides "a safe read port for Commit" but no read interface signals are defined. |
| **`rmap_arch_verify_fail` diagnostic signal** | ❌ Missing | Minor — Present in gem5 spec §3.1.2; the CL spec mentions the verification scan is deferred to RTL but omits the fault signal from the interface. |
| **`rmap_ckpt_overflow` semantics** | ⚠️ Partial | Minor — Pulse when oldest slot overwritten is described, but the interaction with `fe_branch_confidence_high`-gated saves (whether overflow is reported when a high-confidence branch is skipped) is not addressed. |

---

## 2. Correctness Analysis

### 2.1 Correct Aspects

1. **rename() algorithm** (§4.2) correctly matches gem5 C++ `SimpleRenameMap::rename()` (`rename_map.cc:71-104`): handles misc/InvalidRegClass identity mapping, pinned-register reuse with `decrNumPinnedWrites()`, normal FreeList allocation with pin counter initialization.

2. **lookup() algorithm** (§4.1) correctly matches gem5 C++ `UnifiedRenameMap::lookup()` (`rename_map.hh:231-243`): InvalidRegClass → `invalidPhysRegId`, MiscRegClass → `regFile.getMiscRegId()`, normal class → bypass then SRAM read.

3. **setEntry() algorithm** (§4.3) correctly matches gem5 C++ `UnifiedRenameMap::setEntry()` (`rename_map.hh:253-267`): class match assertion, misc register no-op, speculative map update, and conditional architectural map update.

4. **Commit/squash mutual exclusion** (§8 constraint 2) correctly notes that squash stalls the pipeline, preventing concurrent commit and squash `setEntry()` calls.

5. **Class match invariant** (§8 constraint 1) correctly asserts `phys_reg.classValue() == arch_reg.classValue()`.

6. **Atomic checkpoint capture** (§2.3) correctly requires same-cycle assertion of `rmap_ckpt_save_valid` and `fl_ckpt_save_valid` with matching slot ID.

7. **FreeList initialization ordering** (§4.7, §8 constraint 6) correctly specifies FreeList init before RenameMap init.

8. **Forward-replay direction (oldest→youngest for Phase 2)** — when the spec is updated to the new mechanism, this direction is correct because the replay re-applies surviving renames in program order so that the youngest surviving rename wins the `setEntry` for each arch register. This matches the program-order semantics of the surviving instructions between `ckpt_seqNum+1` and `SQ`.

9. **Phase 2 and Phase 3 access disjoint ROB regions** (surviving `seqNum <= SQ` vs squashed `seqNum > SQ`), so there are no SRAM port conflicts between the two replay/collection phases. This is a key hardware-friendliness property of the forward-replay approach.

### 2.2 Correctness Issues

**Issue C1 (Critical): Checkpoint subsystem treated as optional/deferred to RTL.**
- §2.3, §3.4, §4.8 repeatedly frame checkpoints as "deferred to RTL" or "optional." This is incorrect: the CL model MUST implement multiple checkpoints exactly as RTL would.
- All "deferred to RTL" language for the checkpoint subsystem (storage, save conditions, restore, invalidation, CAM lookup) must be removed and replaced with full CL-level specification.

**Issue C2 (Critical): Recovery mechanism described is OBSOLETE (backward undo with `prevPhysReg`).**
- §4.6 step 2 describes a backward undo walk: "Walk the ROB from the checkpoint sequence number (or from SQ if no checkpoint is used) toward the tail," issuing `setEntry(arch_reg, prevPhysReg)` to undo each instruction.
- This is the WRONG recovery mechanism. The correct mechanism is the 3-phase forward replay:
  - **Phase 1 — Checkpoint restore:** `spec_map = ckpt_snapshot`, atomic with FreeList restore. 1 cycle. Invalidate bypass buffer.
  - **Phase 2 — Forward replay (surviving entries):** Walk ROB from `ckpt_seqNum+1` to `SQ` (OLDEST→YOUNGEST). For each SURVIVING instruction (not squashed), apply `setEntry(arch, newPhysReg)` to spec_map. Direction matters: oldest→youngest ensures the youngest surviving rename wins per arch register.
  - **Phase 3 — Free collection + invalidation (squashed entries):** Walk ROB entries with `seqNum > SQ` (any direction — direction does NOT matter for this phase). For each SQUASHED entry where `allocated_new == 1`, push `newPhysReg` to FIP. Mark `is_squashed=1` on the ROB entry.
- The old "backward undo walk using `prevPhysReg`" is REPLACED by "forward replay using `newPhysReg`." Squashed instructions are simply SKIPPED in Phase 2 — their renames are never re-applied to the restored spec_map, which is the correct behavior because the checkpoint state already reflects the pre-squash speculative map at `ckpt_seqNum`.

**Issue C3 (Critical): Missing `fe_branch_confidence_high[MaxThreads]` signal.**
- The spec has no Frontend→Rename signal carrying conditional-branch prediction confidence.
- This signal is required to implement confidence-gated checkpoint saves: a conditional branch should trigger a save ONLY if `fe_branch_confidence_high[tid]` is deasserted. High-confidence branches (unlikely to mispredict) skip the checkpoint save to conserve checkpoint slots.
- The interface table (§2) must be extended with `fe_branch_confidence_high[MaxThreads]` (1 bit per thread, Frontend → Rename). Rename consumes it; RenameMap does not directly consume it (Rename drives the `rmap_ckpt_save_valid` based on it).

**Issue C4 (Critical): ROB entry format is wrong — `prev_phys_reg` must be removed, `allocated_new` flag must be added.**
- In the checkpoint + forward-replay scheme, `prevPhysReg` is never read from the ROB during recovery:
  - **Commit:** prevPhysReg is derived from `arch_map[arch]` read BEFORE the update, not from ROB. At commit: `old = arch_map[arch]; arch_map[arch] = newPhysReg; if (newPhysReg != old) FreeList.free(old);`
  - **Forward replay (Phase 2):** uses `newPhysReg` only.
  - **Free collection (Phase 3):** uses `newPhysReg` only (push to FIP), guarded by `allocated_new`.
  - **Scoreboard:** uses `newPhysReg` only.
- Therefore `prev_phys_reg` should be REMOVED from the ROB entry format.
- Replace it with a 1-bit `allocated_new` flag per destination, set at rename: `allocated_new = (newPhysReg != prevPhysReg) ? 1 : 0`. During Phase 3 free collection, this flag gates the FIP push (skip pinned-register-reuse entries where no new register was allocated).
- The spec must define this flag and document its semantics. (The actual ROB entry format is owned by ROB_Block_Spec.md, but RenameMap's consumption of it must be specified here as an interface contract.)

**Issue C5 (Critical): Checkpoint save conditions missing confidence gating and pre-rename capture semantics.**
- §4.8 lists checkpoint triggers but does not include confidence gating.
- The correct save conditions are:
  1. **Conditional branch** is renamed — BUT skip save if `fe_branch_confidence_high[tid]` is asserted (high confidence = unlikely to mispredict).
  2. **Indirect branch** is renamed (always save, no confidence gating).
  3. **Interval counter** reaches `SquashCheckpointInterval` (always save, overrides confidence — ensures a periodic safety net even if all branches are high-confidence).
  4. **Serialization point** (always save).
- The spec must also explicitly state the **pre-rename capture timing**: with ADR 0003, the save sequence is:
  1. Rename detects a conditional branch in the bundle.
  2. Check `fe_branch_confidence_high[tid]` — if high, skip checkpoint (unless interval/serialization triggers also fire this cycle).
  3. If save needed: stall Rename → save checkpoint (spec_map snapshot + FreeList snapshot, atomic) → resume Rename → rename the branch instruction.
  4. `ckpt_seqNum` = branch instruction's seqNum (the state captured is BEFORE this instruction's rename).
- Gap walk ranges derive from this: entries with `seqNum > ckpt_seqNum AND seqNum <= SQ` are surviving (Phase 2 forward replay); entries with `seqNum > SQ` are squashed (Phase 3 free collection).

**Issue C6 (Critical): Checkpoint restore does not specify invalidation of younger checkpoints.**
- After restoring checkpoint N, all checkpoints M with `M.ckpt_seqNum > N.ckpt_seqNum` for the same thread must be invalidated (`ckpt_valid = 0`).
- Without this, a subsequent nested mispredict might restore a checkpoint from the wrong (squashed) path.
- The spec describes the slot-overflow policy (oldest overwritten) but not restore-time invalidation.

**Issue M1 (Major): Checkpoint nearest-match CAM lookup not specified.**
- On squash, the spec must find the checkpoint with the largest `ckpt_seqNum` such that `ckpt_valid[slot] == 1 AND ckpt_tid[slot] == tid AND ckpt_seqNum[slot] <= SQ`. This is a parallel comparison across all `NumCheckpoints` slots.
- If no valid checkpoint exists with `ckpt_seqNum <= SQ`, recovery falls back to a full ROB walk (Phase 2 from the oldest in-flight instruction).
- The spec does not describe this lookup mechanism, the tid-matching requirement, or the fallback path.

**Issue M2 (Major): `ckpt_tid` described as "traceability only" but is essential for correctness.**
- §3.4 note says `ckpt_tid[slot]` is "metadata for traceability only." In SMT, it is **essential** for filtering checkpoints by thread during the nearest-match CAM search. If checkpoints from different threads are interleaved (globally unique slot IDs), restoring without tid matching would corrupt state.
- The note must be corrected.

**Issue M3 (Major): Checkpoint save/restore latency underspecified for the multi-checkpoint scheme.**
- The §5 table says checkpoint save and restore are "1-cycle registered." For the CL model with immediate-update arrays, this is acceptable.
- However, the spec must also specify:
  - The 1-cycle latency applies to BOTH RenameMap and FreeList save/restore (asserted together, completed together per ADR 0003).
  - `rmap_ckpt_save_done` / `fl_ckpt_save_done` and `rmap_ckpt_restore_done` / `fl_ckpt_restore_done` are 1-cycle-latency responses.
- For RTL, multi-cycle per-class banking is expected (reference gem5 spec §4.1), but this is a CL-model timing decision and does not need RTL detail in the CL spec.

**Issue M4 (Major): Per-slot checkpoint arrays not exposed in interface.**
- §3.4 mentions internal `ckpt_seqNum[slot]`, `ckpt_tid[slot]`, `ckpt_valid[slot]` arrays, but the interface (§2) does not expose `rmap_ckpt_seqnum[NumCheckpoints]`, `rmap_ckpt_tid[NumCheckpoints]`, `rmap_ckpt_valid[NumCheckpoints]` as observable signals.
- These are needed so Rename (the orchestrator) can drive the CAM lookup and so the checker can verify per-slot state. They should be added to the interface (RenameMap → Rename output, or RenameMap internal state exposed for verification).

**Issue M5 (Major): `scoreboard.setReg(newPhysReg)` scope during forward replay.**
- In the new 3-phase recovery:
  - **Phase 2 (forward replay of surviving entries):** does NOT call scoreboard.setReg — the surviving instructions' `newPhysReg` mappings remain in-flight and their scoreboard state is preserved (they were already `unsetReg`'d at their original rename).
  - **Phase 3 (free collection of squashed entries):** the squashed `newPhysReg` is being returned to FreeList via FIP. Whether scoreboard.setReg is called for these is an IEW concern (when the physical register is actually freed and re-allocated). The RenameMap spec should clarify that it does NOT drive scoreboard during Phase 3; this is owned by IEW/PhysRegFile via `DynInst::setSquashed()`.
- The old §4.6 step 3 text about scoreboard.setReg is now misleading and should be removed or moved to the appropriate block spec.

**Issue M6 (Major): RenameMap/FreeList allocation responsibility ambiguous.**
- §4.2 pseudocode shows `freeList.getReg()` inside `rename()`, suggesting RenameMap calls FreeList directly.
- But §2 signal interfaces do not include a RenameMap→FreeList allocation interface; Rename drives FreeList directly (`fl_alloc_req_*`).
- It is unclear whether `rmap_rename_new_phys_reg` is an input to or output from RenameMap.rename().
- This ambiguity is unchanged from the prior review and must be resolved (see Recommendations).

**Issue m1 (Minor): Pinned-write counter restoration during squash.**
- Previously flagged Critical. **Downgraded to Minor.**
- In the forward-replay scheme, squashed instructions are SKIPPED entirely (their renames are never re-applied to the restored spec_map). For pinned-register-reuse entries (`newPhysReg == prevPhysReg`): no map change occurred, no register was allocated, nothing to undo. The `allocated_new=0` flag prevents pushing to FIP.
- The only remaining concern: if a pinned register had `decrNumPinnedWrites()` called during rename and the instruction is squashed, the counter must be restored. This is handled by the ROB invalidation marking the instruction as squashed (gem5's `DynInst::setSquashed()` calls `incrNumPinnedWrites()`). This is an IEW/PhysRegFile concern, not a RenameMap concern.
- No action required in the RenameMap spec beyond a brief note acknowledging this is owned by IEW.

**Issue m2 (Minor): `rmap_can_rename_result` polarity documentation.**
- §2.1 says the signal is: "True when every renameable class has at least one free register (`AND_over_c fl_alloc_empty[c] == 0`)"
- This is correct but the expression is ambiguous. A rephrasing ("AND of (NOT fl_alloc_empty[c]) for all c") would clarify.

**Issue m3 (Minor): Missing `rmap_arch_verify_fail` signal in interface.**
- The gem5 spec §3.1.2 defines this diagnostic signal (1 bit per thread, RenameMap → Commit/ROB). The CL spec omits it from the interface table.

**Issue m4 (Minor): Missing thread ID for rename/lookup interfaces.**
- `rmap_set_thread` provides thread selection for squash setEntry, but rename and lookup interfaces lack an explicit thread ID signal. In SMT, these must also select the correct per-thread map bank.

**Issue m5 (Minor): Missing architectural map read interface.**
- The spec states the arch map provides a "safe read port for Commit," but no read interface signals are defined. The Commit spec uses ROB-carried physDestReg values rather than reading RenameMap, so this may be intentional, but the §3.2 text is misleading.

**Issue m6 (Minor): Checkpoint response signal naming inconsistency with gem5 spec.**
- CL spec names response `rmap_ckpt_save_id` / `rmap_ckpt_restore_id`; gem5 spec names them `rmap_ckpt_save_done_id` / `rmap_ckpt_restore_done_id`. Minor naming difference but may cause cross-block confusion.

**Issue m7 (Minor): No bypass buffer clearing on reset mentioned in §3.3 text.**
- §4.7 reset pseudocode correctly clears bypass buffer entries, but §3.3 description doesn't mention reset clearing. Trivial.

**Obsolete issues (resolved by the new understanding, retained here for traceability):**

| Prior ID | Prior Title | Status |
|----------|-------------|--------|
| Old C1 | "ROB walk direction wrong/ambiguous" (youngest→oldest backward undo) | **OBSOLETE** — replaced by forward replay (Phase 2 walks oldest→youngest applying `newPhysReg`). The prior "youngest→oldest backward undo using `prevPhysReg`" recommendation is itself obsolete; the entire backward-undo approach is replaced. |
| Old C2 | "Pinned-write counter restoration missing in squash flow" | **DOWNGRADED to Minor (m1)** — squashed instructions are skipped by forward replay; counter restoration is handled by IEW via `DynInst::setSquashed()`. |
| Old C3 | "Pinned-write counters not restored after checkpoint restore" | **DOWNGRADED to Minor (m1)** — same rationale as old C2. |
| Old C4 | "Checkpoint save timing inconsistent (pre vs post rename)" | **RESOLVED by spec** — pre-rename capture is the correct and required approach (Issue C5 above). The prior ambiguity is removed. |

---

## 3. Consistency Analysis

### 3.1 Internal Consistency

The RenameMap spec's core map/storage sections are largely internally consistent:
- Signal naming conventions (`rmap_*` for Rename, `cmt_map_*` for Commit, `*_valid`/`*_ack` handshake) are consistent throughout §2.
- Per-class banking is consistently applied to spec_map, arch_map, bypass buffers, and FreeList wiring.
- Timing models (combinational lookup, registered writes) are consistent across §4 and §5.

**However, the checkpoint/squash sections are internally inconsistent with the rest of the spec:**
- §4.6 describes an obsolete backward-undo walk, while §2.3 / §3.4 set up the infrastructure (multiple slots, atomic save/restore) that should be used for the forward-replay approach. The two sections describe incompatible recovery models.
- The "deferred to RTL" language in §2.3, §3.4, §4.8 is inconsistent with the actual CL-modeling requirement that checkpoints be implemented.
- The ROB entry format implied by §4.6 (carrying `prevPhysReg`) is inconsistent with the checkpoint+forward-replay design (which needs only `newPhysReg` + `allocated_new`).

### 3.2 Consistency with O3_Control_Spec.md

| Aspect | RenameMap spec | O3_Control spec | Consistent? |
|--------|---------------|-----------------|-------------|
| Three-map view (speculative, architectural, checkpoint) | §1 | §2.2 | ✅ Yes |
| RenameMap as shared resource (not pipeline stage) | §1 | §1.4 | ✅ Yes |
| Atomic checkpoint save/restore with FreeList | §2.3 | (implied by ADR 0003) | ✅ Yes |
| Checkpoint as REQUIRED CL feature | "deferred to RTL" ❌ | (TBD — must mandate) | ❌ **Inconsistent** — RenameMap spec must be updated to match the requirement that checkpoints are implemented in CL |
| `cmt_map_is_commit` distinguishing commit vs squash writes | §2.2 | Implied by setEntry at commit | ✅ Yes |
| Architectural map updated only by commit | §3.2 | §2.2 | ✅ Yes |

### 3.3 Consistency with Rename_Block_Spec.md

| Aspect | RenameMap spec | Rename spec | Consistent? |
|--------|---------------|-------------|-------------|
| Recovery mechanism (forward replay vs backward undo) | §4.6: backward undo ❌ | (must be updated to forward replay) | ❌ **Inconsistent** — both specs must be updated to the 3-phase forward replay |
| `prev_phys_reg` in ROB | implied by §4.6 ❌ | (must be removed) | ❌ **Inconsistent** — must be replaced with `allocated_new` |
| `fe_branch_confidence_high` consumption | Missing ❌ | (must be added as Rename input) | ❌ **Inconsistent** — both specs must add the signal |
| Checkpoint save atomicity with FreeList (same cycle, same ID) | §2.3 | §3.9 | ✅ Yes |
| Rename stalled during checkpoint save (ADR 0003) | §2.3 note, §5 | §3.9 | ✅ Yes |
| Pre-rename capture timing | "is renamed" (ambiguous) ❌ | §3.9 "before" | ❌ **Inconsistent** — RenameMap must explicitly state pre-rename capture |
| Signal naming (rmap_set_thread, rmap_ckpt_*, etc.) | §2.1, §2.3 | §1.2, §1.6, §1.8 | ✅ Yes |
| N_squash = RmapSquashWidth × MaxDestRegs | §2 (Notation) | §16 (Notation) | ✅ Yes |
| FIP write interface (cmt_fip_write_*) | §4.6 step 3 | §1.8 | ✅ Yes |

### 3.4 Consistency with FreeList_Block_Spec.md

| Aspect | RenameMap spec | FreeList spec | Consistent? |
|--------|---------------|---------------|-------------|
| ADR 0003: 1-cycle registered save/restore, Rename stalled | §2.3 note, §5 | §2.4, §4.3, §5.3 | ✅ Yes |
| Atomic save/restore with same slot ID | §2.3 | §2.4 | ✅ Yes |
| Globally unique slot IDs (no per-thread dimension) | §3.4 note | §2.4 | ✅ Yes |
| ckpt_valid owned per-block; RenameMap stores map+seqNum+tid; FreeList stores head/tail/count | §3.4 | §3.2 | ✅ Yes |
| fl_ckpt_save_done / fl_ckpt_restore_done 1-cycle latency | §2.3 | §5.3 | ✅ Yes |

### 3.5 Deviation from gem5 C++ (Intentional Hardware Additions)

The following features are **not present in gem5 C++** but are **hardware additions** documented in the gem5 block spec:

1. **Architectural map**: gem5 C++ `SimpleRenameMap` has only one `map` vector (`rename_map.hh:76`). The architectural (commit) map is a hardware addition for verification and Commit port isolation. The CL spec correctly includes this.

2. **Checkpoint save/restore (multiple checkpoints)**: gem5 C++ uses a `historyBuffer` (list of `RenameHistory` entries in `rename.cc`) walked from youngest to oldest during `doSquash()`. It does NOT implement map checkpointing. **In the new understanding, checkpoint-based recovery is a REQUIRED CL feature** (not optional, not deferred to RTL). The CL model implements multiple checkpoints exactly as RTL would. The forward-replay recovery (Phase 2) replaces gem5's backward history-buffer walk; the free-collection phase (Phase 3) handles squashed-entry register freeing via FIP.

3. **`prevPhysReg` removal from ROB**: gem5 C++ `RenameHistory` carries both `newPhysReg` and `prevPhysReg`. In the checkpoint+forward-replay scheme, `prevPhysReg` is NOT needed in the ROB entry — commit derives it from `arch_map[arch]`, and recovery uses only `newPhysReg`. The 1-bit `allocated_new` flag replaces it.

4. **`fe_branch_confidence_high` signal**: not present in gem5 C++ (gem5 has no per-branch confidence gating). This is a hardware optimization to conserve checkpoint slots by skipping saves for high-confidence branches. Required addition.

5. **Bypass write buffer**: gem5 C++ uses immediate-update `std::vector` writes; the bypass buffer models registered SRAM write behavior in hardware. The CL spec correctly includes this.

These are all **documented, intentional deviations** from the software model for hardware implementation.

---

## 4. Hardware-Friendliness

### 4.1 Strengths

1. **Per-class SRAM banking** (§3.1, §3.2): Maps are organized as per-class SRAM banks with independent read/write ports, which is essential for high-frequency implementation.

2. **Bypass write buffer** (§3.3): Per-class CAM structure for same-cycle read-after-write forwarding is correctly specified, including depth sizing, priority encoding (setEntry > rename), and stall-on-overflow semantics.

3. **Separate architectural map SRAM** (§3.2): Avoids port contention between Commit reads/writes and Rename lookups/writes. The parallel write from Commit (driving both SRAMs simultaneously when `cmt_map_is_commit` is asserted) is correctly described.

4. **Port parameterization** (§2): The spec correctly defines `N_rename`, `N_lookup`, `N_squash`, `N_commit` as vectorized signal widths, enabling synthesis-time port width configuration.

5. **Write priority rules** (§3.3 note): Commit > rename priority, with rename stalling on conflict, correctly models SRAM write arbitration.

6. **RmapSquashWidth decoupling** (§2 Notation, §7): Separating ROB squash width from RenameMap write port consumption rate (with skid buffer) allows area-performance trade-offs.

7. **Disjoint Phase 2 / Phase 3 ROB regions**: In the forward-replay approach, Phase 2 (surviving entries, `seqNum <= SQ`) and Phase 3 (squashed entries, `seqNum > SQ`) access disjoint ROB regions. There are no SRAM port conflicts between the two phases, allowing them to be pipelined or parallelized if desired.

8. **`allocated_new` 1-bit flag is hardware-cheap**: Replacing `prev_phys_reg` (a full physical-register-ID-width field, e.g., 7-9 bits per destination) with a 1-bit `allocated_new` flag per destination significantly reduces ROB entry width. This is a substantial area saving across the full ROB.

### 4.2 Areas for Improvement

1. **Checkpoint SRAM port design**: The spec says checkpoint restore is "1-cycle registered" (§5), which for 7 classes × 64 entries × 9 bits = 4,032 bits per thread requires an extremely wide write port. For CL modeling, 1-cycle is acceptable, but the spec should more clearly separate CL-model timing from RTL-expected timing. RTL implementations will use multi-cycle per-class banking (8 cycles) or bandwidth-limited restore (28 cycles).

2. **No read-port specification for architectural map**: While §3.2 says the arch map provides a "safe read port for Commit," no read interface signals are defined. If the verification scan (deferred to RTL) requires reading the arch map, a read port specification is needed.

3. **Bypass buffer clearing on checkpoint restore**: The spec correctly says to invalidate bypass entries (§4.6 step 1), but does not specify whether this is a dedicated clear port or uses the generation-counter approach described in gem5 spec §2.3.1.

4. **Forward replay write-port demand**: Phase 2 forward replay issues `setEntry(arch, newPhysReg)` for each surviving destination. The number of surviving entries between `ckpt_seqNum+1` and `SQ` can be large (potentially the full ROB occupancy). The spec should clarify how this is throttled against the available `N_squash` write ports (likely the same skid-buffer mechanism as the old squash walk, but the throughput math differs because the surviving range may be larger than `SquashWidth`).

5. **`fe_branch_confidence_high` routing**: The new signal must be routed from Frontend to Rename. The spec should note the timing requirement (available at the cycle the conditional branch enters Rename) and whether it is per-instruction or per-thread-constant.

---

## 5. Conciseness

The CL spec is **appropriately concise for a CL implementation document** for the core map/storage sections:

- ✅ No legacy functions, change history, or revision logs included.
- ✅ Implementation notes are clearly marked as implementation deviations rather than cluttering the normative spec.
- ✅ The spec focuses on what the CL model needs: data structures, algorithms, interfaces, and constraints.
- ✅ No extraneous area budgets, critical path analyses, or pipeline diagrams that belong in an RTL-level spec.

**However, the checkpoint/squash sections are UNDER-specified rather than appropriately concise.** Conciseness is a virtue only when the omitted detail is implementation-obvious or genuinely belongs in RTL. The checkpoint subsystem is a REQUIRED CL feature whose recovery algorithm is non-obvious (3-phase forward replay with specific direction and gating rules). The current §4.6 is too terse to serve as a correct CL implementation guide and must be expanded.

**Minor observation**: The §3.5 wiring dependencies table includes only one entry (`regFile`). The per-class FreeList pointer wiring (implicit via signal naming) could be mentioned but is not necessary.

---

## 6. Checkpoint/Squash Mechanism (DETAILED)

This is the most critical area. The prior review's analysis of backward-undo walks is OBSOLETE. The following subsections describe the REQUIRED forward-replay mechanism.

### 6.1 Checkpoint Identification

**Spec says**: §3.4 defines `ckpt_seqNum[slot]`, `ckpt_tid[slot]`, `ckpt_valid[slot]`. Checkpoints are triggered when a branch is renamed or interval counter fires (§4.8).

**Required updates**:

1. **Checkpoint selection on restore (nearest-match CAM)**: On squash, find the checkpoint with the largest `ckpt_seqNum` such that `ckpt_valid[slot] == 1 AND ckpt_tid[slot] == tid AND ckpt_seqNum[slot] <= SQ`. This is a parallel comparison across all `NumCheckpoints` slots. If no valid checkpoint matches, fall back to a full ROB walk (Phase 2 from the oldest in-flight instruction; Phase 1 is a no-op).

2. **`ckpt_seqNum` semantics**: `ckpt_seqNum` = the seqNum of the trigger instruction whose pre-rename state was captured. The captured state reflects the spec_map BEFORE that instruction's destination was renamed. Therefore:
   - Phase 2 (forward replay of surviving entries) covers ROB entries with `ckpt_seqNum < seqNum <= SQ` (entries renamed AFTER the checkpoint was taken, up to and including the squash-point instruction).
   - Phase 3 (free collection of squashed entries) covers ROB entries with `seqNum > SQ` (entries younger than the squash point).

3. **Per-slot arrays must be exposed**: `rmap_ckpt_seqnum[NumCheckpoints]`, `rmap_ckpt_tid[NumCheckpoints]`, `rmap_ckpt_valid[NumCheckpoints]` must be added to the interface so Rename can drive the CAM lookup and so the checker can verify per-slot state.

4. **No ROB index checkpointing**: Sequence numbers (not ROB indices) are used, which is correct and matches gem5's seqNum-based squash.

### 6.2 Atomic Save/Restore with FreeList

**Spec says**: §2.3 states that Rename asserts `rmap_ckpt_save_valid` + `fl_ckpt_save_valid` in the same cycle with the same slot ID; same for restore. Per ADR 0003, save is a 1-cycle registered operation with Rename stalled.

**Analysis**:
- ✅ Atomicity is correctly specified. Same-cycle assertion with matching slot ID ensures both structures capture a consistent state.
- ✅ Rename stall during save (ADR 0003) guarantees no concurrent rename/free/commit operations modify state during capture. This is simpler than the snapshot-buffer approach and is appropriate for CL modeling.
- ✅ The 1-cycle latency applies to BOTH RenameMap and FreeList save/restore. `rmap_ckpt_save_done` / `fl_ckpt_save_done` and `rmap_ckpt_restore_done` / `fl_ckpt_restore_done` are 1-cycle-latency responses asserted together.
- ✅ Since ADR 0003 stalls Rename during save, there are no pending bypass writes at the save point. The stale-SRAM issue does not apply. This is a valid simplification.

### 6.3 Checkpoint Save Conditions (NEW — with confidence gating)

**Required save conditions** (must replace §4.8):

1. **Conditional branch renamed** — BUT skip save if `fe_branch_confidence_high[tid]` is asserted.
   - Detection: Rename identifies a conditional branch in the bundle.
   - Confidence check: read `fe_branch_confidence_high[tid]`. If high, skip the checkpoint save for this branch (unless conditions 3 or 4 also fire this cycle).
   - If save needed: stall Rename → save checkpoint → resume Rename → rename the branch.

2. **Indirect branch renamed** — always save. No confidence gating. (Indirect-branch targets are harder to predict; always checkpoint.)

3. **Interval counter reaches `SquashCheckpointInterval`** — always save. This is a periodic safety net ensuring that even if all branches in a window are high-confidence (and thus skipped), there is still a recent checkpoint to bound the worst-case replay distance. Overrides confidence gating.

4. **Serialization point** — always save. (e.g., memory-ordering fences, serializing instructions.)

**Pre-rename capture**: In all cases, the checkpoint captures state BEFORE the trigger instruction's destination registers are renamed. With ADR 0003:
1. Rename detects trigger condition (conditional branch / indirect branch / interval / serialization).
2. (Conditional branches only) Check `fe_branch_confidence_high[tid]` — if high AND no interval/serialization trigger this cycle, skip save.
3. Stall Rename → save checkpoint (spec_map snapshot + FreeList snapshot, atomic) → resume Rename → rename the trigger instruction.
4. `ckpt_seqNum` = trigger instruction's seqNum.

### 6.4 Restore Sequence (NEW — 3-phase forward replay)

**Required restore sequence** (must replace §4.6):

**Phase 1 — Checkpoint restore (1 cycle, atomic with FreeList):**
1. Find nearest checkpoint: parallel CAM lookup, `ckpt_valid[slot] == 1 AND ckpt_tid[slot] == tid AND ckpt_seqNum[slot] <= SQ`, select maximum `ckpt_seqNum`. If none, skip to Phase 2 with no checkpoint restore (full ROB walk).
2. Restore `spec_map` from checkpoint snapshot.
3. Restore FreeList state (head/tail/count) atomically.
4. Invalidate bypass buffer (stale entries must not be forwarded).
5. Record `ckpt_seqNum` of the restored checkpoint for Phase 2 range.

**Phase 2 — Forward replay of surviving entries (OLDEST → YOUNGEST):**
1. Walk ROB from `ckpt_seqNum+1` to `SQ` (inclusive), in program order (oldest → youngest).
2. For each SURVIVING instruction (not squashed), for each destination register:
   - Apply `setEntry(arch, newPhysReg)` to spec_map.
3. Direction matters: oldest → youngest ensures the youngest surviving rename wins per arch register (last-write-wins in program order).
4. Squashed instructions are SKIPPED — their renames are never re-applied. (This is the key simplification over backward undo: there is nothing to "undo," only surviving renames to "re-apply" on top of the restored checkpoint state.)
5. No FIP push, no scoreboard interaction in Phase 2.

**Phase 3 — Free collection + invalidation (any direction):**
1. Walk ROB entries with `seqNum > SQ` (squashed entries). Direction does NOT matter for this phase (each entry is independent — we are collecting registers to free, not constructing a map).
2. For each SQUASHED entry, for each destination register:
   - If `allocated_new == 1`: push `newPhysReg` to FIP (these registers were allocated on the wrong path and must be returned to FreeList).
   - If `allocated_new == 0` (pinned-register reuse, `newPhysReg == prevPhysReg`): skip — no register was allocated, nothing to free.
3. Mark each squashed ROB entry `is_squashed = 1` (so IEW and downstream stages handle the squash appropriately, including pinned-counter restoration via `DynInst::setSquashed()`).
4. Scoreboard interactions for squashed physical registers are owned by IEW/PhysRegFile, NOT by RenameMap.

**Key properties of the forward-replay approach**:
- Phase 2 and Phase 3 access disjoint ROB regions (`seqNum <= SQ` vs `seqNum > SQ`), so there are no SRAM port conflicts between them.
- `prevPhysReg` is NEVER read from the ROB during recovery. Commit derives it from `arch_map[arch]`; recovery uses only `newPhysReg`.
- Squashed instructions are skipped, not undone. This eliminates the entire class of "undo" correctness concerns (former Critical issues C2/C3 about pinned-counter restoration during undo).
- Pinned-register-reuse entries (`allocated_new == 0`) are correctly skipped in Phase 3 because no register was allocated.

**"Merge with architectural map"**: There is no explicit "merge with architectural map" step, and none is needed. The architectural map is NEVER modified by squash recovery (only by commit). After recovery, the committed prefix of the speculative map naturally matches the architectural map because committed entries were written by commit `setEntry()` with `cmt_map_is_commit=1` (which also writes the architectural map). The architectural map serves as a verification anchor, not a recovery starting point.

### 6.5 Pinned-Write Counter Interaction with Checkpoints (SIMPLIFIED)

The prior review flagged this as Critical (old C2/C3). It is now **Minor (m1)** because the forward-replay approach eliminates the undo concern:

**During normal rename** (§4.2):
- New allocation (`newPhysReg != prevPhysReg`): `new.numPinnedWrites = arch_reg.numPinnedWrites; new.numPinnedWritesToComplete = arch_reg.numPinnedWrites + 1;` Set `allocated_new = 1`.
- Pinned reuse (`newPhysReg == prevPhysReg`): `new.decrNumPinnedWrites()`. Set `allocated_new = 0`. (No allocation, no map change.)

**During Phase 2 (forward replay of surviving entries)**:
- Surviving instructions' renames are re-applied to spec_map via `setEntry(arch, newPhysReg)`. No pinned-counter interaction (the original rename's `decrNumPinnedWrites()` for pinned-reuse entries is still valid because the instruction is surviving — its rename effect persists).

**During Phase 3 (free collection of squashed entries)**:
- For entries with `allocated_new == 1`: `newPhysReg` is pushed to FIP. When re-allocated later, `setNumPinnedWrites()` / `setNumPinnedWritesToComplete()` overwrite the counters → safe.
- For entries with `allocated_new == 0` (pinned reuse): no FIP push, no register freed. The pinned register's counter was decremented during the (now-squashed) rename. **The counter must be restored.** This is handled by the ROB invalidation marking the instruction as squashed — gem5's `DynInst::setSquashed()` calls `incrNumPinnedWrites()` for all pinned destination registers (and `incrNumPinnedWritesToComplete()` if the register was written). **This is an IEW/PhysRegFile concern, not a RenameMap concern.** The RenameMap spec needs only a brief note acknowledging the handoff.

**During checkpoint restore**:
- FreeList restore returns post-checkpoint allocations to the free pool. Their pin counters are stale but will be overwritten on re-allocation → safe.
- Pre-checkpoint in-flight pinned registers: their counters retain checkpoint-time values (they were not modified by the restore). If any were decremented by pinned-reuse instructions between checkpoint and squash (and those instructions are squashed), the Phase 3 marking + `DynInst::setSquashed()` handles the increment-back → safe (owned by IEW).
- The `pinned` sticky flag: set when a register is first allocated with non-zero numPinnedWrites, never cleared. Checkpoint restore does not change allocation history → safe.

### 6.6 Multiple Checkpoints and LIFO Nested Recovery

The spec supports multiple checkpoints (NumCheckpoints = 8–16, §7). With the required invalidation-after-restore rule (Issue C6), nested mispredict recovery works correctly:

**Expected behavior for nested branches**:
1. Outer branch at seqNum 100 → checkpoint saved to slot 0 (`ckpt_seqNum=100`, `ckpt_valid=1`).
2. Inner branch at seqNum 200 → checkpoint saved to slot 1 (`ckpt_seqNum=200`, `ckpt_valid=1`).
3. Mispredict at inner branch (SQ=200):
   - CAM lookup: largest `ckpt_seqNum <= 200` for tid → slot 1 (`ckpt_seqNum=200`).
   - Phase 1: restore slot 1. Invalidate slots with `ckpt_seqNum > 200` (none in this case).
   - Phase 2: forward replay entries with `200 < seqNum <= 200` (none — the squash point is the checkpoint trigger itself).
   - Phase 3: free collection for entries with `seqNum > 200`.
4. If outer branch mispredicts (SQ=100) while inner is in flight:
   - CAM lookup: largest `ckpt_seqNum <= 100` for tid → slot 0 (`ckpt_seqNum=100`).
   - Phase 1: restore slot 0. **Invalidate slots with `ckpt_seqNum > 100` for tid → slot 1 invalidated** (`ckpt_valid[1] = 0`).
   - Phase 2: forward replay entries with `100 < seqNum <= 100` (none).
   - Phase 3: free collection for entries with `seqNum > 100` (includes the inner branch's instructions).

**Required spec additions**:
- ❌ Invalidation of younger checkpoints on restore (Issue C6).
- ❌ CAM lookup algorithm (Issue M1).
- ❌ Per-slot `ckpt_tid` filtering (Issue M2).
- ⚠️ Slot allocation policy for new saves: when free slots exist, use the next slot in circular order. The overflow policy (overwrite oldest) is specified (§4.8) but the normal allocation policy is not.

### 6.7 Checkpoint Overflow Policy

The spec correctly describes the oldest-overwrite policy (§4.8) with `rmap_ckpt_overflow` pulse. This is consistent with gem5 spec §2.9. When the oldest checkpoint is overwritten, subsequent recovery for a mispredict older than that checkpoint falls back to a longer Phase 2 replay (or full ROB walk if no checkpoint matches), which is correct.

---

## 7. Cross-Block Cooperation

### 7.1 RenameMap ↔ Rename

| Cooperation Point | Spec Status | Notes |
|-------------------|-------------|-------|
| lookup() for source registers | ✅ §4.1, §6.1 | Combinational with bypass |
| rename() for destination registers | ✅ §4.2, §6.1 | FreeList allocation via Rename (not directly from RenameMap) |
| FreeList capacity check | ✅ §4.5, §2.1 | rmap_free_entries[] pass-through, rmap_can_rename_result coarse check |
| Squash setEntry() (Phase 2 forward replay) | ❌ §4.6 obsolete | Rename drives rmap_set_* signals for Phase 2 surviving-entry replay; RenameMap acknowledges via rmap_set_resp_done. Spec must be updated to describe forward replay, not backward undo. |
| Checkpoint save/restore | ✅ §2.3 | Rename drives rmap_ckpt_*; RenameMap responds with done/overflow |
| `fe_branch_confidence_high` consumption | ❌ Missing | Rename consumes this signal to gate conditional-branch checkpoint saves. Must be added to Rename's input interface. |
| rmap_set_thread for SMT squash | ✅ §2.1 | Correctly provided |
| Thread ID for rename/lookup | ⚠️ Missing | No explicit tid signal on rmap_rename_* or rmap_lookup_*; presumably implicit or per-thread bank selection |
| Bypass stall | ✅ §2.1 | rmap_bypass_stall back-pressures Rename |

### 7.2 RenameMap ↔ Commit

| Cooperation Point | Spec Status | Notes |
|-------------------|-------------|-------|
| Commit setEntry() (cmt_map_is_commit=1) | ✅ §2.2, §4.3, §6.2 | Updates both speculative and architectural maps |
| Commit → FreeList free (prevPhysReg from arch_map) | ✅ (new understanding) | Commit derives prevPhysReg from `arch_map[arch]` read BEFORE update, not from ROB. RenameMap not involved in the free; Commit drives cmt_fl_free_req directly per O3_Control §3.5. |
| FIP buffer protocol (Phase 3) | ✅ §4.6 step 3 | Rename writes FIP via cmt_fip_write_* for squashed entries with `allocated_new == 1` (Rename→Commit signal, not RenameMap) |
| Mutual exclusion commit/squash | ✅ §8 constraint 2 | Correctly specified |
| Commit priority on write conflict | ✅ §3.3 note | Commit wins; rename stalls/retry |

### 7.3 RenameMap ↔ FreeList

| Cooperation Point | Spec Status | Notes |
|-------------------|-------------|-------|
| Per-class FreeList wiring | ✅ §1.1, implicitly by class indexing | Rename drives fl_alloc_req directly; RenameMap passes through free counts |
| rmap_free_entries[] = FreeList counts | ✅ §2.1, §4.5 | Pass-through signals |
| Atomic checkpoint save/restore | ✅ §2.3 | Same cycle, same slot ID; per ADR 0003 |
| Reset ordering (FreeList before RenameMap) | ✅ §4.7, §8 constraint 6 | Correctly specified |
| FreeList is NOT directly accessed by RenameMap | ✅ §4.5 | "The RenameMap itself does not enforce capacity" — Rename calls freeList.getReg() directly |

**Interface ambiguity (Issue M6)**: §4.2 pseudocode shows `new = freeList.getReg(arch_reg.class)` inside `rename()`, which implies RenameMap directly calls FreeList (as in gem5 C++ `rename_map.cc:91`). But §2 signal interfaces have Rename driving `fl_alloc_req_*` to FreeList directly, with no RenameMap→FreeList allocation interface. The hardware-natural decomposition is: Rename allocates from FreeList (gets `newPhysReg`), then sends rename request to RenameMap with `(arch_reg, newPhysReg)`, and RenameMap returns `prevPhysReg` and updates the map. But the RenameMap interface returns `rmap_rename_new_phys_reg` as an output, not accepting it as an input — suggesting RenameMap does the allocation internally. This ambiguity must be resolved (see Recommendations).

### 7.4 RenameMap ↔ ROB

RenameMap does not interface directly with ROB. The ROB provides walk data to Rename (via `rob_squash_walk_*` signals), and Rename drives RenameMap setEntry signals. This indirection is correct and consistent with the block hierarchy.

**Required ROB entry format changes (cross-block impact)**:
- Remove `prev_phys_reg` from ROB entry (no consumer reads it during recovery — commit derives from arch_map, recovery uses only newPhysReg).
- Add 1-bit `allocated_new` flag per destination (set at rename: `newPhysReg != prevPhysReg ? 1 : 0`). Consumed by Rename during Phase 3 free collection to skip pinned-reuse entries.
- Add `is_squashed` flag (or equivalent) per ROB entry, set during Phase 3 marking. Consumed by IEW for `DynInst::setSquashed()` (pinned-counter restoration).
- These changes belong to `ROB_Block_Spec.md` but are driven by RenameMap's recovery requirements. Cross-block action item.

### 7.5 RenameMap ↔ Scoreboard

The CL RenameMap spec mentions Scoreboard interactions but they are mediated by Rename:
- During rename: Rename calls `scoreboard.unsetReg(newPhysReg)` after rename (O3_Control §3.1 step 3, Rename drives `rename_sb_req`).
- During Phase 2 forward replay: scoreboard is NOT touched (surviving instructions' scoreboard state is preserved).
- During Phase 3 free collection: scoreboard interactions for squashed physical registers are owned by IEW/PhysRegFile via `DynInst::setSquashed()`, NOT by RenameMap.
- RenameMap itself does not directly drive Scoreboard signals. Correct.

The old §4.6 step 3 text about "Notify the Scoreboard to setReg(newPhysReg)" is misleading in the new understanding and should be removed or clarified to point to IEW ownership.

### 7.6 RenameMap ↔ PhysRegFile

- `regFile.getMiscRegId()` for misc register identity mapping: ✅ §3.5, §4.1.
- `regFile.getInitPhysReg()` for reset initialization: ✅ §3.5, §4.7.
- Pinned-write counter storage: correctly identified as PhysRegFile metadata (§4.2 note). The RenameMap spec does not define an interface for PhysRegFile pin-counter access (incr/decr/set). These are PhysRegFile operations, not RenameMap storage. The PhysRegFile spec must include these interfaces (cross-block action item).

### 7.7 RenameMap ↔ Frontend (NEW)

- `fe_branch_confidence_high[MaxThreads]` (Frontend → Rename): 1 bit per thread, indicating high confidence for the conditional branch currently at Rename's input. Rename consumes this to gate checkpoint saves for conditional branches. RenameMap does not directly consume it (Rename drives `rmap_ckpt_save_valid` based on it). This signal is new and must be added to the interface specification.

---

## 8. Issues Found

### Critical Issues

| ID | Issue | Location | Description |
|----|-------|----------|-------------|
| **C1** | Checkpoint subsystem treated as optional/deferred to RTL | §2.3, §3.4, §4.8 | The CL model MUST implement multiple checkpoints exactly as RTL would. All "deferred to RTL" / "optional" language for the checkpoint subsystem must be removed. Storage, save conditions, restore, invalidation, and CAM lookup must be fully specified at CL level. |
| **C2** | Recovery mechanism is OBSOLETE (backward undo with `prevPhysReg`) | §4.6 | §4.6 describes a backward undo walk issuing `setEntry(arch_reg, prevPhysReg)`. This is the WRONG recovery mechanism. Must be replaced by the 3-phase forward replay: Phase 1 (checkpoint restore, atomic with FreeList, 1 cycle), Phase 2 (forward replay OLDEST→YOUNGEST from `ckpt_seqNum+1` to `SQ`, applying `setEntry(arch, newPhysReg)` to spec_map for surviving entries), Phase 3 (free collection + invalidation for `seqNum > SQ`, push `newPhysReg` to FIP where `allocated_new == 1`, mark `is_squashed=1`). Squashed instructions are SKIPPED in Phase 2. |
| **C3** | Missing `fe_branch_confidence_high[MaxThreads]` signal | §2 interface | New Frontend→Rename signal (1 bit per thread) indicating conditional-branch prediction confidence. Required to gate conditional-branch checkpoint saves (high confidence = skip save). Must be added to the interface table; Rename consumes it to drive `rmap_ckpt_save_valid`. |
| **C4** | ROB entry format wrong — `prev_phys_reg` must be removed, `allocated_new` flag must be added | §4.6 (and ROB_Block_Spec.md) | In the checkpoint+forward-replay scheme, `prevPhysReg` is never read from the ROB during recovery (commit derives it from `arch_map[arch]`; recovery uses only `newPhysReg`). Remove `prev_phys_reg`. Add 1-bit `allocated_new` flag per destination, set at rename (`newPhysReg != prevPhysReg ? 1 : 0`), consumed by Phase 3 free collection to skip pinned-reuse entries. Substantial area saving (1 bit vs full phys-reg ID per destination). |
| **C5** | Checkpoint save conditions missing confidence gating and pre-rename capture | §4.8 | Save conditions must be: (1) conditional branch renamed, BUT skip if `fe_branch_confidence_high[tid]` asserted; (2) indirect branch renamed (always save); (3) interval counter reaches `SquashCheckpointInterval` (always save, overrides confidence); (4) serialization point (always save). Pre-rename capture timing must be explicit: stall Rename → save → resume → rename trigger; `ckpt_seqNum` = trigger's seqNum. |
| **C6** | Checkpoint invalidation after restore not specified | §4.6, §3.4 | After restoring checkpoint N, all checkpoints M with `M.ckpt_seqNum > N.ckpt_seqNum` for the same thread must be invalidated (`ckpt_valid = 0`). Without this, future CAM lookups may find stale checkpoints from squashed paths. |

### Major Issues

| ID | Issue | Location | Description |
|----|-------|----------|-------------|
| **M1** | Checkpoint nearest-match CAM lookup not specified | §4.6, §3.4 | On squash, find checkpoint with largest `ckpt_seqNum` such that `ckpt_valid[slot] == 1 AND ckpt_tid[slot] == tid AND ckpt_seqNum[slot] <= SQ`. Parallel comparison across all slots. Fallback to full ROB walk if no match. Not described. |
| **M2** | `ckpt_tid` described as "traceability only" but is essential for correctness | §3.4 note | In SMT, `ckpt_tid` is essential for filtering checkpoints by thread during CAM lookup. If checkpoints from different threads are interleaved, restoring without tid matching would corrupt state. Note must be corrected. |
| **M3** | Checkpoint save/restore latency underspecified for the multi-checkpoint scheme | §5 table | Must specify 1-cycle latency applies to BOTH RenameMap and FreeList (asserted together, completed together per ADR 0003), with `*_done` responses. CL-model timing; RTL may use multi-cycle per-class banking. |
| **M4** | Per-slot checkpoint arrays not exposed in interface | §2, §3.4 | `rmap_ckpt_seqnum[NumCheckpoints]`, `rmap_ckpt_tid[NumCheckpoints]`, `rmap_ckpt_valid[NumCheckpoints]` must be added to the interface so Rename can drive CAM lookup and the checker can verify per-slot state. |
| **M5** | `scoreboard.setReg(newPhysReg)` ownership unclear in new recovery model | §4.6 step 3 | In forward-replay: Phase 2 does NOT touch scoreboard (surviving instructions' state preserved); Phase 3 scoreboard interactions are owned by IEW/PhysRegFile via `DynInst::setSquashed()`. The old §4.6 step 3 text about scoreboard.setReg is misleading and should be removed or moved to the appropriate block spec. |
| **M6** | RenameMap/FreeList allocation responsibility ambiguous | §4.2 pseudocode vs §2 signals | §4.2 shows `freeList.getReg()` inside `rename()`, but §2 has no RenameMap→FreeList allocation interface; Rename drives FreeList directly. Unclear whether `rmap_rename_new_phys_reg` is input or output. Must be resolved. |
| **M7** | Phase 2 forward-replay write-port throttling not specified | §4.6 (new) | Phase 2 may need to replay many surviving entries (potentially full ROB occupancy between `ckpt_seqNum+1` and `SQ`). Spec must clarify how this is throttled against `N_squash` write ports (likely the same skid-buffer mechanism as the old squash walk, but throughput math differs). |
| **M8** | Slot allocation policy for new checkpoint saves not specified | §4.8 | Overflow policy (overwrite oldest) is specified, but normal allocation policy (which slot when free slots exist) is not. Circular "next free slot" policy implied by gem5 spec pseudocode. |

### Minor Issues

| ID | Issue | Location | Description |
|----|-------|----------|-------------|
| **m1** | Pinned-write counter restoration during squash | §4.6 | Previously Critical. **Downgraded to Minor.** Squashed instructions are skipped by forward replay; pinned-counter increment-back is handled by IEW via `DynInst::setSquashed()` (calls `incrNumPinnedWrites()`). RenameMap needs only a brief note acknowledging the handoff. Not a RenameMap concern. |
| **m2** | Missing `rmap_arch_verify_fail` signal in interface | §2.1 | gem5 spec §3.1.2 defines this diagnostic signal (1 bit per thread, RenameMap → Commit/ROB). CL spec omits it. |
| **m3** | Missing thread ID for rename/lookup interfaces | §2.1 | `rmap_set_thread` provides thread selection for squash setEntry, but rename and lookup interfaces lack an explicit thread ID signal. |
| **m4** | Missing architectural map read interface | §2.2 | Spec states the arch map provides a "safe read port for Commit" but no read interface signals are defined. Misleading text in §3.2. |
| **m5** | Ambiguous `rmap_can_rename_result` expression | §2.1 | `AND_over_c fl_alloc_empty[c] == 0` is ambiguous (could be parsed as (AND of fl_alloc_empty[c]) == 0 instead of AND of (fl_alloc_empty[c] == 0)). |
| **m6** | Checkpoint response signal naming inconsistency with gem5 spec | §2.3 | CL spec names response `rmap_ckpt_save_id` / `rmap_ckpt_restore_id`; gem5 spec names them `rmap_ckpt_save_done_id` / `rmap_ckpt_restore_done_id`. |
| **m7** | No bypass buffer clearing on reset mentioned in §3.3 text | §3.3 | §4.7 reset pseudocode correctly clears bypass buffer entries, but §3.3 description doesn't mention reset clearing. Trivial. |
| **m8** | `rmap_ckpt_overflow` interaction with confidence-gated saves | §4.8 | Pulse when oldest slot overwritten is described, but the interaction with `fe_branch_confidence_high`-gated saves (whether overflow is reported when a high-confidence branch is skipped) is not addressed. Likely overflow is only reported when an actual save occurs and finds no free slot. |

---

## 9. Recommendations

### Critical Fixes (Must address before implementation)

1. **Remove all "deferred to RTL" / "optional" language for the checkpoint subsystem.** The CL model MUST implement multiple checkpoints. Update §2.3, §3.4, §4.8 to specify the full checkpoint lifecycle at CL level.

2. **Replace §4.6 with the 3-phase forward-replay recovery mechanism:**
   - **Phase 1 — Checkpoint restore (1 cycle, atomic with FreeList):** CAM lookup nearest checkpoint (`ckpt_valid[slot] == 1 AND ckpt_tid[slot] == tid AND ckpt_seqNum[slot] <= SQ`, select max). Restore spec_map + FreeList state. Invalidate bypass buffer.
   - **Phase 2 — Forward replay (OLDEST → YOUNGEST):** Walk ROB from `ckpt_seqNum+1` to `SQ`. For each surviving instruction, apply `setEntry(arch, newPhysReg)` to spec_map. Skip squashed instructions. No FIP, no scoreboard.
   - **Phase 3 — Free collection + invalidation (any direction):** Walk ROB entries with `seqNum > SQ`. For each squashed entry where `allocated_new == 1`, push `newPhysReg` to FIP. Mark `is_squashed=1`. Scoreboard interactions owned by IEW.
   - Note that Phase 2 and Phase 3 access disjoint ROB regions (no SRAM conflicts).

3. **Add `fe_branch_confidence_high[MaxThreads]` to the interface.** Frontend → Rename, 1 bit per thread. Rename consumes it to gate conditional-branch checkpoint saves. Document routing/timing (available at the cycle the conditional branch enters Rename).

4. **Specify checkpoint save conditions with confidence gating (§4.8):**
   - (1) Conditional branch renamed — skip if `fe_branch_confidence_high[tid]` asserted.
   - (2) Indirect branch renamed — always save.
   - (3) Interval counter reaches `SquashCheckpointInterval` — always save (overrides confidence).
   - (4) Serialization point — always save.
   - Pre-rename capture: stall Rename → save (spec_map + FreeList, atomic) → resume → rename trigger. `ckpt_seqNum` = trigger's seqNum.

5. **Update ROB entry format (cross-block, but driven by RenameMap):**
   - Remove `prev_phys_reg`.
   - Add 1-bit `allocated_new` flag per destination (set at rename: `newPhysReg != prevPhysReg ? 1 : 0`).
   - Add `is_squashed` flag (set during Phase 3).
   - File the actual format change in `ROB_Block_Spec.md`; document the consumption contract here.

6. **Specify checkpoint invalidation after restore (§4.6):** "After restoring checkpoint N, invalidate all checkpoint slots with `ckpt_seqNum > N.ckpt_seqNum` for the same thread (set `ckpt_valid = 0`)."

7. **Specify checkpoint nearest-match CAM lookup (§4.6 step 1):** "Find the checkpoint with the largest `ckpt_seqNum` such that `ckpt_valid[slot] == 1 AND ckpt_tid[slot] == tid AND ckpt_seqNum[slot] <= SQ`. Parallel comparison across all `NumCheckpoints` slots. If no match, fall back to full ROB walk (Phase 2 from oldest in-flight instruction; Phase 1 is a no-op)."

### Major Fixes (Should address for correctness/clarity)

8. **Correct the `ckpt_tid` note** in §3.4: remove "for traceability only" and state it is essential for thread filtering during checkpoint lookup in SMT configurations.

9. **Expose per-slot checkpoint arrays in the interface:** Add `rmap_ckpt_seqnum[NumCheckpoints]`, `rmap_ckpt_tid[NumCheckpoints]`, `rmap_ckpt_valid[NumCheckpoints]` (RenameMap → Rename output, for CAM drive and verification).

10. **Clarify checkpoint latency for CL vs RTL.** Add a note in §5: 1-cycle save/restore reflects CL modeling (immediate-update arrays); both RenameMap and FreeList complete in the same cycle per ADR 0003. RTL implementations may use multi-cycle per-class banking (reference gem5 spec §4.1).

11. **Clarify scoreboard ownership in the new recovery model.** Phase 2 does NOT touch scoreboard. Phase 3 scoreboard interactions are owned by IEW/PhysRegFile via `DynInst::setSquashed()`. Remove or relocate the old §4.6 step 3 text about scoreboard.setReg.

12. **Specify Phase 2 forward-replay write-port throttling.** Document how the replay is throttled against `N_squash` write ports (likely the skid-buffer mechanism from §7, but the surviving range may exceed `SquashWidth`).

13. **Clarify the RenameMap↔FreeList allocation interface.** Either:
    - (a) Define a RenameMap→FreeList allocation interface (RenameMap calls getReg, as in gem5 C++), or
    - (b) Remove `freeList.getReg()` from §4.2 pseudocode and add `rmap_rename_new_phys_reg` as an INPUT signal (Rename allocates from FreeList and passes the allocated register to RenameMap, which updates the map and returns prevPhysReg).
    - Option (b) is more hardware-natural. Update the signal table and pseudocode accordingly.

14. **Specify checkpoint slot allocation policy.** Add to §4.8: "When a free slot exists, use the next slot in circular order (incrementing slot pointer, wrapping modulo NumCheckpoints)."

### Minor Improvements (Nice to have)

15. Add a brief note acknowledging that pinned-counter restoration during squash is owned by IEW via `DynInst::setSquashed()` (cross-block handoff, not a RenameMap concern). Closes the prior Critical C2/C3 concerns.

16. Add `rmap_arch_verify_fail[MaxThreads]` to the interface table (§2.1), marked as deferred RTL.

17. Add thread ID signals for rename/lookup interfaces (or explicitly state that per-thread banking is used and tid is implicit in the bank selection).

18. Clarify or remove the "safe read port for Commit" claim in §3.2, since no read interface is defined and Commit reads physical register IDs from ROB entries, not from RenameMap.

19. Rephrase `rmap_can_rename_result` expression for clarity: "True when for all renameable classes c, fl_alloc_empty[c] == 0 (all classes have at least one free register)."

20. Align checkpoint response signal naming with gem5 spec (use `rmap_ckpt_save_done_id` / `rmap_ckpt_restore_done_id` for consistency).

21. Clarify `rmap_ckpt_overflow` interaction with confidence-gated saves (overflow is only reported when an actual save occurs and finds no free slot; skipped saves do not trigger overflow).

### Cross-Block Action Items

22. **PhysRegFile spec** must include pinned-write counter interfaces (incr/decr/set/read) for IEW consumption during `DynInst::setSquashed()`. The CL PhysRegFile_Block_Spec.md currently has no mention of pinned writes.

23. **ROB spec** must update the entry format:
    - Remove `prev_phys_reg`.
    - Add `allocated_new` 1-bit flag per destination.
    - Add `is_squashed` flag.
    - Document that Phase 2 walks OLDEST → YOUNGEST (surviving entries, `seqNum <= SQ`); Phase 3 walks `seqNum > SQ` (any direction).

24. **Rename spec §3.9** must be updated to:
    - Mandate pre-rename capture (stall → save → rename trigger).
    - Add `fe_branch_confidence_high` as a Rename input from Frontend.
    - Describe the confidence-gating logic for conditional-branch checkpoint saves.
    - Replace any backward-undo walk language with the 3-phase forward replay.

25. **Frontend spec** must define `fe_branch_confidence_high[MaxThreads]` as an output (1 bit per thread), with timing semantics (valid at the cycle the conditional branch enters Rename).

26. **IEW spec** must document that `DynInst::setSquashed()` (called when ROB marks an entry `is_squashed=1` during Phase 3) handles pinned-counter restoration (`incrNumPinnedWrites()`, `incrNumPinnedWritesToComplete()`). This closes the prior Critical C2/C3 concerns as IEW-owned.

---

## Conclusion

The CL RenameMap spec provides a solid foundation for cycle-level modeling of the register rename map's core storage and operations (lookup, rename, setEntry, per-class banking, bypass buffering, atomic FreeList-coordinated checkpointing). These sections are well-structured and consistent with the gem5 reference.

**The spec's primary deficiency is its checkpoint/squash subsystem, which is both underspecified and describes an obsolete recovery algorithm.** The prior review's analysis (backward undo walk using `prevPhysReg`, Critical pinned-counter restoration concerns, checkpoint-as-optional) is now obsolete. The required approach is:

1. **Multiple checkpoints are a REQUIRED CL feature** — remove all "deferred to RTL" language.
2. **3-phase forward-replay recovery** replaces backward undo: checkpoint restore (Phase 1, atomic with FreeList) → forward replay of surviving entries OLDEST→YOUNGEST applying `setEntry(arch, newPhysReg)` (Phase 2) → free collection + invalidation of squashed entries (Phase 3, any direction, gated by `allocated_new`).
3. **`prev_phys_reg` is REMOVED from the ROB**, replaced by a 1-bit `allocated_new` flag per destination. Commit derives prevPhysReg from `arch_map[arch]`; recovery uses only `newPhysReg`.
4. **`fe_branch_confidence_high[MaxThreads]` is a new required Frontend→Rename signal** gating conditional-branch checkpoint saves.
5. **Checkpoint save uses pre-rename capture** (stall → save → resume → rename trigger) with confidence gating for conditional branches.
6. **Younger checkpoints are invalidated after restore** (C6, still valid).
7. **Pinned-counter restoration during squash is downgraded to Minor** — handled by IEW via `DynInst::setSquashed()`, not a RenameMap concern.

With these corrections — particularly the wholesale replacement of §4.6 with the 3-phase forward-replay mechanism, the addition of the `fe_branch_confidence_high` signal, the ROB entry format change (`prev_phys_reg` → `allocated_new`), and the removal of all "deferred to RTL" checkpoint language — the spec would be suitable as both a correct CL implementation guide and a starting point for RTL derivation.
