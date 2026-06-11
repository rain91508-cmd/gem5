# Frontend — High-Level Block Specification

> **Child specs:** [BAC_Block_Spec.md](BAC_Block_Spec.md), [BPredUnit_Block_Spec.md](BPredUnit_Block_Spec.md), [FTQ_Block_Spec.md](FTQ_Block_Spec.md), [Fetch_Block_Spec.md](Fetch_Block_Spec.md)
> **Parent spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **gem5 reference:** `src/cpu/o3/bac.hh`, `src/cpu/o3/bac.cc`, `src/cpu/o3/ftq.hh`, `src/cpu/o3/ftq.cc`, `src/cpu/o3/fetch.hh`, `src/cpu/o3/fetch.cc`, `src/cpu/pred/bpred_unit.hh`, `src/cpu/pred/bpred_unit.cc`

---

## 1. Overview

### 1.1 Scope

This spec describes the **frontend subsystem** of the O3 CPU: the pipeline stages
and shared resources responsible for branch prediction, fetch target generation,
and instruction fetch. It covers the interaction between four blocks — BAC, BPU,
FTQ, and Fetch — and defines the data structures, pointer flow, and event
handling that span block boundaries.

### 1.2 Block Hierarchy

```
┌──────────────────────────────────────────────────────────────┐
│                        FRONTEND                              │
│                                                              │
│  ┌──────┐    bac_to_ftq    ┌─────┐   ftq_to_fetch   ┌─────┐ │
│  │ BAC  │ ───────────────→ │ FTQ │ ───────────────→ │Fetch│ │
│  │      │                  │     │                  │     │ │
│  │      │ ←─────────────── │     │ ←─────────────── │     │ │
│  │      │  squash/lock     │     │  pop_head        │     │ │
│  └──┬───┘                  └─────┘                  └──┬──┘ │
│     │                                                  │    │
│     │ predict/update/squash                    │    │
│     │                                                  │    │
│  ┌──┴──────────┐                              updatePC│    │
│  │  BPredUnit  │ ←────────────────────────────────────┘    │
│  │             │                                           │
│  │ ┌─────────┐ │                                           │
│  │ │   BTB   │ │                                           │
│  │ ├─────────┤ │                                           │
│  │ │  cPred  │ │  (Gshare / Bimodal / TAGE)                │
│  │ ├─────────┤ │                                           │
│  │ │   RAS   │ │                                           │
│  │ ├─────────┤ │                                           │
│  │ │  iPred  │ │  (SimpleIndirectPredictor)                │
│  │ └─────────┘ │                                           │
│  └─────────────┘                                           │
│                                                              │
│  Backward Control Bus (from Commit, Decode, IEW)             │
│  ─────────────────────────────────────────────────────────→  │
│       squash signals, bb_idx, mispredict info            │
└──────────────────────────────────────────────────────────────┘
```

### 1.3 Pipeline Position

```
  [BAC] → FTQ → Fetch → Decode → Rename → IEW → Commit
    ↕                  ↕           ↕          ↕       ↕
  BPredUnit         Backward Control Bus (squash, stall, occupancy)
    ↕
   BTB
```

BAC runs ahead of Fetch in decoupled mode, generating fetch targets into the
FTQ. Fetch consumes FTQ entries to drive I-cache access and instruction
pre-decode. The BPredUnit is a shared resource accessed by BAC (prediction,
squash, update) and Fetch (via `updatePC` / `updatePreDecode`).

### 1.4 Modes of Operation

| Mode | BAC Role | FTQ | BPU Prediction Timing |
|------|----------|-----|----------------------|
| **Decoupled** | Generates fetch targets ahead of Fetch | Active | Registered (off Fetch critical path) |
| **Coupled** | Passive; Fetch drives prediction inline | Unused | Combinational (on Fetch critical path) |

This spec focuses on the **decoupled mode**, which is the primary target for
hardware implementation. Coupled-mode differences are noted where relevant.

---

## 2. Major Data Structures

### 2.1 Storage Hierarchy

The frontend maintains speculative state across five storage structures. In the
hardware (CL) model, all five use a **unified linked-list storage manager**
(`StorageManager`). In gem5 C++, these are heap-allocated objects and STL
containers.

```
                    ┌─────────────────────────────────┐
                    │         StorageManager           │
                    │  Linked list:                    │
                    │    data[N]    — payload SRAM     │
                    │    next[N]    — link SRAM        │
                    │    valid[N]   — valid bits       │
                    │    head[T]    — per-thread head  │
                    │    tail[T]    — per-thread tail  │
                    │    count[T]   — per-thread count │
                    └──────────┬──────────────────────┘
                               │ instantiated 5×
          ┌────────┬───────────┼───────────┬──────────┐
          ▼        ▼           ▼           ▼          ▼
        FTQ     hist_buf    cPred Ckpt  RAS Ckpt   iPred Ckpt
```

| # | Structure | Payload | gem5 Equivalent | Purpose |
|---|-----------|---------|-----------------|---------|
| 1 | **FTQ** | seqnum, start_pc, end_pc, pred_target, is_branch, branch_taken, bb_idx, bpu_history_valid | `std::list<FetchTargetPtr>` per thread | Fetch target queue between BAC and Fetch |
| 2 | **hist_buf** | type, call, uncond, mispredict, condHistIdx, rasHistIdx, indHistIdx | `std::deque<PredictorHistory*>` (`predHist`) | Branch prediction metadata for commit training and squash |
| 3 | **cPred Checkpoint** | ghr snapshot + table indices (predictor-specific; see BPredUnit_Block_Spec.md Section 5.3) | `void* bpHistory` (heap object) | Conditional predictor GHR checkpoint |
| 4 | **RAS Checkpoint** | tos, used, pushed, poped, saved_tos_addr | `void* rasHistory` (heap object) | RAS stack pointer checkpoint |
| 5 | **iPred Checkpoint** | ghr, path_hist | `void* indirectHistory` (heap object) | Indirect predictor history checkpoint |

### 2.2 Linked-List Storage Manager

All five structures share the same management scheme. The design replaces gem5's
heap-allocated `void*` pointers and STL deques with a fixed-depth hardware SRAM
using a singly-linked list for program-order traversal.

#### 2.2.1 Data Structures

```
data[N]      : payload SRAM (width varies by structure)
next[N]      : log2(N)-bit link SRAM (separate physical SRAM for simultaneous read)
valid[N]     : 1-bit valid flag per entry

Per thread (T = num_threads, power of 2):
  head[tid]  : log2(N) bits — index of oldest valid entry (INVALID if empty)
  tail[tid]  : log2(N) bits — index of newest valid entry (INVALID if empty)
  count[tid] : log2(N)+1 bits — number of valid entries for this thread
```

**Invariants:**
- `head[tid] == INVALID` iff `count[tid] == 0`
- Following `next` pointers from `head[tid]` visits all entries for thread `tid` in program order
- `next[tail[tid]] == INVALID`
- `valid[i] == 1` iff entry `i` is reachable from some thread's head

#### 2.2.2 Operations

**`alloc(tid)` → index**

Allocates a new entry at the tail of thread `tid`'s linked list. Returns the
index (used as `bb_idx` / checkpoint index).

```
1. Priority encoder on ~valid → free_idx           // pipelined: find free entry in previous cycle
2. valid[free_idx] = 1
3. Write payload to data[free_idx]
4. If count[tid] > 0:
       next[tail[tid]] = free_idx                  // link after current tail
   Else:
       head[tid] = free_idx                        // first entry for this thread
5. next[free_idx] = INVALID
6. tail[tid] = free_idx
7. count[tid]++
8. Return free_idx
```

**`insert_after(tid, new_idx, pred_idx)`**

Inserts a new entry after `pred_idx` in thread `tid`'s linked list. Used when
placeholder entries are allocated during `updatePreDecode` (which occurs after
`predict()` allocations for subsequent fetch targets).

```
1. valid[new_idx] = 1
2. Write payload to data[new_idx]
3. next[new_idx] = next[pred_idx]                  // inherit old successor
4. next[pred_idx] = new_idx                        // point predecessor to new entry
5. If pred_idx == tail[tid]:
       tail[tid] = new_idx                         // new entry becomes tail
6. count[tid]++
```

**`get_oldest(tid)` → payload**

```
Return data[head[tid]]                             // single SRAM read, O(1)
```

**`get_by_index(idx)` → payload**

```
Return data[idx]                                   // direct indexed access, O(1)
```

**`release_head(tid)`**

Releases the oldest entry (commit side). Used by hist_buf and checkpoint SRAMs
during commit.

```
1. old = head[tid]
2. head[tid] = next[old]
3. valid[old] = 0
4. count[tid]--
5. If count[tid] == 0:
       tail[tid] = INVALID
```

**`squash_to(tid, bb_idx)`**

Bulk squash: discards all entries younger than `bb_idx`. Prediction can
restart in **1 cycle** (tail pointer update). Background FSM frees entries over
multiple cycles.

```
1. saved_next = next[bb_idx]                     // save chain before breaking
2. tail[tid] = bb_idx
3. next[bb_idx] = INVALID
4. count[tid] -= freed_count                       // known from (old_tail - bb_idx) in index space
5. // Background FSM (multi-cycle):
   curr = saved_next
   while curr != INVALID:
       valid[curr] = 0
       curr = next[curr]
```

**`reset(tid)`**

Full reset of all entries for a thread.

```
1. // Background FSM: walk from head[tid], clear all valid bits
2. head[tid] = INVALID
3. tail[tid] = INVALID
4. count[tid] = 0
```

#### 2.2.3 Why Linked List Instead of Static Partition

| Aspect | Static Partition | Linked List |
|--------|:---:|:---:|
| Dynamic sharing between threads | No (wastes capacity) | Yes (soft quota) |
| Allocation | `base + tail` (combinational) | Priority encoder (pipelined) |
| Oldest entry access | `base + head` (combinational) | `data[head]` (1 SRAM read) |
| Squash restart latency | 1 cycle | 1 cycle |
| Squash cleanup | Multi-cycle | Multi-cycle (FSM walks `next` links) |
| Middle insertion (placeholder) | Not supported | O(1) with predecessor |
| Extra storage | None | `next[N]` = N × log2(N) bits |
| Program-order traversal | Implicit (contiguous) | Via `next` links |

The linked list is chosen because:
1. It supports **dynamic sharing** between threads — no wasted capacity when
   threads are unbalanced.
2. It supports **middle insertion** for placeholder entries allocated during
   `updatePreDecode` (which occur after `predict()` allocations for subsequent
   fetch targets).
3. The `next` array cost (N × log2(N) bits) is comparable to or less than the
   per-thread index queue alternative (T × N × log2(N) bits).
4. All five storage structures use the **same manager design** — only the
   payload width differs.

#### 2.2.4 Soft Quota for Thread Fairness

To prevent one thread from starving others, each thread has a soft quota of
`N / T_active` entries. A thread may exceed its quota if other threads are below
theirs. The `alloc()` priority encoder prefers entries from under-quota threads
when contention occurs. This is a heuristic, not a hard guarantee — a thread
that cannot allocate stalls naturally, and its entries eventually commit/free.

#### 2.2.5 C++ vs. Hardware Comparison

| Aspect | gem5 C++ | Hardware (CL Model) |
|--------|----------|---------------------|
| FTQ storage | `std::list<FetchTargetPtr>` per thread | `StorageManager` with FTQ payload |
| BPU history | `std::deque<PredictorHistory*>` (`predHist`) | `StorageManager` with hist_buf payload |
| Sub-predictor checkpoints | Heap-allocated `void*` objects | `StorageManager` with predictor-specific payload |
| History lifecycle | `new`/`delete` on heap | Fixed-depth SRAM with valid bits |
| Squash | Walk deque, `delete` each entry | `squash_to()` — O(1) tail update + background FSM |
| Commit | Walk deque from back, `delete` each entry | Walk linked list from head, clear valid bits |
| Program order | Implicit in deque position | Explicit in `next` pointers |
| Thread identification | `tid` field in each entry | Per-thread `head`/`tail` pointers (no `tid` field needed) |

---

## 3. Pointer and Data Flow

### 3.1 The `bb_idx` — Universal Checkpoint Index

A single `bb_idx` (BasicBlockIdxWidth bits, typically 8) is the universal index
across all five storage structures. It is allocated at prediction time and
carried through the pipeline to enable O(1) squash and commit operations.

**How `bb_idx` flows through the O3 pipeline:**

```
BAC.predict() → bb_idx allocated
    │
    ├── 1. Stored in FTQ entry (ft_entry.bb_idx)
    │       Consumed by Fetch during pre-decode reconciliation
    │
    ├── 2. After updatePreDecode, bb_idx is carried alongside the DynInst
    │       through Decode → Rename → IEW → ROB
    │       The ROB entry stores bb_idx for each branch instruction
    │
    └── 3. At commit or squash:
            ROB provides bb_idx to Commit
            Commit sends bb_idx to BAC via backward bus
            BAC forwards bb_idx to BPU for training or squash
```

**Key property**: `bb_idx` travels with the instruction through the entire O3
pipeline, from prediction to commit. It replaces `seqnum` for all BPU
interactions — no seqnum comparison is ever needed to find the corresponding
BPU history entry. The `seqnum` continues to exist for ROB ordering and
pipeline management, but the BPU never uses it.

```
predict() → alloc() → bb_idx
    │
    ├── stored in FTQ entry as bb_idx
    │       │
    │       └── updatePreDecode() reads bb_idx
    │               │
    │               ├── Case 1 (normal match): bb_idx already in hist_buf
    │               │       → clear bb_idx from FTQ entry
    │               │
    │               ├── Case 2 (type mismatch): squashBpuHistories + lock FTQ + predict()
    │               │       → insert_after(tid, new_bb_idx, pred_idx) into hist_buf linked list
    │               │
    │               ├── Case 3 (multi-branch microcoded): squashBpuHistories + lock FTQ + predict()
    │               │       → for non-last microops with no history
    │               │
    │               └── Case 4 (BTB miss branch): predict() allocates new bb_idx
    │                       → insert_after(tid, new_bb_idx, pred_idx) into hist_buf linked list
    │
    └── bb_idx flows through pipeline:
            FTQ entry → ROB entry → commit/squash signal
```

### 3.2 Prediction Flow (Decoupled Mode)

```
BAC.generateFetchTargets():
  1. BTB scan: search for branches within fetch target width
  2. If branch found:
       BPU.predict(pc, tid) → bb_idx
         ├── hist_buf.alloc(tid) → bb_idx  (Phase 0: allocate index first)
         ├── BTB.lookup(pc, tid) → branch_type, target
         ├── cPred.lookup(pc, tid) → taken/not-taken, allocates cPred checkpoint at bb_idx
         ├── RAS.push/pop (if call/return) → allocates RAS checkpoint at bb_idx
         ├── iPred.lookup (if indirect) → allocates iPred checkpoint at bb_idx
         ├── cPred.update_hist_req(taken) → speculatively shifts GHR
         ├── iPred.spec_update_req(taken, target) → speculatively updates iPred GHR
         └── Write hist_buf entry at bb_idx:
               type, call, uncond, mispredict=False,
               condHistIdx, rasHistIdx, indHistIdx
  3. FTQ entry created:
       ft_entry.bb_idx = bb_idx
       ft_entry.bpu_history_valid = True
  4. FTQ.insert(tid, entry)
```

### 3.3 Pre-Decode Reconciliation Flow

```
Fetch processes instructions → calls BAC.updatePC() → BAC.updatePreDecode():

  Case 1 — Normal match (exit branch, type matches):
    bb_idx = ft_entry.bb_idx
    // hist_buf entry already exists (allocated during predict())
    // No action needed on hist_buf
    ft_entry.bb_idx = 0
    ft_entry.bpu_history_valid = False
    → popHead() succeeds

  Case 2 — Type mismatch (exit branch, type differs):
    squashBpuHistories(tid) → squash_to(oldest_bb_idx)
    ftq.lock(tid)
    predict() for corrected branch → new bb_idx
    insert_after(tid, new_bb_idx, pred_idx) into hist_buf linked list

  Case 3 — Multi-branch microcoded (exit branch is one of multiple branches in a microcoded instruction):
    squashBpuHistories(tid) → squash_to(oldest_bb_idx)
    ftq.lock(tid)
    predict() for non-last microop branches → new bb_idx
    insert_after(tid, new_bb_idx, pred_idx) into hist_buf linked list
    (Non-last microop branches have no history entry — they are internal to the microcoded sequence)

  Case 4 — BTB miss branch (branch not detected during generateFetchTargets):
    predict(pc, tid) → new bb_idx
    insert_after(tid, new_bb_idx, ft_entry.bb_idx) into hist_buf linked list
    ft_entry.bb_idx = 0
    ft_entry.bpu_history_valid = False
```

### 3.4 Commit Flow

```
Commit signals bb_idx to BAC → BAC calls BPU.update(bb_idx, tid):

  For each committed branch (up to commitWidth per cycle):
    1. Read hist_buf[bb_idx] → type, call, uncond, condHistIdx, rasHistIdx, indHistIdx
    2. Read ROB entry → pc, actuallyTaken, target
    3. cPred.train(pc, actuallyTaken, condHistIdx, squashed=False)
         → Updates counter tables (NOT GHR — GHR was already updated speculatively)
         → Releases cPred checkpoint at condHistIdx
    4. iPred.commit(indHistIdx)
         → Releases iPred checkpoint
    5. RAS.commit(rasHistIdx)
         → Releases RAS checkpoint
    6. BTB.update(pc, target, type)  (if actuallyTaken and !updateBTBAtSquash)
    7. // Release from linked list head up to and including bb_idx
       while hist_buf.head[tid] != bb_idx:
           hist_buf.release_head(tid)  // skip already-freed entries
       hist_buf.release_head(tid)      // release bb_idx itself

  Multi-cycle: process up to commitWidth branches per cycle.
  doneSeqNum is NOT used by the BPU — bb_idx carried through the ROB
  replaces all seqnum-based lookup.
```

### 3.5 Squash Flow

#### 3.5.1 Squash Types

| # | Trigger | Source | FTQ Action | BPU Action | Corrective? |
|---|---------|--------|-----------|------------|:---:|
| 1 | Commit mispredict | Commit | `squashBpuHistories` + `ftq.squash` | `squash(bb_idx, pc, taken, tid)` | Yes |
| 2 | Decode mispredict | Decode | `squashBpuHistories` + `ftq.squash` | `squash(bb_idx, pc, taken, tid)` | Yes |
| 3 | Fetch resteer (popHead fail) | Fetch | `squashBpuHistories` + `ftq.squash` | None (FTQ-anchored only) | No |
| 4 | Drain stall | CPU | `squashBpuHistories` + `ftq.squash` | None | No |
| 5 | PreDecode type mismatch | BAC (self) | `squashBpuHistories` + `ftq.lock` | None (fresh predict follows) | No |
| 6 | PreDecode multi-branch | BAC (self) | `squashBpuHistories` + `ftq.lock` | None (fresh predict follows) | No |

#### 3.5.2 FTQ-Level Squash (`squashBpuHistories`)

Bulk squash of all FTQ-anchored speculative histories. Called before `ftq.squash()`
in all squash paths.

```
squashBpuHistories(tid):
  1. oldest_anchor = ftq.get_oldest_bpu_anchor(tid)
       // Walk FTQ linked list from head[tid], find first entry with
       // bpu_history_valid=True. Return its bb_idx.
  2. If oldest_anchor >= 0:
       // Bulk restore all 4 BPU sub-predictor SRAMs to pre-FTQ state
       cPred.squash_to(tid, oldest_anchor)    // restore GHR, set tail=oldest_anchor
       RAS.squash_to(tid, oldest_anchor)      // restore tos/used, set tail=oldest_anchor
       iPred.squash_to(tid, oldest_anchor)    // restore GHR+path_hist, set tail=oldest_anchor
       hist_buf.squash_to(tid, oldest_anchor) // set tail=oldest_anchor
  3. // FTQ cleanup is performed separately by the caller:
     //   - For squash types 1-4: ftq.squash(tid) clears all FTQ entries
     //   - For PreDecode types 5-6: ftq.lock(tid) locks the FTQ instead
```

**Key property**: Steps 2 is O(1) for prediction restart. The sub-predictor
state (GHR, RAS tos, iPred GHR) is restored in one cycle by reading the
checkpoint at `oldest_anchor`. The background FSM frees entries from
`oldest_anchor` to the old tail over multiple cycles.

**Note**: `squashBpuHistories()` only restores BPU state. FTQ cleanup
(`ftq.squash` or `ftq.lock`) is performed by the caller (BAC) after
`squashBpuHistories()` returns, because the FTQ action depends on the squash
type (squash vs. lock for PreDecode cases).

#### 3.5.3 BPU-Level Squash (Corrective)

For commit/decode mispredicts, the squash signal carries `bb_idx` of the
mispredicted branch. The BPU corrects that entry and squashes all younger
entries.

```
squash(tid, bb_idx, actually_taken, target, from_commit):
  1. // Bulk squash all younger entries first (so correction is not undone)
     hist_buf.squash_to(tid, bb_idx)
     cPred.squash_to(tid, bb_idx)     // restores GHR to checkpoint at bb_idx
     RAS.squash_to(tid, bb_idx)       // restores RAS to checkpoint at bb_idx
     iPred.squash_to(tid, bb_idx)     // restores iPred to checkpoint at bb_idx

  2. // Correct the mispredicted entry (at bb_idx)
     entry = hist_buf[bb_idx]
     entry.mispredict = True
     // actuallyTaken and target are updated in the ROB entry by the caller (BAC/Commit)

     cPred.train(squashed=True, bb_idx=entry.condHistIdx, taken=actually_taken)
       → Replays correct direction into GHR from the checkpoint
       → Does NOT update counter tables

     iPred.correct(bb_idx=entry.indHistIdx, taken=actually_taken, target=target)
       → Installs correct target in target cache

     RAS.correct(entry)  // push/pop/squash as needed

     BTB.update(pc, target)  // if updateBTBAtSquash
```

**Key property**: The mispredicted entry at `bb_idx` becomes the new tail.
All entries younger than it are freed by the background FSM. The older entries
(head → bb_idx) remain intact and will be committed normally.

**Ordering rationale**: The `squash_to` must precede the correction to prevent
the corrective GHR replay (step 2's `cPred.train`) from being undone by a
subsequent `cPred.squash_to`. After `squash_to` restores GHR to the checkpoint,
the corrective train replays the correct direction, yielding the proper final
GHR state.

### 3.6 Complete Pointer Lifecycle

```
                    predict()
                       │
                       ▼
              ┌─────────────────┐
              │  hist_buf entry  │  allocated, linked at tail
              │  (type, call,    │
              │   uncond,        │
              │   checkpoint     │
              │   indices)       │
              └────────┬────────┘
                       │
              ┌────────┴────────┐
              │  FTQ entry       │  ft_entry.bb_idx = bb_idx
              │  (pc, target,    │  bpu_history_valid = True
              │   is_branch,     │
              │   bb_idx)        │
              └────────┬────────┘
                       │
          ┌────────────┼────────────┐
          │ updatePreDecode         │ fetch resteer / drain
          │ (normal match)          │
          ▼                         ▼
   FTQ.bb_idx = 0      squashBpuHistories()
   FTQ.bpu_history_valid   → squash_to(oldest_anchor)
     = False                → ftq.squash(tid)
          │
          ▼
   ┌──────────────────────────────────────┐
   │  hist_buf entry persists             │
   │  (already in linked list,            │
   │   no movement needed)                │
   └──────────────┬───────────────────────┘
                  │
        ┌─────────┴─────────┐
        │ commit            │ squash (corrective)
        ▼                   ▼
   release_head(tid)   squash_to(tid, bb_idx)
   train predictors    correct mispredicted entry
   free checkpoints    free younger entries
```

---

## 4. Checkpoint Management

### 4.1 What Gets Checkpointed

Only **speculatively updated** state needs checkpointing. States updated only at
commit time do not.

| Predictor | State | Updated At | Checkpointed? |
|-----------|-------|-----------|:---:|
| **cPred** | `ghr[tid]` | Speculative (prediction time) | **Yes** |
| **cPred** | `counters` | Commit time (train) | No |
| **RAS** | `tos[tid]`, `used[tid]` | Speculative (prediction time, immediate) | **Yes** |
| **RAS** | `stack[tid]` | Speculative (prediction time, immediate) | **Yes** (pop only, via `saved_tos_addr`) |
| **iPred** | `ghr[tid]`, `path_hist[tid]` | Speculative (prediction time) | **Yes** |
| **iPred** | `target_cache`, `lru` | Correct time (correct_req) | No |
| **BTB** | `entries`, `lru` | Commit time (or squash if `updateBTBAtSquash`) | No |

### 4.2 Checkpoint Allocation

Checkpoints are allocated during `predict()`. Each sub-predictor allocates at
the same `bb_idx` in its own checkpoint SRAM:

| Branch Type | cPred Checkpoint | RAS Checkpoint | iPred Checkpoint |
|-------------|:---:|:---:|:---:|
| Direct conditional | Yes | No (empty entry) | No (empty entry) |
| Direct unconditional | Yes | No | No |
| Call | Yes | Yes (push) | No |
| Return | Yes | Yes (pop) | No |
| Indirect (non-return) | Yes | No | Yes |

Non-participating predictors write an empty entry (`valid=False`) at `bb_idx`.
This keeps all five SRAMs synchronized at the same index.

### 4.3 Checkpoint Release

Checkpoints are released at commit time (via `release_head`) or squash time
(via `squash_to`). The release is a logical operation — the valid bit is
cleared and the head/tail pointer is advanced. The entry data is not cleared
(stale data is harmless since `valid=0` prevents access).

---

## 5. Event Handling Summary

### 5.1 Normal Operation (No Squash)

| Cycle | BAC | FTQ | Fetch | BPU |
|-------|-----|-----|-------|-----|
| N | `generateFetchTargets()` → `predict()` → insert into FTQ | Enqueue | — | `predict()` allocates hist_buf + checkpoints |
| N+1 | `generateFetchTargets()` (next FT) | — | `readHead()` → I-cache access | — |
| N+2 | — | — | Pre-decode → `updatePC()` → `updatePreDecode()` | — |
| N+3 | — | `popHead()` | Next FT | — |
| ... | ... | ... | ... | ... |
| N+K | `checkSignalsAndUpdate()` → `update(bb_idx)` | — | — | Commit walk: train predictors, release checkpoints |

### 5.2 Commit Squash (Mispredict)

| Cycle | Action |
|-------|--------|
| N | Commit signals squash with `bb_idx`, `pc`, `taken` |
| N | BAC: `squashBpuHistories(tid)` → bulk `squash_to(oldest_anchor)` for all 4 BPU SRAMs |
| N | BAC: `ftq.squash(tid)` → clear FTQ |
| N | BAC: `bpu.squash(bb_idx, pc, taken, tid)` → correct mispredicted entry, squash younger |
| N+1 | BAC resumes `generateFetchTargets()` from corrected PC |
| N+1... | Background FSM frees entries from `oldest_anchor` to old tail |

### 5.3 Fetch Resteer (popHead Failure)

| Cycle | Action |
|-------|--------|
| N | Fetch: `popHead()` fails (bpu_history_valid=True on head) |
| N | Fetch: `bacResteer(pc, tid)` → sets `fetchInfo[tid].squash` |
| N+1 | BAC: `checkSignalsAndUpdate()` detects fetch squash |
| N+1 | BAC: `squashBpuHistories(tid)` → bulk `squash_to(oldest_anchor)` |
| N+1 | BAC: `ftq.squash(tid)` |
| N+1 | BAC: **No** `bpu.squash()` — entries haven't been moved to hist_buf yet |
| N+2 | BAC resumes `generateFetchTargets()` |

---

## 6. Interface Summary

### 6.1 BAC → BPU

| Interface | Direction | Trigger | Purpose |
|-----------|-----------|---------|---------|
| `predict_req` | BAC → BPU | `generateFetchTargets()`, `updatePreDecode` Cases 2/3/4 | Full prediction: BTB + cPred + RAS + iPred. Returns `bb_idx`. |
| `update_req` | BAC → BPU | Commit (no squash) | Train predictors, release checkpoints. Carries `bb_idx`. Multi-cycle. |
| `squash_req` | BAC → BPU | Commit/decode mispredict | Corrective squash: carries `bb_idx`. |
| `squash_history_req` | BAC → BPU | `squashBpuHistories()` | Bulk squash FTQ-anchored histories. Carries `oldest_anchor`. |

### 6.2 BAC → FTQ

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| `bac_to_ftq` (insert) | BAC → FTQ | Enqueue fetch target |
| `squash` | BAC → FTQ | Clear all entries for thread |
| `lock` | BAC → FTQ | Lock FTQ for complex instruction handling |

### 6.3 FTQ → Fetch

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| `ftq_to_fetch` (read_head) | FTQ → Fetch | Combinational read of head entry |
| `pop_head` | Fetch → FTQ | Dequeue head entry after consumption |

### 6.4 Fetch → BAC

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| `updatePC` / `updatePreDecode` | Fetch → BAC | Pre-decode reconciliation (combinational, within Fetch stage) |
| `bacResteer` | Fetch → BAC | Signal squash after popHead failure |

### 6.5 Backward Control Bus → BAC

| Signal | Source | Purpose |
|--------|--------|---------|
| `commitInfo[tid].squash` | Commit | Mispredict or pipeline flush. Carries `bb_idx`. |
| `commitInfo[tid].bb_idx` | Commit | `bb_idx` of branches to train (no squash) |
| `decodeInfo[tid].squash` | Decode | Early mispredict detection. Carries `bb_idx`. |
| `stalls[tid].drain` | CPU | Drain for checkpoint/shutdown |

### 6.6 Eliminated Interfaces (vs. gem5 C++)

| gem5 Interface | Why Eliminated |
|----------------|---------------|
| `placeholder_req` | Merged into `predict_req`. `updatePreDecode` calls `predict()` for BTB-miss branches instead of a separate lightweight placeholder. |
| `insert_req` | Eliminated. hist_buf entries are allocated at `predict()` time, not inserted later. |
| `btb_lookup_req` (standalone) | Merged into `predict_req`. BTB lookup is part of the unified prediction pipeline. |
| `doneSeqNum` (commit signal) | Replaced by `bb_idx`. The ROB carries `bb_idx` alongside each instruction. Commit and squash signals use `bb_idx` directly — no seqnum comparison needed. See Section 7.3. |

---

## 7. Design Rationale: C++ vs. Hardware

### 7.1 Why the Hardware Model Differs from gem5 C++

| gem5 C++ Design | Hardware Problem | Hardware Solution |
|-----------------|-----------------|-------------------|
| Heap-allocated `PredictorHistory` objects with `void*` checkpoint pointers | Dynamic allocation not synthesizable | Fixed-depth SRAM with linked-list management |
| `std::deque<PredictorHistory*>` with `push_front`/`pop_back` | Variable-size container, no bound on entries | Fixed-depth circular buffer with valid bits |
| `squashBpuHistories()` iterates FTQ backward, calls `squashHistory()` per entry | O(N) per-entry squash is too slow for timing | Bulk `squash_to()` — O(1) tail pointer update |
| `squash()` walks deque comparing `seqnum` | Seqnum comparison requires CAM or scan | `bb_idx` carried through pipeline — direct index |
| `update()` walks deque from back comparing `seqnum` | Same seqnum comparison issue | Commit walk from `head[tid]` via linked list |
| `branchPlaceholder()` allocates lightweight checkpoint, `insertPredictorHistory()` later | Two-step allocation adds complexity | `predict()` called directly for BTB-miss branches |
| Per-entry `tid` field for thread identification | Requires tid comparison on every access | Per-thread `head`/`tail` pointers — no tid field needed |

### 7.2 Why O(1) Squash Matters

In the gem5 C++ model, `squashBpuHistories()` iterates all FTQ entries and
calls `bpu->squashHistory()` for each. Each call restores sub-predictor state
and deletes a heap object. This is O(N) where N is the number of FTQ entries.

In hardware, this per-entry iteration would require either:
- An N-cycle FSM (delaying prediction restart by N cycles), or
- N parallel state-restoration paths (prohibitively expensive).

The linked-list `squash_to()` solves this: the tail pointer is updated in one
cycle, and the sub-predictor state is restored from a single checkpoint read.
Prediction can restart immediately. The background FSM frees entries over
multiple cycles without blocking the prediction pipeline.

### 7.3 Why `bb_idx` Instead of `seqnum`

In gem5, squash and commit find entries by comparing `seqnum` against
`doneSeqNum`. This requires walking the deque and comparing each entry's seqnum.

In hardware, the `bb_idx` (allocated at prediction time) is carried through
the pipeline alongside the instruction:
- FTQ entry stores `bb_idx` (the bb_idx)
- ROB entry stores `bb_idx`
- Commit/squash signals carry `bb_idx`

This eliminates all seqnum comparisons. The BPU accesses `hist_buf[bb_idx]`
directly — a single SRAM read. The linked list maintains program order for the
commit walk.

### 7.4 Why Placeholder Is Eliminated

In gem5, `branchPlaceholder()` is a lightweight operation that allocates only a
cPred checkpoint (no RAS, no iPred, no BTB lookup). It's called during
`updatePreDecode` when a branch is discovered that the BTB missed during
`generateFetchTargets`.

In the hardware model, `updatePreDecode` simply calls `predict()` for the
BTB-miss branch. The cost is identical:
- BTB lookup: returns miss (fast — the BTB was already checked)
- cPred lookup: allocates checkpoint (same as placeholder)
- RAS/iPred: skipped (not a call/return/indirect)
- Returns not-taken (same as placeholder)

The benefit is one less interface and one less code path. The `bb_idx` is
allocated immediately, and `insert_after()` places it in the correct program
order within the linked list.

---

## 8. Configuration Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `FTQEntries` | 8 | Total FTQ entries (shared across threads) |
| `MaxBPUHistoryDepth` | 64 | Depth of hist_buf and each checkpoint SRAM |
| `MaxThreads` | 1 | Maximum hardware threads (power of 2) |
| `BPULatency` | 1 | BPU pipeline depth (1 or 2 cycles) |
| `fetchTargetWidth` | 32 | Maximum bytes per fetch target |
| `commitWidth` | 8 | Maximum branches committed per cycle |
| `BTBEntries` | 4096 | BTB capacity |
| `RASDepth` | 32 | RAS entries per thread |
| `GshareGHRWidth` | 20 | Conditional predictor GHR width |
| `IndirectGHRWidth` | 12 | Indirect predictor GHR width |

---

## 9. Cross-References

- **BAC detailed spec:** [BAC_Block_Spec.md](BAC_Block_Spec.md) — Thread status FSM, signal priority chain, fetch target generation, pre-decode reconciliation.
- **BPU detailed spec:** [BPredUnit_Block_Spec.md](BPredUnit_Block_Spec.md) — Sub-predictor architecture, prediction algorithm, checkpoint structures, squash/update algorithms.
- **FTQ detailed spec:** [FTQ_Block_Spec.md](FTQ_Block_Spec.md) — Entry structure, popHead failure cases, lock/invalidate/squash semantics, SRAM sizing.
- **Fetch detailed spec:** [Fetch_Block_Spec.md](Fetch_Block_Spec.md) — I-cache access, pre-decode, instruction extraction, fetch queue, state machine.
- **Top-level spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md) — Pipeline overview, interface signal definitions, global parameters.

---

## 10. Changelog

### v2.0 — Linked-List Storage Manager & `bb_idx` (vs. gem5 C++ / v1.0)

This version represents a major architectural revision of the frontend
speculative state management. The following table summarizes all changes
relative to the gem5 C++ model (and the previous v1.0 spec based on it).

| # | Change | gem5 C++ / v1.0 | v2.0 (Current) | Rationale |
|---|--------|----------------|----------------|---------|
| 1 | **Storage management** | Heap-allocated `void*` pointers, `std::deque`, `std::list` | Fixed-depth SRAM with linked-list `StorageManager` (5 instances: FTQ, hist_buf, cPred Ckpt, RAS Ckpt, iPred Ckpt) | Synthesizable hardware; no dynamic allocation |
| 2 | **Universal index** | Separate `void*` pointers per sub-predictor (`bpHistory`, `rasHistory`, `indirectHistory`) | Single `bb_idx` (BasicBlockIdxWidth) across all 5 StorageManager instances | O(1) direct access; eliminates multi-level indirection |
| 3 | **Squash** | O(N) per-entry iteration (`squashBpuHistories` walks FTQ, `squash` walks deque comparing seqnum) | O(1) `squash_to(tid, bb_idx)` — tail pointer update in 1 cycle; background FSM frees entries | Prediction restart in 1 cycle after squash |
| 4 | **Commit** | Walk deque from back comparing `seqnum <= doneSeqNum` | Direct `bb_idx` from ROB; walk linked list from head; multi-cycle | No seqnum comparison; bounded by commitWidth per cycle |
| 5 | **`doneSeqNum`** | Commit/squash signals carry `doneSeqNum`; BPU compares seqnum to find entries | **Eliminated from BPU interface.** `bb_idx` carried through pipeline (FTQ → DynInst → ROB → commit/squash signal) | No CAM or scan needed |
| 6 | **`seqnum` in BPU** | `PredictorHistory.seqNum` used for matching during squash/update | **Removed from hist_buf.** `seqnum` still exists for ROB ordering but BPU never uses it | BPU only needs `bb_idx` |
| 7 | **`placeholder_req`** | Separate lightweight interface for BTB-miss branches | **Eliminated.** `updatePreDecode` calls `predict()` directly | One less interface; `insert_after()` places entry in correct program order |
| 8 | **`insert_req`** | Separate interface to insert PredictorHistory into predHist | **Eliminated.** hist_buf entries allocated at `predict()` time | No two-step allocation |
| 9 | **`btb_lookup_req` (standalone)** | Separate BTB probe interface for BAC's BTB scan | **Merged into `predict_req`.** BTB lookup is part of unified prediction pipeline | One less interface |
| 10 | **PredictorHistory struct** | 15+ fields including `seqNum`, `pc`, `inst`, `predTaken`, `actuallyTaken`, `btbHit`, `targetProvider`, `target` | Slimmed to 7 fields: `type`, `call`, `uncond`, `mispredict`, `condHistIdx`, `rasHistIdx`, `indHistIdx` | `pc`/`actuallyTaken`/`target` from ROB; other fields are debug-only or derived |
| 11 | **Thread identification** | `tid` field in every FTQ/hist_buf entry | Per-thread `head[tid]`/`tail[tid]` pointers; no `tid` field in entries | Eliminates tid comparison on every access |
| 12 | **FTQ compaction** | `_compact()` and `_advance_head()` needed after squash/pop | **Removed.** Linked list has no gaps; pop just advances `head[tid]` | Simpler hardware |
| 13 | **`branch_type` in FTQ** | Stored in FTQ entry | **Removed from FTQ.** Stored in hist_buf (BPU internal), accessed via `bb_idx` | FTQ only needs `is_branch` (1 bit) |
| 14 | **Checkpoint allocation** | Sub-predictors allocate independently at different times | All sub-predictors allocate at same `bb_idx` during `predict()`; non-participating predictors write empty entry | Synchronized indexing; no holes |
| 15 | **Corrective squash ordering** | Squash younger entries, then correct mispredicted entry | `squash_to` first (restores GHR to checkpoint), then corrective train replays correct direction | Prevents corrective GHR replay from being undone |
| 16 | **`squashBpuHistories` scope** | Restores BPU state AND clears FTQ entries | Restores BPU state only; FTQ cleanup (`ftq.squash` or `ftq.lock`) performed by caller | Separation of concerns; FTQ action depends on squash type |
