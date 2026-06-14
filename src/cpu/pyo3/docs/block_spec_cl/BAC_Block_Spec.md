# BAC (Branch and Address Calculation) — Block Specification

> **Parent spec:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [FTQ_Block_Spec.md](FTQ_Block_Spec.md), [Fetch_Block_Spec.md](Fetch_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/bac.hh`, `src/cpu/o3/bac.cc`

---

## 1. Interfaces and Signals

### 1.1 BAC → FTQ: `bac_to_ftq` (Registered, 1-cycle)

Carries finalized fetch target entries from BAC to FTQ for enqueue. Decoupled mode only.

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_entry_valid` | 1 | Fetch target entry is valid this cycle |
| `ftq_seqnum` | FTSeqNumWidth | Fetch target sequence number |
| `ftq_tid` | ThreadIdWidth | Thread ID |
| `ftq_start_pc` | AddrWidth | Start PC of the fetch target |
| `ftq_end_pc` | AddrWidth | End PC of the fetch target |
| `ftq_pred_target` | AddrWidth | Predicted target PC. Always populated by BAC before insertion. Consumed by Fetch only when `ftq_is_branch == 1` |
| `ftq_is_branch` | 1 | Fetch target ends with a branch |
| `ftq_branch_taken` | 1 | Exit branch predicted taken |
| `ftq_bb_idx` | BasicBlockIdxWidth | Universal checkpoint index into StorageManager SRAM arrays |

Notes:
- `bpu_history_valid` is not carried on this interface — it is implicitly `1` at insertion.
- `end_pc` is always valid at insertion (BAC finalizes before inserting).

### 1.2 BAC → FTQ: Control Signals (Combinational)

Direct method-call style control signals from BAC to FTQ.

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_squash[MaxThreads]` | MaxThreads | Squash all entries for a thread. Called after `squashBpuHistories()` |
| `ftq_lock[MaxThreads]` | MaxThreads | Lock FTQ for a thread. From BAC pre-decode mismatch (Cases 2, 3) |
| `ftq_clear_head_history[MaxThreads]` | MaxThreads | Clear `bb_idx` and `bpu_history_valid` on head entry. From `updatePreDecode()` normal match |
| `ftq_anchor_req[MaxThreads]` | MaxThreads | Request oldest BPU anchor `bb_idx` for `squashBpuHistories()` |
| `ftq_reset[MaxThreads]` | MaxThreads | Reset FTQ to Valid (empty). Called during `clearStates()` / thread init |

### 1.3 FTQ → BAC: Status Signals (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_full[MaxThreads]` | MaxThreads | Per-thread queue full. BAC enters FTQFull state |
| `ftq_ready[MaxThreads]` | MaxThreads | Per-thread FTQ is ready (`ftqStatus != Invalid`). BAC gates prediction on this |
| `ftq_locked[MaxThreads]` | MaxThreads | Per-thread FTQ is in Locked state. BAC enters FTQLocked state |
| `ftq_anchor_idx` | BasicBlockIdxWidth | The `bb_idx` of the oldest entry with `bpu_history_valid == 1` |

### 1.4 Fetch → BAC: `bac_resteer` (Registered, 1-cycle)

Fetch-initiated redirect on misprediction or PC mismatch. Uses acknowledgment to prevent multiple outstanding resteers per thread.

**Fetch → BAC (resteer request):**

| Signal | Width | Description |
|--------|-------|-------------|
| `bac_resteer_req_valid` | 1 | Redirect BAC to a new PC |
| `bac_resteer_req_pc` | AddrWidth | New PC to redirect to |
| `bac_resteer_req_tid` | ThreadIdWidth | Thread being resteered |
| `bac_resteer_req_invalidate_ftq` | 1 | Also invalidate the FTQ (always `1` in hardware) |

**BAC → Fetch (resteer acknowledgment):**

| Signal | Width | Description |
|--------|-------|-------------|
| `bac_resteer_ack` | 1 | BAC has processed the redirect |

Protocol: Fetch asserts `bac_resteer_req_valid` on cycle N; BAC processes squash on cycle N+1 and asserts `bac_resteer_ack`; BAC returns to Running on cycle N+2.

### 1.5 Fetch ↔ BAC: `updatePC` (Combinational, same-cycle)

Queries BAC for the predicted next PC on each pre-decoded instruction. Combinational within the Fetch stage boundary. The `updatepc_inst` signal from Fetch carries the instruction opcode; BAC decomposes it internally into the fields below for hardware access.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `updatepc_inst` | OpcodeWidth | Fetch → BAC | Current instruction's static opcode and PC (decomposed into fields below for HW) |
| `updatepc_inst_pc` | AddrWidth | Fetch → BAC | Current instruction PC |
| `updatepc_inst_is_control` | 1 | Fetch → BAC | Instruction is a control flow instruction |
| `updatepc_inst_is_last_microop` | 1 | Fetch → BAC | Instruction is the last micro-op |
| `updatepc_inst_branch_type` | BranchTypeWidth | Fetch → BAC | Pre-decoded branch type |
| `updatepc_inst_size` | InstSizeWidth | Fetch → BAC | Instruction size in bytes |
| `updatepc_fetch_pc` | AddrWidth | Fetch → BAC | Current fetch PC |
| `updatepc_ft_ptr` | BasicBlockIdxWidth | Fetch → BAC | Current FTQ entry `bb_idx` |
| `updatepc_pred_taken` | 1 | BAC → Fetch | Branch predicted taken |
| `updatepc_next_pc` | AddrWidth | BAC → Fetch | Predicted next PC (valid when `updatepc_pred_taken`) |

### 1.6 Fetch ↔ BAC: `updatePreDecode` (Combinational, same-cycle)

Reconciles pre-decoded instruction type with BPU prediction. Called after `updatePC` within F5 stage. Decoupled mode only.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `upd_predec_bb_idx` | BasicBlockIdxWidth | Fetch → BAC | `bb_idx` from current FTQ head entry |
| `upd_predec_branch_type` | BranchTypeWidth | Fetch → BAC | Pre-decoded branch type |
| `upd_predec_is_branch` | 1 | Fetch → BAC | Pre-decoded instruction is a branch |
| `upd_predec_pc` | AddrWidth | Fetch → BAC | PC of the pre-decoded instruction |
| `upd_predec_ftq_cleared` | 1 | BAC → Fetch | FTQ entry's `bb_idx` cleared (Cases 1, 4) |
| `upd_predec_squash_required` | 1 | BAC → Fetch | `squashBpuHistories()` + FTQ lock required (Cases 2, 3) |
| `upd_predec_new_bb_idx` | BasicBlockIdxWidth | BAC → Fetch | New `bb_idx` allocated by `predict()` (Cases 2–4) |
| `upd_predec_pred_taken` | 1 | BAC → Fetch | New prediction result (Cases 2–4) |
| `upd_predec_pred_target` | AddrWidth | BAC → Fetch | New predicted target (Cases 2–4) |

### 1.7 Backward Control Bus → BAC (Registered)

Squash and redirect signals from downstream pipeline stages.

**Commit → BAC:**

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_commit_squash[MaxThreads]` | MaxThreads | Commit-initiated squash (mispredict or trap) |
| `bc_commit_pc[MaxThreads]` | AddrWidth | Corrected PC after mispredict/trap |
| `bc_mispredict_inst[MaxThreads]` | 1 | Non-null = branch mispredict (corrective squash); null = trap (simple squash) |
| `bc_done_seqnum[MaxThreads]` | SeqNumWidth | Latest retired/squashed seqNum. Triggers BPU training |
| `bc_branch_taken[MaxThreads]` | 1 | Actual branch direction for corrective squash |

**Decode → BAC:**

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_decode_squash[MaxThreads]` | MaxThreads | Decode-detected mispredict squash |
| `bc_decode_next_pc[MaxThreads]` | AddrWidth | Corrected PC from decode-detected mispredict |
| `bc_decode_branch_mispredict[MaxThreads]` | 1 | Corrective vs. simple squash |
| `bc_decode_branch_taken[MaxThreads]` | 1 | Actual branch direction |
| `bc_decode_done_seqnum[MaxThreads]` | SeqNumWidth | Sequence number of decode-squashed instruction |

**Drain stall:**

| Signal | Width | Description |
|--------|-------|-------------|
| `stalls_drain[MaxThreads]` | MaxThreads | Pipeline drain request. BAC enters Idle |

### 1.8 BAC ↔ BPredUnit (Mixed)

BAC owns the BPU and acts as the interface layer between the pipeline and the branch predictor.

**Prediction request (BAC → BPU):**

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `bpu_predict_req_valid` | 1 | Combinational | Prediction request valid |
| `bpu_predict_pc` | AddrWidth | Combinational | PC to predict |
| `bpu_predict_tid` | ThreadIdWidth | Combinational | Thread ID |
| `bpu_predict_req_branch_type` | BranchTypeWidth | Combinational | Branch type hint (from BTB hit) |

**Prediction response (BPU → BAC):**

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `bpu_predict_resp_valid` | 1 | Registered | Prediction result valid |
| `bpu_predict_taken` | 1 | Registered | Branch predicted taken |
| `bpu_predict_target` | AddrWidth | Registered | Predicted target PC |
| `bpu_predict_bb_idx` | BasicBlockIdxWidth | Registered | Allocated checkpoint index |
| `bpu_hist_full` | 1 | Registered | History buffer full (back-pressure) |

**Update / training (BAC → BPU, non-critical):**

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_update_valid` | 1 | BPU training update valid |
| `bpu_update_bb_idx` | BasicBlockIdxWidth | Checkpoint index to update |
| `bpu_update_tid` | ThreadIdWidth | Thread ID |

**Squash (BAC → BPU, recovery):**

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_squash_valid` | 1 | BPU squash valid |
| `bpu_squash_type` | 1 | 0 = Simple, 1 = Corrective (RAS correction needed) |
| `bpu_squash_bb_idx` | BasicBlockIdxWidth | Checkpoint to squash to |
| `bpu_squash_tid` | ThreadIdWidth | Thread ID |
| `bpu_squash_target` | AddrWidth | Corrected target (corrective only) |
| `bpu_squash_taken` | 1 | Actual direction (corrective only) |

**Squash history / bulk (BAC → BPU):**

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_squash_history_valid` | 1 | Bulk history squash valid |
| `bpu_squash_history_tid` | ThreadIdWidth | Thread ID |
| `bpu_squash_history_oldest_anchor` | BasicBlockIdxWidth | Oldest `bb_idx` with `bpu_history_valid == 1` |

---

## 2. Internal Data Structures

### 2.1 Per-Thread State

| Structure | Width | Description |
|-----------|-------|-------------|
| `bacPC[tid]` | AddrWidth | Current fetch target generation address. Updated by `generateFetchTargets()` and `squash()` |
| `bacStatus[tid]` | 3-bit enum | Thread status: `Idle=0`, `Running=1`, `Squashing=2`, `Blocked=3`, `FTQFull=4`, `FTQLocked=5` |
| `stalls_drain[tid]` | 1 | Pipeline drain request. Active high |
| `target_set[tid]` | 1 | Flag for multi-branch microcoded instruction path (Case 3) |

### 2.2 FTQ Entry Structure (Reference)

FTQ entries are written by BAC and stored in the FTQ. See [FTQ_Block_Spec.md](FTQ_Block_Spec.md) for full details.

| Field | Width | Description |
|-------|-------|-------------|
| `start_pc` | AddrWidth | First instruction address |
| `end_pc` | AddrWidth | Last instruction address |
| `pred_target` | AddrWidth | Predicted next PC |
| `is_branch` | 1 | Fetch target ends with branch |
| `branch_taken` | 1 | Branch predicted taken |
| `bb_idx` | BasicBlockIdxWidth | Universal checkpoint index |
| `bpu_history_valid` | 1 | Valid BPU history anchor. Implicitly `1` at insertion |

### 2.3 BPU StorageManager Structures (External to BAC)

Managed by BPredUnit. BAC accesses them via `bb_idx` index. See [Frontend_Block_Spec.md](Frontend_Block_Spec.md) Section 2 for full details.

| Structure | Description | BAC Usage |
|-----------|-------------|-----------|
| `hist_buf` | Per-branch metadata (type, call, uncond, mispredict, condHistIdx, rasHistIdx, indHistIdx) | `alloc()`, `squash_to()`, `release_head()` |
| cPred checkpoint | Conditional predictor speculative state | `squash_to()` |
| RAS checkpoint | Return Address Stack speculative state | `squash_to()`, corrective push/pop/revert |
| iPred checkpoint | Indirect predictor speculative state | `squash_to()` |

All four structures are synchronized at the same `bb_idx`.

---

## 3. Functionalities

### 3.1 Per-Cycle Tick

**Description:** Main BAC pipeline stage entry point. Processes signals and generates fetch targets each cycle.

**Trigger:** Clock edge (every cycle).

**Pseudo code:**
```
tick():
    for each active thread tid:
        checkSignalsAndUpdate(tid)           // priority-based signal processing
        if bacStatus[tid] == Running:
            generateFetchTargets(tid)         // produce FTQ entries
    updateBACStatus()                         // update global Active/Inactive
```

**Decoupled mode only.** In coupled mode, BAC is passive — only `checkAndUpdateBPUSignals()` runs, `bacStatus` is forced to Idle, and prediction occurs inline via `updatePC()`.

### 3.2 Signal Checking (`checkSignalsAndUpdate`)

**Description:** Priority-based evaluation of all incoming signals. Determines thread status transition and triggers squash/training actions. Strict priority ordering ensures deterministic behavior.

**Trigger:** Called at the start of each `tick()`.

**Input data:** All backward control bus signals, FTQ status signals.

**Output data:** Updated `bacStatus[tid]`, squash/training side effects.

**Pseudo code:**
```
checkSignalsAndUpdate(tid):
    // Priority 1: Commit squash (highest)
    if bc_commit_squash[tid]:
        squashBpuHistories(tid)
        squash(bc_commit_pc[tid], tid)
        if bc_mispredict_inst[tid]:           // corrective squash
            bpu_squash(corrective, bc_commit_pc[tid], bc_branch_taken[tid], tid)
        else:                                 // simple squash (trap)
            bpu_squash(simple, bc_commit_pc[tid], tid)
        bacStatus[tid] = Squashing
        return

    // Priority 2: Commit doneSeqNum (non-exclusive — falls through)
    if bc_done_seqnum[tid] && !bc_commit_squash[tid]:
        bpu_update(bc_done_seqnum[tid], tid)  // training

    // Priority 3: Decode squash
    if bc_decode_squash[tid]:
        squashBpuHistories(tid)
        squash(bc_decode_next_pc[tid], tid)
        if bc_decode_branch_mispredict[tid]:
            bpu_squash(corrective, bc_decode_next_pc[tid], bc_decode_branch_taken[tid], tid)
        else:
            bpu_squash(simple, bc_decode_next_pc[tid], tid)
        bacStatus[tid] = Squashing
        return

    // Priority 4: Fetch squash (not already Squashing)
    if bac_resteer_req_valid && bac_resteer_req_tid == tid && bacStatus[tid] != Squashing:
        squashBpuHistories(tid)
        squash(bac_resteer_req_pc, tid)
        bac_resteer_ack = 1
        bacStatus[tid] = Squashing
        return

    // Priority 5: Drain stall
    if stalls_drain[tid]:
        squashBpuHistories(tid)
        ftq_squash[tid] = 1
        bacStatus[tid] = Idle
        return

    // Priority 6: FTQ locked while Running
    if ftq_locked[tid] && bacStatus[tid] == Running:
        bacStatus[tid] = FTQLocked
        return

    // Priority 7: FTQ unlocked while FTQLocked
    if !ftq_locked[tid] && bacStatus[tid] == FTQLocked:
        bacStatus[tid] = Running
        return

    // Priority 8: FTQ not full while FTQFull
    if !ftq_full[tid] && bacStatus[tid] == FTQFull:
        bacStatus[tid] = Running
        return

    // Priority 9: Was Squashing → auto-transition to Running
    if bacStatus[tid] == Squashing:
        bacStatus[tid] = Running
        return

    // Priority 10: FTQ full
    if ftq_full[tid]:
        bacStatus[tid] = FTQFull
        return

    // Priority 11: FTQ ready + was Idle
    if ftq_ready[tid] && bacStatus[tid] == Idle:
        bacStatus[tid] = Running
        return
```

**Timing:** All priorities evaluated combinationally within one cycle. `bacStatus` write uses priority encoder.

### 3.3 Fetch Target Generation (`generateFetchTargets`)

**Description:** Scans instruction addresses via BTB lookups and creates fetch targets for FTQ. Each fetch target contains at most one branch. Inner loop terminates on: BTB hit (branch found), `fetchTargetWidth` boundary, or `maxTakenPredPerCycle` reached.

**Trigger:** `bacStatus[tid] == Running` after `checkSignalsAndUpdate()`.

**Input data:** `bacPC[tid]`, BTB lookup results, BPU prediction response.

**Output data:** `bac_to_ftq` bundle, updated `bacPC[tid]`.

**Pseudo code:**
```
generateFetchTargets(tid):
    pc = bacPC[tid]
    num_ft = 0
    num_taken = 0

    while num_ft < maxFTPerCycle && num_taken < maxTakenPredPerCycle:
        // BTB scan (parallel CAM lookup in hardware)
        btb_hit, btb_target, btb_type = BTB.lookup(pc)

        if btb_hit:
            // Branch found — predict and finalize
            bb_idx, taken, target = predict(pc, btb_type, tid)
            ft = {start_pc=pc_start, end_pc=pc, pred_target=target,
                  is_branch=1, branch_taken=taken, bb_idx=bb_idx}
            bac_to_ftq = ft
            ftq_entry_valid = 1
            if taken:
                pc = target
                num_taken++
            else:
                pc = next_pc_after_branch
            num_ft++
            break
        else:
            // No branch — continue scan
            pc = pc + fetchTargetWidth
            num_ft++

    // FTQ full mid-cycle: already-inserted FT remains, loop breaks
    if ftq_full[tid]:
        bacStatus[tid] = FTQFull

    bacPC[tid] = pc
```

**Timing:** Critical path in decoupled mode. BTB tag compare + data read + RAS + direction prediction + target mux: 460–720 ps (`requiresBTBHit=true`). For >=2 GHz, mandatory mitigation: two-cycle pipelined BTB+RAS (Cycle 1: BTB tag+data; Cycle 2: RAS + direction prediction + target mux), reducing per-cycle critical path to ~360–610 ps.

### 3.4 Branch Prediction (`predict`)

**Description:** Wraps BPredUnit's `predict()` for decoupled mode. Allocates `bb_idx` via `hist_buf.alloc()`, performs BTB lookup + direction prediction + RAS access.

**Trigger:** Called by `generateFetchTargets()` on BTB hit.

**Input data:** `pc`, `branch_type` (from BTB), `tid`.

**Output data:** `bb_idx`, `taken`, `target`.

**Pseudo code:**
```
predict(pc, branch_type, tid):
    bb_idx = hist_buf.alloc(tid)               // allocate checkpoint
    if hist_full:
        return (bb_idx=0, taken=0, target=pc)  // back-pressure

    // BPU predict
    bpu_predict_req_valid = 1
    bpu_predict_pc = pc
    bpu_predict_tid = tid
    bpu_predict_req_branch_type = branch_type

    // Response (registered, next cycle in pipelined implementation)
    taken = bpu_predict_taken
    target = bpu_predict_target

    // RAS: push (call), pop (return), or no-op
    // All checkpointed at bb_idx
    return (bb_idx, taken, target)
```

**Timing:** Prediction response is registered (1-cycle latency in pipelined BPU). BAC must pipeline `generateFetchTargets()` accordingly.

### 3.5 Pre-Decode Reconciliation (`updatePreDecode`)

**Description:** Reconciles pre-decoded branch type with BPU prediction stored in FTQ entry. Four cases with different actions. Decoupled mode only.

**Trigger:** Fetch calls `updatePreDecode()` combinationally after `updatePC()` in F5 stage.

**Input data:** `upd_predec_bb_idx`, `upd_predec_branch_type`, `upd_predec_is_branch`, `upd_predec_pc`.

**Output data:** `upd_predec_ftq_cleared`, `upd_predec_squash_required`, `upd_predec_new_bb_idx`, `upd_predec_pred_taken`, `upd_predec_pred_target`.

**Pseudo code:**
```
updatePreDecode(bb_idx, branch_type, is_branch, pc, tid):
    ft_branch_type = hist_buf[bb_idx].type

    // Case 1: Normal match — branch types agree
    if is_branch && ft_branch_type == branch_type:
        ftq_clear_head_history[tid] = 1        // clear bb_idx and bpu_history_valid
        upd_predec_ftq_cleared = 1
        return

    // Case 2: Type mismatch — exit branch type differs
    if is_branch && ft_branch_type != branch_type:
        squashBpuHistories(tid)
        ftq_lock[tid] = 1
        bb_idx, taken, target = predict(pc, branch_type, tid)
        upd_predec_squash_required = 1
        upd_predec_new_bb_idx = bb_idx
        upd_predec_pred_taken = taken
        upd_predec_pred_target = target
        return

    // Case 3: Multi-branch microcoded instruction
    if is_branch && is_microop && !is_last_microop:
        squashBpuHistories(tid)
        ftq_lock[tid] = 1
        bb_idx, taken, target = predict(pc, branch_type, tid)
        target_set[tid] = 1
        upd_predec_squash_required = 1
        upd_predec_new_bb_idx = bb_idx
        upd_predec_pred_taken = taken
        upd_predec_pred_target = target
        return

    // Case 4: BTB miss branch — bpu_history_valid == 0
    if is_branch && !bpu_history_valid:
        bb_idx, taken, target = predict(pc, branch_type, tid)
        hist_buf.insert_after(tid, bb_idx, head_bb_idx)
        ftq_clear_head_history[tid] = 1
        upd_predec_ftq_cleared = 1
        upd_predec_new_bb_idx = bb_idx
        upd_predec_pred_taken = taken
        upd_predec_pred_target = target
        return
```

**Timing:** All BPU operations in `updatePreDecode()` are registered (non-critical) in hardware — they are off the Fetch critical path. Cases 2/3 trigger FTQLocked recovery (3+ cycles).

### 3.6 PC Update (`updatePC`)

**Description:** Combinational interface within Fetch stage boundary. Returns predicted next PC for each pre-decoded instruction. Behavior differs by mode.

**Trigger:** Fetch calls `updatePC()` for each pre-decoded instruction in F5 stage.

**Input data:** `updatepc_inst_pc`, `updatepc_inst_is_control`, `updatepc_inst_is_last_microop`, `updatepc_inst_branch_type`, `updatepc_inst_size`, `updatepc_fetch_pc`, `updatepc_ft_ptr`.

**Output data:** `updatepc_pred_taken`, `updatepc_next_pc`.

**Pseudo code:**
```
updatePC(inst, fetch_pc, ft_ptr, tid):
    if !inst.isControl:
        // Non-branch: advance PC
        updatepc_pred_taken = 0
        updatepc_next_pc = inst.pc + inst.size
        return

    // Branch instruction
    if decoupled_mode:
        // Retrieve prediction from FTQ entry (already in hist_buf)
        updatePreDecode(ft_ptr, inst.branch_type, 1, inst.pc, tid)
        updatepc_pred_taken = hist_buf[ft_ptr].taken
        updatepc_next_pc = hist_buf[ft_ptr].target
    else:  // coupled mode
        // Inline BPU prediction
        bb_idx, taken, target = predict(inst.pc, inst.branch_type, tid)
        updatepc_pred_taken = taken
        updatepc_next_pc = target
```

**Timing:**
- Decoupled mode: 35–70 ps combinational (FTQ metadata read only).
- Coupled mode: 405–600 ps combinational (BPU predict on critical path — may not close timing at >=2 GHz).

### 3.7 Squash Handling

**Description:** Two-part squash: (1) `squashBpuHistories()` — bulk revert of speculative BPU state via `squash_to(oldest_anchor)`, O(1) tail pointer update; (2) `squash()` — flush FTQ, redirect `bacPC`, set status to Squashing.

**Trigger:** Commit/Decode/Fetch squash signal (via `checkSignalsAndUpdate`).

**Pseudo code:**
```
squashBpuHistories(tid):
    oldest_anchor = ftq_anchor_idx              // get oldest bb_idx with bpu_history_valid
    hist_buf.squash_to(tid, oldest_anchor)      // O(1) tail pointer update
    cPred.squash_to(tid, oldest_anchor)
    RAS.squash_to(tid, oldest_anchor)
    iPred.squash_to(tid, oldest_anchor)

squash(corrected_pc, tid):
    ftq_squash[tid] = 1                         // flush FTQ
    bacPC[tid] = corrected_pc                   // redirect PC
    bacStatus[tid] = Squashing                  // one-cycle transient
```

**Corrective squash** (mispredict) additionally calls `bpu_squash()` with actual branch direction for RAS correction (push/pop/revert). **Simple squash** (trap) calls `bpu_squash()` without RAS correction.

**Timing:** `squashBpuHistories()` is O(1) — single tail pointer update. Squash-to-Running latency: 2 cycles (Commit), 1 cycle (Decode/Fetch).

### 3.8 BAC Reset (`clearStates`)

**Description:** Resets BAC state for thread initialization or recovery after FTQLocked.

**Trigger:** CPU initialization, thread activation, or `bacResteer()` recovery.

**Pseudo code:**
```
clearStates(tid):
    bacStatus[tid] = Running
    bacPC[tid] = cpu_committed_pc[tid]          // reload from CPU committed state
    stalls_drain[tid] = 0
    target_set[tid] = 0
    ftq_reset[tid] = 1
```

### 3.9 Coupled-Mode BPU Signal Processing

**Description:** In coupled mode, BAC is passive. Only processes BPU-relevant signals (priorities 1–4 of `checkSignalsAndUpdate`). No FTQ operations, no BAC state transitions, no `bacResteer()` path. Prediction is inline via `updatePC()`.

**Trigger:** Coupled mode active.

**Pseudo code:**
```
checkAndUpdateBPUSignals(tid):
    // Only commit/decode squash and training
    if bc_commit_squash[tid]:
        bpu_squash(...)
    if bc_done_seqnum[tid]:
        bpu_update(...)
    if bc_decode_squash[tid]:
        bpu_squash(...)
    bacStatus[tid] = Idle  // forced
```

---

## 4. Timing Information

### 4.1 Pipeline Stage Timing (Decoupled Mode)

```
Phase 1 (combinational): checkSignalsAndUpdate()          — 50–100 ps
Phase 2 (combinational): generateFetchTargets()            — 460–720 ps (critical path)
Phase 3 (registered):     FTQ write + bacPC latch + status — 80–150 ps
```

### 4.2 Critical Path Budget

| Mode / Path | Worst-Case (ps) | Notes |
|-------------|:---:|-------|
| Decoupled, `requiresBTBHit=true` | 460–720 | BTB tag → BTB data → RAS → Dir Pred → Target Mux |
| Decoupled, `requiresBTBHit=false` | 380–550 | BTB tag+data ∥ RAS+Dir Pred → Target Mux |
| Coupled, branch (`updatePC`) | 405–600 | isControl → BPU predict → setPredTarg |
| Coupled, non-branch | 25–50 | isControl → advancePC |
| Decoupled, `updatePC` (non-critical) | 35–70 | isControl → FTQ metadata read |

**Mitigation for >=2 GHz:** Two-cycle pipelined BTB+RAS reduces per-cycle critical path to ~360–610 ps.

### 4.3 Enqueue-to-Consumption Latency

2 cycles from BAC prediction result to Fetch I-cache access (1 cycle pipeline register + 1 cycle FTQ head read).

### 4.4 Squash Redirect Latency

| Source | Latency | Sequence |
|--------|:---:|-------|
| Commit squash | 2 cycles | Cycle N: squash signal → Cycle N+1: squashBpuHistories + ftq.squash → Cycle N+2: Running |
| Decode squash | 1 cycle | Cycle N: squash signal → Cycle N+1: Running |
| Fetch squash (bacResteer) | 2 cycles | Cycle N: bac_resteer_req → Cycle N+1: squashBpuHistories + ftq.squash + ack → Cycle N+2: Running |

### 4.5 FTQLocked Recovery Latency

Minimum 3 cycles: lock detection (N) → halt (N+1) → bacResteer/clearStates/unlock (N+K) → Running (N+K+1).

---

## 5. Major Data Flows

### 5.1 Normal Decoupled-Mode Fetch Target Generation

```
BAC reads backward bus signals → checkSignalsAndUpdate() → if Running:
  generateFetchTargets():
    BTB scan (parallel CAM) → if hit: predict() → finalize FT → insert FTQ
    update bacPC → if FTQ full: transition to FTQFull
```

**Cycle-by-cycle:**

| Cycle | BAC | FTQ | Fetch |
|-------|-----|-----|-------|
| N | Produce FT, write `bac_to_ftq` | — | — |
| N+1 | — | Read `bac_to_ftq`, insert entry | Read `ftq_head_entry`, begin I-cache access |
| N+2 | — | — | Consume instructions within FT range |

### 5.2 Squash Flow (Commit/Decode)

```
Commit/Decode squash signal → checkSignalsAndUpdate() priority 1/3:
  squashBpuHistories(tid) → squash_to(oldest_anchor) on all 4 BPU SRAMs
  squash(corrected_pc, tid) → flush FTQ, redirect bacPC, set Squashing
  bpu_squash() → revert BPU main history (corrective or simple)
Next cycle: Squashing → Running, generateFetchTargets() resumes from corrected PC
```

### 5.3 Pre-Decode Reconciliation Flow

```
Fetch pre-decodes branch → updatePC() → updatePreDecode():
  Case 1 (normal match): clear bpu_history_valid on FTQ head
  Case 2/3 (mismatch/multi-branch): squashBpuHistories() + lock FTQ + predict()
  Case 4 (BTB miss): predict() for new branch, insert_after into hist_buf
```

### 5.4 FTQLocked Recovery Flow

```
Cycle N:   updatePreDecode() detects mismatch → squashBpuHistories() + ftq_lock
Cycle N+1: BAC detects ftq_locked → FTQLocked, halts
Cycle N+K: Fetch completes complex instruction → bacResteer() → clearStates() → ftq reset (unlocks)
Cycle N+K+1: BAC resumes Running
```

### 5.5 BPU Training Flow (Commit Walk)

```
Commit signals doneSeqNum → BAC maps to bb_idx via ROB
BAC sends bpu_update_valid + bpu_update_bb_idx + bpu_update_tid
BPU walks hist_buf from head[tid] to commit_bb_idx:
  For each entry: train cPred, commit iPred, commit RAS, update BTB, release_head
```

---

## 6. Control FSM — States, Transitions, and Actions

### 6.1 Per-Thread Status FSM

States: **Idle**, **Running**, **Squashing**, **Blocked** (unreachable in current implementation), **FTQFull**, **FTQLocked**.

#### State Definitions

| State | Encoding | bacPC | FTQ Activity | Description |
|-------|:---:|:---:|---|-------------|
| **Idle** | `000` | Held | No insert | Thread inactive or drain stalled |
| **Running** | `001` | Advancing | Insert active | Actively generating fetch targets |
| **Squashing** | `010` | Redirected | Squash issued | One-cycle transient; auto-transitions to Running |
| **Blocked** | `011` | Held | No insert | Unreachable in current implementation |
| **FTQFull** | `100` | Held | No insert | Back-pressure from FTQ; waiting for space |
| **FTQLocked** | `101` | Held | No insert | Pre-decode mismatch; waiting for bacResteer recovery |

#### Complete Transition Table

| # | Current State | Condition | Next State | Actions | Source |
|---|:---:|---|:---:|---|---|
| T1 | Any | `bc_commit_squash[tid]` | Squashing | `squashBpuHistories()` + `squash()` + `bpu_squash()` | Commit |
| T2 | Any | `bc_decode_squash[tid]` | Squashing | `squashBpuHistories()` + `squash()` + `bpu_squash()` | Decode |
| T3 | Any ≠ Squashing | `bac_resteer_req_valid` | Squashing | `squashBpuHistories()` + `squash()` + `bac_resteer_ack` | Fetch |
| T4 | Any | `stalls_drain[tid]` | Idle | `squashBpuHistories()` + `ftq_squash` | Control |
| T5 | Running | `ftq_locked[tid]` | FTQLocked | Halt generation | FTQ |
| T6 | FTQLocked | `!ftq_locked[tid]` | Running | Resume generation | FTQ |
| T7 | FTQFull | `!ftq_full[tid]` | Running | Resume generation | FTQ |
| T8 | Squashing | (automatic, next cycle) | Running | Resume from corrected `bacPC` | Self |
| T9 | Running | `ftq_full[tid]` | FTQFull | Halt generation | FTQ |
| T10 | Idle | `ftq_ready[tid]` | Running | Begin generation | FTQ |

#### Transition Priority (Same-Cycle Arbitration)

When multiple signals arrive in the same cycle, `bacStatus[tid]` uses a priority encoder:

```
Priority: Commit squash > Decode squash > Fetch resteer > Drain > FTQ locked > FTQ unlocked
          > FTQ not full > Squashing auto > FTQ full > FTQ ready
```

| Concurrent Signals | Winner | Result |
|---|---|---|
| Commit squash + Decode squash | Commit squash | → Squashing (commit PC wins) |
| Commit squash + Drain | Commit squash | → Squashing |
| Decode squash + Fetch resteer | Decode squash | → Squashing |
| FTQ full + FTQ locked | FTQ locked | → FTQLocked |
| FTQ not full + FTQ unlocked | FTQ not full | → Running |

### 6.2 Global Stage Activity FSM

```
Inactive ←→ Active
```

| State | Condition | Description |
|-------|-----------|-------------|
| **Active** | Any thread is Running or Squashing | BAC combinational logic active |
| **Inactive** | No thread is Running or Squashing | BAC may be clock-gated |

Updated by `updateBACStatus()` at end of each cycle.

### 6.3 Hardware Write Arbitration for `bacStatus[tid]`

In hardware, `bacStatus[tid]` must use a **priority encoder** on the write side. The priority order matches Section 3.2: squash signals (priorities 1–4) > drain (5) > FTQ status checks (6–9) > auto-transition (10) > restart (11). The `generateFetchTargets()` FTQ-full write has lower priority than any squash signal.

---

## 7. Design Parameters

| Parameter | Default | Width | Description |
|-----------|:---:|:---:|-------------|
| `fetchTargetWidth` | 32 | — | Maximum bytes per fetch target. Must be multiple of `minInstSize` |
| `maxFTPerCycle` | 1 | — | Maximum fetch targets produced per cycle per thread |
| `maxTakenPredPerCycle` | 1 | — | Maximum taken predictions per cycle per thread |
| `minInstSize` | 4 | — | Minimum instruction size in bytes (ISA-specific) |
| `FTQSize` | 8 | — | FTQ entries per thread. Must satisfy: `FTQSize >= BPU_latency * maxFTPerCycle + Fetch_consumption_latency` |
| `BasicBlockIdxWidth` | 8 | 8 | Bit width of `bb_idx` checkpoint index |
| `MaxThreads` | 1 | — | Maximum number of SMT threads (decoupled mode limited to 1) |
