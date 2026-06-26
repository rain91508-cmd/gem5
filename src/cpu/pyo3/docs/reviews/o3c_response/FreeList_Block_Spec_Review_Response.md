# FreeList Block — Review Response

> **Response to:** `src/cpu/pyo3/docs/reviews/o3c/FreeList_Block_Spec_Review.md`
> **CL spec under review:** `src/cpu/pyo3/docs/block_spec_cl/FreeList_Block_Spec.md`
> **Evidence base:** gem5 C++ (`src/cpu/o3/free_list.hh`, `free_list.cc`, `regfile.cc`), gem5 reference spec (`src/cpu/pyo3/docs/block_spec_gem5/FreeList_Block_Spec.md`), sibling CL specs (`RenameMap_Block_Spec.md`, `Rename_Block_Spec.md`, `Commit_Block_Spec.md`), parent `O3_Control_Spec.md`, and implementation context `src/cpu/pyo3/docs/changes/o3_control/CONTEXT.md` (items 19, 20, 21).

## Verdict

**ACCEPT WITH FIXES.** The CL FreeList spec is a well-structured, appropriately concise (~320 lines vs ~1100 for the gem5 reference) distillation of the gem5 `SimpleFreeList`/`UnifiedFreeList` model. It correctly captures the per-class FIFO semantics, the combinational allocation/reclamation path, the 1-cycle registered checkpoint restore, Guard G1 filtering, and the FIP-drain/commit-free multiplexing model. The gem5 C++ confirms the core model: `SimpleFreeList::addReg` is `freeRegs.push(reg)` (enqueue at back, `free_list.hh:83`), `getReg` is `pop()` from front (`free_list.hh:95-101`), and `PhysRegFile::initFreeList` (`regfile.cc:144-194`) bulk-loads each class's `PhysRegId` array in ascending index order via `addRegs(begin, end)`.

One **BLOCKER** is valid and internal to the CL spec: §4.5 item 2 sets `tail[c] = NumPhysRegs[c] - 1`, which contradicts the §4.2 write-then-advance push convention — the first `addReg` after reset would overwrite the last-loaded register. The fix is `tail[c] = NumPhysRegs[c]` (verified against C++). **Note: the review's accompanying claim that "the gem5 reference spec Section 2.8.1 has the same `NumPhysRegs[c] - 1` text" is factually wrong** — gem5 ref §2.8.1 contains no such text (it only states `count[c] = NumPhysRegs[c]`); the bug is unique to the CL spec.

The remaining findings are a mix of valid MAJOR coverage gaps (SMT, superseding-squash — both missing from the CL spec but present in gem5 ref §2.9/§2.5), valid MINOR clarity/sizing gaps, and **six cross-block conflicts** (width mismatch, checkpoint-ID formula, FIP priority, signal naming, checkpoint-storage ownership, save atomicity timing) that are **flagged for main-agent arbitration** with concrete recommendations. The CONTEXT.md already records three implementation deviations (items 19, 20, 21) that interact with these findings and are called out below.

---

## Issue-by-Issue Analysis

### Issue 1: Reset `tail[c]` value contradicts the reclamation pseudocode (BLOCKER)
- **Review claim**: §4.5 item 2 sets `tail[c] = NumPhysRegs[c] - 1`, but §4.2's reclamation pseudocode uses write-then-advance (`freeLists[c][next_tail[c]] = …; next_tail[c] = (next_tail[c]+1) % depth[c]`), which requires `tail` to point at the *next free slot* = `NumPhysRegs[c]` after reset. With the spec's value, the first `addReg` overwrites the last-loaded register and `count` becomes `NumPhysRegs[c]+1`.
- **Validity**: **Valid.** Internal CL-spec inconsistency. Evidence:
  - CL §4.5 line 207: `tail[c] = NumPhysRegs[c] - 1`.
  - CL §4.2 lines 161-162: `freeLists[c][next_tail[c]] = cmt_fl_free_phys_reg[j]` then `next_tail[c] = (next_tail[c] + 1) % depth[c]` → `tail` = next free write slot.
  - CL §4.1 lines 131-132: read-then-advance (`fl_alloc_resp_phys_reg[i] = freeLists[c][next_head[c]]; next_head[c] = (next_head[c]+1) % depth[c]`) → `head` = next read slot; `head=0` is correct.
  - `free_list.hh:83`: `void addReg(PhysRegIdPtr reg) { freeRegs.push(reg); }` — `std::queue::push` enqueues at the back.
  - `regfile.cc:151-154`: `for (reg_idx = 0; reg_idx < numPhysicalIntRegs; reg_idx++) { assert(intRegIds[reg_idx].index() == reg_idx); } freeList->addRegs(intRegIds.begin(), intRegIds.end());` — loads indices `0..N-1` in order. After load, the queue holds `[0,1,…,N-1]`; the next `push` (first runtime `addReg`) appends after index `N-1`, i.e. at slot `N`. In the circular-buffer model this means `tail = N = NumPhysRegs[c]`.
  - Therefore the spec's `tail = N-1` points at the *last loaded* slot, not the *next free* slot — off by one relative to the §4.2 convention.
- **Review's gem5-ref claim is INCORRECT**: The review states "the gem5 reference spec Section 2.8.1 has the same `NumPhysRegs[c] - 1` text." This is false. gem5 ref §2.8.1 (lines 219-246) contains **no** `tail[c] = NumPhysRegs[c] - 1` text whatsoever; it states only "each per-class FIFO `freeLists[c]` contains exactly `NumPhysRegs[c]` entries in ascending physical register index order" and `count[c] = NumPhysRegs[c]`. The bug is unique to the CL spec — gem5 ref is silent on pointer values (it uses `std::queue`, so head/tail are internal to the container). This correction does not weaken the BLOCKER (the CL spec is still internally inconsistent); it only removes the misleading implication that gem5 ref shares the defect.
- **CONTEXT.md interaction (item 20)**: CONTEXT item 20 records that the *implementation* uses `tail[c] = 0`, which is **also** inconsistent with the write-then-advance convention (correct = `N`). So both the spec (`N-1`) and the implementation (`0`) deviate from the correct value (`N`). The spec fix and the impl-gap tracking are separate concerns: the spec must be corrected to `N`; the impl must be aligned to `N` (or, if the impl uses a non-circular Python-list representation where `tail` is vestigial, the impl should be audited and the gap closed).
- **HW adaptation assessment**: Not a HW adaptation — this is an unintended internal error. The write-then-advance convention is the natural RTL pattern (write-enable at `tail`, then increment); the reset value must match.
- **Recommendation**: **ACCEPT WITH FIX** (internal to FreeList). Apply the exact fix below.
- **Proposed spec change**: In §4.5 item 2, replace:
  > `head[c] = 0`, `tail[c] = NumPhysRegs[c] - 1`, `count[c] = NumPhysRegs[c]`.
  with:
  > `head[c] = 0`, `tail[c] = NumPhysRegs[c]` (i.e. `NumPhysRegs[c] % depth[c]`), `count[c] = NumPhysRegs[c]`. The reset load writes register `i` to FIFO storage index `i` for `i = 0..NumPhysRegs[c]-1` using the same write-then-advance convention as §4.2 `addReg`; `tail` therefore points at the next free slot (index `NumPhysRegs[c]`), consistent with the §4.2 push convention and the §4.1 read-then-advance pop convention. (Verified against `free_list.hh:83` `push()` + `regfile.cc:154` `addRegs`.)

### Issue 2: `fl_alloc_empty[]` / `fl_alloc_count[]` width mismatch with Rename CL spec (MAJOR — CROSS-BLOCK, flagged for arbitration)
- **Review claim**: FreeList §2.2 defines both signals as `NumRenameableRegClasses` wide (7 bits); Rename §1.4 defines `fl_alloc_empty[NumRegClasses]` (8 bits, with Misc slot 7 always false). gem5 ref §2.9 item 5 uses `NumRegClasses` (8 bits).
- **Validity**: **Valid.** Evidence:
  - CL §2.2 line 65: `fl_alloc_empty[NumRenameableRegClasses]` (7 bits); line 66: `fl_alloc_count[…] × NumRenameableRegClasses` (7 bits).
  - Rename §1.4 line 107: `fl_alloc_empty[NumRegClasses] | NumRegClasses | … (always false for MiscRegClass)`.
  - gem5 ref §2.9 item 5 (line 271): "The `fl_alloc_empty[NumRegClasses]` status signals …" (8 bits).
- **CONTEXT.md interaction (item 19)**: CONTEXT item 19 records that "`fl_alloc_count` not on response message — per-class free count available only via accessor, not as a combinational output signal." So §2.2 *lists* `fl_alloc_count` as a combinational output, but the implementation does not drive it on the message — it is an accessor only. This is a spec-vs-impl gap on top of the cross-block width conflict. RenameMap §2.1 line 77 (`rmap_free_entries[NumRegClasses_renameable]`, 7 bits, "pass-through from FreeList") implies RenameMap consumes a 7-bit count; Rename §1.4 does not list `fl_alloc_count` at all (only `fl_alloc_empty`). So the count signal's consumer chain is itself inconsistent across the three specs.
- **HW adaptation assessment**: 8 bits (NumRegClasses, Misc always-false) matches gem5 and is the simpler fan-out (one wire per class, no class-0..6 subset mux). 7 bits saves one wire but requires every consumer to know the Misc slot is absent. Neither is functionally wrong; consistency is the issue.
- **Recommendation**: **FLAG FOR ARBITRATION.** Recommend (a) align to `NumRegClasses` (8 bits, Misc always-zero/always-false) for gem5 consistency, updating FreeList §2.2, §1.2; AND (b) resolve the `fl_alloc_count` spec-vs-impl gap (CONTEXT item 19): either promote `fl_alloc_count` to a real combinational signal in the impl, or remove it from §2.2 and document it as an accessor-only (RenameMap §2.1 `rmap_free_entries` would then be the sole count path). See Cross-Block Conflicts §1.

### Issue 3: Checkpoint slot ID width formula mismatch with RenameMap CL spec (MAJOR — CROSS-BLOCK, flagged for arbitration)
- **Review claim**: FreeList §2.4 uses `ceil(log2(NumCheckpoints))`; RenameMap §1.5/§2.3 uses `log2(MaxCheckpoints+1)` (no `ceil`). For `N=8`: FreeList → 3 bits, RenameMap → 4 bits. Parameter named `NumCheckpoints` (FreeList §7) vs `MaxCheckpoints` (RenameMap/Rename).
- **Validity**: **Valid.** Evidence:
  - CL §2.4 line 82: `fl_ckpt_save_id | ceil(log2(NumCheckpoints))`.
  - RenameMap §2.3 lines 105/108/110/113: `log2(MaxCheckpoints+1)` (no `ceil`, non-integer for non-power-of-2).
  - Rename §1.4 lines 84/87/89/92: `log2(MaxCheckpoints+1)`.
  - Rename §7 line 642: `MaxCheckpoints | 8 | … (must equal FreeList NumCheckpoints for atomic save/restore)` — naming acknowledged but not resolved.
- **HW adaptation assessment**: For `N=8` checkpoint slots (IDs `0..7`), `ceil(log2(8)) = 3` bits suffices. The `log2(MaxCheckpoints+1)` formula yields `log2(9) ≈ 3.17 → 4` bits (with implicit `ceil`), which over-allocates unless a sentinel "no slot" value is encoded — neither spec states such a sentinel. If a sentinel is desired (e.g. to mark "invalid checkpoint ID" on the wire), 4 bits is justified and the formula should be written `ceil(log2(MaxCheckpoints+1))` explicitly; if not, 3 bits is correct.
- **Recommendation**: **FLAG FOR ARBITRATION.** Recommend standardizing on `ceil(log2(NumCheckpoints))` (3 bits for N=8) with `ceil` explicit, and one parameter name `NumCheckpoints` (FreeList already uses this; rename `MaxCheckpoints` → `NumCheckpoints` in RenameMap/Rename, or vice versa). If a sentinel "invalid ID" is needed, switch both to `ceil(log2(NumCheckpoints+1))` (4 bits) and document the sentinel. See Cross-Block Conflicts §2.

### Issue 4: FIP drain priority contradicts Commit CL spec (MAJOR — CROSS-BLOCK, flagged for arbitration)
- **Review claim**: FreeList §8 constraint 8 + §2.3 state strict priority (commit-time frees first, FIP fills remaining). Commit §3.10 states "If `budget` would be zero, reserve at least `MaxDestRegs` slots for FIP drain." Mutually exclusive.
- **Validity**: **Valid.** Evidence:
  - CL §8 line 330: "commit-time frees take strict priority; FIP drain fills remaining slots."
  - CL §2.3 line 72: "Commit multiplexes commit-time frees (highest priority) and `freeingInProgress` drain onto these slots."
  - Commit §3.10 line 364: "If `budget` would be zero, reserve at least `MaxDestRegs` slots for FIP drain to guarantee forward progress." (imperative)
  - Commit §2.3 line 199: "A minimum reservation of `MaxDestRegs` slots for FIP drain is **recommended** when the FIFO is non-empty." (advisory — Commit spec is internally inconsistent: §2.3 says "recommended", §3.10 says "reserve at least")
  - gem5 ref §2.10.1 (line 283): "Commit implements **strict priority**"; §2.10.3 (line 314): "Commit-time frees never stall … `freeingInProgress` drain is deferred to subsequent cycles. This is safe because `freeingInProgress` entries do not need immediate reclamation — they can wait."
- **CONTEXT.md interaction (item 11)**: CONTEXT item 11 records "FIP min reservation (Spec 3.10): No `MaxDestRegs` minimum reservation when budget is zero." So the **implementation follows strict priority** (no reservation), matching the FreeList spec and gem5 — the Commit spec §3.10 is the deviator, and the impl already disagrees with it.
- **HW adaptation assessment**: Strict priority is gem5's model and is HW-friendly (commit-time frees must reclaim immediately to avoid a false `fl_alloc_empty` stall; FIP entries are not on a critical path). The `MaxDestRegs` reservation is a forward-progress hedge, but FIP forward progress is already guaranteed by the simple fact that commit-time frees are bounded (`commitWidth × MaxDestRegs ≤ N_free` slots/cycle) and drain gets the remainder every cycle — FIP cannot be starved indefinitely because commit eventually drains the ROB. The reservation as written in §3.10 is imperative and conflicts; as written in §2.3 it is advisory and does not conflict.
- **Recommendation**: **FLAG FOR ARBITRATION.** Recommend adopting strict priority (matches gem5 + impl + FreeList spec) and updating Commit §3.10 to remove the imperative reservation (downgrade §3.10 to match §2.3's "recommended" wording, or delete it and rely on the bounded-commit argument). Add a one-line forward-progress note to FreeList §8 constraint 8: "FIP drain cannot starve: commit-time frees are bounded by `commitWidth × MaxDestRegs` per cycle, so at least `N_free − commitWidth × MaxDestRegs` drain slots are available every cycle once commit is not stalled; if the implementation stalls commit (e.g. trap), all `N_free` slots are available for drain." See Cross-Block Conflicts §3.

### Issue 5: Checkpoint save atomicity timing (MAJOR — CROSS-BLOCK, flagged for arbitration)
- **Review claim**: §2.4/§4.3 say FreeList save is combinational (cycle N); §2.4 asserts atomicity with RenameMap. But RenameMap §1.5 defines `rmap_checkpoint_save_ack` as registered (one-cycle pulse → N+1). Snapshots taken at different architectural instants diverge if any rename/commit/free occurs between N and N+1.
- **Validity**: **Valid.** Evidence:
  - CL §4.3 line 188: "Checkpoint save is combinational and captures head, tail, and count for each class." (cycle N)
  - CL §2.4 line 87: "Checkpoint save/restore is atomic with RenameMap checkpoint operations."
  - RenameMap §2.3 line 107: `rmap_checkpoint_save_ack | 1 | RenameMap → Rename | Registered | Save complete (one-cycle pulse).`
  - RenameMap §5 line 277: "Checkpoint save | Background multi-cycle | `NumRegClasses_renameable` cycles with per-class banking … Rename is not stalled." (so RenameMap save is actually multi-cycle background, not 1-cycle — itself inconsistent with the "registered one-cycle pulse" ack in §2.3).
  - gem5 ref §2.11.1 line 362: "This is combinational — the head, tail, and count are registered values that can be copied in a single cycle." (gem5 ref also has FreeList save combinational, and has the same latent atomicity issue.)
- **CONTEXT.md interaction (item 21)**: CONTEXT item 21 records "Checkpoint timing (FreeList_Block_Spec 5.3): Spec says registers available at N+2. Implementation makes them available at N+1." This concerns the *restore* path, not save, but it confirms the impl has already deviated from the spec's checkpoint timing table — the spec's §5.3 cycle budget is not what the impl realizes.
- **HW adaptation assessment**: For atomic save, both blocks must observe the *same* architectural instant. FreeList save (3 pointers × 7 classes) is trivially cheap to register. RenameMap save is heavier (per-class SRAM banking, multi-cycle). Two clean options: (a) make FreeList save registered (1-cycle) to match a 1-cycle RenameMap save and stall Rename for that one cycle so both see identical state; (b) if RenameMap save is genuinely multi-cycle background (RenameMap §5), then FreeList save must be held stable across those cycles (sample once at cycle N into a holding register, commit to the checkpoint slot at the end) — the simple combinational copy in §4.3 is then wrong because it would capture FreeList state at cycle N while RenameMap finishes at cycle N+k.
- **Recommendation**: **FLAG FOR ARBITRATION.** Recommend (a) make FreeList save registered (1-cycle) for parity, and (b) require Rename to be stalled during the entire save window so FreeList and RenameMap observe identical state; document the stall in §2.4/§4.3. If RenameMap save is multi-cycle background (RenameMap §5), the FreeList save must be a registered snapshot taken at the save-request cycle and held until the RenameMap save completes. Separately, resolve the §5.3 restore timing vs CONTEXT item 21 (spec N+2 vs impl N+1): a 1-cycle registered restore naturally makes registers available at N+1, so recommend updating §5.3's "N+2 Restored registers available" row to N+1 and aligning the impl/spec. See Cross-Block Conflicts §4.

### Issue 6: SMT considerations missing (MAJOR)
- **Review claim**: gem5 ref §2.9 has a dedicated SMT section (shared pool, per-thread FIP, per-thread squash flags, allocation arbitration, empty-flag race, FIFO-ordering non-determinism). CL spec is entirely single-threaded.
- **Validity**: **Valid.** Evidence: gem5 ref §2.9 (lines 259-275) lists 7 SMT properties; CL spec has no SMT text. CONTEXT.md "SMT Sharing Policies" and "Register Classes Managed" confirm the design targets `MaxThreads ≥ 1` with shared FreeList pool.
- **HW adaptation assessment**: The shared-pool model is the correct HW design (matches gem5 `UnifiedFreeList` — single `std::array<SimpleFreeList, CCRegClass+1>`, no per-thread partitioning, `free_list.hh:132`). The omission is a documentation gap, not a correctness gap.
- **Recommendation**: **ACCEPT WITH FIX** (internal to FreeList). Add a SMT subsection mirroring gem5 ref §2.9.
- **Proposed spec change**: Add a new §2.5 "SMT Considerations" (or append to §1):
  > **SMT.** The per-class FIFOs are **shared** across all hardware threads (not partitioned); this matches gem5 `UnifiedFreeList` (`free_list.hh:132`, a single `std::array` with no per-thread state). The FreeList performs **no thread arbitration** — it responds to whatever `fl_alloc_req_*` appears on its interface; Rename is responsible for fairly multiplexing per-thread requests (recommended: round-robin). `fl_alloc_empty[]`/`fl_alloc_count[]` reflect **global** per-class availability; a thread may see a class as non-empty but lose the register to another thread in the same cycle — Rename must re-check `fl_alloc_empty[]` each cycle and handle the race (a lost allocation deasserts `fl_alloc_resp_valid[i]`; Rename must not consume the undefined `phys_reg`). Per-thread `freeingInProgress` buffers and `squash_in_progress[]` flags live in Commit, not in the FreeList (see Commit spec). FIFO ordering across threads is non-deterministic (depends on interleaved commit timing) — this does not affect correctness (any free register is a valid allocation) but means SMT hardware is not bit-reproducible across runs.

### Issue 7: Superseding-squash FIP behavior missing (MAJOR)
- **Review claim**: gem5 ref §2.5 "Superseding Squash Behavior" specifies clearing the FIP buffer before a new walk (for both Phase 2 and Phase 3 prior states) and documents checkpoint-restore + FIP-clear ordering. CL spec does not address superseding squash, yet §8 constraint 7 imposes a FIP sizing bound that depends on "only one squash per thread in progress at a time."
- **Validity**: **Valid.** Evidence: gem5 ref §2.5 (lines 161-182) details both prior-state cases and the clear-then-restore ordering; the "Key invariant" (line 180) states "After a superseding squash, the `freeingInProgress[tid]` buffer is always empty before the new walk begins," which is exactly what bounds the buffer at `ROBSize × MaxDestRegs`. CL §8 constraint 7 (line 329) imposes that bound without stating the invariant that enforces it.
- **HW adaptation assessment**: This is gem5-ref content that is directly load-bearing for the FIP sizing invariant; it must be carried into the CL spec. The clearing behavior is a HW construct (gem5 `doSquash()` at `rename.cc:934` does *not* explicitly clear — gem5 ref §2.5 line 182 notes this — because gem5's history-buffer walk erases entries as it goes; the HW ROB-walk re-visits entries, so clearing is required to avoid double-counting).
- **Recommendation**: **ACCEPT WITH FIX** (internal to FreeList, with a cross-reference to Commit which owns the FIP buffer). Add a subsection.
- **Proposed spec change**: Add to §6.3 (or a new §6.4 "Superseding Squash"):
  > **Superseding squash.** When a new squash supersedes a prior in-progress squash for `tid`, the `freeingInProgress[tid]` buffer **must be cleared** before the new ROB walk begins — for both prior-state cases: (Phase 2 prior) abandon the current walk, clear FIP, re-walk from the new (older) squash point; (Phase 3 prior) halt drain, clear FIP, perform checkpoint restore from the new squash point (the restore moves the FreeList `tail` back, undoing partially-drained entries), then re-walk. Clearing is combinational and precedes the 1-cycle checkpoint restore. This enforces the §8 constraint 7 invariant "FIP buffer is empty before the new walk begins," bounding `FreeInProgressBufDepth` at `ROBSize × MaxDestRegs` (only one squash per thread in flight). The FreeList itself is not involved in FIP clearing (the buffer lives in Commit); it only observes the resulting `cmt_fl_free_req_*` traffic. See Commit spec for the FIP buffer ownership.

### Issue 8: Combinational bypass option over-stated (MINOR)
- **Review claim**: §4.2 says "no combinational bypass" as a hard constraint; gem5 ref §4.2 recommends the bypass as the default for high-throughput.
- **Validity**: **Valid.** Evidence: CL §4.2 line 175 ("no combinational bypass"); gem5 ref §4.2 (lines 596-630) recommends the bypass as default and gives the implementation sketch + per-class bypass mux.
- **HW adaptation assessment**: The one-cycle alloc-reclaim gap is safe but costs IPC under register pressure. The CL spec's flat "no bypass" reads as a hard constraint when gem5 ref treats it as a recommended optimization.
- **Recommendation**: **ACCEPT WITH FIX** (internal). Reword to acknowledge the bypass as an explicitly-permitted optimization.
- **Proposed spec change**: In §4.2, replace "If allocation and reclamation occur in the same cycle for the same class, the allocation response reflects the state before reclamation (no combinational bypass)." with:
  > If allocation and reclamation occur in the same cycle for the same class, the allocation response reflects the state before reclamation — **no combinational bypass is provided by default**. An optional combinational bypass from `cmt_fl_free_*` to `fl_alloc_resp_*` (returning a same-cycle freed register directly to a same-cycle allocation of the same class, and adjusting `fl_alloc_empty[]`/`fl_alloc_count[]` by a `pending_free_count[c]`) is a permitted performance optimization for high-throughput designs; see gem5 reference §4.2 for the trade-off (mux + per-class popcount on the allocation critical path) and the per-class bypass-mux implementation.

### Issue 9: Zero/locked register handling missing (MINOR)
- **Review claim**: §8 constraint 6 mentions Guard G1 but does not explain zero-register / locked-register semantics. gem5 ref §2.12 covers this.
- **Validity**: **Valid.** Evidence: gem5 ref §2.12 (lines 428-432) explains the `newPhysReg != prevPhysReg` guard naturally handles RISC-V `x0` and initial arch mappings.
- **HW adaptation assessment**: The guard is the mechanism; the note is documentation.
- **Recommendation**: **ACCEPT WITH FIX** (internal). Add a one-line note.
- **Proposed spec change**: Append to §4.2:
  > Guard G1 (`newPhysReg != prevPhysReg`) naturally handles zero/constant registers (e.g. RISC-V `x0`, mapped to a fixed physical register at init and never re-renamed) and initial architectural mappings: such registers have `newPhysReg == prevPhysReg` on every commit/squash path, so they never enter the free/reclaim path. The FreeList has no special zero-register handling and no awareness of which physical registers are currently mapped; it only tracks which are free. (See gem5 ref §2.12.)

### Issue 10: Checkpoint wrap-around rationale missing (MINOR)
- **Review claim**: §3.1 asserts depth = `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` "without wrap-around corruption" but never explains the hazard.
- **Validity**: **Valid.** Evidence: gem5 ref §2.11.3 (lines 385-398) gives the full wrap-around analysis.
- **HW adaptation assessment**: The oversizing is the correct HW mechanism (cheap: `SquashCheckpointInterval × MaxDestRegs` extra entries per class). The rationale should be stated so the sizing is defensible.
- **Recommendation**: **ACCEPT WITH FIX** (internal). Add 2-3 sentences.
- **Proposed spec change**: Append to §3.1:
  > The depth is oversized by `MaxPushesBetweenCheckpoints` to prevent **wrap-around corruption** of checkpointed entries: after a checkpoint, pushes (frees) advance `tail` and may wrap around the circular buffer, overwriting SRAM positions that were valid at checkpoint time. Sizing the buffer at `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` guarantees the tail can never wrap past the checkpoint's head within one checkpoint interval, so the checkpointed FIFO entries remain intact at restore time. (Alternative mechanisms — checkpoint data copy, or tail-stall — are more expensive; see gem5 ref §2.11.3.) Pointer widths must address the full oversized depth: `ceil(log2(FreeListDepth[c]))`.

### Issue 11: `ckpt_valid` bit missing (MINOR)
- **Review claim**: §4.5 item 3 says "All checkpoint storage is invalidated" but §3.2 defines no `ckpt_valid` register. gem5 ref §5.4 lists `ckpt_valid`.
- **Validity**: **Valid.** Evidence: CL §3.2 (lines 109-113) lists only `ckpt_head/tail/count`; §4.5 item 3 (line 208) says "All checkpoint storage is invalidated." gem5 ref §5.4 (line 812) lists `ckpt_valid | Register | NumCheckpoints | 1`.
- **HW adaptation assessment**: A valid bit is the natural way to mark slot occupancy; without it, "invalidation" is undefined (zeroed head/tail/count could be a valid checkpoint of an empty FIFO).
- **Recommendation**: **ACCEPT WITH FIX** (internal). Add `ckpt_valid` to §3.2 and reset it in §4.5.
- **Proposed spec change**: Add to §3.2 table: `ckpt_valid[slot] | 1-bit × NumCheckpoints | Slot occupied flag.` And change §4.5 item 3 to: "`ckpt_valid[slot] = 0` for all slots (all checkpoint storage invalidated); `ckpt_head/tail/count` are zeroed."

### Issue 12: Pointer widths + `write_ports_per_class` parameter (MINOR)
- **Review claim**: §3.1 omits pointer width `ceil(log2(FreeListDepth[c]))`; §4.5 introduces `write_ports_per_class` but §7 doesn't list it.
- **Validity**: **Valid.** Evidence: CL §3.1 (lines 97-100) defines `head/tail` as "Pointer" with no width; §4.5 line 210 uses `write_ports_per_class` but §7 (lines 303-317) has no such row. gem5 ref §2.11.1 (lines 346-348) gives `ceil(log2(NumPhysRegs[c] + MaxPushesBetweenCheckpoints))`.
- **HW adaptation assessment**: Pointer width is needed for RTL sizing; the missing parameter row is a table gap.
- **Recommendation**: **ACCEPT WITH FIX** (internal).
- **Proposed spec change**: In §3.1, change `head[c]`/`tail[c]` Type to `Pointer (ceil(log2(FreeListDepth[c])) bits)` and `count[c]` to `Counter (ceil(log2(FreeListDepth[c]+1)) bits)`. In §7, add row: `write_ports_per_class | Per-class FIFO write ports during reset | 1–W (W = parallel load ports per class)`.

### Issue 13: `PhysRegIdWidth` ambiguity (MINOR)
- **Review claim**: §7 `PhysRegIdWidth = ceil(log2(max(NumPhysRegs[c])))` gives only the per-class index width, but §2.3 derives class from `cmt_fl_free_phys_reg[j].classValue()`, implying the wire carries class info. Pin down whether the class field is included or carried on a side-band.
- **Validity**: **Valid.** Evidence: CL §2.3 line 73 ("Target class is derived from `classValue()`"); §7 line 311 (`PhysRegIdWidth = ceil(log2(max(NumPhysRegs[c])))`). gem5 `PhysRegId` (`regfile.cc:89-140`) carries class + index + flat index.
- **HW adaptation assessment**: The wire encoding must be pinned down for RTL — either `{class, index}` concatenation (then `PhysRegIdWidth` includes `RegClassWidth`) or index-only with a separate class side-band (then `cmt_fl_free_req_reg_class[]`-style side signal is needed on the reclamation interface). The allocation interface already has `fl_alloc_req_reg_class[]` as a side-band; the reclamation interface has no class side-band, so it must decode class from the PhysRegId wire → the wire must carry class.
- **Recommendation**: **ACCEPT WITH FIX** (internal).
- **Proposed spec change**: In §7, split into two parameters:
  > `PhysRegIndexWidth = ceil(log2(max(NumPhysRegs[c])))` — per-class index width.
  > `PhysRegIdWidth = RegClassWidth + PhysRegIndexWidth` — full physical register ID wire (class field + index field), carried on `fl_alloc_resp_phys_reg[]` and `cmt_fl_free_phys_reg[]`. The reclamation path decodes `classValue()` from the class field of this wire (no separate class side-band on §2.3). The allocation path carries class separately on `fl_alloc_req_reg_class[]` (§2.1) for request routing.

### Issue 14: Checkpoint restore pseudocode register boundary (MINOR)
- **Review claim**: §4.4 `if fl_ckpt_restore_valid:` block reads as combinational, but §4.4 text and §5.3 say restore is 1-cycle registered. Mark assignments as registered.
- **Validity**: **Valid.** Evidence: CL §4.4 (lines 193-199) uses `=` assignments; §4.4 line 201 says "registered 1-cycle operation"; §5.3 line 240 says "N+1 FreeList restores head/tail/count registers."
- **HW adaptation assessment**: RTL convention: `<=` for registered, `=` for combinational. The pseudocode should reflect the registered nature.
- **Recommendation**: **ACCEPT WITH FIX** (internal).
- **Proposed spec change**: In §4.4, change to `head[c] <= ckpt_head[c][slot]` (etc.) or add a comment `// registered: committed at next clock edge; fl_ckpt_restore_done asserted next cycle`.

### Issue 15: §5.3 timing table conflates save and restore (MINOR)
- **Review claim**: §5.3 cycle-N row lists both save and restore assertions as if together; should split into 5.3a Save / 5.3b Restore.
- **Validity**: **Valid.** Evidence: CL §5.3 (lines 237-241) — cycle N row has both "Rename asserts `fl_ckpt_save_valid`" and "Rename asserts `fl_ckpt_restore_valid`." gem5 ref §4.5 separates them.
- **HW adaptation assessment**: Clarity only; save and restore are independent operations.
- **Recommendation**: **ACCEPT WITH FIX** (internal). Split into two sub-tables. (Also fold the CONTEXT item 21 restore-timing resolution here: see Issue 5.)
- **Proposed spec change**: Split §5.3 into:
  > **5.3a Checkpoint Save:** N — Rename asserts `fl_ckpt_save_valid`/`fl_ckpt_save_id`; FreeList captures head/tail/count combinationally (or registered per Issue 5 arbitration).
  > **5.3b Checkpoint Restore:** N — Rename asserts `fl_ckpt_restore_valid`/`fl_ckpt_restore_id`; N+1 — FreeList restores head/tail/count registers, `fl_ckpt_restore_done` asserted; N+1 — restored registers available for allocation (per CONTEXT item 21, impl makes registers available at N+1; align spec to N+1, dropping the extra N+2 cycle).

### Issue 16: Harmonize checkpoint signal naming (MINOR — CROSS-BLOCK, flagged for arbitration)
- **Review claim**: FreeList uses `fl_ckpt_*` / `_restore_done`; RenameMap uses `rmap_checkpoint_*` / `_save_ack` / `_restore_ack`. Rename §3.9 mixes both. Asymmetry (`_ack` vs `_done`) and abbreviation (`_ckpt_` vs `_checkpoint_`) confusing.
- **Validity**: **Valid.** Evidence: CL §2.4 (lines 81-85) `fl_ckpt_save_valid`/`fl_ckpt_restore_done`; RenameMap §2.3 (lines 104-114) `rmap_checkpoint_save_valid`/`rmap_checkpoint_save_ack`/`rmap_checkpoint_restore_ack`; Rename §3.9 (lines 457-458) mixes both. Also: FreeList has **no save-ack** signal (§1.2 MINOR in review) while RenameMap has `rmap_checkpoint_save_ack`.
- **HW adaptation assessment**: Naming consistency reduces wiring bugs. The FreeList save being combinational (no ack) vs RenameMap save registered (ack) is a real semantic difference (see Issue 5) — if Issue 5 makes FreeList save registered, a `fl_ckpt_save_ack` should be added for parity.
- **Recommendation**: **FLAG FOR ARBITRATION.** Recommend: (a) standardize abbreviation to `_checkpoint_` (full word, matches the more complete RenameMap interface); (b) standardize the complete-signal suffix to `_ack` for both save and restore on both blocks (add `fl_ckpt_save_ack` if FreeList save becomes registered per Issue 5); (c) if FreeList save stays combinational, keep `fl_ckpt_restore_done` but rename to `fl_ckpt_restore_ack` for suffix consistency and document that FreeList has no save-ack (save is combinational). See Cross-Block Conflicts §5.

### Issue 17: §6.3 cross-reference points to wrong spec (MINOR)
- **Review claim**: §6.3 references "O3_Control_Spec.md Section 3.4" for `cmt_fip_write_*`, but O3_Control_Spec §3.4 uses `freeingInProgress.push(newPhysReg)` notation, not the signal name. Point to Rename/Commit CL spec where the signal is defined.
- **Validity**: **Valid.** Evidence: CL §6.3 line 287 references O3_Control_Spec §3.4; O3_Control_Spec §3.4 line 286 uses `freeingInProgress.push(newPhysReg)`; line 289 mentions `cmt_fip_write_*` only in passing. The signal is actually defined in Rename §1.8 (lines 162-171) and Commit §1.5 (lines 79-87).
- **HW adaptation assessment**: Cross-reference accuracy.
- **Recommendation**: **ACCEPT WITH FIX** (internal).
- **Proposed spec change**: In §6.3, change "(via `cmt_fip_write_*` interface; see O3_Control_Spec.md Section 3.4)" to "(via `cmt_fip_write_*` interface; see Rename_Block_Spec.md §1.8 and Commit_Block_Spec.md §1.5 for the signal definition; O3_Control_Spec.md §3.4 describes the high-level flow using `freeingInProgress.push()` notation)."

### Issue 18: Per-class port serialization algorithm missing (MINOR)
- **Review claim**: §4.1 mentions port-limited truncation but gives no algorithm. gem5 ref §2.2 has a concrete cumulative-demand truncation algorithm.
- **Validity**: **Valid.** Evidence: CL §4.1 line 148 ("a hardware implementation may limit per-class FIFO read ports and require Rename to truncate the bundle"). The truncation algorithm logically belongs to Rename (the bundle owner), not the FreeList.
- **HW adaptation assessment**: The FreeList is a passive callee; truncation under port limits is a Rename-side concern. The FreeList spec should either carry the algorithm or explicitly defer.
- **Recommendation**: **ACCEPT WITH FIX** (internal, via explicit deferral).
- **Proposed spec change**: In §4.1, replace the truncation sentence with:
  > A hardware implementation may limit per-class FIFO read ports. When per-class allocation demand exceeds the available read ports, **Rename** is responsible for truncating the bundle (cumulative-demand algorithm: for each class `c`, count requested allocations in program order and admit only the first `read_ports_per_class[c]`; reject the remainder by stalling or splitting the bundle). The FreeList itself performs no truncation — it responds to whatever `fl_alloc_req_*` it receives, limited only by `count[c]` (deasserting `fl_alloc_resp_valid[i]` when a class is exhausted). See Rename spec for the truncation algorithm.

### Issue 19: §4.5 reset parallel-load statement missing (MINOR)
- **Review claim**: §4.5 reset duration formula uses `write_ports_per_class` but doesn't state whether classes load in parallel. gem5 ref §2.8.1 states classes can load in parallel with independent write ports.
- **Validity**: **Valid.** Evidence: CL §4.5 line 210 formula `max_c(ceil(NumPhysRegs[c] / write_ports_per_class))`; gem5 ref §2.8.1 line 244 ("All classes can be loaded in parallel if independent write ports are provided per class").
- **HW adaptation assessment**: Parallel per-class load is the natural HW design (independent SRAM banks). The spec should state it.
- **Recommendation**: **ACCEPT WITH FIX** (internal).
- **Proposed spec change**: In §4.5, append:
  > All classes are loaded **in parallel** during reset (each class has its own independent write port/bank); the reset duration is therefore `max_c(ceil(NumPhysRegs[c] / write_ports_per_class))` cycles — the largest class determines the duration, not the sum. The pipeline must remain stalled until reset completes (no allocation or reclamation may occur during reset).

### Issue 20: `fl_ckpt_*_tid` signal missing (MINOR — CROSS-BLOCK, flagged for arbitration)
- **Review claim**: §2.4 checkpoint interface has only a slot ID, no thread ID. RenameMap §1.5 defines `rmap_checkpoint_tid`/`rmap_checkpoint_save_tid`/`rmap_checkpoint_restore_tid`. FreeList state is shared but checkpoints are taken per-thread Rename context — add `fl_ckpt_*_tid` or state slot IDs are globally unique.
- **Validity**: **Valid.** Evidence: CL §2.4 (lines 81-85) has no tid; RenameMap §2.3 lines 106/111 have `rmap_checkpoint_tid`/`rmap_checkpoint_restore_tid`. CONTEXT.md confirms FreeList state is shared across threads (SMT Sharing Policies, shared pool), so a checkpoint is per-thread but the FreeList FIFOs are shared — the slot ID alone must disambiguate, or a tid is needed.
- **HW adaptation assessment**: Two valid models: (a) slot IDs are **globally unique** across all threads (simplest: `NumCheckpoints` slots shared, Rename allocates a free slot — requires a global free-slot allocator); (b) slot IDs are **per-thread** and a `fl_ckpt_*_tid` side-band selects the thread's slot bank (requires `NumCheckpoints × MaxThreads` storage). Model (a) minimizes storage and matches the gem5 ref §5.4 layout (`ckpt_head[c]` indexed by `[slot]` only, no tid dimension). RenameMap §3.4 stores `ckpt_tid[slot]` as metadata, implying slot IDs are globally unique and the tid is recorded for traceability (not for addressing).
- **Recommendation**: **FLAG FOR ARBITRATION** (overlaps with checkpoint-storage ownership, Cross-Block Conflicts §6). Recommend model (a): slot IDs are globally unique (no per-thread banking), and add a one-line note to §2.4: "Checkpoint slot IDs are **globally unique** across all threads (not per-thread); the FreeList checkpoint storage is indexed `[slot]` only, with no tid dimension (matches gem5 ref §5.4). The tid is recorded as metadata (`ckpt_tid[slot]`) in the RenameMap (RenameMap §3.4) for traceability, not for FreeList addressing. If a per-thread banked layout is preferred, add `fl_ckpt_*_tid[ThreadIdWidth]` to §2.4 and add a `[tid]` dimension to §3.2."
  Also fold in the §1.2 MINOR "no save-ack signal": state in §2.4 that "FreeList save is combinational and has no save-ack (atomicity is governed by the RenameMap `rmap_checkpoint_save_ack`); if Issue 5 arbitration makes FreeList save registered, add `fl_ckpt_save_ack` for parity."

### Additional MINOR items (from review §3.1/§5, folded into the above where applicable)
- **§8 constraint 7 cross-block constraint**: Acceptable; add a cross-reference to the Commit spec's FIP buffer definition. (Covered by Issue 7's note that the FIP buffer lives in Commit.)
- **`classValue()` gem5-ism** (§2.3, §4.2): Acceptable; add a one-line note: "`classValue()` maps to decoding the class field from the PhysRegId wire (see Issue 13's encoding `{class, index}`)."
- **§1.1 bidirectional arrow**: Acceptable as a high-level diagram; no change required (the §2.4 signal table already splits directions). Optional: add a note "the `fl_ckpt_* ↔ Rename` arrow denotes two direction-dependent signal groups, not a single bidirectional bus."
- **§7 `FreeInProgressBufDepth` Commit-owned**: Add "(Commit-owned)" to the §7 row for clarity.

---

## Cross-Block Conflicts (flagged for main-agent arbitration)

### Conflict 1: `fl_alloc_empty[]` / `fl_alloc_count[]` width (FreeList vs Rename)
- **FreeList view**: §2.2 defines both as `NumRenameableRegClasses` wide (7 bits, classes 0-6).
- **Rename view**: §1.4 defines `fl_alloc_empty[NumRegClasses]` (8 bits, Misc slot 7 always-false); does not list `fl_alloc_count` at all.
- **RenameMap view**: §2.1 `rmap_free_entries[NumRegClasses_renameable]` (7 bits, pass-through from FreeList).
- **gem5 ref**: §2.9 item 5 uses `NumRegClasses` (8 bits).
- **CONTEXT.md item 19**: impl exposes `fl_alloc_count` only via accessor, not as a combinational signal — spec-vs-impl gap on top of the width conflict.
- **Recommendation**: Align to `NumRegClasses` (8 bits, Misc always-zero/always-false) for gem5 consistency; update FreeList §2.2/§1.2 and RenameMap §2.1 (`rmap_free_entries[NumRegClasses]`). Separately resolve the `fl_alloc_count` spec-vs-impl gap (CONTEXT item 19): either promote it to a real signal in the impl, or remove it from §2.2 and make RenameMap `rmap_free_entries` the sole count path. **Owner: main-agent arbitration** (edits span FreeList + Rename + RenameMap specs + impl decision).

### Conflict 2: Checkpoint slot ID width formula + parameter naming (FreeList vs RenameMap/Rename)
- **FreeList view**: `ceil(log2(NumCheckpoints))` (3 bits for N=8); parameter `NumCheckpoints`.
- **RenameMap/Rename view**: `log2(MaxCheckpoints+1)` (no `ceil`, →4 bits for N=8); parameter `MaxCheckpoints`.
- **gem5 ref**: §2.11.5 uses `ceil(log2(NumCheckpoints))` (3 bits); parameter `NumCheckpoints`.
- **Recommendation**: Standardize on `ceil(log2(NumCheckpoints))` (3 bits for N=8) with `ceil` explicit, and parameter name `NumCheckpoints` (rename `MaxCheckpoints` → `NumCheckpoints` in RenameMap/Rename, or adopt `MaxCheckpoints` everywhere — pick one). If a sentinel "invalid ID" value is needed on the wire, switch both to `ceil(log2(NumCheckpoints+1))` (4 bits) and document the sentinel. Update FreeList §2.4/§7, RenameMap §2.3/§7, Rename §1.4/§7. **Owner: main-agent arbitration.**

### Conflict 3: FIP drain priority (FreeList/gem5 strict vs Commit reservation)
- **FreeList view**: §8 constraint 8 + §2.3 — strict priority (commit-time frees first, FIP fills remaining).
- **Commit view**: §3.10 (imperative) "reserve at least `MaxDestRegs` slots for FIP"; §2.3 (advisory) "recommended" — internally inconsistent.
- **gem5 ref**: §2.10.1/§2.10.3 — strict priority; FIP entries "can wait."
- **CONTEXT.md item 11**: impl follows strict priority (no reservation) — already matches FreeList/gem5, deviates from Commit §3.10.
- **Recommendation**: Adopt strict priority (matches gem5 + impl + FreeList spec). Update Commit §3.10 to remove the imperative reservation (downgrade to match §2.3's "recommended," or delete and rely on the bounded-commit forward-progress argument). Add a forward-progress note to FreeList §8 constraint 8 (FIP cannot starve: commit-time frees are bounded by `commitWidth × MaxDestRegs`, so drain gets the remainder every non-stalled cycle; when commit is stalled, all `N_free` slots go to drain). **Owner: main-agent arbitration** (Commit spec edit + impl-gap confirmation).

### Conflict 4: Checkpoint save atomicity timing (FreeList combinational N vs RenameMap registered N+1)
- **FreeList view**: §4.3 save combinational (cycle N); §2.4 asserts atomicity with RenameMap.
- **RenameMap view**: §2.3 `rmap_checkpoint_save_ack` registered (one-cycle pulse → N+1); §5 says save is "background multi-cycle" (internally inconsistent with the 1-cycle ack).
- **gem5 ref**: §2.11.1 FreeList save combinational; same latent atomicity issue.
- **CONTEXT.md item 21**: restore timing spec N+2 vs impl N+1 (related but separate — restore, not save).
- **Recommendation**: (a) Make FreeList save **registered** (1-cycle) for parity with a 1-cycle RenameMap save, and require Rename to be stalled during the save window so both observe identical state; document the stall in §2.4/§4.3. (b) If RenameMap save is genuinely multi-cycle background (RenameMap §5), the FreeList save must be a registered snapshot taken at the save-request cycle and held until RenameMap completes — the simple combinational copy in §4.3 is then insufficient. (c) Resolve §5.3 restore timing vs CONTEXT item 21: align spec to N+1 (a 1-cycle registered restore naturally makes registers available at N+1). **Owner: main-agent arbitration** (edits span FreeList + RenameMap specs; requires a decision on whether checkpoint save is 1-cycle stalled or multi-cycle background).

### Conflict 5: Checkpoint signal naming + save-ack (FreeList vs RenameMap)
- **FreeList view**: `fl_ckpt_save_valid`/`fl_ckpt_restore_valid`/`fl_ckpt_restore_done`; no save-ack.
- **RenameMap view**: `rmap_checkpoint_save_valid`/`rmap_checkpoint_save_ack`/`rmap_checkpoint_restore_valid`/`rmap_checkpoint_restore_ack`.
- **Rename view**: §3.9 mixes both.
- **Recommendation**: Standardize abbreviation to `_checkpoint_` (full word) and suffix to `_ack` for both save and restore on both blocks. Add `fl_ckpt_save_ack` (or `fl_checkpoint_save_ack`) if Conflict 4 makes FreeList save registered; if FreeList save stays combinational, keep `fl_ckpt_restore_ack` (renamed from `_done`) and document "no save-ack (save is combinational, atomicity via RenameMap ack)." **Owner: main-agent arbitration** (cosmetic but spans 3 specs).

### Conflict 6: Checkpoint storage ownership (RenameMap §3.4 vs FreeList §3.2) + tid addressing
- **FreeList view**: §3.2 stores `ckpt_head[c][slot]`/`ckpt_tail[c][slot]`/`ckpt_count[c][slot]`.
- **RenameMap view**: §3.4 stores `ckpt_map[slot][class][arch_idx]` **AND** `ckpt_freeList_head[slot][class]`/`ckpt_freeList_tail[slot][class]`/`ckpt_freeList_count[slot][class]` **AND** `ckpt_seqNum`/`ckpt_tid`/`ckpt_valid` — i.e. RenameMap duplicates the FreeList head/tail/count storage that FreeList §3.2 already defines.
- **gem5 ref**: §5.4 lists `ckpt_head/tail/count` (no tid dimension) + `ckpt_seqNum` + `ckpt_valid` — single ownership, no duplication.
- **Recommendation**: FreeList owns `ckpt_head/tail/count` (it is FreeList state); RenameMap owns `ckpt_map` + `ckpt_seqNum` + `ckpt_tid` + `ckpt_valid` (metadata). **Remove `ckpt_freeList_head/tail/count` from RenameMap §3.4** — the RenameMap §3.4 note "The FreeList checkpoint state is saved/restored atomically with the RenameMap checkpoint; see FreeList_Block_Spec.md" already implies FreeList ownership, so the duplicate table entries should be deleted. For tid addressing (Issue 20): adopt globally-unique slot IDs (no `[tid]` dimension in FreeList §3.2, matching gem5 ref §5.4); record `ckpt_tid[slot]` as metadata in RenameMap only. **Owner: main-agent arbitration** (RenameMap §3.4 edit + FreeList §3.2/§2.4 tid clarification).

---

## Action Items

| # | Review Action Item | Verdict | Owner |
|---|--------------------|---------|-------|
| 1 | Fix §4.5 `tail[c] = NumPhysRegs[c] - 1` → `NumPhysRegs[c]` | **ACCEPT WITH FIX** (BLOCKER; verified against `free_list.hh:83` + `regfile.cc:154`; note CONTEXT item 20 impl uses `tail=0` — also wrong, track separately) | FreeList |
| 2 | Resolve `fl_alloc_empty[]`/`fl_alloc_count[]` width (7 vs 8) | **FLAG-FOR-ARBITRATION** (recommend 8/`NumRegClasses`; also resolve CONTEXT item 19 spec-vs-impl gap) | Main-agent (FreeList+Rename+RenameMap) |
| 3 | Resolve checkpoint slot ID width formula + param name | **FLAG-FOR-ARBITRATION** (recommend `ceil(log2(NumCheckpoints))`, name `NumCheckpoints`) | Main-agent (FreeList+RenameMap+Rename) |
| 4 | Resolve FIP drain priority (strict vs `MaxDestRegs` reservation) | **FLAG-FOR-ARBITRATION** (recommend strict priority, matches gem5+impl+FreeList; update Commit §3.10) | Main-agent (Commit+FreeList) |
| 5 | Clarify checkpoint save atomicity timing | **FLAG-FOR-ARBITRATION** (recommend registered FreeList save + Rename stall; also resolve CONTEXT item 21 restore N+2→N+1) | Main-agent (FreeList+RenameMap) |
| 6 | Add SMT considerations subsection | **ACCEPT WITH FIX** (mirror gem5 ref §2.9) | FreeList |
| 7 | Add superseding-squash FIP behavior subsection | **ACCEPT WITH FIX** (mirror gem5 ref §2.5; cross-ref Commit FIP ownership) | FreeList |
| 8 | Reword "no combinational bypass" → permitted optimization | **ACCEPT WITH FIX** (internal) | FreeList |
| 9 | Add zero/locked register note to §4.2 | **ACCEPT WITH FIX** (internal) | FreeList |
| 10 | Add checkpoint wrap-around rationale to §3.1 | **ACCEPT WITH FIX** (internal) | FreeList |
| 11 | Add `ckpt_valid` to §3.2 / fix §4.5 item 3 | **ACCEPT WITH FIX** (internal) | FreeList |
| 12 | Add pointer width + `write_ports_per_class` to §3.1/§7 | **ACCEPT WITH FIX** (internal) | FreeList |
| 13 | Clarify `PhysRegIdWidth` (class field included) | **ACCEPT WITH FIX** (internal; split into index width + full ID width) | FreeList |
| 14 | Mark §4.4 restore assignments as registered | **ACCEPT WITH FIX** (internal) | FreeList |
| 15 | Split §5.3 timing table (save/restore) | **ACCEPT WITH FIX** (internal; fold restore N+1 alignment) | FreeList |
| 16 | Harmonize checkpoint signal naming | **FLAG-FOR-ARBITRATION** (recommend `_checkpoint_` + `_ack`; spans 3 specs) | Main-agent (FreeList+RenameMap+Rename) |
| 17 | Fix §6.3 cross-reference (→ Rename §1.8 / Commit §1.5) | **ACCEPT WITH FIX** (internal) | FreeList |
| 18 | Add/defer per-class port serialization algorithm | **ACCEPT WITH FIX** (defer to Rename; FreeList is passive callee) | FreeList |
| 19 | State §4.5 parallel per-class reset load | **ACCEPT WITH FIX** (internal) | FreeList |
| 20 | Add `fl_ckpt_*_tid` or state slot IDs globally unique | **FLAG-FOR-ARBITRATION** (recommend globally-unique slot IDs, no tid dimension; overlaps Conflict 6) | Main-agent (FreeList+RenameMap) |

**Aggregate:** 13 of 20 action items are cleanly resolvable within the FreeList spec (ACCEPT WITH FIX). 1 BLOCKER (item 1) is internal and unambiguous — apply `tail[c] = NumPhysRegs[c]`. 6 items (2, 3, 4, 5, 16, 20) are cross-block conflicts flagged for main-agent arbitration, each with a concrete recommendation and evidence. The review is largely accurate; the **one factual error** is the claim that gem5 ref §2.8.1 "has the same `NumPhysRegs[c] - 1` text" — gem5 ref §2.8.1 contains no such text, so the BLOCKER is unique to the CL spec (this correction does not weaken the BLOCKER itself). The CONTEXT.md items 19/20/21 each interact with a finding (items 2, 1, 5 respectively) and are called out for spec-vs-impl alignment.
