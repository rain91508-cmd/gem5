# Commit Block CL Spec — Review Report

**Spec under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/Commit_Block_Spec.md`
**Reference specs:**
- gem5 spec: `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_gem5/Commit_Block_Spec.md`
- Upper-level spec: `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/O3_Control_Spec.md`
- C++ reference: `src/cpu/o3/commit.hh`, `src/cpu/o3/commit.cc`
- Sibling specs: `RenameMap_Block_Spec.md`, `Rename_Block_Spec.md`

**Review date:** 2026-06-27 (revised 2026-06-28 to incorporate checkpoint-based forward-replay recovery and architectural-map-read prevPhysReg derivation)

---

## 1. Executive Summary

The CL Commit spec is a well-structured, hardware-oriented specification that adapts gem5's commit stage for cycle-level (CL) modeling. It correctly identifies and removes simulation artifacts (PC event queues, checker, trace functions, statistics), adopts a clean point-to-point interface model (replacing gem5's TimeBuffer), and introduces the ADR 0001 (ROB-owned `youngestSeqNum`) and ADR 0002 (small FIP FIFO with back-pressure) design decisions. The spec is largely consistent with the gem5 C++ implementation and the upper-level O3 Control spec.

This revision of the review reflects a material change in the recovery model: the CL model now **MUST** implement RenameMap + FreeList checkpoints (no longer "deferred to RTL"), and squash recovery is performed by **forward replay** of surviving instructions rather than backward undo from ROB history. Two consequences flow from this change:

1. **Commit derives `prevPhysReg` from the architectural map (`arch_map[arch]`)** at commit time, not from a `prevPhysReg` field stored in the ROB. The ROB only needs to carry `newPhysReg` plus a 1-bit `allocated_new` flag. This converts the per-destination FreeList reclamation into a read-modify-write on the architectural map: read `old_phys` → update mapping → free `old_phys` (only when `newPhysReg != old_phys`, to skip pinned-reuse no-ops).
2. **FIP-based reclamation during squash recovery is no longer the common case.** With checkpoints, Phase 1 (checkpoint restore) atomically returns FreeList to the checkpoint state, Phase 2 (forward replay) re-allocates for surviving instructions, and Phase 3 (FIP free collection for squashed instructions) becomes redundant — their `newPhysReg` entries are already in the free pool returned by Phase 1. FIP free collection remains only as a fallback when no checkpoint exists.

Because of (2), the FIP forward-progress concerns (previously Critical) are reduced in severity: the common recovery path does not depend on FIP drain at all. The issues remain valid for the no-checkpoint fallback path.

The remaining concerns are:

1. **Major (new):** Architectural-map read port for Commit's prevPhysReg derivation. Commit must perform a read-modify-write on `arch_map[arch]` per cycle per destination. The RenameMap spec must define either an explicit combinational read port (`rmap_arch_read_*`) or a write-with-acknowledgment interface that returns the old mapping being replaced.
2. **Major (reduced, was Critical C1):** FIP drain forward-progress — now scoped to the no-checkpoint fallback path. Checkpoints bound the worst-case FIP usage to the checkpoint interval, so the deadlock argument no longer applies to the common path. Still required to be solved for the fallback.
3. **Major (reduced, was Critical C2):** ROB-Rename walk coordination — the forward-replay walk (Phase 2) is bounded by the checkpoint interval (shorter than full ROB walk), reducing coordination complexity. Still required for the fallback path.
4. **Major:** Cross-block signal width inconsistency between `N_fip` (Commit: `SquashWidth × MaxDestRegs`) and `N_squash` (Rename: `RmapSquashWidth × MaxDestRegs`) for the `cmt_fip_write_*` interface, plus `cmt_map_set_ack` width mismatch (1 bit vs `N_commit` bits per RenameMap spec).
5. **Major:** `noCapableFU` / machine-check exception path does not specify that it must traverse the standard fault/trap path (guard check → `cpu_trap()` → `generateTrapEvent()` → `TrapPending`), instead saying simply "raise a machine-check exception and break."
6. **Major:** Missing explicit clearing of `trapPending`, `trapInFlight`, `trapSquash`, and `noSquashFromTC` in the `trapSquash` processing path (§3.7). The state transition table implies the transition but the actions are not enumerated.
7. **Major (new):** Checkpoint save/restore stall awareness in Commit — Rename stalls (no Decode consumption, no commits processed for that thread) during checkpoint save and restore cycles. Commit must respect this new stall condition even though its existing `commitStatus != ROBSquashing` gating already covers the restore case.
8. **Minor:** Several normal-commit actions from gem5 are omitted from §3.4 (most notably `lastCommitedSeqNum` update and `setCompleted()` for non-store instructions).
9. **Minor:** Unconditional control-flow branch forcing (`branchTaken = true` for unconditional mispredicts) is missing from the IEW squash path.
10. **Note (cross-block interface):** Branch confidence signal routing — `fe_branch_confidence_high[tid]` flows Frontend → Rename (for checkpoint save decisions). Commit does not consume it, but the routing path (backward bus or dedicated frontend-to-rename wire) is a cross-block interface requirement that should be documented.

Overall, the spec is close to implementable but requires the architectural-map read port, the checkpoint stall handling, and corrections to cross-block signal consistency and a few missing actions before it can serve as a definitive CL implementation guide.

---

## 2. Coverage Analysis

### 2.1 Well-Covered Functionality

The CL spec comprehensively covers the following gem5 Commit functionality:

| Feature | CL Spec Section | Gem5 C++ Reference | Notes |
|---------|-----------------|-------------------|-------|
| ROB head read & eligibility | §1.2, §3.2 | `rob->readHeadInst()`, `rob->isHeadReady()` | Combinational interface correctly specified |
| Squashed-head silent retire | §3.2 step 6 | commit.cc:956-968 | Correctly handled before `commitHead()` |
| Non-speculative instruction release | §3.5 | commit.cc:1119-1157 | Guard conditions (`inst_num==0`, `!hasStoresToWB`) correct |
| Strictly-ordered load signaling | §3.5 | commit.cc:1147-1152 | Both signals (`bc_strictly_ordered`, `bc_strictly_ordered_load`) present |
| Fault/trap handling with latency | §3.6 | commit.cc:1185-1247 | Trap countdown, `noSquashFromTC`, `cpu_trap()` present |
| Normal commit: RenameMap update | §3.4 step 1 | commit.cc:1263-1265 | With `cmt_map_is_commit` global qualifier |
| Normal commit: FreeList reclamation | §3.4 step 3 | commit.cc:1263-1265 (via Rename history in gem5) | **UPDATED:** CL model derives `prevPhysReg` by reading `arch_map[arch]` immediately before update; ROB stores only `newPhysReg` + 1-bit `allocated_new`. Frees `old_phys` only when `newPhysReg != old_phys` (skip pinned-reuse no-ops). |
| Normal commit: ROB retire | §3.4 step 4 | commit.cc:1274 | Bulk retire interface (`rob_retire_count`) is a valid CL optimization |
| Normal commit: `doneSeqNum` broadcast | §3.4 step 5 | commit.cc:1013 | Consumer list documented |
| Store commit flag | §3.4 step 6, §2.1 | commit.cc:1287-1288 | Registered, cleared at tick start |
| `canHandleInterrupts` gating | §3.4 step 7 | commit.cc:1015-1016 | Extended to per-thread for SMT |
| PC advance | §3.4 step 8 | commit.cc:1035 | `advancePC()` present |
| SerializeAfter / drain handling | §3.4 step 9, §3.8, §3.12 | commit.cc:1042-1056, 589-597 | Two-phase `squashAfter` correctly modeled |
| Quiesce live-lock avoidance | §3.4 step 9 | commit.cc:1090-1092 | Per-thread SMT extension noted |
| IEW-originated squash (branch/mem viol) | §3.7 | commit.cc:786-845 | Age guard, `includeSquashInst`, `bc_squash_inst` via CAM lookup |
| Trap squash (`squashAll`) | §3.7 | commit.cc:503-553 | `lastCommitedSeqNum` fallback for empty ROB |
| SMT commit arbitration | §2.4 | commit.cc:1437-1534 | RoundRobin / OldestReady policies; exiting thread priority |
| `emptyROB` four-way conjunction | §3.9 | commit.cc:868-893 | Includes hardware addition of `stores_wb_falling_edge` trigger; synthesis constraints present |
| `freeingInProgress` FIFO | §1.5, §2.3, §3.10 | gem5 spec §2.9 (HW addition) | Per-thread FIFO owned by Commit; Rename-populated; Commit-drained. **UPDATED:** With checkpoints, FIP is only used as a fallback for the no-checkpoint recovery path; the common recovery path does not push FIP entries. |
| Interrupt handling | §3.11 | commit.cc:669-743 | Per-thread SMT extension; cross-thread drain guard noted |
| Drain handling | §3.12 | commit.cc:1045-1056 | `drainPending`/`drainImminent` global state correct |
| FSM states & transitions | §6.1, §6.2 | commit.hh:104-113 | States: Running, ROBSquashing, TrapPending, SquashAfterPending |
| Reset/initialization | §8 | commit.cc:136-151, 307-325 | Reset values specified; `startupStage()` broadcast documented |
| Checkpoint-based recovery (forward replay) | §3.7 + new §3.9 sub-section | new (no gem5 C++ equivalent; gem5 uses sequential history walk) | **NEW:** CL MUST implement multiple checkpoints; recovery = checkpoint restore (Phase 1) + forward replay of `ckpt_seqNum < seqNum <= SQ` (Phase 2) using `newPhysReg` only + FIP free collection (Phase 3, fallback only) |

### 2.2 Coverage Gaps

The following items from the gem5 spec/C++ are missing or insufficiently specified:

| Item | Severity | Details |
|------|----------|---------|
| `lastCommitedSeqNum[tid]` update | Minor | Listed as state (§2.1) but not enumerated as a commit action in §3.4. C++ updates it at commit.cc:1038. |
| `setCompleted()` for non-store fault-free instructions | Minor | C++ calls `head_inst->setCompleted()` at commit.cc:1181-1183. The HW model may rely on WB to set this, but the spec should state whether this step is redundant (WB-driven) or required at commit. |
| Unconditional control `branchTaken` forcing | Minor | C++ forces `branchTaken = true` for unconditional branches at commit.cc:838-840. CL spec §3.7 omits this. |
| `trapPending`/`trapInFlight`/`trapSquash` clearing on trap squash | Major | In C++ `squashFromTrap()` (commit.cc:544-549), these flags are explicitly cleared. CL spec §3.7 says `trapSquash calls squashAll(tid)` and transitions to `ROBSquashing`, but does not enumerate the clearing actions. |
| `noCapableFU` → MCE → fault path | Major | CL spec §3.2 step 7 says "raise a machine-check exception and break" but does not specify it must go through the normal fault path (`setCompleted()` → `cpu_trap()` → `generateTrapEvent()` → `TrapPending`). The gem5 spec §2.2 explicitly requires the MCE to follow the fault path. |
| `youngestSeqNum` update on squash | Minor (mitigated by ADR 0001) | C++ sets `youngestSeqNum[tid] = squashed_inst` (IEW) or `lastCommitedSeqNum[tid]` (squashAll). CL spec delegates this to ROB (ADR 0001) via `rob_squash_seqnum`. Since `squashed_inst` equals `lastCommitedSeqNum` for `squashAll` and equals `squashed_inst` for IEW squashes, the ROB can correctly set `youngest_seqnum = rob_squash_seqnum` on all squash types. This is internally consistent but should be stated as an invariant. |
| **NEW:** Architectural-map read port for Commit's prevPhysReg derivation | Major | Commit must read `arch_map[arch]` (old_phys) before writing the new mapping. The RenameMap spec currently defines only a write interface (`cmt_map_set_*`); it does not define a read interface for the architectural map. Without an explicit read port or an augmented write-with-acknowledgment interface, Commit cannot derive `prevPhysReg`. See new issue M6 in §8. |
| **NEW:** Checkpoint save/restore stall awareness in Commit | Major | During checkpoint save, Rename stalls for one cycle (no Decode consumption). During checkpoint restore, Rename is in `Squashing` state. Commit's existing `commitStatus != ROBSquashing` gating covers the restore case (Rename is squashing). The save case is a NEW stall condition: Rename won't consume from Decode, but Commit is still allowed to commit. The spec must note that checkpoint save stalls Rename only (not Commit); Commit continues normally, and the checkpoint boundary is recorded by Rename on the next successfully-consumed instruction. See new issue M7 in §8. |
| **NEW:** Branch confidence signal routing | Minor (cross-block interface note) | `fe_branch_confidence_high[tid]` (Frontend → Rename) drives checkpoint save decisions. Commit does not consume this signal, but the routing path (backward bus or dedicated frontend-to-rename wire) is a cross-block interface requirement that the O3 Control spec should document. See new minor note m9 in §8. |
| Store conditional completion assertion | Info only | C++ has an assert at commit.cc:1020-1022. This is a simulation check, not a HW requirement, so omission is acceptable. |
| Multi-cycle trap FSM extension | Covered | §3.6 includes the optional multi-cycle trap FSM with `trap_state` and `trap_update_done`, matching gem5 spec §2.3.2. |
| HTM support | Omitted (acceptable) | §2.12 of gem5 spec marks HTM as out of scope; CL spec does not mention it. Acceptable. |
| TC squash | Omitted (justified) | §2.1 explicitly marks TC squash as out of scope with justification (no HW equivalent). Acceptable. |
| `getInsts()` / `markCompletedInsts()` | Removed (justified) | §1.1 correctly notes these pull paths are replaced by direct Rename→ROB insertion and WB→ROB update. |
| Simulation artifacts (stats, checker, trace, PC events) | Removed (justified) | Properly identified as simulation-only. |
| `changedROBNumEntries` as Commit state | Removed (justified) | §2.1 note correctly delegates `bc_used_rob` to `rob_entries_changed` from ROB. |

---

## 3. Correctness Analysis

### 3.1 Per-Cycle Phase Ordering

The CL spec §3.1 specifies:
```
tick():
  clear per-cycle flags
  propagateInterrupt()
  continueROBSquash()
  processSquashSources()
  if not all threads in ROBSquashing:
      commitInsts()
  broadcastBackwardBus()
```

**Gem5 C++ ordering** (commit.cc:600-896):
1. `tick()`: clear `committedStores`, check ROBSquashing (transition to Running or call `doSquash`)
2. `commit()`: `propagateInterrupt()`, process squashes (trapSquash → tcSquash → SquashAfterPending → IEW), then `getInsts()` + `commitInsts()` if not all squashing, then `changedROBNumEntries`/`emptyROB` broadcast
3. `markCompletedInsts()`
4. `updateStatus()`

**Assessment:** The CL phase ordering correctly places `continueROBSquash()` before `processSquashSources()` (matching C++ where ROBSquashing threads transition to Running before new squashes are initiated). The removal of `getInsts()`/`markCompletedInsts()` is justified by the direct-insert/WB-update model. The `broadcastBackwardBus()` phase aggregates the broadcast step correctly. **Correct.**

**NEW — Checkpoint save/restore interaction with phase ordering:** During checkpoint save (Rename stalls for one cycle while it captures `spec_map` and `FreeList` state), Commit's per-cycle outline is unaffected — Commit continues to commit and drive `cmt_map_set_*` (the architectural map) as normal; Rename's stall only blocks new Decode consumption. During checkpoint restore (triggered by squash), Rename enters its `Squashing` state and the corresponding thread is in `commitStatus = ROBSquashing`; Commit's existing gating (`commitInsts()` skipped when `ROBSquashing`) covers this case. The spec should add a note in §3.1 stating that checkpoint save is Rename-only stall (Commit unaffected) and checkpoint restore is a squash-equivalent stall (already gated by `commitStatus != ROBSquashing`).

### 3.2 IEW Squash Age Guard

CL spec §3.7: `ic_squash_seqnum[tid] <= rob_youngest_seqnum[tid]`.
C++ (commit.cc:788): `fromIEW->squashedSeqNum[tid] <= youngestSeqNum[tid]`.

**Assessment:** Correct. The CL spec also correctly updates `rob_youngest_seqnum` via the ROB squash interface (ADR 0001).

### 3.3 Squash Priority Chain

CL spec §3.7: trapSquash > SquashAfterPending > IEW squash. TC squash removed.
C++ (commit.cc:763-781): trapSquash > tcSquash > SquashAfterPending > IEW squash.

**Assessment:** Correct with TC squash removal justified. The CL spec correctly notes that IEW squashes are processed after the higher-priority sources and are gated by `commitStatus[tid] != TrapPending`.

However, there is a subtle issue: in C++, IEW squashes can be processed while the thread is in `ROBSquashing` state (the guard only checks `!= TrapPending`, not `!= ROBSquashing`). This allows superseding squashes during an active ROB squash walk. The CL spec §3.7 shows IEW squash code unconditionally setting `commitStatus[tid] = ROBSquashing`, which handles the superseding case correctly (stays in ROBSquashing). But the CL spec should explicitly note that IEW squashes are processed even when the thread is already in ROBSquashing (superseding squash scenario), since §3.1 says commitInsts() is skipped when all threads are ROBSquashing but `processSquashSources()` still runs.

### 3.4 Non-Speculative Instruction Guard

CL spec §3.3 and §3.5: Guard is `inst_num == 0 && !iew_has_stores_to_wb[tid]`.
C++ (commit.cc:1133): `inst_num > 0 || iewStage->hasStoresToWB(tid)` → return false; otherwise schedule non-spec.

**Assessment:** Correct. The CL spec correctly identifies this two-condition guard and documents the live-lock avoidance rationale (matching gem5 spec §2.3.1).

### 3.5 Fault Guard Conditions

CL spec §3.3, §3.6: Same guard as non-spec: `inst_num == 0 && !iew_has_stores_to_wb[tid]`.
C++ (commit.cc:1189): `iewStage->hasStoresToWB(tid) || inst_num > 0` → return false (wait); otherwise process trap.

**Assessment:** Correct.

### 3.6 `squashAfter` Two-Phase Protocol

CL spec §3.8: Phase 1 commits the instruction, sets `SquashAfterPending`, buffers `(seqNum, PC)`. Phase 2 calls `squashAll()`, sets `bc_squash_inst` from buffered instruction, transitions to ROBSquashing.
C++ (commit.cc:571-597): `squashAfter()` sets status and buffers inst; `squashFromSquashAfter()` calls `squashAll()`, sets `squashInst`, clears buffer, sets `ROBSquashing`.

**Assessment:** Correct. The CL spec correctly models the holding register as `(squashAfterSeqNum, squashAfterPC)` rather than a full instruction pointer, matching gem5 spec §2.6. The note that `squashFromSquashAfter()` does not clear trap-related state is correct.

### 3.7 FIP Clear on Superseding Squash

CL spec §3.10: "When a new squash is initiated (trap, squashAfter, IEW), `fip_fifo[tid]` is cleared combinationally before the new walk begins."

**Analysis:** This is correct because:
1. If the old walk completed (Running state), new walk reprocesses all squashed instructions, producing fresh FIP entries.
2. If the old walk is in progress (ROBSquashing state), Rename aborts (via `rob_squash_walk_abort`), FIP is cleared, and the new walk starts from the new squash point. RenameMap `setEntry` restores are idempotent (same `prevPhysReg` written), and Scoreboard `setReg` is idempotent. No leaks or double-frees occur.

**Assessment:** Correct. The spec should note that Rename must detect the superseding squash and restart its walk from the new squash point (via `rob_squash_walk_abort`), which is specified in the Rename spec.

**NEW — With checkpoint-based recovery:** When a checkpoint exists covering the new squash point, FIP clear is sufficient (no entries are pushed during Phase 2 forward replay, since Phase 2 re-allocates `newPhysReg` for survivors but does NOT free squashed `newPhysReg` to FIP — those registers are returned by Phase 1 checkpoint restore). FIP clear + walk-from-checkpoint is the common path. The original "FIP clear on superseding squash" reasoning remains valid for the no-checkpoint fallback path.

### 3.8 Trap Latency Countdown

CL spec §3.6: `trapCount[tid] = trapLatency - 1`; counts down each cycle; when it reaches 0, `trapSquash[tid] = 1`.
C++: Uses event-based scheduling (`cpu->schedule(trap, cpu->clockEdge(latency))`), which fires `processTrapEvent()` after `trapLatency` cycles, setting `trapSquash = true`.

**Assessment:** The countdown model is a valid CL approximation of event-based scheduling. However, the CL spec says `trapCount[tid] = trapLatency - 1`. If `processTrapEvent` fires after `trapLatency` cycles from `generateTrapEvent`, and `trapCount` starts at `trapLatency - 1` and decrements each cycle, it reaches 0 after `trapLatency - 1` additional cycles. Combined with the 1-cycle delay for `trapSquash` to be detected in the next cycle's `processSquashSources()`, total latency is `trapLatency` cycles from `generateTrapEvent` to squash. This matches. But the CL spec §4.2 says "Trap detection → backward bus squash: trapLatency + 1 cycles." Let's verify: cycle N (fault detected, generateTrapEvent, trapCount = trapLatency-1); cycles N+1 to N+trapLatency-1 (countdown); cycle N+trapLatency-1 (trapCount reaches 0, trapSquash set); cycle N+trapLatency (processSquashSources detects trapSquash, squash on backward bus). That's trapLatency+1 cycles from detection to backward bus. Wait, let me recount:

- Cycle N: fault detected at ROB head; `generateTrapEvent()` sets trapCount = trapLatency - 1, trapPending = 1, TrapPending state.
- Cycle N+1: tick() clears flags, continueROBSquash (TrapPending ≠ ROBSquashing, so no action), processSquashSources (trapSquash is 0, so no squash), commitInsts skipped (status is TrapPending, not Running), trapCount decremented.
- ...
- Cycle N + trapLatency - 1: trapCount reaches 0; trapSquash set to 1.
- Cycle N + trapLatency: tick() clears flags, continueROBSquash (TrapPending), processSquashSources sees trapSquash=1 → squashAll, backward bus asserted.

That's trapLatency cycles from generateTrapEvent (end of cycle N) to backward bus (start of cycle N+trapLatency detected during cycle, asserted end of cycle). But §4.2 says "trapLatency + 1 cycles" from detection to backward bus. The detection is in cycle N, backward bus in cycle N+trapLatency, so latency is trapLatency cycles (not +1). This is a minor latency documentation error.

Actually, let me re-read §4.2: "Cycle N: fault detected at ROB head, generateTrapEvent scheduled; cycle N+trapLatency: processTrapEvent sets trapSquash; cycle N+trapLatency+1: squashFromTrap → backward bus." This matches my count if trapCount is initialized to trapLatency (not trapLatency-1). Let me re-check: if trapCount starts at trapLatency-1 and decrements each cycle, it hits 0 after trapLatency-1 decrements, which is cycles N+1 through N+trapLatency-1, hitting 0 at cycle N+trapLatency-1. Then trapSquash is set at the end of cycle N+trapLatency-1 (registered), and detected in cycle N+trapLatency. That would be trapLatency cycles from detection to squash, not trapLatency+1.

Wait, the countdown decrement timing matters. If trapCount is a registered state and is decremented at the end of each cycle (in update_ff), then:
- End of cycle N: trapCount <= trapLatency - 1
- End of cycle N+1: trapCount <= trapLatency - 2
- ...
- End of cycle N+trapLatency-1: trapCount <= 0 → trapSquash <= 1
- Cycle N+trapLatency: processSquashSources sees trapSquash=1 → squash

This gives latency of trapLatency cycles from detection to squash on backward bus. But §4.2 says trapLatency+1. Let me check with trapCount = trapLatency (initialized to trapLatency, not trapLatency-1):
- End of cycle N: trapCount <= trapLatency
- End of cycle N+1: trapCount <= trapLatency - 1
- ...
- End of cycle N+trapLatency: trapCount <= 0 → trapSquash <= 1
- Cycle N+trapLatency+1: squash detected

That gives trapLatency+1 cycles. So there's an off-by-one: if §3.6 says trapCount = trapLatency - 1, then latency is trapLatency cycles; if §4.2 says latency is trapLatency+1, then initial count should be trapLatency. This is a minor inconsistency in the spec.

### 3.9 NEW — Checkpoint-Based Recovery (Forward Replay)

The CL model MUST implement multiple RenameMap + FreeList checkpoints. This is no longer "deferred to RTL." Squash recovery is now a three-phase forward-replay protocol, replacing gem5's backward undo-from-ROB-history walk.

**Phase 1 — Checkpoint restore (atomic):**
- Locate the most recent checkpoint `CKPT` with `CKPT.seqNum <= squashed_inst.seqNum` (i.e., the checkpoint covering the squash point).
- Restore `spec_map := CKPT.spec_map` and `FreeList := CKPT.FreeList` atomically in a single cycle.
- All physical registers allocated after `CKPT.seqNum` (by instructions `CKPT.seqNum < seqNum <= rob_youngest_seqNum`) are returned to the free pool by this restore.

**Phase 2 — Forward replay of survivors:**
- Walk ROB entries with `CKPT.seqNum < seqNum <= squashed_inst.seqNum` (instructions that were alive at squash time and survived the squash — they remain in the ROB).
- Walk order: OLDEST → YOUNGEST.
- For each surviving instruction's destination register `(arch, newPhysReg)`:
  - `spec_map[arch] := newPhysReg` (re-apply the survivor's mapping; uses `newPhysReg` only — `prevPhysReg` is irrelevant for survivors because checkpoint restore already established the pre-allocation state).
  - Note: the architectural map is NOT updated by Phase 2 (architectural state only changes at commit, and survivors have not committed).

**Phase 3 — FIP free collection (fallback only):**
- For squashed instructions' `newPhysReg` (registers allocated by instructions `seqNum > squashed_inst.seqNum` that did NOT survive): with checkpoint-based recovery, these are already in the free pool returned by Phase 1, so Phase 3 is redundant.
- Phase 3 is only required when no checkpoint covers the squash point (fallback path): walk squashed instructions and push their `newPhysReg` to FIP for later FreeList reclamation.

**Implications for Commit:**
- Commit is NOT directly involved in checkpoint save decisions (those are Rename's, gated by `fe_branch_confidence_high[tid]`).
- Commit IS affected during recovery: while Rename performs Phase 1/2/3, the thread is in `commitStatus = ROBSquashing` (existing gating handles this — `commitInsts()` skipped).
- The "forward replay" walk (Phase 2) replaces the previous "backward undo" walk through ROB history. This means:
  - The ROB does NOT need to store `prevPhysReg` for survivors (only `newPhysReg` + 1-bit `allocated_new`).
  - RenameMap `setEntry` calls in Phase 2 use `newPhysReg` as the new value; the previous mapping is overwritten (no read of `prevPhysReg` needed because checkpoint restore established the baseline).
- The "backward undo" reasoning in §3.7 of the original review (idempotent `setEntry` with `prevPhysReg`) no longer applies to Phase 2; it applies only to Phase 3 (fallback path).

---

## 4. Consistency Analysis

### 4.1 Internal Consistency

**FSM consistency:** §6.2 state transitions are consistent with §3.1 per-cycle outline and §3.7 squash processing. All transitions are accounted for.

**Signal naming:** Consistent `ic_*` (IEW→Commit), `cmt_*` (Commit→resources), `bc_*` (backward bus), `rob_*` (ROB interface) prefixes used throughout.

**Per-thread vs. global state:** The SMT extension consistently applies per-thread arrays for interrupt, canHandleInterrupts, avoidQuiesceLiveLock. Global state (drainPending, drainImminent, wroteToTimeBuffer) correctly remains global.

**NEW — Architectural map read-modify-write:** With the prevPhysReg derivation change (§3.4 step 3, updated), the architectural map now requires a read port + write port for Commit (see new issue M6). The `cmt_map_is_commit` global qualifier still gates both the read and the write (Commit is the only consumer of the architectural map interface during the commit phase). The interaction with Phase 1/2 (which update `spec_map`, NOT `arch_map`) is clean — there is no aliasing between architectural and speculative map ports during recovery.

### 4.2 Inconsistencies with Upper-Level Spec (O3_Control_Spec.md)

| Item | CL Commit Spec | O3 Control Spec | Issue |
|------|---------------|-----------------|-------|
| FIP drain condition | §3.10: drains when `commitStatus[tid] != ROBSquashing` | §3.4 Stage 3: "When the ROB signals robSquashing = false, Commit clears its internal squash_in_progress flag and drains that thread's freeingInProgress buffer" | Consistent. `commitStatus != ROBSquashing` is equivalent to `!robSquashing`. **UPDATED:** With checkpoints, FIP drain is rarely needed (only fallback path). |
| FIP ownership | §2.3: FIFO owned by Commit; §1.5: Rename pushes, Commit drains | §3.4: "buffer is physically located in Commit; Rename populates it... Commit drains it" | Consistent. |
| FIP drain stage | §3.10: drain while !ROBSquashing, multiplexed with commit frees | §3.4 Stage 3: drains after ROB signals squash complete | Consistent. |
| **NEW:** Checkpoint save/restore stall | §3.1 (not currently noted) | (not currently noted in O3 Control spec) | **NEW gap:** Both specs should note that checkpoint save stalls Rename only (Commit unaffected), and checkpoint restore is a squash-equivalent stall (already gated by `commitStatus = ROBSquashing`). |
| **NEW:** Branch confidence signal routing | (not mentioned in Commit spec — correct, since Commit does not consume it) | (not currently documented in O3 Control spec) | **NEW gap:** O3 Control spec should document the `fe_branch_confidence_high[tid]` routing path (Frontend → Rename, dedicated wire or backward bus). |
| Backward bus signals | §1.6 lists squash, robSquashing, doneSeqNum, nonSpecSeqNum, freeROBEntries, rob_empty, used_rob | §5.3 lists squash, robSquashing, doneSeqNum, nonSpecSeqNum, freeROBEntries, block/unblock, branchMispredict | CL spec adds `bc_rename_commit_seqnum`, `bc_strictly_ordered*`, `bc_serialize_after_active`, `bc_trap_pending`, `bc_interrupt_pending`, `bc_commit_pc`, `bc_squash_inst`, `bc_mispredict_inst`, `bc_branch_taken`, `bc_clear_interrupt`, `bc_decode_squash` — these are all necessary elaborations present in the gem5 spec but not enumerated in the high-level O3 Control spec. The `block`/`unblock` signals are sourced by Rename and IEW (not Commit), so their absence from Commit's output list is correct. |

### 4.3 Cross-Block Signal Inconsistencies

| Signal | Commit Spec | Rename/RenameMap Spec | Issue | Severity |
|--------|------------|----------------------|-------|----------|
| `cmt_fip_write_valid[]` width | §1.5: `N_fip = SquashWidth × MaxDestRegs` | Rename §1.8: `N_squash = RmapSquashWidth × MaxDestRegs` | Width mismatch when `RmapSquashWidth < SquashWidth`. Rename drives `N_squash` slots; Commit expects `N_fip` slots. **UPDATED:** With checkpoints, FIP write is only used in the fallback path (Phase 3); the common path does not push FIP entries. Width mismatch remains a correctness issue for the fallback path. | Major |
| `cmt_map_set_ack` width | §1.3: "Single accept for the whole commit bundle" (1 bit) | RenameMap §2.2: `cmt_map_set_ack[N_commit]` (per-slot, N_commit bits) | Width mismatch: scalar vs. vector. | Major |
| `cmt_fip_write_phys_reg[]` width | §1.5: `PhysRegIdWidth × N_fip` | Rename §1.8: `PhysRegIdWidth × N_squash` | Same width mismatch as above. | Major |
| **NEW:** Architectural map read port for prevPhysReg | §3.4 step 3 (Commit reads `arch_map[arch]` to derive `prevPhysReg`) | RenameMap spec defines only write interface (`cmt_map_set_*`) | Missing read interface for the architectural map. RenameMap must either expose a combinational read port (`rmap_arch_read_*`) or augment the write interface to return the old mapping being replaced (`cmt_map_old_phys_reg`). See new issue M6. | Major |

**Resolution for FIP width:** If Rename uses a skid buffer when `RmapSquashWidth < SquashWidth` (per Rename spec §3.9 and RenameMap spec §7), then FIP writes should be `RmapSquashWidth × MaxDestRegs` per cycle (matching the RenameMap set width), not `SquashWidth × MaxDestRegs`. The CL Commit spec should change `N_fip` to match `N_squash = RmapSquashWidth × MaxDestRegs`, or clearly state that the FIP write port is `SquashWidth × MaxDestRegs` wide and Rename must provide valid data on all SquashWidth slots (requiring no skid buffer and forcing RmapSquashWidth = SquashWidth). **With checkpoints:** the FIP write port is only exercised in the fallback path (Phase 3), so the width resolution can be scoped to that path; the common path (Phase 2 forward replay) does not use FIP writes.

**Resolution for ack width:** The RenameMap spec defines per-slot acks. The Commit spec's "single accept for the whole commit bundle" is a simplification that doesn't match the RenameMap interface. If the RenameMap accepts all entries in a bundle atomically (which is the natural behavior for a combinational commit), then a single ack suffices and the RenameMap spec should be updated. But as currently specified, the RenameMap provides per-slot acks, which Commit must handle. **With the new architectural-map read interface (M6):** if Option B (write-with-acknowledgment) is adopted, the ack can carry the per-slot `cmt_map_old_phys_reg` vector, making a per-slot ack natural; alternatively, a single bundle-level ack suffices if the architectural map update is atomic.

---

## 5. Hardware-Friendliness

### 5.1 Strengths

1. **Combinational/registered distinction:** §1 explicitly marks registered vs. combinational signals, which is essential for CL modeling with `@update_once`/`@update_ff`.
2. **Bulk interface design:** `rob_retire_count` (bulk retire of up to commitWidth entries) is more hardware-friendly than per-instruction retire calls.
3. **Global cycle qualifier:** `cmt_map_is_commit` as a 1-bit global qualifier simplifies RenameMap port arbitration.
4. **Synthesis constraints:** §3.9 includes explicit synthesis directives (`keep_combinational`, `set_max_delay`) for the critical `checkEmptyROB → bc_rob_empty` path.
5. **CAM vs. SRAM ROB note:** §1.2 notes the `rob_find_inst` critical path and CAM vs. SRAM trade-off.
6. **Phase ordering with half-cycle boundary:** The spec respects the Rename→ROB insert / Commit→ROB read half-cycle boundary (documented in Rename spec §1.6).
7. **FSM with clear states:** §6 provides a clean 4-state FSM suitable for CL/RTL implementation.
8. **Per-cycle outline:** §3.1 gives a clear tick() structure that maps directly to PyMTL3 `@update_once`/`@update_ff` blocks.
9. **NEW — Reduced ROB storage cost:** With the architectural-map-read prevPhysReg derivation, the ROB no longer needs to store `prevPhysReg` per destination — only `newPhysReg` + 1-bit `allocated_new` flag. This saves `(PhysRegIdWidth - 1) × MaxDestRegs` bits per ROB entry, a meaningful area reduction for wide machines.

### 5.2 Weaknesses

1. **FIP starvation risk — REDUCED with checkpoints (see §7 for details).** The back-pressure approach is hardware-friendly in area (small FIFO) but requires careful cross-block coordination to avoid forward-progress issues on the no-checkpoint fallback path. With checkpoint-based recovery as the common case, FIP drain is rarely exercised.
2. **`cmt_fip_full` back-pressure impact on ROB walk timing (fallback path only):** When `cmt_fip_full` stalls Rename's squash walk, the ROB's autonomous squash walk (removing tail entries) must coordinate with Rename to prevent Rename from reading stale/removed entries. The spec does not explicitly address this coordination. It should state that either: (a) the ROB squash walk stalls when Rename's walk stalls, or (b) ROB entries remain readable (marked squashed but not deallocated) until Rename has walked them, or (c) Rename reads entries combinationally before they are removed in the same half-cycle. **With checkpoints:** this coordination is only needed for Phase 3 (fallback); Phase 2 (forward replay) is bounded by the checkpoint interval and does not depend on FIP.
3. **Interrupt guard approximation:** §3.11 offers a "deviation alternative" for the interrupt guard (`rob_is_empty[*] AND !iew_has_stores_to_wb[*] AND !committedStores[*]` instead of checking IQ/LSQ/skid). This approximation could cause interrupts to fire early, which is architecturally safe (trap squash flushes everything) but may differ from gem5 timing. The spec should mark this as a deliberate deviation with a clear statement that it affects timing but not architectural correctness.
4. **NEW — Architectural-map read-modify-write critical path:** The new prevPhysReg derivation introduces a combinational path: Commit reads `arch_map[arch]` (RenameMap) → compares with `newPhysReg` (ROB) → frees `old_phys` to FreeList → writes `arch_map[arch] := newPhysReg` (RenameMap), all in the same cycle. This may be on the critical path; the spec should note the timing implication and consider whether the read-modify-write needs to be pipelined (e.g., read in cycle N, free + write in cycle N+1) for high-frequency designs.

---

## 6. Conciseness

### 6.1 Well-Pruned Content

- **TC squash:** Correctly marked out of scope (§2.1) with justification; retained in reset table as 0 for documentation.
- **HTM:** Omitted entirely (acceptable per gem5 spec §2.12).
- **Simulation artifacts:** Stats, checker, trace functions, PC event queue, commitTick recording, `updateComInstStats`, `cpu->instDone()` callback all properly identified as simulation-only and omitted.
- **Thread exit handling:** §3.4 note correctly identifies this as OS/simulation layer; drain/quiesce path handles context flush.
- **CPU deschedule tracking:** `_status`/`_nextStatus` correctly identified as simulation-only.
- **Legacy pull paths:** §1.1 explicitly notes removal of `getInsts()`/`markCompletedInsts()`.
- **No change history or revision notes** are present in the spec body.

### 6.2 Potential Improvements

- **Excessive cross-references to gem5 source lines** are not present in the CL spec (unlike the gem5 spec), which is good for conciseness. However, a few key C++ references for subtle behaviors (e.g., the `squashAll` youngestSeqNum invariant) could help implementers without bloating the spec.
- The "Known Gap" references (CONTEXT.md #7, #9, #10) are useful and concise.
- The spec is 567 lines, which is appropriate for the block's complexity. No significant bloat. **With checkpoint-based recovery added (§3.9), expect ~50-80 additional lines** for the three-phase protocol description.

---

## 7. Checkpoint/Squash Interaction (RenameMap & FIP)

### 7.1 FIP Buffer Management

**Drain protocol (§3.10):**
- Commit multiplexes two reclamation sources onto the `N_free` FreeList ports: commit-time frees (high priority) and FIP drain (low priority, fills leftover slots).
- Drain condition: `commitStatus[tid] != ROBSquashing`.
- FIP cleared combinationally on superseding squash.

**Analysis (UPDATED for checkpoint-based recovery):**

1. **FIP clear on superseding squash:** Still correct (see §3.7 analysis). The new walk either replays from a checkpoint (Phase 2) or, in the fallback path, re-walks squashed instructions producing fresh FIP entries.

2. **FIP drain priority:** Strict priority with commit-time frees first is reasonable and matches the gem5 spec §2.9.

3. **Forward progress / starvation — REDUCED severity:**
   - With checkpoints (common case): squash recovery is Phase 1 (checkpoint restore) + Phase 2 (forward replay). Phase 3 (FIP free collection) is redundant because Phase 1 returns all post-checkpoint allocations to the FreeList.
   - Therefore, the common recovery path does NOT push entries to FIP at all. FIP is only populated by the fallback path (no checkpoint covering the squash point).
   - This bounds the worst-case FIP occupancy to the worst-case squash interval that lacks a checkpoint. With multiple checkpoints at bounded intervals (e.g., one per high-confidence branch group), the worst case is bounded.
   - The original starvation argument (sustained commit bandwidth starving FIP drain) still applies to the fallback path, but the fallback path is now uncommon and bounded.
   - The original deadlock argument (FIP full stalling Rename walk during ROBSquashing, FIP not draining during ROBSquashing, ROBSquashing not ending until walk done) is similarly reduced: Phase 2 forward replay does not push FIP entries, so it cannot stall on FIP full. The fallback path still has this risk.
   - **Severity:** Reduced from Critical to Major (fallback path only). See issue C1 (REDUCED) in §8.

4. **FIP per-thread drain arbitration:** The gem5 spec §2.9 specifies that "Commit drains the buffer of the thread selected by the SMT commit policy — the same thread that receives commit bandwidth also receives FIP drain bandwidth." The CL spec does not explicitly state this arbitration policy for FIP drain. Since only one thread commits per cycle (§2.4: "Only one thread receives the full commitWidth per cycle"), and FIP drain is multiplexed with commit-time frees, it follows that only the selected thread's FIP is drained. But this should be stated explicitly.

### 7.2 RenameMap Checkpoint Cooperation (REWRITTEN — no longer deferred to RTL)

The CL model MUST implement multiple RenameMap + FreeList checkpoints. This is no longer "deferred to RTL." The Commit spec's interactions with checkpoints are:

- **Checkpoint save:** Driven by Rename in response to `fe_branch_confidence_high[tid]` from Frontend. Rename stalls for one cycle (no Decode consumption) while it captures `spec_map` + `FreeList` state. Commit is NOT stalled by checkpoint save — Commit continues to commit and update the architectural map normally. The save stall is Rename-local. **NEW NOTE:** The spec should document that checkpoint save stalls Rename only, and that Commit's `commitStatus` is unaffected by save (Commit only checks `commitStatus != ROBSquashing`).
- **Checkpoint restore:** Triggered by squash. Rename enters `Squashing` state, performs Phase 1 (atomic restore), Phase 2 (forward replay of survivors), Phase 3 (FIP free collection if no checkpoint). Commit is in `ROBSquashing` for the duration; existing gating covers this.
- **Commit architectural-map updates during normal operation:** Commit drives `cmt_map_set_req_valid` / `cmt_map_is_commit` to update the architectural map. The architectural map and the speculative map (checkpointed) are distinct: Commit only updates architectural; Rename only updates speculative (during normal operation) and restores speculative (during Phase 1/2).

**Commit-time prevPhysReg derivation (NEW):**

The Commit spec §3.4 step 3 (FreeList reclamation at commit) must be updated. The previous model stored `prevPhysReg` in the ROB and used it directly:

> OLD: "for each destination d where newPhysReg != prevPhysReg, push prevPhysReg to FreeList."

The new model derives `prevPhysReg` from the architectural map at commit time:

> NEW: "for each destination d, read old_phys = arch_map[arch]; if newPhysReg != old_phys, free old_phys to FreeList; update arch_map[arch] := newPhysReg."

This is a read-modify-write on the architectural map per cycle per destination. The ROB no longer needs to carry `prevPhysReg` — only `newPhysReg` plus a 1-bit `allocated_new` flag (the flag is needed because some destinations may not allocate a new physical register, e.g., when the instruction does not write that arch reg).

This requires a new interface on the RenameMap (see new issue M6 in §8): either an explicit combinational read port, or an augmented write interface that returns the old mapping.

**Interaction with checkpoint restore (Phase 1):**

When Phase 1 restores `spec_map` and `FreeList` from a checkpoint, it does NOT touch `arch_map`. The architectural map is only updated by Commit at commit time. This is consistent because:
- The checkpoint captures `spec_map` (speculative) and `FreeList` (allocation state). It does NOT capture `arch_map`.
- At commit time, Commit reads `arch_map[arch]` (current architectural mapping, reflecting all commits up to and including the previous cycle) and updates it with the ROB's `newPhysReg`. This is independent of `spec_map` and checkpoints.
- After Phase 1 restore, the architectural map is unchanged (Commit's last update before the squash still holds). The next commit will read the post-squash `arch_map` (which equals the pre-squash `arch_map` because the squash did not commit any new instructions during `ROBSquashing`).

**FIP clear + checkpoint coordination:**

When a superseding squash occurs and Rename restores from a checkpoint, the FIP buffer may contain entries from the aborted walk. Since checkpoint restore returns post-checkpoint allocations to the FreeList, FIP entries for those registers must NOT be freed (double-free). The CL spec says FIP is cleared on superseding squash — this is correct and sufficient:
- With checkpoints (common case): FIP clear is sufficient because Phase 2 (forward replay) does not push FIP entries. Phase 1 handles reclamation.
- Without checkpoints (fallback): FIP clear + new walk from squash point is correct, producing fresh FIP entries.

### 7.3 RenameMap `cmt_map_is_commit` and Port Arbitration

The CL spec §1.3 correctly defines `cmt_map_is_commit` as a global cycle qualifier. The gem5 spec §3 (preamble) explains that commit updates and squash recovery updates are mutually exclusive in time (commit runs first, then squash sets ROBSquashing which prevents commit loop execution). The CL spec preserves this invariant through the phase ordering (processSquashSources before commitInsts, ROBSquashing gating commitInsts). This is consistent and correct.

**NEW — Architectural map read port:**

With the new prevPhysReg derivation (§3.4 step 3, updated), the architectural map requires:
- A read port for Commit (combinational, to read old mapping before update).
- A write port for Commit (to update with new mapping).
- Both operations happen in the same cycle (read-modify-write).

The RenameMap spec should define one of two interface options:

**Option A — Explicit combinational read port:**
- `rmap_arch_read_req_valid[N_commit]` (per destination)
- `rmap_arch_read_arch_reg[N_commit × ArchRegWidth]` (arch reg to read)
- `rmap_arch_read_phys_reg[N_commit × PhysRegIdWidth]` (old physical reg, combinational output)

Then Commit issues a separate write:
- `cmt_map_set_req_valid[N_commit]` + `cmt_map_arch_reg[N_commit × ArchRegWidth]` + `cmt_map_phys_reg[N_commit × PhysRegIdWidth]`

**Option B — Augmented write with acknowledgment (recommended):**
- `cmt_map_set_req_valid[N_commit]` + `cmt_map_arch_reg[N_commit × ArchRegIdWidth]` + `cmt_map_phys_reg[N_commit × PhysRegIdWidth]` (new mapping)
- `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` (RenameMap returns the old mapping being replaced, same cycle)

Option B is preferable because it avoids an explicit read port and ensures atomicity (read + write in one transaction). This becomes issue M6 in §8.

---

## 8. Issues Found

### Critical

**None.** Previous Critical issues C1 (FIP drain forward-progress) and C2 (ROB-Rename squash walk coordination) are reduced to Major severity due to checkpoint-based recovery. See Major section below for the reduced-scope versions.

### Major

**M1: Cross-block signal width mismatch — `cmt_fip_write_*`**
- **Location:** §1.5 (N_fip = SquashWidth × MaxDestRegs) vs. Rename spec §1.8 (N_squash = RmapSquashWidth × MaxDestRegs)
- **Description:** Commit expects N_fip = SquashWidth × MaxDestRegs slots for FIP write, but Rename drives N_squash = RmapSquashWidth × MaxDestRegs slots. When RmapSquashWidth < SquashWidth, widths differ.
- **UPDATED:** With checkpoints, the FIP write port is only exercised in the fallback path (Phase 3); the common path (Phase 2 forward replay) does not push FIP entries. The width mismatch remains a correctness issue for the fallback path.
- **Recommendation:** Unify on a single width parameter. If RmapSquashWidth = SquashWidth (no skid buffer), both are equal and no fix needed. If RmapSquashWidth < SquashWidth, use RmapSquashWidth × MaxDestRegs for the FIP write port (since the skid buffer between ROB walk output and RenameMap/FIP writes limits throughput to RmapSquashWidth).

**M2: Cross-block signal width mismatch — `cmt_map_set_ack`**
- **Location:** §1.3 ("Single accept for the whole commit bundle") vs. RenameMap spec §2.2 (cmt_map_set_ack[N_commit], per-slot)
- **Description:** Commit expects a 1-bit ack; RenameMap provides per-slot acks.
- **Recommendation:** Either change Commit to accept per-slot acks (and add logic to verify all acks are asserted), or change RenameMap to provide a single bundle-level ack. Document which side is authoritative. With Option B (M6), the ack can naturally become per-slot since it carries `cmt_map_old_phys_reg`.

**M3: `noCapableFU` MCE path underspecified**
- **Location:** §3.2 step 7 ("raise a machine-check exception and break")
- **Description:** The spec does not specify that the MCE must follow the standard fault path: mark completed → `cpu_trap()` → `generateTrapEvent()` → `TrapPending` → trap latency countdown → trap squash. The gem5 spec §2.2 explicitly requires this. Simply "breaking" without setting TrapPending/generating a trap event would leave the CPU in a hung state.
- **Recommendation:** Replace step 7 with explicit MCE actions: "Inject a machine-check exception fault on the head instruction; set `head_inst.completed = 1`; follow the fault path in §3.6 (cpu_trap, noSquashFromTC critical section, generateTrapEvent, TrapPending); break."

**M4: Missing state cleanup in trap squash path**
- **Location:** §3.7 (trapSquash processing)
- **Description:** The spec says `trapSquash calls squashAll(tid)` and transitions to ROBSquashing, but does not enumerate: clearing `trapPending[tid]`, `trapInFlight[tid]`, `trapSquash[tid]`, and `noSquashFromTC[tid]`. In C++ `squashFromTrap()` (commit.cc:544-549), all four flags are explicitly cleared. Without these clears, `trapSquash` would remain asserted, causing repeated squashes every cycle.
- **Recommendation:** Add explicit state cleanup to §3.7 trapSquash processing: "Clear `trapPending[tid]`, `trapInFlight[tid]`, `trapSquash[tid]`, `noSquashFromTC[tid]`, and `bc_trap_pending[tid]`."

**M5 (REDUCED): FIP drain condition during ROBSquashing**
- **Location:** §3.10 ("When `commitStatus[tid] != ROBSquashing`")
- **Description (UPDATED):** FIP is only drained when not in ROBSquashing state, but Rename pushes FIP entries during ROBSquashing (its squash walk) — but ONLY in the fallback path (Phase 3). With checkpoint-based recovery, Phase 2 (forward replay) does not push FIP entries, so the FIFO does not fill during the common recovery walk. The original concern (FIFO fills in 2 beats and stalls the walk during ROBSquashing) is now scoped to the fallback path only.
- **Recommendation:** Either enable FIP drain during ROBSquashing (using full N_free bandwidth since commit is stalled) for the fallback path, or increase FIFO depth to accommodate the worst-case fallback squash volume (bounded by the checkpoint interval) to avoid stalling Rename's walk. Since the fallback path is bounded, the FIFO sizing is tractable.

**C1 (REDUCED, was Critical): FIP drain forward-progress guarantee**
- **Location:** §3.10 ("No `MaxDestRegs` minimum reservation (advisory only)")
- **Description (UPDATED):** With checkpoint-based recovery, the common squash path (Phase 1 restore + Phase 2 forward replay) does NOT push entries to FIP at all — Phase 1 restore returns post-checkpoint allocations to the FreeList. FIP is only populated by the no-checkpoint fallback path (Phase 3 free collection). The original Critical concern (FIP drain starvation during sustained commit bandwidth) therefore applies only to the fallback path. Multiple checkpoints at bounded intervals bound the worst-case fallback path length, reducing the severity from Critical to Major.
- **Remaining concern:** For the fallback path (no checkpoint covering the squash point), the original issues remain:
  (a) during ROBSquashing, FIP drain is disabled but Rename pushes entries (Phase 3), causing walk stall after 2 FIFO beats;
  (b) after transition to Running, sustained commit bandwidth at full width can starve FIP drain if the refill window is insufficient;
  (c) ROB-Rename walk coordination (see C2-reduced) needed to prevent Rename from reading removed ROB entries.
- **Recommendation:** Either (a) adopt the minimum drain reservation (MaxDestRegs ports) per gem5 spec for the fallback path, or (b) enable FIP drain during ROBSquashing (full N_free bandwidth), or (c) provide rigorous proof that back-pressure + refill-window drain is sufficient given bounded fallback path length.

**C2 (REDUCED, was Critical): ROB-Rename squash walk coordination**
- **Location:** §3.10, §3.7; Rename spec §1.7
- **Description (UPDATED):** With checkpoint-based recovery, Phase 2 (forward replay of survivors) is bounded by the checkpoint interval (typically a few instructions), much shorter than the full-ROB walk. This reduces the coordination window between ROB squash walk and Rename replay walk. The original Critical concern (Rename reading removed ROB entries) is reduced because the replay walk is short and bounded. Still required for the fallback path (Phase 3 may walk a longer segment if no checkpoint).
- **Recommendation:** Specify the coordination mechanism for both paths:
  - Common path (Phase 2): ROB entries between `CKPT.seqNum` and `squashed_inst.seqNum` must remain readable during the replay walk. Since the walk is short, ROB can simply not deallocate these entries until replay completes.
  - Fallback path (Phase 3): Same as original — ROB must not deallocate squashed entries until Phase 3 walk reads them, OR ROB provides walk data combinationally at squash initiation.

**M6 (NEW): Architectural-map read port for Commit's prevPhysReg derivation**
- **Location:** §3.4 step 3 (commit-time FreeList reclamation); RenameMap spec
- **Description:** The new commit-time FreeList reclamation derives `prevPhysReg` by reading `arch_map[arch]` before updating it. The RenameMap spec currently defines only a write interface (`cmt_map_set_*`); it does not define a read interface for the architectural map. Without an explicit read port or an augmented write-with-acknowledgment interface, Commit cannot derive `prevPhysReg`.
- **Recommendation:** Adopt Option B (augmented write with acknowledgment):
  - Inputs to RenameMap: `cmt_map_set_req_valid[N_commit]`, `cmt_map_arch_reg[N_commit × ArchRegIdWidth]`, `cmt_map_phys_reg[N_commit × PhysRegIdWidth]` (new mapping).
  - Output from RenameMap (same cycle): `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` (old mapping being replaced).
  - Commit logic: `if (cmt_map_phys_reg[i] != cmt_map_old_phys_reg[i]) FreeList.free(cmt_map_old_phys_reg[i]);` (skip pinned-reuse no-ops where `newPhysReg == old_phys`).
  - Update the RenameMap spec to define this interface and update §3.4 step 3 to describe the read-modify-write.
- **Note on critical path:** The read-modify-write (RenameMap read → FreeList free → RenameMap write) is combinational in the same cycle. For high-frequency designs, consider pipelining (read in cycle N, free + write in cycle N+1) — but this delays the architectural-map update by one cycle, which may affect interrupt precision and SquashAfter handling. Document the trade-off.

**M7 (NEW): Checkpoint save/restore stall awareness in Commit**
- **Location:** §3.1 (per-cycle phase ordering), §3.7 (squash processing)
- **Description:** During checkpoint save, Rename stalls for one cycle (no Decode consumption). During checkpoint restore, Rename is in `Squashing` state. Commit's existing `commitStatus != ROBSquashing` gating covers the restore case (Rename is squashing, Commit is in ROBSquashing). However, the spec does not explicitly note that checkpoint save is a Rename-local stall (Commit continues normally) and that the checkpoint boundary is recorded by Rename on the next successfully-consumed instruction.
- **Recommendation:** Add a note in §3.1:
  - "Checkpoint save (Rename-local stall): Commit continues `commitInsts()` normally; the architectural-map update interface (`cmt_map_set_*`) is driven as usual. Rename records the checkpoint boundary (current `spec_map` + `FreeList` state) without affecting Commit's behavior."
  - "Checkpoint restore (squash-equivalent stall): triggered by squash; Commit is in `ROBSquashing` and `commitInsts()` is skipped per existing gating. No additional stall condition required."

### Minor

**m1: Missing `lastCommitedSeqNum` update in normal commit**
- **Location:** §3.4 (normal commit steps)
- **Description:** `lastCommitedSeqNum[tid]` is listed as state (§2.1) but not included in the commit actions. C++ updates it at commit.cc:1038. It is needed for squashAll's empty-ROB fallback.
- **Recommendation:** Add step: "Update `lastCommitedSeqNum[tid] = head_inst.seqNum`."

**m2: Missing unconditional branch `branchTaken` forcing**
- **Location:** §3.7 (IEW squash processing)
- **Description:** C++ forces `branchTaken = true` for unconditional control-flow mispredicts (commit.cc:838-840). This ensures `bc_branch_taken` is correctly asserted for unconditional branches.
- **Recommendation:** Add: "If `ic_mispredict_inst[tid]` indicates an unconditional control instruction, force `bc_branch_taken[tid] = 1`."

**m3: Trap count off-by-one / latency inconsistency**
- **Location:** §3.6 (`trapCount[tid] = trapLatency - 1`) vs. §4.2 (trapLatency+1 cycle latency)
- **Description:** If trapCount starts at `trapLatency - 1` and decrements to 0 over `trapLatency-1` cycles, and trapSquash is detected in the next cycle, total latency from detection to backward bus is `trapLatency` cycles, not `trapLatency+1` as stated in §4.2.
- **Recommendation:** Either initialize `trapCount = trapLatency` to match §4.2's latency claim, or correct §4.2 to state `trapLatency` cycles.

**m4: `setCompleted()` for non-store instructions not mentioned**
- **Location:** §3.4
- **Description:** C++ calls `head_inst->setCompleted()` for non-store, fault-free instructions (commit.cc:1181-1183). If WB already marks instructions completed, this is redundant; the spec should state this explicitly.
- **Recommendation:** Either add the step to §3.4 or add a note that WB marks instructions completed, making this redundant in the HW model.

**m5: FIP per-thread drain arbitration not stated**
- **Location:** §3.10
- **Description:** In SMT, it is implied that only the commit-selected thread's FIP is drained (sharing commit bandwidth), but not explicitly stated.
- **Recommendation:** Add a sentence: "Only the SMT-selected thread's FIP is drained per cycle (same thread as commitInsts); other threads' FIPs wait."

**m6: IEW squash processing during ROBSquashing not explicitly noted**
- **Location:** §3.7
- **Description:** IEW squashes can arrive while the thread is already in ROBSquashing (superseding squashes). The code unconditionally sets `commitStatus = ROBSquashing`, which handles this correctly, but the spec should note this case.
- **Recommendation:** Add a note: "IEW squashes are processed even when the thread is already in ROBSquashing (superseding squash). The ROB squash walk is restarted with the new squash sequence number, and FIP is cleared before the new walk begins."

**m7: Interrupt guard approximation not clearly marked as deviation**
- **Location:** §3.11
- **Description:** The alternative guard (approximating `cpu->instList.empty()`) is described in a note block but not clearly marked as a known deviation from gem5 behavior that affects timing.
- **Recommendation:** Label as a deliberate deviation and note that it may cause interrupts to be processed earlier than gem5 (architecturally safe due to trap squash).

**m8: `youngestSeqNum` ROB update invariant not stated**
- **Location:** §3.7
- **Description:** With ADR 0001 (ROB owns youngestSeqNum), the spec should state that ROB sets its internal youngest_seqnum to `rob_squash_seqnum` on every squash, which correctly handles both IEW squashes (youngestSeqNum = squashed_inst) and trap/squashAll squashes (youngestSeqNum = lastCommitedSeqNum = squashed_inst because head_seqnum-1 = lastCommitedSeqNum).
- **Recommendation:** Add a note in §3.7: "On any squash, ROB updates its internal youngest_seqnum to rob_squash_seqnum. This is correct for all squash types because squashed_inst equals lastCommitedSeqNum for squashAll (trap/squashAfter) and equals the (possibly adjusted) squashed_inst for IEW squashes."

**m9 (NEW): Branch confidence signal routing documentation**
- **Location:** §1.6 (backward bus signals), O3 Control spec
- **Description:** `fe_branch_confidence_high[tid]` flows Frontend → Rename (for checkpoint save decisions). Commit does not consume this signal. The routing path (whether it travels on the backward bus or a dedicated frontend-to-rename wire) is a cross-block interface requirement that should be documented in the O3 Control spec.
- **Recommendation:** Add a cross-block interface note: "`fe_branch_confidence_high[tid]` is a Frontend → Rename signal (not consumed by Commit). Routing can be via a dedicated wire or the backward bus; this is an O3 Control spec decision. Commit's behavior is unaffected by this signal."

---

## 9. Recommendations

### Immediate Fixes (before CL implementation)

1. **Add architectural-map read port (M6):** Update RenameMap spec to define the write-with-acknowledgment interface (`cmt_map_old_phys_reg` returned on `cmt_map_set_*` cycle). Update §3.4 step 3 of Commit spec to describe the read-modify-write: read `old_phys` from `arch_map[arch]`; if `newPhysReg != old_phys`, free `old_phys` to FreeList; update `arch_map[arch] := newPhysReg`.

2. **Update commit-time FreeList reclamation (§3.4 step 3):** Replace "for each destination d where newPhysReg != prevPhysReg, push prevPhysReg to FreeList" with "for each destination d, read old_phys from arch_map[arch_reg]; if newPhysReg != old_phys, free old_phys to FreeList." Note that the ROB no longer stores `prevPhysReg` — only `newPhysReg` + 1-bit `allocated_new` flag.

3. **Add §3.9 checkpoint-based recovery subsection:** Formally describe Phase 1 (checkpoint restore, atomic, restores `spec_map` + FreeList), Phase 2 (forward replay of survivors OLDEST→YOUNGEST using `newPhysReg` only, updates `spec_map` only), Phase 3 (FIP free collection, fallback only). Note that the architectural map is NOT updated by Phase 1/2 — only by Commit at commit time.

4. **Specify checkpoint save/restore stall handling (M7):** Add notes in §3.1 distinguishing save (Rename-local stall, Commit continues) from restore (squash-equivalent stall, already gated by `commitStatus`).

5. **Document branch confidence signal routing (m9):** Add cross-block interface note that `fe_branch_confidence_high[tid]` is Frontend → Rename, not consumed by Commit.

6. **Fix FIP forward-progress for fallback path (C1-reduced, M5):** For the no-checkpoint fallback path, decide on one of:
   - **Approach A (recommended):** Enable FIP drain during ROBSquashing with full N_free bandwidth (since commit is idle), and add a minimum MaxDestRegs reservation during Running state per gem5 spec. Keep `cmt_fip_full` back-pressure as safety net.
   - **Approach B:** Size FIFO at `fallback_worst_case × MaxDestRegs` (bounded by checkpoint interval) and add minimum drain reservation per gem5 spec.

7. **Specify ROB-Rename walk coordination (C2-reduced):** For both Phase 2 (forward replay) and Phase 3 (fallback free collection), document that ROB entries in the walk range remain readable until the walk completes (or ROB provides walk data combinationally at squash initiation). Since Phase 2 is bounded by the checkpoint interval, this is straightforward.

8. **Fix cross-block signal widths (M1, M2):**
   - Align `N_fip` with `N_squash`: either set `N_fip = RmapSquashWidth × MaxDestRegs` or mandate `RmapSquashWidth = SquashWidth`. Note that this only matters for the fallback path (Phase 3) with checkpoints.
   - Change `cmt_map_set_ack` to either single-bit or per-slot consistently across Commit and RenameMap specs. With Option B (M6), per-slot ack is natural since it carries `cmt_map_old_phys_reg`.

9. **Fix M3 (MCE path), M4 (trap state cleanup), m1 (lastCommitedSeqNum), m2 (unconditional branch), m3 (trap count):** Add missing actions to the spec text.

### Recommended Improvements

10. **Clarify FIP clear + checkpoint interaction (§7.2):** Note that with checkpoints, FIP clear is sufficient (Phase 2 does not push FIP entries; Phase 1 handles reclamation). FIP clear + new walk from squash point is correct for the fallback path.

11. **Add ROB-Rename walk bandwidth matching:** State that ROB squash walk throughput and Rename replay walk throughput must match (both bounded by checkpoint interval for Phase 2; bounded by `SquashWidth` for Phase 3 fallback) to prevent structural hazards, or specify the skid/buffering needed when they differ.

12. **Normalize interface with FreeList spec:** Verify that `cmt_fl_free_req_valid[N_free]` width matches the FreeList's reclamation port width. Cross-check that the architectural-map read + write does not introduce a combinational loop (Commit reads `old_phys` from RenameMap, frees to FreeList, and writes new mapping to RenameMap in the same cycle). If a combinational loop is detected, pipeline the read-modify-write.

13. **Reset table:** §8 lists `tcSquash[tid]` reset value as "0 (retained for documentation; never set)." Consider removing tcSquash from the state table entirely to avoid confusion, since §2.1 already marks it out of scope.

14. **Update commit-time reclamation pseudocode:** §3.4 step 3 should include explicit pseudocode:
    ```
    for each dest d in head_inst.dests:
        if d.allocated_new:
            arch_reg = d.arch_reg
            new_phys = d.newPhysReg
            old_phys = arch_map[arch_reg]   # READ before update
            arch_map[arch_reg] = new_phys    # UPDATE
            if new_phys != old_phys:        # skip pinned-reuse no-ops
                FreeList.free(old_phys)     # FREE the old register
    ```

### Long-Term (RTL Derivation)

15. The multi-cycle trap FSM (§3.6 note) is the only remaining RTL-deferred feature (checkpoints are now required at CL). When RTL is derived, revisit the architectural-map read+write timing to ensure it meets the cycle time budget (the read-modify-write may be on the critical path; consider pipelining if needed).

16. The synthesis constraints in §3.9 for `checkEmptyROB` are well-specified. Similar constraints should be added for:
    - The architectural-map read-modify-write critical path (Commit → RenameMap read → FreeList free → RenameMap write in the same cycle).
    - `rob_find_inst → bc_squash_inst` on the squash critical path (mentioned in gem5 spec §2.4.3).

17. **Checkpoint storage sizing:** Multiple checkpoints imply storage cost (each checkpoint captures `spec_map` + `FreeList` state). The number of simultaneous checkpoints and the checkpoint interval should be parameters in the RTL config, with area/perf tradeoffs documented. The `fe_branch_confidence_high[tid]` signal controls when checkpoints are saved; high-confidence branches may trigger more frequent checkpoints, trading area for shorter fallback walks.

18. **FIP fallback path validation:** With checkpoints as the common case, the FIP fallback path (Phase 3) is exercised only when a squash point is older than the oldest checkpoint. Validate that the fallback path remains correct (no double-frees, no leaks) and that its performance impact is acceptable. If the fallback path is rare enough, the simpler Approach B (larger FIFO, no drain during ROBSquashing) may be acceptable for the fallback path even if it would have been unacceptable as the common path.
