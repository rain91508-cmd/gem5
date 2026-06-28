# ROB CL Block Spec — Round 2 Review Response

**Review under response:** `docs/reviews/o3c_2/ROB_Review.md`
**Spec under review:** `docs/block_spec_cl/ROB_Block_Spec.md`
**Response date:** 2026-06-28
**Validator:** Sub-agent (independent validation against gem5 C++ / sibling CL specs / established ADRs)

---

## 1. Executive Summary

**Overall verdict: ACCEPT WITH MODIFICATION on all CRITICAL/MAJOR issues, plus a recorded architectural reversal that the user must explicitly approve.**

The Round 2 review is technically strong. Every issue was checked against `rob.hh`/`rob.cc`, `rename.cc:934-988`, the gem5 reference spec, the round-1 ADRs (`adr/0001`–`0004`), `CONTEXT.md`, and the sibling Round 2 responses (Rename, RenameMap, FreeList). The review's central thesis — that the CL model must implement multiple rename-map checkpoints and use forward replay for recovery — is **mathematically correct** and **more hardware-friendly than backward undo** when checkpoints exist, but it **directly reverses** the round-1 decision recorded in `CONTEXT.md` Known Gap #17 (*"Checkpoint save trigger conditions: Deferred to RTL — CL model does not initiate checkpoints"*). This reversal is not a spec bug-fix; it is a new architectural decision.

### Key cross-block conflicts and recommended resolutions

| # | Conflict | Recommendation |
|---|----------|----------------|
| X1 | Forward replay (review) vs backward undo (current ROB §3.6, O3_Control §3.4, gem5 C++ `rename.cc:933-988`) | **ACCEPT forward replay for the checkpoint path; RETAIN backward undo as the no-checkpoint fallback.** gem5 C++ `Rename::doSquash()` walks the `historyBuffer` youngest→oldest applying `setEntry(arch, prevPhysReg)` for `instSeqNum > squashed_seq_num` and pushes `newPhysReg` to `freeingInProgress`. This is **correct** for the no-checkpoint case (the map currently has squashed renames applied; undoing them restores the SQ state). It is **incorrect** only when combined with checkpoint restore (because the map no longer has the squashed renames applied — they were overwritten by the snapshot). The review's blanket framing of "backward undo is obsolete" is imprecise; the precise statement is "backward undo is incompatible with checkpoint restore." |
| X2 | Checkpoints MANDATORY for CL (review) vs deferred to RTL (round-1 CONTEXT #17) | **ACCEPT WITH MODIFICATION, contingent on user approval via ADR 0005.** Mandate checkpoints for `ROBSize > 64` (already implied by ROB §7 `SquashCheckpointInterval` parameter and gem5 ref §2.10); permit the no-checkpoint backward-undo fallback for `ROBSize ≤ 64`. This supersedes round-1's blanket deferral. The sibling responses are split: RenameMap and Rename responses accept the reversal; FreeList response recommends keeping round-1. The user must decide (Decision D1). |
| X3 | `prev_phys_reg` removal (review C3) vs current ROB entry format (§2.2) | **ACCEPT WITH MODIFICATION.** Removing `prev_phys_reg[MaxDestRegs]` from the ROB entry saves `PhysRegIdWidth × MaxDestRegs × ROBSize` bits per thread — a real hardware win. But it requires Commit to derive `prevPhysReg` from `arch_map[arch]` (read before `setEntry`), which is already the natural commit-time sequence. Coordinated edits required across ROB, Commit, Rename, RenameMap. The `allocated_new` flag (1 bit/dest) is the correct replacement for the free-collection skip logic. |
| X4 | Two simultaneous walks (review C5) vs single walk (current §3.6) | **ACCEPT WITH MODIFICATION.** The disjoint-regions property is correct (Phase 2 touches `seqNum ≤ SQ`, Phase 3 touches `seqNum > SQ`). Whether the walks are simultaneous or sequential is a port-budget decision — **default to sequential for the CL model** (simpler FSM, single read port), note that RTL may parallelize if 2R port budget allows. |
| X5 | `fe_branch_confidence_high` polarity (review M5) vs gem5 ref `SkipLowConfidence` | **ACCEPT the review's polarity** (skip save when confidence HIGH). Inverse of gem5 ref `SkipLowConfidence` (skip save when confidence LOW), but more sensible for limited checkpoint slots: spend slots on branches likely to mispredict. Document as a conscious deviation. Confirmed consistent with the Rename response (X3). |
| X6 | Checkpoint metadata ownership (review C6) | **ROB stores only `ckpt_seqNum[tid]` (or per-slot) to bound the forward replay range.** RenameMap owns `ckpt_map`/`ckpt_seqNum`/`ckpt_tid`/`ckpt_valid` per ADR round-1; FreeList owns `ckpt_head/tail/count`. The ROB does NOT own rename-map snapshots. |

### Mandatory vs deferred — the central architectural decision

The Round 2 review's position that "checkpoints are MANDATORY for CL" **reverses** round-1 (`CONTEXT.md` Known Gap #17). Per the user's task description this response accepts the reversal, but flags that:
- `CONTEXT.md` Known Gap #17 must be updated (no longer "deferred"; becomes "spec correct, impl must add checkpoint initiation").
- `RenameMap_Block_Spec.md` §4.8 and `Rename_Block_Spec.md` §3.9 must remove "optional, deferred to RTL" labels (confirmed by RenameMap/Rename responses).
- A new ADR (0005) should record the reversal and the forward-replay decision, since both are hard-to-reverse and supersede round-1.
- The existing internal contradiction (`ROB_Block_Spec.md:582` already says "rename-map checkpointing is mandatory for `ROBSize > 64`") confirms the CL spec family was already leaning toward the mandate — the round-2 review is enforcing consistency, not inventing a new position.

### Forward replay vs backward undo — is forward replay the right choice?

**Under the checkpoint mandate: yes.** Rationale:
- gem5's backward undo walks squashed entries (up to `ROBSize = 256` entries); forward replay walks survivors (bounded by `SquashCheckpointInterval = 32`). For a branch mispredict near the ROB tail, forward replay is ~8× cheaper.
- Forward replay uses `newPhysReg` only, allowing removal of `prev_phys_reg` from the ROB entry (saves `PhysRegIdWidth × MaxDestRegs × ROBSize` bits per thread).
- Commit can derive `prevPhysReg` from `arch_map[arch]` read-before-`setEntry`, which is already the natural commit-time sequence.

**Without checkpoints: backward undo is correct** (matches gem5 C++ `Rename::doSquash()`). The review's framing of "backward undo is OBSOLETE" should be softened to "backward undo is incompatible with checkpoint restore; forward replay is required for the checkpoint path."

### Where should checkpoint metadata live?

**ROB stores `ckpt_seqNum[tid]` (the seqNum bounding the forward replay range).** The ROB does NOT own rename-map snapshots — those live in RenameMap per round-1 ADR ("Each block owns its own checkpoint state — FreeList stores `ckpt_head/tail/count`; RenameMap stores `ckpt_map` + `ckpt_seqNum` + `ckpt_tid` + `ckpt_valid`"). The ROB needs only the seqNum boundary to know where Phase 2 (forward replay) starts; the snapshot itself is restored into RenameMap by Rename. This is the minimal metadata the ROB must store.

---

## 2. Issue-by-Issue Analysis

### C1 — Missing `walk_in_progress[tid]` state variable

**Validity: VALID.**

**Evidence.**
- ROB §3.6 (lines 400, 403) references `walk_in_progress[tid]` in the abort-generation logic: *"The ROB asserts `rob_squash_walk_abort` for one cycle when `rob_squash_req && walk_in_progress[tid]`"*.
- ROB §2.1 (lines 144–154) declares `head_ptr`, `tail_ptr`, `count`, `maxEntries`, `youngest_seqnum`, `rob_status`, `done_squashing`, `squashed_seqnum`, `squash_it`, `walk_ptr` — but **no `walk_in_progress` flag**.
- The Round 1 inventory (`2026-06-25-o3c-review-resolutions.md:237-238`) updated abort-generation logic without adding the missing state variable, so this is a genuine carry-over gap.

**Two flags or one?** With the two-walk model (forward replay + free collection), **two flags are cleaner**: `replay_walk_in_progress[tid]` and `free_walk_in_progress[tid]`. Each walk has independent start/done/abort conditions, and the abort logic must distinguish which walk to abort. A single flag would conflate the two walks and force an implicit ordering (sequential walks only), which forecloses the simultaneous-walk RTL optimization (C5).

**Recommendation: ACCEPT.** Add two flags to §2.1: `replay_walk_in_progress[tid]` (1 bit, set on Phase 2 start, cleared on `replay_walk_done` or abort) and `free_walk_in_progress[tid]` (1 bit, set on Phase 3 start, cleared on `free_walk_done` or abort). The abort predicate becomes `rob_squash_req && (replay_walk_in_progress[tid] || free_walk_in_progress[tid])`.

**Spec edit:** §2.1 — add two rows; §3.6 — update abort predicate; §6.3 — add reset values (both 0).

---

### C2 — Recovery walk design must use forward replay, not backward undo

**Validity: PARTIALLY VALID.** The review's proposed forward replay is correct for the checkpoint path, but its blanket characterization of "backward undo is obsolete" is imprecise.

**Evidence.**
- ROB §3.6 (lines 368–409) describes a single youngest→oldest backward-undo walk applying `setEntry(archReg, prevPhysReg)` (`rob_squash_walk_prev_phys_reg[i][]` at line 60, consumed in §3.6 line 393). The §3.1-style "mathematical proof" of youngest→oldest correctness (line 407) is for backward undo.
- gem5 C++ `Rename::doSquash()` (`rename.cc:934-988`) walks the **historyBuffer** youngest→oldest, applying `setEntry(archReg, prevPhysReg)` for entries with `instSeqNum > squashed_seq_num` (`:942-943`, `:960`), and pushes `newPhysReg` to `freeingInProgress` (`:966`). This is **backward undo using `prevPhysReg`** and is **correct** for the C++ because the historyBuffer is an undo log and the walk undoes only SQUASHED entries.
- gem5 reference spec §2.9 describes checkpoint-based recovery with forward replay as the recommended path for `ROBSize > 64`; the no-checkpoint path uses backward undo.
- The forward-replay math proof (review §3.1) is **validated**: with checkpoint restore (`map = snapshot`) followed by oldest→youngest replay applying `setEntry(arch, newPhysReg)`, the youngest surviving rename wins. The proof's counterexample (youngest→oldest would leave `map[r1] = P1`, the oldest surviving rename, which is wrong) is correct.
- The review's claim that the previous §3.1 proof "praised youngest→oldest as mathematically correct for backward undo" is **accurate about the spec text but the proof was correct for its intended model** (no-checkpoint backward undo, where the map currently has squashed renames applied and the walk undoes them). The proof is obsolete only under the checkpoint mandate.

**No-checkpoint fallback correctness (validated):**
- Without a checkpoint, the C++ doSquash approach (undo squashed entries by applying `prevPhysReg`) IS correct because the map currently has the squashed renames applied; undoing them restores the state at SQ.
- The CL spec §3.6's "walk toward the tail applying prevPhysReg" matches this for the no-checkpoint case.

**Recommendation: ACCEPT WITH MODIFICATION.**
- Replace §3.6 with the 3-phase forward-replay for the **checkpoint-based recovery path** (Phase 1: checkpoint restore; Phase 2: forward replay of survivors `ckpt_seqNum < seqNum <= SQ`, oldest→youngest, applying `setEntry(arch, newPhysReg)`; Phase 3: free collection of squashed `seqNum > SQ`, any direction, pushing `newPhysReg` to FIP and marking `is_squashed=1`).
- **RETAIN** the backward-undo walk as the **no-checkpoint fallback** (for `ROBSize ≤ 64` or when no valid checkpoint matches the CAM lookup in Rename). In this fallback, walk `(SQ, tail]` youngest→oldest applying `setEntry(arch, prevPhysReg)` and pushing `newPhysReg` to FIP — matching gem5 C++ `Rename::doSquash()`.
- Do NOT describe backward undo as "obsolete" — it is the correct fallback algorithm and matches gem5 C++. The review's framing should be softened to "backward undo is incorrect when combined with checkpoint restore; forward replay is required for the checkpoint path."

**Spec edit:** §3.6 — split into two paths: (a) checkpoint-based forward replay (primary, for `ROBSize > 64`); (b) no-checkpoint backward-undo fallback (for `ROBSize ≤ 64` or no CAM match). Cross-reference gem5 C++ `rename.cc:934-988` for the fallback. Remove the obsolete §3.6 "Same-direction walk correctness" paragraph (lines 407-409) — its half-cycle-schedule argument is obsolete under disjoint regions (see M6).

---

### C3 — ROB entry must NOT store `prev_phys_reg`; replace with `allocated_new` flag

**Validity: PARTIALLY VALID.** Removing `prev_phys_reg` is a valid hardware optimization that requires a coordinated Commit spec change. The `allocated_new` flag is the correct replacement.

**Evidence.**
- ROB §2.2 (line 197) declares `prev_phys_reg[MaxDestRegs]` (PhysRegIdWidth × MaxDestRegs) per entry.
- ROB §1.4 (line 60) exports `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` for the recovery walk.
- In gem5 C++, the ROB stores `DynInstPtr` (full instruction pointer at `rob.hh:289`); the `prevPhysReg` field is part of `DynInst`, accessed via `inst->prevPhysReg`. The CL spec's `prev_phys_reg` field in the ROB entry is already a hardware adaptation (extracting the field from DynInst into a fixed-width SRAM word).
- Under the checkpoint scheme (forward replay), `prevPhysReg` is NEVER read from the ROB:
  - **Commit**: derives `prevPhysReg` from `arch_map[arch]` (read before `setEntry`), per Commit §3.4 step 3 (`Commit_Block_Spec.md:280`).
  - **Forward replay (Phase 2)**: applies `setEntry(arch, newPhysReg)` — uses `newPhysReg` only.
  - **Free collection (Phase 3)**: pushes `newPhysReg` to FIP — uses `newPhysReg` only.
  - **Scoreboard**: uses `newPhysReg` only.
- Under the **no-checkpoint backward-undo fallback**, `prevPhysReg` IS still needed from the ROB (the walk applies `setEntry(arch, prevPhysReg)`). Removing it forecloses this fallback path unless Commit/Rename derives `prevPhysReg` another way (e.g., from a separate history buffer in Rename, matching gem5 C++).

**`allocated_new` flag sufficiency (validated):**
- The 1-bit `allocated_new = (newPhysReg != prevPhysReg) ? 1 : 0` flag (set at rename) correctly identifies pinned-register-reuse entries (where the same physical reg is reused and must NOT be freed).
- During free collection, skip entries where `allocated_new == 0` — this matches gem5 C++ `rename.cc:957` (`if (hb_it->newPhysReg != hb_it->prevPhysReg)`) which gates the FIP push on the same condition.
- The flag is also consumed by Phase 2 (forward replay): `setEntry(arch, newPhysReg)` should be skipped when `allocated_new == 0` (no mapping change to apply).

**Recommendation: ACCEPT WITH MODIFICATION.**
- Remove `prev_phys_reg[MaxDestRegs]` from §2.2 entry format (saves `PhysRegIdWidth × MaxDestRegs × ROBSize` bits per thread).
- Add `allocated_new[MaxDestRegs]` (1 bit × MaxDestRegs) per entry, set at rename: `allocated_new[d] = (rob_insert_inst[i].phys_dest_reg[d] != rob_insert_inst[i].prev_phys_reg[d]) ? 1 : 0`. Rename must compute this at insert time and pass it on the insert interface (add `rob_insert_allocated_new[InsertWidth][MaxDestRegs]` to §1.1).
- **The no-checkpoint backward-undo fallback path must be reworked**: since `prev_phys_reg` is no longer in the ROB, the fallback must derive `prevPhysReg` from Rename's history buffer (matching gem5 C++ `Rename::doSquash()`), NOT from the ROB. This is a Rename-side change (Rename owns the history buffer) and is consistent with gem5 C++ architecture. The ROB's role in the fallback reduces to streaming `(arch_reg, newPhysReg, seqNum, allocated_new)` to Rename, which then looks up `prevPhysReg` in its history buffer.

**Spec edit:** §2.2 — remove `prev_phys_reg` row, add `allocated_new` row; §1.1 — add `rob_insert_allocated_new[InsertWidth][MaxDestRegs]` input; §1.4/§3.6 — see C4.

---

### C4 — ROB recovery walk interface must remove `prev_phys_reg` and add `allocated_new`

**Validity: VALID.** Follows directly from C3.

**Evidence.**
- ROB §1.4 (line 60) currently exports `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]`.
- Under forward replay, the walk interface needs: `arch_reg`, `newPhysReg`, `seqNum`, `num_dests`, `allocated_new` (to skip pinned-reuse entries).
- The review's interface proposal (review §7.3) is correct.

**Recommendation: ACCEPT.**
- §1.4: REMOVE `rob_squash_walk_prev_phys_reg[i][]`.
- §1.4: ADD `rob_squash_walk_allocated_new[i][]` (1 bit × MaxDestRegs per slot).
- §1.4: KEEP `rob_squash_walk_new_phys_reg[i][]`, `rob_squash_walk_arch_reg[i][]`, `rob_squash_walk_seqnum[i]`, `rob_squash_walk_num_dests[i]`.
- §1.4: ADD separate completion signals for the two walks: `rob_replay_walk_done` (Phase 2) and `rob_free_walk_done` (Phase 3), OR retain a single `rob_squash_walk_done` if walks are sequential. **Recommend two separate signals** for clean FSM semantics (C1).

**Spec edit:** §1.4 — replace `rob_squash_walk_prev_phys_reg` row with `rob_squash_walk_allocated_new`; split `rob_squash_walk_done` into `rob_replay_walk_done` + `rob_free_walk_done` (or document sequential ordering with a single done).

---

### C5 — ROB must support TWO separate walks accessing disjoint regions

**Validity: PARTIALLY VALID.** The disjoint-regions property is correct. Simultaneous vs sequential is a port-budget decision.

**Evidence.**
- The two walks partition the ROB cleanly:
  - **Phase 2 (forward replay)**: surviving entries `ckpt_seqNum < seqNum <= SQ`, walked oldest→youngest, reads `(arch_reg, newPhysReg, allocated_new)` from each entry.
  - **Phase 3 (free collection + invalidation)**: squashed entries `seqNum > SQ`, walked any direction, reads `newPhysReg` and writes `is_squashed=1`.
- The regions are **disjoint** by the partition `seqNum <= SQ` vs `seqNum > SQ`. No same-address conflict.
- The previous "same-direction dual walks with half-cycle scheduling" argument (ROB §3.6 lines 407-409, §4.2) assumed both walks accessed the same entries in the same cycle — this is **invalid** under the checkpoint scheme.
- Simultaneous walks require 2 read ports (one per walk) + 1 write port (Phase 3 invalidation). Sequential walks require 1 read port shared between phases + 1 write port. Both are correct; the choice is an RTL port-budget decision.

**Recommendation: ACCEPT WITH MODIFICATION.**
- §3.5/§3.6/§6.2: Describe both walks explicitly with their start points, directions, regions, and completion signals.
- **Default to sequential for the CL model** (simpler FSM, matches Pure Pending-Process Pattern, single read port). Phase 2 runs first (Rename needs the replay to restore the map before resuming); Phase 3 runs after (or in parallel if port budget allows).
- Note that RTL may parallelize if 2R port budget allows — correctness is preserved either way due to disjoint regions.

**Spec edit:** §3.6 — split into §3.6.1 (Phase 2: forward replay) and §3.6.2 (Phase 3: free collection); §6.2 — add FSM transitions for both walks; §4.2 — update port table (read port 2 may be shared or split).

---

### C6 — Checkpoint management entirely missing

**Validity: PARTIALLY VALID.** The ROB spec is missing checkpoint-related state, but the review overstates what the ROB must store.

**Evidence.**
- ROB §2.1 (lines 144-154) declares no checkpoint-related state.
- Round-1 ADRs established: *"Each block owns its own checkpoint state — FreeList stores `ckpt_head/tail/count`; RenameMap stores `ckpt_map` + `ckpt_seqNum` + `ckpt_tid` + `ckpt_valid`."* (`2026-06-25-o3c-review-resolutions.md:189`).
- The ROB does NOT need to store rename-map snapshots (those live in RenameMap). The ROB needs only:
  - `ckpt_seqNum[tid]` (or per-slot `ckpt_seqNum[slot]`) — the seqNum of the checkpoint that bounds the forward replay range. This tells the ROB where Phase 2 starts (`ckpt_seqNum + 1`).
  - Optionally `ckpt_slot_index[tid]` — the SRAM slot index of the entry at `ckpt_seqNum + 1`, to avoid a seqnum-to-slot CAM lookup at walk start. (The review's §5.1 note about "no CAM required for forward replay walk start" is correct.)
- The ROB does NOT need: rename-map snapshot storage, `ckpt_tid`/`ckpt_valid` (those are RenameMap metadata), FreeList checkpoint state.
- The `fe_branch_confidence_high[tid]` signal (M5) is a Frontend input that gates checkpoint saves for conditional branches — but **the ROB does not initiate checkpoint saves**; Rename does. The ROB consumes the save/restore as a metadata update (storing `ckpt_seqNum` when Rename signals a save). The signal is therefore an input to Rename, not to the ROB — see M5.

**Recommendation: ACCEPT WITH MODIFICATION.**
- §2.1: Add `ckpt_seqNum[tid]` (SeqNumWidth) — the seqNum bounding the forward replay range. Updated when Rename signals a checkpoint save (via a new `rob_ckpt_save_seqnum` input from Rename, see below).
- §2.1: Optionally add `ckpt_slot_index[tid]` (log2(ROBSize)) — the SRAM slot index of the entry at `ckpt_seqNum + 1`, to skip the seqnum-to-slot CAM at walk start. Set at checkpoint save time (the save occurs pre-rename, so `ckpt_slot_index = tail_ptr[tid]` at save time).
- §1.x: Add a new "Rename → ROB: Checkpoint Metadata Update" interface: `rob_ckpt_save_valid`, `rob_ckpt_save_seqnum`, `rob_ckpt_restore_valid`, `rob_ckpt_restore_seqnum`. The ROB does not initiate saves/restores; it consumes them as metadata updates.
- Do NOT add rename-map snapshot storage to the ROB.

**Spec edit:** §2.1 — add `ckpt_seqNum[tid]` (+ optional `ckpt_slot_index[tid]`); §1.x — add checkpoint metadata update interface; §6.3 — add reset values.

---

### C7 — Recovery walk direction mismatch vs. O3_Control_Spec §3.4

**Validity: VALID.**

**Evidence.**
- `O3_Control_Spec.md:282` states: *"Rename walks the ROB from the squash point toward the tail. For every instruction with `seqNum > squashedSeqNum`: `renameMap->setEntry(archReg, prevPhysReg)` // restore old mapping; `scoreboard->setReg(newPhysReg)`; `freeingInProgress.push(newPhysReg)`."*
- This is the obsolete backward-undo description. It contradicts the forward-replay model mandated by C2.
- The mismatch is also a round-1 carry-over: round-1 did not touch O3_Control §3.4 because round-1 kept backward undo as the active path.

**Recommendation: ACCEPT.** O3_Control_Spec §3.4 must be rewritten to describe the 3-phase recovery:
- Stage 1: Checkpoint restore (`spec_map = snapshot`).
- Stage 2: Forward replay (oldest→youngest) for surviving instructions (`ckpt_seqNum < seqNum <= SQ`), applying `setEntry(arch, newPhysReg)`.
- Stage 3: Free collection (any direction) for squashed instructions (`seqNum > SQ`), pushing `newPhysReg` to FIP and marking `is_squashed=1`.
- Fallback (no checkpoint): backward undo matching gem5 C++ `Rename::doSquash()`.

**Spec edit:** O3_Control_Spec.md §3.4 — full rewrite of Stage 1; add Stage 0 (checkpoint restore) and split into checkpoint-path vs fallback-path descriptions. Coordinated with C2.

---

### M1 — §1.3 walk start description contradicts new model

**Validity: VALID.**

**Evidence.** ROB §1.3 (line 48) describes `rob_squash_walk_start_seqnum` as *"Squash-point sequence number. Walk begins at the first entry with `seqnum > start_seqnum`."* This is the backward-undo start (tail-1, walk toward head). Under forward replay, Phase 2 starts at `ckpt_seqNum + 1` and Phase 3 starts at `tail - 1`.

**Recommendation: ACCEPT.**
- §1.3: Replace `rob_squash_walk_start_seqnum` description with: *"Squash-point sequence number (SQ). Phase 2 (forward replay) walks `ckpt_seqNum < seqNum <= SQ` oldest→youngest. Phase 3 (free collection) walks `seqNum > SQ` any direction."*
- Add `rob_squash_walk_ckpt_seqnum` (SeqNumWidth) input from Rename — the checkpoint seqNum bounding Phase 2's lower end.

**Spec edit:** §1.3 — update description, add `rob_squash_walk_ckpt_seqnum` input.

---

### M2 — No specification of recovery walk request synchronization

**Validity: VALID.**

**Evidence.** ROB §1.3/§3.6 does not state when Rename issues `rob_squash_walk_req` relative to Commit's `rob_squash_req`. gem5 ref §2.7.5 states both are issued in the same cycle Commit detects the squash.

**Recommendation: ACCEPT.**
- §1.3/§3.6: Specify that Rename issues `rob_squash_walk_req` in the cycle after observing `rob_squash_req` (giving the ROB one cycle to enter `ROBSquashing` state and restore the checkpoint), OR in the same cycle per gem5 ref §2.7.5.
- The CL model should pick one; **recommend same-cycle** to match gem5 ref, with the ROB accepting the walk request while in `ROBSquashing` state.

**Spec edit:** §1.3/§3.6 — add one-sentence synchronization note.

---

### M3 — Empty-ROB recovery walk completion not specified

**Validity: VALID.**

**Evidence.** ROB §3.5 (lines 314-315) asserts `rob_squash_done[tid] = 1` immediately when `count[tid] == 0`, but does not specify what happens if Rename issues `rob_squash_walk_req`. There are no entries to walk.

**Recommendation: ACCEPT.**
- §3.6: Specify that the ROB combinatorially asserts `rob_squash_walk_done = 1` (both `rob_replay_walk_done` and `rob_free_walk_done`) when `count[tid] == 0` and `rob_squash_walk_req` is asserted. Rename must not issue a walk when `rob_is_empty[tid]` is observed, as a defensive measure.

**Spec edit:** §3.6 — add empty-ROB fast-path clause.

---

### M4 — Dynamic SMT addressing incorrect for multi-thread

**Validity: VALID (but masked by MaxThreads=1).**

**Evidence.** ROB §2.1 SMT addressing under Dynamic policy: `index(ptr) = ptr mod ROBSize` — per-thread pointers may alias in address space. Correctness relies on the global occupancy check, but two threads can write to the same physical slot in the same cycle. CONTEXT.md Known Gap #1 confirms this is masked by `MaxThreads=1`.

**Recommendation: ACCEPT (deferred to multi-thread RTL).** No spec change for the current CL model; add a note that Dynamic policy requires a free-slot allocator/bitmap when `MaxThreads > 1`.

**Spec edit:** §2.1 — add note cross-referencing CONTEXT.md item 1.

---

### M5 — `fe_branch_confidence_high[tid]` interface not declared

**Validity: PARTIALLY VALID.** The signal is a sensible hardware optimization, but it is a NEW addition not present in gem5 C++ or the gem5 ref spec, and the review overstates its criticality.

**Evidence.**
- gem5 C++ has no per-branch confidence gating. The historyBuffer is pushed unconditionally for every rename (`rename.cc:1149-1153`).
- gem5 ref spec §2.11 describes `SkipUnconditional`/`SkipLowConfidence` policies but does not define a specific signal name.
- The review introduces `fe_branch_confidence_high[tid]` as a Frontend→ROB input. **But the ROB does not initiate checkpoint saves** — Rename does. The signal should be a Frontend→Rename input, not Frontend→ROB.
- The sibling Rename response (X3) accepts the review's polarity (skip save when confidence HIGH) as the more sensible heuristic for limited checkpoint slots.

**Recommendation: ACCEPT WITH MODIFICATION.**
- The signal belongs on the Rename interface (Frontend→Rename), NOT the ROB interface. Rename uses it to gate checkpoint save initiation for conditional branches.
- The ROB only needs to receive the resulting `rob_ckpt_save_valid` + `rob_ckpt_save_seqnum` from Rename (per C6).
- Polarity: skip save when `fe_branch_confidence_high[tid]` is asserted (HIGH confidence → unlikely to mispredict → save the slot for a lower-confidence branch). Document as a conscious deviation from gem5 ref `SkipLowConfidence` (which skips on LOW confidence — the inverse).

**Spec edit:** ROB §1.x — do NOT add `fe_branch_confidence_high` to the ROB interface. Rename §1.x — add the signal (coordinated with Rename response). ROB §1.x — add `rob_ckpt_save_valid`/`rob_ckpt_save_seqnum` from Rename (per C6).

---

### M6 — Half-cycle SRAM scheduling argument is OBSOLETE for inter-walk conflict

**Validity: VALID.**

**Evidence.**
- ROB §3.6 (lines 407-409) "Same-direction walk correctness" relies on half-cycle scheduling between the invalidation walk and the recovery walk.
- ROB §4.2 (lines 446-460) describes the half-cycle port schedule and the "same-direction dual walks" co-scheduling argument.
- Under the checkpoint scheme (C5), the forward replay walk (surviving entries) and the free collection walk (squashed entries) access **disjoint regions** — there is NO same-address conflict between them. The half-cycle schedule is unnecessary for inter-walk conflict resolution.
- The half-cycle schedule is still relevant for **WB-update vs clear-canCommit time-multiplexing** (write port 2 sharing) per ADR 0004 — this portion remains valid.

**Recommendation: ACCEPT.**
- §3.6: Remove the "Same-direction walk correctness" paragraph (lines 407-409). Its two properties (field preservation + half-cycle schedule) are obsolete under disjoint regions: field preservation is still true but no longer load-bearing (the walks don't touch the same entries); the half-cycle schedule is no longer needed for inter-walk conflict.
- §4.2: Revise to remove the obsolete inter-walk co-scheduling argument. Retain only the WB-vs-clearCanCommit time-multiplexing discussion. Mark §4.2 as RTL reference / non-normative for CL (per m6).

**Spec edit:** §3.6 — remove "Same-direction walk correctness" paragraph; §4.2 — revise to remove inter-walk co-scheduling argument.

---

### m1 — `rob_squash_done` pulse vs. level not specified

**Validity: VALID.**

**Evidence.** ROB §1.6/§3.5/§6.3 do not specify the pulse/level semantics of `rob_squash_done[tid]` or its de-assertion.

**Recommendation: ACCEPT.** Specify as a one-cycle registered pulse asserted on the `ROBSquashing → Running` transition cycle. Add to §6.3 reset table (`rob_squash_done[tid]` → 0).

**Spec edit:** §1.6/§3.5/§6.3 — clarify pulse semantics; add reset row.

---

### m2 — `rob_retire_ack` always asserted

**Validity: VALID.**

**Evidence.** ROB §3.2 (line 276) sets `rob_retire_ack = 1` unconditionally, regardless of whether any instructions were retired.

**Recommendation: ACCEPT.** Clarify that `rob_retire_ack` means "request processed" (always 1 when `rob_retire_req` is asserted), not "at least one instruction retired." Use `rob_retire_count_actual` for the latter.

**Spec edit:** §3.2 — add clarifying sentence.

---

### m3 — `squashed_seqnum[tid]` reset to 0

**Validity: VALID.**

**Evidence.** ROB §6.3 resets `squashed_seqnum[tid]` to 0. Valid sequence numbers should start at 1 (gem5 `InstSeqNum` starts at 1 after first instruction).

**Recommendation: ACCEPT.** Reset to 0 is fine as a "no squash pending" sentinel, but document that valid seqnums start at 1 to avoid ambiguity. Alternatively, reset to a sentinel value (e.g., `SeqNumWidth`'max) — but 0 is acceptable if documented.

**Spec edit:** §6.3 — add note that valid seqnums start at 1.

---

### m4 — `serialize_after` entry field not in gem5 ROB spec

**Validity: VALID (CL addition).**

**Evidence.** ROB §2.2 (line 199) declares `serialize_after` (1 bit). This is a CL addition not in the gem5 ROB spec (gem5 uses `DynInst->serializeAfter` flag).

**Recommendation: ACCEPT (note as CL addition).** Already documented in CONTEXT.md "Key Design Decisions" as a `serialize_after` field. Add a brief note that this is a CL addition (extracted from DynInst into the ROB entry).

**Spec edit:** §2.2 — add note "CL addition; extracted from DynInst."

---

### m5 — FSM: new squash during ROBSquashing resets both walk iterators

**Validity: VALID.**

**Evidence.** ROB §6.2 (line 531) mentions "Restart squash iterator and recovery walk" but does not explicitly state that both `replay_walk_ptr` and `free_walk_ptr` are re-initialized.

**Recommendation: ACCEPT.** §6.2 should explicitly state that on a superseding squash: `squash_it[tid]`, `replay_walk_ptr[tid]`, `free_walk_ptr[tid]`, `squashed_seqnum[tid]`, `ckpt_seqNum[tid]` (if a new checkpoint is restored), `replay_walk_in_progress[tid]`, and `free_walk_in_progress[tid]` are all re-initialized.

**Spec edit:** §6.2 — expand the "Restart squash iterator and recovery walk" action to enumerate all reset state.

---

### m6 — Half-cycle SRAM schedule not used in CL model

**Validity: VALID.**

**Evidence.** ROB §4.2 describes the half-cycle port schedule, but the CL model uses the Pure Pending-Process Pattern (single `@update_ff` applies all writes; reads see them next cycle per ADR 0004). The half-cycle schedule is an RTL reference, not a CL implementation detail.

**Recommendation: ACCEPT.** Mark §4.2 as "RTL reference / non-normative for CL implementation" — the CL model uses the Pure Pending-Process Pattern. This is consistent with ADR 0004 and CONTEXT.md "State Update Patterns."

**Spec edit:** §4.2 — add header note "RTL reference; the CL model uses the Pure Pending-Process Pattern (single `@update_ff`)."

---

### m7 — `is_executed` flag usage not described in ROB spec

**Validity: VALID.**

**Evidence.** ROB §2.2 (line 190) declares `is_executed` but does not describe its usage beyond WB update.

**Recommendation: ACCEPT.** Add a brief cross-reference to Commit_Block_Spec (Commit checks `is_executed` for non-speculative scheduling and commit eligibility).

**Spec edit:** §2.2 — add cross-reference note.

---

### m8 — Checkpoint count not specified

**Validity: VALID.**

**Evidence.** The number of checkpoints per thread is not specified in the ROB spec. Round-1 established `NumCheckpoints` as the parameter name (3 bits for N=8) across FreeList/RenameMap/Rename.

**Recommendation: ACCEPT.** Add `NumCheckpoints` to §7 design parameters (typical 4–8 per thread for branch-prediction-driven checkpointing). The ROB stores only `ckpt_seqNum[tid]` (current active checkpoint) — not per-slot storage — so the count affects RenameMap/FreeList, not the ROB.

**Spec edit:** §7 — add `NumCheckpoints` parameter row; §2.1 — note that ROB stores only the active `ckpt_seqNum[tid]`, not per-slot state.

---

## 3. Cross-Block Conflict Resolutions

### 3.1 O3_Control_Spec §3.4 walk direction (C7)

**Conflict:** O3_Control_Spec §3.4 describes backward undo (`setEntry(archReg, prevPhysReg)`); the ROB review mandates forward replay.

**Resolution:** Rewrite O3_Control_Spec §3.4 to describe the 3-phase recovery (checkpoint restore + forward replay + free collection), with the no-checkpoint backward-undo fallback. Coordinated with C2. The previous review's claim that the CL ROB's youngest→oldest walk was authoritative is **OBSOLETE** under the checkpoint mandate — both specs must move to forward replay.

**More hardware-friendly proposal:** The ROB spec's forward-replay proposal is more hardware-friendly than O3_Control_Spec's backward undo **when checkpoints exist** (walks fewer entries, no `prevPhysReg` storage). For the fallback path, both are equivalent.

### 3.2 ROB entry format vs. Commit/Rename (C3)

**Conflict:** Removing `prev_phys_reg` from the ROB entry requires Commit to derive `prevPhysReg` from `arch_map[arch]` (read before `setEntry`), and Rename to maintain a history buffer for the no-checkpoint fallback.

**Resolution:** Coordinated edits:
- ROB §2.2: Remove `prev_phys_reg`, add `allocated_new`.
- Commit §3.4 step 3: Confirm `prevPhysReg` is read from `arch_map[arch]` before `setEntry` (already the natural sequence).
- Rename §3.8: For the no-checkpoint fallback, derive `prevPhysReg` from Rename's history buffer (matching gem5 C++ `Rename::doSquash()`), not from the ROB walk interface.
- Rename §1.7: Remove `rob_squash_walk_prev_phys_reg` from consumed signals; add `rob_squash_walk_allocated_new`.

### 3.3 Checkpoint metadata ownership (C6)

**Conflict:** The review implies the ROB should store checkpoint snapshots; round-1 ADRs assign snapshots to RenameMap.

**Resolution:** ROB stores only `ckpt_seqNum[tid]` (the bound for Phase 2). RenameMap owns `ckpt_map`/`ckpt_seqNum`/`ckpt_tid`/`ckpt_valid`. FreeList owns `ckpt_head/tail/count`. This matches round-1's "each block owns its own checkpoint state" principle. The ROB's metadata is minimal — it does not duplicate RenameMap/FreeList state.

### 3.4 `fe_branch_confidence_high` ownership (M5)

**Conflict:** The review places the signal on the ROB interface; logically it belongs on the Rename interface (Rename initiates checkpoint saves).

**Resolution:** Add `fe_branch_confidence_high[tid]` to Rename's Frontend input interface (coordinated with Rename response X3). The ROB receives only the resulting `rob_ckpt_save_valid`/`rob_ckpt_save_seqnum` from Rename.

### 3.5 Sibling response alignment

| Sibling response | Position on checkpoint mandate | Position on forward replay | Position on `prev_phys_reg` removal |
|------------------|-------------------------------|----------------------------|------------------------------------|
| RenameMap | ACCEPT WITH MODIFICATION (mandate for `ROBSize > 64`, fallback for ≤64; ADR 0005) | ACCEPT for checkpoint path; RETAIN backward undo for fallback | ACCEPT (coordinated with Commit) |
| Rename | ACCEPT the reversal per user's task description; ADR 0005 | ACCEPT forward replay | ACCEPT (coordinated with ROB/Commit) |
| FreeList | RECOMMEND keeping round-1 position (more conservative); user must decide | Conditional on D1 | N/A (FreeList doesn't store `prev_phys_reg`) |

**This response (ROB):** ACCEPT WITH MODIFICATION, aligned with RenameMap and Rename. The FreeList response's more conservative position is noted as a valid alternative if the user rejects the mandate.

---

## 4. Hardware Adaptation Assessment

### 4.1 ROB walk for recovery (vs. gem5 C++ historyBuffer)

**Deviation:** gem5 C++ performs recovery in Rename via the `historyBuffer` (`rename.cc:934-988`); the CL spec performs recovery via a ROB walk.

**Assessment:** **Sensible hardware adaptation.** The ROB is the natural hardware structure for in-order instruction tracking; consolidating the recovery walk into the ROB avoids a separate history buffer SRAM in Rename. The trade-off is that the ROB walk reads entries that may be scattered across the SRAM (vs. the history buffer's sequential layout), but the disjoint-regions property (C5) and the bounded `SquashCheckpointInterval` keep the walk short.

### 4.2 Removing `prev_phys_reg` from ROB entry

**Deviation:** gem5 C++ stores `prevPhysReg` in `DynInst` (accessible via the ROB's `DynInstPtr` list); the CL spec currently stores it in the ROB entry; the review proposes removing it.

**Assessment:** **Valid hardware optimization.** Saves `PhysRegIdWidth × MaxDestRegs × ROBSize` bits per thread (e.g., 7×2×256 = 3,584 bits per thread for typical RISC-V parameters). The cost is that Commit must derive `prevPhysReg` from `arch_map[arch]` (already the natural sequence) and Rename must maintain a history buffer for the no-checkpoint fallback. Net positive for hardware.

### 4.3 Forward replay vs. backward undo

**Deviation:** gem5 C++ uses backward undo exclusively (no checkpoints in C++); the review mandates forward replay with checkpoints.

**Assessment:** **Forward replay is more hardware-friendly when checkpoints exist** (walks `SquashCheckpointInterval` entries vs. up to `ROBSize` entries; uses `newPhysReg` only). **Backward undo is correct as a fallback** and matches gem5 C++. The dual-path approach (forward replay primary + backward undo fallback) is the most robust design.

### 4.4 Drain-through squash (no tail retreat)

**Deviation:** The CL spec keeps squashed entries in the ROB to drain through commit; the gem5 reference spec retreats the tail pointer on squash.

**Assessment:** **Sensible simplification.** Matches gem5 C++ behavior (`doSquash()` at `rob.cc:300-382` does NOT erase entries from `instList[]` or decrement `threadEntries[tid]`; entries are erased only in `retireHead()` at `rob.cc:249`). The drain-through approach simplifies tail pointer arithmetic at the cost of occupying ROB slots until commit drains them. The commit-width drain delay is typically small (a few cycles).

### 4.5 Two-walk disjoint regions

**Deviation:** The CL spec describes two walks (forward replay + free collection) accessing disjoint regions; the gem5 ref spec describes two walks in opposite directions on overlapping regions (invalidation tail→head, recovery squash-pt→tail).

**Assessment:** **Disjoint regions is a hardware-friendliness advantage** of the checkpoint scheme. No same-address conflict, no half-cycle scheduling, no field-preservation hazard between walks. The previous same-direction dual-walk design was more complex.

### 4.6 `fe_branch_confidence_high` gating

**Deviation:** The signal is a NEW addition not present in gem5 C++ or the gem5 ref spec.

**Assessment:** **Sensible hardware optimization** for limited checkpoint slots. Spend slots on branches likely to mispredict (low confidence), skip on high-confidence branches. Documented as a conscious deviation from gem5 ref `SkipLowConfidence` (inverse polarity).

---

## 5. Architectural Decisions Requiring User Input

### D1 — Adopt the checkpoint mandate (REVERSAL of round-1)

**Decision required:** Should checkpoints be MANDATORY for the CL model (reversing round-1's deferral to RTL per CONTEXT.md #17)?

- **Option A (review's position, accepted by RenameMap/Rename responses):** Mandate checkpoints for `ROBSize > 64`; permit no-checkpoint backward-undo fallback for `ROBSize ≤ 64`. Requires ADR 0005 superseding round-1's deferral. Implement checkpoint initiation in the CL model (branch/interval detection). Rewrite O3_Control §3.4, ROB §3.6, Rename §3.8/§3.9, RenameMap §4.8, FreeList §2.4.
- **Option B (FreeList response's position):** Keep round-1's deferral (checkpoints optional/deferred to RTL). Accept the documentation improvements that clarify checkpoint-path behaviour as conditional/optional. No ADR 0005; no CL impl changes.
- **Recommendation:** **Option A**, per the user's task description and the sibling response majority. The existing internal contradiction (`ROB_Block_Spec.md:582` already says checkpointing is mandatory for `ROBSize > 64`) confirms the CL spec family was already leaning toward the mandate.

### D2 — Two walks: simultaneous or sequential

**Decision required:** Should the forward replay walk (Phase 2) and free collection walk (Phase 3) proceed simultaneously or sequentially?

- **Option A (simultaneous):** Requires 2 read ports + 1 write port. Faster recovery (both walks complete in `max(replay_cycles, free_cycles)`).
- **Option B (sequential, recommended for CL):** Phase 2 first (Rename needs the replay to restore the map before resuming), then Phase 3. Single read port. Simpler FSM. Matches Pure Pending-Process Pattern.
- **Recommendation:** **Option B for CL** (sequential); note that RTL may parallelize if port budget allows. Correctness is preserved either way due to disjoint regions.

### D3 — Checkpoint metadata ownership

**Decision required:** Where does checkpoint metadata live?

- **ROB stores:** `ckpt_seqNum[tid]` (the bound for Phase 2 forward replay), optionally `ckpt_slot_index[tid]` (to skip CAM at walk start).
- **RenameMap stores:** `ckpt_map`/`ckpt_seqNum`/`ckpt_tid`/`ckpt_valid` per slot (per round-1 ADR).
- **FreeList stores:** `ckpt_head/tail/count` per slot (per round-1 ADR).
- **Recommendation:** Confirm the above partition (matches round-1 + C6). The ROB does NOT own rename-map snapshots.

### D4 — `fe_branch_confidence_high` polarity

**Decision required:** Skip checkpoint save when confidence is HIGH (review's polarity) or LOW (gem5 ref `SkipLowConfidence`)?

- **Recommendation:** **HIGH** (review's polarity). Spend limited checkpoint slots on branches likely to mispredict. Documented as a conscious deviation from gem5 ref.

### D5 — No-checkpoint fallback retention

**Decision required:** Should the no-checkpoint backward-undo fallback be retained, or should the spec mandate forward replay exclusively?

- **Option A (retain fallback, recommended):** Backward undo is correct for `ROBSize ≤ 64` and when no valid checkpoint matches the CAM lookup. Matches gem5 C++ `Rename::doSquash()`. Requires Rename to maintain a history buffer (or equivalent) for the fallback.
- **Option B (forward replay only):** Simpler spec (one recovery path). But forecloses `ROBSize ≤ 64` designs and provides no fallback when checkpoint CAM lookup fails.
- **Recommendation:** **Option A** (retain fallback). The dual-path approach is the most robust and matches gem5 C++.

---

## 6. Spec Change Inventory

Concrete section-by-section edits to `ROB_Block_Spec.md`. Edits are conditional on user approval of D1 (checkpoint mandate). If D1 is rejected (Option B), only C1, C7 (limited to O3_Control §3.4 consistency), M2, M3, M6, m1–m8 apply; C2–C6, M1, M5 are downgraded to "documented as optional checkpoint-path behaviour."

### §1.1 Rename → ROB: Insert Request
- **Add input:** `rob_insert_allocated_new[InsertWidth][MaxDestRegs]` (1 bit × InsertWidth × MaxDestRegs) — per-destination flag, set at rename: `allocated_new[d] = (phys_dest_reg[d] != prev_phys_reg[d]) ? 1 : 0`. Computed by Rename (which has `prev_phys_reg` from RenameMap); consumed by ROB at insert.
- **Update note:** State that `prev_phys_reg` is NOT passed to the ROB; Rename computes `allocated_new` and discards `prev_phys_reg` (Commit derives it from `arch_map[arch]` at commit time).

### §1.3 Rename → ROB: Squash Recovery Walk Request
- **Update description:** `rob_squash_walk_start_seqnum` is the squash-point SQ. Phase 2 (forward replay) walks `ckpt_seqNum < seqNum <= SQ` oldest→youngest. Phase 3 (free collection) walks `seqNum > SQ` any direction.
- **Add input:** `rob_squash_walk_ckpt_seqnum` (SeqNumWidth) — checkpoint seqNum bounding Phase 2's lower end. Driven by Rename (which owns checkpoint CAM lookup).
- **Add synchronization note (M2):** Rename issues `rob_squash_walk_req` in the same cycle Commit asserts `rob_squash_req` (per gem5 ref §2.7.5). The ROB accepts the walk request while in `ROBSquashing` state.

### §1.4 ROB → Rename: Squash Recovery Walk Response
- **REMOVE row:** `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]`.
- **ADD row:** `rob_squash_walk_allocated_new[SquashWidth][MaxDestRegs]` (1 bit × SquashWidth × MaxDestRegs) — per-destination flag, skip `setEntry`/FIP push if 0.
- **KEEP rows:** `rob_squash_walk_valid`, `rob_squash_walk_seqnum`, `rob_squash_walk_num_dests`, `rob_squash_walk_arch_reg`, `rob_squash_walk_new_phys_reg`.
- **SPLIT `rob_squash_walk_done` into:** `rob_replay_walk_done` (Phase 2 complete) + `rob_free_walk_done` (Phase 3 complete). If walks are sequential (D2 Option B), a single `rob_squash_walk_done` may be retained with explicit ordering.
- **Update `rob_squash_walk_abort`:** Asserted when `rob_squash_req && (replay_walk_in_progress[tid] || free_walk_in_progress[tid])`. Both walks must be aborted.

### §1.x (new) Rename → ROB: Checkpoint Metadata Update
- **Add interface:**
  - `rob_ckpt_save_valid` (1) — Rename signals a checkpoint save occurred.
  - `rob_ckpt_save_seqnum` (SeqNumWidth) — the trigger instruction's seqNum (checkpoint captures pre-rename state).
  - `rob_ckpt_restore_valid` (1) — Rename signals a checkpoint restore occurred (on squash).
  - `rob_ckpt_restore_seqnum` (SeqNumWidth) — the restored checkpoint's seqNum.
- **Note:** The ROB does not initiate saves/restores; it consumes them as metadata updates to bound the forward replay range.

### §2.1 Per-Thread Circular SRAM Ring Buffer
- **ADD rows:**
  - `replay_walk_in_progress[tid]` (1) — Phase 2 (forward replay) walk active. Set on Phase 2 start, cleared on `rob_replay_walk_done` or abort.
  - `free_walk_in_progress[tid]` (1) — Phase 3 (free collection) walk active. Set on Phase 3 start, cleared on `rob_free_walk_done` or abort.
  - `replay_walk_ptr[tid]` (log2(ROBSize)) — Phase 2 iterator; initialized to `ckpt_slot_index[tid]` (oldest surviving entry).
  - `free_walk_ptr[tid]` (log2(ROBSize)) — Phase 3 iterator; initialized to `(tail_ptr[tid] - 1) mod ROBSize` (youngest squashed entry).
  - `ckpt_seqNum[tid]` (SeqNumWidth) — SeqNum of the active checkpoint bounding Phase 2's lower end. Updated on `rob_ckpt_save_valid`/`rob_ckpt_restore_valid`.
  - `ckpt_slot_index[tid]` (log2(ROBSize)) — SRAM slot index of the entry at `ckpt_seqNum + 1` (oldest surviving entry). Set at checkpoint save time (`ckpt_slot_index = tail_ptr[tid]` at save, since save is pre-rename). Optional — if omitted, Phase 2 start uses a seqnum-to-slot lookup.
- **KEEP:** `walk_ptr[tid]` is renamed to `replay_walk_ptr`/`free_walk_ptr` (split). The old single `walk_ptr` is removed.

### §2.2 ROB Entry Format
- **REMOVE row:** `prev_phys_reg[MaxDestRegs]`.
- **ADD row:** `allocated_new[MaxDestRegs]` (1 × MaxDestRegs) — per-destination flag, set at rename: `allocated_new[d] = (phys_dest_reg[d] != prev_phys_reg[d]) ? 1 : 0`. Used during free collection to skip pinned-register-reuse entries.
- **ADD note to `serialize_after` (m4):** "CL addition; extracted from DynInst."
- **ADD cross-reference to `is_executed` (m7):** "Consumed by Commit for non-speculative scheduling and commit eligibility (see Commit_Block_Spec)."

### §3.1 Insert (Rename)
- **Update pseudocode:** Add `rob_entry[slot].allocated_new[d] = rob_insert_allocated_new[i][d]` for each destination `d`.

### §3.5 Squash
- **No structural change** — the squash invalidation walk (Phase 3 free-collection half) is already described. Add cross-reference to §3.6.2 (Phase 3).
- **m1:** Add note that `rob_squash_done[tid]` is a one-cycle registered pulse on the `ROBSquashing → Running` transition.

### §3.6 Squash Recovery Walk (Rename) — FULL REWRITE
Split into §3.6.1 (Phase 2: forward replay) and §3.6.2 (Phase 3: free collection), plus §3.6.3 (no-checkpoint fallback).

**§3.6.1 Phase 2 — Forward Replay (oldest→youngest, surviving entries):**
- Range: `ckpt_seqNum < seqNum <= SQ`.
- Start: `replay_walk_ptr[tid] = ckpt_slot_index[tid]` (or seqnum-to-slot lookup if `ckpt_slot_index` not stored).
- Direction: oldest→youngest (REQUIRED — youngest surviving rename wins; see review §3.1 math proof).
- Per-cycle streaming: for each entry, stream `(arch_reg, newPhysReg, seqNum, num_dests, allocated_new)` to Rename. Rename applies `setEntry(arch, newPhysReg)` for each destination where `allocated_new == 1`.
- Completion: `rob_replay_walk_done` when `seqnum > SQ` exhausted.
- Back-pressure: Phase 2 is NOT FIP-limited (streams to Rename, not FIP). Rename is stalled during recovery and must accept every beat.

**§3.6.2 Phase 3 — Free Collection + Invalidation (any direction, squashed entries):**
- Range: `seqNum > SQ`.
- Start: `free_walk_ptr[tid] = (tail_ptr[tid] - 1) mod ROBSize` (youngest squashed entry).
- Direction: ANY (FIP is a set, marking is order-independent). Default youngest→oldest (matches §3.5 invalidation walk direction).
- Per-cycle streaming: for each entry, push `newPhysReg` to FIP (via Rename→Commit `cmt_fip_write_*`) for each destination where `allocated_new == 1`; mark `is_squashed=1`.
- Completion: `rob_free_walk_done` when `seqnum <= SQ` reached.
- Back-pressure: `cmt_fip_full` stalls the walk (ADR 0002).

**§3.6.3 No-Checkpoint Fallback (backward undo):**
- Used when `ROBSize ≤ 64` or no valid checkpoint matches Rename's CAM lookup.
- Range: `seqNum > SQ` (squashed entries only).
- Direction: youngest→oldest (matches gem5 C++ `Rename::doSquash()`).
- For each entry, stream `(arch_reg, newPhysReg, seqNum, num_dests, allocated_new)` to Rename. Rename looks up `prevPhysReg` in its history buffer and applies `setEntry(arch, prevPhysReg)` for each destination where `allocated_new == 1`. Rename pushes `newPhysReg` to FIP.
- **Note:** Since `prev_phys_reg` is no longer in the ROB entry (C3), the fallback path requires Rename to maintain a history buffer (matching gem5 C++). The ROB's role reduces to streaming `(arch_reg, newPhysReg, allocated_new)`; Rename performs the undo using its history buffer.

**REMOVE:** The "Same-direction walk correctness" paragraph (lines 407-409) — obsolete under disjoint regions (M6).

**UPDATE abort generation:** Assert `rob_squash_walk_abort` when `rob_squash_req && (replay_walk_in_progress[tid] || free_walk_in_progress[tid])`. In abort cycle: `rob_replay_walk_done`/`rob_free_walk_done` → 0; `rob_squash_walk_valid[]` → 0; both walk pointers re-initialized using the *new* `tail_ptr` and `ckpt_seqNum`.

**ADD empty-ROB fast path (M3):** When `count[tid] == 0` and `rob_squash_walk_req` is asserted, combinatorially assert `rob_replay_walk_done = 1` and `rob_free_walk_done = 1`.

### §4.2 SRAM Port Schedule
- **REMOVE** the "same-direction dual walk" inter-walk co-scheduling argument (M6).
- **RETAIN** the WB-vs-clearCanCommit time-multiplexing discussion (write port 2 sharing).
- **ADD header note (m6):** "RTL reference; the CL model uses the Pure Pending-Process Pattern (single `@update_ff`)."
- **UPDATE port table:** Read port 2 may be shared between Phase 2 and Phase 3 (sequential, D2 Option B) or split (simultaneous, D2 Option A). Default: shared (sequential).

### §6.2 State Transition Table
- **UPDATE** the `ROBSquashing | New rob_squash_req` row (m5): Explicitly enumerate all state re-initialized: `squash_it[tid]`, `replay_walk_ptr[tid]`, `free_walk_ptr[tid]`, `squashed_seqnum[tid]`, `ckpt_seqNum[tid]` (if a new checkpoint is restored), `replay_walk_in_progress[tid]`, `free_walk_in_progress[tid]`.

### §6.3 Reset and Initialization
- **ADD rows:**
  - `replay_walk_in_progress[tid]` → 0
  - `free_walk_in_progress[tid]` → 0
  - `replay_walk_ptr[tid]` → 0 (don't-care while `rob_status == Idle`)
  - `free_walk_ptr[tid]` → 0 (don't-care while `rob_status == Idle`)
  - `ckpt_seqNum[tid]` → 0 (or sentinel; valid seqnums start at 1, per m3)
  - `ckpt_slot_index[tid]` → 0 (don't-care while no checkpoint saved)
  - `rob_squash_done[tid]` → 0 (m1)
- **ADD note (m3):** Valid sequence numbers start at 1; `squashed_seqnum[tid] = 0` is a "no squash pending" sentinel.

### §7 Design Parameters
- **ADD row:** `NumCheckpoints` | 4–8 | Number of rename-map checkpoints per thread (typical for branch-prediction-driven checkpointing). Affects RenameMap/FreeList storage; ROB stores only the active `ckpt_seqNum[tid]`.
- **UPDATE `SquashCheckpointInterval` row:** Remove "The ROB does not implement checkpointing" (now obsolete under D1). Replace with: "Per top-level spec §5.1, rename-map checkpointing is mandatory for `ROBSize > 64`; the ROB walk recovery (§3.6.1) is bounded by this interval. The ROB stores `ckpt_seqNum[tid]` to bound the forward replay range; checkpoint snapshots live in RenameMap/FreeList (per round-1 ADR)."

### Coordinated edits to sibling specs (not in ROB spec, but required for consistency)
- **O3_Control_Spec §3.4 (C7):** Rewrite Stage 1 to describe 3-phase recovery (checkpoint restore + forward replay + free collection) with no-checkpoint fallback.
- **Commit §3.4 step 3 (C3):** Confirm `prevPhysReg` is derived from `arch_map[arch]` read-before-`setEntry` (already the natural sequence; explicit note added).
- **Rename §1.7 (C4):** Remove `rob_squash_walk_prev_phys_reg` from consumed signals; add `rob_squash_walk_allocated_new`.
- **Rename §3.8 (C2):** Update walk processing to apply `setEntry(arch, newPhysReg)` (Phase 2) or `setEntry(arch, prevPhysReg)` (fallback, using Rename's history buffer).
- **Rename §3.9 (C6, M5):** Remove "Optional, deferred to RTL" label; document checkpoint initiation with `fe_branch_confidence_high` gating.
- **RenameMap §4.8 (C6):** Remove "Optional, deferred to RTL" label.
- **FreeList §2.4 (C6):** Remove "deferred to RTL" language for checkpoint storage/save/restore.

---

## 7. Validation Summary

| Issue | Validity | Recommendation | Spec edit |
|-------|----------|----------------|-----------|
| C1 | VALID | ACCEPT | §2.1 add two walk-in-progress flags; §3.6 update abort predicate; §6.3 reset values |
| C2 | PARTIALLY VALID | ACCEPT WITH MODIFICATION | §3.6 rewrite to 3-phase forward replay + no-checkpoint backward-undo fallback; remove obsolete §3.1 proof |
| C3 | PARTIALLY VALID | ACCEPT WITH MODIFICATION | §2.2 remove `prev_phys_reg`, add `allocated_new`; §1.1 add `rob_insert_allocated_new`; coordinated Commit/Rename edits |
| C4 | VALID | ACCEPT | §1.4 remove `rob_squash_walk_prev_phys_reg`, add `rob_squash_walk_allocated_new`; split done signal |
| C5 | PARTIALLY VALID | ACCEPT WITH MODIFICATION | §3.6 split into Phase 2/Phase 3; default sequential for CL, note RTL may parallelize |
| C6 | PARTIALLY VALID | ACCEPT WITH MODIFICATION | §2.1 add `ckpt_seqNum[tid]` (+ optional `ckpt_slot_index`); §1.x add checkpoint metadata update interface; do NOT add snapshot storage to ROB |
| C7 | VALID | ACCEPT | O3_Control_Spec §3.4 rewrite (coordinated with C2) |
| M1 | VALID | ACCEPT | §1.3 update walk start description; add `rob_squash_walk_ckpt_seqnum` |
| M2 | VALID | ACCEPT | §1.3/§3.6 add walk initiation synchronization note |
| M3 | VALID | ACCEPT | §3.6 add empty-ROB fast-path clause |
| M4 | VALID (masked) | ACCEPT (deferred) | §2.1 add note cross-referencing CONTEXT.md #1 |
| M5 | PARTIALLY VALID | ACCEPT WITH MODIFICATION | Signal belongs on Rename interface, not ROB; accept HIGH-confidence polarity |
| M6 | VALID | ACCEPT | §3.6 remove "Same-direction walk correctness" paragraph; §4.2 remove inter-walk co-scheduling argument |
| m1 | VALID | ACCEPT | §1.6/§3.5/§6.3 clarify pulse semantics; add reset row |
| m2 | VALID | ACCEPT | §3.2 add clarifying sentence |
| m3 | VALID | ACCEPT | §6.3 add note that valid seqnums start at 1 |
| m4 | VALID (CL addition) | ACCEPT (note) | §2.2 add note "CL addition; extracted from DynInst" |
| m5 | VALID | ACCEPT | §6.2 enumerate all reset state on superseding squash |
| m6 | VALID | ACCEPT | §4.2 add header note "RTL reference; CL uses Pure Pending-Process Pattern" |
| m7 | VALID | ACCEPT | §2.2 add cross-reference to Commit_Block_Spec |
| m8 | VALID | ACCEPT | §7 add `NumCheckpoints` parameter row |

**All issues are VALID or PARTIALLY VALID. No issue is rejected as invalid.** The "PARTIALLY VALID" cases are those where the review's framing overreaches (C2: "backward undo obsolete" is imprecise; C3: requires coordinated Commit change; C5: simultaneous vs sequential is a port-budget decision; C6: ROB does not own snapshot storage; M5: signal belongs on Rename interface).

---

## 8. ADR Cross-Reference

| ADR | Title | Status under Round 2 |
|-----|-------|---------------------|
| 0001 | ROB Owns `youngest_seqnum` | **Unchanged.** Still valid. |
| 0002 | FIP Buffer Sizing and Walk Back-pressure | **Unchanged.** Still valid; `cmt_fip_full` back-pressures Phase 3 (free collection). Phase 2 (forward replay) is NOT FIP-limited. |
| 0003 | Checkpoint Save Atomicity via Registered FreeList Save + Rename Stall | **Unchanged.** Still valid; applies to checkpoint save (now mandated for `ROBSize > 64` per D1). |
| 0004 | ROB WB→Commit Latency = 1 Cycle | **Unchanged.** Still valid. |
| **0005 (NEW, proposed)** | **Checkpoint Mandate + Forward Replay** | **Proposed.** Supersedes round-1's deferral (CONTEXT.md #17) for `ROBSize > 64`. Records: (a) checkpoints mandatory for `ROBSize > 64`, optional for `ROBSize ≤ 64`; (b) forward replay is the checkpoint-path recovery mechanism; (c) backward undo retained as no-checkpoint fallback; (d) `prev_phys_reg` removed from ROB entry, replaced by `allocated_new`; (e) `fe_branch_confidence_high` polarity = skip save on HIGH confidence. **Requires user approval (D1).** |

---

*End of response. For the sibling responses, see `RenameMap_Review_Response.md`, `Rename_Review_Response.md`, `FreeList_Review_Response.md`. For the established ADRs, see `adr/0001`–`adr/0004`. For the proposed ADR 0005, see §5 Decision D1 and §8 above.*
