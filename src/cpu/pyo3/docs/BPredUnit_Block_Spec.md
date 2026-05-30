# BPredUnit — Block-Level Specification

**Block:** BPredUnit (Branch Predictor Unit)
**Scope:** Branch direction prediction, target resolution, speculative history management for the O3 CPU frontend
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.1, 2.17, 3.1.1, 3.3.21, 5.3)

---

## 1. Block Overview

The BPredUnit is the central branch prediction engine consumed by the BAC (Branch and Address Calculation) stage. It predicts both branch **direction** (taken/not-taken) and branch **target** (next PC), and maintains speculative predictor history that is updated speculatively on prediction, corrected on squash, and committed when instructions retire.

The BPredUnit is **not** a pipeline stage — it is a shared resource accessed by BAC (prediction, squash, update) and Fetch (placeholder insertion, BTB lookup). Its prediction latency sits on the **fetch critical path** because the predicted next-PC determines the following cycle's fetch address. All other operations (update, squash, history insertion) are off the critical path and may be registered.

The block encapsulates four sub-predictors:

| Sub-Predictor | Function | gem5 Class |
|---------------|----------|------------|
| **BTB** (Branch Target Buffer) | Detects branches, provides static target and instruction type | `BranchTargetBuffer` ([btb.hh](file:///home/cp/gem5/src/cpu/pred/btb.hh)) |
| **Conditional Predictor** | Predicts taken/not-taken for conditional branches | `ConditionalPredictor` ([conditional.hh](file:///home/cp/gem5/src/cpu/pred/conditional.hh)) |
| **Indirect Predictor** | Predicts targets for indirect branches/calls (not returns) | `IndirectPredictor` ([indirect.hh](file:///home/cp/gem5/src/cpu/pred/indirect.hh)) |
| **RAS** (Return Address Stack) | Pushes/pops return addresses for call/return pairs | `ReturnAddrStack` ([ras.hh](file:///home/cp/gem5/src/cpu/pred/ras.hh)) |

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

**Key rule:** The BTB is always consulted regardless of which sub-predictor provides the final target. In high-performance mode (`requiresBTBHit = true`), a BTB miss means the branch is invisible to the frontend — no RAS or indirect predictor operations occur. In low-end mode (`requiresBTBHit = false`), predecoding identifies branches, and RAS/indirect predictors operate independently of BTB hit status.

**TargetProvider priority** (highest to lowest):

| Priority | Provider | Condition |
|----------|----------|-----------|
| 1 | RAS | Return instruction, RAS non-empty, branch detected |
| 2 | Indirect | Indirect branch/call (not return), predicted taken, indirect predictor hit |
| 3 | BTB | BTB hit, predicted taken |
| 4 | NoTarget (fallthrough) | None of the above; `predTaken` forced to `false` |

**Source:** [bpred_unit.cc:120-332](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L120-L332) (`predict()` internal).

### 2.2 PredictorHistory Struct

Each predicted branch allocates a `PredictorHistory` object that captures the complete snapshot needed for later update or squash. The struct is defined at [bpred_unit.hh:272-363](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L272-L363).

| Field | Type | HW Equivalent | Description |
|-------|------|---------------|-------------|
| `seqNum` | `InstSeqNum` | SeqNum register | Instruction sequence number; used to match entries during squash and commit. HW implementations must ensure seqNum uniqueness across in-flight branches; aliasing causes incorrect squash/update matching. |
| `tid` | `ThreadID` (const) | Thread ID tag | Thread that owns this entry |
| `pc` | `Addr` (const) | PC register | PC of the branch instruction |
| `inst` | `StaticInstPtr` | Opcode/tag bits | Branch instruction object (for type queries and BTB update). In HW, replaced by `type`/`call`/`uncond` fields extracted at prediction time. |
| `type` | `BranchType` (const) | 3-bit enum | Branch classification (see BranchType table below). When `requiresBTBHit=false`, this field is supplied by the caller via `bpu_predict_branch_type` rather than derived from the BTB. |
| `call` | `bool` (const) | 1 bit | Instruction is a call |
| `uncond` | `bool` (const) | 1 bit | Instruction is unconditional control flow |
| `predTaken` | `bool` | 1 bit | Final prediction: taken or not-taken |
| `actuallyTaken` | `bool` | 1 bit | Actual direction (set at squash/commit). Used by RAS correction logic to determine whether to push (call) or pop (return). |
| `condPred` | `bool` | 1 bit | Raw conditional predictor output (before target-provider override) |
| `btbHit` | `bool` | 1 bit | BTB hit at prediction time |
| `targetProvider` | `TargetProvider` | 2-bit enum | Which sub-predictor provided the target |
| `resteered` | `bool` | 1 bit | Prediction overridden by a different predictor. **Note:** Currently unused in gem5 — initialized to `false` and never set to `true`. Reserved for future use. In HW, this bit may be omitted to save area; it carries no functional information in the current implementation. |
| `mispredict` | `bool` | 1 bit | Branch was mispredicted (set at squash, read at commit) |
| `target` | `unique_ptr<PCStateBase>` | PC register | Predicted target PC |
| `bpHistory` | `void*` | History pointer/index | Opaque pointer to conditional predictor checkpoint state |
| `indirectHistory` | `void*` | History pointer/index | Opaque pointer to indirect predictor checkpoint state |
| `rasHistory` | `void*` | History pointer/index | Opaque pointer to RAS checkpoint state |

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

**TargetProvider enum** ([BranchPredictor.py:63-68](file:///home/cp/gem5/src/cpu/pred/BranchPredictor.py#L63-L68)):

| Value | Name | Description |
|-------|------|-------------|
| 0 | `NoTarget` | No target available (fallthrough) |
| 1 | `BTB` | Target from BTB |
| 2 | `RAS` | Target from Return Address Stack |
| 3 | `Indirect` | Target from indirect predictor |

### 2.3 `predict()` — Branch Prediction

This is the primary prediction function. It is called by BAC when generating fetch targets. The function creates a `PredictorHistory`, consults sub-predictors in priority order, and returns the taken/not-taken decision.

**Gem5 public interface** ([bpred_unit.hh:97-98](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L97-L98)):
```cpp
bool predict(const StaticInstPtr &inst, const InstSeqNum &seqNum,
             PCStateBase &pc, ThreadID tid);
```

**Internal (private) overload** ([bpred_unit.hh:377-378](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L377-L378)):
```cpp
bool predict(const StaticInstPtr &inst, const InstSeqNum &seqNum,
             PCStateBase &pc, ThreadID tid, PredictorHistory* &bpu_history);
```

**Algorithm (pseudocode):**

```
predict(inst, seqNum, pc, tid):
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

    hist.actuallyTaken ← hist.predTaken
    pc ← hist.target

    // --- Speculative History Update ---
    // When speculativeHistUpdate=true, the conditional predictor's global/local
    // history registers are updated speculatively immediately. When false,
    // history is only updated at commit. The timing of this update affects
    // prediction accuracy vs. squash complexity.
    cPred->updateHistories(tid, hist.pc, hist.uncond, hist.predTaken,
                           hist.target.instAddr(), hist.inst, hist.bpHistory)
    if iPred:
        iPred->update(tid, seqNum, hist.pc, false, hist.predTaken,
                      *hist.target, hist.type, hist.indirectHistory)

    // Push into per-thread history queue
    predHist[tid].push_front(hist)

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
4. **ras->commit()** — Commit RAS state (handle mispredict case).
5. **BTB update** — If `actuallyTaken && !updateBTBAtSquash`, install/update the branch target in the BTB via `updateBTB()`.

### 2.5 `squash()` — Squash Recovery

Two overloads exist. Both are called by BAC to undo speculative state after a misprediction. The two overloads serve fundamentally different purposes and must be distinguished by the squash interface signals.

#### 2.5.1 Squash without correction (simple squash)

```cpp
void squash(const InstSeqNum &squashed_sn, ThreadID tid);
```

Squashes all history entries younger than `squashed_sn` (i.e., `seqNum > squashed_sn`) by walking from front (newest) to back. Calls `squashHistory()` on each entry and removes it from the deque. No correction is applied to the squashed branch itself — this is used when the pipeline is flushed without a specific branch correction (e.g., syscall, drain).

**Source:** [bpred_unit.cc:402-423](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L402-L423).

#### 2.5.2 Squash with correction (corrective squash)

```cpp
void squash(const InstSeqNum &squashed_sn, const PCStateBase &corr_target,
            bool actually_taken, ThreadID tid, bool from_commit=true);
```

This is the primary squash entry point for branch mispredictions. It:

1. Calls `squash(squashed_sn, tid)` to remove all younger entries.
2. Locates the squashed branch itself (`predHist[tid].front()` with matching seqNum).
3. Records the correction: `hist.mispredict ← true`, `hist.actuallyTaken ← actually_taken`, `hist.target ← corr_target`.
4. **Corrects the conditional predictor** via `cPred->update()` with `squash=true` — this restores speculative history state (global/local history registers) to the checkpoint taken at prediction time, then replays the correct direction.
5. **Corrects the indirect predictor** via `iPred->update()` with `squash=true`.
6. **Corrects the RAS** — the correction logic uses `actuallyTaken` to determine whether the branch should have modified the RAS, then reconciles with whether the RAS was actually modified at prediction time. There are two cases requiring correction (a third case — actually taken with RAS already modified, or not taken with no RAS modification — requires no correction):
   - **Actually taken, no RAS history** (`actuallyTaken && rasHistory == nullptr`): The branch was taken but the RAS was not modified at prediction time. If the branch is a return, the RAS must be popped (the return should have consumed a RAS entry). If the branch is a call, the correct return address must be pushed. The return address is computed via `buildRetPC(corr_target, corr_target)` with an optional size adjustment: if `inst->size()` is non-zero, the return address is set to `pc + inst->size()`, overriding the `buildRetPC` result. This size adjustment accounts for variable-length ISAs where `buildRetPC` may not produce the correct next-instruction address.
   - **Not taken, but RAS was modified** (`!actuallyTaken && rasHistory != nullptr`): The branch was not taken but the RAS was speculatively modified at prediction time. The RAS must be squashed to undo the incorrect push/pop.
7. **BTB update at squash** — If `actually_taken && updateBTBAtSquash`, update the BTB immediately instead of waiting for commit. This trades potential BTB pollution (wrong-path branches) for earlier BTB training.

The `from_commit` parameter indicates whether the squash originates from the commit stage or an earlier pipeline stage (decode). It is used only for statistics attribution (`earlyResteers` stat) and does not affect functional behavior.

**Source:** [bpred_unit.cc:460-589](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L460-L589).

### 2.6 `squashHistory()` — Single History Entry Squash

```cpp
void squashHistory(ThreadID tid, PredictorHistory* &bpu_history);
```

Squashes a single predictor history entry. Reverts all sub-predictor speculative state associated with that entry:

1. If `rasHistory` is non-null → `ras->squash(tid, rasHistory)`.
2. If `iPred` is non-null → `iPred->squash(tid, seqNum, indirectHistory)`. Note: the C++ code checks `if (iPred)` rather than `if (indirectHistory)` — it calls `iPred->squash()` even when `indirectHistory` is null, relying on the indirect predictor to handle null pointers gracefully.
3. Always → `cPred->squash(tid, bpHistory)` (deletes the bpHistory pointer).
4. Deletes the `PredictorHistory` object and sets the pointer to `nullptr`.

**Source:** [bpred_unit.cc:427-457](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L427-L457).

### 2.7 `squashBpuHistories()` — Squash All Histories (BAC-level)

```cpp
void BAC::squashBpuHistories(ThreadID tid);
```

This is a BAC-level method (not a BPredUnit method) that iterates over the FTQ in reverse order and calls `bpu->squashHistory()` on every entry with a non-null `bpuHistory`. It is used in the decoupled frontend to clear all speculative BPU state when the pipeline is flushed (e.g., on commit squash, decode squash, fetch squash, drain, or complex-instruction handling).

**Flow:**

```
squashBpuHistories(tid):
    ftq->forAllBackward(tid, [](ft):
        if ft.bpuHistory != nullptr:
            bpu->squashHistory(tid, ft.bpuHistory)
            ft.bpuHistory ← nullptr
    )
```

**Call sites in BAC** ([bac.cc](file:///home/cp/gem5/src/cpu/o3/bac.cc)):
- Commit squash ([bac.cc:300](file:///home/cp/gem5/src/cpu/o3/bac.cc#L300))
- Decode squash ([bac.cc:343](file:///home/cp/gem5/src/cpu/o3/bac.cc#L343))
- Fetch squash ([bac.cc:367](file:///home/cp/gem5/src/cpu/o3/bac.cc#L367))
- Drain stall ([bac.cc:388](file:///home/cp/gem5/src/cpu/o3/bac.cc#L388))
- Complex instruction handling ([bac.cc:815](file:///home/cp/gem5/src/cpu/o3/bac.cc#L815), [bac.cc:840](file:///home/cp/gem5/src/cpu/o3/bac.cc#L840))

**Source:** [bac.cc:464-481](file:///home/cp/gem5/src/cpu/o3/bac.cc#L464-L481).

### 2.8 `branchPlaceholder()` — Non-Branch Placeholder

```cpp
void branchPlaceholder(ThreadID tid, Addr pc, bool uncond, void * &bp_history);
```

Used by the **decoupled frontend** when Fetch pre-decodes an instruction that turns out to be a branch but was not detected by the BTB at prediction time. This function creates a placeholder history entry without updating any internal BPU state. It delegates directly to the conditional predictor:

```
cPred->branchPlaceholder(tid, pc, uncond, bp_history)
```

If the branch turns out to be wrong, the normal squash mechanism will correct it. This function does **not** allocate a `PredictorHistory` — the history object is created separately and may be inserted into the BPU via `insertPredictorHistory()` later.

The function returns the conditional predictor's history checkpoint via the `bp_history` output parameter. In the HW interface, this is conveyed by the `bpu_placeholder_resp_hist` response signal.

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
| `BTBLookup` | `const PCStateBase* BTBLookup(ThreadID tid, PCStateBase &pc)` | Returns `btb->lookup(tid, pc.instAddr())` — predicted target (or null) |
| `BTBGetInst` | `const StaticInstPtr BTBGetInst(ThreadID tid, Addr pc)` | Returns `btb->getInst(tid, pc)` — static instruction info from BTB (branch type, opcode). **HW note:** This method returns a `StaticInstPtr` (a reference-counted pointer to a decoded instruction object). In hardware, storing full decoded instruction objects in the BTB is infeasible; the BTB should store only the branch type and opcode/tag bits needed for prediction. The `BTBGetInst` functionality is subsumed by the `bpu_btb_lookup_inst_type` signal. |
| `BTBUpdate` | `void BTBUpdate(ThreadID tid, Addr pc, const PCStateBase &target)` | Updates BTB with resolved target via `btb->update(tid, pc, target)` |

**Source:** [bpred_unit.hh:136-182](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L136-L182).

### 2.11 Internal `updateBTB()` — BTB Update with Branch Metadata

This is an internal (non-public) method used by `commitBranch()` and `squash()` to update the BTB with additional branch metadata. It differs from the public `BTBUpdate()` wrapper by passing branch type and instruction info to the BTB, and by performing statistics tracking and BTB-miss attribution.

```cpp
void updateBTB(ThreadID tid, PredictorHistory *&bpu_history);
```

**Behavior** ([bpred_unit.cc:591-615](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L591-L615)):

1. If `!requiresBTBHit`: skip BTB update for returns (RAS handles them) and for indirect branches when an indirect predictor is available.
2. If `!hist->btbHit`: increment `BTBMispredicted` stat; if also `hist->condPred`, increment `predTakenBTBMiss`.
3. Call `btb->update(tid, pc, target, type, inst)` — note the 5-parameter overload that includes branch type and instruction metadata, unlike the 3-parameter public `BTBUpdate()`.
4. Call `btb->incorrectTarget(pc, type)` to track target misprediction.

**Source:** [bpred_unit.hh:401](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L401), [bpred_unit.cc:591-615](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L591-L615).

### 2.12 Speculative History Management

The BPU maintains speculative history state that must be:
- **Updated speculatively** on every prediction (`cPred->updateHistories()`, `iPred->update()`). The timing of this update is governed by the `speculativeHistUpdate` configuration parameter. When `true` (default), history registers are updated immediately at prediction time, enabling more accurate subsequent predictions but requiring careful rollback on squash. When `false`, history is only updated at commit, simplifying squash but reducing prediction accuracy for in-flight branches.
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

The destructor of `PredictorHistory` asserts that all three history pointers (`bpHistory`, `indirectHistory`, `rasHistory`) are `nullptr`, ensuring sub-predictor state is properly cleaned up before deallocation.

---

## 3. Interfaces

### 3.1 BAC ↔ BPredUnit Signal Bundle

This interface is defined in Section 3.3.21 of the parent spec. All signals between BAC and BPredUnit.

The interface is organized into four distinct groups: **Prediction** (BAC→BPU request, BPU→BAC response), **Update** (commit-time training), **Squash** (speculative state recovery), and **Auxiliary** (placeholder, insert, BTB lookup). Update and squash are separate operations with different semantics: update trains predictor tables with committed ground truth; squash restores speculative state after a misprediction. They must not be conflated.

#### 3.1.1 BAC → BPredUnit (Request)

| Signal | Width | Critical? | Group | Description | gem5 Method |
|--------|-------|-----------|-------|-------------|-------------|
| `bpu_predict_req_valid` | 1 | **Yes** | Prediction | Request branch prediction | `predict()` |
| `bpu_predict_pc` | AddrWidth | **Yes** | Prediction | PC to predict | `predict()` parameter |
| `bpu_predict_seqnum` | SeqNumWidth | **Yes** | Prediction | Instruction sequence number for history tracking | `predict()` parameter |
| `bpu_predict_tid` | ThreadIdWidth | **Yes** | Prediction | Thread ID | `predict()` parameter |
| `bpu_predict_branch_type` | BranchTypeWidth | **Yes** | Prediction | Branch type from predecoding (used when `requiresBTBHit=false` to identify branches without BTB) | `getBranchType(inst)` |
| `bpu_update_valid` | 1 | No | Update | Commit branches up to this sequence number | `update()` |
| `bpu_update_done_seqnum` | SeqNumWidth | No | Update | Sequence number up to which all branches are committed | `update()` parameter `done_sn` |
| `bpu_update_tid` | ThreadIdWidth | No | Update | Thread ID | `update()` parameter |
| `bpu_squash_valid` | 1 | No | Squash | Squash predictor state | `squash()` |
| `bpu_squash_type` | 1 | No | Squash | Squash type: `0` = simple squash (no correction), `1` = corrective squash (with direction and target correction). Distinguishes the two `squash()` overloads. | `squash()` overload selection |
| `bpu_squash_tid` | ThreadIdWidth | No | Squash | Thread to squash | `squash()` parameter |
| `bpu_squash_seqnum` | SeqNumWidth | No | Squash | Sequence number of squashing instruction | `squash()` parameter |
| `bpu_squash_target` | AddrWidth | No | Squash | Correct target PC after squash (valid only when `bpu_squash_type=1`) | `squash()` parameter `corr_target` |
| `bpu_squash_taken` | 1 | No | Squash | Actual branch direction at squash (valid only when `bpu_squash_type=1`). Required for RAS correction: determines whether to push (call taken) or pop (return taken) the RAS. | `squash()` parameter `actually_taken` |
| `bpu_squash_from_commit` | 1 | No | Squash | Whether the squash originates from commit (vs. decode). Used for statistics only. | `squash()` parameter `from_commit` |

#### 3.1.2 BPredUnit → BAC (Response)

| Signal | Width | Critical? | Group | Description | gem5 Method |
|--------|-------|-----------|-------|-------------|-------------|
| `bpu_predict_resp_valid` | 1 | **Yes** | Prediction | Prediction result valid | `predict()` return |
| `bpu_predict_taken` | 1 | **Yes** | Prediction | Branch predicted taken | `predict()` return |
| `bpu_predict_target` | AddrWidth | **Yes** | Prediction | Predicted target PC | `predict()` output via `pc` parameter |
| `bpu_predict_is_branch` | 1 | **Yes** | Prediction | BTB hit — instruction is a branch | `btbHit` field |
| `bpu_predict_branch_type` | BranchTypeWidth | **Yes** | Prediction | Type of branch | `type` field (3 bits) |
| `bpu_predict_hist` | HistPtrWidth | **Yes** | Prediction | History anchor/index for rollback | History pointer/index |
| `bpu_placeholder_resp_hist` | HistPtrWidth | No | Placeholder | History index returned by `branchPlaceholder()` | `branchPlaceholder()` output `bp_history` |

> **Note on `HistPtrWidth` vs parent spec's `HistWidth`:** The parent spec ([HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) Section 3.1.1) uses the generic term `HistWidth` for `ftq_bpred_hist`. This block spec uses `HistPtrWidth` to be explicit about the anchor/index encoding adopted in Section 5.3 of the parent spec (Option 1). `HistPtrWidth = log2(MaxBPUHistoryDepth + 1)` bits. The two terms refer to the same signal; `HistPtrWidth` is the concrete width under the anchor/index encoding choice. To maintain consistency with the parent spec, the signal name `ftq_bpred_hist` uses `HistWidth`, while the internal BPU encoding uses `HistPtrWidth`.

### 3.2 BTB Lookup Signals

| Signal | Width | Direction | Critical? | Description | gem5 Method |
|--------|-------|-----------|-----------|-------------|-------------|
| `bpu_btb_lookup_req_valid` | 1 | BAC→BPU | **Yes** | BTB lookup request | `BTBValid(tid, pc)` ([bpred_unit.hh:136](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L136)) |
| `bpu_btb_lookup_pc` | AddrWidth | BAC→BPU | **Yes** | PC to look up in BTB | `BTBValid()` parameter |
| `bpu_btb_lookup_resp_valid` | 1 | BPU→BAC | **Yes** | BTB has an entry for this PC | `BTBValid()` return |
| `bpu_btb_lookup_inst_type` | BranchTypeWidth | BPU→BAC | **Yes** | Branch instruction type from BTB | `BTBGetInst(tid, pc)` ([bpred_unit.hh:166](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L166)) |

### 3.3 Squash History Signals

| Signal | Width | Direction | Critical? | Description | gem5 Method |
|--------|-------|-----------|-----------|-------------|-------------|
| `bpu_squash_history_valid` | 1 | BAC→BPU | No | Roll back speculative predictor history | `squashHistory(tid, history)` ([bpred_unit.cc:428](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L428)) |
| `bpu_squash_history_anchor` | HistPtrWidth | BAC→BPU | No | Anchor/index identifying the history point to roll back to | `squashHistory()` parameter |

### 3.4 Fetch Placeholder Signals

| Signal | Width | Direction | Critical? | Description | gem5 Method |
|--------|-------|-----------|-----------|-------------|-------------|
| `bpu_placeholder_valid` | 1 | Fetch→BPU | No | Allocate placeholder history for non-branch instruction | `branchPlaceholder(tid, pc, uncond, bp_history)` ([bpred_unit.cc:618](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L618)) |
| `bpu_placeholder_pc` | AddrWidth | Fetch→BPU | No | PC of the non-branch instruction | `branchPlaceholder()` parameter |
| `bpu_placeholder_is_uncond` | 1 | Fetch→BPU | No | Whether the instruction is unconditional control | `branchPlaceholder()` parameter |
| `bpu_placeholder_resp_hist` | HistPtrWidth | BPU→Fetch | No | History index returned by placeholder allocation | `branchPlaceholder()` output `bp_history` |

### 3.5 Insert History Signals

| Signal | Width | Direction | Critical? | Description | gem5 Method |
|--------|-------|-----------|-----------|-------------|-------------|
| `bpu_insert_history_valid` | 1 | BAC→BPU | No | Insert a newly allocated history entry | `insertPredictorHistory(tid, bpu_history)` ([bpred_unit.cc:115](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L115)) |
| `bpu_insert_history_ptr` | HistPtrWidth | BAC→BPU | No | Pointer/index to the history entry to insert | `insertPredictorHistory()` parameter |

### 3.6 Critical vs Non-Critical Path Summary

| Path Category | Signals | Timing Requirement |
|---------------|---------|-------------------|
| **Critical (prediction)** | `bpu_predict_req_*`, `bpu_predict_resp_*`, `bpu_btb_lookup_*` | Must complete within 1 cycle or be pipelined with FTQ absorbing latency |
| **Non-critical (training)** | `bpu_update_*` | May be registered (multi-cycle); does not affect fetch throughput |
| **Non-critical (recovery)** | `bpu_squash_*`, `bpu_squash_history_*`, `bpu_insert_history_*`, `bpu_placeholder_*` | May be registered (multi-cycle); BAC redirects frontend immediately, BPU cleanup proceeds in parallel |

---

## 4. Timing

### 4.1 Prediction Path (Critical)

```
Cycle N:     BAC asserts bpu_predict_req_valid, bpu_predict_pc
             ↓ combinational
Cycle N:     BPredUnit:
               BTB lookup ──────────────┐
               cPred->lookup() ─────────┤ (parallel with BTB)
               RAS peek ────────────────┤ (parallel only when branch type
               iPred->lookup() ─────────┘  is known without BTB, e.g.
                                             requiresBTBHit=false)
               Target mux + direction mux
             ↓
Cycle N (or N+1): bpu_predict_resp_valid, bpu_predict_taken, bpu_predict_target
                   visible to BAC / FTQ
```

- **Single-cycle implementation:** When `requiresBTBHit=false`, all sub-predictor lookups (BTB, cPred, RAS, iPred) can proceed in parallel because branch type is known from predecoding (supplied via `bpu_predict_branch_type`). When `requiresBTBHit=true`, RAS and iPred lookups depend on the BTB result (branch type and hit status), so they start after BTB returns; only BTB and cPred lookups are truly parallel. In this mode, RAS access is two-phase: phase 1 checks BTB for branch type, phase 2 performs the RAS push/pop based on the BTB-provided type. This adds one cycle of latency to RAS-dependent predictions unless the BTB lookup is fast enough to feed the RAS in the same cycle.
- **Pipelined implementation:** If sub-predictor lookups cannot close in one cycle, the response is registered (available in cycle N+1). The FTQ absorbs this latency — BAC generates a fetch target one cycle later, but the pipeline throughput is unaffected because the FTQ decouples prediction from fetch.
- Per Section 4 of the parent spec: "BAC↔BPredUnit | prediction request/response | **Combinational** (same-cycle request, registered for multi-cycle BPU)".

### 4.2 Update Path (Non-Critical)

The `update()` / `commitBranch()` path operates at commit bandwidth and is fully off the critical path. It can be registered without performance impact:

```
Cycle M:     Commit asserts bpu_update_valid, bpu_update_done_seqnum, bpu_update_tid
             ↓ registered (1+ cycles)
Cycle M+K:   BPredUnit walks predHist, trains cPred, iPred, RAS, BTB
```

The update latency `K` is implementation-defined. Multiple outstanding updates may be pipelined if the sub-predictors support it.

### 4.3 Squash Path (Non-Critical)

Squash signals travel on the backward control bus, which is combinational in the parent spec. However, the BPU's internal squash processing (walking the history deque, reverting sub-predictor state) is multi-cycle and does not need to complete in the same cycle as the squash signal assertion. The critical part is that BAC redirects the frontend immediately; the BPU's internal cleanup can proceed in parallel.

```
Cycle S:     bpu_squash_valid, bpu_squash_type, bpu_squash_seqnum asserted
             (if bpu_squash_type=1: bpu_squash_target, bpu_squash_taken also valid)
             ↓ BAC redirects frontend immediately
Cycle S+1..S+K: BPredUnit walks predHist, calls squashHistory() per entry
                 (if corrective: also corrects cPred, iPred, RAS for the mispredicted branch)
```

### 4.4 Speculative History Update Timing

The `speculativeHistUpdate` parameter controls when the conditional predictor's history registers (global history, local history) are updated:

- **`speculativeHistUpdate = true` (default):** History registers are updated speculatively in `predict()` via `cPred->updateHistories()`. This means subsequent predictions see the updated history immediately, improving accuracy. On squash, `cPred->squash()` must restore the history to the checkpoint. The speculative update occurs in the same cycle as the prediction (on the critical path for history-dependent predictors), but since it writes to a register rather than an SRAM, it typically does not add latency.
- **`speculativeHistUpdate = false`:** History registers are only updated at commit time in `commitBranch()` via `cPred->update()`. This eliminates the need for speculative history rollback on squash, but reduces prediction accuracy for in-flight branches because the history does not reflect recent predictions.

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
| `instShiftAmt` | `params.instShiftAmt` | `unsigned` | Number of bits to shift instruction addresses for predictor indexing. For fixed-width ISAs (Arm, RISC-V), set to `log2(instruction_width_in_bytes)` (e.g., 2 for 4-byte instructions) since the low bits are always zero. For variable-length ISAs (x86), set to 0. This parameter is propagated to all sub-predictors. |
| `speculativeHistUpdate` | `params.speculativeHistUpdate` | `bool` | If `true` (default), conditional predictor history registers are updated speculatively at prediction time. If `false`, history is only updated at commit. Affects prediction accuracy vs. squash complexity trade-off. Propagated to `ConditionalPredictor` and `TAGE` sub-predictors. |
| `takenOnlyHistory` | `params.takenOnlyHistory` | `bool` | If `true`, the global history register is built only from taken branches (2-bit counters) instead of direction history from all branches. Widely implemented in modern server CPUs. Propagated to `TAGE` sub-predictors. |
| `MaxBPUHistoryDepth` | (implicit) | `unsigned` | Maximum number of in-flight predictor history entries per thread. Determines `HistPtrWidth = log2(MaxBPUHistoryDepth + 1)`. Bounds the history checkpoint SRAM depth. In gem5 the deque is unbounded; a hardware implementation must define this. |
| `btb` | `params.btb` | `BranchTargetBuffer*` | BTB sub-predictor instance. Size, associativity, and replacement policy are configured separately. |
| `ras` | `params.ras` | `ReturnAddrStack*` | RAS sub-predictor instance. Stack depth (typically 16–32 entries) is configured separately. |
| `conditionalBranchPred` | `params.conditionalBranchPred` | `ConditionalPredictor*` | Conditional predictor instance (e.g., TAGE, gshare, bimodal). |
| `indirectBranchPred` | `params.indirectBranchPred` | `IndirectPredictor*` | Indirect predictor instance. May be `nullptr` if indirect prediction is not supported. |

---

## 7. gem5 Deviations

A hardware implementation must deviate from the gem5 software model in the following ways:

### 7.1 Anchor/Index History Encoding (instead of pointer-based)

**gem5 approach:** `PredictorHistory` contains `void*` opaque pointers (`bpHistory`, `indirectHistory`, `rasHistory`) that point to dynamically allocated objects managed by each sub-predictor. The FTQ stores a `PredictorHistory*` raw pointer. History traversal uses pointer comparison.

**HW approach (this spec):** Per Section 5.3 of the parent spec, the FTQ entry carries only a `HistPtrWidth`-bit anchor/index. The BPU maintains a fixed-depth checkpoint SRAM. Each history entry is assigned a monotonically increasing (modular) index. Squash rewinds to the anchor; the BPU replays or restores from checkpoint. The `void*` pointers become checkpoint SRAM indices within each sub-predictor.

### 7.2 Fixed-Width History Encoding

**gem5 approach:** `PredictorHistory` is a variable-size struct containing a `StaticInstPtr` (shared pointer to an instruction object), a `unique_ptr<PCStateBase>`, and three `void*` pointers. The struct is heap-allocated and managed through C++ ownership semantics (delete in squash/commit, assert in destructor).

**HW approach:** Replace with a fixed-width record in a circular buffer SRAM:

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
| `resteered` | 1 bit | Was resteered (currently unused in gem5; may be omitted in HW) |
| `mispredict` | 1 bit | Was mispredicted |
| `target` | `AddrWidth` bits | Predicted target PC |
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

### 7.6 Sub-Predictor Decoupling

**gem5 approach:** Sub-predictors (`cPred`, `iPred`, `ras`, `btb`) are C++ objects accessed via virtual method calls. The BPredUnit orchestrates them in sequence within `predict()`.

**HW approach:** Sub-predictors are independent SRAM-based blocks with parallel lookup ports. The BPredUnit's role is reduced to: (1) arbitrating target-provider priority, (2) managing the history checkpoint buffer, and (3) routing update/squash signals to the correct sub-predictor. The prediction critical path is the union (not sum) of the sub-predictor lookup latencies, as all lookups happen in parallel.
