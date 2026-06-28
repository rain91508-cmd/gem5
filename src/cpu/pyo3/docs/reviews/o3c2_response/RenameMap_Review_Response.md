# RenameMap Review (Rev. 2) — Independent Validation Response

**Review under validation:** `/home/cp/gem5/src/cpu/pyo3/docs/reviews/o3c_2/RenameMap_Review.md`
**Spec under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/RenameMap_Block_Spec.md`
**Validator:** Sub-agent (independent validation pass)
**Method:** Each issue validated against gem5 C++ (`src/cpu/o3/rename_map.{hh,cc}`, `rename.cc`, `dyn_inst.cc`), the gem5 reference spec (`block_spec_gem5/RenameMap_Block_Spec.md`), sibling CL specs (Rename, ROB, FreeList, Commit), the four ADRs (`adr/0001`–`adr/0004`), and CONTEXT.md.

---

## 1. Executive Summary

**Overall verdict:** The review is technically strong and most of its claims are VALID. Two themes dominate:

1. **Checkpoints must move from "deferred RTL" to "required CL."** Round 1 explicitly deferred checkpoints to RTL (CONTEXT.md Known Gap #17; round-1 resolutions §4.1). The review's C1 overrides that decision. **This is the single largest architectural reversal proposed in this round and requires explicit user sign-off** because it contradicts a recorded ADR-era decision. There is now strong cross-spec evidence supporting the reversal: `ROB_Block_Spec.md:582` already states "rename-map checkpointing is mandatory for `ROBSize > 64`," and the gem5 reference spec §2.9 specifies the full checkpoint lifecycle. The RenameMap spec's current "deferred to RTL" language is internally inconsistent with its sibling ROB spec.

2. **Forward replay is the correct recovery algorithm for checkpoint-based recovery — but the review's framing of "backward undo is obsolete" is imprecise.** The gem5 C++ `doSquash()` (`rename.cc:934-988`) uses a **historyBuffer** (not the ROB) and walks it youngest→oldest applying `prevPhysReg` — this is correct for the C++ because the historyBuffer IS the undo log. The gem5 reference spec §2.9 Step 5 attempts to adapt this to checkpoint-based recovery by walking `(ckpt_seqNum, SQ]` applying `prevPhysReg`, but **this pseudocode is buggy**: with a post-rename checkpoint capture, applying `prevPhysReg` to surviving entries undoes their renames rather than re-applying them, leaving the map at the checkpoint state rather than the squash-point state. The review's forward-replay (apply `newPhysReg` to surviving entries) is the **correct** algorithm for checkpoint-based recovery. The CL spec §4.6's backward undo is correct **only** for the pure-ROB-walk fallback (no checkpoint), where it matches the C++ semantics.

**Cross-block conflicts requiring coordination:**
- **ROB entry format (C4):** Review proposes removing `prev_phys_reg` and adding 1-bit `allocated_new`. ROB spec currently carries `prev_phys_reg[MaxDestRegs]` (`ROB_Block_Spec.md:197`) and `rob_squash_walk_prev_phys_reg` (`:60`). Removing `prev_phys_reg` is a hardware optimization that requires Commit to derive the old mapping from `arch_map[arch]` instead — a real but acceptable deviation. Must be coordinated across ROB, RenameMap, Commit, Rename specs.
- **Checkpoint capture timing (C5):** Review proposes pre-rename capture; gem5 ref spec §2.9 explicitly says "post-rename state of the trigger cycle." Pre-rename is consistent with ADR 0003 (stall → save → resume → rename). This is a **sensible deviation** from gem5 ref but must be documented.
- **Scoreboard ownership (M5):** Review proposes Phase 2 does NOT touch scoreboard and Phase 3 scoreboard interactions are owned by IEW. Both gem5 C++ `doSquash()` (`rename.cc:976`) and gem5 ref spec §2.9 Steps 5–6 call `scoreboard.setReg(newPhysReg)` during squash. The review's proposal is a **deviation** that changes ownership; needs user decision.

**Key recommendations:**
- ACCEPT C2, C3, C5 (with pre-rename-capture clarification), C6, M1, M2, M4, M7, M8, and all minor issues m1–m8.
- ACCEPT WITH MODIFICATION C1 (checkpoints mandatory, but the round-1 deferral must be explicitly superseded by a new ADR; the user must approve).
- ACCEPT WITH MODIFICATION C4 (remove `prev_phys_reg`, add `allocated_new` — but require Commit to read `arch_map[arch]`; document the deviation).
- ACCEPT WITH MODIFICATION M5 (Phase 2 no-scoreboard is correct; Phase 3 IEW-ownership is a deviation requiring documentation).
- ACCEPT M6 (confirm round-1 CONTEXT: Rename drives FreeList directly; `rmap_rename_new_phys_reg` is an OUTPUT, not input).
- REJECT the review's blanket framing that "backward undo is obsolete" — it is correct for the no-checkpoint fallback path; only the checkpoint+backward-undo combination (gem5 ref spec §2.9 Step 5) is buggy.

---

## 2. Issue-by-Issue Analysis

### C1 — Checkpoint subsystem treated as optional/deferred to RTL

**Validity:** **PARTIALLY VALID.**

**Evidence:**
- The spec under review marks checkpoints as "optional, deferred to RTL" in §1, §2.3, §3.4, §4.8.
- Round 1 explicitly decided: *"Checkpoint save trigger conditions: Under-specified in CL specs... Deferred to RTL — CL model does not initiate checkpoints (Known Gap #17). Spec to note checkpoint as a deferred RTL feature..."* (CONTEXT.md "Checkpoint Conventions"; round-1 resolutions §4.1 §4.8; `2026-06-25-o3c-review-resolutions.md:486-487`).
- **However**, the sibling ROB spec already contradicts this: `ROB_Block_Spec.md:582` states *"rename-map checkpointing is mandatory for `ROBSize > 64`"* — so the CL spec family is internally inconsistent.
- The gem5 reference spec §2.9 fully specifies checkpoint save/restore, CAM lookup, slot exhaustion, and recovery latency — indicating that checkpointing is a first-class hardware feature, not an RTL afterthought.
- ADR 0003 already resolved checkpoint **save atomicity** (registered 1-cycle save + Rename stall) and **restore timing** (N+1). These are CL-level decisions, not RTL-only — confirming the CL model already owns checkpoint timing semantics.

**Assessment of "CL model" meaning:** The CL model is a cycle-level PyMTL3 hardware model (per CONTEXT.md "State Update Patterns" — Pure Pending-Process, Next-State, Pure Passive patterns). It is intended as the starting point for RTL derivation. Features that are required for the recovery model's correctness (not just performance) cannot be deferred. Checkpointing sits in a grey area: the pure-ROB-walk fallback (§4.6) is **functionally correct** without checkpoints, just slower. So checkpoints are a **performance-critical hardware feature**, not a correctness-critical one — unless the spec mandates them for `ROBSize > 64` (per ROB spec §7).

**Recommendation:** **ACCEPT WITH MODIFICATION.**
- Remove "deferred to RTL" language from §1, §2.3, §3.4, §4.8 for the checkpoint **storage, save triggers, restore sequence, CAM lookup, and invalidation**.
- Retain "deferred to RTL" ONLY for: (a) the background architectural-map verification scan (already deferred per round-1, CONTEXT.md item 15); (b) the multi-cycle per-class SRAM banking optimization (CL uses 1-cycle registered per ADR 0003; RTL may use 8-cycle per-class banking).
- **This reversal of round-1's deferral must be recorded as a new ADR (0005)** superseding the round-1 deferral for `ROBSize > 64`. The user must explicitly approve.
- For `ROBSize ≤ 64`, checkpoints may remain optional (pure-ROB-walk fallback is acceptable), aligning with ROB spec §7 and gem5 ref spec §2.10.

**Spec edit:** §1, §2.3, §3.4, §4.8 — strike "optional, deferred to RTL" for checkpoint storage/save/restore/CAM/invalidation; retain it only for the arch-map verification scan and the multi-cycle SRAM banking optimization. Add a note: "Checkpoint-based recovery is REQUIRED for `ROBSize > 64` (see `ROB_Block_Spec.md` §7); for `ROBSize ≤ 64` the pure-ROB-walk fallback (§4.6 fallback path) is acceptable."

---

### C2 — Recovery mechanism described is OBSOLETE (backward undo with `prevPhysReg`)

**Validity:** **PARTIALLY VALID.** The review's proposed forward-replay is correct for checkpoint-based recovery, but its blanket characterization of "backward undo is obsolete" is imprecise.

**Evidence:**
- gem5 C++ `Rename::doSquash()` (`rename.cc:934-988`) walks the **historyBuffer** youngest→oldest, applying `setEntry(arch, prevPhysReg)` for entries with `instSeqNum > squashed_seq_num` (`:942-943`), and pushes `newPhysReg` to `freeingInProgress` (`:966`). This is **backward undo using `prevPhysReg`** — and it is **correct** for the C++ because the historyBuffer is an undo log and the walk undoes only SQUASHED entries (seqNum > SQ). Surviving entries (seqNum ≤ SQ) are NOT touched.
- gem5 reference spec §2.9 Step 5 walks `(ckpt_seqNum, SQ]` applying `prevPhysReg`. This range is the SURVIVING entries (seqNum ≤ SQ), not the squashed entries. **Applying `prevPhysReg` to surviving entries undoes their renames**, which is wrong when the checkpoint captured an earlier state. This is a **bug in the gem5 ref spec pseudocode** (or a semantic mismatch between the checkpoint capture timing and the undo walk).
- The CL spec §4.6 step 2 walks "from the checkpoint sequence number (or from SQ if no checkpoint is used) toward the tail" applying `prevPhysReg` (`rmap_set_phys_reg`). This matches the gem5 C++ doSquash approach (undo squashed entries) for the no-checkpoint case, but is ambiguous/inconsistent for the checkpoint case.

**Forward-replay correctness argument (validated):**
- Checkpoint captures state at `ckpt_seqNum` (pre-rename of trigger, per C5/ADR 0003).
- Desired post-recovery state = state at SQ (all surviving renames applied).
- Phase 2: walk `(ckpt_seqNum, SQ]` applying `setEntry(arch, newPhysReg)` oldest→youngest → re-applies all surviving renames → final state = state at SQ. ✓
- Phase 3: walk `(SQ, tail]` pushing `newPhysReg` to FIP where `allocated_new == 1` → frees squashed allocations. ✓
- `prevPhysReg` is never read from the ROB during recovery. ✓

**No-checkpoint fallback correctness (validated):**
- Without a checkpoint, the C++ doSquash approach (undo squashed entries by applying `prevPhysReg`) IS correct because the map currently has the squashed renames applied; undoing them restores the state at SQ.
- The CL spec §4.6's "walk toward the tail applying prevPhysReg" matches this for the no-checkpoint case.

**Recommendation:** **ACCEPT WITH MODIFICATION.**
- Replace §4.6 with the 3-phase forward-replay for the **checkpoint-based recovery path** (Phase 1: checkpoint restore; Phase 2: forward replay of survivors; Phase 3: free collection of squashed).
- **RETAIN** the backward-undo walk as the **no-checkpoint fallback** (for `ROBSize ≤ 64` or when no valid checkpoint matches the CAM lookup). In this fallback, walk `(SQ, tail]` youngest→oldest applying `setEntry(arch, prevPhysReg)` and pushing `newPhysReg` to FIP — matching gem5 C++ `doSquash()`.
- Do NOT describe backward undo as "obsolete" — it is the correct fallback algorithm and matches gem5 C++. The review's framing should be softened to "backward undo is incorrect when combined with checkpoint restore; forward replay is required for the checkpoint path."

**Spec edit:** §4.6 — split into two paths: (a) checkpoint-based forward replay (primary, for `ROBSize > 64`); (b) no-checkpoint backward-undo fallback (for `ROBSize ≤ 64` or no CAM match). Cross-reference gem5 C++ `doSquash()` for the fallback.

---

### C3 — Missing `fe_branch_confidence_high[MaxThreads]` signal

**Validity:** **PARTIALLY VALID.** The signal itself is a sensible hardware optimization, but it is a NEW addition not present in gem5 C++ or the gem5 ref spec, and the review overstates its criticality.

**Evidence:**
- gem5 C++ has no per-branch confidence gating. The historyBuffer is pushed unconditionally for every rename (`rename.cc:1149-1153`).
- gem5 ref spec §2.9 save triggers are: (1) conditional branch, (2) indirect branch, (3) interval counter. **No confidence gating.**
- The review proposes gating conditional-branch saves on `fe_branch_confidence_high[tid]` to conserve checkpoint slots. This is a **hardware optimization** (skip checkpoint for high-confidence branches), not a correctness requirement.

**Assessment:** The optimization is sensible (high-confidence branches rarely mispredict, so skipping their checkpoints conserves the limited `NumCheckpoints` slots for lower-confidence branches). However:
- It adds a new Frontend→Rename signal that must be defined in the Frontend spec (cross-block action).
- It introduces a policy decision (what counts as "high confidence"?) that is outside RenameMap's scope.
- The interval counter (condition 3) already provides a safety net bounding worst-case replay distance, so confidence gating does not affect correctness — only performance.
- The review labels this "Critical," but it is more accurately "Major" — the spec is functional without it; the optimization improves checkpoint slot utilization.

**Recommendation:** **ACCEPT WITH MODIFICATION.** Downgrade from Critical to Major. Add the signal to the Rename input interface (Rename consumes it; RenameMap does NOT directly consume it — Rename drives `rmap_ckpt_save_valid` based on it). Document it as a hardware optimization. The Frontend spec must define the signal's timing semantics (valid at the cycle the conditional branch enters Rename). If the user rejects the optimization, the spec falls back to unconditional saves for all conditional branches (matching gem5 ref spec §2.9).

**Spec edit:** §2.1 (or a new §2.4 Frontend→Rename) — add `fe_branch_confidence_high[MaxThreads]` as a Rename input. §4.8 — add confidence gating for conditional branches only. Note that RenameMap does not consume this signal directly.

---

### C4 — ROB entry format: remove `prev_phys_reg`, add `allocated_new`

**Validity:** **PARTIALLY VALID.** The proposal is a sensible hardware optimization but a DEVIATION from gem5 with cross-block impact that must be carefully validated.

**Evidence:**
- gem5 C++ `RenameHistory` carries both `newPhysReg` and `prevPhysReg` (`rename.cc:1149-1153`). `doSquash()` reads `prevPhysReg` to undo (`:960`). `removeFromHistory()` reads `prevPhysReg` to free at commit (`:1029-1030`).
- gem5 ref spec §2.9 Steps 5–6 read both `new_phys_reg` and `prev_phys_reg` from ROB entries.
- CL ROB spec currently stores `prev_phys_reg[MaxDestRegs]` (`ROB_Block_Spec.md:197`) and exports `rob_squash_walk_prev_phys_reg` (`:60`) and `rob_squash_walk_new_phys_reg` (`:61`).

**Review's claim validation:**
- "Commit derives prevPhysReg from `arch_map[arch]` read BEFORE the update, not from ROB" — **VALID.** At commit, `arch_map[arch]` holds the previous committed mapping. Reading it before the commit `setEntry` gives the prev mapping. This requires a read port on `arch_map`, which exists (Commit reads it for verification).
- "Forward replay uses `newPhysReg` only" — **VALID** for Phase 2.
- "Free collection uses `newPhysReg` only, guarded by `allocated_new`" — **VALID** for Phase 3.
- "Scoreboard uses `newPhysReg` only" — **VALID.**

**Area saving:** `prev_phys_reg` is `PhysRegIdWidth` (≈7–9 bits) per destination; `allocated_new` is 1 bit per destination. For `MaxDestRegs=2`, `PhysRegIdWidth=9`: saving `(9-1)×2 = 16` bits per ROB entry. For `ROBSize=128`: 2048 bits = 256 bytes per thread. **Substantial but not transformative.**

**Concerns:**
- The no-checkpoint fallback (backward undo) STILL NEEDS `prevPhysReg` from the ROB. If `prev_phys_reg` is removed, the fallback path cannot work. The review's proposal only works if the checkpoint-based forward replay is the ONLY recovery path. For `ROBSize ≤ 64` (where checkpoints are optional), the backward-undo fallback needs `prevPhysReg`.
- Commit's free-at-commit path currently uses ROB-carried `prevPhysReg` (per gem5 C++ `removeFromHistory`). Removing it requires Commit to read `arch_map[arch]` — adding a read port and a dependency on `arch_map` being readable at commit. This is feasible but is a Commit-spec change.
- The `allocated_new` flag is set at rename as `newPhysReg != prevPhysReg`. This requires the comparator at rename time — trivial hardware.

**Recommendation:** **ACCEPT WITH MODIFICATION.**
- For the **checkpoint-based forward-replay path** (primary, `ROBSize > 64`): remove `prev_phys_reg` from the ROB entry format and add 1-bit `allocated_new` per destination. This is the review's proposal.
- For the **no-checkpoint backward-undo fallback** (`ROBSize ≤ 64`): the fallback needs `prevPhysReg`. Two options:
  - (a) Retain `prev_phys_reg` in the ROB entry for the fallback path (negates the area saving).
  - (b) Derive `prevPhysReg` for the fallback from a per-thread "commit map at SQ" snapshot — complex.
  - (c) Drop the backward-undo fallback entirely and mandate checkpoints for all ROB sizes (simplest, but contradicts ROB spec §7).
- The user must decide. Recommended: (a) retain `prev_phys_reg` for `ROBSize ≤ 64` configs; remove it only for `ROBSize > 64` configs where checkpoints are mandatory. This is a parameterizable design decision.
- The actual ROB entry format change belongs to `ROB_Block_Spec.md`; RenameMap spec documents the consumption contract.

**Spec edit:** §4.6 / new §4.6.1 — document the `allocated_new` flag semantics and the `prev_phys_reg` removal for the checkpoint path. Cross-reference `ROB_Block_Spec.md` for the entry format change. Note the `arch_map[arch]` read requirement for Commit's free-at-commit path.

---

### C5 — Checkpoint save conditions missing confidence gating and pre-rename capture

**Validity:** **VALID** for the four save conditions and pre-rename capture timing. **CONFLICT** with gem5 ref spec on capture timing.

**Evidence:**
- gem5 ref spec §2.9 save triggers: (1) conditional branch, (2) indirect branch, (3) interval counter. No serialization-point trigger, no confidence gating.
- gem5 ref spec §2.9 "Same-cycle rename inclusion": *"the checkpoint captures the post-rename state of the trigger cycle, not the pre-rename state."*
- ADR 0003: *"Rename is stalled during the save cycle so both snapshots observe identical state."* — This is consistent with EITHER pre-rename or post-rename capture (the stall just ensures no concurrent mutation).
- Round-1 Rename spec §3.9 (per resolutions §5.1): *"The checkpoint captures the architectural state **before** the trigger instruction's destination registers are renamed."* — This is PRE-rename capture, matching the review.

**Pre-rename vs post-rename analysis:**
- **Pre-rename capture** (review's proposal, ADR 0003-compatible): stall → save (state before trigger's rename) → resume → rename trigger. `ckpt_seqNum = trigger.seqNum`. Phase 2 walks `(ckpt_seqNum, SQ]` applying `newPhysReg` — INCLUDES the trigger's rename. Correct.
- **Post-rename capture** (gem5 ref spec): save (state after trigger's rename). `ckpt_seqNum = trigger.seqNum`. Phase 2 walks `(ckpt_seqNum, SQ]` applying `newPhysReg` — EXCLUDES the trigger's rename (already in checkpoint). Also correct, but requires the snapshot to include the trigger's rename.
- Both are functionally equivalent for the final map state. Pre-rename is simpler with ADR 0003 (stall happens before the rename, no need to merge bypass buffer into snapshot). Post-rename requires either a snapshot buffer or bypass-merge logic (gem5 ref spec §2.9 "Atomicity guarantee").

**Serialization-point trigger (condition 4):** Sensible addition. gem5 ref spec does not list it, but serialization points (fences, serializing instructions) are natural checkpoint triggers because the pipeline is draining anyway. Consistent with round-1 Rename spec §3.9.

**Recommendation:** **ACCEPT.** Adopt pre-rename capture (consistent with ADR 0003 and round-1 Rename spec §3.9). Document the deviation from gem5 ref spec §2.9's "post-rename" statement. The four save conditions (conditional+confidence, indirect, interval, serialization) are all sensible.

**Spec edit:** §4.8 — replace save trigger list with the four conditions. Add explicit pre-rename capture sequence: (1) detect trigger; (2) check `fe_branch_confidence_high` for conditional branches; (3) stall Rename → save (spec_map + FreeList atomic) → resume → rename trigger; (4) `ckpt_seqNum = trigger.seqNum`. Note that Phase 2 range is `(ckpt_seqNum, SQ]` (includes the trigger's rename).

---

### C6 — Checkpoint invalidation after restore not specified

**Validity:** **VALID.**

**Evidence:**
- gem5 ref spec §2.9 does NOT explicitly specify invalidation of younger checkpoints after restore.
- The review's nested-mispredict example (§6.6) correctly demonstrates the hazard: without invalidation, an outer-branch squash could restore a checkpoint from a since-squashed inner path.
- The LIFO requirement is a natural consequence: after restoring checkpoint N, all younger checkpoints (for the same thread) are from squashed paths and must be invalidated.

**Assessment:** This is a correctness requirement for nested mispredict recovery. The spec must specify it. The invalidation is `ckpt_valid[slot] = 0` for all slots where `ckpt_tid[slot] == tid AND ckpt_seqNum[slot] > N.ckpt_seqNum`.

**Recommendation:** **ACCEPT.**

**Spec edit:** §4.6 (Phase 1 step) — add: "After restoring checkpoint N, invalidate all slots where `ckpt_valid[slot] == 1 AND ckpt_tid[slot] == tid AND ckpt_seqNum[slot] > N.ckpt_seqNum` (set `ckpt_valid[slot] = 0`). This ensures nested mispredict recovery does not restore a checkpoint from a since-squashed path."

---

### M1 — Checkpoint nearest-match CAM lookup not specified

**Validity:** **VALID.**

**Evidence:** gem5 ref spec §2.9 Step 1 says "Find the nearest checkpoint with `checkpoint.seqNum ≤ SQ`. This is a CAM lookup on the checkpoint sequence numbers." But it does not specify the tid-matching requirement or the parallel comparison algorithm or the fallback.

**Assessment:** The CAM lookup is a standard hardware structure. The tid-matching is essential for SMT (per M2). The fallback (full ROB walk if no checkpoint matches) is the correct behavior — it degrades gracefully to the no-checkpoint recovery path.

**Recommendation:** **ACCEPT.**

**Spec edit:** §4.6 (Phase 1 step 1) — specify: "Parallel CAM lookup across all `NumCheckpoints` slots: find the slot with the largest `ckpt_seqNum` such that `ckpt_valid[slot] == 1 AND ckpt_tid[slot] == tid AND ckpt_seqNum[slot] <= SQ`. If no slot matches, fall back to the no-checkpoint path (Phase 1 is a no-op; Phase 2 walks from the oldest in-flight instruction; Phase 3 walks `seqNum > SQ`)."

---

### M2 — `ckpt_tid` described as "traceability only" but is essential for correctness

**Validity:** **VALID.**

**Evidence:**
- RenameMap spec §3.4 note: *"Checkpoint slot IDs are globally unique across all threads... `ckpt_tid[slot]` records the owning thread as metadata for traceability only."*
- Round-1 resolutions §2.2: *"FreeList §2.4: Add note that checkpoint slot IDs are globally unique across all threads... `ckpt_tid[slot]` recorded as metadata in RenameMap §3.4 for traceability only."*
- gem5 ref spec §3.1.1: *"rmap_ckpt_tid... Required for SMT configurations where multiple threads share the checkpoint SRAM."*

**Assessment:** The round-1 "traceability only" note is WRONG for SMT. In SMT, checkpoints from different threads share the global slot pool. The CAM lookup (M1) MUST filter by `ckpt_tid[slot] == tid` to avoid restoring another thread's checkpoint. The note must be corrected.

**Recommendation:** **ACCEPT.**

**Spec edit:** §3.4 — remove "for traceability only" from the `ckpt_tid` note. Replace with: "`ckpt_tid[slot]` is ESSENTIAL for SMT correctness: the CAM lookup on squash (§4.6 Phase 1) filters by `ckpt_tid[slot] == tid` to avoid restoring another thread's checkpoint. Slot IDs are globally unique across threads (no `[tid]` dimension on the slot), so `ckpt_tid` is the only thread-ownership record."

---

### M3 — Checkpoint save/restore latency underspecified for multi-checkpoint scheme

**Validity:** **VALID** (minor clarification).

**Evidence:** ADR 0003 already resolved: 1-cycle registered save, 1-cycle registered restore (N+1), both RenameMap and FreeList, asserted together. The spec §5 table reflects this but does not explicitly state the BOTH-structures requirement.

**Recommendation:** **ACCEPT.**

**Spec edit:** §5 — add note: "Per ADR 0003, the 1-cycle save/restore latency applies to BOTH RenameMap and FreeList, asserted together (same slot ID, same cycle) and completed together. `rmap_ckpt_save_done` / `fl_ckpt_save_done` and `rmap_ckpt_restore_done` / `fl_ckpt_restore_done` are 1-cycle-latency responses. CL-model timing; RTL may use multi-cycle per-class banking (reference gem5 ref spec §4.1)."

---

### M4 — Per-slot checkpoint arrays not exposed in interface

**Validity:** **VALID.**

**Evidence:** §3.4 defines internal `ckpt_seqNum[slot]`, `ckpt_tid[slot]`, `ckpt_valid[slot]` but §2.3 interface does not expose them. Rename (the orchestrator) needs to read these to drive the CAM lookup. The checker needs them for verification.

**Assessment:** These should be exposed as RenameMap → Rename outputs (or internal state exposed for verification). This is needed for Rename to drive the CAM and for the checker to verify per-slot state.

**Recommendation:** **ACCEPT.**

**Spec edit:** §2.3 (or new §2.4) — add output signals: `rmap_ckpt_seqnum[NumCheckpoints]` (SeqNumWidth × NumCheckpoints), `rmap_ckpt_tid[NumCheckpoints]` (ThreadIdWidth × NumCheckpoints), `rmap_ckpt_valid[NumCheckpoints]` (NumCheckpoints). RenameMap → Rename, combinational read.

---

### M5 — `scoreboard.setReg(newPhysReg)` scope during forward replay

**Validity:** **PARTIALLY VALID.** Phase 2 no-scoreboard is correct; Phase 3 IEW-ownership is a DEVIATION requiring documentation.

**Evidence:**
- gem5 C++ `doSquash()` (`rename.cc:976`) calls `scoreboard->setReg(hb_it->newPhysReg)` UNCONDITIONALLY for every squashed entry during the undo walk. The comment (`:969-975`) explains this is required for fixed-mapping (misc) registers that may be re-referenced as sources after squash.
- gem5 ref spec §2.9 Steps 5–6 both call `scoreboard.setReg(newPhysReg)` during the walks.
- The review proposes: Phase 2 (forward replay of surviving entries) does NOT touch scoreboard; Phase 3 (free collection of squashed entries) scoreboard interactions are owned by IEW via `DynInst::setSquashed()`.

**Phase 2 analysis (validated):**
- Surviving entries (seqNum ≤ SQ) are still in flight. Their `newPhysReg` was `unsetReg`'d at their original rename. The forward replay re-applies `setEntry(arch, newPhysReg)` to the spec_map but does NOT re-`unsetReg` (the scoreboard already has them as busy). So Phase 2 should NOT call `setReg` — calling it would incorrectly mark surviving in-flight registers as ready. **The review's Phase 2 no-scoreboard position is CORRECT.**

**Phase 3 analysis (deviation):**
- Squashed entries (seqNum > SQ): their `newPhysReg` will never be written. The gem5 C++ marks them ready via `scoreboard.setReg` during `doSquash` so that fixed-mapping registers (misc regs) can be re-referenced as sources after squash.
- The review proposes this is owned by IEW via `DynInst::setSquashed()`. Let me verify: `dyn_inst.cc:323-341` shows `setSquashed()` calls `incrNumPinnedWrites()` and `incrNumPinnedWritesToComplete()` for pinned destination registers — but it does NOT call `scoreboard.setReg()`. So the review's claim that scoreboard interactions are owned by IEW is **NOT fully supported by the C++**: `setSquashed()` handles pinned-counter restoration, but the `scoreboard.setReg` call is in `Rename::doSquash()` (`rename.cc:976`), not in `DynInst::setSquashed()`.
- Therefore, the review's proposal to move scoreboard ownership to IEW is a **DEVIATION** from gem5. It may be functionally correct (IEW can call `scoreboard.setReg` when it processes the squashed instruction), but it changes the ownership model and is not what gem5 C++ does.

**Recommendation:** **ACCEPT WITH MODIFICATION.**
- Phase 2: CONFIRM no scoreboard interaction (correct).
- Phase 3: RETAIN `scoreboard.setReg(newPhysReg)` for squashed entries as a RenameMap/Rename responsibility during the free-collection walk, matching gem5 C++ `doSquash()` (`rename.cc:976`) and gem5 ref spec §2.9 Step 6. Do NOT move this to IEW.
- The pinned-counter restoration (`incrNumPinnedWrites`) IS owned by IEW via `DynInst::setSquashed()` (`dyn_inst.cc:339-341`) — this part of the review's m1 downgrade is correct. But the scoreboard `setReg` call is separate and stays with Rename.

**Spec edit:** §4.6 (Phase 2) — add note: "Phase 2 does NOT drive scoreboard. Surviving entries' `newPhysReg` remains in-flight (scoreboard state preserved from original rename)." §4.6 (Phase 3) — RETAIN the `scoreboard.setReg(newPhysReg)` step for squashed entries (required for fixed-mapping misc registers per gem5 `rename.cc:976`). Do NOT move scoreboard to IEW. Pinned-counter restoration (`incrNumPinnedWrites`) IS owned by IEW via `DynInst::setSquashed()` (`dyn_inst.cc:339-341`).

---

### M6 — RenameMap/FreeList allocation responsibility ambiguous

**Validity:** **VALID.** Round-1 CONTEXT already resolved this; the spec must be aligned.

**Evidence:**
- RenameMap spec §4.2 pseudocode shows `new = freeList.getReg(arch_reg.class)` inside `rename()` — implying RenameMap calls FreeList directly (gem5 C++ style, `rename_map.cc:91`).
- Rename spec §1.4: *"FreeList allocation is normally encapsulated inside the RenameMap `rename()` operation. The signals below are the underlying allocation interface; in the PyMTL3 CL model they may be internal to the RenameMap module."*
- §2.1 RenameMap interface: `rmap_rename_new_phys_reg` is listed as RenameMap → Rename (OUTPUT), not Rename → RenameMap (input).
- Round-1 CONTEXT "Key Design Decisions": *"Rename sub-component hierarchy: RenameCL instantiates RenameMapCL as an internal sub-component; RenameMapCL in turn instantiates FreeListCL."*

**Assessment:** The round-1 design has RenameMap internally calling FreeList (via the encapsulation hierarchy). This matches gem5 C++ (`SimpleRenameMap::rename()` calls `freeList->getReg()` at `rename_map.cc:91`). The `rmap_rename_new_phys_reg` signal is an OUTPUT from RenameMap to Rename (RenameMap allocates and returns the new register). The §4.2 pseudocode is CORRECT as written.

The review's "option (b)" (Rename allocates and passes `newPhysReg` to RenameMap) is an alternative hardware-natural decomposition, but it contradicts the round-1 encapsulation decision and the gem5 C++ structure. The current spec is internally consistent once the encapsulation hierarchy is understood.

**Recommendation:** **ACCEPT (clarify, do not change the design).** The spec should explicitly document that RenameMap internally calls FreeList (per the encapsulation hierarchy and gem5 C++), and `rmap_rename_new_phys_reg` is an OUTPUT. No design change needed; just clarify the ambiguity.

**Spec edit:** §4.2 — add note: "RenameMap internally calls `freeList.getReg()` to allocate the new physical register (per the encapsulation hierarchy: RenameCL instantiates RenameMapCL, which instantiates FreeListCL; matches gem5 C++ `rename_map.cc:91`). `rmap_rename_new_phys_reg` is an OUTPUT from RenameMap to Rename. The `fl_alloc_req_*` / `fl_alloc_resp_*` signals in `Rename_Block_Spec.md` §1.4 are the underlying allocation interface, internal to the RenameMap module in the CL model."

---

### M7 — Phase 2 forward-replay write-port throttling not specified

**Validity:** **VALID.**

**Evidence:** The spec §7 defines a skid buffer for `RmapSquashWidth < SquashWidth` but does not specify how Phase 2 forward replay (which may walk many surviving entries) is throttled against `N_squash` write ports.

**Assessment:** The forward replay issues `setEntry(arch, newPhysReg)` for each surviving destination. The number of surviving entries between `ckpt_seqNum+1` and `SQ` can be large (up to full ROB occupancy). The replay must be throttled to `RmapSquashWidth × MaxDestRegs` setEntry writes per cycle (the `N_squash` write-port width). The same skid-buffer mechanism from §7 can be reused, but the throughput math differs: the surviving range may exceed `SquashWidth` per cycle.

**Recommendation:** **ACCEPT.**

**Spec edit:** §4.6 (Phase 2) — add: "Phase 2 forward replay is throttled to `N_squash = RmapSquashWidth × MaxDestRegs` setEntry writes per cycle. If the ROB walk produces entries faster than the RenameMap can consume them (when `SquashWidth > RmapSquashWidth`), the skid buffer from §7 buffers the excess. The replay throughput is `ceil(num_surviving_dests / N_squash)` cycles. The ROB walk for Phase 2 proceeds oldest→youngest; the skid buffer preserves order."

---

### M8 — Slot allocation policy for new checkpoint saves not specified

**Validity:** **VALID** (minor).

**Evidence:** §4.8 specifies the overflow policy (overwrite oldest) but not the normal allocation policy (which slot when free slots exist). The gem5 ref spec §2.9 pseudocode uses `next_free_checkpoint_slot()` without defining it.

**Assessment:** A circular "next free slot" policy (incrementing slot pointer, wrapping modulo `NumCheckpoints`) is the natural implementation and is implied by the gem5 ref spec pseudocode.

**Recommendation:** **ACCEPT.**

**Spec edit:** §4.8 — add: "When a free slot exists, the allocation policy is circular: a slot pointer increments by 1 (modulo `NumCheckpoints`) after each save, selecting the next free slot. When no free slot exists, the overflow policy applies (overwrite the slot with the lowest `ckpt_seqNum`)."

---

### m1 — Pinned-write counter restoration during squash (DOWNGRADED from Critical)

**Validity:** **VALID** (correctly downgraded).

**Evidence:**
- `dyn_inst.cc:323-341`: `DynInst::setSquashed()` calls `incrNumPinnedWrites()` (`:339`) and `incrNumPinnedWritesToComplete()` (`:341`) for pinned destination registers.
- gem5 C++ `doSquash()` (`rename.cc:934-988`) does NOT increment pinned counters — it only does `setEntry`, `freeingInProgress.push_back`, `scoreboard.setReg`, and `historyBuffer.erase`.
- In the forward-replay scheme, squashed instructions are SKIPPED (Phase 2) and their `newPhysReg` is pushed to FIP (Phase 3). The pinned-counter increment-back happens via `DynInst::setSquashed()` when IEW processes the squashed instruction.

**Assessment:** The downgrade is correct. Pinned-counter restoration is an IEW/DynInst concern, not a RenameMap concern. The RenameMap spec needs only a brief note acknowledging the handoff.

**Recommendation:** **ACCEPT.**

**Spec edit:** §4.6 — add note: "Pinned-write counter restoration during squash (`incrNumPinnedWrites`, `incrNumPinnedWritesToComplete`) is owned by IEW via `DynInst::setSquashed()` (`dyn_inst.cc:339-341`), not by RenameMap. The forward-replay approach skips squashed instructions, so no counter restoration is needed during Phase 2. Phase 3 marks entries `is_squashed=1`, which triggers IEW's `setSquashed()` path."

---

### m2 — `rmap_can_rename_result` polarity documentation

**Validity:** **VALID** (trivial clarification).

**Recommendation:** **ACCEPT.** §2.1 — rephrase: "True when for all renameable classes `c`, `fl_alloc_empty[c] == 0` (all classes have at least one free register)."

---

### m3 — Missing `rmap_arch_verify_fail` signal in interface

**Validity:** **VALID.**

**Evidence:** Round-1 resolutions §4.1 explicitly REMOVED `rmap_arch_verify_fail` from the CL spec interface (deferred to RTL per CONTEXT.md item 15). The gem5 ref spec §3.1.2 (`RenameMap_Block_Spec.md:659`) defines it.

**Recommendation:** **ACCEPT.** Add `rmap_arch_verify_fail[MaxThreads]` to §2.1 as a deferred-RTL diagnostic signal (1 bit per thread, RenameMap → Commit/ROB, registered). Mark it as "deferred to RTL derivation; not implemented in CL model (CONTEXT.md item 15)."

---

### m4 — Missing thread ID for rename/lookup interfaces

**Validity:** **VALID** (minor).

**Evidence:** `rmap_set_thread` exists for squash setEntry, but `rmap_rename_*` and `rmap_lookup_*` lack an explicit tid signal. In SMT, the per-thread map bank must be selected.

**Recommendation:** **ACCEPT.** Add a note to §2.1: "In SMT configurations, rename and lookup requests implicitly select the per-thread map bank via the thread context of the calling Rename stage (Rename processes one thread per cycle or carries tid in the decode bundle). An explicit `rmap_rename_thread` / `rmap_lookup_thread` signal may be added if the CL model processes multiple threads in one cycle; the current CL model is single-thread-per-cycle."

---

### m5 — Missing architectural map read interface

**Validity:** **VALID** (minor).

**Evidence:** §3.2 says the arch map provides a "safe read port for Commit" but no read interface signals are defined. Commit actually reads physical register IDs from ROB entries, not from RenameMap. If C4 is accepted (Commit derives `prevPhysReg` from `arch_map[arch]`), then an explicit arch_map read interface IS needed.

**Recommendation:** **ACCEPT (linked to C4).** If C4 is accepted, add a Commit → RenameMap arch_map read interface to §2.2: `cmt_arch_map_read_req_valid`, `cmt_arch_map_read_arch_reg`, `cmt_arch_map_read_phys_reg` (combinational). If C4 is rejected (retain `prev_phys_reg` in ROB), remove the "safe read port for Commit" claim from §3.2.

---

### m6 — Checkpoint response signal naming inconsistency with gem5 spec

**Validity:** **VALID** (minor).

**Evidence:** CL spec uses `rmap_ckpt_save_id` / `rmap_ckpt_restore_id`; gem5 ref spec uses `rmap_ckpt_save_done_id` / `rmap_ckpt_restore_done_id` (`RenameMap_Block_Spec.md:661,663`).

**Recommendation:** **ACCEPT.** Align with gem5 ref spec naming: `rmap_ckpt_save_done_id` / `rmap_ckpt_restore_done_id`. Update §2.3.

---

### m7 — No bypass buffer clearing on reset mentioned in §3.3 text

**Validity:** **VALID** (trivial).

**Evidence:** §4.7 reset pseudocode clears the bypass buffer, but §3.3 description doesn't mention reset clearing.

**Recommendation:** **ACCEPT.** Add to §3.3: "On reset, all per-class bypass buffer entries are invalidated (see §4.7)."

---

### m8 — `rmap_ckpt_overflow` interaction with confidence-gated saves

**Validity:** **VALID** (minor).

**Recommendation:** **ACCEPT.** Add to §4.8: "`rmap_ckpt_overflow` pulses ONLY when an actual save occurs and finds no free slot (overwriting the oldest). Skipped saves (e.g., high-confidence conditional branches per C3) do NOT trigger overflow."

---

## 3. Cross-Block Conflict Resolutions

### Conflict 1: ROB entry format (`prev_phys_reg` vs `allocated_new`) — RenameMap vs ROB vs Commit

- **RenameMap review (C4):** remove `prev_phys_reg`, add `allocated_new`.
- **ROB spec current:** stores `prev_phys_reg[MaxDestRegs]` (`ROB_Block_Spec.md:197`), exports `rob_squash_walk_prev_phys_reg` (`:60`).
- **Commit spec current:** uses ROB-carried `prevPhysReg` for free-at-commit.
- **gem5 C++:** `RenameHistory` carries both fields (`rename.cc:1149-1153`).

**Resolution:** Parameterizable by `ROBSize`:
- For `ROBSize > 64` (checkpoints mandatory): remove `prev_phys_reg`, add `allocated_new`. Commit derives `prevPhysReg` from `arch_map[arch]` (requires a Commit → RenameMap arch_map read port, per m5). Recovery uses forward replay (no `prevPhysReg` needed).
- For `ROBSize ≤ 64` (checkpoints optional): retain `prev_phys_reg`. Recovery may use backward-undo fallback (needs `prevPhysReg`).
- This is a **user decision** — the area saving must be weighed against the added Commit-side complexity.

### Conflict 2: Checkpoint capture timing (pre-rename vs post-rename) — RenameMap vs gem5 ref

- **RenameMap review (C5):** pre-rename capture (stall → save → resume → rename).
- **gem5 ref spec §2.9:** post-rename capture ("the checkpoint captures the post-rename state of the trigger cycle").
- **ADR 0003:** stall during save (consistent with both).

**Resolution:** Adopt PRE-rename capture (review's proposal). It is simpler with ADR 0003 (no bypass-merge logic needed) and consistent with round-1 Rename spec §3.9. Document the deviation from gem5 ref spec §2.9. Phase 2 walk range is `(ckpt_seqNum, SQ]` (includes the trigger's rename).

### Conflict 3: Scoreboard ownership during squash — RenameMap vs gem5 C++

- **RenameMap review (M5):** Phase 3 scoreboard owned by IEW via `DynInst::setSquashed()`.
- **gem5 C++ (`rename.cc:976`):** `scoreboard->setReg(newPhysReg)` called during `doSquash()` (Rename-owned).
- **`DynInst::setSquashed()` (`dyn_inst.cc:323-341`):** handles pinned-counter restoration but does NOT call `scoreboard.setReg()`.

**Resolution:** RETAIN Rename-owned `scoreboard.setReg()` for squashed entries (matches gem5 C++). Phase 2 no-scoreboard is correct (surviving entries stay in-flight). Pinned-counter restoration IS IEW-owned (correctly downgraded per m1). The review's M5 Phase 3 proposal is REJECTED; only the Phase 2 portion is accepted.

### Conflict 4: `fe_branch_confidence_high` signal — RenameMap review vs gem5

- **RenameMap review (C3):** new Frontend→Rename signal, confidence gating.
- **gem5 C++ / gem5 ref spec:** no confidence gating.

**Resolution:** ACCEPT the signal as a hardware optimization (downgraded from Critical to Major). Frontend spec must define it. If the user rejects, fall back to unconditional saves for conditional branches (gem5 ref spec behavior).

### Conflict 5: Checkpoint deferral — Round-1 ADR vs Review C1

- **Round-1 CONTEXT / resolutions:** checkpoints deferred to RTL (Known Gap #17).
- **Review C1:** checkpoints mandatory for CL.
- **ROB spec §7 (`ROB_Block_Spec.md:582`):** already states "rename-map checkpointing is mandatory for `ROBSize > 64`."

**Resolution:** ACCEPT C1 WITH MODIFICATION. Checkpoints are mandatory for `ROBSize > 64` (aligning with ROB spec §7) and optional for `ROBSize ≤ 64`. This reversal of round-1's deferral requires a new ADR (0005) and explicit user approval. The user must decide.

### Conflict 6: Allocation responsibility — RenameMap review M6 vs round-1 CONTEXT

- **Round-1 CONTEXT:** "RenameCL instantiates RenameMapCL as an internal sub-component; RenameMapCL in turn instantiates FreeListCL."
- **RenameMap spec §4.2:** `freeList.getReg()` inside `rename()`.
- **Review M6:** ambiguous whether `rmap_rename_new_phys_reg` is input or output.

**Resolution:** CONFIRM round-1 design: RenameMap internally calls FreeList (encapsulation hierarchy, matches gem5 C++ `rename_map.cc:91`). `rmap_rename_new_phys_reg` is an OUTPUT. Clarify the spec; no design change.

---

## 4. Hardware Adaptation Assessment

### Deviation 1: Forward replay (Phase 2) replacing backward undo for checkpoint-based recovery

- **gem5 C++:** historyBuffer-based backward undo (`rename.cc:934-988`).
- **gem5 ref spec §2.9 Step 5:** checkpoint + backward undo (BUGGY pseudocode).
- **Review proposal:** checkpoint + forward replay.
- **Assessment:** Forward replay is the **correct** algorithm for checkpoint-based recovery. The gem5 ref spec §2.9 Step 5 pseudocode is buggy (applies `prevPhysReg` to surviving entries, which undoes their renames instead of re-applying them). The review's forward replay is a **sensible correction**, not merely a hardware adaptation. The no-checkpoint backward-undo fallback (matching C++) is retained for `ROBSize ≤ 64`.

### Deviation 2: `prev_phys_reg` removal from ROB (C4)

- **gem5 C++:** `RenameHistory` carries both fields.
- **Review proposal:** remove `prev_phys_reg`, add 1-bit `allocated_new`.
- **Assessment:** Sensible hardware optimization (area saving). Requires Commit to derive `prevPhysReg` from `arch_map[arch]`. DEVIATION from gem5. Valid only for the checkpoint path (forward replay); the backward-undo fallback still needs `prev_phys_reg`. Parameterizable by `ROBSize`.

### Deviation 3: `fe_branch_confidence_high` signal (C3)

- **gem5 C++ / gem5 ref spec:** no confidence gating.
- **Review proposal:** new Frontend→Rename signal for confidence-gated checkpoint saves.
- **Assessment:** Sensible hardware optimization to conserve checkpoint slots. NEW addition, not in gem5. Downgraded from Critical to Major. The interval counter provides a correctness safety net, so confidence gating is performance-only.

### Deviation 4: Pre-rename checkpoint capture (C5)

- **gem5 ref spec §2.9:** post-rename capture.
- **Review proposal / ADR 0003 / round-1 Rename spec §3.9:** pre-rename capture.
- **Assessment:** Sensible deviation. Pre-rename is simpler with ADR 0003 (no bypass-merge logic). Functionally equivalent for the final map state. Document the deviation.

### Deviation 5: Architectural map (commit shadow map)

- **gem5 C++:** only one `map` vector (`rename_map.hh:76`).
- **CL spec §3.2:** separate architectural map SRAM.
- **Assessment:** Already documented (round-1). Hardware addition for verification and Commit port isolation. No change.

### Deviation 6: Bypass write buffer

- **gem5 C++:** immediate-update `std::vector`.
- **CL spec §3.3:** per-class CAM bypass buffer.
- **Assessment:** Already documented (round-1). Hardware addition modeling registered SRAM. No change.

### Deviation 7 (REJECTED): Phase 3 scoreboard ownership moved to IEW (M5)

- **gem5 C++ (`rename.cc:976`):** `scoreboard.setReg` during `doSquash` (Rename-owned).
- **Review proposal:** Phase 3 scoreboard owned by IEW.
- **Assessment:** REJECTED. `DynInst::setSquashed()` (`dyn_inst.cc:323-341`) handles pinned counters but does NOT call `scoreboard.setReg`. The scoreboard call must stay with Rename during Phase 3. Only the pinned-counter restoration is IEW-owned.

---

## 5. Architectural Decisions Requiring User Input

### Decision 1: Checkpoints mandatory for CL? (C1)

**Question:** Should the round-1 deferral of checkpoints to RTL be reversed, making checkpoints mandatory in the CL model for `ROBSize > 64`?

**Context:** Round-1 explicitly deferred (CONTEXT.md Known Gap #17). ROB spec §7 already says "mandatory for `ROBSize > 64`." The gem5 ref spec §2.9 fully specifies checkpoints. ADR 0003 already resolved save/restore timing at CL level.

**Options:**
- (A) Reverse the deferral: checkpoints mandatory for `ROBSize > 64`, optional for `ROBSize ≤ 64`. Requires new ADR 0005. (Recommended — aligns with ROB spec §7 and gem5 ref spec.)
- (B) Keep the deferral: checkpoints remain "deferred to RTL," CL model uses pure-ROB-walk recovery only. (Contradicts ROB spec §7; leaves the CL spec family internally inconsistent.)
- (C) Make checkpoints mandatory for ALL ROB sizes (no fallback). (Simplest spec, but loses the backward-undo fallback and forces `prev_phys_reg` removal complications.)

**Recommendation:** (A). User must approve.

### Decision 2: Remove `prev_phys_reg` from ROB? (C4)

**Question:** Should `prev_phys_reg` be removed from the ROB entry format (replaced by 1-bit `allocated_new`), requiring Commit to derive the old mapping from `arch_map[arch]`?

**Options:**
- (A) Remove for `ROBSize > 64` (checkpoint path), retain for `ROBSize ≤ 64` (fallback path). Parameterizable. (Recommended — balances area saving with fallback correctness.)
- (B) Remove unconditionally; mandate checkpoints for all ROB sizes. (Forces Decision 1 option C.)
- (C) Retain `prev_phys_reg` unconditionally; do not add `allocated_new`. (Loses area saving; simplest.)

**Recommendation:** (A). User must approve.

### Decision 3: Accept `fe_branch_confidence_high` signal? (C3)

**Question:** Should the new Frontend→Rename `fe_branch_confidence_high[MaxThreads]` signal be added for confidence-gated checkpoint saves?

**Options:**
- (A) Add the signal; confidence gating is a sensible hardware optimization. (Recommended — downgraded to Major.)
- (B) Reject; use unconditional saves for conditional branches (matching gem5 ref spec §2.9).

**Recommendation:** (A), but (B) is acceptable if the user prefers spec minimalism.

### Decision 4: Phase 3 scoreboard ownership (M5)

**Question:** Should Phase 3 `scoreboard.setReg(newPhysReg)` stay with Rename (matching gem5 C++) or move to IEW (review's proposal)?

**Options:**
- (A) Retain with Rename (matches gem5 C++ `rename.cc:976`). (Recommended — `DynInst::setSquashed()` does NOT call `scoreboard.setReg`.)
- (B) Move to IEW (review's proposal). (Deviation from gem5; requires IEW to call `scoreboard.setReg` when processing squashed instructions.)

**Recommendation:** (A). Reject the review's M5 Phase 3 proposal; accept only the Phase 2 no-scoreboard portion.

---

## 6. Spec Change Inventory

Concrete section-by-section edits to `RenameMap_Block_Spec.md`:

### §1 Overview
- **Edit:** Remove "(optional, deferred to RTL)" from the "Checkpoint maps" bullet. Replace with: "Checkpoint maps — periodic snapshots of the speculative map taken at branch prediction points. REQUIRED for `ROBSize > 64` (see `ROB_Block_Spec.md` §7); optional for `ROBSize ≤ 64` where the pure-ROB-walk fallback (§4.6 fallback) is acceptable."
- **Edit:** Remove "Squash recovery is primarily ROB-walk based... checkpoint save/restore is an optional accelerator (deferred to RTL — see §4.8)." Replace with: "Squash recovery uses checkpoint-based forward replay when a valid checkpoint exists (§4.6); otherwise falls back to a pure-ROB-walk backward undo (§4.6 fallback)."

### §2.1 Rename ↔ RenameMap
- **Edit (m2):** Rephrase `rmap_can_rename_result` description: "True when for all renameable classes `c`, `fl_alloc_empty[c] == 0` (all classes have at least one free register)."
- **Edit (m3):** Add `rmap_arch_verify_fail[MaxThreads]` row (deferred-RTL diagnostic, RenameMap → Commit/ROB, registered).
- **Edit (m4):** Add note about implicit per-thread bank selection for rename/lookup in SMT.
- **Edit (M6):** Add note: "`rmap_rename_new_phys_reg` is an OUTPUT (RenameMap allocates internally via FreeList per the encapsulation hierarchy; matches gem5 C++ `rename_map.cc:91`)."

### §2.2 Commit ↔ RenameMap
- **Edit (m5, linked to C4):** If C4 accepted, add Commit → RenameMap arch_map read interface: `cmt_arch_map_read_req_valid`, `cmt_arch_map_read_arch_reg`, `cmt_arch_map_read_phys_reg` (combinational). If C4 rejected, remove "safe read port for Commit" claim from §3.2.

### §2.3 Checkpoint Save/Restore
- **Edit (C1):** Remove "*(optional, deferred to RTL)*" from the §2.3 header.
- **Edit (M4):** Add output signals: `rmap_ckpt_seqnum[NumCheckpoints]`, `rmap_ckpt_tid[NumCheckpoints]`, `rmap_ckpt_valid[NumCheckpoints]` (RenameMap → Rename, combinational, for CAM drive and verification).
- **Edit (m6):** Rename `rmap_ckpt_save_id` → `rmap_ckpt_save_done_id`, `rmap_ckpt_restore_id` → `rmap_ckpt_restore_done_id` (align with gem5 ref spec).
- **Edit (M3):** Add note: "Per ADR 0003, 1-cycle save/restore latency applies to BOTH RenameMap and FreeList, asserted together and completed together."

### §2.4 (new) Frontend → Rename
- **Edit (C3):** Add `fe_branch_confidence_high[MaxThreads]` (1 bit per thread, Frontend → Rename, combinational). Note: "Rename consumes this to gate conditional-branch checkpoint saves (§4.8). RenameMap does not directly consume it. Valid at the cycle the conditional branch enters Rename."

### §3.2 Architectural Map
- **Edit (m5):** Clarify the "safe read port for Commit" claim based on C4 decision.

### §3.3 Bypass Write Buffer
- **Edit (m7):** Add: "On reset, all per-class bypass buffer entries are invalidated (see §4.7)."

### §3.4 Checkpoint Storage
- **Edit (C1):** Remove "*(optional, deferred to RTL)*" from §3.4 header.
- **Edit (M2):** Remove "for traceability only" from the `ckpt_tid` note. Replace with: "`ckpt_tid[slot]` is ESSENTIAL for SMT correctness: the CAM lookup (§4.6 Phase 1) filters by `ckpt_tid[slot] == tid`. Slot IDs are globally unique; `ckpt_tid` is the only thread-ownership record."

### §4.6 Squash Recovery (MAJOR REWRITE)
- **Edit (C2, C6, M1, M5, M7, m1):** Replace §4.6 with two paths:

  **Primary path — Checkpoint-based forward replay (for `ROBSize > 64` or when a valid checkpoint matches):**
  - **Phase 1 — Checkpoint restore (1 cycle, atomic with FreeList):**
    1. CAM lookup: parallel comparison across all `NumCheckpoints` slots; find the largest `ckpt_seqNum` such that `ckpt_valid[slot] == 1 AND ckpt_tid[slot] == tid AND ckpt_seqNum[slot] <= SQ`. If no match, fall back to the no-checkpoint path below.
    2. Restore `spec_map` from `ckpt_map[slot]`. Restore FreeList state (head/tail/count) atomically.
    3. Invalidate bypass write buffer.
    4. Invalidate younger checkpoints: for all slots `m` where `ckpt_valid[m] == 1 AND ckpt_tid[m] == tid AND ckpt_seqNum[m] > ckpt_seqNum[slot]`, set `ckpt_valid[m] = 0`. (C6)
    5. Record `ckpt_seqNum` of the restored checkpoint for Phase 2 range.
  - **Phase 2 — Forward replay of surviving entries (OLDEST → YOUNGEST):**
    1. Walk ROB entries `e` where `ckpt_seqNum < e.seqNum <= SQ`, in program order (oldest → youngest).
    2. For each surviving entry, for each destination: `setEntry(arch, newPhysReg)` to spec_map.
    3. Direction matters: oldest → youngest ensures the youngest surviving rename wins per arch register.
    4. Squashed instructions (`seqNum > SQ`) are SKIPPED in Phase 2.
    5. NO FIP push, NO scoreboard interaction in Phase 2. (M5)
    6. Throttle to `N_squash = RmapSquashWidth × MaxDestRegs` setEntry writes per cycle; use the §7 skid buffer if `SquashWidth > RmapSquashWidth`. (M7)
  - **Phase 3 — Free collection + invalidation (any direction):**
    1. Walk ROB entries `e` where `e.seqNum > SQ` (squashed entries). Direction does NOT matter.
    2. For each squashed entry, for each destination: if `allocated_new == 1`, push `newPhysReg` to FIP via `cmt_fip_write_*`. If `allocated_new == 0` (pinned reuse), skip.
    3. Mark each squashed ROB entry `is_squashed = 1` (triggers IEW's `DynInst::setSquashed()` for pinned-counter restoration, per m1).
    4. Drive `scoreboard.setReg(newPhysReg)` for squashed entries where `allocated_new == 1` (required for fixed-mapping misc registers; matches gem5 `rename.cc:976`). (M5 — RETAIN Rename ownership, do NOT move to IEW.)

  **Fallback path — No-checkpoint backward undo (for `ROBSize ≤ 64` or no CAM match):**
  1. No checkpoint restore (Phase 1 is a no-op).
  2. Walk ROB entries `e` where `e.seqNum > SQ`, youngest → oldest (matching gem5 C++ `doSquash()` `rename.cc:942-943`).
  3. For each squashed entry, for each destination where `newPhysReg != prevPhysReg`: `setEntry(arch, prevPhysReg)` to undo the rename; push `newPhysReg` to FIP.
  4. Drive `scoreboard.setReg(newPhysReg)` for squashed entries (gem5 `rename.cc:976`).
  5. This path REQUIRES `prev_phys_reg` in the ROB entry (per C4 decision).

  **Note (m1):** Pinned-counter restoration (`incrNumPinnedWrites`, `incrNumPinnedWritesToComplete`) is owned by IEW via `DynInst::setSquashed()` (`dyn_inst.cc:339-341`), not by RenameMap. The forward-replay Phase 2 skips squashed instructions; Phase 3 marking triggers IEW's `setSquashed()`.

### §4.8 Checkpoint Save Triggers (REWRITE)
- **Edit (C1, C5, C3, M8, m8):** Remove "*(optional, deferred to RTL)*" from §4.8 header. Replace trigger list with:
  1. **Conditional branch** renamed — BUT skip save if `fe_branch_confidence_high[tid]` is asserted (high confidence = unlikely to mispredict). (C3)
  2. **Indirect branch** renamed — always save (no confidence gating).
  3. **Interval counter** reaches `SquashCheckpointInterval` — always save (overrides confidence; safety net).
  4. **Serialization point** — always save.
  - **Pre-rename capture (C5):** In all cases, capture state BEFORE the trigger's destination registers are renamed. Sequence: (1) detect trigger; (2) for conditional branches, check `fe_branch_confidence_high[tid]` — if high AND no interval/serialization trigger this cycle, skip save; (3) stall Rename → save (spec_map + FreeList atomic, per ADR 0003) → resume → rename trigger; (4) `ckpt_seqNum = trigger.seqNum`.
  - **Slot allocation (M8):** Circular next-free-slot policy; overflow overwrites oldest (lowest `ckpt_seqNum`).
  - **Overflow (m8):** `rmap_ckpt_overflow` pulses ONLY when an actual save finds no free slot; skipped saves do NOT trigger overflow.
  - **Implementation note (CONTEXT.md item 17):** In the current PyMTL3 CL model, RenameCL does not initiate checkpoint save/restore. [Update based on Decision 1: if checkpoints are mandated for `ROBSize > 64`, this gap must be closed in the CL model.]

### §5 Timing
- **Edit (M3):** Add note per ADR 0003 (1-cycle latency for BOTH RenameMap and FreeList).

### §7 Design Parameters
- **Edit (C1):** Remove "*(optional, deferred to RTL)*" from `NumCheckpoints` and `SquashCheckpointInterval` rows.
- **Edit (C4):** Add `allocated_new` flag to the ROB entry format description (cross-reference `ROB_Block_Spec.md`).

### §8 Correctness Constraints
- **Edit (C6):** Add constraint: "Checkpoint invalidation after restore: after restoring checkpoint N, all slots `m` with `ckpt_valid[m] == 1 AND ckpt_tid[m] == tid AND ckpt_seqNum[m] > N.ckpt_seqNum` must be invalidated (`ckpt_valid[m] = 0`)."
- **Edit (C2):** Add constraint: "Forward-replay direction: Phase 2 walks OLDEST → YOUNGEST to ensure the youngest surviving rename wins per arch register. Phase 3 direction is irrelevant (each entry is independent)."

### Cross-Block Action Items (not in RenameMap spec, but tracked here)
- **ROB spec:** Update entry format per C4 (remove `prev_phys_reg` for `ROBSize > 64`, add `allocated_new`, add/retain `is_squashed`). Update §3.6 recovery walk to support both forward replay (Phase 2) and backward undo (fallback).
- **Rename spec §3.9:** Update to mandate pre-rename capture; add `fe_branch_confidence_high` input; describe confidence gating; replace backward-undo-only language with the dual-path recovery.
- **Commit spec:** If C4 accepted, add arch_map read interface for Commit's free-at-commit path.
- **Frontend spec:** Define `fe_branch_confidence_high[MaxThreads]` output with timing semantics.
- **IEW spec:** Document that `DynInst::setSquashed()` handles pinned-counter restoration (`dyn_inst.cc:339-341`); scoreboard `setReg` stays with Rename (NOT IEW).
- **PhysRegFile spec:** Add pinned-write counter interfaces (incr/decr/set/read) for IEW consumption.

---

## 7. Answers to Specific Questions

### Q1: Is the "checkpoints MANDATORY for CL" position correct, or should it remain "deferred to RTL"?

**Answer:** The review's position is **correct for `ROBSize > 64`** and **should remain optional for `ROBSize ≤ 64`**. The round-1 deferral was a pragmatic scoping decision, but it created an internal inconsistency: `ROB_Block_Spec.md:582` already states checkpoints are "mandatory for `ROBSize > 64`." The RenameMap spec's "deferred to RTL" language contradicts its sibling spec. The CL model is a cycle-accurate hardware model intended for RTL derivation; a required hardware feature (per the ROB spec) should be specified at CL level. **Recommend reversing the deferral for `ROBSize > 64` via a new ADR 0005, with explicit user approval.** For `ROBSize ≤ 64`, the pure-ROB-walk fallback is functionally correct and checkpoints may remain optional.

### Q2: Is forward replay the right choice?

**Answer:** **YES, for checkpoint-based recovery.** The forward-replay algorithm (Phase 2 applies `newPhysReg` to surviving entries oldest→youngest) is the CORRECT recovery mechanism when a checkpoint is restored. The gem5 ref spec §2.9 Step 5 pseudocode (which applies `prevPhysReg` to surviving entries) is buggy — it undoes surviving renames instead of re-applying them, leaving the map at the checkpoint state rather than the squash-point state. The review correctly identifies this. However, the review's framing of "backward undo is obsolete" is imprecise: backward undo (applying `prevPhysReg` to SQUASHED entries, matching gem5 C++ `doSquash()`) is the correct algorithm for the NO-CHECKPOINT fallback path. The two algorithms apply to different paths and are both correct in their respective contexts.

### Q3: Where should checkpoint metadata live?

**Answer:** The review's proposal is correct and consistent with round-1 CONTEXT:
- **RenameMap** stores `ckpt_map[slot]` + `ckpt_seqNum[slot]` + `ckpt_tid[slot]` + `ckpt_valid[slot]` per slot (§3.4). RenameMap owns the map snapshot and the metadata for CAM lookup.
- **FreeList** stores `ckpt_head[c][slot]` + `ckpt_tail[c][slot]` + `ckpt_count[c][slot]` + `ckpt_valid[slot]` per slot (`FreeList_Block_Spec.md:120-123`). FreeList owns the free-pool snapshot.
- **ROB** needs `ckpt_seqNum` (broadcast by Rename after CAM lookup) to bound the Phase 2 forward-replay range `(ckpt_seqNum, SQ]`. The ROB does NOT store checkpoint metadata; it consumes the `ckpt_seqNum` from Rename to bound the walk.
- **Rename** orchestrates: drives `rmap_ckpt_save_valid` / `fl_ckpt_save_valid` (save), `rmap_ckpt_restore_valid` / `fl_ckpt_restore_valid` (restore), reads `rmap_ckpt_seqnum[]` / `rmap_ckpt_tid[]` / `rmap_ckpt_valid[]` to drive the CAM lookup, and drives the Phase 2/Phase 3 ROB walks.
- Slot IDs are **globally unique** across threads (no `[tid]` dimension); `ckpt_tid[slot]` is the thread-ownership record (essential for SMT CAM filtering, per M2).

This matches round-1 CONTEXT "Checkpoint Conventions": *"Each block owns its own checkpoint state... addressed by a common slot ID asserted atomically by Rename."*

---

*End of response. For issues requiring user input (§5), the user must decide before the spec edits in §6 can be finalized. The most significant decision is Decision 1 (checkpoints mandatory for CL), which reverses the round-1 deferral and requires a new ADR.*
