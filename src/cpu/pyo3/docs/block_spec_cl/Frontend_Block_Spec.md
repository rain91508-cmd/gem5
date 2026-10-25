# Frontend — High-Level Block Specification

> **Child specs:** [BAC_Block_Spec.md](BAC_Block_Spec.md), [BPredUnit_Block_Spec.md](BPredUnit_Block_Spec.md), [FTQ_Block_Spec.md](FTQ_Block_Spec.md), [Fetch_Block_Spec.md](Fetch_Block_Spec.md), [Decode_Block_Spec.md](Decode_Block_Spec.md)
> **Parent spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
>
> **Scope of this document.** The flows below (§3–§6) are the frontend's original
> single-array shape. The window-BTB/combined-FT frontend has its own companion
> specs — [BAC_CL_v2_Block_Spec.md](BAC_CL_v2_Block_Spec.md) and
> [BPredUnit_CL_v2_Block_Spec.md](BPredUnit_CL_v2_Block_Spec.md) — which are
> self-contained and supersede this document's predictor, BAC and BTB-prediction
> statements wherever they differ (notably ADR-0048's resolve-time training,
> which removed the commit-walk train/install arms described here). Parameters in
> §8 are shared, so they reflect the current value regardless of configuration.
> The multi-cycle L1/L2 predictor configuration is a further change on top of the
> v2 shape and is recorded in
> [ADR-0049](../superpowers/o3_core/adr/0049-l1-l2-multicycle-bpu-design.md), with
> its block-level deltas in BPU v2 §1.8/§3.9/§6.1/§7.1 and BAC v2 §4.6.
>
> **One flow in this document no longer exists at all.** Every reference below to
> Fetch calling `bacResteer()` — §2's block-responsibility rows, §4's flow steps and
> §5.3/§5.4's timelines — describes the Fetch → BAC resteer leg, which ADR-0052 D16
> deleted at the request end (2026-10-21) and #116 deleted at the receiving end
> (2026-10-22): predecode neither judges a prediction nor computes a PC, so it has
> nothing to resteer on. A front-end correction originates in Decode (Case 1 control
> miss, Case 2 target mismatch, the stream-continuity check) or in Commit. See Fetch
> §1.7/§1.8/§3.4/§3.7 and BAC v2 §1.4; the `bacResteer()` prose below is left as the
> v1-shaped flow it is rather than rewritten piecewise, and it is not the current law.
>
> **Update (ADR o3_core 0003, 2026-07-23):** `ICache_Block_Spec.md` removed from the child specs list above. ICacheCL is NOT instantiated in FrontendCL — Fetch's `icache_req`/`icache_resp` are aliased directly to O3CoreCL's external I-side interface, and ITLB translation is handled by the external memory system (pyo3_cpu_cl.py). The ICache spec remains valid as a standalone component spec; only the parent-child relationship is removed. See `../changes/o3_core/adr/0003-skip-icache.md`.
> **gem5 reference:** `src/cpu/o3/bac.hh`, `src/cpu/o3/bac.cc`, `src/cpu/o3/ftq.hh`, `src/cpu/o3/ftq.cc`, `src/cpu/o3/fetch.hh`, `src/cpu/o3/fetch.cc`, `src/cpu/o3/decode.hh`, `src/cpu/o3/decode.cc`, `src/cpu/pred/bpred_unit.hh`, `src/cpu/pred/bpred_unit.cc`

---

## 1. Overview

### 1.1 Scope

This spec describes the **frontend subsystem** of the O3 CPU: the pipeline stages
and shared resources responsible for branch prediction, fetch target generation,
instruction fetch, and instruction decode. It covers the interaction between five
blocks — BAC, BPU, FTQ, Fetch, and Decode — and defines the data structures,
pointer flow, and event handling that span block boundaries.

The frontend encompasses all **pre-renamed** pipeline stages — stages that operate
on instruction bytes and architectural-level metadata (PC, branch type, arch
register indices) but never touch physical register mappings. The boundary between
Frontend and Control is the `decode_to_rename` interface, where instructions
transition from architectural to physical register naming.

### 1.2 Block Hierarchy

```
┌──────────────────────────────────────────────────────────────────┐
│                           FRONTEND                               │
│                                                                  │
│  ┌──────┐    bac_to_ftq    ┌─────┐   ftq_to_fetch   ┌─────┐    │
│  │ BAC  │ ───────────────→ │ FTQ │ ───────────────→ │Fetch│    │
│  │      │                  │     │                  │     │    │
│  │      │ ←─────────────── │     │ ←─────────────── │     │    │
│  │      │  squash          │     │  pop_head        │     │    │
│  └──┬───┘                  └─────┘                  └──┬──┘    │
│     │                                                  │        │
│     │ predict/update/squash                            │        │
│     │                                                  │        │
│  ┌──┴──────────┐                                       │        │
│  │  BPredUnit  │ ←─────────────────────────────────────┘        │
│  │             │                                                │
│  │ ┌─────────┐ │                                                │
│  │ │   BTB   │ │                                                │
│  │ ├─────────┤ │                                                │
│  │ │  cPred  │ │  (Gshare / Bimodal / TAGE)                    │
│  │ ├─────────┤ │                                                │
│  │ │   RAS   │ │                                                │
│  │ ├─────────┤ │                                                │
│  │ │  iPred  │ │  (SimpleIndirectPredictor)                    │
│  │ └─────────┘ │                                                │
│  └─────────────┘                                                │
│                                                                  │
│  ┌─────┐    fetch_to_decode    ┌─────────┐                      │
│  │Fetch│ ────────────────────→ │  Decode  │                     │
│  │     │                       │          │                     │
│  │     │ ←──────────────────── │          │                     │
│  │     │  decode_squash_to_fetch│          │                     │
│  └─────┘                       └────┬─────┘                     │
│                                      │                           │
│                                      │ decode_to_rename          │
│                                      └──────────→ to Control    │
│                                                                  │
│  Backward Control Bus (from Commit, Rename)                      │
│  ──────────────────────────────────────────────→                 │
│       squash signals, doneSeqNum, block/unblock                  │
└──────────────────────────────────────────────────────────────────┘
```

### 1.3 Pipeline Position

```
  [BAC] → FTQ → Fetch → Decode → Rename → IEW → Commit
    ↕                         ↕          ↕        ↕       ↕
  BPredUnit              Frontend      Backward Control Bus (squash, stall, occupancy)
    ↕                   boundary
   BTB
```

BAC runs ahead of Fetch in decoupled mode, generating fetch targets into the
FTQ. Fetch consumes FTQ entries to drive I-cache access and instruction
pre-decode using the pyisa-generated decoder (`decoder.decode_inst(machInst)`
for full decode — returns instruction objects with `IsControl`, `IsBranch`,
`branch_target(pc, rs1_val)`, `opClass`, `numSrcRegs`, `numDestRegs`
attributes — and per-field decode functions: `decode_opClass(machInst, rv_type=1)`,
`decode_numSrcRegs(machInst, rv_type=1)`,
`decode_srcRegIdx(machInst, rv_type=1)`, etc.). Decode performs full instruction
decode (populating opClass, register indices, flags) and early PC-relative
branch mispredict detection. The BPredUnit is a shared resource accessed by
BAC (prediction, squash, update). Fetch does not directly access BPU;
instead, Fetch reads predictions from FTQ entries and calls `bacResteer()`
when pre-decode disagrees with a prediction, and BAC handles all BPU state
management internally.

Decode-initiated squashes use a direct `decode_squash_to_fetch` interface
(internal Frontend signal), NOT the backward control bus. Decode has
`decode_squash_to_fetch` CallerIfcCL; Fetch has `decode_squash_to_fetch`
CalleeIfcCL. FrontendCL wires: `s.decode.decode_squash_to_fetch //= s.fetch.decode_squash_to_fetch`.

The **Frontend→Control boundary** is at the `decode_to_rename` interface.
Instructions crossing this boundary have complete architectural-level metadata
but no physical register mappings. All pre-renamed processing (prediction,
fetch, pre-decode, full decode, early mispredict) is internal to Frontend.

### 1.4 Sub-Block Summary

| Block | Role | Key Data Structures |
|-------|------|---------------------|
| **BAC** | Branch target scan, fetch target generation, pre-decode reconciliation (internal via `bacResteer()`) | Per-thread status FSM, FTQ write port |
| **BPU** | Branch prediction (BTB, cPred, RAS, iPred) and checkpoint management | hist_buf, cPred/RAS/iPred checkpoint SRAMs |
| **FTQ** | Fetch target queue between BAC and Fetch | StorageManager linked list |
| **Fetch** | I-cache access, instruction extraction, pre-decode, fetchQueue drain | fetchBuffer, fetchQueue (StorageManager), I-cache outstanding request buffer |
| **Decode** | Full instruction decode (opClass, register indices), early PC-relative mispredict detection, thread selection with RR+balance arbitration | Per-thread preload buffer (StorageManager), decode-to-rename buffer (StorageManager) |

### 1.5 Modes of Operation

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
| 1 | **FTQ** | start_pc, end_pc, pred_target, is_branch, term_kind, term_slot, bb_idx | `std::list<FetchTargetPtr>` per thread | Fetch target queue between BAC and Fetch. Non‑branch entries inherit the most recent branch entry's `bb_idx` (propagation), enabling O(1) `get_oldest_bpu_anchor()`. |
| 2 | **hist_buf** | type, call, uncond, mispredict, condHistIdx, rasHistIdx, indHistIdx | `std::deque<PredictorHistory*>` (`predHist`) | Branch prediction metadata for commit training and squash |
| 3 | **cPred Checkpoint** | ghr snapshot | `void* bpHistory` (heap object) | Conditional predictor GHR checkpoint |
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
              Dual-purpose: per-thread link when allocated, free-list link when free

Global free list (one per StorageManager instance):
  free_head  : log2(N) bits — head of free list (INVALID if empty)
  free_tail  : log2(N) bits — tail of free list (INVALID if empty)

Per thread (T = num_threads, power of 2):
  head[tid]  : log2(N) bits — index of oldest entry (INVALID if empty)
  tail[tid]  : log2(N) bits — index of newest entry (INVALID if empty)
```

**Invariants:**
- `head[tid] == INVALID` iff thread `tid` has zero entries
- Following `next` pointers from `head[tid]` visits all entries for thread `tid` in program order
- `next[tail[tid]] == INVALID`
- An entry is either in exactly one per-thread linked list (reachable from `head[tid]`) or in the global free list (reachable from `free_head`), never both
- `free_head == INVALID` iff all entries are allocated (free list empty)

#### 2.2.2 Operations

> **Update (ADR cl_model_checklist_review 0004, 2026-07-23):** All CalleeIfcCL StorageManager methods (`squash_to`, `release_head`, `pop_front`, `clear`, `reset`, `alloc`) now use the **pending buffer pattern** — operations are buffered in the CalleeIfcCL method body and committed by StorageManager's own `@update_ff`. All mutation operations gain **1 cycle of latency** (buffered this cycle, executed next cycle). StorageManager's `@update_ff` processes pending operations in a fixed order (cancel allocs for squashed threads → commit remaining allocs → execute squashes → releases → pops → clears → resets). The **logical effect** of each operation (described by the pseudo-code below) is unchanged — only the *timing* and *commit locus* change. No same-cycle read-after-write: all reads (`get_by_index`, `peek_front`) access data committed in previous cycles. See `../changes/cl_model_checklist_review/adr/0004-storage-manager-pending-buffer-all.md`.

**`alloc(tid)` → index**

Allocates a new entry at the tail of thread `tid`'s linked list. Returns the
index (used as `bb_idx` / checkpoint index).

```
1. free_idx = free_head                              // pop from free list head, O(1)
2. free_head = next[free_idx]
3. Write payload to data[free_idx]
4. If head[tid] != INVALID:
       next[tail[tid]] = free_idx                  // link after current tail
   Else:
       head[tid] = free_idx                        // first entry for this thread
5. next[free_idx] = INVALID
6. tail[tid] = free_idx
7. Return free_idx
```

**`insert_after(tid, new_idx, pred_idx)`**

Inserts a new entry after `pred_idx` in thread `tid`'s linked list. Used when
placeholder entries are allocated during `bacResteer()` (which occurs after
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
3. next[old] = free_head                              // push to free list head, O(1)
4. free_head = old
5. If head[tid] == INVALID:
       tail[tid] = INVALID
```

**`squash_to(tid, bb_idx)`**

Bulk squash: discards all entries younger than `bb_idx`. Prediction can
restart in **1 cycle** (tail pointer update). The freed chain is appended to
the global free list in O(1) — no background FSM needed.

```
1. saved_next = next[bb_idx]                     // save chain before breaking
2. old_tail = tail[tid]                          // save old tail for free list append
3. tail[tid] = bb_idx
4. next[bb_idx] = INVALID                        // break link: anchor becomes new tail
5. // Append freed chain (saved_next..old_tail) to free list head, O(1):
   next[old_tail] = free_head                    // link last freed entry to old free list
   free_head = saved_next                        // first freed entry becomes new free list head
```

> **Alternative — background FSM (retained for reference):** The freed chain
> can alternatively be walked over multiple cycles by a background FSM:
> ```
> curr = saved_next
> while curr != INVALID:
>     curr = next[curr]
> ```
> This is not needed with the global free list approach, since `next` links
> in the freed chain are already valid for free list traversal. The FSM
> approach is only relevant if entries require per-entry cleanup (e.g.,
> payload reset) before re-allocation.

**`reset(tid)`**

Full reset of all entries for a thread.

```
1. // Walk from head[tid], push each entry to free list head
   curr = head[tid]
   while curr != INVALID:
       next_curr = next[curr]
       next[curr] = free_head
       free_head = curr
       curr = next_curr
2. head[tid] = INVALID
3. tail[tid] = INVALID
```

#### 2.2.2a Optional 2nd (Peek) Read Port + Internal Read-Stall (ADR 0017)

An optional `cfg_enable_peek_port` adds a **second read position** over the
chain — the *request cursor* — which is the fetch target Fetch has not asked
bytes for yet (ADR-0052 D9.2):

- Per-thread `peek_head[tid]` cursor (INVALID when not positioned).
- `peek_peek(tid)` reads the cursor's entry (same `data[peek_head]` SRAM read
  path as `peek_front`); `peek_advance(tid)` moves the cursor one entry forward;
  `peek_reset(tid)` re-tracks the cursor to the head (0-cycle, independent of
  the SM clear/reset 1-cycle commit latency).

**No coupling to the 1st port.** `pop_front` does not consult the cursor: a pop
is a consumption, and the cursor is a prefetch position, so the two advance
independently and `pop_front.rdy()` is only a pending-buffer capacity test. The
coupling this replaces asserted an internal `read_stall`, DROPPED the pop, and
cleared the buffered pop anyway — a refused pop is a **lost** pop, and that loss
is the deadlock ADR-0052 D6a measured on `rv64uziccid-p-ziccid`. Deleting the
coupling is what lets the cursor move only on a granted request. One directional
rule survives: **a pop that takes the entry the cursor sits on moves the cursor
to the new head**, because the popped node's forward link becomes the free-list
pointer the same cycle, so a cursor left on it would advance into the free list.
On squash/clear/reset the cursor re-tracks the head.

Used by the FTQ (via `cfg_enable_peek_port=True`) to expose the next-FT entry
to Fetch's I-cache request path (ADR 0017). BPU-mode SMs leave the port
disabled.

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
   `bacResteer()` (which occur after `predict()` allocations for subsequent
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
| History lifecycle | `new`/`delete` on heap | Fixed-depth SRAM with global free list |
| Squash | Walk deque, `delete` each entry | `squash_to()` — O(1) tail update + O(1) free list append |
| Commit | Walk deque from back, `delete` each entry | Walk linked list from head, push to free list |
| Program order | Implicit in deque position | Explicit in `next` pointers |
| Thread identification | `tid` field in each entry | Per-thread `head`/`tail` pointers (no `tid` field needed) |

---

## 3. Pointer and Data Flow

### 3.1 The `bb_idx` — Universal Checkpoint Index

A single `bb_idx` (BasicBlockIdxWidth bits, typically 8) is the universal index
across all five storage structures. It is allocated at prediction time and
carried through the pipeline to enable O(1) squash and commit operations.

```
predict() → alloc() → bb_idx
    │
    ├── stored in FTQ entry as bb_idx
    │       │
    │       └── Fetch reads FTQ entry predictions
    │               │
    │               ├── Case 1 (normal match): the row the instruction carries is
    │               │       the row recorded when its fetch target was REQUESTED
    │               │       (ADR-0052 D13 ruling 4); the stage's fill is the pop
    │               │       (§FTQ 1.3). No clear, no refusal, no response
    │               │
    │               ├── Cases 2/3 (mismatch): bacResteer() → BAC internally
    │               │       calls squashBpuHistories() + predict()
    │               │       → insert_after(pred_idx) into hist_buf linked list
    │               │
    │               └── Case 4 (BTB miss): bacResteer() → BAC internally
    │                       issues bpu_squash_req(type=2, anchor_bb_idx=ft_entry.bb_idx, ...)
    │                       → BPU allocates placeholder via insert_after()
    │                       → returns squash_resp(bb_idx=new_bb_idx)
    │                       → the corrected target's row rides its own stamp, and
    │                          that target's stage fill is its pop
    │                       → Commit time: bc_commit_squash[tid] with bc_bb_idx[tid]=new_bb_idx
    │                         triggers actual corrective squash (type=1)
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
       bb_idx = bb_idx
       bpu_history_valid = True
  4. FTQ.insert(tid, entry)
```

### 3.3 Pre-Decode Reconciliation Flow

```
Fetch reads predictions from FTQ entry → if pre-decode disagrees: bacResteer():

  Case 1 — Normal match (exit branch, type matches):
    The instruction's row is the row its fetch target carried when it was requested (ADR-0052 D13 ruling 4); the assemble stage's fill is the queue's only pop (§FTQ 1.3/1.4).
    then popHead() succeeds. No action needed on hist_buf.
    // hist_buf entry already exists (allocated during predict())

  Cases 2/3 — Mismatch (exit branch, type differs / multi-branch microcoded):
    Fetch calls bacResteer(pc, tid)
    BAC internally:
      squashBpuHistories(tid) → squash_to(oldest_bb_idx)
      ftq.squash(tid)
      predict() for corrected branch → new bb_idx
      insert_after(pred_idx, new_bb_idx) into hist_buf linked list

  Case 4 — BTB miss branch (branch not detected during generateFetchTargets):
    Fetch calls bacResteer(pc, tid)
    BAC internally:
      bpu_squash_req(type=2, anchor_bb_idx=ft_entry.bb_idx, ...)
        → BPU allocates placeholder via insert_after() in hist_buf
        → BPU returns squash_resp(bb_idx=new_bb_idx) — the allocated placeholder index
      NO pipeline redirect, NO ftq squash
      The instruction's row is the row its fetch target carried when it was requested (ADR-0052 D13 ruling 4); the assemble stage's fill is the queue's only pop (§FTQ 1.3/1.4).
      then popHead() succeeds
    Commit time:
      bc_commit_squash[tid] with bc_bb_idx[tid]=new_bb_idx triggers actual corrective squash (type=1)
```

### 3.4 Commit Flow

```
Commit signals `bb_idx` to BAC → BAC calls BPU.update(bb_idx, tid):

  Walk hist_buf from head[tid] to bb_idx:
    1. Read hist_buf[head] → type, call, uncond, condHistIdx, rasHistIdx, indHistIdx
    2. Read ROB entry → pc, actuallyTaken, target
    3. cPred.train(pc, actuallyTaken, condHistIdx, squashed=False)
         → Updates counter tables (NOT GHR — GHR was already updated speculatively)
         → Releases cPred checkpoint at condHistIdx
    4. iPred.commit(indHistIdx)
         → Releases iPred checkpoint
    5. RAS.commit(rasHistIdx)
         → Releases RAS checkpoint
    6. BTB.update(pc, target, type)  (if actuallyTaken and !updateBTBAtSquash)
    7. hist_buf.release_head(tid)
         → Advances head pointer, clears valid bit

  Multi-cycle: process up to commitWidth entries per cycle.
  Termination: when curr_idx > bb_idx (not seqnum comparison).
```

### 3.5 Squash Flow

#### 3.5.1 Squash Types

| # | Trigger | Source | FTQ Action | BPU Action | Corrective? |
|---|---------|--------|-----------|------------|:---:|
| 1 | Commit mispredict | Commit | `squashBpuHistories` + `ftq.squash` | `squash(bb_idx, actually_taken, target, tid, from_commit)` | Yes |
| 2 | Decode early mispredict | Decode (internal) | Internal Frontend squash to Fetch via `decode_squash_to_fetch`; BPU correction via Decode→BAC signals | `squash(bb_idx, actually_taken, target, tid, from_commit=false)` | Yes |
| 3 | Fetch resteer (popHead fail) | Fetch | `squashBpuHistories` + `ftq.squash` | None (FTQ-anchored only) | No |
| 4 | Drain stall | CPU | `squashBpuHistories` + `ftq.squash` | None | No |
| 5 | PreDecode type mismatch | BAC (via `bacResteer()`) | `squashBpuHistories` + `ftq.squash` | None (fresh predict follows) | No |
| 6 | PreDecode multi-branch | BAC (via `bacResteer()`) | `squashBpuHistories` + `ftq.squash` | None (fresh predict follows) | No |
| 7 | Decode BTB-miss placeholder | Decode (via BAC) | None (no redirect) | `squash(type=2, anchor_bb_idx)` → allocate placeholder + BTB update | No |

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
     //   ftq.squash(tid) clears all FTQ entries
```

**Key property**: Steps 2 is O(1) for prediction restart. The sub-predictor
state (GHR, RAS tos, iPred GHR) is restored in one cycle by reading the
checkpoint at `oldest_anchor`. The background FSM frees entries from
`oldest_anchor` to the old tail over multiple cycles.

**Note**: `squashBpuHistories()` only restores BPU state. FTQ cleanup
(`ftq.squash`) is performed by the caller (BAC) after
`squashBpuHistories()` returns.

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
              │  FTQ entry       │  bb_idx = bb_idx
              │  (pc, target,    │  bpu_history_valid = True
              │   is_branch,     │
              │   bb_idx)    │
              └────────┬────────┘
                       │
          ┌────────────┼────────────┐
          │ popHead()              │ fetch resteer / drain
          │ (normal match:         │
          │  auto-cleanup)         │
          ▼                         ▼
   bb_idx = 0            squashBpuHistories()
   bpu_history_valid        → squash_to(oldest_anchor)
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
| N+2 | — | — | Pre-decode → read FTQ predictions → if mismatch: `bacResteer()` | — |
| N+3 | — | `popHead()` | Next FT | — |
| ... | ... | ... | ... | ... |
| N+K | `checkSignalsAndUpdate()` → `update(doneSeqNum)` | — | — | Commit walk: train predictors, release checkpoints |

### 5.2 Commit Squash (Mispredict)

| Cycle | Action |
|-------|--------|
| N | Commit signals squash with `bb_idx`, `pc`, `taken` |
| N | BAC: `bpu.squash(type=1, bb_idx, pc, taken, tid, oldest_anchor)` → BPU does `squash_to(oldest_anchor)` on all SRAMs, then corrects mispredicted entry at `bb_idx` |
| N | BAC: `ftq.squash(tid)` → clear FTQ |
| N+1 | BAC resumes `generateFetchTargets()` from corrected PC |
| N+1... | Background FSM frees entries from `oldest_anchor` to old tail |

**Note:** Commit also handles the deferred corrective squash for BTB-miss placeholders
(type=2). When the placeholder's `bb_idx` reaches commit, `bc_commit_squash[tid]` fires
with `bc_bb_idx[tid]=new_bb_idx`, triggering a type=1 squash that performs the actual
pipeline redirect and BPU correction. See Section 5.4.

### 5.3 Fetch Resteer (popHead Failure)

| Cycle | Action |
|-------|--------|
| N | Fetch: `popHead()` fails (bpu_history_valid=True on head) |
| N | Fetch: `bacResteer(pc, tid)` → sets `fetchInfo[tid].squash` |
| N+1 | BAC: `checkSignalsAndUpdate()` detects fetch squash |
| N+1 | BAC: `bpu.squash(type=0, bb_idx=oldest_anchor, tid)` → BPU does `squash_to(oldest_anchor)` on all SRAMs (no corrective action) |
| N+1 | BAC: `ftq.squash(tid)` |
| N+2 | BAC resumes `generateFetchTargets()` |

### 5.4 BTB-Miss Placeholder Flow (Type-2 Squash)

When pre-decode discovers a branch that the BTB missed during
`generateFetchTargets()`, BAC issues a type=2 squash to allocate a placeholder
entry without redirecting the pipeline. The actual correction is deferred to
commit time.

| Cycle | Action |
|-------|--------|
| N | Fetch: pre-decode detects BTB-miss branch → `bacResteer(pc, tid)` |
| N | BAC: `bpu.squash_req(type=2, anchor_bb_idx=ft_entry.bb_idx, pc, tid)` → BPU allocates placeholder via `insert_after()` in hist_buf, returns `squash_resp(bb_idx=new_bb_idx)` |
| N | Fetch: the stage's fill pops the head positionally; no clear, no refusal (ADR-0052 D13 ruling 6) |
| N+1 | BAC resumes `generateFetchTargets()` from next FTQ entry |
| ... | ... |
| N+K | Commit: placeholder `bb_idx` reaches commit → `bc_commit_squash[tid]` with `bc_bb_idx[tid]=new_bb_idx` |
| N+K | BAC: `bpu.squash(type=1, bb_idx=new_bb_idx, pc, taken, tid)` → full corrective squash with pipeline redirect |
| N+K | BAC: `ftq.squash(tid)` |
| N+K+1 | BAC resumes `generateFetchTargets()` from corrected PC |

**Key properties:**
- No pipeline redirect at decode time — Fetch continues consuming FTQ entries
- The placeholder is inserted in program order via `insert_after()`, maintaining
  linked-list ordering
- BTB is updated at placeholder allocation time (type=2), so subsequent
  `generateFetchTargets()` iterations see the corrected BTB entry
- The deferred type=1 squash at commit time performs the actual pipeline redirect
  and full BPU correction (cPred, RAS, iPred)

---

## 6. Interface Summary

### 6.1 BAC → BPU

| Interface | Direction | Trigger | Purpose |
|-----------|-----------|---------|---------|
| `predict_req` | BAC → BPU | `generateFetchTargets()`, `bacResteer()` Cases 2/3 | Full prediction: BTB + cPred + RAS + iPred. Returns `bb_idx`. |
| `update_req` | BAC → BPU | Commit `bb_idx` (no squash) | **Release checkpoints only.** It trained predictors under v1's commit-mode routing; ADR-0048 deleted that arm — commit-time training was never reachable in v2 and a correct prediction produced no event at all (BPredUnit v2 §3.3/§3.8). |
| `resolve_req` (ADR-0048) | BAC → BPU | any branch resolution, **correct included** | The model's only predictor-training site: cPred counter write + §3.5 BTB install. Carries the resolved outcome and the mandatory `bb_idx`; identity is the ADR-0009 `(rob_idx, gen)` tag, no seqnum. Mutates no history. Delivered before the corrective and never dropped. |
| `squash_req` | BAC → BPU | Commit mispredict, fetch resteer, drain, BTB-miss placeholder | Unified squash: type=0 (bulk history only), type=1 (corrective), type=2 (placeholder only). All use `bb_idx` field — for type=0 it carries `oldest_anchor`, for type=1 it carries mispredicted branch `bb_idx`, for type=2 it carries `anchor_bb_idx` for `insert_after()`. Includes `target` and `taken` for type=1. |
| `squash_resp` | BPU → BAC | Response to `squash_req` (type=2 only) | Returns allocated `bb_idx` for the placeholder entry. Used by BAC to track the placeholder index for commit-time deferred squash. |

### 6.2 BAC → FTQ

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| `bac_to_ftq` (insert) | BAC → FTQ | Enqueue fetch target |
| `squash` | BAC → FTQ | Clear all entries for thread |
| `ftq_reset_state` | BAC → FTQ | CallerIfcCL: Reset FTQ to Valid (empty). FTQ has corresponding `reset_state` CalleeIfcCL |

### 6.3 FTQ → Fetch

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| ~~`ftq_to_fetch` (read_head)~~ | — | **DELETED (ADR-0052 D13; task #109).** The combinational head delivery to Fetch went with the head cache; `read_head` was a BAC-side port with no caller, deleted in #109. Fetch's only queue read is the cursor |
| `pop_head` | Fetch → FTQ | Dequeue head entry after consumption |
| `invalidate` | Fetch → FTQ | Block Fetch consumption after popHead failure or PC out-of-range |

### 6.4 Fetch → BAC

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| `bacResteer` | Fetch → BAC | Signal pre-decode mismatch or popHead failure; BAC handles BPU state management internally (squashBpuHistories + predict) |

### 6.5 Fetch → Decode (Internal Frontend, Pull Model)

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| `fd_tid_not_empty[MaxThreads]` | Fetch → Decode | Per-thread: fetchQueue has instructions available |
| `fd_tid_count[MaxThreads]` | Fetch → Decode | Per-thread: number of instructions available |
| `fd_tid_not_full[MaxThreads]` | Fetch → Decode | Per-thread: fetchQueue has room for more entries |
| `fd_tid_sel` | Decode → Fetch | Thread selected by Decode for this cycle's pull |
| `fd_tid_sel_valid` | Decode → Fetch | Decode is pulling instructions this cycle |
| `fd_valid[MaxWidth]` / `fd_insts[MaxWidth]` | Fetch → Decode | Instruction data (all from selected thread) |
| `fd_size` | Fetch → Decode | Number of valid instructions in this beat |
| `fd_tid` | Fetch → Decode | Thread ID of drained instructions (all from same thread) |

> **Pull model:** Decode selects which thread to accept. Fetch drains that thread's fetchQueue. All instructions in one beat belong to the same thread — no sorting needed.

### 6.6 Decode → Fetch (Internal Frontend, `decode_squash_to_fetch`)

Decode-initiated squashes use a direct `decode_squash_to_fetch` interface
(internal Frontend signal), NOT the backward control bus. Decode has
`decode_squash_to_fetch` CallerIfcCL; Fetch has `decode_squash_to_fetch`
CalleeIfcCL. FrontendCL wires: `s.decode.decode_squash_to_fetch //= s.fetch.decode_squash_to_fetch`.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dec_squash_valid` | 1 | Decode → Fetch | Early mispredict detected — redirect Fetch |
| `dec_squash_next_pc` | PCStateWidth | Decode → Fetch | Corrected PC from decode mispredict |
| `dec_squash_seqnum` | SeqNumWidth | Decode → Fetch | SeqNum of mispredicted instruction |
| `dec_squash_tid` | ThreadIdWidth | Decode → Fetch | Thread ID being squashed |

> **No block/unblock signals.** Backpressure is handled by the preload buffer's natural capacity — `preload_not_full[tid]` feeds back to Fetch. When the preload buffer for a thread is full, Fetch stops draining that thread's fetchQueue.

### 6.7 Decode → BAC (Internal Frontend)

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| `dec_bpu_squash` | Decode → BAC | Decode-detected mispredict squash |
| `dec_bpu_tid` | Decode → BAC | Thread being squashed |
| `dec_bpu_branch_mispredict` | Decode → BAC | Corrective vs. simple squash |
| `dec_bpu_branch_taken` | Decode → BAC | Actual branch direction |
| `dec_bpu_bb_idx` | Decode → BAC | `bb_idx` of decode-squashed branch |
| `dec_bpu_next_pc` | Decode → BAC | Corrected PC from decode mispredict |
| `dec_bpu_btb_miss` | Decode → BAC | BTB missed this branch (decode discovered it) |

> **Note:** These are internal Frontend signals (not backward bus). Only one thread can squash per cycle. `dec_bpu_bb_idx` is used for BPU correction. FrontendCL buffers the decode BPU correction in `_pending_decode_bpu_correction` and merges into BAC's backward_ctrl bus.

### 6.8 Decode → Rename (Frontend→Control Boundary, StorageManager Buffer)

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| `dr_push_valid/tid/insts/count` | Decode → Buffer | Push decoded instructions for selected thread |
| `dr_pop_tid[MaxThreads]` | Rename → Buffer | Per-thread pop request |
| `dr_pop_insts[MaxThreads][renameWidth]` | Buffer → Rename | Per-thread popped instruction data |
| `dr_tid_count[MaxThreads]` | Buffer → Decode, Rename | Per-thread occupancy (for Decode balance + Rename availability) |
| `dr_tid_not_empty[MaxThreads]` | Buffer → Decode, Rename | Per-thread has entries |
| `dr_tid_not_full[MaxThreads]` | Buffer → Decode, Rename | Per-thread has room |

> **StorageManager buffer:** Shared SRAM pool with per-thread linked lists and soft quota (same pattern as fetchQueue). Replaces the gem5 TimeBuffer. Supports per-thread count queries for both Decode (thread selection balance) and Rename (instruction availability). See [Decode_Block_Spec.md](Decode_Block_Spec.md) Section 1.2. |

### 6.9 Backward Control Bus → Frontend

| Signal | Source | Purpose |
|--------|--------|---------|
| `commitInfo[tid].squash` | Commit | Mispredict or pipeline flush |
| `commitInfo[tid].pc` | Commit | Corrected next PC after squash |
| `commitInfo[tid].mispredictInst` | Commit | Mispredicting branch instruction metadata |
| `commitInfo[tid].doneSeqNum` | Commit | Latest retired/squashed seqNum |
| `commitInfo[tid].branchTaken` | Commit | Branch actually taken |
| `commitInfo[tid].bb_idx` | Commit | `bb_idx` of committed branch for training (no squash); for corrective squash, `bb_idx` of mispredicted branch |
| `commitInfo[tid].interruptPending` | Commit | Interrupt pending (FullSystem only) |
| `commitInfo[tid].clearInterrupt` | Commit | Clear interrupt (FullSystem only) |
| `commitInfo[tid].trapPending` | Commit | Trap pending |
| `renameInfo[tid].block` | Rename | Rename stall — Decode skips this thread in selection |
| `renameInfo[tid].unblock` | Rename | Rename unstall — Decode may resume selecting this thread |
| `stalls[tid].drain` | CPU | Drain for checkpoint/shutdown |
| `wakeFromQuiesce(tid)` | CPU | Wake thread from quiesce (same-cycle, no pipeline register) |

> **Note:** Decode-originated signals (early mispredict squash) are now internal Frontend signals (Section 6.6, 6.7). Backpressure is handled by the preload buffer's natural capacity — no separate block/unblock signals from Decode to Fetch.

### 6.10 Eliminated Interfaces (vs. gem5 C++)

| gem5 Interface | Why Eliminated |
|----------------|---------------|
| `insert_req` | Eliminated. hist_buf entries are allocated at `predict()` or placeholder time, not inserted via a separate interface. `insert_after()` is an internal StorageManager operation. |
| `btb_lookup_req` (standalone) | Merged into `predict_req`. BTB lookup is part of the unified prediction pipeline. |
| `DecodeToFetchInfo` dataclass | Eliminated. Decode→Fetch squash uses direct `decode_squash_to_fetch` interface, not the backward control bus. |
| `dec_to_fetch` list in BackwardCtrlBus | Eliminated. Decode signals are internal Frontend signals. |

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
| `branchPlaceholder()` allocates lightweight checkpoint, `insertPredictorHistory()` later | Two-step allocation adds complexity | Type=2 squash on unified `squash_req` interface: single-step placeholder allocation via `insert_after()` with deferred pipeline redirect |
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

### 7.4 Why Placeholder Is Re-Introduced via Type-2 Squash

In gem5, `branchPlaceholder()` is a lightweight operation that allocates only a
cPred checkpoint (no RAS, no iPred, no BTB lookup) during the `updatePreDecode`
flow when a BTB-miss branch is discovered.

In the initial hardware model, this was eliminated by calling `predict()`
directly in `bacResteer()`. However, this approach has a fundamental problem:
BTB-miss branches are discovered at **decode time** (during pre-decode
reconciliation), after `predict()` has already been called for subsequent fetch
targets. Calling `predict()` again would allocate a new `bb_idx` at the tail of
the linked list, breaking program order — the BTB-miss branch is older than the
fetch targets that follow it.

The solution is to re-introduce the placeholder concept via **type=2 on the
unified `squash_req` interface**:

1. **Program-order insertion**: The type=2 squash carries `anchor_bb_idx` (the
   `bb_idx` of the FTQ entry that contained the BTB-miss branch). BPU uses
   `insert_after(anchor_bb_idx)` to place the placeholder at the correct
   position in the hist_buf linked list, maintaining program order.

2. **No pipeline redirect**: Unlike type=0/1 squashes, type=2 does not redirect
   the pipeline. Fetch continues consuming FTQ entries normally. The BTB is
   updated immediately so subsequent `generateFetchTargets()` iterations see the
   corrected entry.

3. **Deferred correction**: The actual pipeline redirect is deferred to commit
   time, when the placeholder's `bb_idx` reaches commit and triggers a type=1
   corrective squash.

This design reuses the existing `squash_req` interface (no new dedicated
interface needed) while solving the program-order problem that `predict()`
directly could not. The `insert_after()` operation, already supported by the
linked-list StorageManager, makes the middle insertion O(1).

---

## 8. Configuration Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `FTQEntries` | 8 | Total FTQ entries (shared across threads) |
| `MaxBPUHistoryDepth` | 64 | Depth of hist_buf and each checkpoint SRAM |
| `MaxThreads` | 1 | Maximum hardware threads (power of 2) |
| `BPULatency` | 1 | BPU pipeline depth (1 or 2 cycles) |
| `fetchTargetWidth` | 32 | Maximum bytes per fetch target |
| `maxFTPerCycle` | 1 | Maximum fetch targets generated per cycle. One shared parameter across the frontend configurations — the v2 frontend asserts it (`BAC_CL_v2` §7) |
| `maxTakenPredPerCycle` | 1 | Maximum taken predictions per cycle |
| `commitWidth` | 8 | Maximum branches committed per cycle |
| `renameWidth` | 8 | Maximum instructions sent to Rename per cycle |
| `BTBEntries` | 4096 | BTB capacity |
| `RASDepth` | 32 | RAS entries per thread |
| `GshareGHRWidth` | 20 | Conditional predictor GHR width |
| `IndirectGHRWidth` | 12 | Indirect predictor GHR width |

---

## 9. Cross-References

- **BAC detailed spec:** [BAC_Block_Spec.md](BAC_Block_Spec.md) — Thread status FSM, signal priority chain, fetch target generation, pre-decode reconciliation.
- **BPU detailed spec:** [BPredUnit_Block_Spec.md](BPredUnit_Block_Spec.md) — Sub-predictor architecture, prediction algorithm, checkpoint structures, squash/update algorithms.
- **FTQ detailed spec:** [FTQ_Block_Spec.md](FTQ_Block_Spec.md) — Entry structure, popHead failure cases, invalidate/squash semantics, SRAM sizing.
- **Fetch detailed spec:** [Fetch_Block_Spec.md](Fetch_Block_Spec.md) — I-cache access, pre-decode, instruction extraction, fetch queue, state machine.
- **Decode detailed spec:** [Decode_Block_Spec.md](Decode_Block_Spec.md) — Full instruction decode, early PC-relative mispredict detection, preload buffer, backpressure management.
- **ICache detailed spec:** [ICache_Block_Spec.md](ICache_Block_Spec.md) — Instruction cache access, ITLB translation, cache line management.
  > **Update (ADR o3_core 0003, 2026-07-23):** ICache_Block_Spec.md is a **standalone component spec**, no longer a child of Frontend. FrontendCL does not compose ICacheCL; Fetch's `icache_req`/`icache_resp` are aliased directly to O3CoreCL's external I-side interface, and ITLB translation is handled by the external memory system (pyo3_cpu_cl.py). The spec is retained as a reference for the standalone ICacheCL component (still exercised by tests). See `../changes/o3_core/adr/0003-skip-icache.md`.
- **Top-level spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md) — Pipeline overview, interface signal definitions, global parameters.
