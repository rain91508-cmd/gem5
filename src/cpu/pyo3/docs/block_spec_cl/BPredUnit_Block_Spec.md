# BPredUnit (Branch Predictor Unit) — Block Specification

> **Parent spec:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [BAC_Block_Spec.md](BAC_Block_Spec.md), [FTQ_Block_Spec.md](FTQ_Block_Spec.md), [Fetch_Block_Spec.md](Fetch_Block_Spec.md)
> **gem5 reference:** `src/cpu/pred/bpred_unit.hh`, `src/cpu/pred/bpred_unit.cc`

---

## 1. Interfaces and Signals

### 1.1 BAC → BPU: `predict_req` (Combinational or 1-cycle registered)

Full prediction pipeline: BTB + cPred + RAS + iPred. Returns taken/not-taken, target, and `bb_idx`.

**Request (BAC → BPU):**

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_predict_req_valid` | 1 | Prediction request valid |
| `bpu_predict_pc` | AddrWidth | PC to predict |
| `bpu_predict_tid` | ThreadIdWidth | Thread ID |

**Response (BPU → BAC):**

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_predict_resp_valid` | 1 | Prediction result valid |
| `bpu_predict_taken` | 1 | Branch predicted taken |
| `bpu_predict_target` | AddrWidth | Predicted target PC |
| `bpu_predict_bb_idx` | BasicBlockIdxWidth | History anchor index (`bb_idx`) for rollback |
| `bpu_hist_full` | 1 | Checkpoint buffer full; BAC must not assert `bpu_predict_req_valid`. **2026-08-25 (Part 2, `-v-` cpred-leak fix):** the gate covers ALL BPU storage SMs — `hist_buf` full **and** the cpred/RAS/iPred checkpoint SMs full (`cpred_lookup_req.rdy` = `not chkpt.is_full()`, symmetric for RAS/iPred) — so a full checkpoint SM backpressures BAC instead of `chkpt_alloc` raising. **2026-09-15 (ADR-0044, v-lb-timeout):** the gate is an ATOMIC PRE-COMMIT check — it must prove the predict's WHOLE per-path need (1 hist row + 1 applicable ck; lazy 1:1) is coverable by every pool it will touch (free-available rows AND per-cycle `cfg_max_allocs` budget) BEFORE issuing any allocation; a rejected predict allocates and orphans NOTHING regardless of schedule. Fullness is read from each SM's FRESH same-cycle `_next_*` state (ADR-0004 pending-buffer view, via `_count_free_available` / `is_full`), which the composition constrains (`U(<SM>.up_process) < U(bac.up_tick)`, ADR-0044 Part 1). |
| `bpu_predict_req_ready` | 1 | BPU ready for new request. Tied `1` for single-cycle BPU; deasserted when internal pipeline occupied |

**Protocol:** Valid-driven with back-pressure. BAC asserts `bpu_predict_req_valid`; BPU responds with `bpu_predict_resp_valid`. When `bpu_hist_full` or `!bpu_predict_req_ready`, BAC must not assert request valid.

**Rejected-predict protocol (2026-09-07, Problem B / mechanism M-A).** A response with `bpu_predict_resp_valid = 0` (rows exhausted in `hist_buf` or any checkpoint SM, or the multi-cycle pipeline is occupied) is **true back-pressure, not a prediction of "not-taken"**. The BPU allocates nothing and mutates no predictor state, so the request may be retried unchanged. On the BPU side `bpu_predict_resp_valid=0` is the only legal response in the **Stalled** and **Busy** states (§6.1); the `bpu_hist_full` / `bpu_predict_req_ready` flags identify the reason. On the BAC side "BAC must not assert request valid" means, in the decoupled (FT-generation) implementation: **emit no FTQ entry for the branch, leave `bacPC` unchanged, and end the cycle's fetch-target generation — retry the same PC next cycle** (BAC Block Spec §3.3/§3.4). Emitting a fall-through FT instead is not a stall: it would install a branch entry with a placeholder anchor into the FTQ, which the corrective squash later resolves into a squash-to-invalid-row no-op, so the histories that must drain the pool are never released (self-sustaining deadlock).

### 1.2 BAC → BPU: `update_req` (Registered, multi-cycle)

Train predictors with committed ground truth. Walks `hist_buf` from `head[tid]` up to `bb_idx`.

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_update_valid` | 1 | Update request valid |
| `bpu_update_bb_idx` | BasicBlockIdxWidth | Train predictors from head[tid] up to this `bb_idx` (not seqnum) |
| `bpu_update_tid` | ThreadIdWidth | Thread ID |

Per-branch data (`pc`, `actuallyTaken`, `target`) is read from the ROB entry indexed by `bb_idx`, not carried on this interface. Training walk terminates when `curr_idx == bb_idx` (direct index comparison), not seqnum comparison.

### 1.3 BAC → BPU: `squash_req` (Registered)

Unified squash interface. Type field distinguishes bulk-history-only, corrective, and placeholder-only operations.

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_squash_valid` | 1 | Squash request valid |
| `bpu_squash_type` | 2 | `0` = bulk history only, `1` = corrective (with direction/target/pc correction), `2` = placeholder-only allocation |
| `bpu_squash_tid` | ThreadIdWidth | Thread to squash |
| `bpu_squash_bb_idx` | BasicBlockIdxWidth | For type=0: oldest FTQ anchor (`oldest_anchor`). For type=1: mispredicted branch `bb_idx`. For type=2: anchor `bb_idx` after which to insert the placeholder. BPU performs `squash_to(bb_idx)` on all sub-predictor SRAMs |
| `bpu_squash_pc` | AddrWidth | Branch PC (valid when `type=1` or `type=2`). Sourced from ROB or Decode |
| `bpu_squash_target` | AddrWidth | Correct target PC (valid when `type=1` or `type=2`) |
| `bpu_squash_taken` | 1 | Actual branch direction (valid when `type=1` or `type=2`) |
| `bpu_squash_branch_type` | BranchTypeWidth | Branch type (valid when `type=2`) |
| `bpu_squash_is_call` | 1 | Instruction is a call (valid when `type=2`) |
| `bpu_squash_is_uncond` | 1 | Instruction is unconditional (valid when `type=2`) |
| `bpu_squash_inst_size` | 1 | Instruction size: `0`=16-bit, `1`=32-bit (valid when `type=2`) |

**Type semantics:**
- **type=0 (bulk history only):** `squash_to(bb_idx)` on all 4 BPU SRAMs. Used for fetch resteer, drain, and other non-corrective squash paths. `bb_idx` carries `oldest_anchor` from FTQ.
- **type=1 (corrective):** `squash_to(bb_idx)` on all 4 BPU SRAMs, then correct the mispredicted entry at `bb_idx`. Subsumes the bulk history squash since `bb_idx ≥ oldest_anchor`. No separate `squashBpuHistories()` call needed — the corrective squash restores BPU state to the checkpoint at `bb_idx` directly.
- **type=2 (placeholder-only):** Allocate a placeholder `hist_buf` entry after `bb_idx` (the anchor) without squashing younger entries. Used when Decode detects a BTB miss on a taken branch — the placeholder provides a valid `bb_idx` for the ROB entry before the full corrective squash arrives at commit time. No sub-predictor `squash_to` is performed. Returns the allocated `bb_idx` via `squash_resp`.

**Flow control:** `squash_req.rdy()` returns False when `_pending_squashes` is non-empty (one outstanding squash at a time).

### 1.3a BPU → BAC: `squash_resp` (Registered)

Response interface for placeholder-only allocation requests.

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_squash_resp_valid` | 1 | Response valid |
| `bpu_squash_resp_bb_idx` | BasicBlockIdxWidth | Allocated placeholder `bb_idx` (valid for type=2) |

**Response timing:** `_buffer_squash` (in @update_once) computes the response immediately, not deferred to @update_ff. Type=0/1 are O(1) and always succeed same-cycle. Type=2 (placeholder) calls `insert_after()` immediately (pure Python index reservation). Returns `valid=True` with `bb_idx` if StorageManager has space, `valid=False` if full. `_do_squash_placeholder` skips `insert_after` when pre-allocated by `_buffer_squash`.

### 1.4 BPU → Pipeline Controller: Drain Status

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_drain_complete` | 1 | All BPU internal queues empty and fully drained |

### 1.5 BPU → PMU: Performance Counters

| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_perf_branches` | 1 | Pulse on every prediction request |
| `bpu_perf_mispredicts` | 1 | Pulse on every committed misprediction |

### 1.6 Internal Sub-Block Interfaces

The BPredUnit orchestrates four sub-predictors. These are internal signal bundles, not externally visible.

#### 1.6.1 BTB (Branch Target Buffer)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `btb_access_req_valid` | 1 | BPU→BTB | Access request (with MRU update) |
| `btb_access_pc` | AddrWidth | BPU→BTB | PC to look up |
| `btb_access_tid` | ThreadIdWidth | BPU→BTB | Thread ID |
| `btb_access_hit` | 1 | BTB→BPU | BTB hit |
| `btb_access_target` | AddrWidth | BTB→BPU | Predicted target (valid on hit) |
| `btb_access_is_call` | 1 | BTB→BPU | Entry is a call instruction |
| `btb_access_is_return` | 1 | BTB→BPU | Entry is a return instruction |
| `btb_access_is_indirect` | 1 | BTB→BPU | Entry is an indirect branch |
| `btb_access_is_uncond` | 1 | BTB→BPU | Entry is unconditional |
| `btb_access_branch_type` | BranchTypeWidth | BTB→BPU | Branch type from BTB entry |
| `btb_access_inst_size` | 1 | BTB→BPU | Instruction size: `0`=16-bit, `1`=32-bit |
| `btb_update_valid` | 1 | BPU→BTB | Install/update entry |
| `btb_update_pc` | AddrWidth | BPU→BTB | Branch PC |
| `btb_update_tid` | ThreadIdWidth | BPU→BTB | Thread ID |
| `btb_update_target` | AddrWidth | BPU→BTB | Branch target |
| `btb_update_type` | BranchTypeWidth | BPU→BTB | Branch type |
| `btb_update_is_call` | 1 | BPU→BTB | Call flag |
| `btb_update_is_return` | 1 | BPU→BTB | Return flag |
| `btb_update_is_indirect` | 1 | BPU→BTB | Indirect flag |
| `btb_update_is_uncond` | 1 | BPU→BTB | Unconditional flag |
| `btb_update_inst_size` | 1 | BPU→BTB | Instruction size: `0`=16-bit, `1`=32-bit |
| `btb_flush` | 1 | BPU→BTB | Invalidate all entries |

#### 1.6.2 Conditional Predictor (cPred)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `cPred_lookup_req_valid` | 1 | BPU→cPred | Direction prediction request |
| `cPred_lookup_pc` | AddrWidth | BPU→cPred | Branch PC |
| `cPred_lookup_tid` | ThreadIdWidth | BPU→cPred | Thread ID |
| `cPred_lookup_taken` | 1 | cPred→BPU | Predicted direction |
| `cPred_lookup_bb_idx` | `log2(CondHistDepth)` | cPred→BPU | Checkpoint index allocated by lookup |
| `cPred_update_hist_valid` | 1 | BPU→cPred | Speculative history update |
| `cPred_update_hist_taken` | 1 | BPU→cPred | Predicted direction |
| `cPred_update_hist_target` | AddrWidth | BPU→cPred | Predicted target |
| `cPred_update_bb_idx` | `log2(CondHistDepth)` | BPU→cPred | Checkpoint index to update |
| `cPred_train_valid` | 1 | BPU→cPred | Train counter tables |
| `cPred_train_pc` | AddrWidth | BPU→cPred | Branch PC |
| `cPred_train_taken` | 1 | BPU→cPred | Actual direction |
| `cPred_train_bb_idx` | `log2(CondHistDepth)` | BPU→cPred | Checkpoint index |
| `cPred_train_squashed` | 1 | BPU→cPred | Corrective squash update (replay GHR, don't train tables) |
| `cPred_squash_to_valid` | 1 | BPU→cPred | Bulk squash: restore from checkpoint |
| `cPred_squash_to_tid` | ThreadIdWidth | BPU→cPred | Thread ID |
| `cPred_squash_to_bb_idx` | `log2(CondHistDepth)` | BPU→cPred | Checkpoint index to restore and truncate to |
| `cPred_squash_to_clone` | 1 | BPU→cPred | Clone mode: read checkpoint at `bb_idx`, insert copy after it (for placeholder allocation) |

#### 1.6.3 RAS (Return Address Stack)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `ras_push_valid` | 1 | BPU→RAS | Push return address (call) |
| `ras_push_tid` | ThreadIdWidth | BPU→RAS | Thread ID |
| `ras_push_return_addr` | AddrWidth | BPU→RAS | Return address (`pc + instSize`) |
| `ras_push_bb_idx` | `log2(RASHistDepth)` | RAS→BPU | Checkpoint index allocated |
| `ras_pop_valid` | 1 | BPU→RAS | Pop top entry (return) |
| `ras_pop_tid` | ThreadIdWidth | BPU→RAS | Thread ID |
| `ras_pop_target` | AddrWidth | RAS→BPU | Predicted return address |
| `ras_pop_empty` | 1 | RAS→BPU | RAS is empty |
| `ras_pop_bb_idx` | `log2(RASHistDepth)` | RAS→BPU | Checkpoint index allocated |
| `ras_squash_to_valid` | 1 | BPU→RAS | Bulk squash: restore from checkpoint |
| `ras_squash_to_tid` | ThreadIdWidth | BPU→RAS | Thread ID |
| `ras_squash_to_bb_idx` | `log2(RASHistDepth)` | BPU→RAS | Checkpoint index |
| `ras_commit_valid` | 1 | BPU→RAS | Commit: release checkpoint |
| `ras_commit_tid` | ThreadIdWidth | BPU→RAS | Thread ID |
| `ras_commit_bb_idx` | `log2(RASHistDepth)` | BPU→RAS | Checkpoint index |
| `ras_commit_mispredict` | 1 | BPU→RAS | Statistics only |

#### 1.6.4 Indirect Predictor (iPred) — Optional

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `iPred_lookup_req_valid` | 1 | BPU→iPred | Target prediction request |
| `iPred_lookup_pc` | AddrWidth | BPU→iPred | Branch PC |
| `iPred_lookup_tid` | ThreadIdWidth | BPU→iPred | Thread ID |
| `iPred_lookup_hit` | 1 | iPred→BPU | Indirect predictor hit |
| `iPred_lookup_target` | AddrWidth | iPred→BPU | Predicted target |
| `iPred_lookup_bb_idx` | `log2(IndHistDepth)` | iPred→BPU | Checkpoint index |
| `iPred_spec_update_valid` | 1 | BPU→iPred | Speculative history update |
| `iPred_spec_update_taken` | 1 | BPU→iPred | Predicted direction |
| `iPred_spec_update_target` | AddrWidth | BPU→iPred | Predicted target |
| `iPred_spec_update_br_type` | BranchTypeWidth | BPU→iPred | Branch type |
| `iPred_spec_update_bb_idx` | `log2(IndHistDepth)` | BPU→iPred | Checkpoint index |
| `iPred_correct_valid` | 1 | BPU→iPred | Corrective squash: install correct target |
| `iPred_correct_pc` | AddrWidth | BPU→iPred | Branch PC |
| `iPred_correct_taken` | 1 | BPU→iPred | Actual direction |
| `iPred_correct_target` | AddrWidth | BPU→iPred | Correct target |
| `iPred_correct_bb_idx` | `log2(IndHistDepth)` | BPU→iPred | Checkpoint index |
| `iPred_squash_to_valid` | 1 | BPU→iPred | Bulk squash: restore from checkpoint |
| `iPred_squash_to_tid` | ThreadIdWidth | BPU→iPred | Thread ID |
| `iPred_squash_to_bb_idx` | `log2(IndHistDepth)` | BPU→iPred | Checkpoint index |
| `iPred_commit_valid` | 1 | BPU→iPred | Commit: release checkpoint |
| `iPred_commit_tid` | ThreadIdWidth | BPU→iPred | Thread ID |
| `iPred_commit_bb_idx` | `log2(IndHistDepth)` | BPU→iPred | Checkpoint index |

---

## 2. Internal Data Structures

### 2.1 hist_buf Entry (PredictorHistory)

Each predicted branch allocates an entry. Fixed-width SRAM record indexed by `bb_idx`.

| Field | Width | Description |
|-------|-------|-------------|
| `type` | 3 bits | BranchType: `NoBranch=0`, `Return=1`, `CallDirect=2`, `CallIndirect=3`, `DirectCond=4`, `DirectUncond=5`, `IndirectCond=6`, `IndirectUncond=7` |
| `call` | 1 bit | Instruction is a call |
| `uncond` | 1 bit | Instruction is unconditional |
| `mispredict` | 1 bit | Set at corrective squash; read at commit for statistics |
| `condHistIdx` | `log2(CondHistDepth)` bits | cPred checkpoint index |
| `rasHistIdx` | `log2(RASHistDepth)` bits | RAS checkpoint index (invalid sentinel if not call/return) |
| `indHistIdx` | `log2(IndHistDepth)` bits | iPred checkpoint index (invalid sentinel if not indirect) |

Fields stored in ROB (accessed via `bb_idx` at commit/squash): `seqNum`, `pc`, `actuallyTaken`, `target`.
Fields consumed at prediction time (not stored): `predTaken`, `condPred`, `btbHit`, `targetProvider`.

### 2.2 Linked-List StorageManager

All five storage structures (FTQ, hist_buf, cPred checkpoint, RAS checkpoint, iPred checkpoint) share the same StorageManager design. See [Frontend_Block_Spec.md](Frontend_Block_Spec.md) Section 2.2 for full specification.

**hist_buf payload SRAM:**

```
data[N]  : type(3) + call(1) + uncond(1) + mispredict(1) +
           condHistIdx(log2(CondHistDepth)) +
           rasHistIdx(log2(RASHistDepth)) +
           indHistIdx(log2(IndHistDepth))
next[N]  : log2(N) bits
valid[N] : 1 bit

Per thread:
  head[tid]  : log2(N) bits (INVALID if empty)
  tail[tid]  : log2(N) bits (INVALID if empty)
  count[tid] : log2(N)+1 bits
```

**Operations:**
- `alloc(tid)` → `bb_idx`: Allocate at tail. O(1).
- `release_head(tid)`: Advance head on commit. O(1).
- `squash_to(tid, bb_idx)`: Truncate tail to `bb_idx`. O(1) restart, background FSM cleanup.
- `get_by_index(idx)`: Direct SRAM read. O(1).
- `reset(tid)`: Clear all entries for a thread.
- `insert_after(tid, pred_idx, payload)`: Insert new entry after `pred_idx`. O(1). Used for placeholder allocation.

### 2.3 Checkpoint SRAMs

Each sub-predictor maintains its own checkpoint SRAM, all indexed by the same `bb_idx`.

| Checkpoint SRAM | Content | Depth |
|-----------------|---------|-------|
| cPred Checkpoint | GHR snapshot + table indices | `MaxBPUHistoryDepth` |
| RAS Checkpoint | tos, used, pushed, poped, saved_tos_addr | `MaxBPUHistoryDepth` |
| iPred Checkpoint | ghr, path_hist | `MaxBPUHistoryDepth` |

Non-participating predictors write `valid=False` at `bb_idx` to keep all SRAMs synchronized.

### 2.4 Sub-Predictor Activation by BranchType

| BranchType | RAS | iPred | Condition |
|------------|-----|-------|-----------|
| `NoBranch` | — | — | Not a branch |
| `Return` | Pop | — | |
| `CallDirect` | Push | — | |
| `CallIndirect` | Push | Lookup | If `predTaken && branch_detected` |
| `DirectCond` | — | — | |
| `DirectUncond` | — | — | |
| `IndirectCond` | — | Lookup | If `predTaken && branch_detected` |
| `IndirectUncond` | — | Lookup | If `predTaken && branch_detected` |

`branch_detected = btbHit || !requiresBTBHit`. When `requiresBTBHit=true` (decoupled-mode default), all RAS/iPred activations are gated by BTB hit.

### 2.5 TargetProvider Priority

| Priority | Provider | Condition |
|----------|----------|-----------|
| 1 | RAS | Return, RAS non-empty |
| 2 | Indirect | Indirect (not return), predicted taken, iPred hit |
| 3 | BTB | BTB hit, predicted taken |
| 4 | Fallthrough | No target found; `predTaken` forced to `false` |

---

## 3. Functionalities

### 3.1 `predict()` — Branch Prediction

**Description:** Primary prediction function. Consults sub-predictors in priority order, allocates `hist_buf` entry and all checkpoint SRAMs at the same `bb_idx`.

**Trigger:** `bpu_predict_req_valid` asserted by BAC.

**Input:** `bpu_predict_pc`, `bpu_predict_tid`.

**Output:** `bpu_predict_taken`, `bpu_predict_target`, `bpu_predict_bb_idx` (`bb_idx`).

**Pseudo code:**

```
predict(tid, pc):
    // Phase 0: ATOMIC PRE-COMMIT pool check (ADR-0044, 2026-09-15,
    // v-lb-timeout). BEFORE issuing any allocation, prove the predict's whole
    // per-path need can be covered by EVERY pool it will touch: the hist_buf
    // free-row + per-cycle pending-alloc budget, AND each applicable
    // checkpoint SM's free-row + budget (cPred ck on every BTB-hit predict;
    // RAS ck on a call; iPred ck on an indirect — an over-approximation that
    // never under-counts, conservative rejects are recoverable backpressure).
    // Coverage is evaluated on each SM's FRESH same-cycle _next_* state
    // (_count_free_available / is_full — the ADR-0004 pending-buffer view; the
    // composition orders <SM>.up_process before bac.up_tick so "fresh" is
    // guaranteed, ADR-0044 Part 1). Any pool short => REJECT the entire
    // predict: return (resp_valid=0, bpu_hist_full=1) and allocate NOTHING —
    // no history row, no checkpoint, no speculative GHR update, no BTB access
    // side effects. The request is idempotent and BAC retries it unchanged
    // next cycle (§1.1 rejected-predict protocol, §6.1 Stalled).
    //
    // This REPLACES the former partial-alloc window (pre-ADR-0044: the cpred
    // lookup allocated its ck BEFORE hist_buf.alloc ran, so a later hist-side
    // refusal or a schedule-stale fullness read could orphan the already-
    // allocated ck -> monotonic checkpoint-pool leak -> entry-gate deadlock,
    // the rv64ui-v-lb TIMEOUT@perm 832989866). The invariant restored is
    // ADR-0014's exact 1:1 hist<->ck: a ck is allocated if and only if the
    // hist row that owns it lands in the same predict.
    //
    // Consequence for LATER allocations: after a covered pre-commit check, a
    // mid-predict allocation failure (e.g. hist_alloc raising) is
    // structurally unreachable within a covered predict — it is a
    // should-never-fire assertion, NOT a legal backpressure return. (The
    // 2026-09-13 v-clz and 2026-09-14 bclri pool-full/mid-predict-backpressure
    // clauses are thereby folded into this single atomic check; their
    // TRANSIENT-not-a-leak reasoning stands — squash_to truncation remains the
    // recovery path the backpressured BAC waits on, §3.4 Step 1.)
    if not all_pools_can_cover(need): return (resp_valid=0)

    bb_idx ← hist_buf.alloc(tid)

    // Phase 1: Direction prediction (parallel with Phase 2 BTB)
    condPred ← cPred.lookup(tid, pc)    // returns taken, condHistIdx
    uncond ← (branch_type is unconditional)  // from BTB entry
    if uncond: condPred ← true
    predTaken ← condPred

    // Phase 2: Target resolution
    targetProvider ← NoTarget

    // BTB lookup (always)
    btbHit, btb_target, btb_type, btb_is_call, btb_is_return,
      btb_is_indirect, btb_is_uncond, btb_inst_size ← BTB.access(tid, pc)
    if btbHit && predTaken:
        targetProvider ← BTB
        target ← btb_target

    branch_detected ← btbHit || !requiresBTBHit

    // RAS (gated by branch_detected)
    if ras && branch_detected:
        if btb_is_call:
            return_addr ← pc + (btb_inst_size ? 4 : 2)   // 1-bit: 0=16-bit, 1=32-bit
            rasHistIdx ← RAS.push(tid, return_addr)
        else if btb_is_return:
            return_addr ← RAS.pop(tid)
            if !RAS.empty:
                target ← return_addr
                targetProvider ← RAS

    // Indirect predictor (gated by branch_detected, predTaken, not return)
    if iPred && predTaken && branch_detected && btb_is_indirect && !btb_is_return:
        itarget ← iPred.lookup(tid, bb_idx, pc)
        if itarget:
            targetProvider ← Indirect
            target ← itarget

    // Fallthrough
    if targetProvider == NoTarget:
        target ← advancePC(pc)
        predTaken ← false

    // Phase 3: Speculative history update
    // ADR-0042 (2026-09-11): the GHR advances ONLY for a BTB-hit CONDITIONAL
    // branch, by its final predicted direction.  An unconditional / return /
    // indirect branch still carries predTaken (=1) for its own prediction and
    // for the target mux, but contributes NO bit and NO shift to the GHR
    // (cPred_update_hist_uncond is honoured, not ignored).
    cPred.updateHistories(tid, pc, uncond, predTaken, target, condHistIdx)
       //  -> counter/index path for all branches; GHR shift iff !uncond
    if iPred:
        iPred.specUpdate(tid, bb_idx, pc, predTaken, target, branch_type, indHistIdx)

    // Phase 4: Write hist_buf entry
    hist_buf[bb_idx] ← {type=btb_type, call=btb_is_call, uncond,
                         mispredict=False, condHistIdx, rasHistIdx, indHistIdx}
    // Non-participating predictors: write valid=False at bb_idx

    // ADR-0042: the cond checkpoint at condHistIdx carries the GHR value the
    // register holds AFTER this branch's event — (R<<1)|predTaken for a
    // BTB-hit conditional, R UNCHANGED for a branch the GHR does not track.
    // It must never be derived from the direction counter table.

    return (taken=predTaken, target=target, bb_idx=bb_idx)
```

**Parallelism:** Phases 1 and 2 (BTB + cPred) are fully parallel. RAS/iPred depend on BTB result when `requiresBTBHit=true`. Phase 4 is parallel SRAM writes.

### 3.2 `update()` — Commit-Time Training

**Description:** Walk `hist_buf` from `head[tid]` to `target_bb_idx`, train predictors with committed ground truth. Terminates when `curr_idx > target_bb_idx` (bb_idx comparison, not seqnum).

**Trigger:** `bpu_update_valid` asserted by BAC.

**Input:** `bpu_update_bb_idx`, `bpu_update_tid`.

**Output:** None (internal state update).

> **Update (ADR cl_model_checklist_review 0002, 2026-07-23):** `_do_update()` was restructured into a **per-thread multi-cycle FSM** that processes **ONE history entry per cycle** (not `commitWidth` per cycle as stated in the Multi-cycle note below). The pending-update buffer is now fixed-size: **one slot per thread** instead of a dynamic list bounded by `max_hist_depth`. The pseudo-code's `while`-loop is replaced by the registered FSM state `_state_update_fsm_active` / `_state_update_fsm_target` (committed by `@update_ff`) plus next-state wires `_next_update_fsm_active` / `_next_update_fsm_target` (computed by `@update_once`), with `_pending_update_req` / `_pending_update_valid` holding one pending update per thread. `bpu_update_bb_idx` is the walk boundary. Sub-component calls (`cpred.train_req`, `ras.commit_req`, `btb.update_req`, `hist_release_head`) are buffered through CallerIfcCL interfaces in combinational context (satisfying ADR 0004). The pseudo-code below is retained for its *logical* description of per-entry training; the *timing/structure* is superseded by the FSM. See `../changes/cl_model_checklist_review/adr/0002-multi-cycle-history-walk-fsm.md`.

**Pseudo code:**

```
update(target_bb_idx, tid):
    curr_idx ← head[tid]
    while curr_idx != INVALID:
        entry ← hist_buf[curr_idx]
        rob_entry ← ROB[curr_idx]
        if curr_idx > target_bb_idx: break    // bb_idx comparison, not seqnum
        commitBranch(tid, curr_idx, entry, rob_entry)
        curr_idx ← next[curr_idx]

commitBranch(tid, bb_idx, entry, rob_entry):
    // 1. cPred: train counter tables with ground truth
    cPred.train(rob_entry.pc, rob_entry.actuallyTaken, entry.condHistIdx, squashed=False)

    // 2. iPred: commit speculative state, release checkpoint
    if iPred: iPred.commit(tid, entry.indHistIdx)

    // 3. RAS: release checkpoint (mispredict is statistics-only)
    if ras: ras.commit(tid, entry.rasHistIdx, entry.mispredict, entry.type)

    // 4. BTB update (if actuallyTaken && !updateBTBAtSquash)
    if rob_entry.actuallyTaken && !updateBTBAtSquash:
        updateBTB(tid, rob_entry.pc, rob_entry.target, entry.type)

    // 5. Release hist_buf entry
    hist_buf.release_head(tid)
```

**Multi-cycle:** Process up to `commitWidth` entries per cycle. Steps 1–4 write independent SRAMs and may be parallelized.

> **Update (M-B, plan-set `2026-09-07` Problem B; REVISED 2026-09-08 — Part 2 latched boundary + leak assert retained, Part 1 type-0 promote DROPPED, see §3.3 and ADR 0022):** the commit-walk **release gate** (ADR-0016) is re-keyed off a **latched committed-block-end boundary**, not the *instantaneous* newest-commit `end_of_bb` flag. The old `_do_update_step` gate released the head only when the *current* commit's `bpu_update_tgt_end` was set OR the head was `endBlocked`. Under an Sv39 trap storm the instantaneous flag is rarely set at the cycle a held head is examined, so committed mid-block conditional heads were held indefinitely and the `hist_buf` row pool ratcheted to full (the `+796` leak), which the M-A reject-stall then throttled into fetch starvation.
>
> The release rule is now: free the head iff **`head_is_block_terminal (bpu_update_tgt_end) OR endBlocked OR a committed-block-end boundary is latched for the thread`**. The boundary is a per-thread latch `_state_commit_eob_boundary[tid]` (the `bpu_update_bb_idx` of the most recent commit whose instruction is the block terminal), advanced on every `bpu_update_tgt_end`, **cleared when that boundary row is itself released or by a squash**. Because the walk only ever examines the head (the *oldest* live row), a live latch implies the head is at-or-older than the committed terminal ⇒ the head's own block retired (in-order commit) and it may drain — at up to **1 row/cycle**, decoupled from the current commit's flag. The walk is **re-armed** from a latched boundary even after a squash de-activated it, so a committed backlog drains autonomously instead of stalling until the next update.
>
> **Invariant preserved (ADR-0016 shared-row protection):** a genuinely in-flight shared row (`[beq, jal]`, ADR-0015 promote) is *never* released early — its block terminal has not committed, so it is neither the instant terminal, nor `endBlocked`, nor covered by a latched boundary that reaches it. It stays held exactly as before.
>
> **Leak assert (Part 3):** (primary) a live head that owns its cPred checkpoint (`condOwnAlloc=1`, `condBbIdx>=0`) while a block-end boundary is latched must drain within `_MB_LEAK_BOUND` (≤4) cycles — the `+796` signature; (secondary) at a quiescent `drain-complete` point (all-thread `hist_buf` empty) `hist_alloc_total == hist_rel_commit_total + hist_rel_squash_total` (each row accounted once). Both are silent in correct runs; both are provable to fire with the Part-2 drain disabled (`PYO3_MB_DISABLE=part2` negative test). See ADR 0022.

### 3.3 `squash()` — Bulk History Only (type=0)

**Description:** Bulk squash all FTQ-anchored speculative histories. Restores BPU state to the checkpoint at `oldest_anchor`. Used for fetch resteer, drain, and other non-corrective squash paths.

**Trigger:** `bpu_squash_valid=1` and `bpu_squash_type=0`.

**Input:** `bpu_squash_tid`, `bpu_squash_bb_idx` (carries `oldest_anchor`).

**Output:** None.

**Pseudo code:**

```
squash(tid, oldest_anchor):
    if oldest_anchor >= 0:
        hist_buf.squash_to(tid, oldest_anchor)
        cPred.squash_to(tid, oldest_anchor)
        RAS.squash_to(tid, oldest_anchor)
        iPred.squash_to(tid, oldest_anchor)
    // Background FSM frees entries from oldest_anchor+1 to old tail
```

**Key property:** O(1) restart — tail pointer update completes in one cycle. Response is computed immediately in `_buffer_squash` (@update_once), not deferred to @update_ff.

> **Revision (M-B Part 1 DROPPED, grill gate 2026-09-08):** the M-B round-1 implementer had added a type-0 promote — `endBlocked=True` on a committed conditional anchor (`condOwnAlloc=1`, `condBbIdx>=0`, `!uncond`) after `_bulk_squash_to`, so its commit walk would free its own hist + checkpoint rows. The trigger analyzer PROVED this fires on **FETCH-RESTEER** squashes (BAC priority 4 `bac_resteer` → `_squash_bpu_histories` → `bpu_squash_to`) that are **neither traps nor branch resolutions** — promoting a never-resolved conditional's row lets its commit walk train cPred + shift GHR + release hist + release the checkpoint + re-install BTB (`rv64uc-v-rvc` 39K→TIMEOUT via checkpoint-SM pin + permanent M-A stall). It is also structurally **unreachable for actual traps** in the current wiring (single pending-squash slot per thread overwritten before processing; the commit-origin Simple sends `bb_idx=-1`), so it was dead code for the trap-storm leak it targeted. **Type-0 squash is canonical again: `_bulk_squash_to` only — no anchor marking, no train, no BTB update.** A resteer truncates younger rows (undoing younger speculation) but must never promote the anchor. `endBlocked` is set ONLY by the type-1 corrective (§3.4). The handshake gaps the promote was written around — (a) the one-slot squash-overwrite, (b) `bb_idx=-1` on commit-origin Simple — are spec gaps tracked SEPARATELY, not fixed here. See ADR 0022 (revised).

### 3.4 `squash()` — Corrective Squash (type=1)

**Description:** Squash all entries younger than `bb_idx`, then correct the mispredicted entry at `bb_idx`. Subsumes the bulk history squash since `bb_idx ≥ oldest_anchor` — no separate `squashBpuHistories()` call needed.

**Trigger:** `bpu_squash_valid=1` and `bpu_squash_type=1`.

**Input:** `bpu_squash_tid`, `bpu_squash_bb_idx`, `bpu_squash_pc`, `bpu_squash_taken`, `bpu_squash_target`.

**Output:** None.

**Pseudo code:**

```
squash(tid, bb_idx, pc, actually_taken, target):
    // Step 1: Bulk squash all younger entries (must precede correction)
    hist_buf.squash_to(tid, bb_idx)
    cPred.squash_to(tid, bb_idx)
    RAS.squash_to(tid, bb_idx)
    iPred.squash_to(tid, bb_idx)
    // Pool-full recovery (2026-09-13, v-clz fix): squash_to truncates the ck /
    // hist lists to the anchor and returns every younger row to the free list.
    // This is the ONLY release path a backpressured BAC waits on: a pool-full
    // rejected prediction (§3.1) leaves the same-cycle target ck as an orphan
    // row at the list tail; the next squash_to frees it and un-stalls BAC.

    // Step 2: Correct the mispredicted entry
    entry ← hist_buf[bb_idx]
    entry.mispredict ← true

    // Step 3: Correct cPred — replay correct direction into GHR
    cPred.train(pc, actually_taken, entry.condHistIdx, squashed=True)
    // Counter-table update is routed UNIFORMLY by the cfg_train_mode knob
    // (2026-09-05 grill decision — no per-branch split):
    //   * cfg_train_mode="squash" (DEFAULT): this squashed arm ALWAYS updates
    //     the counter at (pc, restored-checkpoint GHR). The commit walk's
    //     non-squashed arm never updates the counter (GHR-replay only).
    //   * cfg_train_mode="commit": this squashed arm does NOT update the
    //     counter (GHR-replay only); the commit walk's non-squashed arm ALWAYS
    //     updates it.
    // The GHR replay of the correct direction runs in both arms in both modes.
    // This supersedes the older §3.5.3 SPLIT (2026-08-16, rv64vv arc), which
    // trained a BTB-miss PLACEHOLDER (type=2) entry here at squash time but a
    // looked-up (non-placeholder) entry only at its commit walk. Under the
    // uniform mode the cPred_train_no_lookup flag is hist-row bookkeeping only
    // and no longer steers the counter update. Install-on-first-taken
    // (bpred_unit_cl.py) handles BTB admission independently of the counter.

    // Step 4: Correct iPred — install correct target
    if iPred: iPred.correct(tid, bb_idx, pc, actually_taken, target, entry.type)

    // Step 5: Correct RAS — always apply if actuallyTaken
    if actually_taken:
        if isReturn(entry.type): RAS.pop(tid)
        elif isCall(entry.type): RAS.push(tid, pc + (entry.inst_size ? 4 : 2))
    // If !actually_taken: no correction needed (squash_to already restored
    // pre-prediction state, and the branch was not taken so no RAS modification
    // should exist)

    // Step 6: BTB update (if updateBTBAtSquash)
    if actually_taken && updateBTBAtSquash:
        updateBTB(tid, pc, target, entry.type)
```

**Ordering:** Step 1 must precede Steps 3–5 to prevent corrective GHR replay from being undone by `squash_to`.

**RAS correction logic after `squash_to`:**

| `actuallyTaken` | Action | Rationale |
|-----------------|--------|-----------|
| `true` | Apply correct push (call) or pop (return) | `squash_to` undid prediction-time modification; re-apply with correct direction |
| `false` | No correction | `squash_to` already restored pre-prediction state; branch was not taken so no RAS modification should exist |

**Placeholder compatibility:** The type=1 corrective squash at commit time works unchanged when the mispredicted entry is a placeholder allocated by type=2. The placeholder entry at `new_bb_idx` is valid with proper `condHistIdx` (cloned from the anchor entry), so `squash_to(bb_idx)` and subsequent correction steps operate correctly.

### 3.5 `updateBTB()` — Internal BTB Update

**Description:** Install/update branch target in BTB with metadata. Called from `commitBranch()` and corrective squash.

**Gating rules (when `!requiresBTBHit`):**
- Skip BTB update for returns (RAS handles them)
- Skip BTB update for indirect branches when iPred is present (redundant)
- When iPred is absent, indirect branches ARE installed in BTB as fallback

### 3.6 `squash_placeholder()` — Placeholder Allocation (type=2)

**Description:** Allocate a placeholder `hist_buf` entry after `anchor_bb_idx` without squashing younger entries. Used when Decode detects a BTB miss on a taken branch — the placeholder provides a valid `bb_idx` for the ROB entry before the full corrective squash arrives at commit time.

**Trigger:** `bpu_squash_valid=1` and `bpu_squash_type=2`.

**Input:** `bpu_squash_tid`, `bpu_squash_pc`, `bpu_squash_target`, `bpu_squash_taken`, `bpu_squash_branch_type`, `bpu_squash_is_call`, `bpu_squash_is_uncond`, `bpu_squash_inst_size`, `bpu_squash_anchor_bb_idx`.

**Output:** `bpu_squash_resp_valid=1` + `bpu_squash_resp_bb_idx`.

**Response timing:** `_buffer_squash` (in @update_once) computes the response immediately by calling `insert_after()` (pure Python index reservation). Returns `valid=True` with `bb_idx` if StorageManager has space, `valid=False` if full. `_do_squash_placeholder` skips `insert_after` when pre-allocated by `_buffer_squash`.

**Pseudo code:**

```
squash_placeholder(tid, anchor_bb_idx, pc, target, taken, branch_type,
                   is_call, is_uncond, inst_size):
    // 1. Read anchor entry to get condHistIdx
    anchor_entry ← hist_buf[anchor_bb_idx]
    if !anchor_entry.valid: return

    // 2. Clone cpred checkpoint
    cpred.squash_to_req(clone=True, tid=tid,
                        bb_idx=anchor_entry.condHistIdx) → new_cond_idx

    // 3. Allocate hist_buf placeholder via insert_after
    new_bb_idx ← hist_buf.insert_after(tid, anchor_bb_idx, {
        type=branch_type, call=is_call, uncond=is_uncond,
        mispredict=True, condHistIdx=new_cond_idx, ...})

    // 4. Update BTB with the correct target
    btb.update_req(pc=pc, target=target, tid=tid, type=branch_type,
                   is_call=is_call, is_uncond=is_uncond,
                   inst_size=inst_size, ...)

    // 5. Return new_bb_idx via squash_resp
    return new_bb_idx
```

**Key properties:**
- No sub-predictor `squash_to` is performed — younger speculative state is preserved.
- The placeholder entry is marked `mispredict=True` so the commit-time corrective squash treats it correctly.
- The cPred checkpoint is cloned (not squashed) to give the placeholder a valid `condHistIdx`.
- BTB is updated immediately so subsequent predictions for this PC hit.

### 3.7 Return Address Computation

**HW rule:** Return address = `pc + instSize`, where `instSize` is the 1-bit field from the BTB entry (`0`=16-bit → 2 bytes, `1`=32-bit → 4 bytes). Do not implement ISA-specific `buildRetPC()` virtual dispatch — it is not synthesizable.

---

## 4. Timing

### 4.1 Prediction Path (Critical)

**Single-cycle BPU (`requiresBTBHit=false` or small BTB):**

```
Cycle N:  bpu_predict_req_valid + bpu_predict_pc
          ↓ combinational
          BTB lookup + cPred lookup (parallel)
          RAS push/pop + iPred lookup (parallel, branch type from predecode)
          Target mux + direction mux
          ↓
Cycle N:  bpu_predict_resp_valid + bpu_predict_taken + bpu_predict_target
```

**2-cycle BPU (large TAGE or `requiresBTBHit=true` with pipelined BTB):**

```
Cycle N:    Phase 1: BTB tag compare + cPred phase 1
            ↓ registered
Cycle N+1:  Phase 2: BTB data read + RAS/iPred (gated by BTB hit) + cPred phase 2
            Target mux + direction mux
            ↓
Cycle N+1:  bpu_predict_resp_valid
```

FTQ absorbs multi-cycle BPU latency — pipeline throughput unaffected.

### 4.2 Update Path (Non-Critical)

```
Cycle M:    bpu_update_valid + bpu_update_bb_idx
            ↓ registered
Cycle M+K:  Walk hist_buf from head[tid], train sub-predictors
            Per entry: cPred.train + iPred.commit + ras.commit + BTB.update (parallel, 1 cycle)
            Total: N cycles for N committed entries (parallel sub-predictors)
```

### 4.3 Squash Path (Non-Critical)

```
Cycle S:      bpu_squash_valid asserted
              _buffer_squash computes response immediately (same-cycle)
              Type=0/1: O(1), always succeeds
              Type=2: insert_after() immediately; returns valid/bb_idx or valid=False
Cycle S+1:    squash_to(tid, bb_idx) on all 4 BPU SRAMs — O(1) tail update
              Prediction can restart immediately
Cycle S+2..K: Background FSM frees entries
              (if corrective: correct cPred, iPred, RAS for mispredicted branch)
```

### 4.4 Checkpoint Restore Latency

| Operation | Latency |
|-----------|---------|
| `squash_to(tid, bb_idx)` — tail update | 1 cycle |
| Sub-predictor state restore | 1 cycle |
| Background FSM cleanup | Multi-cycle, non-blocking |
| Corrective squash (single entry) | 1–2 cycles additional |

### 4.5 Speculative History Update Timing

| Sub-Predictor | Speculative Update | Gated by `speculativeHistUpdate`? |
|---------------|-------------------|----------------------------------|
| cPred | At prediction time via `updateHistories()` | Yes |
| RAS | At prediction time via push/pop | No — always speculative |
| iPred | At prediction time via `specUpdate()` | No — always speculative |

Rationale: RAS must be updated speculatively for subsequent return predictions. iPred needs speculative path history for subsequent indirect predictions. Both have independent checkpoint/restore mechanisms.

---

## 5. Major Data Flows

### 5.1 Prediction Flow (Decoupled Mode)

```
BAC.generateFetchTargets()
  → bpu_predict_req_valid + pc
  → BPU.predict():
      hist_buf.alloc(tid) → bb_idx
      BTB.access() → hit/target/type/metadata
      cPred.lookup() → direction + condHistIdx
      RAS.push/pop() → target + rasHistIdx
      iPred.lookup() → target + indHistIdx
      Target mux → final target
      cPred.updateHistories() + iPred.specUpdate()
      Write hist_buf[bb_idx]
  → bpu_predict_resp_valid + taken + target + bb_idx
  → FTQ.insert(bb_idx, ...)
```

### 5.2 Commit Flow

```
Commit sends bb_idx → BAC → bpu_update_valid + bb_idx
  → BPU.update():
      Walk hist_buf from head[tid]
      For each entry (curr_idx ≤ target_bb_idx):
        Read ROB[bb_idx] → pc, actuallyTaken, target
        cPred.train() + iPred.commit() + ras.commit() + updateBTB()
        hist_buf.release_head(tid)
```

### 5.3 Corrective Squash Flow

```
Commit/Decode mispredict → BAC
  → bpu_squash_valid + type=1 + bb_idx + pc + actually_taken + target
  → BPU.squash():
      squash_to(tid, bb_idx) on all 4 SRAMs
      Correct cPred (replay GHR), iPred (install target), RAS (push/pop if actuallyTaken)
  → BAC resumes generateFetchTargets() from corrected PC
```

### 5.4 Bulk History Squash Flow (Non-Corrective)

```
Fetch resteer / drain → BAC
  → bpu_squash_valid + type=0 + bb_idx(=oldest_anchor)
  → BPU.squash():
      squash_to(tid, oldest_anchor) on all 4 SRAMs
  → BAC resumes generateFetchTargets()
```

### 5.5 Placeholder Allocation Flow

```
Decode detects BTB-miss taken branch → BAC
  → bpu_squash_valid + type=2 + pc + target + taken + branch_type
    + is_call + is_uncond + inst_size + anchor_bb_idx
  → BPU.squash_placeholder():
      _buffer_squash computes response immediately (same-cycle)
      Read hist_buf[anchor_bb_idx] → anchor_entry
      cPred.squash_to_req(clone=True, tid, anchor_entry.condHistIdx) → new_cond_idx
      hist_buf.insert_after(tid, anchor_bb_idx, placeholder_entry) → new_bb_idx
      BTB.update(pc, target, ...)
  → bpu_squash_resp_valid + bpu_squash_resp_bb_idx (or valid=False if full)
  → BAC allocates ROB entry at new_bb_idx
  → Later at commit: corrective squash (type=1) at new_bb_idx
```

---

## 6. Control FSM States, Transitions and Actions

The BPredUnit is not a pipeline stage — it is a shared resource with no per-thread FSM. Its operational state is derived from the `hist_buf` StorageManager and sub-predictor states.

### 6.1 Operational States (Derived)

| State | Condition | Behavior |
|-------|-----------|----------|
| **Ready** | `!bpu_hist_full && bpu_predict_req_ready` | Accept prediction requests |
| **Stalled** | `bpu_hist_full` | Cannot accept prediction requests; **BAC stalls** — no FTQ entry for the pending branch, `bacPC` unchanged, request retried next cycle (§1.1 rejected-predict protocol). Stalling is the only legal behavior; a fall-through FT with a placeholder anchor is a protocol violation |
| **Busy** | `!bpu_predict_req_ready` (multi-cycle BPU) | Internal pipeline occupied; cannot accept new request — BAC stalls the same way |
| **Draining** | `bpu_drain_complete == 0` | Outstanding entries exist; not fully drained |
| **Drained** | `bpu_drain_complete == 1` | All internal queues empty |

### 6.2 State Transitions

| From | To | Condition |
|------|----|-----------|
| Ready | Stalled | `hist_buf.count[tid] == N` (full) |
| Stalled | Ready | `hist_buf.release_head()` frees an entry |
| Ready | Busy | Multi-cycle BPU pipeline occupied |
| Busy | Ready | BPU internal pipeline completes |
| Any | Draining | Outstanding entries exist |
| Draining | Drained | All `count[tid] == 0` for all threads + all checkpoint SRAMs empty |

### 6.3 Reset and Initialization

| State | Reset Value |
|-------|-------------|
| `hist_buf` | `head[tid]=INVALID`, `tail[tid]=INVALID`, `count[tid]=0`, all `valid[N]=0` |
| cPred checkpoint SRAM | Same as hist_buf |
| RAS checkpoint SRAM | Same as hist_buf |
| iPred checkpoint SRAM | Same as hist_buf |
| cPred counter tables | Weakly-taken/not-taken (e.g., 2-bit counters at `10` or `01`) |
| RAS stack | Zeroed |
| BTB entries | Invalid |
| iPred tables | Cleared |

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `numThreads` | 1 | Hardware threads. Per-thread `head`/`tail` pointers |
| `requiresBTBHit` | `true` | RAS/iPred only activate on BTB hit. Decoupled-mode default |
| `updateBTBAtSquash` | `false` | BTB updated at commit (recommended). `true` = update at squash (risks pollution) |
| `speculativeHistUpdate` | `true` | cPred history updated speculatively. RAS/iPred always speculative |
| `MaxBPUHistoryDepth` | Auto | `≥ FTQSize + commitWidth × commitLatency`. `BasicBlockIdxWidth = log2(MaxBPUHistoryDepth + 1)` |
| `btbEntries` | 4096 | BTB total entries |
| `btbWays` | 4 | BTB associativity |
| `btbTagBits` | 16 | BTB tag width |
| `rasDepth` | 32 | RAS entries per thread |
| `CondHistCheckpointWidth` | Derived | cPred checkpoint bits per entry. Varies by predictor: ~20 (gshare) to ~500 (TAGE-8) |
| `bpuLatency` | 1 | BPU pipeline depth (1 or 2 cycles) |
| `commitWidth` | 8 | Max branches committed per cycle |
| `instShiftAmt` | 2 | PC shift for predictor indexing (2 for RISC-V 4-byte inst) |

**BTB entry storage (HW decomposition of C++ `StaticInstPtr`):** tag, target PC, BranchType, `is_call`, `is_return`, `is_indirect`, `is_uncond`, `inst_size` (1 bit: `0`=16-bit, `1`=32-bit).

**BTB write port arbitration:** When `updateBTBAtSquash=true`, corrective squash BTB write takes priority over commit BTB write. When `false`, only commit path writes BTB (no conflict possible).
