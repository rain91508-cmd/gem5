# BAC (Branch and Address Calculation) — Block Specification

> **HISTORICAL (v1).** This document is the v1 BAC spec, kept for history. The live spec is
> [`BAC_CL_v2_Block_Spec.md`](BAC_CL_v2_Block_Spec.md). It is excluded by name from
> `tools/spec_law_scan.py` (the exclusion is printed); do not update its laws.

> **Parent spec:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [FTQ_Block_Spec.md](FTQ_Block_Spec.md), [Fetch_Block_Spec.md](Fetch_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/bac.hh`, `src/cpu/o3/bac.cc`

---

## 1. Interfaces and Signals

### 1.1 BAC → FTQ: `bac_to_ftq` (Registered, 1-cycle)

Carries finalized fetch target entries from BAC to FTQ for enqueue.

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_entry_valid` | 1 | Fetch target entry is valid this cycle |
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
- `bb_idx` semantics:
  - For branch entries (`is_branch=1`): `bb_idx` = BPU-allocated checkpoint index
  - For non-branch entries (`is_branch=0`): `bb_idx` = most recent branch entry's `bb_idx` (propagated forward), or -1 if no prior branch exists
  - This ensures `get_oldest_bpu_anchor()` = head entry's `bb_idx` (O(1) lookup)

### 1.2 BAC → FTQ: Control Signals (Combinational)

Direct method-call style control signals from BAC to FTQ.

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_squash[MaxThreads]` | MaxThreads | Squash all entries for a thread. Called after `bpu_squash()` |
| `ftq_anchor_req[MaxThreads]` | MaxThreads | Request oldest BPU anchor `bb_idx` for `bpu_squash(oldest_anchor)` |
| `ftq_reset_state[MaxThreads]` | MaxThreads | CallerIfcCL: Reset FTQ to Valid (empty). Called during `clearStates()` / thread init. FTQ has corresponding `reset_state` CalleeIfcCL that clears all entries for tid, sets VALID status, invalidates head, processed in @update_ff via `_pending_reset_state[tid]` |

Note: `ftq_clear_head_history` is a direct Fetch → FTQ signal (not through BAC). Fetch clears `bpu_history_valid` and `bb_idx` on the FTQ head entry after successful `popHead()`.

### 1.3 FTQ → BAC: Status Signals (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_full[MaxThreads]` | MaxThreads | Per-thread queue full. BAC enters FTQFull state |
| `ftq_ready[MaxThreads]` | MaxThreads | Per-thread FTQ is ready (`ftqStatus != Invalid`). BAC gates prediction on this |
| `ftq_anchor_idx` | BasicBlockIdxWidth | The `bb_idx` of the head entry (O(1) read). Non‑branch entries inherit the most recent branch entry's `bb_idx`, so head's `bb_idx` is always the oldest anchor. |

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

`bac_resteer_ack` is a single-cycle registered pulse: set in `bac_resteer()`, committed by @update_ff, cleared next cycle. `get_resteer_ack(tid)` reads from `_next_resteer_ack` for same-cycle visibility. FetchCL buffers the ack via `bac_resteer_from_bac` CalleeIfcCL into `_bac_resteer_ack_buf[tid]`.

| Signal | Width | Description |
|--------|-------|-------------|
| `bac_resteer_ack` | 1 | Single-cycle registered pulse: BAC has processed the redirect |

Protocol: Fetch asserts `bac_resteer_req_valid` on cycle N; BAC processes squash on cycle N+1 and asserts `bac_resteer_ack` (registered pulse); BAC returns to Running on cycle N+2.

### 1.5 Backward Control Bus → BAC (Registered)

Squash and redirect signals from downstream pipeline stages.

**Commit → BAC:**

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_commit_squash[MaxThreads]` | MaxThreads | Commit-initiated squash (mispredict or trap) |
| `bc_commit_pc[MaxThreads]` | AddrWidth | Corrected PC after mispredict/trap |
| `bc_mispredict_inst[MaxThreads]` | 1 | Non-null = branch mispredict (corrective squash); null = trap (simple squash) |
| `bc_commit_bb_idx[MaxThreads]` | BasicBlockIdxWidth | `bb_idx` of committed branch from ROB. Triggers BPU training walk from `head[tid]` to this `bb_idx` |
| `bc_branch_taken[MaxThreads]` | 1 | Actual branch direction for corrective squash |

**Decode → BAC:**

Decode squash can only occur for one thread per cycle.

| Signal | Width | Description |
|--------|-------|-------------|
| `dec_bpu_squash` | 1 | Decode-detected mispredict squash |
| `dec_bpu_tid` | ThreadIdWidth | Thread being squashed |
| `dec_bpu_next_pc` | AddrWidth | Corrected PC from decode-detected mispredict |
| `dec_bpu_branch_mispredict` | 1 | Corrective vs. simple squash |
| `dec_bpu_branch_taken` | 1 | Actual branch direction |
| `dec_bpu_bb_idx` | BasicBlockIdxWidth | `bb_idx` of decode-squashed branch, or anchor `bb_idx` for placeholder insertion (BTB-miss) |
| `dec_bpu_btb_miss` | 1 | BTB missed this branch (decode discovered it) |

**Drain stall:**

| Signal | Width | Description |
|--------|-------|-------------|
| `stalls_drain[MaxThreads]` | MaxThreads | Pipeline drain request. BAC enters Idle |

### 1.6 BAC ↔ BPredUnit (Mixed)

BAC owns the BPU and acts as the interface layer between the pipeline and the branch predictor.

**Prediction request (BAC → BPU):**

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `bpu_predict_req_valid` | 1 | Combinational | Prediction request valid |
| `bpu_predict_pc` | AddrWidth | Combinational | PC to predict |
| `bpu_predict_tid` | ThreadIdWidth | Combinational | Thread ID |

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
| `bpu_update_bb_idx` | BasicBlockIdxWidth | Checkpoint index (`bb_idx`) to train up to. Walk from head[tid] to this bb_idx |
| `bpu_update_tid` | ThreadIdWidth | Thread ID |

**Squash (BAC → BPU, recovery):**

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_squash_valid` | 1 | BPU squash valid |
| `bpu_squash_type` | 2 | 0 = Simple, 1 = Corrective (RAS correction needed), 2 = PlaceholderOnly |
| `bpu_squash_bb_idx` | BasicBlockIdxWidth | For type=0: oldest FTQ anchor (`oldest_anchor`). For type=1: mispredicted branch `bb_idx`. For type=2: anchor `bb_idx` for placeholder allocation. BPU performs `squash_to(bb_idx)` on all sub-predictor SRAMs |
| `bpu_squash_tid` | ThreadIdWidth | Thread ID |
| `bpu_squash_pc` | AddrWidth | Mispredicted branch PC (corrective) or squash redirect PC (simple) or BTB-miss branch PC (placeholder) |
| `bpu_squash_target` | AddrWidth | Corrected target (corrective) or predicted target (placeholder) |
| `bpu_squash_taken` | 1 | Actual direction (corrective) or predicted direction (placeholder) |
| `bpu_squash_branch_type` | BranchTypeWidth | Branch type (placeholder only) |
| `bpu_squash_is_call` | 1 | Is call instruction (placeholder only) |
| `bpu_squash_is_uncond` | 1 | Is unconditional branch (placeholder only) |
| `bpu_squash_inst_size` | InstSizeWidth | Instruction size in bytes (placeholder only) |

**Squash response (BPU → BAC):**

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_squash_resp_valid` | 1 | Response valid |
| `bpu_squash_resp_bb_idx` | BasicBlockIdxWidth | Allocated placeholder `bb_idx` (valid for type=2) |

The squash response is computed immediately in `_buffer_squash` (@update_once), not deferred to @update_ff. Type=0/1 are O(1) and always succeed same-cycle. Type=2 (placeholder) calls `insert_after()` immediately (pure Python index reservation). Returns `valid=True` with `bb_idx` if StorageManager has space, `valid=False` if full. `squash_req.rdy()` returns False when `_pending_squashes` is non-empty (flow control — one outstanding squash at a time). `_do_squash_placeholder` skips `insert_after` when pre-allocated by `_buffer_squash`.

---

## 2. Internal Data Structures

### 2.1 Per-Thread State

| Structure | Width | Description |
|-----------|-------|-------------|
| `bacPC[tid]` | AddrWidth | Current fetch target generation address. Updated by `generateFetchTargets()` and `squash()` |
| `bacStatus[tid]` | 2-bit enum | Thread status: `Idle=0`, `Running=1`, `Squashing=2`, `FTQFull=3` |
| `stalls_drain[tid]` | 1 | Pipeline drain request. Active high |
| `_last_valid_bb_idx[tid]` | BasicBlockIdxWidth | Last valid bb_idx allocated by placeholder squash (updated from bpu_squash_resp) |
| `_pending_placeholder_squash[tid]` | struct | Buffered placeholder squash request when StorageManager is full. Retried in Phase 0 of up_tick |
| `_next_resteer_ack[tid]` | 1 | Next-cycle resteer acknowledgment (read by `get_resteer_ack(tid)` for same-cycle visibility) |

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
        // Phase 0: Retry pending placeholder squashes
        if _pending_placeholder_squash[tid] is valid:
            retry_placeholder_squash(tid)

        checkSignalsAndUpdate(tid)           // priority-based signal processing
        if bacStatus[tid] == Running:
            generateFetchTargets(tid)         // produce FTQ entries
    updateBACStatus()                         // update global Active/Inactive
```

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
        corrected_pc = bc_commit_pc[tid]
        squash(corrected_pc, tid)
        if bc_mispredict_inst[tid]:           // corrective squash
            bpu_squash(corrective, bc_commit_bb_idx[tid], bc_commit_pc[tid], bc_branch_taken[tid], tid)
        else:                                 // simple squash (trap)
            bpu_squash(simple, ftq_anchor_idx, bc_commit_pc[tid], tid)
        bacStatus[tid] = Squashing
        return

    // Priority 2: Commit training (non-exclusive — falls through)
    if bc_commit_bb_idx[tid] && !bc_commit_squash[tid]:
        bpu_update(bc_commit_bb_idx[tid], tid)  // training walk from head to bb_idx

    // Priority 3a: Decode squash
    if dec_bpu_squash && dec_bpu_tid == tid && !dec_bpu_btb_miss:
        squash(dec_bpu_next_pc, tid)
        if dec_bpu_branch_mispredict:
            bpu_squash(corrective, dec_bpu_bb_idx, dec_bpu_next_pc, dec_bpu_branch_taken, tid)
        else:
            bpu_squash(simple, ftq_anchor_idx, dec_bpu_next_pc, tid)
        bacStatus[tid] = Squashing
        return

    // Priority 3b: Decode BTB-miss placeholder (no redirect)
    if dec_bpu_squash && dec_bpu_tid == tid && dec_bpu_branch_mispredict && dec_bpu_btb_miss:
        bpu_squash(type=2, anchor_bb_idx=dec_bpu_bb_idx, tid=tid,
                   pc=dec_bpu_pc, target=dec_bpu_next_pc, taken=dec_bpu_branch_taken,
                   branch_type=..., is_call=..., ...)
        // Read bpu_squash_resp() same-cycle
        if bpu_squash_resp_valid:
            _last_valid_bb_idx[tid] = bpu_squash_resp_bb_idx
        else:
            // StorageManager full: buffer for retry
            _pending_placeholder_squash[tid] = {pc, target, taken, branch_type, ...}
        // NO squash(), NO ftq_squash, NO bacPC redirect
        // Pipeline continues normally; actual squash at commit
        return  // Stay in Running state

    // Priority 4: Fetch squash (bac_resteer) — SEE NOTE BELOW
    // NOTE (a66287a5): the Fetch resteer is NOT processed inline inside
    // checkSignalsAndUpdate.  bac_resteer() (Section 3.6) is a Layer-1
    // CalleeIfcCL that BUFFERS the request unconditionally into
    // _pending_bac_resteer[tid] — the old "bacStatus[tid] != Squashing"
    // drop-guard is REMOVED (a stale FTQ resteer must redirect BAC even
    // when BAC was squashing the previous cycle; dropping causes FTQ drain
    // deadlock).
    //
    // up_tick consumes the buffer BEFORE this priority chain, but AFTER the
    // Priority 11 (Squashing -> Running) auto-transition.  The resteer then
    // OVERRIDES that transition: re-enters Squashing with the new PC
    // (squash(new_pc, tid)) and sets _next_pending_resteer_ack[tid]=1.
    // The ack is NOT returned inline — it becomes visible one cycle later
    // through the registered ack path (get_resteer_ack, Section 3.6).
    // The deferred ack-clear only clears _next_pending_resteer_ack when a
    // later Squashing -> Running transition actually sticks (i.e., no
    // higher-priority squash re-entered Squashing the same cycle).
    if _pending_bac_resteer[tid] is not None:
        req = _pending_bac_resteer[tid]
        _pending_bac_resteer[tid] = None
        squash_bpu_histories(tid)
        squash(req.bac_resteer_req_pc, tid)     // bacStatus=Squashing, bacPC=new_pc
        bpu_squash(simple, ftq_anchor_idx, req.bac_resteer_req_pc, tid)
        _next_pending_resteer_ack[tid] = 1      // registered ack next cycle
        // NO inline return: checkSignalsAndUpdate still runs (if tick_req
        // present).  Its priorities read _next_bacStatus, so a higher
        // Priority 1/3/5 squash can still override this resteer's
        // Squashing.  The Squashing -> Running auto-transition is Priority
        // 11 in up_tick — it already ran BEFORE this buffer consumption,
        // so it does not undo the resteer within the same cycle.

    // Priority 5: Drain stall
    if stalls_drain[tid]:
        bpu_squash(simple, ftq_anchor_idx, 0, tid)
        ftq_squash[tid] = 1
        bacStatus[tid] = Idle
        return

    // Priority 6: FTQ not ready while not Idle
    if !ftq_ready[tid] && bacStatus[tid] != Idle:
        bacStatus[tid] = Idle
        return

    // Priority 7: FTQ not full while FTQFull
    if !ftq_full[tid] && bacStatus[tid] == FTQFull:
        bacStatus[tid] = Running
        return

    // Priority 8: Was Squashing → auto-transition to Running
    if bacStatus[tid] == Squashing:
        bacStatus[tid] = Running
        return

    // Priority 9: FTQ full
    if ftq_full[tid]:
        bacStatus[tid] = FTQFull
        return

    // Priority 10: FTQ ready + was Idle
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
        pc_start = pc

        if btb_hit:
            // Branch found — predict and finalize
            bb_idx, taken, target = predict(pc, btb_type, tid)
            if !predict_valid:
                // BPU back-pressure (history/checkpoint pool full, BPU pipe
                // busy). TRUE STALL: emit no FT for this branch, leave bacPC
                // pointing at this FT's start, and end generation for this
                // cycle — the same PC is retried next cycle. Never emit a
                // fall-through FT with a placeholder bb_idx: see §3.4.
                break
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
            // No branch — create non-branch fetch target entry
            pc = pc + fetchTargetWidth
            ft = {start_pc=pc_start, end_pc=pc, pred_target=pc,
                  is_branch=0, branch_taken=0, bb_idx=0}
            bac_to_ftq = ft
            ftq_entry_valid = 1
            num_ft++

    // FTQ full mid-cycle: already-inserted FT remains, loop breaks
    if ftq_full[tid]:
        bacStatus[tid] = FTQFull

    bacPC[tid] = pc
```

**Timing:** Critical path. BTB tag compare + data read + RAS + direction prediction + target mux: 460–720 ps (`requiresBTBHit=true`). For >=2 GHz, mandatory mitigation: two-cycle pipelined BTB+RAS (Cycle 1: BTB tag+data; Cycle 2: RAS + direction prediction + target mux), reducing per-cycle critical path to ~360–610 ps.

### 3.4 Branch Prediction (`predict`)

**Description:** Wraps BPredUnit's `predict()`. Allocates `bb_idx` via `hist_buf.alloc()`, performs BTB lookup + direction prediction + RAS access.

**Trigger:** Called by `generateFetchTargets()` on BTB hit.

**Input data:** `pc`, `branch_type` (from BTB), `tid`.

**Output data:** `bb_idx`, `taken`, `target`.

**Pseudo code:**
```
predict(pc, branch_type, tid):
    // Back-pressure check FIRST — allocate nothing on a reject.
    if hist_full /* or any checkpoint SM full, or BPU pipe occupied */:
        return (valid=0)                       // STALL, not a prediction

    bb_idx = hist_buf.alloc(tid)               // allocate checkpoint
    // BPU predict
    bpu_predict_req_valid = 1
    bpu_predict_pc = pc
    bpu_predict_tid = tid

    // Response (registered, next cycle in pipelined implementation)
    taken = bpu_predict_taken
    target = bpu_predict_target

    // RAS: push (call), pop (return), or no-op
    // All checkpointed at bb_idx
    return (bb_idx, taken, target)
```

**Rejected predict = true back-pressure (2026-09-07; supersedes the earlier
`if hist_full: return (bb_idx=0, taken=0, target=pc)` line, which conflicted
with BPredUnit Block Spec §1.1/§6.1 "Stalled: BAC stalls").** When `predict()`
returns `valid=0`, the caller in `generateFetchTargets()` MUST NOT create a
fetch target for that branch: no FTQ entry, `bacPC` unchanged, and the cycle's
FT generation ends (see §3.3). Retrying the same PC next cycle is legal because
the reject is side-effect-free. Emitting a fall-through FT with the `bb_idx=0`
placeholder is a **protocol violation**, not a stall: `bb_idx=0` becomes the
FTQ's most recent branch anchor, so a later corrective squash targets history
row 0 — an invalid row — and the squash silently no-ops before it can release,
train, or install anything; the history pool therefore never drains and BAC
stays rejected. Invariant: *every BTB-hit branch is fetched either with a valid
prediction or with a stall; no branch FT ever carries an anchor allocated by a
rejected prediction.*

**Timing:** Prediction response is registered (1-cycle latency in pipelined BPU). BAC must pipeline `generateFetchTargets()` accordingly.

### 3.5 Squash Handling

**Description:** Single squash call combines bulk history revert and corrective/simple squash. BAC reads `ftq_anchor_idx` (O(1) — head entry's `bb_idx` due to `bb_idx` propagation), then issues one `bpu_squash()` with both the anchor (for `squash_to` on all sub-predictor SRAMs) and the corrective/simple squash parameters. FTQ flush and PC redirect are performed separately by `squash()`.

**Trigger:** Commit/Decode/Fetch squash signal (via `checkSignalsAndUpdate`).

**Pseudo code:**
```
squashWithHistories(tid, squash_type, bb_idx, squash_pc, branch_taken=None):
    bpu_squash(valid=1, type=squash_type, bb_idx=bb_idx,
               tid=tid, pc=squash_pc, target=squash_pc, taken=branch_taken)

squash(corrected_pc, tid):
    ftq_squash[tid] = 1                         // flush FTQ
    bacPC[tid] = corrected_pc                   // redirect PC
    bacStatus[tid] = Squashing                  // one-cycle transient
```

**Corrective squash** (mispredict) passes `type=1`, `bb_idx` = mispredicted branch's `bb_idx` (from `bc_commit_bb_idx` or `dec_bpu_bb_idx`), and `squash_pc` = corrected PC for RAS correction. BPU does `squash_to(bb_idx)` on all sub-predictor SRAMs, which restores state to the mispredicted branch's checkpoint (subsuming the bulk history squash), then corrects the entry at `bb_idx`. **Simple squash** (trap, fetch resteer, drain) passes `type=0`, `bb_idx` = `ftq_anchor_idx` (oldest FTQ anchor), and `squash_pc` = new PC. BPU does `squash_to(oldest_anchor)` to restore to pre-FTQ state.

**PlaceholderOnly squash** (type=2) is used for decode-time BTB-miss branches. It does NOT call `squash()` — no FTQ flush, no PC redirect, no state transition to Squashing. BAC issues `bpu_squash(type=2, ...)` to allocate a placeholder `bb_idx` in the BPU's history buffer. The BPU returns the allocated `bb_idx` via `bpu_squash_resp` same-cycle. If valid, BAC updates `_last_valid_bb_idx[tid]` with the allocated `bb_idx`. If StorageManager full (`valid=False`), BAC buffers the request in `_pending_placeholder_squash[tid]` and retries next cycle in Phase 0 of up_tick. The pipeline continues normally; the actual squash and redirect happen later at commit when the branch resolves.

**Timing:** `bpu_squash(anchor)` is O(1) — BPU performs single tail pointer update via `squash_to()`. Squash-to-Running latency: 2 cycles (Commit), 1 cycle (Decode/Fetch).

### 3.6 BPU Training (`bpu_update`)

**Description:** Training walk from `head[tid]` to the committed `bb_idx`. The ROB stores `bb_idx` for each branch; Commit sends `bc_commit_bb_idx` to BAC, which initiates the walk.

**Trigger:** `bc_commit_bb_idx[tid]` valid and no commit squash signal.

**Input data:** `bc_commit_bb_idx[tid]`.

**Output data:** BPU training side effects (cPred train, iPred commit, RAS commit, BTB update, `release_head()`).

**Pseudo code:**
```
bpu_update(commit_bb_idx, tid):
    curr_idx = head[tid]
    while curr_idx != INVALID:
        if curr_idx > commit_bb_idx: break     // past committed branch
        entry = hist_buf[curr_idx]
        rob_entry = ROB[curr_idx]
        // Train sub-predictors
        cPred.train(rob_entry.pc, rob_entry.actuallyTaken, entry.condHistIdx)
        iPred.commit(entry.indHistIdx)
        RAS.commit(entry.rasHistIdx, entry.mispredict, entry.type)
        BTB.update(rob_entry.pc, rob_entry.target, entry.type)
        hist_buf.release_head(tid)              // advance head, clear valid bit
        curr_idx = next[curr_idx]
```

**Timing:** Multi-cycle background walk. One entry per cycle. Non-critical path.

### 3.7 BAC Reset (`clearStates`)

**Description:** Resets BAC state for thread initialization or recovery.

**Trigger:** CPU initialization, thread activation, or `bacResteer()` recovery.

**Pseudo code:**
```
clearStates(tid):
    bacStatus[tid] = Running
    bacPC[tid] = cpu_committed_pc[tid]          // reload from CPU committed state
    stalls_drain[tid] = 0
    ftq_reset_state[tid] = 1                    // CallerIfcCL → FTQ.reset_state CalleeIfcCL
    _pending_placeholder_squash[tid] = invalid
    _next_resteer_ack[tid] = 0
```

### 3.8 Retry Pending Placeholder Squash

**Description:** Retry a buffered placeholder squash request when StorageManager was full on the previous attempt.

**Trigger:** Phase 0 of up_tick, when `_pending_placeholder_squash[tid]` is valid.

**Pseudo code:**
```
retry_placeholder_squash(tid):
    req = _pending_placeholder_squash[tid]
    bpu_squash(type=2, ..., tid=tid, ...)
    if bpu_squash_resp_valid:
        _last_valid_bb_idx[tid] = bpu_squash_resp_bb_idx
        _pending_placeholder_squash[tid] = invalid
    // else: remains pending, retry next cycle
```

---

## 4. Timing Information

### 4.1 Pipeline Stage Timing

```
Phase 0 (combinational): retry_placeholder_squash()          — 50–100 ps
Phase 1 (combinational): checkSignalsAndUpdate()              — 50–100 ps
Phase 2 (combinational): generateFetchTargets()               — 460–720 ps (critical path)
Phase 3 (registered):     FTQ write + bacPC latch + status    — 80–150 ps
```

### 4.2 Critical Path Budget

| Path | Worst-Case (ps) | Notes |
|------|:---:|-------|
| `requiresBTBHit=true` | 460–720 | BTB tag → BTB data → RAS → Dir Pred → Target Mux |
| `requiresBTBHit=false` | 380–550 | BTB tag+data ∥ RAS+Dir Pred → Target Mux |

**Mitigation for >=2 GHz:** Two-cycle pipelined BTB+RAS reduces per-cycle critical path to ~360–610 ps.

### 4.3 Enqueue-to-Consumption Latency

2 cycles from BAC prediction result to Fetch I-cache access (1 cycle pipeline register + 1 cycle FTQ head read).

### 4.4 Squash Redirect Latency

| Source | Latency | Sequence |
|--------|:---:|-------|
| Commit squash | 2 cycles | Cycle N: squash signal → Cycle N+1: bpu_squash(anchor) + ftq.squash → Cycle N+2: Running |
| Decode squash | 1 cycle | Cycle N: squash signal → Cycle N+1: Running |
| Fetch squash (bacResteer) | 2 cycles | Cycle N: bac_resteer_req → Cycle N+1: bpu_squash(anchor) + ftq.squash + ack → Cycle N+2: Running |

---

## 5. Major Data Flows

### 5.1 Normal Fetch Target Generation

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

### 5.2 Squash Flow (Commit/Decode/Fetch)

```
Commit/Decode/Fetch squash signal → checkSignalsAndUpdate() priority 1/3/4:
  bpu_squash(anchor) → BPU internally does squash_to(oldest_anchor) on all 4 SRAMs, then corrective/simple squash
  squash(corrected_pc, tid) → flush FTQ, redirect bacPC, set Squashing
Next cycle: Squashing → Running, generateFetchTargets() resumes from corrected PC
```

### 5.3 BPU Training Flow (Commit Walk)

```
Commit sends bc_commit_bb_idx → BAC initiates training walk from head[tid] to commit_bb_idx:
  For each entry: train cPred, commit iPred, commit RAS, update BTB, release_head
  Walk terminates when curr_idx > commit_bb_idx
```

### 5.4 PlaceholderOnly Squash Flow

```
Decode detects BTB-miss branch → dec_bpu_squash + dec_bpu_btb_miss
  → BAC: bpu_squash(type=2, ...)
  → BPU: _buffer_squash computes response immediately
    → StorageManager has space: insert_after() → bpu_squash_resp_valid=1, bb_idx
    → StorageManager full: bpu_squash_resp_valid=0
  → BAC: if valid, _last_valid_bb_idx[tid] = bb_idx
  → BAC: if full, buffer in _pending_placeholder_squash[tid], retry next cycle
  → NO pipeline redirect, NO ftq squash
  → Pipeline continues normally; actual squash at commit
```

---

## 6. Control FSM — States, Transitions, and Actions

### 6.1 Per-Thread Status FSM

States: **Idle**, **Running**, **Squashing**, **FTQFull**.

#### State Definitions

| State | Encoding | bacPC | FTQ Activity | Description |
|-------|:---:|:---:|---|-------------|
| **Idle** | `00` | Held | No insert | Thread inactive or drain stalled |
| **Running** | `01` | Advancing | Insert active | Actively generating fetch targets |
| **Squashing** | `10` | Redirected | Squash issued | One-cycle transient; auto-transitions to Running |
| **FTQFull** | `11` | Held | No insert | Back-pressure from FTQ; waiting for space |

#### Complete Transition Table

| # | Current State | Condition | Next State | Actions | Source |
|---|:---:|---|:---:|---|---|
| T1 | Any | `bc_commit_squash[tid]` | Squashing | `bpu_squash(anchor)` + `squash()` | Commit |
| T2 | Any | `dec_bpu_squash && dec_bpu_tid == tid && !dec_bpu_btb_miss` | Squashing | `bpu_squash(anchor)` + `squash()` | Decode |
| T2b | Any | `dec_bpu_squash && dec_bpu_tid == tid && dec_bpu_btb_miss` | Running (no change) | `bpu_squash(type=2, ...)` only; read resp same-cycle; no `squash()`, no FTQ flush, no PC redirect | Decode BTB-miss |
| T3 | Any (incl. Squashing) | `_pending_bac_resteer[tid]` buffered by `bac_resteer` | Squashing | `bpu_squash(anchor)` + `squash()`; consumed in `up_tick` AFTER Priority 11 (Squashing→Running) so the resteer overrides the transition; `_next_pending_resteer_ack[tid]=1` (ack visible next cycle via `get_resteer_ack`) | Fetch |
| T4 | Any | `stalls_drain[tid]` | Idle | `bpu_squash(anchor)` + `ftq_squash` | Control |
| T5 | Running/Squashing/FTQFull | `!ftq_ready[tid]` | Idle | Halt generation | FTQ |
| T6 | FTQFull | `!ftq_full[tid]` | Running | Resume generation | FTQ |
| T7 | Squashing | (automatic, next cycle) | Running | Resume from corrected `bacPC` | Self |
| T8 | Running | `ftq_full[tid]` | FTQFull | Halt generation | FTQ |
| T9 | Idle | `ftq_ready[tid]` | Running | Begin generation | FTQ |

#### Transition Priority (Same-Cycle Arbitration)

When multiple signals arrive in the same cycle, `bacStatus[tid]` uses a priority encoder:

```
Priority: Commit squash > Decode squash (non-BTB-miss) > Decode BTB-miss placeholder > Fetch resteer > Drain > FTQ not ready
          > FTQ not full > Squashing auto > FTQ full > FTQ ready
```

**Fetch resteer ordering note (a66287a5):** the Fetch resteer is buffered by
the `bac_resteer` CalleeIfcCL (Section 3.6) and consumed by `up_tick` AFTER
the Priority 11 Squashing→Running auto-transition. The resteer therefore
OVERRIDES the auto-transition: a resteer arriving while the thread is in the
Squashing transient re-enters Squashing with the new PC. This is correct
behavior, not a drop — the ordering is "Priority 11 (auto), then
Priority-4-then-override (buffer)." The stale `bacStatus != Squashing`
guard that previously dropped resteers during the transient is removed.

| Concurrent Signals | Winner | Result |
|---|---|---|
| Commit squash + Decode squash | Commit squash | → Squashing (commit PC wins) |
| Commit squash + Drain | Commit squash | → Squashing |
| Decode squash + Fetch resteer | Decode squash | → Squashing |
| Decode BTB-miss + Decode squash (other thread) | Decode squash | → Squashing |
| Squashing auto (P11) + Fetch resteer | Fetch resteer | → Squashing (resteer overrides; new PC) |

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

In hardware, `bacStatus[tid]` must use a **priority encoder** on the write side. The priority order matches Section 3.2: squash signals (priorities 1–4) > drain (5) > FTQ not ready (6) > FTQ status checks (7–8) > auto-transition (9) > restart (10). The `generateFetchTargets()` FTQ-full write has lower priority than any squash signal.

---

## 7. Design Parameters

| Parameter | Default | Width | Description |
|-----------|:---:|:---:|-------------|
| `fetchTargetWidth` | 32 | — | Maximum bytes per fetch target. Must be multiple of `minInstSize` |
| `maxFTPerCycle` | 4 | — | Maximum fetch targets produced per cycle per thread |
| `maxTakenPredPerCycle` | 1 | — | Maximum taken predictions per cycle per thread |
| `minInstSize` | 4 | — | Minimum instruction size in bytes (ISA-specific) |
| `FTQSize` | 8 | — | Total FTQ entries (shared across threads). Must satisfy: `FTQSize >= BPU_latency * maxFTPerCycle + Fetch_consumption_latency` |
| `BasicBlockIdxWidth` | 8 | 8 | Bit width of `bb_idx` checkpoint index |
| `MaxThreads` | 1 | — | Maximum number of SMT threads |
