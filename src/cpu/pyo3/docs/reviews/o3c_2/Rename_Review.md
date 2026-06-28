# Rename Block CL Spec — Review (o3c_2)

> **Spec under review:** `block_spec_cl/Rename_Block_Spec.md`
> **References:**
> - gem5 reference spec: `block_spec_gem5/Rename_Block_Spec.md`
> - Upper-level spec: `block_spec_cl/O3_Control_Spec.md`
> - gem5 C++ source: `src/cpu/o3/rename.hh`, `src/cpu/o3/rename.cc`
> - Prior review: `reviews/o3c/Rename_Block_Spec_Review.md` and response `reviews/o3c_response/Rename_Block_Spec_Review_Response.md`

---

## Executive Summary

**FAIL — CRITICAL ISSUES.** The CL Rename spec cannot be implemented as written because checkpoints — now a REQUIRED mechanism for the CL model (the CL model MUST implement multiple checkpoints) — are critically underspecified, and the squash recovery mechanism described in the spec is the WRONG algorithm (backward undo walk via ROB-stored `prevPhysReg`).

The correct recovery model uses checkpoints + forward replay in three phases:

1. **Phase 1 — Checkpoint restore**: `spec_map = snapshot`, atomic with FreeList restore (same slot ID).
2. **Phase 2 — Forward replay of SURVIVING entries**: walk ROB entries where `ckpt_seqNum < seqNum <= SQ`, OLDEST→YOUNGEST. Apply `setEntry(arch, newPhysReg)` to `spec_map`. Uses `newPhysReg` ONLY.
3. **Phase 3 — Free collection of SQUASHED entries**: walk ROB entries where `seqNum > SQ` (direction doesn't matter). Push `newPhysReg` to FIP and mark scoreboard. Uses `newPhysReg` ONLY.

Squashed instructions are SKIPPED — their renames are never applied to the restored map. There is NO backward undo walk. There is NO `prevPhysReg` read from the ROB.

The current spec instead describes a backward-undo walk that (a) walks the ROB tail→squash point (youngest→oldest), (b) applies `setEntry(arch, prevPhysReg)` to undo renames, and (c) requires the ROB to store `prevPhysReg` per instruction. This is OBSOLETE and must be replaced.

The remaining issues fall into four categories:
1. **Three CRITICAL issues**: (a) Checkpoint mechanism is REQUIRED but underspecified — per-slot `ckpt_seqnum`/`ckpt_tid`/`ckpt_valid` tracking, CAM lookup algorithm, circular slot allocation, invalidation after restore, and SRAM port-width budget are all missing; (b) Recovery mechanism is the WRONG algorithm — backward undo walk must be replaced with the 3-phase forward replay; (c) Checkpoint save conditions are wrong — missing `fe_branch_confidence_high[tid]` gating and pre-rename capture timing, and the ROB walk interface is wrong (stores `prevPhysReg` but must store `newPhysReg` + 1-bit `allocated_new`).
2. **One MAJOR issue**: `rmap_bypass_stall` is listed in the interface but never checked in the rename loop pseudocode (M1, still valid).
3. **Several MINOR issues**: undefined `RmapSquashWidth`; `SerializeStall` exit FSM transition; IEW block signal path; `resumeSerialize` setting condition; `loadsInProgress`/`storesInProgress` increments; `wroteToTimeBuffer` assertion; etc.
4. **NEW interface requirement**: `fe_branch_confidence_high[MaxThreads]` (Frontend → Rename, 1 bit per thread) must be added as a new input for checkpoint save gating on high-confidence branches.

The CRITICAL issues block CL model implementation and must be resolved before any further work.

---

## 1. Coverage Analysis

### 1.1 Structural Hazards — Covered

ROB, IQ, LQ, and SQ capacity checks are all present:
- ROB/IQ: §3.2 lines 294–297 (`min_free = min(bc_free_rob_entries, bc_free_iq_entries)`)
- LQ/SQ: per-instruction checks at lines 303–304
- FreeList: pre-check (`rmap_can_rename_result`, line 290) and per-instruction `canRename(inst)` (line 307)
- Back-pressure from IEW: `bc_iew_block`/`bc_iew_unblock` listed in §1.9, `stalls.iew` cached state in §2.1

**Gap:** The `stalls.iew` path is declared but never referenced in the functional pseudocode (§3.2) or FSM transition table (§6.3). In gem5, `checkStall()` (`rename.cc:1283`) checks `stalls.iew` as the very first condition before any structural hazard test. The CL spec should show how this signal triggers the `Blocked` state (presumably in Phase 1 state transitions, not in the rename loop itself). [MINOR]

### 1.2 Serialization — Covered

- **SerializeBefore**: §3.2 lines 318–325 detect, enter `SerializeStall`, hold `serializeInst`. §3.6 describes exit conditions.
- **SerializeAfter/Store-Conditional**: §3.2 lines 330–331 set `serializeHandled = true` and let them pass; `bc_serialize_after_active` (Commit→IQ) replaces gem5's `serializeOnNextInst`.
- **WAW on fixed-mapping misc regs**: §3.5 `handleMiscRegWaW` with temp SerializeBefore tagging.
- `serializeOnNextInst` is correctly listed as eliminated in §2.1 line 237.

### 1.3 Intra-Bundle Dependencies — Covered

- §1.3 line 96 (intra-bundle note) describes the RenameMap bypass write buffer; §1.5 line 126 describes the Scoreboard same-cycle unset→query bypass. Both mechanisms are correctly identified as required.
- The bypass buffer hit priority (most-recent-wins) matches gem5 semantics.

### 1.4 Source Operand Bypass (Intra-Bundle) — Covered

The RenameMap bypass write buffer (§1.3, §1.5 note) and Scoreboard unset bypass together provide correct intra-bundle RAW resolution. The spec correctly notes that source lookups must see same-cycle destination renames as **not ready** (Scoreboard bypass returns not-ready when a same-cycle unset matches).

### 1.5 History Buffer — Covered (as eliminated) — BUT ROB FIELDS MUST CHANGE

§1.1 line 34 and §2.5 of the gem5 reference are respected: the hardware deviation replaces `historyBuffer` with ROB-carried fields. HOWEVER, the spec currently lists the ROB fields as `robii_flat_dest_reg`, `robii_phys_dest_reg`, `robii_prev_phys_reg`. The `robii_prev_phys_reg` field is OBSOLETE under the checkpoint + forward-replay model:

- **Commit** derives `prevPhysReg` from `arch_map[arch]` (read BEFORE the update), so it does not need to be carried in the ROB.
- **Forward replay** (Phase 2) uses `newPhysReg` only.
- **Free collection** (Phase 3) uses `newPhysReg` only.

The ROB must instead store:
- `robii_phys_dest_reg` (the `newPhysReg`)
- A 1-bit `robii_allocated_new` flag (whether the instruction allocated a new physical register — e.g., stores/branches may not)

The `robii_prev_phys_reg` field must be REMOVED from the spec. [CRITICAL — see §7 C2]

### 1.6 Drain and Interrupt Handling — Covered

- §3.11 documents Rename's drain-ready condition and notes it's owned by Commit.
- §3.12 notes interrupts are Commit-owned and reach Rename via normal squash path.

### 1.7 Checkpoint/Squash — CRITICAL GAPS (Checkpoint now REQUIRED)

The CL model MUST implement multiple checkpoints. The current spec's checkpoint coverage is critically insufficient:

- Squash recovery is described as a backward undo ROB walk (§3.8), which is the WRONG algorithm. Must be replaced with checkpoint restore + forward replay. [CRITICAL — see §7 C1, C2]
- Checkpoint save triggers are listed (§3.9 lines 483–487) but missing branch-confidence gating. [CRITICAL — see §7 C3]
- No mechanism for tracking per-slot `ckpt_seqnum`/`ckpt_tid`/`ckpt_valid` (needed for CAM lookup on squash). [CRITICAL — see §7 C1]
- No CAM lookup algorithm specified. [CRITICAL — see §7 C1]
- No checkpoint invalidation after restore (needed for nested mispredict recovery). [CRITICAL — see §7 C1]
- No slot allocation policy (circular next-free). [CRITICAL — see §7 C1]
- ADR 0003's 1-cycle "registered save" stall model is asserted without specifying the wide SRAM write-port requirement. [CRITICAL — see §7 C1]

The previous review treated checkpoints as a partially-covered optional feature with gaps; this is no longer the case — checkpoints are REQUIRED for CL and all gaps are CRITICAL.

---

## 2. Correctness Analysis

### 2.1 Source-Before-Destination Ordering — Correct

§3.4 (line 386) explicitly states sources are renamed before destinations, and the §3.2 loop calls `renameSrcRegs` before `renameDestRegs` (lines 333–334), matching `rename.cc:744–746`.

### 2.2 WAW/Serialize Handling Order — Correct

§3.2 calls `handleMiscRegWaW` before the `SerializeBefore` check (lines 314–325), gated on `!inst.isSerializeAfter` (line 314), matching `rename.cc:700–702`. Temp vs permanent SerializeBefore distinction (lines 320–322, not setting `serializeHandled` for temp) matches `rename.cc:717–722`.

### 2.3 Squash Queue-Clear Ordering — Correct

§3.8 steps 3–5 mark decode instructions squashed then clear `insts`/`skidBuffer` before initiating the ROB walk (matching `rename.cc:406–422`).

### 2.4 Walk Direction — OBSOLETE (Backward Undo) — MUST BE REPLACED WITH FORWARD REPLAY

The previous review marked §1.7 (line 165) "Correct" for specifying tail→squash-point (youngest→oldest) backward undo walk with the last-write-wins rationale. **THIS ASSESSMENT IS NOW OBSOLETE.** The backward undo walk is the WRONG recovery mechanism for the checkpoint-based CL model.

The correct recovery is forward replay in 3 phases:

- **Phase 1 — Checkpoint restore**: Find the nearest checkpoint via parallel CAM lookup (largest `ckpt_seqNum` where `ckpt_valid[slot]==1 AND ckpt_tid[slot]==tid AND ckpt_seqNum[slot]<=SQ`). Restore `spec_map` from snapshot, atomic with FreeList restore (same slot ID).

- **Phase 2 — Forward replay of SURVIVING entries**: Walk ROB entries where `ckpt_seqNum < seqNum <= SQ`, OLDEST→YOUNGEST. For each, apply `setEntry(arch, newPhysReg)` to `spec_map`. Uses `newPhysReg` ONLY — no `prevPhysReg` read from ROB. SQUASHED instructions (`seqNum > SQ`) are SKIPPED — their renames are never applied to the restored map.

- **Phase 3 — Free collection of SQUASHED entries**: Walk ROB entries where `seqNum > SQ` (direction doesn't matter). For each, push `newPhysReg` to FIP and mark scoreboard unset. Uses `newPhysReg` ONLY.

There is NO backward undo walk. There is NO `prevPhysReg` read from the ROB. The spec's §1.7 and §3.8 must be completely rewritten to describe forward replay. [CRITICAL — see §7 C2]

### 2.5 Partial Rename/Insert (No Rollback) — Correct

§3.2 line 355 explicitly states partial progress is retained and no mid-cycle rollback is performed, matching gem5 `rename.cc:625–770`. The `rob_insert_ack` SMT contention note (lines 342–346) correctly identifies per-slot ack as authoritative.

### 2.6 SerializeStall Exit and Instruction Re-queue — Minor Issue

In gem5 (`rename.cc:1418–1446`), `SerializeStall` **always** transitions to `Unblocking` (not directly to `Running`), then `unblock()` checks if `skidBuffer` is empty and either stays in `Unblocking` or goes to `Running`. The re-queue is to `skidBuffer.push_front()` if skidBuffer is non-empty, else `insts.push_front()`.

The CL spec §6.3 FSM table lists the exit state as "Running / Unblocking" and §3.6 step 5 says "re-queue the instruction at the front of the rename input" without specifying which queue. This is functionally equivalent (if skidBuffer is empty, Unblocking immediately transitions to Running via `unblock()`), but the spec should match gem5's explicit transition to Unblocking and specify the skidBuffer-first re-queue to match the C++ behavior. [MINOR]

### 2.7 `resumeSerialize` Setting Condition — Minor Issue

In gem5 `squash()` (`rename.cc:387–399`), `resumeSerialize` is set to `true` **only if** `serializeInst[tid]->seqNum <= squash_seq_num` (the serializing instruction is older than the squash point and survives). If the serializing instruction itself is squashed (seqNum > squash_seq_num), `resumeSerialize = false`, `serializeInst[tid] = NULL`, and unblock is signaled.

The CL spec §3.8 step 2 says "Save previous state into `resumeSerialize[tid]` / `resumeUnblocking[tid]`" without the seqNum survival check. The spec must state that `resumeSerialize` is only asserted when `serializeInst[tid]->seqNum <= squash_seq_num`; otherwise it is cleared and `serializeInst[tid]` is nulled. [MINOR]

### 2.8 Scoreboard `sq_sb_set_req` for Renameable Registers — Correct (Updated for Forward Replay)

Under forward replay, `sq_sb_set_req` is issued in **Phase 3** (free collection of squashed entries) for each squashed entry's `newPhysReg`. This matches the spec's existing unconditional set behavior (§3.8 lines 465–469, matching gem5 C++ `doSquash()` line 976 `scoreboard->setReg(hb_it->newPhysReg)` called unconditionally). The comment correctly notes this is harmless for renameable registers and required for non-serializing fixed-mapping registers. The spec must clarify this happens in Phase 3 of forward replay, not in a backward walk. The gem5 reference spec's recommendation to filter renameable regs is an area/power optimization, not a correctness issue.

### 2.9 FIP Abort on Superseding Squash — Correct

§3.8 line 478 correctly states that `freeingInProgress` entries are cleared **autonomously by Commit** on a superseding squash, resolving the prior review's MAJOR cross-block ownership issue. This matches the recommended Option B from the o3c response.

### 2.10 NOP Handling — Observation

NOPs are marked with both `rob_insert_set_can_commit = 1` and `rob_insert_set_executed = 1` (§3.7 line 435), and §1.1 field table notes they "bypass IQ" (line 41). However, the §3.2 rename loop does not show NOPs being excluded from IQ capacity accounting (`min_free = min(free_rob, free_iq)` applies to all instructions). If NOPs truly bypass the IQ (no IQ entry allocated), counting them against IQ free entries is a conservative overestimate that may cause premature blocking but is not a correctness bug. The spec should note this explicitly or show NOPs being excluded from IQ capacity checks. [MINOR, performance only]

### 2.11 `rmap_bypass_stall` Not Checked in Rename Loop — MAJOR

`rmap_bypass_stall` is defined in §1.3 (line 80) as "Asserted when the bypass write buffer cannot accept all pending writes; Rename holds the current rename bundle for one cycle." However, the rename loop pseudocode in §3.2 never checks this signal. Without this check, a saturated bypass write buffer would cause silent dropped writes or incorrect mappings. The rename loop must: (a) check `rmap_bypass_stall` before processing any instruction in a cycle, and (b) if asserted, hold the current bundle (do not pop queue, do not advance `toIEWIndex`, set `blockThisCycle = true`). [MAJOR]

### 2.12 IEW Block Signal Path Not Shown — MINOR

`bc_iew_block`/`bc_iew_unblock` are listed in §1.9 and `stalls[tid].iew` is declared in §2.1, but neither the rename loop nor the FSM transition table shows how an IEW block triggers the `Blocked` state. In gem5, `readStallSignals()` updates `stalls.iew` and `checkStall()` returns true (leading to `block(tid)`) immediately in `checkSignalsAndUpdate()`, before the rename loop runs. The CL spec should show this in Phase 1 (§3.1) or in the FSM table. [MINOR]

### 2.13 Checkpoint Save Conditions — NEW CRITICAL GAP (Branch Confidence Gating)

The spec's checkpoint save triggers (§3.9 lines 483–487) list branches, intervals, and serialization points, but do NOT implement branch-confidence gating. The correct save conditions are:

1. **Conditional branch** renamed — SKIP if `fe_branch_confidence_high[tid]` is asserted (high-confidence branch, no checkpoint needed).
2. **Indirect branch** renamed — ALWAYS save (regardless of confidence).
3. **Interval counter** reaches `SquashCheckpointInterval` — ALWAYS save (overrides confidence).
4. **Serialization point** — ALWAYS save.

The `fe_branch_confidence_high[tid]` signal (1 bit per thread, Frontend → Rename) is a NEW required interface input and must be added to the interface table. [CRITICAL — see §7 C3]

### 2.14 Checkpoint Save Timing — NEW CRITICAL GAP (Pre-Rename Capture)

The spec does not describe the save timing relative to the branch's own dest-reg rename. The correct sequence is:

1. Rename detects conditional branch in bundle.
2. Check `fe_branch_confidence_high[tid]` — if high, skip checkpoint (unless interval/serialization trigger fires).
3. If save needed: stall Rename → save checkpoint (atomic with FreeList, same slot ID) → resume → rename branch.
4. `ckpt_seqNum` = branch seqNum (state captured BEFORE the branch's dest regs are renamed).

The spec must describe this pre-rename capture semantics — the snapshot must reflect the architectural map state as it existed just before the branch's own destination renames were applied. [CRITICAL — see §7 C3]

### 2.15 Checkpoint Invalidation After Restore — NEW CRITICAL GAP

After restoring checkpoint N, all checkpoints with `ckpt_seqNum > N.seqNum` for the same thread MUST be invalidated. This supports nested mispredict recovery (LIFO ordering of checkpoint consumption) — younger checkpoints captured speculatively past the restore point are no longer valid. The spec does not describe this invalidation step. [CRITICAL — see §7 C1]

### 2.16 Checkpoint Nearest-Match CAM Lookup — NEW CRITICAL GAP

On squash, Rename must perform a parallel CAM search across all checkpoint slots to find the one with the largest `ckpt_seqNum` satisfying:
- `ckpt_valid[slot] == 1`
- `ckpt_tid[slot] == tid`
- `ckpt_seqNum[slot] <= SQ` (the squash seqNum)

This is a parallel comparison structure (priority encoder selecting the max among matching slots). The spec does not describe this CAM lookup. [CRITICAL — see §7 C1]

---

## 3. Consistency Analysis

### 3.1 Internal Consistency

- **Signal width definitions** (§1 lines 14–18): `N_squash = RmapSquashWidth × MaxDestRegs` uses `RmapSquashWidth`, which is **not defined** in §7 (Design Parameters). `SquashWidth` is defined (default 8), and `N_walk = SquashWidth × MaxDestRegs`. Since `rmap_set_req`, `sq_sb_set_req`, and `cmt_fip_write` all operate on the walked entries (at most `SquashWidth × MaxDestRegs` per cycle), `RmapSquashWidth` should equal `SquashWidth`. Either define `RmapSquashWidth = SquashWidth` in §7 or replace `RmapSquashWidth` with `SquashWidth` directly in §1. [MINOR]

- **Checkpoint signal naming**: §1.3 uses `rmap_ckpt_save_valid`, `rmap_ckpt_id`, `rmap_ckpt_save_done`, `rmap_ckpt_restore_valid`, `rmap_ckpt_restore_done`, `rmap_ckpt_restore_id`, `rmap_ckpt_overflow`. §3.9 references `fl_ckpt_save_valid`, `fl_ckpt_save_id`, `fl_ckpt_restore_valid`, `fl_ckpt_restore_id`, `fl_ckpt_restore_done` (per FreeList spec). The `rmap_ckpt_id` is described as "globally-unique slot ID" but FreeList's equivalent is `fl_ckpt_save_id`/`fl_ckpt_restore_id`. These should use the same naming convention for the ID field (either `*_ckpt_id` consistently or `*_ckpt_save_id`/`*_ckpt_restore_id`). [MINOR]

- **NEW — Checkpoint interface signals must be verified/added**. The following signals must all be present and consistently specified across the Rename interface table and the FreeList spec:
  - `rmap_ckpt_save_valid` + `fl_ckpt_save_valid` (asserted same cycle, same slot ID)
  - `rmap_ckpt_save_id` / `fl_ckpt_save_id`
  - `rmap_ckpt_save_done` / `fl_ckpt_save_done`
  - `rmap_ckpt_restore_valid` + `fl_ckpt_restore_valid`
  - `rmap_ckpt_restore_id` / `fl_ckpt_restore_id`
  - `rmap_ckpt_restore_done` / `fl_ckpt_restore_done`
  - `rmap_ckpt_overflow`
  - **NEW**: `fe_branch_confidence_high[MaxThreads]` (Frontend → Rename, 1 bit per thread) — for checkpoint save gating
  - **NEW — per-slot state arrays**: `ckpt_seqnum[NumCheckpoints]`, `ckpt_tid[NumCheckpoints]`, `ckpt_valid[NumCheckpoints]` — these are Rename-internal state, populated at save time and consumed by the CAM lookup at squash time

- **FSM transition table (§6.3)** "Running/Idle | Squash | Squashing" correctly covers both Running and Idle states entering Squashing. However, the table does not list the transition from `SerializeStall → Squashing` (which occurs when a squash arrives during SerializeStall), nor from `Blocked/Unblocking → Squashing`. §3.8 step 2 covers saving `resumeSerialize`/`resumeUnblocking` on squash, which implicitly handles these cases, but the FSM table should enumerate them for completeness. **NEW**: A checkpoint-save stall state (or stall-within-state behavior) must also be represented for the pre-rename capture flow described in §2.14. [MINOR]

- **`SerializeStall` exit condition in §6.3 FSM table** (line 637): lists only "`bc_rob_empty` true (with write-bypass); or `bc_rob_empty && instsInProgress==0` (non-bypass)". This correctly reflects the §3.6 text. No inconsistency.

### 3.2 Consistency with O3_Control_Spec.md

- **Squash recovery flow** (O3_Control §3.4): Stage 1 currently describes Rename walking ROB from squash point toward tail and performing `setEntry`, `setReg`, and FIP push using `prevPhysReg`-style undo. **THIS MUST BE UPDATED** to the forward-replay model: checkpoint restore (Phase 1) + forward replay of surviving entries (`ckpt_seqNum < seqNum <= SQ`, OLDEST→YOUNGEST, `setEntry(arch, newPhysReg)`) + free collection of squashed entries (`seqNum > SQ`, push `newPhysReg` to FIP). Stage 2–4 (ROB mark, Commit drain, silent retire) are Commit-owned per the parent spec.

- **Backward bus signals**: O3_Control §5.3 lists `squash`, `robSquashing`, `doneSeqNum`, `freeROBEntries`, `freeIQEntries`, `freeLQEntries`/`freeSQEntries`, `block`/`unblock`. The CL Rename §1.9 provides the detailed decomposition (`bc_rename_squash`, `bc_rename_squash_seqnum`, `bc_rename_rob_squashing`, `bc_free_rob_entries`, `bc_free_iq_entries`, `bc_free_lq_entries`, `bc_free_sq_entries`, `bc_rename_block`, `bc_rename_unblock`). These are consistent.

- **NEW — `fe_branch_confidence_high`**: This signal is not yet listed in O3_Control §5.x as a Frontend → Rename signal. The parent spec should enumerate it (or confirm it is purely a Frontend → Rename point-to-point signal not on the shared backward bus). This is a cross-spec consistency item.

- **Scoreboard interface**: O3_Control §5.1 refers to `rename_sb_req` collectively; CL Rename §1.5 correctly notes this mapping (line 114).

- **`bc_rename_serialize_stall`**: Marked optional in CL Rename §1.9 (line 208) and not listed in O3_Control §5.3 backward bus table. This is consistent with it being an optional optimization signal (as noted in the o3c response, CONTEXT.md item 22 confirms it's not produced in the CL model).

- **Checkpoint save atomicity**: O3_Control does not describe checkpoint save/restore in detail (it references the child specs), so there is no inconsistency at the parent level. However, ADR 0003 ("checkpoint-save-atomicity-via-rename-stall") referenced in §3.9 asserts a 1-cycle registered save with Rename stall. This deviates from the gem5 reference spec's multi-cycle background save model (gem5 ref §2.11 lines 1148–1156: "Checkpoint save is a background operation — Rename continues processing instructions while the save is in progress"). The CL spec should either: (a) note this as a deliberate deviation from the gem5 reference with justification AND specify the SRAM write-port width budget this implies (writing 448+ RenameMap entries + FreeList state in a single cycle), or (b) align with the gem5 reference multi-cycle model with `CkptSaveWidth`/`CkptRestoreWidth` parameters. [CRITICAL — see §7 C1]

---

## 4. Hardware-Friendliness

### 4.1 Pipeline Stages Are Clear

§4 decomposes the rename pipeline into:
- D→R registered (1 cycle)
- Rename Phase 1 (0.5 cycle): signal processing, state update, hazard pre-check
- Rename Phase 2 (0.5 cycle): rename loop, resource updates, ROB insert, IEW output
- R→IEW registered (1 cycle)

The half-cycle ROB insert boundary (§1.6, §4.1, §4.3) is correctly identified as the resolution for the Rename-write/Commit-read RAW hazard. Critical paths are identified (§4.3), including the dominant RenameMap lookup→Scoreboard query→src_ready path, with a recommendation to consider two-cycle pipelining for wide designs. This is good hardware-oriented guidance.

### 4.2 Interface Timing Is Well-Specified

§4.2 tabulates every interface with its timing (registered vs combinational, half-cycle). This is implementation-ready. **NEW**: The `fe_branch_confidence_high[tid]` signal timing (registered Frontend → Rename input, valid in Phase 1 when the bundle containing the conditional branch is presented) must be added to this table.

### 4.3 Queue Typing: `push_front` on Deque — Correctly Annotated

§2.1 types `insts[tid]`/`skidBuffer[tid]` as "deque (or circular FIFO with 1-entry head-bypass register)" with an explicit `push_front` support requirement. This resolves the prior review's software-ism concern. The 1-entry head-bypass register is a sound hardware implementation choice for deque semantics.

### 4.4 Bypass Write Buffer — Covered

The intra-bundle dependency handling (§1.3 note, §1.5 Scoreboard bypass) correctly identifies the CAM-based bypass requirement, matching gem5 reference §2.10. Critical path analysis for the CAM (§4.3) notes the bottleneck and suggests mitigations.

### 4.5 Shadow Counter Mode Is Parameterized

The `CombinationalOccupancyReadback` parameter (§7 line 684) cleanly selects between the default (combinational readback with write-bypass, shadow counters unused) and fallback (shadow counters + cached free entries). This is good hardware practice.

### 4.6 Activity Tracking During Squash — MINOR Gap

§2.2 defines `wroteToTimeBuffer` as "Activity flag (Rename produced output)" set when Rename writes to outputs. During squash recovery (`Squashing` state), Rename actively produces outputs (`rmap_set_req`, `cmt_fip_write`, `sq_sb_set_req` — now in Phase 3 of forward replay) but the spec does not state that `wroteToTimeBuffer` should be asserted during the walk. The gem5 reference §2.14 (lines 1388–1397) explicitly notes that squash recovery activity should assert the activity signal to prevent CPU descheduling. The CL spec should add a note that `wroteToTimeBuffer` is asserted whenever `renameStatus[tid] == Squashing` for any active thread. [MINOR]

### 4.7 SMT Thread Arbitration — MINOR Gap

§3.2 states "With SMT, a round-robin pointer selects among active threads each cycle" but §7 (Design Parameters) does not define a `RenameArbPolicy` parameter (e.g., RoundRobin vs PriorityOrder). The gem5 reference §2.16 discusses this and notes fairness considerations. For a CL model defaulting to `MaxThreads=1` this is irrelevant, but the parameter should be present for SMT configurability. [MINOR]

### 4.8 Checkpoint CAM — NEW CRITICAL HARDWARE REQUIREMENT

The nearest-match CAM lookup across `NumCheckpoints` slots (comparing `ckpt_seqNum[slot] <= SQ` and selecting the max) is a parallel comparison structure. The spec must call out:
- The CAM width (`NumCheckpoints` comparators, one per slot)
- The comparison predicate (`ckpt_valid[slot]==1 AND ckpt_tid[slot]==tid AND ckpt_seqNum[slot] <= SQ`)
- The max-selection (priority encoder on the matching slots, selecting the highest `ckpt_seqNum`)
- The invalidation logic (clear `ckpt_valid` for all slots with `ckpt_seqNum > N.seqNum` and `ckpt_tid == tid`, after restoring checkpoint N)

This is a hardware-critical structure that must be specified. [CRITICAL — see §7 C1]

---

## 5. Conciseness

### 5.1 Legacy Functions Correctly Omitted

- `stalls[tid].commit`: correctly omitted (gem5 dead code per `rename.hh:421`).
- `serializeOnNextInst`: correctly eliminated by `bc_serialize_after_active`, with traceability note in §2.1.
- `removeFromHistory()`: replaced by Commit-owned ROB reading per the HW deviation, with traceability note.
- `rename_to_commit` forward path: eliminated by Rename-driven ROB insertion.
- `historyBuffer`: eliminated in favor of ROB-carried fields, with traceability note in §1.1.
- **NEW — `robii_prev_phys_reg`**: should now be listed as correctly omitted. Under forward replay + checkpoint restore, the ROB no longer carries `prevPhysReg`. Commit derives it from `arch_map[arch]` (read-before-update), and replay/free use `newPhysReg` only.
- `StartSquash` FSM state: correctly omitted (unused in gem5 per `rename.cc:74`).

### 5.2 No Change History or Unnecessary Commentary

The spec is lean and focused on CL implementation requirements. Rationales are provided for load-bearing deviations (half-cycle boundary, FIP ownership, `bc_serialize_after_active`, history buffer elimination) without verbose review history or gem5-comparison tangents. The "Implementation gap" notes (CONTEXT.md items 3, 13, 17) are appropriately terse and point to the CONTEXT document for detail.

### 5.3 Statistics Are Omitted — Acceptable

Stats infrastructure (`RenameStats` in `rename.hh:486–539`, `incrFullStat`, `FullSource` enum) is entirely omitted from the CL spec. This is appropriate for a CL model that does not need performance counters. The `FullSource` enum/pathology tracking is not load-bearing for functional correctness.

### 5.4 Extraneous Detail — Minimal

The spec does not include gem5-specific mechanisms like `TimeBuffer` wire offsets, probe points (`ppRename`, `ppSquashInRename`), or debug/dump functions. These are simulator artifacts, not hardware state. Good conciseness.

---

## 6. Checkpoint/Squash Interaction

### 6.1 Checkpoint Creation by Rename — CRITICAL (Underspecified + Wrong Save Conditions)

§3.9 states checkpoint save triggers (branches, intervals, serialization points) and per ADR 0003 uses a "registered save" where "Rename is stalled during the registered save (Rename does not process new instructions for this thread until `rmap_ckpt_save_done`/`fl_ckpt_save_done` is asserted next cycle)." This describes a **1-cycle stall** for save. **THREE CRITICAL PROBLEMS**:

1. **Missing branch-confidence gating**: Save on conditional branch must be SKIPPED when `fe_branch_confidence_high[tid]` is asserted. The spec lists unconditional branch save. The correct conditions are: conditional branch (skip if confidence high), indirect branch (always), interval (always, overrides confidence), serialization (always). [CRITICAL — see §7 C3]

2. **Save timing not specified (pre-rename capture)**: Must be pre-rename capture — stall Rename, save (atomic with FreeList, same slot ID), resume, THEN rename the branch. `ckpt_seqNum` = branch seqNum, with state captured BEFORE the branch's dest regs are renamed. The spec does not describe this ordering. [CRITICAL — see §7 C3]

3. **SRAM port-width budget not specified**: A 1-cycle checkpoint save requires writing the entire RenameMap speculative state (448+ entries for `NumRegClasses_renameable=7 × NumArchRegs=64`, ~4 Kbits) plus FreeList state in a single cycle. This implies very wide checkpoint SRAM write ports. The spec must either call out this port-width budget explicitly or adopt a multi-cycle background save model with `CkptSaveWidth`/`CkptRestoreWidth` parameters. [CRITICAL — see §7 C1]

### 6.2 Checkpoint Selection on Restore — CRITICAL (Underspecified)

§3.9 says: "On squash, if a checkpoint with `ckpt_seqNum <= squash_seq_num` exists, assert `rmap_ckpt_restore_valid`/`fl_ckpt_restore_valid`, stall until done, then perform a gap walk."

**Missing pieces** (all CRITICAL):
1. **Per-slot tracking**: Rename must maintain `ckpt_seqnum[NumCheckpoints]`, `ckpt_tid[NumCheckpoints]`, `ckpt_valid[NumCheckpoints]` arrays, populated at save time. The spec defines none of these.
2. **CAM lookup algorithm**: On squash, perform parallel CAM search: find slot with largest `ckpt_seqNum` where `ckpt_valid[slot]==1 AND ckpt_tid[slot]==tid AND ckpt_seqNum[slot]<=SQ`. Not stated. (See §2.16, §4.8.)
3. **Slot allocation policy**: Circular next-free slot allocation. Not stated.
4. **Invalidation after restore**: After restoring checkpoint N, invalidate all checkpoints with `ckpt_seqNum > N.seqNum` for the same thread (LIFO for nested mispredict recovery). Not stated. (See §2.15.)
5. **Checkpoint overflow/eviction**: `rmap_ckpt_overflow` is defined as "One-cycle pulse when checkpoint save overwrites oldest slot" but no mechanism for tracking valid slots or eviction is described. The gem5 reference §2.11 describes a circular buffer slot management policy.

### 6.3 Gap Walk After Checkpoint Restore — OBSOLETE DESCRIPTION (Now Phase 2 Forward Replay)

§3.9 describes a "gap walk" from checkpoint seqNum to squash_seqNum. Under the new forward-replay model, this gap walk is actually **Phase 2** of the recovery:
- Walk SURVIVING entries (`ckpt_seqNum < seqNum <= SQ`), OLDEST→YOUNGEST
- Apply `setEntry(arch, newPhysReg)` to `spec_map`
- Uses `newPhysReg` ONLY (not `prevPhysReg`)
- SQUASHED instructions (`seqNum > SQ`) are SKIPPED — their renames are never applied

The spec must describe this as forward replay of surviving entries, not as a backward undo walk. [CRITICAL — see §7 C2]

### 6.4 FreeList Checkpoint Correctness

The CL spec's FreeList checkpoint interface inherits from FreeList spec §2.4. The gem5 reference §2.11 (lines 1021–1056) explicitly mandates head/tail/count snapshots (not just head pointer) for FreeList checkpoint correctness. The CL spec does not repeat this requirement but references the FreeList spec; assuming FreeList spec §2.4/§2.11.1 correctly specifies head/tail/count, this is adequate (no redundancy needed in the Rename spec). **NEW**: The FreeList restore must be ATOMIC with the RenameMap restore (same slot ID, same cycle), as the spec_map and FreeList together form the recoverable rename state. Let us assume the FreeList spec covers this (no cross-spec gap here as long as FreeList spec is correct).

### 6.5 ROB Walk Interaction with FIP Back-Pressure — Updated (Phase 3 Free Collection)

§1.8 `cmt_fip_full` stalls the walk when the FIP buffer is full. Under forward replay, this back-pressure now applies to **Phase 3** (free collection of squashed entries, `seqNum > SQ`), which pushes `newPhysReg` to FIP. The FIP buffer depth default in §7 is `2 × SquashWidth × MaxDestRegs` (line 685), matching the streaming design. `FreeInProgressDrainWidth` (line 686) provides the minimum drain bandwidth guarantee. The back-pressure (walk stalls on FIFO full) matches the gem5 reference §3.6. Consistent. Note: Phase 2 (forward replay of survivors) does NOT push to FIP — it only updates `spec_map` — so FIP back-pressure applies only to Phase 3.

### 6.6 Scoreboard Restore During Squash — Updated for Forward Replay

Under forward replay, `sq_sb_set_req` is issued in **Phase 3** (free collection of squashed entries) for each squashed entry's `newPhysReg`. This matches the spec's existing unconditional set behavior (§3.8 lines 465–469, matching gem5 `doSquash()` line 976). The comment correctly explains this is required for fixed-mapping registers and harmless for renameable ones. The spec must clarify the scoreboard set happens in Phase 3 of forward replay (free collection), not in a backward undo walk. Note: Phase 2 (forward replay of survivors) does NOT unset scoreboard — surviving instructions' producers are still in flight; only Phase 3 (squashed entries) frees registers and unsets scoreboard.

### 6.7 RenameMap Bypass Buffer Flush on Walk Abort

§3.8 line 478 states the RenameMap bypass write buffer "self-flushes every cycle after the SRAM write takes effect — see RenameMap spec §3.3 — so on abort the buffer is empty by the next cycle without explicit action." This correctly relies on the RenameMap spec's defined behavior. The speculative write buffer alternative is noted.

---

## 7. Issues Found

### Critical Issues

| # | Issue | Location | Description |
|---|-------|----------|-------------|
| C1 | **Checkpoint mechanism critically underspecified (now REQUIRED)** | §3.9, §1.3 | Checkpoints are REQUIRED for the CL model (the CL model MUST implement multiple checkpoints). The spec omits: (a) per-slot `ckpt_seqnum[NumCheckpoints]`/`ckpt_tid[NumCheckpoints]`/`ckpt_valid[NumCheckpoints]` tracking arrays; (b) CAM lookup algorithm (parallel search for largest `ckpt_seqNum <= SQ` with `valid AND tid_match`); (c) circular next-free slot allocation policy; (d) invalidation of younger checkpoints after restore (clear `valid` for all slots with `ckpt_seqNum > N.seqNum` and `ckpt_tid == tid` — LIFO for nested mispredict recovery); (e) SRAM port-width budget for 1-cycle atomic save (448+ RenameMap entries + FreeList state) OR adoption of multi-cycle model with `CkptSaveWidth`/`CkptRestoreWidth`. All five sub-items must be specified. This supersedes the previous review's M2 (which treated checkpoints as a Major issue with gaps) — checkpoints are now required, so the gaps are Critical. |
| C2 | **Recovery mechanism is WRONG (backward undo must become forward replay)** | §1.7, §3.8 | The spec describes a backward undo ROB walk (tail→squash point, youngest→oldest) applying `setEntry(arch, prevPhysReg)` to undo renames. This is OBSOLETE. Must be replaced with 3-phase forward replay: (1) **Phase 1 — Checkpoint restore**: `spec_map = snapshot`, atomic with FreeList restore (same slot ID); (2) **Phase 2 — Forward replay of SURVIVING entries** (`ckpt_seqNum < seqNum <= SQ`, OLDEST→YOUNGEST, apply `setEntry(arch, newPhysReg)`, uses `newPhysReg` ONLY); (3) **Phase 3 — Free collection of SQUASHED entries** (`seqNum > SQ`, push `newPhysReg` to FIP, mark scoreboard, direction doesn't matter). Squashed instructions are SKIPPED in Phase 2 — their renames are never applied. No `prevPhysReg` needed from ROB. The previous review's §2.4 "Correct" assessment of the backward walk direction is now retracted — that walk direction is the wrong algorithm. |
| C3 | **Checkpoint save conditions missing branch-confidence gating + pre-rename timing** | §3.9 | Save conditions must be: (1) conditional branch renamed — SKIP if `fe_branch_confidence_high[tid]` is asserted; (2) indirect branch — always save; (3) interval counter reaches `SquashCheckpointInterval` — always save (overrides confidence); (4) serialization point — always save. Save timing must be pre-rename capture: stall Rename → save (atomic with FreeList, same slot ID) → resume → rename branch; `ckpt_seqNum` = branch seqNum with state captured BEFORE the branch's dest regs are renamed. The `fe_branch_confidence_high[MaxThreads]` signal (Frontend → Rename, 1 bit per thread) is a NEW required interface input that must be added to the interface table. Additionally, the ROB walk interface must be updated: REMOVE `robii_prev_phys_reg`; ADD 1-bit `robii_allocated_new` flag alongside `robii_phys_dest_reg` (the `newPhysReg`), since Commit derives prevPhysReg from `arch_map[arch]` (read-before-update) and replay/free use `newPhysReg` only. |

### Major Issues

| # | Issue | Location | Description |
|---|-------|----------|-------------|
| M1 | **`rmap_bypass_stall` not checked in rename loop** | §1.3 (signal defined), §3.2 (loop omits check) | The bypass-write-buffer full signal is declared as a consumed input but never tested in the control flow. If the bypass buffer saturates (e.g., narrower buffer than `MaxWidth × MaxDestRegs`), pending writes could be dropped or mis-ordered. Must add a pre-loop or in-loop check that holds the bundle when `rmap_bypass_stall` is asserted. (This issue is retained from the previous review — bypass buffer stall checking is still needed and is independent of the checkpoint/recovery changes.) |

### Minor Issues

| # | Issue | Location | Description |
|---|-------|----------|-------------|
| m1 | **`RmapSquashWidth` undefined parameter** | §1 line 16, §7 | `N_squash = RmapSquashWidth × MaxDestRegs` references `RmapSquashWidth` which is not defined in §7. It should be defined as equal to `SquashWidth`, or replaced by `SquashWidth` directly. |
| m2 | **IEW block (`stalls.iew`) not shown in control flow** | §1.9 (signal listed), §2.1 (state listed), §3.2/§6.3 (not checked) | `bc_iew_block` is consumed and cached but never tested in the rename loop or FSM transitions. Should be checked in Phase 1 state transitions to enter `Blocked`, matching gem5 `checkStall()` at `rename.cc:1283`. |
| m3 | **`resumeSerialize` setting condition missing seqNum check** | §3.8 step 2 | Must state that `resumeSerialize` is only set when `serializeInst[tid]->seqNum <= squash_seq_num` (instruction survives the squash); otherwise it is cleared and `serializeInst` nulled, matching `rename.cc:387–399`. |
| m4 | **`SerializeStall` exit state should always be `Unblocking`** | §6.3 FSM table, §3.6 | Matches gem5 `rename.cc:1425` which unconditionally sets `renameStatus[tid] = Unblocking` (then `unblock()` transitions to `Running` if skid is empty). Direct `SerializeStall → Running` transition is not in the C++ model. |
| m5 | **`loadsInProgress`/`storesInProgress` increments not in pseudocode** | §3.2 | The note at line 357 mentions `instsInProgress` increment but not the LSQ counter increments. gem5 increments `storesInProgress` for stores/atomics and `loadsInProgress` for loads at `rename.cc:748–752`. Pseudocode should show these increments (conditional on `CombinationalOccupancyReadback == false`). |
| m6 | **`wroteToTimeBuffer` not asserted during squash walk** | §2.2, §3.8 | The activity flag should be asserted when `renameStatus[tid] == Squashing` for any active thread, per gem5 reference §2.14. |
| m7 | **NOP IQ-bypass interaction with capacity check** | §3.2 line 294, §3.7 | NOPs bypass IQ insertion (per line 41 and §3.7) but are counted against IQ free entries in `min_free` calculation. This causes conservative (premature) blocking but is not a correctness bug. Should either explicitly note that NOPs don't consume IQ entries (and adjust `min_free`) or document the conservative behavior. |
| m8 | **FSM table missing transitions to Squashing from Blocked/Unblocking/SerializeStall** | §6.3 | The table lists `Running/Idle → Squashing` but not the other states' squash transitions. §3.8 prose covers the behavior, but the FSM table should enumerate all entry arcs to `Squashing`. **NEW**: Also enumerate the checkpoint-save stall behavior (pre-rename capture stall, see §2.14). |
| m9 | **Checkpoint signal naming inconsistency + `fe_branch_confidence_high` not in interface table** | §1.3, §3.9, §1.9 | `rmap_ckpt_id` vs FreeList's `fl_ckpt_save_id`/`fl_ckpt_restore_id` — should use consistent naming. **NEW**: `fe_branch_confidence_high[MaxThreads]` (Frontend → Rename) must be added to the interface table as a new input. |
| m10 | **SMT thread arbitration policy parameter missing** | §3.2, §7 | Round-robin arbitration is described but no `RenameArbPolicy` parameter exists in §7. |
| m11 | **SerializeInst re-queue queue selection not specified** | §3.6 step 5 | Should specify skidBuffer-first insertion (match `rename.cc:1435–1438`). |
| m12 | **`Running → Idle` transition not in FSM table** | §6.2 (mentioned), §6.3 (absent) | The implicit "no work → Idle" transition is described in §6.2 but not enumerated in §6.3. |

---

## 8. Recommendations

### Before CL Model Completion (BLOCKING)

1. **[C1]** Fully specify the checkpoint mechanism (REQUIRED for CL):
   - Add per-slot state arrays: `ckpt_seqnum[NumCheckpoints]`, `ckpt_tid[NumCheckpoints]`, `ckpt_valid[NumCheckpoints]`.
   - Specify CAM lookup: on squash, parallel search for slot with largest `ckpt_seqNum` where `ckpt_valid[slot]==1 AND ckpt_tid[slot]==tid AND ckpt_seqNum[slot]<=SQ`.
   - Specify circular next-free slot allocation policy.
   - Specify invalidation after restore: clear `ckpt_valid` for all slots with `ckpt_seqNum > N.seqNum` and `ckpt_tid == tid` (LIFO for nested mispredict recovery).
   - Specify SRAM port-width budget for 1-cycle atomic save (448+ RenameMap entries + FreeList state), OR adopt multi-cycle model with `CkptSaveWidth`/`CkptRestoreWidth` parameters.

2. **[C2]** Replace the backward undo walk (§1.7, §3.8) with 3-phase forward replay:
   - **Phase 1**: Checkpoint restore (atomic with FreeList, same slot ID).
   - **Phase 2**: Forward replay of surviving entries (`ckpt_seqNum < seqNum <= SQ`, OLDEST→YOUNGEST, `setEntry(arch, newPhysReg)`). Squashed instructions SKIPPED.
   - **Phase 3**: Free collection of squashed entries (`seqNum > SQ`, push `newPhysReg` to FIP, mark scoreboard unset).
   - No `prevPhysReg` read from ROB. Update §3.8 pseudocode, §1.7 walk-direction text, and O3_Control §3.4 squash recovery flow.

3. **[C3]** Specify checkpoint save conditions with branch-confidence gating + pre-rename timing:
   - Add `fe_branch_confidence_high[MaxThreads]` (Frontend → Rename, 1 bit per thread) to the interface table (§1.9 or appropriate interface section) and to §4.2 timing table.
   - Save conditions: conditional branch (skip if `fe_branch_confidence_high[tid]` asserted), indirect branch (always), interval counter reaches `SquashCheckpointInterval` (always, overrides confidence), serialization point (always).
   - Save timing: pre-rename capture — stall Rename → save (atomic with FreeList, same slot ID) → resume → rename branch; `ckpt_seqNum` = branch seqNum, state captured BEFORE branch's dest regs renamed.

4. **[C2 — ROB fields]** Remove `robii_prev_phys_reg` from the ROB field table (§1.1). Add a 1-bit `robii_allocated_new` flag alongside `robii_phys_dest_reg` (the `newPhysReg`). Document that Commit derives prevPhysReg from `arch_map[arch]` (read-before-update), and that forward replay (Phase 2) and free collection (Phase 3) use `newPhysReg` only.

5. **[M1]** Add `rmap_bypass_stall` check to the §3.2 rename loop: before processing any instruction, if `rmap_bypass_stall` is asserted, set `blockThisCycle = true` and break (holding the current bundle for one cycle). This requires coordination with the RenameMap spec to confirm the stall semantics (1-cycle hold, no partial bundle commit).

6. **[m2]** Add IEW block handling to §3.1 Phase 1 (state transitions): if `stalls[tid].iew` is asserted, enter `Blocked` and assert `bc_rename_block[tid]`.

7. **[m3, m4, m11]** Align SerializeStall exit and resumeSerialize with gem5 C++: go to `Unblocking` (not Running directly); set `resumeSerialize` only on serializeInst survival (`seqNum <= squash_seq_num`); push serializeInst to skidBuffer if non-empty else insts.

8. **[m1]** Define `RmapSquashWidth = SquashWidth` in §7 or substitute `SquashWidth` for `RmapSquashWidth` in §1.

9. **[m5]** Add `loadsInProgress`/`storesInProgress` increments to the §3.2 pseudocode (conditional on bypass mode).

### Before RTL

10. **[m6, m7, m8, m10, m12]** Address the minor completeness gaps: squash activity assertion, NOP-IQ capacity reconciliation, FSM table completeness (including checkpoint-save stall arcs), arbitration parameter, Running→Idle transition.

11. **[m9]** Reconcile checkpoint signal naming across Rename and FreeList specs for consistency. Add `fe_branch_confidence_high[MaxThreads]` to the Rename interface table.

### Positive Observations

- The spec is well-structured, with clear interface tables, phase ordering, FSM, and data-flow diagrams.
- The half-cycle ROB boundary is correctly specified and motivated.
- The `bc_serialize_after_active` deviation from gem5 is clean and well-justified.
- The per-thread `resumeSerialize`/`resumeUnblocking` promotion (fixing gem5's SMT bug) is correctly implemented.
- The shift of `freeingInProgress` ownership to Commit and the autonomous-clear-on-superseding-squash design resolves the prior review's cross-block issue cleanly.
- The `CombinationalOccupancyReadback` parameter cleanly separates the default hardware-friendly mode from the fallback shadow-counter mode.
- Conciseness is excellent — no legacy/dead code, no simulator artifacts, appropriate implementation-gap notes.
- The FIP-abort ownership resolution (Commit autonomously clears on superseding squash) is correct and carries over cleanly to Phase 3 of forward replay.
