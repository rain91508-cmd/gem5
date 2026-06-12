# BAC (Branch and Address Calculation) — Detailed Block-Level Specification

> **Parent spec:** `HW_Friendly_O3_Architecture_Spec.md` (top-level architecture spec)
> **gem5 reference:** `src/cpu/o3/bac.hh`, `src/cpu/o3/bac.cc`

---
## 1. Block Overview

### 1.1 Role in the Pipeline

BAC sits at the head of the O3 frontend pipeline. It generates fetch targets
(basic blocks) by leveraging the Branch Predictor Unit (BPredUnit) and the Branch
Target Buffer (BTB). BAC operates in one of two modes:

- **Decoupled mode (active):** BAC runs as a separate pipeline stage ahead of
  Fetch. It scans the instruction stream via BTB lookups, predicts branch
  directions, and inserts completed fetch targets into the Fetch Target Queue
  (FTQ). Fetch consumes FTQ entries to drive I-cache access.
- **Coupled mode (passive):** BAC remains idle and does not generate fetch
  targets. Branch prediction is triggered inline by Fetch via the `updatePC()`
  combinational call. The FTQ is unused.

> **⚠ HARDWARE IMPLEMENTATION NOTE — Decoupled Mode Only:** The Frontend Block
> Spec (`Frontend_Block_Spec.md`) specifies that **hardware implementations
> only need to support decoupled mode**. Coupled mode is a legacy gem5 C++
> artifact that places the BPU prediction on Fetch's combinational critical
> path (405–600 ps), which does not close timing at ≥2 GHz. All new hardware
> designs should use decoupled mode exclusively. Coupled-mode documentation is
> retained in this spec for gem5 C++ reference only and is marked as
> **[Legacy — Coupled Mode]** throughout.

In both modes, BAC processes backward-bus squash signals (from Commit, Decode,
and Fetch) to redirect the frontend and recover branch predictor state.

**Primary responsibilities:**

1. **Fetch target generation** (decoupled only) — Scan consecutive instruction
   addresses using BTB lookups to locate branches, predict taken/not-taken
   directions, and emit completed fetch targets (start PC, end PC, predicted
   target, branch flags) into the FTQ.
2. **Branch prediction** — Query the BPredUnit for direction and target
   predictions. In decoupled mode, predictions are made during fetch target
   creation. In coupled mode, predictions are made inline during Fetch's
   `updatePC()` call.
3. **Pre-decode reconciliation** (decoupled only) — When Fetch pre-decodes an
   actual branch instruction, reconcile it with the BPU prediction already stored
   in the FTQ entry. Handle mismatches (branch type mismatch, multi-branch
   microcoded instructions) by squashing BPU histories and locking the FTQ.
4. **Squash handling** — Process squash signals from Commit (mispredicts, traps,
   interrupts), Decode (early mispredicts), and Fetch (internal redirects). On
   squash: revert speculative BPU histories in the FTQ, flush the FTQ, redirect
   `bacPC` to the corrected address.
5. **BPU training** — Forward resolved branch outcomes (from Commit's
   `doneSeqNum`) to the BPredUnit for predictor state updates.
6. **FTQ back-pressure management** — Monitor FTQ full/locked status and gate
   prediction output accordingly, transitioning between `Running`, `FTQFull`,
   and `FTQLocked` states.

### 1.2 Pipeline Position

```
  [BAC] → FTQ → Fetch → Decode → Rename → IEW → Commit
    ↕                  ↕           ↕          ↕       ↕
  BPredUnit         Backward Control Bus (squash, stall, occupancy)
    ↕
   BTB
```

> **Note:** BAC-to-Fetch communication occurs **exclusively** via the FTQ. The
> gem5 `TimeBuffer<FetchStruct>::wire toFetch` member ([bac.hh:358](file:///home/cp/gem5/src/cpu/o3/bac.hh#L358))
> is **dead code** — it is declared but never written to in `bac.cc`. See
> Section 7.1 for the full analysis and hardware recommendation.

### 1.3 BAC Class Comment (from gem5)

The gem5 BAC class ([bac.hh:64-90](file:///home/cp/gem5/src/cpu/o3/bac.hh#L64-L90))
describes the block as consisting of two parts:

1. **Branch prediction part** — Manages the BPU. In decoupled mode, generates
   fetch targets for the FTQ. In coupled mode, remains idle; predictions are
   triggered from the PC calculation part.
2. **PC calculation part** — Tightly coupled to the Fetch stage. Fetch calls
   `updatePC()` after each pre-decoded instruction to advance the PC. This
   part is **internal to the Fetch stage boundary** in hardware — not a
   separate registered pipeline stage.

### 1.4 Terminology

The term "BPU history" is used in multiple contexts throughout this spec.
The following definitions disambiguate each usage:

| Term | Definition | Hardware Representation |
|------|-----------|------------------------|
| **PredictorHistory** | The gem5 C++ struct (`BPredUnit::PredictorHistory`) recording all metadata for a single branch prediction: PC, direction, target, branch type, checkpoint indices for conditional/indirect/RAS predictors, BTB hit status, etc. | Replaced by per-FTQ-entry metadata SRAM (see Section 3.4.2.1) |
| **bpuHistory** | The `FetchTarget::bpuHistory` pointer in gem5, which anchors a `PredictorHistory` to a specific FTQ entry. In hardware, this is a valid bit + checkpoint index stored in the FTQ entry. | `ftq_bpred_hist` (HistPtrWidth) + implicit valid bit |
| **Checkpoint index** | A fixed-width index into the BPU's checkpoint SRAM, identifying a specific speculative state snapshot for conditional, indirect, or RAS predictors. | `HistPtrWidth`-bit index |
| **Speculative history state** | The internal state of a sub-predictor (e.g., global history register, RAS top-of-stack pointer) that has been speculatively updated by a prediction and must be reverted on squash. | Sub-predictor-internal SRAM |
| **predHist** | The BPU's main history queue (`std::deque<PredictorHistory>` in gem5), which holds all committed and in-flight predictions. In hardware, a circular buffer in checkpoint SRAM. **[New Scheme]** Replaced by `hist_buf` StorageManager with linked-list SRAM. Entries are accessed by `bb_idx` instead of seqnum comparison. Commit walks from `head[tid]` via `next` pointers using `release_head()`. | BPU checkpoint SRAM circular buffer (gem5) / `hist_buf` StorageManager (new scheme) |
| **FTQ-anchored history** | A `PredictorHistory` that is still attached to an FTQ entry (not yet moved to `predHist`). These are reverted by `squashBpuHistories()` during squash. **[New Scheme]** In the new scheme, there is no separate "move to predHist" step — the `bb_idx` is allocated in `hist_buf` at `predict()` time and remains there until committed via `release_head()` or squashed via `squash_to()`. The FTQ entry's `bpu_history_valid` bit indicates whether the `bb_idx` anchor is still valid. | FTQ metadata SRAM entries with valid checkpoint indices (gem5) / `bpu_history_valid` bit + `bb_idx` (new scheme) |
| **`bb_idx`** | **New scheme (Frontend spec):** A single universal index (`BasicBlockIdxWidth` bits, typically 8) allocated at prediction time and carried through the pipeline. Replaces the separate `HistPtrWidth` checkpoint indices (`bpHistory`, `indirectHistory`, `rasHistory`) and `SeqNumWidth`-based lookups. All five storage structures (FTQ, hist_buf, cPred Ckpt, RAS Ckpt, iPred Ckpt) are indexed by the same `bb_idx`, enabling O(1) squash via `squash_to()` and direct SRAM access without seqnum comparison. | `BasicBlockIdxWidth`-bit index into unified StorageManager SRAMs |
| **StorageManager** | **New scheme (Frontend spec):** A unified linked-list storage manager with fixed-depth SRAM that replaces gem5's heap-allocated objects and STL containers. All five storage structures (FTQ, hist_buf, cPred Ckpt, RAS Ckpt, iPred Ckpt) use the same `StorageManager` design with per-thread `head`/`tail`/`count` pointers and a `next[]` link array. Operations: `alloc(tid)`, `insert_after(tid, new_idx, pred_idx)`, `get_oldest(tid)`, `get_by_index(idx)`, `release_head(tid)`, `squash_to(tid, bb_idx)`, `reset(tid)`. | Fixed-depth SRAM with valid bits and linked-list pointers |

> **⚠ New Hardware Scheme (Frontend Spec) Alignment:** This BAC spec was originally
> written as a detailed reference for the gem5 C++ implementation with hardware
> recommendations. The **Frontend Block Spec** (`Frontend_Block_Spec.md`) defines a
> new hardware-friendly scheme that significantly restructures the BAC/BPU/FTQ
> architecture. The key changes are:
>
> | Aspect | gem5 C++ (this spec's baseline) | New Scheme (Frontend spec) |
> |--------|--------------------------------|---------------------------|
> | Universal index | `SeqNumWidth` for lookup, `HistPtrWidth` for checkpoints | `bb_idx` (`BasicBlockIdxWidth`, typically 8 bits) for all structures |
> | Storage | Heap-allocated `PredictorHistory`, `std::deque`, `void*` checkpoints | Unified `StorageManager` with fixed-depth SRAM and linked lists |
> | Squash | Iterative walk calling `squashHistory()` per entry | `squash_to(tid, bb_idx)` — O(1) tail pointer update + background FSM |
> | Commit | Walk deque comparing `seqNum` | Walk linked list from `head[tid]` via `next` pointers |
> | Placeholder | `branchPlaceholder()` + `insertPredictorHistory()` (two-step) | `predict()` called directly for BTB-miss branches (one-step) |
> | BTB lookup | Standalone `bpu_btb_lookup_*` interface | Merged into `predict_req` |
> | History insertion | `insertPredictorHistory()` (separate interface) | Eliminated — hist_buf entries allocated at `predict()` time |
> | Thread ID in entries | `ftq_tid` per FTQ entry | Per-thread `head`/`tail` pointers — no `tid` field needed |
> | Pre-decode Case 1 | Pop history, push to BPU via `insertPredictorHistory()` | `bb_idx` already in hist_buf; clear `bb_idx` from FTQ entry via `clear_head_history` |
> | Pre-decode Case 4 | `branchPlaceholder()` for BTB-miss branch | `predict()` allocates new `bb_idx` → `insert_after()` into linked list |
> | FTQ interface | `insert`, `squash`, `lock`, `invalidate`, `resetState` | Adds `clear_head_history` for Case 1 reconciliation |
>
> Throughout this spec, sections that describe gem5 C++ behavior which is
> superseded by the new scheme are annotated with **[New Scheme]** notes
> indicating the Frontend spec's replacement. The Frontend spec is the
> authoritative source for the new hardware design; this BAC spec provides
> the detailed signal-level and timing documentation that the Frontend spec
> defers to child specs for.

---

## 2. Detailed Functionality

> **Mode applicability summary:** The following table indicates which
> subsections apply to each frontend mode. Sections marked "Both" contain
> mode-specific branches within them.
>
> | Section | Decoupled | Coupled | Notes |
> |---------|-----------|---------|-------|
> | 2.1 `tick()` | ✓ | ✓ | Different dispatch paths |
> | 2.2 `checkSignalsAndUpdate` | ✓ | — | Coupled uses `checkAndUpdateBPUSignals()` (Section 2.11) |
> | 2.3 `generateFetchTargets` | ✓ | — | FTQ unused in coupled mode |
> | 2.4 `predict` | ✓ | — | Coupled uses `bpu->predict()` inline (Section 2.6) |
> | 2.4.1 Two-Phase RAS Access | ✓ | — | Coupled has branch type from pre-decode |
> | 2.5 `updatePreDecode` | ✓ | — | Coupled mode: no FTQ to reconcile |
> | 2.6 `updatePC` | ✓ | ✓ | Different prediction paths |
> | 2.7 Squash Handling | ✓ | — | Coupled: only `bpu->squash()`/`bpu->update()` |
> | 2.8 Thread Status | ✓ | — | Coupled: always `Idle` |
> | 2.9 Stall Sources | ✓ | — | Coupled: no FTQ back-pressure |
> | 2.10 `clearStates` | ✓ | — | Coupled: no FTQ to reset |
> | 2.11 Coupled-Mode BPU Signals | — | ✓ | Dedicated section |

> **Coupled-mode functionality summary:** In coupled mode, BAC is passive.
> The following table summarizes the key behavioral differences:
>
> | Aspect | Decoupled Mode | Coupled Mode |
> |--------|---------------|--------------|
> | BAC thread status | Active FSM (Idle/Running/Squashing/FTQFull/FTQLocked) | Always `Idle` after `tick()` |
> | FTQ | Used — BAC enqueues, Fetch dequeues | Unused |
> | Branch prediction | BAC predicts during `generateFetchTargets()` | Fetch calls `bpu->predict()` inline via `updatePC()` |
> | Pre-decode reconciliation | `updatePreDecode()` reconciles FTQ predictions | Not applicable |
> | Squash handling | `squashBpuHistories()` + `squash()` + `bpu->squash()` | Only `bpu->squash()` / `bpu->update()` |
> | `bacResteer` | Used for Fetch-initiated redirects | Not used |
> | BPU prediction timing | Registered (off Fetch critical path) | Combinational (on Fetch critical path, 405–600 ps) |
> | `stalls[tid].fetch/bpu` | Retained for HW back-pressure (dead in C++) | Not applicable |
> | `bacPC[tid]` | Runs ahead of Fetch | Not used |

### 2.1 Per-Cycle Tick Behavior (`tick()`)

The top-level `tick()` function ([bac.cc:503-551](file:///home/cp/gem5/src/cpu/o3/bac.cc#L503-L551))
executes once per cycle and dispatches based on the frontend mode:

**Decoupled mode (`decoupledFrontEnd == true`):**

```
status_change = false
for each active thread tid:
    1. checkSignalsAndUpdate(tid)    — process squash/stall signals, update thread state
       status_change |= (any status transition occurred)
    2. if bacStatus[tid] == Running:
        generateFetchTargets(tid, status_change)  — create fetch targets, insert into FTQ
        activity = true
    3. stats.status[bacStatus[tid]]++
```

> **`status_change` semantics:** The `status_change` flag is a per-cycle
> accumulator that tracks whether any BAC thread status transition occurred
> during the current tick. Its sole purpose is to gate the call to
> `updateBACStatus()` at the end of `tick()` — if no status changed, the
> global `Active`/`Inactive` stage status does not need re-evaluation.
> It is OR'd with the return value of `checkSignalsAndUpdate()` (which
> returns `true` on any status change) and may also be set inside
> `generateFetchTargets()` when the FTQ becomes full
> ([bac.cc:754](file:///home/cp/gem5/src/cpu/o3/bac.cc#L754)). At the end
> of the per-thread loop, if `status_change` is true, `updateBACStatus()` is
> called to update the global `Active`/`Inactive` stage status. This flag does
> **not** affect the `generateFetchTargets()` inner loop behavior — it is
> purely an output that signals the need for a global status update.

> **Single-thread constraint:** gem5 enforces `numThreads <= 1` when decoupled
> mode is enabled ([bac.cc:97-99](file:///home/cp/gem5/src/cpu/o3/bac.cc#L97-L99)).
> The "for each active thread" loop therefore executes at most one iteration
> in decoupled mode. A hardware implementation targeting SMT with decoupled
> mode must add per-thread FTQ partitioning and BAC thread arbitration logic
> (see Section 7.6).

**Coupled mode (`decoupledFrontEnd == false`):**

```
for each active thread tid:
    1. checkAndUpdateBPUSignals(tid) — process squash/update signals only
    2. if bacStatus[tid] != Idle:
        bacStatus[tid] = Idle        — always idle in coupled mode
```

> **Coupled-mode activity flag:** The `activity` flag is never set in coupled
> mode — `cpu->activityThisCycle()` is never called from BAC. In gem5, the
> active forward pipeline (Fetch, Decode, etc.) calls it independently. In
> hardware, BAC should still drive an `activity` output signal, but in coupled
> mode the responsibility for preventing CPU descheduling naturally moves to
> Fetch.

> **Coupled-mode `checkAndUpdateBPUSignals()` behavior:** In coupled mode,
> this function processes only BPU-relevant signals — it does **not** call
> `squashBpuHistories()` or `squash()` (both return early when
> `!decoupledFrontEnd`). The full coupled-mode behavior is documented in
> Section 2.11; the summary below provides context for the signal priority
> ordering. The function checks:
>
> 1. **Commit squash** (`fromCommit->commitInfo[tid].squash`): If
>    mispredict on control instruction, calls `bpu->squash(doneSeqNum, pc,
>    branchTaken, tid, true)` (corrective). Otherwise calls
>    `bpu->squash(doneSeqNum, tid)` (simple). Returns `true`.
> 2. **Commit doneSeqNum** (no squash): Calls `bpu->update(doneSeqNum, tid)`
>    for training. Does **not** return early — falls through to decode check.
> 3. **Decode squash** (`fromDecode->decodeInfo[tid].squash`): If
>    `branchMispredict`, calls `bpu->squash(doneSeqNum, nextPC, branchTaken,
>    tid, false)` (corrective). Otherwise calls `bpu->squash(doneSeqNum, tid)`
>    (simple). Returns `true`.
> 4. **Fetch squash** (`fromFetch->fetchInfo[tid].squash`): No `bpu->squash()`
>    call — Fetch-initiated redirects are not mispredicts. Returns `true`.
> 5. No squash: Returns `false`.
>
> After `checkAndUpdateBPUSignals()`, `tick()` forces `bacStatus[tid] = Idle`
> regardless of the function's return value.

After the per-thread loop, if any thread status changed, `updateBACStatus()`
is called to update the global `Active`/`Inactive` stage status. If any
activity occurred, `cpu->activityThisCycle()` is called to prevent the
simulator from descheduling the CPU.

> **Cycle boundary vs. combinational operations:** Within a single `tick()`
> cycle, all operations are combinational (evaluated within the same clock
> period). The cycle boundary is crossed only at the registered writes in
> Phase 3 (FTQ SRAM write, `bacPC` latch, `bacStatus` latch). Specifically:
> - **Sampled at cycle start:** Backward bus signals (`fromCommit`,
>   `fromDecode`, `fromFetch`), FTQ status flags (`ftq_is_full`,
>   `ftq_is_locked`, `ftq_is_ready`), stall flags, and `bacStatus[tid]`
>   from the previous cycle's latch.
> - **Combinational within cycle:** `checkSignalsAndUpdate()` priority chain,
>   `generateFetchTargets()` BTB scan + prediction, `squashBpuHistories()`,
>   and `squash()` PC redirect — all evaluate combinationally based on the
>   sampled inputs.
> - **Registered at cycle end:** FTQ entry insertion, `bacPC[tid]` update,
>   `bacStatus[tid]` update, `bpu_update_*` / `bpu_squash_*` signals to BPU
>   (non-critical path, registered outputs).

### 2.2 Signal Checking and State Update (`checkSignalsAndUpdate`)

[checkSignalsAndUpdate()](file:///home/cp/gem5/src/cpu/o3/bac.cc#L374-L461)
evaluates all input signals and transitions the thread status. The checks are
evaluated in strict priority order:

> **Coupled mode note:** In coupled mode, `tick()` calls
> `checkAndUpdateBPUSignals(tid)` directly (not through this function).
> The squash actions (`squashBpuHistories()`, `squash()`) are no-ops in
> coupled mode — they return early when `!decoupledFrontEnd`. Only the
> `bpu->squash()` / `bpu->update()` calls have effect. After
> `checkAndUpdateBPUSignals()`, `tick()` forces `bacStatus[tid] = Idle`.
> See Section 2.11 for the complete coupled-mode specification; the
> coupled-mode signal priority ordering is a subset of the full
> 13-priority chain documented here.

| Priority | Condition | New Status | Action |
|----------|-----------|------------|--------|
| 1 | Commit squash (`bc_commit_squash`) | `Squashing` | `squashBpuHistories(tid)` + `squash(corrected_pc, tid)`. If mispredicting control instruction: **corrective squash** (`bpu_squash_type=Corrective`) — `bpu->squash(doneSeqNum, pc, taken, tid, true)` with direction and target correction. Otherwise: **simple squash** (`bpu_squash_type=Simple`) — `bpu->squash(doneSeqNum, tid)` (history-only rollback). |
| 2 | Commit `doneSeqNum` (no squash) | (no change) | **Update (training):** `bpu->update(doneSeqNum, tid)` — train BPU with resolved branch. **Non-exclusive:** does not return early; falls through to lower-priority checks. |
| 3 | Decode squash (`bc_decode_squash_to_fetch`) | `Squashing` | `squashBpuHistories(tid)` + `squash(next_pc, tid)`. If `branchMispredict`: **corrective squash** (`bpu_squash_type=Corrective`) — `bpu->squash(doneSeqNum, next_pc, taken, tid, false)`. Otherwise: **simple squash** (`bpu_squash_type=Simple`) — `bpu->squash(doneSeqNum, tid)`. |
| 4 | Fetch squash (`bc_fetch_squash`, `bacStatus[tid] != Squashing`) | `Squashing` | `squashBpuHistories(tid)` + `squash(next_pc, tid)`. **No `bpu->squash()` call** — Fetch-initiated redirects (via `bacResteer()`) are internal frontend redirects (e.g., PC out of fetch target range, FTQ invalidity), not mispredicts. The BPU main history queue (`predHist`) is NOT modified; only FTQ-anchored speculative histories are rolled back via `squashBpuHistories()`. This is a behavioral difference from Commit/Decode squashes (priorities 1 and 3), which **do** call `bpu->squash()`. Hardware implementers should note that Fetch squash only reverts FTQ-anchored speculative histories, not the BPU's main prediction history. The `!= Squashing` guard (`bac.cc:362`) prevents a second Fetch squash from being processed while BAC is already in the one-cycle `Squashing` transient, handling the stale-target window of the time buffer. See Section 2.7.3 for full details. |
| 5 | Drain stall (`stalls[tid].drain`) | `Idle` | `squashBpuHistories(tid)` + `ftq->squash(tid)`. |
| 6 | Fetch/BPU stall (`checkStall(tid)`) | `Blocked` | BAC pauses fetch target generation. **Unreachable in current C++** — `stalls[tid].fetch` and `stalls[tid].bpu` are never set to `true` (see Section 7.8). Retained for hardware back-pressure scenarios. |
| 7 | FTQ not ready (`!ftq->isReady(tid) && bacStatus[tid] != Idle`) | `Idle` | Wait for a `bacResteer()` call from Fetch to unlock/reset the FTQ. The `!= Idle` guard (`bac.cc:402`) prevents an already-Idle thread from spuriously re-entering `Idle` while the FTQ is invalid. Hardware may omit this guard if a 1-cycle `Idle → Idle` transition is acceptable. |
| 8 | FTQ locked (`ftq->isLocked(tid)`) while `Running` | `FTQLocked` | Complex instruction detected; BAC halts until FTQ is unlocked via `bacResteer()`. |
| 9 | FTQ unlocked while `FTQLocked` | `Running` | Resume fetch target generation. |
| 10 | FTQ not full while `FTQFull` | `Running` | Resume after back-pressure relieved. |
| 11 | Was `Squashing` | `Running` | One-cycle squash latency; resume on next cycle after redirect. |
| 12 | FTQ full (`ftq->isFull(tid)`) | `FTQFull` | Back-pressure: BAC halts until Fetch consumes an entry. |
| 13 | FTQ ready + was `Idle` or `Blocked` | `Running` | Attempt to (re)start. |

> **Note on priority exclusivity:** Priorities 1 (commit squash), 3 (decode
> squash), and 4 (fetch squash) are **exclusive** — each calls `squash()` and
> returns immediately from `checkAndUpdateBPUSignals()`, preventing lower
> priorities from firing. Priority 2 (commit `doneSeqNum`) is **non-exclusive**
> — it calls `bpu->update()` but does **not** return early. This means in a
> single cycle, a commit `doneSeqNum` training update can co-occur with a
> decode squash (priority 3) or fetch squash (priority 4). This is safe: the
> `doneSeqNum` training updates committed predictor state, while the squash
> reverts speculative state — they target different parts of the BPU.
>
> **Hardware ordering constraint:** When priority 2 co-occurs with a squash,
> the `bpu_update_*` signals must be latched into the BPU's commit pipeline
> **before** the squash takes effect on `predHist`. Otherwise, the trained
> entry could itself be squashed if its `seqNum` were younger than the squash
> point. In gem5, this ordering is guaranteed naturally: `bpu->update()` looks
> up by `seqNum` and the squash trims only entries with `seqNum > squash_seqNum`;
> the trained entry's `seqNum` is the commit `doneSeqNum`, which is always older
> than the squash point. In hardware, the BPU must ensure the update is
> committed to the predictor tables before the squash's speculative rollback
> is applied — either by processing `bpu_update_*` in an earlier pipeline
> stage than `bpu_squash_*`, or by using the `seqNum` ordering invariant to
> guarantee the update entry is not affected by the squash.

> **Non-control mispredict handling:** When Commit signals a squash with
> `mispredictInst != nullptr` but `mispredictInst->isControl() == false`
> ([bac.cc:306-327](file:///home/cp/gem5/src/cpu/o3/bac.cc#L306-L327)),
> the BPU performs a **simple squash** (`bpu->squash(doneSeqNum, tid)`)
> without direction or target correction. This scenario occurs when a
> non-control instruction (e.g., a store that triggers a fault) causes a
> pipeline flush. The BPU only needs to revert speculative histories younger
> than `doneSeqNum` — no RAS correction or direction update is needed because
> the squashing instruction is not a branch. The C++ code logs this as
> `stats.noBranchMisspredict++`. In hardware, the `bc_mispredict_inst` signal
> carries enough information to distinguish control vs. non-control mispredicts
> (the `isControl()` check maps to a branch-type field in the mispredict
> metadata), and the `bpu_squash_type` signal is set to `Simple` for
> non-control mispredicts.

> **Update vs. squash distinction:** Priority 2 is a **training update**
> (`bpu->update()`), which commits resolved branch outcomes to predictor tables.
> Priorities 1, 3, and 4 are **recovery squashes** (`bpu->squash()`), which
> revert speculative state. These are fundamentally different operations on
> the BPU and use separate interface signals (see Section 3.4.2 vs. 3.4.3).

> **Drain vs. trap ordering:** When both a commit squash (which may be a trap)
> and a drain signal arrive in the same cycle, the commit squash is processed
> first (priority 1) because `checkAndUpdateBPUSignals()` is called before the
> drain check (priority 5) in `checkSignalsAndUpdate()`. This is the correct
> behavior: a trap squash redirects the PC and flushes the FTQ, while a drain
> stall merely idles BAC. Processing the trap first ensures the FTQ is flushed
> and the PC is redirected before BAC enters the drain-idle state. In the C++
> code, `drainStall(tid)` is called from `CPU::commitDrained()`
> ([cpu.cc:863](file:///home/cp/gem5/src/cpu/o3/cpu.cc#L863)) after the ROB
> is empty, while a trap squash is signaled via `fromCommit->commitInfo[tid].squash`
> while the ROB still has entries. In practice, drain and trap are unlikely to
> arrive simultaneously (drain occurs after the ROB empties; traps occur while
> the ROB has entries), but the priority ordering handles the corner case
> correctly.

### 2.3 Fetch Target Generation (`generateFetchTargets`)

[generateFetchTargets()](file:///home/cp/gem5/src/cpu/o3/bac.cc#L584-L759)
is the core decoupled-mode function. It scans instruction addresses using BTB
lookups and creates fetch targets for the FTQ.

**Mandatory design constraint — `fetchTargetWidth` must be a multiple of `minInstSize`:**
The BTB scan loop increments `search_addr` by `minInstSize` and the width
boundary check uses `(search_addr - start_addr) >= fetchTargetWidth`
([bac.cc:653](file:///home/cp/gem5/src/cpu/o3/bac.cc#L653)). If
`fetchTargetWidth` is not a multiple of `minInstSize`, the last address
before the width boundary may be skipped or the scan may overshoot,
producing incorrect fetch target boundaries. For fixed-length ISAs with
`minInstSize=4`, valid `fetchTargetWidth` values are 4, 8, 12, 16, 20, 24,
28, 32, etc. This constraint must be enforced at configuration time.

**Hardware implementation — BTB scan parallelism:** In gem5 simulation,
`generateFetchTargets()` scans addresses sequentially in a `while` loop
([bac.cc:640-658](file:///home/cp/gem5/src/cpu/o3/bac.cc#L640-L658)).
In hardware, this scan is implemented as a **parallel multi-way CAM lookup**
across all `N = fetchTargetWidth / minInstSize` candidate addresses
simultaneously. The BTB is organized as a multi-way set-associative CAM
where `N` tag comparators operate in parallel, producing a one-hot bitmask
of hit addresses. A priority encoder selects the first hit (lowest address
offset) as the branch location. The BTB data RAM is then read for that
selected entry. This parallel CAM lookup plus data RAM read must complete
within one cycle to meet the critical path timing constraint (see Section 5.3).

**Power/area tradeoff — pipelined BTB scan fallback:** The fully parallel
CAM lookup scales with `N`: for a 64-byte fetch target width and 1-byte
minimum instruction size (x86), `N = 64` tag comparators are required per
BTB way. For wide machines with large BTBs, this creates significant
dynamic power (N comparators switching every cycle) and area overhead
(N × ways tag comparators + priority encoder). Two fallback strategies
are available:

1. **Pipelined BTB scan:** Instead of a single-cycle parallel lookup,
   scan the `N` candidate addresses across `P` pipeline stages, where
   each stage checks `N/P` addresses. This reduces comparator count by
   `P×` at the cost of `P-1` additional cycles of BAC latency. The FTQ
   absorbs this latency as long as it does not underflow. The minimum
   FTQ depth must be increased to `FTQ_depth >= P × maxFTPerCycle`.
   This approach is suitable for area-constrained designs where the
   fully parallel CAM is infeasible.

2. **Sub-range parallel scan with interleaved BTB banks:** Partition the
   `N` candidate addresses into `B` sub-ranges and interleave the BTB
   into `B` banks, each serving one sub-range. Each bank requires only
   `N/B` comparators. All banks operate in parallel within one cycle.
   This reduces per-bank comparator count while maintaining single-cycle
   latency, at the cost of BTB storage fragmentation and bank conflict
   potential. Bank conflict occurs when two candidate addresses in the
   same sub-range map to the same BTB set; this can be mitigated with
   more ways per bank.

For fixed-length ISA designs (ARM, RISC-V) where `minInstSize = 4` and
`fetchTargetWidth = 32`, `N = 8`, making the fully parallel approach
practical. For variable-length ISAs (x86) with `N = 32–64`, the pipelined
or banked approach may be necessary depending on power and area budgets.

**Algorithm (per cycle, per thread):**

```
num_ft = 0, num_taken = 0

// maxFTPerCycle: max fetch targets per cycle (default: 4)
// maxTakenPredPerCycle: max taken predictions per cycle (default: 1)

while (num_ft < maxFTPerCycle) AND (num_taken < maxTakenPredPerCycle):
    start_addr = bacPC[tid]
    curFT = newFetchTarget(tid, bacPC[tid])
    num_ft++

    // Scan for branches via BTB lookups
    // Note: BTB is checked BEFORE the width constraint, so the BTB
    // lookup at the exact fetchTargetWidth boundary address IS performed.
    while true:
        if bpu->BTBValid(tid, search_addr):    // BTB hit → branch found
            branch_found = true
            break
        if (search_addr - start_addr) >= fetchTargetWidth:
            break
        search_addr += minInstSize

    // Set end PC to last searched address
    curPC.set(search_addr)

    if branch_found:
        staticInst = bpu->BTBGetInst(tid, curPC.instAddr())
        predict_taken = predict(tid, staticInst, curFT, next_pc)
    else:
        next_pc = curPC + minInstSize   # Conservative: uses minInstSize since actual
                                        # size unknown before pre-decode. In contrast,
                                        # updatePreDecode() uses inst->advancePC() with
                                        # the actual instruction size from pre-decode.

    // Handle non-last-microop branches (x86 complex instructions)
    // Guard against staticInst being null when no branch was found.
    if staticInst && staticInst->isMicroop() && !staticInst->isLastMicroop():
        next_pc = curPC + staticInst->size()   // skip to next address

    curFT->finalize(curPC, branch_found, predict_taken, next_pc)
    ftq->insert(tid, curFT)

    bacPC[tid] = next_pc

    if ftq->isFull(tid):
        bacStatus[tid] = FTQFull
        break
```

> **Hardware Implementation Note — `bacPC` shadow register:** The pseudocode
> above modifies `bacPC[tid]` in place (`curPC.set(search_addr)` at line
> `curPC.set(search_addr)`, and `bacPC[tid] = next_pc` at the loop bottom).
> In the current single-cycle C++ model, this is safe because
> `checkSignalsAndUpdate()` runs before `generateFetchTargets()` in `tick()`,
> so no squash can arrive mid-loop. In a hardware implementation where the
> BTB scan or BPU prediction pipeline spans multiple clock cycles (e.g.,
> the two-cycle pipelined BTB+RAS described in Section 5.3 mitigation
> strategy 2), `bacPC` must be buffered via a **shadow register** so that a
> mid-pipeline squash does not corrupt the architectural PC. The shadow
> register holds the working copy of `bacPC` during the multi-cycle
> generation process; it is committed to the architectural `bacPC` register
> only when the fetch target is successfully finalized and inserted into the
> FTQ. On squash, the shadow register is discarded and the architectural
> `bacPC` (which was set by `squash()`) is used for the next generation
> attempt. Note: this shadow register is needed only when the BTB scan or
> prediction is pipelined across cycles — it is not needed for a
> single-cycle `generateFetchTargets()` implementation where the entire
> function evaluates combinationally within one clock period.

> **Hardware Implementation Note — `finalize()` parameter-to-signal mapping:**
> The `curFT->finalize(curPC, branch_found, predict_taken, next_pc)` call
> populates the FTQ entry fields as follows:
>
> | `finalize()` Parameter | FTQ Signal (Section 3.1) | Description |
> |------------------------|--------------------------|-------------|
> | `curPC` (end address) | `ftq_end_pc` | Last instruction address in the basic block |
> | `branch_found` | `ftq_is_branch` | Whether the FT ends with a branch (BTB hit) |
> | `predict_taken` | `ftq_branch_taken` | Whether the branch was predicted taken |
> | `next_pc` (predicted target or fallthrough) | `ftq_pred_target` | Predicted next PC (valid only when `ftq_is_branch == 1`) |
>
> The remaining FTQ signals are populated from other sources:
> `ftq_start_pc` from `bacPC[tid]` at loop entry, `ftq_seqnum` from
> `cpu->getAndIncrementFTSeq()`, `ftq_tid` from the thread ID, and
> `ftq_bpred_hist` from the BPU prediction response (`bpu_predict_hist_ptr`).
> **[New Scheme]** `ftq_seqnum` and `ftq_tid` are eliminated (replaced by `bb_idx`
> and per-thread head/tail pointers). `ftq_bpred_hist` is replaced by `ftq_bb_idx`
> (allocated by BAC before calling predict). `bpu_predict_hist_ptr` response is
> eliminated — the `bb_idx` is already known at request time.

**Termination conditions** for the inner loop (per cycle):
1. A branch is detected via BTB hit — create FT ending at the branch.
2. Maximum fetch target bandwidth (`fetchTargetWidth`) reached — create FT
   ending at the bandwidth boundary (no branch in this FT).
3. A taken prediction has been made (`num_taken >= maxTakenPredPerCycle`) —
   stop generating more FTs this cycle. Note: `num_taken` is only incremented
   when `predict_taken == true` (`bac.cc:687-690`); non-taken FTs may still be
   created after the taken limit is reached, up to `maxFTPerCycle`. In the
   typical case (`maxTakenPredPerCycle = 1`), at most one taken prediction is
   emitted per cycle, but additional non-taken FTs may be batched around it.

> **Per-FT branch constraint:** Each individual fetch target contains **at
> most one branch** — the first BTB hit within the `fetchTargetWidth`-byte
> window terminates the FT. This is a per-FT constraint, not a per-cycle
> constraint. When `maxFTPerCycle > 1`, multiple FTs (each with at most one
> branch) can be created per cycle. Non-taken branches do not redirect the
> PC, so the next FT starts at the fallthrough address and may contain another
> branch.

**FTQ full mid-cycle handling:** When `maxFTPerCycle > 1`, BAC may insert
multiple fetch targets per cycle. After each `ftq->insert()`, BAC checks
`ftq->isFull(tid)` ([bac.cc:751-756](file:///home/cp/gem5/src/cpu/o3/bac.cc#L751-L756)).
If the FTQ becomes full after an insertion:
1. The already-inserted fetch target **remains** in the FTQ — the insertion
   is not rolled back.
2. `bacStatus[tid]` transitions to `FTQFull`.
3. The `while` loop breaks immediately — no further fetch targets are
   generated this cycle.
4. On the next cycle, `checkSignalsAndUpdate()` detects `FTQFull` and
   withholds fetch target generation until `!ftq->isFull(tid)`, at which
   point BAC transitions back to `Running` (priority 10 in Section 2.2).

This means the FTQ must have at least one free entry at the start of
`generateFetchTargets()` for any fetch target to be produced. If the FTQ
is already full when `generateFetchTargets()` is entered, the `while` loop
condition is satisfied (since `bacStatus[tid]` would have been `FTQFull`,
not `Running`), so `generateFetchTargets()` is not called at all.

> **Cross-reference:** The `status_change = true` assignment in the FTQ-full
> path ([bac.cc:754](file:///home/cp/gem5/src/cpu/o3/bac.cc#L754)) is one
> of two places where `status_change` is set within `generateFetchTargets()`.
> See Section 2.1 for the full `status_change` semantics — it gates the call
> to `updateBACStatus()` at the end of `tick()`.

> **Loop counter `num_ft` is NOT preserved across cycles.** When the FTQ
> becomes full mid-cycle and the `while` loop breaks, the `num_ft` counter
> resets to 0 at the start of the next `generateFetchTargets()` call. BAC
> does not attempt to "resume" a partially-completed batch — it starts fresh
> from `bacPC[tid]` on the next cycle when the FTQ has space again.

**Fetch target structure** (written to FTQ via `bac_to_ftq`):
- `start_pc` — First instruction address in the basic block.
- `end_pc` — Last instruction address (the branch itself, or the bandwidth
  boundary).
- `pred_target` — Predicted next PC (valid only if `is_branch` is set).
- `is_branch` — Whether the FT ends with a branch.
- `branch_taken` — Whether the branch was predicted taken.
- `bpuHistory` — Pointer/index to the BPU speculative history checkpoint
  (for squash rollback; see Section 5.4).

### 2.4 Branch Prediction (`predict`)

[predict()](file:///home/cp/gem5/src/cpu/o3/bac.cc#L564-L582)
wraps the BPredUnit's `predict()` method for decoupled-mode predictions:

```
predict(tid, inst, ft, pc):
    assert(ft->bpuHistory == nullptr)
    taken = bpu->predict(inst, ft->ftNum(), pc, tid, ft->bpuHistory)
    return taken
```

The BPU history object is attached to the fetch target (`ft->bpuHistory`),
not pushed to the BPU's main history buffer. The history is moved to the
BPU's main buffer during pre-decode reconciliation (Section 2.5).

> **[New Scheme]** In the new scheme (Frontend spec Section 3.2), `predict()`
> allocates a `bb_idx` via `StorageManager.alloc(tid)` at the start of
> prediction. This single `bb_idx` indexes all five storage structures
> simultaneously (hist_buf, cPred Ckpt, RAS Ckpt, iPred Ckpt, FTQ entry).
> The `bpu_predict_seqnum` request signal is replaced by `bpu_predict_bb_idx`
> (allocated by BAC before calling predict). The `bpu_predict_hist_ptr`
> response signal is replaced by the same `bb_idx` (already known at request
> time). The separate `bpHistory`, `indirectHistory`, `rasHistory` checkpoint
> indices are eliminated — all sub-predictors allocate at the same `bb_idx`.
> The FTQ entry stores `bb_idx` instead of `ftq_bpred_hist`, and
> `bpu_history_valid` is set to True. No `insertPredictorHistory()` call is
> needed — the hist_buf entry is allocated at predict() time, not later.

> **Branch type input:** The BPU `predict()` method requires a `StaticInstPtr`
> to determine branch type (call, return, conditional, unconditional). In
> decoupled mode, this is obtained from the BTB via `BTBGetInst()`. When
> `requiresBTBHit=false`, the branch type may be available from pre-decode
> and must be provided via `bpu_predict_req_branch_type` (see Section 3.4.1).

> **Two-phase RAS access (`requiresBTBHit=true`):** When
> `requiresBTBHit=true`, the RAS is accessed only after a BTB hit confirms
> the branch exists and provides its type. This creates a critical path
> dependency. See Section 3.4.1 for the full discussion of the two-phase
> RAS access protocol and its timing implications; see Section 5.3 for
> the critical path decomposition.

#### 2.4.1 Two-Phase RAS Access — Consolidated Description

When `requiresBTBHit=true` (decoupled mode), the BPU must determine branch
type before accessing the RAS, creating a two-phase dependency:

**Phase 1 — BTB Lookup:**
The BTB is probed with the candidate PC. If a hit occurs, the BTB entry
provides the branch type (call, return, conditional, unconditional) via
the compact descriptor signals (`bpu_btb_get_inst_branch_type`,
`bpu_btb_get_inst_is_call`, `bpu_btb_get_inst_is_return`).

**Phase 2 — RAS + Direction Prediction:**
Only after Phase 1 confirms a branch exists and identifies its type:
- **Call:** Push return address onto RAS, then use BTB target or fallthrough.
- **Return:** Pop RAS for predicted target, bypass BTB target.
- **Conditional:** Access direction predictor, use BTB target if taken.
- **Unconditional:** Use BTB target directly.

When `requiresBTBHit=false` (coupled mode with pre-decode), branch type is
known from the pre-decoded instruction, so Phase 1 is unnecessary. The RAS
and direction predictor can be accessed concurrently in a single phase.

**Critical path impact:** The two-phase access adds BTB data read latency
to the RAS access path. The total critical path is:
`BTB tag compare → BTB data read → RAS read/write → direction predictor
read → target mux`. See Section 5.3 for the timing budget decomposition.

### 2.5 Pre-Decode Reconciliation (`updatePreDecode`)

[updatePreDecode()](file:///home/cp/gem5/src/cpu/o3/bac.cc#L763-L901)
is called by Fetch's `updatePC()` when a branch instruction is pre-decoded
(decoupled mode only). It reconciles the pre-decoded branch with the BPU
prediction stored in the FTQ.

**Timing context:** `updatePreDecode()` is called from `updatePC()`, which is
a combinational (same-cycle) interface within the Fetch stage boundary
(see Section 2.6). However, `updatePreDecode()` invokes several BPU methods
whose timing classification differs:

| BPU Operation | gem5 Method | Timing Classification | Notes |
|---------------|-------------|-----------------------|-------|
| History squash | `bpu->squashHistory()` | **Registered** (non-critical) | Called during branch type mismatch ([bac.cc:815](file:///home/cp/gem5/src/cpu/o3/bac.cc#L815)) and multi-branch microcoded paths ([bac.cc:840](file:///home/cp/gem5/src/cpu/o3/bac.cc#L840)). Rolls back speculative history — multi-cycle OK. **[New Scheme]** Replaced by `squash_history_req` carrying `oldest_anchor` (a `bb_idx`); bulk `squash_to()` replaces per-entry `squashHistory()`. |
| Fresh prediction | `bpu->predict()` | **Registered** (non-critical) | Called in multi-branch microcoded path ([bac.cc:849](file:///home/cp/gem5/src/cpu/o3/bac.cc#L849)). **Must be registered in hardware** — the FTQ is already locked when this path is taken (line 846), so BAC is halted in `FTQLocked` state and cannot generate new fetch targets. The prediction result is consumed only after the FTQ is unlocked via `bacResteer()`/`clearStates()`, which occurs at least one cycle later. This means the prediction can be pipelined without stalling Fetch. In gem5 C++, the call is synchronous within `updatePreDecode()`, but hardware should register this operation to avoid adding the full BPU prediction latency to the Fetch stage's combinational critical path. |
| ~~Placeholder allocation~~ | ~~`bpu->branchPlaceholder()`~~ | ~~Registered (non-critical)~~ | **ELIMINATED in new scheme.** In gem5, called when no history exists for a BTB-miss branch ([bac.cc:873](file:///home/cp/gem5/src/cpu/o3/bac.cc#L873)). In the new scheme, `predict()` is called directly for BTB-miss branches (Case 4), allocating a new `bb_idx` via `StorageManager.alloc()` and placing it in the linked list via `insert_after()`. No separate placeholder interface is needed. |
| ~~History insertion~~ | ~~`bpu->insertPredictorHistory()`~~ | ~~Registered (non-critical)~~ | **ELIMINATED in new scheme.** In gem5, called in normal path ([bac.cc:886](file:///home/cp/gem5/src/cpu/o3/bac.cc#L886)) to move history from FTQ anchor to BPU main queue. In the new scheme, the `bb_idx` is allocated in `hist_buf` at `predict()` time and remains there — no separate insertion step is needed. Case 1 reconciliation uses `clear_head_history` to clear `bb_idx` from the FTQ entry instead. |

In hardware, the active operations (`squashHistory`/`squash_history_req`, `predict`) can be registered and pipelined — none need to complete
within the same Fetch cycle. The `predict()` call in the multi-branch path is
particularly important to register: since the FTQ is locked and BAC is halted,
the prediction latency is fully hidden by the FTQLocked→Running transition
sequence. The prediction result can be written to a register and consumed when
the FTQ is unlocked.

**Cases handled:**

| Case | Condition | Action |
|------|-----------|--------|
| **Normal match** | FT's exit branch has `bpuHistory != nullptr` and branch types match | ~~Pop history from FTQ, assign `seqNum`, push to BPU main history via `insertPredictorHistory()`.~~ **[New Scheme]** `bb_idx` already exists in `hist_buf` (allocated at `predict()` time). No movement needed. Clear `bb_idx` from FTQ entry via `ftq.clear_head_history(tid)` (sets `bb_idx=0`, `bpu_history_valid=False`). Update PC from prediction. |
| **Branch type mismatch** | `hist->type != brType` (complex instruction with multiple branch types) | Push history back to FTQ, call `squashBpuHistories(tid)`, lock FTQ via `ftq->lock(tid)`. **[New Scheme]** `squashBpuHistories(tid)` → `squash_to(oldest_anchor)` for all 4 BPU SRAMs. Lock FTQ. `predict()` for corrected branch → new `bb_idx`. `insert_after(pred_idx, new_bb_idx)` into hist_buf linked list. |
| **Multi-branch microcoded** | `inst->isMicroop() && !inst->isLastMicroop() && hist == nullptr` | Squash FTQ histories, lock FTQ, make a fresh prediction via `bpu->predict()`. The fresh prediction's taken result sets an internal `target_set` flag (`bac.cc:850`), which causes the PC update at `bac.cc:891-897` to be **skipped** — the prediction's target is used directly instead of the FTQ's stored prediction. The FTQ is locked immediately after, so the actual FTQ consumption is delayed until the complex instruction completes. **Multi-cycle BPU note:** When the BPU prediction pipeline is multi-cycle, the `target_set` flag must be queued (registered) and the PC update deferred to the cycle when the prediction response arrives. The FTQ lock ensures BAC will not overwrite the pending prediction state before it is consumed — BAC is halted in `FTQLocked` state and cannot generate new fetch targets. **[New Scheme]** Same flow: `squashBpuHistories()` + lock FTQ + `predict()`. The new `bb_idx` is allocated by `predict()`. |
| **No history (BTB miss)** | `hist == nullptr` (branch was not detected by BAC because BTB had no entry) | ~~Create a "dummy" history assuming not-taken. Call `bpu->branchPlaceholder()` to allocate a placeholder in the BPU. The returned history index (`bpu_placeholder_resp_hist`) is stored in the dummy history's `bpHistory` field. If the branch turns out to be taken or unconditional, Decode/Commit will squash.~~ **[New Scheme — ELIMINATED]** `predict()` is called directly for the BTB-miss branch (one-step, replacing the two-step `branchPlaceholder()` + `insertPredictorHistory()` pattern). Allocates new `bb_idx` via `StorageManager.alloc()`. `insert_after(ft_entry.bb_idx, new_bb_idx)` into hist_buf linked list. `predict()` returns not-taken (BTB miss is fast since BTB was already checked). If the branch turns out to be taken or unconditional, Decode/Commit will squash. |
| **Non-exit branch** | Branch PC does not match FT's exit address (`!ft->isExitBranch(pc.instAddr())` at [bac.cc:788](file:///home/cp/gem5/src/cpu/o3/bac.cc#L788), so `hist` remains `nullptr`) | No history pop; branch is within the FT but not the predicted exit branch. Falls through to the `hist == nullptr` check at [bac.cc:855](file:///home/cp/gem5/src/cpu/o3/bac.cc#L855). **[New Scheme]** Same as Case 4 (BTB miss branch): `predict()` called directly, allocating new `bb_idx` via `insert_after()`. |

> **[New Scheme]** In the new scheme (Frontend spec Section 3.3), the pre-decode
> reconciliation cases are restructured to use `bb_idx` and the unified
> StorageManager. The key differences from the gem5 C++ approach above are:
>
> | Case | gem5 C++ (above) | New Scheme (Frontend spec) |
> |------|-----------------|---------------------------|
> | **Case 1: Normal match** | Pop history from FTQ, push to BPU via `insertPredictorHistory()` | `bb_idx` already exists in hist_buf (allocated at predict() time). No movement needed. Clear `bb_idx` from FTQ entry via `ftq.clear_head_history(tid)` (sets `bb_idx=0`, `bpu_history_valid=False`). |
> | **Case 2: Type mismatch** | Push history back to FTQ, `squashBpuHistories()`, lock FTQ | `squashBpuHistories(tid)` → `squash_to(oldest_anchor)` for all 4 BPU SRAMs. Lock FTQ. `predict()` for corrected branch → new `bb_idx`. `insert_after(pred_idx, new_bb_idx)` into hist_buf linked list. |
> | **Case 3: Multi-branch microcoded** | Squash FTQ histories, lock FTQ, fresh `predict()` | Same as Case 2 flow: `squashBpuHistories()` + lock FTQ + `predict()`. The new `bb_idx` is allocated by `predict()`. |
> | **Case 4: BTB miss branch** | `branchPlaceholder()` + `insertPredictorHistory()` (two-step) | `predict()` called directly for the BTB-miss branch (one-step). Allocates new `bb_idx`. `insert_after(ft_entry.bb_idx, new_bb_idx)` into hist_buf linked list. `branchPlaceholder()` is **eliminated** — `predict()` handles BTB-miss branches by returning not-taken (BTB miss is fast since BTB was already checked). |
>
> The `branchPlaceholder()` and `insertPredictorHistory()` interfaces are
> **eliminated** in the new scheme. `predict()` is the single unified
> interface for all prediction types, including BTB-miss branches.
> The `insert_after()` operation (from StorageManager) places new entries
> in the correct program-order position within the linked list.

> **Placeholder history lifecycle:** The `bpu->branchPlaceholder()` call
> allocates a conditional predictor history entry assuming not-taken. This
> placeholder is **not** later overwritten by a real `bpu->predict()` call.
> Instead, it remains in the BPU's main history queue (`predHist`) after
> being inserted via `bpu->insertPredictorHistory()` at
> [bac.cc:886](file:///home/cp/gem5/src/cpu/o3/bac.cc#L886). If the
> branch turns out to be taken or unconditional, Decode or Commit will
> detect the mispredict and issue a corrective squash (`bpu->squash()` with
> `actuallyTaken` correction), which reverts the placeholder's speculative
> state and corrects the predictor. If the branch is indeed not-taken (the
> placeholder's assumption was correct), the placeholder is committed
> normally via `bpu->update()` when the branch's `doneSeqNum` is broadcast
> by Commit. The `takenOnlyHistory=true` mode ensures that not-taken
> placeholders do not modify the global history register, so incorrect
> placeholders do not corrupt the direction predictor's indexing state.

**FTQ locking:** When a branch type mismatch or multi-branch microcoded
instruction is detected, `ftq->lock(tid)` is called. This sets the FTQ's
internal locked state. BAC detects `ftq->isLocked(tid)` on the next
`checkSignalsAndUpdate()` call and transitions to `FTQLocked`. The FTQ is
unlocked when Fetch calls `bacResteer()` after the complex instruction
completes, which resets the BAC stage via `clearStates()`.

### 2.6 PC Update (`updatePC`) — Combinational within Fetch Stage

[updatePC()](file:///home/cp/gem5/src/cpu/o3/bac.cc#L903-L971)
is called by Fetch for each pre-decoded instruction to advance the PC.
This is a **same-cycle combinational interface** within the Fetch stage
boundary — not a registered inter-stage signal.

```
updatePC(inst, fetch_pc, ft):
    if inst->isControl():
        if decoupledFrontEnd:
            taken = updatePreDecode(tid, seqNum, staticInst, fetch_pc, ft)
        else:
            taken = bpu->predict(staticInst, seqNum, fetch_pc, tid)
        inst->setPredTarg(fetch_pc)
        inst->setPredTaken(taken)
    else:
        inst->staticInst->advancePC(fetch_pc)
        inst->setPredTarg(fetch_pc)
        inst->setPredTaken(false)
        taken = false

    if decoupledFrontEnd:
        // Check if instruction is the exit of the current fetch target,
        // or if the FTQ became invalid (e.g., due to an external squash).
        // Note: isExitInst uses the instruction's PC address
        // (inst->pcState().instAddr()), not the fetch_pc variable.
        if (ft->isExitInst(inst->pcState().instAddr()) && (!inst->isMicroop() || inst->isLastMicroop()))
            || !ftq->isReady(tid):
            ft = nullptr      // Signal to Fetch: get next FT from FTQ

    return taken
```

**Key behaviors:**
- **Non-branch:** Advances PC via `inst->staticInst->advancePC(fetch_pc)`.
- **Branch (coupled mode):** Calls `bpu->predict()` for a live prediction.
- **Branch (decoupled mode):** Calls `updatePreDecode()` to reconcile the
  pre-decoded branch with the existing FTQ prediction.
- Returns `true` if a branch was predicted taken (Fetch uses this to
  redirect its PC).
- In decoupled mode, sets `ft = nullptr` when the current fetch target's
  exit instruction is reached, signaling Fetch to dequeue the next FT.

**Combinational timing budget for `updatePC()` (coupled mode):**

`updatePC()` is on Fetch's combinational critical path. The following table
decomposes the timing for the coupled-mode branch path, which is the
worst case (non-branch path is trivially `advancePC` + register write):

| Stage | Operation | Typical Budget (ps) | Notes |
|-------|-----------|---------------------|-------|
| 1 | `inst->isControl()` check | 5–10 | Simple opcode field decode |
| 2 | BPU prediction (`bpu->predict()`) | 380–550 | Same as decoupled `requiresBTBHit=false` path (Section 5.3): BTB tag compare + data read concurrent with RAS + direction predictor, then target mux. Branch type is known from pre-decode, enabling single-phase access. |
| 3 | `inst->setPredTarg()` + `inst->setPredTaken()` | 10–20 | Register writes from prediction result |
| 4 | FTQ exit check (`ft->isExitInst()` + `ftq->isReady()`) | 10–20 | Comparison + SRAM status flag read (decoupled mode only) |
| — | **Total (coupled, branch)** | **405–600** | Stages 1→2→3→4 (serial) |
| — | **Total (coupled, non-branch)** | **25–50** | Stages 1 + `advancePC` + stage 3 |

> **Timing budget assumptions:** Same as Section 5.3 — 2–3 GHz target
> frequency (333–500 ps cycle time) with 28nm/16nm CMOS. The coupled-mode
> branch path at 405–600 ps **may not close timing at 3 GHz** if the BPU
> prediction latency is at the upper end. This is a **key motivation for
> using the decoupled frontend**: the FTQ absorbs BPU latency without
> stalling Fetch, enabling higher clock frequencies. If timing cannot be
> closed, the BPU prediction should be registered (1-cycle latency) and
> Fetch should stall for one cycle on each branch.
>
> **C++ model accuracy note:** The gem5 C++ model does not account for
> the coupled-mode `updatePC()` timing constraint — `bpu->predict()` is
> modeled as a zero-latency combinational call. If the gem5 model is
> intended to be cycle-accurate for hardware validation, the coupled-mode
> Fetch should model a 1-cycle registered prediction stall for each branch
> when targeting frequencies where 405–600 ps exceeds the cycle time. This
> would require modifying `Fetch::tick()` to insert a one-cycle stall when
> `updatePC()` encounters a branch in coupled mode.
>
> **Decoupled-mode `updatePC()` timing:** In decoupled mode, `updatePC()`
> calls `updatePreDecode()` instead of `bpu->predict()`. The BPU operations
> within `updatePreDecode()` are all **registered** (non-critical) as
> documented in Section 2.5's timing table. The combinational portion of
> `updatePC()` in decoupled mode is limited to: `inst->isControl()` check
> (5–10 ps) + FTQ metadata read (`ft->isExitBranch()`, `ft->bpuHistory`
> comparison) (10–20 ps) + `inst->setPredTarg()`/`inst->setPredTaken()`
> (10–20 ps) + FTQ exit check (10–20 ps) = **35–70 ps total**, well within
> any target frequency budget. This timing assumes the FTQ head entry is held
> in a **head register** (not SRAM), so that `ft->isExitBranch()` and
> `ft->bpuHistory` are available combinationally. If the FTQ head entry
> requires an SRAM read, add 1 cycle of latency to the `updatePC()` path.

### 2.7 Squash Handling

#### 2.7.1 BPU History Squash (`squashBpuHistories`)

[squashBpuHistories()](file:///home/cp/gem5/src/cpu/o3/bac.cc#L463-L481)
iterates over the FTQ in **reverse order** (tail to head) and reverts all
BPU predictions:

```
squashBpuHistories(tid):
    if !decoupledFrontEnd: return
    ftq->forAllBackward(tid, [](ft):
        if ft->bpuHistory:
            bpu->squashHistory(tid, ft->bpuHistory)
            assert(ft->bpuHistory == nullptr)
            ft->bpuHistory = nullptr
```

This must be called **before** flushing the FTQ to ensure predictor history
is reverted in the correct order (youngest first).

> **[New Scheme]** In the new scheme (Frontend spec Section 3.5.2),
> `squashBpuHistories()` is redefined as a bulk O(1) operation using
> `squash_to()`:
>
> ```
> squashBpuHistories(tid):
>   1. oldest_anchor = ftq.get_oldest_bpu_anchor(tid)
>        // Walk FTQ linked list from head[tid], find first entry with
>        // bpu_history_valid=True. Return its bb_idx.
>   2. If oldest_anchor >= 0:
>        // Bulk restore all 4 BPU sub-predictor SRAMs to pre-FTQ state
>        cPred.squash_to(tid, oldest_anchor)    // restore GHR, set tail=oldest_anchor
>        RAS.squash_to(tid, oldest_anchor)      // restore tos/used, set tail=oldest_anchor
>        iPred.squash_to(tid, oldest_anchor)    // restore GHR+path_hist, set tail=oldest_anchor
>        hist_buf.squash_to(tid, oldest_anchor) // set tail=oldest_anchor
>   3. // FTQ cleanup is performed separately by the caller:
>      //   - For squash types 1-4: ftq.squash(tid) clears all FTQ entries
>      //   - For PreDecode types 5-6: ftq.lock(tid) locks the FTQ instead
> ```
>
> The `squash_to(tid, bb_idx)` operation (from StorageManager) updates the
> tail pointer in one cycle, enabling prediction restart immediately. A
> background FSM walks the freed entries (from `oldest_anchor` to old tail)
> and clears their valid bits over multiple cycles. This replaces the
> iterative tail-to-head walk calling `bpu->squashHistory()` per entry.
> The `bpu_squash_history_*` interface (Section 3.4.5) is replaced by the
> `squash_history_req` interface carrying `oldest_anchor` (a `bb_idx`).

> **Cross-reference to BPU spec:** BAC's `squashBpuHistories()` is the
> **same operation** described in the BPredUnit spec as the backward
> iteration over FTQ entries calling `bpu->squashHistory()` for each entry.
> The BPU spec's `squashHistory()` method reverts a single prediction's
> speculative state (conditional, indirect, and RAS checkpoint indices).
> BAC's `squashBpuHistories()` orchestrates the iteration order (tail-to-head)
> and calls the BPU's per-entry `squashHistory()` for each FTQ entry with a
> valid `bpuHistory` anchor. The BPU spec is the authoritative source for
> the internal behavior of `squashHistory()`; this spec defines the
> iteration order, the ordering invariant with `ftq->squash()`, and the
> hardware optimization strategies (bulk squash, background drain).

> **Hardware optimization — bulk squash (MANDATORY DEFAULT):** The iterative tail-to-head
> rollback takes O(FTQSize) combinational logic depth in a naive hardware
> implementation, since each of the 16–32 FTQ entries requires a separate
> `bpu->squashHistory()` call with dependent state (each squash modifies
> BPU checkpoint state that the next squash depends on). This O(FTQSize)
> combinational depth is **not synthesizable** for typical FTQ depths
> (16–32 entries) at GHz frequencies. A hardware implementation **must**
> support a **bulk squash** mechanism that clears all FTQ-anchored speculative
> histories in one cycle by resetting the BPU checkpoint SRAM tail pointer
> to the oldest committed checkpoint index, rather than iterating individual
> entries. This requires the BPU to maintain a "committed tail" pointer that
> tracks the boundary between committed and speculative checkpoints. On bulk
> squash, the tail pointer is reset to the committed tail, effectively
> discarding all speculative entries younger than the committed tail.
> The per-entry `squashHistory()` calls are then unnecessary — the bulk
> reset achieves the same tail-to-head ordering naturally by discarding
> all entries younger than the committed tail in a single operation.
> This optimization reduces squash latency from O(FTQSize) to O(1) cycles,
> which is critical for deep pipelines with large FTQs.
>
> **Committed tail pointer maintenance protocol:** The BPU checkpoint SRAM
> maintains a "committed tail" pointer that tracks the boundary between
> committed and speculative checkpoints. The protocol is:
> - **Advanced on `bpu->update()` (commit):** When a branch is committed,
>   the committed tail pointer advances to the checkpoint entry with
>   `seqNum == bpu_update_seqnum`, effectively marking all entries up to
>   that point as committed.
> - **Reset on bulk squash:** On squash, the BPU's speculative tail pointer
>   is reset to the committed tail pointer value, discarding all speculative
>   entries younger than the committed tail in a single operation.
> - **Width:** `log2(MaxBPUHistoryDepth+1)` bits, matching `HistPtrWidth`.
> - **Storage:** A single register in the BPU checkpoint SRAM controller.
>
> This protocol ensures that the BPU can always determine which checkpoint
> entries are committed (and should not be reverted) vs. speculative (and
> should be discarded on squash).
>
> **Alternative — background drain:** If bulk squash is infeasible (e.g.,
> BPU checkpoint SRAM does not support pointer-based reset), the squash
> can be performed as a background drain over multiple cycles. BAC
> transitions to `Squashing` immediately (gating `generateFetchTargets()`)
> and drains the FTQ-anchored histories over subsequent cycles. The FTQ
> is flushed immediately (single-cycle `ftq->squash()`), but the BPU
> checkpoint SRAM is drained one entry per cycle. This increases the
> squash recovery latency by O(FTQSize) cycles but avoids the
> combinational logic depth. The BPU must not accept new predictions
> until the drain completes, which is signaled by a `bpu_drain_complete`
> status signal.

#### 2.7.2 FTQ Squash (`squash`)

[squash()](file:///home/cp/gem5/src/cpu/o3/bac.cc#L483-L500)
flushes the FTQ and redirects BAC:

```
squash(new_pc, tid):
    if !decoupledFrontEnd: return
    bacStatus[tid] = Squashing
    bacPC[tid] = new_pc
    ftq->squash(tid)
```

The one-cycle `Squashing` → `Running` transition (step 11 in Section 2.2)
ensures the new PC takes effect on the next cycle.

#### 2.7.3 Squash-All-Histories Flow

When a **Commit or Decode squash signal** arrives, BAC follows this sequence:

```
1. squashBpuHistories(tid)     — Revert all speculative BPU histories in the FTQ
                                  (tail-to-head, youngest first)
2. squash(corrected_pc, tid)   — Flush FTQ, redirect bacPC, set status=Squashing
3. bpu->squash(...)            — Revert BPU main history queue (predHist)
                                  — Simple squash: bpu->squash(doneSeqNum, tid)
                                    Reverts all entries younger than doneSeqNum.
                                  — Corrective squash: bpu->squash(doneSeqNum, corr_target,
                                    actuallyTaken, tid, from_commit)
                                    Same as simple, plus corrects the mispredicted
                                    entry's direction, target, and RAS state.
```

When a **Fetch squash signal** arrives (via `bacResteer()` in Fetch), BAC follows
only steps 1 and 2:

```
1. squashBpuHistories(tid)     — Revert all speculative BPU histories in the FTQ
2. squash(corrected_pc, tid)   — Flush FTQ, redirect bacPC, set status=Squashing
```

Fetch-initiated redirects are internal frontend redirects (e.g., PC out of fetch
target range when `bacResteer()` is called at
[fetch.cc:1105](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1105),
or FTQ mispredict/invalidity at
[fetch.cc:1380](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1380)).
They are **not** branch mispredicts, so no `bpu->squash()` correction is needed.
The BPU main history queue (`predHist`) is **not** modified — only the
FTQ-anchored speculative histories are rolled back.

> **[New Scheme]** The Frontend spec (Section 3.5.1) defines 6 squash types
> with a unified classification. In the new scheme, `doneSeqNum`-based squash
> is replaced by `bb_idx`-based squash, and `squashBpuHistories()` uses
> `squash_to(oldest_anchor)` instead of iterative per-entry walk:
>
> | # | Trigger | Source | FTQ Action | BPU Action | Corrective? |
> |---|---------|--------|-----------|------------|:---:|
> | 1 | Commit mispredict | Commit | `squashBpuHistories` + `ftq.squash` | `squash(bb_idx, actually_taken, target, tid, from_commit)` | Yes |
> | 2 | Decode mispredict | Decode | `squashBpuHistories` + `ftq.squash` | `squash(bb_idx, actually_taken, target, tid, from_commit)` | Yes |
> | 3 | Fetch resteer (popHead fail) | Fetch | `squashBpuHistories` + `ftq.squash` | None (FTQ-anchored only) | No |
> | 4 | Drain stall | CPU | `squashBpuHistories` + `ftq.squash` | None | No |
> | 5 | PreDecode type mismatch | BAC (self) | `squashBpuHistories` + `ftq.lock` | None (fresh predict follows) | No |
> | 6 | PreDecode multi-branch | BAC (self) | `squashBpuHistories` + `ftq.lock` | None (fresh predict follows) | No |
>
> Types 5 and 6 are new in the Frontend spec's classification — they use
> `ftq.lock` instead of `ftq.squash`, and a fresh `predict()` follows the
> `squashBpuHistories()` call. The `bpu->squash()` call in types 1 and 2
> carries `bb_idx` instead of `doneSeqNum`, enabling direct SRAM access
> without seqnum comparison.

#### 2.7.3.1 Redirect Arbitration in Decoupled Mode

In decoupled mode, both Fetch (via `bacResteer()`) and BAC itself (via
`generateFetchTargets()`) may attempt to redirect the frontend simultaneously.
The C++ code resolves this ambiguity through the execution order within
`tick()` ([bac.cc:514-524](file:///home/cp/gem5/src/cpu/o3/bac.cc#L514-L524)):

```
for each active thread tid:
    1. checkSignalsAndUpdate(tid)    — processes ALL squash signals first
    2. if bacStatus[tid] == Running: — only runs if no squash was detected
        generateFetchTargets(tid)
```

**Arbitration rules (derived from C++ execution order):**

| Scenario | Resolution | Rationale |
|----------|-----------|-----------|
| Commit squash + Fetch resteer in same cycle | Commit squash wins | `checkAndUpdateBPUSignals()` checks Commit first (priority 1); Fetch squash (priority 3) is skipped via the if/else-if chain |
| Decode squash + Fetch resteer in same cycle | Decode squash wins | Decode squash (priority 2) is checked before Fetch squash (priority 3) |
| Fetch resteer only | Fetch squash processed | No higher-priority squash; Fetch squash (priority 3) is processed |
| BAC generates FT + Fetch resteer in same cycle | Fetch resteer wins | `checkSignalsAndUpdate()` runs before `generateFetchTargets()`; if squash is detected, BAC transitions to `Squashing` and `generateFetchTargets()` is skipped |

**Key invariant:** `generateFetchTargets()` is called **only when**
`bacStatus[tid] == Running`, which is never the case when a squash signal
has been detected in the same cycle. This ensures BAC never generates fetch
targets that conflict with a pending redirect.

> **In-flight BPU prediction handling:** In a pipelined BPU implementation
> where a prediction request may already be in flight when a `bac_resteer`
> redirect arrives, the BPU must discard any pending prediction response
> from a stale PC. When `bpu_squash_valid` is asserted (as part of the
> Commit/Decode squash processing), the BPU cancels any in-flight prediction
> and invalidates the corresponding response. For Fetch-initiated redirects
> (priority 4), no `bpu_squash_valid` is asserted — the FTQ-anchored
> histories are reverted via `squashBpuHistories()`, and the FTQ is flushed
> by `squash()`, so any in-flight prediction result is simply discarded when
> BAC transitions to `Squashing` and `generateFetchTargets()` is skipped.
> Hardware implementations must ensure the BPU prediction pipeline is
> properly flushed on squash to prevent stale predictions from being written
> to the FTQ.

#### 2.7.4 RAS Correction During Corrective Squash

When a corrective squash occurs (`bpu_squash_type=Corrective`), the BPU
uses `bpu_squash_taken` (i.e., `actuallyTaken`) to determine RAS correction
actions ([bpred_unit.cc:538-577](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L538-L577)):

| Condition | RAS Action |
|-----------|------------|
| `actuallyTaken=true`, branch is a call, `rasHistory==nullptr` (predicted not-taken, no push occurred) | Push return address onto RAS via `ras->push()`. The return address is computed via `inst->buildRetPC(corr_target, corr_target)`. If `inst->size() > 0`, the return address is adjusted to `pc + inst->size()`. |
| `actuallyTaken=true`, branch is a return, `rasHistory==nullptr` (predicted not-taken, no pop occurred) | Pop RAS via `ras->pop()`. |
| `actuallyTaken=false`, `rasHistory!=nullptr` (predicted taken, RAS was modified) | Revert RAS via `ras->squash(tid, rasHistory)`. |

> **`buildRetPC` size adjustment:** See Section 3.4.3 for the
> `buildRetPC` size adjustment requirement during corrective squash,
> including the instruction size source from the BTB entry.

### 2.8 Thread Status Management

#### 2.8.1 Thread Status Enum

BAC maintains a per-thread status ([bac.hh:106-115](file:///home/cp/gem5/src/cpu/o3/bac.hh#L106-L115)):

| Status | Description | gem5 Enum Value |
|--------|-------------|-----------------|
| `Idle` | Thread not active; waiting for activation or FTQ readiness. | 0 |
| `Running` | Actively generating fetch targets (decoupled) or passively monitoring (coupled). | 1 |
| `Squashing` | One-cycle transient state after receiving a squash signal. FTQ has been flushed and `bacPC` redirected. On the next cycle, transitions to `Running`. | 2 |
| `Blocked` | Thread stalled by Fetch or BPU back-pressure (`stalls[tid].fetch` or `stalls[tid].bpu`). **Unreachable in current C++** — these stall flags are never set to `true` (see Section 7.8). Retained for hardware back-pressure scenarios. | 3 |
| `FTQFull` | FTQ cannot accept more entries. BAC halts until Fetch consumes an entry. | 4 |
| `FTQLocked` | FTQ is locked by a complex instruction (branch type mismatch or multi-branch microop). BAC halts until `bacResteer()` resets the FTQ. | 5 |
| `ThreadStatusMax` | Sentinel for stat iteration; **not used** in pipeline control logic. | 6 |

#### 2.8.2 Global Stage Status

The global `BACStatus` ([bac.hh:99-103](file:///home/cp/gem5/src/cpu/o3/bac.hh#L99-L103))
determines whether the CPU can deschedule BAC:

| Status | Condition |
|--------|-----------|
| `Active` | Any thread is `Running` or `Squashing`. Calls `cpu->activateStage(CPU::BACIdx)`. |
| `Inactive` | No thread is `Running` or `Squashing`. Calls `cpu->deactivateStage(CPU::BACIdx)`. |

### 2.9 Stall Sources

BAC tracks three per-thread stall sources ([bac.hh:369-374](file:///home/cp/gem5/src/cpu/o3/bac.hh#L369-L374)):

| Stall Source | Set By | Effect |
|-------------|--------|--------|
| `stalls[tid].fetch` | Fetch stage (via backward bus or direct signal) | Blocks BAC from generating new fetch targets. Transitions to `Blocked`. **Dead code in C++** — never set to `true` (see Section 7.8). |
| `stalls[tid].bpu` | BPU stall (e.g., predictor pipeline busy) | Blocks BAC from making predictions. Transitions to `Blocked`. **Dead code in C++** — never set to `true` (see Section 7.8). |
| `stalls[tid].drain` | CPU drain mechanism (`drainStall(tid)`) | Forces `Idle` after squashing FTQ. Used for simulation drain. |

**`checkStall(tid)` decomposition** ([bac.cc:242-258](file:///home/cp/gem5/src/cpu/o3/bac.cc#L242-L258)):
The `Blocked` state entry condition `checkStall(tid)` returns `true` when
**either** of the following signals is asserted:

| Signal | Condition | Source | Description |
|--------|-----------|--------|-------------|
| `stalls[tid].fetch` | Fetch stage asserts fetch stall | Fetch → BAC (backward bus) | Fetch is unable to consume FTQ entries (e.g., I-cache miss, Fetch pipeline stall). BAC must stop generating fetch targets to avoid FTQ overflow. |
| `stalls[tid].bpu` | BPU asserts stall | BPU → BAC (internal) | BPU prediction pipeline is busy (e.g., multi-cycle predictor in flight, BPU SRAM port conflict). BAC must wait before issuing new predictions. |

> **Note:** `stalls[tid].drain` is checked separately from `checkStall()`
> at a higher priority level (priority 5 in Section 2.2). It transitions to
> `Idle`, not `Blocked`.

### 2.10 BAC Reset (`clearStates`)

[clearStates()](file:///home/cp/gem5/src/cpu/o3/bac.cc#L148-L159)
resets all per-thread BAC state. It is called from `bacResteer()` in the
Fetch stage after a complex instruction completes (FTQ unlock path) and
from `resetStage()` during CPU initialization.

```
clearStates(tid):
    bacStatus[tid] = Running
    bacPC[tid] = cpu->pcState(tid)    // reload committed PC from CPU
    stalls[tid].fetch = false
    stalls[tid].drain = false
    stalls[tid].bpu = false
    ftq->resetState(tid)              // reset FTQ state (unlocks if locked)
```

**Key behaviors:**
- Reloads `bacPC[tid]` from the CPU's committed PC state, ensuring BAC
  restarts from the correct architectural PC after a squash/recovery.
- Clears all stall flags (`fetch`, `drain`, `bpu`), removing any
  back-pressure that was stalling the thread.
- Resets the FTQ via `ftq->resetState(tid)`, which clears the locked
  state and reinitializes the queue for the thread.
- Sets `bacStatus[tid] = Running` so that BAC immediately starts
  generating fetch targets on the next cycle (assuming no other stall
  conditions).

### 2.11 Coupled-Mode BPU Signal Processing [Legacy — Coupled Mode]

> **⚠ LEGACY MODE:** Coupled mode is **not required for hardware implementations**
> per the Frontend Block Spec. This section is retained for gem5 C++ reference only.
> Hardware implementations should use decoupled mode exclusively. The coupled-mode
> BPU prediction is on Fetch's combinational critical path (405–600 ps), which
> does not close timing at ≥2 GHz.

In coupled mode (`decoupledFrontEnd == false`), BAC is passive — it does
not generate fetch targets and the FTQ is unused. The `tick()` function
calls `checkAndUpdateBPUSignals(tid)` directly (not through
`checkSignalsAndUpdate()`) and then forces `bacStatus[tid] = Idle`
([bac.cc:532-539](file:///home/cp/gem5/src/cpu/o3/bac.cc#L532-L539)).

**`checkAndUpdateBPUSignals()` in coupled mode** processes only BPU-relevant
signals. The squash actions (`squashBpuHistories()`, `squash()`) are no-ops
in coupled mode — they return early when `!decoupledFrontEnd`
([bac.cc:466-468](file:///home/cp/gem5/src/cpu/o3/bac.cc#L466-L468),
[bac.cc:486-488](file:///home/cp/gem5/src/cpu/o3/bac.cc#L486-L488)).
Only the `bpu->squash()` / `bpu->update()` calls have effect.

**Signal processing order (same as decoupled mode priorities 1–4):**

> **Cross-reference:** This table is a subset of the full 13-priority chain
> in Section 2.2. In coupled mode, only priorities 1–4 (BPU signal
> processing) are relevant; priorities 5–13 (FTQ status, drain, stall) do
> not apply because the FTQ is unused and `bacStatus[tid]` is always forced
> to `Idle`.

| Priority | Condition | BPU Action | Return |
|----------|-----------|------------|--------|
| 1 | Commit squash + mispredict on control | `bpu->squash(doneSeqNum, pc, branchTaken, tid, true)` (corrective) | `true` |
| 1 | Commit squash, non-control or trap | `bpu->squash(doneSeqNum, tid)` (simple) | `true` |
| 2 | Commit `doneSeqNum` (no squash) | `bpu->update(doneSeqNum, tid)` (training) | Does **not** return — falls through |
| 3 | Decode squash + `branchMispredict` | `bpu->squash(doneSeqNum, nextPC, branchTaken, tid, false)` (corrective) | `true` |
| 3 | Decode squash, no mispredict | `bpu->squash(doneSeqNum, tid)` (simple) | `true` |
| 4 | Fetch squash | No `bpu->squash()` call | `true` |
| — | No squash | — | `false` |

**Key differences from decoupled mode:**
1. **No FTQ operations:** `squashBpuHistories()` and `squash()` are no-ops.
   There is no FTQ to flush and no FTQ-anchored histories to revert.
2. **No BAC state transitions:** After `checkAndUpdateBPUSignals()`, `tick()`
   forces `bacStatus[tid] = Idle` regardless of the function's return value.
   BAC never enters `Squashing`, `Blocked`, `FTQFull`, or `FTQLocked`.
3. **No `bacResteer()` path:** Fetch does not call `bacResteer()` in coupled
   mode. Redirects are handled inline by Fetch's own PC calculation logic.
4. **Prediction is inline:** Branch predictions are made by Fetch calling
   `bpu->predict()` directly via `updatePC()`
   ([bac.cc:922-926](file:///home/cp/gem5/src/cpu/o3/bac.cc#L922-L926)),
   not by BAC's `generateFetchTargets()`.

---

## 3. Interfaces

> **Naming cross-reference:** Several signals in this section use different
> names or widths than the parent spec (Section 3.3.21). See Section 3.4.6
> for a complete reconciliation table mapping block spec signal names to
> parent spec signal names.

### 3.1 BAC → FTQ: `bac_to_ftq` (Forward, Decoupled Mode Only)

This interface carries completed fetch targets from BAC to the FTQ.
In coupled mode, this interface is inactive.

> **Timing clarification:** All `bac_to_ftq` signals are marked "Registered
> (1 cycle)" because they are visible to Fetch (the consumer) one cycle after
> BAC asserts them — the FTQ SRAM write and register stage add 1 cycle of
> latency. However, BAC's own reads of FTQ status (`ftq_is_full`,
> `ftq_is_locked`, `ftq_is_ready`, `ftq_is_empty` in Section 3.5) are
> **combinational** — BAC samples these flags in the same cycle they are
> updated, because they reflect the FTQ's internal state at the start of the
> current cycle.

> **Parent spec reference:** Section 3.1.1

| Signal | Width | Direction | Description | Timing |
|--------|-------|-----------|-------------|--------|
| `ftq_entry_valid` | 1 | BAC → FTQ | Fetch target entry is valid this cycle | Registered (1 cycle) |
| `ftq_seqnum` | FTSeqNumWidth | BAC → FTQ | Fetch target sequence number. Global per-CPU monotonically increasing counter (`cpu->getAndIncrementFTSeq()`). **Not per-thread** — sequence numbers are unique across all threads, which simplifies global ordering but requires atomic increment for SMT. The counter wraps naturally at `2^FTSeqNumWidth`; hardware must use modular arithmetic for seqNum comparison. **[New Scheme — ELIMINATED]** Replaced by `bb_idx` (`BasicBlockIdxWidth`, typically 8 bits). The FTQ entry does not need a separate sequence number — `bb_idx` replaces seqnum for all squash and commit lookups. | Registered |
| `ftq_tid` | ThreadIdWidth | BAC → FTQ | Thread ID. **[New Scheme — ELIMINATED]** Per-thread `head[tid]`/`tail[tid]` pointers in the StorageManager make per-entry thread IDs unnecessary. Thread identity is implicit from which thread's linked list the entry belongs to. | Registered |
| `ftq_start_pc` | PCStateWidth | BAC → FTQ | Start PC of the basic block. First instruction address. | Registered |
| `ftq_end_pc` | PCStateWidth | BAC → FTQ | End PC of the basic block. Last instruction address (branch or bandwidth boundary). | Registered |
| `ftq_pred_target` | PCStateWidth | BAC → FTQ | Predicted target PC. Valid only when `ftq_is_branch == 1`. | Registered |
| `ftq_is_branch` | 1 | BAC → FTQ | Basic block ends with a branch (BTB hit) | Registered |
| `ftq_branch_taken` | 1 | BAC → FTQ | Branch predicted taken | Registered |
| `ftq_bpred_hist` | HistPtrWidth | BAC → FTQ | Branch prediction history anchor/index. See Section 5.4 for encoding strategy. **[New Scheme — REPLACED]** Replaced by `ftq_bb_idx` (`BasicBlockIdxWidth`, typically 8 bits) — the universal index across all 5 storage structures. A new `ftq_bpu_history_valid` (1 bit) signal is added alongside `ftq_bb_idx`. | Registered |
| `ftq_bb_idx` | BasicBlockIdxWidth | BAC → FTQ | **[New Scheme — ADDED]** Universal checkpoint index allocated at prediction time. Indexes all five storage structures (FTQ, hist_buf, cPred Ckpt, RAS Ckpt, iPred Ckpt) simultaneously. Replaces `ftq_bpred_hist` and `ftq_seqnum`. | Registered |
| `ftq_bpu_history_valid` | 1 | BAC → FTQ | **[New Scheme — ADDED]** Valid bit indicating whether this FTQ entry has a valid `bb_idx` anchor to BPU history. Written to `1` by BAC at FTQ enqueue (when `predict()` allocates a `bb_idx`). Cleared to `0` by `clear_head_history` during updatePreDecode Case 1 (normal match), or by `squashBpuHistories()`. | Registered |

> **[New Scheme]** In the new scheme (Frontend spec Section 2.1):
> - `ftq_bpred_hist` is replaced by `bb_idx` (`BasicBlockIdxWidth`, typically 8 bits),
>   which is the universal index across all 5 storage structures. The FTQ entry
>   stores `bb_idx` alongside `bpu_history_valid` (1 bit).
> - `ftq_seqnum` is eliminated — `bb_idx` replaces seqnum for all squash and
>   commit lookups. The FTQ entry does not need a separate sequence number.
> - `ftq_tid` is eliminated — per-thread `head[tid]`/`tail[tid]` pointers in
>   the StorageManager make per-entry thread IDs unnecessary. Thread identity
>   is implicit from which thread's linked list the entry belongs to.

> **FTQ entry capacity:** BAC inserts at most `maxFTPerCycle` entries per cycle
> per thread (default: 4). The FTQ's depth must accommodate at least
> `fetchWidth / minInstSize` fetch targets to absorb Fetch consumption latency.
> With `maxFTPerCycle=4`, up to 4 entries may be inserted per cycle, which
> increases the minimum required FTQ write port width or requires
> time-multiplexed writes across 4 sub-cycles.
>
> **Write port implication for `maxFTPerCycle > 1`:** When `maxFTPerCycle > 1`,
> the FTQ SRAM must support multiple write ports or use time-multiplexed
> sub-cycle writes. For a single-ported FTQ SRAM, `maxFTPerCycle` must be
> set to 1, or the FTQ must use a write buffer that accumulates up to
> `maxFTPerCycle` entries and drains them over subsequent cycles. For
> first silicon, starting with `maxFTPerCycle=1` avoids multi-port FTQ
> complexity; increase only if profiling shows FTQ underflow.
>
> **Validation note for `maxFTPerCycle > 1`:** The C++ code at
> [bac.cc:620-757](file:///home/cp/gem5/src/cpu/o3/bac.cc#L620-L757) calls
> `ftq->insert()` inside a `while` loop that can execute up to
> `maxFTPerCycle` times per cycle. Hardware designers must confirm that the
> FTQ write port bandwidth supports `maxFTPerCycle` concurrent writes per
> cycle before configuring `maxFTPerCycle > 1`.

> **FTQ insertion failure handling for `maxFTPerCycle > 1`:** The C++ code
> assumes `ftq->insert()` always succeeds (it checks `isFull()` before
> inserting). However, a hardware implementation with single-ported FTQ
> SRAM and time-multiplexed writes may encounter insertion failure when
> `maxFTPerCycle > 1` — for example, if two insertions target the same SRAM
> bank in the same sub-cycle. In this case, the failed insertion must be
> buffered in a write queue and retried on the next sub-cycle or cycle.
> The `num_ft` counter must not increment until insertion succeeds, and
> `bacPC[tid]` must not advance past the failed FT. A simple write buffer
> (1–2 entries deep) between BAC and the FTQ SRAM is sufficient to handle
> occasional insertion conflicts. For implementations using
> `maxFTPerCycle=1`, insertion failure cannot occur and no write buffer is
> needed.

### 3.2 FTQ → Fetch: `ftq_to_fetch` (Decoupled Mode Only)

> **Cross-reference:** This interface is consumed by Fetch (not by BAC
> directly). The authoritative signal definitions, timing classifications,
> and hardware implementation details are documented in the **FTQ block
> spec** (Section 3.2). The FTQ block spec is the single source of truth
> for this interface. BAC monitors FTQ status via direct method calls
> (`ftq->isFull(tid)`, `ftq->isLocked(tid)`, `ftq->isReady(tid)`) as
> documented in Section 3.5.
>
> **Key points for BAC context:**
> - FTQ head entry is read combinationally by Fetch (not registered).
> - `ftq_full[tid]` back-pressure routes via a dedicated FTQ→BAC wire
>   (see Section 3.5), not through the `ftq_to_fetch` interface.
> - The FTQ block spec implements `ftq_entries[MaxWidth]` as a single-entry
>   `ftq_head_entry` struct with `ftq_head_valid`, since Fetch consumes
>   FTQ entries one at a time.

### 3.3 Backward Control Bus — Signals Consumed by BAC

BAC reads from the backward control bus via three time-buffer wires:
`fromFetch`, `fromDecode`, `fromCommit` (configured with pipeline latency
delays `fetchToBacDelay`, `decodeToFetchDelay`, `commitToFetchDelay`).

> **Hardware timing assumption:** The configurable delay parameters
> (`fetchToBacDelay`, `decodeToFetchDelay`, `commitToFetchDelay`) model
> gem5's time-buffer register stages. For hardware implementations, the
> top-level spec (Section 4) recommends **combinational backward squash
> signals** that bypass the register stages, reducing redirect latency.
> When combinational backward signals are used, these delay parameters
> are effectively 0 and the backward bus signals are visible to BAC in
> the same cycle they are asserted. The `bac_resteer` dedicated bundle
> (Section 3.6) is already specified as combinational or 1-cycle
> registered.

> **Parent spec reference:** Section 3.2.1 (Fetch section of `backward_control`)

#### 3.3.1 Commit → BAC (via `fromCommit` wire, delay = `commitToFetchDelay`)

| Signal | Width | Direction | gem5 Source Field | BAC Usage |
|--------|-------|-----------|-------------------|-----------|
| `bc_commit_squash[MaxThreads]` | MaxThreads | Commit → BAC | `CommitComm.squash` | Triggers FTQ squash + BPU history revert + PC redirect. Highest-priority check. |
| `bc_commit_pc[MaxThreads]` | PCStateWidth | Commit → BAC | `CommitComm.pc` | Corrected PC after mispredict/trap. Used as redirect target in `squash()`. |
| `bc_mispredict_inst[MaxThreads]` | BranchInfoWidth | Commit → BAC | `CommitComm.mispredictInst` | Non-null indicates branch mispredict. BAC calls corrective squash (`bpu_squash_type=Corrective`) with full target info. Null = trap/interrupt squash (simple squash, `bpu_squash_type=Simple`). |
| `bc_done_seqnum[MaxThreads]` | SeqNumWidth | Commit → BAC | `CommitComm.doneSeqNum` | Latest retired/squashed seqNum. On squash: used as squash point for `bpu->squash()`. On normal commit: used for `bpu->update()` training. |
| `bc_branch_taken[MaxThreads]` | MaxThreads | Commit → BAC | `CommitComm.branchTaken` | Actual branch direction (only valid with branch mispredict squash). Used for corrective squash's `actuallyTaken` parameter. |
| `bc_squash_inst[MaxThreads]` | SquashInfoWidth | Commit → BAC | `CommitComm.squashInst` | Instruction associated with the squash. Set for **all** IEW-originated squashes (both branch mispredicts and memory violations), to `squashAfterInst` for squashAfter squashes, and to `NULL` for trap/TC squashes. BAC does not directly use this field — the squash is handled via `bc_commit_squash` + `bc_commit_pc`. |

> **Note:** `bc_interrupt_pending`, `bc_clear_interrupt`, and `bc_trap_pending`
> are **not consumed by BAC**. They are consumed by Fetch and Commit.

> **Note on `bc_rob_empty`:** The `bc_rob_empty` signal (derived from
> `checkEmptyROB[tid]` in [commit.cc:875](file:///home/cp/gem5/src/cpu/o3/commit.cc#L875))
> is **not consumed by BAC**. It is consumed by the Rename stage for
> `SerializeStall` release. BAC's stall logic checks only `stalls[tid].fetch`,
> `stalls[tid].bpu`, and `stalls[tid].drain` — none of which are derived from
> `bc_rob_empty`. The `checkEmptyROB` gating flag (set when ROB entries change
> AND the ROB is empty, cleared after evaluation) is a Commit-internal detail
> that does not affect BAC's operation.

> **Squash type derivation:** The commit-to-BAC interface does not carry an
> explicit `squash_type` signal. Instead, BAC derives the squash type from
> existing signals:
> - **Corrective squash** (`bpu_squash_type = Corrective`): triggered when
>   `bc_mispredict_inst != 0` (i.e., the squashing instruction is a branch
>   mispredict). The C++ code checks `mispredictInst && mispredictInst->isControl()`
>   at [bac.cc:293-329](file:///home/cp/gem5/src/cpu/o3/bac.cc#L293-L329).
>   In hardware, this is equivalent to `bc_mispredict_inst_valid == 1`.
> - **Simple squash** (`bpu_squash_type = Simple`): triggered when
>   `bc_mispredict_inst == 0` (trap, interrupt, or non-control instruction).
>   The BPU receives only a sequence-number-based squash with no branch
>   direction correction.
> The same derivation logic applies to Decode squashes: `bc_decode_branch_mispredict_to_fetch`
> determines corrective vs. simple.

#### 3.3.2 Decode → BAC (via `fromDecode` wire, delay = `decodeToFetchDelay`)

| Signal | Width | Direction | gem5 Source Field | BAC Usage |
|--------|-------|-----------|-------------------|-----------|
| `bc_decode_squash_to_fetch[MaxThreads]` | MaxThreads | Decode → BAC | `DecodeComm.squash` | Triggers FTQ squash + BPU history revert. Second-priority check (after Commit squash). |
| `bc_decode_next_pc[MaxThreads]` | PCStateWidth | Decode → BAC | `DecodeComm.nextPC` | Corrected PC from decode-detected mispredict. Used as redirect target. |
| `bc_decode_branch_mispredict_to_fetch[MaxThreads]` | MaxThreads | Decode → BAC | `DecodeComm.branchMispredict` | If set, BAC calls corrective squash (`bpu_squash_type=Corrective`) with direction correction. If not set, BAC calls simple squash (`bpu_squash_type=Simple`, history-only rollback). |
| `bc_decode_branch_taken_to_fetch[MaxThreads]` | MaxThreads | Decode → BAC | `DecodeComm.branchTaken` | Actual branch direction (only meaningful when `branchMispredict` is set). |
| `bc_decode_done_seqnum_to_fetch[MaxThreads]` | SeqNumWidth | Decode → BAC | `DecodeComm.doneSeqNum` | Sequence number of decode-squashed instruction. Used as squash point for `bpu->squash()`. |

> **Note:** `bc_decode_squash_inst_to_fetch` carries the full squash-causing
> instruction from Decode. BAC does **not** read this signal directly — it is
> consumed by Fetch for PC redirect logic.

#### 3.3.3 Fetch → BAC (via `fromFetch` wire, delay = `fetchToBacDelay`)

> **Hardware implementation note:** In the C++ model, Fetch communicates
> redirects to BAC via `fromFetch` signals (`bc_fetch_squash`, `bc_fetch_next_pc`).
> In hardware, this path is superseded by the dedicated `bac_resteer` interface
> (Section 3.6), which is the canonical Fetch→BAC redirect mechanism. The
> `fromFetch` signals are retained here for C++ model compatibility but should
> be considered **redundant** for hardware implementations — hardware
> implementations should use `bac_resteer` **exclusively** for Fetch→BAC
> redirects and **omit** the Fetch→BAC backward bus wires (`bc_fetch_squash`,
> `bc_fetch_next_pc`) entirely. See Section 3.6 for the `bac_resteer` protocol.

| Signal | Width | Direction | gem5 Source Field | BAC Usage |
|--------|-------|-----------|-------------------|-----------|
| `bc_fetch_squash[MaxThreads]` | MaxThreads | Fetch → BAC | `FetchComm.squash` | Fetch-internal redirect (e.g., after a commit squash triggers a BAC re-steer via `bacResteer()`). Third-priority check (after Commit and Decode squashes). Only processed if BAC is not already squashing. |
| `bc_fetch_next_pc[MaxThreads]` | PCStateWidth | Fetch → BAC | `FetchComm.nextPC` | New PC after Fetch-initiated redirect. Used as redirect target in `squash()`. |

> **Squash signal priority:** Commit squash > Decode squash > Fetch squash.
> If multiple squashes arrive in the same cycle, only the highest-priority
> one is processed (the others are stale). The priority ordering is enforced
> by the sequential if/else-if chain in `checkAndUpdateBPUSignals()`.

### 3.4 BAC ↔ BPredUnit Interface

> **Parent spec reference:** Section 3.3.21

BAC owns a `BPredUnit *bpu` pointer and acts as the sole pipeline-side
interface to the branch predictor. The BPredUnit encapsulates the BTB,
direction predictor, RAS, and history register management.

**Timing classification:**
- **Critical path (prediction):** `bpu_predict_*` and `bpu_btb_lookup_*`
  signals are on the fetch critical path. They determine the next-cycle
  fetch address and must complete within one cycle (or be pipelined with
  the FTQ absorbing the latency).
- **Non-critical path (update/squash):** `bpu_update_*`, `bpu_squash_*`,
  `bpu_squash_history_*`, `bpu_insert_history_*`, and `bpu_placeholder_*`
  signals are training/recovery operations. They can be registered
  (multi-cycle) without affecting performance.

**Signal timing classification summary:**

| Signal Group | Interface Section | Timing Classification | Rationale |
|-------------|-------------------|----------------------|-----------|
| `bpu_predict_req_*` (request) | 3.4.1 | **Critical (combinational)** | On BAC's Phase 2 critical path; must complete within 1 cycle for next-PC computation |
| `bpu_predict_resp_*` (response) | 3.4.1 | **Critical (combinational)** | Prediction result consumed in same cycle for FT finalization and `bacPC` update |
| `bpu_predict_req_ready` | 3.4.1 | **Combinational status** | Back-pressure handshake; tied to `1` for single-cycle BPU |
| `bpu_btb_lookup_*` (request + response) | 3.4.4 | **Critical (combinational)** | Phase 1 of BTB scan; must complete before Phase 2 prediction. **[New Scheme — ELIMINATED as standalone interface]** Merged into `predict_req`; BTB lookup is part of the unified prediction pipeline |
| `bpu_btb_get_inst_*` (request + response) | 3.4.4 | **Critical (combinational)** | BTB data read after hit; provides branch type for Phase 2. **[New Scheme — ELIMINATED as standalone interface]** Merged into `predict_req` |
| `bpu_update_*` | 3.4.2 | **Registered (non-critical)** | Training operation; latency hidden by pipeline depth |
| `bpu_squash_*` (simple + corrective) | 3.4.3 | **Registered (non-critical)** | Recovery operation; BAC enters `Squashing` state, absorbing latency |
| `bpu_squash_history_*` | 3.4.5 | **Registered (non-critical)** | Per-entry history rollback; can be pipelined over multiple cycles. **[New Scheme]** Replaced by `squash_history_req` carrying `oldest_anchor` (a `bb_idx`); bulk `squash_to()` replaces per-entry calls |
| `bpu_insert_history_*` | 3.4.5 | ~~Registered (non-critical)~~ | ~~History queue insertion; off critical path~~. **[New Scheme — ELIMINATED]** hist_buf entries allocated at `predict()` time |
| `bpu_placeholder_*` (request + response) | 3.4.5 | ~~Registered (non-critical)~~ | ~~Placeholder allocation for BTB-miss branches; FTQ locked when called~~. **[New Scheme — ELIMINATED]** `predict()` called directly for BTB-miss branches |

#### 3.4.1 Prediction Interface (BAC → BPU → BAC)

**Request signals (BAC → BPU):**

| Signal | Width | Direction | Description | gem5 Method | Used By |
|--------|-------|-----------|-------------|-------------|---------|
| `bpu_predict_req_valid` | 1 | BAC → BPU | Request branch prediction | `bpu->predict()` | `generateFetchTargets()` (decoupled), `updatePC()` (coupled) |
| `bpu_predict_pc` | AddrWidth | BAC → BPU | PC to predict | `predict()` parameter | — |
| `bpu_predict_tid` | ThreadIdWidth | BAC → BPU | Thread ID | `predict()` parameter | — |
| `bpu_predict_inst` | StaticInstWidth | BAC → BPU | Static instruction (provides branch type, call/return flags, instruction size) | `predict()` parameter | — |
| `bpu_predict_req_branch_type` | BranchTypeWidth | BAC → BPU | Branch type encoding. Valid when `requiresBTBHit=false` and pre-decode provides branch type. When `requiresBTBHit=true`, derived from BTB entry. | Derived from `inst` via `getBranchType()` | `updatePC()` (coupled mode with pre-decode) |
| `bpu_predict_seqnum` | SeqNumWidth | BAC → BPU | Sequence number for this prediction (allocates a history checkpoint). **[New Scheme — REPLACED]** Replaced by `bpu_predict_bb_idx` (`BasicBlockIdxWidth`). BAC allocates `bb_idx` via `StorageManager.alloc(tid)` before calling predict, and passes it as a request parameter. The BPU uses this `bb_idx` to allocate checkpoints in all sub-predictor SRAMs. | `predict()` parameter |
| `bpu_predict_bb_idx` | BasicBlockIdxWidth | BAC → BPU | **[New Scheme — ADDED]** Universal checkpoint index allocated by BAC via `StorageManager.alloc(tid)` before calling predict. The BPU uses this `bb_idx` to allocate checkpoints in all sub-predictor SRAMs (cPred, RAS, iPred) and the hist_buf entry. Replaces `bpu_predict_seqnum` and eliminates the need for a separate `bpu_predict_hist_ptr` response. | N/A (new in Frontend spec) | `generateFetchTargets()` |

**Response signals (BPU → BAC):**

| Signal | Width | Direction | Description | gem5 Method Return |
|--------|-------|-----------|-------------|--------------------|
| `bpu_predict_req_ready` | 1 | BPU → BAC | **Back-pressure handshake:** BPU is ready to accept a new prediction request. When `0`, BAC must hold `bpu_predict_req_valid` and all request signals stable. Required for multi-cycle BPU implementations where the prediction pipeline may be busy (e.g., prior request still in flight, predictor pipeline stalled). For single-cycle combinational BPU, this signal is tied to `1`. | N/A (gem5 uses blocking function call) |
| `bpu_predict_resp_valid` | 1 | BPU → BAC | Prediction result valid | `predict()` return valid |
| `bpu_predict_taken` | 1 | BPU → BAC | Branch predicted taken | `predict()` return value |
| `bpu_predict_target` | PCStateWidth | BPU → BAC | Predicted target PC (updated in `pc` parameter) | `predict()` output parameter |
| `bpu_predict_hist_ptr` | HistPtrWidth | BPU → BAC | Pointer/index to allocated BPU history entry (stored in `ft->bpuHistory` in decoupled mode). **[New Scheme — ELIMINATED]** The `bb_idx` is already known at request time (allocated by BAC via `StorageManager.alloc(tid)`). The BPU does not return a separate history pointer — all sub-predictors allocate at the same `bb_idx`. | `predict()` output parameter |

> **[New Scheme]** In the new scheme (Frontend spec Section 6.1):
> - `bpu_predict_seqnum` is replaced by `bpu_predict_bb_idx` (`BasicBlockIdxWidth`).
>   BAC allocates `bb_idx` via `StorageManager.alloc(tid)` **before** calling
>   `predict()`, and passes it as a request parameter. The BPU uses this
>   `bb_idx` to allocate checkpoints in all sub-predictor SRAMs.
> - `bpu_predict_hist_ptr` response is eliminated — the `bb_idx` is already
>   known at request time (allocated by BAC). The BPU does not return a
>   separate history pointer.
> - The separate `bpHistory`, `indirectHistory`, `rasHistory` checkpoint
>   indices are eliminated — all sub-predictors allocate at the same `bb_idx`.
> - The `predict_req` interface (Frontend spec Section 6.1) subsumes the
>   standalone `bpu_btb_lookup_*` interface (Section 3.4.4). BTB lookup is
>   part of the unified prediction pipeline, not a separate request.

> **Note on omitted `bpu_predict_is_branch` and `bpu_predict_req_branch_type`
> response signals:** The parent spec (Section 3.3.21) includes these in the
> BPU→BAC response. This block spec omits them because: (1) In decoupled mode,
> the prediction is triggered by a BTB hit, so the caller already knows the
> instruction is a branch and its type from the BTB compact descriptor
> (Section 3.4.4). (2) In coupled mode, `updatePC()` is called only after
> `inst->isControl()` confirms the instruction is a branch, and the branch
> type is available from pre-decode via `bpu_predict_req_branch_type` on the
> **request** side. Therefore, these signals are redundant in the response
> for both modes. If a hardware implementation requires them for BPU-internal
> consistency, they can be derived from the request-side `bpu_predict_inst`
> or `bpu_predict_req_branch_type` signals.

> **Note on `bpu_predict_req_branch_type`:** When `requiresBTBHit=true` (decoupled
> mode), the BPU derives branch type from the BTB entry's stored `StaticInst`.
> When `requiresBTBHit=false` (coupled mode with pre-decode), the branch type
> is available from the pre-decoded instruction and must be provided explicitly.
> In hardware, `bpu_predict_inst` can be replaced by `bpu_predict_req_branch_type`
> plus call/return/uncond flags to avoid storing full `StaticInst` objects.

> **Handshake protocol for multi-cycle BPU:** The prediction interface uses
> a valid/ready handshake to support BPU implementations with multi-cycle
> latency:
> 1. BAC asserts `bpu_predict_req_valid` with request signals.
> 2. If `bpu_predict_req_ready` is asserted (same cycle or later), the
>    request is accepted and BAC may deassert `bpu_predict_req_valid`.
> 3. `bpu_predict_resp_valid` is asserted when the prediction result is
>    ready. The response latency is BPU-implementation-dependent.
> For single-cycle combinational BPU implementations, `bpu_predict_req_ready`
> is tied to `1` and `bpu_predict_resp_valid` is valid in the same cycle as
> `bpu_predict_req_valid`. The FTQ absorbs BPU pipeline latency by buffering
> fetch targets, so multi-cycle BPU latency does not stall Fetch as long as
> the FTQ does not underflow.

**Back-pressure behavior when `bpu_predict_req_ready=0`:** When the BPU
asserts back-pressure (`bpu_predict_req_ready=0`), BAC must hold
`bpu_predict_req_valid` and all request signals (`bpu_predict_pc`,
`bpu_predict_tid`, `bpu_predict_inst`, `bpu_predict_req_branch_type`,
`bpu_predict_seqnum`) stable. BAC freezes **only the prediction sub-step**
within `generateFetchTargets()` — it does not freeze the entire
fetch-target generation loop. Specifically:
- The BTB scan (Phase 1) may continue for fetch targets that do not
  require a direction prediction (e.g., non-branch fetch targets).
- For fetch targets that require a prediction (BTB hit), BAC stalls at
  the prediction point until `bpu_predict_req_ready=1`.
- The FTQ insertion for already-completed fetch targets proceeds
  normally; only new predictions are gated.
This partial-stall behavior ensures that non-branch fetch targets can
still fill the FTQ while the BPU pipeline is busy, maximizing FTQ
occupancy and reducing the chance of FTQ underflow at Fetch.

> **Loop counter interaction with BPU back-pressure:** When
> `bpu_predict_req_ready=0` stalls the prediction for a BTB-hit fetch
> target, the `num_ft` and `num_taken` loop counters in
> `generateFetchTargets()` do **not** increment for the stalled FT. The
> counters advance only when the prediction completes and the FT is
> finalized and inserted into the FTQ. This ensures that the
> `maxFTPerCycle` and `maxTakenPredPerCycle` limits count only completed
> fetch targets, not partially-processed ones. In hardware, the loop
> counter increment must be gated by `bpu_predict_resp_valid` (or the
> equivalent completion signal for the current FT).

> **Note on two-phase RAS access (`requiresBTBHit=true`):** When
> `requiresBTBHit=true`, the RAS is accessed only after a BTB hit confirms
> the branch exists and provides its type (call/return). This creates a
> two-phase access: (1) BTB lookup to detect the branch and obtain its type,
> then (2) RAS push/pop based on the branch type. The RAS access is therefore
> on the critical path after the BTB hit. When `requiresBTBHit=false`, the
> branch type is known from pre-decode, allowing a single-phase RAS access
> concurrent with the direction predictor lookup. The critical path timing
> decomposition for both modes is provided in Section 5.3.

#### 3.4.2 Update Interface — Training (BAC → BPU)

The update interface trains the BPU with resolved branch outcomes. In gem5,
`bpu->update(doneSeqNum, tid)` looks up the `PredictorHistory` entry by
sequence number and commits it. In hardware, the full PredictorHistory
fields must be provided explicitly to avoid a content-addressable lookup
by sequence number.

| Signal | Width | Direction | Description | PredictorHistory Field |
|--------|-------|-----------|-------------|----------------------|
| `bpu_update_valid` | 1 | BAC → BPU | Update predictor with resolved branch | `bpu->update(doneSeqNum, tid)` triggers `commitBranch()` |
| `bpu_update_seqnum` | SeqNumWidth | BAC → BPU | Sequence number of resolved branch. **[New Scheme — REPLACED]** Replaced by walking `hist_buf` from `head[tid]` via linked-list `next` pointers. No seqnum comparison needed — commit processes entries in program order using `release_head()`. | `seqNum` |
| `bpu_update_tid` | ThreadIdWidth | BAC → BPU | Thread ID | `tid` |
| `bpu_update_pc` | AddrWidth | BAC → BPU | PC of the branch | `pc` |
| `bpu_update_actually_taken` | 1 | BAC → BPU | Actual branch direction (resolved) | `actuallyTaken` |
| `bpu_update_pred_taken` | 1 | BAC → BPU | Predicted branch direction | `predTaken` |
| `bpu_update_branch_type` | BranchTypeWidth | BAC → BPU | Branch type encoding | `type` |
| `bpu_update_is_call` | 1 | BAC → BPU | Whether the branch is a call | `call` |
| `bpu_update_is_return` | 1 | BAC → BPU | Whether the branch is a return | Derived from `type == Return` |
| `bpu_update_is_uncond` | 1 | BAC → BPU | Whether the branch is unconditional | `uncond` |
| `bpu_update_btb_hit` | 1 | BAC → BPU | Whether the BTB hit at prediction time | `btbHit` |
| `bpu_update_target_provider` | TargetProviderWidth | BAC → BPU | Which component provided the target | `targetProvider` |
| `bpu_update_target` | PCStateWidth | BAC → BPU | Predicted/corrected target PC | `target` |
| `bpu_update_bp_hist` | HistPtrWidth | BAC → BPU | Conditional predictor history index. **[New Scheme — ELIMINATED]** Replaced by single `bb_idx` which indexes all sub-predictor checkpoints simultaneously. | `bpHistory` |
| `bpu_update_indirect_hist` | HistPtrWidth | BAC → BPU | Indirect predictor history index. **[New Scheme — ELIMINATED]** Replaced by single `bb_idx`. | `indirectHistory` |
| `bpu_update_ras_hist` | HistPtrWidth | BAC → BPU | RAS history index. **[New Scheme — ELIMINATED]** Replaced by single `bb_idx`. | `rasHistory` |

> **Note on removed `resteered` field:** The `resteered` field of
> `PredictorHistory` was present in earlier gem5 versions but is dead code —
> it is initialized to `false` and never set to `true` anywhere in the
> codebase. It is not consumed by `commitBranch()` or `updateBTB()`. It has
> been **removed** from this spec's update interface and from the FTQ metadata
> storage structure (Section 3.4.2.1) to avoid implementing dead functionality
> in hardware.

> **Note on seqNum matching:** In gem5, `update(doneSeqNum, tid)` iterates
> `predHist` from the back, committing all entries with
> `seqNum <= doneSeqNum`. This assumes sequence numbers are monotonically
> assigned and that the history queue is ordered by seqNum. A hardware
> implementation using explicit signals (rather than seqNum-based lookup)
> must ensure the same ordering invariant, or use a FIFO-based commit
> pointer.

> **[New Scheme]** In the new scheme (Frontend spec Section 3.4), the commit
> flow uses `bb_idx` and linked-list traversal instead of seqnum comparison:
>
> ```
> Commit signals doneSeqNum to BAC → BAC calls BPU.update(doneSeqNum, tid):
>   For each entry from hist_buf.head[tid] with seqnum <= doneSeqNum:
>     1. Read hist_buf[head] → type, call, uncond, condHistIdx, rasHistIdx, indHistIdx
>     2. Read ROB entry → pc, actuallyTaken, target
>     3. cPred.train(pc, actuallyTaken, condHistIdx, squashed=False)
>          → Updates counter tables (NOT GHR — GHR was already updated speculatively)
>          → Releases cPred checkpoint at condHistIdx
>     4. iPred.commit(indHistIdx)
>          → Releases iPred checkpoint
>     5. RAS.commit(rasHistIdx)
>          → Releases RAS checkpoint
>     6. BTB.update(pc, target, type)  (if actuallyTaken and !updateBTBAtSquash)
>     7. hist_buf.release_head(tid)
>          → Advances head pointer, clears valid bit
> ```
>
> The commit walk uses `release_head(tid)` to advance the linked list head,
> eliminating seqnum comparison entirely. The `bpu_update_seqnum` signal is
> replaced by walking from `hist_buf.head[tid]` up to the committed `bb_idx`.
> Multi-cycle: process up to `commitWidth` entries per cycle.

> **Mandatory hardware interface — Option A (seqNum-indexed SRAM):**
> The BPU maintains a seqNum-indexed checkpoint SRAM (storing all PredictorHistory
> fields internally). The update interface simplifies to just 3 signals:
>
> | Signal | Width | Direction | Description |
> |--------|-------|-----------|-------------|
> | `bpu_update_valid` | 1 | BAC → BPU | Update predictor with resolved branch |
> | `bpu_update_seqnum` | SeqNumWidth | BAC → BPU | Sequence number for SRAM lookup |
> | `bpu_update_tid` | ThreadIdWidth | BAC → BPU | Thread ID |
>
> The BPU internally looks up the matching entry in its checkpoint SRAM by
> `seqNum` and reads all PredictorHistory fields from SRAM. This eliminates
> the need for BAC to drive 16 explicit signals and avoids duplicating metadata
> storage in the FTQ. **Option A is the mandatory default** for hardware
> implementations because it significantly reduces inter-block signal count
> and simplifies the FTQ metadata storage requirement.
>>
> **Option A commit semantics:** The BPU internally commits all checkpoint
> entries with `seqNum <= bpu_update_seqnum` by walking the checkpoint FIFO
> from back to front, matching gem5's `update()` behavior which iterates
> `predHist` and commits all entries with `seqNum <= doneSeqNum`. This means
> a single `bpu_update_valid` assertion may commit multiple entries (not just
> one). The BPU's checkpoint SRAM must support this multi-entry commit, either
> by advancing the committed tail pointer to the entry with `seqNum ==
> bpu_update_seqnum` (discarding all younger entries), or by iterating
> internally.
>
> **Alternative — Option B (explicit field bundle, 16 signals):** For
> implementations where the BPU checkpoint SRAM cannot be indexed by seqNum,
> the full PredictorHistory field set must be provided explicitly via the
> 16-signal `bpu_update_*` bundle listed in the table above. This option
> requires the FTQ to store all PredictorHistory fields as compact metadata
> (see Section 3.4.2.1) and BAC to drive all 16 signals on each update.

> **Signal provenance — where does BAC obtain `bpu_update_*` values?** The
> `bpu_update_*` signals carry `PredictorHistory` fields that were populated
> during prediction time. In gem5, `bpu->update(doneSeqNum, tid)` uses the
> `doneSeqNum` to look up the matching entry in `predHist` (the BPU's main
> history queue). In hardware, the full field set must be provided explicitly.
> **Recommended approach:** Store the relevant `PredictorHistory` fields
> as compact metadata alongside each FTQ entry (see Section 3.4.2.1 for the
> metadata storage structure definition). When Commit broadcasts `doneSeqNum`,
> BAC reads the matching FTQ entry and drives the `bpu_update_*` signals from
> the stored metadata. If the FTQ does not store all fields, an alternative
> is to extend the BPU's `PredictorHistory` checkpoint SRAM to be
> index-addressable by `seqNum`, eliminating content-addressable search while
> keeping storage centralized in the BPU.

#### 3.4.2.1 FTQ Metadata Storage Structure

The following table defines the `PredictorHistory` fields that must be stored
as compact metadata alongside each FTQ entry to enable explicit `bpu_update_*`
signal generation without seqNum-based CAM lookup. Fields are classified as
**Mandatory** (required for correct BPU update/squash operation) or
**Optional** (used for statistics or optimization; may be omitted to save
storage).

| Field | PredictorHistory Member | Width (bits) | Classification | Rationale |
|-------|------------------------|--------------|----------------|-----------|
| PC | `pc` | AddrWidth | Mandatory | Identifies the branch for predictor indexing and BTB update. |
| Predicted taken | `predTaken` | 1 | Mandatory | Required by `commitBranch()` to determine whether the conditional predictor counter should be incremented or decremented. |
| Actually taken | `actuallyTaken` | 1 | Mandatory (if using FTQ metadata storage) | Populated at commit time by Commit's `branchTaken` signal. Required by `commitBranch()` for counter update and by corrective squash for RAS correction. Not available at FTQ insertion time; must be written back when Commit resolves the branch. **Alternative:** The FTQ block spec (Section 7.1) recommends storing `actuallyTaken` in the BPU's internal checkpoint SRAM (indexed by `bpu_history_idx`) instead of the FTQ metadata, matching the gem5 C++ implementation where it lives in `PredictorHistory` within `predHist` and is never written back to the FTQ entry. If the BPU-internal storage approach is used, this field is omitted from the FTQ metadata and the write-back protocol below does not apply. Both approaches are valid; the choice depends on whether BPU state is co-located with FTQ entries (this spec's approach) or kept internal to the BPU (FTQ spec's approach). |
| Branch type | `type` | BranchTypeWidth (3) | Mandatory | Determines which predictor subcomponents to update (conditional, indirect, RAS). Derived from BTB entry at prediction time. |
| Is call | `call` | 1 | Mandatory | Required for RAS push/pop decisions during commit and corrective squash. |
| Is unconditional | `uncond` | 1 | Mandatory | Required by `commitBranch()` to skip conditional predictor update for unconditional branches. |
| BTB hit | `btbHit` | 1 | Mandatory | Required by `commitBranch()` and `updateBTB()` to determine whether the BTB should be updated at commit. |
| Target provider | `targetProvider` | TargetProviderWidth (2) | Mandatory | Required by `commitBranch()` to train the indirect predictor when the target was provided by the BTB or indirect predictor. |
| Predicted target | `target` | PCStateWidth | Mandatory | Required by `commitBranch()` for indirect predictor training and by `updateBTB()` for BTB target update. |
| Conditional history | `bpHistory` | HistPtrWidth | Mandatory | Index into conditional predictor checkpoint SRAM. Required by `commitBranch()` and `squashHistory()` to restore/update conditional predictor state. **[New Scheme — ELIMINATED]** Replaced by single `bb_idx` which indexes all sub-predictor checkpoints simultaneously. |
| Indirect history | `indirectHistory` | HistPtrWidth | Mandatory | Index into indirect predictor checkpoint SRAM. Required by `commitBranch()` and `squashHistory()` to restore/update indirect predictor state. **[New Scheme — ELIMINATED]** Replaced by single `bb_idx`. |
| RAS history | `rasHistory` | HistPtrWidth | Mandatory | Index into RAS checkpoint SRAM. Required by `squashHistory()` to restore RAS state on squash. **[New Scheme — ELIMINATED]** Replaced by single `bb_idx`. |
| BPU history valid | `bpuHistory != nullptr` | 1 | Mandatory | Valid bit indicating whether this FTQ entry has an attached BPU history checkpoint. Written to `1` by BAC at FTQ enqueue (when `predict()` attaches a history). Cleared to `0` by `squashBpuHistories()` when the history is reverted. Used by `squashBpuHistories()` to skip entries without history, and by the FTQ's `popHead()` failure detection (Failure Case 1: history valid but not yet moved to `predHist`). |
| Conditional prediction | `condPred` | 1 | Optional | Used only for statistics in the current gem5 implementation. May be omitted to save storage. |
| Mispredict | `mispredict` | 1 | Optional | Populated at squash time for statistics only. Not used in functional BPU state recovery. |
| Thread ID | `tid` | ThreadIdWidth | Optional | Implicit from FTQ's per-thread organization; does not need per-entry storage. |
| Sequence number | `seqNum` | SeqNumWidth | Optional | Assigned at pre-decode time (not at prediction time). Stored in the FTQ entry's own `ftq_seqnum` field; does not need duplication in metadata. |
| Instruction size | `instSize` | `log2(MaxInstSize+1)` bits | Mandatory (variable-width ISA) / Omit (fixed-width ISA) | HW-only field — does not exist in C++ `PredictorHistory`. Needed for corrective squash return address computation (`pc + instSize`). For fixed-width ISAs (RISC-V, ARM), `instSize` is a compile-time constant and this field can be omitted. For variable-width ISAs (x86), the instruction size extracted at prediction time must be stored here. |
| Static instruction | `inst` | N/A | Not storable | Full `StaticInstPtr` cannot be stored in hardware. Branch type, call/return/uncond flags, and instruction size are stored as compact fields (the `instSize` field above replaces the `inst->size()` access). See also BTB compact descriptor (Section 3.4.4) for call/return/uncond flag derivation. |

> **[New Scheme]** In the new scheme (Frontend spec Section 2.1), the FTQ
> metadata storage structure is significantly simplified:
> - The separate `bpHistory`, `indirectHistory`, `rasHistory` checkpoint
>   indices (3 × HistPtrWidth) are replaced by a single `bb_idx` field
>   (`BasicBlockIdxWidth`, typically 8 bits). All sub-predictor checkpoints
>   are at the same `bb_idx` in their respective SRAMs.
> - The `seqNum` field is eliminated — `bb_idx` replaces seqnum for all
>   squash and commit lookups.
> - The `tid` field is eliminated — per-thread `head[tid]`/`tail[tid]`
>   pointers make per-entry thread IDs unnecessary.
> - The `bpu_history_valid` bit is retained (renamed from `BPU history valid`).
> - The `actuallyTaken` write-back protocol is simplified: the BPU's internal
>   checkpoint SRAM (indexed by `bb_idx`) stores `actuallyTaken`, eliminating
>   the need for FTQ metadata write-back.
> - Total mandatory metadata width per FTQ entry is reduced from ~156 bits to
>   approximately `AddrWidth + 1 + 3 + 1 + 1 + 1 + 2 + PCStateWidth +
>   BasicBlockIdxWidth + 1` ≈ 143 bits (for fixed-width ISA with 8-bit bb_idx).

> **Total mandatory metadata width per FTQ entry (variable-width ISA):**
> `AddrWidth + 1 + 1 + 3 + 1 + 1 + 1 + 2 + log2(MaxInstSize+1) + PCStateWidth + 3 × HistPtrWidth + 1`
> ≈ `2 × 64 + 11 + t + 3 × log2(MaxBPUHistoryDepth+1)` bits for a 64-bit ISA + `t` = instruction size width.
> For `MaxBPUHistoryDepth=128`, this is approximately 160 bits per entry (with `log2(MaxInstSize+1)` = 4 bits for x86, MaxInstSize=15).
>
> **For fixed-width ISA (RISC-V/ARM):** `instSize` is a compile-time constant (e.g., 4 bytes) and is omitted. Width reduces to:
> `AddrWidth + 1 + 1 + 3 + 1 + 1 + 1 + 2 + PCStateWidth + 3 × HistPtrWidth + 1`
> ≈ 156 bits per entry for `MaxBPUHistoryDepth=128`.

> **`actuallyTaken` write-back:** The `actuallyTaken` field is not known at
> FTQ insertion time (prediction occurs before branch resolution). It must be
> written back into the FTQ metadata when Commit broadcasts the resolved
> branch outcome via `bc_branch_taken`. **The write-back is performed by BAC**
> — BAC receives the backward bus signal from Commit, identifies the matching
> FTQ entry by `bc_done_seqnum`, and writes the `actuallyTaken` value into
> the FTQ metadata SRAM. The FTQ metadata SRAM must support a
> single-field write port for this update, or the field can be stored in a
> separate small SRAM indexed by FTQ entry position.
>
> **Write-back protocol:**
> 1. **When:** Commit broadcasts `bc_commit_squash` with `bc_branch_taken`
>    when a branch mispredict is detected. The `actuallyTaken` value is
>    `bc_branch_taken` for the mispredicted branch. For non-mispredict
>    commits (normal retirement via `bc_done_seqnum`), `actuallyTaken` is
>    implicitly `predTaken` (the prediction was correct), but the BPU's
>    `update()` method does not require `actuallyTaken` for training — it
>    reads the value from its internal `PredictorHistory` entry.
> 2. **Which FTQ entry:** The FTQ entry to update is identified by matching
>    `bc_done_seqnum` (from Commit) against the FTQ entry's `ftq_seqnum`
>    field. In hardware, this requires either a CAM lookup on `ftq_seqnum`
>    or a sequential scan of FTQ entries. **Recommended approach:** A small
>    associative array (8–16 entries, indexed by `ftq_seqnum` lower bits)
>    updated at FTQ insertion time. This provides O(1) lookup with minimal
>    area cost (~0.5 KB for a 32-entry CAM). The associative array maps
>    `ftq_seqnum → entry_index`, enabling direct SRAM indexing for the
>    `actuallyTaken` write-back.
> 3. **Write port requirement:** Only the `actuallyTaken` field (1 bit) is
>    written; all other metadata fields remain unchanged. The FTQ metadata
>    SRAM must support a single-bit write-enable for this field. If the FTQ
>    uses a monolithic SRAM for all metadata, a read-modify-write operation
>    is required (read the entry, modify the `actuallyTaken` bit, write back).
>    Alternatively, storing `actuallyTaken` in a separate 1-bit-wide SRAM
>    (indexed by FTQ entry position) eliminates the read-modify-write and
>    reduces the write port to a single bit per entry. **This is the
>    recommended default for hardware implementations** — a 1-bit-wide SRAM
>    is negligible in area and avoids contention on the main metadata SRAM
>    write port.
> 4. **Timing:** The write-back occurs on the cycle when Commit's backward
>    bus signal arrives at BAC (after `commitToFetchDelay` cycles). It is
>    non-critical — the `actuallyTaken` value is consumed only during
>    subsequent BPU `update()` or corrective squash operations, which are
>    registered (non-critical-path) operations.

#### 3.4.3 Squash Interface — Recovery (BAC → BPU)

The squash interface reverts speculative BPU state. There are two squash
overloads in gem5:

1. **Simple squash** (`bpu->squash(squashed_sn, tid)`) — Reverts all
   speculative history entries younger than `squashed_sn`. Used for
   non-control squashes (traps, interrupts) where no direction correction
   is needed. **Not used for Fetch-initiated redirects** — fetch squashes
   do not invoke `bpu->squash()` at all (see Section 2.7.3).

2. **Corrective squash** (`bpu->squash(squashed_sn, corr_target,
   actually_taken, tid, from_commit)`) — Same as simple squash, plus
   corrects the mispredicted branch's direction, target, and RAS state.
   Used for branch mispredictions from Commit or Decode.

| Signal | Width | Direction | Description | Valid When | gem5 Method |
|--------|-------|-----------|-------------|-----------|-------------|
| `bpu_squash_valid` | 1 | BAC → BPU | Squash predictor state | Always | `bpu->squash()` |
| `bpu_squash_type` | SquashTypeWidth | BAC → BPU | Squash type: `0=Simple`, `1=Corrective` | Always | Determines which `squash()` overload |
| `bpu_squash_seqnum` | SeqNumWidth | BAC → BPU | Sequence number of squashing instruction (squash point). **[New Scheme — REPLACED]** Replaced by `bpu_squash_bb_idx` (`BasicBlockIdxWidth`). The BPU accesses `hist_buf[bb_idx]` directly — a single SRAM read — instead of walking the deque comparing seqnums. | Always | `squash()` parameter |
| `bpu_squash_bb_idx` | BasicBlockIdxWidth | BAC → BPU | **[New Scheme — ADDED]** Universal checkpoint index of the squashing instruction. Replaces `bpu_squash_seqnum` for direct SRAM access. The BPU calls `squash_to(tid, bb_idx)` on all sub-predictor SRAMs (O(1) tail pointer update), then corrects the mispredicted entry at `bb_idx` if corrective squash. | Always (new scheme) | N/A (new in Frontend spec) |
| `bpu_squash_tid` | ThreadIdWidth | BAC → BPU | Thread to squash | Always | `squash()` parameter |
| `bpu_squash_target` | PCStateWidth | BAC → BPU | Corrected target PC after squash | `type=Corrective` | `squash()` 2nd parameter |
| `bpu_squash_taken` | 1 | BAC → BPU | Actual branch direction (`actuallyTaken`) — used for RAS correction | `type=Corrective` | `squash()` 3rd parameter |
| `bpu_squash_from_commit` | 1 | BAC → BPU | Whether the corrective squash originates from Commit (vs. Decode) | `type=Corrective` | `squash()` 5th parameter |

> **[New Scheme]** In the new scheme (Frontend spec Section 3.5.3), the
> corrective squash carries `bb_idx` instead of `doneSeqNum`:
>
> ```
> squash(tid, bb_idx, actually_taken, target, from_commit):
>   1. // Bulk squash all younger entries first
>      hist_buf.squash_to(tid, bb_idx)
>      cPred.squash_to(tid, bb_idx)     // restores GHR to checkpoint at bb_idx
>      RAS.squash_to(tid, bb_idx)       // restores RAS to checkpoint at bb_idx
>      iPred.squash_to(tid, bb_idx)     // restores iPred to checkpoint at bb_idx
>   2. // Correct the mispredicted entry (at bb_idx)
>      entry = hist_buf[bb_idx]
>      entry.mispredict = True
>      cPred.train(squashed=True, bb_idx=entry.condHistIdx, taken=actually_taken)
>      iPred.correct(bb_idx=entry.indHistIdx, taken=actually_taken, target=target)
>      RAS.correct(entry)
>      BTB.update(pc, target)  // if updateBTBAtSquash
> ```
>
> The `bpu_squash_seqnum` signal is replaced by `bpu_squash_bb_idx`
> (`BasicBlockIdxWidth`). The BPU accesses `hist_buf[bb_idx]` directly —
> a single SRAM read — instead of walking the deque comparing seqnums.
> The `squash_to()` calls are O(1) tail pointer updates, not iterative walks.

> **RAS correction uses `actuallyTaken`:** When `bpu_squash_type=Corrective`,
> the BPU uses `bpu_squash_taken` (i.e., `actuallyTaken`) to determine RAS
> correction actions. If `actuallyTaken=true` and the branch is a call that
> was predicted not-taken (no RAS push occurred), the BPU pushes the return
> address onto the RAS. If `actuallyTaken=true` and the branch is a return
> that was predicted not-taken (no RAS pop occurred), the BPU pops the RAS.
> If `actuallyTaken=false` and the RAS was modified (push or pop occurred
> speculatively), the BPU reverts the RAS via `ras->squash()`. The
> `bpu_squash_taken` signal is therefore essential for correct RAS recovery
> — without it, the RAS cannot determine whether to push or pop.

> **`buildRetPC` size adjustment during squash:** When correcting a call that
> was predicted not-taken, the BPU constructs the return address via
> `inst->buildRetPC(corr_target, corr_target)`. If the instruction has a
> known size (`inst->size() > 0`), the return address is further adjusted to
> `pc + inst->size()`. A hardware implementation must replicate this
> size-adjusted return address computation in the squash path. The instruction
> size is available from the BTB entry's compact branch descriptor
> (see Section 3.4.4).

> **`bpu_squash_from_commit` usage:** The `from_commit` flag distinguishes
> Commit-originated corrective squashes from Decode-originated ones. In gem5,
> it is used for statistics tracking (`stats.earlyResteers` for Decode-originated
> squashes). A hardware implementation may use it for performance monitoring
> counters. It does not affect functional BPU state recovery.

> **SquashTypeWidth:** 1 bit (`0=Simple`, `1=Corrective`).

#### 3.4.4 BTB Lookup Interface (BAC → BPU → BAC) [ELIMINATED in New Scheme — Merged into `predict_req`]

> **⚠ NEW SCHEME:** In the new scheme (Frontend spec Section 6.6), the standalone
> `bpu_btb_lookup_*` and `bpu_btb_get_inst_*` interfaces are **ELIMINATED**.
> BTB lookup is merged into the `predict_req` interface — the BPU performs
> BTB lookup as the first step of the unified prediction pipeline. BAC no
> longer issues separate BTB lookup requests; instead, `predict()` internally
> performs the BTB lookup and returns the result as part of the prediction
> response. The compact branch descriptor signals below are still needed
> internally within the BPU but are not exposed as separate inter-block signals.
> The signal definitions below are retained for gem5 C++ reference only.

| Signal | Width | Direction | Description | gem5 Method | Used By |
|--------|-------|-----------|-------------|-------------|---------|
| `bpu_btb_lookup_req_valid` | 1 | BAC → BPU | BTB lookup request | `bpu->BTBValid(tid, pc)` | `generateFetchTargets()` (inner scan loop) |
| `bpu_btb_lookup_pc` | AddrWidth | BAC → BPU | PC to look up in BTB | `BTBValid()` parameter | — |
| `bpu_btb_lookup_resp_valid` | 1 | BPU → BAC | BTB has an entry for this PC (branch detected) | `BTBValid()` return value | — |
| `bpu_btb_get_inst_req_valid` | 1 | BAC → BPU | Request branch descriptor from BTB | `bpu->BTBGetInst(tid, pc)` | `generateFetchTargets()` (after BTB hit) |
| `bpu_btb_get_inst_pc` | AddrWidth | BAC → BPU | PC of the BTB entry | `BTBGetInst()` parameter | — |
| `bpu_btb_get_inst_resp_valid` | 1 | BPU → BAC | Branch descriptor from BTB | `BTBGetInst()` return value | — |
| `bpu_btb_get_inst_branch_type` | BranchTypeWidth | BPU → BAC | Branch type of the BTB entry | Derived from `BTBGetInst()` return | — |
| `bpu_btb_get_inst_is_call` | 1 | BPU → BAC | Whether the branch is a call | Derived from `BTBGetInst()` return | — |
| `bpu_btb_get_inst_is_return` | 1 | BPU → BAC | Whether the branch is a return | Derived from `BTBGetInst()` return | — |
| `bpu_btb_get_inst_is_uncond` | 1 | BPU → BAC | Whether the branch is unconditional | Derived from `BTBGetInst()` return | — |
| `bpu_btb_get_inst_size` | InstSizeWidth | BPU → BAC | Instruction size in bytes (for microop and `buildRetPC` adjustment) | Derived from `BTBGetInst()` return | — |
| `bpu_btb_get_inst_is_microop` | 1 | BPU → BAC | Whether the instruction is a microop | Derived from `BTBGetInst()` return | — |
| `bpu_btb_get_inst_is_last_microop` | 1 | BPU → BAC | Whether the microop is the last in its macroop | Derived from `BTBGetInst()` return | — |

> **[New Scheme]** In the new scheme (Frontend spec Section 6.6), the standalone
> `bpu_btb_lookup_*` and `bpu_btb_get_inst_*` interfaces are **eliminated**.
> BTB lookup is merged into the `predict_req` interface — the BPU performs
> BTB lookup as the first step of the unified prediction pipeline. BAC no
> longer issues separate BTB lookup requests; instead, `predict()` internally
> performs the BTB lookup and returns the result as part of the prediction
> response. This eliminates the two-phase BTB→predict dependency and reduces
> interface complexity. The compact branch descriptor signals
> (`bpu_btb_get_inst_branch_type`, `bpu_btb_get_inst_is_call`, etc.) are
> still needed internally within the BPU but are not exposed as separate
> inter-block signals.

> **HW infeasibility of `BTBGetInst` returning `StaticInstPtr`:** In gem5,
> `BTBGetInst()` returns a full `StaticInstPtr` from the BTB, which includes
> branch type, call/return flags, instruction size, and microop metadata.
> Storing full `StaticInst` objects in a hardware BTB is infeasible. A
> hardware implementation should store a compact branch descriptor in each
> BTB entry (branch type, call/return/uncond flags, instruction size,
> microop flags) instead of a full instruction object. The
> `bpu_btb_get_inst_*` signals above represent this compact descriptor
> approach. The `bpu_btb_get_inst_static_inst` signal from the parent spec
> is replaced by the individual flag signals.

#### 3.4.5 History Management Interface (BAC → BPU → BAC)

**Active interface — `squash_history_req` (New Scheme):**

In the new scheme (Frontend spec Section 6.1), the per-entry `bpu_squash_history_*`
interface is replaced by a bulk `squash_history_req` interface that carries
`oldest_anchor` (a `bb_idx`). This enables O(1) squash via `squash_to()` instead
of iterative per-entry `squashHistory()` calls.

| Signal | Width | Direction | Description | Timing |
|--------|-------|-----------|-------------|--------|
| `bpu_squash_history_valid` | 1 | BAC → BPU | Bulk squash of FTQ-anchored histories | Registered (non-critical) |
| `bpu_squash_history_tid` | ThreadIdWidth | BAC → BPU | Thread ID | Registered |
| `bpu_squash_history_oldest_anchor` | BasicBlockIdxWidth | BAC → BPU | `bb_idx` of the oldest FTQ entry with `bpu_history_valid=True`. The BPU calls `squash_to(tid, oldest_anchor)` on all 4 sub-predictor SRAMs (cPred, RAS, iPred, hist_buf), restoring speculative state to the checkpoint at `oldest_anchor` in O(1). Background FSM frees entries from `oldest_anchor` to old tail over multiple cycles. | Registered |

> **`oldest_anchor` derivation:** BAC computes `oldest_anchor` by walking the FTQ
> linked list from `head[tid]` and finding the first entry with
> `bpu_history_valid=True`. This is a single SRAM read if the head entry has
> `bpu_history_valid=True`, or a short sequential walk otherwise. The walk
> terminates at the first valid anchor since FTQ entries are in program order.

**Eliminated interfaces (gem5 C++ only, not needed in new scheme):**

| Signal | Width | Direction | Description | Status |
|--------|-------|-----------|-------------|--------|
| `bpu_squash_history_anchor` | HistPtrWidth | BAC → BPU | Per-entry anchor/index identifying the history point to roll back to. **[New Scheme — REPLACED]** Replaced by `bpu_squash_history_oldest_anchor` (a `bb_idx`) in the bulk `squash_history_req` interface. Per-entry `squashHistory()` calls are replaced by bulk `squash_to()`. | ~~Eliminated~~ |
| `bpu_insert_history_valid` | 1 | BAC → BPU | Insert a newly allocated history entry into main BPU history. **[New Scheme — ELIMINATED]** hist_buf entries are allocated at `predict()` time via `StorageManager.alloc(tid)`, not inserted later. The two-step allocate-then-insert pattern from gem5 is replaced by a single `predict()` call that allocates the `bb_idx` and writes the hist_buf entry atomically. | ~~Eliminated~~ |
| `bpu_insert_history_tid` | ThreadIdWidth | BAC → BPU | Thread ID. **[New Scheme — ELIMINATED]** | ~~Eliminated~~ |
| `bpu_insert_history_ptr` | HistPtrWidth | BAC → BPU | Pointer/index to the history entry to insert. **[New Scheme — ELIMINATED]** | ~~Eliminated~~ |
| `bpu_placeholder_valid` | 1 | BAC → BPU | Allocate placeholder history for non-BTB branch. **[New Scheme — ELIMINATED]** `branchPlaceholder()` is eliminated. For BTB-miss branches, `predict()` is called directly — it returns not-taken (BTB miss is fast since the BTB was already checked). The `bb_idx` is allocated immediately and `insert_after()` places it in the correct program-order position. | ~~Eliminated~~ |
| `bpu_placeholder_pc` | AddrWidth | BAC → BPU | PC of the non-BTB-detected branch. **[New Scheme — ELIMINATED]** | ~~Eliminated~~ |
| `bpu_placeholder_is_uncond` | 1 | BAC → BPU | Whether the instruction is unconditional control. **[New Scheme — ELIMINATED]** | ~~Eliminated~~ |
| `bpu_placeholder_resp_hist` | HistPtrWidth | BPU → BAC | Allocated conditional predictor history index for the placeholder branch. **[New Scheme — ELIMINATED]** | ~~Eliminated~~ |

> **[New Scheme]** In the new scheme (Frontend spec Section 6.6), the following
> interfaces are **eliminated**:
>
> | Eliminated Interface | Reason | Replacement |
> |---------------------|--------|-------------|
> | `bpu_insert_history_*` (3 signals) | hist_buf entries are allocated at `predict()` time via `StorageManager.alloc(tid)`, not inserted later. The two-step allocate-then-insert pattern from gem5 is replaced by a single `predict()` call that allocates the `bb_idx` and writes the hist_buf entry atomically. | `predict_req` (allocates `bb_idx` which indexes hist_buf directly) |
> | `bpu_placeholder_*` (4 signals) | `branchPlaceholder()` is eliminated. For BTB-miss branches, `predict()` is called directly — it returns not-taken (BTB miss is fast since the BTB was already checked). The `bb_idx` is allocated immediately and `insert_after()` places it in the correct program-order position. | `predict_req` (handles all prediction types, including BTB-miss) |
>
> The `bpu_squash_history_*` interface (3 signals) is replaced by the
> `squash_history_req` interface (Frontend spec Section 6.1), which carries
> `oldest_anchor` (a `bb_idx`) instead of a per-entry `bpu_squash_history_anchor`.
> The bulk `squash_to()` operation replaces the per-entry `squashHistory()` calls.

> **Note on `HistPtrWidth`:** The `bpu_squash_history_anchor`,
> `bpu_insert_history_ptr`, `bpu_predict_hist_ptr`, `bpu_placeholder_resp_hist`,
> and `bpu_update_*_hist` signals carry references to BPU-internal history
> state. In hardware, these are typically indices into a history FIFO or
> checkpoint SRAM within the BPU. The width depends on the BPU's internal
> history depth: `log2(MaxBPUHistoryDepth+1)` (see Section 6, Design
> Parameters).

#### 3.4.6 Cross-Reference: Top-Level Spec Reconciliation

This block-level spec elaborates on the parent spec's Section 3.3.21 with
hardware-detailed signal decompositions. The parent spec has been updated to
align with this block spec's interface; this table documents the current
naming and structural differences:

| Block Spec Signal (this doc) | Parent Spec Signal (Section 3.3.21) | Difference |
|------------------------------|--------------------------------------|------------|
| `bpu_predict_hist_ptr` (HistPtrWidth) | `bpu_predict_hist_ptr` (HistPtrWidth) | **Now aligned.** Parent spec formerly used `bpu_predict_hist` (HistWidth); renamed to `_ptr` suffix and `HistPtrWidth` for consistency. |
| `bpu_btb_get_inst_branch_type`, `bpu_btb_get_inst_is_call`, `bpu_btb_get_inst_is_return`, `bpu_btb_get_inst_is_uncond`, `bpu_btb_get_inst_is_microop`, `bpu_btb_get_inst_is_last_microop`, `bpu_btb_get_inst_size` | `bpu_btb_lookup_inst_type` (single BranchTypeWidth) | Parent spec condenses all BTB-instruction metadata into one signal; block spec decomposes into individual wires for hardware clarity |
| `bpu_predict_resp_valid`, `bpu_predict_taken`, `bpu_predict_target`, `bpu_predict_hist_ptr` (4 signals) | `bpu_predict_resp_valid`, `bpu_predict_taken`, `bpu_predict_target`, `bpu_predict_is_branch`, `bpu_predict_resp_branch_type`, `bpu_predict_hist_ptr` (6 signals) | Block spec omits `bpu_predict_is_branch` and `bpu_predict_resp_branch_type` from the response because in decoupled mode these are already known from the BTB hit that triggered the prediction; in coupled mode they are available from pre-decode. The block spec adds `bpu_predict_req_branch_type` as a request-side input. Parent spec now uses `bpu_predict_resp_branch_type` (renamed from `bpu_predict_branch_type`). |
| `bpu_squash_*` full corrective squash bundle (7 signals) | `bpu_squash_valid`, `bpu_squash_type`, `bpu_squash_tid`, `bpu_squash_seqnum`, `bpu_squash_target`, `bpu_squash_taken`, `bpu_squash_from_commit` (7 signals) | **Now aligned.** Parent spec formerly had a simplified 4-signal interface (`bpu_squash_pc` instead of `bpu_squash_target`, no `bpu_squash_type`/`bpu_squash_taken`/`bpu_squash_from_commit`). Updated to match block spec's decomposed interface. |
| `bpu_update_*` full PredictorHistory bundle (16 signals, Option B) | `bpu_update_valid`, `bpu_update_done_seqnum`, `bpu_update_tid` (3 signals, batch model) | **Now aligned.** Parent spec formerly used per-instruction update signals (`bpu_update_pc`, `_taken`, `_target`, `_is_uncond`); updated to batch commit model matching C++ `update(done_sn, tid)`. Block spec's Option B (16 signals) remains as an alternative for implementations that want to avoid seqNum-based CAM lookup. |
| `bpu_squash_history_anchor` (HistPtrWidth) | `bpu_squash_history_anchor` (HistPtrWidth) | Same signal, same width name. Naming consistent. **[New Scheme]** Replaced by `squash_history_req` carrying `oldest_anchor` (a `bb_idx`). |
| `bpu_insert_history_ptr` (HistPtrWidth) | `bpu_insert_history_ptr` (HistPtrWidth) | Same signal, same width name. Naming consistent. **[New Scheme]** Eliminated — hist_buf entries allocated at predict() time. |
| `bpu_placeholder_resp_hist` (HistPtrWidth) | `bpu_placeholder_resp_hist` (HistPtrWidth) | **Now aligned.** Parent spec formerly omitted this signal; now included. **[New Scheme]** Eliminated — `branchPlaceholder()` replaced by `predict()` for BTB-miss branches. |
| `bpu_predict_req_ready` (1 bit) | `bpu_predict_req_ready` (1 bit, optional) | **Now aligned.** Parent spec formerly omitted this signal; now included (marked `[Optional — multi-cycle BPU only]`). |
| `bac_resteer_req_valid`, `bac_resteer_req_pc`, `bac_resteer_req_tid`, `bac_resteer_req_invalidate_ftq`, `bac_resteer_ack` (5 signals) | `bac_resteer_req_valid`, `bac_resteer_req_pc`, `bac_resteer_req_tid`, `bac_resteer_req_invalidate_ftq`, `bac_resteer_ack` (5 signals at Section 3.3.22a) | **Now aligned.** Parent spec defines the dedicated `bac_resteer` bundle at Section 3.3.22a. The `backward_control` bus (Section 3.2.1) still carries `bc_fetch_squash`/`bc_fetch_next_pc` for backward compatibility, but hardware implementations should use `bac_resteer` exclusively. |
| `ftq_bpred_hist` (HistPtrWidth) | `ftq_bpred_hist` (HistPtrWidth) | **Now aligned.** Parent spec formerly used `HistWidth`; updated to `HistPtrWidth`. |
| `bac_to_ftq` (Section 3.1) | `bac_to_ftq` (Section 3.1.1) | Identical interface; block spec adds timing classification and `ftq_is_*` combinational control signals. |

The block spec is the **authoritative** source for hardware signal-level detail;
the parent spec provides the architectural overview.

### 3.5 BAC ↔ FTQ Control (Direct Method Calls)

In addition to the `bac_to_ftq` signal interface, BAC communicates with the
FTQ via direct control method calls. In hardware, these translate to
point-to-point control signals:

| Signal | Width | Direction | Description | gem5 Method |
|--------|-------|-----------|-------------|-------------|
| `ftq_insert_valid` | 1 | BAC → FTQ | Insert a fetch target (part of `bac_to_ftq` bundle) | `ftq->insert(tid, ft)` |
| `ftq_squash_valid` | 1 | BAC → FTQ | Squash all entries for a thread | `ftq->squash(tid)` |
| `ftq_lock_valid` | 1 | BAC → FTQ | Lock the FTQ (complex instruction) | `ftq->lock(tid)` |
| `ftq_reset_valid` | 1 | BAC → FTQ | Reset FTQ state for a thread | `ftq->resetState(tid)` |
| `ftq_clear_head_history_valid` | 1 | BAC → FTQ | Clear `bb_idx` and `bpu_history_valid` on the head FTQ entry (updatePreDecode normal match, Case 1). **[New Scheme — ADDED]** This is the new scheme's replacement for `insertPredictorHistory()` in Case 1 reconciliation. In gem5, Case 1 pops the history from the FTQ entry and pushes it to the BPU's main history queue via `insertPredictorHistory()`. In the new scheme, the `bb_idx` is already in `hist_buf` (allocated at `predict()` time), so no movement is needed — only the FTQ entry's anchor needs to be cleared. When asserted: sets `ftq_bb_idx = 0` and `ftq_bpu_history_valid = 0` on the head FTQ entry. | N/A (new in Frontend spec) |
| `ftq_is_full[tid]` | 1 | FTQ → BAC | FTQ is full (back-pressure) | `ftq->isFull(tid)` |
| `ftq_is_locked[tid]` | 1 | FTQ → BAC | FTQ is locked | `ftq->isLocked(tid)` |
| `ftq_is_ready[tid]` | 1 | FTQ → BAC | FTQ is valid/ready (not in `Invalid` state) | `ftq->isReady(tid)` |
| `ftq_is_empty[tid]` | 1 | FTQ → BAC | FTQ is empty (used for drain check) | `ftq->isEmpty(tid)` |
| `deactivate_thread[tid]` | 1 | CPU → BAC | Deactivate thread: clear thread state, set `bacStatus[tid]=Idle`, flush FTQ. Maps to the empty `deactivateThread()` method ([bac.hh:182](file:///home/cp/gem5/src/cpu/o3/bac.hh#L182)). See Section 7.10 for hardware recommendation. | Combinational |

> **Note:** `ftq_is_full`, `ftq_is_locked`, `ftq_is_ready`, and `ftq_is_empty`
> are combinational status queries read by BAC in the same cycle. They are
> **not** registered through the time buffer.

---

### 3.6 Fetch → BAC: `bac_resteer` (Fetch-Initiated Redirect, Decoupled Mode)

`bacResteer()` ([fetch.cc:762-770](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L762-L770))
is a Fetch-stage method that initiates BAC/FTQ redirects. In gem5, it writes
the backward bus signals (`squash` and `nextPC`) directly. In hardware, this
must be formalized as a distinct point-to-point signal bundle between Fetch
and BAC, separate from the generic backward bus:

> **Top-level spec cross-reference:** The `bac_resteer` signal bundle is
> defined in the top-level spec at Section 3.3.22a (Fetch → BAC: `bac_resteer`).
> It is **not listed** in the top-level spec's `backward_control` signal
> bundle section (Section 3.2.1), which routes Fetch-initiated redirects
> through the generic `bc_fetch_squash` / `bc_fetch_next_pc` signals on the
> shared backward bus. This block spec defines `bac_resteer_*` as a
> **dedicated point-to-point signal bundle** (Section 3.6) to avoid the
> round-trip latency of the shared backward control bus. A hardware
> implementation should use the dedicated bundle; the top-level spec's
> Section 3.3.22a already documents this interface for top-level completeness.

> **Canonical mechanism:** For hardware implementations, `bac_resteer` is the
> **canonical** Fetch→BAC redirect mechanism. The `bc_fetch_squash` /
> `bc_fetch_next_pc` signals on the shared backward bus (Section 3.3.3) are
> **redundant** when `bac_resteer` is implemented — they carry the same
> logical information but with higher latency due to the shared bus
> arbitration and register stages. A hardware implementation should use
> `bac_resteer` exclusively for Fetch→BAC redirects and omit the Fetch
> backward bus wires to BAC. The `bc_fetch_squash` / `bc_fetch_next_pc`
> signals in Section 3.3.3 are retained for reference only.

| Signal | Width | Direction | Description | Timing |
|--------|-------|-----------|-------------|--------|
| `bac_resteer_req_valid` | 1 | Fetch → BAC | Resteer request: redirect BAC to a new PC. Maps to `toBAC->fetchInfo[tid].squash` ([fetch.cc:766](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L766)). Always set to `1` when `bacResteer()` is called. | Registered (0-cycle wire in gem5 via `timeBuffer->getWire(0)` at [fetch.cc:258](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L258); hardware: combinational or 1-cycle registered) |
| `bac_resteer_req_pc` | PCStateWidth | Fetch → BAC | New PC to redirect to. Maps to `toBAC->fetchInfo[tid].nextPC` ([fetch.cc:767](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L767)). Carries full PC state including microPC for variable-length ISAs. | Same as `bac_resteer_req_valid` |
| `bac_resteer_req_tid` | ThreadIdWidth | Fetch → BAC | Thread being resteered. Implicit from `fetchInfo[tid]` array index in gem5; explicit in hardware point-to-point bundle. | Same as `bac_resteer_req_valid` |
| `bac_resteer_req_invalidate_ftq` | 1 | Fetch → BAC | Invalidate the FTQ. Maps to `ftq->invalidate(tid)` ([fetch.cc:769](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L769)). **Always `1`** in current C++ code — `bacResteer()` unconditionally invalidates the FTQ. **Hardware recommendation: hardwire to `1`** and treat as a reserved bit for future partial-invalidation extensions. Given that `invalidate()` serves a distinct purpose from `squash()` (immediately blocking Fetch consumption before the FTQ is cleared by `resetState()`), hardwiring to `1` is safe for current use cases. **Note:** `ftq->invalidate()` is **not** equivalent to `ftq->squash()`. `invalidate()` sets `ftqStatus[tid] = Invalid` (prevents Fetch from consuming entries but does not clear them); `squash()` clears all entries and sets `ftqStatus[tid] = Valid`. In the `bacResteer()` flow, `invalidate()` is called first to immediately block Fetch consumption, then `clearStates()` calls `ftq->resetState()` which clears entries and restores `Valid` status. | Same as `bac_resteer_req_valid` |
| `bac_resteer_ack` | 1 | BAC → Fetch | Acknowledged (BAC has processed the redirect). Asserted in the cycle when BAC is in `Squashing` state (cycle N+1 after request). BAC transitions to `Running` on cycle N+2. Fetch may issue a new resteer on cycle N+2 or later. | Registered (1 cycle) |

> **Signal bundle total width:** `1 + PCStateWidth + ThreadIdWidth + 1 + 1` = `3 + PCStateWidth + ThreadIdWidth` bits per thread. For a 64-bit ISA with `ThreadIdWidth=3`: 70 bits.

> **Dead `block` field in `FetchComm`:** The `FetchComm` struct ([comm.hh:115-121](file:///home/cp/gem5/src/cpu/o3/comm.hh#L115-L121)) also contains a `bool block` field that is **never written** by any stage in the current C++ code. It is declared but unused — no code sets `toBAC->fetchInfo[tid].block`. A hardware implementation should omit this field.

**Protocol:** Fetch asserts `bac_resteer_req_valid` with the new PC. BAC
processes it on the next cycle by calling `squashBpuHistories(tid)` +
`squash(new_pc, tid)` (see Section 2.7.2, 2.7.3). If
`bac_resteer_req_invalidate_ftq` is set, BAC also calls `ftq->invalidate(tid)`
(which marks the FTQ as `Invalid`, preventing Fetch consumption). The FTQ
entries are subsequently cleared by `clearStates()` → `ftq->resetState()`
when the `bacResteer()` flow completes. Note that `ftq->squash(tid)` (called
within BAC's `squash()` method) clears entries and sets `Valid`, while
`ftq->invalidate(tid)` only sets `Invalid` without clearing — these are
different operations (see the `bac_resteer_req_invalidate_ftq` signal
description above).
BAC asserts `bac_resteer_ack` when the squash is complete (after the one-cycle
`Squashing` → `Running` transition). The ack is asserted when BAC transitions
from `Squashing` to `Running`, not on a fixed cycle count — if bulk squash
or other recovery operations extend the `Squashing` state beyond one cycle,
the ack is correspondingly delayed.

**Stale-target window:** Because `bacResteer()` writes the backward bus
(`toBAC->fetchInfo[tid].squash`) which BAC reads on the **next** cycle via
the time buffer wire, there is a one-cycle window where BAC may still be in
`Running` state and generate fetch targets based on the pre-redirect PC.
In the C++ code, `checkSignalsAndUpdate()` is called **before**
`generateFetchTargets()` within `tick()` ([bac.cc:516-521](file:///home/cp/gem5/src/cpu/o3/bac.cc#L516-L521)),
so if the squash signal is visible this cycle, BAC transitions to `Squashing`
and `generateFetchTargets()` is skipped. The stale-target window therefore
occurs only in the cycle between Fetch's `bacResteer()` call and BAC's
observation of the squash signal (i.e., the time buffer propagation delay).
In a hardware implementation with a dedicated point-to-point `bac_resteer`
signal (bypassing the time buffer), this window can be eliminated by making
`bac_resteer_req_valid` a combinational signal that immediately gates
`generateFetchTargets()`:

```
if (bac_resteer_req_valid):
    skip generateFetchTargets() this cycle
    process squash on next cycle
```

This ensures BAC never generates fetch targets from a stale PC after a
resteer request. The `bac_resteer_ack` timing remains unchanged (asserted
one cycle after the resteer request, when the `Squashing` → `Running`
transition completes).

**Ack protocol — Fetch must wait for acknowledgment:** Fetch **must not**
issue a new `bac_resteer_req_valid` request until the previous request's
`bac_resteer_ack` has been received. This prevents request collision and
ensures BAC processes redirects in order. The ack is asserted exactly one
cycle after the resteer request (the `Squashing` → `Running` transition
completes in one cycle). After receiving the ack, Fetch may issue a new
resteer request on the next cycle. The protocol is therefore:
```
Cycle N:   Fetch asserts bac_resteer_req_valid
Cycle N+1: BAC processes squash (Squashing state), asserts bac_resteer_ack
Cycle N+2: BAC in Running state, Fetch may issue new resteer if needed
```

**Use cases:**
1. **PC out of fetch target range:** Fetch detects that `this_pc` is not
   within `curFT` range ([fetch.cc:1105](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1105)).
2. **FTQ mispredict detected:** Fetch detects a mispredict during pre-decode
   ([fetch.cc:1380](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1380)).
3. **FTQ invalidity:** FTQ becomes invalid (e.g., after a squash resets it).

> **Note:** The `bac_resteer` signals are logically distinct from
> `bc_fetch_squash` on the backward bus. In gem5, `bacResteer()` writes
> `toBAC->fetchInfo[tid].squash = true` which is the same wire BAC reads as
> `fromFetch`. A hardware implementation should use a **dedicated**
> point-to-point signal bundle to avoid the round-trip latency of the shared
> backward control bus.

### 3.7 Fetch ↔ BAC: `updatePC` Combinational Interface

`updatePC()` ([bac.cc:903-971](file:///home/cp/gem5/src/cpu/o3/bac.cc#L903-L971))
is a **same-cycle combinational interface** within the Fetch stage boundary.
Fetch calls this for each pre-decoded instruction to advance the PC and
obtain branch predictions. It is **not** a registered inter-stage signal —
it is internal Fetch-stage logic that happens to reside in the BAC module
for code organization reasons (see Section 7.2).

**Request signals (Fetch → BAC):**

| Signal | Width | Direction | Description | Timing |
|--------|-------|-----------|-------------|--------|
| `updatepc_req_valid` | 1 | Fetch → BAC | Request PC update for current instruction | Combinational (same cycle) |
| `updatepc_inst_pc` | AddrWidth | Fetch → BAC | Current instruction PC | Combinational |
| `updatepc_inst_is_control` | 1 | Fetch → BAC | Instruction is a control flow instruction (`inst->isControl()`) | Combinational |
| `updatepc_inst_is_microop` | 1 | Fetch → BAC | Instruction is a microop | Combinational |
| `updatepc_inst_is_last_microop` | 1 | Fetch → BAC | Microop is the last in its macroop | Combinational |
| `updatepc_inst_seqnum` | SeqNumWidth | Fetch → BAC | Instruction sequence number | Combinational |
| `updatepc_inst_branch_type` | BranchTypeWidth | Fetch → BAC | Branch type from pre-decode (valid when `is_control=1`) | Combinational |
| `updatepc_inst_static_inst` | StaticInstWidth | Fetch → BAC | Static instruction descriptor (branch type, call/return flags, size). **OMIT IN HARDWARE** — the decomposed signals `updatepc_inst_branch_type`, `updatepc_inst_is_control`, `updatepc_inst_is_microop`, `updatepc_inst_is_last_microop`, and `updatepc_inst_size` together carry the same information. The C++ code passes the full `StaticInstPtr` which is used for `isControl()`, `isMicroop()`, `isLastMicroop()`, `advancePC()`, and branch type determination. Hardware implementations must use the decomposed flags instead; the monolithic `StaticInstPtr` cannot be represented in hardware. | Combinational |
| `updatepc_inst_size` | InstSizeWidth | Fetch → BAC | Instruction size in bytes (for `advancePC`) | Combinational |
| `updatepc_fetch_pc` | PCStateWidth | Fetch ↔ BAC | Current fetch PC (in); updated next PC (out) | Combinational (in/out) |
| `updatepc_ft_ptr` | FTQEntryPtrWidth | Fetch → BAC | Current fetch target pointer (decoupled mode). `0` = no active FT (coupled mode). | Combinational |

**Response signals (BAC → Fetch):**

| Signal | Width | Direction | Description | Timing |
|--------|-------|-----------|-------------|--------|
| `updatepc_pred_taken` | 1 | BAC → Fetch | Branch predicted taken | Combinational (same cycle) |
| `updatepc_next_pc` | PCStateWidth | BAC → Fetch | Updated fetch PC (same as `updatepc_fetch_pc` output) | Combinational |
| `updatepc_pred_target` | PCStateWidth | BAC → Fetch | Predicted branch target (valid when `pred_taken=1`) | Combinational |
| `updatepc_ft_consumed` | 1 | BAC → Fetch | Current fetch target has been consumed (exit inst reached or FTQ invalid). Fetch should dequeue next FT. Decoupled mode only. | Combinational |

> **Note on `updatepc_pred_target` vs. `updatepc_next_pc`:** In the non-branch
> case, both signals carry the same value (the next sequential PC). In the
> branch case, `updatepc_next_pc` carries the next PC for Fetch's PC
> advancement (target if taken, fallthrough if not), while
> `updatepc_pred_target` always carries the branch target regardless of
> taken/not-taken. Fetch should use `updatepc_next_pc` for PC advancement and
> `updatepc_pred_target` only for branch target storage (e.g.,
> `inst->setPredTarg()`). In the C++ code, both are set to `fetch_pc` after
> the prediction updates it ([bac.cc:934](file:///home/cp/gem5/src/cpu/o3/bac.cc#L934)),
> but the semantic distinction is important for hardware implementations
> where the two values may diverge (e.g., if the prediction response is
> registered and the target is available one cycle later than the direction).

> **Interface width:** The request bundle totals approximately
> `1 + AddrWidth + 5 + SeqNumWidth + BranchTypeWidth + StaticInstWidth + InstSizeWidth + PCStateWidth + FTQEntryPtrWidth`
> bits. For a 64-bit ISA: ~200 bits. The response bundle totals
> `1 + 2 × PCStateWidth + 1` bits ≈ 130 bits. These are wide combinational
> buses internal to the Fetch stage — not inter-stage signals.

> **Coupled vs. decoupled mode differences:**
> - **Coupled mode:** `updatepc_ft_ptr` is always `0`. BAC performs a live
>   BPU prediction via `bpu->predict()` when `is_control=1`. The BPU
>   prediction interface signals (Section 3.4.1) are driven combinationally
>   within this interface. `updatepc_ft_consumed` is always `0`.
> - **Decoupled mode:** `updatepc_ft_ptr` carries the current FTQ entry
>   pointer. BAC reads the FTQ entry's prediction metadata and reconciles
>   it with the pre-decoded instruction via `updatePreDecode()`. The BPU
>   operations within `updatePreDecode()` are **registered** (non-critical;
>   see Section 2.5 timing table). `updatepc_ft_consumed` is asserted when
>   the current FT's exit instruction is reached.

> **Timing classification:** See Section 2.6 for the combinational timing
> budget. In coupled mode, the BPU prediction is on the critical path
> (405–600 ps). In decoupled mode, only lightweight FTQ metadata reads and
> comparisons are combinational (35–70 ps); all BPU operations are registered.

---

## 4. State Machines

### 4.1 BAC Thread Status FSM

The per-thread state machine governs BAC's fetch target generation behavior.

```
                    +-------+
          +-------->| Idle  |<---------+
          |         +-------+          |
          |            |               |
          |   ftq->isReady()           | drain stall or
          |            |               | !ftq->isReady()
          |            v               |
     +===========+  +---------+   +---------+
     | Blocked * |-->| Running |-->|Squashing|
     +===========+  +---------+   +---------+
          ^         ^  |  |  ^         |
          |         |  |  |  |         |
          |  stall  |  |  |  |  squash |
          +---------+  |  |  +---------+
                       |  |
            ftq full   |  |  ftq not full
                       v  |
                  +----------+
                  | FTQFull  |
                  +----------+

                       +-----+
          +----------->|FTQLocked|
          |            +-----+
          |               |
     ftq->isLocked()  ftq->!isLocked()
          |               |
          +--- Running <---+

  * (any state) --[squash signal]--> Squashing

  * Blocked is UNREACHABLE in current C++ (stalls[].fetch/bpu never set)
    See Section 7.8. Retained for HW implementations that add back-pressure.
```

**Transition table:**

| From | To | Condition | Priority |
|------|----|-----------|----------|
| `*` (any) | `Squashing` | Commit/Decode/Fetch squash signal received | 1 (highest) |
| `*` (any) | `Idle` | Drain stall (`stalls[tid].drain`) | 2 |
| `*` (any) | `Blocked` | Fetch or BPU stall (`checkStall(tid)`) | 3 |
| `Running` | `FTQLocked` | `ftq->isLocked(tid)` | 4 |
| `FTQLocked` | `Running` | `!ftq->isLocked(tid)` | 5 |
| `FTQFull` | `Running` | `!ftq->isFull(tid)` | 6 |
| `Squashing` | `Running` | (automatic, next cycle after squash) | 7 |
| `*` (any) | `FTQFull` | `ftq->isFull(tid)` (checked last among status-setting conditions) | 8 |
| `Idle` / `Blocked` | `Running` | `ftq->isReady(tid)` | 9 |

> **Note on priority count vs. FSM transition count:** The 13-priority chain
> in `checkSignalsAndUpdate()` (Section 2.2) maps to 9 distinct FSM transitions
> in this table because some priorities are sub-conditions of the same transition.
> For example, priorities 8 (FTQ locked while Running) and 9 (FTQ unlocked while
> FTQLocked) both govern the Running ↔ FTQLocked transition. Similarly,
> priorities 7 (FTQ not ready, not Idle) and 13 (FTQ ready, was Idle/Blocked)
> govern transitions into and out of Idle. The priority chain provides the
> complete evaluation order; the FSM transition table provides the state-machine
> view.

> **Note:** The `Squashing` state is a one-cycle transient. After the squash
> completes (FTQ flushed, `bacPC` redirected), BAC automatically transitions
> to `Running` on the next cycle. This ensures the new PC is used for the
> first fetch target after redirect.

> **Hardware note — `bacStatus[tid]` write arbitration:** In the C++ code,
> `bacStatus[tid]` is written in multiple places within a single cycle:
> `checkSignalsAndUpdate()` (priorities 1–13), `generateFetchTargets()`
> (FTQ full detection), and `squash()` (sets `Squashing`). The sequential
> if/else-if chain in C++ naturally resolves to a priority-based last-write-wins
> semantics. In hardware, `bacStatus[tid]` must be implemented as a registered
> state with a **priority encoder** on the write side: the highest-priority
> status assignment wins. The priority order matches Section 2.2's table:
> squash signals (priorities 1–4) > drain (priority 5) > stall (priority 6) >
> FTQ status checks (priorities 7–12) > restart (priority 13). The
> `generateFetchTargets()` FTQ-full write has lower priority than any squash
> signal (since `checkSignalsAndUpdate()` runs before `generateFetchTargets()`
> in `tick()`). A hardware implementation should use a multiplexer with
> priority-encoded select to compute the next-cycle `bacStatus[tid]` value,
> latched at the end-of-cycle clock edge.
>
> **Gate count estimate:** A 13-input priority encoder for a 3-bit status
> register (6 states) is approximately 30–50 gates with ~2 levels of logic.
> This is negligible compared to the BTB scan comparator array (~1,600 gates)
> and does not affect timing closure.

**Complete state transition diagram:**

```
                              squash signal
                    +-----------------------------------+
                    |                                   |
                    v                                   |
              +-----------+  ftq->isReady()   +-----------+
     +------->|   Idle    |------------------>|  Running  |
     |        +-----------+                   +-----------+
     |          |       ^                       |  ^  |  ^
     |          |       |                       |  |  |  |
     |          |       +---- ftq->isReady() ---+  |  |  |
     |          |              (Idle/Blocked->Running) |  |  |
     |          |                                  |  |  |
     |   !ftq->isReady()                    ftq full  |  |  ftq not full
     |          |                             (Running->FTQFull)
     |          |                                  v  |  |
     |          |                           +----------+  |
     |          |                           | FTQFull  |--+
     |          |                           +----------+
     |          |
     |          |  checkStall(tid)
     |          v
     |     +==========+
     |     | Blocked *|---- ftq->isReady() ----> Running
     |     +==========+
     |          ^
     |          |  checkStall(tid)
     |          +----------- Running
     |
     +--- drain stall (from any state)
     
     Running --[ftq->isLocked()]--> FTQLocked
     FTQLocked --[!ftq->isLocked()]--> Running
     
     Any state --[squash signal]--> Squashing --[next cycle]--> Running
```

**FTQLocked timing diagram:**

```
Cycle:        N       N+1     N+2     N+3     N+4     N+5
             ┌───────┬───────┬───────┬───────┬───────┬───────┐
BAC Status:  │Running │Running │FTQLck │FTQLck │FTQLck │Running│
             └───────┴───────┴───────┴───────┴───────┴───────┘
                     ↑               ↑               ↑
                     │               │               │
Fetch pre-decode:    │   type        │   last        │
                     │   mismatch    │   uOp done    │
                     │   detected    │               │
                     │               │               │
FTQ:            [entries...] [LOCKED] [LOCKED] [LOCKED] [reset]
                             ↑                       ↑
                             │                       │
BAC actions:         squashBpuHistories()     bacResteer() called
                     ftq->lock(tid)           clearStates(tid)
                     (by updatePreDecode)     ftq->resetState(tid)
                                               → unlocks FTQ
                                             
Fetch actions:                          completes complex  calls
                                        instruction         bacResteer()

Cycle N:   BAC is Running, generating fetch targets
Cycle N+1: Fetch pre-decodes branch with type mismatch (or multi-branch uOp)
           → updatePreDecode() calls squashBpuHistories() + ftq->lock(tid)
           → BAC detects ftq->isLocked() in checkSignalsAndUpdate()
           → transitions to FTQLocked
Cycle N+2 to N+4: BAC halts in FTQLocked. Fetch continues processing
           the complex instruction's remaining uOps.
Cycle N+5: Fetch completes the complex instruction, calls bacResteer()
           → clearStates(tid) resets FTQ (unlocks), sets status=Running
           → BAC resumes fetch target generation from committed PC
```

> **Minimum FTQLocked recovery latency:** The FTQLocked sequence requires a
> minimum of **3 cycles** from lock detection to BAC resuming fetch target
> generation:
> 1. Cycle N+1: `updatePreDecode()` detects mismatch → `squashBpuHistories()` +
>    `ftq->lock(tid)`.
> 2. Cycle N+2: BAC detects `ftq->isLocked()` in `checkSignalsAndUpdate()` →
>    transitions to `FTQLocked`. BAC halts.
> 3. Cycle N+K: Fetch completes the complex instruction, calls `bacResteer()` →
>    `clearStates(tid)` resets FTQ (unlocks), sets `bacStatus = Running`.
>
> The value of K depends on the complexity of the instruction (number of
> remaining microops). For a single-remaining-uOp instruction, K = 3
> (minimum). For multi-uOp instructions (e.g., x86 string operations), K
> may be 5 or more. During the FTQLocked period, the `predict()` call in
> the multi-branch path can be registered and pipelined since the FTQ is
> locked and BAC is halted — the prediction latency is fully hidden.

### 4.2 BAC Stage Activity FSM

```
    +----------+       +----------+
    | Inactive |------>|  Active  |
    +----------+       +----------+
         ^                  |
         |   no thread      |  any thread
         |   Running or     |  Running or
         |   Squashing      |  Squashing
         +------------------+
```

The global stage status is updated by `updateBACStatus()` at the end of each
cycle. It iterates over active threads; if any thread is `Running` or
`Squashing`, the stage is `Active`. Otherwise, it is `Inactive`.

> **Power management note:** When the global stage status is `Inactive`,
> BAC's combinational logic (BTB scan, prediction, FTQ write) is idle.
> Hardware implementations may clock-gate the BAC pipeline in this state
> to reduce dynamic power. The `Inactive` → `Active` transition is triggered
> by any backward bus signal (commit squash, decode squash, or stall
> release) that sets a thread to `Running` or `Squashing`. The wake-up
> latency is 1 cycle (the signal is sampled at the next cycle boundary).

---

## 5. Timing

### 5.1 BAC Pipeline Stage Diagram

The following diagram shows the sub-operations within a single BAC cycle
(decoupled mode) and their critical path relationships:

```
┌─────────────────────────────────────────────────────────────────────┐
│                        BAC Cycle (1 clock)                          │
│                                                                     │
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────┐           │
│  │  Phase 1:    │──▶│  Phase 2:    │──▶│  Phase 3:    │           │
│  │  Signal      │   │  BTB Scan +  │   │  FTQ Write   │           │
│  │  Check       │   │  Predict     │   │  + PC Update │           │
│  └──────────────┘   └──────────────┘   └──────────────┘           │
│       Comb              Comb               Reg                      │
│                                                                     │
│  Phase 1 (combinational):                                           │
│    checkSignalsAndUpdate() — evaluate squash/stall signals          │
│    Priority-ordered if/else-if chain                                │
│                                                                     │
│  Phase 2 (combinational, CRITICAL PATH):                            │
│    generateFetchTargets() inner loop:                               │
│    ┌─────────────────────────────────────────────────────────┐      │
│    │ BTB Tag Compare → BTB Data Read → RAS R/W → Dir Pred  │      │
│    │ → Target Mux                                           │      │
│    └─────────────────────────────────────────────────────────┘      │
│    (requiresBTBHit=true: serial dependency)                         │
│    (requiresBTBHit=false: RAS + Dir Pred parallel)                  │
│                                                                     │
│  Phase 3 (registered end-of-cycle):                                 │
│    ftq->insert() — write to FTQ SRAM (registered)                   │
│    bacPC[tid] update — latch next PC                                │
│    bacStatus[tid] update — latch new thread status                  │
└─────────────────────────────────────────────────────────────────────┘
```

**Pipeline register boundaries:** Phase 3 writes are latched at the
end-of-cycle clock edge. FTQ entries and `bacPC` are visible to
downstream stages (Fetch via FTQ, BAC itself for next cycle) on the
next cycle.

### 5.2 Per-Cycle Behavior

| Cycle | Action | Notes |
|-------|--------|-------|
| N | BAC reads backward bus signals (`fromCommit`, `fromDecode`, `fromFetch`) | Latency = `commitToFetchDelay`, `decodeToFetchDelay`, `fetchToBacDelay` cycles respectively |
| N | BAC evaluates squash/stall conditions (combinational) | Priority-ordered checks in `checkSignalsAndUpdate()` |
| N | If `Running`: BTB lookup + direction prediction for current PC (combinational) | Critical path: BTB RAM access + direction predictor lookup |
| N | If branch found: create fetch target with prediction result | `curFT->finalize()` |
| N | Insert fetch target into FTQ (registered write) | FTQ entry visible to Fetch on cycle N+1 |
| N | Update `bacPC[tid]` for next cycle | Either branch target or fallthrough |

### 5.3 Prediction Latency

| Mode | Latency | Critical Path |
|------|---------|---------------|
| **Decoupled** | BTB lookup + direction prediction must complete within **1 cycle** | BTB tag compare + RAM read + direction predictor read + target mux. FTQ absorbs latency by buffering multiple fetch targets. |
| **Coupled** | BPU lookup must complete within Fetch's combinational boundary | Same as decoupled, but without FTQ buffering. If BPU cannot close timing, register the prediction and add 1 cycle of fetch latency. |

> **FTQ as latency absorber:** In decoupled mode, the FTQ decouples BAC from
> Fetch. BAC can generate multiple fetch targets ahead of Fetch consumption.
> This means the BPU lookup latency does not directly impact Fetch bandwidth
> as long as the FTQ does not underflow. The FTQ depth must be sized to
> absorb BPU pipeline latency: `FTQ_depth >= BPU_latency × maxFTPerCycle`.
>
> **Numerical example:** For a 2-cycle BPU pipeline latency (e.g., pipelined
> BTB+RAS from mitigation strategy 2) with `maxFTPerCycle = 1`:
> `FTQ_depth >= 2 × 1 = 2` entries minimum. However, this leaves no margin
> for Fetch consumption stalls (e.g., I-cache miss). A practical minimum is
> `FTQ_depth >= BPU_latency × maxFTPerCycle + Fetch_consumption_latency`.
> For a typical configuration: BPU latency = 2 cycles, `maxFTPerCycle = 1`,
> Fetch consumption latency = 4 cycles (I-cache miss penalty before FTQ
> drain): `FTQ_depth >= 2 + 4 = 6` entries. Typical implementations use
> 16–32 entries to provide ample margin for I-cache misses and branch density
> variations.

**Critical path timing budget (decoupled mode, `requiresBTBHit=true`):**

| Stage | Operation | Typical Budget (ps) | Notes |
|-------|-----------|---------------------|-------|
| 1 | BTB tag compare (N ways × tag width) | 150–250 | N-way associative CAM match. For N=8, AddrWidth=64: 8 × 64-bit comparators |
| 2 | BTB data RAM read (compact descriptor) + priority encoder | 150–250 | 1-cycle SRAM read: branch type + call/return/uncond flags + inst size. Includes priority encoder (~50–100 ps) that selects the first BTB hit from the N-way parallel CAM output. The priority encoder is a one-hot-to-binary converter with N inputs; its latency scales logarithmically with N. |
| 3 | RAS read/write | 80–120 | Stack SRAM: push (call) or pop (return). Single-port SRAM with top-of-stack pointer |
| 4 | Direction predictor lookup | 100–150 | PHT or TAGE tag compare + counter read. May be concurrent with RAS when `requiresBTBHit=false` |
| 5 | Target mux | 30–50 | Select between BTB target, RAS target, fallthrough PC |
| — | **Total (requiresBTBHit=true)** | **460–720** | Serial: stages 1→2→3→4→5 |
| — | **Total (requiresBTBHit=false)** | **380–550** | Parallel: stage 1+2 concurrent with 3+4, then 5 |

> **Timing budget assumptions:** These budgets assume a 2–3 GHz target
> frequency (333–500 ps cycle time) with typical 28nm/16nm CMOS. The
> `requiresBTBHit=true` path is the worst case and may not close timing at
> 3 GHz for large BTBs. The pipelined BTB scan fallback (Section 2.3) or
> the `requiresBTBHit=false` mode (with pre-decode providing branch type)
> should be used when the serial path exceeds the cycle time budget.
>
> **BTB SRAM access time constraint:** The timing budgets above assume
> single-cycle SRAM access for the BTB and RAS (tag compare + data read
> completing within the ~300 ps budget for Stage 1+2). For BTBs with more
> than ~2K entries, SRAM access time may exceed 300 ps at 28nm/16nm,
> requiring either a 2-cycle pipelined BTB access (mitigation strategy 2
> above) or a reduction in BTB size. Hardware designers must verify SRAM
> access timing for their chosen BTB configuration; if single-cycle access
> cannot be met, the two-cycle pipelined BTB+RAS approach must be used.

> **Critical path mitigation for `requiresBTBHit=true` mode — MANDATORY DEFAULT:**
> The serial dependency BTB tag compare → BTB data read → RAS read/write → direction
> predictor read → target mux is the longest combinational path in BAC.
> Three mitigation strategies are available. **For implementations targeting
> ≥2 GHz, the two-cycle pipelined BTB+RAS (strategy 2) is the mandatory
> default**, with parallel RAS access (strategy 1) as an optional optimization
> for fixed-length ISAs where the area cost is acceptable:
>
> 1. **Parallel RAS access (recommended):** Speculatively access the RAS
>    for **every** candidate PC in parallel with the BTB lookup (Phase 1).
>    When the BTB hit resolves, select the correct RAS result via a mux.
>    For returns, the RAS top-of-stack is always read regardless of BTB
>    hit — the BTB hit only gates whether the RAS output is used. For calls,
>    the push can be speculatively performed and reverted if the BTB miss
>    indicates no call. This reduces the critical path to:
>    `max(BTB tag compare + BTB data read, RAS read) + direction predictor
>    read + target mux`, saving one RAS access latency from the serial
>    chain. The cost is N additional RAS read ports (one per candidate PC),
>    which is feasible for fixed-length ISAs (N=8) but may be prohibitive
>    for variable-length ISAs (N=32–64).
>    **Area cost estimate:** A 16-entry RAS with 64-bit entries requires
>    ~1 KB single-ported SRAM. Adding N read ports via SRAM replication
>    costs approximately `N × 1 KB` for N independent RAS copies (each
>    copy is read concurrently for one candidate PC, with writes broadcast
>    to all copies). For N=8 (fixed-length ISA): ~8 KB additional SRAM.
>    For N=32 (variable-length ISA): ~32 KB — likely prohibitive.
>    An alternative is a multi-port SRAM wrapper (e.g., 8R1W using
>    8 single-ported banks with interleaving), which reduces the area
>    overhead to ~2–3× the single-ported RAS (~2–3 KB for N=8) at the
>    cost of potential bank conflicts. The area overhead should be weighed
>    against the timing benefit of eliminating the serial RAS access from
>    the critical path.
>
> 2. **Two-cycle pipelined BTB+RAS:** Split Phase 2 across two cycles:
>    Cycle 1: BTB tag compare + data read (determine branch type);
>    Cycle 2: RAS access + direction prediction + target mux. The FTQ
>    absorbs the one-cycle BPU pipeline latency. Minimum FTQ depth must
>    be `FTQ_depth >= 2 × maxFTPerCycle`. This is the simplest
>    implementation but adds one cycle of BPU prediction latency.
>
> 3. **`requiresBTBHit=false` mode:** Use pre-decode to provide branch
>    type, enabling single-phase RAS + direction predictor access. This
>    eliminates the serial dependency entirely but requires pre-decode
>    results to be available before prediction, which may not be feasible
>    in a decoupled frontend where BAC runs ahead of Fetch.

**Cycle-accurate BAC→FTQ enqueue timing (decoupled mode):**

```
Cycle N:   BAC reads backward bus signals (fromCommit, fromDecode, fromFetch)
           BAC evaluates checkSignalsAndUpdate() — combinational
           BAC executes generateFetchTargets() — BTB scan + predict — combinational
           BAC writes FTQ entry via bac_to_ftq — registered write (latched at end of cycle N)
           BAC updates bacPC[tid] — registered (latched at end of cycle N)

Cycle N+1: FTQ entry visible to Fetch (registered output from bac_to_ftq pipeline register)
           Fetch reads FTQ head entry — combinational read
           Fetch uses start_pc for I-cache access — begins in cycle N+1
           BAC processes next bacPC[tid] (from latch at end of cycle N)
```

> **Enqueue-to-consumption latency:** 2 cycles from BAC's combinational
> prediction result to Fetch's I-cache access (1 cycle for `bac_to_ftq`
> pipeline register + 1 cycle for FTQ head read). This is the minimum
> decoupled-mode frontend latency.

> **Two-phase RAS access timing (`requiresBTBHit=true`):** When
> `requiresBTBHit=true`, the total critical path is: BTB tag compare +
> BTB data read + RAS read/write + direction predictor read + target mux.
> When `requiresBTBHit=false`, the RAS can be accessed concurrently with
> the direction predictor since branch type is known from pre-decode.
> The two-phase RAS access protocol is described in detail in
> Section 3.4.1; this section provides the timing decomposition only.

**Critical path at a glance — summary by mode:**

| Mode | Path | Worst-Case Latency (ps) | Key Bottleneck | Mitigation |
|------|------|-------------------------|----------------|------------|
| Decoupled, `requiresBTBHit=true` | BTB tag → BTB data → RAS → Dir Pred → Target Mux | 460–720 | Serial BTB→RAS dependency | Parallel RAS access (§5.2 strategy 1) or pipelined BTB+RAS (§5.2 strategy 2) |
| Decoupled, `requiresBTBHit=false` | BTB tag+data ∥ RAS+Dir Pred → Target Mux | 380–550 | BTB CAM + data read | Banked BTB for variable-length ISAs (§2.3) |
| Coupled, branch (`updatePC`) | `isControl` → BPU predict → `setPredTarg` → FTQ exit check | 405–600 | BPU prediction on Fetch critical path | Register BPU prediction (1-cycle stall per branch) or use decoupled mode |
| Coupled, non-branch (`updatePC`) | `isControl` → `advancePC` → `setPredTarg` | 25–50 | Trivial | None needed |
| Decoupled, `updatePC` (non-critical) | `isControl` → FTQ metadata read → `setPredTarg` → FTQ exit check | 35–70 | FTQ metadata comparison | None needed |

**End-to-end BAC cycle critical path (decoupled mode):**

The full BAC cycle comprises three phases (see Section 5.1). The
end-to-end critical path from clock edge to clock edge is:

| Phase | Operation | Budget (ps) | Notes |
|-------|-----------|-------------|-------|
| Phase 1 | `checkSignalsAndUpdate()` — 13-priority if/else-if chain | 50–100 | Comparisons on SeqNumWidth + PCStateWidth fields; ~2 levels of logic |
| Phase 2 | `generateFetchTargets()` — BTB scan + predict (worst case: `requiresBTBHit=true`) | 460–720 | See decomposition above; this is the dominant critical path |
| Phase 3 | FTQ SRAM write + `bacPC` latch + `bacStatus` latch | 80–150 | Registered write; SRAM setup + hold time + clock-to-Q |
| — | **Total end-to-end (decoupled, `requiresBTBHit=true`)** | **590–970** | Phases 1→2→3 (serial within one clock period) |
| — | **Total end-to-end (decoupled, `requiresBTBHit=false`)** | **510–800** | Phase 2 reduced to 380–550 ps |

> **Timing closure assessment:** At 2 GHz (500 ps cycle time), even the
> `requiresBTBHit=false` path (510–800 ps) may not close timing without
> mitigation. At 1.5 GHz (667 ps), the `requiresBTBHit=false` path is
> marginal and the `requiresBTBHit=true` path requires the two-cycle
> pipelined BTB+RAS (Section 5.3 mitigation strategy 2). For
> implementations targeting ≥2 GHz, the two-cycle pipelined BTB+RAS is
> **mandatory** — it splits Phase 2 across two cycles, reducing the
> per-cycle critical path to approximately Phase 1 + half-Phase-2 + Phase 3
> ≈ 50–100 + 230–360 + 80–150 = 360–610 ps, which closes at 2 GHz with
> the `requiresBTBHit=true` configuration.

> **Cross-reference:** The coupled-mode `updatePC()` timing budget
> (405–600 ps for the branch path) is documented in detail in Section 2.6,
> including the per-stage decomposition. The decoupled-mode `updatePC()`
> timing (35–70 ps) is also detailed there. The coupled-mode branch path
> is a key timing concern because it places the BPU prediction directly on
> Fetch's combinational critical path — this is a primary motivation for
> the decoupled frontend architecture.

> **⚠ Coupled-mode timing warning:** In coupled mode, the BPU prediction
> (`bpu->predict()`) is on Fetch's combinational critical path with a
> total latency of 405–600 ps (Section 2.6). This **may not close timing
> at ≥2 GHz** (500 ps cycle time). If the coupled-mode frontend is used at
> high frequencies, the BPU prediction must be registered (adding 1 cycle
> of fetch latency per branch) or the decoupled frontend must be used
> instead. The decoupled frontend eliminates this concern by moving BPU
> prediction off Fetch's critical path entirely (decoupled-mode `updatePC()`
> is only 35–70 ps combinational).

### 5.4 Squash Redirect Latency

| Source | Detection Latency | BAC Response Latency | Total Redirect Latency |
|--------|-------------------|----------------------|------------------------|
| **Commit squash** | 1 cycle (IEW→Commit forward bus) + `commitToFetchDelay` cycles backward bus | 1 cycle (`Squashing` → `Running` transition) | `1 + commitToFetchDelay + 1` cycles (gem5). With combinational backward bus (this spec's recommendation): `2` cycles. |
| **Commit squash (background drain)** | Same as above | N cycles (`Squashing` persists until FTQ drain completes) | `1 + commitToFetchDelay + N` cycles, where N depends on FTQ depth and drain bandwidth. The `Squashing` state in Section 2.7.1 may last multiple cycles if background drain is used for bulk FTQ invalidation rather than single-cycle squash. |
| **Decode squash** | `decodeToFetchDelay` cycles backward bus | 1 cycle | `decodeToFetchDelay + 1` cycles (gem5). With combinational backward bus: `1` cycle. |
| **Fetch squash** | `fetchToBacDelay` cycles backward bus | 1 cycle | `fetchToBacDelay + 1` cycles (gem5). With combinational backward bus: `1` cycle. |

> **Recommended for hardware:** Use combinational (same-cycle) backward squash
> signals per Section 4 of the parent spec. This reduces Commit→BAC redirect
> latency to 2 cycles (1 for IEW→Commit forward register + 1 for
> `Squashing`→`Running` transition). Optionally bypass the IEW→Commit forward
> register for a direct IEW→BAC path, reducing to 1 cycle.

### 5.5 BPU History Squash Ordering

`squashBpuHistories()` iterates the FTQ **from tail to head** (youngest to
oldest). This ordering is critical: the BPU's speculative history is a
stack-like structure where younger entries must be popped before older ones.
Reversing the order would corrupt the BPU state.

### 5.6 Speculative History Update Timing

When `speculativeHistUpdate=true`, the BPU updates its internal direction
history (global and local path histories) speculatively at prediction time
via `cPred->updateHistories()`. This speculative update occurs in the same
cycle as the prediction, within the critical path. On squash, the speculative
update is reverted via `cPred->squash()`. When `speculativeHistUpdate=false`,
history updates are deferred to commit time, eliminating the need for squash
recovery of history state but potentially reducing prediction accuracy.

When `takenOnlyHistory=true`, the global history register is updated only
for taken branches (using a 2-bit saturating counter per branch), rather
than recording the direction of every branch. This is the mode used by
modern server CPUs and is required for the decoupled frontend's
`branchPlaceholder()` mechanism to work correctly (not-taken placeholders
do not modify the global history). **[New Scheme]** In the new scheme,
`branchPlaceholder()` is eliminated — `predict()` is called directly for
BTB-miss branches, and the `takenOnlyHistory` mode ensures that not-taken
predictions from BTB-miss branches do not corrupt the global history
register. The `takenOnlyHistory` requirement remains relevant even without
`branchPlaceholder()`.

---

## 6. Design Parameters

| Parameter | Description | Default/Typical | gem5 Source |
|-----------|-------------|-----------------|-------------|
| `decoupledFrontEnd` | Enable decoupled frontend mode (BAC active as separate stage) | `false` (configurable) | `params.decoupledFrontEnd` |
| `fetchToBacDelay` | Pipeline delay from Fetch to BAC backward bus wire | 1 | `params.fetchToBacDelay` |
| `decodeToFetchDelay` | Pipeline delay from Decode to BAC backward bus wire (same as Decode→Fetch) | 2 | `params.decodeToFetchDelay` |
| `commitToFetchDelay` | Pipeline delay from Commit to BAC backward bus wire (same as Commit→Fetch) | 3–5 | `params.commitToFetchDelay` |
| `bacToFetchDelay` | Pipeline delay from BAC to Fetch (unused — `toFetch` wire is dead code; see Section 7.1) | N/A | `params.bacToFetchDelay` |
| `cacheBlkSize` | Cache block size in bytes. Used for address alignment checks. | 64 | `cpu->cacheLineSize()` |
| `fetchTargetWidth` | Maximum width of a fetch target in bytes. Determines BTB scan bandwidth per cycle (`fetchTargetWidth / minInstSize` addresses scanned). | 32–64 | `params.fetchTargetWidth` |
| `minInstSize` | Minimum instruction size in bytes. Determines BTB search granularity. For x86: 1. For fixed-size ISAs (ARM, RISC-V): 4. | ISA-dependent | `params.minInstSize` |
| `maxFTPerCycle` | Maximum fetch targets created and inserted into FTQ per cycle. | 1–4 (default: 4, `BaseO3CPU.py:maxFTPerCycle`) | `params.maxFTPerCycle` |
| `maxTakenPredPerCycle` | Maximum taken branch predictions per cycle. Limits taken-branch FT generation per cycle. | 1–2 (default: 1, `BaseO3CPU.py:maxTakenPredPerCycle`) | `params.maxTakenPredPerCycle` |
| `numThreads` | Number of hardware threads. | 1–4 | `params.numThreads` |
| `MaxThreads` | Compile-time maximum thread count (array sizing). | 4–8 | `limits.hh` |
| `HistWidth` | Width of the BPU history encoding stored per FTQ entry. **Deprecated** — replaced by `HistPtrWidth` as the canonical name across all specs. | Configurable | N/A |
| `HistPtrWidth` | Width of BPU history pointer/index signals (`bpu_predict_hist_ptr`, `bpu_squash_history_anchor`, `bpu_insert_history_ptr`, `bpu_placeholder_resp_hist`, `bpu_update_*_hist`). Aligned with parent spec and BPredUnit spec naming (previously `BPUHistIdxWidth`). | `log2(MaxBPUHistoryDepth+1)` | N/A |
| `BasicBlockIdxWidth` | **New scheme (Frontend spec):** Width of the universal `bb_idx` index that replaces `SeqNumWidth` for squash/commit lookups and `HistPtrWidth` for checkpoint indices. All five storage structures (FTQ, hist_buf, cPred Ckpt, RAS Ckpt, iPred Ckpt) are indexed by the same `bb_idx`. Typically 8 bits for up to 256 entries. | 8 (typically) | Frontend spec Section 3.1 |
| `MaxBPUHistoryDepth` | Maximum outstanding BPU history checkpoint entries. | 32–128 | Section 3.3.21 of parent spec |
| `PCStateWidth` | Fixed-width PC state encoding. **Per-signal width clarification:** Signals carrying only the instruction address (e.g., `bpu_predict_pc`, `bpu_btb_lookup_pc`, `bpu_update_pc` (Option B only), `bpu_placeholder_pc`) use `AddrWidth` (typically 64 bits for RV64/ARM64). Signals carrying full PC state including microarchitectural fields such as microPC (e.g., `ftq_start_pc`, `ftq_end_pc`, `ftq_pred_target`, `bc_commit_pc`, `bc_decode_next_pc`, `bc_fetch_next_pc`, `bac_resteer_req_pc`, `bpu_predict_target`, `bpu_squash_target`, `bpu_update_target`) use `PCStateWidth` (64 bits for fixed-length ISAs without microPC, up to 96 bits for variable-length ISAs with microPC fields). | 64–96 bits | Section 5.5 of parent spec |
| `FTSeqNumWidth` | Fetch target sequence number bit width. | 32–48 | N/A |
| `SeqNumWidth` | Instruction sequence number bit width. Used for `bpu_predict_seqnum`, `bpu_squash_seqnum`, `bpu_update_done_seqnum`, `ftq_seqnum`, and all backward bus `*_done_seqnum` signals. Equal to `FTSeqNumWidth` in the current implementation (both are 64-bit `InstSeqNum` in gem5). | 32–64 | `cpu_inst_seq.hh` |
| `BranchTypeWidth` | Width of branch type encoding. 3 bits for 8 branch types (NoBranch, Return, CallDirect, CallIndirect, DirectCond, DirectUncond, IndirectCond, IndirectUncond). | 3 | `BranchPredictor.py` |
| `TargetProviderWidth` | Width of target provider encoding. 2 bits for 4 providers (NoTarget, BTB, RAS, Indirect). | 2 | `BranchPredictor.py` |
| `SquashTypeWidth` | Width of squash type encoding. 1 bit (0=Simple, 1=Corrective). | 1 | N/A |
| `InstSizeWidth` | Width of instruction size field in BTB compact descriptor. | 8 | N/A |
| `StaticInstWidth` | Width of a compact static instruction descriptor encoding (branch type, call/return/uncond flags, instruction size, microop flags). Used only for the `bpu_predict_inst` and `updatepc_inst_static_inst` signals. In hardware, this is replaced by the decomposed flag signals (see Section 3.4.4 for BTB compact descriptor and Section 3.7 for `updatePC` request signals). Defined in the parent spec (Section 5.5). | Variable (see parent spec) | Parent spec Section 5.5 |
| `BranchInfoWidth` | Width of branch mispredict instruction metadata carried on the backward bus (`bc_mispredict_inst`). Encodes sufficient information to identify the mispredicted branch (PC, branch type, etc.). Defined in the parent spec (Section 3.2.1). | Variable (see parent spec) | Parent spec Section 3.2.1 |
| `SquashInfoWidth` | Width of squash-causing instruction metadata carried on the backward bus (`bc_squash_inst`). BAC does not directly consume this signal. Defined in the parent spec (Section 3.2.1). | Variable (see parent spec) | Parent spec Section 3.2.1 |
| `requiresBTBHit` | Requires BTB hit for RAS and indirect predictor operations. When `true` (decoupled mode), the BPU only accesses RAS/indirect predictor after BTB confirms branch type. When `false` (coupled mode with pre-decode), branch type is available from pre-decode. **This is a BPredUnit parameter** (`BranchPredictor.py:requiresBTBHit`, default=`false`), not a BAC-internal parameter. BAC's behavior is affected by this parameter because it determines whether the RAS access is serial (after BTB hit) or parallel (with direction predictor). | `true` (decoupled), `false` (coupled) | `params.requiresBTBHit` |
| `updateBTBAtSquash` | Update the BTB at squash time instead of commit. Updates the BTB earlier to avoid misses on subsequent branches, but may pollute the BTB with wrong-path entries. | `true` | `params.updateBTBAtSquash` |
| `instShiftAmt` | Number of bits to shift the PC by for predictor indexing. For fixed-size ISAs (Arm, RISC-V), the lower bits are always zero and add no entropy; set to 2 for 4-byte instructions. For variable-size ISAs (x86), set to 0. | ISA-dependent (0–2) | `params.instShiftAmt` |
| `speculativeHistUpdate` | Whether to speculatively update direction histories (global/local path) at prediction time. When `true`, histories are updated speculatively and reverted on squash. When `false`, histories are updated only at commit. | `true` | `params.speculativeHistUpdate` |
| `takenOnlyHistory` | Whether to build the global history only from taken branches (2-bit saturating counter per branch) instead of recording the direction of every branch. Required for the decoupled frontend's `branchPlaceholder()` mechanism. **[New Scheme]** In the new scheme, `branchPlaceholder()` is eliminated — `predict()` is called directly for BTB-miss branches (Frontend spec Section 2.3, Case 4). The `takenOnlyHistory` parameter remains relevant for the direction predictor's history construction policy but is no longer tied to the placeholder mechanism. | `true` (decoupled), `false` (coupled) | `params.takenOnlyHistory` |

> **Validation constraints** (enforced at construction, [bac.cc:95-99](file:///home/cp/gem5/src/cpu/o3/bac.cc#L95-L99)):
> - `fetchTargetWidth >= fetchBufferSize` (when decoupled mode enabled)
> - `numThreads <= 1` (when decoupled mode enabled — multi-thread decoupled
>   is untested in gem5)
> - `fetchTargetWidth` must be a multiple of `minInstSize`. This is a
>   **mandatory** design constraint (not merely implicit): the BTB scan loop increments by `minInstSize`
>   and the width boundary check uses `(search_addr - start_addr) >=
>   fetchTargetWidth` ([bac.cc:653](file:///home/cp/gem5/src/cpu/o3/bac.cc#L653)).
>   If `fetchTargetWidth` is not a multiple of `minInstSize`, the last
>   address before the width boundary may be skipped or the scan may
>   overshoot, producing incorrect fetch target boundaries. For fixed-length
>   ISAs with `minInstSize=4`, valid `fetchTargetWidth` values are 4, 8, 12,
>   16, 20, 24, 28, 32, etc.

---

## 7. gem5 Deviations and Dead Code

### 7.1 Dead `toFetch` Wire

The `TimeBuffer<FetchStruct>::wire toFetch` member ([bac.hh:358](file:///home/cp/gem5/src/cpu/o3/bac.hh#L358))
is **dead code**. It is declared in the BAC class but **never written to** in
`bac.cc`. BAC communicates to Fetch **exclusively** through:
- **FTQ** (decoupled mode) — fetch targets are inserted into the FTQ via
  `bac_to_ftq`, and Fetch reads from the FTQ via `ftq_to_fetch`.
- **Backward bus via Fetch's `bacResteer()`** (decoupled mode) — Fetch calls
  `bac->updatePC()` to get predictions and uses `bacResteer()` for
  redirection.

**Hardware recommendation:** Omit the `toFetch` wire entirely. Use the FTQ
as the sole BAC→Fetch communication channel.

### 7.2 `updatePC` as Combinational within Fetch Stage

In gem5, Fetch calls `bac->updatePC(instruction, *next_pc, curFT)` at
[fetch.cc:1291](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1291) for each
pre-decoded instruction. This is **not** a registered inter-stage interface.
It is a same-cycle combinational call within Fetch's pipeline stage. BAC's
class comment ([bac.hh:64-90](file:///home/cp/gem5/src/cpu/o3/bac.hh#L64-L90))
describes this as "the PC calculation part that is tightly coupled to the
fetch stage."

**Hardware implication:** The `updatePC()` logic (including BPU lookup for
coupled mode or `updatePreDecode()` for decoupled mode) lives within the
Fetch stage's combinational datapath, not as a separate registered pipeline
stage. A hardware implementation should treat this as internal Fetch-stage
logic, not as an inter-stage signal bundle.

### 7.3 `FTQFull` and `FTQLocked` States Specific to Decoupled Frontend

The `FTQFull` and `FTQLocked` thread statuses are specific to the decoupled
frontend. In coupled mode, BAC is always `Idle` (except during squash
handling) and the FTQ is unused. These states have no equivalent in the
Fetch stage's own `ThreadStatus` enum.

### 7.4 `ThreadStatusMax` Sentinel

`ThreadStatusMax` ([bac.hh:114](file:///home/cp/gem5/src/cpu/o3/bac.hh#L114))
is a sentinel value used only for statistics iteration
([bac.cc:1008-1012](file:///home/cp/gem5/src/cpu/o3/bac.cc#L1008-L1012)).
It is **not used** in pipeline control logic. A hardware implementation
should omit this value from the thread status encoding.

### 7.5 BAC Statistics (Simulation Only)

The `BACStats` structure ([bac.hh:427-466](file:///home/cp/gem5/src/cpu/o3/bac.hh#L427-L466))
contains simulation-only counters. These have no hardware equivalent:
- `status` — Per-status cycle counts
- `fetchTargets` — Total fetch targets created
- `branches` — Total branches detected
- `predTakenBranches` — Taken predictions
- `branchesNotLastuOp` — Non-last-microop branches (x86 complex instructions)

> **Performance implication of `branchesNotLastuOp`:** This counter
> indicates the frequency of x86 complex instruction encounters that cause
> FTQ locks and BAC stalls. Each occurrence triggers the multi-branch
> microcoded path in `updatePreDecode()` (Section 2.5), which locks the FTQ
> and halts BAC for a minimum of 3 cycles (Section 4.1, FTQLocked timing
> diagram). A high `branchesNotLastuOp` rate suggests the workload contains
> many string operations or other complex microcoded instructions, which
> degrade frontend throughput. Hardware performance monitors should track
> this event to identify workloads where the decoupled frontend's advantage
> is diminished by complex instruction handling.
- `branchMisspredict` / `noBranchMisspredict` — Mispredict counts by type
- `squashBranchDecode` / `squashBranchCommit` — Squash counts by source
- `preDecUpdate` / `noHistByType` — Pre-decode reconciliation stats by branch type
- `typeMissmatch` / `multiBranchInst` — Corner case counts
- `ftSizeDist` / `ftNumber` — Fetch target size/throughput distributions

**Hardware performance counter recommendations:** While the full BACStats
structure is simulation-only, the following counters are useful for hardware
performance monitoring and should be implemented as programmable PMU events:

| Counter | BACStats Field | Rationale |
|---------|---------------|-----------|
| `bac_fetch_targets` | `fetchTargets` | Fetch target throughput — indicates BAC utilization and FTQ fill rate |
| `bac_branches` | `branches` | Branch encounter rate — useful for BPU accuracy analysis |
| `bac_pred_taken` | `predTakenBranches` | Taken prediction rate — correlates with FTQ redirection frequency |
| `bac_mispredict` | `branchMisspredict` | Mispredict rate — critical for pipeline performance analysis |
| `bac_type_mismatch` | `typeMissmatch` | Branch type mismatch rate — indicates BTB metadata staleness |
| `bac_ftq_full_cycles` | `status[FTQFull]` | Cycles stalled on FTQ back-pressure — indicates FTQ depth sufficiency |
| `bac_ftq_locked_cycles` | `status[FTQLocked]` | Cycles in FTQLocked state — indicates complex instruction frequency |

> **Implementation priority:** These PMU events are **optional for first
> silicon** and can be added in later revisions via scan-chain taps or
> programmable counter resources. The critical-path and area-sensitive
> logic (BTB scan, prediction, FTQ write) should be validated first;
> performance counters can be retrofitted without affecting functional
> correctness. A minimal implementation may include only `bac_mispredict`
> and `bac_ftq_full_cycles` as the most actionable metrics.

### 7.6 Decoupled Frontend Multi-Thread Limitation

gem5 enforces `numThreads <= 1` when decoupled mode is enabled
([bac.cc:97-99](file:///home/cp/gem5/src/cpu/o3/bac.cc#L97-L99)). The
decoupled frontend has not been tested with SMT. A hardware implementation
targeting SMT with decoupled mode must add per-thread FTQ partitioning and
BAC thread scheduling logic.

**Design sketch for SMT decoupled mode:**

1. **Per-thread FTQ partitioning:** The FTQ can be partitioned statically
   (each thread gets `FTQ_depth / numThreads` dedicated entries) or
   dynamically (a shared FTQ with per-thread head/tail pointers and a
   thread-ID tag per entry). Static partitioning is simpler but wastes
   entries when threads are idle; dynamic partitioning maximizes utilization
   but requires arbitration for insert ports.

2. **BAC thread arbitration:** When multiple threads are in `Running` state,
   BAC must arbitrate which thread generates fetch targets each cycle.
   Round-robin is the simplest policy; priority-based (e.g., weighting by
   FTQ occupancy or branch miss rate) can improve overall throughput. The
   arbitration decision must be made in Phase 1 (before
   `generateFetchTargets()`), adding one mux delay to the critical path.

3. **Per-thread state already exists:** `bacPC[tid]`, `bacStatus[tid]`,
   and `stalls[tid]` are already per-thread in the spec. No additional
   per-thread storage is needed for BAC-internal state.

4. **BPU thread tagging:** The BPU must tag all checkpoint SRAM entries
   with `ThreadIdWidth` to ensure squash/update operations affect only the
   correct thread's speculative state. The `bpu_predict_tid`,
   `bpu_squash_tid`, and `bpu_update_tid` signals already carry thread IDs.
   The BPU's internal structures (RAS, direction predictor, BTB) must
   either be replicated per thread or support thread-tagged access.

5. **Per-thread squash isolation:** Squashes are per-thread — a squash on
   thread T0 does not affect thread T1's `bacStatus`, `bacPC`, or FTQ
   entries. The C++ code processes squashes within the per-thread loop in
   `checkSignalsAndUpdate()`, and each thread has its own `bacStatus[tid]`
   state. For hardware implementations, this means the FTQ SRAM must
   support per-thread invalidation without blocking other threads' read/write
   ports. A static FTQ partition (item 1 above) naturally provides this
   isolation; a shared FTQ requires per-thread valid-bit clearing that
   does not stall other threads' accesses.

### 7.7 `wroteToTimeBuffer` Dead Code

The `wroteToTimeBuffer` member variable ([bac.hh:366](file:///home/cp/gem5/src/cpu/o3/bac.hh#L366))
is **dead code**. It is set to `true` in `generateFetchTargets()`
([bac.cc:733](file:///home/cp/gem5/src/cpu/o3/bac.cc#L733)) and reset to
`false` in `resetStage()` ([bac.cc:169](file:///home/cp/gem5/src/cpu/o3/bac.cc#L169)),
but is **never read** for functional purposes in `tick()` or any other method.
The actual activity tracking uses the local `activity` flag
([bac.cc:505](file:///home/cp/gem5/src/cpu/o3/bac.cc#L505)), which is set
when `bacStatus[tid] == Running` ([bac.cc:521](file:///home/cp/gem5/src/cpu/o3/bac.cc#L521)).
The `wroteToTimeBuffer` variable is a remnant from when BAC wrote to the
`toFetch` time buffer wire (which is also dead code; see Section 7.1).

**Hardware recommendation:** Omit `wroteToTimeBuffer`. Use the `Running`
status check for activity reporting.

### 7.8 `stalls[tid].bpu` and `stalls[tid].fetch` Dead Code

The `stalls[tid].bpu` and `stalls[tid].fetch` stall flags
([bac.hh:369-374](file:///home/cp/gem5/src/cpu/o3/bac.hh#L369-L374))
are **dead code** in the current C++ implementation. They are:

- **Declared** in the `Stalls` struct ([bac.hh:369-374](file:///home/cp/gem5/src/cpu/o3/bac.hh#L369-L374))
- **Initialized to `false`** in the constructor ([bac.cc:104](file:///home/cp/gem5/src/cpu/o3/bac.cc#L104))
- **Cleared to `false`** in `clearStates()` ([bac.cc:153-155](file:///home/cp/gem5/src/cpu/o3/bac.cc#L153-L155))
- **Checked** in `checkStall()` ([bac.cc:247-255](file:///home/cp/gem5/src/cpu/o3/bac.cc#L247-L255))
- **Never set to `true`** anywhere in the codebase

A codebase-wide search confirms no assignment of `stalls[...].bpu = true` or
`stalls[...].fetch = true` exists in any source file. The `FetchComm::block`
field in the backward bus ([comm.hh:117](file:///home/cp/gem5/src/cpu/o3/comm.hh#L117)),
which could have been the intended mechanism for Fetch to signal stalls to BAC,
is also never written (see Section 3.6 dead `block` field note).

**Consequence:** The `Blocked` thread status is **unreachable** in the current
C++ implementation. `checkStall(tid)` always returns `false`, so BAC never
transitions to `Blocked` via priority 6 in Section 2.2. The only stall source
that is functional is `stalls[tid].drain`, which is set by `drainStall()`
([bac.cc:219](file:///home/cp/gem5/src/cpu/o3/bac.cc#L219)).

**Hardware recommendation:** A hardware implementation **should retain** the
`stalls[tid].bpu` and `stalls[tid].fetch` stall mechanisms as they represent
valid back-pressure scenarios (BPU pipeline busy, Fetch unable to consume FTQ
entries). However, the C++ code must be updated to actually set these flags
before the hardware spec can be considered fully validated against the
implementation. The `FetchComm::block` field should be connected to
`stalls[tid].fetch` in a future C++ update, and a BPU back-pressure signal
should be connected to `stalls[tid].bpu`.

### 7.9 `alignToCacheBlock()` Dead Code

The `alignToCacheBlock(Addr addr)` inline method
([bac.hh:420-424](file:///home/cp/gem5/src/cpu/o3/bac.hh#L420-L424))
is **dead code**. It computes `addr & ~(cacheBlkSize - 1)` to align an
address to the start of a cache block, but is **never called** anywhere in
`bac.cc` or any other source file in the codebase.

**Hardware recommendation:** Omit this function entirely. Cache-block
alignment is not needed by BAC's fetch target generation logic, which
operates on instruction-address granularity (`minInstSize`), not cache-line
granularity. If cache-block alignment is needed in a future hardware
implementation (e.g., for I-cache prefetch hint generation), it should be
implemented as a simple bitmask operation in the FTQ entry creation path.

### 7.10 `deactivateThread()` Empty Method

The `deactivateThread(ThreadID tid)` method
([bac.hh:182](file:///home/cp/gem5/src/cpu/o3/bac.hh#L182))
is an **empty function** (`{}`). It is called from `CPU::deactivateThread()`
at [cpu.cc:494](file:///home/cp/gem5/src/cpu/o3/cpu.cc#L494) when a thread
is removed from the active list, but performs no action. Compare with
`Fetch::deactivateThread()` and `Commit::deactivateThread()`, which contain
actual cleanup logic.

**Hardware recommendation:** A hardware implementation should include a
`deactivate_thread` control signal from the CPU's thread management logic to
BAC. When asserted, BAC should clear the thread's state: set `bacStatus[tid]
= Idle`, clear all stall flags, and flush the FTQ for that thread (equivalent
to `clearStates(tid)` followed by `bacStatus[tid] = Idle`). The current C++
code relies on `clearStates()` being called separately via `bacResteer()` to
achieve this effect, but an explicit deactivation path is cleaner for
hardware.

---

## 8. Hardware Resource Usage Guidance

This section provides area and resource estimates for a hardware implementation
of BAC, assuming a 64-bit fixed-length ISA (ARM/RISC-V) with
`fetchTargetWidth=32`, `minInstSize=4`, `maxFTPerCycle=1`, and a 32-entry FTQ.

### 8.1 Storage Resources

| Resource | Size | Width (bits) | Total (bits) | Notes |
|----------|------|-------------|-------------|-------|
| `bacPC[MaxThreads]` | MaxThreads | PCStateWidth (64) | 256 | Per-thread PC register. 4 threads × 64 bits. Add 1 shadow register (64 bits) for pipelined `generateFetchTargets()` (see Section 2.3 "bacPC shadow register" note). |
| `bacStatus[MaxThreads]` | MaxThreads | 3 | 12 | Per-thread status enum (6 states → 3 bits). |
| `stalls[MaxThreads]` | MaxThreads | 3 | 12 | Per-thread stall flags (fetch, drain, bpu). |
| `wroteToTimeBuffer` | 1 | 1 | 1 | Dead code — omit in hardware (Section 7.7). |
| FTQ entry metadata | FTQ_depth | ~156 | ~4992 | Per-entry PredictorHistory metadata (Section 3.4.2.1). 32 entries × 156 bits. |
| FTQ entry data | FTQ_depth | ~200 | ~6400 | start_pc + end_pc + pred_target + flags + seqnum. 32 entries × ~200 bits. |
| **Total BAC-internal SRAM** | — | — | **~11,641** | ≈ 1.4 KB. Dominated by FTQ storage. |

### 8.2 Combinational Logic Resources

| Logic Block | Estimated Gate Count | Notes |
|-------------|---------------------|-------|
| `checkSignalsAndUpdate()` priority chain | 50–100 | 13-priority if/else-if chain with comparisons on SeqNumWidth, PCStateWidth fields. |
| BTB scan comparator array | N × ways × 50 | N = fetchTargetWidth/minInstSize = 8 for ARM. Per-way: 64-bit comparator + tag match. For 4-way BTB: ~1600 gates. |
| `generateFetchTargets()` control FSM | 100–200 | Loop counter, branch_found logic, FTQ full check. |
| `updatePC()` combinational path | 50–100 | isControl check, advancePC, FTQ exit check. BPU prediction path is separate (see below). |
| `updatePreDecode()` FTQ metadata read | 50–100 | FTQ entry comparison, history pop/swap logic. BPU operations are registered. |
| **Total BAC-internal combinational** | **~1,900–2,100** | Excludes BPU-internal logic (BTB SRAM, direction predictor, RAS). |

### 8.3 BPU Resources (External to BAC, Referenced for Sizing)

The BPU is a separate block with its own storage. Its size dominates the
overall frontend area:

| BPU Component | Typical Size | Notes |
|---------------|-------------|-------|
| BTB (4-way, 512-entry) | ~32 KB | Tag + data SRAM. Stores target + compact branch descriptor. |
| Direction predictor (TAGE, 8-component) | ~16 KB | Tagged tables + base predictor. |
| RAS (16-entry) | ~1 KB | Return address stack with checkpoint SRAM. |
| History checkpoint SRAM | ~4 KB | Stores per-prediction speculative state for squash recovery. |
| **Total BPU** | **~53 KB** | Scales with predictor complexity. |

### 8.4 Design Scaling Guidance

| Parameter | Scaling Impact | Recommendation |
|-----------|---------------|----------------|
| `fetchTargetWidth` | BTB scan comparators scale linearly: `N = fetchTargetWidth / minInstSize`. Doubling fetchTargetWidth doubles comparator count. | For fixed-length ISAs (N=8–16), fully parallel scan is practical. For variable-length ISAs (N=32–64), use pipelined or banked scan (Section 2.3). |
| `maxFTPerCycle` | FTQ write port width scales linearly. Multiple FT insertions per cycle require multi-port FTQ SRAM or time-multiplexed writes. | Start with `maxFTPerCycle=1`. Increase only if FTQ underflow is observed. |
| FTQ depth | FTQ SRAM size scales linearly. Deeper FTQ absorbs more BPU latency but increases squash recovery cost. | Minimum: `BPU_latency_cycles × maxFTPerCycle`. Typical: 16–32 entries. |
| `numThreads` | All per-thread storage scales linearly. FTQ must be partitioned or banked per thread. | Decoupled mode: currently limited to 1 thread (Section 7.6). Coupled mode: up to MaxThreads with shared BPU. |

---

## 9. PyMTL3 CL Implementation Design Choices

This section documents the design decisions made for the PyMTL3 cycle-level (CL) implementation of the BAC. These choices constrain the parameter space described in Section 6 and guide the CL model structure.

### 9.1 Target Configuration

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| **ISA** | RISC-V 64-bit | Fixed 4-byte instructions; `instShiftAmt=2`; `minInstSize=4` |
| **Frontend mode** | Decoupled | FTQ absorbs BPU latency; BAC runs ahead of Fetch as a separate pipeline stage |
| **BPU pipeline latency** | Configurable (1 or 2 cycles) | Single-cycle for simple cPred (gshare/bimodal); 2-cycle pipelined for TAGE. `bpu_predict_req_ready` included; tied to `1` for single-cycle |
| **requiresBTBHit** | `true` | RAS/iPred gated on BTB hit; avoids wrong-path RAS pollution. Two-cycle pipelined BTB+RAS is the mandatory default for >=2 GHz |
| **updateBTBAtSquash** | `false` | Commit-time BTB updates; avoids wrong-path BTB pollution. Matches HW recommendation |
| **speculativeHistUpdate** | `true` | Conditional predictor history updated speculatively; checkpoint restore on squash |
| **takenOnlyHistory** | `true` | Required for decoupled frontend. In gem5, required for `branchPlaceholder()` mechanism (not-taken placeholders do not modify GHR). **[New Scheme]** `branchPlaceholder()` is eliminated, but `takenOnlyHistory` remains required — it ensures that not-taken predictions from BTB-miss branches (handled by direct `predict()` calls) do not corrupt the global history register |
| **MaxBPUHistoryDepth** | Auto-sized | Derived from `FTQSize + commitWidth × commitLatency` at elaboration time |
| **numThreads** | Parameterized (SMT from start) | Per-thread FTQ partitions with round-robin arbitration. Dynamic sharing with thread-ID tags per entry |

### 9.2 Interface Implementation Choices

| Design Choice | Selection | Rationale |
|---------------|-----------|-----------|
| **BPU update interface** | Option A: seqNum-indexed SRAM (3 signals) | Minimal interface (`bpu_update_valid` + `bpu_update_done_seqnum` + `bpu_update_tid`). BPU internally looks up by seqNum. The parallel comparator array is shared with squash restore. Matches C++ `update(done_sn, tid)` directly. No FTQ metadata needed for update path |
| **SquashBpuHistories** | Bulk squash (O(1)) | Reset BPU checkpoint SRAM tail pointer to squash point. Mandatory default per spec for synthesizable implementations. Avoids O(FTQSize) combinational depth |
| **Backward bus** | Combinational | Squash signals bypass pipeline register stages. Reduces redirect latency by 1-5 cycles. `commitToFetchDelay=0`, `decodeToFetchDelay=0`, `fetchToBacDelay=0`. Recommended by spec (Section 4) |
| **FTQ metadata** | Minimal (Option A compatible) | Store only fields needed for FTQ operation: `ftq_seqnum`, `ftq_start_pc`, `ftq_end_pc`, `ftq_pred_target`, `ftq_is_branch`, `ftq_branch_taken`, `ftq_bpred_hist`. ~50-60 bits/entry. No PredictorHistory metadata needed (BPU stores internally). `actuallyTaken` written back at commit time via separate 1-bit SRAM |
| **maxFTPerCycle** | Configurable (default 1) | Start with 1 (single-ported FTQ SRAM). Increase if FTQ underflow observed. >1 requires multi-port FTQ SRAM or write buffer |
| **FTQ depth** | Auto-sized | Derived from `BPU_latency * maxFTPerCycle + fetch_consumption_latency` at elaboration time. Typical: 16-32 entries |

> **[New Scheme]** The Frontend spec defines a new CL model structure that
> should be used for new implementations. Key differences from the choices
> above:
>
> | Design Choice | This Spec (gem5-based) | New Scheme (Frontend spec) |
> |---------------|----------------------|---------------------------|
> | Universal index | `SeqNumWidth` + `HistPtrWidth` | `bb_idx` (`BasicBlockIdxWidth`, 8 bits) |
> | Storage | Per-structure SRAMs with separate indices | Unified `StorageManager` with linked-list SRAM |
> | BPU update | Option A: seqNum-indexed SRAM | Walk `hist_buf` from `head[tid]`, `release_head()` per entry |
> | SquashBpuHistories | Bulk squash (tail pointer reset) | `squash_to(tid, oldest_anchor)` — O(1) tail update + background FSM |
> | FTQ metadata | Minimal (~50-60 bits) + `actuallyTaken` write-back | Further reduced: `bb_idx` replaces `ftq_bpred_hist` + `ftq_seqnum`; no `ftq_tid`; no `actuallyTaken` write-back (stored in BPU checkpoint SRAM) |
> | Eliminated interfaces | N/A | `bpu_placeholder_*`, `bpu_insert_history_*`, standalone `bpu_btb_lookup_*` |
> | New FTQ interface | N/A | `clear_head_history` for Case 1 reconciliation |
> | Pre-decode Case 4 | `branchPlaceholder()` | `predict()` called directly |
> | Pre-decode Case 1 | `insertPredictorHistory()` | `clear_head_history` (bb_idx already in hist_buf) |

### 9.3 Dead Code Handling

The following C++ artifacts are **omitted** from the CL model per the spec's hardware recommendations:

| Dead Code | Section | Action |
|-----------|---------|--------|
| `toFetch` wire | 7.1 | Omit entirely. FTQ is sole BAC→Fetch channel |
| `FetchComm::block` field | 7.9 | Omit. Never written by any stage |
| `wroteToTimeBuffer` | 7.7 | Omit. Use Running status check for activity reporting |
| `alignToCacheBlock()` | 7.9 | Omit entirely. Never called |
| `bacToFetchDelay` parameter | 7.1 | Omit. Dead code (tied to `toFetch` wire) |
| `ThreadStatusMax` sentinel | 7.10 | Omit from thread status encoding |
| `BACStats` structure | 7.7 | Omit from CL model (simulation-only). PMU events deferred |

The following is **implemented properly** (not omitted):

| Function | Section | Action |
|----------|---------|--------|
| `deactivateThread()` | 7.10 | Implement with `deactivate_thread` control signal. When asserted: clear thread state, set `bacStatus[tid]=Idle`, clear stall flags, flush FTQ for that thread |

> **[New Scheme]** The following additional interfaces are **eliminated** in the
> new scheme (Frontend spec Section 6.6) and should be omitted from new CL
> model implementations:
>
> | Eliminated Interface | Section | Reason |
> |---------------------|---------|--------|
> | `bpu_placeholder_*` (4 signals) | 3.4.5 | `branchPlaceholder()` replaced by `predict()` for BTB-miss branches |
> | `bpu_insert_history_*` (3 signals) | 3.4.5 | hist_buf entries allocated at `predict()` time, not inserted later |
> | Standalone `bpu_btb_lookup_*` / `bpu_btb_get_inst_*` | 3.4.4 | BTB lookup merged into `predict_req` |
> | `bpu_predict_seqnum` | 3.4.1 | Replaced by `bpu_predict_bb_idx` |
> | `bpu_predict_hist_ptr` (response) | 3.4.1 | Eliminated — `bb_idx` known at request time |
> | `bpu_squash_seqnum` | 3.4.3 | Replaced by `bpu_squash_bb_idx` |
> | `bpu_update_seqnum` | 3.4.2 | Replaced by linked-list walk from `hist_buf.head[tid]` |
> | `ftq_seqnum` | 3.1 | Eliminated — `bb_idx` replaces seqnum |
> | `ftq_tid` | 3.1 | Eliminated — per-thread head/tail pointers |
> | `ftq_bpred_hist` | 3.1 | Replaced by `bb_idx` |
> | Separate `bpHistory`/`indirectHistory`/`rasHistory` | 3.4.2.1 | Replaced by single `bb_idx` |
> | `actuallyTaken` FTQ write-back | 3.4.2.1 | Stored in BPU checkpoint SRAM indexed by `bb_idx` |

### 9.4 SMT Design (numThreads > 1)

Since the CL model supports SMT from the start:

| Design Choice | Selection | Rationale |
|---------------|-----------|-----------|
| **FTQ partitioning** | Dynamic sharing | Single circular buffer with thread-ID tags per entry. Maximizes utilization across threads |
| **BAC thread arbitration** | Round-robin | Simplest arbitration. Each cycle, BAC processes one thread's prediction request |
| **Per-thread state** | Already per-thread in C++ | `bacPC[tid]`, `bacStatus[tid]`, `stalls[tid]` are already per-thread arrays |
| **BPU thread tagging** | Thread-ID on checkpoint SRAM | BPU tags all checkpoint SRAM entries with `ThreadIdWidth`. Internal structures replicated per thread or support thread-tagged access |
| **Per-thread squash isolation** | Per-thread invalidation | FTQ SRAM supports per-thread invalidation without blocking other threads |

### 9.5 Signal Simplifications for Decoupled Mode with requiresBTBHit=true

| Signal | Status | Rationale |
|--------|--------|-----------|
| `bpu_predict_is_branch` | **Omit** | Redundant in decoupled mode; BAC knows BTB hit status from standalone BTB lookup |
| `bpu_predict_resp_branch_type` | **Omit** | Redundant in decoupled mode; BAC has BTB-provided type from standalone lookup |
| `bpu_predict_req_branch_type` | **Omit** | Not needed when `requiresBTBHit=true`; branch type derived from BTB |
| `bpu_predict_req_ready` | **Include** | Needed for 2-cycle pipelined configuration; tied to `1` for single-cycle |
| `bpu_squash_from_commit` | **Omit** | Statistics-only signal; no functional effect. Per-source squash stats tracked externally |
| `bc_fetch_squash` / `bc_fetch_next_pc` | **Omit** | Replaced by dedicated `bac_resteer` point-to-point bundle |
| `updatepc_inst_static_inst` | **Omit** | Monolithic `StaticInstPtr` not representable in HW; replaced by decomposed flag signals |
| `instSize` field in PredictorHistory | **Omit** | Compile-time constant (4) for RISC-V; `pc + 4` in return address computation |

> **[New Scheme]** The following additional signals are **eliminated** in the new
> scheme (Frontend spec Section 6.6):
>
> | Signal | Status | Rationale |
> |--------|--------|-----------|
> | `bpu_placeholder_*` (all 4 signals) | **Omit** | `branchPlaceholder()` eliminated; `predict()` handles BTB-miss branches |
> | `bpu_insert_history_*` (all 3 signals) | **Omit** | hist_buf entries allocated at `predict()` time |
> | `bpu_btb_lookup_*` / `bpu_btb_get_inst_*` (all 11 signals) | **Omit** | BTB lookup merged into `predict_req` |
> | `bpu_predict_seqnum` | **Omit** | Replaced by `bpu_predict_bb_idx` |
> | `bpu_predict_hist_ptr` | **Omit** | `bb_idx` known at request time; no separate response needed |
> | `bpu_squash_seqnum` | **Omit** | Replaced by `bpu_squash_bb_idx` |
> | `bpu_squash_history_anchor` | **Omit** | Replaced by `squash_history_req` carrying `oldest_anchor` (a `bb_idx`) |
> | `ftq_seqnum` | **Omit** | Eliminated — `bb_idx` replaces seqnum |
> | `ftq_tid` | **Omit** | Eliminated — per-thread head/tail pointers |
> | `ftq_bpred_hist` | **Omit** | Replaced by `bb_idx` in FTQ entry |
> | `bpu_update_bp_hist` / `bpu_update_indirect_hist` / `bpu_update_ras_hist` | **Omit** | Replaced by single `bb_idx` |
>
> The following signals are **added** in the new scheme:
>
> | Signal | Status | Rationale |
> |--------|--------|-----------|
> | `bpu_predict_bb_idx` | **Add** | Universal index allocated by BAC before calling predict |
> | `bpu_squash_bb_idx` | **Add** | Replaces `bpu_squash_seqnum` for direct SRAM access |
> | `ftq_bb_idx` | **Add** | Replaces `ftq_bpred_hist` in FTQ entry |
> | `ftq_clear_head_history_valid` | **Add** | Clears `bb_idx` and `bpu_history_valid` on head FTQ entry (Case 1) |

### 9.6 CL Model Structure

```
BACCL
├── construct(s, num_threads=1, ftq_size=32, fetch_target_width=32,
│              max_ft_per_cycle=1, max_taken_pred_per_cycle=1,
│              bpu_latency=1, commit_width=8, commit_latency=5,
│              commit_to_fetch_delay=0, decode_to_fetch_delay=0,
│              fetch_to_bac_delay=0)
├── CalleeIfcCL: tick(tid) -> (status_change, activity)
├── CalleeIfcCL: generateFetchTargets(tid)
├── CalleeIfcCL: checkSignalsAndUpdate(tid) -> (status_change)
├── CalleeIfcCL: squashBpuHistories(tid, from_seqnum)
├── CalleeIfcCL: squash(tid, squash_seqnum)
├── CalleeIfcCL: updatePreDecode(tid, ftq_idx, predecode_info)
├── CalleeIfcCL: updatePC(tid) -> (next_pc, target_set)
├── CalleeIfcCL: bacResteer(tid, new_pc)
├── CalleeIfcCL: deactivateThread(tid)
├── CalleeIfcCL: drainComplete() -> bool
├── Sub-components:
│   ├── FTQCL(num_entries, metadata_width, num_threads)
│   ├── BPredUnitCL (from BPredUnit spec Section 8)
│   │   ├── BTBCL
│   │   ├── ConditionalPredictorCL (pluggable)
│   │   ├── RASCL
│   │   └── IndirectPredictorCL (optional)
│   └── BTBScanCL(fetch_target_width, min_inst_size)
├── Internal state:
│   ├── bacPC: list[AddrWidth] per thread
│   ├── bacStatus: list[BACStatus] per thread
│   ├── stalls: list[StallFlags] per thread
│   ├── target_set: list[bool] per thread
│   ├── loop_count: list[int] per thread
│   └── FTQ metadata SRAM (minimal, Option A compatible)
└── @update_once: interface method dispatch
    @update_ff: state updates (bacPC, bacStatus, FTQ, BPU calls)
```

### 9.7 Key CL Modeling Rules

1. **Interface methods** (`tick`, `generateFetchTargets`, `checkSignalsAndUpdate`, etc.) use `@update_once`
2. **State updates** (bacPC, bacStatus, FTQ SRAM, BPU sub-predictor calls) use `@update_ff`
3. **Python objects** (per-thread state lists) use `=` assignment in `@update_ff`
4. **Bits signals** (seqnum, hist_ptr) use `mk_bits(n)` for parameterized widths
5. **BPredUnitCL** connected via `CalleeIfcCL` interfaces; all components are CL, use `//=` for connections
6. **Combinational backward bus**: delay parameters are 0; squash signals are available same-cycle
7. **Bulk squash**: `squashBpuHistories()` resets BPU checkpoint tail pointer in O(1), no iterative walk
8. **Option A update**: `bpu_update_valid` + `bpu_update_done_seqnum` + `bpu_update_tid` only; BPU handles seqNum-based lookup internally
9. **SMT arbitration**: Round-robin thread selection in `@update_once`; per-thread state managed independently in `@update_ff`

> **[New Scheme]** For new CL model implementations following the Frontend spec:
>
> 10. **`bb_idx` as universal index**: Use `BasicBlockIdxWidth` (typically 8 bits) instead of
>     `SeqNumWidth` and `HistPtrWidth`. All five storage structures are indexed by `bb_idx`.
> 11. **Unified StorageManager**: Use linked-list SRAM with `alloc()`, `insert_after()`,
>     `release_head()`, `squash_to()`, `get_oldest()`, `get_by_index()`, `reset()` operations.
> 12. **O(1) squash**: `squashBpuHistories()` calls `squash_to(tid, oldest_anchor)` for all 4
>     BPU SRAMs. Background FSM frees entries over multiple cycles.
> 13. **Commit walk**: Walk `hist_buf` from `head[tid]` via `next` pointers, call `release_head()`
>     per committed entry. No seqnum comparison.
> 14. **No placeholder/insert**: `predict()` handles all prediction types including BTB-miss.
>     No `branchPlaceholder()` or `insertPredictorHistory()` calls.
> 15. **`clear_head_history`**: Case 1 reconciliation clears `bb_idx` and `bpu_history_valid`
>     on the FTQ head entry instead of calling `insertPredictorHistory()`.

---

## 10. Function-to-Signal Mapping Summary

| gem5 Function | Signals Used | Section |
|---------------|-------------|---------|
| `tick()` | All — orchestrates per-cycle processing | 2.1 |
| `checkSignalsAndUpdate(tid)` | `bc_commit_squash`, `bc_commit_pc`, `bc_mispredict_inst`, `bc_done_seqnum`, `bc_branch_taken`, `bc_decode_*`, `bc_fetch_*`, `ftq_is_full`, `ftq_is_locked`, `ftq_is_ready`, stall signals | 2.2 |
| `checkAndUpdateBPUSignals(tid)` | `bc_commit_*`, `bc_decode_*`, `bc_fetch_*` + BPU squash/update signals | 2.2, 2.11, 3.4.2, 3.4.3 |
| `generateFetchTargets(tid, status_change)` | `bpu_btb_lookup_*`, `bpu_predict_*`, `bpu_btb_get_inst_*`, `bac_to_ftq`, `ftq_is_full` | 2.3 |
| `predict(tid, inst, ft, pc)` | `bpu_predict_req_valid`, `bpu_predict_pc`, `bpu_predict_tid`, `bpu_predict_inst`, `bpu_predict_req_branch_type`, `bpu_predict_seqnum` (~~replaced by `bpu_predict_bb_idx`~~) → `bpu_predict_resp_valid`, `bpu_predict_taken`, `bpu_predict_target`, `bpu_predict_hist_ptr` (~~eliminated — `bb_idx` known at request time~~) | 2.4 |
| `updatePreDecode(tid, seqNum, inst, pc, ft)` | `bpu_squash_history_*` (~~per-entry~~ → `squash_history_req` with `oldest_anchor`), ~~`bpu_insert_history_*`~~ (**eliminated**), ~~`bpu_placeholder_*`~~ (**eliminated**), `bpu_predict_*`, `ftq_lock_valid`, `ftq_clear_head_history_valid` (**new scheme**) | 2.5 |
| `updatePC(inst, fetch_pc, ft)` | `updatepc_req_valid`, `updatepc_inst_pc`, `updatepc_inst_is_control`, `updatepc_inst_is_microop`, `updatepc_inst_is_last_microop`, `updatepc_inst_seqnum`, `updatepc_inst_branch_type`, `updatepc_inst_static_inst`, `updatepc_inst_size`, `updatepc_fetch_pc`, `updatepc_ft_ptr` → `updatepc_pred_taken`, `updatepc_next_pc`, `updatepc_pred_target`, `updatepc_ft_consumed`. Internal to Fetch stage. | 2.6, 3.7 |
| `squashBpuHistories(tid)` | `bpu_squash_history_valid`, `bpu_squash_history_tid`, `bpu_squash_history_anchor` (~~per-entry~~ → `bpu_squash_history_oldest_anchor` in new scheme) | 2.7.1 |
| `squash(new_pc, tid)` | `ftq_squash_valid`, `bacPC` update | 2.7.2 |
| `bacResteer(new_pc, tid)` (Fetch → BAC) | `bac_resteer_req_valid`, `bac_resteer_req_pc`, `bac_resteer_req_tid`, `bac_resteer_req_invalidate_ftq` → `bac_resteer_ack` | 3.6 |
| `clearStates(tid)` | `ftq_reset_valid`, `bacPC` update, stall clears | 2.10 |
| `drainStall(tid)` | Sets `stalls[tid].drain = true` | 2.9 |
| `deactivateThread(tid)` | `deactivate_thread[tid]` | 3.5, 7.10 |

---

*End of specification.*

---

## Appendix A: Review Issue Resolutions

### A.1 CRITICAL BAC-C1: Critical path budget for `requiresBTBHit=true` mode

**Issue:** BTB lookup, RAS access, and target mux must all complete in a single
cycle when `requiresBTBHit=true`. Recommend pipelining BTB+RAS over 2 cycles
or parallel RAS access.

**Validation:** **VALID.** The C++ code at [bac.cc:640-678](file:///home/cp/gem5/src/cpu/o3/bac.cc#L640-L678)
shows the serial dependency: `BTBValid()` → `BTBGetInst()` → `predict()`
(which internally accesses RAS and direction predictor). When
`requiresBTBHit=true`, the RAS cannot be accessed until the BTB confirms the
branch type. The spec already documented the timing budget (460–720 ps) in
Section 5.3 but did not provide explicit mitigation strategies.

**Change:** Added a "Critical path mitigation for `requiresBTBHit=true` mode"
note to Section 5.3 with three ranked strategies: (1) parallel RAS access
(speculatively read RAS for all candidate PCs), (2) two-cycle pipelined
BTB+RAS, (3) `requiresBTBHit=false` mode with pre-decode.

### A.2 SIGNIFICANT BAC-S1: `squashBpuHistories()` O(FTQSize) latency

**Issue:** 16–32 iterations of combinational logic per squash. Recommend
bulk-clear or background drain.

**Validation:** **VALID.** The C++ code at [bac.cc:463-481](file:///home/cp/gem5/src/cpu/o3/bac.cc#L463-L481)
shows `ftq->forAllBackward()` iterating over all FTQ entries, calling
`bpu->squashHistory()` for each. Each call modifies BPU checkpoint state that
the next call depends on, creating O(FTQSize) combinational logic depth. The
spec already had a "Hardware optimization — bulk squash" note but did not
mention the combinational logic depth concern or the background drain
alternative.

**Change:** Updated the "Hardware optimization — bulk squash" note in
Section 2.7.1 to clarify the combinational logic depth issue (not just cycle
count) and added an "Alternative — background drain" option for BPU
implementations that cannot support pointer-based checkpoint reset.

### A.3 SIGNIFICANT BAC-S2: `bac_resteer_ack` timing contradicts squash latency

**Issue:** `bacResteer()` takes effect immediately but squash processing takes
one cycle. Clarify whether `bacResteer()` immediately gates
`generateFetchTargets()`.

**Validation:** **VALID.** The C++ code shows that `bacResteer()` writes
`toBAC->fetchInfo[tid].squash = true` at [fetch.cc:766](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L766),
which BAC reads on the **next** cycle via the time buffer wire. During the
gap cycle, BAC may still be in `Running` state and generate fetch targets from
the stale PC. However, `checkSignalsAndUpdate()` is called before
`generateFetchTargets()` in `tick()` ([bac.cc:516-521](file:///home/cp/gem5/src/cpu/o3/bac.cc#L516-L521)),
so if the squash signal is visible, BAC transitions to `Squashing` and skips
fetch target generation.

**Change:** Added a "Stale-target window" section to Section 3.6 that
documents the one-cycle gap, explains the C++ execution order that limits the
window, and recommends making `bac_resteer_req_valid` a combinational signal
that immediately gates `generateFetchTargets()` in hardware implementations.

### A.4 SIGNIFICANT BAC-S3: Dual-path redirect ambiguity in decoupled mode

**Issue:** Both Fetch and BAC may redirect simultaneously in decoupled mode.
Need explicit arbitration.

**Validation:** **PARTIALLY VALID.** The C++ code resolves this through
execution order: `checkSignalsAndUpdate()` runs before
`generateFetchTargets()` in `tick()`, and the priority-ordered if/else-if
chain in `checkAndUpdateBPUSignals()` ensures Commit > Decode > Fetch squash
priority. There is no actual ambiguity in the C++ implementation, but the
spec did not document this arbitration explicitly.

**Change:** Added Section 2.7.3.1 "Redirect Arbitration in Decoupled Mode"
with an arbitration rules table covering all simultaneous-redirect scenarios
and the key invariant that `generateFetchTargets()` only runs when
`bacStatus[tid] == Running`.

### A.5 MINOR BAC-M1: `checkStall(tid)` does not enumerate specific signals

**Issue:** The `Blocked` state entry condition `checkStall(tid)` does not
enumerate the specific signals that constitute a "BPU stall."

**Validation:** **VALID.** The C++ code at [bac.cc:242-258](file:///home/cp/gem5/src/cpu/o3/bac.cc#L242-L258)
shows `checkStall()` checks two boolean flags: `stalls[tid].fetch` and
`stalls[tid].bpu`. The spec's Section 2.9 listed these flags but did not
explain what conditions set `stalls[tid].bpu` or distinguish it from
`stalls[tid].drain`.

**Change:** Added a "`checkStall(tid)` decomposition" table to Section 2.9
that enumerates each signal, its source, and its description. Added a note
that `stalls[tid].drain` is checked separately at a higher priority level.

### A.6 MINOR BAC-M2: `bac_resteer` signal not in top-level spec interface bundle

**Issue:** The `bac_resteer` signal bundle was not listed in the top-level
spec's interface signal bundle section.

**Validation:** **RESOLVED.** The top-level spec now defines `bac_resteer` at
Section 3.3.22a with a full signal table, protocol description, and timing
diagram. The `backward_control` bus (Section 3.2.1) still carries
`bc_fetch_squash` / `bc_fetch_next_pc` for backward compatibility, but
hardware implementations should use `bac_resteer` exclusively.

**Change:** Added a "Top-level spec cross-reference" note to Section 3.6
documenting that `bac_resteer` is now defined in the top-level spec at
Section 3.3.22a. Also added the `bac_resteer_*` ↔ `bc_fetch_squash`/`bc_fetch_next_pc`
mapping to the cross-reference table in Section 3.4.6.

### A.7 MINOR BAC-M3: Signal naming inconsistency between BAC spec and top-level spec

**Issue:** Signal naming inconsistency between BAC block spec and top-level
spec.

**Validation:** **VALID.** The spec already had a cross-reference table in
Section 3.4.6, but it was missing several naming differences:
`bpu_squash_history_anchor` (previously `BPUHistIdxWidth`, now aligned to `HistPtrWidth`),
`bpu_insert_history_ptr` (previously `BPUHistIdxWidth`, now aligned to `HistPtrWidth`),
`bpu_placeholder_resp_hist` (now present in parent spec), and the
`bac_resteer_*` vs `bc_fetch_squash`/`bc_fetch_next_pc` mapping.

**Change:** Added four missing rows to the cross-reference table in
Section 3.4.6 documenting these naming inconsistencies.

### A.8 MINOR BAC-M4: Coupled-mode `checkAndUpdateBPUSignals()` behavior needs separate section

**Issue:** Coupled-mode behavior is documented inline within Section 2.2 but
could benefit from a separate section.

**Validation:** **VALID.** The coupled-mode behavior was documented in a
callout box within Section 2.2 and in the coupled-mode `tick()` pseudocode.
The behavior is distinct enough (no FTQ, no state transitions, different
signal processing) to warrant a dedicated section.

**Change:** Added Section 2.11 "Coupled-Mode BPU Signal Processing" with a
complete signal processing order table and key differences from decoupled
mode. Updated the function-to-signal mapping table (Section 10) to reference
Section 2.11.

### A.9 Kimi: Thread status enum should be documented with state transition diagram

**Issue:** The thread status enum should be documented with a state transition
diagram.

**Validation:** **VALID.** The spec had an ASCII FSM diagram and transition
table in Section 4.1, but the diagram was incomplete — it did not show all
transitions (e.g., drain stall from any state to Idle, Blocked from Running,
Idle/Blocked to Running via ftq->isReady()).

**Change:** Added a "Complete state transition diagram" to Section 4.1 that
shows all transitions including drain stall, checkStall, and the
Idle/Blocked→Running path.

### A.10 Kimi: FTQLocked state handling could benefit from explicit timing diagram

**Issue:** `FTQLocked` state handling could benefit from an explicit timing
diagram showing the lock→unlock sequence.

**Validation:** **VALID.** The spec described the lock/unlock sequence
textually in Sections 2.5 and 2.10 but did not provide a timing diagram
showing the cycle-by-cycle behavior.

**Change:** Added an "FTQLocked timing diagram" to Section 4.1 showing the
cycle-by-cycle progression from Running → FTQLocked → Running, including
the updatePreDecode() lock trigger, the multi-cycle halt, and the
bacResteer()/clearStates() unlock path.

### A.11 CRITICAL BAC-C2: `bacResteer` lacks formal signal bundle definition

**Issue:** `bacResteer` is described as a registered interface but does not
define a formal signal bundle with field widths. Need to check the C++ code
to understand what data `bacResteer()` passes and define the signal bundle.

**Validation:** **VALID.** The C++ `bacResteer()` at
[fetch.cc:762-770](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L762-L770)
writes two fields to the backward bus:
1. `toBAC->fetchInfo[tid].squash = true` — the redirect request signal (1 bit)
2. `set(toBAC->fetchInfo[tid].nextPC, new_pc)` — the new PC (PCStateWidth)

It also calls `ftq->invalidate(tid)` as a side effect. The `toBAC` wire uses
`timeBuffer->getWire(0)` ([fetch.cc:258](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L258)),
meaning 0-cycle delay in gem5 (same-cycle visibility). The `FetchComm` struct
([comm.hh:115-121](file:///home/cp/gem5/src/cpu/o3/comm.hh#L115-L121)) also
contains a `bool block` field that is never written by any stage — dead code.

The existing spec Section 3.6 had a signal bundle table but was missing the
**Timing** column that other interface tables include, and lacked field-width
provenance details mapping each signal to its C++ source.

**Change:** Updated Section 3.6 signal bundle table to include a Timing
column with gem5 wire delay provenance, added per-signal C++ source mapping,
noted that `bac_resteer_req_invalidate_ftq` is always `1` in current C++ code,
added total bundle width calculation, and documented the dead `block` field
in `FetchComm`.

### A.12 MEDIUM BAC-S4: `wroteToTimeBuffer` is dead code

**Issue:** `wroteToTimeBuffer` is set but never read in the C++ code.

**Validation:** **VALID.** Codebase search confirms:
- Declared at [bac.hh:366](file:///home/cp/gem5/src/cpu/o3/bac.hh#L366)
- Initialized to `false` at [bac.cc:81](file:///home/cp/gem5/src/cpu/o3/bac.cc#L81)
- Set to `true` at [bac.cc:733](file:///home/cp/gem5/src/cpu/o3/bac.cc#L733)
- Reset to `false` at [bac.cc:169](file:///home/cp/gem5/src/cpu/o3/bac.cc#L169)
- **Never read** for functional purposes

The actual activity tracking uses the local `activity` variable in `tick()`
([bac.cc:505](file:///home/cp/gem5/src/cpu/o3/bac.cc#L505)). The spec
already documented this in Section 7.7.

**Change:** Updated Section 7.7 to include the `resetStage()` reset location
and clarify that the variable is never read in any method (not just `tick()`).

### A.13 MEDIUM BAC-S5: `stalls[tid].bpu` is never set in C++

**Issue:** The `stalls[tid].bpu` stall condition is declared in `bac.hh` but
never actually set to `true` in `bac.cc`.

**Validation:** **VALID.** Codebase-wide search confirms:
- `stalls[tid].bpu` is only ever assigned `false` at
  [bac.cc:155](file:///home/cp/gem5/src/cpu/o3/bac.cc#L155) (in `clearStates()`)
- No assignment of `stalls[...].bpu = true` exists anywhere in the codebase
- Similarly, `stalls[tid].fetch` is only ever assigned `false` at
  [bac.cc:153](file:///home/cp/gem5/src/cpu/o3/bac.cc#L153) — also never set to `true`
- The `FetchComm::block` field ([comm.hh:117](file:///home/cp/gem5/src/cpu/o3/comm.hh#L117)),
  which could have been the intended mechanism for Fetch→BAC stall signaling,
  is also never written

**Consequence:** The `Blocked` thread status is unreachable — `checkStall()`
always returns `false`. The only functional stall source is `stalls[tid].drain`,
set by `drainStall()`.

**Change:** Added Section 7.8 documenting `stalls[tid].bpu` and
`stalls[tid].fetch` as dead code, with the consequence that the `Blocked`
state is unreachable. Recommended that hardware implementations retain these
stall mechanisms (they represent valid back-pressure scenarios) but noted that
the C++ code must be updated to actually set these flags.

### A.14 MEDIUM BAC-S6: Multi-branch `bpu->predict()` in `updatePreDecode()` requires registered timing

**Issue:** The `bpu->predict()` call in the multi-branch microcoded path of
`updatePreDecode()` should be documented as requiring registered (multi-cycle)
timing in hardware, not combinational.

**Validation:** **VALID.** The C++ code at
[bac.cc:833-849](file:///home/cp/gem5/src/cpu/o3/bac.cc#L833-L849) shows:

```cpp
if (inst->isMicroop() && !inst->isLastMicroop() && (hist == nullptr)) {
    squashBpuHistories(tid);     // line 840
    ftq->lock(tid);              // line 846
    bpu->predict(inst, ft->ftNum(), pc, tid, hist);  // line 849
}
```

The FTQ is locked **before** the prediction call (line 846). Once locked,
BAC transitions to `FTQLocked` and halts fetch target generation. The
prediction result is consumed only after the FTQ is unlocked via
`bacResteer()`/`clearStates()`, which occurs at least one cycle later.
Therefore, the prediction does not need to complete within the Fetch stage's
combinational boundary — its latency is hidden by the FTQLocked state.

The previous spec classified this as "Combinational (critical)," which would
require the full BPU prediction latency (BTB lookup + direction predictor +
RAS + target mux) to fit within the Fetch stage's combinational path. This
is unnecessarily restrictive for hardware.

**Change:** Updated the timing classification of `bpu->predict()` in
`updatePreDecode()` from "Combinational (critical)" to "Registered
(non-critical)" in Section 2.5's timing table. Added detailed justification
explaining why the FTQ lock makes registered timing safe. Updated the
summary paragraph to state all four BPU operations in `updatePreDecode()`
can be registered.

### A.15 DS/GLM-S1/Kimi: `updatePC()` combinational timing budget not quantified

**Issue:** The `updatePC()` combinational interface lacks a quantified timing
budget for both the BPU prediction path (coupled mode) and the non-BPU
portions (instruction classification, PC advance, FTQ exit check).

**Validation:** **VALID.** The C++ code at [bac.cc:903-971](file:///home/cp/gem5/src/cpu/o3/bac.cc#L903-L971)
shows that in coupled mode, `updatePC()` calls `bpu->predict()` directly
(line 925), which is a combinational call on Fetch's critical path. The
spec documented `updatePC()` as "combinational within Fetch stage" in
Section 2.6 and Section 7.2 but did not provide a quantified timing budget.
The existing Section 5.3 timing budget covered only the decoupled-mode BTB
scan path, not the `updatePC()` path.

**Change:** Added a "Combinational timing budget for `updatePC()`" table to
Section 2.6 with per-stage timing decomposition for both coupled and
decoupled modes. The coupled-mode branch path totals 405–600 ps (may not
close timing at 3 GHz), while the decoupled-mode path totals 35–70 ps
(all BPU operations registered). Added a note recommending registered BPU
prediction for coupled mode if timing cannot be closed.

### A.16 GLM-L1: FSM diagram does not visually distinguish unreachable `Blocked` state

**Issue:** The FSM diagram in Section 4.1 shows `Blocked` as a regular state
without indicating it is unreachable in the current C++ implementation.

**Validation:** **VALID.** The spec already documents in Section 7.8 that
`stalls[tid].fetch` and `stalls[tid].bpu` are never set to `true`, making
`Blocked` unreachable. However, the FSM diagram did not reflect this.

**Change:** Updated the FSM diagram in Section 4.1 to use double-line
borders (`===========`) for the `Blocked` state and added a footnote
marking it as "UNREACHABLE in current C++" with a cross-reference to
Section 7.8. Retained the state in the diagram since hardware
implementations should support it.

### A.17 GLM-L2: `status_change` flag semantics could be clearer

**Issue:** The `status_change` flag's purpose is not immediately clear from
the existing documentation.

**Validation:** **PARTIALLY VALID.** The spec already had a detailed
callout about `status_change` semantics in Section 2.1, but it lacked a
concise purpose statement at the beginning.

**Change:** Added a summary sentence to the `status_change` callout:
"Its sole purpose is to gate the call to `updateBACStatus()` at the end of
`tick()` — if no status changed, the global `Active`/`Inactive` stage
status does not need re-evaluation."

### A.18 GLM-L3: `bacToFetchDelay` parameter listed but unused

**Issue:** `bacToFetchDelay` is listed in the Design Parameters table but
is unused, which could confuse hardware designers.

**Validation:** **ALREADY DOCUMENTED.** The spec already marks this
parameter as "unused — `toFetch` wire is dead code; see Section 7.1" in
the Design Parameters table (Section 6). The `toFetch` wire dead code is
fully documented in Section 7.1. No change needed.

### A.19 GLM-L4: `alignToCacheBlock()` utility function not documented

**Issue:** The `alignToCacheBlock()` utility function in `bac.hh` is dead
code but not documented in the spec.

**Validation:** **VALID.** The `alignToCacheBlock(Addr addr)` method at
[bac.hh:420-424](file:///home/cp/gem5/src/cpu/o3/bac.hh#L420-L424)
computes `addr & ~(cacheBlkSize - 1)` but is never called anywhere in the
codebase. The spec did not mention it.

**Change:** Added Section 7.9 documenting `alignToCacheBlock()` as dead
code with a hardware recommendation to omit it.

### A.20 GLM-L5: `deactivateThread()` empty method not documented

**Issue:** The `deactivateThread()` method is an empty function in BAC but
is called from the CPU. This should be documented.

**Validation:** **VALID.** The `deactivateThread(ThreadID tid)` method at
[bac.hh:182](file:///home/cp/gem5/src/cpu/o3/bac.hh#L182) is an empty
function (`{}`). It is called from `CPU::deactivateThread()` at
[cpu.cc:494](file:///home/cp/gem5/src/cpu/o3/cpu.cc#L494) but performs
no action. The spec did not mention it.

**Change:** Added Section 7.10 documenting `deactivateThread()` as an
empty method with a hardware recommendation to implement a proper
deactivation signal that clears thread state.

### A.21 GLM-L6: Priority 2 non-exclusivity not reflected in main priority table

**Issue:** The main priority table in Section 2.2 does not clearly indicate
that Priority 2 (commit `doneSeqNum`) is non-exclusive.

**Validation:** **VALID.** The spec had a detailed note about Priority 2
non-exclusivity below the priority table, but the table row itself did not
annotate this property.

**Change:** Added "**Non-exclusive:** does not return early; falls through
to lower-priority checks." to Priority 2's Action column in the main
priority table.

### A.22 Kimi: Missing `updatePC()` combinational interface signal specification

**Issue:** `updatePC()` is described in pseudocode but lacks a formal signal
bundle definition with widths, directions, and timing like other interfaces.

**Validation:** **VALID.** The spec described `updatePC()` in Section 2.6
with pseudocode and noted it as "combinational within Fetch stage" in
Section 7.2, but did not define it as a formal interface with signal
widths and directions. This is a significant gap for hardware
implementation since `updatePC()` is the primary interface between Fetch
and BAC's PC calculation logic.

**Change:** Added Section 3.7 "Fetch ↔ BAC: `updatePC` Combinational
Interface" with complete request and response signal tables (11 request
signals, 4 response signals), interface width calculations, coupled vs.
decoupled mode differences, and timing classification. Updated the
Function-to-Signal Mapping table (Section 10) to reference Section 3.7.

### A.23 Kimi: No hardware resource usage guidance

**Issue:** The spec lacks hardware resource usage estimates for area and
gate count planning.

**Validation:** **VALID.** The spec had area/power discussion for the BTB
scan in Section 2.3 but no dedicated resource usage section covering
storage, combinational logic, and scaling guidance.

**Change:** Added Section 8 "Hardware Resource Usage Guidance" with four
subsections: (8.1) Storage Resources (~1.4 KB dominated by FTQ),
(8.2) Combinational Logic Resources (~1,900–2,100 gates excluding BPU),
(8.3) BPU Resources (~53 KB external to BAC), and (8.4) Design Scaling
Guidance with parameter-specific recommendations.

### A.24 DS: `bacStatus[tid]` read-modify-write hazard not documented

**Issue:** `bacStatus[tid]` is written in multiple places within a single cycle (`checkSignalsAndUpdate()`, `generateFetchTargets()`, `squash()`). In hardware, these concurrent writes must be resolved by a priority encoder, but the spec did not document this requirement.

**Validation:** **VALID.** The C++ code writes `bacStatus[tid]` in:
- `checkSignalsAndUpdate()` at [bac.cc:391,396,405,413,419,427,435,443,454](file:///home/cp/gem5/src/cpu/o3/bac.cc#L391) (priorities 5–13)
- `squash()` at [bac.cc:493](file:///home/cp/gem5/src/cpu/o3/bac.cc#L493) (sets `Squashing`)
- `generateFetchTargets()` at [bac.cc:753](file:///home/cp/gem5/src/cpu/o3/bac.cc#L753) (sets `FTQFull`)

The sequential if/else-if chain in C++ naturally resolves to priority-based semantics. In hardware, a priority-encoded multiplexer is needed.

**Change:** Added a "Hardware note — `bacStatus[tid]` write arbitration" callout to Section 4.1 documenting the priority encoder requirement and the write source priority order.

### A.25 DS: Parallel RAS access area cost not quantified

**Issue:** The parallel RAS access mitigation strategy for `requiresBTBHit=true` mode mentions "N additional RAS read ports" but does not quantify the area cost, making it difficult for hardware designers to evaluate the trade-off.

**Validation:** **VALID.** The spec's Section 5.3 mitigation strategy 1 stated the cost qualitatively ("feasible for fixed-length ISAs (N=8) but may be prohibitive for variable-length ISAs (N=32–64)") but provided no area estimates.

**Change:** Added an "Area cost estimate" paragraph to mitigation strategy 1 in Section 5.3 with quantitative estimates: ~8 KB for N=8 (fixed-length ISA) via SRAM replication, ~32 KB for N=32 (variable-length ISA), and a banked multi-port alternative at ~2–3× single-ported RAS (~2–3 KB for N=8).

### A.26 GLM: `actuallyTaken` write-back mechanism underspecified

**Issue:** The FTQ metadata SRAM must support single-field write for Commit's `actuallyTaken` updates, but the write-back protocol (when, which entry, how identified, timing) was not fully specified.

**Validation:** **VALID.** The spec's Section 3.4.2.1 had a brief note about the write-back requirement but did not detail the protocol. The C++ code at [bac.cc:306-327](file:///home/cp5/gem5/src/cpu/o3/bac.cc#L306-L327) shows that `actuallyTaken` is only needed for corrective squash (mispredict), and the BPU's `update()` method reads it from its internal `PredictorHistory` entry rather than from an explicit signal.

**Change:** Added a "Write-back protocol" subsection to the `actuallyTaken` note in Section 3.4.2.1 with four numbered points: (1) when the write occurs, (2) how the FTQ entry is identified (seqNum matching), (3) write port requirements (single-bit write-enable or separate SRAM), and (4) timing classification (non-critical, registered).

### A.27 MM: `FTQ_depth >= BPU_latency * maxFTPerCycle` lacks numerical example

**Issue:** The FTQ depth sizing formula is stated but not illustrated with a concrete numerical example, making it harder for designers to apply.

**Validation:** **VALID.** The spec's Section 5.3 stated the formula but did not provide an example.

**Change:** Added a "Numerical example" paragraph to Section 5.3 with a worked example: 2-cycle BPU latency, `maxFTPerCycle=1`, minimum 2 entries, practical minimum 6 entries (including Fetch consumption latency), typical 16–32 entries.

### A.28 MM: `bac_to_bpu` signal timing classification table missing

**Issue:** The spec lacks an explicit signal-by-signal timing classification table (registered vs. combinational) for the BPU interface, making it necessary to infer timing from scattered notes.

**Validation:** **VALID.** The spec had a brief textual classification in Section 3.4 ("Critical path: prediction; Non-critical: update/squash") but no formal table mapping each signal group to its timing class.

**Change:** Added a "Signal timing classification summary" table to Section 3.4 with 10 rows covering all signal groups (`bpu_predict_*`, `bpu_btb_*`, `bpu_update_*`, `bpu_squash_*`, `bpu_squash_history_*`, `bpu_insert_history_*`, `bpu_placeholder_*`), their interface sections, timing classifications, and rationales.

### A.29 MM: `drain()` vs `trap()` ordering not specified

**Issue:** When both a drain signal and a trap squash arrive in the same cycle, the spec does not specify which takes priority.

**Validation:** **VALID.** The C++ code at [bac.cc:374-461](file:///home/cp/gem5/src/cpu/o3/bac.cc#L374-L461) shows that `checkAndUpdateBPUSignals()` (which processes commit squash, including traps) is called before the drain check in `checkSignalsAndUpdate()`. Therefore, commit squash (trap) takes priority over drain. In practice, drain and trap are unlikely to arrive simultaneously (drain occurs after ROB empties; traps occur while ROB has entries), but the priority ordering handles the corner case.

**Change:** Added a "Drain vs. trap ordering" callout to Section 2.2 documenting that commit squash (including trap) takes priority over drain, with C++ code references and rationale.

### A.30 MM: `BranchPlaceholder` reuse path not clarified

**Issue:** The spec should clarify whether the `bp_history` from `branchPlaceholder()` is later overwritten by a real `bpu->predict()` call, and what happens if the branch is later found to be not-taken.

**Validation:** **VALID.** The C++ code at [bac.cc:855-878](file:///home/cp/gem5/src/cpu/o3/bac.cc#L855-L878) shows that the placeholder history is inserted into the BPU's main history queue via `bpu->insertPredictorHistory()` and is **not** overwritten by a subsequent `bpu->predict()` call. If the branch is taken/unconditional, Decode/Commit will squash and correct via `bpu->squash()`. If not-taken, the placeholder is committed normally via `bpu->update()`. The `takenOnlyHistory=true` mode ensures not-taken placeholders do not corrupt the global history register.

**Change:** Added a "Placeholder history lifecycle" callout to Section 2.5 documenting the full lifecycle: allocation, insertion into `predHist`, correction via squash if wrong, normal commit if correct, and the role of `takenOnlyHistory` mode.

### A.31 MM: Non-control mispredict BPU handling not explicit

**Issue:** The spec should clarify what happens to BPU state when a non-control instruction causes a mispredict (e.g., a store that triggers a fault).

**Validation:** **VALID.** The C++ code at [bac.cc:306-327](file:///home/cp/gem5/src/cpu/o3/bac.cc#L306-L327) shows that when `mispredictInst->isControl() == false`, the BPU performs a simple squash (`bpu->squash(doneSeqNum, tid)`) without direction/target correction. The spec's priority 1 row mentioned "Otherwise: simple squash" but did not explicitly identify the non-control mispredict scenario.

**Change:** Added a "Non-control mispredict handling" callout to Section 2.2 documenting the scenario, the BPU action (simple squash without RAS correction), the C++ code reference, and the hardware signal mapping (`bpu_squash_type=Simple`).

### A.32 MM: `squashBpuHistories()` cross-reference to BPU spec not explicit

**Issue:** The BAC spec says "BPU history valid" is cleared by `squashBpuHistories()` but does not explicitly state that this is the same function the BPU spec describes for iterating backward over FTQ entries.

**Validation:** **VALID.** The spec's Section 2.7.1 documented the iteration order and the per-entry `bpu->squashHistory()` calls, but did not explicitly cross-reference the BPU spec's definition of `squashHistory()`. This could lead to confusion about whether BAC's `squashBpuHistories()` and the BPU spec's backward iteration are the same operation.

**Change:** Added a "Cross-reference to BPU spec" callout to Section 2.7.1 explicitly stating that BAC's `squashBpuHistories()` is the same operation as the BPU spec's backward iteration, clarifying the division of authority (BPU spec defines per-entry `squashHistory()` behavior; BAC spec defines iteration order and ordering invariant).

### A.33 MM: Priority 2 non-exclusivity hardware ordering constraint not documented

**Issue:** When priority 2 (commit `doneSeqNum` training update) co-occurs with a priority 3/4 squash in the same cycle, the `bpu_update_*` signals must be latched into the BPU's commit pipeline before the squash takes effect on `predHist`. Otherwise, the trained entry could itself be squashed if its `seqNum` were younger than the squash point. The spec noted that training and squash "target different parts of the BPU" but did not document this hardware ordering constraint.

**Validation:** **VALID.** The C++ code at `bac.cc:289-372` processes `bpu->update()` before the squash in the sequential if/else-if chain, and the `seqNum` ordering invariant (commit `doneSeqNum` is always older than the squash point) guarantees safety. In hardware, this invariant must be explicitly preserved — either by processing `bpu_update_*` in an earlier pipeline stage than `bpu_squash_*`, or by relying on the `seqNum` ordering to ensure the update entry is not affected by the squash.

**Change:** Added a "Hardware ordering constraint" paragraph to the priority exclusivity note in Section 2.2, documenting the `bpu_update_*` before `bpu_squash_*` ordering requirement and the `seqNum` ordering invariant that guarantees safety.

### A.34 MM: Coupled-mode activity flag behavior not documented

**Issue:** In coupled mode, the `activity` flag is never set in BAC's `tick()`, so `cpu->activityThisCycle()` is never called from BAC. The spec did not document this behavior, which is relevant for hardware implementations that need to drive an activity signal.

**Validation:** **VALID.** The C++ code at `bac.cc:532-539` shows that in coupled mode, `tick()` only calls `checkAndUpdateBPUSignals(tid)` and forces `bacStatus[tid] = Idle`. The `activity = true` line (`bac.cc:521`) is only reached when `bacStatus[tid] == Running` in the decoupled-mode path, which never occurs in coupled mode. The active forward pipeline (Fetch, Decode, etc.) calls `cpu->activityThisCycle()` independently.

**Change:** Added a "Coupled-mode activity flag" callout to Section 2.1 documenting that the `activity` flag is never set in coupled mode and that hardware implementations should still drive an activity signal but the responsibility moves to Fetch.

### A.35 DS/GLM-R1: Section 7.1 mode attribution error

**Issue:** Section 7.1 says "Backward bus via Fetch's `bacResteer()` (coupled mode)" but `bacResteer()` is only used in decoupled mode.

**Validation:** **VALID.** The C++ code at [fetch.cc:762-770](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L762-L770) shows `bacResteer()` writes to the backward bus, which is only processed by BAC in decoupled mode (coupled mode forces `bacStatus[tid] = Idle` and does not call `squashBpuHistories()` or `squash()`). In coupled mode, Fetch handles PC redirection internally without calling `bacResteer()`.

**Change:** Changed "(coupled mode)" to "(decoupled mode)" in Section 7.1.

### A.36 DS/GLM-R2: `bpu_history_valid` missing from FTQ Metadata Storage Structure

**Issue:** The FTQ spec lists `bpu_history_valid` (1 bit) as a per-entry field, but the BAC spec's FTQ Metadata Storage Structure table (Section 3.4.2.1) does not include it.

**Validation:** **VALID.** The C++ code at [bac.cc:475-478](file:///home/cp/gem5/src/cpu/o3/bac.cc#L475-L478) shows `ft->bpuHistory` is checked for non-null before calling `bpu->squashHistory()`, and set to `nullptr` after. In hardware, this is a 1-bit valid flag. The FTQ spec documents it; the BAC spec's metadata table should include it for completeness.

**Change:** Added `bpu_history_valid` (1 bit, Mandatory) to the FTQ Metadata Storage Structure table in Section 3.4.2.1, with description of write/clear semantics and usage. Updated total mandatory metadata width from ~155 to ~156 bits.

### A.37 DS/GLM-R3: Option A seqNum commit semantics clarification

**Issue:** The update interface Option A (3-signal seqNum-indexed SRAM) does not clarify whether it commits all entries `<= doneSeqNum` (matching gem5) or only the exact seqNum entry.

**Validation:** **VALID.** The C++ code at [bpred_unit.cc](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc) shows `update(doneSeqNum, tid)` iterates `predHist` from the back, committing all entries with `seqNum <= doneSeqNum` — multiple entries per call, not just one. The Option A description should clarify this.

**Change:** Added "Option A commit semantics" paragraph to Section 3.4.2, documenting that the BPU internally commits all checkpoint entries with `seqNum <= bpu_update_seqnum`, matching gem5's `update()` behavior.

### A.38 DS/GLM-R4: Multi-cycle BPU `target_set` flag deferral

**Issue:** In the multi-branch microcoded path of `updatePreDecode()`, the `target_set` flag is set immediately in C++ but must be deferred for multi-cycle BPU implementations.

**Validation:** **VALID.** The C++ code at [bac.cc:849-850](file:///home/cp/gem5/src/cpu/o3/bac.cc#L849-L850) sets `target_set = true` immediately after `bpu->predict()`. At [bac.cc:891-897](file:///home/cp/gem5/src/cpu/o3/bac.cc#L891-L897), the `target_set` flag controls PC update. In a multi-cycle BPU, the prediction result (and thus `target_set`) would not be available in the same cycle. The FTQ lock ensures BAC is halted, so the deferred response is safe.

**Change:** Added "Multi-cycle BPU note" to the multi-branch microcoded case in Section 2.5's case table, documenting that the `target_set` flag must be queued and the PC update deferred when the BPU pipeline is multi-cycle.

### A.39 DS/GLM-R5: BTB SRAM access time constraint

**Issue:** The timing budgets assume single-cycle SRAM access for BTB/RAS. Large BTBs (>2K entries) may require 2-cycle SRAM access, breaking the 1-cycle critical path assumption.

**Validation:** **VALID.** The timing budgets in Section 5.3 are hardware estimates assuming SRAM access < 300 ps. For large BTBs, SRAM access time increases with array size. This constraint should be documented.

**Change:** Added "BTB SRAM access time constraint" note to Section 5.3, documenting the single-cycle SRAM access assumption and the requirement to verify timing or use the two-cycle pipelined BTB+RAS approach for large BTBs.

### A.40 DS/GLM-R6: `updatepc_pred_target` vs. `updatepc_next_pc` semantic distinction

**Issue:** In the `updatePC` response signals, `updatepc_pred_target` and `updatepc_next_pc` may carry the same value, but they have different semantic meanings that should be documented for hardware implementations.

**Validation:** **VALID.** The C++ code at [bac.cc:934](file:///home/cp/gem5/src/cpu/o3/bac.cc#L934) sets both to `fetch_pc` after prediction, but semantically `updatepc_next_pc` is for PC advancement while `updatepc_pred_target` is for branch target storage. In hardware with registered BPU responses, these values may arrive in different cycles.

**Change:** Added a "Note on `updatepc_pred_target` vs. `updatepc_next_pc`" callout to Section 3.7 documenting the semantic distinction and usage guidance.

### A.41 DS/GLM-R7: `bac_resteer_ack` tied to state transition

**Issue:** The ack protocol assumes one-cycle `Squashing` transient. If bulk squash or other recovery extends the `Squashing` state, the ack timing must be correspondingly delayed.

**Validation:** **VALID.** The C++ code shows `Squashing` → `Running` in one cycle, but hardware implementations using bulk squash or background drain may extend this. The ack should be tied to the actual state transition, not a fixed cycle count.

**Change:** Added clarification to Section 3.6 that `bac_resteer_ack` is asserted when BAC transitions from `Squashing` to `Running`, not on a fixed cycle count.

### A.42 DS/GLM-R8: Coupled-mode critical path as key motivation for decoupled mode

**Issue:** The coupled-mode branch path at 405–600 ps may not close timing at 3 GHz. This should be called out more prominently as a key motivation for using the decoupled frontend.

**Validation:** **VALID.** The spec mentioned this but did not emphasize it as a key design motivation. The coupled-mode timing constraint is one of the primary reasons the decoupled frontend exists.

**Change:** Updated the timing budget note in Section 2.6 to emphasize that the coupled-mode timing constraint is a "key motivation for using the decoupled frontend."

### A.43 DS/GLM-R9: Fetch squash `bpu->squash()` omission more explicit

**Issue:** The Fetch squash not calling `bpu->squash()` is a behavioral difference from Commit/Decode squashes that hardware implementers might miss. The priority table should make this more explicit.

**Validation:** **VALID.** The C++ code at [bac.cc:362-370](file:///home/cp/gem5/src/cpu/o3/bac.cc#L362-L370) shows Fetch squash calls `squashBpuHistories()` + `squash()` but not `bpu->squash()`. The priority table already notes "No `bpu->squash()` call" but could be more explicit about the behavioral difference.

**Change:** Added explicit note to priority 4 in Section 2.2 that this is a behavioral difference from priorities 1 and 3, and that hardware implementers should note Fetch squash only reverts FTQ-anchored speculative histories.

### A.44 GLM-T3: Priority encoder timing for BTB scan not documented

**Issue:** The `generateFetchTargets()` BTB scan is specified as a parallel multi-way CAM lookup in hardware, but no timing budget is given for the priority encoder that selects the first BTB hit.

**Validation:** **VALID.** The C++ code at [bac.cc:640-658](file:///home/cp/gem5/src/cpu/o3/bac.cc#L640-L658) uses a sequential scan. The hardware replacement uses a parallel CAM with a priority encoder to select the first hit. The priority encoder adds ~50–100 ps to the BTB data read path, which must be accounted for in the timing budget. The spec's Section 5.3 timing budget listed "BTB data RAM read" at 100–150 ps without including the priority encoder.

**Change:** Updated the BTB data RAM read timing budget in Section 5.3 to include the priority encoder, increasing the budget from 100–150 ps to 150–250 ps. Added a note explaining the priority encoder's contribution and its logarithmic scaling with N.

### A.45 GLM-D11: In-flight BPU predictions on `bac_resteer` redirect

**Issue:** The spec does not specify what happens to in-flight BPU predictions when a `bac_resteer` redirect arrives. In a pipelined BPU implementation, a prediction request may already be in flight.

**Validation:** **VALID.** The C++ code at [bac.cc:514-524](file:///home/cp/gem5/src/cpu/o3/bac.cc#L514-L524) shows `checkSignalsAndUpdate()` runs before `generateFetchTargets()`, so the redirect is processed first. But in a pipelined BPU, a prediction request may already be in flight when the squash arrives. The BPU's squash mechanism must cancel any pending prediction response when `bpu_squash_valid` is asserted. For Fetch-initiated redirects (priority 4), no `bpu_squash_valid` is asserted — the FTQ-anchored histories are reverted and the FTQ is flushed, so any in-flight prediction is simply discarded.

**Change:** Added an "In-flight BPU prediction handling" note to Section 2.7.3.1 documenting the BPU pipeline flush requirement on squash and the different handling for Commit/Decode vs. Fetch-initiated redirects.

### A.46 GLM-IC1: 13 priorities vs. 9 FSM transitions discrepancy

**Issue:** Section 2.2 priority table lists 13 priorities, but Section 4.1 FSM transition table lists only 9 transitions. The discrepancy is because the priority table includes sub-conditions that map to the same FSM transitions.

**Validation:** **VALID.** The 13-priority chain in `checkSignalsAndUpdate()` ([bac.cc:374-461](file:///home/cp/gem5/src/cpu/o3/bac.cc#L374-L461)) includes sub-conditions (e.g., priorities 8 and 9 both govern Running ↔ FTQLocked) that collapse into fewer distinct FSM transitions. The spec did not explain this mapping.

**Change:** Added a "Note on priority count vs. FSM transition count" to Section 4.1 explaining that the 13-priority chain maps to 9 distinct FSM transitions because some priorities are sub-conditions of the same transition.

### A.47 GLM-IC2: "at max one branch" per-FT vs. per-cycle clarification

**Issue:** Section 2.3 states "each fetch target contains at max one branch" but also describes creating multiple FTs per cycle when `maxFTPerCycle > 1`. The "at max one branch" constraint applies per-FT, not per-cycle, but this could be misread.

**Validation:** **VALID.** The C++ code at [bac.cc:603-604](file:///home/cp/gem5/src/cpu/o3/bac.cc#L603-L604) says "For simplicity each fetch target contains at max one branch." This is a per-FT constraint — the inner BTB scan loop terminates on the first BTB hit. When `maxFTPerCycle > 1`, the outer loop creates multiple FTs, each with at most one branch.

**Change:** Added a "Per-FT branch constraint" note to Section 2.3 clarifying that the "at most one branch" constraint is per-FT, not per-cycle, and explaining how multiple FTs with one branch each can be created per cycle.

### A.48 GLM-T2: Bulk squash committed tail pointer maintenance protocol

**Issue:** The bulk squash optimization mandates a "committed tail" pointer but does not specify the pointer's maintenance protocol (when advanced, when reset, width, storage).

**Validation:** **VALID.** The spec's Section 2.7.1 mentions the committed tail pointer conceptually but does not specify its maintenance protocol. The BPU's `update()` method (which processes `bpu_update_seqnum`) is the natural point to advance the committed tail, and squash is the point to reset the speculative tail to the committed tail.

**Change:** Added a "Committed tail pointer maintenance protocol" subsection to the bulk squash note in Section 2.7.1 specifying: (a) advanced on `bpu->update()` (commit), (b) reset on bulk squash, (c) width = `log2(MaxBPUHistoryDepth+1)` bits, (d) storage = single register in BPU checkpoint SRAM controller.

### A.49 GLM-R1: Cross-reference between Sections 2.2 and 2.11

**Issue:** The signal priority ordering is described in both Section 2.2 (decoupled mode, full 13-priority chain) and Section 2.11 (coupled mode, subset). No explicit cross-reference exists between the two sections.

**Validation:** **VALID.** Section 2.2's coupled-mode note references Section 2.11, but Section 2.11 does not reference back to Section 2.2 to indicate it is a subset.

**Change:** Added explicit cross-references: (1) Updated the coupled-mode note in Section 2.2 to state that the coupled-mode ordering is a subset of the full 13-priority chain; (2) Added a cross-reference note to Section 2.11 stating it is a subset of Section 2.2's priority chain.

### A.50 GLM-R4: Stronger statement about using `bac_resteer` exclusively

**Issue:** Sections 3.3.3 and 3.6 both note that `bac_resteer` supersedes the backward bus signals, but the recommendation to use `bac_resteer` exclusively could be stronger.

**Validation:** **VALID.** The spec says the backward bus signals are "redundant" but does not explicitly recommend omitting them. Hardware designers may implement both paths, adding unnecessary complexity.

**Change:** Updated Section 3.3.3's hardware implementation note to explicitly state that hardware implementations should use `bac_resteer` **exclusively** and **omit** the Fetch→BAC backward bus wires (`bc_fetch_squash`, `bc_fetch_next_pc`) entirely.

### A.51 GLM-C6: `branchesNotLastuOp` performance implication not documented

**Issue:** The `stats.branchesNotLastuOp` counter tracks non-last-microop branches but the spec does not explain the performance implication of this statistic.

**Validation:** **VALID.** The C++ code at [bac.cc:716](file:///home/cp/gem5/src/cpu/o3/bac.cc#L716) increments this counter when a branch is detected that is not the last microop. Each such occurrence triggers the FTQLocked path (minimum 3-cycle penalty). The spec lists the counter in Section 7.5 but does not explain its impact.

**Change:** Added a "Performance implication of `branchesNotLastuOp`" note to Section 7.5 documenting that this counter indicates FTQ lock frequency and the associated 3-cycle minimum penalty per occurrence.

### A.52 DS/GLM-TL1: `bac_resteer` top-level spec cross-reference update

**Issue:** The block spec's Section 3.6 states that `bac_resteer` is "not listed in the top-level spec's interface signal bundle section" and recommends the top-level spec be updated. However, the top-level spec already includes `bac_resteer` at Section 3.3.22a.

**Validation:** **PARTIALLY VALID.** The top-level spec does include `bac_resteer` at Section 3.3.22a (Fetch → BAC: `bac_resteer`), but it is not in Section 3.2.1 (`backward_control`). The block spec's cross-reference note was misleading by implying the top-level spec lacked this interface entirely.

**Change:** Updated the top-level spec cross-reference note in Section 3.6 to acknowledge that `bac_resteer` is already defined in the top-level spec at Section 3.3.22a, while noting it is not in the `backward_control` section (3.2.1). Removed the recommendation to "update the top-level spec" since it already documents this interface.

### A.53 GLM-CL4: `bacPC` shadow register visibility in resource section

**Issue:** The `bacPC` shadow register recommendation (Section 2.3 note) is critical for pipelined HW implementations but is only in a note block. The hardware resource usage section (Section 8.1) does not mention it.

**Validation:** **VALID.** The shadow register is documented in Section 2.3's "Hardware Implementation Note" but is not reflected in the storage resource table in Section 8.1. Hardware designers using Section 8.1 for area planning would miss this register.

**Change:** Updated the `bacPC[MaxThreads]` row in Section 8.1's storage resource table to include a note about the shadow register and a cross-reference to Section 2.3.

### A.54 DS/GLM-R10: Bulk squash achieves tail-to-head ordering naturally

**Issue:** The bulk squash mechanism bypasses the tail-to-head iteration order. The spec should clarify that bulk squash achieves the same ordering naturally.

**Validation:** **VALID.** The per-entry `squashHistory()` iteration goes tail-to-head (youngest first). The bulk squash resets the tail pointer to the committed tail, which discards all entries younger than the committed tail in a single operation — achieving the same effect as tail-to-head iteration without per-entry processing.

**Change:** Updated the bulk squash description in Section 2.7.1 to clarify that the bulk reset achieves the same tail-to-head ordering naturally by discarding all entries younger than the committed tail.

### A.55 DS/GLM-R11: `bpu_predict_is_branch` and `bpu_predict_req_branch_type` response signal omission rationale

**Issue:** The parent spec includes `bpu_predict_is_branch` and `bpu_predict_req_branch_type` in the BPU→BAC response, but the block spec omits them. The rationale should be documented in the response signal table, not just in the cross-reference table.

**Validation:** **VALID.** The cross-reference table (Section 3.4.6) explains the omission, but the response signal table itself (Section 3.4.1) does not. Hardware designers reading the response table may wonder why these signals are missing.

**Change:** Added a "Note on omitted `bpu_predict_is_branch` and `bpu_predict_req_branch_type` response signals" callout to Section 3.4.1, explaining the rationale for both decoupled and coupled modes.

### A.56 DS/GLM-R12: `maxFTPerCycle > 1` validation note

**Issue:** The spec notes that `maxFTPerCycle > 1` requires multi-port FTQ SRAM, but does not include a validation note that hardware designers must confirm FTQ write port bandwidth before configuring `maxFTPerCycle > 1`.

**Validation:** **VALID.** The C++ code at [bac.cc:620-757](file:///home/cp/gem5/src/cpu/o3/bac.cc#L620-L757) calls `ftq->insert()` inside a `while` loop up to `maxFTPerCycle` times. Hardware designers need to validate that the FTQ write port bandwidth supports this.

**Change:** Added a "Validation note for `maxFTPerCycle > 1`" to Section 3.1, documenting the C++ loop behavior and the requirement for hardware designers to confirm FTQ write port bandwidth.
