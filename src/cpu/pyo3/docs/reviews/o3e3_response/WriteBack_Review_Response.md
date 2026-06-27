# WriteBack CL Spec — Round 3 Review Response

> Response to: `docs/reviews/o3e_3/WriteBack_review.md` (round-3 automated review, 13 issues: 3 HIGH, 6 MEDIUM, 4 LOW)
> CL spec under review: `docs/block_spec_cl/WriteBack_Block_Spec.md` (673 lines, NEW in round 2 per ADR 0007)
> Evidence base: gem5 `src/cpu/o3/iew.hh`, `iew.cc` (`writebackInsts()` 1380–1427; `executeInsts()` 1138–1377; `squashDueToBranch()` 473–494; `instToCommit()` 593–618), `src/cpu/o3/lsq_unit.cc` (WritebackEvent 63–88, SC path 880–910); ADRs 0001/0006/0007/0008/0009; sibling specs `IEWControl_Block_Spec.md`, `FUPool_Block_Spec.md`, `LSQ_Block_Spec.md`, `PhysRegFile_Block_Spec.md`, `Scoreboard_Block_Spec.md`, `IQ_Block_Spec.md`, `Commit_Block_Spec.md`; parent `O3_Execution_Spec.md`

## Verdict

**Concur with the review's "Changes requested" verdict.** All 3 HIGH issues are VALID and blocking (H1+H2 break the mispredict→squash path; H3 is a factually-wrong gem5 claim plus a performance bug). All 6 MEDIUM issues are VALID (M9 partially). All 4 LOW issues are VALID. The 13 issues decompose into:

- **7 purely internal** (H3, M4, M7, M8, L10, L11, L12) — propose direct spec fixes
- **6 cross-block** (H1, H2, M5, M6, M9, L13) — flag for main-agent arbitration; this spec is the focus of multiple arbitration requests (CB-1, IQ C3, IEWControl C2/C3) and those are independently verified below

The cross-block conflicts CB-1 (PhysRegFile), IQ C3, IEWControl C2, and IEWControl C3 are all VALID. IEWControl C9 / IEW Issue 1.1 (`has_stores_to_wb` ownership) is VALID but **out of scope for the WriteBack spec** — WriteBack is not in the store-writeback datapath.

---

## Issue-by-Issue Analysis

### H1 — Missing `wb_mispredict_*` outputs to IEW Control (§1.9) — VALID [Cross-block: IEWControl C2]

**Evidence (gem5):**
- Mispredict is detected in `IEW::executeInsts()` at `iew.cc:1296` (`if (inst->mispredicted() && !loadNotExecuted)`), immediately after `inst->execute()` at `iew.cc:1266` — i.e., in the Execute phase, NOT in `IEW::writebackInsts()` (iew.cc:1380).
- `IEW::squashDueToBranch()` (`iew.cc:473–494`) writes the squash bundle directly into the `toCommit` time buffer:
  - `toCommit->squash[tid] = true` (line 481)
  - `toCommit->squashedSeqNum[tid] = inst->seqNum` (line 482)
  - `toCommit->branchTaken[tid] = inst->pcState().branching()` (line 483)
  - `set(toCommit->pc[tid], inst->pcState())` + `inst->staticInst->advancePC(...)` (lines 485–486)
  - `toCommit->mispredictInst[tid] = inst` (line 488)
  - `toCommit->includeSquashInst[tid] = false` (line 489)

**Adaptation to CL (per ADRs 0006/0007/0009):**
- ADR 0006: FUPool owns Phase B compute → FUPool's Branch cluster is where `inst.compute()` runs and where the actual branch target is produced. Mispredict detection (comparing `actual_target` vs `predicted_target`, set by BPred at fetch) naturally happens at FU completion.
- ADR 0009: FUPool completion routes FUPool→WriteBack→IQ; WriteBack is the single consumer of `fu_complete_*` and the producer of `wb_wake_seqnum`. By extension, branch-resolution metadata rides the same path.
- ADR 0007: IEW Control owns the control plane (squash origination) — mispredict is detected in datapath (FUPool), forwarded by datapath (WriteBack), acted on by control (IEW Control).

So the CL signal path is **FUPool→WriteBack→IEW Control→Commit** (vs gem5's direct IEW.executeInsts→Commit). The extra hops are invisible at cycle-level per ADR 0009 §"Trade-offs" — WriteBack processes completion and signals IEW Control in the same `@update_once` phase. This is a deliberate adaptation that respects the control/datapath split. It makes sense.

**Cross-block verification:**
- IEWControl_Block_Spec.md §1.5 lines 74–76 **EXPECTS** the three signals from WriteBack:
  - `wb_mispredict_valid[MaxThreads]` (MaxThreads)
  - `wb_mispredict_inst[MaxThreads]` (BranchInfoWidth — `{seqNum, tid, pc, branchType, predictedTarget, branchTaken}`)
  - `wb_branch_taken[MaxThreads]` (MaxThreads)
- IEWControl §3.1 line 186: `if wb_mispredict_valid[tid] and not fetchRedirect[tid]:` — uses these signals for squash origination.
- WriteBack §1.9 (lines 144–150) defines ONLY `wb_drain_done` and `wb_sc_result` as outputs to IEW Control — **the three mispredict signals are MISSING**.
- WriteBack §1.8 line 125 defines `wb_rob_update_branch_taken`/`wb_rob_update_branch_mispredict` — these go to the ROB for record-keeping, NOT to IEW Control as a squash trigger. They are a separate, non-redundant datapath (ROB entry update vs. control-plane squash trigger).

**Decision:** Cross-block conflict (IEWControl C2). The arbitration is essentially resolved by the consumer's interface definition — IEW Control is the consumer and already specifies the three signals. Flag for main-agent arbitration to confirm IEW Control's interface is the source of truth, then apply the fix below.

**Proposed spec change (§1.9 WriteBack → IEW Control output table — add 3 rows):**

```
| `wb_mispredict_valid[MaxThreads]` | MaxThreads | A branch resolution arrived this cycle with a mispredict. Asserted when Phase C processes a completing branch whose `branch_mispredict` bit is set (per ADR 0009 — WriteBack aggregates FUPool Phase B branch completions). One-cycle combinational pulse |
| `wb_mispredict_inst[MaxThreads]` | BranchInfoWidth | Mispredicted branch info bundle: `{seqNum, tid, pc, branchType, predictedTarget, actualTarget}`. Valid when `wb_mispredict_valid`. Drives IEW Control's `ic_mispredict_inst` on `iew_to_commit` (IEWControl §1.1) |
| `wb_branch_taken[MaxThreads]` | MaxThreads | Actual branch direction (valid when `wb_mispredict_valid`). Drives IEW Control's `ic_branch_taken` (IEWControl §1.1) |
```

**Proposed spec change (§3.2 Phase C pseudocode — add step 5, concurrent with `wb_rob_update`):**

```python
# 5. Mispredict signaling to IEW Control (control-plane squash trigger)
if inst.flags.is_branch and inst.branch_mispredict:
    wb_mispredict_valid[tid] = 1
    wb_mispredict_inst[tid]  = {seqNum:         inst.seqnum,
                                tid:            inst.thread,
                                pc:             inst.pc,
                                branchType:     inst.branch_info.branch_type,
                                predictedTarget: inst.branch_info.predicted_target,
                                actualTarget:   inst.branch_info.actual_target}
    wb_branch_taken[tid]     = inst.branch_taken
```

(Dependent on H2 fix for population of `inst.branch_mispredict`/`inst.branch_info` in the pending WB queue.)

---

### H2 — Missing `branch_taken`/`branch_mispredict`/`branch_info` on `fu_complete` (§1.1) — VALID [Cross-block: FUPool]

**Evidence (gem5):**
- `inst->mispredicted()` (iew.cc:1296) reads `inst->predTaken()` / `inst->readPredTarg()` (set by BPred at fetch) and compares against the actual `inst->pcState()` after `inst->execute()` (iew.cc:1266). The branch resolution (taken/not-taken, actual target, mispredict flag) is produced by `inst->execute()` for branch/jump/call/return ops — i.e., at Execute time, by the FU.
- In the CL model with ADR 0006, FUPool owns Phase B compute, so FUPool's Branch cluster is the producer of branch-resolution metadata at completion time.

**Spec gaps (chain of missing signals):**
- WriteBack §1.1 (lines 25–31): `fu_complete` carries only `result_data[MaxDestRegs]` and `dest_count` — NO branch metadata.
- WriteBack §1.8 line 125: defines `wb_rob_update_branch_taken`/`wb_rob_update_branch_mispredict` — these need a source.
- WriteBack §3.2 lines 302–303: reads `inst.branch_taken`/`inst.branch_mispredict` from the pending WB queue entry — but the entry is never populated.
- WriteBack §3.1 lines 253–262 (FUPool push) and §3.4 lines 344–354 (LSQ push): both use `...` and never assign the branch fields.
- FUPool_Block_Spec.md §1.2 lines 68–73: `fu_complete` output table also omits branch metadata.
- FUPool §2.4 line 223: `execute_func` returns `result_data[MaxDestRegs]` only — no branch info.

**Cross-block verification:**
- The Branch cluster (FUPool §2.1 line 164) executes branch/jump/call/return ops. Per phased execution (parent spec §4.1), the `BranchResult` dataclass carries `new_npc`. The mispredict computation requires comparing `new_npc` against the predicted target — this is naturally done at FUPool completion.
- ADR 0006 D6 specifies the arrayed result interface for **register** destinations — but branch metadata (taken/mispredict/actual target) is **side-channel** info, not a register destination. The spec must extend `fu_complete` to carry this side-channel.

**Decision:** Cross-block conflict (FUPool). Flag for main-agent arbitration — both specs must be updated together. FUPool §1.2 + §2.4 must produce the branch metadata; WriteBack §1.1 + §3.1 must consume and forward it.

**Proposed spec change (§1.1 fu_complete table — add 3 rows):**

```
| `fu_complete_branch_taken` | 1 | Actual branch direction (1=taken). Valid only when `fu_complete_valid` and the op is a branch/jump/call/return (cluster=Branch); 0 for non-branches. Sourced from FUPool's pyisa execute result comparison against `inst.predicted_target` |
| `fu_complete_branch_mispredict` | 1 | Mispredict flag (1 = predicted target/direction != actual). Valid only for branch ops; 0 for non-branches |
| `fu_complete_branch_info` | BranchInfoWidth | Branch resolution bundle: `{actualTarget (PCStateWidth), branchType (3 bits), predictedTarget (PCStateWidth)}`. Valid when `fu_complete_valid` and op is a branch. Drives WriteBack's `wb_mispredict_inst` (H1, → IEW Control) and `wb_rob_update_branch_*` (§1.8, → ROB) |
```

**Proposed spec change (§3.1 FUPool push pseudocode — populate branch fields):**

```diff
 pending_wb_queue.push({
     seqnum:        seqnum,
     result_data:   result_data,
     dest_phys_reg: entry.dest_phys_reg,
     dest_count:    entry.dest_count,
     thread:        entry.thread,
     flags:         entry.flags,
-    fault:         NoFault,                      # FUPool Phase B is pure compute
+    fault:         pending_fu_complete.fault,    # NoFault for pure phased-compatible ops (L13)
+    branch_taken:      pending_fu_complete.branch_taken,       # NEW (H2)
+    branch_mispredict: pending_fu_complete.branch_mispredict,  # NEW (H2)
+    branch_info:       pending_fu_complete.branch_info,        # NEW (H2)
     ...
 })
```

**Coordinate with FUPool spec:**
- §1.2: add the same three signals to the `fu_complete` output table.
- §2.4: extend `execute_func` return value (or add a separate side-output) to carry branch metadata for branch-cluster ops. For non-branch ops, default to `{taken:0, mispredict:0, branch_info:0}`.
- §3.4 combinational output: source the branch metadata from the latched `completionResult` (non-pipelined) / `pipelinedPipeline[fu].tail` (pipelined) / `pending_compute` (1-cycle).

---

### H3 — Writeback filter incorrectly blocks younger instructions behind `!isExecuted` (§3.3, §4.3) — VALID [Purely internal]

**Evidence (gem5 `IEW::writebackInsts()`, iew.cc:1380–1427):**

```cpp
for (int inst_num = 0; inst_num < wbWidth &&
         toCommit->insts[inst_num]; inst_num++) {    // ← ALWAYS advances (inst_num++)
    DynInstPtr inst = toCommit->insts[inst_num];
    ...
    ppToCommit->notify(inst);                          // ← ALWAYS called (line 1398)
    if (!inst->isSquashed() && inst->isExecuted() &&
            inst->getFault() == NoFault) {              // ← GATES wake/setReg only (line 1405)
        int dependents = instQueue.wakeDependents(inst);
        for (int i = 0; i < inst->numDestRegs(); i++) {
            if (inst->renamedDestIdx(i)->
                    getNumPinnedWritesToComplete() == 0) {
                scoreboard->setReg(inst->renamedDestIdx(i));
            }
        }
    }
    // loop continues with inst_num++ — no retain, no stall, no head-of-line blocking
}
```

Key observations vs the spec's §3.3 "Skip — retain in queue ... Retains queue head — younger entries stall behind" and §4.3 "pointer does NOT advance; re-evaluated next cycle":

1. The `for` loop's `inst_num++` (line 1387 increment expression) ALWAYS runs — the queue head is **NEVER** retained.
2. `ppToCommit->notify(inst)` (line 1398) is called **UNCONDITIONALLY** — commit sees every instruction, including `!isExecuted` ones. (The actual ROB-to-Commit time-buffer write happened earlier at execute time in `instToCommit()` iew.cc:593–618; `ppToCommit->notify` is a probe/observer notification, but it confirms the instruction has already reached the commit pipeline.)
3. `wakeDependents` + `setReg` are gated by `isExecuted && !isSquashed && !fault` (line 1405) — these are the **only** operations skipped.
4. Strictly-ordered loads that have not yet executed are sent to commit; commit later releases them for re-execution via `replayMemInst` (iew.cc:1506, `fromCommit->commitInfo[tid].strictlyOrderedLoad`).

The spec's §3.3, §4.3 line 493, and §4.3 line 496 ("matches gem5's behavior for strictly-ordered loads and deferred SC completion") are **factually wrong versus gem5**.

**Why this matters in HW:**
- The spec's "retain and stall" creates head-of-line blocking: a strictly-ordered load at the queue head would block all younger completing instructions for many cycles until commit releases it. This is a performance bug and unnecessarily complex HW (stall logic at the queue head).
- gem5's "always advance, gate wake/setReg" is simpler HW (no stall logic) and higher performance.

**Decision:** Purely internal → propose fix.

**Proposed spec change (§3.3 Writeback Filter table — replace the `!isExecuted` row):**

```
| `!inst.isExecuted()` | Phase C partial: forward to ROB (`wb_rob_update_valid=1`, `wb_rob_update_set_completed=0`); suppress `rf_write`/`sb_set`/`wake`. ADVANCE queue pointer. | Not yet complete (strictly-ordered loads waiting for commit release; SC waiting for store writeback). The instruction is forwarded to the ROB uncompleted; commit will release it (strictly-ordered) or it will be re-executed via retry. The queue pointer advances so younger completions are NOT blocked. Matches gem5 `writebackInsts()` (`iew.cc:1387,1398,1405`) where the loop always advances, `ppToCommit->notify` is unconditional, and only `wakeDependents`/`setReg` are gated by `isExecuted()` |
```

**Proposed spec change (§4.3 Writeback Filter Timing table — replace the `!isExecuted` row):**

```
| `!isExecuted` | Phase C partial (forward to ROB uncompleted, no wake/setReg/rf_write); pointer ADVANCES |
```

**Proposed spec change (§4.3 commentary — replace line 496):**

```
> The `!isExecuted` partial path forwards the instruction to the ROB uncompleted (matching gem5's `ppToCommit->notify(inst)` at `iew.cc:1398`). The ROB marks the entry not-ready; commit handles the wait (strictly-ordered loads release via `replayMemInst` at `iew.cc:1506`, deferred SC completes via the 1-cycle `WritebackEvent`). Younger completions are NOT blocked — the queue pointer advances, mirroring gem5's always-advance `writebackInsts()` loop.
```

**Proposed spec change (§3.2 Phase C pseudocode — restructure to handle all three filter cases):**

```python
writebackInsts():
    for slot, inst in enumerate(pendingWBQueue_head[:WritebackWidth]):
        if inst.isSquashed():
            # Drop entirely; advance pointer; no outputs
            advance_pointer(slot)
            continue

        if not inst.isExecuted():
            # Phase C partial: forward to ROB uncompleted; suppress wake/setReg/rf_write
            wb_rob_update_valid[slot]         = 1
            wb_rob_update_seqnum[slot]        = inst.seqnum
            wb_rob_update_set_completed[slot] = 0          # NOT complete
            advance_pointer(slot)
            continue                                          # younger entries proceed next

        if inst.fault != NoFault:
            # Phase C partial: forward fault to ROB; suppress wake/setReg/rf_write
            wb_rob_update_valid[slot]         = 1
            wb_rob_update_seqnum[slot]        = inst.seqnum
            wb_rob_update_set_completed[slot] = 1
            wb_rob_update_fault[slot]         = inst.fault
            advance_pointer(slot)
            continue

        # Full Phase C: canonical ordering (wakeDependents → setReg → rf_write → wb_rob_update)
        # ... (existing §3.2 body for wake/setReg/rf_write/rob_update) ...
        advance_pointer(slot)

    # @update_ff: advance pending WB queue read pointer by WritebackWidth
    # @update_ff: deallocate in-flight table entry for each completed inst
```

---

### M4 — LSQ response handler hardcodes `dest_count: 1` (§3.4) — VALID [Purely internal]

**Evidence:**
- WriteBack §3.4 line 348: `dest_count: 1` hardcoded with comment "loads/AMO have 1 dest".
- WriteBack §1.3 line 58: `ro_inst_issued_dest_count` is signaled by ReadOperand at issue time.
- WriteBack §2.1 line 172: in-flight table entry stores `dest_count` from `ro_inst_issued_dest_count` (authoritative source, set at `ro_inst_issued`).
- LSQ_Block_Spec.md §1.4 line 58: `execute_resp(seqnum, tid, is_load, fault, result, forwarding_valid)` — sent for ALL memory ops including **regular non-AMO/non-SC stores** (which have `dest_count = 0` — they write only to memory, no PhysRegFile destination).

For regular non-AMO/non-SC stores, `dest_count = 0`. Hardcoding `dest_count = 1` would cause `rf_write_req_valid[0] = 1` and `wb_sb_set_req_valid[0] = 1` for a non-existent dest register whose `dest_phys_reg[0]` is uninitialized/zero in the in-flight entry. This is a **fatal invariant violation** against PhysRegFile §2.2 ("Multiple writeback slots targeting the same `phys_reg_id` in the same cycle is a fatal invariant violation") and would corrupt Scoreboard bit 0.

**Decision:** Purely internal → propose fix.

**Proposed spec change (§3.4 push pseudocode, lines 346–348):**

```diff
-        result_data:   [{valid: 1, data: resp.result}],   # single dest for loads/AMO
-        dest_count:    1,                           # loads/AMO have 1 dest
+        # Construct arrayed result_data based on entry.dest_count (authoritative from ro_inst_issued)
+        result_data:   [{valid: (entry.dest_count >= 1), data: resp.result}]
+                       + [{valid: 0, data: 0}] * (MaxDestRegs - max(entry.dest_count, 1)),
+        dest_count:    entry.dest_count,            # 0 for regular stores; 1 for loads/AMO/SC
```

Note: the arrayed `result_data` form still has `MaxDestRegs` entries; for `dest_count = 0` (regular stores), all entries are `{valid: 0}`. The §3.2 Phase C loop `for d in 0..inst.dest_count-1` correctly becomes a no-op for stores (matches the H3 fix — stores reach writeback as `isExecuted` partial path, only `wb_rob_update_set_completed=1` is asserted).

---

### M5 — `lsq_execute_resp` missing effective address (§1.2, §1.8) — VALID [Cross-block: LSQ]

**Evidence:**
- WriteBack §1.8 line 126: defines `wb_rob_update_effective_addr[WritebackWidth]` (AddrWidth) — load/store effective address.
- WriteBack §1.2 (lines 38–46): `lsq_execute_resp` carries `valid, seqnum, result, fault, is_sc, is_async` — **NO address**.
- LSQ §1.4 line 58: `execute_resp(seqnum, tid, is_load, fault, result, forwarding_valid)` — **NO address**.
- LSQ §2.1 line 137: `state_lq[].phys_addr` (translated physical address, set by DTLB resp).
- LSQ §2.2 line 170: `state_sq[].phys_addr`.

So `wb_rob_update_effective_addr` is defined as an output but has no producer. The address is in LSQ internal state but not transmitted to WriteBack.

**Use case:** The ROB records the effective address for memory instructions (used for memory-dependence prediction training, debug, and potential memory-ordering rollback). Without a source, the ROB field is stuck at zero.

For FUPool-completing ops (non-memory), `effective_addr` is don't-care (zero) — that path doesn't need a source. Only the LSQ path needs the address.

**Decision:** Cross-block conflict (LSQ) → flag for main-agent arbitration.

**Proposed spec change (§1.2 lsq_execute_resp table — add 1 row):**

```
| `lsq_execute_resp_effective_addr` | AddrWidth | Translated physical address (from `state_lq[lq_idx].phys_addr` for loads / `state_sq[sq_idx].phys_addr` for stores/AMO/SC). Populates `wb_rob_update_effective_addr` (§1.8) for memory ops. Don't-care (zero) for FUPool-completing ops |
```

**Proposed spec change (§3.4 push pseudocode — populate effective_addr):**

```diff
 pending_wb_queue.push({
     seqnum:        resp.seqnum,
     ...
+    effective_addr:   resp.effective_addr,    # NEW (M5) — from LSQ state_lq/state_sq phys_addr
     ...
 })
```

**Coordinate with LSQ spec §1.4:** add `effective_addr` (AddrWidth) to the `execute_resp` CallerIfcCL args. The LSQ populates it from `state_lq[lq_idx].phys_addr` (loads) or `state_sq[sq_idx].phys_addr` (stores/AMO/SC) when issuing `execute_resp`. For non-memory ops (FUPool path), WriteBack sets `effective_addr = 0` (don't-care).

---

### M6 — `rf_write` interface dimensioning mismatch (§1.5) — VALID [Cross-block: PhysRegFile CB-1, Scoreboard]

**Evidence:**
- WriteBack §1.5 line 82: `rf_write_req_valid[WritebackWidth]` — per-slot, NOT per-dest.
- WriteBack §1.6 line 97: `wb_sb_set_req_valid[WritebackWidth × MaxDestRegs]` — per-dest, flat-indexed `slot*MaxDestRegs + d`.
- WriteBack §3.2 lines 291–295: loops `for d in 0..inst.dest_count-1` and asserts `rf_write_req_valid = 1` for each dest — but `rf_write_req_valid` is dimensioned per-slot, so this either (a) creates multiple drivers on the same signal (illegal in HW), or (b) only the last dest's assertion survives (silent loss of earlier dest writes).
- Scoreboard_Block_Spec.md §1.1 line 20: expects `wbWidth × MaxDestRegs` setReg slots — per-dest.
- PhysRegFile_Block_Spec.md §2.2 line 51: "Each `writeReg_<w>` is hardwired to pending slot `w` (fixed port mapping); no runtime slot parameter."
- PhysRegFile §5.4 line 300: "Exceeding `WritePorts[class]` writes to a given class in a single cycle is a fatal invariant violation."
- PhysRegFile §7 lines 387–393: `WritePorts[class] = WritebackWidth` per class.

So there are three coupled mismatches:
1. **WriteBack §1.5 vs §1.6:** `rf_write` is per-slot while `wb_sb_set` is per-dest — internally inconsistent.
2. **WriteBack §3.2 vs §1.5:** the loop drives `rf_write_req_valid` once per dest, but there's only one valid bit per slot.
3. **WriteBack §3.2 vs PhysRegFile §7:** worst-case `WritebackWidth × MaxDestRegs` writes per cycle (if all multi-dest instructions target the same class) exceeds `WritePorts[class] = WritebackWidth`.

**HW-friendliness analysis (CB-1):**

| Interpretation | WriteBack complexity | PhysRegFile impact | Scoreboard impact | Multi-dest single-cycle (ADR 0006 D6) |
|----------------|----------------------|---------------------|--------------------|----------------------------------------|
| Per-slot (current §1.5) | Internal arbitration/serialization needed | `WritePorts[class] = WritebackWidth` (unchanged) | Already per-dest — needs bridge | Violated (multi-dest must span cycles) |
| Per-dest (PhysRegFile review rec) | Flat indexing `slot*MaxDestRegs + d` (matches §1.6) | `WritePorts[class] = WritebackWidth` IF structural constraint "≤1 dest/class/inst/cycle" holds (true RISC-V) | Already per-dest — direct match | Preserved |

**Verdict:** The per-dest interpretation is more HW-friendly:
- Matches Scoreboard §1.1 (already per-dest).
- Avoids WriteBack-internal arbitration/serialization for multi-dest.
- Preserves ADR 0006 D6 invariant ("all dests of an instruction complete in a single Phase C cycle").
- Keeps PhysRegFile §7 unchanged IF the structural constraint "≤1 dest per class per instruction per cycle" holds (true for RISC-V baseline: each instruction writes at most one Int, one FP, one CC — never two of the same class).

**Decision:** Cross-block conflict (CB-1: PhysRegFile, Scoreboard) → flag for main-agent arbitration. Recommend adopting the per-dest interpretation.

**Proposed spec change (§1.5 rf_write table — replace the 4 rows with per-dest dimensioning, matching §1.6):**

```
| `rf_write_req_valid[WritebackWidth × MaxDestRegs]` | WritebackWidth × MaxDestRegs | Per-writeback-slot, per-destination write request. Flat-indexed as `slot*MaxDestRegs + d`. Matches `wb_sb_set_req_valid` (§1.6) and Scoreboard §1.1 expectations |
| `rf_write_phys_reg[WritebackWidth × MaxDestRegs]` | WritebackWidth × MaxDestRegs × PhysRegIdWidth | Destination physical register per (slot, dest) pair |
| `rf_write_data[WritebackWidth × MaxDestRegs]` | WritebackWidth × MaxDestRegs × RegDataWidth | Result data per (slot, dest) pair (from `fu_complete_result_data[]` or `lsq_execute_resp_result`) |
| `rf_write_reg_class[WritebackWidth × MaxDestRegs]` | WritebackWidth × MaxDestRegs × RegClassWidth | Register class per (slot, dest) pair (routes to sub-file write port) |
```

**Proposed spec change (§1.5 commentary — replace lines 87):**

```
> Multi-dest handling (ADR 0006 D6 / C1 fix): for an instruction with multiple dests, WriteBack asserts `rf_write_req_valid` for each valid entry in `fu_complete_result_data[MaxDestRegs]`, flat-indexed as `slot*MaxDestRegs + d` for `d in 0..dest_count-1`. All dests are written in a single Phase C cycle. `pinned_writes_remaining` (§2.3, M7 fix) gates `setReg` until all dests are written.
>
> Per-class write port budget (CB-1 resolution): PhysRegFile §7 defines `WritePorts[class] = WritebackWidth`. The per-dest flat indexing assumes the structural constraint that no instruction writes more than one dest to the same register class in the same cycle (true for RISC-V baseline — each inst writes ≤1 Int, ≤1 FP, ≤1 CC). For ISAs that violate this constraint (e.g., paired-register destinations), either `WritePorts[class]` must be increased to `WritebackWidth × MaxDestRegs` or WriteBack must add per-class write-port arbitration (stall when budget exceeded). Coordinate with PhysRegFile §2.2/§4.2/§7.
```

**Proposed spec change (§3.2 Phase C pseudocode — rf_write loop):**

```python
# 3. PhysRegFile write (per-dest, flat-indexed — matches §1.6 wb_sb_set)
for d in 0..inst.dest_count-1:
    flat_idx = slot*MaxDestRegs + d
    rf_write_req_valid[flat_idx] = 1
    rf_write_phys_reg[flat_idx]  = inst.dest_phys_reg[d]
    rf_write_data[flat_idx]      = inst.result_data[d].data    # arrayed (ADR 0006 D6)
    rf_write_reg_class[flat_idx] = class_of(inst.dest_phys_reg[d])
```

---

### M7 — `pinnedWritesToComplete` indexing and decrement logic errors (§2.3, §3.2) — VALID [Purely internal]

**Evidence:**
- WriteBack §2.1 line 166: in-flight entry fields list — `seqnum, dest_phys_reg[MaxDestRegs], dest_count, thread, flags, issued, executed, pending_wb, isSquashed` — does NOT include `pinnedWritesToComplete`.
- WriteBack §2.3 line 216: declares `pinnedWritesToComplete[seqnum]` as a separate seqnum-indexed array — implies parallel CAM lookup.
- WriteBack §3.2 line 282: `pinnedWritesToComplete[inst.seqnum]--` — decremented ONCE per instruction (before the dest loop), not per-dest.
- WriteBack §3.2 lines 285–288: loop checks `if pinnedWritesToComplete[inst.seqnum] == 0` per dest — but with a single pre-loop decrement, the counter never reaches 0 for `dest_count ≥ 2` (e.g., starts at 2, decremented to 1, then loop checks `== 0` twice — always false).

**Gem5 reference:** `inst->renamedDestIdx(i)->getNumPinnedWritesToComplete()` (iew.cc:1412) — the counter is **per-physical-register** (a field of `PhysRegId`), checked inside the dest loop. The gem5 model is per-dest, not per-instruction.

**Decision:** Purely internal → propose fix.

**Proposed spec change (§2.1 in-flight entry fields — add `pinned_writes_remaining`):**

```
| `pinned_writes_remaining` | log2(MaxDestRegs+1) | Per-instruction counter for multi-dest writes (was `pinnedWritesToComplete` in IEW §2.4). Initialized to `dest_count` at `ro_inst_issued` (sourced from `ro_inst_issued_initial_pinned`, §1.3). Decremented per dest at Phase C; `wb_sb_set_req_valid` gated by `== 0` |
```

**Proposed spec change (§2.3 — replace the `pinnedWritesToComplete[seqnum]` row):**

```
> Moved to in-flight table entry field `pinned_writes_remaining` (§2.1). No separate seqnum-indexed array — the counter is read/written via the in-flight table entry, no parallel CAM lookup needed (HW-friendlier: avoids a second CAM search per Phase C operation).
```

**Proposed spec change (§3.2 pseudocode — fix decrement logic, per-dest):**

```python
# 1. Wake dependents (must precede scheduleReadyInsts in same cycle)
wb_wake_seqnum_valid[slot] = 1
wb_wake_seqnum[slot]       = inst.seqnum           # IQ CAMs dependency graph

# 2. Scoreboard update (gated by pinned_writes_remaining == 0; per-dest decrement)
remaining = inst.pinned_writes_remaining
for d in 0..inst.dest_count-1:
    remaining -= 1                                       # per-dest decrement
    if remaining == 0:
        flat_idx = slot*MaxDestRegs + d
        wb_sb_set_req_valid[flat_idx] = 1
        wb_sb_set_phys_reg[flat_idx]  = inst.dest_phys_reg[d]
inst.pinned_writes_remaining = 0                         # all dests written this cycle (ADR 0006 D6)
```

Note: per ADR 0006 D6, all dests complete in a single Phase C cycle, so `pinned_writes_remaining` typically goes from `dest_count` to 0 in one cycle. The counter is retained for edge cases (LSQ async writebacks splitting dests across cycles, if ever supported) and explicit gating of `setReg` until all dests are confirmed written to PhysRegFile.

---

### M8 — LSQ completion handler does not set `executed=1` (§3.4) — VALID [Purely internal]

**Evidence:**
- WriteBack §3.4 line 354: sets `entry.pending_wb = 1` only — does NOT set `entry.executed = 1`.
- WriteBack §3.5 line 380: SC failure path (WritebackEvent fires) DOES set `executed = 1` in the in-flight table.
- WriteBack §1.4: `ro_inst_executed` is the path for the executed flag from LSQ (separate CallerIfcCL method, concurrent with `execute_resp`).
- gem5 `lsq_unit.cc`: `inst->setExecuted()` is called inside LSQ paths at lines 625, 660, 716, 1112 — i.e., LSQ sets executed at execute_resp time, concurrently with the response.

**Race condition risk:**
If `lsq_execute_resp` arrives in `pending_lsq_execute_resp` and `ro_inst_executed` arrives in `pending_ro_inst_executed` in the same cycle, the `@update_once` processing order matters. If `execute_resp` is processed first, `pending_wb = 1` but `executed = 0` — the next cycle's filter (§3.3 with the H3 fix) forwards to ROB uncompleted and advances the pointer. Per the H3 fix this is benign (no head-of-line blocking), but the wake/setReg/rf_write for that instruction never fires — the instruction is silently dropped from the wakeup path. This is a correctness bug.

**Decision:** Purely internal → propose fix (defensive set).

**Proposed spec change (§3.4 push pseudocode — line 354):**

```diff
-    entry.pending_wb = 1
+    entry.pending_wb   = 1
+    entry.executed     = 1          # defensive set — LSQ asserts ro_inst_executed concurrently
+                                    # (lsq_unit.cc:625,660,716,1112); defensive set avoids
+                                    # @update_once ordering dependence between two CallerIfcCL methods
```

Alternatively, document in §1.4 that `lsq_execute_resp` and `ro_inst_executed` are always asserted in the same cycle for memory ops, and that `ro_inst_executed` is processed first in `@update_once`. But the defensive set is safer and matches gem5's `lsq_unit.cc` behavior of setting `executed` directly inside the LSQ.

---

### M9 — Per-cluster FUPool completion inputs not addressed (§1.1) — PARTIALLY VALID [Cross-block: FUPool]

**Evidence:**
- WriteBack §1.1 line 23: "Single output port from FUPool (per ADR 0009)."
- ADR 0008: FUPool splits into 5 clusters (Int, Float, Branch, Vector, Mem), each with its own FUs.
- FUPool §1.2 line 77: "Multi-completion: When multiple FUs complete in the same cycle, the completion bus is `CompletionWidth = Min(IssueWidth, NumFUs_in_cluster)` slots wide per cluster; overflow completions are buffered internally and serialized across subsequent cycles."
- FUPool §1.4 note (line 47): "interfaces in §1.4–§1.6 are replicated per cluster; §1.1–§1.3 (including fu_complete) carry an implicit cluster tag derived from `fu_op_class`."

So FUPool's stated design is: ONE shared `fu_complete` interface with `CompletionWidth` slots per cluster, internally serialized across clusters when overflow occurs. The "single output port" in WriteBack §1.1 is consistent with this IF the interface is arrayed with enough slots to carry simultaneous per-cluster completions.

**Worst-case analysis:**
- 5 clusters × `Min(IssueWidth, NumFUs_c)` completions per cycle = up to `5 × IssueWidth` worst-case (e.g., 5 × 2 = 10 for `IssueWidth=2`).
- Plus LSQ responses (1+ per cycle for memory ops).
- Pending WB queue depth is `WritebackWidth × 2` (recommended) — may be insufficient if `WritebackWidth` is small and cluster completions burst.

**Verdict:** PARTIALLY VALID. The single-port design is acceptable IF (a) the interface is arrayed to carry per-cluster completions and (b) the pending WB queue write bandwidth matches the worst-case enq rate. The spec is underspecified on both points. Not a blocking issue if FUPool's internal serialization is honored, but the queue sizing must be revisited.

**Decision:** Cross-block conflict (FUPool) → flag for main-agent arbitration. Recommend the arrayed-interface option (matches FUPool §1.2 line 77 "CompletionWidth slots per cluster").

**Proposed spec change (§1.1 fu_complete — clarify interface is arrayed):**

```
> **Per-cluster completion aggregation (ADR 0008):** FUPool produces completions from 5 independent clusters. The `fu_complete` interface is arrayed as `fu_complete[TotalCompletionSlots]` where `TotalCompletionSlots = sum_c(Min(IssueWidth_c, NumFUs_c))` (e.g., for Int=2, Float=1, Branch=1, Vector=1, Mem=1 with IssueWidth=2: 5 slots). Each slot carries an implicit cluster tag derived from `fu_op_class` (FUPool §1.4 note). FUPool-internal serialization buffers overflow completions across cycles (FUPool §1.2 line 77). The pending WB queue write bandwidth (§2.2) must accommodate `TotalCompletionSlots + MaxAsyncWritebacksPerCycle` enqueues per cycle.
```

**Proposed spec change (§6 design parameters — update `PendingWBQueueDepth`):**

```diff
-| `PendingWBQueueDepth` | `WritebackWidth × 2` (recommended) | Bounded pending writeback queue depth; ≥ `MaxWidth + MaxAsyncWritebacksPerCycle` |
+| `PendingWBQueueDepth` | `max(WritebackWidth × 2, TotalCompletionSlots + MaxAsyncWritebacksPerCycle + WritebackWidth)` (recommended) | Bounded pending writeback queue depth; sized to absorb worst-case per-cycle completions (5 FUPool clusters + LSQ responses) plus Phase C drain rate |
```

---

### L10 — Sibling spec hierarchy labeling is incorrect (line 5) — VALID [Purely internal, cosmetic]

**Evidence:**
- WriteBack §6 line 5: lists "Sibling specs (control plane): IEW_Block_Spec, Dispatch_Block_Spec, IQ_Block_Spec, IEWControl_Block_Spec."
- ADR 0007 hierarchy (lines 21–33): Dispatch, IQ, IEWControl are **children of IEW** (not siblings of WriteBack). IEW_Block_Spec is a sibling (same parent O3 Execution). WriteBack is a child of O3 Execution (sibling of IEW).
- WriteBack §6 line 11 confirms: "child of the O3 Execution block."

So Dispatch/IQ/IEWControl are nieces/nephews of WriteBack, not siblings.

**Decision:** Purely internal → propose fix (cosmetic).

**Proposed spec change (lines 5–7):**

```diff
-> **Sibling specs (control plane):** [IEW_Block_Spec.md](IEW_Block_Spec.md), [Dispatch_Block_Spec.md](Dispatch_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
+> **Sibling spec (control plane container):** [IEW_Block_Spec.md](IEW_Block_Spec.md)
+> **Nieces/nephews (children of IEW):** [Dispatch_Block_Spec.md](Dispatch_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQ_Block_Spec.md](LSQ_Block_Spec.md)
> **Sibling specs (shared resources):** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
```

---

### L11 — Pending WB queue element declares fields never populated (§2.2) — VALID [Purely internal, dependent on H2/M5]

**Evidence:**
- WriteBack §2.2 line 197: pending WB queue element declares `branch_taken, branch_mispredict, effective_addr, misc_reg_val[], misc_reg_idx[]`.
- WriteBack §3.1 push (lines 253–262) and §3.4 push (lines 344–354): both use `...` — none of these fields are populated.
- `branch_taken`/`branch_mispredict`: never populated (consequence of H2).
- `effective_addr`: never populated (consequence of M5).
- `misc_reg_val[]`/`misc_reg_idx[]`: never populated AND never driven in §3.2 outputs (see L12).

**Decision:** Purely internal → propose fix (after H2/M5 fixes; remove misc_reg per L12).

**Proposed spec change (§2.2 storage description — update field list after H2/M5/L12 fixes):**

```
| Storage | `PendingWBQueueDepth` entries, each holding `{seqnum, result_data[MaxDestRegs], dest_phys_reg[MaxDestRegs], dest_count, thread, flags, fault, branch_taken, branch_mispredict, branch_info (BranchInfoWidth), effective_addr, isSquashed, isExecuted}` |
```

(Removed `misc_reg_val[]`, `misc_reg_idx[]` per L12; added `branch_info` per H2; `effective_addr` now populated per M5; `branch_taken`/`branch_mispredict` now populated per H2.)

---

### L12 — Misc reg write signals in wb_rob_update have no producer (§1.8) — VALID [Purely internal]

**Evidence:**
- WriteBack §1.8 line 127: `wb_rob_update_misc_reg_val[WritebackWidth][MaxMiscRegs]` and `wb_rob_update_misc_reg_idx[WritebackWidth][MaxMiscRegs]`.
- WriteBack §3.2 lines 297–305: pseudocode does NOT assign these signals.
- Neither `fu_complete` (§1.1) nor `lsq_execute_resp` (§1.2) carries misc reg data.
- gem5: CSR/misc register writes occur at **COMMIT** time (via `ThreadContext::setMiscReg()`), not at execute/writeback.
- PhysRegFile §2.3 (cross-reference): "Misc register data is stored in a separate CSR file, written only at Commit time and read by Execute for CSR-reading instructions."
- PhysRegFile §3.1 line 86: "Miscellaneous | 7 | **none** | **none** | N/A | No data SRAM — CSR file lives elsewhere."

**Decision:** Purely internal → propose fix (remove unused signals).

**Proposed spec change (§1.8 wb_rob_update table — remove 1 row):**

```diff
-| `wb_rob_update_misc_reg_val[WritebackWidth][MaxMiscRegs]` / `wb_rob_update_misc_reg_idx[WritebackWidth][MaxMiscRegs]` | DataWidth / RegIdWidth | Misc (CSR) dest values/indices |
```

Add a note: "CSR/misc register writes occur at commit time via the ThreadContext CSR file (PhysRegFile §2.3), not at writeback. WriteBack does not forward misc reg data."

---

### L13 — FUPool fault hardcoding may be incomplete (§3.1 line 260) — VALID [Cross-block: FUPool, weak]

**Evidence:**
- WriteBack §3.1 line 260: `fault: NoFault` hardcoded with comment "FUPool Phase B is pure compute."
- FUPool §2.4 line 240: monolithic_execute wrapper "calls `inst.execute(xc)` rather than the dispatch table" — `inst.execute()` can produce faults.
- gem5 `iew.cc:1265–1269`: `if (inst->getFault() == NoFault) { inst->execute(); ...}` — execute can replace a NoFault with a real fault (illegal instructions, FP exceptions configured to trap).
- gem5 `iew.cc:1242–1250`: for faulting stores, `inst->setExecuted(); instToCommit(inst);` — the fault is propagated to commit.

For phased-compatible categories (pure compute), faults should be detected pre-execute (at decode/rename), so `fault: NoFault` is mostly correct. But for the monolithic-fallback path (CSR, SYSTEM_*, LSU_ATOMIC, LSU_LR_SC, ZCMP_*, PSEUDO_OP, SYSTEM_VSETVL, VEC_* — see ReadOperand §3.1 / parent spec §4.2), `inst.execute(xc)` can produce faults that must propagate.

**Decision:** Cross-block conflict (FUPool, weak) → flag for main-agent arbitration. The fix is straightforward but requires FUPool §1.2 + §2.4 agreement.

**Proposed spec change (§1.1 fu_complete table — add 1 row):**

```
| `fu_complete_fault` | FaultWidth | Fault from Phase B compute (0 = NoFault for pure phased-compatible ops; non-zero for monolithic-fallback ops that faulted in `inst.execute(xc)`). Default NoFault for the pure phased-compatible path; the monolithic_execute wrapper (FUPool §2.4) populates this with the actual fault |
```

**Proposed spec change (§3.1 push pseudocode — line 260):**

```diff
-        fault:         NoFault,                      # FUPool Phase B is pure compute
+        fault:         pending_fu_complete.fault,    # NoFault for pure phased-compatible ops;
+                                                    # non-zero for monolithic-fallback faults
```

If FUPool's pure phased-compatible path is structurally guaranteed to never fault (faults detected at decode/rename), document this guarantee in FUPool §2.4 and reference it from WriteBack §3.1. The defensive `fu_complete_fault` signal is still recommended for the monolithic-fallback path.

---

## Cross-Block Conflicts (consolidated)

### CB-1 (PhysRegFile) — WriteBack §1.5/§3.2 `rf_write` dimensioning — VALID

**Conflict:** WriteBack §1.5 dimensions `rf_write` per-slot (`WritebackWidth`); PhysRegFile §7 dimensions `WritePorts[class] = WritebackWidth`; Scoreboard §1.1 expects per-dest (`wbWidth × MaxDestRegs`). WriteBack §3.2 loops per-dest but only has per-slot valid bits. WriteBack §1.6 (`wb_sb_set`) is already per-dest — internally inconsistent with §1.5.

**HW-friendliness verdict:** The **per-dest interpretation** (PhysRegFile review recommendation) is more HW-friendly:
- Matches Scoreboard §1.1 (already per-dest) — no bridge logic.
- Avoids WriteBack-internal arbitration/serialization for multi-dest.
- Preserves ADR 0006 D6 invariant ("all dests of an instruction complete in a single Phase C cycle").
- Keeps PhysRegFile §7 unchanged IF the structural constraint "≤1 dest per class per instruction per cycle" holds (true for RISC-V baseline — each inst writes ≤1 Int, ≤1 FP, ≤1 CC; never two of the same class in one instruction).

**Recommendation:** Adopt per-dest interpretation. WriteBack §1.5 changes to `[WritebackWidth × MaxDestRegs]` flat-indexed (matching §1.6). PhysRegFile §7 unchanged. Add a note in WriteBack §1.5 about the per-class structural constraint and the path for ISAs that violate it (increase `WritePorts[class]` to `WritebackWidth × MaxDestRegs`, or add per-class write-port arbitration in WriteBack).

### IQ C3 — `wb_wake_seqnum` must carry `decr_wb_outstanding` bit for squashed ops — VALID

**Conflict:** WriteBack §1.7 sends only `wb_wake_seqnum_valid[WritebackWidth]` + `wb_wake_seqnum[WritebackWidth]` (no `decr_wb_outstanding` bit). The IQ spec §5.6 line 591 decrements `state_wbOutstanding` on multi-cycle completion path. For squashed ops, WriteBack §3.3 (after H3 fix) drops the entry — but `state_wbOutstanding` was incremented at issue time and must be decremented to avoid drain deadlock.

**Gem5 reference:** In gem5, the `FUCompletion` event always fires (even for squashed ops), and `wbOutstanding` is decremented when the event fires. The IQ's `isSquashedInIQ()` check (referenced in IQ §5.6 line 151) filters out the wake but the decrement still happens.

**HW-friendly resolution:** WriteBack should ALWAYS assert `wb_wake_seqnum_valid` for any completion (squashed or not), so the IQ can decrement `wbOutstanding`. The IQ then internally checks `inst.squashed` to decide whether to actually walk the dependency graph (skip if squashed). This matches gem5's `isSquashedInIQ()` behavior (IQ spec §5.6 line 151). No new bit is strictly needed — just documentation that WriteBack doesn't suppress `wb_wake_seqnum_valid` for squashed ops.

Note: with the H3 fix, the WriteBack filter for `isSquashed` "drop entirely; no outputs" must be revised — `wb_wake_seqnum_valid` should still be asserted for squashed completions (to decrement `wbOutstanding`), while suppressing `rf_write`/`wb_sb_set`/`wb_rob_update_set_completed`. The `wb_rob_update_valid` may also need to fire (with `set_completed=0` and a `squashed=1` flag) for ROB bookkeeping — coordinate with the ROB spec.

**Recommendation:** Flag for main-agent arbitration (WriteBack §1.7 + §3.2/§3.3 + IQ §5.6 + ROB spec must agree). The cleanest fix is: WriteBack sends `wb_wake_seqnum_valid` for ALL completions (squashed or not); IQ decrements `wbOutstanding` on every `wb_wake_seqnum_valid` and internally filters the wake for squashed producers.

### IEWControl C2 — Mispredict signals routed via WriteBack — VALID (adaptation, verified)

**Verification against gem5:** In gem5, mispredict detection happens in `IEW::executeInsts()` (iew.cc:1296) directly on the DynInst after `inst->execute()` (iew.cc:1266). The squash bundle is written to `toCommit` via `squashDueToBranch()` (iew.cc:473–494) — direct IEW→Commit. There is NO `wb_mispredict_*` signal in gem5.

**Adaptation in CL:** Per ADR 0006 (FUPool owns Phase B compute), ADR 0007 (IEWControl owns control plane), ADR 0009 (FUPool→WriteBack completion routing), the CL path is **FUPool→WriteBack→IEWControl→Commit**. The extra hop is invisible at cycle-level (per ADR 0009 §"Trade-offs" — WriteBack processes completion and signals IEW Control in the same `@update_once` phase). This is a deliberate adaptation that respects the control/datapath split: FUPool detects the mispredict at FU completion (Phase B), WriteBack forwards the metadata (Phase C), and IEW Control originates the squash (control plane). The 3-signal interface (`wb_mispredict_valid`, `wb_mispredict_inst`, `wb_branch_taken`) is exactly what IEWControl §1.5 lines 74–76 expects.

**Verification of consumer interface:** IEWControl §1.5 lines 74–76 EXPECTS the three signals from WriteBack; IEWControl §3.1 line 186 (`if wb_mispredict_valid[tid] and not fetchRedirect[tid]:`) consumes them for squash origination. So the consumer-side interface is already defined; the gap is solely on the WriteBack producer side (§1.9 missing the 3 signals).

**Verdict:** VALID — confirmed by gem5 source (`iew.cc:1296` mispredict detection, `iew.cc:473–494` squash bundle) and resolved by the consumer interface definition in IEWControl §1.5. The WriteBack spec's gap (missing the 3 signals in §1.9) is a real bug — fix per H1 above. No spec-author conflict on direction or semantics; both specs agree WriteBack produces and IEW Control consumes. The gem5 "direct IEW→Commit" path is intentionally re-routed as FUPool→WriteBack→IEW Control→Commit in the CL model per ADRs 0006/0007/0009 — this is a documented adaptation, not a deviation.

### IEWControl C3 — SC signal direction mismatch (`ic_sc_complete` / `ic_sc_fault`) — VALID

**Conflict:** WriteBack §1.9 and §3.5 list `ic_sc_complete` and `ic_sc_fault` as **IEWControl→WriteBack inputs** (width `MaxThreads`, 1-bit each). IEWControl §1.4 and §3.6 list the **same signals as WriteBack→IEWControl outputs** with a structured payload (width `1 + SeqNumWidth + 1` bits: `{valid, seqNum, succeeded/fault}`). The two specs disagree on direction AND payload.

**Gem5 reference:** `lsq_unit.cc:880–910` (SC `completeStore` path) and `iew.cc:473–494` (`squashDueToBranch`): the SC result is determined at the LSQ during store writeback (`completeStore()`), then propagated to commit via the time buffer. In the CL model with ADR 0007 (control/datapath split) and the round-2 resolution "SC split: WriteBack owns datapath (LL/SC reservation check), IEWControl owns control (retry coordination)", WriteBack is the datapath owner that performs the LL/SC reservation check and **knows the SC result first**. IEW Control then consumes the result for control-plane retry coordination.

**Verdict:** VALID — the IEWControl view is correct (WriteBack→IEWControl output direction). WriteBack's listing of these signals as inputs (IC→WB) is reversed. Additionally, WriteBack §1.9 also defines `wb_sc_result[MaxThreads]` as a separate WB→IC output — this is **redundant** with `ic_sc_complete.succeeded` and should be removed/merged into the structured `ic_sc_complete` payload.

**Recommendation:** Flag for main-agent arbitration. Adopt the IEWControl view:
1. Reverse direction in WriteBack §1.9 + §3.5: `ic_sc_complete` / `ic_sc_fault` become WB→IC outputs with structured payload `{valid, seqNum, succeeded/fault}` (width `1 + SeqNumWidth + 1`).
2. Remove `wb_sc_result[MaxThreads]` from WriteBack §1.9 — its information is subsumed by `ic_sc_complete.succeeded`.

**Proposed spec change (§1.9 — replace the `ic_sc_complete` / `ic_sc_fault` input rows and remove `wb_sc_result`):**

```
| `ic_sc_complete` | 1 + SeqNumWidth + 1 | WriteBack → IEW Control. SC completion notification: `{valid, seqNum, succeeded}`. Asserted when Phase C processes a completing store-conditional whose LL/SC reservation check has been performed. `succeeded=1` if the store succeeded; `succeeded=0` if the reservation was lost (IEW Control initiates retry) |
| `ic_sc_fault` | 1 + SeqNumWidth + 1 | WriteBack → IEW Control. SC fault notification: `{valid, seqNum, fault}`. Asserted when an SC completes with a fault (e.g., memory access fault). IEW Control coordinates the fault path with Commit |
```

(Remove `wb_sc_result[MaxThreads]` row — redundant with `ic_sc_complete.succeeded`.)

**Proposed spec change (§3.5 — reverse direction, add structured payload population):**

```python
# SC completion (LL/SC reservation check performed at WriteBack)
if inst.flags.is_sc and inst.executed:
    sc_succeeded = check_llsc_reservation(inst.thread, inst.seqnum)
    ic_sc_complete = {valid: 1, seqNum: inst.seqnum, succeeded: sc_succeeded}
    if not sc_succeeded and inst.fault != NoFault:
        ic_sc_fault = {valid: 1, seqNum: inst.seqnum, fault: inst.fault}
```

### IEWControl C9 — `iew_has_stores_to_wb` ownership — VALID but OUT OF SCOPE for WriteBack

**Conflict:** Commit §1.7 line 147 documents `iew_has_stores_to_wb[MaxThreads]` as an IEW→Commit dedicated wire. IEWControl §3.10 line 407 reads `lsq_has_stores_to_wb[tid]` from the LSQ (LSQ→IEWControl). So the chain is **LSQ → IEWControl → Commit**. WriteBack is NOT in this chain.

**Gem5 reference:** `IEW::writebackInsts()` (`iew.cc:1380–1427`) handles **register writeback** only. Store-to-memory writeback is a separate path: `LSQUnit::WritebackEvent::process()` (`lsq_unit.cc:63–88`) and `LSQUnit::completeStore()` handle store data writeback to memory. The `iew_has_stores_to_wb` signal corresponds to gem5's `LSQUnit::storesToWB` counter (`lsq_unit.cc:193, 227, 302`) — a per-LSQ-unit count of stores pending writeback to memory.

**Round-2 resolution (verified):** Per ADR 0007 item 8, WriteBack handles the **SC result bit datapath** only — not the store-data-to-memory writeback. The store-writeback datapath belongs to the LSQ. WriteBack §1.8 does not define any `has_stores_to_wb` output, and WriteBack §3.2 does not reference store-writeback logic — confirming the spec is consistent with this scoping.

**Verdict:** VALID conflict, but **out of scope for the WriteBack spec**. The arbitration is between LSQ, IEWControl, and Commit — WriteBack is not a party. Flag for main-agent awareness; this spec does not need to change for this conflict. The relevant arbitration questions (does `lsq_has_stores_to_wb` flow through IEWControl, or is `iew_has_stores_to_wb` a separate dedicated wire from IEW? does IEWControl aggregate per-thread counters from per-LSQ-unit counters?) must be resolved among LSQ/IEWControl/Commit specs.

### IEW Issue 1.1 — `iew_has_stores_to_wb` cross-check with IEWControl — VALID but OUT OF SCOPE (same as IEWControl C9)

Same conflict as IEWControl C9 above. The IEW spec's `iew_has_stores_to_wb` (IEW→Commit) is sourced from the LSQ (`lsq_has_stores_to_wb`), not from WriteBack. Per ADR 0007 item 8, WriteBack is not in the store-writeback datapath — WriteBack owns the SC result bit datapath only (LL/SC reservation check at Phase C). **Out of scope for the WriteBack spec** — no change needed. The cross-check belongs to the LSQ↔IEWControl↔Commit arbitration triad.

---

## Summary

### Issue-by-issue summary table

| # | Severity | Issue | Validity | Decision | Cross-block? |
|---|----------|-------|----------|----------|--------------|
| H1 | HIGH | Missing `wb_mispredict_*` outputs to IEW Control (§1.9) | VALID | Cross-block (IEWControl C2) — add 3 outputs to §1.9 + §3.2 step 5 | Yes (IEWControl C2) |
| H2 | HIGH | Missing branch metadata on `fu_complete` (§1.1) | VALID | Cross-block (FUPool) — add 3 fields to §1.1 + §3.1; coordinate FUPool §1.2/§2.4 | Yes (FUPool) |
| H3 | HIGH | Writeback filter incorrectly retains `!isExecuted` (§3.3, §4.3) | VALID | Internal — replace §3.3/§4.3 rows; restructure §3.2 pseudocode (always-advance, gate wake/setReg only) | No |
| M4 | MEDIUM | LSQ handler hardcodes `dest_count: 1` (§3.4) | VALID | Internal — use `entry.dest_count` from in-flight table | No |
| M5 | MEDIUM | `lsq_execute_resp` missing effective address (§1.2, §1.8) | VALID | Cross-block (LSQ) — add `effective_addr` to §1.2; coordinate LSQ §1.4 | Yes (LSQ) |
| M6 | MEDIUM | `rf_write` dimensioning mismatch (§1.5) | VALID | Cross-block (CB-1: PhysRegFile, Scoreboard) — adopt per-dest interpretation | Yes (CB-1) |
| M7 | MEDIUM | `pinnedWritesToComplete` indexing/decrement errors (§2.3, §3.2) | VALID | Internal — move to in-flight entry field `pinned_writes_remaining`; fix per-dest decrement | No |
| M8 | MEDIUM | LSQ handler does not set `executed=1` (§3.4) | VALID | Internal — defensive set in §3.4 push | No |
| M9 | MEDIUM | Per-cluster FUPool completion inputs (§1.1) | PARTIALLY VALID | Cross-block (FUPool) — clarify arrayed interface; resize `PendingWBQueueDepth` | Yes (FUPool) |
| L10 | LOW | Sibling spec hierarchy labeling (line 5) | VALID | Internal — fix sibling/niece labels (cosmetic) | No |
| L11 | LOW | Pending WB queue fields never populated (§2.2) | VALID | Internal — update field list after H2/M5/L12 fixes | No |
| L12 | LOW | Misc reg write signals in `wb_rob_update` (§1.8) | VALID | Internal — remove unused misc reg signals; CSR writes happen at commit | No |
| L13 | LOW | FUPool fault hardcoding (§3.1) | VALID (weak) | Cross-block (FUPool) — add `fu_complete_fault` signal; coordinate FUPool §2.4 monolithic-fallback path | Yes (FUPool, weak) |

### Cross-block conflicts summary table

| Conflict | Counterparty spec(s) | Verdict | WriteBack action |
|----------|----------------------|---------|------------------|
| CB-1 | PhysRegFile, Scoreboard | VALID | Adopt per-dest `rf_write` dimensioning; PhysRegFile §7 unchanged (RISC-V structural constraint "≤1 dest/class/inst/cycle") |
| IQ C3 | IQ (§5.6) | VALID | Always assert `wb_wake_seqnum_valid` (squashed or not); IQ filters wake internally via `isSquashedInIQ()` |
| IEWControl C2 | IEWControl (§1.5) | VALID | Add 3 `wb_mispredict_*` outputs to §1.9 (per H1) — consumer interface already specified |
| IEWControl C3 | IEWControl (§1.4, §3.6) | VALID | Reverse `ic_sc_complete` / `ic_sc_fault` direction to WB→IC; remove redundant `wb_sc_result` |
| IEWControl C9 | IEWControl, LSQ, Commit | VALID but out of scope | No WriteBack change (store-writeback datapath is LSQ-owned per ADR 0007 item 8) |
| IEW Issue 1.1 | IEW, IEWControl | VALID but out of scope | Same as IEWControl C9 — no WriteBack change |

### Bottom line

- **7 internal fixes** (H3, M4, M7, M8, L10, L11, L12) can be applied immediately to the WriteBack spec.
- **6 cross-block items** (H1, H2, M5, M6, M9, L13) require main-agent arbitration with the named counterparty specs (FUPool, LSQ, PhysRegFile, Scoreboard, IQ, IEWControl).
- All 13 issues are VALID (M9 partially); none are spurious.
- The **H1+H2 chain is the most critical** — without it, the mispredict→squash path is broken in the CL model: FUPool cannot report branch metadata (H2), so WriteBack cannot signal `wb_mispredict_*` to IEWControl (H1), so IEWControl cannot originate the squash, so Commit never receives the redirect.
- The **IEWControl C3 SC direction reversal** is a self-contained fix (no consumer ambiguity — IEWControl §1.4/§3.6 already specifies the correct direction); only WriteBack §1.9/§3.5 need updating to match.
- The **IEWControl C9 / IEW Issue 1.1** (`has_stores_to_wb` ownership) items are explicitly out of scope for the WriteBack spec — they belong to the LSQ↔IEWControl↔Commit arbitration triad and are flagged for awareness only.