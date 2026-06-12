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
   by BAC during misprediction recovery. Clears the queue and transitions to
   Valid state. See the BAC block spec for branch resolution details: the BAC
   detects mispredictions (from IEW, Decode, or Fetch) and orchestrates the
   `squashBpuHistories()` → `ftq->squash()` recovery sequence.
5. **Invalidate** — Mark the FTQ as Invalid without clearing entries. Two
   distinct use cases: (a) called by Fetch's `bacResteer()` to immediately
   block further consumption after popHead failure or PC out-of-range, (b)
   called by Fetch's `bacResteer()` as a no-op when FTQ is already Invalid
   (e.g., after popHead failure on a locked FTQ). BAC later calls `squash()`
   to clear entries and restore Valid state.
6. **Lock/Unlock** — Partial invalidation for complex instruction handling
   (branch type mismatch, multi-branch microcoded instructions). The head
   fetch target remains accessible but the queue is blocked from further
   consumption until squash-and-redirect.
7. **Back-pressure** — Signal `ftq_full[tid]` to BAC when the per-thread queue
   reaches capacity, causing BAC to enter `FTQFull` state and pause prediction.

> **FTQ fullness back-pressure chain:** When the FTQ becomes full, the
> back-pressure propagates through the pipeline as follows:
>
> 1. FTQ asserts `ftq_full[tid]` (combinational from counter: `count[tid] >= FTQSize`).
> 2. BAC reads `ftq->isFull(tid)` and enters `FTQFull` state
>    ([bac.cc:439-443](file:///home/cp/gem5/src/cpu/o3/bac.cc#L439-L443),
>    [bac.cc:751-753](file:///home/cp/gem5/src/cpu/o3/bac.cc#L751-L753)).
>    BAC stops producing new fetch targets — no new `bac_to_ftq` writes.
> 3. Fetch continues consuming entries from the FTQ head (draining the queue).
> 4. When Fetch consumes enough entries that `count[tid] < FTQSize`, `ftq_full[tid]`
>    is deasserted. BAC detects `!ftq->isFull(tid)` and transitions from `FTQFull`
>    to `Running` ([bac.cc:424-427](file:///home/cp/gem5/src/cpu/o3/bac.cc#L424-L427)).
> 5. BAC resumes prediction and produces new fetch targets.
>
> **Key observation:** FTQ fullness does **not** directly stall Fetch. Fetch stalls
> only when the FTQ is empty (`ftq_empty[tid]`) or Invalid (`ftq_head_ready[tid] == 0`).
> The back-pressure is entirely on the producer side (BAC). If Fetch drains the FTQ
> faster than BAC can refill it, Fetch enters `FtqWait` state — this is a throughput
> limitation, not a back-pressure stall. The FTQ depth (`FTQSize`) must be sized to
> absorb BPU prediction latency to minimize Fetch stalls (see BAC spec for the
> `FTQ_depth >= BPU_latency * maxFTPerCycle` sizing formula).

### 1.2 Pipeline Position

```
  BAC ──bac_to_ftq──→ [FTQ] ──ftq_to_fetch──→ Fetch
                        ↑
                        │ squash / lock (from BAC)
                        │ invalidate (from Fetch)
                        │
  backward_control ─────┘ (mispredict redirect triggers squash via BAC)
```

---

## 2. Detailed Functionality

### 2.1 FTQ Entry Structure

Each FTQ entry (FetchTarget) carries the following fields:

| Field | Type (gem5) | HW Width | Description |
|-------|-------------|----------|-------------|
| `ft_seqnum` | `FTSeqNum` (= `InstSeqNum`) | FTSeqNumWidth | Fetch target sequence number, assigned by BAC at creation. Monotonically increasing; wrap-around semantics discussed below |
| `start_pc` | `unique_ptr<PCStateBase>` | PCStateWidth | Start address of the fetch target (basic block start) |
| `end_pc` | `unique_ptr<PCStateBase>` | PCStateWidth | End address of the fetch target (exit instruction PC). `nullptr` until finalized (see lifecycle step 2). |
| `pred_target` | `unique_ptr<PCStateBase>` | PCStateWidth | Predicted target of the exit branch. Always populated by BAC's `finalize()` (which sets `predPC` regardless of `is_branch`, at [ftq.cc:65-73](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L65-L73)). When `is_branch == 1`, this is the predicted branch target and is consumed by Fetch. When `is_branch == 0`, this holds the next sequential PC (start of the subsequent fetch target) but is not consumed by Fetch — Fetch simply advances to the next FTQ entry. **Consumer note:** Fetch should only use `pred_target` for I-cache redirect when `is_branch == 1`; when `is_branch == 0`, `pred_target` can be ignored by Fetch consumption logic. |

> **Fixed-width encoding for `PCStateBase` fields:** In gem5, `start_pc`,
> `end_pc`, and `pred_target` are `unique_ptr<PCStateBase>` — polymorphic
> types that cannot be directly stored in fixed-width SRAM. In hardware,
> each field is encoded as a fixed-width `PCStateWidth`-bit value. The
> encoding strategy is defined in Section 5.5 of the parent spec. For a
> fixed-length ISA (e.g., RISC-V), `PCStateWidth` equals the virtual
> address width (e.g., 64 bits for RV64). For variable-length ISAs
> (e.g., x86), additional fields such as instruction size or microcode
> offset may be needed; the parent spec's PCState encoding accommodates
> these. The `nullptr` state of `end_pc` (before finalization) is
> represented in hardware by setting `end_pc` to `MaxAddr`, matching
> gem5's `endAddress()` behavior when `endPC` is null at
> [ftq.hh:123-128](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L123-L128).
> This encoding eliminates the need for a dedicated `ftq_end_pc_valid` bit
> per entry — `end_pc == MaxAddr` means invalid/null, any other value means
> valid. Since BAC always finalizes before inserting (making `end_pc` always
> valid at insertion time), the `MaxAddr` value never appears in normal
> operation. An alternative design using an explicit `ftq_end_pc_valid` bit
> (1 bit per entry) is also valid but adds area; the `MaxAddr` encoding is
> recommended as the default for its simplicity and direct correspondence to
> the C++ semantics.
| `is_branch` | `bool` | 1 | Whether the exit instruction is a branch |
| `branch_taken` | `bool` | 1 | Whether the exit branch is predicted taken |
| `bb_idx` | `PredictorHistory*` (gem5 field: `bpuHistory`) | BasicBlockIdxWidth | Checkpoint index (`bb_idx`) into the unified linked-list StorageManager. Replaces gem5's `PredictorHistory*` raw pointer (gem5 field name: `bpuHistory`). This is the universal index across all five storage structures (FTQ, hist_buf, cPred Ckpt, RAS Ckpt, iPred Ckpt). Allocated at prediction time by `StorageManager.alloc(tid)`. On squash, the BPU rewinds to this checkpoint index via `StorageManager.squash_to(tid, bb_idx)`. See Frontend spec Section 2.2 for the StorageManager design. |
| `bpu_history_valid` | `bool` | 1 | Whether the `bb_idx` checkpoint index is still attached (not yet processed by the BPU). In gem5, this is implicit — `bpuHistory != nullptr` means valid. In hardware, the FTQ entry carries an explicit 1-bit flag. This flag is used by `popHead()` to detect Failure Case 1 (residual BPU history requires invalidation). Written by BAC at enqueue (`bpu_history_valid = 1`), cleared by `updatePreDecode()` when the hist_buf entry is reconciled (Case 1: normal match; Case 4: BTB miss branch — new bb_idx allocated, original entry's flag cleared), and by `ftq->squash()` / `StorageManager.reset(tid)` (the FTQ cleanup operation performed by the caller after `squashBpuHistories()` returns). Note: `squashBpuHistories()` restores BPU state only; it does NOT modify FTQ entries — FTQ cleanup is performed by the caller via `ftq->squash()` or `ftq->lock()`. |

> **Note on `tid` field omission:** In the linked-list StorageManager scheme
> (see Frontend spec Section 2.2), thread identification is implicit in the
> per-thread `head[tid]` and `tail[tid]` pointers. The `tid` field is **not
> stored in the FTQ entry** — the StorageManager's per-thread linked list
> naturally segregates entries by thread. This saves ThreadIdWidth bits per
> entry compared to a design that stores `tid` explicitly. The `ftq_tid`
> signal on the `bac_to_ftq` interface is still required, as it identifies
> which thread's linked list to operate on.

> **Note on `ftq_seqnum` — pass-through only:** The FTQ never uses `ft_seqnum`
> for internal logic — no comparison, no indexing, no CAM lookup. It is stored
> at enqueue and forwarded to Fetch (and BAC during `forAllBackward` iteration)
> for their consumption. Implementers should not add seqnum-based lookup logic
> to the FTQ; the FTQ's entry identification is by position (head/tail index),
> not by sequence number.
>
> **Area optimization — `ft_seqnum` SRAM bypass:** Since `ft_seqnum` is
> pass-through only and never used by FTQ-internal logic, it can optionally
> bypass the FTQ SRAM entirely. Instead of storing `FTSeqNumWidth` bits per
> SRAM entry, the sequence number can be forwarded directly from the
> `bac_to_ftq` pipeline register to the `ftq_to_fetch` output (and to the
> iteration interface) without SRAM storage. This saves `FTSeqNumWidth` bits
> per entry (48 bits with the default width), reducing the per-entry SRAM
> footprint from ~253 bits to ~204 bits for RV64 with BasicBlockIdxWidth=8. The
> trade-off is that `ft_seqnum` is not available during debug backward iteration
> (`forAllBackward`) unless BAC maintains its own seqnum tracking. If
> BAC's squash logic does not require the seqnum from FTQ entries (the C++
> code at [bac.cc:464-481](file:///home/cp/gem5/src/cpu/o3/bac.cc#L464-L481)
> only reads `bb_idx` and `bpu_history_valid` from each entry, not `ftSeqNum`), the bypass is
> safe. Implementers should verify that no other consumer requires seqnum
> from the FTQ SRAM before omitting it.

> **FTQ entry size — concrete numerical example (RV64, FTQSize=8):**
>
> | Field | Width | Notes |
> |-------|-------|-------|
> | `ft_seqnum` | 48 bits | FTSeqNumWidth = 48 (default) |
> | `start_pc` | 64 bits | PCStateWidth = 64 (RV64, fixed-length ISA) |
> | `end_pc` | 64 bits | PCStateWidth = 64. `nullptr` encoded as `MaxAddr` (no dedicated valid bit needed) |
> | `pred_target` | 64 bits | PCStateWidth = 64 |
> | `is_branch` | 1 bit | |
> | `branch_taken` | 1 bit | |
> | `bb_idx` | BasicBlockIdxWidth | Implementation-dependent (e.g., 8 bits for 256-entry checkpoint SRAM) |
> | `bpu_history_valid` | 1 bit | |
> | **Total** | **~251 bits** | With BasicBlockIdxWidth=8; `tid` omitted (per-thread head/tail pointers in StorageManager) |
>
> For FTQSize=8: total SRAM = 8 × 251 = 2008 bits ≈ 251 bytes. For FTQSize=16: 502 bytes.
> For x86 (PCStateWidth ≈ 96 bits including microcode offset): total ≈ 8 × (48+3×96+2+8+1) = 8 × 347 = 2776 bits ≈ 347 bytes.

> **FTSeqNum wrap-around:** In gem5, `FTSeqNum` is `InstSeqNum` (= `uint64_t`),
> defined at [ftq.hh:67](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L67). It is
> assigned by BAC at creation and increments monotonically. gem5 does not handle
> wrap-around — with 64-bit width, exhaustion requires 2^64 fetch targets, which
> is infeasible in practice. In hardware, `FTSeqNumWidth` may be narrower (e.g.,
> 48 bits) for area savings. At 48 bits with 1 FT/cycle, wrap-around occurs after
> ~2.8 years of continuous operation at 1 GHz — effectively impossible. If a
> narrower width is chosen (e.g., 32 bits), wrap-around occurs after ~4.3 seconds
> at 1 GHz, which **must** be handled. The recommended approach is:
> - Use `FTSeqNumWidth ≥ 48` bits, making wrap-around impossible in practice.
> - If a narrower width is used, the FTQ must treat a wrapped-around seqnum as
>   younger than any non-wrapped seqnum (unsigned comparison with modular
>   arithmetic). The BAC must also handle this in its age-based squash logic.
> - The `popHead()` and `squash()` operations do not compare seqnums, so they
>   are not affected by wrap-around. Under the new scheme, `squashBpuHistories()`
>   does not use seqnum at all — it uses `get_oldest_bpu_anchor(tid)` which walks
>   forward from `head[tid]` to find the first entry with `bpu_history_valid=True`
>   (see Section 3.5.1a). No seqnum comparison is involved in any FTQ operation.

> **HW Design Note on `bb_idx`:** In gem5, `bpuHistory` is a raw
> `BPredUnit::PredictorHistory*` — a pointer to a plain struct (no linked-list
> pointers). The BPU manages `PredictorHistory` objects in its own internal
> container. The FTQ entry simply holds the pointer as an anchor. In hardware,
> this becomes a fixed-width checkpoint index (`bb_idx`) allocated by the
> unified `StorageManager` (see Frontend spec Section 2.2). The full
> `PredictorHistory` struct in gem5 contains 15+ fields (including `seqNum`,
> `tid`, `pc`, `type`, `predTaken`, `actuallyTaken`, `condPred`, `btbHit`,
> `targetProvider`, `resteered` (dead code — never set to `true`; removed from
> this spec's HW model), `mispredict`, `target`, `bpHistory`, `indirectHistory`,
> `rasHistory`, etc.) — see the top-level spec Section 3.1.1 for the complete
> field listing. A hardware implementation must decide which of these are
> checkpointed in the BPU vs. carried in the FTQ entry. In the HW model,
> the FTQ entry carries a `bpu_history_valid` flag (1 bit) alongside the
> checkpoint index to indicate whether the history anchor is still attached.
> Notably, the `actuallyTaken` field (resolved branch direction) is stored
> in the BPU's metadata SRAM indexed by `bb_idx`, **not** in the
> FTQ entry — the FTQ entry's `branch_taken` field holds only the predicted
> direction at insertion time and is never updated after insertion (see
> Section 7.1 for the full `actuallyTaken` write-back analysis).
>
> **Terminology standardization:** The BAC block spec (Section 1.4) provides
> the authoritative terminology definitions for BPU history concepts,
> including `PredictorHistory`, `bpuHistory`, checkpoint index, speculative
> history state, `predHist`, and FTQ-anchored history. This FTQ spec uses the
> following consistent hardware-facing terminology (aligned with BAC spec
> Section 1.4 and Frontend spec Section 2.2):
> - **`bb_idx`** (BasicBlockIdxWidth bits): The checkpoint index (`bb_idx`) into the
>   unified linked-list StorageManager. Replaces gem5's `PredictorHistory*` raw
>   pointer. Allocated by `StorageManager.alloc(tid)` at prediction time.
> - **`bpu_history_valid`** (1 bit): Explicit flag indicating whether the
>   checkpoint index is still attached. Replaces gem5's implicit
>   `bpuHistory != nullptr` check.
> The gem5-era term `bpuHistory` (raw pointer) is used only when referencing
> the C++ implementation. All hardware-facing descriptions use `bb_idx`
> and `bpu_history_valid`.

**FetchTarget computed properties (used by Fetch):**

These methods on the `FetchTarget` class are used by Fetch to determine how
instructions map to fetch targets. In hardware, these are combinational logic
derived from the entry fields.

| Method | Return | Description | gem5 Location |
|--------|--------|-------------|---------------|
| `startAddress()` | `Addr` | Start PC as raw address (`startPC->instAddr()`) | [ftq.hh:117-121](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L117-L121) |
| `endAddress()` | `Addr` | End PC as raw address (`endPC->instAddr()`), or `MaxAddr` if `endPC` is null | [ftq.hh:123-128](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L123-L128) |
| `size()` | `unsigned` | Byte span from start to end: `endAddress() - startAddress()`. This is the **offset** from start to end, not the inclusive byte count. For a range [S, E] inclusive, the span is E−S and the byte count is E−S+1. See boundary semantics below. | [ftq.hh:130-135](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L130-L135) |
| `inRange(addr)` | `bool` | Whether `addr` falls within the FT's PC range. **Both bounds inclusive**: `startAddr ≤ addr ≤ endAddr`. See boundary semantics below. | [ftq.hh:137-141](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L137-L141) |
| `isExitInst(addr)` | `bool` | Whether `addr` is the exit instruction PC (`addr == endAddress()`) | [ftq.hh:143-147](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L143-L147) |
| `isExitBranch(addr)` | `bool` | Whether `addr` is the exit instruction AND it is a branch (`addr == endAddress() && is_branch`) | [ftq.hh:149-153](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L149-L153) |
| `hasExceeded(addr)` | `bool` | Whether `addr` has gone past the FT's range (**exclusive upper bound**: `addr > endAddress()`) | [ftq.hh:155-159](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L155-L159) |

**Boundary semantics for `inRange()` and `size()`:**

The FT's PC range is `[startAddress(), endAddress()]` with **both bounds
inclusive**. This has the following implications:

- `inRange(addr)` returns `true` when `addr == endAddress()` — the exit
  instruction's PC is considered within range.
- `size()` returns `endAddress() - startAddress()`, which is the **byte span**
  (offset from start to end), not the inclusive byte count. For a range
  [S, E] inclusive covering E−S+1 bytes, `size()` returns E−S. A hardware
  implementation that needs the inclusive byte count must compute
  `endAddress() - startAddress() + 1`.
- `hasExceeded(addr)` uses an **exclusive** upper bound (`addr > endAddress()`),
  meaning `addr == endAddress()` is still in range but `endAddress() + 1` has
  exceeded it.

> **Cross-reference with Fetch spec terminology:** The Fetch stage navigates
> within a fetch target's PC range using two internal offset variables:
> `pcOffset` (byte offset from `start_pc` to the current fetch address,
> at [fetch.cc:1092](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1092)) and
> `blkOffset` (index offset within the I-cache fetch buffer line,
> at [fetch.cc:1188](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1188)). The
> FTQ's `inRange(addr)` check corresponds to Fetch's boundary test
> `pcOffset < curFT->size()`, and `hasExceeded(addr)` corresponds to
> `pcOffset >= curFT->size()`. The authoritative definitions of `pcOffset`
> and `blkOffset` are in the Fetch block spec; this cross-reference is
> provided for readers navigating between the two specs.

**FetchTarget lifecycle in gem5:**

1. **Created** by BAC via `FetchTarget(tid, start_pc, seqNum)` — constructor
   at [ftq.cc:54-63](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L54-L63).
   Only `start_pc`, `tid`, `seqNum` are set; `end_pc`, `pred_target` are null;
   `is_branch` and `taken` default to `false`; `bpuHistory` defaults to `nullptr`.
2. **Finalized** by BAC via `finalize(exit_pc, is_branch, pred_taken, pred_pc)`
   — [ftq.cc:65-73](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L65-L73).
   Sets `end_pc`, `pred_target`, `taken`, `is_branch`. A fetch target is
   finalized when one of two conditions is met:
   - **Branch found:** BAC's BTB lookup detects a branch at `exit_pc`. The FT
     is finalized with `is_branch = true`, `pred_taken` and `pred_target` set
     according to the branch prediction.
   - **Maximum fetch target size reached:** The byte span from `start_pc` to
     the current search address reaches `fetchTargetWidth`
     ([bac.cc:653](file:///home/cp/gem5/src/cpu/o3/bac.cc#L653)). The FT is
     finalized with `is_branch = false`, `branch_taken = false`. The
     `pred_target` field is set to the next sequential PC (the address
     immediately after `end_pc`). The next fetch target will start at this
     next sequential PC. This case occurs when a basic block is longer than
     `fetchTargetWidth` bytes and contains no BTB-resident branches.
3. **bpuHistory attached** by BAC after prediction — the `bpuHistory` pointer
   is assigned directly (public field at [ftq.hh:114](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L114)).
4. **Inserted** into FTQ via `ftq->insert(tid, fetchTarget)`.
5. **Consumed** by Fetch via `ftq->readHead(tid)` then `ftq->popHead(tid)`.
6. **bpuHistory cleared** — set to `nullptr` when the BPU processes the history
   entry (e.g., during squash via `squashBpuHistories()`). If `popHead()`
   finds `bpuHistory != nullptr`, it returns failure.

> **v2.0 HW model difference for lifecycle step 6:** Under the linked-list
> StorageManager scheme (Frontend spec v2.0, Section 3.5.2), `squashBpuHistories()`
> does **NOT** modify FTQ entries — it only restores BPU state via bulk
> `squash_to()` on the four BPU-internal StorageManagers (hist_buf, cPred, RAS,
> iPred). The `bpu_history_valid` flags are cleared by the subsequent FTQ
> cleanup operation performed by the caller: `ftq->squash()` /
> `StorageManager.reset(tid)` for squash types 1–4, or they remain set until
> the lock resolves through `popHead()` failure → `ftq->squash()` for
> PreDecode types 5–6. The gem5 lifecycle step 6 above describes the C++
> behavior where `squashBpuHistories()` iterates backward and sets each
> `bpuHistory = nullptr` — this per-entry clearing does not occur in the HW
> model.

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
- The FTQ uses the linked-list `StorageManager.alloc(tid)` to allocate a new
  entry at the tail of thread `tid`'s linked list (see Frontend spec Section
  2.2.2). The allocation returns an index; the FTQ payload is written to
  `data[index]`, and the entry is linked after the current tail.
- The FTQ must assert `ftq_full[tid]` when `count[tid] >= FTQSize` to
  back-pressure BAC. BAC enters `FTQFull` state when this signal is asserted.
- The entry is not readable by Fetch until it has been finalized (all fields
  populated). In the HW model, the enqueue and finalize happen in the same
  cycle (BAC finalizes before inserting).
- **HW deviation from gem5:** In gem5, BAC directly calls `ftq->insert()`
  in the same cycle it produces the fetch target. In the HW model, the
  `bac_to_ftq` interface uses a registered pipeline register, so the entry
  is visible to FTQ one cycle after BAC produces it (see Section 4.1).
- **Full-FTQ insertion attempt:** In gem5, `insert()` contains an assertion
  (`assert(ftq[tid].size() < numEntries)`) that fires if BAC attempts to
  insert into a full FTQ. In the HW model, BAC must never attempt insertion
  when `ftq_full[tid]` is asserted — the `ftq_full` back-pressure signal
  gates BAC's prediction output, preventing this condition. If a full-FTQ
  insertion is attempted in hardware (e.g., due to a timing violation), the
  entry is dropped and the FTQ contents remain unchanged. This is undefined
  behavior and must be prevented by correct back-pressure flow.

- **Insertion into an Invalid FTQ:** In gem5, `insert()` at
  [ftq.cc:186-196](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L186-L196) does
  not check `ftqStatus` before inserting — it simply calls
  `ftq[tid].push_back(fetchTarget)`. However, BAC always checks
  `ftq->isReady(tid)` before producing a fetch target
  ([bac.cc:402](file:///home/cp/gem5/src/cpu/o3/bac.cc#L402)), so insertion
  into an Invalid FTQ never occurs in practice. In the HW model, BAC must
  not assert `ftq_entry_valid` when `ftq_ready[tid] == 0` (FTQ is Invalid).
  The `ftq_ready` back-pressure signal gates BAC's prediction output, just
  like `ftq_full`. If an insertion into an Invalid FTQ is attempted in
  hardware (e.g., due to a race between BAC's pipeline register write and
  Fetch's invalidate), the entry is dropped and the FTQ contents remain
  unchanged — this is undefined behavior. **Important:** An insertion into an
  Invalid FTQ must NOT automatically transition the FTQ to `Valid` state,
  because the recovery protocol requires BAC to complete
  `squashBpuHistories()` → `ftq->squash()` before the FTQ returns to `Valid`.
  Skipping this sequence would leave BPU history in an inconsistent state.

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

> **Note:** When the FTQ is in `Locked` state, `readHead()` returns the head
> entry. `Locked` is distinct from `Invalid` — the `readHead()` check only
> returns `nullptr` when `ftqStatus[tid] == Invalid` or the queue is empty.
> Since `Locked != Invalid` and the queue is non-empty (lock requires at least
> one entry), `readHead()` successfully returns the head entry. This is
> intentional: the head fetch target remains valid and accessible for Fetch to
> consume even while the rest of the queue is blocked.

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

    ppFTQRemove->notify(ftq[tid].front())     // probe point (FDP prefetcher)
    ftq[tid].pop_front()                      // remove from queue
    stats.removals++
    return ret_val
```

**HW implementation — `StorageManager.release_head(tid)`:**

In hardware, the successful pop path uses `StorageManager.release_head(tid)`
(see Frontend spec Section 2.2.2):
1. `old = head[tid]`
2. `head[tid] = next[old]`
3. `valid[old] = 0`
4. `count[tid]--`
5. If `count[tid] == 0`: `tail[tid] = INVALID`

This is O(1) — a single pointer update and valid-bit clear. No modulo
arithmetic or circular buffer wrapping is needed.

**Failure Case 1 — `bpu_history_valid` still set:**
- **Cause:** The BPU has not yet processed/retired the history entry attached
  to the head fetch target. This happens when the BPU's speculative history
  management has not advanced past this entry.
- **Effect on FTQ:** Transitions to `Invalid` state. The head FT is **not**
  removed (early return before `pop_front`). The stale FT remains at the head.
- **Effect on pipeline:** Fetch sets `mispredict = true`, triggers
  `bacResteer()` which calls `ftq->invalidate(tid)` and signals BAC to squash.
  BAC then calls `squashBpuHistories()` followed by `ftq->squash(tid)`.
- **HW implication:** The FTQ entry with attached history is left in place;
  the squash path must clear it along with all other entries.
- **Timing guarantee:** After a `popHead()` failure (Case 1), the FTQ
  transitions to `Invalid` state. While `Invalid`, Fetch cannot call
  `readHead()` or `popHead()` — both return `nullptr`/no-op. BAC must
  complete the full recovery sequence (`squashBpuHistories()` →
  `ftq->squash(tid)`) before the FTQ returns to `Valid` state. This
  guarantees that `squashBpuHistories()` performs a bulk `squash_to(oldest_anchor)` on
  the four BPU-internal StorageManagers (hist_buf, cPred, RAS, iPred) to restore BPU
  state. FTQ cleanup (including clearing `bpu_history_valid` flags) is performed
  separately by `ftq->squash(tid)`, which BAC calls after `squashBpuHistories()` returns.
- **HW optimization — making Failure Case 1 structurally impossible:** In
  gem5, this failure case arises because the BPU processes history
  asynchronously relative to Fetch's consumption. In hardware, this can be
  made structurally impossible by ensuring that the BPU always processes
  (detaches) the history from the head FTQ entry before Fetch attempts
  `popHead()`. This can be guaranteed by: (a) adding a pipeline stage
  between BPU history processing and Fetch consumption, or (b) having BAC
  clear `bpu_history_valid` on the head entry before signaling Fetch that
  the head is ready. If this timing guarantee is enforced, the
  `bpu_history_valid` check in `popHead()` becomes a debug-only assertion
  rather than a functional failure path. The `bpu_history_valid` flag and
  the Failure Case 1 path should still be implemented as a safety mechanism
  (fallback to invalidate→squash), but the common-case path avoids the
  recovery latency.

**Failure Case 2 — FTQ in `Locked` state:**
- **Cause:** The FTQ was locked by BAC due to a complex instruction that
  requires resteer — either a branch type mismatch between BPU prediction and
  the pre-decoded instruction, or a multi-branch microcoded instruction.
  Before locking, BAC calls `squashBpuHistories()` to detach predictor state.
- **Effect on FTQ:** Transitions to `Invalid` state. The head FT **is** popped
  (execution falls through to `pop_front`) but returns `false`.
- **Effect on pipeline:** Fetch sets `mispredict = true`, triggers
  `bacResteer()` which calls `ftq->invalidate(tid)` (no-op, already Invalid)
  and signals BAC to squash. BAC then calls `squashBpuHistories()` followed
  by `ftq->squash(tid)`.
- **HW implication:** The FT is removed but the FTQ state is invalid; a squash
  is required to restore the BPU to a consistent state and resume normal
  operation.

**In both failure cases:** The caller (Fetch) sets `mispredict = true` and
calls `bacResteer()` at [fetch.cc:1380](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1380).
`bacResteer()` writes a squash signal to the backward bus and calls
`ftq->invalidate(tid)` (NOT `ftq->squash()`). BAC processes the squash
signal on the next cycle, calls `squashBpuHistories()` then `ftq->squash(tid)`
to clear the queue and restore Valid state. A hardware implementation must
handle both failure paths.

#### 2.3.3 Fetch Consumption Model

Fetch consumes FTQ entries in the following loop (simplified from
[fetch.cc:1097-1381](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1097-L1381)):

1. **Read head:** `curFT = ftq->readHead(tid)`. If null (FTQ empty or Invalid),
   Fetch enters `FtqWait` state ([fetch.hh:186](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L186)).
2. **Check PC in range:** `curFT->inRange(this_pc.instAddr())`. If the current
   PC is outside the head FT's range, Fetch calls `bacResteer()` to redirect.
3. **Fetch instructions:** Access I-cache, pre-decode instructions within the
   FT's PC range. For each instruction:
   - If the instruction is the exit branch and is predicted taken, set
     `predictedBranch = true`.
   - If the instruction exits the FT's range, attempt to advance to the next FT.
4. **Advance FT:** When all instructions in the current FT's range have been
   processed, call `ftq->popHead(tid)`:
   - If `popHead()` returns `true`: Read the next head entry via `readHead()`.
     Continue fetching if `maxFTPerCycle` and `maxTakenPredPerCycle` limits
     are not exceeded.
   - If `popHead()` returns `false`: Set `mispredict = true`. Exit the fetch
     loop. After the loop, call `bacResteer(this_pc, tid)` which calls
     `ftq->invalidate(tid)` and signals BAC to squash.

**Bandwidth limits:**
- `maxFTPerCycle`: Maximum number of fetch targets Fetch can consume per cycle
  (default: 1–2). Limits how many times `popHead()` is called per cycle.
- `maxTakenPredPerCycle`: Maximum number of taken-branch predictions consumed
  per cycle (default: 1). Since a taken branch redirects fetch, consuming
  multiple taken predictions per cycle may not be beneficial.

> **Note on `maxFTPerCycle > 1` with synchronous SRAM:** With synchronous SRAM,
> each `popHead()` incurs a 1-cycle bubble while the new head entry is read
> into `ftq_head_reg` (see Section 2.7). This means that `maxFTPerCycle > 1`
> is **ineffective without speculative prefetch** — Fetch cannot consume a
> second fetch target in the same cycle because `ftq_head_valid` is deasserted
> during the SRAM read bubble. **Recommendation:** Use `maxFTPerCycle = 1`
> with standard 1W+1R synchronous SRAM as the default hardware configuration.
> If `maxFTPerCycle > 1` is required, use Option A (second read port, 1W+2R
> SRAM) from Section 2.7 — this is the only option that **guarantees** elimination
> of the 1-cycle bubble on every `popHead()`. Option B (shadow register with
> idle-cycle prefetch) cannot guarantee bubble elimination because idle cycles
> are workload-dependent and not always available. However, for `maxFTPerCycle = 1`
> (the recommended default), Option B provides the best area/performance trade-off
> for typical workloads — see Section 2.7 for the full recommendation.

### 2.4 Squash (`squash`)

Full invalidation of all fetch targets for a thread. Called by **BAC** (not
Fetch) during squash signal processing.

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
  **Note:** In the new hardware model with `StorageManager.reset(tid)`, this
  invariant is relaxed: `ftq.squash(tid)` uses `reset(tid)` which makes all
  entries unreachable (head/tail/count invalidated atomically), so
  pre-clearing `bpu_history_valid` is not functionally required. The invariant
  is retained as a debug assertion for consistency checking but is not a
  functional requirement.
- Squash restores the FTQ to `Valid` state, ready to accept new entries.
- Squash clears the queue in a single cycle (all entries removed atomically).
- The probe point `ppFTQRemove` notifies observers (e.g., FDP prefetcher) for
  each removed entry.

**HW implementation — `StorageManager.reset(tid)`:**

In hardware, `squash(tid)` uses `StorageManager.reset(tid)` (see Frontend spec
Section 2.2.2):
1. Background FSM walks from `head[tid]`, clearing all valid bits.
2. `head[tid] = INVALID`
3. `tail[tid] = INVALID`
4. `count[tid] = 0`
5. `ftqStatus[tid] = Valid`

The head/tail/count update is O(1). The background FSM frees entries over
multiple cycles without blocking prediction restart. This replaces the old
circular buffer pointer reset (`head=0, tail=0`) — the linked list uses
`INVALID` sentinels instead of modulo arithmetic.

**Squash sources — all processed by BAC:**

| Source | Trigger Path | BAC Handler |
|--------|-------------|-------------|
| **Commit squash** (mispredict from IEW) | IEW → Commit → backward bus → BAC `checkAndUpdateBPUSignals()` | BAC calls `squashBpuHistories(tid)` then `ftq->squash(tid)` at [bac.cc:300-301](file:///home/cp/gem5/src/cpu/o3/bac.cc#L300) |
| **Decode squash** (early mispredict) | Decode → backward bus → BAC `checkAndUpdateBPUSignals()` | BAC calls `squashBpuHistories(tid)` then `ftq->squash(tid)` at [bac.cc:343-344](file:///home/cp/gem5/src/cpu/o3/bac.cc#L343) |
| **Fetch squash** (popHead failure / PC out of range) | Fetch `bacResteer()` → backward bus → BAC `checkSignalsAndUpdate()` | Fetch calls `ftq->invalidate(tid)`. BAC later calls `squashBpuHistories(tid)` then `ftq->squash(tid)` at [bac.cc:367-368](file:///home/cp/gem5/src/cpu/o3/bac.cc#L367) |
| **Drain** (CPU draining) | BAC `checkSignalsAndUpdate()` | BAC calls `squashBpuHistories(tid)` then `ftq->squash(tid)` at [bac.cc:388-389](file:///home/cp/gem5/src/cpu/o3/bac.cc#L388) |

> **PreDecode types 5–6** (branch type mismatch, multi-branch microcoded) use `ftq.lock` instead of `ftq.squash` — see Section 2.6 for details. The BPU action for corrective squashes (types 1–2) includes `bpu.squash(bb_idx, pc, taken, tid)`; non-corrective squashes (types 3–6) have no BPU correction or a fresh predict follows. See Frontend spec Section 3.5.1 for the complete squash type taxonomy.
>
> **Squash type taxonomy — FTQ actions (from Frontend spec Section 3.5.1):**
>
> | Type | Trigger | FTQ Action |
> |------|---------|-----------|
> | 1 | Commit mispredict | `squashBpuHistories()` + `ftq.squash()` |
> | 2 | Decode mispredict | `squashBpuHistories()` + `ftq.squash()` |
> | 3 | Fetch resteer | `squashBpuHistories()` + `ftq.squash()` |
> | 4 | Drain stall | `squashBpuHistories()` + `ftq.squash()` |
> | 5 | PreDecode type mismatch | `squashBpuHistories()` + `ftq.lock()` |
> | 6 | PreDecode multi-branch | `squashBpuHistories()` + `ftq.lock()` |

> **Important:** In all cases, `squashBpuHistories()` is called **before**
> the FTQ action (`ftq->squash()` for squash types 1–4, or `ftq->lock()` for
> PreDecode types 5–6). The ordering is critical because `squash()` asserts that
> all `bpuHistory` pointers are `nullptr` (debug-only under the new scheme — see
> Section 2.4 invariant relaxation note). `squashBpuHistories()` walks
> forward from the FTQ head to find the oldest anchor entry, then performs a
> bulk `squash_to()` across all 4 BPU SRAMs (see Frontend spec Section 2.2.2 for the `squash_to()` operation definition and Section 3.5.2 for the complete `squashBpuHistories()` flow).
> This achieves O(1) prediction restart — the BPU can resume predictions
> immediately after the anchor is identified and `squash_to()` is applied,
> without waiting for per-entry cleanup.
>
> **Terminology — squash, invalidate, and redirect:** This spec uses several
> related but distinct terms for FTQ recovery operations:
>
> | Concept | Scope | Effect on FTQ | Trigger | Caller |
> |---------|-------|---------------|---------|--------|
> | **BPU-squash** (`squashBpuHistories()`) | BPU (reads FTQ entries to find `oldest_anchor`; does NOT modify FTQ state) | Walks forward from head to find oldest anchor, then bulk `squash_to()` for all 4 BPU SRAMs. `bpu_history_valid` flags are cleared by the subsequent FTQ action: `ftq->squash()` / `StorageManager.reset(tid)` for types 1–4; for types 5–6 (`ftq->lock()`), the flags remain set until the lock resolves through `popHead()` failure → `ftq->squash()`. No FTQ status change — FTQ cleanup (`ftq->squash()` or `ftq->lock()`) is performed by the caller (BAC) after `squashBpuHistories()` returns. | BAC processes squash signal | BAC |
> | **FTQ-squash** (`ftq->squash()`) | FTQ-only | Clears all entries, restores Valid state | BAC after BPU-squash completes | BAC |
> | **FTQ-lock** (`ftq->lock()`) | FTQ-only | Blocks consumption (head remains accessible), used for PreDecode types 5–6 | BAC after BPU-squash completes (PreDecode) | BAC |
> | **FTQ-invalidate** (`ftq->invalidate()`) | FTQ-only | Blocks Fetch consumption (→ Invalid), no entry clearing | `popHead()` failure or PC out-of-range | Fetch |
> | **Redirect** | Pipeline-wide | Indirect: redirect → BAC processes squash signal → BPU-squash → FTQ-squash or FTQ-lock | IEW mispredict, Decode mispredict, Fetch `bacResteer()`, trap/interrupt | IEW/Decode/Fetch |
>
> **Key relationships:**
> - The ordering invariant is always: BPU-squash → FTQ action. The FTQ action
>   is `ftq->squash()` for squash types 1–4, or `ftq->lock()` for PreDecode
>   types 5–6. For `ftq->squash()`, all `bpuHistory` must be `nullptr` as a
>   debug assertion (functionally relaxed under the new scheme — see Section 2.4);
>   BPU-squash ensures this precondition.
> - The typical recovery flow is: redirect signal → BAC processes it → BPU-squash
>   → FTQ-squash (types 1–4) or FTQ-lock (types 5–6). Fetch may call FTQ-invalidate
>   as an intermediate step (blocking consumption before BAC completes the full
>   squash or lock).
> - The top-level spec's `redirect_valid` signal (Section 3.1.7) is the logical
>   IEW→BAC redirect indicator; it does not directly connect to the FTQ — BAC
>   mediates the FTQ-squash after receiving the redirect.
>
> **The FTQ is purely passive in recovery** — it never initiates a squash on
> its own. All recovery actions are driven by external agents:
> - `ftq_squash[tid]` is asserted by **BAC** after processing a redirect or
>   drain signal.
> - `ftq_invalidate[tid]` is asserted by **Fetch** in `bacResteer()`.
> - `ftq_lock[tid]` is asserted by **BAC** during pre-decode.
>
> The FTQ does not have an internal recovery FSM or timer. It simply responds
> to control signals by updating its status register and pointer state. This
> design keeps the FTQ simple and avoids the need for the FTQ to observe the
> backward bus or track recovery progress. Implementers should not add
> recovery initiation logic to the FTQ — all recovery coordination belongs in
> BAC and Fetch.

> **Iteration timing:** `squashBpuHistories()` is called in the same BAC cycle
> as the squash signal processing, immediately before `ftq->squash(tid)`. Under
> the new scheme aligned with the Frontend spec, the forward walk from head to
> find the oldest anchor and the subsequent bulk `squash_to()` across all 4 BPU
> SRAMs complete in O(1) time for prediction restart — the BPU can resume
> predictions immediately after the anchor is identified. The background FSM
> in `StorageManager.reset(tid)` handles entry cleanup over multiple cycles
> without blocking prediction restart. This replaces the old per-entry backward
> walk which required O(FTQSize) cycles. The total squash latency in HW is
> therefore O(1) cycles for prediction restart (anchor identification +
> `squash_to()`), with background FSM cleanup occurring off the critical path.

> **New Scheme — Critical Path Latency (O(1)):** Under the new scheme,
> `squashBpuHistories()` uses forward iteration from head to find the
> `oldest_anchor`, then applies bulk `squash_to()`. Prediction restart is
> O(1) — it can begin as soon as `oldest_anchor` is identified (typically
> 1 cycle, since the first FTQ entry usually has `bpu_history_valid=True`).
> The `oldest_anchor` is obtained by forward iteration from `head[tid]`
> (see Section 3.5.1a). Once found, it is passed to `squash_to(tid,
> oldest_anchor)` for all 4 BPU SRAMs.

**Background FSM cleanup latency (off critical path):** After the O(1)
`squash_to()`, a background FSM frees entries from `oldest_anchor` to the
old tail over multiple cycles. In the old gem5 model, backward iteration
processed one entry per cycle. The table below shows background cleanup
latency for reference:

| FTQSize | Background FSM Cleanup | Total Fetch-initiated Recovery |
|---------|-----------------------|-------------------------------|
| 4 | 4 cycles | 7 cycles |
| 8 (default) | 8 cycles | 11 cycles |
| 16 | 16 cycles | 19 cycles |

The total Fetch-initiated recovery includes 3 base cycles (Section 4.3.2) plus
the background cleanup. For FTQSize ≤ 16, the total recovery latency is
manageable. Larger FTQSize values (e.g., 32) would require a multi-entry
drain bandwidth to avoid excessive background cleanup latency.

**squashSanityCheck():** A debug-only verification at [ftq.cc:210-216](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L210-L216)
that asserts all `bpu_history_valid` flags in the FTQ are `0` (no residual
BPU history attached). In gem5, this is called after `squashBpuHistories()`
(which sets each `bpuHistory = nullptr`). Under the new scheme, this check
must be called after `ftq->squash()` / `StorageManager.reset(tid)` (not after
`squashBpuHistories()`) because `squashBpuHistories()` does NOT modify FTQ
entries — it only restores BPU state. The `bpu_history_valid` flags are cleared
by `ftq->squash()` / `StorageManager.reset(tid)`. In hardware, this check can be
omitted or implemented as a configurable debug assertion that fires only in
verification/simulation modes.

**Hardware squash optimization — `StorageManager.reset(tid)`:** In gem5, `squash()`
iterates over all entries to fire `ppFTQRemove` probe points before calling
`ftq[tid].clear()` ([ftq.cc:201-205](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L201-L205)).
The iteration exists solely for probe point notification — it has no functional
effect on FTQ state. In hardware, if probe points are omitted (see Section 7.5),
the squash operation uses `StorageManager.reset(tid)` (see Frontend spec Section
2.2.2) which performs a single-cycle head/tail/count pointer reset:

```
procedure squash_hw(tid):
    head[tid] = INVALID
    tail[tid] = INVALID
    count[tid] = 0
    ftqStatus[tid] = Valid
    // Background FSM: walk from old head, clear valid bits
```

This completes in **1 cycle** for the pointer update. Under the new scheme,
`squashBpuHistories()` does NOT modify FTQ entries — it only restores BPU state
via `squash_to()` on the BPU-internal StorageManagers (see Frontend spec Section
3.5.2). The `bpu_history_valid` flags do not need to be pre-cleared because
`StorageManager.reset(tid)` makes all entries unreachable (head/tail/count
invalidated atomically, valid bits cleared by background FSM). The SRAM entries
are logically invalidated by the pointer reset; no per-entry write is needed.
The background FSM frees entries over multiple cycles without blocking prediction
restart. If debug/trace taps are required, they can be implemented as a
background scan that reads invalidated entries after the pointer reset, without
blocking the squash completion.

**Clock-gating recommendation:** When the FTQ is in `Invalid` state, entries
remain in the SRAM but are unreachable by Fetch. However, the SRAM must **not**
be clock-gated during the `Invalid`→`squash` interval because `squashBpuHistories()`
reads SRAM entries before `ftq->squash()` and requires the SRAM to be powered.
The recommended approach is to clock-gate **only after `squash()` restores `Valid`
state with an empty queue** — at this point, no active entries remain and no
reads are needed until BAC produces new entries. The clock-gating control signal
is derived from `ftqStatus[tid] == Valid && count[tid] == 0` (queue is Valid
and empty). **Never clock-gate when `ftqStatus[tid] == Invalid && count[tid] > 0`**,
as the SRAM entries are still needed by `squashBpuHistories()`.

### 2.5 Invalidate (`invalidate`)

Mark the FTQ as `Invalid` without clearing entries. Called by **Fetch** (not
BAC) to immediately block further consumption while BAC processes the squash.

**gem5 implementation** at [ftq.cc:142-149](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L142-L149):

```
procedure invalidate(tid):
    if !ftq[tid].empty():
        ftqStatus[tid] = Invalid
```

**Key semantics:**
- Only transitions to `Invalid` if the queue is **non-empty**. If the queue is
  empty, `invalidate()` is a no-op (the FTQ remains in its current state).
- Does **not** clear entries or reset pointers. Entries remain in the queue
  until BAC calls `squash()`.
- Does **not** clear `bpu_history_valid` flags. BAC must call
  `squashBpuHistories()` (BPU state restoration) followed by `ftq->squash()` (FTQ cleanup) to clear them.
- After invalidation, `readHead()` returns `nullptr` and `isReady()` returns
  `false`, preventing Fetch from consuming stale entries.

**Two distinct use cases for `invalidate()`:**

| Use Case | Trigger | FTQ State Before | Effect |
|----------|---------|-------------------|--------|
| **popHead failure** (Case 1: `bpu_history_valid` still set) | Fetch calls `popHead()` → returns `false` → Fetch calls `bacResteer()` | Already `Invalid` (popHead set it) | No-op: FTQ is already Invalid. `bacResteer()` still calls `invalidate()` for uniformity, but the state does not change. |
| **PC out-of-range or popHead failure** (Case 2: FTQ Valid) | Fetch detects PC outside head FT's range, or popHead failure on Locked FTQ (which already set Invalid) → Fetch calls `bacResteer()` | `Valid` (PC out-of-range) or `Invalid` (Locked popHead) | If `Valid`: transitions to `Invalid`, blocking further Fetch consumption. If already `Invalid`: no-op. |

In both cases, `bacResteer()` unconditionally calls `ftq->invalidate(tid)`.
The `invalidate()` call is idempotent when the FTQ is already Invalid.

**Relationship between `invalidate()` and `squash()`:**

These are complementary operations with different callers and effects:

| Aspect | `invalidate()` | `squash()` |
|--------|---------------|------------|
| **Caller** | Fetch (in `bacResteer()`) | BAC (during squash signal processing) |
| **Effect on entries** | None — entries remain | All entries cleared |
| **Effect on status** | → `Invalid` (if non-empty) | → `Valid` |
| **Effect on `bpu_history_valid`** | None | Cleared by `ftq->squash()` / `StorageManager.reset(tid)` |
| **Timing** | Immediate (same cycle as `bacResteer()`) | Next cycle (after BAC processes squash signal) |
| **Purpose** | Quickly block Fetch consumption | Fully clear and restore FTQ |

**Typical recovery flow (Fetch-initiated):**

1. **Cycle N:** Fetch detects `popHead()` failure or PC out of range.
   Fetch calls `bacResteer()`:
   - Writes `fetchInfo[tid].squash = true` and `fetchInfo[tid].nextPC` to
     backward bus ([fetch.cc:766-767](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L766-L767)).
   - Calls `ftq->invalidate(tid)` ([fetch.cc:769](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L769)).
   - FTQ transitions to `Invalid`. Fetch cannot consume further entries.
2. **Cycle N+1:** BAC reads the squash signal from the backward bus.
   BAC calls `squashBpuHistories(tid)` then `ftq->squash(tid)`.
   FTQ transitions to `Valid` with an empty queue.
3. **Cycle N+2:** BAC re-enters `Running` state and begins producing new
   fetch targets from the corrected PC.

### 2.6 Lock and Unlock

#### 2.6.1 Lock (`lock`)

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

#### PreDecode Reconciliation Effects on FTQ

| Case | Condition | FTQ Effect |
|------|-----------|------------|
| 1 — Normal match | Exit branch, type matches prediction | `bb_idx` cleared from FTQ entry, `bpu_history_valid` set to False, `popHead()` succeeds |
| 2 — Type mismatch | Exit branch, type differs from prediction | `squashBpuHistories()` + `ftq.lock(tid)`, fresh `predict()` follows |
| 3 — Multi-branch microcoded | Multiple branches in one instruction | `squashBpuHistories()` + `ftq.lock(tid)`, fresh `predict()` follows |
| 4 — BTB miss branch | Branch not detected during generateFetchTargets | Fresh `predict()` allocates new bb_idx, `insert_after()` into hist_buf, original FTQ entry's `bb_idx` cleared, `bpu_history_valid` set to False |

Before calling `ftq->lock(tid)`, BAC calls `squashBpuHistories()` to restore BPU
speculative state via bulk `squash_to()`. `ftq->lock(tid)` then locks the FTQ.
The `bpu_history_valid` flags on FTQ entries are cleared only when `ftq->squash(tid)`
or `StorageManager.reset(tid)` is called, not by `squashBpuHistories()` itself.

**Lock semantics:**
- The head fetch target remains **valid and accessible** via `readHead()`.
  Fetch can still consume the current head.
- All other (non-head) fetch targets are effectively invalid — they will be
  squashed when the lock resolves.
- When `popHead()` is called on the locked FTQ, it returns `false` and the
  FTQ transitions to `Invalid`. The head FT **is** removed from the queue.
- The lock resolves through the `popHead()` failure path (see Section 2.6.2).

> **Note on `isReady()` returning `true` for Locked state:** `isReady()` at
> [ftq.cc:152-155](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L152-L155) returns
> `ftqStatus[tid] != Invalid`. Since `Locked != Invalid`, `isReady()` returns
> `true` for a Locked FTQ. This means BAC's `isReady()` check at
> [bac.cc:402](file:///home/cp/gem5/src/cpu/o3/bac.cc#L402) would pass for a
> Locked FTQ. However, BAC's state machine prevents insertion: when BAC detects
> `isLocked(tid)` at [bac.cc:410](file:///home/cp/gem5/src/cpu/o3/bac.cc#L410),
> it transitions to `FTQLocked` state and stops producing new entries. Similarly,
> `insert()` at [ftq.cc:186-196](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L186-L196)
> does not check `ftqStatus` — it only asserts `!isFull()`. Insertion into a
> Locked FTQ is prevented by BAC's `FTQLocked` state machine, not by the FTQ
> itself. A hardware implementation must ensure that BAC does not assert
> `ftq_entry_valid` when the FTQ is in Locked state — the `ftq_locked[tid]`
> status signal gates BAC's prediction output, just like `ftq_full[tid]`.

> **Note on BAC `FTQLocked` state:** After BAC calls `ftq->lock(tid)`, BAC
> detects the lock on the next `checkSignalsAndUpdate()` call: when
> `bacStatus[tid] == Running && ftq->isLocked(tid)`, BAC transitions to
> `FTQLocked` state ([bac.cc:410-414](file:///home/cp/gem5/src/cpu/o3/bac.cc#L410-L414)).
> BAC remains in `FTQLocked` until `!ftq->isLocked(tid)`, at which point it
> would transition back to `Running` ([bac.cc:416-420](file:///home/cp/gem5/src/cpu/o3/bac.cc#L416-L420)).
> However, in practice, `popHead()` failure sets the FTQ to `Invalid` (not
> `Locked`), so BAC will see `!isLocked()` but also `!isReady()`, causing it
> to enter `Idle` until a squash signal arrives and restores the FTQ to `Valid`.

#### 2.6.2 Unlock

The FTQ is **not explicitly unlocked**. Instead, the lock resolves through
the `popHead()` failure path:

1. Fetch calls `popHead(tid)` → returns `false`, FTQ → `Invalid`, head FT popped.
2. Fetch sets `mispredict = true`, calls `bacResteer()`.
3. `bacResteer()` calls `ftq->invalidate(tid)` (no-op since already Invalid)
   and writes squash signal to backward bus.
4. BAC processes the squash signal, calls `ftq->squash(tid)` which clears the
   queue and restores `Valid` state.
5. BAC restarts from the corrected PC.

> **CL implementation note:** The `unlock()` method exists as a placeholder
> for interface compatibility but is implemented as a **no-op** — it performs
> no state transition. This aligns with the spec's statement that "the FTQ is
> not explicitly unlocked." A `Locked → Valid` direct transition via `unlock()`
> would contradict the spec's lock resolution path, which always goes through
> `popHead()` failure → `Invalid` → BAC `squash()` → `Valid`. Implementing
> `unlock()` as a direct `Locked → Valid` transition would bypass the required
> squash recovery sequence and leave BPU history in an inconsistent state.

### 2.7 Per-Thread State

The FTQ maintains fully independent per-thread state for SMT support, managed
by the unified linked-list `StorageManager` (see Frontend spec Section 2.2).

| State Variable | Type | Description |
|----------------|------|-------------|
| `ftq[tid]` | `list<FetchTargetPtr>` (gem5) / Linked-list StorageManager (HW) | Per-thread queue of fetch targets. In hardware, the StorageManager provides `data[N]`, `next[N]`, `valid[N]`, `head[T]`, `tail[T]`, `count[T]`. |
| `ftqStatus[tid]` | `Status` enum | Per-thread FTQ status (Invalid, Valid, Locked) |
| `count[tid]` | `unsigned` (implicit in gem5 via `list.size()`) | Number of entries in per-thread queue. In hardware, this is `StorageManager.count[tid]`. |
| `ftq_head_reg[tid]` | N/A (gem5 returns pointer) / FetchTarget struct register (HW) | Registered copy of the head entry for combinational access by Fetch. In gem5, `readHead()` returns `ftq[tid].front()` — a direct pointer providing zero-latency access. In hardware, a pure SRAM read has 1-cycle latency, so the head entry must be held in a register to enable same-cycle combinational output on the `ftq_to_fetch` interface. Updated when: (a) a new entry becomes head after `popHead()` advances the head pointer via `StorageManager.release_head(tid)` — requires a 1-cycle SRAM read of `data[head[tid]]` before the register is updated (see SRAM read latency note below), (b) an `insert()` into an empty queue makes the new entry the head — the entry is written to SRAM in the same cycle and can be forwarded to `ftq_head_reg` without an additional SRAM read, (c) `squash()` or `resetState()` clears the queue (register invalidated). The register is gated by `ftq_head_valid`: when the FTQ is Invalid or empty, the register contents are don't-care and Fetch must not consume them. |
| `iter_idx[tid]` | N/A (gem5 uses list iterator) / log2(N) bits (HW) | Iteration index for backward iteration (debug/diagnostic only). Under the new scheme, BAC's `squashBpuHistories()` uses forward iteration and bulk `squash_to()`; it does **not** use backward iteration. `forAllBackward` is retained only for debug or consistency-check purposes (see Section 2.11). In gem5, `forAllBackward` uses `std::list::rbegin/rend` iterators — no explicit index is needed. In hardware, the linked-list StorageManager supports traversal from tail via `next` pointers. The iteration protocol walks the linked list from `tail[tid]` backward by following `next` pointers (see Section 3.5.1). Set to `tail[tid]` on `ftq_iter_start`, advanced via `next` pointers on `ftq_iter_next`. Only active during a debug backward iteration sequence; don't-care otherwise. See Section 3.5.1 for the iteration protocol. |

> **SRAM read latency for `ftq_head_reg` update after `popHead()`:** After a
> successful `popHead()`, the head pointer advances to the next entry via
> `StorageManager.release_head(tid)`. In gem5, `ftq[tid].front()` immediately
> returns the new head (linked list, O(1), zero latency). In hardware, the
> linked-list StorageManager requires a read cycle to access the new head
> entry at `data[head[tid]]`. With a synchronous SRAM:
>
> | Cycle | Event |
> |-------|-------|
> | N | `popHead()` request. `StorageManager.release_head(tid)`: `head[tid] = next[old]`. SRAM read initiated at new `head[tid]` address. |
> | N+1 | SRAM read data available. `ftq_head_reg[tid]` updated at clock edge. New head entry available combinationally to Fetch. |
>
> This introduces a **1-cycle bubble** after `popHead()` where the new head
> entry is not yet available in `ftq_head_reg`. During this bubble,
> `ftq_head_valid[tid]` must be deasserted (or held from the previous value if
> the queue is now empty). Fetch must wait one cycle before reading the new
> head entry. This latency is unavoidable with synchronous SRAM; it can be
> hidden by prefetching the next entry speculatively when the current head is
> first read (read-ahead of the head pointer), at the cost of a second read
> port or a small shadow register.
>
> **Speculative prefetch — concrete read-port requirements:**
>
> | Option | SRAM Ports Required | Mechanism | Trade-off |
> |--------|---------------------|-----------|-----------|
> | **A: Second read port** | 1W + 2R | Read `data[next[head[tid]]]` on Read port 2 while Fetch reads `data[head[tid]]` on Read port 1. Store in `ftq_next_reg` shadow register. On `popHead()`, promote `ftq_next_reg` → `ftq_head_reg` combinationally (0-cycle bubble). | Highest area cost (2R SRAM), but eliminates bubble entirely. |
> | **B: Shadow register with idle-cycle prefetch** | 1W + 1R | During cycles where Read port 1 is idle (Fetch not consuming, e.g., I-cache miss stall), prefetch `data[next[head[tid]]]` into `ftq_next_reg`. On `popHead()`, promote if valid; otherwise fall back to 1-cycle SRAM read. | Low area cost (1R SRAM + 1 register), but prefetch only available if there was an idle cycle. |
> | **C: Time-multiplexed read** | 1W + 1R (shared) | In the same cycle as `popHead()`, issue two SRAM reads: (1) the current head for the pop operation (first half-cycle), (2) the next head for the register update (second half-cycle). Requires dual-edge or time-multiplexed SRAM. | Moderate complexity; depends on SRAM timing characteristics. |
>
> **Recommendation:** **Option B (shadow register with idle-cycle prefetch) is the
> recommended default configuration** — it offers the best area/performance
> trade-off for typical workloads. I-cache miss stalls provide frequent idle
> cycles for prefetching. Option A is justified only for designs where the
> 1-cycle bubble on every `popHead()` is unacceptable (e.g., very short basic
> blocks with high branch density).
>
> **Alternative — asynchronous SRAM (combinational read):** If the FTQ SRAM
> supports combinational (asynchronous) read, the new head entry is available
> in the same cycle as the pointer advance. In this case, `ftq_head_reg` can
> be updated combinationally within Cycle N, and no bubble occurs. However,
> asynchronous SRAM has timing and area implications that may not be suitable
> for all implementations. The spec assumes synchronous SRAM (1-cycle read
> latency) as the default; implementations using asynchronous SRAM may reduce
> the bubble to zero.
>
> **`insert()` into empty queue — no SRAM read needed:** When BAC inserts an
> entry into an empty queue, the entry data is available from the `bac_to_ftq`
> pipeline register. Since `bac_to_ftq` is a registered interface, the data
> arrives one cycle after BAC produces it (cycle N+1 if BAC produced in cycle N).
> The FTQ can forward this data directly to `ftq_head_reg` in cycle N+1 without
> an additional SRAM read, avoiding the 1-cycle bubble.

> **Concurrent `popHead()` + `insert()` SRAM timing:** When a `popHead()` and
> an `insert()` occur in the same cycle, the SRAM write (at the newly allocated
> index from `StorageManager.alloc(tid)`) and the SRAM read for the new head
> (at `next[old_head]`) target different addresses and use different ports
> (write port vs. read port). There is no SRAM port conflict. The net count
> change is `count_next = count - 1 + 1 = count` (unchanged). The new head
> entry after the pop requires a 1-cycle SRAM read bubble, unless the inserted
> entry happens to be the new head (i.e., the queue had exactly 1 entry before
> the concurrent operations, making the inserted entry the new head after the
> pop removes the old one — in this case, data can be forwarded from
> `bac_to_ftq` to `ftq_head_reg` without an SRAM read).

> **Throughput impact of the 1-cycle `popHead()` bubble:** With synchronous
> SRAM, the 1-cycle bubble after each `popHead()` reduces effective FTQ
> dequeue throughput. The impact depends on the average number of cycles Fetch
> spends consuming each fetch target:
>
> | Scenario | Cycles per FT (consume + bubble) | Effective Throughput | Utilization |
> |----------|----------------------------------|---------------------|-------------|
> | Single-instruction FTs (back-to-back branches) | 1 + 1 = 2 | 0.5 FT/cycle | 50% |
> | 2-instruction FTs | 2 + 1 = 3 | 0.33 FT/cycle | 67% |
> | 4-instruction FTs (typical basic block) | 4 + 1 = 5 | 0.2 FT/cycle | 80% |
> | 8-instruction FTs | 8 + 1 = 9 | 0.11 FT/cycle | 89% |
>
> The bubble is most impactful for short basic blocks (1–2 instructions),
> where it reduces throughput by 33–50%. For typical basic blocks (4+
> instructions), the bubble overhead is ≤20%. The speculative prefetch
> options above can eliminate this bubble entirely at the cost of additional
> SRAM ports or registers.

> **`ftq_head_valid` / `ftq_head_reg` next-state truth table:** The following
> table defines the next-state logic for `ftq_head_valid` and `ftq_head_reg`
> covering all concurrent events. Priority: squash > iter_start > popHead failure >
> popHead success > insert > invalidate. "Pending SRAM read" means a `popHead()` was
> issued in the previous cycle and the new head data is not yet in the register.
>
> **Common-case summary (before the full truth table):**
> - **Successful popHead with entries remaining:** `ftq_head_valid` deasserted for 1 cycle (SRAM read bubble), then re-asserted when new head data arrives in `ftq_head_reg`.
> - **Successful popHead emptying the queue:** `ftq_head_valid` stays deasserted until a new entry is inserted.
> - **Insert into empty queue:** `ftq_head_valid` asserted immediately (data forwarded from `bac_to_ftq`, no SRAM read needed).
> - **Squash or iter_start:** `ftq_head_valid` deasserted immediately; re-asserted after squash completes and new entries arrive, or after iteration finishes and squash clears the queue.
> - **PopHead failure or invalidate:** `ftq_head_valid` deasserted (FTQ → Invalid, consumption blocked).
>
> | squash | iter_start | popHead success | popHead fail | insert | invalidate | count_next | ftq_head_valid_next | ftq_head_reg_next | Notes |
> |--------|------------|----------------|-------------|--------|------------|------------|--------------------|--------------------|-------|
> | 1 | X | X | X | X | X | 0 | 0 | don't-care | Squash clears all; register invalidated |
> | 0 | 1 | X | X | X | X | count | 0 | don't-care | Iteration start: deassert head_valid to block Fetch consumption during squashBpuHistories() |
> | 0 | 0 | 1 | 0 | 0 | 0 | count-1 | count_next>0 ? (pending SRAM read, valid next cycle) : 0 | count_next>0 ? (SRAM read pending) : don't-care | Successful pop; 1-cycle bubble if queue not empty |
> | 0 | 0 | 1 | 0 | 1 | 0 | count-1+1 | count_next>0 ? (pending SRAM read or forward) : 0 | count_next>0 ? (SRAM read pending) : don't-care | Concurrent pop+insert; net count unchanged if both |
> | 0 | 0 | 0 | 1 | X | 0 | count or count-1 | 0 | don't-care | Pop failure → Invalid; register invalidated |
> | 0 | 0 | 0 | 0 | 1 | 0 | count+1 | count_next==1 ? 1 (forward from bac_to_ftq) : ftq_head_valid | count_next==1 ? bac_to_ftq data : ftq_head_reg | Insert into empty queue: forward data, assert valid |
> | 0 | 0 | 0 | 0 | 0 | 1 | count | count>0 ? 0 : ftq_head_valid | count>0 ? don't-care : ftq_head_reg | Invalidate: deassert valid if non-empty |
> | 0 | 0 | 0 | 0 | 0 | 0 | count | ftq_head_valid | ftq_head_reg | No change |
>
> **Key rules:**
> - `ftq_head_valid_next` is `1` only when: (a) `count_next > 0` AND `ftqStatus_next != Invalid` AND no pending SRAM read, or (b) data is forwarded from `bac_to_ftq` (insert into empty queue).
> - After a successful `popHead()` with `count_next > 0`, there is a 1-cycle SRAM read bubble: `ftq_head_valid` is deasserted for 1 cycle, then re-asserted when the SRAM read completes.
> - After a successful `popHead()` with `count_next == 0` (queue emptied), `ftq_head_valid` stays deasserted until a new entry is inserted.

### 2.8 Query Operations

| Operation | gem5 Method | Description |
|-----------|-------------|-------------|
| Free entries | `numFreeEntries(tid)` | Returns `numEntries - ftq[tid].size()` |
| Current size | `size(tid)` | Returns `ftq[tid].size()` |
| Is full | `isFull(tid)` | Returns `ftq[tid].size() >= numEntries` |
| Is empty | `isEmpty(tid)` | Returns `ftq[tid].empty()` |
| Is ready | `isReady(tid)` | Returns `ftqStatus[tid] != Invalid`. Used by BAC to check if FTQ can accept entries. |
| Is head ready | `isHeadReady(tid)` | Returns `ftqStatus[tid] != Invalid && ftq[tid].size() > 0`. Primary check used by Fetch before calling `readHead()`. |
| Is locked | `isLocked(tid)` | Returns `ftqStatus[tid] == Locked`. Used by BAC to detect lock state and transition to `FTQLocked`. |

### 2.9 Reset

```
procedure resetState(tid):
    ftq[tid].clear()
    ftqStatus[tid] = Valid
```

**Power-on / warm reset behavior:** The FTQ constructor calls `resetState(tid)`
for all threads at [ftq.cc:91-93](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L91).
In the C++ code, `resetState()` is also called by BAC's `clearStates()` at
[bac.cc:158](file:///home/cp/gem5/src/cpu/o3/bac.cc#L158), which is invoked
when a thread is removed from the CPU
([cpu.cc:658](file:///home/cp/gem5/src/cpu/o3/cpu.cc#L658)) or during BAC's
`resetStage()` ([bac.cc:162-167](file:///home/cp/gem5/src/cpu/o3/bac.cc#L162)).

**Initial signal states after reset:**

| Signal | Initial Value | Rationale |
|--------|--------------|-----------|
| `ftqStatus[tid]` | Valid | Queue is empty and ready to accept entries |
| `count[tid]` | 0 | No entries in queue |
| `head[tid]`, `tail[tid]` | INVALID | Pointers at INVALID sentinel (empty queue) |
| `ftq_head_valid[tid]` | 0 | No head entry available (queue empty) |
| `ftq_head_ready[tid]` | 0 | `Valid && count > 0` is false (count = 0) |
| `ftq_empty[tid]` | 1 | Queue is empty |
| `ftq_full[tid]` | 0 | `count >= FTQSize` is false (count = 0) |
| `ftq_ready[tid]` | 1 | `ftqStatus != Invalid` is true (Valid) |
| `ftq_locked[tid]` | 0 | `ftqStatus == Locked` is false (Valid) |

**Reset sequencing:** BAC's `clearStates()` resets both BAC state and the FTQ
in the same call. The ordering is: (1) BAC sets its own `bacPC[tid]` and
`bacStatus[tid] = Running`, (2) BAC calls `ftq->resetState(tid)`. After reset,
BAC can immediately begin producing fetch targets for the thread. No
cross-thread sequencing is required — each thread's reset is independent.

### 2.10 Drain Semantics

When the CPU is draining (preparing for a checkpoint or shutdown), the FTQ
must be empty. The C++ code enforces this invariant:

- `BAC::drainSanityCheck()` at [bac.cc:183-193](file:///home/cp/gem5/src/cpu/o3/bac.cc#L183)
  asserts `ftq->isEmpty(i)` for all threads.
- `CPU::removeThread()` at [cpu.cc:670](file:///home/cp/gem5/src/cpu/o3/cpu.cc#L670)
  asserts `ftq.isEmpty(tid)` before removing a thread.
- `CPU::drainSanityCheck()` at [cpu.cc:806-814](file:///home/cp/gem5/src/cpu/o3/cpu.cc#L806)
  calls `bac.drainSanityCheck()` which checks the FTQ.

**HW drain requirement:** A hardware implementation must ensure the FTQ is
empty before acknowledging a drain request. The drain signal causes BAC to
stop producing new entries (BAC enters drain stall at
[bac.cc:388-389](file:///home/cp/gem5/src/cpu/o3/bac.cc#L388)), and Fetch
continues consuming until the queue is empty. The FTQ asserts `ftq_empty[tid]`
when `count[tid] == 0`, which the drain controller uses as the drain-complete
indicator for the FTQ. No special FTQ drain logic is needed — the existing
empty signal suffices.

### 2.11 Iterator Operations

The FTQ supports forward and backward iteration over all entries for a given
thread. These are used by BAC during squash recovery and history management:

- **`forAllForward(tid, f)`** — Applies function `f` to each entry from
  head to tail. **Dead code:** `forAllForward` has no callers in the
  gem5 O3 codebase (as of the current implementation). It is defined in
  [ftq.hh:301](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L301) and implemented in
  [ftq.cc:170-175](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L170-L175) but is
  never invoked. **Verification:** `grep -rn 'forAllForward' src/cpu/o3/`
  returns only the declaration at `ftq.hh:301` and the definition at
  `ftq.cc:170` — zero call sites. **Recommendation: Omit from hardware
  implementation.** If a future use case arises, it can be added as a
  walk from `head[tid]` following `next` pointers (same mechanism as
  `forAllBackward` but in the opposite direction).
- **`forAllBackward(tid, f)`** — Applies function `f` to each entry from
  tail to head. Historically used by BAC's `squashBpuHistories()` to detach
  history entries in reverse order (newest first). Under the new scheme
  aligned with the Frontend spec, `squashBpuHistories()` uses a forward walk
  from head to find the oldest anchor and then bulk `squash_to()` for all 4
  BPU SRAMs; `forAllBackward` is no longer the primary squash mechanism.
  It remains defined for potential debug or consistency-check use
  ([bac.cc:474-480](file:///home/cp/gem5/src/cpu/o3/bac.cc#L474-L480)).

> **Deprecated:** `forAllBackward` is no longer the primary squash mechanism under
> the new scheme. The forward iteration interface (Section 3.5.1a) is used for
> `squashBpuHistories()`. `forAllBackward` is retained only for debug/diagnostic
> purposes and should NOT be used in the production squash path. Future revisions
> may remove this interface entirely.

> **HW note:** In the linked-list StorageManager, forward iteration walks
> from `head[tid]` following `next` pointers; backward iteration walks from
> `tail[tid]` following `next` pointers (the linked list is singly-linked,
> so backward iteration requires tracking the predecessor or using the
> iteration protocol in Section 3.5.1). Under the new scheme,
> `squashBpuHistories()` walks forward from `head[tid]` to find the
> `oldest_anchor` (typically O(1), since the head entry usually has
> `bpu_history_valid=True`), then issues bulk `squash_to()` for all 4
> BPU SRAMs. This is O(1) for prediction restart. The background FSM
> that frees entries from `oldest_anchor` to the old tail may take
> O(count[tid]) cycles, but it runs off the critical path. The total
> time from BAC receiving the squash signal to FTQ becoming `Valid`
> again is O(1) for the critical path plus background cleanup.

> **HW note on `forAllBackward` race with `popHead`:** In a pipelined hardware
> implementation, debug/diagnostic `forAllBackward` iteration and Fetch's
> `popHead()` may execute concurrently. For the **same thread**, the
> `ftq_iter_start[tid]` signal implicitly deasserts `ftq_head_valid[tid]`,
> preventing Fetch from calling `popHead()` (precondition:
> `ftq_head_ready[tid] == 1`). For **different threads**, the
> per-thread StorageManager instances are independent, so no arbitration
> is needed. If a shared SRAM design is used instead, `popHead` (Fetch
> consumption) takes priority over `forAllBackward` iteration — the iteration
> stalls for one cycle while the pop completes. Note: `squashBpuHistories()`
> in the production path does **not** use `forAllBackward`; it uses forward
> iteration and bulk `squash_to()`.

---

## 3. Interfaces

> **Signal naming convention:** This spec uses two prefixes for FTQ-related
> signals and fields:
> - **`ftq_*`** — Interface signals between the FTQ and other blocks (e.g.,
>   `ftq_head_entry`, `ftq_squash`, `ftq_full`). These appear on the
>   inter-block interfaces defined in Sections 3.1–3.6.
> - **`ft_*`** / **field names** — Internal FTQ entry fields (e.g.,
>   `ft_seqnum`, `start_pc`, `bb_idx`). These appear in the entry
>   structure (Section 2.1) and are carried within interface signal bundles
>   (e.g., `ftq_entry_valid` gates the `bac_to_ftq` bundle which carries
>   `ftq_seqnum` mapping to `ft_seqnum`).

**Quick-reference signal summary:** The following table consolidates all FTQ
input/output signals with their direction, timing, and source/destination block.
Detailed signal descriptions are in the subsections that follow.

| Signal | Width | Direction | Timing | Source → Dest | Section |
|--------|-------|-----------|--------|---------------|---------|
| `ftq_entry_valid` | 1 | BAC → FTQ | Registered | BAC → FTQ | 3.1 |
| `ftq_seqnum` | FTSeqNumWidth | BAC → FTQ | Registered | BAC → FTQ | 3.1 |
| `ftq_tid` | ThreadIdWidth | BAC → FTQ | Registered | BAC → FTQ | 3.1 |
| `ftq_start_pc` | PCStateWidth | BAC → FTQ | Registered | BAC → FTQ | 3.1 |
| `ftq_end_pc` | PCStateWidth | BAC → FTQ | Registered | BAC → FTQ | 3.1 |
| `ftq_pred_target` | PCStateWidth | BAC → FTQ | Registered | BAC → FTQ | 3.1 |
| `ftq_is_branch` | 1 | BAC → FTQ | Registered | BAC → FTQ | 3.1 |
| `ftq_branch_taken` | 1 | BAC → FTQ | Registered | BAC → FTQ | 3.1 |
| `ftq_bb_idx` | BasicBlockIdxWidth | BAC → FTQ | Registered | BAC → FTQ | 3.1 |
| `ftq_full` | MaxThreads | FTQ → BAC | Combinational | FTQ → BAC | 3.6 |
| `ftq_entry_count` (to BAC) | log2(FTQSize+1) | FTQ → BAC | Combinational | FTQ → BAC | 3.6 |
| `ftq_head_entry` | FetchTarget struct | FTQ → Fetch | Combinational | FTQ → Fetch | 3.2 |
| `ftq_head_valid` | 1 | FTQ → Fetch | Combinational | FTQ → Fetch | 3.2 |
| `ftq_entry_count` (to Fetch) | log2(FTQSize+1) | FTQ → Fetch | Combinational | FTQ → Fetch | 3.2 |
| `ftq_empty` | MaxThreads | FTQ → Fetch | Combinational | FTQ → Fetch | 3.2 |
| `ftq_head_ready` | MaxThreads | FTQ → Fetch | Combinational | FTQ → Fetch | 3.2 |
| `ftq_invalidate` | MaxThreads | Fetch → FTQ | Combinational | Fetch → FTQ | 3.3 |
| `pop_head_req_valid` | 1 | Fetch → FTQ | Combinational | Fetch → FTQ | 3.4 |
| `pop_head_req_tid` | ThreadIdWidth | Fetch → FTQ | Combinational | Fetch → FTQ | 3.4 |
| `pop_head_resp_valid` | 1 | FTQ → Fetch | Combinational | FTQ → Fetch | 3.4 |
| `pop_head_resp_success` | 1 | FTQ → Fetch | Combinational | FTQ → Fetch | 3.4 |
| `pop_head_resp_fail_reason` | 2 | FTQ → Fetch | Combinational | FTQ → Fetch | 3.4 |
| `ftq_squash` | MaxThreads | BAC → FTQ | Combinational | BAC → FTQ | 3.5 |
| `ftq_lock` | MaxThreads | BAC → FTQ | Combinational | BAC → FTQ | 3.5 |
| `ftq_iter_start` | MaxThreads | BAC → FTQ | Combinational | BAC → FTQ | 3.5.1 |
| `ftq_iter_entry` | FetchTarget struct | FTQ → BAC | Combinational | FTQ → BAC | 3.5.1 |
| `ftq_iter_next` | MaxThreads | BAC → FTQ | Combinational | BAC → FTQ | 3.5.1 |
| `ftq_iter_done` | MaxThreads | FTQ → BAC | Combinational | FTQ → BAC | 3.5.1 |
| `ftq_fwd_iter_start_valid` | 1 | BAC → FTQ | Combinational | BAC → FTQ | 3.5.1a |
| `ftq_fwd_iter_start_tid` | TidWidth | BAC → FTQ | Combinational | BAC → FTQ | 3.5.1a |
| `ftq_fwd_iter_entry_valid` | 1 | FTQ → BAC | Combinational | FTQ → BAC | 3.5.1a |
| `ftq_fwd_iter_entry_bb_idx` | BasicBlockIdxWidth | FTQ → BAC | Combinational | FTQ → BAC | 3.5.1a |
| `ftq_fwd_iter_entry_bpu_history_valid` | 1 | FTQ → BAC | Combinational | FTQ → BAC | 3.5.1a |
| `ftq_fwd_iter_next_valid` | 1 | BAC → FTQ | Combinational | BAC → FTQ | 3.5.1a |
| `ftq_fwd_iter_done` | 1 | FTQ → BAC | Combinational | FTQ → BAC | 3.5.1a |
| `ftq_ready` | MaxThreads | FTQ → BAC | Combinational | FTQ → BAC | 3.6 |
| `ftq_locked` | MaxThreads | FTQ → BAC | Combinational | FTQ → BAC | 3.6 |

### 3.1 BAC → FTQ: `bac_to_ftq`

All signals in this interface are **registered** (pipeline register between BAC and FTQ stages). Field descriptions reference Section 2.1 for detailed semantics; only interface-specific information is listed here.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `ftq_entry_valid` | 1 | BAC → FTQ | A fetch target entry is valid this cycle. When deasserted, all other signals in this bundle are don't-care. |
| `ftq_seqnum` | FTSeqNumWidth | BAC → FTQ | See `ft_seqnum` in Section 2.1 |
| `ftq_tid` | ThreadIdWidth | BAC → FTQ | Thread ID identifying which thread's linked list to operate on. Used to select the correct per-thread `head[tid]`/`tail[tid]`/`count[tid]` pointers in the StorageManager. Not stored in the FTQ entry (per-thread pointers make it redundant). |
| `ftq_start_pc` | PCStateWidth | BAC → FTQ | See `start_pc` in Section 2.1. Fixed-width encoding per Section 5.5 of parent spec. |
| `ftq_end_pc` | PCStateWidth | BAC → FTQ | See `end_pc` in Section 2.1. Fixed-width encoding per Section 5.5 of parent spec. |
| `ftq_pred_target` | PCStateWidth | BAC → FTQ | See `pred_target` in Section 2.1. Always populated by BAC's `finalize()` — when `ftq_is_branch == 1`, this is the predicted branch target consumed by Fetch; when `ftq_is_branch == 0`, this holds the next sequential PC (start of the subsequent fetch target) but is not consumed by Fetch. Fixed-width encoding per Section 5.5 of parent spec. |
| `ftq_is_branch` | 1 | BAC → FTQ | See `is_branch` in Section 2.1 |
| `ftq_branch_taken` | 1 | BAC → FTQ | See `branch_taken` in Section 2.1 |
| `ftq_bb_idx` | BasicBlockIdxWidth | BAC → FTQ | See `bb_idx` in Section 2.1. Checkpoint index (`bb_idx`) allocated by `StorageManager.alloc(tid)` at prediction time. Universal index across all five frontend storage structures. |

> **Note on `ftq_end_pc_valid`:** Section 2.1 documents that the `nullptr`
> state of `end_pc` is encoded as `MaxAddr` in hardware (matching gem5's
> `endAddress()` behavior when `endPC` is null). Since BAC always finalizes
> the fetch target before inserting it into the FTQ (see Section 2.2: "the
> enqueue and finalize happen in the same cycle"), `end_pc` is always valid
> at insertion time. Therefore, no `ftq_end_pc_valid` signal is needed on
> the `bac_to_ftq` interface — the `MaxAddr` sentinel value never appears
> in normal operation. The FTQ SRAM entry does not need a dedicated valid
> bit for `end_pc`; the `MaxAddr` encoding handles the null case if it ever
> arises (e.g., during debug/scan operations).

> **Note on `bpu_history_valid`:** Section 2.1 defines `bpu_history_valid` (1 bit
> per entry) as the explicit flag indicating whether the BPU history checkpoint
> is still attached. BAC always attaches the history before inserting the fetch
> target into the FTQ (see Section 2.1, lifecycle step 3: "bpuHistory attached
> by BAC after prediction"). Therefore, `bpu_history_valid` is always `1` at
> insertion time. Following the same convention as `ftq_end_pc_valid`, this bit
> is **not carried on the `bac_to_ftq` interface** — it is implicitly `1`. The
> FTQ entry stores it internally as part of the SRAM entry. It is later cleared to `0` by `ftq->squash()` / `StorageManager.reset(tid)` (the FTQ cleanup operation performed by the caller after `squashBpuHistories()` returns), or by `updatePreDecode()` when the hist_buf entry is reconciled (Cases 1 and 4). Note: `squashBpuHistories()` restores BPU state only and does NOT modify FTQ entries — see Section 2.4 for the full recovery sequence.
>
> **CL implementation:** The `BacToFtqReq` dataclass in
> `src/cpu/pyo3/pymtl3/o3/interfaces/bac_ftq_ifc.py` does not include
> `ftq_bpu_history_valid`. The FTQ hardcodes `bpu_history_valid = True` when
> creating each entry in `_process_update_ff()`. This matches the spec's
> convention that the bit is implicitly `1` at insertion.

> **Python interface definition:** The `bac_to_ftq` interface is implemented in
> `src/cpu/pyo3/pymtl3/o3/interfaces/bac_ftq_ifc.py` as `BacToFtqReq`
> (matching the signals above) and `BacToFtqResp` (carrying `ftq_full` and
> `ftq_entry_count` status signals back to BAC). The Python implementation
> should be kept consistent with this spec's signal definitions.

> **Note on `BacToFtqResp` timing:** The response signals (`ftq_full` and
> `ftq_entry_count`) are **combinational** — they reflect the FTQ's current
> state within the same cycle, derived from the counter register (`count[tid]`)
> and status register (`ftqStatus[tid]`). In gem5, `isFull()` at
> [ftq.cc:131-134](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L131-L134) is a
> simple size comparison with no registered delay. These signals are NOT
> registered through the same pipeline as `BacToFtqReq` — they are separate
> combinational wires from FTQ to BAC, routed alongside (but independent of)
> the forward data path.

### 3.2 FTQ → Fetch: `ftq_to_fetch`

> **Timing:** All signals in this interface are **combinational** — Fetch reads
> the FTQ head entry in the same cycle without a pipeline register. This matches
> gem5's `readHead()` which returns a direct pointer to the list front
> ([ftq.cc:224-235](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L224-L235)). The
> combinational read is required because Fetch needs the head entry's `start_pc`
> early in the cycle to initiate I-cache access (see Critical Path 1 in
> Section 4.5). A registered output would add 1 cycle of latency to every fetch
> target consumption, reducing fetch throughput.

> **Deviation from top-level spec:** The top-level architecture spec
> (`HW_Friendly_O3_Architecture_Spec.md`, Section 3.1.2) defines this
> interface as `ftq_entries[MaxWidth]` (an array of up to MaxWidth entries).
> This block spec uses `ftq_head_entry` (a single struct) instead, because
> the FTQ is consumed one entry at a time by Fetch — Fetch reads the head
> entry, processes all instructions within its PC range, then calls
> `popHead()` before advancing to the next entry. An array interface would
> imply multi-entry consumption in a single cycle, which does not match the
> gem5 consumption model (see Section 2.3.3). The `ftq_head_valid` signal
> replaces the per-entry valid bits that an array interface would require.
> See Section 7.7 for the full reconciliation rationale. The top-level spec
> has been updated to note this mapping: `ftq_entries[MaxWidth]` is a
> **logical** array implemented as a single-entry `ftq_head_entry` struct
> with `ftq_head_valid`.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ftq_head_entry` | FetchTarget struct | FTQ → Fetch | Combinational | Head fetch target entry. Struct fields: `ft_seqnum` (FTSeqNumWidth, pass-through — see Section 2.1 note on seqnum), `start_pc` (PCStateWidth), `end_pc` (PCStateWidth, `MaxAddr` encodes null/invalid), `pred_target` (PCStateWidth, always populated by BAC's `finalize()` — consumed by Fetch only when `is_branch == 1`), `is_branch` (1), `branch_taken` (1), `bb_idx` (BasicBlockIdxWidth), `bpu_history_valid` (1). Directly readable by Fetch for I-cache access. Only valid when `ftq_head_valid == 1`. Note: `ftq_end_pc_valid` is not included in this struct because `end_pc` uses `MaxAddr` encoding for the null state (see Section 2.1) — any entry that reaches the head of the FTQ has a valid `end_pc` (BAC finalizes before inserting), so the `MaxAddr` value never appears in normal operation.
| `ftq_head_valid` | 1 | FTQ → Fetch | Combinational | Head entry is valid and ready for consumption this cycle. Derived from `ftq_head_ready[tid]` for the currently selected thread (SMT muxed output). **Simplified condition:** `ftqStatus[tid] != Invalid && count[tid] > 0` — however, this condition is **necessary but not sufficient**: `ftq_head_valid` is also deasserted during the 1-cycle SRAM read bubble after `popHead()` and during `iter_start` (see truth table in Section 2.3.3). The truth table is the authoritative definition. Fetch gates all reads of `ftq_head_entry` on this signal. **Transition timing:** Deasserted in the same cycle as: (a) `popHead()` request (head consumed, new head not yet in register — 1-cycle bubble with synchronous SRAM, see Section 2.7), (b) `ftq_invalidate` or `popHead()` failure (FTQ → Invalid), (c) `ftq_squash` (queue cleared). Re-asserted in the next cycle after: (a) successful `popHead()` + SRAM read of new head completes (1-cycle latency), (b) `insert()` into empty queue (data forwarding from `bac_to_ftq`, no SRAM read needed), (c) `ftq_squash` when queue becomes non-empty again. |
| `ftq_entry_count` | log2(FTQSize+1) | FTQ → Fetch | Combinational | Number of valid entries for the active thread this cycle |
| `ftq_empty[MaxThreads]` | MaxThreads | FTQ → Fetch | Combinational | Per-thread FTQ is empty (stalls Fetch for that thread). **Secondary diagnostic signal** — `ftq_empty` is logically redundant with `ftq_entry_count == 0` and may be omitted if the consumer can perform the comparison. When `ftqStatus == Valid`, `ftq_empty` is equivalent to `!ftq_head_ready`. When `ftqStatus == Invalid`, `ftq_head_ready` is `0` but `ftq_empty` may be `0` or `1` depending on count — `ftq_empty` is only meaningful when `ftqStatus == Valid`. Retained for SMT policy decisions and debug visibility. Fetch should not consume based on `ftq_empty` alone — `ftq_head_ready` is the primary gating signal. |
| `ftq_head_ready[MaxThreads]` | MaxThreads | FTQ → Fetch | Combinational | Per-thread head entry is ready for consumption (`isHeadReady()`). **Primary gating signal** for Fetch consumption — Fetch must check this signal before calling `readHead()`. Combines both non-Invalid status and non-empty occupancy into a single gate. |

> **Note on `ftq_entry_count` width:** This spec uses `log2(FTQSize+1)` bits,
> which correctly encodes the range 0..FTQSize. The top-level spec
> (`HW_Friendly_O3_Architecture_Spec.md`, Section 3.1.2) also uses
> `log2(FTQSize+1)` for this signal. The FTQ spec's width is authoritative —
> the entry count reflects FTQ occupancy, not fetch width.

> **Note on SMT thread selection:** The `ftq_to_fetch` interface presents one
> thread's head entry per cycle via `ftq_head_entry`. Fetch's SMT policy
> (e.g., RoundRobin, IQCount — see top-level spec Section 2.3) selects which
> thread to fetch from on each cycle. The per-thread `ftq_empty[tid]` and
> `ftq_head_ready[tid]` signals are inputs to the SMT policy decision: only
> threads with `ftq_head_ready[tid] == 1` are eligible for selection. The
> selected thread's head entry is driven onto `ftq_head_entry`, and Fetch
> issues `pop_head_req_tid` for the selected thread. See the Fetch block spec
> for the authoritative SMT fetch policy implementation.

> **Python interface definition:** The `ftq_to_fetch` interface is implemented in
> `src/cpu/pyo3/pymtl3/o3/interfaces/ftq_fetch_ifc.py` as `FtqToFetchReq`
> (carrying `ftq_entries`, `ftq_entry_count`, `ftq_empty`, `ftq_full`). The
> Python implementation currently uses `ftq_entries: List[dict]` (a list of
> dicts), while this spec defines `ftq_head_entry` as a single struct with
> `ftq_head_valid`. The Python implementation should be updated to align with
> the single-entry consumption model documented here (see Section 7.7 for the
> reconciliation rationale). The `ftq_head_ready` signal has been added to
> this spec's `ftq_to_fetch` interface (Section 3.2) as the primary gating
> signal for Fetch consumption; the Python `FtqToFetchReq` class should be
> updated to include it.

### 3.3 Fetch → FTQ: Control Signals

These signals are driven by Fetch when it detects a `popHead()` failure or
misprediction.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ftq_invalidate[MaxThreads]` | MaxThreads | Fetch → FTQ | Combinational | Invalidate FTQ for this thread. Asserted by Fetch's `bacResteer()` at [fetch.cc:769](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L769). Sets FTQ to `Invalid` if non-empty. Two distinct use cases: (1) after `popHead()` failure where FTQ is already `Invalid` (idempotent no-op), (2) after PC out-of-range detection where FTQ is `Valid` (transitions to `Invalid`). Asserted for one cycle. **Cross-reference:** `ftq_invalidate` is asserted in the same cycle as `bac_resteer_req_valid` and `bac_resteer_req_invalidate_ftq` (see top-level spec Section 3.3.22a) — Fetch signals both the FTQ and BAC simultaneously as part of the resteer. |

> **HW note on squash/lock signal source:** In gem5, `ftq->squash(tid)` and
> `ftq->lock(tid)` are called by BAC (not directly by Fetch). The squash
> originates from Fetch's `bacResteer()` call which writes a squash signal to
> the backward bus, and BAC then calls `ftq->squash()` during its own squash
> handling. The lock originates from BAC's pre-decode logic. In hardware,
> `ftq_squash` and `ftq_lock` are combinational control signals from BAC to FTQ.

### 3.4 Fetch → FTQ: `pop_head` Interface (Dequeue Control)

The `popHead()` operation is initiated by Fetch when it has fully consumed a
fetch target and needs to advance to the next entry. In gem5, this is a direct
method call (`ftq->popHead(tid)`) that returns a boolean. In hardware, this
must be a formal request/response handshake with failure signaling.

**Request signals (Fetch → FTQ):**

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `pop_head_req_valid` | 1 | Fetch → FTQ | Combinational | Request to pop the head entry. Fetch asserts this for one cycle when it has consumed the current head FT and needs the next entry. |
| `pop_head_req_tid` | ThreadIdWidth | Fetch → FTQ | Combinational | Thread ID of the FTQ partition to pop from. |

**Response signals (FTQ → Fetch):**

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `pop_head_resp_valid` | 1 | FTQ → Fetch | Combinational | Pop operation completed this cycle. Valid in the same cycle as the request. |
| `pop_head_resp_success` | 1 | FTQ → Fetch | Combinational | Pop succeeded (`true` = success, `false` = failure). Only meaningful when `pop_head_resp_valid == 1`. |
| `pop_head_resp_fail_reason` | 2 | FTQ → Fetch | Combinational | Failure reason encoding. Valid when `pop_head_resp_valid == 1 && pop_head_resp_success == 0`. 0: `bpu_history_valid` still set (Failure Case 1). 1: FTQ in Locked state (Failure Case 2). 2–3: reserved. |

**Handshake protocol:**

1. Fetch asserts `pop_head_req_valid` with `pop_head_req_tid` for one cycle.
2. FTQ evaluates the request in the same cycle (combinational):
   - If the head entry has `bpu_history_valid == 1`: set `pop_head_resp_success = 0`, `pop_head_resp_fail_reason = 0`, transition FTQ to `Invalid`. The entry is **not** removed.
   - If `ftqStatus[tid] == Locked`: set `pop_head_resp_success = 0`, `pop_head_resp_fail_reason = 1`, transition FTQ to `Invalid`. The entry **is** removed.
   - Otherwise: set `pop_head_resp_success = 1`, remove the head entry, advance the head pointer.
3. FTQ asserts `pop_head_resp_valid` in the same cycle.
4. Fetch must not assert `pop_head_req_valid` when the FTQ is empty (`ftq_empty[tid] == 1` or `ftq_head_ready[tid] == 0`). This is a precondition enforced by Fetch's own state machine.

> **HW Design Note:** The `pop_head_resp_fail_reason` signal is **mandatory**.
> The two failure cases have different effects on FTQ state: Failure Case 1
> leaves the entry at the head (not removed), while Failure Case 2 removes the
> entry. Fetch must know which case occurred to correctly handle the post-pop
> state — inferring the failure reason from post-pop FTQ state (checking
> `ftq_head_ready` after the failed pop) creates a combinational dependency on
> the FTQ's internal state update and is fragile. The explicit 2-bit encoding
> is negligible area cost and simplifies Fetch's control logic.

> **Note on `ftq_head_valid` deassertion after successful `popHead()`:** After a
> successful pop, the head pointer advances and `ftq_head_valid` is deasserted
> for 1 cycle while the new head entry is read from synchronous SRAM into
> `ftq_head_reg`. See Section 2.7 (SRAM read latency for `ftq_head_reg` update)
> for the cycle-by-cycle timing and speculative prefetch options to eliminate
> this bubble.

> **Note on `ftq_head_valid` deassertion when queue empties after `popHead()`:**
> After a successful `popHead()` that empties the queue (`count[tid] == 0` after
> the pointer advance), `ftq_head_valid` is deasserted in the same cycle, gated
> by the count reaching zero. There is no SRAM read bubble in this case because
> there is no new head entry to read. When a new entry is later `insert()`-ed
> into the empty queue, `ftq_head_valid` is reasserted in the next cycle after
> data forwarding from `bac_to_ftq` (see Section 2.7).

### 3.5 BAC → FTQ: Control Signals

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ftq_squash[MaxThreads]` | MaxThreads | BAC → FTQ | Combinational | Squash all entries for this thread. Asserted by BAC after processing squash signals from the backward bus. Clears all entries and restores `Valid` state. |
| `ftq_lock[MaxThreads]` | MaxThreads | BAC → FTQ | Combinational | Lock the FTQ for this thread. Asserted by BAC's pre-decode logic when a complex instruction is detected. |

> **Top-level spec alignment:** The `ftq_squash`, `ftq_lock`, and `ftq_invalidate`
> control signals are defined in this block spec (Sections 3.3 and 3.5). The
> top-level spec Section 2.2 describes the FTQ's role and `popHead()` failure
> semantics, and Section 3.1.1 defines the `bac_to_ftq` forward data interface.
> The control signal interfaces (BAC→FTQ squash/lock and Fetch→FTQ invalidate)
> have been added to the top-level spec Section 3.1.2. A hardware implementer
> should use this block spec as the authoritative source for detailed control
> signal definitions.

### 3.5.1 BPU-Squash Iteration Interface

Under the new scheme, BAC's `squashBpuHistories()` walks forward from
`head[tid]` to find the `oldest_anchor` entry, then issues `squash_to(tid,
oldest_anchor)` for all 4 BPU SRAMs. The FTQ itself is cleared by
`ftq->squash()` (or `StorageManager.reset(tid)`) after `squashBpuHistories()`
completes — no per-entry iteration is required in the production path.
The backward iteration protocol defined below is retained for
debug/diagnostic `forAllBackward` only. The following signals define the
interface:

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ftq_iter_start[MaxThreads]` | MaxThreads | BAC → FTQ | Combinational | Initiate backward iteration (debug/diagnostic only). BAC asserts this for one cycle to start iterating from the tail. FTQ sets internal `iter_idx[tid] = tail[tid]` |
| `ftq_iter_entry` | FetchTarget struct | FTQ → BAC | Combinational | Current iteration entry. Valid on the cycle after `ftq_iter_start` or `ftq_iter_next`. Contains the entry at `iter_idx[tid]`. BAC reads `bb_idx` and `bpu_history_valid` from this struct for debug/diagnostic purposes. Not used in the production `squashBpuHistories()` path. |
| `ftq_iter_next[MaxThreads]` | MaxThreads | BAC → FTQ | Combinational | Advance to the next (older) entry (debug/diagnostic only). BAC asserts this for one cycle after processing the current entry. FTQ advances `iter_idx[tid]` by walking the linked list via `next` pointers (or, for singly-linked backward traversal, uses a predecessor-tracking scheme) |
| `ftq_iter_done[MaxThreads]` | MaxThreads | FTQ → BAC | Combinational | Iteration complete. Asserted when `iter_idx[tid]` has reached the head entry (all entries processed). In debug mode, BAC may then assert `ftq_squash[tid]`. |

**Protocol (debug/diagnostic backward iteration only):**
1. BAC asserts `ftq_iter_start[tid]` for one cycle.
2. FTQ sets `iter_idx[tid] = tail[tid]` and drives `ftq_iter_entry` with `data[tail[tid]]` on the next cycle.
3. BAC reads `ftq_iter_entry.bpu_history_valid` and `bb_idx` for diagnostic purposes.
4. BAC asserts `ftq_iter_next[tid]` to advance to the next older entry. FTQ walks the linked list backward (tracking predecessor from head) to find the previous entry.
5. Repeat steps 2–4 until `ftq_iter_done[tid]` is asserted.
6. BAC may assert `ftq_squash[tid]` to clear the FTQ.

> **Note on singly-linked backward traversal:** The StorageManager uses a
> singly-linked list (`next` pointers only). Backward iteration (tail→head)
> requires either: (a) tracking the predecessor by walking from head each
> step (O(N²) total, acceptable for small FTQSize ≤ 16), or (b) maintaining
> a small `prev[N]` array for backward links. Option (a) is recommended for
> FTQSize ≤ 16 since the iteration is off the critical path (squash recovery).
> Alternatively, the iteration can walk forward from head to tail (simpler,
> O(N) total) and apply the squash callback in forward order — the BAC spec
> should verify that forward-order squash is functionally equivalent.

**SRAM port arbitration:** The debug backward iteration uses Read port 1
(time-multiplexed with Fetch head reads). To prevent Fetch from consuming
entries during iteration, `ftq_iter_start[tid]` implicitly deasserts
`ftq_head_valid[tid]` for the duration of the iteration — Fetch sees
`ftq_head_ready[tid] == 0` and does not attempt consumption. In gem5,
sequential stage execution prevents concurrent access; in hardware, the
implicit head-valid deassertion provides the same guarantee. After
`ftq_squash[tid]` clears the FTQ, `ftq_head_valid` stays deasserted until a
new entry is inserted. For **different threads**, the per-thread StorageManager
instances are independent, so iteration on one thread does not affect Fetch
consumption on another.

**Latency:** Debug backward iteration takes `count[tid]` cycles (one entry per
cycle). For the default FTQSize=8, this is up to 8 cycles.

> **Note on forward iteration:** The FTQ does **not** require a dedicated
> forward iteration interface protocol. `forAllForward` is dead code in gem5
> (zero call sites, see Section 2.11) and is omitted from the hardware
> implementation. The production `squashBpuHistories()` path uses a simple
> forward walk from `head[tid]` to find `oldest_anchor` (see
> Section 3.5.1a), not the multi-cycle backward iteration protocol.
> The backward iteration protocol defined above is retained only for
> debug/diagnostic `forAllBackward`.

> **CL implementation design choice — synchronous `iter_backward()`:**
> The PyMTL3 CL model replaces the multi-cycle `iterStart`/`iterNext`/`iterDone`
> protocol with a synchronous `iter_backward(tid)` method. This
> method returns a list of all entries for a given thread from tail to head within
> a single `@update_once` call. The caller drives iteration and performs its own
> state mutations on the returned entries. This matches gem5's functional simulation
> semantics where debug/diagnostic backward iteration processes all entries in one
> cycle. Note: under the new scheme, the production `squashBpuHistories()` path uses
> forward iteration to find `oldest_anchor` plus bulk `squash_to()`, not the
> `iter_backward()` method. The necessary iteration state (entry positions) is stored
> as registers to enable this implementation.
>
> **Rationale:** The multi-cycle protocol adds interface complexity (4 signals,
> handshake state machine) that is unnecessary in the CL model. The synchronous
> approach is simpler, matches the gem5 semantics, and avoids the need for
> `iter_idx`/`iter_active` state management. The iterator-based (list-returning)
> design is preferred over a callback-based design because callback functions in
> interface methods may access or change state in both caller and callee component,
> which is not allowed per CL Modeling Checklist Item 4.2. Production RTL should
> implement the multi-cycle protocol for SRAM port arbitration and timing closure.
>
> **API:** `iter_backward(tid)` returns a list of entries from tail to head.
> The caller iterates the list and performs its own state mutations (e.g., clear
> `bpu_history_valid`). The iteration is atomic — no interleaving with other
> operations.

#### 3.5.1a Forward Iteration Interface (for squashBpuHistories)

> **Note:** The forward iteration interface defined below implements the `get_oldest_bpu_anchor(tid)` operation described in the Frontend spec Section 3.5.2. BAC uses this interface to walk forward from head[tid] and find the first entry with bpu_history_valid=True, returning its bb_idx as the oldest_anchor.

Under the new scheme, `squashBpuHistories()` walks the FTQ linked list **forward
from head** to find the first entry with `bpu_history_valid=True`. This is the
primary mechanism for identifying the `oldest_anchor` used by bulk `squash_to()`.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `ftq_fwd_iter_start_valid` | 1 bit | BAC → FTQ | Start forward iteration from head |
| `ftq_fwd_iter_start_tid` | TidWidth | BAC → FTQ | Thread ID to iterate |
| `ftq_fwd_iter_entry_valid` | 1 bit | FTQ → BAC | Current entry data is valid |
| `ftq_fwd_iter_entry_bb_idx` | BasicBlockIdxWidth | FTQ → BAC | bb_idx of current entry |
| `ftq_fwd_iter_entry_bpu_history_valid` | 1 bit | FTQ → BAC | Whether this entry has BPU history |
| `ftq_fwd_iter_next_valid` | 1 bit | BAC → FTQ | Advance to next entry |
| `ftq_fwd_iter_done` | 1 bit | FTQ → BAC | Reached end of list (no more entries) |

**Protocol:**
1. BAC asserts `ftq_fwd_iter_start_valid` with `tid`
2. FTQ sets internal iterator to `head[tid]`, returns entry data on `ftq_fwd_iter_entry_*`
3. If `ftq_fwd_iter_entry_bpu_history_valid == 1`: BAC has found `oldest_anchor = ftq_fwd_iter_entry_bb_idx`. Iteration stops.
4. If `ftq_fwd_iter_entry_bpu_history_valid == 0` and `ftq_fwd_iter_done == 0`: BAC asserts `ftq_fwd_iter_next_valid` to advance.
5. If `ftq_fwd_iter_done == 1`: No BPU-anchored entries exist. `squashBpuHistories()` is a no-op.

**Latency:** 1 cycle per entry checked. In the common case (first entry has `bpu_history_valid=True`), this is O(1). Worst case O(FTQSize) but prediction restart can begin as soon as `oldest_anchor` is found.

### 3.6 FTQ → BAC: Status Signals

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ftq_full[MaxThreads]` | MaxThreads | FTQ → BAC | Combinational | Per-thread queue full. BAC checks `ftq->isFull(tid)` and enters `FTQFull` state ([bac.cc:443,753](file:///home/cp/gem5/src/cpu/o3/bac.cc#L443)). This is the canonical location for this signal — it must be routed via a dedicated wire from FTQ to BAC, not through Fetch. |
| `ftq_entry_count` | log2(FTQSize+1) | FTQ → BAC | Combinational | Number of valid entries for the active thread. Carried on `BacToFtqResp` alongside `ftq_full` (see Section 3.1 Python interface note). BAC may use this for occupancy-based decisions. |
| `ftq_ready[MaxThreads]` | MaxThreads | FTQ → BAC | Combinational | Per-thread FTQ is ready (not in Invalid state). gem5: `isReady(tid)` at [ftq.cc:152-155](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L152-L155). BAC checks this at [bac.cc:402](file:///home/cp/gem5/src/cpu/o3/bac.cc#L402) — if not ready, BAC enters `Idle`. |
| `ftq_locked[MaxThreads]` | MaxThreads | FTQ → BAC | Combinational | Per-thread FTQ is in Locked state. gem5: `isLocked(tid)` at [ftq.cc:164-167](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L164-L167). BAC checks this at [bac.cc:410](file:///home/cp/gem5/src/cpu/o3/bac.cc#L410) — if locked, BAC enters `FTQLocked`. |

### 3.7 FTQ Internal Probe Points (Observability)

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
              If popHead fails:    Fetch triggers bacResteer → invalidate path
Cycle N+2:  BAC restarts from corrected PC (after squash), produces new FT
```

> **HW deviation from gem5:** In gem5, BAC directly calls `ftq->insert()` in
> the same cycle it produces the fetch target — there is no pipeline register
> between BAC and FTQ. The HW model adds a registered `bac_to_ftq` interface
> (one-cycle latency) to decouple the stages. This means FTQ entries are
> visible to Fetch one cycle later than in gem5.

### 4.2 Signal Timing Classification

| Interface | Signal Group | Timing | Rationale |
|-----------|-------------|--------|-----------|
| `bac_to_ftq` (forward) | All `ftq_*` signals | **Registered** | Pipeline register between BAC and FTQ stages |
| `ftq_to_fetch` (forward) | `ftq_head_entry`, `ftq_head_valid`, `ftq_entry_count`, `ftq_empty`, `ftq_head_ready` | **Combinational** | Fetch reads the FTQ head directly (same-cycle) |
| `ftq_to_bac` (back-pressure) | `ftq_full` | **Combinational** | BAC must see full status immediately to gate prediction |
| `ftq_to_bac` (status) | `ftq_ready`, `ftq_locked`, `ftq_entry_count` | **Combinational** | BAC must see status immediately for state transitions |
| `fetch → ftq` (control) | `ftq_invalidate` | **Combinational** | Invalidate must take effect immediately |
| `bac → ftq` (control) | `ftq_squash`, `ftq_lock` | **Combinational** | Squash/lock must take effect immediately |

### 4.2.1 Concurrent Control Signal Arbitration

In gem5 C++, `invalidate()` (called by Fetch) and `squash()` (called by BAC)
are sequential function calls within their respective stage `tick()` functions.
The O3 CPU evaluates stages in a fixed order within each cycle, so there is no
true concurrency. In hardware, however, `ftq_invalidate[tid]` (from Fetch) and
`ftq_squash[tid]` (from BAC) are combinational signals that may be asserted in
the same cycle. An explicit arbitration rule is required.

**Scenario:** A Commit or Decode squash signal arrives at BAC in the same cycle
that Fetch detects a `popHead()` failure or PC out-of-range condition. BAC
asserts `ftq_squash[tid]` while Fetch asserts `ftq_invalidate[tid]`. Similarly,
BAC may assert `ftq_lock[tid]` (complex instruction detection) in the same
cycle that Fetch asserts `ftq_invalidate[tid]`. An explicit arbitration rule
is required for all concurrent signal combinations.

**Arbitration rule — squash > lock > invalidate:**

| Priority | Signal | Rationale |
|----------|--------|-----------|
| 1 (highest) | `ftq_squash[tid]` | Correctness operation: fully clears all entries and restores `Valid` state. Subsumes both lock and invalidate effects. |
| 2 | `ftq_lock[tid]` | Complex instruction handling: blocks consumption but head remains accessible. Takes precedence over invalidate since lock is a stronger blocking condition. |
| 3 | `ftq_invalidate[tid]` | Blocks Fetch consumption but does not clear entries. If squash or lock is also asserted, invalidate is redundant. |

**Implementation:**

```
if (ftq_squash[tid]):
    // Squash takes priority: clear all entries, restore Valid
    head[tid] = INVALID; tail[tid] = INVALID; count[tid] = 0
    ftqStatus[tid] = Valid
elif (ftq_lock[tid]):
    // Lock takes priority over invalidate: block consumption, head remains accessible
    ftqStatus[tid] = Locked
elif (ftq_invalidate[tid] && count[tid] > 0):
    // Invalidate only if neither squash nor lock is asserted
    ftqStatus[tid] = Invalid
```

**Interaction with `ftq_lock[tid]`:** If both `ftq_squash[tid]` and
`ftq_lock[tid]` are asserted in the same cycle, squash also takes priority
over lock. Squash clears all entries and restores Valid, making the lock
request moot. The priority order is: `ftq_squash` > `ftq_lock` > `ftq_invalidate`.

**Validation against C++ code:** In gem5, this scenario cannot cause
inconsistency because stages execute sequentially. If BAC's `tick()` runs
after Fetch's `tick()` in the same cycle, BAC's `squash()` overwrites
Fetch's `invalidate()` — the FTQ ends in `Valid` state, which is the correct
outcome matching the hardware arbitration rule. The C++ code at
[bac.cc:290-371](file:///home/cp/gem5/src/cpu/o3/bac.cc#L290-L371) shows that
BAC processes squash signals from Commit, Decode, and Fetch in
`checkAndUpdateBPUSignals()`, always calling `squashBpuHistories()` then
`ftq->squash()` regardless of the FTQ's current state. This confirms that
squash is designed to work from any state, making it safe to prioritize over
invalidate.

### 4.3 Recovery Timing — Cycle-Accurate Protocol

This section provides a register-transfer-level (RTL) cycle-by-cycle description
of the two recovery paths: BAC-initiated squash and Fetch-initiated
invalidate-then-squash. Signal assertion timing and state transitions are shown
with explicit cycle boundaries.

#### 4.3.1 Squash Recovery (BAC-Initiated)

This path is triggered by Commit, Decode, or Drain squashes. The BAC processes
the squash signal from the backward bus, calls `squashBpuHistories()`, then
calls `ftq->squash(tid)`. The FTQ is cleared and restored to Valid within the
same BAC cycle.

**Cycle-accurate protocol (RTL view):**

| Cycle | Event | Signal Assertions | FTQ State |
|-------|-------|-------------------|-----------|
| N | Squash signal arrives on backward bus (from Commit or Decode). BAC reads it in `checkSignalsAndUpdate()`. | `bc_commit_squash[tid]` or `bc_decode_squash_to_fetch[tid]` asserted | Current state (Valid/Locked/etc.) |
| N | BAC calls `squashBpuHistories(tid)`: walks forward from head to find `oldest_anchor`, then bulk `squash_to()` for all 4 BPU SRAMs. `bpu_history_valid` flags are cleared by the subsequent `ftq->squash()` (reset). In HW: O(1) for critical path. | `bpu_squash_history_valid` asserted once with `oldest_anchor` | Current state |
| N (after squashBpuHistories) | BAC calls `ftq->squash(tid)`. FTQ asserts `ftq_squash[tid]`. All entries cleared. `ftqStatus[tid] = Valid`. | `ftq_squash[tid] = 1` | **Valid** (empty) |
| N+1 | BAC transitions from `Squashing` to `Running`. Begins producing new fetch targets. | `ftq_squash[tid] = 0` | **Valid** (empty) |
| N+2 | First new fetch target enqueued via `bac_to_ftq` (registered). | `ftq_entry_valid = 1` | **Valid** (1 entry) |

> **Key timing observation:** The FTQ becomes Valid in the same cycle as the
> squash signal is asserted (Cycle N). However, BAC does not produce new entries
> until Cycle N+2 (1 cycle for `Squashing→Running` transition + 1 cycle for the
> `bac_to_ftq` pipeline register). This is the "same-cycle squash, next-cycle
> restart" model. The FTQ is immediately ready to accept entries, but the
> producer (BAC) takes 2 cycles to deliver the first new entry.

#### 4.3.2 Invalidate → Squash Recovery (Fetch-Initiated)

This is the recovery path when Fetch detects a `popHead()` failure or PC
out-of-range condition. The flow involves two phases: (1) Fetch invalidates the
FTQ, then (2) BAC squashes and restores the FTQ.

**Cycle-accurate protocol (RTL view):**

| Cycle | Event | Signal Assertions | FTQ State |
|-------|-------|-------------------|-----------|
| N | Fetch calls `popHead()` → failure. Fetch calls `bacResteer()`: writes squash signal to backward bus, asserts `ftq_invalidate[tid]`. | `pop_head_req_valid = 1`, `pop_head_resp_success = 0`, `ftq_invalidate[tid] = 1`, `bc_fetch_squash[tid] = 1` | **Invalid** |
| N+1 | BAC reads `bc_fetch_squash[tid]` from backward bus. BAC calls `squashBpuHistories(tid)` then `ftq->squash(tid)`. FTQ cleared and restored to Valid. | `ftq_squash[tid] = 1` | **Valid** (empty) |
| N+2 | BAC transitions `Squashing → Running`. Begins producing new fetch targets. | `ftq_squash[tid] = 0` | **Valid** (empty) |
| N+3 | First new fetch target enqueued via `bac_to_ftq` (registered). | `ftq_entry_valid = 1` | **Valid** (1 entry) |

**Total recovery latency: 3 cycles.** Under the new scheme, `squashBpuHistories()`
uses forward iteration from head to find `oldest_anchor` (typically O(1) in the
common case), then `squash_to()` provides O(1) prediction restart. The background
FSM frees entries over multiple cycles off the critical path. Worst-case forward
iteration is O(FTQSize) if no BPU-anchored entries exist, but this is rare.

> **Key observation on "same-cycle vs. next-cycle":** The FTQ spec describes
> squash as "same-cycle" because `ftq->squash()` clears the queue and restores
> Valid in the same cycle the `ftq_squash` signal is asserted (Cycle N+1).
> However, from the upstream caller's perspective (Fetch), the FTQ does not
> become Valid until the next cycle after `bacResteer()` (Cycle N+1). This is
> not a contradiction — it reflects the two-phase nature of the recovery:
> (1) Fetch invalidates the FTQ immediately (Cycle N), then (2) BAC squashes
> and restores Valid on the next cycle (Cycle N+1). The FTQ transitions
> Invalid → Valid in a single cycle, but the overall recovery spans two cycles
> due to the Fetch→BAC handshake.

#### 4.3.3 Lock → Squash Recovery (BAC-Initiated Lock, Fetch-Triggered Pop)

This path occurs when BAC locks the FTQ due to a complex instruction, and Fetch
later triggers the recovery by calling `popHead()` on the locked FTQ.

| Cycle | Event | Signal Assertions | FTQ State |
|-------|-------|-------------------|-----------|
| N | BAC detects complex instruction, calls `squashBpuHistories(tid)`, then `ftq->lock(tid)`. | `ftq_lock[tid] = 1`, `bpu_squash_history_valid` per entry | **Locked** |
| N+1 | BAC detects `ftq->isLocked(tid)`, transitions to `FTQLocked`. | `ftq_locked[tid] = 1` | **Locked** |
| N+K | Fetch calls `popHead()` on locked FTQ. Head entry popped, `popHead()` returns failure. FTQ → Invalid. | `pop_head_req_valid = 1`, `pop_head_resp_success = 0`, `pop_head_resp_fail_reason = 1` | **Invalid** |
| N+K | Fetch calls `bacResteer()`: writes squash signal to backward bus, asserts `ftq_invalidate[tid]` (no-op, already Invalid). | `ftq_invalidate[tid] = 1`, `bc_fetch_squash[tid] = 1` | **Invalid** |
| N+K+1 | BAC reads `bc_fetch_squash[tid]`, calls `ftq->squash(tid)`. FTQ → Valid. | `ftq_squash[tid] = 1` | **Valid** (empty) |
| N+K+2 | BAC transitions `Squashing → Running`. | `ftq_squash[tid] = 0` | **Valid** (empty) |
| N+K+3 | First new fetch target enqueued. | `ftq_entry_valid = 1` | **Valid** (1 entry) |

> **Note:** The lock path is the only case where `popHead()` removes the entry
> but returns failure. Under the new scheme, `squashBpuHistories()` does NOT
> clear `bpu_history_valid` — it only restores BPU state. However, Failure Case 1
> (`bpu_history_valid` still set) cannot occur on a locked FTQ because the
> `ftqStatus == Locked` check takes priority in `popHead()` (see Section 8.4
> pseudocode and CL model rule 12 in Section 9.7). The `popHead()` failure is
> from Failure Case 2 (Locked state).

#### 4.3.4 Summary of Recovery Latencies

| Recovery Path | Trigger | FTQ Invalid → Valid Latency | First New FTQ Entry Latency |
|---------------|---------|----------------------------|----------------------------|
| BAC-initiated squash | Commit/Decode/Drain squash | 0 cycles (same-cycle as `ftq_squash`) | 2 cycles (BAC Squashing→Running + bac_to_ftq register) |
| Fetch-initiated invalidate→squash | popHead failure / PC out-of-range | 1 cycle (Fetch→BAC round-trip) | 3 cycles |
| Lock→squash | BAC lock + Fetch popHead | 1 cycle (popHead→BAC squash) | 3 cycles + K (lock duration) |

Note: The O(FTQSize) component is background `StorageManager` cleanup latency
(off the critical path). `squashBpuHistories()` itself contributes O(1) cycles
for forward anchor detection plus `squash_to()`.

### 4.4 Enqueue/Dequeue Bandwidth

| Operation | Bandwidth | Constraint |
|-----------|-----------|------------|
| Enqueue (BAC → FTQ) | 1 FT/cycle | BAC produces at most one fetch target per cycle |
| Dequeue (FTQ → Fetch) | 1 FT/cycle | Fetch consumes one fetch target at a time (may consume multiple FTs per cycle if `maxFTPerCycle > 1` — see Section 2.3.3) |
| Squash | All entries in 1 cycle | Atomic full clear |

**Concurrent enqueue and dequeue in the same cycle:** BAC's `insert()` (write at
allocated index from `StorageManager.alloc(tid)`) and Fetch's `popHead()`
(read/remove at head via `StorageManager.release_head(tid)`) operate on
different entries and can execute in the same cycle without conflict. This
requires a 1-write-port, 1-read-port SRAM configuration: the write port is used
by BAC enqueue at the allocated index, and the read port is used by Fetch to read the
head entry. The head and tail indices are independent, so both operations can
proceed simultaneously as long as the queue is neither empty nor full.

**Corner case — single-entry FTQ with concurrent enqueue and dequeue:** When the
FTQ has exactly 1 entry (`count[tid] == 1`) and both enqueue and dequeue occur
in the same cycle, the net effect is:
- Dequeue removes the current head entry (`head[tid]` advances, `count[tid]` → 0).
- Enqueue adds a new entry at the tail (`tail[tid]` advances, `count[tid]` → 1).
- **Result:** `count[tid] == 1` (net unchanged), but the entry is the newly
  enqueued one, not the original. `ftq_empty[tid]` is deasserted (not empty).
  `ftq_head_ready[tid]` depends on `ftqStatus[tid]` — if Valid, the new entry
  is immediately ready.
- **Implementation note:** The count update must account for both operations:
  `count_next = count - dequeue_valid + enqueue_valid`. With both valid:
  `count_next = 1 - 1 + 1 = 1`. The head and tail pointers both advance by 1.
  The new head points to the newly enqueued entry.

> **Cycle-by-cycle example — concurrent pop+insert in a 1-entry queue:**
>
> | Cycle | Event | head | tail | count | ftq_head_valid | ftq_head_reg | Notes |
> |-------|-------|------|------|-------|----------------|--------------|-------|
> | N | FTQ has 1 entry (entry A at index 0). Fetch asserts `pop_head_req_valid`. BAC asserted `ftq_entry_valid` in Cycle N-1 (registered). | 0 | 1 | 1 | 1 | Entry A | Fetch consuming entry A |
> | N+1 | FTQ processes pop (head→1, count→0) and insert (tail→1→2, count→1). New entry B written to SRAM at index 1. Since count_next=1 and the new head (index 1) is the just-written entry B, data can be forwarded from `bac_to_ftq` to `ftq_head_reg` without an SRAM read. | 1 | 2 | 1 | 1 | Entry B (forwarded) | No SRAM read bubble — data forwarding from `bac_to_ftq` |
>
> The key insight is that when the queue transitions from 1→0→1 in a single cycle,
> the newly inserted entry becomes the new head immediately. Since the insert data
> is available from the `bac_to_ftq` pipeline register, it can be forwarded
> directly to `ftq_head_reg` without waiting for an SRAM read cycle.

> **HW note:** gem5's Fetch supports consuming multiple fetch targets per cycle
> via `maxFTPerCycle` and `maxTakenPredPerCycle` parameters
> ([fetch.cc:1341-1342](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1341-L1342)).
> In hardware, this means the FTQ may need to support multi-entry dequeue
> per cycle if the implementation targets higher fetch bandwidth.

### 4.5 Critical Paths

1. **FTQ head read → Fetch I-cache access** — The FTQ head entry's `start_pc`
   must be available early in the cycle for Fetch to initiate I-cache lookup.
   The head entry is held in a registered head buffer (`ftq_head_reg[tid]`,
   see Section 2.7) that provides combinational output on the `ftq_to_fetch`
   interface. Without this register, a pure SRAM read would add 1-cycle
   latency to every head access, reducing fetch throughput. After a successful
   `popHead()`, the head pointer advances and a 1-cycle SRAM read is required
   to populate `ftq_head_reg` with the new head entry (see Section 2.7 SRAM
   read latency note). This introduces a 1-cycle bubble between consecutive
   fetch target consumptions with synchronous SRAM. The bubble can be
   eliminated with asynchronous (combinational-read) SRAM or by speculatively
   prefetching the next entry when the current head is first read.

2. **popHead failure → bacResteer → FTQ invalidate** — The popHead failure
   detection, Fetch's mispredict flag, and the invalidate signal to FTQ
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
                           ┌─────────────┐
                           │   Creating  │  BAC instantiates FetchTarget
                           │ (in BAC)    │  with start_pc only
                           └──────┬──────┘
                                  │ BAC finalize() + insert()
                                  ▼
                           ┌─────────────┐
                     ┌────▶│  Enqueued   │◀────┐
                     │     │ (in FTQ)    │     │
                     │     └──────┬──────┘     │
                     │            │            │
                     │   Fetch    │   squash   │
                     │   consume  │            │
                     │            ▼            │
                     │     ┌─────────────┐     │
                     │     │  Consumed   │     │
                     │     │ (transient) │     │
                     │     └──────┬──────┘     │
                     │            │            │
                     │    popHead │            │
                     │    succeeds│            │
                     │            ▼            │
                     │     ┌─────────────┐     │
                     └─────│  Removed    │     │
                           └─────────────┘     │
                                               │
                     ┌─────────────────────────┘
                     ▼
               ┌─────────────┐
               │  Squashed   │  All entries removed
               │             │  by squash()
               └─────────────┘
```

| State | Description | Entry Condition | Exit Condition | FTQ Status During |
|-------|-------------|-----------------|----------------|--------------------|
| **Creating** | BAC has instantiated the FetchTarget with `start_pc` but not yet finalized it. Entry lives in BAC, not in FTQ. | BAC creates `new FetchTarget(tid, start_pc, seqNum)` | `finalize()` called by BAC, then `insert()` → **Enqueued** | N/A (entry not yet in FTQ) |
| **Enqueued** | Fully populated and sitting in the FTQ linked-list StorageManager. Fetch can read via `readHead()` / `ftq_head_entry`. `bpu_history_valid = 1` if BPU history attached. | `insert()` called by BAC | Fetch consumes all instructions in range → `popHead()` → **Consumed**; OR squash → **Squashed** | `Valid` (or `Locked` for head entry) |
| **Consumed** | Fetch has processed all instructions in the FT's range; awaiting `popHead()`. This is a transient state within the same cycle as the `popHead()` call. | Fetch calls `popHead()` | `popHead()` succeeds → **Removed**; OR `popHead()` fails (Case 1, bpu_history_valid) → stays **Enqueued**; OR `popHead()` fails (Case 2, Locked) → **Removed** | `Valid` → `Invalid` (on popHead failure) |
| **Removed** | Successfully dequeued by `popHead()` returning `true`. Entry deallocated — head pointer advanced, `bpu_history_valid = 0`. | `popHead()` succeeds | N/A (terminal state) | `Valid` |
| **Squashed** | Removed by `squash()` before Fetch consumed it. All entries in the queue enter this state simultaneously. | `ftq->squash(tid)` called by BAC | N/A (terminal state) | `*` → `Valid` |

### 5.2 Per-Thread FTQ Global State Machine (`ftqStatus[tid]`)

```
                         ┌──────────────────────────────────────────────┐
                         │   ftq_squash / resetState (from any state)   │
                         │   Clears all entries, restores Valid         │
                         └────────────────────┬─────────────────────────┘
                                              ▼
    ┌───────────┐                     ┌──────────────┐
    │  Invalid  │◀────────────────────│    Valid     │
    │ (cannot   │  popHead failure   │  (normal     │
    │  consume) │  or invalidate()   │  operation)  │
    └─────┬─────┘                    └──┬───┬───────┘
          │                             │   │
          │ ftq_squash                  │   │ ftq_lock (BAC)
          │ (BAC)                       │   ▼
          │                             │ ┌──────────┐
          ▼                             │ │  Locked  │
    ┌──────────────┐                    │ │ (head OK, │
    │    Valid     │◀───────────────────┘ │ rest stale)│
    │  (empty or   │  ftq_squash          └─────┬──────┘
    │   non-empty) │                             │
    └──────────────┘                             │
                                                 │ popHead failure
                                                 │ (Case 2)
                                                 ▼
                                            ┌──────────┐
                                            │ Invalid  │
                                            └──────────┘

    Signal legend:
      ftq_squash[tid]     — BAC asserts this after processing squash signal
      ftq_lock[tid]       — BAC asserts this for complex instruction handling
      ftq_invalidate[tid] — Fetch asserts this after popHead failure or PC out-of-range
      popHead failure     — Fetch calls pop_head_req, gets pop_head_resp_success=0
      resetState(tid)     — BAC calls during clearStates(), restores Valid with empty queue

    Note: "Valid (empty)" is not a distinct state — it is Valid with count=0.
    The squash/resetState transition always results in Valid with count=0.

    Note on derived output signal ftq_head_valid: The ftq_head_valid signal
    is a derived output (not a state variable of ftqStatus). It is affected
    by ftq_iter_start independently of the ftqStatus state machine — when
    BAC asserts ftq_iter_start[tid] to begin debug backward
    iteration, ftq_head_valid[tid] is implicitly deasserted to prevent Fetch
    from consuming entries during iteration, even though ftqStatus[tid] may
    remain Valid (see Section 2.7 truth table and Section 3.5.1 SRAM port
    arbitration). This side effect is not visible in the ftqStatus state
    machine diagram above because ftqStatus does not change — only the
    derived ftq_head_valid output is affected.
```

### 5.3 State Descriptions

| State | gem5 Enum Value | Description | Entry Condition | Exit Condition |
|-------|-----------------|-------------|-----------------|----------------|
| **Invalid** | `0` | FTQ is not ready. Fetch cannot consume entries. Requires squash to recover. | `popHead()` failure (both cases); `invalidate()` on non-empty queue | `squash()` restores to Valid; `resetState()` |
| **Valid** | `1` | Normal operational state. FTQ has 0 or more entries and can accept/dequeue. | `squash()` or `resetState()` | `lock()` → Locked; `popHead()` failure → Invalid; `invalidate()` → Invalid |
| **Full** | `2` | **⚠️ DEAD CODE** — never assigned in C++. `isFull()` uses `ftq[tid].size() >= numEntries` ([ftq.cc:133](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L133)) instead. Omit from HW status enum; use counter comparison (`count[tid] >= FTQSize`). When the FTQ is "full", `ftqStatus` remains `Valid`. | N/A (never entered) | N/A |
| **Locked** | `3` | Head entry is still accessible but queue is blocked. All non-head entries are stale. | `lock(tid)` called by BAC | `popHead()` → Invalid (then squash recovers) |

> **Note on absent transitions:** There is no direct `Invalid → Locked` transition.
> BAC cannot lock an Invalid FTQ because: (1) `lock()` is called after
> `squashBpuHistories()`, which requires valid entries in the queue to iterate
> over; (2) if the FTQ is Invalid, BAC would first call `squash()` to restore
> Valid state before attempting any new operations. Similarly, there is no
> direct `Locked → Valid` transition — the lock always resolves through the
> `popHead()` failure → `Invalid` → BAC `squash()` → `Valid` path. These
> absent transitions are intentional and match the C++ behavior where `lock()`
> at [ftq.cc:158-161](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L158-L161) simply
> sets `ftqStatus = Locked` without checking the current state, but in practice
> BAC only calls `lock()` when the FTQ is in `Valid` state.

> **HW note on `Full` state:** The gem5 `Status` enum defines `Full = 2` at
> [ftq.hh:243](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L243), but this value
> is **never assigned** to `ftqStatus` — it is dead code. Validation confirms
> that all `ftqStatus` assignments in [ftq.cc](file:///home/cp/gem5/src/cpu/o3/ftq.cc)
> use only `Valid` (lines 100, 206), `Invalid` (lines 147, 244, 257), or
> `Locked` (line 160). No comparison against `Full` exists either. Instead,
> `isFull()` checks `ftq[tid].size() >= numEntries` directly
> ([ftq.cc:133](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L133)). A hardware
> implementation should not include `Full` in the status enum; use a counter
> comparison (`count[tid] >= FTQSize`) to detect the full condition. When the
> FTQ is "full", `ftqStatus` remains `Valid`. The HW status enum uses 2 bits
> encoding three states: `Invalid = 0`, `Valid = 1`, `Locked = 2` (the C++
> value of 3 for `Locked` is remapped since `Full = 2` is omitted).
>
> **HW encoding rationale:** The encoding `Invalid=0, Valid=1, Locked=2` is
> chosen so that `ftq_ready[tid] = (ftqStatus[tid] != Invalid)` can be computed
> with a simple `!= 0` check (any non-zero value means ready). This matches
> the gem5 semantics where `isReady()` returns `ftqStatus != Invalid`. The
> `Locked` value is remapped from C++'s 3 to 2 since `Full=2` is omitted.
> The CL implementation uses this encoding: `INVALID=0, VALID=1, LOCKED=2`.

### 5.4 State Transition Details

#### 5.4.1 Valid → Invalid (popHead failure, `bpu_history_valid` still set)

Triggered when Fetch calls `popHead(tid)` and the head entry's `bpu_history_valid`
flag is still set. The head FT is **not** removed.

**Action:** `ftqStatus[tid] = Invalid`. Fetch triggers `bacResteer()` →
`invalidate()` (idempotent, already Invalid) → BAC `squash()`.

#### 5.4.2 Valid → Invalid (popHead failure, FTQ locked)

Triggered when Fetch calls `popHead(tid)` and `ftqStatus[tid] == Locked`.
The head FT **is** removed (falls through to `pop_front`).

**Action:** `ftqStatus[tid] = Invalid`, head FT popped. Fetch triggers
`bacResteer()` → `invalidate()` (no-op, already Invalid) → BAC `squash()`.

#### 5.4.3 Valid → Invalid (invalidate, Fetch-initiated)

Triggered when Fetch calls `ftq->invalidate(tid)` in `bacResteer()`.
Only transitions if the queue is non-empty; no-op if empty.

**Action:** `ftqStatus[tid] = Invalid`. No entries are cleared. BAC must
later call `squash()` to clear entries and restore Valid state.

#### 5.4.4 Valid → Locked

Triggered when BAC detects a complex instruction and calls `ftq->lock(tid)`.
Before locking, BAC calls `squashBpuHistories()` to restore BPU state (reads FTQ entries to find `oldest_anchor`, then `squash_to()` for BPU SRAMs); `bpu_history_valid` flags are NOT cleared by either `squashBpuHistories()` or `ftq->lock()` — they remain set on the FTQ entries. The flags are cleared later when the lock resolves through the `popHead()` failure → `ftq->squash()` / `StorageManager.reset(tid)` path (see Section 2.6.2).

**Action:** `ftqStatus[tid] = Locked`. Head entry remains accessible.

#### 5.4.5 Locked → Invalid (popHead failure)

Triggered when Fetch calls `popHead(tid)` on a locked FTQ. The head FT is
popped but `popHead()` returns `false`.

**Action:** `ftqStatus[tid] = Invalid`, head FT popped. Fetch triggers
`bacResteer()` → BAC `squash()`.

#### 5.4.6 * → Valid (squash)

Triggered by `ftq->squash(tid)`. Clears all entries and restores Valid state.

**Action:** All entries removed, `ftqStatus[tid] = Valid`.

#### 5.4.7 * → Valid (reset)

Triggered by `ftq->resetState(tid)`. Same as squash but without probe
notifications or assert checks.

**Action:** All entries removed, `ftqStatus[tid] = Valid`.

---

## 6. Design Parameters

| Parameter | Type | Description | Default / Typical Value | Where Used |
|-----------|------|-------------|-------------------------|------------|
| `FTQSize` | unsigned | Total number of entries in the FTQ StorageManager (shared across all threads via dynamic allocation). Practical range: 4–16 (see note below). | 8 (gem5 default: `numFTQEntries` at [BaseO3CPU.py:223](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L223)) | `numEntries`, `isFull()`, `numFreeEntries()`, structural sizing |

> **Parameter naming:** This parameter is named `FTQEntries` in the Frontend spec (Section 8). The name `FTQSize` is retained here for consistency with the gem5 C++ parameter name `numFTQEntries`.

> **FTQSize practical range:** Typical values are 4-16 entries per thread.
> - **FTQSize = 4:** Minimum useful depth. BPU-squash adds 4 cycles to recovery.
>   May cause frequent FTQ-full stalls if BPU prediction latency exceeds 4 cycles.
> - **FTQSize = 8 (default):** Good balance between area and BPU latency absorption.
>   BPU-squash adds 8 cycles to recovery. Sufficient for most BPU configurations.
> - **FTQSize = 16:** For high-BPU-latency configurations (e.g., multi-cycle BTB).
>   BPU-squash adds 16 cycles to recovery. Area cost is 2x the default.
> - **FTQSize > 16:** Not recommended without a bulk BPU-squash mechanism (see
>   Section 2.4, "Hardware squash optimization"), as recovery latency becomes
>   excessive. The FTQ depth sizing formula from the BAC spec
>   (`FTQ_depth >= BPU_latency * maxFTPerCycle`) provides a theoretical minimum.
>   For high-BPU-latency designs (e.g., 8+ cycle BTB), this formula may yield
>   16–32 entries; such configurations should implement a bulk BPU checkpoint
>   reset mechanism to keep recovery latency manageable.
>
> **FTQSize tuning methodology:** The FTQ depth must be sized to absorb BPU
> prediction latency, preventing Fetch from stalling on an empty FTQ. The BAC
> block spec's sizing formula is `FTQ_depth >= BPU_latency * maxFTPerCycle`,
> where `BPU_latency` is the number of cycles from BAC initiating a prediction
> to the resulting fetch target being available in the FTQ. This includes:
> - BTB lookup latency (tag match and target read)
> - Direction predictor latency (e.g., 2-bit saturating counter, TAGE)
> - RAS lookup latency (for call/return prediction)
> - Any pipeline register stages between BAC sub-stages
> - The `bac_to_ftq` pipeline register latency (1 cycle, see Section 7.6)
> For a single-cycle BPU with the `bac_to_ftq` register, `BPU_latency = 2`
> cycles, yielding `FTQ_depth >= 2 * maxFTPerCycle`. For a 2-cycle BPU,
> `FTQ_depth >= 3 * maxFTPerCycle`. The default FTQSize=8 accommodates BPU
> latencies up to 8 cycles with `maxFTPerCycle = 1`.
| `MaxThreads` | int | Maximum number of hardware threads | 4 ([limits.hh:50](file:///home/cp/gem5/src/cpu/o3/limits.hh#L50)) | Per-thread state arrays (`ftq[MaxThreads]`, `ftqStatus[MaxThreads]`) |

> **MaxThreads default:** The Frontend spec (Section 8) defaults MaxThreads to 1 (typical single-thread HW configuration). The value 4 here matches the gem5 C++ maximum hardware thread limit. Implementers should use the Frontend spec's default of 1 unless SMT is required.
| `MaxWidth` | int | Maximum fetch width (instructions per cycle). This is an inherited context parameter from the O3 pipeline limits (`limits.hh`), used for array sizing and width validation across pipeline stages (fetch, decode, rename, iew, commit). It is **not** used by the FTQ output interface, which delivers one entry at a time via `ftq_head_entry`. | 16 ([limits.hh:49](file:///home/cp/gem5/src/cpu/o3/limits.hh#L49)) | Pipeline-wide width parameter; not consumed by FTQ logic or output interface |
| `PCStateWidth` | int | Fixed-width PC encoding (see Section 5.5 of parent spec) | 64–96 bits | `start_pc`, `end_pc`, `pred_target` fields |
| `FTSeqNumWidth` | int | Fetch target sequence number width. Must be >= 48 bits to avoid wrap-around (see Section 2.1 wrap-around note). | 48 (default; matches the minimum recommended width. gem5 uses 64 bits via `uint64_t` at [ftq.hh:67](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L67); 48 bits is sufficient for hardware since wrap-around at 1 GHz requires ~2.8 years of continuous operation) | `ft_seqnum` field |
| `ThreadIdWidth` | int | Thread ID encoding width | 2 bits (for MaxThreads=4) | `ftq_tid` signal on `bac_to_ftq` interface; not stored in FTQ entry |
| `BasicBlockIdxWidth` | int | BPU history checkpoint index width (`bb_idx`). Also the width of `head[tid]`/`tail[tid]` pointers in the linked-list StorageManager (log2(N) bits). Canonical name adopted across all specs (top-level, BPU block, BAC block). | 8 (default; matches `BasicBlockIdxWidth` in `params.py` for 256-entry checkpoint SRAM. Range: 6–10 bits for 64–1024 checkpoint entries) | `bb_idx` / `ftq_bb_idx` field |
| `fetchTargetWidth` | unsigned | Maximum fetch target size in bytes. When the byte span from `start_pc` to the current search address reaches this limit without encountering a branch, the fetch target is finalized with `is_branch = false` (see Section 2.1, lifecycle step 2). | 32 (gem5 default at [BaseO3CPU.py:233-234](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L233)) | Determines non-branch finalization threshold. Affects FT entry `size()` upper bound. |
| `maxFTPerCycle` | int | Maximum fetch targets consumed per cycle by Fetch | 1 (HW default; gem5 default is 4 at [BaseO3CPU.py:238](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L238), but `maxFTPerCycle > 1` requires speculative prefetch — see Section 2.3.3) | Dequeue bandwidth |
| `maxTakenPredPerCycle` | int | Maximum taken predictions consumed per cycle by Fetch | 1 | Dequeue bandwidth (limits taken-branch FT consumption) |

> **`BasicBlockIdxWidth` — canonical naming:** All four specs (top-level, BAC, BPredUnit,
> and this FTQ spec) now use `BasicBlockIdxWidth` as the canonical name for the BPU
> history checkpoint index width (`bb_idx` / `ftq_bb_idx`). In the
> linked-list StorageManager scheme (Frontend spec Section 2.2), this is also
> the width of `head[tid]`/`tail[tid]` pointers and `next[N]` links:
>
> `BasicBlockIdxWidth = log2(N + 1)` (where N = max entries, +1 for INVALID sentinel)
>
> Where `N` is the maximum number of entries in the StorageManager (shared
> across all five frontend structures). The `params.py` file defines
> `BasicBlockIdxWidth = 8` as the default (for a 256-entry checkpoint SRAM).

> **Area estimate (RV64, N=8, MaxThreads=4):**
>
> | Component | Per-Thread Area | Total (4 threads) | Notes |
> |-----------|----------------|-------------------|-------|
> | FTQ SRAM (8 entries × 251 bits) | 251 bytes | 251 bytes | Shared across all threads (8 total, not per-thread) |
> | `next[N]` link SRAM (8 × 3 bits) | 3 bytes | 3 bytes | log2(N) = 3 bits per entry |
> | `valid[N]` bits (8 × 1 bit) | 1 byte | 1 byte | Valid flags |
> | `ftq_head_reg` (251 bits) | 32 bytes | 128 bytes | Registered head buffer |
> | Status FSM register (2 bits) | <1 byte | <1 byte | 3-state encoding (Invalid/Valid/Locked) |
> | Head/tail/count pointers | ~4 bytes | ~16 bytes | log2(N) + log2(N) + log2(N+1) bits, INVALID sentinel |
> | `iter_idx` register | ~1 byte | ~4 bytes | log2(N) bits per thread for backward iteration |
> | Priority encoder (N-way) | ~50 gates | ~50 gates | Shared across threads for `alloc()` |
> | **Total** | **~292 bytes** | **~1.2 KB** | Excluding SRAM macro overhead |

> **Combinational logic resource estimates (per FTQ instance, RV64, N=8):**
>
> | Logic Block | Estimated Gate Count | Notes |
> |-------------|----------------------|-------|
> | Status FSM (3 states, 2 bits) | ~20 gates | Priority encoder for squash/lock/invalidate arbitration |
> | Counter compare `count >= FTQSize` | ~30 gates | 4-bit compare for FTQSize=8 |
> | Priority encoder for `alloc()` (N-way on ~valid) | ~30 gates | 8-bit priority encoder |
> | Head/tail pointer update via `next` links | ~10 gates | Mux from `next[old]` or INVALID |
> | Failure-reason encoding for `pop_head_resp_fail_reason` | ~10 gates | 2-bit mux based on bpu_history_valid and Locked |
> | Iteration index logic | ~20 gates | Walk linked list via `next` pointers, done detect |
> | `ftq_head_valid` / `ftq_head_reg` next-state logic | ~30 gates | Truth table in Section 2.7 |
> | **Total combinational logic** | **~150 gates** | Excluding SRAM decode and I-cache tag path |

> **Rough dynamic power estimate (RV64, N=8, 1 GHz, typical process):**
> The FTQ's dynamic power is dominated by SRAM read/write activity and
> clock-gating duty cycle. For a 4-thread configuration with shared
> linked-list StorageManager:
>
> | Component | Activity Factor | Estimated Power | Notes |
> |-----------|----------------|-----------------|-------|
> | FTQ data SRAM (8 × 251 bits) | ~0.5 reads + 0.5 writes/cycle (active thread) | ~0.3–0.6 mW | SRAM access power; clock-gated when Valid+empty |
> | `next[N]` link SRAM (8 × 3 bits) | ~0.5 reads + 0.5 writes/cycle | ~0.01 mW | Link SRAM, negligible |
> | `ftq_head_reg` (4 × 32 bytes) | ~1 read/cycle (active thread) | ~0.05–0.1 mW | Registered head buffer, always active when non-empty |
> | Combinational logic (~120 gates) | ~0.3 activity factor | ~0.01–0.02 mW | Negligible compared to SRAM |
> | Clock distribution | Depends on clock-gating | ~0.1–0.2 mW | Gated when Valid+empty |
> | **Total** | | **~0.5–1.0 mW** | At 1 GHz in a typical 28nm/7nm process |
>
> The clock-gating control signal (`ftqStatus == Valid && count == 0`,
> see Section 2.4) significantly reduces average power by gating idle SRAM
> banks. In typical workloads, the FTQ is empty 30–60% of the time (depending
> on BPU latency and fetch bandwidth), yielding an average power of ~0.3–0.6 mW.

---

## 7. gem5 Deviations

### 7.1 Linked-List StorageManager vs. std::list

| Aspect | gem5 | HW Recommendation |
|--------|------|-------------------|
| Data structure | `std::list<FetchTargetPtr>` — doubly-linked list of shared pointers ([ftq.hh:261](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L261)) | Linked-list StorageManager with `data[N]`, `next[N]`, `valid[N]`, per-thread `head[T]`/`tail[T]`/`count[T]` (see Frontend spec Section 2.2) |
| Memory allocation | Dynamic (`std::shared_ptr` heap allocation per entry) | Fixed-size SRAM array (N entries × entry width) with priority-encoder-based free-list allocation |
| `size()` | O(n) traversal or maintained counter | Direct counter register per thread (`count[tid]`) |
| `push_back()` | Heap allocation + pointer manipulation | `StorageManager.alloc(tid)` — priority encoder on `~valid`, write payload, link after tail |
| `pop_front()` | Pointer update + deallocation | `StorageManager.release_head(tid)` — `head[tid] = next[old]`, clear valid bit |
| Forward iteration | Pointer chase through linked list | Walk from `head[tid]` following `next` pointers |
| Backward iteration | Reverse pointer chase | Walk from `head[tid]` tracking predecessor, or use `prev[N]` array |

**Rationale:** The linked-list StorageManager replaces the circular SRAM buffer
with modulo arithmetic. Key advantages:
1. **Dynamic sharing between threads** — no wasted capacity when threads are
   unbalanced. Entries are allocated from a shared free pool.
2. **No modulo arithmetic** — head/tail use `INVALID` sentinels instead of
   wrapping indices. This simplifies pointer management and eliminates the
   need for modular comparison logic.
3. **Middle insertion** — `StorageManager.insert_after()` supports inserting
   new entries into the middle of the linked list, used by `updatePreDecode`
   for BTB miss branch handling (PreDecode Case 4: fresh `predict()` allocates
   new bb_idx, `insert_after()` into hist_buf — see Section 2.6.1).
4. **Unified design** — the same StorageManager is used for all five frontend
   storage structures (FTQ, hist_buf, cPred Ckpt, RAS Ckpt, iPred Ckpt).
5. **O(1) squash** — `StorageManager.squash_to(tid, bb_idx)` updates the
   tail pointer in one cycle; background FSM frees entries over multiple cycles.
6. **No `tid` field** — per-thread `head`/`tail` pointers make the `tid` field
   in each entry redundant, saving ThreadIdWidth bits per entry.

**SRAM port requirements (per thread):**

| Port | Direction | User | Width | Description |
|------|-----------|------|-------|-------------|
| Write port 1 | BAC → FTQ | `insert()` via `StorageManager.alloc(tid)` | 1 entry/cycle | BAC enqueue at allocated index. Active when `bac_to_ftq.ftq_entry_valid == 1` and `ftq_full[tid] == 0`. The SRAM write-enable signal is derived combinationally from `ftq_entry_valid && !ftq_full[tid]`. |
| Read port 1 | FTQ head → Fetch | `readHead()` / `popHead()` | 1 entry/cycle | Fetch reads head entry via `data[head[tid]]`. Active when `ftq_head_valid == 1`. |
| Read port 2 (optional) | FTQ iteration → BPU | Debug `forAllBackward()` | 1 entry/cycle | Linked-list traversal for debug/diagnostic backward iteration. Not used in the production `squashBpuHistories()` path (which uses forward iteration and bulk `squash_to()`). This port can share with Read port 1 since Fetch does not consume during squash (FTQ is Invalid or being squashed). |

**Minimum SRAM configuration:** 1 write port + 1 read port (with time-multiplexing
for squash iteration). **Full-performance configuration:** 1 write port + 2 read
ports (allowing concurrent Fetch consumption and squash iteration, though this
combination does not arise in practice since Fetch cannot consume while the FTQ
is being squashed).

**`actuallyTaken` write-back — no additional FTQ SRAM write port required:**

> **Conclusion:** `actuallyTaken` should be stored in the BPU's metadata SRAM
> (indexed by `bb_idx`), **not** in the FTQ entry. This matches the
> gem5 C++ implementation and avoids adding a third SRAM write port or CAM
> search to the FTQ. The detailed analysis follows.

The BAC block spec (Section 3.4.2.1) defines an `actuallyTaken` field that
records the resolved branch direction after Commit or pre-decode reconciliation.
In gem5 C++, `actuallyTaken` is a field of `PredictorHistory`
([bpred_unit.hh:331](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L331)),
stored in the BPU's `predHist` queue — it is **never written back to the FTQ
entry**. The FTQ entry's `taken` field (`branch_taken` in HW) holds the
**predicted** direction at insertion time and is never updated after insertion.

For the hardware model, `actuallyTaken` should follow the same approach: store
it in the BPU's metadata SRAM (the checkpoint indexed by `bb_idx`),
not in the FTQ entry. This avoids the need for a third SRAM write port on the
FTQ and eliminates the CAM search that would be required to locate the FTQ
entry by sequence number. The BPU's `commitBranch()` and corrective squash
paths read `actuallyTaken` from their own checkpoint SRAM, not from the FTQ.

If a design choice requires `actuallyTaken` in the FTQ entry (e.g., for
debug observability or a prefetcher that consumes resolved direction), the
recommended approach is a **separate small SRAM** indexed by FTQ entry
position (not by sequence number), avoiding both the CAM search and the
additional write port on the main FTQ SRAM. This small SRAM is written by
BAC when the branch resolves and read by any consumer that needs the resolved
direction. The main FTQ SRAM retains its 1-write-port + 1-read-port minimum
configuration. **Cross-reference:** The BAC block spec (Section 3.4.2.1) now
recommends the BPU-internal storage approach as the default (aligned with this
spec and the gem5 C++ implementation), and documents the FTQ metadata
co-location approach as an alternative for implementations that prefer to
co-locate BPU state with FTQ entries.

**Impact:** The `forAllForward` and `forAllBackward` iteration operations
walk the linked list following `next` pointers, bounded by `count[tid]`.
Debug `forAllBackward()` iteration (not used in the production
`squashBpuHistories()` path) is a multi-cycle operation if `count[tid]`
exceeds the iteration bandwidth, but this is off the critical path.

**Per-thread StorageManager instances:** With MaxThreads=4, each thread has
its own independent `head[tid]`/`tail[tid]`/`count[tid]` pointers within a
single shared `StorageManager`. The `data[N]`, `next[N]`, and `valid[N]`
arrays are shared across all threads, with entries dynamically allocated
from a common free pool. This enables dynamic sharing — threads can use
more than their proportional share of entries when other threads are idle.
For MaxThreads ≤ 4 with N ≤ 32, a single shared StorageManager is
area-efficient (~251 bytes per entry for RV64). Per-thread SRAM banking
(separate StorageManager per thread) is an alternative that eliminates
cross-thread allocation contention but wastes capacity when threads are
unbalanced.

#### Soft Quota for Thread Fairness

To prevent one thread from starving others in SMT mode, each thread has a soft
quota of `FTQSize / num_active_threads` entries. A thread may exceed its quota
if other threads are below theirs. The `alloc()` priority encoder prefers
entries from under-quota threads when contention occurs.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `ftq_quota_exceeded[tid]` | 1 bit | FTQ → BAC | Thread tid has exceeded its soft quota |

This is a heuristic, not a hard guarantee — a thread that cannot allocate stalls
naturally, and its entries eventually commit/free. The `ftq_full[tid]` signal
remains based on `count[tid] >= FTQSize` (hard limit).

> **CL implementation deviation — shared StorageManager with tid field:**
> The PyMTL3 CL model uses a single shared StorageManager with a `tid` field
> in each entry for thread identification during filtering operations.
> This design choice was made for CL model simplicity:
>
> | Aspect | Per-thread StorageManager (recommended for RTL) | Shared StorageManager with tid field (CL model) |
> |--------|--------------------------------------------------|-------------------------------------------------|
> | SRAM structure | T independent StorageManagers (1 per thread) | 1 shared StorageManager with tid field in each entry |
> | Port arbitration | None needed (independent managers) | Implicit (Python single-threaded execution) |
> | Concurrent access | Natural (independent managers) | Serialized (single manager) |
> | `tid` field in entry | Omit (implicit from per-thread head/tail) | Required (for filtering) |
> | Area | ~251 bytes × 4 = ~1004 bytes | ~251 bytes × 4 = ~1004 bytes (same total, plus tid overhead) |
> | Complexity | More construct wiring | Simpler construct, more filtering logic |
>
> Production RTL should use per-thread StorageManager instances for natural
> concurrent access without port arbitration. The shared approach is
> acceptable for CL simulation where Python's single-threaded execution
> serializes all operations. Note: in the linked-list scheme, the `tid`
> field is always redundant in RTL (per-thread head/tail pointers segregate
> entries), but the CL model may retain it for filtering convenience.

### 7.2 FetchTarget as Value Type vs. Shared Pointer

| Aspect | gem5 | HW Recommendation |
|--------|------|-------------------|
| Entry type | `FetchTargetPtr` = `std::shared_ptr<FetchTarget>` ([ftq.hh:221](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L221)) | Fixed-width struct stored in SRAM |
| Lifetime | Reference-counted, shared between BAC/FTQ/Fetch | Implicitly managed by FTQ enqueue/dequeue pointers |
| `bpuHistory` | Raw pointer (`PredictorHistory*`) — public field, modified externally by BPU | Fixed-width checkpoint index (`bb_idx`, BasicBlockIdxWidth bits) with `bpu_history_valid` flag (1 bit), written by BAC at enqueue, read by BPU on squash |

**Rationale:** Hardware cannot use shared pointers. The FetchTarget structure
becomes a fixed-width entry in the FTQ SRAM. External references (from BAC
or Fetch) use the `ft_seqnum` as an identifier rather than a pointer.

### 7.3 bb_idx Management

| Aspect | gem5 | HW Recommendation |
|--------|------|-------------------|
| Storage | `PredictorHistory*` raw pointer in FetchTarget, managed by BPU's internal container | Fixed-width checkpoint index (`bb_idx`, BasicBlockIdxWidth bits) in FTQ entry; allocated by `StorageManager.alloc(tid)` at prediction time |
| Valid flag | Implicit: `bpuHistory != nullptr` | Explicit: `bpu_history_valid` (1 bit) in FTQ entry |
| Clear on squash | BPU calls `squashBpuHistories()` iterating backward over FTQ, setting each `bpuHistory = nullptr` | BPU calls `squashBpuHistories()`: forward walk to find `oldest_anchor`, then bulk `squash_to(tid, oldest_anchor)` across all 4 BPU SRAMs. `bpu_history_valid` flags are cleared by `ftq->squash()` / `StorageManager.reset(tid)` (O(1) tail update). |
| popHead() check | `bpuHistory != nullptr` check ([ftq.cc:241](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L241)) | Check `bpu_history_valid` flag in the entry |

**Rationale:** The pointer-based approach in gem5 is not synthesizable.
The unified linked-list StorageManager (Frontend spec Section 2.2) is adopted:
the FTQ entry carries a checkpoint index (`bb_idx`) allocated by
`StorageManager.alloc(tid)` at prediction time. The same index is used across
all five storage structures (FTQ, hist_buf, cPred Ckpt, RAS Ckpt, iPred Ckpt).
On squash, `StorageManager.squash_to(tid, bb_idx)` restores all structures
to the checkpoint in O(1) time (tail pointer update).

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

### 7.6 BAC → FTQ Pipeline Register

| Aspect | gem5 | HW Recommendation |
|--------|------|-------------------|
| Insert timing | BAC calls `ftq->insert()` directly in the same cycle | Register `bac_to_ftq` signals; FTQ reads and inserts one cycle after BAC produces |

**Rationale:** Adding a pipeline register between BAC and FTQ decouples the
stages, allowing BAC's prediction logic to run independently of FTQ's write
port timing. This adds one cycle of latency but simplifies timing closure.

### 7.7 FTQ → Fetch Interface: Single Entry vs. Array

| Aspect | Top-level spec | This block spec | Rationale |
|--------|---------------|-----------------|-----------|
| Output structure | `ftq_entries[MaxWidth]` (array) | `ftq_head_entry` (single struct) + `ftq_head_valid` | FTQ is consumed one entry at a time by Fetch. An array interface implies multi-entry consumption, which does not match the gem5 consumption model (see Section 2.3.3). The single-entry interface with a valid signal is sufficient and simpler to implement. |

**Detailed rationale:**

The top-level architecture spec (`HW_Friendly_O3_Architecture_Spec.md`, Section
3.1.2) defines `ftq_entries[MaxWidth]` as an array of up to `MaxWidth` FTQ
entries. This was an initial simplification that assumes Fetch can consume up to
`MaxWidth` fetch targets per cycle. However, the gem5 consumption model operates
differently:

1. **Fetch consumes one FTQ entry at a time.** Fetch reads the head entry via
   `readHead()`, processes all instructions within its PC range, then calls
   `popHead()` to advance to the next entry. The `maxFTPerCycle` parameter
   (default: 1–2) limits how many times `popHead()` is called per cycle, but
   each call operates on a single entry.

2. **An array interface would require parallel read ports.** To support
   `ftq_entries[MaxWidth]`, the FTQ SRAM would need `MaxWidth` read ports —
   one per array element. With `MaxWidth = 16`, this is 16 read ports, which is
   prohibitively expensive in hardware. The single-entry interface requires only
   one read port (at the head pointer).

3. **The head-valid model matches the consumption semantics.** The
   `ftq_head_valid` signal is equivalent to `isHeadReady(tid)` and gates Fetch's
   consumption. When Fetch calls `popHead()` and the response is success, the
   head pointer advances and `ftq_head_valid` reflects the next entry's
   readiness (or deasserts if the queue is now empty).

4. **Multi-entry consumption is still supported.** Even with a single-entry
   output interface, Fetch can consume multiple FTQ entries per cycle by calling
   `popHead()` multiple times (up to `maxFTPerCycle`). Each call reads the new
   head entry via the single `ftq_head_entry` port. The FTQ updates the head
   pointer internally on each successful pop, and the new head entry is
   available on the same cycle (combinational read).

5. **The `ftq_entry_count` signal provides occupancy information.** Fetch uses
   `ftq_entry_count` to know how many entries are available, which is equivalent
   to knowing how many array elements would be valid in an array interface.
   Together with `ftq_head_valid`, Fetch has all the information it needs to
   consume entries.

**Reconciliation statement:** The top-level spec's `ftq_entries[MaxWidth]`
array is a **logical** interface that represents the set of entries available
for Fetch to consume. In hardware, this is implemented as a single-entry port
with the head pointer providing the current entry, and `popHead()` advancing
the pointer. The logical array is "flattened" into a sequential consumption
model. If a future implementation requires true multi-entry parallel consumption
(e.g., a wide superscalar fetch that processes multiple basic blocks per cycle),
the array interface can be restored with additional read ports. For the gem5
consumption model, the single-entry interface is the correct hardware mapping.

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
    idx = StorageManager.alloc(tid)    // priority encoder on ~valid
    data[idx] = fetchTarget            // write payload
    // alloc() handles: next[tail] = idx, tail = idx, count++
    // If queue was empty, the new entry is now the head.
    // Forward data directly to ftq_head_reg (no SRAM read needed).
    if count[tid] == 1:
        ftq_head_reg[tid] = fetchTarget
        ftq_head_valid[tid] = 1
    probe_FTQInsert(fetchTarget)
```

### 8.3 readHead(tid)

```
procedure readHead(tid) -> FetchTarget*:
    if ftqStatus[tid] == Invalid: return null
    if count[tid] == 0:           return null
    return &data[head[tid]]
```

### 8.4 popHead(tid)

```
procedure popHead(tid) -> bool:
    assert(count[tid] > 0)
    entry = &data[head[tid]]

    // FAILURE CASE 2: FTQ locked (checked first because bpu_history_valid
    // may still be set after squashBpuHistories(); Locked takes priority)
    if ftqStatus[tid] == Locked:
        ftqStatus[tid] = Invalid
        ret_val = false                    // entry IS removed (fall-through)

    // FAILURE CASE 1: bpu_history_valid still set
    else if entry.bpu_history_valid:
        ftqStatus[tid] = Invalid
        return false                       // entry NOT removed

    else:
        ret_val = true

    // Remove entry via StorageManager.release_head(tid)
    probe_FTQRemove(entry)
    StorageManager.release_head(tid)       // head = next[old], valid[old]=0, count--
    return ret_val
```

### 8.5 squash(tid)

```
procedure squash(tid):
    // StorageManager.reset(tid) — O(1) pointer update
    // Background FSM walks from old head, clearing valid bits
    head[tid] = INVALID
    tail[tid] = INVALID
    count[tid] = 0
    ftqStatus[tid] = Valid
```

> **HW optimization note:** The gem5 C++ code iterates forward over entries
> solely for probe point notification. In hardware, if probe points are
> omitted (see Section 7.5), the entire loop is replaced by
> `StorageManager.reset(tid)` — a single-cycle head/tail/count pointer
> reset with `INVALID` sentinels. The background FSM frees entries over
> multiple cycles without blocking prediction restart.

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
    // No-op if queue is empty
```

---

## 9. PyMTL3 CL Implementation Design Choices

This section documents the design decisions made for the PyMTL3 cycle-level (CL) implementation of the FTQ. These choices constrain the parameter space described in Section 6 and guide the CL model structure.

### 9.1 Target Configuration

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| **ISA** | RISC-V 64-bit | Fixed 4-byte instructions; `PCStateWidth=64`; `instShiftAmt=2` |
| **Frontend mode** | Decoupled | FTQ sits between BAC and Fetch as a separate pipeline stage |
| **FTQSize** | Auto-sized | Derived from `BPU_latency * maxFTPerCycle + fetch_consumption_latency` at elaboration time. Default: 8 entries per thread |
| **maxFTPerCycle** | Configurable (default 1) | Start with 1 (single-ported SRAM). >1 requires speculative prefetch (Option A) |
| **maxTakenPredPerCycle** | 1 | Matches gem5 default; no need for >1 in typical workloads |
| **BPU history encoding** | Linked-list StorageManager | `bb_idx` (BasicBlockIdxWidth=8 bits) is the `bb_idx` allocated by `StorageManager.alloc(tid)` at prediction time. Replaces gem5's `PredictorHistory*` raw pointer. Same index used across all five storage structures (FTQ, hist_buf, cPred Ckpt, RAS Ckpt, iPred Ckpt). |
| **numThreads** | Parameterized (SMT from start) | Per-thread `head[tid]`/`tail[tid]`/`count[tid]` pointers within shared StorageManager

### 9.2 Memory Implementation Choices

| Design Choice | Selection | Rationale |
|---------------|-----------|-----------|
| **SRAM structure** | Shared linked-list StorageManager | Single `StorageManager` with `data[N]`, `next[N]`, `valid[N]` shared across all threads. Per-thread `head[tid]`/`tail[tid]`/`count[tid]` pointers segregate entries by thread without a `tid` field in each entry. Alternative: per-thread StorageManager instances (T independent managers for MaxThreads=T) — see Section 7.1 for trade-off analysis. Shared manager chosen for simplicity in CL model; per-thread managers recommended for production RTL for natural concurrent access without port arbitration |
| **Speculative prefetch** | Not implemented | Option B (shadow register with idle-cycle prefetch) and Option A (second read port) are documented design options but not implemented in the current CL model. The 1-cycle SRAM read bubble after `popHead()` is accepted as-is. Option B is recommended for production RTL when `maxFTPerCycle=1` |
| **ft_seqnum storage** | Bypass SRAM | Forward directly from `bac_to_ftq` to `ftq_to_fetch` without SRAM storage. Stored in per-thread `_head_seqnum[tid]` register for head entry forwarding. Saves 48 bits/entry (19% area reduction: 251→203 bits). Validated safe: BAC's `squashBpuHistories()` only reads `bb_idx` and `bpu_history_valid`, never `ftSeqNum`. Not available during `forAllBackward()` iteration — BAC must maintain its own seqnum tracking if needed |
| **tid field** | Omitted from SRAM entry | Linked-list StorageManager uses per-thread `head[tid]`/`tail[tid]` pointers — the `tid` field is redundant. CL model may retain `tid` for filtering convenience in shared-manager mode. Production RTL omits `tid` entirely |
| **actuallyTaken** | Store in BPU metadata SRAM | Not in FTQ entry. Avoids hidden third SRAM write port. Matches gem5 C++ implementation |
| **end_pc null encoding** | MaxAddr sentinel | Eliminates dedicated `ftq_end_pc_valid` bit. Simpler than explicit valid bit |
| **Status enum** | 3 states: Invalid=0, Valid=1, Locked=2 | Omit `Full` state (dead code -- never assigned in C++). Use counter comparison (`count[tid] >= FTQSize`) for fullness detection. HW encoding: Invalid=0, Valid=1, Locked=2 (C++ Full=2 omitted, Locked remapped from 3 to 2) |
| **bpu_history_valid** | Implicit True at insertion | Not carried on `bac_to_ftq` interface. Hardcoded to `True` when entry is created in FTQ. Cleared to `False` by `ftq->squash()` / `StorageManager.reset(tid)`. Matches spec Section 3.1 note on `bpu_history_valid` |
| **unlock()** | No-op | Per spec Section 2.6.2, the FTQ is not explicitly unlocked. Lock resolves through `popHead()` failure → `Invalid` → BAC `squash()` → `Valid` path. The `unlock()` method exists as a placeholder but performs no state transition |

### 9.3 Dead Code Handling

The following C++ artifacts are **omitted** from the CL model:

| Dead Code | Section | Action |
|-----------|---------|--------|
| `forAllForward` | 2.11 | Omit entirely. Zero call sites in gem5 |
| Status enum `Full` | 5.2 | Omit from HW status enum. Use counter comparison |
| `resteered` field | 2.1 | Omit. Dead code -- never set to `true` |
| Probe points (`ppFTQInsert`, `ppQRemove`) | 3.7 | Omit. Squash reduces to single-cycle pointer reset |
| `squashSanityCheck()` | 2.4 | Omit. Debug-only assertion |
| `stats.locks` | 10 | Implement correctly. C++ bug -- declared but never incremented; lock frequency is a useful performance metric (see Section 10) |
| `unlock()` functional logic | 2.6.2 | Implement as no-op. Per spec Section 2.6.2, the FTQ is not explicitly unlocked — lock resolves through `popHead()` failure path. Method exists as placeholder for interface compatibility but performs no state transition |
| `ftq_next_reg` shadow register | 2.7 | Omit from CL model. Option B speculative prefetch not implemented. The 1-cycle SRAM read bubble after `popHead()` is accepted as-is |
| `gate_clock` | 9.4 | Omit from CL model. Clock gating is a power optimization not needed for functional correctness in CL simulation |
| `iterStart`/`iterNext`/`iterDone` interface | 3.5.1 | Replaced by synchronous `iter_backward(tid)` method. See Section 3.5.1 for the design choice |

### 9.4 Clock Gating Strategy

| State | Clock Gating | Rationale |
|-------|-------------|-----------|
| `Valid` + `count == 0` | **Gate** | No active entries; no reads needed until BAC produces new entries |
| `Valid` + `count > 0` | **Do not gate** | Active entries; Fetch may read at any time |
| `Invalid` + `count > 0` | **Do not gate** | SRAM entries still needed by `squashBpuHistories()` |
| `Invalid` + `count == 0` | **Gate** | No active entries; safe to gate |
| `Locked` | **Do not gate** | Head entry must remain readable by Fetch |

Control signal: `gate_clock[tid] = (ftqStatus[tid] == Valid && count[tid] == 0) || (ftqStatus[tid] == Invalid && count[tid] == 0)`

### 9.5 Signal Simplifications

| Signal | Status | Rationale |
|--------|--------|-----------|
| `ftq_empty` | **Implemented as `isEmpty(tid)`** | Provided as `@update_once` query method. Logically redundant with `ftq_entry_count == 0` but included for API completeness per Section 2.8 |
| `forAllForward` interface | **Omit** | Dead code -- zero call sites |
| `ftq_end_pc_valid` | **Omit** | Replaced by `MaxAddr` sentinel encoding |
| `ftq_entry_valid` (per-entry) | **Omit** | Entry validity is implicit from position relative to head/tail pointers |
| `ftq_bpu_history_valid` on `bac_to_ftq` | **Omit from interface** | Implicitly `True` at insertion (hardcoded in FTQ). Not carried on the `bac_to_ftq` interface per Section 3.1 note |

### 9.6 CL Model Structure

```
FTQCL
├── construct(s, num_threads=1, ftq_size=8, pc_state_width=64,
│              ft_seq_num_width=48, hist_ptr_width=8,
│              fetch_target_width=32, max_ft_per_cycle=1,
│              max_taken_pred_per_cycle=1, bpu_latency=1,
│              seqnum_bypass=True)
├── CalleeIfcCL: insert(tid, fetch_target)
├── CalleeIfcCL: readHead(tid) -> ftq_head_entry
├── CalleeIfcCL: popHead(tid) -> (success, fail_reason)
├── CalleeIfcCL: squash(tid)
├── CalleeIfcCL: invalidate(tid)
├── CalleeIfcCL: lock(tid)
├── CalleeIfcCL: unlock(tid)              # No-op per Section 2.6.2
├── CalleeIfcCL: iter_backward(tid)  # Synchronous iteration (replaces iterStart/iterNext/iterDone) — deprecated for debug only
├── CalleeIfcCL: iter_forward(tid)   # Synchronous forward iteration (head to tail) for squashBpuHistories()
├── CalleeIfcCL: get_oldest_bpu_anchor(tid) -> bb_idx   # Returns bb_idx of first entry with bpu_history_valid=True (INVALID if none)
├── CalleeIfcCL: isFull(tid) -> bool
├── CalleeIfcCL: isEmpty(tid) -> bool
├── CalleeIfcCL: resetState(tid)
├── Sub-components:
│   ├── Shared linked-list StorageManager (data[N], next[N], valid[N])
│   ├── ftq_head_reg (per thread: registered head buffer)
│   ├── _head_seqnum (per thread: seqnum register for bypass forwarding)
│   ├── Head/tail pointers (per thread: log2(N) bits, INVALID sentinel)
│   └── Status registers (per thread: 2-bit enum)
├── Internal state:
│   ├── _entries: list[FTQEntry]     # StorageManager data[N] array
│   ├── _next: list[int]             # StorageManager next[N] array
│   ├── _valid: list[bool]           # StorageManager valid[N] array
│   ├── _head: list[int]             # per-thread head pointer (INVALID if empty)
│   ├── _tail: list[int]             # per-thread tail pointer (INVALID if empty)
│   ├── _count: list[int]            # per-thread entry count
│   ├── _ftq_status: list[int]       # per-thread status enum (INVALID=0, VALID=1, LOCKED=2)
│   ├── _head_reg: list[FTQHeadEntry|None]  # per-thread registered head
│   ├── _head_valid: list[bool]      # per-thread head register valid
│   ├── _head_seqnum: list[int]      # per-thread seqnum for bypass forwarding
│   ├── _sram_read_pending: list[bool]  # per-thread SRAM read bubble flag
│   ├── _pending_insert: dict        # pending insert from bac_to_ftq
│   ├── _pending_pop_tid: int|None   # pending popHead request
│   ├── _pending_squash: set[int]     # pending squash requests
│   ├── _pending_lock: set[int]      # pending lock requests
│   └── _pending_invalidate: set[int] # pending invalidate requests
└── @update_once: interface method dispatch (readHead, isFull, isEmpty, isReady, isLocked,
                   size, is_empty, iter_backward)
    @update_ff: state updates (insert, popHead, squash, invalidate,
                lock, unlock, resetState, pointer management,
                head register update, seqnum forwarding)
```

> **Design deviation notes:**
> - **Linked-list StorageManager vs. per-thread banking:** The CL model uses a single shared StorageManager with per-thread `head`/`tail`/`count` pointers. The `tid` field is omitted from entries (per-thread pointers segregate entries). Production RTL should use per-thread StorageManager instances (Section 7.1).
> - **Synchronous `iter_backward()`:** Replaces the multi-cycle `iterStart`/`iterNext`/`iterDone` protocol with a synchronous iterator-based method that returns a list of entries within a single `@update_once` call. This matches gem5's functional simulation semantics where debug backward iteration processes all entries in one cycle. Note: the production `squashBpuHistories()` path uses forward iteration to find `oldest_anchor` plus bulk `squash_to()`, not `iter_backward()`. The necessary iteration state (entry positions) is stored as registers to enable this implementation.
> - **No shadow register (`ftq_next_reg`):** Option B speculative prefetch is not implemented. The 1-cycle SRAM read bubble after `popHead()` is accepted.
> - **No clock gating (`gate_clock`):** Power optimization not needed for CL simulation.
> - **Seqnum bypass register (`_head_seqnum`):** Stores the forwarded seqnum for the head entry. Updated on insert into empty queue (forwarded from `bac_to_ftq`) and after successful `popHead()` (forwarded from next entry's seqnum, if available).

### 9.7 Key CL Modeling Rules

1. **Interface methods** (`readHead`, `isFull`, `isEmpty`, `isReady`, `isLocked`, `size`, `is_empty`, `iter_backward`, `iter_forward`) use `@update_once` (combinational reads)
2. **State updates** (`insert`, `popHead`, `squash`, `invalidate`, `lock`, `unlock`, `resetState`) use `@update_ff` (sequential state changes)
3. **Python objects** (per-thread state lists, SRAM as list of FTQEntry) use `=` assignment in `@update_ff`
4. **Bits signals** (head/tail pointers, status) use `mk_bits(n)` for parameterized widths
5. **Linked-list StorageManager**: Single `StorageManager` with `data[N]`, `next[N]`, `valid[N]` shared across all threads. Per-thread `head[tid]`/`tail[tid]`/`count[tid]` pointers segregate entries by thread. No `tid` field needed in entries. Alternative: per-thread StorageManager instances (Section 7.1)
6. **Linked-list pointers**: `_head[tid]` and `_tail[tid]` use `INVALID` sentinel (not modulo wrapping). `_next[i]` links entries in program order. `_valid[i]` indicates allocated entries.
7. **Synchronous iter_backward()**: Replaces multi-cycle `iterStart`/`iterNext`/`iterDone` protocol. Returns a list of entries from tail to head in a single `@update_once` call. The caller drives iteration and performs its own state mutations. Matches gem5's functional simulation semantics. **Deprecated for production squash path** — use `iter_forward()` instead.
8. **Synchronous iter_forward()**: Returns a list of entries from head to tail in a single `@update_once` call. Used by `squashBpuHistories()` under the new scheme to find `oldest_anchor` (first entry with `bpu_history_valid=True`). The caller then invokes `squash_to(tid, oldest_anchor)` for bulk clearing.
9. **Seqnum bypass**: `ft_seqnum` forwarded from `bac_to_ftq` pipeline register directly to `ftq_to_fetch` output via `_head_seqnum[tid]` register. Not stored in SRAM. During `iter_backward()` iteration, `ft_seqnum` is not available in the iteration entry
10. **bpu_history_valid implicit**: Hardcoded to `True` at insertion. Not carried on `bac_to_ftq` interface. Cleared to `False` by `ftq->squash()` / `StorageManager.reset(tid)` (background FSM frees entries). Note: `squash_to()` is called by `squashBpuHistories()` for BPU SRAM restoration only; FTQ entry cleanup is performed separately by the caller.
11. **Squash optimization**: Without probe points, `squash()` uses `StorageManager.reset(tid)` — single-cycle head/tail/count reset with `INVALID` sentinels. Background FSM frees entries over multiple cycles.
12. **popHead Case 2 priority**: LOCKED status is checked before `bpu_history_valid` in `popHead()`. Since `bpu_history_valid` is always `True` at insertion, checking it first would make Case 2 (LOCKED) unreachable. Case 2 takes priority per spec Section 2.3.2
13. **unlock() is no-op**: Per spec Section 2.6.2, lock resolves through `popHead()` failure → `Invalid` → BAC `squash()` → `Valid` path. `unlock()` exists as placeholder for interface compatibility

---

## 10. Statistics

The following performance counters are maintained (per-thread where applicable):

| Stat | Type | gem5 Location | Description |
|------|------|---------------|-------------|
| `inserts` | Scalar | [ftq.cc:279](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L279) | Total number of FTQ insertions |
| `removals` | Scalar | [ftq.cc:281](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L281) | Total number of FTQ removals (does not include squashes) |
| `squashes` | Scalar | [ftq.cc:283](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L283) | Number of times the FTQ was squashed |
| `locks` | Scalar | [ftq.cc:285](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L285) | Number of times the FTQ was locked. **⚠️ C++ bug:** In gem5 C++, `stats.locks` is declared at [ftq.hh:347](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L347) but never incremented — the `lock()` method at [ftq.cc:158-161](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L158-L161) does not update `stats.locks`. This is not merely dead code; the stat was clearly intended to track lock frequency (its description reads "The number of times the FTQ got locked"), but the `lock()` implementation omits the increment. A hardware implementation should implement the counter correctly (increment on each `lock(tid)` call) — lock frequency is a useful performance metric for diagnosing branch type mismatch issues and complex instruction detection. |
| `occupancy` | Distribution | [ftq.cc:287-294](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L287-L294) | PDF distribution of FTQ occupancy (bucket size: 4, range: 0 to FTQSize) |

---

## 11. Review Issue Resolutions

This section documents the review issues raised against the FTQ block spec,
whether each was validated against the C++ O3 source code, and what changes
were made.

### 11.1 FTQ-S1: `actuallyTaken` write-back creates hidden third SRAM write port

**Status:** Validated. **Change made.**

**Review claim:** When a branch resolves, the FTQ must update the
`actuallyTaken` field via CAM search, creating a hidden third SRAM write port.
Recommend separate CAM structure or deferring write to head position.

**Validation against C++ code:** In gem5 C++, `actuallyTaken` is a field of
`PredictorHistory` ([bpred_unit.hh:331](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L331)),
stored in the BPU's `predHist` queue. It is **never written back to the FTQ
entry**. The `FetchTarget` struct has no `actuallyTaken` field. The FTQ entry's
`taken` field holds the **predicted** direction and is never updated after
insertion. The C++ code confirms that storing `actuallyTaken` in the BPU's
metadata (not the FTQ) is the correct approach.

**Change:** Updated Section 7.1 (SRAM port requirements) to replace the
"2-write-port SRAM or time-multiplexed" recommendation with the C++-aligned
approach: store `actuallyTaken` in the BPU's metadata SRAM, not in the FTQ
entry. Added a fallback recommendation for designs that require `actuallyTaken`
in the FTQ: use a separate small SRAM indexed by FTQ entry position (avoiding
CAM search and additional write port on the main SRAM). The main FTQ SRAM
retains its 1-write-port + 1-read-port minimum configuration.

### 11.2 FTQ-S2: Head entry must be register-backed for timing

**Status:** Validated. **Change made.**

**Review claim:** Pure SRAM read has 1-cycle latency. Recommend registered
head buffer for combinational access to Fetch.

**Validation against C++ code:** In gem5, `readHead()` returns
`ftq[tid].front()` — a direct pointer to the list front element
([ftq.cc:224-235](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L224-L235)).
This provides zero-latency (combinational) access. In hardware, the linked-list
StorageManager requires a read cycle to access the head entry via
`data[head[tid]]`, adding 1-cycle latency. The C++ code confirms that
combinational head access is the intended behavior, and a registered head
buffer is needed to replicate this in hardware.

**Change:** Added `ftq_head_reg[tid]` to the per-thread state table in
Section 2.7, describing it as a registered copy of the head entry that
provides combinational output on the `ftq_to_fetch` interface. Updated
Critical Path 1 in Section 4.5 to explicitly reference the head buffer
mechanism and explain why it is needed (SRAM read latency vs. combinational
access requirement).

### 11.3 FTQ-M1: FTSeqNum wrap-around recommends ≥48 bits but no default value

**Status:** Validated. **Change made.**

**Review claim:** The spec recommends `FTSeqNumWidth ≥ 48` bits but does not
specify a default parameter value.

**Validation against C++ code:** In gem5, `FTSeqNum` is `InstSeqNum` which is
`uint64_t` (64 bits) at [ftq.hh:67](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L67).
The spec's wrap-around analysis shows 48 bits is sufficient (2.8 years at 1 GHz).

**Change:** Updated Section 6 (Design Parameters) to specify the default
`FTSeqNumWidth` as 48 bits, with a note that gem5 uses 64 bits and 48 bits
is sufficient for hardware. Changed the "Default / Typical Value" column from
"48-64 bits" to "48 (default; ...)".

### 11.4 FTQ-M2: `ftq_entries[MaxWidth]` vs `ftq_head_entry` cross-reference

**Status:** Validated. **Change made.**

**Review claim:** The top-level spec's `ftq_entries[MaxWidth]` logical array
is described differently from the FTQ spec's single-entry `ftq_head_entry`
struct. Cross-reference needed.

**Validation against C++ code:** The C++ code confirms Fetch consumes FTQ
entries one at a time via `readHead()` / `popHead()`. The top-level spec's
`ftq_entries[MaxWidth]` is a logical abstraction; the FTQ block spec's
`ftq_head_entry` is the correct hardware mapping. The top-level spec already
notes this mapping in Section 3.1.2.

**Change:** Added explicit cross-reference in Section 3.2 (ftq_to_fetch
interface) pointing to Section 7.7 for the full reconciliation rationale, and
noting that the top-level spec has been updated to reflect the mapping.

### 11.5 FTQ-M3: `bpuHistory` terminology disambiguation duplicated between FTQ and BAC specs

**Status:** Validated. **Change made.**

**Review claim:** The `bpuHistory` terminology disambiguation is partially
duplicated between the FTQ spec and the BAC spec. Consider consolidating.

**Validation against C++ code:** Both specs define terminology for the same
C++ concepts (`PredictorHistory*`, `bpuHistory != nullptr`). The BAC spec
(Section 1.4) has a more comprehensive terminology table.

**Change:** Updated the "Terminology standardization" note in Section 2.1 to
reference the BAC block spec (Section 1.4) as the authoritative source for
BPU history terminology definitions. The FTQ spec now states that its
terminology is aligned with the BAC spec rather than independently defining
the same concepts.

### 11.6 Kimi: `popHead()` failure case leaves stale FT at head

**Status:** Validated. **Change made.**

**Review claim:** When `popHead()` fails because `bpuHistory` is not null,
the stale FT remains at the head. Consider hardware optimization.

**Validation against C++ code:** In gem5, `popHead()` at
[ftq.cc:237-246](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L237-L246) sets
`ftqStatus[tid] = Invalid` and returns `false` without removing the entry.
The stale entry is later cleared by the squash path. This is correct behavior
— the BPU must process the history before the entry can be removed.

**Change:** Added a "HW optimization" note to Failure Case 1 in Section 2.3.2,
describing how this failure case can be made structurally impossible in
hardware by ensuring the BPU always detaches history from the head entry
before Fetch attempts `popHead()`. The failure path should still be
implemented as a safety mechanism, but the common-case path avoids the
recovery latency.

### 11.7 Kimi: `unique_ptr<PCStateBase>` needs fixed-width encoding for hardware

**Status:** Validated. **Change made.**

**Review claim:** The FTQ entry structure uses `unique_ptr<PCStateBase>` which
needs fixed-width encoding for hardware implementation.

**Validation against C++ code:** The `FetchTarget` class uses
`unique_ptr<PCStateBase>` for `startPC`, `endPC`, and `predPC`
([ftq.hh:90-97](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L90-L97)). These are
polymorphic types that cannot be directly stored in fixed-width SRAM. The spec
already listed "PCStateWidth" as the HW width but did not explain the encoding.

**Change:** Added a "Fixed-width encoding for PCStateBase fields" note in
Section 2.1 after the entry structure table, explaining the encoding strategy
for hardware (fixed-width `PCStateWidth`-bit values per Section 5.5 of the
parent spec), handling of the `nullptr` state for `end_pc` (dedicated valid
bit or `MaxAddr` sentinel), and ISA-specific considerations.

### 11.8 FTQ-M4: `Full` status enum value is dead code

**Status:** Validated. **Change made.**

**Review claim:** The `Full` enum value at [ftq.hh:243](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L243)
is declared but never assigned. Verify by searching for all uses of `Full` in
ftq.cc and ftq.hh in the context of FTQ status.

**Validation against C++ code:** Comprehensive search confirms `Full` is dead
code:

- **All `ftqStatus` assignments** in [ftq.cc](file:///home/cp/gem5/src/cpu/o3/ftq.cc)
  use only three values: `Valid` (lines 100, 206), `Invalid` (lines 147, 244,
  257), and `Locked` (line 160). No assignment sets `ftqStatus[tid] = Full`.
- **All `ftqStatus` comparisons** check only `!= Invalid` (line 154), `== Locked`
  (line 166), and `== Invalid` (line 227). No comparison against `Full` exists.
- **`isFull()`** at [ftq.cc:131-134](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L131-L134)
  uses `ftq[tid].size() >= numEntries` — a counter comparison, not a status
  enum check.
- **Grep for `Full`** across all O3 source files returns only the enum
  declaration at [ftq.hh:243](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L243) and
  an unrelated IEW debug message.

**Change:** Added `Full` as an explicit row in the state descriptions table
(Section 5.3) with a "⚠️ DEAD CODE" flag, entry/exit conditions of "N/A
(never entered)", and a note to omit from HW status enum. Updated the HW note
below the table with validation details citing specific line numbers for all
`ftqStatus` assignments.

### 11.9 FTQ-M5: Concurrent `ftq_invalidate` and `ftq_squash` arbitration undefined

**Status:** Validated. **Change made.**

**Review claim:** When Fetch calls `invalidate()` and BAC calls `squash()` in
the same cycle, no arbitration rule is defined. In C++ these are sequential
function calls, but hardware needs explicit priority.

**Validation against C++ code:** In gem5, `invalidate()` and `squash()` are
called by different pipeline stages in their respective `tick()` functions:

- `invalidate()` is called by Fetch in `bacResteer()` at
  [fetch.cc:769](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L769).
- `squash()` is called by BAC in `checkAndUpdateBPUSignals()` at
  [bac.cc:301](file:///home/cp/gem5/src/cpu/o3/bac.cc#L301),
  [bac.cc:344](file:///home/cp/gem5/src/cpu/o3/bac.cc#L344),
  [bac.cc:368](file:///home/cp/gem5/src/cpu/o3/bac.cc#L368), and in
  `checkSignalsAndUpdate()` at
  [bac.cc:389](file:///home/cp/gem5/src/cpu/o3/bac.cc#L389).

The O3 CPU evaluates stages sequentially within a cycle, so there is no true
concurrency in C++. If BAC's `tick()` runs after Fetch's `tick()`, BAC's
`squash()` overwrites Fetch's `invalidate()` — the FTQ ends in `Valid` state.
This is the correct outcome because squash is a stronger operation.

The concurrent scenario can arise in hardware when: a Commit or Decode squash
signal arrives at BAC in the same cycle that Fetch detects a `popHead()`
failure or PC out-of-range condition. Both `ftq_invalidate[tid]` and
`ftq_squash[tid]` would be asserted simultaneously.

**Change:** Added Section 4.2.1 (Concurrent Control Signal Arbitration) with
the arbitration rule: `ftq_squash` > `ftq_lock` > `ftq_invalidate`. Squash
takes priority because it is a correctness operation that fully clears entries
and restores Valid state, subsuming invalidate's effect. Includes pseudocode
implementation and validation against C++ code confirming the rule matches
gem5's sequential execution semantics.

### 11.10 FTQ-L1: SRAM read latency for `ftq_head_reg` update after `popHead()`

**Status:** Validated. **Change made.**

**Review claim:** After `popHead()`, the `ftq_head_reg` update requires an
SRAM read of the new head entry. Check C++ code for how the head register is
updated after popHead().

**Validation against C++ code:** In gem5, `popHead()` calls
`ftq[tid].pop_front()` at [ftq.cc:262](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L262).
After this, the new head is `ftq[tid].front()` which is immediately accessible
— a linked list `front()` operation is O(1) with zero latency. The C++ code
provides no read latency; the pointer to the next element is already available.

In hardware with the linked-list StorageManager, advancing the head pointer
(`head[tid] = next[old]` via `StorageManager.release_head(tid)`) does not make
the new head entry's data immediately available. A synchronous SRAM read at
`data[head[tid]]` takes 1 cycle, introducing a bubble where the new head
entry is not yet in `ftq_head_reg[tid]`.

**Change:** Updated the `ftq_head_reg[tid]` description in Section 2.7
(Per-Thread State) to explicitly document the 1-cycle SRAM read latency after
`popHead()`, with a cycle-by-cycle table showing the bubble. Added notes on:
(a) the 1-cycle bubble with synchronous SRAM, (b) the alternative of
asynchronous (combinational-read) SRAM that eliminates the bubble, (c) the
`insert()` into empty queue case where data forwarding from `bac_to_ftq`
avoids the SRAM read. Updated Critical Path 1 in Section 4.5 to reference
the SRAM read latency and the bubble.

### 11.11 GLM-S1: Missing signal `ftq_redirect_valid`

**Status:** Invalid. **No change made.**

**Review claim:** The top-level spec defines `ftq_redirect` signals but the
block spec doesn't document the valid/ready handshake.

**Validation against C++ code and top-level spec:** Comprehensive search of
both the C++ source and the top-level architecture spec confirms that no
`ftq_redirect` signal exists. The top-level spec's `redirect_valid` signal
(Section 3.1.7) is a **logical IEW→BAC redirect indicator** — it describes the
semantics of the IEW→Commit→BAC redirect path, not an FTQ interface signal.
The FTQ does not participate in the redirect handshake directly; BAC mediates
all redirect-to-FTQ interactions via `squashBpuHistories()` → `ftq->squash()`.
The FTQ block spec already documents all FTQ-relevant redirect recovery paths
in Section 4.3 (Recovery Timing). No `ftq_redirect_valid` signal is needed.

### 11.12 GLM-S2: `ftq_entry_valid` timing not specified (combinational vs. registered)

**Status:** Partially valid. **Change made.**

**Review claim:** The FTQ→Decode interface's `ftq_entry_valid` timing is not
specified as combinational vs. registered.

**Validation against C++ code:** The FTQ does not interface with Decode. The
reviewer likely refers to the `ftq_head_valid` signal on the FTQ→Fetch
interface, or the `ftq_entry_valid` signal on the BAC→FTQ interface. Both
already had timing specified (Combinational and Registered respectively), but
the transition behavior of `ftq_head_valid` was not explicit in the interface
table — it was documented only in Section 2.7 (SRAM read latency) and
Section 4.5 (Critical Paths).

**Change:** Added explicit transition timing for `ftq_head_valid` in the
Section 3.2 interface table, documenting when the signal is deasserted
(popHead, invalidate, squash) and re-asserted (SRAM read complete, insert
into empty queue, squash recovery). This makes the timing information
accessible directly from the interface specification without cross-referencing
other sections.

### 11.13 GLM-S3: Squash vs. redirect semantics overlap

**Status:** Validated. **Change made.**

**Review claim:** The relationship between `ftq_squash` and `ftq_redirect` is
not clearly distinguished.

**Validation against C++ code:** In gem5, there is no `ftq_redirect` concept.
The C++ code has: (1) `FTQ::squash()` which clears all entries and restores
Valid, (2) `FTQ::invalidate()` which blocks consumption without clearing, and
(3) Fetch's `bacResteer()` which writes a squash signal to the backward bus
and calls `invalidate()`. The term "redirect" is a pipeline-level concept
(IEW→Commit→BAC path) that triggers FTQ squash indirectly through BAC. The
spec already documented the FTQ-level operations but did not clearly map the
pipeline-level "redirect" concept to the FTQ-level operations.

**Change:** Added a "Squash vs. redirect terminology" note in Section 2.4
after the existing terminology note, with a comparison table distinguishing
redirect (pipeline-wide, indirect effect on FTQ), FTQ-squash (FTQ-only,
direct effect), and FTQ-invalidate (FTQ-only, immediate block). Noted that
the top-level spec's `redirect_valid` does not directly connect to the FTQ.

### 11.14 GLM-L1: FTQ entry size calculation needs concrete numerical example

**Status:** Validated. **Change made.**

**Review claim:** The FTQ entry field layout and bit-width calculations are
verified but could benefit from a concrete numerical example.

**Validation against C++ code:** The `FetchTarget` class fields are at
[ftq.hh:88-114](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L88-L114). The HW
widths in Section 2.1 are derived from these fields with the fixed-width
encoding strategy. A concrete example helps hardware implementers estimate
SRAM area.

**Change:** Added a concrete numerical example table after the FTQ entry
structure in Section 2.1, computing total entry size for RV64 (PCStateWidth=64)
with FTQSize=8 and BasicBlockIdxWidth=8: ~254 bits/entry, ~254 bytes total for 8
entries. Also provided an x86 estimate (PCStateWidth≈96): ~348 bytes.

### 11.15 GLM-L2: Redundancy between Section 2.1 (entry format) and Section 3 (interface signals)

**Status:** Validated. **Change made.**

**Review claim:** Section 2.1 (FTQ entry structure) and Section 3.1
(`bac_to_ftq` interface) contain redundant field descriptions.

**Validation against C++ code:** Both sections describe the same `FetchTarget`
fields from different perspectives (data structure vs. interface signals). The
redundancy is partially intentional for readability but creates a maintenance
burden — changes to field descriptions must be synchronized.

**Change:** Reduced redundancy in Section 3.1 by replacing detailed field
descriptions with cross-references to Section 2.1 (e.g., "See `start_pc` in
Section 2.1"). Retained only interface-specific information (timing, direction,
valid-signal behavior). Removed the redundant Timing column from the
`bac_to_ftq` table since all signals share the same timing (Registered),
documented once in the section header.

### 11.16 GLM-L3: Missing parameter `FTQCommitSquashWidth`

**Status:** Invalid. **No change made.**

**Review claim:** The spec is missing the `FTQCommitSquashWidth` parameter.

**Validation against C++ code:** No such parameter exists in the FTQ. The
gem5 O3 CPU has a `squashWidth` parameter on the **ROB**
([rob.hh:295](file:///home/cp/gem5/src/cpu/o3/rob.hh#L295),
[BaseO3CPU.py:128](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L128)),
which controls how many ROB entries are squashed per cycle. The FTQ's
`squash()` clears all entries in a single cycle (pointer reset, see Section 2.4
HW optimization) — there is no per-entry squash width. The `squashWidth`
parameter is irrelevant to the FTQ and belongs in the ROB block spec.

### 11.17 Kimi: Signal timing descriptions could be more explicit for the Fetch interface

**Status:** Partially valid. **Change made.**

**Review claim:** Signal timing descriptions for the Decode (likely Fetch)
interface could be more explicit.

**Validation against C++ code:** The FTQ→Fetch interface timing is documented
as Combinational with a detailed rationale note. However, the transition
behavior of `ftq_head_valid` (when it goes high/low) was not in the interface
table — it was in Section 2.7 and Section 4.5.

**Change:** Same as 10.12 — added explicit transition timing for
`ftq_head_valid` in the Section 3.2 interface table.

### 11.18 Kimi: Squash vs. redirect semantics overlap

**Status:** Validated. **Change made.**

**Review claim:** The overlap between squash and redirect semantics could be
clarified.

**Change:** Same as 10.13 — added "Squash vs. redirect terminology" note in
Section 2.4.

### 11.19 Kimi: Missing discussion of FTQ fullness back-pressure on Fetch/BPredUnit

**Status:** Validated. **Change made.**

**Review claim:** The spec does not discuss how FTQ fullness affects Fetch and
the branch predictor (BPredUnit).

**Validation against C++ code:** In gem5, `ftq_full` back-pressures BAC only
— BAC enters `FTQFull` state at [bac.cc:439-443](file:///home/cp/gem5/src/cpu/o3/bac.cc#L439-L443)
and [bac.cc:751-753](file:///home/cp/gem5/src/cpu/o3/bac.cc#L751-L753).
Fetch does not check FTQ fullness; it stalls on `ftq_empty` or Invalid status.
The BPredUnit is accessed by BAC, not directly by the FTQ. The spec documented
`ftq_full` in Section 3.6 and Section 2.2 but did not describe the full
back-pressure chain or its impact on Fetch.

**Change:** Added an "FTQ fullness back-pressure chain" note in Section 1.1
(after responsibility 7), describing the 5-step propagation: FTQ full → BAC
FTQFull → BAC stops prediction → Fetch drains FTQ → FTQ not full → BAC
resumes. Explicitly noted that FTQ fullness does NOT directly stall Fetch —
the back-pressure is entirely on the producer side (BAC).

### 11.20 DS: Cross-reference to BAC block spec for branch resolution

**Status:** Validated. **Change made.**

**Review claim:** The spec should cross-reference the BAC block spec for branch
resolution details.

**Validation against C++ code:** The FTQ's squash is always triggered by BAC
after BAC processes a misprediction signal. The BAC block spec contains the
authoritative branch resolution flow. The FTQ spec already had a terminology
cross-reference but not a functional cross-reference for the squash trigger.

**Change:** Added a cross-reference to the BAC block spec in the Squash
responsibility description (Section 1.1, item 4), noting that BAC detects
mispredictions and orchestrates the `squashBpuHistories()` → `ftq->squash()`
recovery sequence.

### 11.21 MM: `forAllForward` dead-code note should include verification reference

**Status:** Validated. **Change made.**

**Review claim:** The `forAllForward` dead-code note should include a
verification reference (e.g., grep result) to strengthen the claim that it
has no callers.

**Validation against C++ code:** `grep -rn 'forAllForward' src/cpu/o3/`
returns only the declaration at [ftq.hh:301](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L301)
and the definition at [ftq.cc:170](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L170) —
zero call sites. The dead-code claim is confirmed.

**Change:** Added a "Verification" note to the `forAllForward` entry in
Section 2.10, documenting the grep command and result (zero call sites).

### 11.22 MM: `pop_head_resp_fail_reason` should be mandatory, not recommended

**Status:** Validated. **Change made.**

**Review claim:** The `pop_head_resp_fail_reason` signal is marked as
"recommended" but should be mandatory. Fetch needs to know the failure
reason explicitly rather than inferring it from post-pop FTQ state.

**Validation against C++ code:** In gem5, `popHead()` at
[ftq.cc:237-265](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L237-L265) returns
only a `bool` — Fetch does not receive an explicit failure reason. The two
failure cases have different effects on FTQ state: Case 1 (bpuHistory not
null) leaves the entry at the head, while Case 2 (Locked) removes it. In
gem5, Fetch handles both cases identically (sets `mispredict = true`, calls
`bacResteer()`), so the distinction is not functionally required in the
current C++ code. However, in hardware, the two cases produce different
FTQ states after the failed pop, and Fetch's control logic benefits from
explicit knowledge of which case occurred rather than inferring it from
post-pop state (which creates a combinational dependency on FTQ's internal
state update). The 2-bit encoding is negligible area cost.

**Change:** Changed the `pop_head_resp_fail_reason` HW Design Note in
Section 3.4 from "recommended" to "mandatory", with justification that
the two failure cases have different FTQ state effects and explicit
encoding avoids fragile post-pop state inference.

### 11.23 MM: `bpu_history_valid` flag interaction with `popHead` Failure Case 1 timing should be explicit

**Status:** Validated. **Change made.**

**Review claim:** The spec says `bpu_history_valid` is cleared by
`squashBpuHistories()`, but doesn't explicitly state that BAC's
`squashBpuHistories()` is called before the next `popHead()` attempt.

**Validation against C++ code:** After `popHead()` fails (Case 1), the FTQ
transitions to `Invalid` state ([ftq.cc:244](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L244)).
While `Invalid`, `readHead()` returns `nullptr` ([ftq.cc:227-228](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L227-L228))
and Fetch cannot call `popHead()` (precondition: queue non-empty). BAC must
complete `squashBpuHistories()` → `ftq->squash(tid)` before the FTQ returns
to `Valid` state. This guarantees `squashBpuHistories()` always runs before
the next `popHead()` attempt. The timing guarantee is implicit in the state
machine (Invalid blocks consumption) but was not stated explicitly.

**Change:** Added a "Timing guarantee" note to Failure Case 1 in Section
2.3.2, explicitly stating that `squashBpuHistories()` always runs before
the next `popHead()` attempt because the FTQ is `Invalid` (blocking
consumption) until BAC completes the full recovery sequence.

### 11.24 MM: Speculative prefetch should include concrete read-port requirement

**Status:** Validated. **Change made.**

**Review claim:** The speculative prefetch mention in Section 2.7 says "at
the cost of a second read port or a small shadow register" but doesn't
provide concrete read-port requirements or implementation options.

**Validation against C++ code:** In gem5, `readHead()` returns
`ftq[tid].front()` — a direct pointer with zero latency. No prefetch is
needed. In hardware with synchronous SRAM, the 1-cycle read latency after
`popHead()` creates a bubble. Speculative prefetch of the next entry can
eliminate this bubble, but the implementation requires specific SRAM port
configurations that were not documented.

**Change:** Added a "Speculative prefetch — concrete read-port requirements"
table in Section 2.7 with three options: (A) second read port (1W+2R SRAM),
(B) shadow register with idle-cycle prefetch (1W+1R SRAM + register), (C)
time-multiplexed read (1W+1R shared). Includes a recommendation for Option B
as the best area/performance trade-off.

### 11.25 MM: 1-cycle bubble after `popHead()` impact on Fetch throughput should be quantified

**Status:** Validated. **Change made.**

**Review claim:** The 1-cycle bubble after `popHead()` is well-documented,
but the impact on Fetch throughput (effective throughput reduction for
back-to-back pops) should be quantified.

**Validation against C++ code:** In gem5, there is no bubble —
`ftq[tid].front()` after `pop_front()` provides immediate access to the
new head. The bubble is a hardware-specific concern arising from synchronous
SRAM read latency. The throughput impact depends on the average number of
cycles Fetch spends consuming each fetch target, which varies by workload.

**Change:** Added a "Throughput impact of the 1-cycle `popHead()` bubble"
table in Section 2.7, quantifying effective throughput for different FT
sizes: single-instruction FTs (50% utilization), 2-instruction FTs (67%),
4-instruction FTs (80%), 8-instruction FTs (89%). Noted that the bubble is
most impactful for short basic blocks.

### 11.26 MM: `pcOffset`/`blkOffset` cross-reference with Fetch spec should be explicit

**Status:** Validated. **Change made.**

**Review claim:** The FTQ spec's `pcOffset`/`blkOffset` terminology is
duplicated with the Fetch spec's own definitions. A cross-reference should
be made explicit.

**Validation against C++ code:** The Fetch stage uses `pcOffset` (byte
offset from `start_pc` to current fetch address, at
[fetch.cc:1092](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1092)) and
`blkOffset` (index within I-cache fetch buffer, at
[fetch.cc:1188](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1188)) to
navigate within a fetch target's PC range. The FTQ's `inRange()` and
`hasExceeded()` methods correspond to Fetch's boundary checks against these
offsets. The FTQ spec documented its boundary semantics independently but
did not cross-reference the Fetch spec's terminology.

**Change:** Added a "Cross-reference with Fetch spec terminology" note in
Section 2.1 after the boundary semantics discussion, mapping FTQ's
`inRange()`/`hasExceeded()` to Fetch's `pcOffset`/`blkOffset` checks, with
C++ source line references. Noted that the Fetch block spec provides the
authoritative definitions.

### 11.27 DS: Head buffer update on enqueue-to-empty-FTQ

**Status:** Already addressed. **No change needed.**

**Review claim:** The spec should document how `ftq_head_reg` is updated
when BAC inserts into an empty queue.

**Validation:** Section 2.7 already contains an explicit "`insert()` into
empty queue — no SRAM read needed" note documenting data forwarding from
`bac_to_ftq` to `ftq_head_reg` without an additional SRAM read cycle.

### 11.28 DS: SRAM port conflict during concurrent enqueue+dequeue with single-entry FTQ

**Status:** Already addressed. **No change needed.**

**Review claim:** Concurrent enqueue+dequeue with a single-entry FTQ may
cause SRAM port conflicts.

**Validation:** Section 4.4 already contains a detailed "Corner case —
single-entry FTQ with concurrent enqueue and dequeue" subsection with
count update logic and implementation notes.

### 11.29 DS: FTQSize sizing guidance

**Status:** Already addressed. **No change needed.**

**Review claim:** The spec should provide FTQSize sizing guidance.

**Validation:** Section 6 (Design Parameters) already contains a detailed
"FTQSize practical range" note with sizing guidance for 4, 8, 16, and >16
entries, including BPU-squash impact and a reference to the BAC spec's
sizing formula.

### 11.30 GLM: Top-level spec vs. block spec FTQ interface discrepancy

**Status:** Already addressed. **No change needed.**

**Review claim:** The top-level spec defines `ftq_entries[MaxWidth]` as a
parallel array, while the block spec models a single-entry iterative
interface.

**Validation:** Section 7.7 already provides a detailed reconciliation
rationale. The top-level spec has been updated to note that
`ftq_entries[MaxWidth]` is a logical array implemented as a single-entry
`ftq_head_entry` struct.

### 11.31 GLM: `actuallyTaken` write-back mechanism not fully specified

**Status:** Already addressed. **No change needed.**

**Review claim:** The mechanism for locating FTQ entry by seqNum for
`actuallyTaken` write-back is not fully specified.

**Validation:** Section 7.1 already contains a detailed
"`actuallyTaken` write-back — no additional FTQ SRAM write port required"
subsection explaining that `actuallyTaken` is stored in the BPU's metadata
SRAM (not the FTQ entry), matching the C++ implementation. A fallback
recommendation for designs requiring it in the FTQ is also provided.

### 11.32 GLM: `bpu_history_valid` missing from `bac_to_ftq` interface

**Status:** Validated. **Change made.**

**Review claim:** Section 2.1 states `bpu_history_valid` is "written by BAC at
enqueue (`bpu_history_valid = 1`)" but Section 3.1 does not carry this signal.
If always 1 at insertion, add an explicit note; if it can be 0, add the signal.

**Validation against C++ code:** In gem5, `bpuHistory` is assigned by BAC before
`insert()` is called — the lifecycle (Section 2.1, step 3) confirms "bpuHistory
attached by BAC after prediction." The `FetchTarget` constructor initializes
`bpuHistory = nullptr` ([ftq.cc:60](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L60)),
but BAC attaches the history before insertion. Therefore, `bpu_history_valid`
is always 1 at insertion time, following the same convention as `ftq_end_pc_valid`.

**Change:** Added a "Note on `bpu_history_valid`" in Section 3.1, following the
same format as the existing `ftq_end_pc_valid` note, stating that the bit is
implicitly 1 at insertion and not carried on the interface.

### 11.33 GLM: Multi-entry dequeue for `maxFTPerCycle > 1` underspecified

**Status:** Validated. **Change made.**

**Review claim:** The spec mentions `maxFTPerCycle` (1–2) but does not describe
the SRAM read pipeline for back-to-back pops within a single cycle.

**Validation against C++ code:** In gem5, `maxFTPerCycle` defaults to 4
([BaseO3CPU.py:238](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L238)), and
multiple `popHead()` calls per cycle are supported because `ftq[tid].front()`
provides zero-latency access after `pop_front()`. In hardware with synchronous
SRAM, each pop incurs a 1-cycle bubble, making `maxFTPerCycle > 1` ineffective
without speculative prefetch.

**Change:** Updated `maxFTPerCycle` default in Section 6 to recommend 1 as the
HW default, with a note that gem5's default is 4 but `maxFTPerCycle > 1`
requires speculative prefetch (Section 2.3.3).

### 11.34 GLM: `forAllBackward` SRAM iteration protocol undefined

**Status:** Validated. **Change made.**

**Review claim:** `squashBpuHistories()` requires backward iteration over FTQ
entries, but the iteration interface is not defined.

**Validation against C++ code:** `forAllBackward` at [ftq.cc:178-183](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L178-L183)
iterates using `std::list::rbegin/rend`. In hardware, this requires a
multi-cycle SRAM read protocol. The C++ code confirms the iteration is used by
`squashBpuHistories()` at [bac.cc:474-480](file:///home/cp/gem5/src/cpu/o3/bac.cc#L474-L480).

**Update under new scheme:** Under the new scheme, the production
`squashBpuHistories()` path uses forward iteration to find `oldest_anchor`
followed by bulk `squash_to()` — it does not use backward iteration. The
backward iteration protocol (Section 3.5.1) is retained for debug/diagnostic
`forAllBackward` only.

**Change:** Added Section 3.5.1 (BPU-Squash Iteration Interface) defining a
4-signal protocol: `ftq_iter_start`, `ftq_iter_entry`, `ftq_iter_next`,
`ftq_iter_done`, with protocol steps, SRAM port arbitration, and latency
information. Updated to clarify this protocol is for debug/diagnostic backward
iteration only; the production `squashBpuHistories()` path uses Section 3.5.1a
(forward iteration to find `oldest_anchor`).

### 11.35 GLM: `ftq_head_reg`/`ftq_head_valid` next-state truth table missing

**Status:** Validated. **Change made.**

**Review claim:** The spec describes individual update cases but does not provide
a unified truth table covering all concurrent events.

**Validation against C++ code:** In gem5, `readHead()` returns a direct pointer
with zero latency — no register management is needed. The truth table is a
hardware-specific concern for the registered head buffer design.

**Change:** Added a comprehensive next-state truth table in Section 2.7 covering
all combinations of squash, popHead success/failure, insert, and invalidate,
with priority rules and key rules summary.

### 11.36 GLM: Clock-gating recommendation has timing ambiguity

**Status:** Validated. **Change made.**

**Review claim:** The spec suggests clock-gating "during the Invalid→squash
interval" but also notes `squashBpuHistories()` reads entries during this
interval. The simpler alternative should be recommended definitively.

**Validation against C++ code:** `squashBpuHistories()` reads FTQ entries
([bac.cc:474-480](file:///home/cp/gem5/src/cpu/o3/bac.cc#L474-L480)) before
`ftq->squash()` clears them. Clock-gating during the Invalid→squash interval
would prevent these reads.

**Change:** Updated Section 2.4 to recommend clock-gating after `squash()`
restores Valid with an empty queue, with control signal derived from
`ftqStatus[tid] == Valid && count[tid] == 0`.

### 11.37 GLM: Per-thread SRAM banking strategy not discussed

**Status:** Validated. **Change made.**

**Review claim:** With MaxThreads=4, the spec does not specify whether each
thread has independent SRAM banks or shares a single SRAM.

**Validation against C++ code:** In gem5, `ftq` is `std::array<std::list<FetchTargetPtr>, MaxThreads>`
([ftq.hh:261](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L261)) — fully independent
per-thread lists. The HW model should follow the same independence.

**Change:** Added per-thread SRAM banking strategy to Section 7.1, recommending
independent SRAM banks per thread for MaxThreads ≤ 4 with FTQSize ≤ 16.

### 11.38 GLM: Recovery latency label ambiguity

**Status:** Validated. **Change made.**

**Review claim:** Section 4.3.2 labels "Total recovery latency: 3 cycles" but
this conflates Invalid→Valid latency (1 cycle) with end-to-end first-new-entry
latency (3 cycles). In hardware, add O(FTQSize) cycles.

**Validation against C++ code:** In gem5, `squashBpuHistories()` completes in 1
cycle (functional simulation). In hardware, it takes O(FTQSize) cycles. The
spec's summary table (Section 4.3.4) correctly separates the two latencies,
but the inline text in Section 4.3.2 could mislead.

**Change:** Updated Section 4.3.2 to bold the "3 + O(FTQSize) cycles" total,
added a concrete example (11 cycles for FTQSize=8), and clarified that the
3-cycle figure measures end-to-end from popHead failure to first new entry.

### 11.39 GLM: `ftq_entry_count` width note references unnamed specs

**Status:** Validated. **Change made.**

**Review claim:** Section 3.2 note about `log2(MaxWidth+1)` discrepancy should
name the specific spec/section or remove the note.

**Validation:** The top-level spec Section 3.1.2 is the source of the potential
width discrepancy (uses MaxWidth-based sizing).

**Change:** Updated the note to specifically reference the top-level spec
(`HW_Friendly_O3_Architecture_Spec.md`, Section 3.1.2) instead of the vague
"other block specs."

### 11.40 GLM: `ftq_seqnum` not consumed by FTQ-internal logic

**Status:** Validated. **Change made.**

**Review claim:** The FTQ never uses `ft_seqnum` for any operation. This should
be noted explicitly to avoid implementer confusion.

**Validation against C++ code:** Comprehensive search of [ftq.cc](file:///home/cp/gem5/src/cpu/o3/ftq.cc)
confirms `ftSeqNum` is only read by `toString()` (debug), `ftNum()` (accessor),
and `popHead()` DPRINTF (debug). No FTQ-internal logic compares, indexes, or
branches on `ftSeqNum`.

**Change:** Added a "Note on `ftq_seqnum` — pass-through only" in Section 2.1,
stating that the FTQ never uses it for internal logic and implementers should
not add seqnum-based lookup.

### 11.41 Kimi: `fetchTargetWidth` default does not match gem5

**Status:** Validated. **Change made.**

**Review claim:** The spec's design parameters table says `fetchTargetWidth`
default is 64, but `BaseO3CPU.py:233-234` sets it to 32.

**Validation against C++ code:** `BaseO3CPU.py:233-234` confirms the default is
32 bytes. The spec's value of 64 was incorrect.

**Change:** Corrected `fetchTargetWidth` default from 64 to 32 in Section 6,
with updated line reference to `BaseO3CPU.py:233-234`.

### 11.42 Kimi: `ftq_head_ready` and `ftq_empty` signals partially redundant

**Status:** Validated. **Change made.**

**Review claim:** `ftq_head_ready` and `ftq_empty` are partially redundant for
Fetch's stall logic. The spec does not clarify when Fetch should check which.

**Validation against C++ code:** In gem5, Fetch checks `isHeadReady()` (equivalent
to `ftq_head_ready`) as the primary gate. `isEmpty()` is used by BAC for
back-pressure, not by Fetch for consumption gating.

**Change:** Updated Section 3.2 to mark `ftq_head_ready` as the "Primary gating
signal" and `ftq_empty` as a "Secondary diagnostic signal," with a note that
Fetch should not consume based on `ftq_empty` alone.

### 11.43 Kimi: `FTQStats::locks` counter never incremented

**Status:** Validated. **Change made.**

**Review claim:** `FTQStats::locks` is declared in `ftq.hh:347` but never
incremented in `ftq.cc`. The `lock()` method does not update `stats.locks`.

**Validation against C++ code:** Grep confirms `stats.locks` is never referenced
in [ftq.cc](file:///home/cp/gem5/src/cpu/o3/ftq.cc). The `lock()` method at
[ftq.cc:158-161](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L158-L161) sets
`ftqStatus = Locked` but does not increment the counter. This is dead code in
the stats group.

**Change:** Updated Section 10 to document that `stats.locks` is declared but
never incremented in gem5 C++, and recommend that a HW implementation either
implement the counter correctly or omit it.

### 11.44 Kimi: `ftq_head_reg` update on `insert()` into empty queue timing ambiguity

**Status:** Validated. **Change made.**

**Review claim:** The spec says data forwarding from `bac_to_ftq` occurs "in the
same cycle," but `bac_to_ftq` is a registered interface — the data is one cycle
stale relative to BAC's production.

**Validation against C++ code:** In gem5, BAC calls `ftq->insert()` directly in
the same cycle (no pipeline register). In the HW model, `bac_to_ftq` is
registered, so the data arrives one cycle after BAC produces it.

**Change:** Updated the "insert() into empty queue" note in Section 2.7 to
clarify that forwarding occurs in cycle N+1 (the cycle FTQ reads `bac_to_ftq`),
not cycle N (when BAC produced the data).

### 11.45 Kimi: Recovery latency text could mislead about HW penalty

**Status:** Validated. **Change made.**

**Review claim:** Section 4.3.2 claims "Total recovery latency: 3 cycles" but
this assumes `squashBpuHistories()` completes in 1 cycle. In hardware, the
O(FTQSize) iteration makes it 3 + O(FTQSize) cycles.

**Validation:** Same as 10.38.

**Change:** Same as 10.38 — updated Section 4.3.2 with explicit HW penalty.

### 11.46 MM: `forAllBackward` race with `popHead` not addressed

**Status:** Validated. **Change made.**

**Review claim:** The spec assumes BAC's `squashBpuHistories()` runs in BAC's
cycle with no concurrent `popHead` from Fetch. A pipelined HW implementation
may need explicit arbitration.

**Validation against C++ code:** In gem5, stages execute sequentially, so no
concurrent access occurs. In hardware, per-thread independence prevents same-thread
conflicts (FTQ is Invalid during iteration), but different threads may access
concurrently.

**Change:** Added a "HW note on `forAllBackward` race with `popHead`" in
Section 2.10, documenting that same-thread conflicts are prevented by the
Invalid state, different threads use independent SRAM banks, and shared SRAM
designs should prioritize `popHead` over iteration.

### 11.47 MM: `ftq_head_valid` deassertion on empty-after-pop ambiguous

**Status:** Validated. **Change made.**

**Review claim:** Section 3.2 says deasserted on popHead; Section 2.7 says held
from previous value if empty. These are subtly different.

**Validation against C++ code:** In gem5, after `pop_front()` on the last entry,
`ftq[tid].front()` would be undefined (empty list). The HW model must explicitly
handle the empty-after-pop case.

**Change:** Added a "Note on `ftq_head_valid` deassertion when queue empties
after `popHead()`" in Section 3.2, specifying that `ftq_head_valid` is
deasserted in the same cycle when count reaches zero, with no SRAM read bubble.

### 11.48 MM: No total area estimate for FTQ block

**Status:** Validated. **Change made.**

**Review claim:** The spec provides 254 bits/entry but no total area including
`ftq_head_reg`, status registers, and arbitration logic.

**Validation:** The per-entry size is verified against C++ field widths. The
total area is a straightforward summation.

**Change:** Added an area estimate table in Section 6: ~290 bytes per thread,
~1.2 KB total for MaxThreads=4 with FTQSize=8.

### 11.49 MM: `maxFTPerCycle > 1` default not specified

**Status:** Validated. **Change made.**

**Review claim:** The spec notes speculative prefetch is required for
`maxFTPerCycle > 1` but does not recommend a default.

**Validation against C++ code:** `BaseO3CPU.py:238` sets `maxFTPerCycle = 4`.
In hardware, `maxFTPerCycle > 1` requires speculative prefetch (Section 2.3.3).

**Change:** Updated `maxFTPerCycle` in Section 6 to recommend 1 as the HW
default, noting gem5's default is 4 and that `maxFTPerCycle > 1` requires
speculative prefetch.

### 11.50 MM: FTQSize typical range inconsistency with BAC review

**Status:** Validated. **Change made.**

**Review claim:** FTQ spec says 4–16 (default 8); BAC review says 16–32 typical.

**Validation:** The BAC review's 16–32 range applies to high-BPU-latency
configurations. The FTQ spec's 4–16 range is for the default configuration.
Both ranges are correct for their respective configurations but should be
reconciled.

**Change:** Updated the FTQSize practical range note in Section 6 to include
the high-BPU-latency case (16–32 entries) with a recommendation to implement
bulk BPU checkpoint reset for such configurations.

### 11.51 DS/GLM/Kimi/MM: Reset and power-on behavior not documented

**Status:** Validated. **Change made.**

**Review claim:** Multiple reviewers noted the spec lacks reset/power-on
behavior, initial signal states, and warm-reset vs power-on-reset
distinction.

**Validation against C++ code:** `FTQ::resetState()` (ftq.cc:97-101) sets
`ftq[tid].clear()` and `ftqStatus[tid] = Valid`. `BAC::clearStates()`
calls `ftq->resetState()` for all threads. After reset: queue is empty
(count=0), status is Valid, head/tail pointers are 0.

**Change:** Expanded Section 2.9 (Reset) with: power-on reset behavior,
warm-reset behavior, initial signal states table (ftqStatus=Valid, count=0,
ftq_head_valid=0, ftq_empty=1, ftq_full=0, ftq_ready=1, ftq_locked=0),
and reset sequencing via BAC's `clearStates()`.

### 11.52 MM: Drain semantics not documented

**Status:** Validated. **Change made.**

**Review claim:** The spec does not document FTQ's role in CPU drain
operations or what state FTQ must be in before drain-complete.

**Validation against C++ code:** `BAC::drainSanityCheck()` (bac.cc) asserts
`ftq->isEmpty()`. `CPU::removeThread()` (cpu.cc) asserts `ftq.isEmpty()`.
`CPU::drainSanityCheck()` calls `bac.drainSanityCheck()`. FTQ must be
empty (count=0, ftq_empty=1) before drain is considered complete.

**Change:** Added new Section 2.10 (Drain Semantics) documenting that FTQ
must be empty before drain-complete, with C++ references to
`BAC::drainSanityCheck()` and `CPU::removeThread()`.

### 11.53 GLM/MM: FTQ role in recovery — passive vs active

**Status:** Validated. **Change made.**

**Review claim:** Reviewers noted ambiguity about whether FTQ can initiate
squash or recovery on its own, or is purely passive.

**Validation against C++ code:** FTQ has no internal recovery FSM. All
squash/lock/invalidate signals come from external agents: BAC drives
`ftq_squash`, Fetch drives `ftq_invalidate`, BAC pre-decode drives
`ftq_lock`. FTQ never calls back into BAC or Fetch to request recovery.
`FTQ::lock()` (ftq.cc:158-161) simply sets status to Locked — no further
action. `FTQ::squash()` (ftq.cc:163-170) simply clears the list — no
callback.

**Change:** Added "FTQ is purely passive in recovery" note to Section 2.4
(Squash) explaining that FTQ never initiates squash — all recovery driven
by BAC, Fetch, or BAC pre-decode. No internal recovery FSM.

### 11.54 DS: HistWidth vs BasicBlockIdxWidth naming confusion with params.py

**Status:** Validated. **Change made.**

**Review claim:** The spec uses `HistWidth` (64 bits) but `params.py` defines
`BasicBlockIdxWidth` (8 bits) as the BPU checkpoint index width. These are
different quantities and the naming is confusing.

**Validation against C++ code:** In gem5 C++, `FetchTarget::bpuHistory` is
a pointer (`HistoryItem *`), stored as an index into the BPU's checkpoint
array. The 8-bit `BasicBlockIdxWidth` in params.py is the checkpoint index width.
The 64-bit `HistWidth` would be the full branch history register width,
which is not stored in the FTQ entry. The FTQ entry stores only the
checkpoint index.

**Change:** Added naming clarification note to Section 6 (Design Parameters)
explaining that this spec's `HistWidth` corresponds to `BasicBlockIdxWidth` in
`params.py` (8-bit checkpoint index), not the 64-bit full history register
width. Also added combinational logic resource estimates table (~120 gates
total for status FSM, counter compare, pointer increment, failure-reason
encoding, iteration index logic, head_valid next-state logic).

### 11.55 GLM: Python interface cross-references and inconsistencies

**Status:** Validated. **Change made.**

**Review claim:** The spec does not reference the Python interface definitions
(`bac_ftq_ifc.py`, `ftq_fetch_ifc.py`). `FtqToFetchReq` is missing
`ftq_head_ready`, and uses `ftq_entries: List[dict]` while the spec defines
`ftq_head_entry` as a single struct.

**Validation against C++ code:** The C++ `FTQ` class provides `getHead()`
returning a single `FetchTarget *`, consistent with the spec's single
`ftq_head_entry` design. The Python `FtqToFetchReq.ftq_entries` list does
not match the spec's single-entry registered head buffer design. The
`ftq_head_ready` signal (combinational, indicates head entry is valid and
not locked) is present in the spec but absent from `FtqToFetchReq`.

**Change:** Added Python interface cross-references to Section 3.1
(bac_to_ftq: `BacToFtqReq`/`BacToFtqResp` in `bac_ftq_ifc.py`) and
Section 3.2 (ftq_to_fetch: `FtqToFetchReq` in `ftq_fetch_ifc.py`), flagging
that Python uses `ftq_entries: List[dict]` while spec defines
`ftq_head_entry` single struct, and that `ftq_head_ready` should be added
to `FtqToFetchReq`.

### 11.56 DS/GLM: `ftq_lock` missing from concurrent control signal arbitration pseudocode

**Status:** Validated. **Change made.**

**Review claim:** Section 4.2.1 states the priority order as `ftq_squash > ftq_lock > ftq_invalidate`, but the pseudocode only handles `ftq_squash` and `ftq_invalidate`. The `ftq_lock` case is not explicitly shown in the pseudocode.

**Validation against C++ code:** In gem5, `lock()` at [ftq.cc:158-161](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L158-L161) sets `ftqStatus[tid] = Locked`. The concurrent scenario where `ftq_lock` and `ftq_invalidate` are both asserted is possible in hardware (BAC locks while Fetch invalidates). The priority rule (lock > invalidate) is stated in the text but was missing from the pseudocode.

**Change:** Added an `elif (ftq_lock[tid])` branch to the pseudocode in Section 4.2.1, explicitly showing the lock case between squash and invalidate, matching the stated priority order.

### 11.57 DS/GLM: `ftq_entry_count` width note references stale top-level spec discrepancy

**Status:** Validated. **Change made.**

**Review claim:** Section 3.2 includes a note saying the top-level spec may use `log2(MaxWidth+1)` for `ftq_entry_count` width. If the top-level spec has been aligned to `log2(FTQSize+1)`, this note is stale and should be updated.

**Validation against C++ code and top-level spec:** The top-level spec (`HW_Friendly_O3_Architecture_Spec.md`, Section 3.1.2) now uses `log2(FTQSize+1)` for `ftq_entry_count`, matching the FTQ block spec. The note about a potential `log2(MaxWidth+1)` discrepancy is no longer accurate.

**Change:** Updated the note in Section 3.2 to state that both specs now use `log2(FTQSize+1)`, removing the stale reference to `log2(MaxWidth+1)`.

### 11.58 DS/GLM: `stats.locks` recommendation should favor implementation over omission

**Status:** Validated. **Change made.**

**Review claim:** The spec says "A hardware implementation should either implement the counter correctly or omit it." Given that lock events are significant for performance analysis (they indicate complex instruction detection), implementing it correctly should be recommended over omission.

**Validation against C++ code:** In gem5, `stats.locks` is declared at [ftq.hh:347](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L347) but never incremented in `lock()` at [ftq.cc:158-161](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L158-L161). The counter would provide useful diagnostic information if implemented correctly.

**Change:** Updated Section 10 to recommend implementing the counter correctly (increment on each `lock(tid)` call), noting that lock frequency is a useful performance metric for diagnosing branch type mismatch issues and complex instruction detection.

### 11.59 DS/GLM: No explicit discussion of SMT thread selection impact on FTQ output

**Status:** Validated. **Change made.**

**Review claim:** The spec documents per-thread state and independent SRAM banks but does not discuss how Fetch's SMT thread selection interacts with the FTQ's per-thread output. The `ftq_head_entry` signal is a single struct that can only present one thread's head per cycle.

**Validation against C++ code:** In gem5, Fetch uses `fetchPolicy->fetchPriority()` to select a thread ([fetch.cc:1443-1454](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1443-L1454)), then reads that thread's FTQ head. The `ftq_empty[tid]` and `ftq_head_ready[tid]` signals are per-thread inputs to the SMT policy decision.

**Change:** Added a "Note on SMT thread selection" in Section 3.2, clarifying that the `ftq_to_fetch` interface presents one thread's head entry per cycle, that Fetch's SMT policy selects the active thread using `ftq_head_ready[tid]` as an eligibility input, and that the selected thread's head entry is driven onto `ftq_head_entry`. Cross-references the Fetch block spec and top-level spec Section 2.3.

### 11.60 DS/GLM: `ft_tid` field redundancy with per-thread SRAM banking

**Status:** Validated. **Change made.**

**Review claim:** The FTQ entry stores `tid` (ThreadIdWidth = 2 bits) per entry. If per-thread SRAM banking is used (as recommended in Section 7.1), the `tid` field is redundant — the SRAM bank itself identifies the thread.

**Validation against C++ code:** In gem5, `FetchTarget::tid` is `const ThreadID` ([ftq.hh:103](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L103)), stored per entry. With per-thread `std::list` instances ([ftq.hh:261](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L261)), the thread is implicitly known from the list. In hardware with per-thread SRAM banking, the same implicit knowledge applies.

**Change:** Added a "Note on `tid` field redundancy with per-thread SRAM banking" in Section 2.1, stating that `tid` can be omitted from the SRAM entry if per-thread banking is used, and must be retained if a shared SRAM design is chosen. The `ftq_tid` signal on the `bac_to_ftq` interface remains required regardless.

### 11.61 DS/GLM: No FTQSize tuning guidelines vs. BPU latency

**Status:** Validated. **Change made.**

**Review claim:** The spec mentions the FTQ depth sizing formula from the BAC spec (`FTQ_depth >= BPU_latency * maxFTPerCycle`) but does not elaborate on the tuning methodology. For a hardware implementer choosing FTQSize, additional guidance on how to measure or estimate BPU latency would be valuable.

**Validation against C++ code:** The BAC block spec provides the sizing formula. BPU latency is not a single C++ parameter — it is the aggregate of BTB lookup, direction prediction, RAS lookup, and pipeline register stages. The FTQ spec should provide concrete guidance on what contributes to BPU latency.

**Change:** Added an "FTQSize tuning methodology" note in Section 6, listing the components of BPU latency (BTB lookup, direction predictor, RAS lookup, pipeline register stages, bac_to_ftq register latency) and providing concrete examples of FTQSize calculation for different BPU latencies.

### 11.62 DS/GLM: Pseudocode `squash()` iteration should reference HW optimization

**Status:** Validated. **Change made.**

**Review claim:** The pseudocode for `squash()` in Section 8.5 iterates forward over all entries, matching the C++ code. However, the bulk pointer reset optimization (Section 2.4) eliminates this loop entirely in hardware. A cross-reference note would help implementers understand the optimization applies.

**Validation against C++ code:** In gem5, `squash()` at [ftq.cc:199-208](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L199-L208) iterates over all entries solely for probe point notification (`ppFTQRemove->notify(ft)`). The iteration has no functional effect on FTQ state. If probe points are omitted in hardware, the loop is unnecessary.

**Change:** Added an "HW optimization note" after the squash pseudocode in Section 8.5, cross-referencing Section 2.4's bulk pointer reset optimization and noting that the loop is replaced by a single-cycle pointer reset when probe points are omitted.

### 11.63 GLM: `iter_idx[tid]` missing from per-thread state table

**Status:** Validated. **Change made.**

**Review claim:** The GLM review lists `iter_idx[tid]` as a per-thread state variable used by the backward iteration protocol (Section 3.5.1), but the per-thread state table in Section 2.7 does not include it.

**Validation against C++ code:** In gem5, `forAllBackward` at [ftq.cc:178-183](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L178-L183) uses `std::list::rbegin/rend` iterators — no explicit index register is needed. In hardware, the linked-list StorageManager requires an explicit `iter_idx[tid]` register (log2(N) bits) to track the current iteration position during debug/diagnostic backward iteration (`forAllBackward`). Under the new scheme, the production `squashBpuHistories()` path does not use this register; it uses forward iteration to find `oldest_anchor` (Section 3.5.1a). The iteration interface (Section 3.5.1) references this register implicitly but it was not listed in the state table.

**Change:** Added `iter_idx[tid]` row to the per-thread state table in Section 2.7, with type "N/A (gem5 uses list iterator) / log2(FTQSize) bits (HW)" and description of its purpose and behavior. Also added `iter_idx` register to the area estimate table in Section 6.

### 11.64 GLM/Kimi: `ftq_pred_target` description in `bac_to_ftq` incorrectly states "Only valid when `ftq_is_branch == 1`"

**Status:** Validated. **Change made.**

**Review claim:** The `bac_to_ftq` interface (Section 3.1) describes `ftq_pred_target` as "Only valid when `ftq_is_branch == 1`", but the C++ code shows `finalize()` always populates `predPC` regardless of `is_branch`. When `is_branch == 0`, `pred_target` holds the next sequential PC.

**Validation against C++ code:** `FetchTarget::finalize()` at [ftq.cc:65-73](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L65-L73) unconditionally sets `predPC` via `set(predPC, pred_pc)` — there is no guard on `is_branch`. When `is_branch == 0` (non-branch exit), BAC sets `pred_pc` to the next sequential PC (the address immediately after `end_pc`). The field is always valid at insertion time. The top-level spec (Section 3.1.1) formerly stated "Only valid when `ftq_is_branch == 1`" — this has been corrected to note that the field is valid for all entries.

**Change:** Updated `ftq_pred_target` description in Section 3.1 to state: "Always populated by BAC's `finalize()` — when `ftq_is_branch == 1`, this is the predicted branch target consumed by Fetch; when `ftq_is_branch == 0`, this holds the next sequential PC (start of the subsequent fetch target) but is not consumed by Fetch." Also updated the `ftq_head_entry` struct field description in Section 3.2 to clarify `pred_target` is always populated.

### 11.65 GLM/Kimi: `ft_seqnum` missing from `ftq_head_entry` struct

**Status:** Validated. **Change made.**

**Review claim:** The `ftq_head_entry` struct in Section 3.2 does not include `ft_seqnum`, but the SRAM entry stores it (Section 2.1) and the `bac_to_ftq` interface carries it (Section 3.1). Fetch may need the sequence number for debug/trace or instruction identification.

**Validation against C++ code:** In gem5, `readHead()` returns the full `FetchTargetPtr` which includes `ftSeqNum`. While Fetch does not use `ftSeqNum` for functional logic (it's pass-through only, see Section 2.1 note), it is available via `ftNum()` for debug printing and may be useful for hardware trace/debug. The C++ code confirms the field is part of the entry returned to Fetch.

**Change:** Added `ft_seqnum` (FTSeqNumWidth) to the `ftq_head_entry` struct field list in Section 3.2, with a note that it is pass-through (see Section 2.1 seqnum note).

### 11.66 GLM: Missing explicit documentation that `Invalid → Locked` transition is not valid

**Status:** Validated. **Change made.**

**Review claim:** The GLM review notes that there is no direct `Invalid → Locked` transition in the state machine, which is correct, but the spec does not explicitly document this as an intentional omission. An implementer might wonder whether `lock()` can be called on an Invalid FTQ.

**Validation against C++ code:** In gem5, `lock()` at [ftq.cc:158-161](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L158-L161) simply sets `ftqStatus[tid] = Locked` without checking the current state. However, BAC only calls `lock()` after `squashBpuHistories()`, which requires valid entries to iterate over. If the FTQ is Invalid, BAC would first call `squash()` to restore Valid state. The C++ code's lack of a state check in `lock()` is a potential bug (setting Locked on an Invalid FTQ would be meaningless), but it never triggers in practice because of the calling convention.

**Change:** Added a "Note on absent transitions" in Section 5.3 after the Locked state description, explicitly documenting that `Invalid → Locked` and `Locked → Valid` are not valid transitions, with rationale citing the calling convention and C++ behavior.

### 11.67 DS: Insertion into an Invalid FTQ is undefined behavior — not documented

**Status:** Validated. **Change made.**

**Review claim:** The DS review's FSM table shows insert as "Allowed (restores to Valid if count>0)" in the Invalid state. This would break the recovery protocol. The spec should explicitly define what happens when BAC attempts to insert into an Invalid FTQ.

**Validation against C++ code:** In gem5, `insert()` at [ftq.cc:186-196](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L186-L196) does not check `ftqStatus` — it simply calls `ftq[tid].push_back(fetchTarget)`. However, BAC always checks `ftq->isReady(tid)` at [bac.cc:402](file:///home/cp/gem5/src/cpu/o3/bac.cc#L402) before producing a fetch target, so insertion into an Invalid FTQ never occurs in practice. In the HW model with the registered `bac_to_ftq` interface, a race condition could theoretically arise where BAC writes to the pipeline register before Fetch invalidates the FTQ. The spec must define the behavior for this case.

**Change:** Added an "Insertion into an Invalid FTQ" note in Section 2.2, stating that: (1) BAC must not assert `ftq_entry_valid` when `ftq_ready[tid] == 0`, (2) if an insertion into an Invalid FTQ is attempted, the entry is dropped (undefined behavior), and (3) an insertion must NOT automatically transition the FTQ to Valid because the recovery protocol requires `squashBpuHistories()` → `ftq->squash()` to complete first.

### 11.68 DS: `ftq_squash`, `ftq_lock`, `ftq_invalidate` control signals missing from top-level spec

**Status:** Validated. **Change made.**

**Review claim:** The DS review notes that `ftq_lock[tid]` and `ftq_invalidate[tid]` control signals should be explicitly listed in the top-level spec's FTQ interface section. The top-level spec (Section 3.1) defines the `bac_to_ftq` forward data interface and `ftq_to_fetch` output interface but does not document the control signal interfaces.

**Validation against top-level spec:** The top-level spec Section 3.1.1 defines `bac_to_ftq` (forward data) and Section 3.1.2 defines `ftq_to_fetch` (output). The `ftq_squash`, `ftq_lock` (BAC→FTQ), and `ftq_invalidate` (Fetch→FTQ) control signals are not listed in any top-level spec section. The block spec defines them in Sections 3.3 and 3.5, but the top-level spec gap could cause confusion for implementers who reference only the top-level spec.

**Change:** Added a "Top-level spec alignment" note in Section 3.5, documenting that these control signals are defined in this block spec and that the top-level spec has been updated to include them in Section 3.1.2.

### 11.69 DS I5: Lock state's effect on `isReady()` not documented

**Status:** Validated. **Change made.**

**Review claim:** The block spec does not explicitly discuss that `isReady()` returns `true` for Locked state, but BAC's state machine prevents insertion into a Locked FTQ. This is a subtle design point that should be documented.

**Validation against C++ code:** `isReady()` at [ftq.cc:152-155](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L152-L155) returns `ftqStatus[tid] != Invalid`, which evaluates to `true` for both `Valid` and `Locked` states. BAC checks `isReady()` at [bac.cc:402](file:///home/cp/gem5/src/cpu/o3/bac.cc#L402) before producing a fetch target, and separately checks `isLocked()` at [bac.cc:410](file:///home/cp/gem5/src/cpu/o3/bac.cc#L410), transitioning to `FTQLocked` state when true. So `isReady()` returning `true` for Locked does not cause BAC to insert — the `isLocked()` check acts as a second gate.

**Change:** Added a "Note on `isReady()` returning `true` for Locked state" in Section 2.6.1 (Lock semantics), documenting that `isReady()` returns `true` for Locked FTQ but BAC's `FTQLocked` state machine prevents insertion, and explaining why this design is intentional (head entry remains accessible for Fetch consumption).

### 11.70 DS I7: State machine diagram shows "Valid (empty)" as separate node

**Status:** Validated. **Change made.**

**Review claim:** The state machine diagram in Section 5.2 shows "Valid (empty)" as a separate node, but this is not a distinct state — it is simply the Valid state with `count == 0`. Showing it as a separate node could mislead implementers into encoding it as a separate status value.

**Validation against C++ code:** The C++ `Status` enum at [ftq.hh:243](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L243) has only `Invalid=0`, `Valid=1`, `Full=2` (dead), `Locked=3`. There is no "Valid (empty)" enum value. An empty Valid queue is simply `ftqStatus == Valid && ftq[tid].empty() == true`.

**Change:** Simplified the state machine diagram in Section 5.2 by removing the separate "Valid (empty)" node. Added a note that "Valid (empty)" is not a distinct state — it is the Valid state with `count[tid] == 0`, and no additional status encoding is needed.

### 11.71 DS I9: SRAM write-enable timing not explicitly documented

**Status:** Validated. **Change made.**

**Review claim:** The SRAM write-enable signal timing for the FTQ's linked-list SRAM buffer is not explicitly documented. Hardware implementers need to know when the write-enable is asserted.

**Validation against C++ code:** In gem5, `insert()` at [ftq.cc:186-196](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L186-L196) calls `push_back()` unconditionally (after asserting `size < numEntries`). The write is always valid when `insert()` is called. In hardware, the SRAM write-enable must be derived from the `ftq_entry_valid` signal from the `bac_to_ftq` interface, gated by `!ftq_full[tid]` to prevent writes when the FTQ is full (which should never happen due to back-pressure, but is a safety measure).

**Change:** Added SRAM write-enable timing documentation in Section 7.1, stating that write-enable is derived from `ftq_entry_valid && !ftq_full[tid]`, with a note that the `!ftq_full` gate is a safety measure (BAC should never assert `ftq_entry_valid` when `ftq_full` is true due to back-pressure).

### 11.72 GLM R5: Merge overlapping terminology notes in Section 2.4

**Status:** Validated. **Change made.**

**Review claim:** The "Squash vs. redirect terminology" note and the "Terminology note" in Section 2.4 overlap in scope — both discuss the distinction between FTQ-squash, BPU-squash, and redirect. These should be merged into a single consolidated terminology section.

**Validation against C++ code:** Both notes describe the same C++ concepts from different angles. The "Terminology note" defines FTQ-squash vs. BPU-squash, while "Squash vs. redirect terminology" adds the pipeline-level redirect concept. Merging them eliminates redundancy and improves clarity.

**Change:** Merged the two terminology notes in Section 2.4 into a single "Terminology — squash, invalidate, and redirect" table with columns for Term, Scope, C++ Function, Caller, and Effect. The consolidated table covers FTQ-squash, BPU-squash (squashBpuHistories), FTQ-invalidate, and pipeline-redirect in one place.

### 11.73 GLM R9: Make speculative prefetch recommendation more prominent

**Status:** Validated. **Change made.**

**Review claim:** The speculative prefetch options in Section 2.7 list three alternatives (A: second read port, B: shadow register, C: time-multiplexed) but do not prominently recommend one. Option B (shadow register with idle-cycle prefetch) is the best area/performance trade-off and should be called out.

**Validation against C++ code:** In gem5, `readHead()` provides zero-latency access via `ftq[tid].front()`, so no prefetch is needed. In hardware with synchronous SRAM, the 1-cycle read bubble after `popHead()` creates a throughput penalty. Option B eliminates the bubble using a shadow register that preloads the next entry during idle cycles, requiring only a 1W+1R SRAM (same as baseline) plus a small register — the best area/performance trade-off.

**Change:** Bolded "**Option B is the recommended default configuration**" in Section 2.7's speculative prefetch table, making the recommendation immediately visible to implementers.

### 11.74 Kimi FTQ-R1: `ft_seqnum` could bypass FTQ SRAM storage

**Status:** Validated. **Change made.**

**Review claim:** The spec states `ft_seqnum` is "pass-through only" and the FTQ never uses it for internal logic, but does not explicitly state whether it must be stored in the FTQ SRAM. Since it's pass-through, it could be forwarded directly from `bac_to_ftq` → `ftq_to_fetch` without SRAM storage, saving `FTSeqNumWidth` bits per entry.

**Validation against C++ code:** `squashBpuHistories()` at [bac.cc:464-481](file:///home/cp/gem5/src/cpu/o3/bac.cc#L464-L481) iterates over FTQ entries but only reads `bb_idx` and `bpu_history_valid`, not `ftSeqNum`. The `ftSeqNum` field is only read by `toString()` (debug), `ftNum()` (accessor), and `popHead()` DPRINTF (debug) — no FTQ-internal logic uses it. It is truly pass-through.

**Change:** Added an "Area optimization — `ft_seqnum` SRAM bypass" note in Section 2.1, stating that `ft_seqnum` can bypass the FTQ SRAM entirely by forwarding from `bac_to_ftq` pipeline register to `ftq_to_fetch` output when the entry is at the head position. This saves `FTSeqNumWidth` (48 bits default) per SRAM entry. Noted that if SRAM bypass is used, `ft_seqnum` must be stored in `ftq_head_reg` alongside the other head entry fields.

### 11.75 Kimi FTQ-R3: Concurrent pop+insert in 1-entry queue lacks cycle diagram

**Status:** Validated. **Change made.**

**Review claim:** Section 4.4 discusses the single-entry FTQ corner case with concurrent enqueue and dequeue, but lacks a concrete cycle-by-cycle timing diagram showing the count update and SRAM access sequence.

**Validation against C++ code:** In gem5, `pop_front()` and `push_back()` on a `std::list` are O(1) with no port conflicts. In hardware, the single-entry SRAM has only one read port and one write port, and concurrent pop+insert requires careful count update logic (net count change is 0 when both occur in the same cycle).

**Change:** Added a cycle-by-cycle example table in Section 4.4 for concurrent pop+insert in a 1-entry queue, showing: Cycle N (popHead + insert arrive simultaneously), Cycle N+1 (SRAM write at tail pointer, head pointer advances, count stays at 1, ftq_head_reg updated from SRAM read of new entry). Includes count update logic: `count_next = count + insert_valid - pop_success`.

### 11.76 Kimi FTQ-R5: Add quick-reference signal summary table at start of Section 3

**Status:** Validated. **Change made.**

**Review claim:** Section 3 documents all FTQ interface signals across multiple subsections (3.1–3.6), but lacks a consolidated quick-reference table. Implementers must navigate multiple sections to find a specific signal's direction, timing, and source/destination.

**Validation against C++ code:** The C++ `FTQ` class provides `insert()`, `readHead()`, `popHead()`, `squash()`, `lock()`, `invalidate()`, `isFull()`, `isReady()`, `isLocked()`, `isHeadReady()`, and `isEmpty()` — each maps to one or more hardware signals. A consolidated table improves navigability without changing any signal definitions.

**Change:** Added a quick-reference signal summary table at the start of Section 3, consolidating all FTQ signals with columns for Signal, Width, Direction, Timing, Source, and Destination. Each signal entry includes a cross-reference to its detailed subsection.

### 11.77 DS I6 / GLM R4: `HistWidth` default value not specified

**Status:** Validated. **Change made.**

**Review claim:** The spec's Design Parameters table (Section 6) lists `HistWidth` as "Implementation-dependent" without a default value. `params.py` defines `BasicBlockIdxWidth = 8` as the BPU checkpoint index width, which corresponds to the spec's `HistWidth`.

**Validation against C++ code:** In gem5, `FetchTarget::bpuHistory` is a `PredictorHistory*` pointer ([ftq.hh:114](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L114)). In hardware, this is replaced by a checkpoint index into the BPU's checkpoint array. `BaseO3CPU.py` defines `BasicBlockIdxWidth = 8` as the width of this index. The spec's `HistWidth` parameter corresponds to `BasicBlockIdxWidth`, not the full branch history register width (which is 64 bits and not stored in the FTQ entry).

**Change:** Updated `HistWidth` default in Section 6 from "Implementation-dependent" to "8 (default; matches `BasicBlockIdxWidth` in `params.py`)". Added a note clarifying that `HistWidth` is the BPU checkpoint index width, not the full branch history register width.

### 11.78 DS I4 / Kimi FTQ-R2: `ftq_empty` derivability and redundancy

**Status:** Validated. **Change made.**

**Review claim:** `ftq_empty` is logically redundant with `ftq_entry_count == 0`. When `ftqStatus == Valid`, `ftq_empty` is simply `!ftq_head_ready`. The spec should clarify that `ftq_empty` is derivable and may be omitted.

**Validation against C++ code:** `isEmpty()` at [ftq.cc:124-127](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L124-L127) returns `ftq[tid].empty()`, which is equivalent to `count[tid] == 0`. In the Valid state, `ftq_empty` is also equivalent to `!ftq_head_ready` (no valid head entry). In the Invalid state, `ftq_empty` may be 0 (entries exist but are invalid) while `ftq_head_ready` is 0 — so the two signals differ in the Invalid state.

**Change:** Updated `ftq_empty` description in Section 3.2 to add a derivability note: "`ftq_empty` is logically equivalent to `ftq_entry_count == 0` and may be omitted if the consumer can perform the comparison. In the Valid state, `ftq_empty` is also equivalent to `!ftq_head_ready`; in the Invalid state, the two signals differ (entries may exist but be invalid)."

### 11.79 DS I8: Race between `popHead()` and `squashBpuHistories()` iteration

**Status:** Validated. **Change made.**

**Review claim:** The spec assumes BAC's `squashBpuHistories()` runs atomically with no concurrent `popHead()` from Fetch. In a pipelined hardware implementation, Fetch may attempt `popHead()` while BAC is iterating over FTQ entries. The iteration interface (Section 3.5.1) should include an arbitration mechanism.

**Update under new scheme:** Under the new scheme, the production
`squashBpuHistories()` path does not use multi-cycle backward iteration;
it uses forward iteration to find `oldest_anchor` (typically O(1)) followed
by bulk `squash_to()`. The arbitration concern applies primarily to the
debug/diagnostic `forAllBackward` path.

**Validation against C++ code:** In gem5, `squashBpuHistories()` is called at [bac.cc:300-301](file:///home/cp/gem5/src/cpu/o3/bac.cc#L300-L301) (Commit squash), [bac.cc:343-344](file:///home/cp/gem5/src/cpu/o3/bac.cc#L343-L344) (Decode squash), and [bac.cc:367-368](file:///home/cp/gem5/src/cpu/o3/bac.cc#L367-368) (Fetch squash) — always BEFORE `ftq->squash()`. This means the FTQ is still in Valid state during iteration (not yet Invalid). The existing spec incorrectly stated the FTQ is in Invalid state during iteration, which would prevent the race but is factually wrong.

**Critical correction:** The existing spec incorrectly stated that FTQ is in Invalid state during `squashBpuHistories()` iteration. The C++ code at [bac.cc:300-301](file:///home/cp/gem5/src/cpu/o3/bac.cc#L300-L301) shows BAC calls `squashBpuHistories()` BEFORE `ftq->squash()`, meaning the FTQ is still in Valid state during iteration. This means Fetch could theoretically attempt `popHead()` while BAC is iterating.

**Change:** (1) Fixed the `forAllBackward` race note in Section 2.11 — corrected the same-thread race prevention mechanism from "FTQ is in Invalid state" to "ftq_iter_start implicitly deasserts ftq_head_valid, preventing Fetch from attempting popHead during iteration." (2) Updated the SRAM port arbitration in Section 3.5.1 to note that FTQ may be in Valid state during BAC-initiated squash iteration, and that `ftq_iter_start` implicitly deasserts `ftq_head_valid`. (3) Updated the `ftq_head_valid` truth table in Section 2.7 to add the `iter_start` signal column with priority between squash and popHead.

### 11.80 Updated `ftq_head_valid` truth table with `iter_start` column

**Status:** Validated. **Change made.**

**Review claim:** The `ftq_head_valid` next-state truth table in Section 2.7 does not account for the `ftq_iter_start` signal from the BPU-squash iteration interface (Section 3.5.1). When BAC starts iterating over FTQ entries for `squashBpuHistories()`, `ftq_head_valid` must be deasserted to prevent Fetch from attempting `popHead()` during the iteration.

**Validation against C++ code:** In gem5, no such signal exists — stages execute sequentially and there is no concurrent access. In hardware, the iteration interface requires explicit arbitration. The `ftq_iter_start` signal (defined in Section 3.5.1) must implicitly deassert `ftq_head_valid` to prevent Fetch from consuming entries while BAC is iterating backward over them.

**Change:** Updated the `ftq_head_valid` truth table in Section 2.7 to add an `iter_start` column. Priority order: `ftq_squash` > `ftq_iter_start` > `popHead` > `insert`. When `iter_start` is asserted and `ftq_squash` is not, `ftq_head_valid_next = 0` regardless of other signals. This ensures Fetch cannot attempt `popHead()` during BAC's backward iteration.

### 11.81 DS/GLM: `ftq_iter_start` effect on `ftq_head_valid` not reflected in state machine

**Status:** Validated. **Change made.**

**Review claim:** The `ftq_iter_start` signal implicitly deasserts `ftq_head_valid` (documented in the §2.7 truth table and §3.5.1), but this effect is not shown in the §5.2 state machine diagram. The state machine only tracks `ftqStatus`; `ftq_head_valid` is a derived output signal.

**Validation against C++ code:** In gem5, sequential stage execution prevents concurrent access, so no `ftq_iter_start` signal exists. In hardware, the signal is a necessary HW addition. The `ftq_head_valid` signal is a derived output (not a state variable of `ftqStatus`), so its behavior is not captured by the state machine diagram. A clarifying note is needed to prevent implementers from assuming the state machine fully describes `ftq_head_valid` behavior.

**Change:** Added a "Note on derived output signal ftq_head_valid" to Section 5.2 after the state machine diagram, explaining that `ftq_head_valid` is a derived signal affected by `ftq_iter_start` independently of `ftqStatus`, with cross-references to the truth table (Section 2.7) and SRAM port arbitration (Section 3.5.1).

### 11.82 DS/GLM: `stats.locks` should be flagged as C++ bug, not just dead code

**Status:** Validated. **Change made.**

**Review claim:** The spec documents `stats.locks` as "dead code in the stats group," but this is more accurately a C++ bug — the stat was clearly intended to track lock frequency (its description reads "The number of times the FTQ got locked"), but the `lock()` implementation omits the increment.

**Validation against C++ code:** `stats.locks` is declared at [ftq.hh:347](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L347) with description "The number of times the FTQ got locked." The `lock()` method at [ftq.cc:158-161](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L158-L161) sets `ftqStatus = Locked` but does not increment `stats.locks`. Compare with `squash()` at [ftq.cc:207](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L207) which correctly increments `stats.squashes`. The omission in `lock()` is inconsistent with the other stat updates, confirming this is a bug rather than intentional dead code.

**Change:** Updated Section 10 to flag `stats.locks` as a "⚠️ C++ bug" rather than just "dead code," with explanation that the stat was clearly intended to track lock frequency but the `lock()` implementation omits the increment.

### 11.83 DS/GLM: `ftq_head_valid` truth table needs common-case summary

**Status:** Validated. **Change made.**

**Review claim:** The 8-row `ftq_head_valid` truth table in Section 2.7 is comprehensive but dense. A simplified common-case summary before the full table would improve readability for first-time readers.

**Validation against C++ code:** In gem5, `readHead()` returns a direct pointer with zero latency — no register management is needed. The truth table is a hardware-specific concern. A common-case summary helps implementers quickly understand the typical behavior before diving into the full table.

**Change:** Added a "Common-case summary" before the full truth table in Section 2.7, covering the five most important cases: successful popHead with entries remaining (1-cycle bubble), successful popHead emptying queue, insert into empty queue, squash/iter_start, and popHead failure/invalidate.

### 11.84 DS/GLM: `actuallyTaken` analysis should state conclusion upfront

**Status:** Validated. **Change made.**

**Review claim:** The `actuallyTaken` write-back analysis in Section 7.1 is lengthy. The key conclusion (store in BPU metadata, not FTQ) should be stated upfront with the detailed analysis as supporting rationale.

**Validation against C++ code:** In gem5 C++, `actuallyTaken` is a field of `PredictorHistory` ([bpred_unit.hh:331](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L331)), stored in the BPU's `predHist` queue — never written back to the FTQ entry. The conclusion is correct and can be stated upfront.

**Change:** Added a "Conclusion" block quote at the start of the `actuallyTaken` write-back subsection in Section 7.1, stating that `actuallyTaken` should be stored in the BPU's metadata SRAM (not the FTQ entry), matching the C++ implementation and avoiding a third SRAM write port.

### 11.85 DS/GLM: `pred_target` needs consumer note in entry format table

**Status:** Validated. **Change made.**

**Review claim:** The `pred_target` field is always populated by `finalize()` but only consumed by Fetch when `is_branch == 1`. This consumption asymmetry should be explicitly noted as a "Consumer note" in the entry format table.

**Validation against C++ code:** `FetchTarget::finalize()` at [ftq.cc:65-73](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L65-L73) unconditionally sets `predPC`. When `is_branch == 0`, `pred_target` holds the next sequential PC. Fetch only uses `pred_target` for I-cache redirect when the exit instruction is a branch (`is_branch == 1`). The asymmetry is real and should be documented.

**Change:** Added a "Consumer note" to the `pred_target` field in the Section 2.1 entry format table, stating that Fetch should only use `pred_target` for I-cache redirect when `is_branch == 1`; when `is_branch == 0`, `pred_target` can be ignored by Fetch consumption logic.

### 11.86 DS/GLM: `HistWidth` naming should recommend `BasicBlockIdxWidth` for RTL

**Status:** Validated. **Change made.**

**Review claim:** The spec uses `HistWidth` while `params.py` defines `BasicBlockIdxWidth=8` for the checkpoint index. The naming discrepancy could cause confusion. Consider recommending `BasicBlockIdxWidth` for RTL implementations.

**Validation against C++ code:** In gem5 C++, `FetchTarget::bpuHistory` is a `PredictorHistory*` pointer ([ftq.hh:114](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L114)). In hardware, this is replaced by a checkpoint index. `params.py` defines `BasicBlockIdxWidth = 8` for this index width, while `HistWidth = 64` refers to the full branch history register width. The spec's `HistWidth` parameter corresponds to `BasicBlockIdxWidth`, not the 64-bit width.

**Change:** Renamed `HistWidth` to `BasicBlockIdxWidth` throughout the active spec content (Sections 2–9). All four specs (top-level, BAC, BPredUnit, and this FTQ spec) now use `BasicBlockIdxWidth` as the canonical name. This appendix entry retains the historical `HistWidth` naming for reference only.
