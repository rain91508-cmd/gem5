# FTQ (Fetch Target Queue) Block — Detailed Block-Level Specification

> **Parent spec:** `HW_Friendly_O3_Architecture_Spec.md` (top-level architecture spec)
> **gem5 reference:** `src/cpu/o3/ftq.hh`, `src/cpu/o3/ftq.cc`

---

## 1. Block Overview

### 1.1 Role in the Pipeline

The FTQ (Fetch Target Queue) sits between the BAC (Branch and Address Calculation)
stage and the Fetch stage in the decoupled frontend mode of the O3 pipeline. It
holds predicted fetch targets produced by BAC and delivers them to Fetch as
consumed. The FTQ decouples branch prediction latency from instruction fetch,
allowing BAC to run ahead of Fetch without stalling.

**Primary responsibilities:**

1. **Enqueue fetch targets** — Accept finalized fetch targets from BAC via the
   `bac_to_ftq` interface. Each entry represents a contiguous basic-block-like
   region with associated branch prediction metadata.
2. **Dequeue fetch targets** — Deliver the head fetch target to Fetch via the
   `ftq_to_fetch` interface. Fetch consumes the target by accessing I-cache and
   processing instructions within the target's PC range.
3. **popHead() failure handling** — Two distinct failure paths when Fetch
   attempts to consume a fetch target: (a) residual BPU history requires
   full invalidation, (b) locked state from complex instruction resteer
   requires squash-and-redirect.
4. **Squash** — Full invalidation of all fetch targets for a thread, triggered
   by misprediction recovery. Clears the queue and transitions to Valid state.
5. **Lock/Unlock** — Partial invalidation for complex instruction handling
   (branch type mismatch, multi-branch microcoded instructions). The head
   fetch target remains accessible but the queue is blocked from further
   consumption until squash-and-redirect.
6. **Back-pressure** — Signal `ftq_full[tid]` to BAC when the per-thread queue
   reaches capacity, causing BAC to enter `FTQFull` state and pause prediction.

### 1.2 Pipeline Position

```
  BAC ──bac_to_ftq──→ [FTQ] ──ftq_to_fetch──→ Fetch
                        ↑
                        │ squash / lock (from BAC)
                        │
  backward_control ─────┘ (mispredict redirect triggers squash)
```

---

## 2. Detailed Functionality

### 2.1 FTQ Entry Structure

Each FTQ entry (FetchTarget) carries the following fields:

| Field | Type (gem5) | HW Width | Description |
|-------|-------------|----------|-------------|
| `ft_seqnum` | `FTSeqNum` (= `InstSeqNum`) | FTSeqNumWidth | Fetch target sequence number, assigned by BAC at creation |
| `tid` | `ThreadID` | ThreadIdWidth | Thread this fetch target belongs to |
| `start_pc` | `unique_ptr<PCStateBase>` | PCStateWidth | Start address of the fetch target (basic block start) |
| `end_pc` | `unique_ptr<PCStateBase>` | PCStateWidth | End address of the fetch target (exit instruction PC) |
| `pred_target` | `unique_ptr<PCStateBase>` | PCStateWidth | Predicted target of the exit branch. Only valid when `is_branch == 1`. |
| `is_branch` | `bool` | 1 | Whether the exit instruction is a branch |
| `branch_taken` | `bool` | 1 | Whether the exit branch is predicted taken |
| `bpu_history` | `PredictorHistory*` | HistWidth (see note) | Anchor/index to BPU speculative history. In this spec's HW model (Section 5.3 of parent spec), this is a **checkpoint index** into the BPU's internal history, not the full predictor metadata. On squash, the BPU rewinds to this anchor point. |

> **HW Design Note on `bpu_history`:** In gem5, `bpuHistory` is a raw
> `BPredUnit::PredictorHistory*` — a pointer to a plain struct (no linked-list
> pointers). The BPU manages `PredictorHistory` objects in its own internal
> container. The FTQ entry simply holds the pointer as an anchor. In hardware,
> this becomes a fixed-width checkpoint index (see Section 5.3 of the parent
> spec, Option 1: Anchor/index approach). The full `PredictorHistory` struct
> in gem5 contains 15+ fields including `seqNum`, `tid`, `pc`, `type`,
> `predTaken`, `actuallyTaken`, `condPred`, `btbHit`, `targetProvider`,
> `resteered`, `mispredict`, `target`, `bpHistory` (void*), `indirectHistory`
> (void*), and `rasHistory` (void*). A hardware implementation must decide
> which of these are checkpointed in the BPU vs. carried in the FTQ entry
> (see parent spec Section 3.1.1 for the full field list).

**FetchTarget lifecycle in gem5:**

1. **Created** by BAC via `FetchTarget(tid, start_pc, seqNum)` — constructor
   at [ftq.cc:54-63](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L54-L63).
   Only `start_pc`, `tid`, `seqNum` are set; `end_pc`, `pred_target` are null.
2. **Finalized** by BAC via `finalize(exit_pc, is_branch, pred_taken, pred_pc)`
   — [ftq.cc:65-73](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L65-L73).
   Sets `end_pc`, `pred_target`, `taken`, `is_branch`.
3. **bpuHistory attached** by BAC after prediction — the `bpuHistory` pointer
   is assigned directly (public field at [ftq.hh:114](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L114)).
4. **Inserted** into FTQ via `ftq->insert(tid, fetchTarget)`.
5. **Consumed** by Fetch via `ftq->readHead(tid)` then `ftq->popHead(tid)`.
6. **bpuHistory cleared** — set to `nullptr` when the BPU processes the history
   entry (e.g., during squash via `squashBpuHistories()`). If `popHead()`
   finds `bpuHistory != nullptr`, it returns failure.

### 2.2 Enqueue from BAC (`insert`)

BAC inserts a finalized fetch target at the tail of the per-thread FTQ.

**gem5 implementation** at [ftq.cc:186-196](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L186-L196):

```
procedure insert(tid, fetchTarget):
    assert(ftq[tid].size() < numEntries)     // must not be full
    ftq[tid].push_back(fetchTarget)          // append at tail
    ppFTQInsert->notify(fetchTarget)         // probe point (FDP prefetcher)
    stats.inserts++
    stats.occupancy.sample(ftq[tid].size())
```

**HW behavior:**
- Enqueue is **one fetch target per cycle** (BAC produces at most one per cycle).
- The FTQ must assert `ftq_full[tid]` when `count[tid] >= FTQSize` to
  back-pressure BAC. BAC enters `FTQFull` state when this signal is asserted.
- The entry is not readable by Fetch until it has been finalized (all fields
  populated). In the HW model, the enqueue and finalize happen in the same
  cycle (BAC finalizes before inserting).

### 2.3 Dequeue to Fetch (`readHead` + `popHead`)

Fetch consumes fetch targets from the head of the per-thread FTQ.

#### 2.3.1 readHead

Returns a pointer to the head fetch target without removing it. Fetch uses
this to determine the PC range to fetch from and to access branch prediction
metadata for pre-decode reconciliation.

**gem5 implementation** at [ftq.cc:224-235](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L224-L235):

```
procedure readHead(tid):
    if ftqStatus[tid] == Invalid: return nullptr
    if ftq[tid].empty():          return nullptr
    return ftq[tid].front()
```

#### 2.3.2 popHead — Failure Semantics

Pops the head fetch target after Fetch has fully consumed it. Can **fail**
(return `false`) in two distinct cases.

**gem5 implementation** at [ftq.cc:237-265](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L237-L265):

```
procedure popHead(tid) -> bool:
    assert(!ftq[tid].empty())

    // FAILURE CASE 1: bpuHistory not null
    if ftq[tid].front().bpuHistory != nullptr:
        ftqStatus[tid] = Invalid
        return false                          // FT stays in queue

    ret_val = true

    // FAILURE CASE 2: FTQ locked
    if ftqStatus[tid] == Locked:
        ftqStatus[tid] = Invalid
        ret_val = false                       // FT is popped but returns false

    ftq[tid].pop_front()                      // remove from queue
    stats.removals++
    return ret_val
```

**Failure Case 1 — `bpuHistory` not null:**
- **Cause:** The BPU has not yet processed/retired the history entry attached
  to the head fetch target. This happens when the BPU's speculative history
  management has not advanced past this entry.
- **Effect on FTQ:** Transitions to `Invalid` state. The head FT is **not**
  removed (early return before `pop_front`). The stale FT remains at the head.
- **Effect on pipeline:** Fetch sets `mispredict = true`, triggers
  `bacResteer()` which squashes the FTQ (full invalidation) and redirects BAC.
- **HW implication:** The FTQ entry with attached history is left in place;
  the squash path must clear it along with all other entries.

**Failure Case 2 — FTQ in `Locked` state:**
- **Cause:** The FTQ was locked by BAC due to a complex instruction that
  requires resteer — either a branch type mismatch between BPU prediction and
  the pre-decoded instruction, or a multi-branch microcoded instruction.
  Before locking, BAC calls `squashBpuHistories()` to detach predictor state.
- **Effect on FTQ:** Transitions to `Invalid` state. The head FT **is** popped
  (execution falls through to `pop_front`) but returns `false`.
- **Effect on pipeline:** Fetch sets `mispredict = true`, triggers
  `bacResteer()` which squashes the FTQ and redirects BAC.
- **HW implication:** The FT is removed but the FTQ state is invalid; a squash
  is required to restore the BPU to a consistent state and resume normal
  operation.

**In both failure cases:** The caller (Fetch) sets `mispredict = true` and
calls `bacResteer()` to squash the FTQ and redirect BAC to the correct PC.
A hardware implementation must handle both paths.

### 2.4 Squash (`squash`)

Full invalidation of all fetch targets for a thread. Called during misprediction
recovery, typically from `bacResteer()` in Fetch.

**gem5 implementation** at [ftq.cc:199-208](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L199-L208):

```
procedure squash(tid):
    for each ft in ftq[tid]:
        assert(ft.bpuHistory == nullptr)      // must be cleared before squash
        ppFTQRemove->notify(ft)               // probe point
    ftq[tid].clear()                          // remove all entries
    ftqStatus[tid] = Valid                    // restore to valid/ready state
    stats.squashes++
```

**Key semantics:**
- All `bpuHistory` pointers must be `nullptr` before squash. This invariant
  is enforced by `squashSanityCheck()` at [ftq.cc:210-216](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L210-L216).
  The BAC stage is responsible for clearing history entries via
  `squashBpuHistories()` before the FTQ squash occurs.
- Squash restores the FTQ to `Valid` state, ready to accept new entries.
- Squash clears the queue in a single cycle (all entries removed atomically).
- The probe point `ppFTQRemove` notifies observers (e.g., FDP prefetcher) for
  each removed entry.

### 2.5 Lock and Unlock

#### 2.5.1 Lock (`lock`)

**gem5 implementation** at [ftq.cc:158-161](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L158-L161):

```
procedure lock(tid):
    ftqStatus[tid] = Locked
```

Locking is triggered by BAC when it detects a complex instruction requiring
reconciliation:

1. **Branch type mismatch** — The BPU predicted a branch, but pre-decode
   reveals a different instruction type (or vice versa).
   ([bac.cc:808-820](file:///home/cp/gem5/src/cpu/o3/bac.cc#L808-L820))
2. **Multi-branch microcoded instruction** — An instruction that contains
   multiple branches within its microcode sequence.
   ([bac.cc:833-846](file:///home/cp/gem5/src/cpu/o3/bac.cc#L833-L846))

Before calling `ftq->lock(tid)`, BAC calls `squashBpuHistories()` to detach
all BPU history entries from FTQ entries. This ensures that `popHead()` will
not hit Failure Case 1 (bpuHistory not null) — it will instead hit Failure
Case 2 (locked).

**Lock semantics:**
- The head fetch target remains **valid and accessible** via `readHead()`.
  Fetch can still consume the current head.
- All other (non-head) fetch targets are effectively invalid — they will be
  squashed when the lock resolves.
- When `popHead()` is called on the locked FTQ, it returns `false` and the
  FTQ transitions to `Invalid`. The head FT **is** removed from the queue.
- BAC sets its own status to `FTQLocked` upon detecting the lock on the next
  `checkSignalsAndUpdate()` call ([bac.cc:413](file:///home/cp/gem5/src/cpu/o3/bac.cc#L413)).

#### 2.5.2 Unlock

The FTQ is **not explicitly unlocked**. Instead, the lock resolves through
the `popHead()` failure path:

1. Fetch calls `popHead(tid)` → returns `false`, FTQ → `Invalid`, head FT popped.
2. Fetch sets `mispredict = true`, calls `bacResteer()`.
3. `bacResteer()` calls `ftq->squash(tid)` which clears the queue and restores
   `Valid` state.
4. BAC restarts from the corrected PC.

### 2.6 Per-Thread State

The FTQ maintains fully independent per-thread state for SMT support.

| State Variable | Type | Description |
|----------------|------|-------------|
| `ftq[tid]` | `list<FetchTargetPtr>` (gem5) / Circular SRAM buffer (HW) | Per-thread queue of fetch targets |
| `ftqStatus[tid]` | `Status` enum | Per-thread FTQ status (Invalid, Valid, Full, Locked) |
| `count[tid]` | `unsigned` (implicit in gem5 via `list.size()`) | Number of entries in per-thread queue |

### 2.7 Query Operations

| Operation | gem5 Method | Description |
|-----------|-------------|-------------|
| Free entries | `numFreeEntries(tid)` | Returns `numEntries - ftq[tid].size()` |
| Current size | `size(tid)` | Returns `ftq[tid].size()` |
| Is full | `isFull(tid)` | Returns `ftq[tid].size() >= numEntries` |
| Is empty | `isEmpty(tid)` | Returns `ftq[tid].empty()` |
| Is ready | `isReady(tid)` | Returns `ftqStatus[tid] != Invalid` |
| Is head ready | `isHeadReady(tid)` | Returns `ftqStatus[tid] != Invalid && ftq[tid].size() > 0` |
| Is locked | `isLocked(tid)` | Returns `ftqStatus[tid] == Locked` |

### 2.8 Reset

```
procedure resetState(tid):
    ftq[tid].clear()
    ftqStatus[tid] = Valid
```

### 2.9 Iterator Operations

The FTQ supports forward and backward iteration over all entries for a given
thread. These are used by BAC during squash recovery and history management:

- **`forAllForward(tid, f)`** — Applies function `f` to each entry from
  head to tail.
- **`forAllBackward(tid, f)`** — Applies function `f` to each entry from
  tail to head. Used by BAC's `squashBpuHistories()` to detach history
  entries in reverse order (newest first).

---

## 3. Interfaces

### 3.1 BAC → FTQ: `bac_to_ftq`

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ftq_entry_valid` | 1 | BAC → FTQ | Registered | A fetch target entry is valid this cycle |
| `ftq_seqnum` | FTSeqNumWidth | BAC → FTQ | Registered | Fetch target sequence number (gem5: `FetchTarget::ftSeqNum` at [ftq.hh:100](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L100)) |
| `ftq_tid` | ThreadIdWidth | BAC → FTQ | Registered | Thread ID (gem5: `FetchTarget::tid` at [ftq.hh:103](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L103)) |
| `ftq_start_pc` | PCStateWidth | BAC → FTQ | Registered | Start PC of the basic block. In gem5: `unique_ptr<PCStateBase>` at [ftq.hh:90](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L90). Requires fixed-width encoding for HW — see Section 5.5 of parent spec. |
| `ftq_end_pc` | PCStateWidth | BAC → FTQ | Registered | End PC of the basic block. In gem5: `unique_ptr<PCStateBase>` at [ftq.hh:93](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L93). Requires fixed-width encoding for HW. |
| `ftq_pred_target` | PCStateWidth | BAC → FTQ | Registered | Predicted target PC. In gem5: `unique_ptr<PCStateBase>` at [ftq.hh:97](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L97). Only valid when `ftq_is_branch == 1`. Requires fixed-width encoding for HW. |
| `ftq_is_branch` | 1 | BAC → FTQ | Registered | Basic block ends with a branch |
| `ftq_branch_taken` | 1 | BAC → FTQ | Registered | Branch predicted taken |
| `ftq_bpred_hist` | HistWidth | BAC → FTQ | Registered | Branch prediction history anchor/index. See Section 5.3 of the parent spec for encoding strategy. In gem5: `PredictorHistory*` at [ftq.hh:114](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L114). |

> **HW Design Note on `bpuHistory`:** In gem5, `FetchTarget::bpuHistory` is a
> `BPredUnit::PredictorHistory*` — a pointer to a struct
> ([bpred_unit.hh:272-363](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L272-L363))
> containing 15+ fields including `seqNum`, `tid`, `pc`, `type`, `predTaken`,
> `actuallyTaken`, `condPred`, `btbHit`, `targetProvider`, `resteered`,
> `mispredict`, `target`, `bpHistory` (void*), `indirectHistory` (void*),
> and `rasHistory` (void*). The `HistWidth` signal above is a simplification.
> This spec adopts Option 1 (Anchor/index) from Section 5.3 of the parent spec:
> the BPU maintains speculative history internally and the FTQ entry carries
> only a checkpoint index. On squash, the BPU rewinds to the anchor point.

### 3.2 FTQ → Fetch: `ftq_to_fetch`

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ftq_entries[MaxWidth]` | Struct array | FTQ → Fetch | Combinational | Array of FTQ entries visible to Fetch (start_pc, end_pc, pred_target, is_branch, taken, hist). Only the head entry is typically consumed per cycle. |
| `ftq_entry_count` | log2(FTQSize+1) | FTQ → Fetch | Combinational | Number of valid entries this cycle |
| `ftq_empty[MaxThreads]` | MaxThreads | FTQ → Fetch | Combinational | Per-thread FTQ is empty (stalls Fetch for that thread) |
| `ftq_full[MaxThreads]` | MaxThreads | FTQ → BAC | Combinational | Per-thread FTQ is full — back-pressure signal to BAC. BAC checks `ftq->isFull(tid)` and enters `FTQFull` state ([bac.cc:443,753](file:///home/cp/gem5/src/cpu/o3/bac.cc#L443)). |

> **HW note:** `ftq_full` is logically an FTQ→BAC signal but is grouped here
> because it is part of the FTQ's output interface bundle. A hardware
> implementation should route this signal via a dedicated wire from FTQ to BAC,
> not through Fetch.

### 3.3 Fetch → FTQ: Control Signals (via `bacResteer`)

These signals are driven by Fetch when it detects a `popHead()` failure or
misprediction. They flow indirectly through BAC's `bacResteer()` path.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ftq_squash[MaxThreads]` | MaxThreads | BAC → FTQ | Combinational | Squash all entries for this thread. Asserted after `bacResteer()` processes the misprediction. |
| `ftq_lock[MaxThreads]` | MaxThreads | BAC → FTQ | Combinational | Lock the FTQ for this thread. Asserted by BAC's pre-decode logic when a complex instruction is detected. |

> **HW note on squash/lock signal source:** In gem5, `ftq->squash(tid)` and
> `ftq->lock(tid)` are called by BAC (not directly by Fetch). The squash
> originates from Fetch's `bacResteer()` call which redirects BAC, and BAC
> then calls `ftq->squash()` during its own squash handling. The lock
> originates from BAC's pre-decode logic. In hardware, these are combinational
> control signals from BAC to FTQ.

### 3.4 FTQ → BAC: Status Signals

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ftq_full[MaxThreads]` | MaxThreads | FTQ → BAC | Combinational | Per-thread queue full (see Section 3.2) |
| `ftq_ready[MaxThreads]` | MaxThreads | FTQ → BAC | Combinational | Per-thread FTQ is ready (not in Invalid state). gem5: `isReady(tid)` at [ftq.cc:152-155](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L152-L155). |
| `ftq_locked[MaxThreads]` | MaxThreads | FTQ → BAC | Combinational | Per-thread FTQ is in Locked state. gem5: `isLocked(tid)` at [ftq.cc:164-167](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L164-L167). |

### 3.5 FTQ Internal Probe Points (Observability)

| Probe | Direction | Description |
|-------|-----------|-------------|
| `FTQInsert` | FTQ → observers | Notify when a fetch target is inserted. Used by FDP prefetcher. |
| `FTQRemove` | FTQ → observers | Notify when a fetch target is removed (pop or squash). Used by FDP prefetcher. |

> **HW note:** Probe points are gem5-specific observability hooks. A hardware
> implementation may replace them with debug/performance monitoring taps or
> omit them entirely.

---

## 4. Timing

### 4.1 Per-Cycle Behavior

```
Cycle N:    BAC produces a fetch target, writes bac_to_ftq pipeline register
Cycle N+1:  FTQ reads bac_to_ftq, inserts entry into per-thread queue
            Fetch reads ftq_to_fetch (head entry), begins I-cache access
            Fetch consumes instructions within the current FT range
            When FT is fully consumed:
              Fetch calls popHead(tid)
              If popHead succeeds: FTQ advances head, Fetch reads next FT
              If popHead fails:    Fetch triggers bacResteer → squash path
Cycle N+2:  BAC restarts from corrected PC (after squash), produces new FT
```

### 4.2 Signal Timing Classification

| Interface | Signal Group | Timing | Rationale |
|-----------|-------------|--------|-----------|
| `bac_to_ftq` (forward) | All `ftq_*` signals | **Registered** | Pipeline register between BAC and FTQ stages |
| `ftq_to_fetch` (forward) | `ftq_entries`, `ftq_entry_count`, `ftq_empty` | **Combinational** | Fetch reads the FTQ head directly (same-cycle) |
| `ftq_to_bac` (back-pressure) | `ftq_full` | **Combinational** | BAC must see full status immediately to gate prediction |
| `ftq_to_bac` (status) | `ftq_ready`, `ftq_locked` | **Combinational** | BAC must see status immediately for state transitions |
| `bac → ftq` (control) | `ftq_squash`, `ftq_lock` | **Combinational** | Squash/lock must take effect immediately |

### 4.3 Squash Latency

| Event | Latency | Description |
|-------|---------|-------------|
| FTQ squash | 1 cycle | Queue cleared atomically on the cycle `ftq_squash` is asserted |
| BAC restart | 1+ cycles | BAC re-enters `Running` state and begins producing new fetch targets |
| Full recovery | 2+ cycles | From misprediction detection (Fetch) to first new FT enqueued in FTQ |

### 4.4 Enqueue/Dequeue Bandwidth

| Operation | Bandwidth | Constraint |
|-----------|-----------|------------|
| Enqueue (BAC → FTQ) | 1 FT/cycle | BAC produces at most one fetch target per cycle |
| Dequeue (FTQ → Fetch) | 1 FT/cycle | Fetch consumes one fetch target at a time (may consume multiple FTs per cycle if `maxFTPerCycle > 1` — see Fetch spec) |
| Squash | All entries in 1 cycle | Atomic full clear |

> **HW note:** gem5's Fetch supports consuming multiple fetch targets per cycle
> via `maxFTPerCycle` and `maxTakenPredPerCycle` parameters
> ([fetch.cc:1341-1342](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1341-L1342)).
> In hardware, this means the FTQ may need to support multi-entry dequeue
> per cycle if the implementation targets higher fetch bandwidth.

### 4.5 Critical Paths

1. **FTQ head read → Fetch I-cache access** — The FTQ head entry's `start_pc`
   must be available early in the cycle for Fetch to initiate I-cache lookup.
   The FTQ should be implemented as a register-backed FIFO with the head
   entry directly accessible (not requiring a RAM read).

2. **popHead failure → bacResteer → FTQ squash** — The popHead failure
   detection, Fetch's mispredict flag, and the squash signal to FTQ/BAC
   must complete within a single cycle. This is a combinational path within
   Fetch stage logic.

3. **ftq_full → BAC FTQFull transition** — The full signal must be available
   to BAC before it begins its prediction for the next cycle. Since BAC reads
   `bac_to_ftq` one cycle after writing, and the FTQ processes the insert in
   the same cycle, the `ftq_full` signal is combinational from FTQ's counter
   update.

---

## 5. State Machines

### 5.1 FTQ Entry States (Per-Entry Lifecycle)

```
    ┌──────────┐   BAC finalize   ┌──────────┐   Fetch consume   ┌──────────┐
    │ Creating │ ───────────────→ │ Enqueued │ ────────────────→ │Consumed  │
    └──────────┘                  └──────────┘                   └──────────┘
                                       │                              │
                                       │ squash                       │ pop
                                       ▼                              ▼
                                  ┌──────────┐                  ┌──────────┐
                                  │ Squashed │                  │ Removed  │
                                  └──────────┘                  └──────────┘
```

| State | Description | Exit Condition |
|-------|-------------|----------------|
| **Creating** | BAC has instantiated the FetchTarget with start_pc but not yet finalized it | `finalize()` called by BAC |
| **Enqueued** | Fully populated and sitting in the FTQ. Fetch can read via `readHead()`. | Fetch consumes all instructions in range → `popHead()` |
| **Consumed** | Fetch has processed all instructions in the FT's range; awaiting `popHead()` | `popHead()` called |
| **Removed** | Successfully dequeued by `popHead()` returning `true` | Entry deallocated |
| ** Squashed** | Removed by `squash()` before Fetch consumed it | Entry deallocated |

### 5.2 Per-Thread FTQ Global State Machine (`ftqStatus[tid]`)

```
                       ┌──────────────────────────────────────────────┐
                       │                                              │
                       ▼                                              │
    ┌───────────┐  insert   ┌──────────┐  popHead()  ┌───────────┐  │
    │  Invalid  │ ────────→ │   Valid  │ ──success─→ │   Valid   │  │
    └───────────┘           └──────────┘             └───────────┘  │
         ▲                    │    │    │                           │
         │                    │    │    │ lock                      │
         │    popHead()       │    │    ▼                           │
         │    failure         │    │  ┌──────────┐                  │
         ├────────────────────┘    │  │  Locked  │                  │
         │                         │  └──────────┘                  │
         │    count >= FTQSize     │       │                        │
         │                         │       │ popHead()              │
         │                         ▼       │ failure                │
         │  ┌──────────┐          ▼       │                        │
         └──│   Full   │←─ (synonym for ──┘                        │
            └──────────┘   Valid when full)                         │
                 │                                                  │
                 │ squash                                           │
                 └──────────────────────────────────────────────────┘
```

### 5.3 State Descriptions

| State | gem5 Enum Value | Description | Entry Condition | Exit Condition |
|-------|-----------------|-------------|-----------------|----------------|
| **Invalid** | `0` | FTQ is not ready. Fetch cannot consume entries. Requires squash to recover. | `popHead()` failure (both cases); `invalidate()` on non-empty queue | `squash()` restores to Valid; `resetState()` |
| **Valid** | `1` | Normal operational state. FTQ has 0 or more entries and can accept/dequeue. | `squash()` or `resetState()` | `isFull()` → Full (conceptual); `lock()` → Locked; `popHead()` failure → Invalid |
| **Full** | `2` | FTQ has reached capacity. Cannot accept more entries. | `ftq[tid].size() >= numEntries` | `popHead()` reduces count below limit |
| **Locked** | `3` | Head entry is still accessible but queue is blocked. All non-head entries are stale. | `lock(tid)` called by BAC | `popHead()` → Invalid (then squash recovers) |

> **HW note:** In gem5, the `Full` state is not explicitly assigned in
> `ftqStatus`. It is defined in the enum but never set — `isFull()` checks
> `ftq[tid].size() >= numEntries` directly. A hardware implementation may
> either use a counter comparison (as gem5 does) or track a dedicated `Full`
> status bit. The `Full` state in the enum appears to be unused/dead code in
> gem5's current implementation.

### 5.4 State Transition Details

#### 5.4.1 Valid → Invalid (popHead failure, bpuHistory not null)

Triggered when Fetch calls `popHead(tid)` and the head entry's `bpuHistory`
is not `nullptr`. The head FT is **not** removed.

**Action:** `ftqStatus[tid] = Invalid`. Fetch triggers `bacResteer()`.

#### 5.4.2 Valid → Invalid (popHead failure, FTQ locked)

Triggered when Fetch calls `popHead(tid)` and `ftqStatus[tid] == Locked`.
The head FT **is** removed (falls through to `pop_front`).

**Action:** `ftqStatus[tid] = Invalid`, head FT popped. Fetch triggers
`bacResteer()`.

#### 5.4.3 Valid → Locked

Triggered when BAC detects a complex instruction and calls `ftq->lock(tid)`.
Before locking, BAC calls `squashBpuHistories()` to clear all `bpuHistory`
pointers.

**Action:** `ftqStatus[tid] = Locked`. Head entry remains accessible.

#### 5.4.4 * → Valid (squash)

Triggered by `ftq->squash(tid)`. Clears all entries and restores Valid state.

**Action:** All entries removed, `ftqStatus[tid] = Valid`.

#### 5.4.5 * → Valid (reset)

Triggered by `ftq->resetState(tid)`. Same as squash but without probe
notifications or assert checks.

**Action:** All entries removed, `ftqStatus[tid] = Valid`.

---

## 6. Design Parameters

| Parameter | Type | Description | Default / Typical Value | Where Used |
|-----------|------|-------------|-------------------------|------------|
| `FTQSize` | unsigned | Number of entries per thread in the FTQ | 8 (gem5 default: `numFTQEntries` at [BaseO3CPU.py:223](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L223)) | `numEntries`, `isFull()`, `numFreeEntries()`, structural sizing |
| `MaxThreads` | int | Maximum number of hardware threads | 4 ([limits.hh:50](file:///home/cp/gem5/src/cpu/o3/limits.hh#L50)) | Per-thread state arrays (`ftq[MaxThreads]`, `ftqStatus[MaxThreads]`) |
| `MaxWidth` | int | Maximum fetch width (instructions per cycle) | 16 ([limits.hh:49](file:///home/cp/gem5/src/cpu/o3/limits.hh#L49)) | `ftq_entries[MaxWidth]` output array width |
| `PCStateWidth` | int | Fixed-width PC encoding (see Section 5.5 of parent spec) | 64–96 bits | `start_pc`, `end_pc`, `pred_target` fields |
| `FTSeqNumWidth` | int | Fetch target sequence number width | 48–64 bits | `ft_seqnum` field |
| `ThreadIdWidth` | int | Thread ID encoding width | 2 bits (for MaxThreads=4) | `tid` field, all per-thread indexed signals |
| `HistWidth` | int | BPU history anchor/index width | Implementation-dependent | `bpu_history` / `ftq_bpred_hist` field |
| `maxFTPerCycle` | int | Maximum fetch targets consumed per cycle by Fetch | 1–2 | Dequeue bandwidth |
| `maxTakenPredPerCycle` | int | Maximum taken predictions consumed per cycle by Fetch | 1 | Dequeue bandwidth (limits taken-branch FT consumption) |

---

## 7. gem5 Deviations

### 7.1 Circular SRAM Buffer vs. std::list

| Aspect | gem5 | HW Recommendation |
|--------|------|-------------------|
| Data structure | `std::list<FetchTargetPtr>` — doubly-linked list of shared pointers ([ftq.hh:261](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L261)) | Circular SRAM buffer with head/tail pointers per thread |
| Memory allocation | Dynamic (`std::shared_ptr` heap allocation per entry) | Fixed-size register file or SRAM array (FTQSize entries × entry width) |
| `size()` | O(n) traversal or maintained counter | Direct counter register per thread |
| `push_back()` | Heap allocation + pointer manipulation | Write to SRAM at tail index, increment tail |
| `pop_front()` | Pointer update + deallocation | Read from head index, increment head |
| Forward iteration | Pointer chase through linked list | Sequential SRAM read from head to tail |
| Backward iteration | Reverse pointer chase | Sequential SRAM read from tail to head (or use age tags) |

**Rationale:** A circular SRAM buffer eliminates dynamic memory allocation
and pointer indirection, making the design synthesizable. The fixed entry
count (`FTQSize`) allows direct indexing. Per-thread head/tail pointers
replace the linked-list traversal.

**Impact:** The `forAllForward` and `forAllBackward` iteration operations
become sequential SRAM reads bounded by `FTQSize`. BAC's `squashBpuHistories()`
which iterates backward over all entries is a multi-cycle operation if
`FTQSize` exceeds the iteration bandwidth, but this is off the critical path
(non-critical squash/recovery path).

### 7.2 FetchTarget as Value Type vs. Shared Pointer

| Aspect | gem5 | HW Recommendation |
|--------|------|-------------------|
| Entry type | `FetchTargetPtr` = `std::shared_ptr<FetchTarget>` ([ftq.hh:221](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L221)) | Fixed-width struct stored in SRAM |
| Lifetime | Reference-counted, shared between BAC/FTQ/Fetch | Implicitly managed by FTQ enqueue/dequeue pointers |
| `bpuHistory` | Raw pointer (`PredictorHistory*`) — public field, modified externally by BPU | Fixed-width checkpoint index, written by BAC at enqueue, read by BPU on squash |

**Rationale:** Hardware cannot use shared pointers. The FetchTarget structure
becomes a fixed-width entry in the FTQ SRAM. External references (from BAC
or Fetch) use the `ft_seqnum` as an identifier rather than a pointer.

### 7.3 bpuHistory Management

| Aspect | gem5 | HW Recommendation |
|--------|------|-------------------|
| Storage | `PredictorHistory*` raw pointer in FetchTarget, managed by BPU's internal container | Fixed-width checkpoint index in FTQ entry; BPU maintains checkpoint RAM |
| Clear on squash | BPU calls `squashBpuHistories()` iterating backward over FTQ, setting each `bpuHistory = nullptr` | BPU rewinds to the checkpoint index stored in the squashed FTQ entry; FTQ entry invalidated |
| popHead() check | `bpuHistory != nullptr` check ([ftq.cc:241](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L241)) | Check valid bit of checkpoint index or use a dedicated `history_valid` flag in the entry |

**Rationale:** The pointer-based approach in gem5 is not synthesizable.
Option 1 (Anchor/index) from Section 5.3 of the parent spec is adopted: the
FTQ entry carries a checkpoint index into the BPU's history checkpoint RAM.
The BPU is responsible for checkpoint/restore of its internal state at this
index. On squash, the BPU reads the index from the squashed entry and rewinds.

### 7.4 FTQ Full Status Tracking

| Aspect | gem5 | HW Recommendation |
|--------|------|-------------------|
| Full check | `ftq[tid].size() >= numEntries` ([ftq.cc:133](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L133)) — computed on every call | Dedicated counter register per thread; `ftq_full[tid] = (count[tid] >= FTQSize)` |
| Status enum `Full` | Defined at [ftq.hh:243](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L243) but never assigned — dead code | Omit from status enum; use counter comparison |

### 7.5 Probe Points

| Aspect | gem5 | HW Recommendation |
|--------|------|-------------------|
| Insert notification | `ppFTQInsert->notify(fetchTarget)` ([ftq.cc:190](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L190)) | Debug/performance tap or omit |
| Remove notification | `ppFTQRemove->notify(ft)` ([ftq.cc:203,261](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L203)) | Debug/performance tap or omit |

**Rationale:** Probe points are gem5's extensibility mechanism for attaching
observers (e.g., the FDP prefetcher). A hardware implementation may replace
them with standard debug/trace signals or omit them.

---

## 8. Behavioral Summary (Pseudocode)

### 8.1 FTQ Operations Overview

```
procedure ftq_tick():
    // Process enqueue from BAC
    if bac_to_ftq.ftq_entry_valid:
        insert(bac_to_ftq.ftq_tid, new_fetch_target(bac_to_ftq))

    // Note: dequeue (readHead/popHead) is driven by Fetch, not by FTQ tick.
    // Fetch calls readHead() and popHead() as needed during its own tick.
```

### 8.2 insert(tid, fetchTarget)

```
procedure insert(tid, fetchTarget):
    assert(count[tid] < FTQSize)
    buffer[tail[tid]] = fetchTarget
    tail[tid] = (tail[tid] + 1) mod FTQSize
    count[tid]++
    probe_FTQInsert(fetchTarget)
```

### 8.3 readHead(tid)

```
procedure readHead(tid) -> FetchTarget*:
    if ftqStatus[tid] == Invalid: return null
    if count[tid] == 0:           return null
    return &buffer[head[tid]]
```

### 8.4 popHead(tid)

```
procedure popHead(tid) -> bool:
    assert(count[tid] > 0)
    entry = &buffer[head[tid]]

    // FAILURE CASE 1: bpuHistory still attached
    if entry.bpu_history_valid:
        ftqStatus[tid] = Invalid
        return false                       // entry NOT removed

    ret_val = true

    // FAILURE CASE 2: FTQ locked
    if ftqStatus[tid] == Locked:
        ftqStatus[tid] = Invalid
        ret_val = false                    // entry IS removed (fall-through)

    // Remove entry
    probe_FTQRemove(entry)
    head[tid] = (head[tid] + 1) mod FTQSize
    count[tid]--
    return ret_val
```

### 8.5 squash(tid)

```
procedure squash(tid):
    for i = 0 to count[tid]-1:
        idx = (head[tid] + i) mod FTQSize
        assert(buffer[idx].bpu_history == null)
        probe_FTQRemove(buffer[idx])
    head[tid] = 0
    tail[tid] = 0
    count[tid] = 0
    ftqStatus[tid] = Valid
```

### 8.6 lock(tid)

```
procedure lock(tid):
    ftqStatus[tid] = Locked
```

### 8.7 invalidate(tid)

```
procedure invalidate(tid):
    if count[tid] > 0:
        ftqStatus[tid] = Invalid
```

---

## 9. Statistics

The following performance counters are maintained (per-thread where applicable):

| Stat | Type | gem5 Location | Description |
|------|------|---------------|-------------|
| `inserts` | Scalar | [ftq.cc:279](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L279) | Total number of FTQ insertions |
| `removals` | Scalar | [ftq.cc:281](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L281) | Total number of FTQ removals (does not include squashes) |
| `squashes` | Scalar | [ftq.cc:283](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L283) | Number of times the FTQ was squashed |
| `locks` | Scalar | [ftq.cc:285](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L285) | Number of times the FTQ was locked |
| `occupancy` | Distribution | [ftq.cc:287-294](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L287-L294) | PDF distribution of FTQ occupancy (bucket size: 4, range: 0 to FTQSize) |
