# BPredUnit — Block-Level Specification

**Block:** BPredUnit (Branch Predictor Unit)
**Scope:** Branch direction prediction, target resolution, speculative history management for the O3 CPU frontend
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.1, 2.17, 3.1.1, 3.3.21, 5.3)

---

## 1. Block Overview

The BPredUnit is the central branch prediction engine consumed by the BAC (Branch and Address Calculation) stage. It predicts both branch **direction** (taken/not-taken) and branch **target** (next PC), and maintains speculative predictor history that is updated speculatively on prediction, corrected on squash, and committed when instructions retire.

The BPredUnit is **not** a pipeline stage — it is a shared resource accessed by BAC (prediction, squash, update) and Fetch (placeholder insertion, BTB lookup). Its prediction latency sits on the **fetch critical path** because the predicted next-PC determines the following cycle's fetch address. All other operations (update, squash, history insertion) are off the critical path and may be registered.

The block encapsulates four sub-predictors:

| Sub-Predictor | Function | gem5 Class | HW Interface Signals |
|---------------|----------|------------|---------------------|
| **BTB** (Branch Target Buffer) | Detects branches, provides static target and instruction type | `BranchTargetBuffer` ([btb.hh](file:///home/cp/gem5/src/cpu/pred/btb.hh)) | Section 3.2 |
| **Conditional Predictor** | Predicts taken/not-taken for conditional branches | `ConditionalPredictor` ([conditional.hh](file:///home/cp/gem5/src/cpu/pred/conditional.hh)) | Section 3.1 (prediction response) |
| **Indirect Predictor** | Predicts targets for indirect branches/calls (not returns) | `IndirectPredictor` ([indirect.hh](file:///home/cp/gem5/src/cpu/pred/indirect.hh)) | Section 3.1 (prediction response) |
| **RAS** (Return Address Stack) | Pushes/pops return addresses for call/return pairs | `ReturnAddrStack` ([ras.hh](file:///home/cp/gem5/src/cpu/pred/ras.hh)) | Section 3.1 (prediction response) |

In gem5, the BPredUnit is owned by BAC as a `BPredUnit *bpu` pointer ([bac.hh:340](file:///home/cp/gem5/src/cpu/o3/bac.hh#L340)). BAC acts as the interface layer between the pipeline and the branch predictor. The BPredUnit itself is defined at [bpred_unit.hh:71](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L71) and [bpred_unit.cc](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc).

---

## 2. Detailed Functionality

### 2.1 Sub-Predictor Architecture

The prediction pipeline inside `predict()` follows a fixed priority chain:

```
Direction:  unconditional → always taken
            conditional   → cPred->lookup()

Target:     BTB lookup    → base target for all branches
            RAS           → overrides BTB for returns (pop) / records call (push)
            Indirect pred → overrides BTB for indirect branches/calls (not returns)
            Fallthrough   → no target found → advancePC, predTaken = false
```

For the signal-level interaction diagram showing how these sub-predictors are orchestrated during prediction (including parallelism and gating conditions), see Section 3.8.5.

**Key rule:** The BTB is always consulted regardless of which sub-predictor provides the final target. In high-performance mode (`requiresBTBHit = true`), a BTB miss means the branch is invisible to the frontend — no RAS or indirect predictor operations occur. In low-end mode (`requiresBTBHit = false`), predecoding identifies branches, and RAS/indirect predictors operate independently of BTB hit status.

**TargetProvider priority** (highest to lowest):

| Priority | Provider | Condition |
|----------|----------|-----------|
| 1 | RAS | Return instruction, RAS non-empty, branch detected |
| 2 | Indirect | Indirect branch/call (not return), predicted taken, indirect predictor hit |
| 3 | BTB | BTB hit, predicted taken |
| 4 | NoTarget (fallthrough) | None of the above; `predTaken` forced to `false` |

**Source:** [bpred_unit.cc:120-332](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L120-L332) (`predict()` internal).

> **Important — predTaken demotion by fallthrough:** When no target provider supplies a target (BTB miss + no RAS/iPred hit, i.e., `targetProvider == NoTarget`), the prediction is forced to not-taken **regardless of the conditional predictor's output**. This means `predTaken` can be demoted from `true` (the value set by `condPred` at line 159) to `false` by the fallthrough logic (lines 289–293). A reader scanning only the direction prediction prose ("Direction: conditional → cPred->lookup()") should not assume `predTaken` always equals `condPred` — the target resolution phase can override it.

### 2.2 PredictorHistory Struct

Each predicted branch allocates a `PredictorHistory` object that captures the complete snapshot needed for later update or squash. The struct is defined at [bpred_unit.hh:272-363](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L272-L363).

| Field | Type | HW Equivalent | Description |
|-------|------|---------------|-------------|
| `seqNum` | `InstSeqNum` | SeqNum register | Instruction sequence number; used to match entries during squash and commit. HW implementations must ensure seqNum uniqueness across in-flight branches; aliasing causes incorrect squash/update matching. |
| `tid` | `ThreadID` (const) | Thread ID tag | Thread that owns this entry |
| `pc` | `Addr` (const) | PC register | PC of the branch instruction |
| `inst` | `StaticInstPtr` | ~~Not stored in HW~~ | Branch instruction object (for type queries and BTB update). **Not stored in hardware.** The entire `StaticInstPtr` (reference-counted pointer to a decoded instruction object) is discarded at prediction time; only the extracted metadata fields (`type`, `call`, `uncond`, `instSize`) are retained in the fixed-width PredictorHistory record. These fields capture all information needed for prediction, squash correction, and BTB update — the full instruction object is not required after prediction. |
| `type` | `BranchType` (const) | 3-bit enum | Branch classification (see BranchType table below). When `requiresBTBHit=false`, this field is supplied by the caller via `bpu_predict_req_branch_type` rather than derived from the BTB. |
| `call` | `bool` (const) | 1 bit | Instruction is a call |
| `uncond` | `bool` (const) | 1 bit | Instruction is unconditional control flow |
| `predTaken` | `bool` | 1 bit | Final prediction: taken or not-taken |
| `actuallyTaken` | `bool` | 1 bit | Actual direction. Initialized to `predTaken` at prediction time as a speculative placeholder ([bpred_unit.cc:301](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L301)). Overwritten with the correct value at corrective squash ([bpred_unit.cc:522](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L522)). For simple squash (no correction), retains its speculative placeholder value and is never corrected — this is acceptable because simple squash entries are deleted without being committed. At commit time, `actuallyTaken` is read but not modified. |
| `condPred` | `bool` | 1 bit | Raw conditional predictor output (before target-provider override) |
| `btbHit` | `bool` | 1 bit | BTB hit at prediction time |
| `targetProvider` | `TargetProvider` | 2-bit enum | Which sub-predictor provided the target |
| ~~`resteered`~~ | ~~`bool`~~ | ~~1 bit~~ | **Omitted in HW.** The C++ `PredictorHistory` declares `bool resteered` ([bpred_unit.hh:343](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L343)), initialized to `false` ([bpred_unit.hh:285](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L285)) and never set to `true` anywhere in the codebase. It carries no functional information and must not appear in any hardware implementation. **Cross-spec update applied:** The top-level spec (Section 3.1.1) now strikes through `resteered`. The BAC_Block_Spec.md has removed `bpu_update_resteered`. |
| `mispredict` | `bool` | 1 bit | Branch was mispredicted (set at squash, read at commit) |
| `target` | `unique_ptr<PCStateBase>` | PC register | Predicted target PC |
| `instSize` | `unsigned` | `log2(MaxInstSize+1)` bits | Instruction size in bytes. **Hardware deviation from C++:** This field does not exist in the C++ `PredictorHistory` struct ([bpred_unit.hh:272-363](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L272-L363)). In C++, the instruction size is accessed via `hist->inst->size()` through the `StaticInstPtr` stored in the `inst` field ([bpred_unit.cc:559](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L559)). Since hardware cannot store a full `StaticInstPtr`, the size is extracted at prediction time and stored as a dedicated field. Used during corrective squash for computing the return address: `pc + instSize` (see Section 2.13 for full `buildRetPC` definition). **Variable-width ISA handling:** For variable-length ISAs (x86), the ISA-specific `buildRetPC` may produce an incorrect return address because it assumes a fixed instruction size. The `inst->size()` override at [bpred_unit.cc:559](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L559) corrects this by computing `pc + actual_instruction_size`. For fixed-width ISAs (Arm, RISC-V), `buildRetPC` already produces the correct address and `inst->size()` is a constant (e.g., 4); the override is redundant and the field may be omitted in HW, replaced by a compile-time constant. |
| `bpHistory` | `void*` | History pointer/index | Opaque pointer to conditional predictor checkpoint state |
| `indirectHistory` | `void*` | History pointer/index | Opaque pointer to indirect predictor checkpoint state |
| `rasHistory` | `void*` | History pointer/index | Opaque pointer to RAS checkpoint state |

**Destructor assertion:** The C++ `PredictorHistory` destructor asserts that all three history pointers (`bpHistory`, `indirectHistory`, `rasHistory`) are `nullptr` ([bpred_unit.hh:290-295](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L290-L295)), ensuring sub-predictor state is properly cleaned up before deallocation. In hardware, this becomes a debug check that the checkpoint indices (`condHistIdx`, `indHistIdx`, `rasHistIdx`) have been released (validity bits clear) before the circular buffer entry is freed.

**BranchType enum** ([BranchPredictor.py:50-60](file:///home/cp/gem5/src/cpu/pred/BranchPredictor.py#L50-L60)):

| Value | Name | Description |
|-------|------|-------------|
| 0 | `NoBranch` | Not a branch |
| 1 | `Return` | Function return |
| 2 | `CallDirect` | Direct call |
| 3 | `CallIndirect` | Indirect call |
| 4 | `DirectCond` | Direct conditional branch |
| 5 | `DirectUncond` | Direct unconditional branch (jump) |
| 6 | `IndirectCond` | Indirect conditional branch |
| 7 | `IndirectUncond` | Indirect unconditional branch |

**BranchType → sub-predictor activation mapping** (derived from [branch_type.hh:56-80](file:///home/cp/gem5/src/cpu/pred/branch_type.hh#L56-L80) and [bpred_unit.cc:211-279](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L211-L279)):

| BranchType | RAS Activation | Indirect Predictor Activation | Condition |
|------------|---------------|-------------------------------|-----------|
| `NoBranch` | None | None | Not a branch |
| `Return` | Pop (if `branch_detected`) | None | Returns excluded from indirect by `!inst->isReturn()` |
| `CallDirect` | Push (if `branch_detected`) | None | Direct calls are not `isIndirectCtrl()` |
| `CallIndirect` | Push (if `branch_detected`) | Lookup (if `predTaken && branch_detected`) | Indirect calls are `isIndirectCtrl() && !isReturn()` |
| `DirectCond` | None | None | Not a call or return, not indirect |
| `DirectUncond` | None | None | Not a call or return, not indirect |
| `IndirectCond` | None | Lookup (if `predTaken && branch_detected`) | `isIndirectCtrl() && !isReturn()`, not a call |
| `IndirectUncond` | None | Lookup (if `predTaken && branch_detected`) | `isIndirectCtrl() && !isReturn()`, not a call |

`branch_detected` = `btbHit || !requiresBTBHit`. When `requiresBTBHit=true`, all RAS and indirect activations are gated by BTB hit. When `requiresBTBHit=false`, `branch_detected` is always true and the BranchType from predecoding determines activation.

**TargetProvider enum** ([BranchPredictor.py:63-68](file:///home/cp/gem5/src/cpu/pred/BranchPredictor.py#L63-L68)):

| Value | Name | Description |
|-------|------|-------------|
| 0 | `NoTarget` | No target available (fallthrough) |
| 1 | `BTB` | Target from BTB |
| 2 | `RAS` | Target from Return Address Stack |
| 3 | `Indirect` | Target from indirect predictor |

### 2.3 `predict()` — Branch Prediction

This is the primary prediction function. It is called by BAC when generating fetch targets. The function creates a `PredictorHistory`, consults sub-predictors in priority order, and returns the taken/not-taken decision.

**Authoritative source note:** The `predict()` algorithm pseudocode below is the definitive and complete specification of the prediction algorithm. The BAC Block Spec (Section 2.4) contains a simplified wrapper that delegates to `bpu->predict()`; that section should reference this algorithm rather than duplicating it. Any discrepancy between the two should be resolved in favor of this section.

**Gem5 public interface** ([bpred_unit.hh:97-98](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L97-L98)):
```cpp
bool predict(const StaticInstPtr &inst, const InstSeqNum &seqNum,
             PCStateBase &pc, ThreadID tid);
```
This overload is used in the **coupled frontend** mode. It calls the private overload internally, then pushes the resulting `PredictorHistory` into `predHist[tid]` ([bpred_unit.cc:106](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L106)). The history lifecycle is fully managed by the BPU: predict → push → squash/update.

**Internal (private) overload** ([bpred_unit.hh:377-378](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L377-L378)):
```cpp
bool predict(const StaticInstPtr &inst, const InstSeqNum &seqNum,
             PCStateBase &pc, ThreadID tid, PredictorHistory* &bpu_history);
```
This overload is used in the **decoupled frontend** mode. It returns the `PredictorHistory` via the `bpu_history` output parameter **without** pushing it to `predHist`. The caller (BAC) is responsible for managing the history lifecycle: it may attach the history to an FTQ entry, later insert it into `predHist` via `insertPredictorHistory()`, or squash it via `squashHistory()`. This decoupled lifecycle is essential for the FTQ-based reconciliation flow where the BPU prediction and the FTQ entry are created in different stages.

**Algorithm (pseudocode):**

> **Note:** The pseudocode below omits statistics and PMU calls for clarity. The C++ code increments `stats.lookups[tid][brType]++` and fires `ppBranches->notify(1)` at the start of `predict()` ([bpred_unit.cc:135-136](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L135-L136)), and increments various per-branch-type statistics throughout. The HW equivalents are the `bpu_perf_branches`/`bpu_perf_mispredicts` signals (Section 3.6) and optional additional counters.

```
// Coupled-mode overload: pushes history into predHist automatically
predict_coupled(inst, seqNum, pc, tid):
    hist ← predict_decoupled(inst, seqNum, pc, tid, &bpu_history)
    predHist[tid].push_front(hist)
    return hist.predTaken

// Decoupled-mode overload: returns history via output parameter;
// caller manages lifecycle via insertPredictorHistory() or squashHistory()
predict_decoupled(inst, seqNum, pc, tid, &bpu_history):
    hist ← new PredictorHistory(tid, seqNum, pc.instAddr(), inst)

    // --- Direction Prediction ---
    if hist.uncond:
        hist.condPred ← true
    else:
        hist.condPred ← cPred->lookup(tid, pc.instAddr(), hist.bpHistory)
    hist.predTaken ← hist.condPred

    // --- Target Resolution ---
    hist.targetProvider ← NoTarget

    // BTB lookup (always)
    btb_target ← btb->lookup(tid, pc.instAddr(), hist.type)
    if btb_target:
        hist.btbHit ← true
        if hist.predTaken:
            hist.targetProvider ← BTB
            hist.target ← btb_target

    branch_detected ← hist.btbHit || !requiresBTBHit

    // RAS (calls push, returns pop)
    if ras && branch_detected:
        if inst.isCall():
            return_addr ← inst.buildRetPC(pc, pc)
            ras->push(tid, *return_addr, hist.rasHistory)
        else if inst.isReturn():
            return_addr ← ras->pop(tid, hist.rasHistory)
            if return_addr:
                hist.target ← *return_addr
                hist.targetProvider ← RAS
            // else: RAS was empty — target falls through to BTB or NoTarget

    // Indirect predictor (not for returns)
    if iPred && hist.predTaken && branch_detected &&
       inst.isIndirectCtrl() && !inst.isReturn():
        itarget ← iPred->lookup(tid, seqNum, pc.instAddr(), hist.indirectHistory)
        if itarget:
            hist.targetProvider ← Indirect
            hist.target ← *itarget

    // Fallthrough
    if hist.targetProvider == NoTarget:
        hist.target ← advancePC(pc)
        hist.predTaken ← false

    hist.actuallyTaken ← hist.predTaken  // speculative placeholder; overwritten at corrective squash
    pc ← hist.target

    // --- Speculative History Update ---
    // speculativeHistUpdate gates ONLY the conditional predictor's
    // updateHistories(); RAS and indirect predictor are ALWAYS updated
    // speculatively. See Section 2.12 for full rationale.
    // Note: cPred->updateHistories() is called unconditionally here;
    // the speculativeHistUpdate parameter is checked INSIDE the
    // conditional predictor implementation (e.g., TAGE returns early
    // when speculative=true but speculativeHistUpdate=false).
    cPred->updateHistories(tid, hist.pc, hist.uncond, hist.predTaken,
                           hist.target.instAddr(), hist.inst, hist.bpHistory)
    if iPred:
        iPred->update(tid, seqNum, hist.pc, false, hist.predTaken,
                      *hist.target, hist.type, hist.indirectHistory)

    return hist.predTaken
```

**Source:** [bpred_unit.cc:95-332](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L95-L332).

### 2.4 `update()` — Commit-Time Update

Called by BAC when a branch instruction commits. Walks the per-thread history queue from back (oldest) to front, committing all entries with `seqNum <= done_sn`.

**Gem5 interface** ([bpred_unit.hh:106](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L106)):
```cpp
void update(const InstSeqNum &done_sn, ThreadID tid);
```

**Algorithm:**

```
update(done_sn, tid):
    while predHist[tid] not empty AND predHist[tid].back().seqNum <= done_sn:
        commitBranch(tid, predHist[tid].back())
        delete predHist[tid].back()
        predHist[tid].pop_back()
```

**`commitBranch()` actions** ([bpred_unit.cc:356-398](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L356-L398)):

1. Update statistics (committed count, mispredict count, BTB-miss vs predictor mispredict attribution).
2. **cPred->update()** — Train conditional predictor counter tables with the actual direction (`actuallyTaken`). This is distinct from the speculative `updateHistories()` call in `predict()` — the history was already speculatively updated; here the counter tables are trained with the ground truth.
3. **iPred->commit()** — Commit indirect predictor speculative state.
4. **ras->commit()** — Commit RAS state. In hardware, `ras->commit()` performs two actions: (a) releases the checkpoint entry at `rasHistIdx` (marks it invalid, advances the RAS checkpoint SRAM head pointer), and (b) updates RAS statistics using the `mispredict` flag (correct/incorrect return prediction count). The `mispredict` flag does **not** affect RAS state — all RAS state correction was already performed at corrective squash time (Section 2.5.2, step 6). The C++ code passes `hist->mispredict` and `hist->type` to `ras->commit()` ([bpred_unit.cc:390-393](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L390-L393)), where `mispredict` is used only for the `stats.incorrect`/`stats.correct` counters ([ras.cc:291-295](file:///home/cp/gem5/src/cpu/pred/ras.cc#L291-L295)). The checkpoint release is always performed regardless of mispredict status. See Section 3.8.4 for the full `ras_commit_mispredict` usage note.
5. **BTB update** — If `actuallyTaken && !updateBTBAtSquash`, install/update the branch target in the BTB via `updateBTB()`. When `updateBTBAtSquash=true`, the BTB was already updated during the corrective squash (Section 2.5.2, step 7), so the commit-time update is skipped to avoid a redundant write.

### 2.5 `squash()` — Squash Recovery

Two overloads exist. Both are called by BAC to undo speculative state after a misprediction. The two overloads serve fundamentally different purposes and must be distinguished by the squash interface signals.

#### 2.5.0 Mispredict Information Flow

The BPU does not receive a dedicated "mispredict" signal from IEW. Instead, mispredict information flows through the existing squash interface via the following path:

```
IEW detects misprediction
  → sets toCommit->mispredictInst[tid] (iew.cc:488)
  → Commit reads fromIEW->mispredictInst[tid]
  → Commit passes to BAC via commitInfo[tid].mispredictInst (comm.hh:186)
  → BAC checks mispredictInst->isControl() (bac.cc:306-307)
      ├─ isControl() == true  (branch mispredict):
      │   bpu->squash(doneSeqNum, pc, branchTaken, tid, true)
      │   → Corrective squash (bpu_squash_type=1)
      │   → Sets hist.mispredict = true in PredictorHistory
      │   → Corrects cPred, iPred, RAS
      └─ isControl() == false (non-branch mispredict):
          bpu->squash(doneSeqNum, tid)
          → Simple squash (bpu_squash_type=0)
          → No correction applied to the squashed branch
```

The `mispredict` field in `PredictorHistory` is set during corrective squash (Section 2.5.2, step 3) and read later during `commitBranch()` (Section 2.4) for statistics attribution and BTB-miss vs. predictor-mispredict classification. The BPU learns about the misprediction through the corrective squash's `actually_taken` and `corr_target` parameters — no separate mispredict signal is needed.

**Source:** [iew.cc:488](file:///home/cp/gem5/src/cpu/o3/iew.cc#L488), [comm.hh:186](file:///home/cp/gem5/src/cpu/o3/comm.hh#L186), [bac.cc:306-327](file:///home/cp/gem5/src/cpu/o3/bac.cc#L306-L327), [bpred_unit.cc:521](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L521).

#### 2.5.1 Squash without correction (simple squash)

```cpp
void squash(const InstSeqNum &squashed_sn, ThreadID tid);
```

Squashes all history entries younger than `squashed_sn` (i.e., `seqNum > squashed_sn`) by walking from front (newest) to back. Calls `squashHistory()` on each entry and removes it from the deque. No correction is applied to the squashed branch itself — this is used when the pipeline is flushed without a specific branch correction (e.g., syscall, drain). If `predHist[tid]` is empty, the loop body never executes and the function returns immediately — no error occurs.

**Source:** [bpred_unit.cc:402-423](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L402-L423).

#### 2.5.2 Squash with correction (corrective squash)

```cpp
void squash(const InstSeqNum &squashed_sn, const PCStateBase &corr_target,
            bool actually_taken, ThreadID tid, bool from_commit=true);
```

This is the primary squash entry point for branch mispredictions. It:

1. Calls `squash(squashed_sn, tid)` to remove all younger entries.
2. Locates the squashed branch itself (`predHist[tid].front()` with matching seqNum). If `predHist[tid]` is empty after step 1 (e.g., syscall squash with no branch history), no correction is applied and the function returns — this matches the C++ behavior at [bpred_unit.cc:489](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L489).
3. Records the correction: `hist.mispredict ← true`, `hist.actuallyTaken ← actually_taken`, `hist.target ← corr_target`.
4. **Corrects the conditional predictor** via `cPred->update()` with `squash=true` — this restores speculative history state (global/local history registers) to the checkpoint taken at prediction time, then replays the correct direction.
5. **Corrects the indirect predictor** via `iPred->update()` with `squash=true`.
6. **Corrects the RAS** — the correction logic uses `actuallyTaken` to determine whether the branch should have modified the RAS, then reconciles with whether the RAS was actually modified at prediction time. The complete RAS correction logic is captured in the case table below:

| # | `actuallyTaken` | `rasHistory` | Condition | RAS Correction | C++ Source |
|---|-----------------|--------------|-----------|----------------|------------|
| 1 | `true` | `nullptr` | Branch was taken but RAS was not modified at prediction time (e.g., BTB miss gated RAS when `requiresBTBHit=true`, or branch was predicted not-taken so RAS was skipped) | **Return:** `ras->pop()` — the return should have consumed a RAS entry. **Call:** `ras->push(return_addr)` — the call should have pushed the return address. Return address computed as `pc + instSize` (see Section 2.13 for `buildRetPC` definition and the `inst->size()` override at [bpred_unit.cc:559](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L559)). | [bpred_unit.cc:541-569](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L541-L569) |
| 2 | `true` | non-null | Branch was taken and RAS was already correctly modified at prediction time | **No correction needed** — the RAS push (call) or pop (return) that occurred at prediction time was correct. | (implicit: no code path) |
| 3 | `false` | `nullptr` | Branch was not taken and RAS was not modified | **No correction needed** — the RAS was correctly left untouched. | (implicit: no code path) |
| 4 | `false` | non-null | Branch was not taken but RAS was speculatively modified at prediction time (prediction said taken, so RAS push/pop occurred, but actual direction was not-taken) | `ras->squash()` — undo the incorrect push/pop by restoring from the checkpoint. | [bpred_unit.cc:572-575](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L572-L575) |

**Key insight:** Cases 2 and 3 require no correction because the prediction and actual direction agree on whether the RAS should have been modified. Cases 1 and 4 require correction because the prediction and actual direction disagree — the RAS was either not modified when it should have been (case 1) or modified when it shouldn't have been (case 4).
7. **BTB update at squash** — If `actually_taken && updateBTBAtSquash`, update the BTB immediately instead of waiting for commit. This trades potential BTB pollution (wrong-path branches) for earlier BTB training.

The `from_commit` parameter indicates whether the squash originates from the commit stage or an earlier pipeline stage (decode). It is used only for statistics attribution (`earlyResteers` stat at [bpred_unit.cc:506-508](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L506-L508)) and does not affect functional behavior. **HW recommendation:** Since `from_commit` has no functional effect (both decode and commit squashes use the same correction path), a hardware implementation may omit the `bpu_squash_from_commit` signal to save interface width. If per-source squash statistics are desired, they can be tracked externally by the caller (BAC) based on which stage initiated the squash, without requiring the BPU to distinguish the source.

**Source:** [bpred_unit.cc:460-589](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L460-L589).

### 2.6 `squashHistory()` — Single History Entry Squash

```cpp
void squashHistory(ThreadID tid, PredictorHistory* &bpu_history);
```

Squashes a single predictor history entry. Reverts all sub-predictor speculative state associated with that entry:

1. If `rasHistory` is non-null → `ras->squash(tid, rasHistory)`.
2. If `iPred` is non-null → `iPred->squash(tid, seqNum, indirectHistory)`. Note: the C++ code checks `if (iPred)` rather than `if (indirectHistory)` — it calls `iPred->squash()` even when `indirectHistory` is null, relying on the indirect predictor to handle null pointers gracefully. **HW recommendation:** In hardware, `indirectHistory` becomes an index (`indHistIdx`) into the indirect predictor checkpoint SRAM. When no indirect predictor checkpoint was created at prediction time (e.g., the branch was not indirect), `indHistIdx` holds an invalid sentinel value. The BPU should gate the `iPred->squash()` call on `indHistIdx` validity rather than passing an invalid index to the indirect predictor — this avoids unnecessary SRAM reads and simplifies the indirect predictor's interface. The validity check is equivalent to checking `indirectHistory != null` in the C++ code, which the C++ implementation omits as a simplification that relies on the indirect predictor's null-pointer tolerance.
3. Always → `cPred->squash(tid, bpHistory)` (deletes the bpHistory pointer).
4. Deletes the `PredictorHistory` object and sets the pointer to `nullptr`.

**Source:** [bpred_unit.cc:427-457](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L427-L457).

### 2.7 `squashBpuHistories()` — Squash All Histories (BAC-level)

This is a BAC-level method (not a BPredUnit method) that iterates over the FTQ in reverse order and calls `bpu->squashHistory()` on every entry with a non-null `bpuHistory`. It is used in the decoupled frontend to clear all speculative BPU state when the pipeline is flushed.

For full documentation of this method, including call sites, flow, and FTQ iteration semantics, see the BAC Block Spec ([BAC_Block_Spec.md](BAC_Block_Spec.md), Section 2.squashBpuHistories). This spec cross-references it here only to note that `squashBpuHistories()` is the BAC-level orchestration layer that calls the BPredUnit's `squashHistory()` (Section 2.6) on each FTQ entry — the per-entry squash semantics are defined in this spec; the iteration and FTQ traversal are defined in the BAC spec.

### 2.8 `branchPlaceholder()` — Non-Branch Placeholder

```cpp
void branchPlaceholder(ThreadID tid, Addr pc, bool uncond, void * &bp_history);
```

Used by the **decoupled frontend** when BAC (which owns the BPU pointer) pre-decodes an instruction that turns out to be a branch but was not detected by the BTB at prediction time. This function creates a placeholder history entry without updating any internal BPU state. It delegates directly to the conditional predictor:

```
cPred->branchPlaceholder(tid, pc, uncond, bp_history)
```

If the branch turns out to be wrong, the normal squash mechanism will correct it. This function does **not** allocate a `PredictorHistory` — the history object is created separately and may be inserted into the BPU via `insertPredictorHistory()` later.

The function returns the conditional predictor's history checkpoint via the `bp_history` output parameter. In the HW interface, this is conveyed by the `bpu_placeholder_resp_hist` response signal.

**Safety argument:** `branchPlaceholder()` is safe because it creates a conditional predictor checkpoint without modifying any BPU state (no RAS push/pop, no indirect predictor update, no speculative history update). The conditional predictor's `branchPlaceholder()` method records the current history state as a checkpoint; if the branch is later found to be mispredicted, the normal squash mechanism restores from this checkpoint. Under `takenOnlyHistory=true`, not-taken branches do not modify the global history register, so a placeholder that assumes not-taken is consistent with the history policy — a later squash only needs to correct the direction without restoring history state. Under `takenOnlyHistory=false`, the placeholder still works because the checkpoint captures the pre-modification history, and squash restores it correctly.

**Interaction with `requiresBTBHit=false`:** When predecoding identifies a branch that the BTB missed, `branchPlaceholder()` creates a cPred checkpoint but does not checkpoint RAS or indirect predictor state. If the branch turns out to be a call, return, or indirect branch, the RAS/iPred speculative state will not have been modified at placeholder time (since `branchPlaceholder()` only delegates to cPred), so no RAS/iPred correction is needed at squash time — the corrective squash will apply the correct RAS push/pop or indirect predictor update. This is safe because `branchPlaceholder()` does not modify RAS or iPred state; the only state that needs restoration is the cPred checkpoint, which the normal squash mechanism handles.

**HW constraint — conditional predictor must implement `branchPlaceholder()`:** The C++ base class `ConditionalPredictor::branchPlaceholder()` panics by default ([conditional.cc:58-62](file:///home/cp/gem5/src/cpu/pred/conditional.cc#L58-L62)) — it is not a pure-virtual method but a concrete override that calls `panic()`. Sub-classes that support the decoupled frontend must override this method (e.g., TAGE at [tage.hh:114](file:///home/cp/gem5/src/cpu/pred/tage.hh#L114), LTAGE at [ltage.hh:88](file:///home/cp/gem5/src/cpu/pred/ltage.hh#L88), LocalBP at [2bit_local.hh:76](file:///home/cp/gem5/src/cpu/pred/2bit_local.hh#L76)). A hardware conditional predictor implementation **must** support placeholder allocation if the decoupled frontend is enabled; otherwise, `branchPlaceholder()` calls from BAC/Fetch will cause a runtime error. When the decoupled frontend is not used, this method is never called and the constraint does not apply.

**Source:** [bpred_unit.cc:617-623](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L617-L623).

### 2.9 `insertPredictorHistory()` — History Insertion

```cpp
void insertPredictorHistory(ThreadID tid, PredictorHistory *&bpu_history);
```

Pushes a pre-existing `PredictorHistory` object into the per-thread history deque. Used by the decoupled frontend to transfer prediction history from the FTQ back to the BPU when the BAC stage reconciles pre-decoded instructions with prior predictions.

The entry is pushed to the **front** (newest position), consistent with the ordering convention where front = youngest, back = oldest.

**Source:** [bpred_unit.cc:114-118](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L114-L118).

### 2.10 BTBValid / BTBGetInst — BTB Lookup

These are thin wrappers around the BTB sub-predictor, used by BAC and Fetch to detect branches and obtain instruction metadata without triggering a full prediction.

| Method | Signature | Behavior |
|--------|-----------|----------|
| `BTBValid` | `bool BTBValid(ThreadID tid, Addr pc)` | Returns `btb->valid(tid, pc)` — true if BTB has an entry for this PC |
| `BTBLookup` | `const PCStateBase* BTBLookup(ThreadID tid, PCStateBase &pc)` | Returns `btb->lookup(tid, pc.instAddr())` — predicted target (or null). **Null-target semantics:** If the BTB has an entry but no valid target (e.g., the entry was installed without a target), `BTBLookup()` returns `nullptr` and the caller treats it as a BTB miss. The HW equivalent is a valid-target bit per BTB entry; when this bit is clear, `bpu_btb_lookup_resp_valid` is deasserted. |
| `BTBGetInst` | `const StaticInstPtr BTBGetInst(ThreadID tid, Addr pc)` | Returns `btb->getInst(tid, pc)` — static instruction info from BTB (branch type, opcode). **HW note:** This method returns a `StaticInstPtr` (a reference-counted pointer to a decoded instruction object). In hardware, storing full decoded instruction objects in the BTB is infeasible; the BTB should store only the branch type and opcode/tag bits needed for prediction. The `BTBGetInst` functionality is subsumed by the `bpu_btb_lookup_inst_type` signal. |
| `BTBUpdate` | `void BTBUpdate(ThreadID tid, Addr pc, const PCStateBase &target)` | Updates BTB with resolved target via `btb->update(tid, pc, target)` |

**Source:** [bpred_unit.hh:136-182](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L136-L182).

### 2.11 Internal `updateBTB()` — BTB Update with Branch Metadata

This is an internal (non-public) method used by `commitBranch()` and `squash()` to update the BTB with additional branch metadata. It differs from the public `BTBUpdate()` wrapper by passing branch type and instruction info to the BTB, and by performing statistics tracking and BTB-miss attribution.

```cpp
void updateBTB(ThreadID tid, PredictorHistory *&bpu_history);
```

**Behavior** ([bpred_unit.cc:591-615](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L591-L615)):

1. If `!requiresBTBHit`: skip BTB update for returns (RAS handles them) and for indirect branches when an indirect predictor is available. **Rationale:** When `requiresBTBHit=false`, predecoding identifies branches. Returns are handled by the RAS (no BTB target needed), and indirect branches are handled by the indirect predictor (BTB target is redundant). Installing these in the BTB would waste entries. **Fallback:** When `!requiresBTBHit` and no indirect predictor is available (`iPred == nullptr`), indirect branches **are** installed in the BTB as a fallback target prediction mechanism — the BTB serves as the only available target source for indirect branches in the absence of a dedicated indirect predictor.
2. If `!hist->btbHit`: increment `BTBMispredicted` stat; if also `hist->condPred`, increment `predTakenBTBMiss`.
3. Call `btb->update(tid, pc, target, type, inst)` — note the 5-parameter overload that includes branch type and instruction metadata, unlike the 3-parameter public `BTBUpdate()`.
4. Call `btb->incorrectTarget(pc, type)` to track target misprediction.

**Source:** [bpred_unit.hh:401](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L401), [bpred_unit.cc:591-615](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L591-L615).

### 2.12 Speculative History Management

The BPU maintains speculative history state that must be:
- **Updated speculatively** on every prediction. The `speculativeHistUpdate` configuration parameter gates **only** the conditional predictor's `updateHistories()` call. The RAS and indirect predictor are **always** updated speculatively regardless of this parameter. Rationale: (1) The RAS must be updated speculatively because its stack pointer and top-of-stack state are needed immediately for subsequent return predictions — delaying RAS updates until commit would cause all in-flight returns to read stale RAS state, severely degrading return address prediction accuracy. (2) The indirect predictor's `update()` is called speculatively to maintain path/correlation history for subsequent indirect branch predictions. Both RAS and iPred have their own checkpoint/restore mechanisms (`rasHistory`, `indirectHistory`) that handle squash recovery independently of `speculativeHistUpdate`. When `speculativeHistUpdate=true` (default), the conditional predictor's history registers are also updated immediately at prediction time, enabling more accurate subsequent predictions but requiring careful rollback on squash. When `false`, conditional predictor history is only updated at commit, simplifying squash but reducing prediction accuracy for in-flight branches.
- **Checkpointed** so that squash can restore to the correct point.
- **Committed** when the branch retires (`iPred->commit()`, `ras->commit()`).

**Per-thread history queue:** `predHist[tid]` is a `std::deque<PredictorHistory*>` ([bpred_unit.hh:429](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L429)) with the following ordering:

```
Front (newest) ─────────────────────── Back (oldest)
  [youngest branch]  ...  [oldest branch]
```

- **push_front()** on predict/insert.
- **pop_front()** on squash (remove youngest first).
- **pop_back()** on commit (remove oldest first).

This FIFO ordering is critical: squash walks from front removing entries younger than the mispredicted branch; commit walks from back removing entries older than the committed sequence number.

**History object lifetime:**

```
predict() → new PredictorHistory → push_front(predHist[tid])
    ↓
[In-flight: speculative history updates by sub-predictors]
    ↓
squash():  squashHistory() → cPred->squash(bpHistory) + iPred->squash() + ras->squash() → delete
    OR
update():  commitBranch() → cPred->update() + iPred->commit() + ras->commit() → delete
```

The destructor of `PredictorHistory` asserts that all three history pointers (`bpHistory`, `indirectHistory`, `rasHistory`) are `nullptr`, ensuring sub-predictor state is properly cleaned up before deallocation. In hardware, this assertion becomes a debug check that the checkpoint indices (`condHistIdx`, `indHistIdx`, `rasHistIdx`) have been released (marked invalid) before the circular buffer entry is freed. A hardware implementation should include a validity bit per checkpoint index; the debug check verifies that all validity bits are clear when the entry is deallocated.

### 2.13 `buildRetPC()` — Return Address Computation

The `buildRetPC` function computes the return address for call instructions. It is called in two contexts:

1. **Prediction path** ([bpred_unit.cc:215](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L215)): `inst->buildRetPC(pc, pc)` — computes the return address when a call is predicted. The return address is pushed onto the RAS.
2. **Corrective squash path** ([bpred_unit.cc:556-561](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L556-L561)): `inst->buildRetPC(corr_target, corr_target)` — computes the return address for a mispredicted call that should have been taken. The result may be overridden by `pc + inst->size()` (see below).

**C++ definition** ([static_inst.hh:313-317](file:///home/cp/gem5/src/cpu/static_inst.hh#L313-L317)):
```cpp
virtual std::unique_ptr<PCStateBase>
buildRetPC(const PCStateBase &cur_pc, const PCStateBase &call_pc) const
{
    panic("buildRetPC not defined!");
}
```

The base class panics — each ISA must override this method. The ISA-specific implementations are:

| ISA | Implementation | `buildRetPC(cur_pc, call_pc)` returns | Source |
|-----|---------------|--------------------------------------|--------|
| RISC-V | Clone `call_pc`, then `advance()` | `call_pc + instSize` (next sequential instruction) | [riscv/static_inst.hh:92-99](file:///home/cp/gem5/src/arch/riscv/insts/static_inst.hh#L92-L99) |
| ARM | Clone `call_pc`, then `uEnd()` | End of macro-op sequence starting at `call_pc` | [arm/static_inst.hh:219-225](file:///home/cp/gem5/src/arch/arm/insts/static_inst.hh#L219-L225) |
| x86 | Clone `call_pc`, then `uEnd()` | End of macro-op sequence starting at `call_pc` | [x86/static_inst.hh:222-228](file:///home/cp/gem5/src/arch/x86/insts/static_inst.hh#L222-L228) |

**Hardware implementation:** For fixed-width ISAs (RISC-V, ARM Thumb), `buildRetPC(pc, pc)` returns `pc + instSize` where `instSize` is a compile-time constant (e.g., 4 for RISC-V, 2 or 4 for ARM Thumb). The hardware implementation is a simple addition: `return_addr = call_pc + instSize`.

For variable-width ISAs (x86, ARM A64 with variable-length extensions), `buildRetPC` may not produce the correct return address when called with `(corr_target, corr_target)` in the corrective squash path, because `corr_target` is the target of the call (not the call instruction itself), and `uEnd()` operates on the wrong starting PC. The C++ code corrects this with an explicit override at [bpred_unit.cc:559-561](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L559-L561):
```cpp
if (hist->inst->size()) {
    return_addr->set(hist->pc + hist->inst->size());
}
```
This override replaces the `buildRetPC` result with `pc + inst->size()`, which is always correct regardless of ISA. In hardware, the `instSize` field stored in PredictorHistory (Section 2.2) provides this value. **HW Implementation Rule:** The hardware implementation **must** compute the return address as `pc + instSize`. Do **not** implement the ISA-specific `buildRetPC()` virtual method dispatch — it is not synthesizable. The `instSize` value is available from two sources: (1) the `instSize` field stored in the PredictorHistory entry (Section 2.2), and (2) the `bpu_btb_lookup_inst_size` signal from the BTB entry (Section 3.2). For fixed-width ISAs, `instSize` is a compile-time constant and the computation reduces to `pc + constant`. For variable-width ISAs, the per-instruction size stored in the BTB/PredictorHistory is used. This rule supersedes all ISA-specific `buildRetPC()` implementations.

---

## 3. Interfaces

### 3.1 BAC ↔ BPredUnit Signal Bundle

This interface is defined in Section 3.3.21 of the parent spec. All signals between BAC and BPredUnit.

The interface is organized into four distinct groups: **Prediction** (BAC→BPU request, BPU→BAC response), **Update** (commit-time training), **Squash** (speculative state recovery), and **Auxiliary** (placeholder, insert, BTB lookup). Update and squash are separate operations with different semantics: update trains predictor tables with committed ground truth; squash restores speculative state after a misprediction. They must not be conflated.

**Prediction interface protocol:** The prediction interface uses a valid-driven protocol with back-pressure. BAC asserts `bpu_predict_req_valid` with the request signals; the BPU processes the request combinationally (single-cycle) or registers it (multi-cycle). The BPU asserts `bpu_predict_resp_valid` when the prediction result is available. When the history checkpoint buffer is full, `bpu_hist_full` is asserted and BAC must not assert `bpu_predict_req_valid` — no prediction response is produced until a checkpoint entry becomes available. For multi-cycle BPU configurations, `bpu_predict_req_ready` (Section 3.1.2) provides an additional back-pressure mechanism indicating the BPU's internal pipeline is occupied. **Stall propagation chain:** `bpu_hist_full` or `!bpu_predict_req_ready` → BAC stalls prediction → no new `bac_to_ftq` output → FTQ eventually empties → Fetch stalls via its own back-pressure mechanism.

> **Multi-cycle BPU configurations:** The `bpu_hist_full` signal is sufficient for single-cycle BPU configurations where the only stall reason is the history buffer being full. For multi-cycle BPU configurations (e.g., large TAGE predictors requiring 2+ cycles, or pipelined BTB with `requiresBTBHit=true`), an additional `bpu_predict_req_ready` signal (Section 3.1.2) is needed to indicate when the BPU can accept a new prediction request. In such configurations, the BPU may be internally busy processing a prior prediction and unable to accept a new request even when the history buffer is not full. The `bpu_predict_req_ready` signal would be deasserted when the BPU's internal pipeline is occupied, and BAC must not assert `bpu_predict_req_valid` when either `bpu_hist_full` or `!bpu_predict_req_ready`. For single-cycle BPU configurations, `bpu_predict_req_ready` can be tied to `1'b1` (always ready).

> **Cross-reference note:** The signal descriptions below reference the algorithmic behavior documented in Section 2. Section 2 describes *what* each sub-predictor does and *how* the prediction/squash/update algorithms work; this section describes *which signals* carry the inputs and outputs of those algorithms. For algorithm-level detail, see: predict() (Section 2.3), update()/commitBranch() (Section 2.4), squash() (Section 2.5), squashHistory() (Section 2.6), branchPlaceholder() (Section 2.8), BTB lookup (Section 2.10).

#### 3.1.1 BAC → BPredUnit (Request)

| Signal | Width | Critical? | Group | Description | gem5 Method |
|--------|-------|-----------|-------|-------------|-------------|
| `bpu_predict_req_valid` | 1 | **Yes** | Prediction | Request branch prediction | `predict()` |
| `bpu_predict_pc` | AddrWidth | **Yes** | Prediction | PC to predict | `predict()` parameter |
| `bpu_predict_seqnum` | SeqNumWidth | **Yes** | Prediction | Instruction sequence number for history tracking. **Naming note:** The BAC spec previously referred to this signal as `bpu_predict_ftnum` (fetch target number); it has been renamed to `bpu_predict_seqnum` to match the C++ `predict()` parameter and align with the top-level spec. | `predict()` parameter |
| `bpu_predict_tid` | ThreadIdWidth | **Yes** | Prediction | Thread ID | `predict()` parameter |
| `bpu_predict_req_branch_type` | BranchTypeWidth | **Yes** | Prediction | Branch type from predecoding (used when `requiresBTBHit=false` to identify branches without BTB). This is the **request** direction signal, carrying predecode information **into** the BPU. Distinct from the response signal `bpu_predict_resp_branch_type` (Section 3.1.2) which carries BTB-derived information **out of** the BPU. **Priority when both sources disagree:** When `requiresBTBHit=true`, the BTB-derived branch type (response) is authoritative — the predecoded type is ignored. When `requiresBTBHit=false`, the predecoded type (request) is authoritative — it drives sub-predictor activation directly. The two sources are mutually exclusive by the `requiresBTBHit` configuration; a hardware implementation must ensure that only one source controls sub-predictor activation at any time. | `getBranchType(inst)` |
| `bpu_update_valid` | 1 | No | Update | Commit branches up to this sequence number | `update()` |
| `bpu_update_done_seqnum` | SeqNumWidth | No | Update | Sequence number up to which all branches are committed | `update()` parameter `done_sn` |
| `bpu_update_tid` | ThreadIdWidth | No | Update | Thread ID | `update()` parameter |
| `bpu_squash_valid` | 1 | No | Squash | Squash predictor state | `squash()` |
| `bpu_squash_type` | 1 | No | Squash | Squash type: `0` = simple squash (no correction), `1` = corrective squash (with direction and target correction). Distinguishes the two `squash()` overloads. | `squash()` overload selection |
| `bpu_squash_tid` | ThreadIdWidth | No | Squash | Thread to squash | `squash()` parameter |
| `bpu_squash_seqnum` | SeqNumWidth | No | Squash | Sequence number of squashing instruction | `squash()` parameter |
| `bpu_squash_target` | AddrWidth | No | Squash | Correct target PC after squash (valid only when `bpu_squash_type=1`) | `squash()` parameter `corr_target` |
| `bpu_squash_taken` | 1 | No | Squash | Actual branch direction at squash (valid only when `bpu_squash_type=1`). Required for RAS correction: determines whether to push (call taken) or pop (return taken) the RAS. | `squash()` parameter `actually_taken` |
| `bpu_squash_from_commit` | 1 | No | Squash | Whether the squash originates from commit (vs. decode). **[Optional — HW may omit]** Used for statistics only (`earlyResteers` at [bpred_unit.cc:506-508](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L506-L508)); has no functional effect on the correction logic. Per-source squash statistics can be tracked externally by BAC based on which stage initiated the squash. | `squash()` parameter `from_commit` |

#### 3.1.2 BPredUnit → BAC (Response)

| Signal | Width | Critical? | Group | Description | gem5 Method |
|--------|-------|-----------|-------|-------------|-------------|
| `bpu_predict_resp_valid` | 1 | **Yes** | Prediction | Prediction result valid | `predict()` return |
| `bpu_predict_taken` | 1 | **Yes** | Prediction | Branch predicted taken | `predict()` return |
| `bpu_predict_target` | AddrWidth | **Yes** | Prediction | Predicted target PC | `predict()` output via `pc` parameter |
| `bpu_predict_is_branch` | 1 | **Yes** | Prediction | BTB hit — instruction is a branch. **[Optional for decoupled mode]** In decoupled mode, BAC already knows the BTB hit status from the standalone BTB lookup (Section 3.2); this signal is redundant and may be omitted. Retained for coupled-mode compatibility. | `btbHit` field |
| `bpu_predict_resp_branch_type` | BranchTypeWidth | **Yes** | Prediction | Type of branch (BTB-derived; also available standalone via Section 3.2). This is the **response** direction signal, carrying BTB-derived information **out of** the BPU. Distinct from the request signal `bpu_predict_req_branch_type` (Section 3.1.1) which carries predecode information **into** the BPU. **Priority when both sources disagree:** See `bpu_predict_req_branch_type` in Section 3.1.1 — the two sources are mutually exclusive by the `requiresBTBHit` configuration. **[Optional for decoupled mode]** In decoupled mode, BAC already has the BTB-provided type from the standalone lookup; this signal is redundant and may be omitted. | `type` field (3 bits) |
| `bpu_predict_hist` | HistPtrWidth | **Yes** | Prediction | History anchor/index for rollback (see Section 5.2 for HistPtrWidth definition) | History pointer/index |
| `bpu_hist_full` | 1 | **Yes** | Back-pressure | History checkpoint buffer full; BAC must not assert `bpu_predict_req_valid` until deasserted. See Section 5.2.1 for overflow handling. When `bpu_hist_full` is asserted, the BPU cannot allocate a new checkpoint entry for the prediction. BAC must stall entirely — it cannot consume the prediction response because the BPU does not produce one until a checkpoint entry is available. The prediction pipeline is blocked from request to response: no partial result is buffered. This differs from a credit-based interface where the request could be accepted and the response delayed; here, the full condition prevents the request from being processed at all. | (implicit; gem5 deque is unbounded) |
| `bpu_predict_req_ready` | 1 | **Yes** | Back-pressure | BPU ready to accept a new prediction request. **[Optional — needed only for multi-cycle BPU]** Deasserted when the BPU's internal prediction pipeline is occupied (e.g., processing a prior multi-cycle prediction). For single-cycle BPU configurations, this signal can be tied to `1'b1` (always ready). This signal covers the **pipeline hazard** (BPU busy); `bpu_hist_full` covers the **structural hazard** (no checkpoint entries available). BAC must not assert `bpu_predict_req_valid` when either `bpu_hist_full` or `!bpu_predict_req_ready`. **Cross-reference:** The BAC_Block_Spec.md (Section 3.4.1) formally defines this signal in the BAC→BPU interface table with handshake protocol description. | (implicit; gem5 uses synchronous calls) |

> **BTB-derived fields in prediction response:** The `bpu_predict_is_branch` and `bpu_predict_resp_branch_type` signals are BTB-derived information returned inline with the prediction result. They are redundant with the standalone BTB lookup path (Section 3.2) when the BTB lookup triggers the prediction (decoupled mode). In coupled mode, these fields may be provided by pre-decode instead. A hardware implementation may choose to omit these from the prediction response bundle and route BTB information exclusively through the standalone BTB lookup channel (Section 3.2), since BAC already knows whether a BTB hit triggered the prediction. The block spec retains them for compatibility with the top-level spec's interface definition.
>
> **Recommendation for decoupled mode:** In decoupled mode, BAC performs a standalone BTB lookup (Section 3.2) before triggering prediction. The `bpu_predict_is_branch` signal is therefore redundant — BAC already knows the BTB hit status from the standalone lookup. Hardware implementations targeting decoupled mode should remove `bpu_predict_is_branch` from the prediction response bundle and rely exclusively on the standalone BTB lookup channel for branch detection. The `bpu_predict_resp_branch_type` signal may still be retained if the prediction path produces a refined type (e.g., from the conditional predictor), but in most implementations the BTB-provided type is sufficient and this signal is also redundant.
| `bpu_placeholder_resp_hist` | HistPtrWidth | No | Placeholder | History index returned by `branchPlaceholder()`. See Section 3.4 for full signal definition. | `branchPlaceholder()` output `bp_history` |

> **Signal width naming — `HistWidth` vs `HistPtrWidth` vs `BPUHistIdxWidth`:** These three terms refer to the same signal width concept across the three specification documents:
>
> | Term | Document | Description |
> |------|----------|-------------|
> | `HistWidth` | Top-level spec (Sections 3.1.1, 3.3.21) | Generic width of the BPU history encoding. No assumption about internal encoding. |
> | `HistPtrWidth` | Block spec (this document) | Concrete width under the anchor/index encoding: `log2(MaxBPUHistoryDepth + 1)` bits. |
> | `BPUHistIdxWidth` | BAC_Block_Spec.md | Same as `HistPtrWidth`. Deprecated in favor of `HistPtrWidth`. |
>
> Relationship: `HistPtrWidth = BPUHistIdxWidth = log2(MaxBPUHistoryDepth + 1) ≤ HistWidth`. The anchor/index encoding produces the minimal `HistWidth`.
>
> **Signal name consistency:** The signals `ftq_bpred_hist` (top-level spec Section 3.1.1), `bpu_predict_hist` (top-level spec Section 3.3.21), and `bpu_predict_hist` (block spec Section 3.1.2) all carry the same logical value — a history anchor/index. The signal name `_hist` is retained from the top-level spec for consistency; the block spec simply documents its width as `HistPtrWidth` rather than the generic `HistWidth`.
>
> **Canonical naming recommendation:** To reduce cross-spec confusion, `HistPtrWidth` is adopted as the canonical name across all specs (top-level, BPU block, BAC block), replacing `HistWidth` and `BPUHistIdxWidth`. Similarly, `bpu_predict_seqnum` is adopted over `bpu_predict_ftnum` since it matches the C++ `predict()` parameter and is more descriptive of the signal's purpose. `bpu_squash_target` is adopted over `bpu_squash_pc` since it carries the corrected target, not the squashed branch's own PC. `bpu_predict_req_branch_type` / `bpu_predict_resp_branch_type` are adopted over the undifferentiated `bpu_predict_branch_type` to avoid request/response naming collision. All naming alignments have been applied to the top-level and BAC specs.

### 3.2 BTB Lookup Signals

| Signal | Width | Direction | Critical? | Description | gem5 Method |
|--------|-------|-----------|-----------|-------------|-------------|
| `bpu_btb_lookup_req_valid` | 1 | BAC→BPU | **Yes** | BTB lookup request | `BTBValid(tid, pc)` ([bpred_unit.hh:136](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L136)) |
| `bpu_btb_lookup_pc` | AddrWidth | BAC→BPU | **Yes** | PC to look up in BTB | `BTBValid()` parameter |
| `bpu_btb_lookup_resp_valid` | 1 | BPU→BAC | **Yes** | BTB has an entry for this PC | `BTBValid()` return |
| `bpu_btb_lookup_inst_type` | BranchTypeWidth | BPU→BAC | **Yes** | Branch instruction type from BTB | `BTBGetInst(tid, pc)` ([bpred_unit.hh:166](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L166)) |
| `bpu_btb_lookup_is_call` | 1 | BPU→BAC | **Yes** | Instruction is a call (from BTB entry's `StaticInstPtr`). Used by BAC to determine RAS push. In C++, this is obtained via `inst->isCall()` on the `StaticInstPtr` returned by `BTBGetInst()`. In hardware, the BTB stores this flag alongside the branch type. | `BTBGetInst()->isCall()` |
| `bpu_btb_lookup_is_return` | 1 | BPU→BAC | **Yes** | Instruction is a return (from BTB entry's `StaticInstPtr`). Used by BAC to determine RAS pop. In C++, this is obtained via `inst->isReturn()` on the `StaticInstPtr` returned by `BTBGetInst()`. In hardware, the BTB stores this flag alongside the branch type. | `BTBGetInst()->isReturn()` |
| `bpu_btb_lookup_inst_size` | `log2(MaxInstSize+1)` bits | BPU→BAC | No | Instruction size in bytes (from BTB entry's `StaticInstPtr`). Needed for return address computation (`pc + instSize`) during corrective squash (see Section 2.13). In C++, this is obtained via `inst->size()` on the `StaticInstPtr` returned by `BTBGetInst()`. In hardware, the BTB stores this alongside the branch type. For fixed-width ISAs, this is a constant and may be omitted. | `BTBGetInst()->size()` |

> **Relationship with prediction response (Section 3.1.2):** This standalone BTB lookup channel is used by BAC's `generateFetchTargets()` scan loop to detect branches before triggering a prediction. The same BTB information (`is_branch`, `branch_type`, `is_call`, `is_return`, `inst_size`) also appears inline in the prediction response bundle (`bpu_predict_is_branch`, `bpu_predict_resp_branch_type` in Section 3.1.2) — those are the BTB hit status and type for the specific PC that triggered the prediction. The standalone channel is used when BAC wants BTB information **without** a full direction prediction (e.g., the inner scan loop in `generateFetchTargets()` at [bac.cc:640-658](file:///home/cp/gem5/src/cpu/o3/bac.cc#L640-L658)). The two channels serve different phases: the standalone channel is the "detect" phase; the prediction response is the "predict" phase. A hardware implementation may physically share the same BTB read port between the two channels, since the detect phase precedes the predict phase within the same cycle.
>
> **BTB read port arbitration for multi-cycle BPU:** For single-cycle BPU configurations, the detect phase (standalone BTB lookup) and predict phase (BTB access during prediction) occur in the same cycle, with the detect phase completing first — a single shared BTB read port suffices. For multi-cycle BPU configurations, the detect and predict phases may span different cycles, and a BTB read port access from the detect phase may overlap with an access from the predict phase. In this case, the shared BTB read port requires arbitration: the prediction path (critical) should take priority over the detect/scan path (non-critical, can tolerate one-cycle delay). When contention occurs, the detect-phase BTB lookup is deferred to the next cycle.
>
> **Call/return flags and instruction size:** In the C++ code, `BTBGetInst()` returns a `StaticInstPtr` from which callers derive `isCall()`, `isReturn()`, and `size()` via method calls. In hardware, the BTB stores these as explicit flags alongside the branch type in each BTB entry (see Section 6, `btb` parameter). While `is_call` and `is_return` can be derived from the `BranchType` enum (`CallDirect`/`CallIndirect` → call; `Return` → return), explicit 1-bit flags are provided because: (1) the prediction logic checks `isCall()` and `isReturn()` directly for RAS operations, (2) a single-bit comparison is cheaper than 3-bit enum decoding in hardware, and (3) the flags are used independently of the full branch type classification. The `inst_size` field is not derivable from `BranchType` and must be stored explicitly; it is needed for return address computation during corrective squash (see Section 2.13).
>
> **Signal validity prerequisite:** The response signals `bpu_btb_lookup_inst_type`, `bpu_btb_lookup_is_call`, `bpu_btb_lookup_is_return`, and `bpu_btb_lookup_inst_size` are valid **only when** `bpu_btb_lookup_resp_valid = 1` (i.e., the BTB has an entry for the requested PC). When `bpu_btb_lookup_resp_valid = 0`, these signals carry undefined values and must not be consumed. This matches the C++ contract where `BTBGetInst()` is documented as returning valid information "only for instructions (branches) that hit in the BTB" ([bpred_unit.hh:159](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L159)).

### 3.3 Squash History Signals

| Signal | Width | Direction | Critical? | Description | gem5 Method |
|--------|-------|-----------|-----------|-------------|-------------|
| `bpu_squash_history_valid` | 1 | BAC→BPU | No | Roll back speculative predictor history | `squashHistory(tid, history)` ([bpred_unit.cc:428](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L428)) |
| `bpu_squash_history_anchor` | HistPtrWidth | BAC→BPU | No | Anchor/index identifying the history point to roll back to | `squashHistory()` parameter |

### 3.4 Placeholder Signals

| Signal | Width | Direction | Critical? | Description | gem5 Method |
|--------|-------|-----------|-----------|-------------|-------------|
| `bpu_placeholder_valid` | 1 | BAC→BPU | No | Allocate placeholder history for non-branch instruction | `branchPlaceholder(tid, pc, uncond, bp_history)` ([bpred_unit.cc:618](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L618)) |
| `bpu_placeholder_pc` | AddrWidth | BAC→BPU | No | PC of the non-branch instruction | `branchPlaceholder()` parameter |
| `bpu_placeholder_is_uncond` | 1 | BAC→BPU | No | Whether the instruction is unconditional control | `branchPlaceholder()` parameter |
| `bpu_placeholder_resp_hist` | HistPtrWidth | BPU→BAC | No | History index returned by placeholder allocation | `branchPlaceholder()` output `bp_history` |

### 3.5 Insert History Signals

| Signal | Width | Direction | Critical? | Description | gem5 Method |
|--------|-------|-----------|-----------|-------------|-------------|
| `bpu_insert_history_valid` | 1 | BAC→BPU | No | Insert a newly allocated history entry | `insertPredictorHistory(tid, bpu_history)` ([bpred_unit.cc:115](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L115)) |
| `bpu_insert_history_ptr` | HistPtrWidth | BAC→BPU | No | Pointer/index to the history entry to insert | `insertPredictorHistory()` parameter |

### 3.6 Performance Counter Signals

The C++ BPredUnit uses `ppBranches` and `ppMisses` PMU probe points ([bpred_unit.hh:505-508](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L505-L508)) for observability. These are software-only hooks that fire on every prediction (`ppBranches` at [bpred_unit.cc:136](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L136)) and on every committed misprediction (`ppMisses` at [bpred_unit.cc:369](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L369)). In hardware, these are replaced by explicit performance counter output signals that increment dedicated PMU counters.

| Signal | Width | Direction | Critical? | Description | C++ Source |
|--------|-------|-----------|-----------|-------------|------------|
| `bpu_perf_branches` | 1 | BPU→PMU | No | Pulse on every prediction request acceptance (increments branch counter). Fires at the start of `predict()` when the BPU accepts a prediction request, before the prediction result is computed. This means the pulse corresponds to "branches looked up" rather than "branches predicted and response produced." For downstream PMU counters that need "branches predicted" semantics (response produced), the counter should be gated by `bpu_predict_resp_valid` instead. | `ppBranches->notify(1)` at [bpred_unit.cc:136](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L136) |
| `bpu_perf_mispredicts` | 1 | BPU→PMU | No | Pulse on every committed misprediction (increments mispredict counter) | `ppMisses->notify(1)` at [bpred_unit.cc:369](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L369) |

These signals are level-pulse outputs that connect to an external PMU unit. They are non-critical and may be registered. A hardware implementation may add additional performance counter signals (e.g., per-branch-type counters, BTB hit/miss counters, target-provider attribution counters) by extending this signal bundle. The existing C++ statistics ([bpred_unit.hh:444-481](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L444-481)) provide a comprehensive list of measurable events. **Note:** The `indirectMispredicted` stat ([bpred_unit.hh:479](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L479)) is declared but never incremented in the BPU code — it is dead code in gem5 and should not be implemented as a HW counter.

### 3.7 Drain-Complete Signal

The C++ `drainSanityCheck()` method ([bpred_unit.hh:86](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L86)) asserts that all `predHist` deques are empty after drain. However, it does **not** verify that sub-predictor checkpoint SRAMs are empty — a known C++ limitation where drain may leave sub-predictor speculative state in a checkpointed but not-yet-committed state. A hardware implementation must provide a more thorough drain-complete indication.

| Signal | Width | Direction | Critical? | Description | C++ Source |
|--------|-------|-----------|-----------|-------------|------------|
| `bpu_drain_complete` | 1 | BPU→Pipeline Controller | No | Asserted when all BPU internal queues are empty and the BPU is fully drained. Deasserted when any internal structure is non-empty. | `drainSanityCheck()` at [bpred_unit.hh:86](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L86) |

**Assertion conditions** — `bpu_drain_complete` is asserted (`1`) only when **all** of the following hold:

1. Per-thread history circular buffer: `count == 0` for all threads (no in-flight PredictorHistory entries).
2. Sub-predictor checkpoint SRAMs: `count == 0` for each sub-predictor checkpoint SRAM (no unreleased checkpoints).
3. No in-flight prediction requests: `bpu_predict_req_valid == 0` or the BPU's internal prediction pipeline is idle.

**Usage:** The pipeline controller may sample `bpu_drain_complete` to confirm that the BPU is fully drained before entering a low-power state, performing a context switch, or acknowledging a drain request. The signal is non-critical and may be registered (sampled one cycle after the actual drain condition becomes true).

**Relationship to C++ `drainSanityCheck()`:** The C++ method only checks condition (1) — that `predHist` deques are empty ([bpred_unit.cc:86-92](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L86-L92)). Conditions (2) and (3) are hardware-specific extensions that address the C++ limitation where sub-predictor checkpoint state may outlive the `predHist` entries that reference it. In a well-functioning implementation, conditions (1) and (2) are equivalent — if all `PredictorHistory` entries are committed/squashed, all their referenced checkpoints are also released. However, providing the explicit check ensures correctness even in edge cases (e.g., a bug that leaks checkpoint entries).

### 3.8 Internal Sub-Block Interfaces

The BPredUnit encapsulates four sub-predictors that are independent C++ `SimObject`s in gem5, accessed via virtual method calls through raw pointers (`btb`, `cPred`, `iPred`, `ras`). In a hardware implementation, these become distinct SRAM-based blocks with explicit signal interfaces. The BPredUnit's role is to: (1) orchestrate sub-predictor call ordering during prediction, (2) arbitrate target-provider priority, (3) manage the shared history checkpoint buffer, and (4) route update/squash signals to the correct sub-predictor.

**Sub-block overview:**

| Sub-Block | C++ Class | HW Function | Externally Visible? | Section |
|-----------|-----------|-------------|---------------------|---------|
| BTB | `BranchTargetBuffer` ([btb.hh](file:///home/cp/gem5/src/cpu/pred/btb.hh)) | Branch detection + static target prediction | **Yes** — BAC accesses BTB directly for branch scanning (Section 3.2) | 3.8.1 |
| Conditional Predictor | `ConditionalPredictor` ([conditional.hh](file:///home/cp/gem5/src/cpu/pred/conditional.hh)) | Direction prediction (taken/not-taken) | No — accessed only through BPredUnit orchestration | 3.8.2 |
| Indirect Predictor | `IndirectPredictor` ([indirect.hh](file:///home/cp/gem5/src/cpu/pred/indirect.hh)) | Indirect branch target prediction | No — accessed only through BPredUnit orchestration | 3.8.3 |
| RAS | `ReturnAddrStack` ([ras.hh](file:///home/cp/gem5/src/cpu/pred/ras.hh)) | Call/return address tracking | No — accessed only through BPredUnit orchestration | 3.8.4 |

> **Design note — why BTB is externally visible but the other three are not:** In the decoupled frontend, BAC's `generateFetchTargets()` scan loop calls `BTBValid()` / `BTBGetInst()` to detect branches *before* triggering a full prediction. This standalone BTB access is the only sub-predictor operation that bypasses the `predict()` orchestration. The conditional predictor, indirect predictor, and RAS are only consulted during `predict()`, `squash()`, and `update()` — all of which are orchestrated by the BPredUnit. Therefore, only the BTB needs an externally visible interface (Section 3.2); the other three sub-blocks have purely internal interfaces documented here for HW implementation clarity.

> **Optional sub-predictors:** The indirect predictor (`iPred`) and RAS (`ras`) may be `nullptr` in gem5. When absent, the C++ code gates all calls with `if (iPred)` / `if (ras)` checks. In hardware, absence of a sub-predictor eliminates its checkpoint SRAM, its interface signals, and the corresponding `indHistIdx` / `rasHistIdx` fields from `PredictorHistory`. The BPredUnit orchestration logic must skip the missing sub-predictor's operations.

#### 3.8.1 BTB (Branch Target Buffer)

**C++ class:** `BranchTargetBuffer` (abstract, extends `ClockedObject`) → `SimpleBTB` (concrete)
**Source:** [btb.hh](file:///home/cp/gem5/src/cpu/pred/btb.hh), [simple_btb.hh](file:///home/cp/gem5/src/cpu/pred/simple_btb.hh), [btb_entry.hh](file:///home/cp/gem5/src/cpu/pred/btb_entry.hh)

**Function:** Set-associative cache that maps branch PCs to predicted targets and branch metadata. Serves two purposes: (1) branch detection — a BTB hit indicates a branch exists at the PC; (2) target prediction — provides the static (direct) branch target.

**Internal structure:** `AssociativeCache<BTBEntry>` with configurable entries, associativity, tag width, and replacement policy. Each entry stores: valid bit, tag, thread ID, target PC, and branch metadata (type, call/return/indirect flags, instruction size).

**BTB ↔ BPredUnit internal interface:**

| Signal | Width | Direction | Critical? | Description | C++ Method |
|--------|-------|-----------|-----------|-------------|------------|
| `btb_lookup_req_valid` | 1 | BPU→BTB | **Yes** | BTB lookup request (probe, no MRU update) | `btb->valid(tid, pc)` |
| `btb_lookup_pc` | AddrWidth | BPU→BTB | **Yes** | PC to look up | `valid()` / `lookup()` parameter |
| `btb_lookup_tid` | ThreadIdWidth | BPU→BTB | **Yes** | Thread ID | `valid()` / `lookup()` parameter |
| `btb_lookup_hit` | 1 | BTB→BPU | **Yes** | BTB entry exists for this PC | `valid()` return |
| `btb_access_req_valid` | 1 | BPU→BTB | **Yes** | BTB access request (with MRU update) | `btb->lookup(tid, pc, type)` |
| `btb_access_pc` | AddrWidth | BPU→BTB | **Yes** | PC to access | `lookup()` parameter |
| `btb_access_tid` | ThreadIdWidth | BPU→BTB | **Yes** | Thread ID | `lookup()` parameter |
| `btb_access_type` | BranchTypeWidth | BPU→BTB | No | Branch type for statistics attribution | `lookup()` parameter |
| `btb_access_hit` | 1 | BTB→BPU | **Yes** | BTB hit (entry found) | `lookup()` return != nullptr |
| `btb_access_target` | AddrWidth | BTB→BPU | **Yes** | Predicted target PC (valid only on hit) | `lookup()` return |
| `btb_update_valid` | 1 | BPU→BTB | No | BTB update/install request | `btb->update(tid, pc, target, type, inst)` |
| `btb_update_pc` | AddrWidth | BPU→BTB | No | PC of branch to install | `update()` parameter |
| `btb_update_tid` | ThreadIdWidth | BPU→BTB | No | Thread ID | `update()` parameter |
| `btb_update_target` | AddrWidth | BPU→BTB | No | Branch target to install | `update()` parameter |
| `btb_update_type` | BranchTypeWidth | BPU→BTB | No | Branch type to store | `update()` parameter |
| `btb_update_is_call` | 1 | BPU→BTB | No | Call flag to store | Derived from `inst->isCall()` |
| `btb_update_is_return` | 1 | BPU→BTB | No | Return flag to store | Derived from `inst->isReturn()` |
| `btb_update_is_indirect` | 1 | BPU→BTB | No | Indirect flag to store | Derived from `inst->isIndirectCtrl()` |
| `btb_update_is_uncond` | 1 | BPU→BTB | No | Unconditional flag to store | Derived from `!inst->isCondCtrl()` |
| `btb_update_inst_size` | `log2(MaxInstSize+1)` | BPU→BTB | No | Instruction size to store | Derived from `inst->size()` |
| `btb_mispredict_valid` | 1 | BPU→BTB | No | BTB misprediction indication (statistics only) | `btb->incorrectTarget(pc, type)` |
| `btb_mispredict_pc` | AddrWidth | BPU→BTB | No | PC of mispredicted branch | `incorrectTarget()` parameter |
| `btb_mispredict_type` | BranchTypeWidth | BPU→BTB | No | Branch type for statistics | `incorrectTarget()` parameter |
| `btb_flush` | 1 | BPU→BTB | No | Invalidate all BTB entries | `btb->memInvalidate()` |

> **Probe vs. access distinction:** In C++, `valid()` uses `findEntry()` (no replacement policy touch), while `lookup()` uses `accessEntry()` (updates MRU in replacement policy). In hardware, this maps to two read port types: a probe port (no MRU update, used for `BTBValid()` quick checks) and an access port (with MRU update, used for `BTBLookup()` during prediction). The external BAC interface (Section 3.2) uses the probe port; the internal prediction path uses the access port.

> **BTB write port sharing:** The BTB has a single write port shared between `btb_update_valid` (from commit/squash) and `btb_flush` (from reset). Flush takes priority. When `updateBTBAtSquash=true`, the write port may be accessed from both the squash path and the commit path in the same cycle; the BPredUnit must arbitrate (squash takes priority since it is on the corrective path).

> **BTB entry storage format:** In C++, each `BTBEntry` stores a `StaticInstPtr` (reference-counted pointer to a decoded instruction object). In hardware, this is decomposed into explicit flags: `is_call`, `is_return`, `is_indirect`, `is_uncond`, `inst_size`, plus `BranchType`. These flags are populated at BTB update time from the resolved branch instruction and read back via the BTB lookup response. The `btb_update_is_call`/`is_return`/`is_indirect`/`is_uncond`/`inst_size` signals carry this metadata from the BPredUnit to the BTB during update.

> **Timing:** All BTB operations are single-cycle (combinational) in gem5. In hardware, the BTB lookup decomposes into: (1) index computation (combinational), (2) tag compare across ways (determines hit/miss), (3) data read from hit way (produces target). For small BTBs (≤256 entries, 2–4 ways), all three phases complete in one cycle. For larger BTBs, phases 2–3 may be pipelined, adding one cycle of latency. See Section 4.1 for the prediction path timing breakdown.

#### 3.8.2 Conditional Predictor

**C++ class:** `ConditionalPredictor` (abstract, extends `SimObject`) → concrete implementations: `LocalBP`, `TournamentBP`, `TAGE`, `LTAGE`, etc.
**Source:** [conditional.hh](file:///home/cp/gem5/src/cpu/pred/conditional.hh), [conditional.cc](file:///home/cp/gem5/src/cpu/pred/conditional.cc)

**Function:** Predicts the direction (taken / not-taken) of conditional branches. Maintains speculative history registers (global history, path history) that are updated speculatively at prediction and restored on squash. Counter tables (2-bit saturating counters, TAGE tagged tables, etc.) are trained only at commit.

**Conditional Predictor ↔ BPredUnit internal interface:**

| Signal | Width | Direction | Critical? | Description | C++ Method |
|--------|-------|-----------|-----------|-------------|------------|
| `cPred_lookup_req_valid` | 1 | BPU→cPred | **Yes** | Direction prediction request | `cPred->lookup(tid, pc, bpHistory)` |
| `cPred_lookup_pc` | AddrWidth | BPU→cPred | **Yes** | PC of conditional branch | `lookup()` parameter |
| `cPred_lookup_tid` | ThreadIdWidth | BPU→cPred | **Yes** | Thread ID | `lookup()` parameter |
| `cPred_lookup_taken` | 1 | cPred→BPU | **Yes** | Predicted direction (1=taken, 0=not-taken) | `lookup()` return |
| `cPred_lookup_hist_idx` | `log2(CondHistDepth)` | cPred→BPU | **Yes** | Checkpoint index for this prediction (allocated by cPred) | `lookup()` output `bp_history` → index |
| `cPred_update_hist_valid` | 1 | BPU→cPred | **Yes** | Speculative history update request | `cPred->updateHistories(tid, pc, uncond, taken, target, inst, bpHistory)` |
| `cPred_update_hist_pc` | AddrWidth | BPU→cPred | **Yes** | Branch PC | `updateHistories()` parameter |
| `cPred_update_hist_tid` | ThreadIdWidth | BPU→cPred | **Yes** | Thread ID | `updateHistories()` parameter |
| `cPred_update_hist_uncond` | 1 | BPU→cPred | No | Whether branch is unconditional | `updateHistories()` parameter |
| `cPred_update_hist_taken` | 1 | BPU→cPred | **Yes** | Predicted direction | `updateHistories()` parameter |
| `cPred_update_hist_target` | AddrWidth | BPU→cPred | No | Predicted target (for TAGE path history) | `updateHistories()` parameter |
| `cPred_update_hist_idx` | `log2(CondHistDepth)` | BPU→cPred | **Yes** | Checkpoint index to update | `updateHistories()` parameter |
| `cPred_train_valid` | 1 | BPU→cPred | No | Train counter tables with resolved direction | `cPred->update(tid, pc, taken, bpHistory, squashed, inst, target)` |
| `cPred_train_pc` | AddrWidth | BPU→cPred | No | Branch PC | `update()` parameter |
| `cPred_train_tid` | ThreadIdWidth | BPU→cPred | No | Thread ID | `update()` parameter |
| `cPred_train_taken` | 1 | BPU→cPred | No | Actual resolved direction | `update()` parameter |
| `cPred_train_hist_idx` | `log2(CondHistDepth)` | BPU→cPred | No | Checkpoint index to consume | `update()` parameter → index |
| `cPred_train_squashed` | 1 | BPU→cPred | No | Whether this is a corrective squash update | `update()` parameter |
| `cPred_train_target` | AddrWidth | BPU→cPred | No | Resolved target (used when `squashed=true`) | `update()` parameter |
| `cPred_squash_valid` | 1 | BPU→cPred | No | Restore speculative history from checkpoint | `cPred->squash(tid, bpHistory)` |
| `cPred_squash_tid` | ThreadIdWidth | BPU→cPred | No | Thread ID | `squash()` parameter |
| `cPred_squash_hist_idx` | `log2(CondHistDepth)` | BPU→cPred | No | Checkpoint index to restore and release | `squash()` parameter → index |
| `cPred_placeholder_valid` | 1 | BPU→cPred | No | Allocate placeholder checkpoint (no state mutation) | `cPred->branchPlaceholder(tid, pc, uncond, bpHistory)` |
| `cPred_placeholder_pc` | AddrWidth | BPU→cPred | No | PC of the branch | `branchPlaceholder()` parameter |
| `cPred_placeholder_tid` | ThreadIdWidth | BPU→cPred | No | Thread ID | `branchPlaceholder()` parameter |
| `cPred_placeholder_uncond` | 1 | BPU→cPred | No | Whether the branch is unconditional | `branchPlaceholder()` parameter |
| `cPred_placeholder_hist_idx` | `log2(CondHistDepth)` | cPred→BPU | No | Checkpoint index allocated by placeholder | `branchPlaceholder()` output → index |

> **Two-phase prediction protocol:** The conditional predictor is accessed in two phases during `predict()`: (1) `cPred_lookup_*` obtains the direction prediction and allocates a checkpoint, then (2) `cPred_update_hist_*` speculatively updates the history registers. This two-phase approach separates the read (no side effects) from the speculative write. When `speculativeHistUpdate=false`, phase 2 is skipped and history is only updated at commit.

> **`cPred_train_squashed` semantics:** When `squashed=false` (commit), the conditional predictor trains its counter tables with the ground-truth direction and releases the checkpoint. When `squashed=true` (corrective squash), it restores speculative history from the checkpoint and replays the correct direction, but does **not** train counter tables (the branch may be on the wrong path). After either case, the checkpoint is released.

> **`cPred_placeholder_*` constraint:** The `branchPlaceholder()` method must **not** modify any internal predictor state (no counter table writes, no history register updates). It only allocates a checkpoint index. This is used by the decoupled frontend when a branch is pre-decoded but was not detected by the BTB. The default C++ implementation panics; concrete predictors that support the decoupled frontend (e.g., TAGE, LTAGE, LocalBP) must override this method. A hardware conditional predictor **must** implement placeholder allocation if the decoupled frontend is enabled.

> **Checkpoint index width:** `log2(CondHistDepth)` where `CondHistDepth` equals `MaxBPUHistoryDepth` (the shared history buffer depth, Section 5.2.1). The conditional predictor maintains its own checkpoint SRAM of this depth, storing `CondHistCheckpointWidth` bits per entry (see Section 6 for derivation). **Relationship:** `CondHistDepth == MaxBPUHistoryDepth` — the conditional predictor's checkpoint SRAM has the same depth as the BPU's per-thread history circular buffer because each prediction allocates exactly one entry in both structures. The index width `log2(CondHistDepth)` is therefore identical to `log2(MaxBPUHistoryDepth)`, which equals `HistPtrWidth - 1` (since `HistPtrWidth = log2(MaxBPUHistoryDepth + 1)` includes the +1 for the count register encoding).

> **Timing:** `lookup` is on the critical path (single-cycle SRAM read). `updateHistories` is combinational (register write, no SRAM access). `train`, `squash`, and `placeholder` are non-critical and may be registered. See Section 4.1 for the prediction path timing.

#### 3.8.3 Indirect Predictor

**C++ class:** `IndirectPredictor` (abstract, extends `SimObject`) → `SimpleIndirectPredictor` (concrete)
**Source:** [indirect.hh](file:///home/cp/gem5/src/cpu/pred/indirect.hh), [simple_indirect.hh](file:///home/cp/gem5/src/cpu/pred/simple_indirect.hh)

**Function:** Predicts targets for indirect branches (not returns). Uses a target cache indexed by PC, global direction history (GHR), and path history (sequence of previous indirect targets). Overrides the BTB-provided target when the indirect predictor hits.

**Indirect Predictor ↔ BPredUnit internal interface:**

| Signal | Width | Direction | Critical? | Description | C++ Method |
|--------|-------|-----------|-----------|-------------|------------|
| `iPred_lookup_req_valid` | 1 | BPU→iPred | **Yes** | Indirect target prediction request | `iPred->lookup(tid, sn, pc, i_history)` |
| `iPred_lookup_pc` | AddrWidth | BPU→iPred | **Yes** | PC of indirect branch | `lookup()` parameter |
| `iPred_lookup_tid` | ThreadIdWidth | BPU→iPred | **Yes** | Thread ID | `lookup()` parameter |
| `iPred_lookup_seqnum` | SeqNumWidth | BPU→iPred | No | Instruction sequence number | `lookup()` parameter |
| `iPred_lookup_hit` | 1 | iPred→BPU | **Yes** | Indirect predictor hit | `lookup()` return != nullptr |
| `iPred_lookup_target` | AddrWidth | iPred→BPU | **Yes** | Predicted indirect target (valid only on hit) | `lookup()` return |
| `iPred_lookup_hist_idx` | `log2(IndHistDepth)` | iPred→BPU | **Yes** | Checkpoint index allocated by lookup | `lookup()` output `i_history` → index |
| `iPred_spec_update_valid` | 1 | BPU→iPred | **Yes** | Speculative history update (GHR + path history) | `iPred->update(tid, sn, pc, squash=false, taken, target, br_type, i_history)` |
| `iPred_spec_update_pc` | AddrWidth | BPU→iPred | **Yes** | Branch PC | `update()` parameter |
| `iPred_spec_update_tid` | ThreadIdWidth | BPU→iPred | **Yes** | Thread ID | `update()` parameter |
| `iPred_spec_update_seqnum` | SeqNumWidth | BPU→iPred | No | Instruction sequence number | `update()` parameter |
| `iPred_spec_update_taken` | 1 | BPU→iPred | **Yes** | Predicted direction | `update()` parameter |
| `iPred_spec_update_target` | AddrWidth | BPU→iPred | **Yes** | Predicted target | `update()` parameter |
| `iPred_spec_update_br_type` | BranchTypeWidth | BPU→iPred | No | Branch type | `update()` parameter |
| `iPred_spec_update_hist_idx` | `log2(IndHistDepth)` | BPU→iPred | **Yes** | Checkpoint index to update | `update()` parameter → index |
| `iPred_correct_valid` | 1 | BPU→iPred | No | Corrective squash — restore history and record correct target | `iPred->update(tid, sn, pc, squash=true, actually_taken, corr_target, br_type, i_history)` |
| `iPred_correct_pc` | AddrWidth | BPU→iPred | No | Branch PC | `update()` parameter |
| `iPred_correct_tid` | ThreadIdWidth | BPU→iPred | No | Thread ID | `update()` parameter |
| `iPred_correct_seqnum` | SeqNumWidth | BPU→iPred | No | Instruction sequence number | `update()` parameter |
| `iPred_correct_taken` | 1 | BPU→iPred | No | Actual resolved direction | `update()` parameter |
| `iPred_correct_target` | AddrWidth | BPU→iPred | No | Correct target PC | `update()` parameter |
| `iPred_correct_br_type` | BranchTypeWidth | BPU→iPred | No | Branch type | `update()` parameter |
| `iPred_correct_hist_idx` | `log2(IndHistDepth)` | BPU→iPred | No | Checkpoint index to restore and correct | `update()` parameter → index |
| `iPred_squash_valid` | 1 | BPU→iPred | No | Restore speculative history from checkpoint (wrong-path branch) | `iPred->squash(tid, sn, i_history)` |
| `iPred_squash_tid` | ThreadIdWidth | BPU→iPred | No | Thread ID | `squash()` parameter |
| `iPred_squash_seqnum` | SeqNumWidth | BPU→iPred | No | Instruction sequence number | `squash()` parameter |
| `iPred_squash_hist_idx` | `log2(IndHistDepth)` | BPU→iPred | No | Checkpoint index to restore and release | `squash()` parameter → index |
| `iPred_commit_valid` | 1 | BPU→iPred | No | Commit — release checkpoint | `iPred->commit(tid, sn, i_history)` |
| `iPred_commit_tid` | ThreadIdWidth | BPU→iPred | No | Thread ID | `commit()` parameter |
| `iPred_commit_seqnum` | SeqNumWidth | BPU→iPred | No | Instruction sequence number | `commit()` parameter |
| `iPred_commit_hist_idx` | `log2(IndHistDepth)` | BPU→iPred | No | Checkpoint index to release | `commit()` parameter → index |

> **Gating condition:** The indirect predictor is only consulted when `iPred != nullptr && predTaken && branch_detected && inst->isIndirectCtrl() && !inst->isReturn()`. In hardware, the BPredUnit orchestration logic gates `iPred_lookup_req_valid` with these conditions. When the indirect predictor is absent (`iPred = nullptr`), all `iPred_*` signals are eliminated.

> **`update()` dual use:** The C++ `iPred->update()` method serves two purposes distinguished by the `squash` parameter: (1) `squash=false` — speculative history update after prediction (`iPred_spec_update_*`), (2) `squash=true` — corrective squash that restores history and records the correct target in the target cache (`iPred_correct_*`). These are mapped to separate signal bundles for hardware clarity, since the corrective path carries different data (actual direction, correct target) and writes to the target cache SRAM.

> **Target cache update timing:** The indirect predictor's target cache is updated at corrective squash time (`iPred_correct_valid`), not at commit time. This is because the correct target is known at squash and installing it early avoids subsequent misses. The `iPred_commit_valid` signal only releases the checkpoint — it does not update the target cache.

> **Timing:** `lookup` is on the critical path when `requiresBTBHit=true` (starts after BTB tag compare; see Section 4.1). When `requiresBTBHit=false`, it can proceed in parallel with BTB lookup. All other operations are non-critical.

#### 3.8.4 RAS (Return Address Stack)

**C++ class:** `ReturnAddrStack` (extends `SimObject`)
**Source:** [ras.hh](file:///home/cp/gem5/src/cpu/pred/ras.hh), [ras.cc](file:///home/cp/gem5/src/cpu/pred/ras.cc)

**Function:** Circular stack that tracks call/return pairs. On calls, pushes the return address; on returns, pops the top entry to predict the return target. Overrides the BTB-provided target for return instructions (highest TargetProvider priority).

**RAS ↔ BPredUnit internal interface:**

| Signal | Width | Direction | Critical? | Description | C++ Method |
|--------|-------|-----------|-----------|-------------|------------|
| `ras_push_valid` | 1 | BPU→RAS | **Yes** | Push return address (call instruction) | `ras->push(tid, return_addr, rasHistory)` |
| `ras_push_tid` | ThreadIdWidth | BPU→RAS | **Yes** | Thread ID | `push()` parameter |
| `ras_push_return_addr` | AddrWidth | BPU→RAS | **Yes** | Return address to push | `push()` parameter |
| `ras_push_hist_idx` | `log2(RASHistDepth)` | RAS→BPU | **Yes** | Checkpoint index allocated by push | `push()` output `ras_history` → index |
| `ras_pop_valid` | 1 | BPU→RAS | **Yes** | Pop top entry (return instruction) | `ras->pop(tid, rasHistory)` |
| `ras_pop_tid` | ThreadIdWidth | BPU→RAS | **Yes** | Thread ID | `pop()` parameter |
| `ras_pop_target` | AddrWidth | RAS→BPU | **Yes** | Predicted return address (top of stack) | `pop()` return |
| `ras_pop_empty` | 1 | RAS→BPU | **Yes** | RAS is empty — no valid return target | `pop()` checks `usedEntries == 0` |
| `ras_pop_hist_idx` | `log2(RASHistDepth)` | RAS→BPU | **Yes** | Checkpoint index allocated by pop | `pop()` output `ras_history` → index |
| `ras_squash_valid` | 1 | BPU→RAS | No | Restore RAS from checkpoint | `ras->squash(tid, rasHistory)` |
| `ras_squash_tid` | ThreadIdWidth | BPU→RAS | No | Thread ID | `squash()` parameter |
| `ras_squash_hist_idx` | `log2(RASHistDepth)` | BPU→RAS | No | Checkpoint index to restore and release | `squash()` parameter → index |
| `ras_commit_valid` | 1 | BPU→RAS | No | Commit — finalize RAS state, release checkpoint | `ras->commit(tid, mispredict, brType, rasHistory)` |
| `ras_commit_tid` | ThreadIdWidth | BPU→RAS | No | Thread ID | `commit()` parameter |
| `ras_commit_mispredict` | 1 | BPU→RAS | No | Whether the branch was mispredicted | `commit()` parameter |
| `ras_commit_br_type` | BranchTypeWidth | BPU→RAS | No | Branch type | `commit()` parameter |
| `ras_commit_hist_idx` | `log2(RASHistDepth)` | BPU→RAS | No | Checkpoint index to release | `commit()` parameter → index |

> **Push/pop activation:** `ras_push_valid` is asserted when the branch is a call (`isCall()`) and `branch_detected` is true. `ras_pop_valid` is asserted when the branch is a return (`isReturn()`) and `branch_detected` is true. When `requiresBTBHit=true`, `branch_detected` equals `btbHit`; when `false`, `branch_detected` is always true (predecoding identifies the branch).

> **RAS empty handling:** When `ras_pop_empty` is asserted, the RAS has no valid entry to return. The BPredUnit falls through to the next TargetProvider (BTB or NoTarget). The `ras_pop_target` signal carries an undefined value when `ras_pop_empty = 1` and must not be consumed.

> **RAS correction at corrective squash:** The RAS correction logic during a corrective squash is complex because it must reconcile whether the RAS was modified at prediction time with whether it *should* have been modified based on the actual outcome. This logic is handled by the BPredUnit orchestration (Section 2.5, step 6), not by the RAS sub-block itself. The BPredUnit may issue additional `ras_push_valid`, `ras_pop_valid`, or `ras_squash_valid` signals during corrective squash based on the case table in Section 2.5.

> **`ras_commit_mispredict` usage:** The `mispredict` flag in `ras->commit()` is used for statistics only (correct/incorrect return prediction count). It does not affect RAS state — the RAS state was already corrected at squash time if needed. The checkpoint is released unconditionally.

> **Checkpoint content:** Each RAS checkpoint stores: (1) the top-of-stack index (`tos`), (2) whether a push was performed (`pushed` flag), (3) whether a pop was performed (`poped` flag), (4) the saved TOS entry address (for restoring after an incorrect pop). In hardware, this is `log2(RASDepth)` bits for `tos` + 2 flag bits + optional `AddrWidth` bits for the saved entry.

> **Timing:** `push` and `pop` are on the critical path when `requiresBTBHit=true` (they start after BTB tag compare determines branch type). When `requiresBTBHit=false`, they can proceed in parallel with BTB lookup since branch type is known from predecoding. `squash` and `commit` are non-critical. See Section 4.1 for the prediction path timing.

#### 3.8.5 Sub-Block Interaction During Prediction

The following diagram shows the sub-block interaction during a single `predict()` call, illustrating the orchestration performed by the BPredUnit:

```
BPredUnit::predict(tid, pc, seqnum, inst/branch_type)
│
├─ Phase 1: BTB lookup (always)
│  ├─ btb_access_req_valid + btb_access_pc + btb_access_tid
│  ├─ ← btb_access_hit, btb_access_target
│  └─ branch_detected = btb_access_hit || !requiresBTBHit
│
├─ Phase 2: Conditional predictor lookup (parallel with Phase 1)
│  ├─ cPred_lookup_req_valid + cPred_lookup_pc + cPred_lookup_tid
│  └─ ← cPred_lookup_taken, cPred_lookup_hist_idx
│
├─ Phase 3: RAS + Indirect predictor (gated by branch_detected;
│           when requiresBTBHit=true, starts after Phase 1 BTB hit)
│  ├─ if isCall && branch_detected:
│  │   ├─ ras_push_valid + ras_push_return_addr
│  │   └─ ← ras_push_hist_idx
│  ├─ if isReturn && branch_detected:
│  │   ├─ ras_pop_valid
│  │   └─ ← ras_pop_target, ras_pop_empty, ras_pop_hist_idx
│  └─ if isIndirect && !isReturn && predTaken && iPred:
│      ├─ iPred_lookup_req_valid + iPred_lookup_pc + iPred_lookup_tid
│      └─ ← iPred_lookup_hit, iPred_lookup_target, iPred_lookup_hist_idx
│
├─ Phase 4: Target mux (TargetProvider priority)
│  ├─ RAS target (if return && !ras_pop_empty) → highest priority
│  ├─ Indirect target (if iPred_lookup_hit)   → second priority
│  ├─ BTB target (if btb_access_hit)           → third priority
│  └─ Fallthrough (no target)                  → lowest priority
│
├─ Phase 5: Speculative history update
│  ├─ cPred_update_hist_valid + cPred_update_hist_taken + ...  (always called;
│  │   speculativeHistUpdate is checked INSIDE the conditional predictor)
│  ├─ iPred_spec_update_valid + iPred_spec_update_taken + ...  (always)
│  └─ (RAS push/pop already updated RAS state in Phase 3)
│
└─ Phase 6: Allocate PredictorHistory entry
   └─ Store: seqNum, pc, type, call, uncond, predTaken, condPred,
             btbHit, targetProvider, target, condHistIdx, indHistIdx, rasHistIdx
```

> **Parallelism:** Phases 1 and 2 are fully parallel. Phase 3 depends on Phase 1 only when `requiresBTBHit=true` (BTB hit gates RAS/indirect activation). When `requiresBTBHit=false`, all three phases can proceed in parallel since branch type is known from predecoding. Phase 4 is combinational (mux). Phase 5 is a register write. The critical path is the union (not sum) of the sub-predictor lookup latencies.

### 3.9 Cross-Reference: Reconciliation with Top-Level Spec (Section 3.3.21)

The block spec's interface faithfully models the gem5 C++ `BPredUnit` interface ([bpred_unit.hh:71-511](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L71-L511)), which formerly differed from the top-level spec's simplified interface in three key areas. The top-level and BAC specs have been updated to align with this block spec; this section documents the reconciliation and explains why the block spec is the authoritative source for hardware signal definition.

#### 3.9.1 Batch Update Model vs. Per-Instruction Update

**Top-level spec (Section 3.3.21):** Formerly defined a per-instruction update interface with signals `bpu_update_valid`, `bpu_update_pc`, `bpu_update_taken`, `bpu_update_target`, `bpu_update_is_uncond` — implying one update per committed branch. **Now updated** to use the batch commit model: `bpu_update_valid` + `bpu_update_done_seqnum` + `bpu_update_tid`.

**C++ code:** The `BPredUnit::update()` method ([bpred_unit.hh:106](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L106), [bpred_unit.cc:336-353](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L336-L353)) uses a **batch commit** model: `update(done_sn, tid)` commits **all** outstanding history entries with `seqNum <= done_sn` in a single call. It walks `predHist` from back to front, calling `commitBranch()` on each entry. The caller (BAC) passes `bc_done_seqnum` — the sequence number up to which all branches have been committed — and the BPU commits everything in that range.

**Reconciliation:** The block spec faithfully captures the batch model with `bpu_update_valid` + `bpu_update_done_seqnum` + `bpu_update_tid` (Section 3.1.1). The extended per-entry fields (`bpu_update_pc`, `bpu_update_actually_taken`, etc.) in Section 3.4.2 of the BAC_Block_Spec.md represent the PredictorHistory fields needed if the hardware chooses to avoid seqNum-based CAM lookup and instead provides explicit metadata per batch entry. The minimal interface (three signals: valid + done_seqnum + tid) is sufficient if the BPU maintains its own indexed history checkpoint SRAM and can look up entries by seqNum. The extended interface eliminates the CAM by carrying all fields explicitly.

**Hardware design choice:**
- **Option A (seqNum-indexed SRAM):** Use only `bpu_update_valid` + `bpu_update_done_seqnum` + `bpu_update_tid`. The BPU maintains a content-addressable or index-addressable history SRAM keyed by seqNum. Simpler interface, more BPU-internal complexity.
- **Option B (explicit fields):** Use the full 17-signal bundle from BAC_Block_Spec.md Section 3.4.2. Each committed PredictorHistory field is explicitly driven. Simpler BPU internals, wider interface.

This block spec adopts **Option A** as the primary interface and documents Option B as an alternative in the BAC_Block_Spec.md update interface section.

#### 3.9.2 Two Squash Overloads (Simple vs. Corrective)

**Top-level spec (Section 3.3.21):** Previously showed a unified squash interface with 4 signals (`bpu_squash_valid`, `bpu_squash_tid`, `bpu_squash_seqnum`, `bpu_squash_pc`) with no distinction between simple and corrective squash. **Now updated** to include `bpu_squash_type`, `bpu_squash_target`, `bpu_squash_taken`, and `bpu_squash_from_commit`, aligned with this block spec.

**C++ code:** The `BPredUnit` has **two distinct squash overloads**:

1. **Simple squash** ([bpred_unit.hh:114](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L114), [bpred_unit.cc:402-423](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L402-L423)):
   ```cpp
   void squash(const InstSeqNum &squashed_sn, ThreadID tid);
   ```
   Removes all history entries younger than `squashed_sn`, calls `squashHistory()` on each, but applies **no correction** to the squashed branch itself. Used for non-control squashes (traps, interrupts, syscalls, drain).

2. **Corrective squash** ([bpred_unit.hh:127-128](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L127-L128), [bpred_unit.cc:460-589](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L460-L589)):
   ```cpp
   void squash(const InstSeqNum &squashed_sn, const PCStateBase &corr_target,
               bool actually_taken, ThreadID tid, bool from_commit=true);
   ```
   Performs the simple squash first, then corrects the mispredicted branch's direction (`hist->actuallyTaken = actually_taken`), target (`hist->target = corr_target`), and marks it as mispredicted. Also corrects the conditional predictor (`cPred->update()` with `squash=true`), indirect predictor (`iPred->update()` with `squash=true`), and RAS (push/pop/squash depending on `actuallyTaken` and original prediction). Used for branch mispredictions from Commit or Decode.

**Reconciliation:** The block spec's `bpu_squash_type` signal (Section 3.1.1) explicitly encodes whether the squash is simple (type=0) or corrective (type=1). The corrective squash path additionally drives `bpu_squash_target`, `bpu_squash_taken`, and `bpu_squash_from_commit`. The top-level spec's former `bpu_squash_pc` signal has been renamed to `bpu_squash_target` for clarity (it carries the corrected target, not the squashed branch's own PC).

The two overloads have fundamentally different hardware semantics:
- Simple squash: walk history deque front-to-back, call `squashHistory()` per entry, no state correction.
- Corrective squash: same deque walk, plus cPred/iPred/RAS correction on the squashed branch itself, plus RAS push/pop reconciliation.

A hardware implementation MUST distinguish these two cases. The `bpu_squash_type` signal is the mechanism for doing so. The top-level spec formerly used a unified interface as a simplification; it has been updated to include `bpu_squash_type`, `bpu_squash_target`, `bpu_squash_taken`, and `bpu_squash_from_commit`, aligning with the block spec's decomposed interface.

#### 3.9.3 Extended Update/Squash Field Provenance

The block spec's update and squash signals include fields that were formerly absent from the top-level spec but have now been added. The following table reconciles the current top-level spec signals with the block spec's signals, noting which were added or renamed:

| Top-Level Spec Signal | Block Spec Equivalent | Reconciliation |
|----------------------|----------------------|----------------|
| `bpu_squash_valid` | `bpu_squash_valid` | Same |
| `bpu_squash_tid` | `bpu_squash_tid` | Same |
| `bpu_squash_seqnum` | `bpu_squash_seqnum` | Same |
| `bpu_squash_target` | `bpu_squash_target` | Same (formerly `bpu_squash_pc` in top-level spec; renamed for clarity) |
| `bpu_squash_type` | `bpu_squash_type` | Same (added to top-level spec) |
| `bpu_squash_taken` | `bpu_squash_taken` | Same (added to top-level spec) |
| `bpu_squash_from_commit` | `bpu_squash_from_commit` | Same (added to top-level spec, marked optional) |
| `bpu_update_valid` | `bpu_update_valid` | Same |
| `bpu_update_tid` | `bpu_update_tid` | Same |
| ~~`bpu_update_pc`~~ | `bpu_update_done_seqnum` | Top-level spec formerly showed per-instruction PC; now uses batch `done_sn` model consistent with C++ code |
| ~~`bpu_update_taken`~~ | (omitted in minimal interface, N/A in batch model) | Batch model commits everything up to `done_sn` without per-entry `taken` signal |
| ~~`bpu_update_target`~~ | (omitted in minimal interface) | Batch model uses seqNum-based lookup into history SRAM |
| ~~`bpu_update_is_uncond`~~ | (omitted in minimal interface) | Batch model uses seqNum-based lookup into history SRAM |
| `bpu_predict_hist_ptr` (HistPtrWidth) | `bpu_predict_hist_ptr` (HistPtrWidth) | Same signal (formerly `bpu_predict_hist` with `HistWidth` in top-level spec; renamed for consistency) |
| `bpu_placeholder_resp_hist` | `bpu_placeholder_resp_hist` | Same (added to top-level spec) |

#### 3.9.4 Cross-Spec Update Tracker

The following updates have been applied to align the top-level and BAC specs with this block spec (which is the authoritative HW interface definition, validated against the C++ source):

| # | Top-Level Spec Location | Required Change | Rationale | Status |
|---|------------------------|-----------------|-----------|--------|
| 1 | Section 3.1.1, PredictorHistory field table | Remove `resteered` field | Dead code in C++ — never set to `true` ([bpred_unit.hh:285, 343](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L285)) | **Applied** ✅ |
| 2 | Section 3.3.21, update interface | Replace per-instruction update signals with batch model: `bpu_update_valid` + `bpu_update_done_seqnum` + `bpu_update_tid` | C++ `update(done_sn, tid)` uses batch commit ([bpred_unit.hh:106](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L106)) | **Applied** ✅ |
| 3 | Section 3.3.21, squash interface | Add `bpu_squash_type`, `bpu_squash_taken`; rename `bpu_squash_pc` to `bpu_squash_target` | C++ has two `squash()` overloads with different semantics ([bpred_unit.hh:114](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L114), [bpred_unit.hh:127-128](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L127-L128)) | **Applied** ✅ |
| 4 | Section 3.3.21, prediction request | Add `bpu_predict_seqnum` and `bpu_predict_req_branch_type` | Essential for history tracking and `requiresBTBHit=false` mode | **Applied** ✅ |
| 5 | Section 3.3.21, prediction response | Add `bpu_hist_full` back-pressure signal | Essential for HW correctness — prevents checkpoint buffer overflow | **Applied** ✅ |
| 6 | Section 3.3.21, signal naming | Rename `bpu_predict_branch_type` to `bpu_predict_req_branch_type` / `bpu_predict_resp_branch_type` | Avoid request/response naming collision | **Applied** ✅ |
| 7 | BAC_Block_Spec.md Section 3.4.2 | Remove `bpu_update_resteered` signal | `resteered` is dead code | **Applied** ✅ |
| 8 | Section 3.3.21, squash interface | Add `bpu_squash_from_commit` signal (mark as `[Optional — HW may omit]`) | Statistics attribution only; no functional effect | **Applied** ✅ |
| 9 | Section 3.3.21, prediction response | Add `bpu_placeholder_resp_hist` signal | Required for decoupled frontend `branchPlaceholder()` flow | **Applied** ✅ |
| 10 | Section 3.3.21, prediction interface | Add `bpu_predict_req_ready` signal (mark as `[Optional — multi-cycle BPU only]`) | Pipeline back-pressure for multi-cycle BPU configurations | **Applied** ✅ |
| 11 | Section 3.1.1, PredictorHistory field table | Add `instSize` field; mark `inst`/StaticInstPtr as "Not stored in HW" | HW cannot store `StaticInstPtr`; size must be extracted at prediction time | **Applied** ✅ |
| 12 | Section 3.3.21, signal width naming | Adopt `HistPtrWidth` as canonical name, replacing `HistWidth` | `HistPtrWidth` is the concrete width under anchor/index encoding; `HistWidth` is generic | **Applied** ✅ |
| 13 | BAC_Block_Spec.md, squash interface | Rename `bpu_squash_corr_target` to `bpu_squash_target` | Canonical naming: signal carries corrected target, not squashed branch's PC | **Applied** ✅ |
| 14 | BAC_Block_Spec.md, prediction interface | Rename `bpu_predict_ftnum` to `bpu_predict_seqnum` | Matches C++ `predict()` parameter; more descriptive of signal's purpose | **Applied** ✅ |
| 15 | BAC_Block_Spec.md, prediction interface | Rename `bpu_predict_branch_type` to `bpu_predict_req_branch_type` | Align with top-level spec request/response naming convention | **Applied** ✅ |

### 3.10 Critical vs Non-Critical Path Summary

| Path Category | External Signals | Internal Sub-Block Signals | Timing Requirement |
|---------------|---------|---------|-------------------|
| **Critical (prediction)** | `bpu_predict_req_*`, `bpu_predict_resp_*`, `bpu_btb_lookup_*` | `btb_access_*`, `btb_lookup_*`, `cPred_lookup_*`, `ras_push_*`, `ras_pop_*`, `iPred_lookup_*` | Must complete within 1 cycle or be pipelined with FTQ absorbing latency |
| **Non-critical (training)** | `bpu_update_*` | `cPred_train_*`, `iPred_commit_*`, `ras_commit_*`, `btb_update_*` | May be registered (multi-cycle); does not affect fetch throughput |
| **Non-critical (recovery)** | `bpu_squash_*`, `bpu_squash_history_*`, `bpu_insert_history_*`, `bpu_placeholder_*` | `cPred_squash_*`, `cPred_placeholder_*`, `iPred_squash_*`, `iPred_correct_*`, `ras_squash_*` | May be registered (multi-cycle); BAC redirects frontend immediately, BPU cleanup proceeds in parallel |
| **Non-critical (speculative update)** | (part of prediction response) | `cPred_update_hist_*`, `iPred_spec_update_*` | Combinational register write; on prediction path but not SRAM-access |
| **Non-critical (observability)** | `bpu_perf_branches`, `bpu_perf_mispredicts`, `bpu_drain_complete` | `btb_mispredict_*` | Registered; performance counter increments and drain status |

---

## 4. Timing

### 4.1 Prediction Path (Critical)

```
Cycle N:     BAC asserts bpu_predict_req_valid, bpu_predict_pc
             ↓ combinational
Cycle N:     BPredUnit:
               BTB lookup:
                 Phase 1 — Index compute + set select (combinational from PC)
                 Phase 2 — Tag compare across ways → hit/miss result
                 Phase 3 — Data read from hit way → target PC + BranchType
               cPred->lookup() ─────────┤ (parallel with BTB phases 1-3)
               RAS peek ────────────────┤ (gated by BTB hit when requiresBTBHit=true;
               iPred->lookup() ─────────┘  starts after BTB phase 2 in that mode)
               Target mux + direction mux
             ↓
Cycle N (or N+1): bpu_predict_resp_valid, bpu_predict_taken, bpu_predict_target
                   visible to BAC / FTQ
```

- **BTB internal latency breakdown:** The BTB is a set-associative SRAM structure ([simple_btb.hh:79](file:///home/cp/gem5/src/cpu/pred/simple_btb.hh#L79)). Its lookup decomposes into three phases: (1) index computation from PC (combinational, zero delay), (2) tag comparison across all ways in the selected set (determines hit/miss and BranchType), and (3) data read from the matching way (produces target PC). Phases 2 and 3 may overlap in a single SRAM cycle for small BTBs, or be pipelined for large BTBs. When `requiresBTBHit=true`, the BTB hit result from phase 2 gates RAS and indirect predictor access — these sub-predictors cannot start until the tag compare completes. This creates a serial dependency: BTB tag compare → RAS/indirect enable → RAS push/pop or indirect lookup. The conditional predictor lookup (`cPred->lookup()`) is independent of BTB result and proceeds in parallel with all BTB phases.
- **Single-cycle implementation:** When `requiresBTBHit=false`, all sub-predictor lookups (BTB, cPred, RAS, iPred) can proceed in parallel because branch type is known from predecoding (supplied via `bpu_predict_req_branch_type`). When `requiresBTBHit=true`, RAS and iPred lookups depend on the BTB result (branch type and hit status), so they start after BTB tag compare returns; only BTB and cPred lookups are truly parallel. In this mode, RAS access is two-phase: phase 1 checks BTB for branch type, phase 2 performs the RAS push/pop based on the BTB-provided type. This adds one cycle of latency to RAS-dependent predictions unless the BTB lookup is fast enough to feed the RAS in the same cycle.
- **Conditions for single-cycle (cycle N) response:** The prediction response is available in the same cycle as the request when: (a) the BTB is small enough that tag compare + data read completes in one cycle (typically ≤256 entries, 2–4 ways), (b) the conditional predictor lookup is single-cycle (gshare, bimodal; TAGE may require 2 cycles for large tag tables), and (c) `requiresBTBHit=false` (eliminating the BTB→RAS/indirect serial dependency). When any of these conditions is not met, the response is registered and available in cycle N+1.
- **Pipelined implementation:** If sub-predictor lookups cannot close in one cycle, the response is registered (available in cycle N+1). The FTQ absorbs this latency — BAC generates a fetch target one cycle later, but the pipeline throughput is unaffected because the FTQ decouples prediction from fetch.
- Per Section 4 of the parent spec: "BAC↔BPredUnit | prediction request/response | **Combinational** (same-cycle request, registered for multi-cycle BPU)".

> **Decoupled vs. coupled mode latency absorption:** The FTQ absorbs multi-cycle BPU latency in **decoupled mode** only. In decoupled mode, BAC generates a fetch target one cycle later but the pipeline throughput is unaffected because the FTQ decouples prediction from fetch. In **coupled mode**, `updatePC()` calls `bpu->predict()` on Fetch's combinational critical path — a multi-cycle BPU directly stalls Fetch and cannot be hidden behind the FTQ. A hardware implementation using coupled mode must ensure the BPU closes timing in a single cycle; multi-cycle BPU configurations require the decoupled frontend.

**2-cycle BPU pipeline diagram** (e.g., large TAGE predictor or `requiresBTBHit=true` with pipelined BTB):

```
Cycle N:     BAC asserts bpu_predict_req_valid, bpu_predict_pc
             ↓
Cycle N:     BPredUnit Phase 1:
               BTB lookup:
                 Phase 1 — Index compute + set select
                 Phase 2 — Tag compare → hit/miss result
               cPred->lookup() phase 1 (e.g., TAGE base table + tagged table index)
             ↓ registered
Cycle N+1:   BPredUnit Phase 2:
               BTB lookup:
                 Phase 3 — Data read from hit way → target PC + BranchType
               RAS push/pop (gated by BTB hit when requiresBTBHit=true)
               iPred->lookup() (gated by BTB hit when requiresBTBHit=true)
               cPred->lookup() phase 2 (e.g., TAGE provider selection + prediction)
               Target mux + direction mux
             ↓
Cycle N+1:   bpu_predict_resp_valid, bpu_predict_taken, bpu_predict_target
             visible to BAC / FTQ
```

In the 2-cycle case, the FTQ absorbs the one-cycle prediction latency. BAC can issue a new prediction request in cycle N+1 (if `bpu_predict_req_ready` is asserted), enabling a new prediction every cycle once the pipeline is full.

### 4.2 Update Path (Non-Critical)

The `update()` / `commitBranch()` path operates at commit bandwidth and is fully off the critical path. It can be registered without performance impact:

```
Cycle M:     Commit asserts bpu_update_valid, bpu_update_done_seqnum, bpu_update_tid
             ↓ registered (1+ cycles)
Cycle M+K:   BPredUnit walks predHist, trains cPred, iPred, RAS, BTB
```

The update latency `K` is implementation-defined. Multiple outstanding updates may be pipelined if the sub-predictors support it.

**Per-entry `commitBranch()` operation ordering and timing** ([bpred_unit.cc:356-398](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L356-L398)):

```
For each committed entry (seqNum <= done_sn), walked back-to-front:
  Step 1: Statistics update (combinational)
          - committed count, mispredict count, BTB-miss vs predictor attribution
  Step 2: cPred->update(pc, actuallyTaken, bpHistory, squash=false)
          - Trains conditional predictor counter tables with ground truth
          - Consumes and deletes the bpHistory checkpoint
          - Latency: 1 cycle (SRAM write to counter table)
  Step 3: iPred->commit(seqNum, indirectHistory)
          - Commits indirect predictor speculative state
          - Releases the indirectHistory checkpoint
          - Latency: 1 cycle (SRAM write + checkpoint release)
  Step 4: ras->commit(mispredict, type, rasHistory)
          - Commits RAS state (handles mispredict case)
          - Releases the rasHistory checkpoint
          - Latency: 1 cycle (register update + checkpoint release)
  Step 5: updateBTB() (if actuallyTaken && !updateBTBAtSquash)
          - Installs/updates branch target in BTB
          - Latency: 1 cycle (BTB SRAM write)
```

Steps 2–5 may be parallelized in hardware since they write to independent SRAM structures. The total per-entry latency is 1 cycle (parallel) or 4 cycles (sequential). The total update latency for N committed entries is N cycles (parallel sub-predictors) or 4N cycles (sequential sub-predictors). A hardware implementation should pipeline the per-entry walk: start step 1 of entry N+1 in the same cycle as step 2 of entry N.

### 4.3 Squash Path (Non-Critical)

Squash signals travel on the backward control bus, which is combinational in the parent spec. However, the BPU's internal squash processing (walking the history deque, reverting sub-predictor state) is multi-cycle and does not need to complete in the same cycle as the squash signal assertion. BAC begins processing the squash in the same cycle the signal arrives and redirects the frontend; the BPU's internal cleanup proceeds in parallel. The total redirect latency from BAC's perspective is 2+ cycles: 1 cycle for the `Squashing` → `Running` state transition plus 1 cycle for the `bac_to_ftq` pipeline register, before Fetch sees the redirect.

```
Cycle S:     bpu_squash_valid, bpu_squash_type, bpu_squash_seqnum asserted
             (if bpu_squash_type=1: bpu_squash_target, bpu_squash_taken also valid)
             ↓ BAC begins processing squash; redirects frontend in S+1..S+2
Cycle S+1..S+K: BPredUnit walks predHist, calls squashHistory() per entry
                 (if corrective: also corrects cPred, iPred, RAS for the mispredicted branch)
```

### 4.4 Checkpoint Restore Latency

Each sub-predictor checkpoint restore is a single-cycle operation (register-file read from the checkpoint SRAM). However, squash processing involves walking multiple history entries, so the total restore latency depends on the number of entries squashed:

| Operation | Per-Entry Latency | Total Latency (N entries squashed) | Notes |
|-----------|-------------------|-------------------------------------|-------|
| `cPred->squash(condHistIdx)` | 1 cycle | N cycles (sequential) or 1 cycle (parallel) | Restores GHR/local history from checkpoint SRAM. Sequential walk processes one entry per cycle; parallel implementation restores all entries simultaneously by snapping the tail pointer back to the squash anchor. |
| `iPred->squash(indHistIdx)` | 1 cycle | N cycles (sequential) or 1 cycle (parallel) | Restores indirect predictor history state. Same sequential/parallel trade-off as cPred. |
| `ras->squash(rasHistIdx)` | 1 cycle | N cycles (sequential) or 1 cycle (parallel) | Restores RAS stack pointer from checkpoint. |
| Corrective squash (single entry) | 1–2 cycles | 1–2 cycles additional | After younger entries are removed, the mispredicted branch itself requires cPred update + iPred update + RAS correction. These may be parallelized. |

**Parallel restore optimization:** Since the circular buffer checkpoint SRAM supports index-based rollback (Section 5.2.4), the BPU can restore all sub-predictor state in a single cycle by snapping each sub-predictor's tail pointer back to the checkpoint index of the squash anchor entry. This avoids per-entry sequential processing entirely. The trade-off is that the parallel comparator array for seqNum matching (N × SeqNumWidth comparators) adds area proportional to `MaxBPUHistoryDepth`.

**Hardware cost of seqNum-based matching:** The squash/update operations require locating a history entry by seqNum. With a circular buffer of depth `MaxBPUHistoryDepth = N`, this requires N parallel comparators each comparing `SeqNumWidth` bits. For typical values (N=64, SeqNumWidth=64 bits), this is 64 × 64 = 4096 bits of comparison logic — feasible for a single-cycle match but non-trivial in area. An alternative is a sequential scan (1 entry/cycle, up to N cycles), which trades latency for area.

### 4.5 Speculative History Update Timing

The `speculativeHistUpdate` parameter controls when the conditional predictor's history registers are updated. For rationale on why this parameter gates only the conditional predictor (not RAS or indirect predictor), see Section 2.12.

- **`speculativeHistUpdate = true` (default):** Conditional predictor history registers are updated speculatively in `predict()` via `cPred->updateHistories()`. The speculative update occurs in the same cycle as the prediction (on the critical path for history-dependent predictors), but since it writes to a register rather than an SRAM, it typically does not add latency. On squash, `cPred->squash()` must restore the history to the checkpoint.
- **`speculativeHistUpdate = false`:** Conditional predictor history registers are only updated at commit time in `commitBranch()` via `cPred->update()`. No speculative history rollback is needed on squash, but prediction accuracy for in-flight branches is reduced.
- **RAS and indirect predictor:** Always updated speculatively regardless of `speculativeHistUpdate` (see Section 2.12 for rationale). Their checkpoints (`rasHistory`, `indirectHistory`) enable squash recovery.

---

## 5. Data Structures

### 5.1 Per-Thread History Deque

```
predHist : vector<deque<PredictorHistory*>> [numThreads]
```

- Indexed by `tid`.
- **Front** = newest (most recently predicted). **Back** = oldest.
- `push_front()` on predict/insert.
- `pop_front()` on squash (removes youngest entries).
- `pop_back()` on commit (removes oldest entries).
- Unbounded in gem5; a hardware implementation must define a maximum depth (see Section 6).

### 5.2 History Anchor/Index

Per Section 5.3 of the parent spec, this spec adopts **Option 1: Anchor/index** for history encoding. The FTQ entry (`ftq_bpred_hist`) carries only a `HistPtrWidth`-bit index into the BPU's internal history checkpoint SRAM. On squash, the BPU rewinds to the anchor point.

**`HistPtrWidth`** = `log2(MaxBPUHistoryDepth + 1)` bits, where `MaxBPUHistoryDepth` is the maximum number of in-flight predictor history entries per thread.

The anchor points to a position in the history checkpoint SRAM. The BPU must support checkpoint/restore of its internal conditional predictor history (global history register, local history table, etc.), indirect predictor history, and RAS state at these anchor points.

#### 5.2.1 Circular Buffer Checkpoint SRAM Organization

In gem5, speculative history state is managed via heap-allocated `void*` pointers (`bpHistory`, `indirectHistory`, `rasHistory`) that are created by sub-predictor `lookup()` methods, stored in `PredictorHistory` objects, and deleted by `squash()` or `update()`. This pointer-based model relies on dynamic memory allocation and deallocation, which is infeasible in hardware.

The hardware implementation replaces this with a **fixed-depth circular buffer** checkpoint SRAM per sub-predictor. Each checkpoint SRAM is organized as follows:

```
Checkpoint SRAM (per sub-predictor, per thread):
  ┌─────────────────────────────────────────────────────────────┐
  │ Entry 0 │ Entry 1 │ Entry 2 │ ... │ Entry N-1 │
  └─────────────────────────────────────────────────────────────┘
       ↑                            ↑
    head_ptr                     tail_ptr
   (oldest,                      (newest,
    commit end)                   predict end)
```

**Circular buffer parameters:**

| Parameter | Description | Typical Value |
|-----------|-------------|---------------|
| `N` | Number of checkpoint entries: `MaxBPUHistoryDepth` | 32–128 |
| `HistPtrWidth` | Bit width of checkpoint index: `log2(N + 1)` | 6–8 bits |
| `head_ptr` | Points to the oldest committed checkpoint; advanced by commit | `log2(N)` bits + wrap bit |
| `tail_ptr` | Points to where the next new checkpoint will be allocated; advanced by predict/insert | `log2(N)` bits + wrap bit |
| `count` | Number of live entries: `(tail_ptr - head_ptr) mod N` | `log2(N+1)` bits |

**Pointer width convention:** The `head_ptr` and `tail_ptr` are specified as `log2(N) + wrap bit` to support the wrap-bit method of full/empty detection (where the MSB toggles on each full traversal). However, since this spec recommends the `count` register approach for full/empty detection (`count == 0` → empty, `count == N` → full), the wrap bit on each pointer is **not needed** — the `count` register alone determines full/empty status. When using the `count` register approach, the pointers need only `log2(N)` bits each (no wrap bit), and the `count` register provides `log2(N+1)` bits. If the wrap-bit approach is used instead (no `count` register), the convention is: the MSB of each pointer toggles on each full traversal of the buffer, and full/empty is determined by comparing the wrap bits and the lower bits of the two pointers.

**Minimum depth constraint:** `MaxBPUHistoryDepth` must be at least `FTQSize + commitWidth × commitLatency` to guarantee that the history buffer never overflows under steady-state operation. This accounts for the maximum number of in-flight branches: those buffered in the FTQ (up to `FTQSize` entries) plus those in the commit pipeline (up to `commitWidth × commitLatency` entries between resolution and retirement). If the buffer is smaller, a predict() call may encounter a full buffer and must stall the prediction pipeline until commit frees entries. The stall propagates back to BAC's `generateFetchTargets()`, reducing fetch throughput.

**Overflow handling:** When `count == N` (buffer full), the predict path must stall — no new history entries can be allocated until commit frees the oldest entries. This is a structural hazard that back-pressures the BAC prediction pipeline. A hardware implementation may choose one of two strategies:
1. **Stall-on-full (recommended):** Block prediction requests until commit frees entries. Simple and preserves correctness. The stall signal (`bpu_hist_full`) must be routed from BPU to BAC to gate `bpu_predict_req_valid`.
2. **Overwrite-oldest:** Overwrite the oldest uncommitted entry, accepting that its checkpoint state is lost. This avoids stalls but creates a correctness risk: if the overwritten branch is later squashed, its checkpoint cannot be restored, and the predictor may remain in a corrupted state until the next full commit drain. This strategy is **not recommended** for general use.

**Full/empty detection** uses either a wrap bit on each pointer or a dedicated count register. The count register approach is recommended: `count == 0` → empty, `count == N` → full.

**Multi-threaded SRAM sharing:** When `numThreads > 1`, the per-thread history circular buffers may be implemented as either (1) **static partitioning** — each thread gets `N/numThreads` dedicated entries in a shared SRAM, with per-thread head/tail pointers, or (2) **dynamic sharing** — a single circular buffer shared across all threads with thread-ID tags on each entry. Static partitioning guarantees per-thread capacity but wastes entries when one thread is idle. Dynamic sharing maximizes utilization but requires thread-ID comparison during squash/update walks. The recommended approach is static partitioning for simplicity and deterministic per-thread capacity guarantees. **Partition sizing formula (static partitioning):** `entries_per_thread = ⌈MaxBPUHistoryDepth / numThreads⌉`. The total SRAM depth is `entries_per_thread × numThreads` (which may be slightly larger than `MaxBPUHistoryDepth` due to rounding). Each thread's head/tail pointers and count register operate independently within its partition. The `HistPtrWidth` is computed from the total SRAM depth: `HistPtrWidth = log2(entries_per_thread × numThreads + 1)`.

#### 5.2.2 Checkpoint Allocation and Deallocation

**Allocation (on predict):** When `predict()` creates a new `PredictorHistory`:
1. The sub-predictors (`cPred->lookup()`, `iPred->lookup()`, `ras->push()/pop()`) create checkpoint entries at the current `tail_ptr` positions in their respective SRAMs.
2. Each sub-predictor returns the checkpoint index to the BPU.
3. The BPU writes the indices into the history entry's `condHistIdx`, `indHistIdx`, `rasHistIdx` fields.
4. All tail pointers are incremented (mod N).
5. The `PredictorHistory` entry itself is allocated in the per-thread circular buffer at `hist_tail_ptr`, and `hist_tail_ptr` is incremented.

**Deallocation (on commit):** When `update(done_sn, tid)` commits entries:
1. Walk the history circular buffer from `hist_head_ptr` forward.
2. For each committed entry with `seqNum <= done_sn`, read its checkpoint indices.
3. Forward the checkpoint indices to sub-predictors (`cPred->update()`, `iPred->commit()`, `ras->commit()`) for training.
4. Sub-predictors release their checkpoint entries (advance their `head_ptr`).
5. Advance `hist_head_ptr`.

**Deallocation (on squash):** When `squash(sn, tid)` rolls back entries:
1. Walk the history circular buffer from `hist_tail_ptr - 1` backward.
2. For each squashed entry with `seqNum > sn`, read its checkpoint indices.
3. Forward the checkpoint indices to sub-predictors (`cPred->squash()`, `iPred->squash()`, `ras->squash()`) to restore history state.
4. Sub-predictors release their checkpoint entries (decrement their `tail_ptr`).
5. Decrement `hist_tail_ptr`.

#### 5.2.3 Atomicity Constraints

The checkpoint operation must be **atomic** with respect to the sub-predictor history state. Specifically, at the moment a checkpoint is taken, the following state must be captured atomically:

| Sub-Predictor | State to Capture | Storage per Checkpoint |
|---------------|-----------------|----------------------|
| Conditional (`cPred`) | Global history register (GHR), local history table indices, path history register, tagged-table indices | `CondHistCheckpointWidth` bits (see Section 6) |
| Indirect (`iPred`) | Indirect history table entry state, path/correlation register | Table index width + correlation register (typically 32–64 bits) |
| RAS | Stack pointer and top-of-stack snapshot (for squash recovery) | `log2(RASDepth)` bits for stack pointer + optional TOS snapshot |

**Atomicity requirement:** All three sub-predictor checkpoints (condHistIdx, indHistIdx, rasHistIdx) must be captured in the same cycle. This is feasible because each sub-predictor's checkpoint is an independent write to its own SRAM. The checkpoint SRAMs operate as independent register files with parallel write ports. Note: the checkpoint captures only the **derived** state (history registers, table indices), not the full counter table. Counter tables are updated only at commit via `cPred->update()`; they do not require checkpoint/restore.

**Circular buffer SRAM port requirements:** The per-thread history circular buffer must support concurrent access from three operations that may overlap in hardware: (1) **predict** writes a new entry at `hist_tail_ptr` (1 write port), (2) **commit** reads and deallocates entries from `hist_head_ptr` (1 read + 1 write port for pointer update), and (3) **squash** reads entries from `hist_tail_ptr - 1` backward (1 read port). In the C++ code, these operations are sequential within a single thread ([bpred_unit.cc](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc)), but in hardware they may arrive in the same cycle from different pipeline stages. A minimum of **2 read ports + 1 write port** (or 1 read-write port + 1 read port) is recommended for the history circular buffer SRAM to support simultaneous predict (write) and commit (read) operations. Squash and commit do not overlap for the same thread (squash removes entries from the front, commit from the back), so they can share a read port. Alternatively, a single-ported SRAM can be used with arbitration, accepting that one operation per cycle is deferred when contention occurs — this is acceptable since predict is the only critical-path operation. **Arbitration priority:** When predict and commit contend for the same SRAM port, predict (critical path) takes priority over commit (non-critical path).

**Arbitration protocol (single-ported SRAM):** When using a single-ported SRAM with arbitration, the following cycle-by-cycle protocol applies:

| Cycle | Predict Request | Commit Request | Winner | Action |
|-------|----------------|----------------|--------|--------|
| N | Valid | Valid | Predict | Predict writes at `tail_ptr`; commit deferred to cycle N+1 |
| N | Valid | Not valid | Predict | Predict writes at `tail_ptr` |
| N | Not valid | Valid | Commit | Commit reads from `head_ptr` |
| N | Not valid | Not valid | Neither | SRAM idle |

When commit is deferred, the committed entry's checkpoint indices are buffered in a single-entry commit buffer register. On the next cycle, the buffered commit proceeds if predict does not contend. If predict contends again, the commit buffer holds the deferred entry (only one entry can be buffered; if a second commit arrives while the buffer is occupied, the commit pipeline must stall until the buffer drains). This one-entry buffering is sufficient because commit processes entries sequentially from the back of the queue, and the commit bandwidth is typically much lower than the prediction bandwidth.

#### 5.2.4 Rollback Mechanism (Squash Without Pointer Traversal)

In gem5, squash walks the `predHist` deque using pointer comparison (`hist->seqNum > squashed_sn`). In hardware, the circular buffer replaces pointer traversal with **index arithmetic**:

1. **Locate the squash anchor:** The `bpu_squash_seqnum` signal provides the sequence number of the squashing instruction. The BPU's history circular buffer is searched from `hist_tail_ptr - 1` backward to find the entry with matching seqNum. This is a **linear scan** of at most `MaxBPUHistoryDepth` entries, which is bounded and can be done in one cycle (parallel compare of all entries in the circular buffer) or pipelined over multiple cycles.

2. **Squash younger entries:** All entries between the matched entry and `hist_tail_ptr - 1` (i.e., entries with `seqNum > squashed_sn`) are squashed. For each:
   - Read `condHistIdx`, `indHistIdx`, `rasHistIdx`.
   - Call sub-predictor squash with these indices.
   - The sub-predictors restore their internal history state to the checkpoint and advance their internal tail pointers.

3. **Correct the squashed branch (corrective squash only):** The matched entry's state is corrected:
   - Conditional predictor: `cPred->update(tid, pc, actually_taken, condHistIdx, squash=true)` — restores from checkpoint and replays correct direction.
   - Indirect predictor: `iPred->update(tid, sn, pc, squash=true, actually_taken, corr_target, type, indHistIdx)`.
   - RAS: push (if call, actually taken, no RAS checkpoint), pop (if return, actually taken, no RAS checkpoint), or squash (if not taken, RAS checkpoint exists).

4. **Update pointers:** `hist_tail_ptr` is moved back to the matched entry's position, effectively freeing all squashed entries.

**Key property:** The rollback does not require pointer-based linked-list traversal. All entries live in a flat circular buffer; index arithmetic replaces pointer dereferencing. The linear scan for seqNum matching can be done with a parallel comparator array (N comparators for N entries) in a single cycle, or pipelined if timing requires.

#### 5.2.5 Per-Sub-Predictor Checkpoint/Restore Operations

The following table summarizes which sub-predictor operations are checkpointed (saved at predict, restored at squash) vs. trained (updated at commit):

| Operation | Conditional (cPred) | Indirect (iPred) | RAS |
|-----------|-------------------|-------------------|-----|
| **Checkpoint (at predict)** | `cPred->lookup()`, `updateHistories()` → saves GHR, local history index | `iPred->lookup()` → saves history table state | `ras->push()` / `ras->pop()` → saves stack pointer |
| **Restore (at squash)** | `cPred->squash(condHistIdx)` → restores GHR, local history; **deletes** checkpoint | `iPred->squash(indHistIdx)` → restores history state; **releases** checkpoint | `ras->squash(rasHistIdx)` → restores stack pointer; **releases** checkpoint |
| **Train (at commit)** | `cPred->update(pc, actuallyTaken, condHistIdx, squash=false)` → updates counter tables, consumes checkpoint | `iPred->commit(indHistIdx)` → finalizes speculative state, releases checkpoint | `ras->commit(mispredict, type, rasHistIdx)` → finalizes RAS state, releases checkpoint |
| **Correct (at corrective squash)** | `cPred->update(pc, actuallyTaken, condHistIdx, squash=true)` → restores history, replays correct direction, updates counter tables | `iPred->update(sn, pc, squash=true, actuallyTaken, target, type, indHistIdx)` → restores history, replays correct target | RAS push/pop/squash reconciliation based on `actuallyTaken` and whether `rasHistIdx` was null at predict time |

### 5.3 Sub-Predictor History Pointers

Each `PredictorHistory` holds three opaque pointers (`void*` in gem5):

| Pointer | Sub-Predictor | Content | Checkpoint Operations |
|---------|---------------|---------|----------------------|
| `bpHistory` | `cPred` (Conditional) | Checkpoint of global/local history registers, table indices | `cPred->lookup()` creates; `cPred->squash()` restores and deletes; `cPred->update()` consumes at commit |
| `indirectHistory` | `iPred` (Indirect) | Checkpoint of indirect predictor history table state | `iPred->lookup()` creates; `iPred->squash()` restores; `iPred->commit()` finalizes |
| `rasHistory` | `ras` (RAS) | RAS checkpoint (stack pointer, top-of-stack snapshot) | `ras->push()/pop()` creates; `ras->squash()` restores; `ras->commit()` finalizes |

In hardware, these pointers become indices into per-sub-predictor checkpoint SRAMs. Each sub-predictor manages its own checkpoint/restore mechanism.

---

## 6. Design Parameters

| Parameter | gem5 Name | Type | Description |
|-----------|-----------|------|-------------|
| `numThreads` | `params.numThreads` | `unsigned` | Number of hardware threads. Each thread maintains a separate `predHist` deque and separate predictor state. |
| `requiresBTBHit` | `params.requiresBTBHit` | `bool` | If `true`, branches are invisible without a BTB hit. RAS and indirect predictor only activate on BTB hit. Set `true` for high-performance decoupled frontends, `false` for low-end CPUs with predecoding. |
| `updateBTBAtSquash` | `params.updateBTBAtSquash` | `bool` | If `true`, BTB is updated at squash time instead of commit. Enables earlier training but risks BTB pollution from wrong-path branches. |
| `instShiftAmt` | `params.instShiftAmt` | `unsigned` | Number of bits to shift instruction addresses for predictor indexing. For fixed-width ISAs (Arm, RISC-V), set to `log2(instruction_width_in_bytes)` (e.g., 2 for 4-byte instructions) since the low bits are always zero. For variable-length ISAs (x86), set to 0. This parameter is propagated to all sub-predictors. **Note:** The BPredUnit itself does not apply any shift to PC addresses before calling sub-predictors — it passes raw PC values to `btb->lookup()`, `cPred->lookup()`, `iPred->lookup()`, and `ras->push()/pop()`. The shift is applied internally by each sub-predictor when computing SRAM indices. For a hardware implementer, this means the shift logic belongs in the sub-predictor interfaces, not in the BPredUnit orchestration layer. |
| `speculativeHistUpdate` | `params.speculativeHistUpdate` | `bool` | If `true` (default), conditional predictor history registers are updated speculatively at prediction time. If `false`, history is only updated at commit. Affects prediction accuracy vs. squash complexity trade-off. Propagated to `ConditionalPredictor` and `TAGE` sub-predictors. |
| `takenOnlyHistory` | `params.takenOnlyHistory` | `bool` | If `true`, the global history register is built only from taken branches (2-bit counters) instead of direction history from all branches. Widely implemented in modern server CPUs. Propagated to `TAGE` sub-predictors. |
| `MaxBPUHistoryDepth` | (implicit) | `unsigned` | Maximum number of in-flight predictor history entries per thread. Determines `HistPtrWidth = log2(MaxBPUHistoryDepth + 1)`. Bounds the history checkpoint SRAM depth. In gem5 the deque is unbounded; a hardware implementation must define this. **Minimum value:** `FTQSize + commitWidth × commitLatency` (see Section 5.2.1). **Example:** For `FTQSize=32`, `commitWidth=8`, `commitLatency=5`: `MaxBPUHistoryDepth ≥ 32 + 8×5 = 72`; rounding up to a power-of-2 convenience boundary gives 128, yielding `HistPtrWidth = log2(129) = 8 bits`. **Width equivalence:** `HistPtrWidth = BPUHistIdxWidth = log2(MaxBPUHistoryDepth + 1) ≤ HistWidth`, where `HistWidth` is the generic top-level spec term and `HistPtrWidth`/`BPUHistIdxWidth` are the concrete widths under the anchor/index encoding (see Section 3.1.2 note). |
| `btb` | `params.btb` | `BranchTargetBuffer*` | BTB sub-predictor instance. The BTB is a set-associative SRAM structure ([simple_btb.hh:79](file:///home/cp/gem5/src/cpu/pred/simple_btb.hh#L79)) implemented via `AssociativeCache<BTBEntry>`. Its organization is parameterized as follows: **`numEntries`** (total entries, default 4096), **`associativity`** (ways per set, default 1 = direct-mapped; configurable to N-way set-associative), **`tagBits`** (tag width in bits, default 16), **`instShiftAmt`** (PC shift for index computation, inherited from parent), **`btbReplPolicy`** (replacement policy, default LRU), **`btbIndexingPolicy`** (indexing scheme, default `BTBSetAssociative`). A hardware implementation may choose between direct-mapped (lower area, faster lookup) and set-associative (lower conflict misses) organizations based on area/timing trade-offs. The BTB entry stores: tag, target PC, BranchType, and static instruction metadata. In C++, the metadata is a `StaticInstPtr` ([btb_entry.hh:233](file:///home/cp/gem5/src/cpu/pred/btb_entry.hh#L233)); in hardware, it is decomposed into explicit fields: **`is_call`** (1 bit, from `inst->isCall()`), **`is_return`** (1 bit, from `inst->isReturn()`), **`is_uncond`** (1 bit, from `!inst->isCondCtrl()`), **`is_indirect`** (1 bit, from `inst->isIndirectCtrl()`), and **`inst_size`** (`log2(MaxInstSize+1)` bits, from `inst->size()`). These flags are returned via the BTB lookup signal bundle (Section 3.2) and are needed for RAS operations (`is_call`, `is_return`), direction prediction (`is_uncond`), indirect predictor activation (`is_indirect`), and corrective squash return address computation (`inst_size`). **HW optimization for fixed-width ISAs:** For fixed-width ISAs (Arm, RISC-V) where the instruction size is a compile-time constant, the `inst_size` field may be omitted from the BTB entry and the `bpu_btb_lookup_inst_size` signal may be tied to the constant value, saving `log2(MaxInstSize+1)` bits per BTB entry. |
| `ras` | `params.ras` | `ReturnAddrStack*` | RAS sub-predictor instance. Stack depth (typically 16–32 entries) is configured separately. **Optional sub-predictor:** May be `nullptr` if return address prediction is not supported. When absent, the C++ code gates all `ras` calls with `if (ras)` checks ([bpred_unit.cc:211](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L211), [bpred_unit.cc:389](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L389), [bpred_unit.cc:437](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L437), [bpred_unit.cc:538](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L538)). In hardware, absence of the RAS eliminates the `rasHistIdx` field from PredictorHistory, the RAS checkpoint SRAM, and all RAS-related interface signals. |
| `conditionalBranchPred` | `params.conditionalBranchPred` | `ConditionalPredictor*` | Conditional predictor instance (e.g., TAGE, gshare, bimodal). |
| `indirectBranchPred` | `params.indirectBranchPred` | `IndirectPredictor*` | Indirect predictor instance. **Optional sub-predictor:** May be `nullptr` if indirect prediction is not supported. When absent, the C++ code gates all `iPred` calls with `if (iPred)` checks ([bpred_unit.cc:254](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L254), [bpred_unit.cc:384](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L384), [bpred_unit.cc:447](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L447), [bpred_unit.cc:531](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L531)). In hardware, absence of the indirect predictor eliminates the `indHistIdx` field from PredictorHistory, the indirect predictor checkpoint SRAM, and all `iPred`-related interface signals. The `bpu_btb_lookup_is_call`/`is_return` signals and RAS still function independently. |
| `CondHistCheckpointWidth` | (derived) | `unsigned` | Bit width of the conditional predictor checkpoint storage per history entry. Determined by the conditional predictor configuration. **Derivation formula:** `CondHistCheckpointWidth = GHR_width + local_history_index_width + path_history_width + Σ(tagged_table_index_widths)`, where: `GHR_width = log2(globalPredictorSize)` for gshare/TAGE, `local_history_index_width = log2(localHistoryTableSize)` for local predictors, `path_history_width` = path history register width, `tagged_table_index_widths = Σ(log2(numSets_i) + tagBits_i)` for TAGE-style tagged components. This parameter sizes the conditional predictor checkpoint SRAM and determines the per-entry storage cost in the circular buffer (Section 5.2.1). Typical values: gshare (GHR=20): ~20 bits; TAGE-8 (maxHist=400): ~500 bits; TAGE-SC-L (maxHist=1000): ~1200 bits; perceptron (maxHist=40): ~40 bits. **Worked example (TAGE-8 with `maxHist=400`, `numSets=256`, `tagBits=12`):** `GHR_width = 400`, `path_history_width = 32`, `Σ(tagged_table_index_widths) = 8 × (log2(256) + 12) = 8 × 20 = 160`. Total: `CondHistCheckpointWidth = 400 + 32 + 160 = 592 bits`. |

**Dead code note — `indirectMispredicted` statistic:** The C++ `BPredUnitStats` struct declares `statistics::Scalar indirectMispredicted` at [bpred_unit.hh:479](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L479), but this counter is **never incremented** anywhere in the BPU code. It is dead code in gem5 and must **not** be implemented as a hardware performance counter. The `bpu_perf_mispredicts` signal (Section 3.6) covers the general misprediction count; per-predictor-type misprediction attribution (direction vs. target vs. BTB-miss) is available via the `mispredictDueToPredictor` and `mispredictDueToBTBMiss` statistics ([bpred_unit.hh:455-456](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L455-L456)), which are incremented in `commitBranch()` ([bpred_unit.cc:363-367](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L363-L367)).

---

## 7. gem5 Deviations

A hardware implementation must deviate from the gem5 software model in the following ways:

### 7.1 Anchor/Index History Encoding (instead of pointer-based)

**gem5 approach:** `PredictorHistory` contains `void*` opaque pointers (`bpHistory`, `indirectHistory`, `rasHistory`) that point to dynamically allocated objects managed by each sub-predictor. The FTQ stores a `PredictorHistory*` raw pointer. History traversal uses pointer comparison.

**HW approach (this spec):** Per Section 5.3 of the parent spec, the FTQ entry carries only a `HistPtrWidth`-bit anchor/index. The BPU maintains a fixed-depth checkpoint SRAM. Each history entry is assigned a monotonically increasing (modular) index. Squash rewinds to the anchor; the BPU replays or restores from checkpoint. The `void*` pointers become checkpoint SRAM indices within each sub-predictor.

### 7.2 Fixed-Width History Encoding

**gem5 approach:** `PredictorHistory` is a variable-size struct containing a `StaticInstPtr` (shared pointer to an instruction object), a `unique_ptr<PCStateBase>`, and three `void*` pointers. The struct is heap-allocated and managed through C++ ownership semantics (delete in squash/commit, assert in destructor).

**HW approach:** Replace with a fixed-width record in a circular buffer SRAM. Each sub-predictor checkpoint index (`condHistIdx`, `indHistIdx`, `rasHistIdx`) points to a fixed-width entry in the corresponding sub-predictor checkpoint SRAM. The checkpoint SRAM entries store fixed-width snapshots of the sub-predictor's history state at the time of prediction:

| Sub-Predictor Checkpoint | Fixed-Width Content | Width (typical) |
|--------------------------|-------------------|-----------------|
| `condHistIdx` → cPred SRAM | GHR bits + local history table index + path history register + tagged-table indices | `CondHistCheckpointWidth` bits (see Section 6) |
| `indHistIdx` → iPred SRAM | Indirect path/correlation register + history table entry state | 32–64 bits |
| `rasHistIdx` → RAS SRAM | Stack pointer (TOS index) + optional TOS address snapshot | `log2(RASDepth)` + optional `AddrWidth` bits |

The fixed-width encoding ensures that each checkpoint SRAM entry has a uniform size, enabling O(1) index-based access without variable-length decoding. The total per-entry storage in the PredictorHistory circular buffer is the sum of all field widths below plus the three checkpoint indices:

| Field | Width | Notes |
|-------|-------|-------|
| `seqNum` | `SeqNumWidth` bits | Sequence number for matching |
| `tid` | `ThreadIdWidth` bits | Thread tag |
| `pc` | `AddrWidth` bits | Branch PC |
| `type` | 3 bits | BranchType enum (8 values) |
| `call` | 1 bit | Is call |
| `uncond` | 1 bit | Is unconditional |
| `predTaken` | 1 bit | Predicted direction |
| `actuallyTaken` | 1 bit | Actual direction |
| `condPred` | 1 bit | Raw conditional predictor output |
| `btbHit` | 1 bit | BTB hit |
| `targetProvider` | 2 bits | TargetProvider enum (4 values) |
| ~~`resteered`~~ | ~~Omitted~~ | ~~Dead code in C++ — never set to `true`. Omitted from HW implementation.~~ |
| `mispredict` | 1 bit | Was mispredicted |
| `target` | `AddrWidth` bits | Predicted target PC |
| `instSize` | `log2(MaxInstSize + 1)` bits | Instruction size in bytes, needed for return address computation (`pc + instSize`) during corrective squash (see Section 2.13). For fixed-width ISAs (Arm, RISC-V), this is a constant (e.g., 4) and may be omitted; for variable-length ISAs (x86), this field is required. Typical width: 3–8 bits. |
| `condHistIdx` | `log2(CondHistDepth)` bits | Conditional predictor checkpoint index |
| `indHistIdx` | `log2(IndHistDepth)` bits | Indirect predictor checkpoint index |
| `rasHistIdx` | `log2(RASHistDepth)` bits | RAS checkpoint index |

### 7.3 Dynamic Allocation Eliminated

**gem5 approach:** `PredictorHistory` objects are heap-allocated (`new`) and explicitly deleted (`delete`) in squash and commit paths. The `StaticInstPtr` is a reference-counted shared pointer.

**HW approach:** All history entries live in a fixed-size circular buffer SRAM. Allocation is a tail-pointer increment (equivalent to `push_front`); deallocation is a head-pointer increment (equivalent to `pop_back` on commit or `pop_front` on squash). The `StaticInstPtr` field is replaced by the `type`/`call`/`uncond` fields extracted at prediction time — the instruction object itself is not stored.

### 7.4 History Deque → Circular Buffer

**gem5 approach:** `std::deque<PredictorHistory*> predHist[tid]` — unbounded, dynamically-sized double-ended queue.

**HW approach:** Fixed-depth circular buffer per thread with `MaxBPUHistoryDepth` entries. Two pointers: `head` (oldest, commit side) and `tail` (newest, predict side). Full/empty detection via wrap bit or count register.

### 7.5 BTB Update Timing Policy

**gem5 approach:** Configurable via `updateBTBAtSquash` flag. When `false`, BTB is updated at commit time. When `true` (gem5 default per [BranchPredictor.py:228](file:///home/cp/gem5/src/cpu/pred/BranchPredictor.py#L228)), BTB is updated at squash time for earlier training.

**HW recommendation:** Default to commit-time BTB updates (`updateBTBAtSquash = false`) to avoid wrong-path BTB pollution. The squash-time option should only be used if BTB miss rate is a dominant performance limiter and the branch working set is small enough that occasional pollution is tolerable. Note that the gem5 default is `True`, which differs from this HW recommendation.

**Parameterization note:** The BTB update timing policy is a microarchitectural parameter (`updateBTBAtSquash`, Section 6) that must be explicitly configured at design time. The choice affects BTB write port scheduling: commit-time updates write the BTB from the commit side (non-critical path, may be registered), while squash-time updates write the BTB from the squash path (lower latency but requires BTB write port availability during squash processing). A hardware implementation must ensure the BTB write port arbitration logic accounts for the selected policy. When `updateBTBAtSquash = true`, the BTB write port must be accessible during the same cycle as squash processing; when `false`, BTB writes are deferred to the commit path and may be buffered.

**BTB write port conflict resolution (formal rule):** When `updateBTBAtSquash = true`, both the corrective squash path ([bpred_unit.cc:581](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L581)) and the commit path ([bpred_unit.cc:397](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L397)) can call `updateBTB()`. In the C++ code, these are sequential (single-threaded execution), so no conflict arises. In hardware, a corrective squash and a commit update may arrive in the same cycle, creating a BTB write port conflict. **Rule:** The corrective squash BTB write takes priority over the commit BTB write (it provides the most recent training data for the mispredicted branch); the commit BTB write must be buffered for the next cycle. When `updateBTBAtSquash = false`, this conflict cannot occur because only the commit path writes the BTB. This is another advantage of the recommended `updateBTBAtSquash = false` setting.

### 7.6 Sub-Predictor Decoupling

**gem5 approach:** Sub-predictors (`cPred`, `iPred`, `ras`, `btb`) are C++ objects accessed via virtual method calls. The BPredUnit orchestrates them in sequence within `predict()`.

**HW approach:** Sub-predictors are independent SRAM-based blocks with explicit signal interfaces (Section 3.8) and parallel lookup ports. The BPredUnit's role is reduced to: (1) orchestrating sub-predictor call ordering during prediction (Section 3.8.5), (2) arbitrating target-provider priority, (3) managing the history checkpoint buffer, and (4) routing update/squash signals to the correct sub-predictor. The prediction critical path is the union (not sum) of the sub-predictor lookup latencies, as all lookups happen in parallel.

### 7.7 Reset and Initialization

**gem5 approach:** The C++ `BPredUnit` relies on `SimObject` initialization — the constructor initializes `predHist` as an empty vector of deques, and sub-predictor state is initialized by their respective constructors. The `drainSanityCheck()` method ([bpred_unit.hh:86](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L86)) asserts that all `predHist` deques are empty after drain.

**HW approach:** On power-on reset, the BPU must initialize the following state:
1. **History circular buffer:** `head_ptr = 0`, `tail_ptr = 0`, `count = 0` for each thread. All entries marked invalid.
2. **Sub-predictor checkpoint SRAMs:** All entries marked invalid. Head/tail pointers zeroed.
3. **Sub-predictor internal state:** Counter tables (cPred) initialized to weakly-taken/not-taken (e.g., 2-bit saturating counters at `10` or `01`). RAS stack pointer zeroed. BTB entries marked invalid. Indirect predictor tables cleared.
4. **Performance counters:** Zeroed.

The BPU is ready to accept predictions immediately after reset — no warm-up sequence is required. Sub-predictor counters will train naturally as branches are predicted and committed.

**Power and clock gating:** When the BPU is in a low-power state (indicated by `bpu_drain_complete` asserted and no prediction requests in flight), the following clock-gating opportunities are available: (1) sub-predictor SRAMs (BTB, cPred counter tables, iPred target cache, RAS stack) can be clock-gated when no prediction, lookup, update, or squash operation is in flight; (2) the conditional predictor's counter tables can be power-gated during long idle periods (e.g., when a thread is halted), since they are only needed for prediction accuracy and will retrain naturally after power-up; (3) the history circular buffer SRAM can be clock-gated when `count == 0` for all threads. Clock gating should not be applied to the prediction request/response registers or the `bpu_hist_full`/`bpu_predict_req_ready` signals, as these must remain active to wake the BPU when a new prediction request arrives.

**Drain semantics:** The C++ `drainSanityCheck()` method ([bpred_unit.hh:86](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L86)) asserts that all `predHist` deques are empty after drain. However, it does **not** verify that sub-predictor checkpoint SRAMs are empty — a known C++ limitation where drain may leave sub-predictor speculative state in a checkpointed but not-yet-committed state. A hardware implementation must provide a **drain-complete indication** via the `bpu_drain_complete` signal (Section 3.7) that asserts only when all internal queues are empty: (1) the per-thread history circular buffer (`count == 0` for all threads), (2) all sub-predictor checkpoint SRAMs (`count == 0` for each), and (3) no in-flight prediction requests. This signal may be used by the pipeline controller to confirm that the BPU is fully drained before entering a low-power state or performing a context switch. The drain-complete signal is non-critical and may be registered.

---

## 8. PyMTL3 CL Implementation Design Choices

This section documents the design decisions made for the PyMTL3 cycle-level (CL) implementation of the BPredUnit. These choices constrain the parameter space described in Section 6 and guide the CL model structure.

### 8.1 Target Configuration

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| **ISA** | RISC-V 64-bit | Fixed 4-byte instructions; `instShiftAmt=2`; `instSize` is a compile-time constant (4) and may be omitted from `PredictorHistory` and BTB entries |
| **Frontend mode** | Decoupled | FTQ absorbs multi-cycle BPU latency; required for configurable pipeline depth |
| **BPU pipeline latency** | Configurable (1 or 2 cycles) | Single-cycle for simple cPred (gshare/bimodal); 2-cycle pipelined for TAGE. `bpu_predict_req_ready` signal included; tied to `1` for single-cycle configs |
| **Conditional predictor** | Parameterized (pluggable) | Abstract `ConditionalPredictorCL` interface; concrete implementations: `GshareCL`, `TAGECL`, `BimodalCL`. Selected at elaboration time via `construct(s, cpred_type=...)` parameter |
| **requiresBTBHit** | `true` | RAS and indirect predictor only activate on BTB hit; avoids wrong-path RAS pollution. Predecode-derived branch type not used |
| **updateBTBAtSquash** | `false` | Commit-time BTB updates; avoids wrong-path BTB pollution. Matches HW recommendation from Section 6 |
| **speculativeHistUpdate** | `true` | Conditional predictor history updated speculatively; checkpoint restore on squash. Default in gem5; better prediction accuracy |
| **MaxBPUHistoryDepth** | Auto-sized | Derived from `FTQSize + commitWidth × commitLatency` at elaboration time. `HistPtrWidth = log2(MaxBPUHistoryDepth + 1)` |

### 8.2 Sub-Predictor Selection

| Sub-Predictor | Included? | Configuration |
|---------------|-----------|---------------|
| **BTB** | Yes (required) | `numEntries=4096`, `associativity` parameterized (default 4-way), LRU replacement, `tagBits=16` |
| **RAS** | Yes | `depth=32` entries, full checkpoint (TOS index + address snapshot) |
| **Indirect Predictor** | Yes | Parameterized; may be `None` at elaboration time. When absent, indirect branches fall back to BTB |
| **Conditional Predictor** | Yes (required) | Pluggable: `gshare` (GHR=20), `TAGE-8` (maxHist=400), or `bimodal`. Checkpoint width varies: ~20 bits (gshare) to ~500 bits (TAGE-8) |

### 8.3 SRAM and Checkpoint Implementation

| Design Choice | Selection | Rationale |
|---------------|-----------|-----------|
| **Multi-threaded SRAM sharing** | Dynamic sharing | Single circular buffer with thread-ID tags per entry. Maximizes utilization across threads. Thread-ID comparison during squash/update walks |
| **Squash checkpoint restore** | Parallel (1-cycle) | Snap tail pointer to checkpoint index using N parallel `SeqNumWidth`-bit comparators. Area cost: ~4096 bits for N=64, SeqNumWidth=64. Acceptable for CL model |
| **RAS checkpoint content** | Full (TOS index + address snapshot) | Avoids SRAM read on restore; faster squash path. Cost: `log2(RASDepth) + 2 + AddrWidth` bits per checkpoint |
| **History buffer overflow** | Stall-on-full | Block prediction requests via `bpu_hist_full` until commit frees entries. Preserves correctness |
| **seqNum matching** | Parallel comparator array | All entries compared simultaneously; single-cycle match. Sequential scan alternative available for area-constrained implementations |

### 8.4 Signal Simplifications for Decoupled Mode

Since the implementation uses decoupled mode with `requiresBTBHit=true`, the following signals may be omitted or simplified:

| Signal | Status | Rationale |
|--------|--------|-----------|
| `bpu_predict_is_branch` | **Omit** | Redundant in decoupled mode; BAC already knows BTB hit status from standalone BTB lookup |
| `bpu_predict_resp_branch_type` | **Omit** | Redundant in decoupled mode; BAC has BTB-provided type from standalone lookup |
| `bpu_predict_req_branch_type` | **Omit** | Not needed when `requiresBTBHit=true`; branch type always derived from BTB |
| `bpu_predict_req_ready` | **Include** | Needed for 2-cycle pipelined configuration; tied to `1` for single-cycle |
| `bpu_squash_from_commit` | **Omit** | Statistics-only signal; no functional effect. Per-source squash stats tracked externally by BAC |
| `instSize` field in PredictorHistory | **Omit** | Compile-time constant (4) for RISC-V; replaced by `pc + 4` in return address computation |

### 8.5 CL Model Structure

```
BPredUnitCL
├── construct(s, cpred_type="gshare", num_threads=1, ftq_size=32,
│              commit_width=8, commit_latency=5, btb_entries=4096,
│              btb_ways=4, ras_depth=32, ipred_type=None,
│              bpu_latency=1)
├── CalleeIfcCL: predict(tid, pc, seqnum) -> (taken, target, hist_ptr)
├── CalleeIfcCL: update(done_seqnum, tid)
├── CalleeIfcCL: squash_simple(seqnum, tid)
├── CalleeIfcCL: squash_corrective(seqnum, tid, target, taken)
├── CalleeIfcCL: branchPlaceholder(tid, pc) -> hist_ptr
├── CalleeIfcCL: drainComplete() -> bool
├── Sub-components:
│   ├── BTBCL(num_entries, ways, tag_bits)
│   ├── ConditionalPredictorCL (pluggable)
│   │   ├── GshareCL(ghr_width)
│   │   ├── TAGECL(num_tables, max_hist)
│   │   └── BimodalCL(num_entries)
│   ├── RASCL(depth, checkpoint_with_addr=True)
│   └── IndirectPredictorCL (optional, pluggable)
├── Internal state:
│   ├── predHist: circular buffer [MaxBPUHistoryDepth] of PredictorHistory
│   │   (thread_id tag per entry for dynamic sharing)
│   ├── hist_head/tail pointers [numThreads]
│   └── Parallel seqNum comparator array
└── @update_once: interface method dispatch
    @update_ff: state updates (predHist, sub-predictor checkpoints)
```

### 8.6 Key CL Modeling Rules

1. **Interface methods** use `@update_once` (instant response to caller)
2. **State updates** (predHist buffer, sub-predictor SRAMs) use `@update_ff` (next-cycle visible)
3. **Python objects** (predHist deque) use `=` assignment in `@update_ff`
4. **Bits signals** (hist_ptr, seqnum) use `mk_bits(n)` for parameterized widths
5. **Pluggable cPred**: `CalleeIfcCL` interface on BPredUnitCL; concrete cPred provides matching `CalleeIfcCL`
6. **No cross-level bridging needed**: All components are CL; use `//=` for interface connections

---

## 9. Review Issue Resolutions

This section documents each review issue, whether it was validated against the C++ source code, and what change was made to the spec.

### BPU-S1: bpu_predict_branch_type naming collision

**Issue:** Same signal name `bpu_predict_branch_type` used for both request (BAC→BPU) and response (BPU→BAC). Should use distinct names.

**Validation:** ✅ Validated. The C++ code does not have this issue because branch type is passed as a constructor parameter to `PredictorHistory` (request direction, derived from `getBranchType(inst)` at [branch_type.hh:56](file:///home/cp/gem5/src/cpu/pred/branch_type.hh#L56)) and stored as the `type` field (response direction). These are distinct C++ constructs. The spec's use of the same signal name for both directions is a hardware interface design error — in hardware, signal names must be unique within a bundle to avoid routing ambiguity.

**Change:** Renamed request signal to `bpu_predict_req_branch_type` (Section 3.1.1) and response signal to `bpu_predict_resp_branch_type` (Section 3.1.2). Updated all references throughout the spec (Sections 2.2, 3.2, 4.1).

### BPU-S2: speculativeHistUpdate gates only conditional predictor

**Issue:** `speculativeHistUpdate` gates only the conditional predictor's `updateHistories()`. RAS and indirect predictor are always updated speculatively. Spec should explicitly state rationale.

**Validation:** ✅ Validated. In [bpred_unit.cc:320-329](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L320-L329), `cPred->updateHistories()` is called unconditionally but the `speculativeHistUpdate` parameter is checked internally by the conditional predictor implementation. Meanwhile, `iPred->update()` (line 326-328) is called unconditionally with no gating, and RAS push/pop (lines 211-238) happens unconditionally within `predict()`. The `speculativeHistUpdate` parameter is propagated only to `ConditionalPredictor` and `TAGE` sub-predictors ([BranchPredictor.py:158-161](file:///home/cp/gem5/src/cpu/pred/BranchPredictor.py#L158-L161)), not to the RAS or indirect predictor.

**Change:** Added explicit rationale to three locations: (1) Section 2.3 pseudocode comment explaining why RAS and iPred are always speculative, (2) Section 2.12 speculative history management bullet point, (3) Section 4.5 speculative history update timing — added separate bullet points for RAS (always speculative) and indirect predictor (always speculative) with rationale.

### BPU-S3: predHist circular buffer checkpoint SRAM organization

**Issue:** Need buffer depth, head/tail pointer management, overflow handling. Depth must be at least FTQSize + commitWidth × commitLatency.

**Validation:** ✅ Validated. The spec's Section 5.2.1 already describes the circular buffer parameters (N, HistPtrWidth, head_ptr, tail_ptr, count) and full/empty detection. However, it lacked: (1) a minimum depth constraint, and (2) overflow handling strategy. The C++ code uses an unbounded `std::deque` ([bpred_unit.hh:429](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L429)), so there is no overflow in gem5 — a hardware implementation must define this. The minimum depth formula `FTQSize + commitWidth × commitLatency` is a standard hardware design constraint ensuring the buffer can hold all in-flight branches.

**Change:** Added minimum depth constraint (`FTQSize + commitWidth × commitLatency`) and overflow handling section (stall-on-full recommended, overwrite-oldest not recommended) to Section 5.2.1. Added `bpu_hist_full` back-pressure signal to Section 3.1.2. Added minimum value note to `MaxBPUHistoryDepth` parameter in Section 6.

### BPU-M1: instSize field not explained for variable-width ISAs

**Issue:** The `instSize` field description should explain its purpose for variable-width ISAs.

**Validation:** ✅ Partially validated. The spec already documented the field and its use in the `buildRetPC` size adjustment, but the explanation of *why* variable-width ISAs need it was implicit. The C++ code at [bpred_unit.cc:559](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L559) shows the override: `if (hist->inst->size()) { return_addr->set(hist->pc + hist->inst->size()); }` — this is needed because `buildRetPC` assumes a fixed instruction size, which is incorrect for x86.

**Change:** Enhanced the `instSize` field description in Section 2.2 with explicit variable-width ISA handling explanation: why `buildRetPC` fails for variable-length ISAs and how `inst->size()` corrects it, plus clarification that for fixed-width ISAs the field is a compile-time constant.

### BPU-M2: ftq_bpred_hist signal width vs checkpoint index width

**Issue:** `HistWidth` (top-level spec) vs `BPUHistIdxWidth` (BAC spec) should be explicitly equated.

**Validation:** ✅ Partially validated. The spec already has a detailed note in Section 3.1.2 explaining the relationship: `HistPtrWidth = BPUHistIdxWidth = log2(MaxBPUHistoryDepth + 1) ≤ HistWidth`. However, this equation was buried in a note and not present in the Design Parameters table.

**Change:** Added the explicit width equivalence equation to the `MaxBPUHistoryDepth` parameter in Section 6, making the relationship prominent and discoverable. The equation now appears in both Section 3.1.2 (signal-level detail) and Section 6 (parameter-level detail).

### BPU-M3: resteered field inconsistency with top-level spec

**Issue:** Top-level spec's PredictorHistory field table lists `resteered` but BPredUnit spec recommends omitting it.

**Validation:** ✅ Validated. The top-level spec (Section 3.1.1, line 490) lists `resteered` as a valid field. The C++ code at [bpred_unit.hh:343](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L343) declares `bool resteered` but it is initialized to `false` in the constructor (line 285) and never set to `true` anywhere in the codebase. The BPredUnit spec already recommends omitting it.

**Change:** Added a "Top-level spec inconsistency" note to the `resteered` field in Section 2.2, explicitly calling out the discrepancy and recommending the top-level spec be updated to remove or deprecate the field.

### BPU-M4: predict() algorithm pseudocode duplication

**Issue:** predict() pseudocode appears in Section 2.3 and is referenced by BAC spec. Should consolidate.

**Validation:** ✅ Validated. The BAC Block Spec (Section 2.4) contains a simplified `predict()` wrapper that delegates to `bpu->predict()`. The BPredUnit Block Spec (Section 2.3) contains the full algorithm. Having pseudocode in both places risks divergence.

**Change:** Added an "Authoritative source note" to Section 2.3 declaring it as the definitive specification of the prediction algorithm, and noting that the BAC spec's Section 2.4 should reference this section rather than duplicating it.

### Kimi-1: PredictorHistory needs concrete history encoding

**Issue:** PredictorHistory needs concrete history encoding (fixed-width history registers) for the checkpoint SRAM.

**Validation:** ✅ Validated. The spec's Section 7.2 defined fixed-width fields for the PredictorHistory circular buffer entry but did not specify the fixed-width content of each sub-predictor checkpoint SRAM entry. The C++ code uses `void*` opaque pointers ([bpred_unit.hh:357-361](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L357-L361)) which are infeasible in hardware.

**Change:** Added a sub-predictor checkpoint content table to Section 7.2, specifying the fixed-width content and typical width for each checkpoint SRAM: cPred (CondHistCheckpointWidth bits), iPred (32–64 bits), RAS (log2(RASDepth) + optional AddrWidth bits). Added explanation that the fixed-width encoding ensures uniform entry size for O(1) index-based access.

### Kimi-2: BTB organization should be parameterized

**Issue:** BTB organization should be parameterized (set-associative vs direct-mapped).

**Validation:** ✅ Validated. The C++ BTB implementation (`SimpleBTB` at [simple_btb.hh:56-80](file:///home/cp/gem5/src/cpu/pred/simple_btb.hh#L56-L80)) uses `AssociativeCache<BTBEntry>` with configurable associativity via `BTBSetAssociative` indexing policy ([BranchPredictor.py:101-119](file:///home/cp/gem5/src/cpu/pred/BranchPredictor.py#L101-L119)). The spec's `btb` parameter description was minimal ("Size, associativity, and replacement policy are configured separately").

**Change:** Expanded the `btb` parameter in Section 6 to document all BTB organization parameters: `numEntries`, `associativity`, `tagBits`, `instShiftAmt`, `btbReplPolicy`, `btbIndexingPolicy`. Noted the trade-off between direct-mapped (lower area, faster) and set-associative (lower conflict misses) organizations. Documented BTB entry content (tag, target PC, BranchType, instruction metadata).

### BPU-M5: instSize field not in C++ PredictorHistory

**Issue:** The spec adds an `instSize` field to the `PredictorHistory` struct that does not exist in the C++ code. This should be explicitly flagged as a hardware deviation.

**Validation:** ✅ Validated. The C++ `PredictorHistory` struct ([bpred_unit.hh:272-363](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L272-L363)) has no `instSize` field. The instruction size is accessed dynamically via `hist->inst->size()` through the `StaticInstPtr` stored in the `inst` field ([bpred_unit.cc:559](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L559)). Since hardware cannot store a full `StaticInstPtr`, the size must be extracted at prediction time and stored as a dedicated field. This is a necessary hardware deviation from the C++ model.

**Change:** Added a "Hardware deviation from C++" note to the `instSize` field in Section 2.2, explicitly stating that the field does not exist in the C++ struct and explaining why it is needed in hardware (cannot store `StaticInstPtr`, must extract `inst->size()` at prediction time).

### BPU-M6: push_front in predict() pseudocode applies only to coupled-mode

**Issue:** The `push_front` step in the predict pseudocode only applies to the coupled-mode overload of `predict()`, but the spec presents it as general behavior.

**Validation:** ✅ Validated. The C++ code has two overloads of `predict()`: (1) The public coupled-mode overload ([bpred_unit.cc:95-112](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L95-L112)) calls the internal overload and then pushes the history into `predHist[tid]` via `push_front` (line 106). (2) The private decoupled-mode overload ([bpred_unit.cc:120-332](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L120-L332)) returns the history via an output parameter without pushing it to `predHist`. The decoupled-mode caller (BAC) manages the history lifecycle separately via `insertPredictorHistory()` or `squashHistory()`. The spec's pseudocode presented `push_front` as part of the general algorithm without distinguishing the two modes.

**Change:** Added a NOTE comment to the `push_front` step in Section 2.3 pseudocode, explicitly stating that this step applies only to the coupled-mode overload and explaining the decoupled-mode behavior (history returned via output parameter, lifecycle managed by caller).

### BPU-M7: Missing BTB lookup signals — call/return flags and instruction size

**Issue:** The BTB lookup signal bundle (Section 3.2) does not include call/return flags or instruction size, which are derived from the `StaticInstPtr` returned by `BTBGetInst()` in C++.

**Validation:** ✅ Validated. The C++ `BTBGetInst()` method ([bpred_unit.hh:165-169](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L165-L169)) returns a `StaticInstPtr` from the BTB entry's `inst` field ([btb_entry.hh:233](file:///home/cp/gem5/src/cpu/pred/btb_entry.hh#L233)). Callers then invoke `inst->isCall()`, `inst->isReturn()`, and `inst->size()` on this pointer. In hardware, the `StaticInstPtr` cannot be stored; the BTB must store these as explicit flags. The existing signal bundle only included `bpu_btb_lookup_inst_type` (BranchTypeWidth), which encodes the branch type but does not provide the direct `isCall`/`isReturn`/`instSize` information needed for: (1) RAS push on call (`isCall`), (2) RAS pop on return (`isReturn`), (3) `buildRetPC` size adjustment during corrective squash (`instSize`). While `isCall` and `isReturn` can be derived from `BranchType` (`CallDirect`/`CallIndirect` → call; `Return` → return), explicit 1-bit flags are more hardware-efficient for the prediction logic's direct comparisons. `instSize` is not derivable from `BranchType` at all.

**Change:** Added three signals to the BTB lookup signal bundle (Section 3.2): `bpu_btb_lookup_is_call` (1 bit), `bpu_btb_lookup_is_return` (1 bit), and `bpu_btb_lookup_inst_size` (`log2(MaxInstSize+1)` bits). Added a "Call/return flags and instruction size" note to Section 3.2 explaining the C++ provenance (`BTBGetInst()->isCall()` etc.) and the hardware rationale. Updated the BTB entry content description in Section 6 (`btb` parameter) to document the explicit decomposition of `StaticInstPtr` metadata into `is_call`, `is_return`, `is_uncond`, `is_indirect`, and `inst_size` fields. Updated the relationship note in Section 3.2 to include the new signals.

### GLM-S1: Missing mispredict signal from IEW for predictor training

**Issue:** The block spec doesn't document the mispredict signal from IEW for predictor training. A `bpred_update_mispredict` signal should be added.

**Validation:** ❌ The specific signal `bpred_update_mispredict` is **not validated** — the C++ code does not have a separate mispredict signal from IEW to BPU. Instead, mispredict information flows through the existing squash interface: IEW sets `toCommit->mispredictInst[tid]` ([iew.cc:488](file:///home/cp/gem5/src/cpu/o3/iew.cc#L488)), Commit passes it to BAC via `commitInfo[tid].mispredictInst` ([comm.hh:186](file:///home/cp/gem5/src/cpu/o3/comm.hh#L186)), and BAC calls the corrective squash overload `bpu->squash(doneSeqNum, pc, branchTaken, tid, true)` ([bac.cc:309-311](file:///home/cp/gem5/src/cpu/o3/bac.cc#L309-L311)). The `mispredict` flag is set inside PredictorHistory during corrective squash ([bpred_unit.cc:521](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L521)) and read later during `commitBranch()` ([bpred_unit.cc:360](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L360)). However, the **documentation gap is valid**: the spec did not explicitly trace this information flow path.

**Change:** Added Section 2.5.0 "Mispredict Information Flow" documenting the complete path from IEW → Commit → BAC → BPU, explaining that the corrective squash (`bpu_squash_type=1`) implicitly conveys the misprediction and that no separate signal is needed. Added C++ source references for each step.

### GLM-S2: BPredUnit→Fetch prediction valid timing not specified

**Issue:** The prediction valid timing from BPredUnit to Fetch is not specified.

**Validation:** ❌ **Not validated.** The BPredUnit does not have a direct interface to Fetch. The BPU interfaces with BAC (Section 3.1), and BAC places predictions into the FTQ, which Fetch reads. The prediction response timing is already documented in Section 4.1 as "Cycle N (or N+1): bpu_predict_resp_valid, bpu_predict_taken, bpu_predict_target visible to BAC / FTQ." No change needed.

### GLM-S3: RAS recovery on misprediction not clearly documented

**Issue:** The spec doesn't clearly document RAS correction on misprediction. The correction cases should be presented more explicitly.

**Validation:** ✅ Validated. The C++ code at [bpred_unit.cc:538-577](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L538-L577) implements RAS correction with four cases based on `actuallyTaken × rasHistory!=null`. The spec documented the two correction cases (cases 1 and 4) but mentioned the no-correction cases (2 and 3) only parenthetically, making it difficult to understand the complete logic.

**Change:** Replaced the two-case bullet list in Section 2.5.2 step 6 with a complete 4-case table covering all combinations of `actuallyTaken` and `rasHistory`, including the two no-correction cases. Added a "Key insight" note explaining why cases 2/3 need no correction (prediction and actual direction agree on RAS modification). Added C++ source references for each case.

### GLM-L1: BTB entry format could benefit from more detail

**Issue:** BTB entry format should have more detail.

**Validation:** ❌ **Not validated.** The BTB entry format is already extensively documented in Section 6 (`btb` parameter), including tag, target PC, BranchType, and the explicit HW decomposition of `StaticInstPtr` metadata into `is_call`, `is_return`, `is_uncond`, `is_indirect`, and `inst_size` fields. This was expanded in the previous review cycle (BPU-M7). No change needed.

### GLM-L2: Redundancy between predictor description and interface signal description

**Issue:** There is redundancy between the sub-predictor architecture description (Section 2.1) and the interface signal descriptions (Section 3.x).

**Validation:** ⚠️ Partially validated. Sections 2.x (algorithm) and 3.x (signals) serve different purposes — Section 2 describes *what* happens, Section 3 describes *which wires carry the data*. Some overlap is intentional for hardware readability. However, the lack of cross-references between the two sections creates the perception of redundancy.

**Change:** Added cross-reference column to the sub-predictor table in Section 1 pointing to the relevant interface signal section. Added a cross-reference note at the start of Section 3.1 pointing back to the algorithm sections. No content was removed — the two sections retain their distinct purposes.

### GLM-L3: Missing parameter BPredHistoryLength

**Issue:** The spec is missing a `BPredHistoryLength` parameter.

**Validation:** ❌ **Not validated.** No `BPredHistoryLength` parameter exists in the C++ code. The `BranchPredictor` SimObject ([BranchPredictor.py:199-255](file:///home/cp/gem5/src/cpu/pred/BranchPredictor.py#L199-L255)) does not define such a parameter. History length is a property of the specific conditional predictor configuration (e.g., TAGE's `maxHist` at [BranchPredictor.py:304](file:///home/cp/gem5/src/cpu/pred/BranchPredictor.py#L304), gshare's `global_predictor_size`), not a BPU-level parameter. The spec's `CondHistCheckpointWidth` parameter (Section 6) already captures the derived checkpoint storage width, which implicitly encodes the history length. No change needed.

### Kimi-3: RAS recovery mechanism not fully documented

**Issue:** RAS recovery mechanism is not fully documented.

**Validation:** ✅ Validated. Same as GLM-S3. The RAS correction logic was documented incompletely — only the two correction cases were described, not all four cases.

**Change:** Same as GLM-S3 — replaced with complete 4-case table in Section 2.5.2 step 6.

### Kimi-4: Branch predictor update timing could be more explicit

**Issue:** The update timing is too general ("Cycle M+K"). Per-entry operation timing should be documented.

**Validation:** ✅ Partially validated. The C++ `commitBranch()` method ([bpred_unit.cc:356-398](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L356-L398)) performs five sequential operations per entry: statistics, cPred->update(), iPred->commit(), ras->commit(), and optionally updateBTB(). The spec's Section 4.2 only documented the overall walk timing without per-entry detail.

**Change:** Added per-entry `commitBranch()` operation ordering and timing to Section 4.2, documenting each step's function, latency (1 cycle per step), and the parallelization opportunity (steps 2–5 write to independent SRAM structures). Added total latency formulas for N entries under parallel (N cycles) and sequential (4N cycles) sub-predictor configurations.

### Kimi-5: Missing discussion of predictor confidence levels

**Issue:** The spec should discuss predictor confidence levels.

**Validation:** ❌ **Not validated.** The C++ BPredUnit interface does not expose confidence levels. The `predict()` method returns a binary taken/not-taken decision ([bpred_unit.hh:97-98](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L97-L98)), not a confidence score. While some internal predictors (e.g., TAGE's useful counters, perceptron's threshold) have confidence-like mechanisms, these are internal to the sub-predictor and not exposed through the BPredUnit's public interface. Adding confidence levels would be a new feature beyond the C++ implementation, violating guideline 4 ("All spec content should be based on the C++ version"). No change needed.

### DS-A1: predHist circular buffer SRAM multi-port requirements

**Issue:** The `predHist` deque SRAM needs multi-port support for concurrent predict + update + squash operations.

**Validation:** ✅ Validated. The C++ code uses a `std::deque` ([bpred_unit.hh:429](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L429)) which supports arbitrary concurrent iteration. In hardware, the circular buffer SRAM must support simultaneous access from predict (write at tail), commit (read from head), and squash (read from tail). These operations are sequential in C++ but may arrive in the same cycle in hardware.

**Change:** Added "Circular buffer SRAM port requirements" note to Section 5.2.3, documenting the minimum port requirements (2 read + 1 write) and the single-ported SRAM arbitration alternative.

### MM-A1: bpu_hist_full back-pressure interaction detail

**Issue:** When `bpu_hist_full` is asserted, the spec should specify whether BAC can still consume the prediction response or must stall entirely.

**Validation:** ✅ Validated. The C++ deque is unbounded ([bpred_unit.hh:429](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L429)), so there is no overflow in gem5. In hardware, when the checkpoint buffer is full, no new entry can be allocated. The prediction response depends on a valid checkpoint entry, so BAC must stall entirely — it cannot consume a partial prediction response.

**Change:** Expanded the `bpu_hist_full` signal description in Section 3.1.2 to explicitly state that BAC must stall entirely when full, and that no prediction response is produced until a checkpoint entry is available.

### MM-A2: ras->commit() HW checkpoint/release protocol

**Issue:** The `commitBranch()` function calls `ras->commit()` which may need its own RTL-equivalent checkpoint/release protocol; spec should elaborate.

**Validation:** ✅ Validated. The C++ code at [bpred_unit.cc:390-393](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L390-L393) calls `ras->commit(tid, hist->mispredict, hist->type, hist->rasHistory)`. The `mispredict` and `type` parameters are used for RAS state correction at commit time. The spec documented `ras->commit()` as a single bullet point without HW protocol detail.

**Change:** Expanded the `ras->commit()` description in Section 2.4 step 4 to document the two HW actions: (a) checkpoint release (mark invalid, advance head pointer), and (b) conditional RAS state correction based on `mispredict` flag. Added C++ source references.

### MM-A3: ppBranches/ppMisses PMU probe points replacement

**Issue:** The `ppBranches` and `ppMisses` PMU probe points are not directly mapped to HW; spec notes they can be omitted but doesn't propose an alternative (e.g., performance counters).

**Validation:** ✅ Validated. The C++ code defines `ppBranches` ([bpred_unit.hh:505](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L505)) and `ppMisses` ([bpred_unit.hh:508](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L508)) as PMU probe points, fired at [bpred_unit.cc:136](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L136) and [bpred_unit.cc:369](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L369) respectively. These are software observability hooks with no HW equivalent.

**Change:** Added Section 3.6 "Performance Counter Signals" with explicit `bpu_perf_branches` and `bpu_perf_mispredicts` output signals that replace the C++ probe points. Added the observability category to the critical vs non-critical path summary table (Section 3.10). Noted that additional counters may be added based on the existing C++ statistics.

### MM-A4: BTB update atomicity / write port conflict

**Issue:** `bpu->update()` and `bpu->squash()` both call `updateBTB()` (in the corrective case). Spec should clarify the conflict resolution.

**Validation:** ✅ Validated. Both `commitBranch()` ([bpred_unit.cc:397](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L397)) and the corrective squash ([bpred_unit.cc:581](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L581)) can call `updateBTB()`. In C++, these are sequential. In hardware, they may arrive in the same cycle, creating a BTB write port conflict when `updateBTBAtSquash = true`.

**Change:** Added "BTB write port conflict resolution" note to Section 7.5, documenting that the corrective squash BTB write takes priority over the commit BTB write, and that the commit write is buffered for the next cycle. Noted that this conflict cannot occur when `updateBTBAtSquash = false`.

### MM-A5: from_commit parameter HW value

**Issue:** The `from_commit` parameter adds little HW value (both decode and commit squashes use the same correction path). Spec should consider omitting this signal.

**Validation:** ✅ Validated. The `from_commit` parameter at [bpred_unit.cc:463](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L463) is used only for statistics attribution (`earlyResteers` stat at [bpred_unit.cc:506-508](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L506-L508)). It has no effect on the correction logic — both decode and commit squashes follow the same cPred/iPred/RAS correction path.

**Change:** Added HW recommendation to the `from_commit` parameter description in Section 2.5.2, stating that the `bpu_squash_from_commit` signal may be omitted in hardware implementations since it has no functional effect, and that per-source statistics can be tracked externally by BAC.

### Kimi-M3-Updated: resteered field — explicit demand for top-level spec update

**Issue:** The `resteered` field is flagged as unused in C++ but still listed in the top-level spec. The block spec should explicitly demand (not just recommend) the top-level spec update.

**Validation:** ✅ Validated. The C++ code at [bpred_unit.hh:343](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L343) declares `bool resteered` initialized to `false` ([bpred_unit.hh:285](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L285)) and never set to `true` anywhere in the codebase. The top-level spec formerly listed it (Section 3.1.1, line 501); it has now been struck through. The BAC_Block_Spec.md formerly referenced `bpu_update_resteered`; it has been removed.

**Change:** Strengthened the `resteered` field note in Section 2.2 to explicitly demand the top-level spec update. Added C++ source line references. Added cross-reference to BAC_Block_Spec.md's `bpu_update_resteered` signal. Added explicit statement that the field must not appear in any hardware implementation. **All cross-spec updates applied.**

### GLM-R9: Consolidate speculativeHistUpdate rationale

**Issue:** The `speculativeHistUpdate` rationale (gates only conditional predictor; RAS and indirect predictor always speculative) is repeated in three locations: Section 2.3 (pseudocode comment), Section 2.12 (speculative history management), and Section 4.5 (timing). This creates redundancy and risks divergence.

**Validation:** ✅ Validated. The C++ code at [bpred_unit.cc:320-329](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L320-L329) confirms that `cPred->updateHistories()` is called unconditionally (with `speculativeHistUpdate` checked internally), while `iPred->update()` (line 326-328) and RAS push/pop (lines 211-238) are also unconditional. The rationale is correctly stated in all three locations but is redundant.

**Change:** Shortened the speculative history update comment in Section 2.3 pseudocode to a brief note referencing Section 2.12 for full rationale. Shortened Section 4.5 to focus on timing implications only, referencing Section 2.12 for rationale. Section 2.12 remains the authoritative source.

### GLM-R14: Add concrete MaxBPUHistoryDepth example calculation

**Issue:** The `MaxBPUHistoryDepth` parameter in Section 6 defines a minimum value formula (`FTQSize + commitWidth × commitLatency`) but does not provide a concrete example to help implementers size the checkpoint SRAM.

**Validation:** ✅ Validated. The C++ code uses an unbounded `std::deque` ([bpred_unit.hh:429](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L429)), so there is no `MaxBPUHistoryDepth` in gem5. The formula is a hardware design constraint. A concrete example would help implementers.

**Change:** Added an example calculation to the `MaxBPUHistoryDepth` parameter in Section 6: "For `FTQSize=32`, `commitWidth=8`, `commitLatency=5`: `MaxBPUHistoryDepth ≥ 32 + 8×5 = 72`; rounding up to a power-of-2 convenience boundary gives 128, yielding `HistPtrWidth = log2(129) = 8 bits`."

### GLM-R15: Mark bpu_squash_from_commit as optional in signal table

**Issue:** The `bpu_squash_from_commit` signal in Section 3.1.1 should be explicitly marked as optional for hardware implementations, consistent with the HW recommendation already present in Section 2.5.2.

**Validation:** ✅ Validated. The C++ code at [bpred_unit.cc:506-508](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L506-L508) uses `from_commit` only for the `earlyResteers` statistic. Section 2.5.2 already recommends omitting this signal, but the signal table in Section 3.1.1 did not reflect this recommendation.

**Change:** Added HW recommendation note to the `bpu_squash_from_commit` signal description in Section 3.1.1, stating that the signal may be omitted since it has no functional effect, and that per-source statistics can be tracked externally by BAC.

### TEMP-3: Indirect predictor squash behavior ambiguity for HW

**Issue:** The spec notes that `iPred->squash()` is called even when `indirectHistory` is null, "relying on the indirect predictor to handle null pointers gracefully." In hardware, this translates to passing an invalid checkpoint index. The spec should explicitly state whether the indirect predictor must check index validity internally or whether the BPredUnit should gate the call.

**Validation:** ✅ Validated. The C++ code at [bpred_unit.cc:447-450](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L447-L450) checks `if (iPred)` but not `if (indirectHistory)`, calling `iPred->squash()` with a null pointer. In hardware, `indirectHistory` becomes an index (`indHistIdx`) into a checkpoint SRAM. Passing an invalid index to the indirect predictor would cause an unnecessary SRAM read and requires the indirect predictor to handle invalid indices. The BPU should gate the call instead.

**Change:** Added HW recommendation to Section 2.6 step 2: the BPU should gate `iPred->squash()` on `indHistIdx` validity rather than passing an invalid index, avoiding unnecessary SRAM reads and simplifying the indirect predictor's interface.

### REV2-1: Remove `resteered` from PredictorHistory field table

**Issue:** The `resteered` field still has a full row in the PredictorHistory field table (Section 2.2) and the fixed-width encoding table (Section 7.2) despite being identified as dead code. For a HW implementation spec, deprecated fields should be struck through rather than just annotated.

**Validation:** ✅ Validated. C++ confirms `resteered` is never set to `true` ([bpred_unit.hh:285, 343](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L285)). Cross-block observation X-1 also identifies this as dead code requiring removal.

**Change:** Struck through the `resteered` row in Section 2.2 field table (using `~~`strikethrough~~) and changed the description to "**Omitted in HW.**" Added a struck-through row in Section 7.2 fixed-width encoding table. Both rows now clearly indicate the field must not appear in any hardware implementation.

### REV2-2: Mark `bpu_squash_from_commit` as `[Optional — HW may omit]`

**Issue:** The `bpu_squash_from_commit` signal is recommended for omission but still appears as a regular signal in the table. For a HW-friendly spec, the signal should be explicitly marked as optional.

**Validation:** ✅ Validated. C++ confirms `from_commit` is used only for the `earlyResteers` statistic ([bpred_unit.cc:506-508](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L506-L508)) and has no functional effect on the correction logic.

**Change:** Added `[Optional — HW may omit]` marker to the signal description in Section 3.1.1, with C++ source reference.

### REV2-3: Mark `bpu_predict_is_branch` and `bpu_predict_resp_branch_type` as optional for decoupled mode

**Issue:** These signals are noted as redundant in a blockquote but still appear as required (Critical=Yes) in the signal table. The spec should make a definitive choice.

**Validation:** ✅ Validated. In decoupled mode, BAC performs a standalone BTB lookup (Section 3.2) before prediction, making these signals redundant. In coupled mode, they are needed because there is no standalone BTB lookup.

**Change:** Added `[Optional for decoupled mode]` markers to both signals in Section 3.1.2, with explanation of when they can be omitted.

### REV2-4: Add `CondHistCheckpointWidth` derivation formula

**Issue:** The parameter gives typical values but no equation for computing it from the conditional predictor configuration.

**Validation:** ✅ Validated. The C++ code uses `void*` opaque pointers for history, so there is no explicit width. The formula is a hardware design derivation.

**Change:** Added derivation formula to Section 6: `CondHistCheckpointWidth = GHR_width + local_history_index_width + path_history_width + Σ(tagged_table_index_widths)` with component definitions.

### REV2-5: Add prediction interface handshake protocol

**Issue:** The spec defines signal names and widths but doesn't specify the protocol (valid/ready handshake vs. valid-only with back-pressure).

**Validation:** ✅ Validated. The C++ code uses synchronous function calls with no explicit handshake. In hardware, a protocol must be defined.

**Change:** Added protocol description to Section 3.1: valid-driven protocol with `bpu_hist_full` as the sole back-pressure mechanism. Added stall propagation chain: `bpu_hist_full` → BAC stalls → no `bac_to_ftq` output → FTQ empties → Fetch stalls.

### REV2-6: Add reset/initialization section

**Issue:** No reset/initialization behavior specified for HW implementations.

**Validation:** ✅ Validated. The C++ code relies on `SimObject` initialization; HW needs explicit reset values.

**Change:** Added Section 7.7 "Reset and Initialization" documenting initial state for history circular buffer, checkpoint SRAMs, sub-predictor internal state, and performance counters.

### REV2-7: Add optional sub-predictor documentation

**Issue:** `indirectBranchPred` and `ras` may be `nullptr` — HW should support absence of optional sub-predictors.

**Validation:** ✅ Validated. C++ code gates all `iPred` calls with `if (iPred)` ([bpred_unit.cc:254, 384, 447, 531](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L254)) and all `ras` calls with `if (ras)` ([bpred_unit.cc:211, 389, 437, 538](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L211)).

**Change:** Added "Optional sub-predictor" notes to `ras` and `indirectBranchPred` parameters in Section 6, documenting C++ gating checks and HW implications (eliminated fields, SRAMs, and signals).

### REV2-8: Add `indirectMispredicted` dead stat note

**Issue:** The `indirectMispredicted` stat is declared in C++ but never incremented. The spec doesn't mention this.

**Validation:** ✅ Validated. The stat is declared at [bpred_unit.hh:479](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L479) but never incremented in `bpred_unit.cc`.

**Change:** Added note to Section 3.6 that `indirectMispredicted` is dead code and should not be implemented as a HW counter.

### REV2-9: Add `branchPlaceholder()` interaction with `requiresBTBHit=false`

**Issue:** The safety argument for `branchPlaceholder()` doesn't analyze the case when the BTB-miss branch turns out to be indirect, a call, or a return.

**Validation:** ✅ Validated. `branchPlaceholder()` only delegates to `cPred->branchPlaceholder()` ([bpred_unit.cc:617-623](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L617-L623)), so RAS and iPred state are never modified at placeholder time. The corrective squash will apply the correct RAS/iPred operations.

**Change:** Added "Interaction with `requiresBTBHit=false`" paragraph to Section 2.8, explaining that `branchPlaceholder()` is safe for indirect/call/return branches because it doesn't modify RAS or iPred state.

### REV2-10: Add required top-level spec updates table

**Issue:** Multiple reviews identify top-level spec inconsistencies but the block spec doesn't consolidate them into an actionable list.

**Validation:** ✅ Validated. Cross-block observations X-1, X-2, X-5, X-6 all identify top-level spec issues.

**Change:** Added Section 3.9.4 "Cross-Spec Update Tracker" with a consolidated table of 15 required changes, each with C++ source validation and rationale. All 15 items have been applied to the top-level and BAC specs.

### REV2-11: Add canonical naming recommendation

**Issue:** Three different names for the same signal width concept (`HistWidth`/`HistPtrWidth`/`BPUHistIdxWidth`) and two names for the same signal (`bpu_predict_seqnum`/`bpu_predict_ftnum`, `bpu_squash_target`/`bpu_squash_pc`).

**Validation:** ✅ Validated. Cross-block observation X-6 identifies the naming issue. The block spec now recommends canonical names and all have been applied across specs: `HistPtrWidth` replaces `HistWidth`/`BPUHistIdxWidth`, `bpu_predict_seqnum` replaces `bpu_predict_ftnum`, `bpu_squash_target` replaces `bpu_squash_pc`, and `bpu_predict_req_branch_type`/`bpu_predict_resp_branch_type` replace `bpu_predict_branch_type`.

**Change:** Added "Canonical naming recommendation" to Section 3.1.2 note, recommending `HistPtrWidth`, `bpu_predict_seqnum`, and `bpu_squash_target` as the canonical names across all specs.

### REV2-12: Add multi-threaded SRAM sharing guidance

**Issue:** No discussion of how the checkpoint SRAM is shared when `numThreads > 1`.

**Validation:** ✅ Validated. The C++ code uses `std::vector<std::deque<PredictorHistory *>> predHist` ([bpred_unit.hh:429](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L429)) — separate deques per thread. HW must choose between static partitioning and dynamic sharing.

**Change:** Added "Multi-threaded SRAM sharing" note to Section 5.2.1, documenting static partitioning vs. dynamic sharing trade-offs with a recommendation for static partitioning.

### REV2-13: Add SRAM arbitration priority

**Issue:** Section 5.2.3 recommends multi-port SRAM but doesn't specify arbitration priority when predict and commit contend.

**Validation:** ✅ Validated. Predict is the only critical-path operation; commit is non-critical.

**Change:** Added "Arbitration priority" note to Section 5.2.3: predict takes priority over commit.

### REV2-14: Add `BTBLookup()` null-target semantics

**Issue:** `BTBLookup()` may return null even on a BTB hit; the spec doesn't clarify this case.

**Validation:** ✅ Validated. The C++ `btb->lookup()` can return `nullptr` for entries without a valid target.

**Change:** Added null-target semantics note to `BTBLookup` description in Section 2.10, with HW equivalent (valid-target bit per BTB entry).

### REV2-15: Add pseudocode statistics omission note

**Issue:** The pseudocode in Section 2.3 omits statistics/PMU calls without noting this.

**Validation:** ✅ Validated. The C++ code increments statistics at [bpred_unit.cc:135-136](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L135-L136).

**Change:** Added note before the pseudocode in Section 2.3 documenting the omission and pointing to the HW equivalent signals.

### REV2-16: Add empty-predHist behavior notes

**Issue:** The spec doesn't explicitly note what happens when `predHist` is empty during squash.

**Validation:** ✅ Validated. C++ code at [bpred_unit.cc:406-407](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L406-L407) (simple squash) and [bpred_unit.cc:489](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L489) (corrective squash) handles empty `predHist` gracefully.

**Change:** Added empty-predHist behavior notes to Sections 2.5.1 (simple squash) and 2.5.2 (corrective squash step 2).

### REV2-17: Add `updateBTB()` skip rationale

**Issue:** Section 2.11 notes that `updateBTB()` skips returns and indirect branches when `!requiresBTBHit` but doesn't explain why.

**Validation:** ✅ Validated. C++ code at [bpred_unit.cc:597-601](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L597-L601) implements the skip. The rationale is that RAS handles returns and iPred handles indirect branches, making BTB entries redundant.

**Change:** Added rationale to Section 2.11 step 1.

### REV2-18: Add PredictorHistory destructor assertion to field table

**Issue:** The destructor assertion (all three history pointers must be null) is documented in Section 5.2 but not in Section 2.2 (the field table).

**Validation:** ✅ Validated. C++ code at [bpred_unit.hh:290-295](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L290-L295) implements the assertion.

**Change:** Added "Destructor assertion" note after the `rasHistory` row in Section 2.2, with HW equivalent (validity bit debug check).

### REV3-1: `branchPlaceholder()` HW constraint — conditional predictor must implement it

**Issue:** The C++ base class `ConditionalPredictor::branchPlaceholder()` panics by default ([conditional.cc:58-62](file:///home/cp/gem5/src/cpu/pred/conditional.cc#L58-L62)). A HW cPred implementation must support placeholder allocation if the decoupled frontend is enabled. The spec's Section 2.8 discusses `branchPlaceholder()` but does not flag this as a HW constraint.

**Validation:** ✅ Validated. The C++ `ConditionalPredictor::branchPlaceholder()` at [conditional.cc:58-62](file:///home/cp/gem5/src/cpu/pred/conditional.cc#L58-L62) is a concrete method (not pure-virtual) that calls `panic()`. Sub-classes that support the decoupled frontend must override it (TAGE, LTAGE, LocalBP, TAGE_SC_L all do). The BPredUnit's `branchPlaceholder()` at [bpred_unit.cc:617-623](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L617-L623) delegates directly to `cPred->branchPlaceholder()`, so a cPred that doesn't implement it will cause a runtime panic.

**Change:** Added "HW constraint" note to Section 2.8 documenting that the conditional predictor must implement `branchPlaceholder()` when the decoupled frontend is enabled, with C++ source references.

### REV3-2: BTB lookup response signals valid only on BTB hit

**Issue:** The BTB lookup response signals (`bpu_btb_lookup_inst_type`, `bpu_btb_lookup_is_call`, `bpu_btb_lookup_is_return`, `bpu_btb_lookup_inst_size`) carry undefined values when `bpu_btb_lookup_resp_valid = 0`. The spec does not explicitly state this validity prerequisite.

**Validation:** ✅ Validated. The C++ `BTBGetInst()` comment at [bpred_unit.hh:159](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L159) states "Only for instructions (branches) that hit in the BTB this information is available." The HW equivalent is that these signals are valid only when `bpu_btb_lookup_resp_valid = 1`.

**Change:** Added "Signal validity prerequisite" note to Section 3.2 documenting that BTB lookup response signals are valid only when `bpu_btb_lookup_resp_valid = 1`.

### REV3-3: Branch type priority when request and response disagree

**Issue:** When both `bpu_predict_req_branch_type` (from predecoding) and `bpu_predict_resp_branch_type` (from BTB) are present and disagree, the spec does not define which source is authoritative.

**Validation:** ✅ Validated. In the C++ code, `getBranchType(inst)` at [bpred_unit.cc:132](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L132) derives from the `StaticInstPtr` — in coupled mode, the predecoded `inst` is authoritative; in decoupled mode, the BTB lookup is authoritative. The two sources are mutually exclusive by the `requiresBTBHit` configuration: when `requiresBTBHit=true`, the BTB-derived type is used; when `false`, the predecoded type is used.

**Change:** Added "Priority when both sources disagree" note to `bpu_predict_req_branch_type` signal in Section 3.1.1, documenting that the two sources are mutually exclusive by `requiresBTBHit` configuration.

### REV3-4: `bpu_perf_branches` timing clarification

**Issue:** The `bpu_perf_branches` signal description says "Pulse on every prediction" but the C++ probe point fires at the start of `predict()` (request acceptance), before the prediction result is computed. This distinction may matter for downstream PMU semantics.

**Validation:** ✅ Validated. The C++ code at [bpred_unit.cc:136](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L136) fires `ppBranches->notify(1)` at the start of `predict()`, before the prediction algorithm executes. The HW equivalent is a pulse on request acceptance, not response production.

**Change:** Updated `bpu_perf_branches` description in Section 3.6 to clarify that the pulse fires on request acceptance (before prediction result is computed), and noted the semantic distinction for downstream PMU counters.

### REV3-5: Multi-cycle BPU may need `bpu_predict_req_ready` signal

**Issue:** The spec defines `bpu_hist_full` as the sole back-pressure mechanism. For multi-cycle BPU configurations, an additional `bpu_predict_req_ready` signal may be needed to indicate when the BPU can accept a new prediction request (internal pipeline busy).

**Validation:** ✅ Validated. The C++ code uses synchronous function calls with no pipeline back-pressure — `predict()` always completes before returning. In hardware, a multi-cycle BPU may have an internal pipeline that is occupied, requiring a ready signal in addition to the history-buffer-full signal. The `bpu_hist_full` signal covers the structural hazard (no checkpoint entries available); `bpu_predict_req_ready` would cover the pipeline hazard (BPU busy processing a prior request).

**Change:** Added "Multi-cycle BPU configurations" note to Section 3.1 prediction interface protocol, documenting the potential need for `bpu_predict_req_ready` and its interaction with `bpu_hist_full`.

### REV3-6: Drain semantics — BPU must provide drain-complete indication

**Issue:** The C++ `drainSanityCheck()` only checks that `predHist` is empty, not that sub-predictor checkpoint SRAMs are empty. A hardware implementation needs a more thorough drain-complete indication.

**Validation:** ✅ Validated. The C++ code at [bpred_unit.cc:86-92](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L86-L92) only asserts `predHist` deques are empty. Sub-predictor checkpoint state is not verified. In hardware, a drain-complete indication must verify all internal queues are empty.

**Change:** Added "Drain semantics" note to Section 7.7, documenting the C++ limitation and the HW requirement for a drain-complete indication that checks all internal queues.

### REV4-1: Formal `bpu_drain_complete` signal definition

**Issue:** The drain-complete indication was documented in Section 7.7 as a prose description but lacked a formal signal definition in the interface section (Section 3). Reviews DS-M5 and GLM-M5 identified this gap: "Already minimally documented in Section 7.7 — expand to a full signal definition."

**Validation:** ✅ Validated. The C++ `drainSanityCheck()` at [bpred_unit.cc:86-92](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L86-L92) only asserts `predHist` deques are empty. Sub-predictor checkpoint state is not verified. The hardware implementation needs a formal output signal that the pipeline controller can sample to confirm drain completion.

**Change:** Added Section 3.7 "Drain-Complete Signal" with formal signal definition table (`bpu_drain_complete`, 1-bit, BPU→Pipeline Controller, non-critical), assertion conditions (3 conditions: history buffer empty, checkpoint SRAMs empty, no in-flight requests), usage notes, and relationship to C++ `drainSanityCheck()`. Updated Section 3.10 observability category to include `bpu_drain_complete`. Updated Section 7.7 drain semantics paragraph to reference the formal signal definition in Section 3.7.

### REV5-1: `ras->commit()` mispredict flag — fix contradiction between Section 2.4 and Section 3.8.4

**Issue:** Section 2.4 step 4 states that `ras->commit()` "corrects the committed RAS state" based on the `mispredict` flag (e.g., pushing a return address for a mispredicted-not-taken call). However, Section 3.8.4 states that the `mispredict` flag is "used for statistics only" and "does not affect RAS state." These two statements contradict each other. (Identified by Kimi review, Section 7.1.3.)

**Validation:** ✅ Validated against C++ source. The `ras->commit()` implementation at [ras.cc:251-303](file:///home/cp/gem5/src/cpu/pred/ras.cc#L251-L303) uses the `misp` parameter only for statistics (`stats.incorrect`/`stats.correct` at lines 291-295). It does not modify RAS state — all RAS state correction is performed at corrective squash time ([bpred_unit.cc:538-577](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L538-L577)). Section 3.8.4 is correct; Section 2.4 step 4 was incorrect.

**Change:** Fixed Section 2.4 step 4 to correctly describe `ras->commit()` as performing: (a) checkpoint release, and (b) statistics update using the `mispredict` flag. Removed the incorrect claim that commit-time RAS state correction occurs. Added explicit statement that all RAS state correction happens at corrective squash time (Section 2.5.2, step 6). Added C++ source reference to [ras.cc:291-295](file:///home/cp/gem5/src/cpu/pred/ras.cc#L291-L295). Added cross-reference to Section 3.8.4.

### REV5-2: PredictorHistory `inst` field — explicitly state StaticInstPtr is not stored in HW

**Issue:** The `inst` field row in Section 2.2 says "In HW, replaced by `type`/`call`/`uncond` fields extracted at prediction time" but does not explicitly state that the `StaticInstPtr` is NOT stored in hardware. The implication is clear but not stated directly, which could lead to confusion for implementers who might try to store instruction object references. (Identified by Kimi review, Section 7.1.1.)

**Validation:** ✅ Validated. The C++ `PredictorHistory` stores a `StaticInstPtr` ([bpred_unit.hh:316](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L316)), which is a reference-counted pointer to a decoded instruction object. In hardware, storing such an object is infeasible — only the metadata fields needed for prediction, squash, and BTB update are required. The spec's Section 7.2 and Section 7.3 already document this decomposition but the field table itself was ambiguous.

**Change:** Updated the `inst` field row in Section 2.2 to explicitly state "**Not stored in hardware.**" with strikethrough on the HW Equivalent column and a detailed explanation that the entire `StaticInstPtr` is discarded at prediction time, with only extracted metadata retained.

### REV5-3: BTB `inst_size` field — HW optimization for fixed-width ISAs

**Issue:** The BTB entry format in Section 6 always includes `inst_size` (`log2(MaxInstSize+1)` bits per entry). For fixed-width ISAs (Arm, RISC-V), this is a compile-time constant and wastes bits per BTB entry. The spec should note this optimization opportunity. (Identified by Kimi review, Section 7.2.3.)

**Validation:** ✅ Validated. The BTB lookup signal description (Section 3.2) already notes "For fixed-width ISAs, this is a constant and may be omitted." The PredictorHistory `instSize` field (Section 7.2) also notes this. However, the BTB parameter description in Section 6 did not include this optimization note, creating an inconsistency.

**Change:** Added "HW optimization for fixed-width ISAs" note to the `btb` parameter in Section 6, documenting that the `inst_size` field may be omitted from BTB entries and the `bpu_btb_lookup_inst_size` signal may be tied to a constant for fixed-width ISAs.

### REV5-4: BTB write port conflict resolution — elevate to formal rule

**Issue:** The BTB write port conflict resolution in Section 7.5 is documented as a note ("Resolution: the corrective squash BTB write takes priority..."). For a hardware implementation spec, this should be a formal rule with mandatory language. (Identified by Kimi review, Section 7.2.1.)

**Validation:** ✅ Validated. The C++ code processes `updateBTB()` calls sequentially ([bpred_unit.cc:397](file:///home/cp5/src/cpu/pred/bpred_unit.cc#L397) and [bpred_unit.cc:581](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L581)), so no conflict exists in software. In hardware, the conflict is real and the resolution must be unambiguous for implementers.

**Change:** Renamed "BTB write port conflict resolution" to "BTB write port conflict resolution (formal rule)" and changed the resolution language from descriptive ("Resolution: ...") to normative ("**Rule:** The corrective squash BTB write takes priority over the commit BTB write; the commit BTB write must be buffered for the next cycle.").

### REV6-1: predTaken demotion by fallthrough not explicit in prose

**Issue:** The spec does not explicitly state in prose that `predTaken` can be demoted from `true` to `false` by the fallthrough logic. The pseudocode shows this correctly, but a reader scanning only the direction prediction prose ("Direction: conditional → cPred->lookup()") could be misled into thinking `predTaken` always equals `condPred`. (Identified by DS review Section 1.1 and GLM review Section 1.1.)

**Validation:** ✅ Validated. The C++ code at [bpred_unit.cc:289-293](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L289-L293) shows `if (hist->targetProvider == TargetProvider::NoTarget) { ... hist->predTaken = false; }`, which can demote `predTaken` from `true` (set at line 159) to `false`. The pseudocode in Section 2.3 correctly shows this (lines 199-201), and the TargetProvider priority table lists NoTarget with `predTaken` forced to `false`, but the prose description in Section 2.1 could be misread.

**Change:** Added an "Important — predTaken demotion by fallthrough" note after the TargetProvider priority table in Section 2.1, explicitly stating that the prediction is forced to not-taken regardless of the conditional predictor's output when no target is found.

### REV6-2: actuallyTaken field semantics imprecise

**Issue:** The `actuallyTaken` field description says "Actual direction (set at squash/commit)" but this is imprecise. The field is initialized to `predTaken` at prediction time as a speculative placeholder and overwritten at corrective squash. For simple squash, it retains its speculative value and is never corrected. (Identified by DS review Section 1.2 and GLM review Section 1.3.)

**Validation:** ✅ Validated. The C++ code at [bpred_unit.cc:301](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L301) shows `hist->actuallyTaken = hist->predTaken` (speculative placeholder). At corrective squash ([bpred_unit.cc:522](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L522)), it is overwritten with `actually_taken`. For simple squash, no correction is applied. At commit, `actuallyTaken` is read but not modified.

**Change:** Updated the `actuallyTaken` field description in Section 2.2 to precisely document the initialization, overwrite, and commit-time read semantics with C++ source references.

### REV6-3: buildRetPC function not defined

**Issue:** The spec references `buildRetPC` in Section 2.5.2 step 6 and Section 2.2 `instSize` field but does not define what the function computes. HW implementers need to know what this function does. (Identified by DS review Section 4.2 item 1 and GLM review Section 5.2 item 4, both rated HIGH priority.)

**Validation:** ✅ Validated. The C++ `buildRetPC` is a virtual method on `StaticInst` ([static_inst.hh:313-317](file:///home/cp/gem5/src/cpu/static_inst.hh#L313-L317)) that panics in the base class and is overridden per-ISA. RISC-V returns `call_pc + instSize` via `advance()` ([riscv/static_inst.hh:92-99](file:///home/cp/gem5/src/arch/riscv/insts/static_inst.hh#L92-L99)). ARM and x86 return the end of the macro-op sequence via `uEnd()` ([arm/static_inst.hh:219-225](file:///home/cp/gem5/src/arch/arm/insts/static_inst.hh#L219-L225), [x86/static_inst.hh:222-228](file:///home/cp/gem5/src/arch/x86/insts/static_inst.hh#L222-L228)). The corrective squash path at [bpred_unit.cc:559-561](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L559-L561) overrides the result with `pc + inst->size()` when `inst->size()` is non-zero.

**Change:** Added Section 2.13 "`buildRetPC()` — Return Address Computation" documenting: (1) the two call contexts (prediction path and corrective squash path), (2) the C++ base class definition, (3) ISA-specific implementations (RISC-V, ARM, x86), (4) the `inst->size()` override in the corrective squash path, and (5) a HW recommendation to always compute `pc + instSize` for simplicity. Updated cross-references in Sections 2.2 (`instSize` field), 2.5.2 (RAS correction table), 3.2 (BTB lookup signals), and 7.2 (fixed-width encoding table) to point to Section 2.13.

### REV6-4: Multi-cycle BPU latency only absorbable in decoupled mode

**Issue:** The spec states that the FTQ absorbs multi-cycle prediction latency, but this is only true for decoupled mode. In coupled mode, a multi-cycle BPU directly stalls Fetch. (Identified by Kimi review Section 4.1, action item B1.)

**Validation:** ✅ Validated. In the C++ coupled-mode `predict()` overload ([bpred_unit.cc:95-112](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L95-L112)), the call is synchronous and blocks the caller (Fetch's `updatePC()`). In decoupled mode, the BAC manages the prediction asynchronously via the FTQ. The FTQ only exists in the decoupled frontend.

**Change:** Added a "Decoupled vs. coupled mode latency absorption" note in Section 4.1 after the parent spec reference, explicitly stating that multi-cycle BPU latency is only absorbable in decoupled mode and that coupled mode requires single-cycle BPU timing.

### REV6-5: CondHistDepth == MaxBPUHistoryDepth relationship not explicit

**Issue:** The conditional predictor interface table (Section 3.8.2) lists `cPred_lookup_hist_idx` as `log2(CondHistDepth)` bits, but the relationship between `CondHistDepth` and `MaxBPUHistoryDepth` is not stated explicitly. (Identified by Kimi review Section 3.6, action item B2.)

**Validation:** ✅ Validated. The C++ code uses a shared `predHist` deque ([bpred_unit.hh:429](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L429)) that holds entries for all sub-predictors. Each prediction allocates one entry in both the BPU's history buffer and the conditional predictor's checkpoint SRAM, so their depths must match. The spec's Section 3.8.2 already states `CondHistDepth == MaxBPUHistoryDepth` but the relationship and its implications for index width were not fully explained.

**Change:** Expanded the "Checkpoint index width" note in Section 3.8.2 to explicitly state `CondHistDepth == MaxBPUHistoryDepth`, explain why (each prediction allocates one entry in both structures), and derive the relationship between `log2(CondHistDepth)` and `HistPtrWidth`.

### REV6-6: Forward reference from Section 2.1 to Section 3.8.5

**Issue:** Section 2.1 describes the prediction pipeline at a high level, and Section 3.8.5 provides the signal-level interaction diagram. A forward reference would help readers navigate. (Identified by Kimi review Section 10.2, action item B3.)

**Validation:** ✅ Validated. The two sections serve different purposes (algorithm vs. signals) and some redundancy is intentional, but a cross-reference aids navigation.

**Change:** Added a forward reference sentence after the priority chain description in Section 2.1, directing readers to Section 3.8.5 for the signal-level interaction diagram.

### REV6-7: Clarify cPred->updateHistories() gate is internal to conditional predictor

**Issue:** The pseudocode in Section 2.3 calls `cPred->updateHistories()` unconditionally, but the comment says `speculativeHistUpdate` gates it. A reader might expect the gate to appear in the pseudocode. The C++ code calls it unconditionally from BPredUnit, and the `speculativeHistUpdate` parameter is checked inside the conditional predictor implementation. (Identified by Kimi review Section 2.3, action item C1.)

**Validation:** ✅ Validated. The C++ code at [bpred_unit.cc:320-322](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L320-L322) calls `cPred->updateHistories()` unconditionally. The `speculativeHistUpdate` parameter is checked inside the conditional predictor (e.g., TAGE at [tage_base.cc:635](file:///home/cp/gem5/src/cpu/pred/tage_base.cc#L635): `if (speculative != speculativeHistUpdate) { return; }`). The pseudocode correctly reflects the C++ behavior but the comment could be clearer.

**Change:** Added a clarifying note in the Section 2.3 pseudocode comment explaining that `cPred->updateHistories()` is called unconditionally and the `speculativeHistUpdate` gate is internal to the conditional predictor implementation.

### REV7-1: Prominent "HW Implementation Rule" for buildRetPC

**Issue:** The recommendation to use `pc + instSize` instead of ISA-specific `buildRetPC()` is stated as a recommendation ("should") rather than a mandatory rule, and is buried in prose at the end of Section 2.13. For a hardware implementation spec, this must be a prominent, mandatory rule since the C++ virtual method dispatch is not synthesizable. (Identified by DS review M1, GLM review minor issue 1.)

**Validation:** ✅ Validated. The C++ code at [bpred_unit.cc:559-561](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L559-L561) shows the `inst->size()` override that corrects the `buildRetPC` result to `pc + inst->size()`. The `buildRetPC` method is virtual ([static_inst.hh:313-317](file:///home/cp/gem5/src/cpu/static_inst.hh#L313-L317)) with ISA-specific overrides — this polymorphic dispatch is not synthesizable in hardware. The `instSize` field is already stored in PredictorHistory (Section 2.2) and BTB entries (Section 3.2).

**Change:** Replaced the "HW recommendation" prose in Section 2.13 with a bold **"HW Implementation Rule"** stating that the hardware implementation **must** compute the return address as `pc + instSize` and **must not** implement the ISA-specific `buildRetPC()` virtual method dispatch. Added explicit statement that this rule supersedes all ISA-specific implementations.

### REV7-2: Multi-threaded SRAM partition sizing formula

**Issue:** Section 5.2.1 discusses static partitioning vs. dynamic sharing for multi-threaded SRAM but provides no concrete partition sizing formula. Implementers need a specific formula. (Identified by DS review M3, GLM review minor issue 3.)

**Validation:** ✅ Validated. The C++ code uses `std::vector<std::deque<PredictorHistory *>> predHist` ([bpred_unit.hh:429](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L429)) — separate deques per thread with no size limit. In hardware, static partitioning requires a concrete formula to size each partition.

**Change:** Added partition sizing formula to Section 5.2.1: `entries_per_thread = ⌈MaxBPUHistoryDepth / numThreads⌉`, with total SRAM depth and HistPtrWidth derivation.

### REV7-3: Circular buffer SRAM arbitration protocol detail

**Issue:** Section 5.2.3 states the arbitration priority (predict > commit) but does not specify the cycle-by-cycle protocol for single-ported SRAM contention. Implementers need to know what happens when predict and commit contend in the same cycle. (Identified by DS review M2, GLM review minor issue 2.)

**Validation:** ✅ Validated. The C++ code processes predict and commit sequentially within a single thread, so no contention exists in software. In hardware, these operations may arrive in the same cycle from different pipeline stages, requiring an explicit arbitration protocol.

**Change:** Added a cycle-by-cycle arbitration protocol table to Section 5.2.3, covering all four contention cases (predict+commit, predict only, commit only, neither) with a single-entry commit buffer for deferred commits.

### REV7-4: `indirectMispredicted` dead code note in Design Parameters

**Issue:** The `indirectMispredicted` stat is identified as dead code in Section 3.6 but is not mentioned in Section 6 (Design Parameters), where implementers look for parameter definitions. A note should be added to Section 6 to prevent implementing a dead counter. (Identified by DS review M4, GLM review minor issue 4.)

**Validation:** ✅ Validated. The stat is declared at [bpred_unit.hh:479](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L479) but never incremented in `bpred_unit.cc`. The `mispredictDueToPredictor` and `mispredictDueToBTBMiss` statistics ([bpred_unit.hh:455-456](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L455-L456)) provide the equivalent functionality and are incremented in `commitBranch()` ([bpred_unit.cc:363-367](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L363-L367)).

**Change:** Added a "Dead code note" paragraph after the Design Parameters table in Section 6, documenting that `indirectMispredicted` is dead code and must not be implemented as a HW counter, with cross-references to the existing misprediction attribution statistics.
