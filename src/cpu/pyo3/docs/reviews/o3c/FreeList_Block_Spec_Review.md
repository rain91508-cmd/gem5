# FreeList Block Spec — Review

> **Spec under review:** `block_spec_cl/FreeList_Block_Spec.md`
> **gem5 reference:** `block_spec_gem5/FreeList_Block_Spec.md`, `src/cpu/o3/free_list.{hh,cc}`, `src/cpu/o3/regfile.cc`
> **Upper-level spec:** `block_spec_cl/O3_Control_Spec.md`

## Summary

**PASS WITH MINOR ISSUES** — overall verdict, but with one **BLOCKER** that must be fixed before implementation. The CL spec is a well-structured, appropriately concise distillation of the much longer gem5 reference spec. It correctly captures the per-class FIFO semantics, the combinational allocation path, the 1-cycle registered checkpoint restore, the Guard G1 filtering, and the FIP-drain/commit-free multiplexing model. The main themes of the findings are: (1) an internal inconsistency between the reset value of `tail[c]` and the reclamation pseudocode's "write-then-advance" convention (BLOCKER); (2) two cross-spec width/width-formula mismatches with the Rename and RenameMap CL specs (`fl_alloc_empty[]`/`fl_alloc_count[]` width and checkpoint ID width); (3) a cross-spec contradiction on FIP drain priority between the FreeList spec ("strict priority") and the Commit spec ("reserve `MaxDestRegs` for FIP"); and (4) several coverage gaps relative to the gem5 reference (SMT considerations, superseding-squash FIP clearing, combinational bypass option, zero/locked register handling) that should be added for hardware-friendliness. None of the coverage gaps are functionally wrong on their own, but they leave an implementer without guidance on real edge cases.

## 1. Coverage

### 1.1 Functionality

- **No gaps in core operations.** Allocation (`getReg`, §4.1), reclamation (`addReg`, §4.2), checkpoint save (§4.3), checkpoint restore (§4.4), and reset/initialization (§4.5) are all present and map correctly to the gem5 `SimpleFreeList`/`UnifiedFreeList` C++ in `free_list.hh:71-192` and `regfile.cc:144-194`.
- **MAJOR gap — SMT considerations missing.** The gem5 reference spec has a dedicated Section 2.9 ("SMT Considerations") covering: shared free-list pool across threads, per-thread FIP buffers, per-thread `squash_in_progress[]`, allocation arbitration policy, global empty-flag races, and FIFO-ordering non-determinism across threads. The CL spec is entirely single-threaded in its description and never mentions that the per-class FIFOs are shared across hardware threads. For an O3 CPU that targets `MaxThreads ≥ 1`, this is a real coverage gap. At minimum, §1 and §3.1 should state that the per-class FIFOs are shared (not partitioned) across threads, and §4.1 should note that the FreeList itself performs no thread arbitration (Rename is responsible).
- **MAJOR gap — Superseding-squash FIP behavior missing.** The gem5 reference spec (Section 2.5, "Superseding Squash Behavior") specifies that on a superseding squash the FIP buffer must be cleared before the new walk begins, for both Phase 2 and Phase 3 prior states, and documents the checkpoint-restore + FIP-clear ordering. The CL spec does not address superseding squash at all. Since the CL spec's §8 constraint 7 imposes a FIP-buffer sizing bound that depends on "only one squash per thread in progress at a time," the spec must state how that invariant is maintained when a new squash supersedes a prior one.
- **MINOR gap — Combinational bypass option not mentioned.** The gem5 reference spec (Section 4.2) describes an optional combinational bypass from `cmt_fl_free_*` to `fl_alloc_resp_*` and recommends it for high-throughput designs. The CL spec §4.2 simply states "no combinational bypass" as if it were a hard requirement. This is a valid design choice but the spec should acknowledge the bypass as an explicitly-rejected alternative (with rationale) rather than leaving an implementer to discover it from the gem5 reference.
- **MINOR gap — Zero/constant and locked register handling missing.** The gem5 reference spec (Section 2.12) explains that the `newPhysReg != prevPhysReg` guard naturally handles RISC-V `x0` and initial architectural mappings. The CL spec's §8 constraint 6 mentions Guard G1 but does not explain the zero-register / locked-register semantics. A one-line note in §4.2 would close this gap.
- **MINOR gap — Checkpoint data-integrity rationale missing.** §3.1 asserts the depth is `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` "to support checkpoint recovery without wrap-around corruption" but never explains the wrap-around hazard (tail wrapping past the checkpointed head). The gem5 reference spec Section 2.11.3 has the full analysis. A 2-3 sentence summary would make the oversizing requirement defensible.
- **MINOR gap — Per-class port serialization algorithm missing.** §4.1 mentions that "a hardware implementation may limit per-class FIFO read ports and require Rename to truncate the bundle," but gives no algorithm. The gem5 reference spec Section 2.2 has a concrete cumulative-demand truncation algorithm. Since the CL spec is the implementation-facing spec, it should carry this algorithm (or explicitly defer to the Rename spec).
- **MINOR gap — `cmt_fip_write_*` interface not summarized.** The CL spec only mentions `cmt_fip_write_*` in passing in §6.3. The gem5 reference spec Section 3.2 documents this interface for completeness. Not strictly a FreeList interface, but a one-line cross-reference to the Commit/Rename specs would help.

### 1.2 Interfaces

- **Core interfaces covered.** The alloc request/response (§2.1, §2.2), reclamation (§2.3), and checkpoint save/restore (§2.4) signal tables match the gem5 reference spec Section 3 signal tables in names, directions, and timing, and correctly reflect the C++ `getReg`/`addReg`/`hasFreeRegs`/`numFreeRegs` semantics.
- **MINOR — `fl_ckpt_save_id` and `fl_ckpt_restore_id` carry no thread ID.** The CL spec's checkpoint interface has only a slot ID, no thread ID. The RenameMap CL spec (Section 1.5) defines `rmap_checkpoint_tid` / `rmap_checkpoint_save_tid` / `rmap_checkpoint_restore_tid`. If FreeList checkpoints are per-thread (which they must be, since FreeList state is shared but checkpoints are taken per-thread Rename context), the CL spec should either add a `fl_ckpt_*_tid` signal or state explicitly that the slot ID is globally unique (not per-thread). The gem5 reference spec is silent on this too, so it is a shared gap, but the CL spec should resolve it.
- **MINOR — No save-ack signal.** The CL spec defines `fl_ckpt_restore_done` but no `fl_ckpt_save_done`/`fl_ckpt_save_ack`. The Rename CL spec §3.9 says "do not request a new save until `rmap_checkpoint_save_ack`," implying the RenameMap ack is the gating signal for both. This is acceptable but the FreeList spec should state that FreeList save is combinational and has no ack (so atomicity is governed by the RenameMap ack).

### 1.3 States

- **Core state covered.** `freeLists[c]`, `head[c]`, `tail[c]`, `count[c]` (§3.1) and `ckpt_head[c][slot]` / `ckpt_tail[c][slot]` / `ckpt_count[c][slot]` (§3.2) match the gem5 reference spec Section 5.1/5.4.
- **MINOR — `ckpt_valid` bit missing.** §4.5 item 3 says "All checkpoint storage is invalidated" on reset, but §3.2 defines no `ckpt_valid` register. The gem5 reference spec Section 5.4 explicitly lists `ckpt_valid` (1 bit × `NumCheckpoints`). Either add the valid bit to §3.2 or change the reset text to "all checkpoint head/tail/count values are reset to zero" (which makes "invalidation" implicit).
- **MINOR — Pointer widths not stated.** §3.1 defines the queue depth but does not give the pointer width as `ceil(log2(FreeListDepth[c]))`. The gem5 reference spec Section 2.11.1 gives the explicit width. A one-line addition would help RTL sizing.

## 2. Control / Data Flow Correctness

- **[BLOCKER] Reset `tail[c]` value contradicts the reclamation pseudocode convention.** §4.5 item 2 specifies `tail[c] = NumPhysRegs[c] - 1` after loading all `NumPhysRegs[c]` registers at indices `0..NumPhysRegs[c]-1`. But §4.2's reclamation pseudocode uses a **write-then-advance** convention:
  ```
  freeLists[c][next_tail[c]] = cmt_fl_free_phys_reg[j]   // write at tail
  next_tail[c] = (next_tail[c] + 1) % depth[c]            // then advance
  ```
  This convention requires `tail` to point to the **next free slot**, i.e. `tail[c] = NumPhysRegs[c]` (mod `depth[c]`) after reset — not `NumPhysRegs[c] - 1`. With the spec's current reset value, the first `addReg` after reset writes at index `NumPhysRegs[c]-1`, **overwriting the last-loaded physical register** (the highest-index register of the class), then advances `tail` to `NumPhysRegs[c]` and increments `count` to `NumPhysRegs[c]+1`. The allocation path (§4.1) uses the consistent read-then-advance convention (`head` = next entry to read), so `head=0` is correct, but `tail` is off by one. The fix is `tail[c] = NumPhysRegs[c]` (or equivalently `NumPhysRegs[c] % depth[c]`). Note: the gem5 reference spec Section 2.8.1 has the same `NumPhysRegs[c] - 1` text, but it does not pin down the push convention with explicit pseudocode, so it is ambiguous rather than self-contradictory. The CL spec is the one that is internally inconsistent and must be fixed. (Cross-checked against `free_list.hh:83` `SimpleFreeList::addReg` → `freeRegs.push(reg)` and `regfile.cc:154` `addRegs(begin, end)`, which load in index order — confirming that after init the next free slot is at index `NumPhysRegs[c]`.)

- **[MAJOR] Checkpoint save atomicity timing is under-specified and conflicts with the RenameMap save latency.** §2.4 and §4.3 state FreeList checkpoint save is **combinational** (cycle N), and §2.4 asserts "Checkpoint save/restore is atomic with RenameMap checkpoint operations." But the RenameMap CL spec (Section 1.5) defines `rmap_checkpoint_save_ack` as a **registered** one-cycle-pulse signal, meaning RenameMap save completes in cycle N+1. If FreeList captures FIFO state at cycle N and RenameMap captures map state at cycle N+1, the two snapshots are not from the same architectural instant — any rename/commit/free that occurs between N and N+1 creates a divergence. The CL spec must either (a) state that the pipeline is stalled for the save cycle so N and N+1 see the same state, or (b) make the FreeList save registered (1-cycle) to match RenameMap. The gem5 reference spec Section 4.5 is also combinational for FreeList save and has the same latent issue, so this should be resolved in the CL spec rather than inherited.

- **[MAJOR] FIP drain priority contradicts the Commit CL spec.** §2.3 and §8 constraint 8 state **strict priority**: "commit-time frees take strict priority; FIP drain fills remaining slots." The gem5 reference spec Section 2.10.3 agrees ("Commit-time frees never stall ... `freeingInProgress` drain is deferred to subsequent cycles"). However, the Commit CL spec §3.10 states: "If `budget` would be zero, reserve at least `MaxDestRegs` slots for FIP drain to guarantee forward progress." These are mutually exclusive: strict priority lets commit-time frees consume all `N_free` slots leaving zero for FIP; the Commit spec forces at least `MaxDestRegs` slots to FIP even when commit-time frees could use them. One of the two specs is wrong. Since the gem5 reference supports strict priority (and FIP entries "can wait"), the FreeList spec is consistent with gem5 and the Commit spec is the deviator — but the FreeList spec should explicitly call out the contradiction and state which policy is authoritative, because an implementer reading both specs will be blocked. (Forward-progress for FIP is a legitimate concern; if the Commit spec's reservation is intended, the FreeList spec's §8 constraint 8 and §2.3 must be rewritten to match.)

- **[MINOR] Same-cycle alloc+reclaim "no bypass" matches gem5 default but is over-stated.** §4.2 correctly states the allocation response reflects pre-reclamation state (matching gem5 reference Section 4.2's default one-cycle gap). But the gem5 reference explicitly recommends the combinational bypass as the default for high-throughput designs. The CL spec's flat "no combinational bypass" reads as a hard constraint. Recommend rewording to "no combinational bypass is provided by default; an optional bypass may be added (see gem5 reference §4.2)" so implementers know it is a permitted optimization.

- **[MINOR] Checkpoint restore pseudocode (§4.4) does not show the register boundary.** The `if fl_ckpt_restore_valid:` block reads as a combinational assignment, but §4.4 text and §5.3 timing table say restore is a 1-cycle registered operation. The pseudocode should mark the assignments as registered (e.g., `head[c] <= ckpt_head[c][slot]` or a comment), otherwise an RTL implementer might implement it combinationally.

- **Guard G1 filtering — correctly specified.** §2.3, §4.2, §6.3, and §8 constraint 6 consistently apply `newPhysReg != prevPhysReg` to commit-time frees of `prevPhysReg` and FIP population with `newPhysReg`. Matches gem5 `rename.cc:1029` (commit guard) and `rename.cc:957` (squash guard).

- **FIP drain priority vs commit-time frees — correctly specified in isolation** (modulo the cross-spec contradiction above). §8 constraint 8 and §6.3 correctly note the FreeList only sees `cmt_fl_free_req_*` and is not involved in the FIP protocol directly, matching gem5 reference Section 2.5 Phase 3.

## 3. Internal & Cross-Spec Consistency

### 3.1 Internal Consistency

- **[BLOCKER] Reset `tail[c]` vs reclamation pseudocode — see §2 above.** This is an internal inconsistency within the CL spec: §4.5 reset values do not match the §4.2 push convention.
- **[MINOR] §5.3 Checkpoint Path timing table conflates save and restore.** The cycle-N row lists both "Rename asserts `fl_ckpt_save_valid`" and "Rename asserts `fl_ckpt_restore_valid`" as if they occur together. Save and restore are independent operations; the table should be split into "5.3a Save" and "5.3b Restore" sub-tables (the gem5 reference spec Section 4.5 separates them).
- **[MINOR] §6.3 references "O3_Control_Spec.md Section 3.4" for the `cmt_fip_write_*` interface, but O3_Control_Spec §3.4 uses `freeingInProgress.push(newPhysReg)` notation, not the `cmt_fip_write_*` signal name.** The cross-reference should point to the Rename or Commit CL spec where the signal is actually defined.
- **[MINOR] §8 constraint 7 imposes `FreeInProgressBufDepth` sizing on Commit's FIP buffer.** This is a cross-block constraint stated in the FreeList spec. Acceptable, but should cross-reference the Commit spec's FIP definition for clarity.

### 3.2 Consistency with O3_Control_Spec

- **[MAJOR] `fl_alloc_empty[]` and `fl_alloc_count[]` width mismatch with Rename CL spec.** FreeList CL spec §2.2 defines both signals as `NumRenameableRegClasses` wide (7 bits, classes 0–6). The Rename CL spec §1.4 (line 107) defines `fl_alloc_empty[NumRegClasses]` (8 bits, including `MiscRegClass` slot 7, "always false"). The gem5 reference spec Section 3.1.3 uses `NumRegClasses` (8 bits). For the same physical wire, the two CL specs specify different widths. Either: (a) align FreeList to `NumRegClasses` (8 bits, with Misc slot always-zero/always-false — matches gem5 and Rename), or (b) align Rename to `NumRenameableRegClasses` (7 bits — matches FreeList). Recommend (a) for gem5 consistency. The same width discrepancy applies to `fl_alloc_count[]`.
- **[MAJOR] Checkpoint slot ID width formula mismatch with RenameMap CL spec.** FreeList CL spec §2.4 uses `ceil(log2(NumCheckpoints))` for `fl_ckpt_save_id` / `fl_ckpt_restore_id`. RenameMap CL spec §1.5 uses `log2(MaxCheckpoints+1)` for `rmap_checkpoint_id` / `rmap_checkpoint_save_id` / `rmap_checkpoint_restore_id` (and the formula lacks a `ceil`, which is non-integer for non-power-of-2). For `NumCheckpoints = MaxCheckpoints = 8`: FreeList gives `ceil(log2(8)) = 3` bits; RenameMap gives `log2(9) ≈ 3.17 → 4` bits (assuming implicit ceil). These must be the same width since the two blocks are checkpointed atomically with matching slot IDs. Also, the parameter is named `NumCheckpoints` in FreeList (§7) and `MaxCheckpoints` in RenameMap/Rename — the Rename CL spec §7 notes they "must equal," but the naming inconsistency should be resolved.
- **[MINOR] Checkpoint signal naming pattern mismatch.** FreeList uses `fl_ckpt_save_valid` / `fl_ckpt_restore_valid` / `fl_ckpt_restore_done`. RenameMap uses `rmap_checkpoint_save_valid` / `rmap_checkpoint_restore_valid` / `rmap_checkpoint_save_ack` / `rmap_checkpoint_restore_ack` (note `_checkpoint_` vs `_ckpt_`, and `_ack` vs `_done`). The Rename CL spec §3.9 mixes both: "Assert `rmap_checkpoint_save_valid` / `fl_ckpt_save_valid`" and "stall until `rmap_checkpoint_restore_ack` / `fl_ckpt_restore_done`." The naming asymmetry (`_ack` for RenameMap vs `_done` for FreeList on the restore-complete signal) is confusing and should be harmonized — pick one suffix (`_done` or `_ack`) for both blocks.
- **[MINOR] §1.2 register-class table and `NumRenameableRegClasses` definition are consistent with O3_Control_Spec §2.3** (7 renameable classes, Misc excluded). No issue.
- **[MINOR] §6.3 squash recovery flow is consistent with O3_Control_Spec §3.4** in spirit (Rename walks ROB, populates FIP, Commit drains), but O3_Control_Spec §3.4 uses `freeingInProgress.push(newPhysReg)` rather than the `cmt_fip_write_*` signal name. The two specs should use consistent terminology at the signal level.

## 4. Hardware Implementation Friendliness

- **[BLOCKER] Reset `tail[c]` value (see §2).** An RTL implementer following §4.5 literally would initialize `tail` to `NumPhysRegs[c]-1`, and the first `addReg` would corrupt the free list. This is the most implementation-hostile issue in the spec.
- **[MINOR] Checkpoint restore pseudocode register boundary (see §2).** Mark assignments as registered.
- **[MINOR] Pointer width formula missing (see §1.3).** Add `ceil(log2(FreeListDepth[c]))` for `head`/`tail`.
- **[MINOR] `write_ports_per_class` parameter introduced in §4.5 but absent from §7 parameter table.** Either add it to §7 or rephrase §4.5 to use `W` and define `W` inline.
- **[MINOR] `PhysRegIdWidth` ambiguity (§7).** The formula `ceil(log2(max(NumPhysRegs[c])))` gives only the per-class index width. But §2.3 derives class from `cmt_fl_free_phys_reg[j].classValue()`, implying the wire carries class info too. State whether `PhysRegIdWidth` includes the `RegClassWidth` class field or whether the class is carried on a separate side-band (and if so, add the side-band signal to §2.3). The gem5 `PhysRegId` struct (`regfile.cc:89-140`) carries class + index + flat index; the hardware encoding must be pinned down.
- **[MINOR] No SMT guidance (see §1.1).** An implementer targeting SMT gets no guidance on shared-vs-partitioned FIFOs, thread arbitration, or the empty-flag race. The gem5 reference spec Section 2.9 has this.
- **[MINOR] No superseding-squash guidance (see §1.1).** An implementer has no spec for FIP-buffer clearing on a new squash, which is a real hardware edge case.
- **[MINOR] §4.5 reset duration formula uses `write_ports_per_class` but does not state whether classes are loaded in parallel.** The gem5 reference spec Section 2.8.1 states "All classes can be loaded in parallel if independent write ports are provided per class." The CL spec should state the same — otherwise an implementer might serialize all classes.
- **[GOOD] Per-class FIFO depth and checkpoint sizing are explicit** (§3.1, §7 `FreeListDepth[c]`, `MaxPushesBetweenCheckpoints`). The sizing rationale is brief but sufficient.
- **[GOOD] §4.1 and §4.2 pseudocode is in a hardware-friendly form** (per-class `next_head`/`next_tail`/`pops_remaining`/`next_count` accumulators, then a commit phase). This maps directly to combinational compute + registered commit.
- **[GOOD] §4.5 explicitly states the FreeList-before-RenameMap initialization ordering** with rationale, matching `regfile.cc:154` → `rename_map.cc:58`.

## 5. Conciseness & Clarity

- **[GOOD] The CL spec is appropriately concise** (~320 lines vs. ~1100 for the gem5 reference). It correctly omits the gem5 reference's extensive review-history section (§9) and the verbose gem5-deviation tables (§7) that are not needed for implementation.
- **[MINOR] §5.3 timing table conflation (see §3.1).** Split save and restore.
- **[MINOR] Some gem5-ism method names retained** (`classValue()` in §2.3, §4.2). Acceptable since they map directly to hardware class decode, but a one-line note ("`classValue()` maps to decoding the class field from the PhysRegId wire") would help non-gem5 readers.
- **[MINOR] §1.1 block diagram shows `fl_ckpt_* ↔ Rename` as bidirectional, but the signal table §2.4 splits it into Rename→FreeList (`_save_valid`, `_save_id`, `_restore_valid`, `_restore_id`) and FreeList→Rename (`_restore_done`).** The bidirectional arrow is fine for a high-level diagram but should not be read as a single bidirectional bus.
- **[GOOD] §8 "Correctness Constraints" is a clean, implementable list** (9 items). It correctly carries over the load-bearing invariants from the gem5 reference's 16-item list while dropping the redundant ones.
- **[MINOR] §7 parameter table includes `FreeInProgressBufDepth`** which is a Commit-side parameter. Acceptable as a cross-block constraint but could be marked "(Commit-owned)" for clarity.

## Action Items

1. **[BLOCKER]** Fix §4.5 item 2: change `tail[c] = NumPhysRegs[c] - 1` to `tail[c] = NumPhysRegs[c]` (or `NumPhysRegs[c] % depth[c]`) to match the §4.2 write-then-advance push convention. Verify against §4.1's read-then-advance pop convention for consistency. (Cross-check: `free_list.hh:83` `push()` + `regfile.cc:154` `addRegs` confirm the next-free-slot is at index `NumPhysRegs[c]` after init.)

2. **[MAJOR]** Resolve the `fl_alloc_empty[]` / `fl_alloc_count[]` width mismatch with the Rename CL spec §1.4. Pick one width (`NumRegClasses` = 8, matching gem5 and Rename, recommended) and update FreeList CL spec §2.2 and §1.2 to match. Coordinate with the Rename spec owner.

3. **[MAJOR]** Resolve the checkpoint slot ID width formula mismatch with the RenameMap CL spec §1.5. Standardize on one formula (recommend `ceil(log2(NumCheckpoints))` with `ceil` explicit) and one parameter name (`NumCheckpoints` vs `MaxCheckpoints`). Update §2.4, §7, and the RenameMap spec to match.

4. **[MAJOR]** Resolve the FIP drain priority contradiction with the Commit CL spec §3.10. Decide whether strict priority (FreeList/gem5 position) or `MaxDestRegs`-reserved-for-FIP (Commit position) is authoritative, and align both specs. If keeping strict priority, add a forward-progress argument for why FIP drain cannot starve (or acknowledge that it can be delayed indefinitely under sustained commit pressure, and state any bound).

5. **[MAJOR]** Clarify checkpoint save atomicity timing in §2.4 and §4.3. Either (a) state that the pipeline is stalled during the save cycle so FreeList's combinational save (cycle N) and RenameMap's registered save (cycle N+1) observe identical state, or (b) make FreeList save registered to match RenameMap. Document the chosen mechanism.

6. **[MAJOR]** Add a SMT considerations subsection (mirror gem5 reference §2.9): shared per-class FIFOs across threads, no thread arbitration in FreeList, per-thread FIP buffers (in Commit), empty-flag race handling, FIFO-ordering non-determinism.

7. **[MAJOR]** Add a superseding-squash FIP behavior subsection (mirror gem5 reference §2.5 "Superseding Squash Behavior"): clear FIP buffer before new walk, checkpoint-restore + FIP-clear ordering, Phase 2 vs Phase 3 prior-state handling.

8. **[MINOR]** In §4.2, reword "no combinational bypass" to acknowledge the bypass as an explicitly-rejected (or explicitly-permitted) option, referencing the gem5 reference §4.2 trade-off.

9. **[MINOR]** Add a one-line note on zero/locked register handling in §4.2 (Guard G1 handles RISC-V `x0` and initial arch mappings implicitly).

10. **[MINOR]** Add 2-3 sentences to §3.1 on the checkpoint wrap-around hazard (why depth is oversized by `MaxPushesBetweenCheckpoints`), referencing the gem5 reference §2.11.3.

11. **[MINOR]** Either add `ckpt_valid` to §3.2 (matching gem5 reference §5.4) or change §4.5 item 3 to "all checkpoint head/tail/count values are zeroed" so "invalidation" is well-defined.

12. **[MINOR]** Add explicit pointer width `ceil(log2(FreeListDepth[c]))` to §3.1, and add `write_ports_per_class` to §7 (or rephrase §4.5).

13. **[MINOR]** Clarify `PhysRegIdWidth` in §7: does it include the class field? If `classValue()` is decoded from the PhysRegId wire, state the encoding (class bits + index bits) or add a side-band class signal to §2.3.

14. **[MINOR]** Mark §4.4 checkpoint restore assignments as registered (`<=`) to match the "1-cycle registered operation" text and §5.3 timing.

15. **[MINOR]** Split §5.3 timing table into separate Save and Restore sub-tables to avoid the conflation of save and restore in the cycle-N row.

16. **[MINOR]** Harmonize checkpoint signal naming with RenameMap: use a consistent suffix (`_done` vs `_ack`) and a consistent abbreviation (`_ckpt_` vs `_checkpoint_`) across FreeList, RenameMap, and Rename specs.

17. **[MINOR]** Fix §6.3 cross-reference: point `cmt_fip_write_*` to the Rename or Commit CL spec where the signal is defined, not to O3_Control_Spec §3.4 (which uses `freeingInProgress.push()` notation).

18. **[MINOR]** Add the per-class port serialization algorithm to §4.1 (or explicitly defer to the Rename spec), so an implementer knows how to truncate a rename bundle under port limits.

19. **[MINOR]** State in §4.5 whether per-class FIFO loads occur in parallel during reset (matching gem5 reference §2.8.1), and confirm the pipeline-stall requirement during reset.

20. **[MINOR]** Add a `fl_ckpt_*_tid` signal to §2.4 (or state that slot IDs are globally unique, not per-thread) to resolve the per-thread checkpoint addressing ambiguity.
