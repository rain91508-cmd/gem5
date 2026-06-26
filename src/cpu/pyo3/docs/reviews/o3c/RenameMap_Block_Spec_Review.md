# RenameMap Block Spec — Review

> **Spec under review:** `block_spec_cl/RenameMap_Block_Spec.md`
> **gem5 reference:** `block_spec_gem5/RenameMap_Block_Spec.md`, `src/cpu/o3/rename_map.{hh,cc}`, `src/cpu/o3/regfile.cc`
> **Upper-level spec:** `block_spec_cl/O3_Control_Spec.md`

## Summary

**PASS WITH MINOR ISSUES.** The CL spec is well-structured, appropriately concise (~360 lines vs. ~1200 in the gem5 reference), and faithfully covers the core functionality — per-class arch→phys maps, combinational `lookup()` with bypass, registered `rename()`/`setEntry()`, speculative vs. architectural maps, MiscRegClass identity mapping, ROB-walk squash recovery with optional checkpoint accelerator, and FreeList-first init ordering. The pseudocode matches the C++ semantics in `rename_map.{hh,cc}` and `regfile.cc`. The main themes requiring action are: (a) three **cross-spec inconsistencies** with the sibling `FreeList_Block_Spec.md` and the gem5 reference on checkpoint signal naming, checkpoint-ID width, and FreeList-checkpoint storage ownership; (b) a **dangling signal** `rmap_arch_verify_fail` whose producer logic is never specified; (c) **under-specified checkpoint trigger conditions** (branch vs. interval) even though the feature is declared optional. None of these block a CL implementation that follows the gem5 reference for the missing detail, but they should be reconciled before RTL derivation.

## 1. Coverage

### 1.1 Functionality
- **Core ops covered:** `lookup()` (§4.1), `rename()` (§4.2), `setEntry()` (§4.3), MiscReg handling (§4.4), capacity check (§4.5), squash recovery (§4.6), reset/init (§4.7). Matches `UnifiedRenameMap::{rename,lookup,setEntry}` in `rename_map.hh:205-267` and `SimpleRenameMap::rename` in `rename_map.cc:71-104`.
- **Pinned-writes bookkeeping:** Mentioned inline in the `rename()` pseudocode (lines 195-216) and correctly noted as "stored in the physical register file metadata, not in the RenameMap SRAM" (line 216). However, the `pinned` sticky flag (1 bit, never cleared, used during squash recovery per gem5 ref §2.5) is not mentioned. Since the counters live in PhysRegFile, omission from this spec is acceptable but should be cross-referenced. [MINOR]
- **Architectural map verification scan:** MISSING. The response signal `rmap_arch_verify_fail[MaxThreads]` is declared in §2.2 (line 96) as "One-cycle pulse when the background speculative-vs-architectural map scan detects a mismatch," but §4 (Functionalities) never describes the scan that produces it. The gem5 reference §2.8 specifies the verification procedure, cycle-stealing protocol, and `ArchVerifyStealInterval`. Either describe the scan or remove the signal. [MAJOR]
- **Checkpoint trigger conditions:** UNDER-SPECIFIED. §1 (line 18) says checkpoints are "periodic snapshots ... taken at branch prediction points," and §7 lists `SquashCheckpointInterval` (16-32) but never states: (a) whether saves trigger on conditional branch, indirect branch, or interval counter; (b) how the interval counter resets; (c) slot-exhaustion/overflow policy. The gem5 ref §2.9 enumerates all three triggers and the overwrite-oldest policy. Even for an optional feature, the trigger rules are needed for a CL model that implements checkpoints. [MAJOR]
- **`canRenameBundle()` cumulative check:** §4.5 describes per-class free-count pass-through (`rmap_free_entries`, `rmap_can_rename_result`) but not the cumulative bundle check. The gem5 ref §2.7 notes this is a Rename-stage computation, so omission here is acceptable; flag for cross-reference to `Rename_Block_Spec.md`. [MINOR]
- **ROB-walk squash fallback:** Covered in §4.6 (steps 1-4) and the guard `newPhysReg != prevPhysReg` is implicit in step 3. Consistent with gem5 ref §2.10 and `rename.cc:957`. [OK]
- **`minFreeEntries()` / `numFreeEntries(type)` / `canRename(inst)`:** Covered via the `rmap_free_entries`/`rmap_can_rename_result` signals (§2.1, §4.5). The C++ `minFreeEntries()` (rename_map.hh:275) semantics are not literally reproduced but the per-class signal is a superset. [OK]

### 1.2 Interfaces
- **Rename ↔ RenameMap (§2.1):** All request/response signals present and match the gem5 ref §3.1 widths (`N_rename`, `N_lookup`, `N_squash`). [OK]
- **Commit ↔ RenameMap (§2.2):** `cmt_map_set_req_valid`, `cmt_map_arch_reg`, `cmt_map_phys_reg`, `cmt_map_is_commit`, `cmt_map_set_ack` all present. `cmt_map_is_commit` semantics (write both maps) match gem5 ref §3.2.1. [OK]
- **Checkpoint interface (§2.3):** Naming inconsistency — see §3.2 below. [MAJOR]
- **`cmt_fip_write_*`:** Referenced in §4.6 step 3 (line 247) but not declared in §2 interfaces. The gem5 ref §3.2.3 declares it explicitly. Since the buffer lives in Commit, defining it in the Commit spec is acceptable, but a cross-reference would aid discoverability. [MINOR]
- **PhysRegFile dependency:** `lookup()` pseudocode (§4.1, line 177) calls `regFile.getMiscRegId(arch_reg.index)` for MiscRegClass, and §4.7 calls `regFile.getInitPhysReg(c, a)`. Neither `regFile` nor a misc-reg-id read port appears in §2 interfaces. The gem5 ref §5.1 lists `regFile` as a wiring dependency. [MINOR]
- **`invalidPhysRegId` constant:** Used in §4.1 (line 175) for `InvalidRegClass` but not defined. gem5 ref §5.1 defines it (`rename_map.hh:173`). [MINOR]

### 1.3 States
- **spec_map / arch_map (§3.1, §3.2):** Correctly modeled as per-thread, per-class SRAM banks. Matches gem5 ref §5.1-5.2. [OK]
- **Bypass write buffer (§3.3):** Fields (valid, arch_idx, phys_reg) and priority (latest wins; setEntry > rename) match gem5 ref §2.3.1. Buffer-depth sizing formula is omitted; acceptable for CL since "the map can be modeled as updated immediately, so the bypass buffer is implicit" (line 151). [OK for CL]
- **Checkpoint storage (§3.4):** Includes `ckpt_map`, `ckpt_freeList_head/tail/count`, `ckpt_seqNum`, `ckpt_tid`, `ckpt_valid`. Ownership ambiguity with FreeList spec — see §3.2. [MAJOR]

## 2. Control / Data Flow Correctness

- **Combinational lookup vs. registered update:** Correctly stated — `lookup()` combinational (§4.1, §5); `rename()`/`setEntry()` registered writes visible next cycle (§4.2, §4.3, §5). Same-cycle read-after-write resolved via bypass (§3.3, Constraint 3). Matches gem5 ref §4.1. [OK]
- **Bypass priority:** "Latest matching entry wins; `setEntry()` entries take priority over `rename()` entries for the same `arch_idx`" (line 149). Matches gem5 ref §2.3.1. [OK]
- **Commit/squash mutual exclusion:** §4.3 line 229 and Constraint 2 (line 357). Consistent with gem5 ref §2.8. [OK]
- **Checkpoint save/restore atomicity with FreeList:** Stated in §2.3 (line 100), §3.4 (line 165), and Constraint 5 (line 360). HOWEVER, the spec does not explicitly state that **Rename asserts `rmap_checkpoint_save_valid` and `fl_ckpt_save_valid` (and the restore pair) in the same cycle**. The gem5 ref §2.9 is explicit ("Rename asserts ... simultaneously"). The CL spec relies on the reader inferring this. [MINOR]
- **Init ordering:** "The FreeList must be initialized before the RenameMap because the initial architectural mappings consume the first `NumArchRegs` physical registers of each class" (line 266). Consistent with `FreeList_Block_Spec.md` §4.5 ("The FreeList must be fully initialized before RenameMap initialization begins"). NOTE: in gem5 `regfile.cc:144-194`, `PhysRegFile::initFreeList` loads *all* phys regs into the FreeList, and the initial arch mappings then pull the first `NumArchRegs` from it — so the CL spec's "consume" wording is the correct HW model. [OK]
- **SRAM write priority (Commit vs. Rename, same `arch_reg`):** NOT STATED. The bypass priority is given, but the underlying SRAM write priority for conflicting same-cycle writes is absent. The gem5 ref §4.1 specifies "Commit `setEntry()` has highest priority ... a concurrent `rename()` write to the same `arch_reg` is discarded." For a CL model with immediate updates this rarely matters, but the priority should be stated for the RTL target. [MINOR]
- **Squash recovery flow (§4.6):** Correctly orders (optional) checkpoint restore → bypass invalidation → ROB walk → `rmap_set_req` + `cmt_fip_write` + `scoreboard.setReg`. Matches gem5 ref §2.9 and `O3_Control_Spec.md` §3.4. The bypass-buffer invalidation on restore (line 243) is correctly included. [OK]
- **Checkpoint save during ongoing renames:** Not addressed. The gem5 ref §2.9 has extensive analysis (snapshot-buffer vs. stall-rename vs. accept-inconsistency). For CL with immediate map updates this is less critical, but the spec should at least state the intended behavior (e.g., "in the CL model the snapshot is taken atomically at end-of-cycle"). [MINOR]

## 3. Internal & Cross-Spec Consistency

### 3.1 Internal Consistency
- **Dangling `rmap_arch_verify_fail`:** Declared in §2.2 (line 96) as a Registered signal to Commit/ROB, but no section describes the scan that asserts it. Internal inconsistency: a declared output with no specified producer. [MAJOR]
- **`rmap_free_entries` width:** §2.1 line 77 uses `log2(max(NumPhysRegs[c])+1) × NumRegClasses_renameable` (uniform max width across classes). Functionally correct but slightly wasteful; the per-class width `log2(NumPhysRegs[c]+1)` would be tighter. Acceptable. [MINOR]
- **Checkpoint ID width self-consistency:** §2.3 request and response both use `log2(MaxCheckpoints+1)` — internally consistent. The `+1` implies a sentinel "invalid" slot ID, but no sentinel value is defined or used elsewhere in the spec. [MINOR]
- **`N_squash` definition (line 47):** `RmapSquashWidth × MaxDestRegs`. The `SquashWidth` parameter is also defined (line 50: "`SquashWidth` = ROB entries read per cycle during squash walk, `SquashWidth ≥ RmapSquashWidth`"). The relationship and the skid-buffer implication when `RmapSquashWidth < SquashWidth` (per gem5 ref §3.3.1 note) is not discussed. [MINOR]

### 3.2 Consistency with O3_Control_Spec and Sibling Specs
- **O3_Control_Spec.md:** High-level; §2.2 (lines 119-137) describes speculative/architectural/checkpoint maps, and §3.4 (lines 276-308) describes squash recovery with `setEntry` + `freeingInProgress`. Consistent with this spec. The upper-level spec does not define signal-level names/widths/timing, so no signal conflicts arise. [OK]
- **Checkpoint signal NAMING mismatch [MAJOR]:** This spec (and `Rename_Block_Spec.md` §1.3) use `rmap_checkpoint_*` (`rmap_checkpoint_save_valid`, `rmap_checkpoint_save_ack`, `rmap_checkpoint_restore_id`). The gem5 reference uses `rmap_ckpt_*` (`rmap_ckpt_save_valid`, `rmap_ckpt_save_done`, `rmap_ckpt_restore_done_id`). The sibling `FreeList_Block_Spec.md` §2.4 uses `fl_ckpt_*` (`fl_ckpt_save_valid`, `fl_ckpt_restore_done`). **Within the CL family, RenameMap uses the `_checkpoint_` infix while FreeList uses `_ckpt_`** — inconsistent suffix style between two blocks that must be operated atomically. Recommend unifying on one convention (either `rmap_ckpt_*`/`fl_ckpt_*` or `rmap_checkpoint_*`/`fl_checkpoint_*`).
- **Checkpoint-ID WIDTH mismatch [MAJOR]:** This spec uses `log2(MaxCheckpoints+1)` (e.g., 4 bits for 8 slots). `FreeList_Block_Spec.md` §2.4 uses `ceil(log2(NumCheckpoints))` (e.g., 3 bits for 8 slots). The gem5 reference uses `ceil(log2(NumCheckpoints))`. The two CL sibling specs disagree on both the formula and the parameter name (`MaxCheckpoints` vs. `NumCheckpoints`). For atomic save/restore, the slot-ID field passed to both blocks must be the same width. The `+1` in this spec suggests an "invalid/sentinel" encoding that FreeList does not account for — reconcile either by adopting the sentinel in FreeList or dropping it here.
- **Checkpoint ACK/DONE naming:** This spec uses `rmap_checkpoint_save_ack`/`rmap_checkpoint_restore_ack`; gem5 ref uses `rmap_ckpt_save_done`/`rmap_ckpt_restore_done`; FreeList uses `fl_ckpt_restore_done`. Functionally equivalent but the verb (`ack` vs. `done`) differs across siblings. [MINOR]
- **FreeList-checkpoint storage OWNERSHIP ambiguity [MAJOR]:** This spec §3.4 (lines 158-160) stores `ckpt_freeList_head[slot][class]`, `ckpt_freeList_tail`, `ckpt_freeList_count` *inside the RenameMap checkpoint SRAM*. The sibling `FreeList_Block_Spec.md` §3.2 (lines 111-113) defines its OWN `ckpt_head[c][slot]`, `ckpt_tail[c][slot]`, `ckpt_count[c][slot]`. The gem5 reference §5.3 unifies the FreeList state into the RenameMap checkpoint buffer. Either (a) the RenameMap owns all checkpoint storage and FreeList is stateless w.r.t. checkpoints, or (b) each block owns its own checkpoint storage and they are addressed by the same slot ID — but the spec must say which. As written, the FreeList head/tail/count appears to be stored twice. Recommend: each block stores its own state (FreeList stores head/tail/count; RenameMap stores the map + seqNum + tid + valid), and the two are addressed by a common slot ID asserted atomically by Rename.
- **`cmt_map_is_commit` granularity:** This spec §2.2 (line 89) and gem5 ref §3.2.1 both describe it as a global bundle-level signal. Consistent. [OK]
- **Reset/init ordering:** Consistent with `FreeList_Block_Spec.md` §4.5 and §8 Constraint 5. [OK]

## 4. Hardware Implementation Friendliness

- **`rmap_arch_verify_fail` is unimplementable** as specified: no scan procedure, no trigger, no timing, no `ArchVerifyStealInterval` parameter. Either fully specify (per gem5 ref §2.8) or remove the signal and the architectural-map verification feature. [MAJOR]
- **Checkpoint triggers unimplementable:** Without trigger conditions (branch type? interval counter reset?), a CL/RTL implementer cannot generate `rmap_checkpoint_save_valid`. [MAJOR]
- **Checkpoint storage ownership** must be resolved (see §3.2) before SRAM allocation. [MAJOR]
- **`regFile` port for MiscReg lookup:** `lookup()` for `MiscRegClass` requires a read path to the PhysRegFile's misc-reg-id array. This port is not in §2. Add it (or state that misc-reg-id is a compile-time constant table wired in at construction). [MINOR]
- **Bypass buffer depth:** Not sized. Acceptable for CL (implicit), but the RTL target needs the formula `max(MaxWidth×MaxDestRegs + MaxDestRegs, RmapSquashWidth×MaxDestRegs)` per gem5 ref §2.3.1. Add as a comment or parameter. [MINOR]
- **`RmapSquashWidth` vs. `SquashWidth` skid buffer:** §7 defines both but does not describe the required skid buffer in Rename when `RmapSquashWidth < SquashWidth`. The gem5 ref §3.3.1 note and §6 cover this. Add a one-line pointer. [MINOR]
- **Software-isms:** `regFile.getInitPhysReg()`, `regFile.getMiscRegId()`, `phys.isAlwaysReady()`, `phys.numPinnedWrites` are method calls. The spec's note (line 41) that the PyMTL3 CL model uses scalar method-based messages makes this acceptable for CL; the RTL mapping is to signals. No `std::map`/hash-map software-isms — the map is correctly SRAM-indexed. [OK]
- **Reset behavior:** §4.7 covers map init and `invalidate_all_checkpoints()`. Does not mention clearing the bypass write buffer on reset. Add. [MINOR]
- **Port counts / pipeline latency:** Appropriately omitted for a CL spec (the gem5 ref's extensive port-budget and sub-bank analysis is RTL-level). §5 timing table is sufficient. [OK]

## 5. Conciseness & Clarity

- **Appropriately concise:** ~360 lines vs. ~1200 in the gem5 reference. The spec correctly sheds the gem5 ref's area budgets, sub-bank interleaving, multi-pump SRAM analysis, and review-resolution log — none of which are needed for a CL model. [GOOD]
- **No legacy/dead interfaces:** All declared signals are referenced by at least one functional section, except `rmap_arch_verify_fail` (see §3.1). [OK]
- **No change-history commentary:** Clean. [GOOD]
- **PyMTL3 CL notes** (lines 41, 151, 237) are helpful and correctly scoped to the CL model. [GOOD]
- **Minor redundancy:** §1 (line 20) and §4.6 (line 251) both state the checkpoint-vs-ROB-walk trade-off. Acceptable. [OK]
- **§2.3 checkpoint table** duplicates the `rmap_checkpoint_id` width across 5 rows — could be factored, but the explicit per-row width aids readability. [OK]
- **Parameter table (§7):** Clean. Note `MaxCheckpoints` vs. FreeList's `NumCheckpoints` naming mismatch (see §3.2). [MINOR]

## Action Items

1. **[MAJOR]** Resolve checkpoint signal naming across CL siblings: unify `rmap_checkpoint_*` (this spec + `Rename_Block_Spec.md`) with `fl_ckpt_*` (`FreeList_Block_Spec.md`) — pick one infix (`_ckpt_` or `_checkpoint_`) and apply to Rename, RenameMap, and FreeList. Also reconcile the ack/done verb (`_save_ack` vs. `_save_done`).
2. **[MAJOR]** Resolve checkpoint-ID width: pick one formula (`log2(MaxCheckpoints+1)` vs. `ceil(log2(NumCheckpoints))`) and one parameter name (`MaxCheckpoints` vs. `NumCheckpoints`) across RenameMap, Rename, and FreeList specs. If the `+1` sentinel is intended, define the sentinel value and adopt it in FreeList.
3. **[MAJOR]** Resolve FreeList-checkpoint storage ownership: state whether `ckpt_freeList_head/tail/count` live in RenameMap's checkpoint SRAM (per this spec §3.4 and gem5 ref §5.3) or in FreeList's own checkpoint SRAM (per `FreeList_Block_Spec.md` §3.2), and remove the duplicate. Recommend: each block owns its own checkpoint state, addressed by a common slot ID.
4. **[MAJOR]** Specify the `rmap_arch_verify_fail` producer: either add a subsection (per gem5 ref §2.8) describing the background speculative-vs-architectural scan, cycle-stealing, and `ArchVerifyStealInterval`, or remove the signal and the verification feature.
5. **[MAJOR]** Specify checkpoint save trigger conditions: enumerate (a) conditional branch, (b) indirect branch, (c) interval counter with reset semantics, and the slot-exhaustion/overflow policy (overwrite-oldest vs. stall). Reference gem5 ref §2.9.
6. **[MINOR]** Add explicit statement that Rename asserts `rmap_checkpoint_save_valid` and `fl_ckpt_save_valid` (and the restore pair) in the same cycle for atomic capture.
7. **[MINOR]** State the SRAM write priority for same-cycle conflicting writes (Commit `setEntry()` > Rename `rename()` for the same `arch_reg`), per gem5 ref §4.1.
8. **[MINOR]** Add the PhysRegFile misc-reg-id read port (or a constant-table note) and `regFile` wiring dependency to §2 or §3, per gem5 ref §5.1.
9. **[MINOR]** Define `invalidPhysRegId` constant (returned for `InvalidRegClass` lookup), per `rename_map.hh:173`.
10. **[MINOR]** Add bypass-write-buffer clear to §4.7 reset pseudocode, and add a one-line note on the `RmapSquashWidth < SquashWidth` skid-buffer requirement in §7 or §4.6.
11. **[MINOR]** Cross-reference `canRenameBundle()` and `cmt_fip_write_*` to their owning specs (`Rename_Block_Spec.md`, `Commit_Block_Spec.md`) from §4.5 and §4.6 respectively.
