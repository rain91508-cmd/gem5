# Rename CL Spec — Review o3c_2 Response

> **Spec under review:** `block_spec_cl/Rename_Block_Spec.md`
> **Review:** `reviews/o3c_2/Rename_Review.md`
> **Validator methodology:** Each issue checked against gem5 C++ (`src/cpu/o3/rename.{hh,cc}`), gem5 reference spec (`block_spec_gem5/Rename_Block_Spec.md`), sibling CL specs (RenameMap, FreeList, ROB, Commit, O3_Control), the four established ADRs (0001–0004), and CONTEXT.md.

---

## 1. Executive Summary

**Overall verdict: ACCEPT WITH MODIFICATION on all CRITICAL issues, plus a recorded architectural reversal.**

The review is largely correct on the technicals but frames several design choices as "the spec is WRONG" when they are in fact legitimate alternatives that diverge from gem5. The key tension: the review asserts three new architectural mandates (checkpoints MANDATORY for CL, forward replay replaces backward undo, `fe_branch_confidence_high` gating) that **reverse the round-1 decision** which explicitly deferred checkpoints to RTL (CONTEXT.md Known Gap #17; RenameMap §4.8 "optional, deferred to RTL"). The user's task framing confirms the user wants these mandates adopted, so this response treats them as accepted policy and recommends the corresponding spec edits — while explicitly recording the reversal so CONTEXT.md and the sibling specs can be reconciled.

**Key cross-block conflicts and recommended resolutions:**

| # | Conflict | Recommendation |
|---|----------|----------------|
| X1 | Forward replay (review) vs backward undo (current spec + gem5 C++ `rename.cc:933-988` + gem5 ref §8.4) | **ACCEPT forward replay** because checkpoints are now mandated. This requires coordinated edits to ROB spec (remove `rob_squash_walk_prev_phys_reg`), Commit spec (derive `prevPhysReg` from `arch_map` read-before-update), and O3_Control §3.4 (rewrite Stage 1). Document as a conscious deviation from gem5. |
| X2 | 1-cycle registered save (ADR 0003) vs multi-cycle background save (gem5 ref §2.11) | **KEEP ADR 0003's 1-cycle for CL.** The CL model uses Pure Pending-Process Pattern (immediate-update Python arrays, not behavioral SRAM), so a 1-cycle save is a single Python dict copy — realistic. The SRAM port-width budget is an RTL derivation concern, NOT a CL-level spec item. Add a note pointing to the gem5 ref's `CkptSaveWidth`/`CkptRestoreWidth` for RTL. |
| X3 | `fe_branch_confidence_high` polarity vs gem5 ref `SkipLowConfidence` policy | **ACCEPT the review's polarity** (skip save when confidence HIGH). It is the inverse of gem5 ref's `SkipLowConfidence` (skip save when confidence LOW) but is the more sensible heuristic for limited checkpoint slots: spend slots on branches likely to mispredict. Document the deviation. |
| X4 | Checkpoint per-slot state ownership | **CONFIRM RenameMap §3.4 already stores `ckpt_map`/`ckpt_seqNum`/`ckpt_tid`/`ckpt_valid`.** The review's C1(a) claim that these are "missing" is partially incorrect at the system level — they exist in RenameMap, but Rename lacks the CAM-lookup and slot-allocation logic that consumes them. Add the consumer-side logic to Rename §3.9. |

**Mandatory vs deferred — the central architectural decision:**

The round-2 review's position that "checkpoints are MANDATORY for CL" **reverses** round-1 (which deferred to RTL per CONTEXT.md #17 and RenameMap §4.8). This response accepts the reversal per the user's task description, but flags that:
- CONTEXT.md Known Gap #17 must be updated (no longer "deferred"; becomes "spec correct, impl must add checkpoint initiation").
- RenameMap §4.8 and FreeList §2.4 must remove "optional, deferred to RTL" labels.
- A new ADR (0005) should record the reversal and the forward-replay decision, since both are hard-to-reverse and supersede round-1.

**Forward replay vs backward undo — is forward replay the right choice?**

Under the checkpoint mandate, **yes**. Rationale:
- gem5's backward undo walks squashed entries (up to `ROBSize = 256` entries); forward replay walks survivors (bounded by `SquashCheckpointInterval = 32`). For a branch mispredict near the ROB tail, forward replay is ~8× cheaper.
- Forward replay uses `newPhysReg` only, allowing removal of `prev_phys_reg` from the ROB entry (saves `PhysRegIdWidth × MaxDestRegs × ROBSize` bits per thread).
- Commit can derive `prevPhysReg` from `arch_map[arch]` read-before-`setEntry`, which is already the natural commit-time sequence.

But: forward replay is **not free**. It requires (a) checkpoints to exist, (b) Commit spec change to derive prevPhysReg, (c) ROB spec change to drop `prev_phys_reg` from walk interface, (d) O3_Control §3.4 rewrite. These are cross-block and must be coordinated.

**SRAM port-width budget at CL level?** No. The CL model uses Pure Pending-Process Pattern (immediate-update arrays) per CONTEXT.md, not behavioral SRAM. Specifying SRAM port widths in the CL spec is over-specification that would constrain the PyMTL3 model without functional benefit. The gem5 ref's `CkptSaveWidth`/`CkptRestoreWidth` parameters and the 448-entry-wide write-port analysis belong in the RTL derivation. Add a one-line note in Rename §3.9 pointing to the gem5 ref for RTL port-budget guidance.

**Pre-rename capture vs post-rename capture?** Pre-rename is correct and gem5-aligned (gem5 ref §2.11: "captures the architectural state **before** the trigger instruction's destination registers are renamed"). With ADR 0003's 1-cycle stall, pre-rename capture is the natural sequencing: detect branch → stall → save → resume → rename branch. ACCEPT.

---

## 2. Issue-by-Issue Analysis

### C1 — Checkpoint mechanism underspecified

**Validity: VALID (under the checkpoint mandate).**

The review's five sub-items checked against the specs:

| Sub-item | Status | Evidence |
|----------|--------|----------|
| (a) Per-slot `ckpt_seqnum`/`ckpt_tid`/`ckpt_valid` | **PARTIALLY VALID** — already in RenameMap §3.4 (lines 167-170) and FreeList §3.2 (`ckpt_valid[slot]`). The review's claim "spec defines none of these" is true for the Rename spec but false at the system level. The gap is that Rename never reads/uses them. | RenameMap_Block_Spec.md:163-176 |
| (b) CAM lookup algorithm | **VALID** — not specified anywhere. Rename §3.9 only says "if a checkpoint with `ckpt_seqNum <= squash_seq_num` exists" without describing the search. | Rename_Block_Spec.md:488 |
| (c) Circular next-free slot allocation | **VALID** — not specified. RenameMap §4.8 mentions "oldest checkpoint is overwritten" (eviction) but not circular next-free allocation. These are different policies: circular-next-free is simpler (no age tracking), eviction-oldest requires age comparison. The review asks for circular-next-free; RenameMap §4.8 specifies oldest-eviction. **Conflict to resolve.** | RenameMap_Block_Spec.md:304 |
| (d) Invalidation after restore (LIFO) | **VALID** — not specified. Required for nested mispredict recovery. | — |
| (e) SRAM port-width budget for 1-cycle save | **PARTIALLY VALID** — the budget concern is real for RTL but not for CL (Pure Pending-Process Pattern). ADR 0003 already decided 1-cycle registered save. The right resolution is: keep 1-cycle for CL, add a note that RTL must size write ports or adopt `CkptSaveWidth` multi-cycle. | ADR 0003 |

**Recommendation: ACCEPT WITH MODIFICATION.**
- Add consumer-side logic to Rename §3.9: CAM lookup, slot allocation, invalidation.
- **Resolve the slot-allocation policy conflict** in favor of circular-next-free (simpler, no age tracking needed since invalidation-after-restore handles LIFO). Update RenameMap §4.8 to match (remove "oldest evicted" language; replace with "circular next-free; `rmap_ckpt_overflow` pulses when wrapping past a still-valid slot — implementation choice: either stall or evict the oldest").
- Do NOT add SRAM port-width budget to the CL spec; add a one-line RTL-derivation note.
- Note that per-slot state storage already lives in RenameMap §3.4 / FreeList §3.2; Rename is the consumer.

**Is 1-cycle save realistic for 448+ entries?** For the CL model: yes (Python dict copy, ~448 elements). For RTL: no, this requires either (a) wide multi-port SRAM (448 write ports in one cycle is infeasible), (b) banked multi-cycle save with `CkptSaveWidth` parameter (gem5 ref §2.11 model), or (c) a snapshot register file that is copied in parallel. ADR 0003's 1-cycle decision is a CL-level simplification that must be revisited at RTL. Add this note to §3.9.

---

### C2 — Recovery mechanism: backward undo → forward replay

**Validity: PARTIALLY VALID.**

The review's claim that the spec describes backward undo is correct (Rename §3.8 lines 456-470, §1.7 line 165, §5.2 lines 566-570). The review's claim that backward undo is "OBSOLETE" and "WRONG" is **not supported by gem5**:

- gem5 C++ `doSquash()` at `rename.cc:933-988` implements backward undo via `historyBuffer` walk (begin()=newest → end()=oldest), applying `setEntry(archReg, prevPhysReg)`.
- gem5 ref §8.4 (lines 3182-3202) explicitly specifies the same backward-undo walk and justifies the direction (lines 988-996): "ensures the last `setEntry` call for that arch register comes from the entry closest to the squash point... carries the correct pre-squash `prev_phys_reg`."
- The current CL spec is consistent with both.

So the spec is NOT "wrong" relative to gem5. The review is proposing a **new algorithm** (forward replay) that becomes attractive **only because** checkpoints are now mandated. The review conflates "different from the proposed new design" with "wrong."

**However**, under the checkpoint mandate, forward replay is the better choice (see Executive Summary). The review's 3-phase description is technically sound:
- Phase 1: checkpoint restore (atomic with FreeList, same slot ID) ✓
- Phase 2: forward replay of survivors (`ckpt_seqNum < seqNum <= SQ`, oldest→youngest, `setEntry(arch, newPhysReg)`) ✓ — squashed entries skipped
- Phase 3: free collection of squashed (`seqNum > SQ`, push `newPhysReg` to FIP, scoreboard set) ✓

**Cross-block impacts the review did not fully enumerate:**
1. **ROB spec §1.4 (line 60-61)**: `rob_squash_walk_prev_phys_reg` must be REMOVED from the walk interface. ROB §2.1 (line 197) `prev_phys_reg[MaxDestRegs]` field must be REMOVED from the ROB entry.
2. **Commit spec §3.4 step 3** (line 280): "push `prevPhysReg` to FreeList" must change to "read `arch_map[arch]` BEFORE `setEntry`, use that as `prevPhysReg`."
3. **O3_Control §3.4 Stage 1** (lines 280-289): full rewrite from backward undo to 3-phase forward replay.
4. **Rename §1.7 walk direction** (line 165): change from "tail → squash point" to "Phase 2: checkpoint+1 → squash point (oldest→youngest); Phase 3: squash point+1 → tail (any direction)."
5. **RenameMap §4.6** (lines 268-276): update squash recovery description to match.

**Recommendation: ACCEPT WITH MODIFICATION.** Adopt forward replay, but:
- Correct the review's framing: the current spec is gem5-aligned, not "wrong."
- Record the decision in a new ADR 0005 (forward replay + checkpoint mandate).
- Enumerate ALL cross-block edits (5 specs affected, listed above).
- Keep a note that gem5 uses backward undo via `historyBuffer` (`rename.cc:933-988`), so cross-readers of the C++ must be aware of the deviation.

---

### C3 — Checkpoint save conditions + pre-rename timing + ROB field change

**Validity: VALID (under the checkpoint mandate), with one sub-item needing user input.**

**Save conditions (4 triggers):**
1. Conditional branch — SKIP if `fe_branch_confidence_high[tid]` ✓ (sensible heuristic; see X3 in Executive Summary for polarity deviation from gem5 ref `SkipLowConfidence`)
2. Indirect branch — ALWAYS save ✓ (indirect branches are hard to predict)
3. Interval counter reaches `SquashCheckpointInterval` — ALWAYS save ✓ (safety net; matches gem5 ref §2.11 and RenameMap §4.8)
4. Serialization point — ALWAYS save ✓ (ROB draining = known-good state; matches Rename §3.9 line 486)

The first three triggers are partially present in RenameMap §4.8 (which lists conditional branch, indirect branch, interval). Serialization is in Rename §3.9 line 486 but NOT in RenameMap §4.8 — a cross-spec inconsistency to fix.

**Pre-rename capture timing:** VALID and gem5-aligned (gem5 ref §2.11: "captures the architectural state **before** the trigger instruction's destination registers are renamed"). The sequencing (detect → stall → save → resume → rename) is natural under ADR 0003's 1-cycle stall. ACCEPT.

**`fe_branch_confidence_high[MaxThreads]` signal:** VALID new interface requirement. Must be added to:
- Rename §1.1 (Decode → Rename) or a new §1.10 (Frontend → Rename) — this is a Frontend-sourced signal, not on the backward bus.
- §4.2 timing table (registered Frontend → Rename input, valid in Phase 1).
- O3_Control §5.2/§5.3 (confirm whether it rides the backward bus or is point-to-point Frontend→Rename). Recommendation: point-to-point, NOT on the shared backward bus (it is a per-branch quality hint, not a recovery/stall signal).

**ROB field change (REMOVE `robii_prev_phys_reg`, ADD 1-bit `robii_allocated_new`):**
- REMOVE `prev_phys_reg` from ROB: VALID under forward replay (Phase 2/3 use `newPhysReg` only). Also requires Commit to derive prevPhysReg from `arch_map` (see C2 cross-block impacts).
- ADD `robii_allocated_new` 1-bit flag: VALID — needed because stores/branches may not allocate a new physical register (no dest, or dest is a non-renameable misc reg). Without this flag, Phase 3 free collection would incorrectly push a stale `newPhysReg` to FIP. This is a sound addition.

**Recommendation: ACCEPT WITH MODIFICATION.**
- Adopt all 4 save conditions with the confidence gating.
- Adopt pre-rename capture timing.
- Add `fe_branch_confidence_high[MaxThreads]` as a point-to-point Frontend→Rename signal (not on backward bus).
- Adopt the ROB field change (`robii_prev_phys_reg` removed, `robii_allocated_new` added).
- Reconcile RenameMap §4.8 with Rename §3.9 trigger lists (add serialization to RenameMap §4.8).
- **User input needed**: confirm the `fe_branch_confidence_high` polarity (skip-on-high vs skip-on-low). This response recommends skip-on-high (review's proposal) as the more sensible heuristic for limited checkpoint slots, but it deviates from gem5 ref `SkipLowConfidence`.

---

### M1 — `rmap_bypass_stall` not checked in rename loop

**Validity: VALID — clear spec bug.**

`rmap_bypass_stall` is declared in Rename §1.3 (line 80) and RenameMap §2.1 (line 77) as a consumed input, but the §3.2 rename loop pseudocode never tests it. Confirmed by grep: only 2 occurrences in the Rename spec (declaration + §1.3 note) and 1 in RenameMap.

**Recommendation: ACCEPT.** Add a pre-loop check in §3.2:
```
if rmap_bypass_stall:
    blockThisCycle = true; block(tid); return
```
This must be the FIRST check in the rename loop (before FreeList pre-check), because a saturated bypass buffer means pending writes from the previous cycle have not yet committed to the spec_map — proceeding would drop or mis-order writes.

---

### m1 — `RmapSquashWidth` undefined

**Validity: VALID.**

`N_squash = RmapSquashWidth × MaxDestRegs` (Rename §1 line 16) references `RmapSquashWidth`, which is not in §7. `SquashWidth` is defined (default 8). The round-1 resolution (CONTEXT.md "Cross-Block Signal Additions") explicitly set `N_squash = RmapSquashWidth × MaxDestRegs` (was `SquashWidth × MaxDestRegs`), implying `RmapSquashWidth` is a distinct parameter — but it was never added to §7.

**Recommendation: ACCEPT.** Define `RmapSquashWidth = SquashWidth` in §7 with a note: "Defaults to `SquashWidth`; may be set smaller when the RenameMap `set_req` port width is narrower than the ROB walk beat width (see RenameMap §7 skid buffer note)."

---

### m2 — IEW block (`stalls.iew`) not shown in control flow

**Validity: VALID — minor.**

`bc_iew_block`/`bc_iew_unblock` are in §1.9, `stalls[tid].iew` is in §2.1, but neither §3.2 nor §6.3 shows the transition to `Blocked`. gem5 `checkStall()` at `rename.cc:1283` checks `stalls.iew` first.

**Recommendation: ACCEPT.** Add to §3.1 Phase 1: "If `stalls[tid].iew` is asserted, enter `Blocked` and assert `bc_rename_block[tid]` (matches gem5 `checkStall()` at `rename.cc:1283`)."

---

### m3 — `resumeSerialize` setting condition missing seqNum check

**Validity: VALID — confirmed against C++.**

gem5 `rename.cc:387-399`:
```cpp
} else if (renameStatus[tid] == SerializeStall) {
    if (serializeInst[tid]->seqNum <= squash_seq_num) {
        resumeSerialize = true;
    } else {
        resumeSerialize = false;
        toDecode->renameUnblock[tid] = 1;
        serializeInst[tid] = NULL;
    }
}
```

Rename §3.8 step 2 says "Save previous state into `resumeSerialize[tid]`" without the seqNum survival check.

**Recommendation: ACCEPT.** Update §3.8 step 2: "Set `resumeSerialize[tid] = true` only if `serializeInst[tid]->seqNum <= squash_seq_num` (the serializing instruction survives the squash); otherwise clear `resumeSerialize[tid]`, null `serializeInst[tid]`, and assert `bc_rename_unblock[tid]`."

---

### m4 — `SerializeStall` exit state should always be `Unblocking`

**Validity: VALID — confirmed against C++.**

gem5 `rename.cc:1425`: `renameStatus[tid] = Unblocking;` (unconditional, then `unblock()` transitions to Running if skid empty). Direct `SerializeStall → Running` does not exist in C++.

Rename §6.3 FSM table lists "Running / Unblocking" as the exit state; §3.6 step 5 implies direct exit.

**Recommendation: ACCEPT.** Change §6.3 SerializeStall exit row next-state to always `Unblocking`. Add note: "`unblock()` transitions to `Running` if `skidBuffer[tid]` is empty (gem5 `rename.cc:1425-1427`); otherwise stays in `Unblocking` to drain the skid buffer."

---

### m5 — `loadsInProgress`/`storesInProgress` increments not in pseudocode

**Validity: VALID — minor.**

§3.2 line 357 mentions `instsInProgress` increment but not LSQ counters. gem5 increments at `rename.cc:748-752` (per `rename()` call) and decrements at `rename.cc:470-471` (per `dispatched` from IEW).

**Recommendation: ACCEPT.** Add to §3.2 shadow-counter note: "Increment `instsInProgress[tid]` on every successful ROB insert; `loadsInProgress[tid]` for loads, `storesInProgress[tid]` for stores/atomics. Decrement `instsInProgress` by `bc_dispatched_to_*` from IEW; `loadsInProgress` by `bc_dispatched_to_lq`; `storesInProgress` by `bc_dispatched_to_sq`."

---

### m6 — `wroteToTimeBuffer` not asserted during squash walk

**Validity: VALID — minor.**

§2.2 defines `wroteToTimeBuffer` but §3.8 does not assert it during the squash walk. gem5 ref §2.14 notes squash recovery activity should assert the flag to prevent CPU descheduling.

**Recommendation: ACCEPT.** Add to §3.8: "Assert `wroteToTimeBuffer = true` whenever `renameStatus[tid] == Squashing` and the walk produces any output (`rmap_set_req`, `cmt_fip_write`, or `sq_sb_set_req`)."

---

### m7 — NOP IQ-bypass interaction with capacity check

**Validity: VALID — minor, performance only.**

§3.2 line 294 `min_free = min(bc_free_rob_entries, bc_free_iq_entries)` counts NOPs against IQ capacity, but §1.1 line 41 says NOPs bypass IQ. This is a conservative overestimate (premature block), not a correctness bug.

**Recommendation: ACCEPT.** Add a note to §3.2: "NOPs do not consume IQ entries (§1.1, §3.7). The `min_free` calculation conservatively counts all instructions against IQ capacity; a more precise implementation would subtract `count(NOPs in bundle)` from the IQ demand. This is a performance optimization, not a correctness issue."

---

### m8 — FSM table missing transitions to Squashing + checkpoint-save stall arc

**Validity: VALID — minor.**

§6.3 lists `Running/Idle → Squashing` but not `Blocked/Unblocking/SerializeStall → Squashing`. §3.8 prose covers the behavior. Also missing: the checkpoint-save stall arc (pre-rename capture stall from C3).

**Recommendation: ACCEPT.** Add rows to §6.3:
- `Blocked → Squashing` (save `resumeUnblocking`)
- `Unblocking → Squashing` (save `resumeUnblocking`)
- `SerializeStall → Squashing` (save `resumeSerialize` per m3 condition)
- Add a note on the checkpoint-save stall: "Pre-rename capture stall (§3.9) is a within-`Running` stall, not a separate FSM state. `renameStatus[tid]` remains `Running`; `blockThisCycle` is asserted and the bundle is held."

---

### m9 — Checkpoint signal naming inconsistency + `fe_branch_confidence_high` not in interface

**Validity: VALID — minor.**

Naming inconsistency: Rename §1.3 uses `rmap_ckpt_id` (line 87) and `rmap_ckpt_save_id` (line 90) / `rmap_ckpt_restore_id` (line 93) — mixing `_id` and `_save_id`/`_restore_id`. FreeList uses `fl_ckpt_save_id`/`fl_ckpt_restore_id` consistently. Round-1 resolution (CONTEXT.md "Checkpoint Conventions") adopted `_ckpt_` infix + `_done` verb, but did not standardize the ID field naming.

`fe_branch_confidence_high[MaxThreads]` is not in any interface table.

**Recommendation: ACCEPT.**
- Standardize on `rmap_ckpt_save_id` / `rmap_ckpt_restore_id` (matches FreeList). Remove the bare `rmap_ckpt_id` row; keep `rmap_ckpt_tid` (used for both save and restore).
- Add `fe_branch_confidence_high[MaxThreads]` to §1.1 (or new §1.10 "Frontend → Rename") as a registered input, 1 bit per thread.

---

### m10 — SMT thread arbitration policy parameter missing

**Validity: VALID — minor.**

§3.2 mentions round-robin but §7 has no `RenameArbPolicy` parameter. Masked by `MaxThreads=1` default.

**Recommendation: ACCEPT.** Add to §7: `RenameArbPolicy | RoundRobin | SMT thread selection policy (RoundRobin or PriorityOrder). Masked by MaxThreads=1.`

---

### m11 — SerializeInst re-queue queue selection not specified

**Validity: VALID — confirmed against C++.**

gem5 `rename.cc:1435-1438`:
```cpp
if (!skidBuffer[tid].empty()) {
    skidBuffer[tid].push_front(serial_inst);
} else {
    insts[tid].push_front(serial_inst);
}
```

§3.6 step 5 says "re-queue the instruction at the front of the rename input" without specifying which queue.

**Recommendation: ACCEPT.** Update §3.6 step 5: "Re-queue `serializeInst[tid]` to `skidBuffer[tid].push_front()` if `skidBuffer[tid]` is non-empty, else `insts[tid].push_front()` (gem5 `rename.cc:1435-1438`)."

---

### m12 — `Running → Idle` transition not in FSM table

**Validity: VALID — minor.**

§6.2 mentions "no work → Idle" but §6.3 does not enumerate it.

**Recommendation: ACCEPT.** Add row to §6.3: `Running | insts[tid] empty and no squash/block | Idle | —`.

---

## 3. Cross-Block Conflict Resolutions

### X1 — Recovery algorithm (forward replay vs backward undo)

**Affects:** Rename §1.7, §3.8, §5.2; ROB §1.4, §2.1; Commit §3.4; O3_Control §3.4; RenameMap §4.6.

**Resolution:** Adopt forward replay (per C2). Coordinated edits:
- **Rename §1.7**: Replace walk-direction text. Phase 2 walks `ckpt_seqNum+1 → SQ` (oldest→youngest); Phase 3 walks `SQ+1 → tail` (any direction).
- **Rename §3.8**: Rewrite pseudocode to 3-phase.
- **ROB §1.4**: Remove `rob_squash_walk_prev_phys_reg` from walk interface.
- **ROB §2.1**: Remove `prev_phys_reg[MaxDestRegs]` field from ROB entry.
- **Commit §3.4 step 3**: Change `prevPhysReg` source from ROB field to `arch_map[arch]` read-before-`setEntry`.
- **O3_Control §3.4 Stage 1**: Rewrite from backward undo to 3-phase forward replay.
- **RenameMap §4.6**: Align squash recovery description.

**More hardware-friendly proposal:** Forward replay (review's proposal) is more hardware-friendly than backward undo for designs with checkpoints — it walks fewer entries (survivors bounded by `SquashCheckpointInterval` vs squashed up to `ROBSize`) and uses a single register field (`newPhysReg`) instead of two. The cost is checkpoint SRAM (~4.2 KB per gem5 ref §2.11 estimate), which is modest.

### X2 — Checkpoint save timing (1-cycle vs multi-cycle)

**Affects:** Rename §3.9; ADR 0003; gem5 ref §2.11.

**Resolution:** Keep ADR 0003's 1-cycle registered save for the CL model. The CL model's Pure Pending-Process Pattern makes 1-cycle save a Python dict copy — realistic. For RTL, add a note pointing to gem5 ref §2.11's `CkptSaveWidth`/`CkptRestoreWidth` multi-cycle model. Do NOT add SRAM port-width budget to the CL spec (it is an RTL derivation detail).

### X3 — `fe_branch_confidence_high` polarity

**Affects:** Rename §3.9; O3_Control §5.2/§5.3 (new signal).

**Resolution:** Adopt the review's skip-on-high polarity (skip checkpoint save when `fe_branch_confidence_high[tid]` is asserted). This deviates from gem5 ref's `SkipLowConfidence` (skip-on-low) but is the more sensible heuristic for limited checkpoint slots. Document the deviation. Signal is point-to-point Frontend→Rename (not on backward bus).

### X4 — Slot allocation policy (circular-next-free vs oldest-eviction)

**Affects:** Rename §3.9 (new); RenameMap §4.8 (existing).

**Resolution:** Adopt circular-next-free allocation (review's C1(c) request). Update RenameMap §4.8 to replace "oldest checkpoint is overwritten" with "circular next-free slot; on wrap-around past a still-valid slot, either stall or evict the oldest (implementation choice). `rmap_ckpt_overflow` pulses on wrap-around." This is simpler than age-tracked eviction and pairs naturally with the invalidation-after-restore logic (LIFO consumption makes wrap-around past valid slots rare).

### X5 — O3_Control §3.4 squash recovery flow

**Affects:** O3_Control §3.4 Stage 1.

**Resolution:** Rewrite Stage 1 to 3-phase forward replay (per X1). Stages 2-4 (ROB mark, Commit drain, silent retire) remain Commit-owned and unchanged.

---

## 4. Hardware Adaptation Assessment

| Deviation from gem5 | Source | Sensible adaptation or spec bug? | Verdict |
|---------------------|--------|-----------------------------------|---------|
| Forward replay replaces backward undo | Review C2 | **Sensible adaptation** — requires checkpoint mandate; more efficient for large ROBs. gem5 uses `historyBuffer` walk (`rename.cc:933-988`); the CL spec eliminated `historyBuffer` (fields moved to ROB), making the ROB-walk form the natural equivalent. Forward replay is the next evolution under checkpoints. | ACCEPT (under checkpoint mandate) |
| `robii_prev_phys_reg` removed from ROB | Review C3 | **Sensible adaptation** — under forward replay, `prevPhysReg` is not needed by Rename. Commit derives it from `arch_map[arch]` read-before-update, which is already the natural commit sequence. Saves `PhysRegIdWidth × MaxDestRegs × ROBSize` bits/thread of ROB SRAM. | ACCEPT (under forward replay) |
| `robii_allocated_new` 1-bit flag added | Review C3 | **Sensible adaptation** — needed to distinguish instructions that allocated a new physical register from those that did not (stores/branches with no renameable dest). Prevents Phase 3 from pushing stale `newPhysReg` to FIP. | ACCEPT |
| `fe_branch_confidence_high` gating | Review C3 | **Sensible adaptation** — implements a confidence-based skip policy. Polarity (skip-on-high) deviates from gem5 ref `SkipLowConfidence` (skip-on-low) but is the better heuristic for limited checkpoint slots. | ACCEPT (note polarity deviation) |
| 1-cycle registered checkpoint save | ADR 0003 | **Sensible adaptation for CL** — Pure Pending-Process Pattern makes 1-cycle save a Python dict copy. For RTL, this requires wide SRAM write ports or multi-cycle save with `CkptSaveWidth`. ADR 0003 is CL-correct; RTL must revisit. | ACCEPT for CL; note RTL revisit |
| Pre-rename capture timing | Review C3 | **gem5-aligned** — gem5 ref §2.11 explicitly says "captures the architectural state before the trigger instruction's destination registers are renamed." | ACCEPT |
| Checkpoints MANDATORY for CL | Review C1 (implicit) | **Architectural reversal** — reverses round-1 decision (deferred to RTL per CONTEXT.md #17). User has confirmed the reversal. Requires updating CONTEXT.md, RenameMap §4.8, FreeList §2.4 to remove "deferred to RTL" labels. | ACCEPT (record reversal in new ADR 0005) |

---

## 5. Architectural Decisions Requiring User Input

### D1 — Confirm checkpoint mandate reversal (BLOCKING)

The round-2 review asserts checkpoints are MANDATORY for CL, reversing round-1's "deferred to RTL" (CONTEXT.md #17, RenameMap §4.8, FreeList §2.4). The user's task description confirms this, but the reversal should be recorded in a new ADR 0005 and propagated to:
- CONTEXT.md Known Gap #17 (status: no longer "deferred"; becomes "spec correct, impl must add checkpoint initiation").
- RenameMap §4.8 (remove "optional, deferred to RTL" label).
- FreeList §2.4 (remove "optional" label from checkpoint interface).

**User action:** Confirm the reversal and authorize ADR 0005.

### D2 — Confirm forward replay (BLOCKING)

Forward replay requires removing `prev_phys_reg` from the ROB and changing Commit to derive `prevPhysReg` from `arch_map`. This is a cross-block change affecting 5 specs. The alternative (keep backward undo even with checkpoints) is viable: walk squashed entries from tail to checkpoint+1, applying `setEntry(arch, prevPhysReg)`. This keeps the ROB field and avoids the Commit change, but walks more entries (up to `ROBSize` vs `SquashCheckpointInterval`).

**User action:** Confirm forward replay (recommended) or keep backward undo with checkpoint acceleration.

### D3 — Confirm `fe_branch_confidence_high` polarity (NON-BLOCKING)

Review proposes skip-on-high (skip checkpoint save for high-confidence branches). gem5 ref `SkipLowConfidence` is skip-on-low. These are opposite heuristics:
- Skip-on-high (review): spend checkpoints on risky (low-confidence) branches. Better when checkpoint slots are scarce.
- Skip-on-low (gem5 ref): spend checkpoints on confident branches; rely on interval checkpoint for low-confidence. Better when save bandwidth is the bottleneck.

**User action:** Confirm skip-on-high (recommended for limited checkpoint slots) or adopt skip-on-low (gem5 ref aligned).

### D4 — Confirm slot allocation policy (NON-BLOCKING)

Circular-next-free (review C1(c), simpler) vs oldest-eviction (RenameMap §4.8, requires age tracking). Under invalidation-after-restore (LIFO consumption), wrap-around past valid slots is rare, making circular-next-free safe.

**User action:** Confirm circular-next-free (recommended) or oldest-eviction.

### D5 — Confirm `fe_branch_confidence_high` signal path (NON-BLOCKING)

Point-to-point Frontend→Rename (recommended; it is a per-branch quality hint) or on the shared backward bus (O3_Control §5.3).

**User action:** Confirm point-to-point.

---

## 6. Spec Change Inventory

Concrete section-by-section edits to `Rename_Block_Spec.md`:

### §1.1 — Decode → Rename fields
- No change (the `fe_branch_confidence_high` signal is a separate Frontend→Rename input, not part of `decode_to_rename`).

### §1.3 — Rename ↔ RenameMap
- **m9**: Rename `rmap_ckpt_id` → remove; keep `rmap_ckpt_save_id` / `rmap_ckpt_restore_id` for consistency with FreeList.
- **C1**: Add note: "Per-slot checkpoint metadata (`ckpt_seqNum`/`ckpt_tid`/`ckpt_valid`) is stored in RenameMap §3.4 and FreeList §3.2. Rename is the consumer: it performs CAM lookup, slot allocation, and invalidation (see §3.9)."

### §1.7 — Rename ↔ ROB: Squash Recovery Walk
- **C2**: Replace walk-direction text (line 165). New text:
  > "Walk direction: Phase 2 (forward replay of survivors) walks `ckpt_seqNum+1 → SQ` (oldest→youngest), applying `setEntry(arch, newPhysReg)`. Phase 3 (free collection of squashed) walks `SQ+1 → tail` (any direction), pushing `newPhysReg` to FIP. Squashed instructions are SKIPPED in Phase 2."
- **C3**: Remove `rob_squash_walk_prev_phys_reg` row (line 160). Add `rob_squash_walk_allocated_new[SquashWidth][MaxDestRegs]` (1-bit flag per dest).

### §1.9 — Backward Control Bus
- No change (`fe_branch_confidence_high` is NOT on the backward bus per D5).

### §1.10 (NEW) — Frontend → Rename: Branch Confidence
- **C3**: Add new subsection:
  | Signal | Width | Description |
  |--------|-------|-------------|
  | `fe_branch_confidence_high[MaxThreads]` | MaxThreads | Per-thread 1-bit branch-confidence hint. Asserted when the current bundle's conditional branch is high-confidence (skip checkpoint save). Valid in Phase 1 when a conditional branch is in the bundle. Registered Frontend→Rename input. |

### §2.2 — Global State
- **m6**: Add note to `wroteToTimeBuffer` row: "Asserted whenever `renameStatus[tid] == Squashing` and the walk produces any output."

### §3.1 — Per-Cycle Phase Ordering
- **m2**: Add to Phase 1: "If `stalls[tid].iew` is asserted, enter `Blocked` and assert `bc_rename_block[tid]` (gem5 `rename.cc:1283`)."
- **m8**: Add note on checkpoint-save stall: "Pre-rename capture stall (§3.9) is a within-`Running` stall; `renameStatus[tid]` remains `Running`, `blockThisCycle` is asserted."

### §3.2 — Thread Selection and Rename Loop
- **M1**: Add as FIRST check in `renameLoop(tid)`:
  ```
  if rmap_bypass_stall:
      blockThisCycle = true; block(tid); return
  ```
- **m5**: Expand shadow-counter note to include `loadsInProgress`/`storesInProgress` increments/decrements.
- **m7**: Add note on NOP IQ-bypass conservative accounting.

### §3.6 — Serialization Handling
- **m4**: Update step 5: "Set `renameStatus[tid] = Unblocking` (always; gem5 `rename.cc:1425`). `unblock()` transitions to `Running` if `skidBuffer[tid]` is empty."
- **m11**: Specify re-queue: "Re-queue to `skidBuffer[tid].push_front()` if non-empty, else `insts[tid].push_front()` (gem5 `rename.cc:1435-1438`)."

### §3.8 — Squash Recovery
- **C2**: Full rewrite of the walk pseudocode to 3-phase forward replay:
  ```
  // Phase 1: Checkpoint restore (atomic with FreeList, same slot ID)
  ckpt_slot = CAM_lookup(tid, squash_seq_num)  // §3.9
  if ckpt_slot found:
      rmap_ckpt_restore_valid = 1; rmap_ckpt_restore_id = ckpt_slot
      fl_ckpt_restore_valid = 1; fl_ckpt_restore_id = ckpt_slot
      stall until rmap_ckpt_restore_done && fl_ckpt_restore_done
      invalidate_younger_checkpoints(tid, ckpt_slot)  // §3.9
  else:
      // No checkpoint: full ROB walk backward undo (fallback)
      // ... (keep existing backward-undo walk as fallback)

  // Phase 2: Forward replay of SURVIVING entries (ckpt_seqNum < seqNum <= SQ)
  // Walk OLDEST → YOUNGEST. Apply setEntry(arch, newPhysReg).
  for each walked entry with ckpt_seqNum < seqNum <= SQ:
      for d in 0..num_dests-1:
          if allocated_new[d]:
              rmap_set_req(arch_reg[d], new_phys_reg[d])

  // Phase 3: Free collection of SQUASHED entries (seqNum > SQ)
  // Walk any direction. Push newPhysReg to FIP; mark scoreboard.
  for each walked entry with seqNum > SQ:
      for d in 0..num_dests-1:
          if allocated_new[d]:
              cmt_fip_write_valid = 1
              cmt_fip_write_phys_reg = new_phys_reg[d]
              sq_sb_set_req_valid = 1
              sq_sb_set_phys_reg = new_phys_reg[d]
  ```
- **m3**: Update step 2: "Set `resumeSerialize[tid] = true` only if `serializeInst[tid]->seqNum <= squash_seq_num`; else clear and null (gem5 `rename.cc:387-399`)."
- **m6**: Add `wroteToTimeBuffer = true` assertion during walk.

### §3.9 — Checkpoint Save / Restore
- **C1**: Remove "Optional, deferred to RTL" from header. Add subsections:
  - **Per-slot state** (consumer-side): "Rename maintains a shadow of `ckpt_seqNum[slot]`/`ckpt_tid[slot]`/`ckpt_valid[slot]` (stored in RenameMap §3.4) for CAM lookup. These are read-only views; RenameMap is the owner."
  - **CAM lookup**: "On squash, parallel search across `NumCheckpoints` slots for the largest `ckpt_seqNum` where `ckpt_valid[slot]==1 AND ckpt_tid[slot]==tid AND ckpt_seqNum[slot]<=SQ`. Priority encoder selects the max among matching slots."
  - **Slot allocation**: "Circular next-free pointer. On wrap-around past a still-valid slot, either stall or evict the oldest (implementation choice). `rmap_ckpt_overflow` pulses on wrap-around."
  - **Invalidation after restore**: "After restoring checkpoint N, clear `ckpt_valid[slot]` for all slots with `ckpt_seqNum > N.seqNum` and `ckpt_tid == tid` (LIFO for nested mispredict recovery)."
- **C3**: Replace save triggers with the 4-condition list:
  1. Conditional branch — SKIP if `fe_branch_confidence_high[tid]` asserted.
  2. Indirect branch — ALWAYS save.
  3. Interval counter reaches `SquashCheckpointInterval` — ALWAYS save (overrides confidence).
  4. Serialization point — ALWAYS save.
- **C3**: Add pre-rename capture timing: "Save sequence: detect trigger → stall Rename → save (atomic with FreeList, same slot ID) → resume → rename trigger instruction. `ckpt_seqNum` = trigger seqNum, state captured BEFORE trigger's dest regs renamed."
- **C2**: Replace "gap walk" description with "Phase 2 forward replay" cross-reference to §3.8.
- **X2**: Add note: "1-cycle registered save is the CL model (ADR 0003). RTL derivation must size checkpoint SRAM write ports or adopt multi-cycle save with `CkptSaveWidth`/`CkptRestoreWidth` (see gem5 ref §2.11). SRAM port-width budget is an RTL detail, not specified at CL level (CL uses Pure Pending-Process Pattern, not behavioral SRAM)."

### §4.2 — Interface Timing Summary
- **C3**: Add row: `fe_branch_confidence_high | Registered (1-cycle), valid Phase 1`.

### §6.3 — State Transition Table
- **m4**: Change SerializeStall exit next-state to always `Unblocking`.
- **m8**: Add rows: `Blocked → Squashing`, `Unblocking → Squashing`, `SerializeStall → Squashing`.
- **m12**: Add row: `Running → Idle` (no work).

### §7 — Design Parameters
- **m1**: Add `RmapSquashWidth | SquashWidth | RenameMap set_req width during squash. Defaults to SquashWidth.`
- **m10**: Add `RenameArbPolicy | RoundRobin | SMT thread selection policy. Masked by MaxThreads=1.`
- **C1**: Confirm `NumCheckpoints` default 8 (already present, line 687) — remove "Optional" from description.

### §8 — (if exists) Reset
- No new reset values (checkpoint per-slot state is owned by RenameMap/FreeList, already reset there).

---

## 7. Positive Observations

- The spec is well-structured with clear interface tables, phase ordering, FSM, and data-flow diagrams.
- The half-cycle ROB boundary (§1.6, §4.1, §4.3) is correctly specified and motivated.
- The `bc_serialize_after_active` deviation from gem5 is clean and well-justified.
- The per-thread `resumeSerialize`/`resumeUnblocking` promotion (fixing gem5's SMT bug) is correctly implemented at the spec level (only the seqNum survival check is missing — m3).
- The FIP-abort ownership resolution (Commit autonomously clears on superseding squash) carries over cleanly to Phase 3 of forward replay.
- The `CombinationalOccupancyReadback` parameter cleanly separates default and fallback modes.
- Conciseness is excellent — no legacy/dead code, no simulator artifacts.

---

## 8. Summary of Recommendations

| Issue | Validity | Recommendation |
|-------|----------|----------------|
| C1 | VALID (under checkpoint mandate) | ACCEPT WITH MODIFICATION — add consumer-side CAM/allocation/invalidation logic; do NOT add SRAM port budget to CL |
| C2 | PARTIALLY VALID (spec is gem5-aligned, not "wrong"; forward replay is the better choice under checkpoints) | ACCEPT WITH MODIFICATION — adopt forward replay; record deviation from gem5 in ADR 0005; coordinate 5-spec edits |
| C3 | VALID | ACCEPT WITH MODIFICATION — adopt 4 conditions, pre-rename capture, `fe_branch_confidence_high`, ROB field change |
| M1 | VALID (clear spec bug) | ACCEPT |
| m1 | VALID | ACCEPT |
| m2 | VALID | ACCEPT |
| m3 | VALID (C++ confirmed) | ACCEPT |
| m4 | VALID (C++ confirmed) | ACCEPT |
| m5 | VALID | ACCEPT |
| m6 | VALID | ACCEPT |
| m7 | VALID (performance only) | ACCEPT |
| m8 | VALID | ACCEPT |
| m9 | VALID | ACCEPT |
| m10 | VALID | ACCEPT |
| m11 | VALID (C++ confirmed) | ACCEPT |
| m12 | VALID | ACCEPT |

**Blocking decisions for user:** D1 (confirm checkpoint mandate reversal), D2 (confirm forward replay).
**Non-blocking decisions:** D3 (confidence polarity), D4 (slot allocation policy), D5 (signal path).

**New ADR recommended:** ADR 0005 — "Checkpoints Mandatory for CL + Forward Replay Recovery Model" — to record the reversal of round-1's "deferred to RTL" decision and the forward-replay algorithm choice, superseding CONTEXT.md Known Gap #17 and RenameMap §4.8 "optional" labeling.
