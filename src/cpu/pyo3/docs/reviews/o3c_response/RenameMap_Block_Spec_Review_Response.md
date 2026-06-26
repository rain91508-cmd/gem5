# RenameMap Block — Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3c/RenameMap_Block_Spec_Review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/RenameMap_Block_Spec.md`
> Evidence base: gem5 C++ (`src/cpu/o3/rename_map.hh`, `src/cpu/o3/rename_map.cc`, `src/cpu/o3/regfile.cc`), gem5 reference spec (`block_spec_gem5/RenameMap_Block_Spec.md`), sibling CL specs (`Rename_Block_Spec.md`, `FreeList_Block_Spec.md`, `Commit_Block_Spec.md`), parent `O3_Control_Spec.md`, implementation context (`changes/o3_control/CONTEXT.md`).

## Verdict

**ACCEPT WITH FIXES.** The CL RenameMap spec is well-structured, concise (~361 lines vs ~1250 in the gem5 reference), and faithfully captures the cycle-level behavior of the architectural-to-physical register mapping. The pseudocode matches the C++ semantics in `rename_map.{hh,cc}` (`UnifiedRenameMap::{rename,lookup,setEntry}`, `SimpleRenameMap::rename`) and the init ordering in `regfile.cc:144-194`. The CL decomposition correctly models the speculative/architectural/checkpoint map views, the bypass write buffer for same-cycle read-after-write, the MiscRegClass identity mapping, and the ROB-walk squash recovery flow with optional checkpoint accelerator.

The review raised 11 action items (5 MAJOR, 6 MINOR). Validation against the evidence base confirms **all 11 are valid** (two of the MAJOR items are compounded by CONTEXT.md implementation gaps that the spec must reconcile). Of the 5 MAJOR items, **4 are cross-block conflicts** (checkpoint signal naming, checkpoint-ID width, checkpoint storage ownership, and the dangling `rmap_arch_verify_fail` signal whose producer is unspecified) that are **flagged for main-agent arbitration** — they cannot be resolved unilaterally in the RenameMap spec because they require coordinated edits across RenameMap, Rename, FreeList, and (for the arch-verify signal) Commit/ROB. The remaining MAJOR (checkpoint trigger conditions) is internal to RenameMap but intersects CONTEXT.md item 17 (checkpoints never initiated). All 6 MINOR items are cleanly resolvable within the RenameMap spec with the concrete edits proposed below.

CONTEXT.md documents five implementation gaps (items 14, 15, 16, 17, 18, 24, 25) that bear directly on this spec: the spec declares features the implementation does not provide (pin-counter dead code, arch-verify scan, checkpoint initiation, checkpoint metadata fields). The recommended resolution for each is documented inline below — generally, **the spec should be updated to mark these as deferred RTL features** rather than silently describing unimplemented behavior, so the spec and implementation remain reconcilable.

---

## Issue-by-Issue Analysis

### Issue 1: Pinned-writes `pinned` sticky flag not mentioned (Coverage §1.1, MINOR)

- **Review claim**: The `rename()` pseudocode (CL spec lines 195-216) mentions pin counters but not the `pinned` sticky flag (1 bit, never cleared, used during squash recovery per gem5 ref §2.5). Since the counters live in PhysRegFile, omission from this spec is acceptable but should be cross-referenced.
- **Validity**: **Valid.** Evidence: `rename_map.cc:82-89` calls `decrNumPinnedWrites()` on the shared `PhysRegId`. The gem5 ref §2.5 (lines 260-291) documents three fields on `PhysRegId`: `numPinnedWrites`, `numPinnedWritesToComplete`, and `pinned` (1-bit sticky). The CL spec §4.2 (lines 195-216) mentions only the first two. The `pinned` flag is indeed stored in PhysRegFile metadata, not in RenameMap SRAM — so its omission from this spec's storage tables is correct, but a cross-reference to the PhysRegFile spec would improve traceability.
- **CONTEXT.md cross-check**: CONTEXT.md item 14 confirms the pin counter array "exists but is never incremented or decremented — dead code." This means the `pinned` flag is also effectively dead. The spec should note this.
- **HW adaptation assessment**: N/A — this is a documentation/cross-reference gap, not a behavioral deviation.
- **Recommendation**: **ACCEPT WITH FIX.** Add a one-line cross-reference and a CONTEXT.md-acknowledging note.
- **Proposed spec change**: Append to CL spec §4.2 (after line 216):
  > The `pinned` sticky flag (1 bit per `PhysRegId`, set when `numPinnedWrites` is first set non-zero, never cleared, used during squash recovery) is stored in the PhysRegFile metadata, not in the RenameMap SRAM. See the PhysRegFile spec. **Implementation note (CONTEXT.md item 14):** in the current PyMTL3 CL model the pin-counter array exists but is never incremented/decremented; the pinned-register reuse path is dead code. The spec describes the intended RTL behavior.

### Issue 2: Architectural map verification scan (`rmap_arch_verify_fail`) missing (Coverage §1.1 / Consistency §3.1 / HW Friendliness §4, MAJOR)

- **Review claim**: `rmap_arch_verify_fail[MaxThreads]` is declared in §2.2 (line 96) as "One-cycle pulse when the background speculative-vs-architectural map scan detects a mismatch," but §4 (Functionalities) never describes the scan that produces it. Either describe the scan (per gem5 ref §2.8) or remove the signal.
- **Validity**: **Valid.** Evidence:
  - CL spec §2.2 (line 96) declares `rmap_arch_verify_fail[MaxThreads]` as a Registered signal to Commit/ROB.
  - CL spec §4 (Functionalities, lines 169-266) contains no subsection describing the background scan, cycle-stealing protocol, or `ArchVerifyStealInterval`.
  - gem5 ref §2.8 (lines 366-407) specifies the verification procedure, the `ArchVerifyStealInterval` parameter (recommended 16 cycles), the cycle-stealing protocol that preempts Commit's read port, and the full scan latency formula.
  - gem5 C++: there is **no** equivalent in `rename_map.{hh,cc}` — the architectural map does not exist in gem5 (`UnifiedRenameMap` has only `renameMaps`, no `arch_map`; Commit updates the speculative map directly). The architectural map and the verification scan are HW constructs added by the spec.
  - CONTEXT.md item 15: "The background speculative-vs-architectural map comparison scan (`rmap_arch_verify_fail`) is not implemented."
- **HW adaptation assessment**: The architectural map itself is a sensible HW addition (gem5 ref deviation #3, line 1051 — provides verification anchor and a safe Commit read port). But the **verification scan** is a diagnostic feature that adds a read-port arbitration burden (cycle-stealing against Commit) and a `ArchVerifyStealInterval` parameter, for a non-critical correctness check. Given that the implementation does not provide it, and that the checkpoint mechanism offers an alternative verification path (gem5 ref §2.8: "the checkpoint mechanism provides an alternative verification path"), the scan is a candidate for deferral to RTL.
- **Recommendation**: **ACCEPT — REMOVE THE SIGNAL AND DEFER THE FEATURE.** Per the task guidance and CONTEXT.md item 15, recommend removing `rmap_arch_verify_fail` from §2.2 and documenting the architectural-map verification scan as a future RTL feature with a cross-reference to gem5 ref §2.8. The architectural map itself (§3.2) should remain — it provides the Commit read port and serves as the verification anchor when the scan is eventually implemented.
- **Proposed spec change**:
  1. Remove the `rmap_arch_verify_fail[MaxThreads]` row from §2.2 (line 96).
  2. Add a note to §3.2 (Architectural Map): "**Architectural map verification (deferred RTL feature):** A background diagnostic scan comparing the speculative map's committed-prefix entries against the architectural map (per gem5 ref §2.8, with `ArchVerifyStealInterval` cycle-stealing) is not implemented in the CL model (CONTEXT.md item 15). The `rmap_arch_verify_fail` fault signal and the scan logic are deferred to the RTL derivation. The architectural map is still maintained (updated at commit) so that the verification scan can be added without spec changes."
  3. Remove `ArchVerifyStealInterval` from any parameter list (it is not currently in §7, so no edit needed there).

### Issue 3: Checkpoint trigger conditions under-specified (Coverage §1.1 / HW Friendliness §4, MAJOR)

- **Review claim**: §1 (line 18) says checkpoints are "periodic snapshots ... taken at branch prediction points," and §7 lists `SquashCheckpointInterval` (16-32) but never states: (a) whether saves trigger on conditional branch, indirect branch, or interval counter; (b) how the interval counter resets; (c) slot-exhaustion/overflow policy. The gem5 ref §2.9 enumerates all three triggers and the overwrite-oldest policy.
- **Validity**: **Valid.** Evidence:
  - CL spec §1 (line 18): "periodic snapshots of the speculative map taken at branch prediction points."
  - CL spec §7 (line 349): `SquashCheckpointInterval` with description "Instructions between interval checkpoints (optional)" — no trigger enumeration.
  - CL spec §2.3 (line 114): `rmap_checkpoint_overflow` is declared ("One-cycle pulse when a checkpoint save overwrites the oldest occupied slot") — so the overwrite-oldest policy is *implied* by the signal's existence but never stated in prose.
  - gem5 ref §2.9 (lines 441-446): explicitly enumerates (1) conditional branch, (2) indirect branch, (3) interval counter reaching `SquashCheckpointInterval`, and states "The interval counter resets to zero after each checkpoint save."
  - gem5 ref §2.9 (lines 490-496): slot-exhaustion behavior — "Overwrite the oldest checkpoint (recommended)" with `rmap_ckpt_overflow` signal.
  - CONTEXT.md item 17: "Checkpoint initiate by RenameCL: Optional. Sub-component support (RenameMapCL + FreeListCL) exists but RenameCL never initiates checkpoint save/restore (no branch/interval boundary detection)."
- **HW adaptation assessment**: Checkpoint save/restore is already marked optional in the CL spec (§1 line 18, §2.3 header "*(optional)*", §3.4 header "*(optional)*"). The implementation does not initiate checkpoints. The trigger rules are needed only if/when the feature is implemented.
- **Recommendation**: **ACCEPT WITH FIX — FULLY SPECIFY TRIGGERS BUT MARK AS DEFERRED.** Per the task guidance, recommend either fully specifying triggers or marking checkpoint as a deferred RTL feature. Since the gem5 ref already has the full enumeration and the CL spec already implies the overwrite-oldest policy via the `rmap_checkpoint_overflow` signal, the cheapest fix is to add the trigger enumeration (copying the gem5 ref's three conditions) and explicitly state the overwrite-oldest policy, while adding a CONTEXT.md-acknowledging note that the feature is not initiated in the current CL model.
- **Proposed spec change**: Add a new subsection §4.8 "Checkpoint Save Triggers *(optional, deferred)*" after §4.7:
  > ### 4.8 Checkpoint Save Triggers *(optional, deferred to RTL)*
  >
  > A checkpoint save is triggered when any of the following conditions is met (per gem5 ref §2.9):
  > 1. A **conditional branch** instruction is renamed.
  > 2. An **indirect branch** instruction is renamed.
  > 3. An **interval counter** reaches `SquashCheckpointInterval` instructions since the last checkpoint (ensures bounded recovery latency in long straight-line code). The interval counter resets to zero after each checkpoint save.
  >
  > **Slot-exhaustion policy:** When all `MaxCheckpoints` slots are occupied and a new save is triggered, the oldest checkpoint (lowest `ckpt_seqNum`) is overwritten. The `rmap_checkpoint_overflow` signal (§2.3) pulses for one cycle to allow Rename to log the event.
  >
  > **Implementation note (CONTEXT.md item 17):** In the current PyMTL3 CL model, RenameCL never initiates checkpoint save/restore — there is no branch/interval boundary detection. The sub-component support (RenameMapCL + FreeListCL checkpoint storage and interfaces) exists but is unused. Checkpoint-based squash recovery is a deferred RTL feature; the ROB-walk fallback (§4.6) is the active recovery path.

### Issue 4: `canRenameBundle()` cumulative check not in spec (Coverage §1.1, MINOR)

- **Review claim**: §4.5 describes per-class free-count pass-through but not the cumulative bundle check. The gem5 ref §2.7 notes this is a Rename-stage computation, so omission here is acceptable; flag for cross-reference to `Rename_Block_Spec.md`.
- **Validity**: **Valid.** Evidence: CL spec §4.5 (line 237) says "The Rename stage checks FreeList availability before issuing `rename()` requests. The RenameMap itself does not enforce capacity; it only performs the mapping." This correctly scopes the cumulative check out of RenameMap. The gem5 ref §2.7 (lines 334-364) confirms `canRenameBundle()` is a Rename-stage computation using `rmap_free_entries[]`. The Rename CL spec §3.2 (lines 296-297) calls `renameMap.canRename(inst)` but does not describe the cumulative bundle check in detail.
- **HW adaptation assessment**: N/A — correct scoping.
- **Recommendation**: **ACCEPT WITH FIX.** Add a one-line cross-reference.
- **Proposed spec change**: Append to §4.5 (after line 237):
  > The cumulative per-bundle capacity check (`canRenameBundle()`) is performed by the Rename stage using the `rmap_free_entries[]` signals; see `Rename_Block_Spec.md` §3.2. The RenameMap only provides the per-class free counts.

### Issue 5: ROB-walk squash fallback covered (Coverage §1.1, OK)

- **Review claim**: Covered in §4.6 (steps 1-4); the guard `newPhysReg != prevPhysReg` is implicit in step 3. Consistent with gem5 ref §2.10 and `rename.cc:957`.
- **Validity**: **Valid (OK).** Evidence: CL spec §4.6 (lines 239-251) correctly orders (optional) checkpoint restore → bypass invalidation → ROB walk → `rmap_set_req` + `cmt_fip_write` + `scoreboard.setReg`. gem5 `rename.cc:957` has the `if (hb_it->newPhysReg != hb_it->prevPhysReg)` guard. The CL spec §4.6 step 3 (line 245-248) states the guard explicitly: "For every walked destination where `newPhysReg != prevPhysReg`."
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 6: `minFreeEntries()` / `numFreeEntries()` / `canRename(inst)` covered (Coverage §1.1, OK)

- **Review claim**: Covered via the `rmap_free_entries`/`rmap_can_rename_result` signals (§2.1, §4.5). The C++ `minFreeEntries()` (rename_map.hh:275) semantics are not literally reproduced but the per-class signal is a superset.
- **Validity**: **Valid (OK).** Evidence: `rename_map.hh:275-285` `minFreeEntries()` returns the min across classes; `rename_map.hh:287-291` `numFreeEntries(type)` returns per-class. The CL spec's `rmap_free_entries[NumRegClasses_renameable]` (line 77) exposes per-class counts (a superset enabling both min and per-class queries), and `rmap_can_rename_result` (line 76) provides the AND-reduction.
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 7: Checkpoint interface naming inconsistency (Coverage §1.2 / Consistency §3.2, MAJOR — CROSS-BLOCK)

- **Review claim**: This spec (and `Rename_Block_Spec.md` §1.3) use `rmap_checkpoint_*` (`rmap_checkpoint_save_valid`, `rmap_checkpoint_save_ack`, `rmap_checkpoint_restore_id`). The gem5 reference uses `rmap_ckpt_*` (`rmap_ckpt_save_valid`, `rmap_ckpt_save_done`, `rmap_ckpt_restore_done_id`). The sibling `FreeList_Block_Spec.md` §2.4 uses `fl_ckpt_*`. Within the CL family, RenameMap uses `_checkpoint_` infix while FreeList uses `_ckpt_`.
- **Validity**: **Valid.** Evidence:
  - CL RenameMap §2.3 (lines 104-114): `rmap_checkpoint_save_valid`, `rmap_checkpoint_save_ack`, `rmap_checkpoint_save_id`, `rmap_checkpoint_restore_valid`, `rmap_checkpoint_restore_id`, `rmap_checkpoint_restore_ack`, `rmap_checkpoint_overflow`.
  - CL Rename §1.3 (lines 83-93): `rmap_checkpoint_save_valid`, `rmap_checkpoint_id` (note: `_id` not `_checkpoint_id`), `rmap_checkpoint_save_ack`, `rmap_checkpoint_restore_valid`, `rmap_checkpoint_restore_ack`, `rmap_checkpoint_overflow` — matches RenameMap's `_checkpoint_` infix.
  - CL FreeList §2.4 (lines 81-85): `fl_ckpt_save_valid`, `fl_ckpt_save_id`, `fl_ckpt_restore_valid`, `fl_ckpt_restore_id`, `fl_ckpt_restore_done` — uses `_ckpt_` infix.
  - gem5 ref §3.1.1/3.1.2 (lines 639-664): `rmap_ckpt_save_valid`, `rmap_ckpt_save_done`, `rmap_ckpt_save_done_id`, `rmap_ckpt_restore_done`, `rmap_ckpt_restore_done_id`, `rmap_ckpt_overflow` — uses `_ckpt_` infix and `_done` verb.
- **HW adaptation assessment**: The `_ckpt_` infix is shorter, matches the gem5 reference, and is already used by FreeList. Adopting `_ckpt_` everywhere would align all three CL specs (RenameMap, Rename, FreeList) with each other and with the gem5 reference. The `_done` verb (vs `_ack`) is also the gem5 convention and better reflects that checkpoint save/restore are multi-cycle operations (an `ack` implies single-cycle request/ack; `done` implies completion of a potentially multi-cycle operation).
- **Recommendation**: **FLAG FOR MAIN-AGENT ARBITRATION.** Recommend unifying on `_ckpt_` infix and `_done` verb across RenameMap, Rename, and FreeList (matching gem5 ref + FreeList). This requires coordinated edits to RenameMap §2.3, Rename §1.3, and confirming FreeList §2.4. See Cross-Block Conflicts §1.
- **Proposed spec change**: See Cross-Block Conflicts section — not unilaterally applied.

### Issue 8: `cmt_fip_write_*` referenced but not declared (Coverage §1.2, MINOR)

- **Review claim**: Referenced in §4.6 step 3 (line 247) but not declared in §2 interfaces. The gem5 ref §3.2.3 declares it explicitly. Since the buffer lives in Commit, defining it in the Commit spec is acceptable, but a cross-reference would aid discoverability.
- **Validity**: **Valid.** Evidence: CL RenameMap §4.6 step 3 (line 247) says "Drive `cmt_fip_write(newPhysReg)` to populate Commit's `freeingInProgress` buffer." CL RenameMap §2 (lines 39-115) does not declare `cmt_fip_write_*`. gem5 ref §3.2.3 (lines 708-714) declares `cmt_fip_write_valid[SquashWidth × MaxDestRegs]`, `cmt_fip_write_phys_reg`, `cmt_fip_write_thread`. The signal is a Rename→Commit interface (Rename §1.8 lines 168-171, FreeList §6.3) — it does not belong to RenameMap.
- **HW adaptation assessment**: N/A — the signal is correctly scoped to Rename/Commit. The gem5 ref's inclusion in the RenameMap spec is arguably a placement choice; the CL family's placement (Rename §1.8) is cleaner.
- **Recommendation**: **ACCEPT WITH FIX.** Add a cross-reference, do not declare the signal in RenameMap §2.
- **Proposed spec change**: In §4.6 step 3 (line 247), append a parenthetical:
  > Drive `cmt_fip_write(newPhysReg)` to populate Commit's `freeingInProgress` buffer (see `Rename_Block_Spec.md` §1.8 and `Commit_Block_Spec.md` for the `cmt_fip_write_*` interface; this is a Rename→Commit signal, not a RenameMap signal).

### Issue 9: PhysRegFile `regFile` dependency not in §2 (Coverage §1.2, MINOR)

- **Review claim**: `lookup()` pseudocode (§4.1, line 177) calls `regFile.getMiscRegId(arch_reg.index)` for MiscRegClass, and §4.7 calls `regFile.getInitPhysReg(c, a)`. Neither `regFile` nor a misc-reg-id read port appears in §2 interfaces. The gem5 ref §5.1 lists `regFile` as a wiring dependency.
- **Validity**: **Valid.** Evidence: CL RenameMap §4.1 (line 177) `return regFile.getMiscRegId(arch_reg.index)`; §4.7 (line 260) `init = regFile.getInitPhysReg(c, a)`. CL §2 (Interfaces) has no `regFile` port. gem5 ref §5.1 (lines 954-958) lists `regFile` pointer as a wiring dependency with source `rename_map.hh:179` (`PhysRegFile *regFile`). gem5 C++ `rename_map.hh:179` confirms `PhysRegFile *regFile;` member; `rename_map.hh:240` `regFile->getMiscRegId(arch_reg.index())`.
- **HW adaptation assessment**: For a CL model, `regFile` is a wiring dependency (the misc-reg-id is a compile-time constant table). For RTL, it would be a read port into the PhysRegFile's misc-reg-id array. The spec's CL note (line 41) acknowledges method-based messages; this is acceptable for CL.
- **Recommendation**: **ACCEPT WITH FIX.** Add `regFile` as a wiring dependency in §3 (Internal Data Structures) or a note in §2.
- **Proposed spec change**: Add to §3 (after §3.1 or as a new §3.5 "Wiring Dependencies"):
  > ### 3.5 Wiring Dependencies
  >
  > | Dependency | Target | Description | C++ Source |
  > |------------|--------|-------------|------------|
  > | `regFile` | PhysRegFile | Used for `lookup()` of `MiscRegClass` (`getMiscRegId`) and for reset initialization (`getInitPhysReg`). In the CL model this is a method-based reference; in RTL it is a read port into the PhysRegFile's misc-reg-id array (a compile-time constant table). | `rename_map.hh:179` |

### Issue 10: `invalidPhysRegId` constant not defined (Coverage §1.2, MINOR)

- **Review claim**: Used in §4.1 (line 175) for `InvalidRegClass` but not defined. gem5 ref §5.1 defines it (`rename_map.hh:173`).
- **Validity**: **Valid.** Evidence: CL RenameMap §4.1 (line 175) `return invalidPhysRegId`. gem5 C++ `rename_map.hh:173` `static inline PhysRegId invalidPhysRegId{};` (default-constructed, all-zeros sentinel). gem5 ref §5.1 (line 952) documents it as "All-zeros sentinel ... Returned by `lookup()` for `InvalidRegClass` registers."
- **HW adaptation assessment**: N/A — a constant definition.
- **Recommendation**: **ACCEPT WITH FIX.** Add the constant definition.
- **Proposed spec change**: Add to §3 (Internal Data Structures) or to the §3.5 Wiring Dependencies table proposed above:
  > **Constants:**
  >
  > | Constant | Value | Description | C++ Source |
  > |----------|-------|-------------|------------|
  > | `invalidPhysRegId` | All-zeros sentinel | Returned by `lookup()` for `InvalidRegClass` registers. Indicates an invalid/unused physical register mapping. | `rename_map.hh:173` — `static inline PhysRegId invalidPhysRegId{}` |

### Issue 11: Bypass write buffer depth not sized (States §1.3 / HW Friendliness §4, MINOR)

- **Review claim**: Buffer-depth sizing formula is omitted; acceptable for CL since "the map can be modeled as updated immediately, so the bypass buffer is implicit" (line 151). The RTL target needs the formula `max(MaxWidth×MaxDestRegs + MaxDestRegs, RmapSquashWidth×MaxDestRegs)` per gem5 ref §2.3.1.
- **Validity**: **Valid.** Evidence: CL RenameMap §3.3 (lines 138-151) describes the bypass buffer fields and priority but gives no depth. gem5 ref §2.3.1 (line 172) gives `max(MaxWidth × MaxDestRegs + MaxDestRegs, RmapSquashWidth × MaxDestRegs)` per class (e.g., 18 entries for `MaxWidth=8, MaxDestRegs=2, RmapSquashWidth=8`). The two `max()` terms correspond to mutually exclusive operating modes (normal rename+commit vs. squash recovery).
- **HW adaptation assessment**: For CL, the bypass is implicit (line 151), so depth is irrelevant. For RTL, the formula is needed. Adding it as a comment/parameter is low-cost and aids RTL derivation.
- **Recommendation**: **ACCEPT WITH FIX.** Add the depth formula as a comment in §3.3.
- **Proposed spec change**: Append to §3.3 (after line 151):
  > **RTL buffer depth (per class):** `max(MaxWidth × MaxDestRegs + MaxDestRegs, RmapSquashWidth × MaxDestRegs)`. The two terms correspond to mutually exclusive modes: normal operation (rename + commit) and squash recovery (rename stalled). E.g., `MaxWidth=8, MaxDestRegs=2, RmapSquashWidth=8` → 18 entries/class. See gem5 ref §2.3.1.

### Issue 12: Checkpoint storage ownership ambiguity (States §1.3 / Consistency §3.2 / HW Friendliness §4, MAJOR — CROSS-BLOCK)

- **Review claim**: This spec §3.4 (lines 158-160) stores `ckpt_freeList_head[slot][class]`, `ckpt_freeList_tail`, `ckpt_freeList_count` inside the RenameMap checkpoint SRAM. The sibling `FreeList_Block_Spec.md` §3.2 (lines 111-113) defines its OWN `ckpt_head[c][slot]`, `ckpt_tail[c][slot]`, `ckpt_count[c][slot]`. The gem5 reference §5.3 unifies the FreeList state into the RenameMap checkpoint buffer. Either (a) RenameMap owns all checkpoint storage, or (b) each block owns its own — but the spec must say which. As written, FreeList head/tail/count appears stored twice.
- **Validity**: **Valid.** Evidence:
  - CL RenameMap §3.4 (lines 157-163): `ckpt_map[slot][class][arch_idx]`, `ckpt_freeList_head[slot][class]`, `ckpt_freeList_tail[slot][class]`, `ckpt_freeList_count[slot][class]`, `ckpt_seqNum[slot]`, `ckpt_tid[slot]`, `ckpt_valid[slot]`.
  - CL FreeList §3.2 (lines 109-113): `ckpt_head[c][slot]`, `ckpt_tail[c][slot]`, `ckpt_count[c][slot]` — FreeList's own checkpoint storage.
  - gem5 ref §5.3 (lines 971-983): `checkpoint_buffer[NumCheckpoints]` contains `map[...]`, `freeListHead[...]`, `freeListTail[...]`, `freeListCount[...]`, `seqNum`, `tid`, `valid` — **all unified in the RenameMap checkpoint buffer** (gem5 ref deviation #9, line 1057: "FreeList state (head, tail, and count) is saved with each checkpoint and restored on checkpoint restore. ... The checkpoint contains sufficient state to restore both the rename map and the FreeList atomically.").
  - gem5 C++: there is no checkpoint mechanism in gem5 (uses history buffer) — this is a pure HW construct, so the gem5 C++ cannot adjudicate. The gem5 ref's design choice (unify in RenameMap) is a documented decision.
- **HW adaptation assessment**: Two valid approaches:
  - **(a) Unify in RenameMap (gem5 ref's choice):** RenameMap checkpoint SRAM holds map + FreeList head/tail/count + seqNum/tid/valid. FreeList is stateless w.r.t. checkpoints. **Pros:** single SRAM, single save/restore trigger, atomicity is trivial (one writer). **Cons:** RenameMap checkpoint SRAM is larger; FreeList must expose head/tail/count as read/write ports to RenameMap.
  - **(b) Each block owns its own (FreeList spec's choice):** RenameMap stores map + seqNum/tid/valid; FreeList stores head/tail/count. Both addressed by a common slot ID asserted atomically by Rename. **Pros:** modular encapsulation — each block owns its state; FreeList's checkpoint SRAM is co-located with its FIFO; no cross-block read/write ports. **Cons:** two SRAMs, atomicity requires Rename to assert both `rmap_ckpt_*` and `fl_ckpt_*` in the same cycle (already required by both specs).
  - The FreeList spec's approach (b) is **more modular and HW-implementation-friendly** for a decomposed block design: it avoids the RenameMap needing read/write access to FreeList's internal pointers, keeps each block's state co-located with its primary storage, and matches the CL family's decomposition philosophy (each block is a passive storage component). The atomicity requirement is already satisfied by the simultaneous assertion of save/restore signals (§2.3 line 100, §3.4 line 165). The gem5 ref's approach (a) was written when the design assumed a single monolithic checkpoint SRAM; the CL family's decomposition favors (b).
- **Recommendation**: **FLAG FOR MAIN-AGENT ARBITRATION.** Recommend approach (b) — each block owns its own checkpoint state, addressed by a common slot ID. This requires: (1) removing `ckpt_freeList_head/tail/count` from RenameMap §3.4; (2) keeping `ckpt_map`, `ckpt_seqNum`, `ckpt_tid`, `ckpt_valid` in RenameMap §3.4; (3) confirming FreeList §3.2's `ckpt_head/tail/count` as the canonical FreeList checkpoint storage. See Cross-Block Conflicts §4.
- **Proposed spec change**: See Cross-Block Conflicts section — not unilaterally applied.

### Issue 13: Dangling `rmap_arch_verify_fail` (Consistency §3.1, MAJOR)

- **Review claim**: Declared in §2.2 (line 96) as a Registered signal to Commit/ROB, but no section describes the scan that asserts it. Internal inconsistency: a declared output with no specified producer.
- **Validity**: **Valid.** This is the same finding as Issue 2 above (the signal is both missing a producer in §4 and is a dangling declaration). See Issue 2 for full evidence and recommendation.
- **Recommendation**: **ACCEPT — REMOVE THE SIGNAL** (same as Issue 2).

### Issue 14: `rmap_free_entries` width (Consistency §3.1, MINOR)

- **Review claim**: §2.1 line 77 uses `log2(max(NumPhysRegs[c])+1) × NumRegClasses_renameable` (uniform max width across classes). Functionally correct but slightly wasteful; the per-class width `log2(NumPhysRegs[c]+1)` would be tighter. Acceptable.
- **Validity**: **Valid.** Evidence: CL RenameMap §2.1 (line 77) `log2(max(NumPhysRegs[c])+1) × NumRegClasses_renameable`. CL FreeList §2.2 (line 66) `ceil(log2(NumPhysRegs_max + 1)) × NumRenameableRegClasses` — also uniform max width. gem5 ref §3.1.2 (line 657) `log2(NumPhysRegs+1) × NumRegClasses_renameable` — also uniform. The CL spec matches both siblings and the gem5 ref. The per-class width would be tighter but would complicate the signal bundle (variable-width fields).
- **HW adaptation assessment**: Uniform width is the standard approach for vectorized signal bundles — it simplifies wiring and avoids variable-width field handling. The waste is at most 1 bit per class for classes with fewer phys regs (e.g., CCRegClass). Acceptable.
- **Recommendation**: **ACCEPT (no change needed).** The uniform width matches the gem5 ref and FreeList; the per-class optimization is not worth the wiring complexity for a CL spec.

### Issue 15: Checkpoint ID width self-consistency (Consistency §3.1, MINOR)

- **Review claim**: §2.3 request and response both use `log2(MaxCheckpoints+1)` — internally consistent. The `+1` implies a sentinel "invalid" slot ID, but no sentinel value is defined or used elsewhere in the spec.
- **Validity**: **Valid.** Evidence: CL RenameMap §2.3 (lines 105, 108, 110, 113) all use `log2(MaxCheckpoints+1)`. No sentinel value (e.g., `0xFF` or `MaxCheckpoints`) is defined anywhere in the spec. gem5 ref §3.1.1 (line 640) uses `ceil(log2(NumCheckpoints))` — no `+1`. The `+1` in the CL spec would yield 4 bits for 8 slots (vs. 3 bits in the gem5 ref).
- **HW adaptation assessment**: The `+1` sentinel pattern is a common HW idiom (reserve one encoding for "invalid/none"), but it must be defined to be useful. Without a defined sentinel value, the extra bit is pure waste. This intersects the cross-block checkpoint-ID width conflict (Issue 18 below).
- **Recommendation**: **ACCEPT WITH FIX — but defer to the cross-block width resolution (Issue 18).** If the cross-block arbitration keeps the `+1` sentinel, define the sentinel value; if it drops the `+1` (aligning with gem5 ref + FreeList), this issue is moot.
- **Proposed spec change**: Dependent on Cross-Block Conflict §2 resolution. If `_ckpt_` + `ceil(log2(NumCheckpoints))` is adopted (recommended), update all `log2(MaxCheckpoints+1)` → `ceil(log2(NumCheckpoints))` and rename `MaxCheckpoints` → `NumCheckpoints`.

### Issue 16: `N_squash` definition and skid-buffer implication (Consistency §3.1, MINOR)

- **Review claim**: `N_squash = RmapSquashWidth × MaxDestRegs` (line 47). `SquashWidth` is also defined (line 50: `SquashWidth ≥ RmapSquashWidth`). The relationship and the skid-buffer implication when `RmapSquashWidth < SquashWidth` (per gem5 ref §3.3.1 note) is not discussed.
- **Validity**: **Valid.** Evidence:
  - CL RenameMap §2.1 notation (line 47): `N_squash = RmapSquashWidth × MaxDestRegs`.
  - CL RenameMap §7 (line 347): `RmapSquashWidth` "RenameMap `setEntry` slots per cycle during squash recovery" with `≤ SquashWidth`.
  - gem5 ref §3.3.1 note (lines 759-768): "When `RmapSquashWidth < SquashWidth`, Rename must buffer the excess ROB walk entries in a skid buffer and process them over multiple cycles."
  - gem5 ref §6 (line 1032): skid buffer sizing formula when `RmapSquashWidth < SquashWidth`.
  - **Additional cross-block finding (not in review):** CL Rename §1.3 notation (line 16) defines `N_squash = SquashWidth × MaxDestRegs`, while CL RenameMap §2.1 notation (line 47) defines `N_squash = RmapSquashWidth × MaxDestRegs`. These disagree on whether the `rmap_set_*` interface width tracks `SquashWidth` (ROB-produced) or `RmapSquashWidth` (RenameMap-consumed). The RenameMap definition is correct for the `rmap_set_*` interface (RenameMap's write ports = `RmapSquashWidth`); the Rename definition appears to confuse the ROB walk width with the RenameMap consumption width.
- **HW adaptation assessment**: The `rmap_set_*` signals are RenameMap's input — they should be `RmapSquashWidth × MaxDestRegs` wide (RenameMap's write port count). The `rob_squash_walk_*` signals are `SquashWidth × MaxDestRegs` wide (ROB's output). When `RmapSquashWidth < SquashWidth`, Rename skids the excess. The RenameMap spec is correct; the Rename spec's `N_squash` definition is the one that needs fixing.
- **Recommendation**: **ACCEPT WITH FIX.** Add the skid-buffer note to the RenameMap spec (per the review), and flag the Rename `N_squash` definition mismatch as a cross-block issue.
- **Proposed spec change**: Append to §7 (Design Parameters) after the `RmapSquashWidth` row (line 347):
  > **Skid-buffer requirement:** When `RmapSquashWidth < SquashWidth`, the ROB produces `SquashWidth` walk entries per cycle but the RenameMap consumes only `RmapSquashWidth`. Rename must buffer the excess in a skid buffer of depth `ceil(SquashWidth / RmapSquashWidth) × (SeqNumWidth + log2(MaxDestRegs+1) × (RegIdWidth + 2 × PhysRegIdWidth))` bits and process them over subsequent cycles. See gem5 ref §3.3.1 and `Rename_Block_Spec.md`.
  >
  > **Cross-block note:** `N_squash` in this spec = `RmapSquashWidth × MaxDestRegs` (RenameMap's write-port width). `Rename_Block_Spec.md` §1.3 defines `N_squash = SquashWidth × MaxDestRegs` (ROB walk width) — this is a cross-block inconsistency to be reconciled (see Cross-Block Conflicts §5).

### Issue 17: Checkpoint-ID WIDTH mismatch (Consistency §3.2, MAJOR — CROSS-BLOCK)

- **Review claim**: This spec uses `log2(MaxCheckpoints+1)` (e.g., 4 bits for 8 slots). `FreeList_Block_Spec.md` §2.4 uses `ceil(log2(NumCheckpoints))` (e.g., 3 bits for 8 slots). The gem5 reference uses `ceil(log2(NumCheckpoints))`. The two CL sibling specs disagree on both the formula and the parameter name (`MaxCheckpoints` vs. `NumCheckpoints`). The `+1` suggests a sentinel encoding that FreeList does not account for.
- **Validity**: **Valid.** Evidence:
  - CL RenameMap §2.3 (lines 105, 108, 110, 113): `log2(MaxCheckpoints+1)`, parameter `MaxCheckpoints` (§7 line 348).
  - CL Rename §1.3 (lines 84, 87, 89, 92): `log2(MaxCheckpoints+1)`, parameter `MaxCheckpoints` (§7 line 642, with note "must equal FreeList `NumCheckpoints`").
  - CL FreeList §2.4 (lines 82, 84): `ceil(log2(NumCheckpoints))`, parameter `NumCheckpoints` (§7 line 313).
  - gem5 ref §3.1.1 (lines 640, 643): `ceil(log2(NumCheckpoints))`, parameter `NumCheckpoints`.
  - The Rename §7 note (line 642) explicitly acknowledges the mismatch: "must equal FreeList `NumCheckpoints` for atomic save/restore" — but uses a different name.
- **HW adaptation assessment**: For atomic save/restore, the slot-ID field passed to both blocks must be the same width. The `+1` sentinel in RenameMap+Rename is undefined (Issue 15) and not adopted by FreeList. Dropping the `+1` and aligning on `ceil(log2(NumCheckpoints))` + parameter name `NumCheckpoints` matches the gem5 ref and FreeList, and eliminates the undefined-sentinel problem.
- **Recommendation**: **FLAG FOR MAIN-AGENT ARBITRATION.** Recommend adopting `ceil(log2(NumCheckpoints))` and parameter name `NumCheckpoints` across RenameMap, Rename, and FreeList (matching gem5 ref + FreeList). See Cross-Block Conflicts §2.
- **Proposed spec change**: See Cross-Block Conflicts section — not unilaterally applied.

### Issue 18: Checkpoint ACK/DONE naming (Consistency §3.2, MINOR — subsumed by Issue 7)

- **Review claim**: This spec uses `rmap_checkpoint_save_ack`/`rmap_checkpoint_restore_ack`; gem5 ref uses `rmap_ckpt_save_done`/`rmap_ckpt_restore_done`; FreeList uses `fl_ckpt_restore_done`. Functionally equivalent but the verb (`ack` vs. `done`) differs across siblings.
- **Validity**: **Valid.** Subsumed by Issue 7 (checkpoint signal naming). The `_ack` verb implies single-cycle request/acknowledge; `_done` implies completion of a potentially multi-cycle operation. Since checkpoint save/restore are explicitly multi-cycle (§5 lines 277-278), `_done` is more accurate.
- **Recommendation**: **FLAG FOR MAIN-AGENT ARBITRATION** (part of Issue 7). Recommend `_done` verb.
- **Proposed spec change**: See Cross-Block Conflicts §1.

### Issue 19: `cmt_map_is_commit` granularity (Consistency §3.2, OK)

- **Review claim**: This spec §2.2 (line 89) and gem5 ref §3.2.1 both describe `cmt_map_is_commit` as a global bundle-level signal. Consistent.
- **Validity**: **Valid (OK).** Evidence: CL RenameMap §2.2 (line 89) "Asserted for Commit-driven updates; when set, both speculative and architectural maps are written." gem5 ref §3.2.1 (line 698) "This is a global signal for the entire commit bundle."
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 20: Reset/init ordering (Consistency §3.2, OK)

- **Review claim**: Consistent with `FreeList_Block_Spec.md` §4.5 and §8 Constraint 5.
- **Validity**: **Valid (OK).** Evidence: CL RenameMap §4.7 (line 266) "The FreeList must be initialized before the RenameMap because the initial architectural mappings consume the first `NumArchRegs` physical registers of each class." CL FreeList §4.5 (line 212) "The FreeList must be fully initialized before RenameMap initialization begins." gem5 `regfile.cc:144-194` `PhysRegFile::initFreeList` loads all phys regs into FreeList; the initial arch mappings pull the first `NumArchRegs` from it. The "consume" wording is the correct HW model.
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 21: Combinational lookup vs. registered update (Control/Data Flow §2, OK)

- **Review claim**: Correctly stated — `lookup()` combinational (§4.1, §5); `rename()`/`setEntry()` registered writes visible next cycle (§4.2, §4.3, §5). Same-cycle read-after-write resolved via bypass (§3.3, Constraint 3). Matches gem5 ref §4.1.
- **Validity**: **Valid (OK).** Evidence: CL RenameMap §5 (lines 272-278) timing table; §8 Constraint 3 (line 358). gem5 ref §4.1 (lines 796-798). The registered-write + bypass model is a correct HW adaptation (gem5 deviation #8, line 1056).
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 22: Bypass priority (Control/Data Flow §2, OK)

- **Review claim**: "Latest matching entry wins; `setEntry()` entries take priority over `rename()` entries for the same `arch_idx`" (line 149). Matches gem5 ref §2.3.1.
- **Validity**: **Valid (OK).** Evidence: CL RenameMap §3.3 (line 149). gem5 ref §2.3.1 (line 168). gem5 C++ has no bypass (instantaneous writes), so this is a HW construct — but the priority rule is the natural one.
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 23: Commit/squash mutual exclusion (Control/Data Flow §2, OK)

- **Review claim**: §4.3 line 229 and Constraint 2 (line 357). Consistent with gem5 ref §2.8.
- **Validity**: **Valid (OK).** Evidence: CL RenameMap §4.3 (line 229) "Commit and squash recovery are mutually exclusive." §8 Constraint 2 (line 357). gem5 ref §2.8 (line 375) "These two callers are mutually exclusive — a squash stalls the pipeline."
  - **CONTEXT.md cross-check:** CONTEXT.md item 25: "Commit/squash mutual exclusion not enforced: both set_req and commit_set_req can be called in same cycle without error." This is an **implementation gap**, not a spec gap — the spec correctly states the constraint; the implementation does not enforce it. The spec is correct; the implementation should be fixed (or the spec should note that the constraint is not enforced in the CL model).
- **Recommendation**: **ACCEPT WITH FIX.** The spec is correct; add a CONTEXT.md-acknowledging note.
- **Proposed spec change**: Append to §8 Constraint 2 (line 357):
  > **Implementation note (CONTEXT.md item 25):** In the current PyMTL3 CL model this mutual exclusion is not enforced at the interface — both `rmap_set_*` and `cmt_map_*` can be called in the same cycle without error. The CL model relies on the caller (Commit/Rename) to honor the exclusion. The RTL implementation should add an assertion or arbiter.

### Issue 24: Checkpoint atomicity with FreeList — simultaneous assertion not explicit (Control/Data Flow §2, MINOR)

- **Review claim**: The spec does not explicitly state that Rename asserts `rmap_checkpoint_save_valid` and `fl_ckpt_save_valid` (and the restore pair) in the same cycle. The gem5 ref §2.9 is explicit ("Rename asserts ... simultaneously").
- **Validity**: **Valid.** Evidence: CL RenameMap §2.3 (line 100) "The RenameMap checkpoint is always saved/restored atomically with the FreeList checkpoint (`fl_ckpt_*`)." §3.4 (line 165) "The FreeList checkpoint state is saved/restored atomically with the RenameMap checkpoint." §8 Constraint 5 (line 360) "A checkpoint must capture a consistent snapshot of the speculative map and FreeList state." None of these explicitly state that Rename asserts both `rmap_checkpoint_save_valid` and `fl_ckpt_save_valid` **in the same cycle**. gem5 ref §2.9 (line 448): "Rename asserts `rmap_ckpt_save_valid` + `rmap_ckpt_id` + `rmap_ckpt_tid` to the RenameMap and `fl_ckpt_save_valid` + `fl_ckpt_save_id` to the FreeList simultaneously, ensuring atomic capture of both structures."
- **HW adaptation assessment**: The simultaneous assertion is a correctness requirement for atomic capture. Stating it explicitly removes ambiguity.
- **Recommendation**: **ACCEPT WITH FIX.** Add explicit statement.
- **Proposed spec change**: Append to §2.3 (after line 100):
  > **Atomic capture:** Rename asserts `rmap_checkpoint_save_valid` (to RenameMap) and `fl_ckpt_save_valid` (to FreeList) in the **same cycle**, with the same slot ID, to ensure atomic capture of both structures. The restore pair (`rmap_checkpoint_restore_valid` + `fl_ckpt_restore_valid`) is similarly asserted simultaneously. See gem5 ref §2.9.

### Issue 25: Init ordering (Control/Data Flow §2, OK)

- **Review claim**: "The FreeList must be initialized before the RenameMap because the initial architectural mappings consume the first `NumArchRegs` physical registers of each class" (line 266). Consistent with `FreeList_Block_Spec.md` §4.5 and `regfile.cc:144-194`.
- **Validity**: **Valid (OK).** Same as Issue 20. Evidence confirmed.
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 26: SRAM write priority (Commit vs. Rename, same `arch_reg`) not stated (Control/Data Flow §2, MINOR)

- **Review claim**: The bypass priority is given, but the underlying SRAM write priority for conflicting same-cycle writes is absent. The gem5 ref §4.1 specifies "Commit `setEntry()` has highest priority ... a concurrent `rename()` write to the same `arch_reg` is discarded."
- **Validity**: **Valid.** Evidence: CL RenameMap §3.3 (line 149) gives bypass priority ("setEntry > rename") but does not state the SRAM write priority. gem5 ref §4.1 (lines 808-814) explicitly states: "1. Commit `setEntry()` ... has highest priority ... a concurrent `rename()` write to the same `arch_reg` is discarded. 2. Rename `rename()` has lower priority ... Rename stalls. 3. Squash recovery `setEntry()` never conflicts with `rename()` because Rename is stalled during squash recovery."
- **HW adaptation assessment**: For a CL model with immediate updates this rarely matters, but the priority should be stated for the RTL target. The bypass priority (setEntry > rename) already implies the SRAM write priority, but making it explicit removes ambiguity.
- **Recommendation**: **ACCEPT WITH FIX.** Add the SRAM write priority statement.
- **Proposed spec change**: Append to §3.3 (after line 149) or add to §8 as a new constraint:
  > **SRAM write priority (same-cycle conflicting writes to the same `arch_reg`):** (1) Commit `setEntry()` (via `cmt_map_*`, `cmt_map_is_commit` asserted) has highest priority — a concurrent `rename()` write to the same `arch_reg` is discarded and Rename stalls/retries. (2) Squash recovery `setEntry()` (via `rmap_set_*`) never conflicts with `rename()` (Rename is stalled during squash) or with Commit `setEntry()` (a squash stalls the pipeline, preventing Commit). See gem5 ref §4.1.

### Issue 27: Squash recovery flow (Control/Data Flow §2, OK)

- **Review claim**: Correctly orders (optional) checkpoint restore → bypass invalidation → ROB walk → `rmap_set_req` + `cmt_fip_write` + `scoreboard.setReg`. Matches gem5 ref §2.9 and `O3_Control_Spec.md` §3.4. The bypass-buffer invalidation on restore (line 243) is correctly included.
- **Validity**: **Valid (OK).** Evidence: CL RenameMap §4.6 (lines 239-251). gem5 ref §2.9 (lines 498-553). The bypass invalidation (§4.6 step 1, line 243) matches gem5 ref §2.9 restore step 2 (line 503).
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 28: Checkpoint save during ongoing renames not addressed (Control/Data Flow §2, MINOR)

- **Review claim**: The gem5 ref §2.9 has extensive analysis (snapshot-buffer vs. stall-rename vs. accept-inconsistency). For CL with immediate map updates this is less critical, but the spec should at least state the intended behavior.
- **Validity**: **Valid.** Evidence: CL RenameMap §5 (line 277) "Checkpoint save | Background multi-cycle | ... Rename is not stalled." gem5 ref §2.9 (lines 470-478) discusses three approaches: (1) snapshot buffer (recommended), (2) stall rename, (3) accept inconsistency. The CL spec states "Rename is not stalled" but does not address how the snapshot captures same-cycle renames.
- **HW adaptation assessment**: For CL with immediate map updates (line 151: "the map can be modeled as updated immediately, so the bypass buffer is implicit"), the snapshot captures the current state atomically at end-of-cycle — there is no multi-cycle save consistency problem in the CL model. This is primarily an RTL concern.
- **Recommendation**: **ACCEPT WITH FIX.** Add a one-line CL-model statement (per the review's suggestion).
- **Proposed spec change**: Append to §5 (after the Checkpoint save row, line 277):
  > **CL model:** In the PyMTL3 CL model the map is updated immediately (bypass is implicit), so the checkpoint snapshot captures the post-rename state atomically at end-of-cycle — no snapshot buffer or rename stall is needed. The multi-cycle save consistency analysis (snapshot-buffer vs. stall-rename vs. accept-inconsistency) in gem5 ref §2.9 applies to the RTL target.

### Issue 29: `rmap_arch_verify_fail` unimplementable (HW Friendliness §4, MAJOR)

- **Review claim**: No scan procedure, no trigger, no timing, no `ArchVerifyStealInterval` parameter. Either fully specify (per gem5 ref §2.8) or remove the signal and the feature.
- **Validity**: **Valid.** Same as Issues 2 and 13. See Issue 2 for full evidence and recommendation.
- **Recommendation**: **ACCEPT — REMOVE THE SIGNAL AND DEFER THE FEATURE** (same as Issue 2).

### Issue 30: Checkpoint triggers unimplementable (HW Friendliness §4, MAJOR)

- **Review claim**: Without trigger conditions (branch type? interval counter reset?), a CL/RTL implementer cannot generate `rmap_checkpoint_save_valid`.
- **Validity**: **Valid.** Same as Issue 3. See Issue 3 for full evidence and recommendation.
- **Recommendation**: **ACCEPT WITH FIX — FULLY SPECIFY TRIGGERS BUT MARK AS DEFERRED** (same as Issue 3).

### Issue 31: Checkpoint storage ownership must be resolved (HW Friendliness §4, MAJOR)

- **Review claim**: Must be resolved before SRAM allocation.
- **Validity**: **Valid.** Same as Issue 12. See Issue 12 for full evidence and recommendation.
- **Recommendation**: **FLAG FOR MAIN-AGENT ARBITRATION** (same as Issue 12).

### Issue 32: `regFile` port for MiscReg lookup (HW Friendliness §4, MINOR)

- **Review claim**: `lookup()` for `MiscRegClass` requires a read path to the PhysRegFile's misc-reg-id array. This port is not in §2. Add it (or state that misc-reg-id is a compile-time constant table wired in at construction).
- **Validity**: **Valid.** Same as Issue 9. See Issue 9 for full evidence and recommendation.
- **Recommendation**: **ACCEPT WITH FIX** (same as Issue 9).

### Issue 33: `RmapSquashWidth` vs. `SquashWidth` skid buffer (HW Friendliness §4, MINOR)

- **Review claim**: §7 defines both but does not describe the required skid buffer in Rename when `RmapSquashWidth < SquashWidth`. The gem5 ref §3.3.1 note and §6 cover this. Add a one-line pointer.
- **Validity**: **Valid.** Same as Issue 16. See Issue 16 for full evidence and recommendation.
- **Recommendation**: **ACCEPT WITH FIX** (same as Issue 16).

### Issue 34: Software-isms (HW Friendliness §4, OK)

- **Review claim**: `regFile.getInitPhysReg()`, `regFile.getMiscRegId()`, `phys.isAlwaysReady()`, `phys.numPinnedWrites` are method calls. The spec's note (line 41) that the PyMTL3 CL model uses scalar method-based messages makes this acceptable for CL; the RTL mapping is to signals. No `std::map`/hash-map software-isms — the map is correctly SRAM-indexed.
- **Validity**: **Valid (OK).** Evidence: CL RenameMap §2 (line 41) "The PyMTL3 CL model uses the scalar method-based messages defined in `rename_renamemap_ifc.py`..." The map is `spec_map[tid][class][arch_idx]` (SRAM-indexed, §3.1 line 124). gem5 C++ `SimpleRenameMap::map` is `std::vector<PhysRegIdPtr>` (rename_map.hh:74) — functionally equivalent to SRAM.
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 35: Reset behavior — bypass clear missing (HW Friendliness §4, MINOR)

- **Review claim**: §4.7 covers map init and `invalidate_all_checkpoints()`. Does not mention clearing the bypass write buffer on reset.
- **Validity**: **Valid.** Evidence: CL RenameMap §4.7 (lines 254-266) reset pseudocode initializes `spec_map`/`arch_map` and calls `invalidate_all_checkpoints()`, but does not clear the bypass write buffer. gem5 ref §2.9 restore step 2 (line 503) clears the bypass buffer on checkpoint restore; the same should apply to reset.
- **HW adaptation assessment**: A stale bypass entry after reset could forward a wrong mapping. Clearing on reset is a correctness requirement.
- **Recommendation**: **ACCEPT WITH FIX.** Add bypass clear to §4.7.
- **Proposed spec change**: In §4.7 reset pseudocode (after line 263, before `invalidate_all_checkpoints()` or after):
  ```
  // Clear bypass write buffer (all per-class entries invalidated)
  for c in 0..NumRegClasses_renameable-1:
      bypass_buffer[c].clear_all_entries()
  ```
  And add a line: "The bypass write buffer (§3.3) is cleared on reset to prevent stale entries from forwarding incorrect mappings."

### Issue 36: Port counts / pipeline latency (HW Friendliness §4, OK)

- **Review claim**: Appropriately omitted for a CL spec (the gem5 ref's extensive port-budget and sub-bank analysis is RTL-level). §5 timing table is sufficient.
- **Validity**: **Valid (OK).** Evidence: CL RenameMap §5 (lines 270-278) gives operation latencies. The gem5 ref §4.3 (lines 853-901) has extensive port-count tables and sub-bank analysis — correctly omitted from the CL spec.
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 37: Appropriately concise (Conciseness §5, GOOD)

- **Review claim**: ~360 lines vs. ~1200 in the gem5 reference. The spec correctly sheds the gem5 ref's area budgets, sub-bank interleaving, multi-pump SRAM analysis, and review-resolution log.
- **Validity**: **Valid (GOOD).** The CL spec is 361 lines; the gem5 ref is ~1250 lines.
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 38: No legacy/dead interfaces except `rmap_arch_verify_fail` (Conciseness §5, OK)

- **Review claim**: All declared signals are referenced by at least one functional section, except `rmap_arch_verify_fail`.
- **Validity**: **Valid (OK).** Confirmed by the Issue 2 analysis. Removing `rmap_arch_verify_fail` resolves this.
- **Recommendation**: **ACCEPT (resolved by Issue 2 fix).**

### Issue 39: No change-history commentary (Conciseness §5, GOOD)

- **Review claim**: Clean.
- **Validity**: **Valid (GOOD).**
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 40: PyMTL3 CL notes helpful (Conciseness §5, GOOD)

- **Review claim**: Lines 41, 151, 237 are helpful and correctly scoped to the CL model.
- **Validity**: **Valid (GOOD).**
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 41: Minor redundancy (Conciseness §5, OK)

- **Review claim**: §1 (line 20) and §4.6 (line 251) both state the checkpoint-vs-ROB-walk trade-off. Acceptable.
- **Validity**: **Valid (OK).** Mild redundancy aids readability.
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 42: §2.3 checkpoint table (Conciseness §5, OK)

- **Review claim**: Duplicates the `rmap_checkpoint_id` width across 5 rows — could be factored, but the explicit per-row width aids readability.
- **Validity**: **Valid (OK).**
- **Recommendation**: **ACCEPT (no change needed).**

### Issue 43: Parameter table — `MaxCheckpoints` vs. `NumCheckpoints` (Conciseness §5, MINOR)

- **Review claim**: Note `MaxCheckpoints` vs. FreeList's `NumCheckpoints` naming mismatch (see §3.2).
- **Validity**: **Valid.** Same as Issue 17. See Issue 17 for full evidence and recommendation.
- **Recommendation**: **FLAG FOR MAIN-AGENT ARBITRATION** (part of Issue 17).

---

## Cross-Block Conflicts (flagged for main-agent arbitration)

### Conflict 1: Checkpoint signal naming (`_checkpoint_` vs. `_ckpt_`)

- **RenameMap view**: CL RenameMap §2.3 (lines 104-114) uses `rmap_checkpoint_save_valid`, `rmap_checkpoint_save_ack`, `rmap_checkpoint_save_id`, `rmap_checkpoint_restore_valid`, `rmap_checkpoint_restore_id`, `rmap_checkpoint_restore_ack`, `rmap_checkpoint_overflow` — `_checkpoint_` infix, `_ack` verb.
- **Rename view**: CL Rename §1.3 (lines 83-93) uses `rmap_checkpoint_save_valid`, `rmap_checkpoint_id`, `rmap_checkpoint_save_ack`, `rmap_checkpoint_restore_valid`, `rmap_checkpoint_restore_id`, `rmap_checkpoint_restore_ack`, `rmap_checkpoint_overflow` — `_checkpoint_` infix, `_ack` verb (matches RenameMap). Note: Rename uses `rmap_checkpoint_id` (line 84) while RenameMap uses `rmap_checkpoint_save_id`/`rmap_checkpoint_restore_id` — a minor naming inconsistency within the `_checkpoint_` family.
- **FreeList view**: CL FreeList §2.4 (lines 81-85) uses `fl_ckpt_save_valid`, `fl_ckpt_save_id`, `fl_ckpt_restore_valid`, `fl_ckpt_restore_id`, `fl_ckpt_restore_done` — `_ckpt_` infix, `_done` verb.
- **gem5 ref view**: gem5 ref §3.1.1/3.1.2 (lines 639-664) uses `rmap_ckpt_save_valid`, `rmap_ckpt_id`, `rmap_ckpt_save_done`, `rmap_ckpt_save_done_id`, `rmap_ckpt_restore_valid`, `rmap_ckpt_restore_id`, `rmap_ckpt_restore_done`, `rmap_ckpt_restore_done_id`, `rmap_ckpt_overflow` — `_ckpt_` infix, `_done` verb. The gem5 ref also has `_done_id` variants (the slot ID that was saved/restored) that neither CL spec has.
- **gem5 C++ behavior**: No checkpoint mechanism in gem5 (uses history buffer) — cannot adjudicate from C++.
- **HW-friendliness analysis**:
  - The `_ckpt_` infix is shorter, matches the gem5 reference, and is already used by FreeList. Adopting `_ckpt_` everywhere aligns all three CL specs with each other and with the gem5 reference.
  - The `_done` verb better reflects that checkpoint save/restore are multi-cycle operations (§5 lines 277-278: "Background multi-cycle" / "Multi-cycle, pipeline stalled"). An `ack` implies single-cycle request/acknowledge. Since the CL spec explicitly models multi-cycle checkpoint operations, `_done` is semantically more accurate.
  - The gem5 ref's `_done_id` variants (returning the slot ID that was saved/restored) are useful for SMT configurations where multiple threads share checkpoint SRAM. Neither CL spec has them. Adding them is optional but improves SMT debuggability.
- **Recommendation**: **Adopt `_ckpt_` infix + `_done` verb across RenameMap, Rename, and FreeList** (matching gem5 ref + FreeList). Add `_done_id` variants optionally. Concretely (to be applied by the main agent after arbitration):
  1. **RenameMap §2.3**: Rename all `rmap_checkpoint_*` → `rmap_ckpt_*`; rename `_save_ack` → `_save_done`; rename `_restore_ack` → `_restore_done`. Optionally add `rmap_ckpt_save_done_id` and `rmap_ckpt_restore_done_id`.
  2. **Rename §1.3**: Same renames as RenameMap. Also fix `rmap_checkpoint_id` → `rmap_ckpt_id` (line 84).
  3. **FreeList §2.4**: Already uses `_ckpt_` + `_done` — confirm no change needed. Optionally add `fl_ckpt_save_done` (currently only has `fl_ckpt_restore_done`).
- **Owner**: Main-agent arbitration (edits span RenameMap + Rename specs; FreeList is already aligned).

### Conflict 2: Checkpoint-ID width formula and parameter name

- **RenameMap view**: CL RenameMap §2.3 uses `log2(MaxCheckpoints+1)`; §7 (line 348) parameter `MaxCheckpoints`.
- **Rename view**: CL Rename §1.3 uses `log2(MaxCheckpoints+1)`; §7 (line 642) parameter `MaxCheckpoints` with note "must equal FreeList `NumCheckpoints`."
- **FreeList view**: CL FreeList §2.4 uses `ceil(log2(NumCheckpoints))`; §7 (line 313) parameter `NumCheckpoints`.
- **gem5 ref view**: gem5 ref §3.1.1 (line 640) uses `ceil(log2(NumCheckpoints))`; §6 (line 1034) parameter `NumCheckpoints`.
- **The `+1` sentinel issue**: The `+1` in `log2(MaxCheckpoints+1)` implies a sentinel "invalid" slot ID encoding (e.g., 4 bits for 8 slots, with one encoding reserved). However, no sentinel value is defined anywhere in the CL specs. The gem5 ref and FreeList do not use the `+1`. If the sentinel is intended, it must be defined and adopted in FreeList; if not, the `+1` is pure waste.
- **HW-friendliness analysis**:
  - For atomic save/restore, the slot-ID field passed to both RenameMap and FreeList must be the same width. Currently they disagree (4 bits vs. 3 bits for 8 slots).
  - Dropping the `+1` and aligning on `ceil(log2(NumCheckpoints))` matches the gem5 ref and FreeList, eliminates the undefined-sentinel problem, and reduces the field width by 1 bit.
  - The parameter name `NumCheckpoints` is used by the gem5 ref and FreeList; `MaxCheckpoints` is used only by RenameMap and Rename. Aligning on `NumCheckpoints` reduces confusion.
- **Recommendation**: **Adopt `ceil(log2(NumCheckpoints))` and parameter name `NumCheckpoints` across RenameMap, Rename, and FreeList** (matching gem5 ref + FreeList). Drop the undefined `+1` sentinel. Concretely:
  1. **RenameMap §2.3**: Replace all `log2(MaxCheckpoints+1)` → `ceil(log2(NumCheckpoints))`.
  2. **RenameMap §7**: Rename `MaxCheckpoints` → `NumCheckpoints`.
  3. **Rename §1.3 and §7**: Same replacements.
  4. **FreeList §2.4 and §7**: Already aligned — confirm no change needed.
- **Owner**: Main-agent arbitration (edits span RenameMap + Rename specs; FreeList is already aligned).

### Conflict 3: Checkpoint ACK/DONE verb (`_ack` vs. `_done`)

- **RenameMap view**: `rmap_checkpoint_save_ack`, `rmap_checkpoint_restore_ack`.
- **Rename view**: Same as RenameMap.
- **FreeList view**: `fl_ckpt_restore_done` (no `fl_ckpt_save_done`).
- **gem5 ref view**: `rmap_ckpt_save_done`, `rmap_ckpt_restore_done`.
- **Recommendation**: **Adopt `_done` verb** (part of Conflict 1). See Conflict 1 for details.
- **Owner**: Main-agent arbitration (subsumed by Conflict 1).

### Conflict 4: FreeList-checkpoint storage ownership

- **RenameMap view**: CL RenameMap §3.4 (lines 157-163) stores `ckpt_map[slot][class][arch_idx]`, `ckpt_freeList_head[slot][class]`, `ckpt_freeList_tail[slot][class]`, `ckpt_freeList_count[slot][class]`, `ckpt_seqNum[slot]`, `ckpt_tid[slot]`, `ckpt_valid[slot]` — **all** checkpoint state (map + FreeList pointers + metadata) in RenameMap's checkpoint SRAM.
- **FreeList view**: CL FreeList §3.2 (lines 109-113) stores `ckpt_head[c][slot]`, `ckpt_tail[c][slot]`, `ckpt_count[c][slot]` — FreeList's **own** checkpoint storage, separate from RenameMap.
- **gem5 ref view**: gem5 ref §5.3 (lines 971-983) unifies all checkpoint state (map + `freeListHead` + `freeListTail` + `freeListCount` + `seqNum` + `tid` + `valid`) in the RenameMap checkpoint buffer. gem5 ref deviation #9 (line 1057): "The checkpoint contains sufficient state to restore both the rename map and the FreeList atomically."
- **gem5 C++ behavior**: No checkpoint mechanism in gem5 — cannot adjudicate from C++.
- **HW-friendliness analysis**:
  - **Option (a) — Unify in RenameMap (gem5 ref's choice):** RenameMap checkpoint SRAM holds everything. FreeList is stateless w.r.t. checkpoints. **Pros:** single SRAM, single save/restore trigger, atomicity trivial. **Cons:** RenameMap needs read/write access to FreeList's internal head/tail/count pointers (cross-block read/write ports); RenameMap checkpoint SRAM is larger; violates the CL family's decomposition philosophy where each block is a passive storage component owning its own state.
  - **Option (b) — Each block owns its own (FreeList spec's choice):** RenameMap stores `ckpt_map` + `ckpt_seqNum` + `ckpt_tid` + `ckpt_valid`; FreeList stores `ckpt_head` + `ckpt_tail` + `ckpt_count`. Both addressed by a common slot ID asserted atomically by Rename. **Pros:** modular encapsulation — each block owns its state; FreeList's checkpoint SRAM is co-located with its FIFO; no cross-block read/write ports; matches the CL family's decomposition. **Cons:** two SRAMs; atomicity requires Rename to assert both `rmap_ckpt_*` and `fl_ckpt_*` in the same cycle (already required by both specs — §2.3 line 100, §3.4 line 165, §8 Constraint 5).
  - **Option (b) is more HW-friendly** for the decomposed CL family: it preserves block encapsulation, avoids cross-block pointer access, and the atomicity requirement is already satisfied by the simultaneous-assertion protocol (Conflict 1 / Issue 24). The gem5 ref's approach (a) was written assuming a monolithic checkpoint SRAM; the CL family's decomposition favors (b).
  - **CONTEXT.md cross-check:** CONTEXT.md item 18: "Checkpoint metadata incomplete: `ckpt_seqNum`, `ckpt_tid`, `ckpt_valid` not stored." This means the implementation does not store the metadata fields that RenameMap §3.4 declares. This is an implementation gap, not a spec design choice — the spec is correct to declare them.
- **Recommendation**: **Adopt Option (b) — each block owns its own checkpoint state.** Concretely:
  1. **RenameMap §3.4**: Remove `ckpt_freeList_head[slot][class]`, `ckpt_freeList_tail[slot][class]`, `ckpt_freeList_count[slot][class]` (lines 158-160). Keep `ckpt_map[slot][class][arch_idx]`, `ckpt_seqNum[slot]`, `ckpt_tid[slot]`, `ckpt_valid[slot]`.
  2. **FreeList §3.2**: Keep `ckpt_head[c][slot]`, `ckpt_tail[c][slot]`, `ckpt_count[c][slot]` as the canonical FreeList checkpoint storage.
  3. **Both specs**: State that the two checkpoint storages are addressed by a common slot ID asserted atomically by Rename (already stated in RenameMap §2.3 line 100 and §3.4 line 165; confirm in FreeList §2.4 line 87).
  4. **CONTEXT.md item 18**: Note that the implementation does not store `ckpt_seqNum`/`ckpt_tid`/`ckpt_valid` — this is an implementation gap to be tracked, not a spec change.
- **Owner**: Main-agent arbitration (edits span RenameMap + FreeList specs).

### Conflict 5: `rmap_set_thread` defined in Rename §1.3 but NOT in RenameMap §2.1

- **Rename view**: CL Rename §1.3 (line 82) defines `rmap_set_thread | ThreadIdWidth | Rename → RenameMap | Thread for squash setEntry`.
- **RenameMap view**: CL RenameMap §2.1 (lines 56-78) does NOT declare `rmap_set_thread`. The `rmap_set_*` request table (lines 62-64) has `rmap_set_req_valid`, `rmap_set_arch_reg`, `rmap_set_phys_reg` — no thread signal.
- **gem5 ref view**: gem5 ref §3.1.1 does not have a separate `rmap_set_thread` — the thread is implied by the per-thread `UnifiedRenameMap` instance (`renameMaps[tid]`). For SMT, the thread is part of the addressing, not a separate signal.
- **HW-friendliness analysis**: For a CL model with per-thread map instances, the thread can be passed as a method argument (encapsulated in the callee interface) or as a separate signal. The Rename spec includes it as an explicit signal; the RenameMap spec omits it. This is an internal inconsistency in the CL family. Since RenameMap is per-thread (`spec_map[tid][class][arch_idx]`, §3.1 line 124), the thread is needed to address the correct map.
- **Recommendation**: **Add `rmap_set_thread` to RenameMap §2.1** (the Rename spec is the consumer; RenameMap is the producer of the response and needs the thread to address the correct per-thread map). Alternatively, if the CL model encapsulates the thread in the method call, state that explicitly in both specs.
- **Proposed spec change (RenameMap, if arbitration agrees)**: Add to §2.1 Rename → RenameMap request table:
  > | `rmap_set_thread` | `ThreadIdWidth` | Rename → RenameMap | Combinational | Thread ID for squash `setEntry` (addresses the correct per-thread `spec_map`) |
- **Owner**: Main-agent arbitration (Rename already defines it; RenameMap needs to add it or both specs need to state that the thread is encapsulated in the method call).

### Conflict 6: `rmap_bypass_stall` and `rmap_free_entries` defined in RenameMap §2.1 but NOT in Rename §1.3

- **RenameMap view**: CL RenameMap §2.1 (lines 77-78) defines `rmap_free_entries[NumRegClasses_renameable]` and `rmap_bypass_stall` as RenameMap → Rename response signals.
- **Rename view**: CL Rename §1.3 (lines 70-93) lists RenameMap → Rename signals: `rmap_lookup_phys_reg`, `rmap_rename_new_phys_reg`, `rmap_rename_prev_phys_reg`, `rmap_can_rename_result`, `rmap_checkpoint_*`. It does NOT list `rmap_free_entries` or `rmap_bypass_stall`.
- **gem5 ref view**: gem5 ref §3.1.2 (lines 656-658) defines both `rmap_can_rename_result`, `rmap_free_entries`, and `rmap_bypass_stall` as RenameMap → Rename signals.
- **HW-friendliness analysis**: `rmap_free_entries` is consumed by Rename's `canRenameBundle()` (gem5 ref §2.7, CL RenameMap §4.5). `rmap_bypass_stall` is consumed by Rename to hold the current rename bundle (CL RenameMap §2.1 line 78). Both are needed by Rename but missing from Rename's consumed-signals table. This is a documentation gap in the Rename spec.
- **Recommendation**: **Add `rmap_free_entries` and `rmap_bypass_stall` to Rename §1.3** (RenameMap already defines them correctly). This is a Rename-spec edit.
- **Proposed spec change (Rename, if arbitration agrees)**: Add to Rename §1.3 RenameMap → Rename table:
  > | `rmap_free_entries[NumRegClasses_renameable]` | `log2(max(NumPhysRegs[c])+1) × NumRegClasses_renameable` | RenameMap → Rename | Per-class free count (for `canRenameBundle()`) |
  > | `rmap_bypass_stall` | 1 | RenameMap → Rename | Asserted when bypass write buffer cannot accept all pending writes; Rename holds the bundle |
- **Owner**: Main-agent arbitration (RenameMap already defines them; Rename needs to add them). This is a Rename-spec edit but is flagged because it was discovered during the RenameMap review.

### Conflict 7: `N_squash` definition mismatch between Rename and RenameMap

- **RenameMap view**: CL RenameMap §2.1 notation (line 47): `N_squash = RmapSquashWidth × MaxDestRegs`.
- **Rename view**: CL Rename §1.3 notation (line 16): `N_squash = SquashWidth × MaxDestRegs`.
- **gem5 ref view**: gem5 ref §3.1.1 (line 636) uses `RmapSquashWidth × MaxDestRegs` for `rmap_set_*` signals. gem5 ref §3.3.1 (lines 759-768) clarifies: `rob_squash_walk_*` signals use `SquashWidth` (ROB-produced); `rmap_set_*` signals use `RmapSquashWidth` (RenameMap-consumed). The RenameMap definition is correct.
- **HW-friendliness analysis**: The `rmap_set_*` interface is RenameMap's input — it should be `RmapSquashWidth × MaxDestRegs` wide (RenameMap's write port count). The `rob_squash_walk_*` interface is `SquashWidth × MaxDestRegs` wide (ROB's output). The Rename spec's `N_squash = SquashWidth × MaxDestRegs` is incorrect for the `rmap_set_*` interface — it confuses the ROB walk width with the RenameMap consumption width. When `RmapSquashWidth < SquashWidth`, Rename skids the excess (see Issue 16).
- **Recommendation**: **Fix Rename §1.3 notation**: `N_squash = RmapSquashWidth × MaxDestRegs` (matching RenameMap and gem5 ref). The `rob_squash_walk_*` signals should use a separate `N_walk = SquashWidth × MaxDestRegs`. This is a Rename-spec edit.
- **Owner**: Main-agent arbitration (Rename-spec edit; RenameMap is correct).

### Conflict 8: `cmt_fip_write_*` referenced in RenameMap §4.6 but declared in Rename §1.8 (not RenameMap §2)

- **RenameMap view**: CL RenameMap §4.6 step 3 (line 247) references `cmt_fip_write(newPhysReg)` but §2 does not declare it.
- **Rename view**: CL Rename §1.8 (lines 168-171) declares `cmt_fip_write_valid[N_squash]`, `cmt_fip_write_phys_reg`, `cmt_fip_write_thread`, `cmt_fip_full`.
- **FreeList view**: CL FreeList §6.3 references the `cmt_fip_write_*` interface as a Rename→Commit signal.
- **gem5 ref view**: gem5 ref §3.2.3 (lines 708-714) declares `cmt_fip_write_valid[SquashWidth × MaxDestRegs]` in the RenameMap spec.
- **HW-friendliness analysis**: `cmt_fip_write_*` is a Rename→Commit signal (the `freeingInProgress` buffer lives in Commit). It does not belong to RenameMap's interface. The CL family's placement (Rename §1.8) is cleaner than the gem5 ref's placement (RenameMap §3.2.3). The RenameMap spec only references it in the squash recovery flow (§4.6) — a cross-reference suffices.
- **Recommendation**: **Add a cross-reference in RenameMap §4.6** (do not declare the signal in RenameMap §2). See Issue 8 for the proposed spec change. This is **not a true conflict** — it is a discoverability gap. The signal is correctly scoped to Rename/Commit.
- **Owner**: RenameMap (add cross-reference in §4.6). Not flagged for arbitration — this is an internal RenameMap edit.

---

## Action Items Summary

| # | Action Item | Severity | Validity | Verdict | Owner |
|---|-------------|----------|----------|---------|-------|
| 1 | Resolve checkpoint signal naming (`_checkpoint_`/`_ack` vs. `_ckpt_`/`_done`) across CL siblings | MAJOR | Valid — RenameMap+Rename use `_checkpoint_`/`_ack`; FreeList+gem5 ref use `_ckpt_`/`_done` | **FLAG-FOR-ARBITRATION** — recommend `_ckpt_`/`_done` (matches gem5 ref + FreeList); `_done` better reflects multi-cycle ops | Main-agent (RenameMap + Rename edits; FreeList aligned) |
| 2 | Resolve checkpoint-ID width (`log2(MaxCheckpoints+1)` vs. `ceil(log2(NumCheckpoints))`) and parameter name (`MaxCheckpoints` vs. `NumCheckpoints`) | MAJOR | Valid — RenameMap+Rename use `+1`/`MaxCheckpoints`; FreeList+gem5 ref use no `+1`/`NumCheckpoints`; `+1` sentinel undefined | **FLAG-FOR-ARBITRATION** — recommend `ceil(log2(NumCheckpoints))` + `NumCheckpoints` (matches gem5 ref + FreeList; drops undefined sentinel) | Main-agent (RenameMap + Rename edits; FreeList aligned) |
| 3 | Resolve FreeList-checkpoint storage ownership (RenameMap §3.4 stores FreeList head/tail/count; FreeList §3.2 also stores them) | MAJOR | Valid — duplicate storage; gem5 ref unifies in RenameMap | **FLAG-FOR-ARBITRATION** — recommend Option (b): each block owns its own checkpoint state (FreeList stores head/tail/count; RenameMap stores map + seqNum/tid/valid); atomicity via simultaneous slot-ID assertion | Main-agent (RenameMap + FreeList edits) |
| 4 | Specify `rmap_arch_verify_fail` producer or remove the signal | MAJOR | Valid — signal declared in §2.2, no producer in §4; CONTEXT.md item 15 confirms not implemented | **ACCEPT — REMOVE SIGNAL AND DEFER FEATURE** — remove from §2.2; document arch-map verification as deferred RTL feature (gem5 ref §2.8); keep architectural map (§3.2) | RenameMap |
| 5 | Specify checkpoint save trigger conditions (branch types, interval counter reset, slot-exhaustion policy) | MAJOR | Valid — §1/§7 mention checkpoints but no triggers; gem5 ref §2.9 enumerates 3 triggers; CONTEXT.md item 17 confirms never initiated | **ACCEPT WITH FIX** — add §4.8 enumerating (1) conditional branch, (2) indirect branch, (3) interval counter; state overwrite-oldest policy; mark as deferred RTL feature (CONTEXT.md item 17) | RenameMap |
| 6 | Add explicit statement that Rename asserts `rmap_checkpoint_save_valid` and `fl_ckpt_save_valid` (and restore pair) in the same cycle | MINOR | Valid — atomicity stated but simultaneous assertion not explicit; gem5 ref §2.9 explicit | **ACCEPT WITH FIX** — add "Atomic capture" note to §2.3 | RenameMap |
| 7 | State SRAM write priority for same-cycle conflicting writes (Commit `setEntry()` > Rename `rename()`) | MINOR | Valid — bypass priority stated, SRAM write priority absent; gem5 ref §4.1 explicit | **ACCEPT WITH FIX** — add SRAM write priority statement to §3.3 or §8 | RenameMap |
| 8 | Add PhysRegFile misc-reg-id read port and `regFile` wiring dependency to §2 or §3 | MINOR | Valid — `regFile.getMiscRegId()`/`getInitPhysReg()` used in §4.1/§4.7 but not in §2; gem5 ref §5.1 lists `regFile` | **ACCEPT WITH FIX** — add §3.5 Wiring Dependencies + Constants table | RenameMap |
| 9 | Define `invalidPhysRegId` constant | MINOR | Valid — used in §4.1 line 175, not defined; gem5 ref §5.1 defines it; `rename_map.hh:173` | **ACCEPT WITH FIX** — add Constants table to §3 | RenameMap |
| 10 | Add bypass-write-buffer clear to §4.7 reset; add `RmapSquashWidth < SquashWidth` skid-buffer note | MINOR | Valid — §4.7 omits bypass clear; §7 omits skid-buffer; gem5 ref §2.9/§3.3.1 cover both | **ACCEPT WITH FIX** — add bypass clear to §4.7; add skid-buffer note to §7 | RenameMap |
| 11 | Cross-reference `canRenameBundle()` and `cmt_fip_write_*` to owning specs | MINOR | Valid — `canRenameBundle()` is Rename-stage (§4.5); `cmt_fip_write_*` is Rename→Commit (§4.6) | **ACCEPT WITH FIX** — add cross-references to §4.5 and §4.6 | RenameMap |

### Additional findings (discovered during validation, not in review action items)

| # | Finding | Severity | Validity | Verdict | Owner |
|---|---------|----------|----------|---------|-------|
| A1 | `rmap_set_thread` defined in Rename §1.3 but not in RenameMap §2.1 | MINOR (cross-block) | Valid — Rename §1.3 line 82 has it; RenameMap §2.1 does not | **FLAG-FOR-ARBITRATION** — add to RenameMap §2.1 or state thread is encapsulated in method call | Main-agent (RenameMap + Rename) |
| A2 | `rmap_bypass_stall` and `rmap_free_entries` defined in RenameMap §2.1 but not in Rename §1.3 consumed signals | MINOR (cross-block) | Valid — RenameMap §2.1 lines 77-78; Rename §1.3 does not list them | **FLAG-FOR-ARBITRATION** — add to Rename §1.3 | Main-agent (Rename edit) |
| A3 | `N_squash` definition mismatch: RenameMap uses `RmapSquashWidth × MaxDestRegs`; Rename uses `SquashWidth × MaxDestRegs` | MINOR (cross-block) | Valid — RenameMap §2.1 line 47 vs Rename §1.3 line 16; gem5 ref confirms RenameMap is correct | **FLAG-FOR-ARBITRATION** — fix Rename §1.3 to `RmapSquashWidth × MaxDestRegs` | Main-agent (Rename edit) |
| A4 | `pinned` sticky flag (1 bit, never cleared) not mentioned in §4.2; CONTEXT.md item 14 confirms pin counters are dead code | MINOR | Valid — gem5 ref §2.5 documents `pinned`; CL spec §4.2 omits it | **ACCEPT WITH FIX** — add cross-reference + CONTEXT.md note to §4.2 | RenameMap |
| A5 | Commit setEntry vectorization: spec declares `N_commit = commitWidth × MaxDestRegs` (§2.2) but CONTEXT.md item 16 confirms implementation is single-slot | MINOR | Valid — spec is correct; implementation deviates | **ACCEPT WITH FIX** — add CONTEXT.md note to §2.2 | RenameMap |
| A6 | Checkpoint metadata (`ckpt_seqNum`, `ckpt_tid`, `ckpt_valid`): spec §3.4 declares them; CONTEXT.md item 18 confirms not stored in implementation | MINOR | Valid — spec is correct; implementation deviates | **ACCEPT WITH FIX** — add CONTEXT.md note to §3.4 | RenameMap |
| A7 | Class match invariant (§8 Constraint 1) not enforced; CONTEXT.md item 24 confirms | MINOR | Valid — spec states constraint; implementation does not enforce | **ACCEPT WITH FIX** — add CONTEXT.md note to §8 Constraint 1 | RenameMap |
| A8 | Commit/squash mutual exclusion (§8 Constraint 2) not enforced; CONTEXT.md item 25 confirms | MINOR | Valid — spec states constraint; implementation does not enforce | **ACCEPT WITH FIX** — add CONTEXT.md note to §8 Constraint 2 | RenameMap |

---

## Summary

**Aggregate:** The review is accurate and well-evidenced — all 11 action items validate against the CL spec, gem5 reference, gem5 C++, and sibling CL specs. Of the 5 MAJOR items, 4 are cross-block conflicts (checkpoint signal naming, checkpoint-ID width, checkpoint storage ownership, and the dangling `rmap_arch_verify_fail` signal) that are **flagged for main-agent arbitration** with concrete recommendations. The 5th MAJOR (checkpoint triggers) is internal to RenameMap and resolvable with a new §4.8 subsection plus a CONTEXT.md-acknowledging deferral note. All 6 MINOR items are cleanly resolvable within the RenameMap spec with the proposed edits.

Validation also uncovered **8 additional findings** (A1-A8): 3 cross-block signal/width inconsistencies (A1: `rmap_set_thread` missing from RenameMap; A2: `rmap_bypass_stall`/`rmap_free_entries` missing from Rename; A3: `N_squash` definition mismatch) flagged for arbitration, and 5 internal spec-implementation reconciliation items (A4-A8) where the spec declares features the implementation does not provide (per CONTEXT.md items 14, 16, 18, 24, 25) — these should be resolved by adding CONTEXT.md-acknowledging notes to the spec rather than removing the spec text, so the spec describes the intended RTL behavior while the implementation gaps are tracked.

The recommended resolution posture: **keep the spec describing the intended RTL behavior** (architectural map, pin counters, checkpoint metadata, class-match assertion, commit/squash mutual exclusion), **add CONTEXT.md notes** where the implementation deviates, **remove the dangling `rmap_arch_verify_fail` signal** (defer the scan to RTL), **fully specify checkpoint triggers** (mark as deferred), and **flag the 6 cross-block conflicts** (checkpoint naming, width, ownership, `rmap_set_thread`, `rmap_bypass_stall`/`rmap_free_entries`, `N_squash`) for main-agent arbitration with the recommendations above.
