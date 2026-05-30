# Fetch Block — Detailed Specification

> **Parent document:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md)
>
> This document provides a hardware-implementation-friendly block-level
> specification for the **Fetch** stage of the O3 CPU. It expands on the
> overview in Section 2.3 and the interface definitions in Sections 3.1–3.4 of
> the parent spec. Signal tables are reproduced here for convenience; where the
> parent spec is authoritative, this document adds implementation detail.

---

## Table of Contents

1. [Block Overview](#1-block-overview)
2. [Detailed Functionality](#2-detailed-functionality)
   - 2.1 [FTQ Consumption and Fetch Target Processing](#21-ftq-consumption-and-fetch-target-processing)
   - 2.2 [I-Cache Access Flow](#22-i-cache-access-flow)
   - 2.3 [ITLB Translation](#23-itlb-translation)
   - 2.4 [Pre-Decode and Instruction Extraction](#24-pre-decode-and-instruction-extraction)
   - 2.5 [DynInst Creation (`buildInst`)](#25-dyninst-creation-buildinst)
   - 2.6 [Sequence Number Assignment](#26-sequence-number-assignment)
   - 2.7 [Fetch Queue Buffering](#27-fetch-queue-buffering)
   - 2.8 [Instruction Width Handling and Loop Termination](#28-instruction-width-handling-and-loop-termination)
   - 2.9 [`bacResteer()` Mechanism](#29-bacrester-mechanism)
   - 2.10 [SMT Fetch Policies](#210-smt-fetch-policies)
   - 2.11 [Squash Handling](#211-squash-handling)
   - 2.12 [Pipelined I-Cache Access](#212-pipelined-i-cache-access)
   - 2.13 [Fault Handling](#213-fault-handling)
3. [Interfaces](#3-interfaces)
   - 3.1 [FTQ → Fetch: `ftq_to_fetch`](#31-ftq--fetch-ftq_to_fetch)
   - 3.2 [Fetch → Decode: `fetch_to_decode`](#32-fetch--decode-fetch_to_decode)
   - 3.3 [Fetch → Decode: `fd_insts` DynInst Fields](#33-fetch--decode-fd_insts-dyninst-fields)
   - 3.4 [Fetch ↔ ITLB](#34-fetch--itlb)
   - 3.5 [Fetch ↔ I-Cache](#35-fetch--i-cache)
   - 3.6 [Backward Bus Signals Consumed by Fetch](#36-backward-bus-signals-consumed-by-fetch)
   - 3.7 [BPU Placeholder Signals](#37-bpu-placeholder-signals)
4. [Timing](#4-timing)
   - 4.1 [I-Cache Hit/Miss Latency](#41-i-cache-hitmiss-latency)
   - 4.2 [ITLB Latency](#42-itlb-latency)
   - 4.3 [Fetch Queue Drain Timing](#43-fetch-queue-drain-timing)
   - 4.4 [Pipelined I-Cache Prefetch](#44-pipelined-i-cache-prefetch)
5. [State Machine](#5-state-machine)
   - 5.1 [Per-Thread Fetch FSM (12 States)](#51-per-thread-fetch-fsm-12-states)
   - 5.2 [State Transition Table](#52-state-transition-table)
   - 5.3 [Global Fetch Status](#53-global-fetch-status)
6. [Design Parameters](#6-design-parameters)
7. [gem5 Deviations](#7-gem5-deviations)
   - 7.1 [Dead Code Omissions](#71-dead-code-omissions)
   - 7.2 [Structural Differences](#72-structural-differences)

---

## 1. Block Overview

The **Fetch** block sits between the Branch Address Calculator (BAC) / Fetch
Target Queue (FTQ) and the Decode stage. Its primary responsibilities are:

1. **Consume FTQ entries** (in decoupled front-end mode) to obtain fetch
   targets — start PC, end PC, predicted target, and branch history metadata.
   In coupled front-end mode, the PC is driven directly from BAC and the FTQ
   interface is bypassed (`ftqReady()` unconditionally returns true).

2. **Access the I-Cache and ITLB** to fetch instruction bytes for the current
   fetch target. Fetch enforces a **single outstanding I-cache miss** constraint
   across all threads via a global `cacheBlocked` flag.

3. **Pre-decode and extract instructions** from the fetch buffer, handling
   variable-width ISA encodings, macro-ops, and micro-op ROM sequences.

4. **Create `DynInst` entries** via `buildInst()`, assigning globally unique
   sequence numbers and populating the fields defined in the `fd_insts` DynInst
   field set (Section 3.3).

5. **Buffer instructions** in a per-thread `fetchQueue` FIFO, decoupling
   fetch bandwidth from decode bandwidth. The fetchQueue drains up to
   `decodeWidth` instructions per cycle into the `fetch_to_decode`
   `FetchStruct` TimeBuffer.

6. **Manage SMT fetch policies** (`RoundRobin`, `IQCount`, `LSQCount`,
   `Branch`) to arbitrate fetch bandwidth among `MaxThreads` threads.

7. **Signal BAC to re-steer** (`bacResteer()`) on mispredictions or decode-detected
   squashes, writing the squash and nextPC into the backward time buffer.

```
                +--------+     ftq_to_fetch      +---------+
     BAC / FTQ  |        | =====================> |         |  fetch_to_decode
                 | FTQ    |     (decoupled only)   |  Fetch  | ===============> Decode
                 +--------+                        |         |
                                      ITLB req/resp |         |  backward bus
                                     <=============>|         |-------------> BAC
                                    I-Cache req/resp|         |
                                     <=============>|         |
                                                   +---------+
```

---

## 2. Detailed Functionality

### 2.1 FTQ Consumption and Fetch Target Processing

In **decoupled front-end** mode (`decoupledFrontEnd = true`), the FTQ provides
fetch targets to Fetch. Each fetch target defines a contiguous PC range
(`start_pc` to `end_pc`) along with prediction metadata. Fetch consumes these
targets sequentially:

1. **FTQ readiness check** (`ftqReady()`): If `ftq->isHeadReady(tid)` returns
   false, the thread transitions to `FtqWait` and stalls until the FTQ head
   becomes valid. In coupled mode, this function unconditionally returns true.

2. **Range check**: After reading the FTQ head (`ftq->readHead(tid)`), Fetch
   verifies that the current PC falls within the fetch target's range via
   `curFT->inRange(this_pc.instAddr())`. If the PC is outside the range, Fetch
   calls `bacResteer(this_pc, tid)` to redirect BAC and stalls with
   `FtqWait` status.

3. **Fetch target consumption**: When the current fetch target is exhausted
   (PC exceeds the target range), Fetch pops the FTQ head via
   `ftq->popHead(tid)` and reads the next target. This is bounded by two
   bandwidth limits per cycle:
   - `maxFTPerCycle` — maximum fetch targets consumed per cycle.
   - `maxTakenPredPerCycle` — maximum taken predictions per cycle.

4. **Mispredict detection**: If `ftq->popHead(tid)` returns false, a BPU
   mispredict has been detected (the FTQ cannot provide the next target).
   Fetch sets `mispredict = true` and calls `bacResteer()` to squash the
   FTQ and redirect BAC.

In **coupled front-end** mode, the FTQ is bypassed entirely. BAC drives the PC
directly and handles prediction.

> **HW Design Note:** A hardware implementation should model the FTQ as a
> small circular buffer (typical depth: 8–16 entries per thread). The
> `isHeadReady()` check corresponds to a single-cycle valid-bit read; the
> `popHead()` corresponds to a pointer increment with optional invalidation
> on squash.

### 2.2 I-Cache Access Flow

The I-cache access follows a request/response protocol with a **single
outstanding miss** constraint enforced by the global `cacheBlocked` flag:

1. **Alignment**: The fetch address is aligned to the fetch buffer boundary
   via `fetchBufferAlignPC(vaddr) = vaddr & ~fetchBufferMask`. The fetch
   buffer size (`fetchBufferSize`) must be ≤ the cache line size, and the
   cache line size must be an exact multiple of the fetch buffer size.

2. **Request construction** (`fetchCacheLine()`):
   - Guard checks: `cacheBlocked` must be false, no pending interrupt
     (unless `delayedCommit[tid]` is set).
   - Create a `Request` with `INST_FETCH` type, aligned to the fetch buffer
     boundary, size = `fetchBufferSize`.
   - Initiate ITLB translation (Section 2.3).

3. **Post-translation** (`finishTranslation()`):
   - If translation succeeds and the physical address is valid, construct a
     read `Packet` and call `icachePort.sendTimingReq()`.
   - If `sendTimingReq()` returns false (NACK — out of MSHRs/ports), the
     packet is saved in `retryPkt`, the thread enters `IcacheWaitRetry`, and
     `cacheBlocked` is set true.
   - If the request succeeds, the thread enters `IcacheWaitResponse`.

4. **Completion** (`processCacheCompletion()`):
   - The response packet is copied into `fetchBuffer[tid]` (size =
     `fetchBufferSize` bytes).
   - `fetchBufferValid[tid]` is set true.
   - If `checkStall(tid)` is true (drain stall), the thread enters `Blocked`;
     otherwise it enters `IcacheAccessComplete`.

5. **Retry** (`recvReqRetry()`):
   - When the I-cache port signals a retry, the saved `retryPkt` is
     re-sent. On success, `cacheBlocked` is cleared and the thread
     transitions from `IcacheWaitRetry` to `IcacheWaitResponse`.
   - If a trap is pending for the retrying thread (`TrapPending` state),
     the retry packet is discarded and `cacheBlocked` is cleared.
   - If the retry packet was already deleted by `doSquash()` during a
     squash (`retryPkt == NULL` when the retry fires), `cacheBlocked`
     is cleared and the retry is silently consumed.

**Key constraint:** Only one I-cache miss can be in flight at any time across
all threads. This is enforced by the `cacheBlocked` flag — while a miss is
outstanding, no other thread can issue a new cache request.

> **HW Design Note:** A hardware implementation may relax the
> single-outstanding-miss constraint to allow one miss per thread (or N misses
> total) by replacing the boolean `cacheBlocked` with a per-thread or
> counter-based credit system. The gem5 constraint is conservative.

### 2.3 ITLB Translation

ITLB translation is initiated in `fetchCacheLine()` and completes
asynchronously in `finishTranslation()`:

1. **Request**: `cpu->mmu->translateTiming(mem_req, tc, trans, Execute)` is
   called with `BaseMMU::Execute` mode. The thread enters `ItlbWait`.

2. **Response**: The `FetchTranslation` callback fires with a `Fault` and
   `RequestPtr`. If the thread is no longer in `ItlbWait` (squashed), the
   result is discarded (stat: `tlbSquashes`).

3. **Fault path**: If `fault != NoFault`, Fetch cannot proceed with an
   I-cache access. Instead:
   - If the fetchQueue has room (`fetchQueue[tid].size() < fetchQueueSize`)
     and `numInst < fetchWidth`, a NOP `DynInst` is created via `buildInst()`
     with `instruction->fault = fault` to carry the fault through the
     pipeline to Commit.
   - If the fetchQueue is full, the fault handling is deferred by one cycle
     via `finishTranslationEvent` (a scheduled `Event` that re-calls
     `finishTranslation()` next cycle).
   - The thread enters `TrapPending`.

4. **Success path**: The translated physical address is validated against
   `cpu->system->isMemAddr()`. If invalid, the thread enters `NoGoodAddr`
   and stalls until a squash redirects it.

### 2.4 Pre-Decode and Instruction Extraction

Once the fetch buffer is populated with valid data, Fetch enters the inner
instruction extraction loop (the `while (numInst < fetchWidth ...)` loop in
`fetch()`):

1. **Decoder feeding**: Raw bytes from `fetchBuffer[tid]` are copied into the
   decoder's `moreBytesPtr()` buffer, `instSize` bytes at a time. The decoder
   accumulates bytes via `moreBytes()` until `instReady()` returns true.

2. **Instruction decoding**: `dec_ptr->decode(this_pc)` returns a
   `StaticInstPtr`. If the instruction is a macro-op (`staticInst->isMacroop()`),
   subsequent iterations extract micro-ops via `curMacroop->fetchMicroop(microPC())`
   or ROM micro-ops via `dec_ptr->fetchRomMicroop(microPC(), curMacroop)`.

3. **Variable-width handling**: For ISAs with variable instruction widths
   (e.g., x86), the decoder may request additional bytes. When
   `dec_ptr->needMoreBytes()` is true, `blkOffset`, `fetchAddr`, and
   `pcOffset` are incremented to consume more bytes from the fetch buffer.
   The loop continues until the instruction is complete or the fetch buffer
   is exhausted.

4. **Fixed-width handling**: For fixed-width ISAs (e.g., ARM, RISC-V),
   `instSize` is constant (typically 4 bytes) and each iteration consumes
   exactly one instruction from the fetch buffer.

5. **Fetch buffer boundary crossing**: If the inner loop exhausts the current
   fetch buffer (all bytes consumed) but more instructions are needed, the
   outer loop breaks. The pipelined I-cache prefetch mechanism (Section 2.12)
   issues the next fetch buffer access on the same cycle if possible.

### 2.5 DynInst Creation (`buildInst`)

Each decoded instruction is wrapped in a `DynInst` via `buildInst()`
([fetch.cc:1005](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1005)):

```
DynInstPtr buildInst(tid, staticInst, curMacroop, this_pc, next_pc, trace)
```

The function performs the following:

1. **Sequence number allocation**: `cpu->getAndIncrementInstSeq()` atomically
   reads and increments the global instruction sequence counter, producing a
   unique `InstSeqNum` for this instruction.

2. **DynInst construction**: A new `DynInst` is allocated with arrays sized
   to `staticInst->numSrcRegs()` and `staticInst->numDestRegs()`. The
   constructor receives:
   - `staticInst` — the decoded static instruction
   - `curMacroop` — the parent macro-op (null if not a micro-op)
   - `this_pc` — the instruction's PC
   - `next_pc` — the predicted next PC
   - `seq` — the assigned sequence number
   - `cpu` — pointer to the CPU

3. **Thread association**: `instruction->setTid(tid)` and
   `instruction->setThreadState(cpu->thread[tid])`.

4. **Tracing** (optional, simulation-only): If tracing is enabled, an
   `InstRecord` is created for the instruction.

5. **CPU tracking**: `instruction->setInstListIt(cpu->addInst(instruction))`
   adds the instruction to the CPU's global instruction list.

6. **fetchQueue insertion**: The instruction is pushed onto
   `fetchQueue[tid]`.

7. **Delayed commit tracking**: `delayedCommit[tid]` is set to
   `instruction->isDelayedCommit()` to gate interrupt handling.

The resulting `DynInst` carries the fields listed in Section 3.3.

### 2.6 Sequence Number Assignment

Sequence numbers are assigned sequentially per instruction via a single global
counter (`cpu->getAndIncrementInstSeq()`). Each call returns a unique 64-bit
`InstSeqNum`. Key properties:

- **Monotonically increasing** across all threads (SMT-shared counter).
- **Non-speculative assignment**: Sequence numbers are assigned at fetch time,
  before the instruction is known to be on the correct path. Squashed
  instructions retain their sequence numbers; the `doneSeqNum` signal from
  Commit tells downstream stages which sequence numbers are the latest
  non-squashed.
- **Width**: 64 bits in gem5 (`uint64_t`). A hardware implementation should
  size this to at least 48 bits to avoid wrapping in reasonable time.

### 2.7 Fetch Queue Buffering

The per-thread `fetchQueue[MaxThreads]` is a FIFO buffer (gem5:
`std::deque<DynInstPtr>`) that decouples fetch output from decode consumption:

- **Enqueue**: `buildInst()` pushes instructions onto the back of the queue.
  The queue is bounded by `fetchQueueSize` (asserted at enqueue time).

- **Dequeue**: In `tick()`, up to `decodeWidth` instructions are drained from
  the front of the fetch queues into the `toDecode` TimeBuffer. Drain order
  is round-robin across active, non-stalled threads (random starting thread
  each cycle).

- **Depth**: In gem5, the `std::deque` has no hard size limit beyond the
  `fetchQueueSize` parameter. A hardware implementation should size the
  buffer to at least `2 × MaxWidth` entries to absorb decode stalls without
  stalling fetch. Typical values: 8–16 entries per thread.

- **Squash behavior**: When a squash occurs (`doSquash()`), the entire
  `fetchQueue[tid]` is cleared immediately.

- **Decode backpressure**: When Decode signals `decodeBlock[tid]` via the
  backward bus, Fetch sets `stalls[tid].decode = true` and stops draining
  that thread's queue. When `decodeUnblock[tid]` arrives, the stall is
  cleared. Note: the decode stall does **not** prevent Fetch from continuing
  to fill the fetchQueue — it only stops the drain to the TimeBuffer.

### 2.8 Instruction Width Handling and Loop Termination

The instruction extraction loop terminates when any of the following conditions
is met:

| Condition | Description |
|-----------|-------------|
| `numInst >= fetchWidth` | Fetch bandwidth limit reached for this cycle. |
| `fetchQueue[tid].size() >= fetchQueueSize` | Output buffer full. |
| `predictedBranch = true` | A predicted-taken branch was encountered (from `this_pc.branching()` or `bac->updatePC()`). |
| `quiesce = true` | A quiesce instruction was detected; thread enters `QuiescePending`. |
| Fetch buffer exhausted | `blkOffset >= numInsts`; the fetch buffer segment has been fully consumed. |
| FTQ exhausted (decoupled) | The current fetch target range is exceeded and no more FTQ entries are available or bandwidth limits (`maxFTPerCycle`, `maxTakenPredPerCycle`) are reached. |
| I-cache miss | The fetch buffer is invalid or points to a different cache block, requiring a new I-cache access. |
| Interrupt pending | `checkInterrupt(pc)` returns true and `delayedCommit[tid]` is false. |

The inner extraction loop (micro-op extraction from a macro-op or ROM) is
additionally bounded by `(curMacroop || dec_ptr->instReady())`.

### 2.9 `bacResteer()` Mechanism

`bacResteer()` redirects the BAC stage after a misprediction or PC mismatch:

```cpp
void Fetch::bacResteer(const PCStateBase &new_pc, ThreadID tid)
{
    toBAC->fetchInfo[tid].squash = true;
    set(toBAC->fetchInfo[tid].nextPC, new_pc);
    ftq->invalidate(tid);
}
```

This method:
1. Sets `toBAC->fetchInfo[tid].squash = true` on the backward time buffer
   (wire index 0, same-cycle delivery to BAC — no delay).
   Maps to the top-level spec signal `bc_fetch_squash[MaxThreads]`
   (Section 3.2.1).
2. Writes the corrected `nextPC` to `toBAC->fetchInfo[tid].nextPC`.
   Maps to the top-level spec signal `bc_fetch_next_pc[MaxThreads]`
   (Section 3.2.1).
3. Invalidates the FTQ for this thread, flushing stale fetch targets.

**Trigger conditions:**
- PC falls outside the current fetch target range (decoupled mode).
- `ftq->popHead(tid)` returns false (BPU mispredict detected).
- Decode-detected squash (from `squashFromDecode()`, which calls
  `doSquash()` then `bacResteer()` indirectly via the decode squash path).

> **HW Design Note:** The `bacResteer()` path is distinct from the
> Commit-originated squash path. Commit writes its own squash signals
> (`CommitComm.squash`, `CommitComm.pc`) which BAC also consumes. The
> Fetch-originated squash is a same-cycle redirect within the frontend.

### 2.10 SMT Fetch Policies

When `numThreads > 1`, Fetch selects the thread to fetch each cycle via
`getFetchingThread()` ([fetch.cc:1440](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1440)):

| Policy | Selection Logic | Status |
|--------|----------------|--------|
| `RoundRobin` | Rotate through `priorityList`; select the first thread in `Running`, `IcacheAccessComplete`, or `Idle` status. Move it to the back of the list. | Implemented (default) |
| `IQCount` | Select the thread with the fewest entries in the Issue Queue (read from `fromIEW->iewInfo[tid].iqCount`). | Implemented |
| `LSQCount` | Select the thread with the fewest entries in the Load/Store Queue (read from `fromIEW->iewInfo[tid].ldstqCount`). | Implemented |
| `Branch` | Favor the thread with the fewest branches. | **Unimplemented** — panics at runtime ([fetch.cc:1569](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1569)). |

All policies filter candidates to threads in `Running`, `IcacheAccessComplete`,
or `Idle` status. If no eligible thread exists, `InvalidThreadID` is returned
and the `fetch()` call is skipped.

For **single-threaded** mode (`numThreads == 1`), the policy is bypassed:
the single active thread is returned if it is in `Running`, `IcacheAccessComplete`,
or `Idle`.

The `priorityList` is maintained as a doubly-linked list (`std::list<ThreadID>`).
Threads are added at initialization and removed via `deactivateThread()`.

> **HW Design Note:** A hardware implementation should support at least
> `RoundRobin` and make the fetch policy configurable. `IQCount` and
> `LSQCount` require the backward bus to carry per-thread resource counts
> from IEW (see `fromIEW->iewInfo[tid].iqCount` and
> `fromIEW->iewInfo[tid].ldstqCount`).

### 2.11 Squash Handling

Fetch handles squashes from two sources:

**Commit-originated squash** (`squashFromCommit()`):
- Triggered by `fromCommit->commitInfo[tid].squash` in `checkSignalsAndUpdate()`.
- Calls `doSquash(new_pc, squashInst, tid)` then
  `cpu->removeInstsNotInROB(tid)`.

**Decode-originated squash** (`squashFromDecode()`):
- Triggered by `fromDecode->decodeInfo[tid].squash` in
  `checkSignalsAndUpdate()` (only if not already squashing).
- Calls `doSquash(new_pc, squashInst, tid)` then
  `cpu->removeInstsUntil(seq_num, tid)`.

**Common squash logic** (`doSquash()`, [fetch.cc:710](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L710)):
1. Set `pc[tid]` to the new PC.
2. Reset `fetchOffset[tid]` to 0.
3. Update `macroop[tid]` based on whether the squash instruction is a
   non-last micro-op at the same address.
4. Reset `decoder[tid]`.
5. If in `IcacheWaitResponse` or `ItlbWait`, null out `memReq[tid]` (the
   outstanding miss will be silently discarded when it returns).
6. If `retryTid == tid`, delete `retryPkt` and clear `retryTid` to
   `InvalidThreadID`. **Note:** `cacheBlocked` is **not** cleared here — it
   remains set until `recvReqRetry()` fires and finds `retryPkt == NULL`
   (at which point it clears `cacheBlocked`). This ensures the I-cache
   port remains quiescent until the retry callback arrives.
7. Set `fetchStatus[tid] = Squashing`.
8. Clear `fetchQueue[tid]`.
9. Set `delayedCommit[tid] = true` (conservative — prevents interrupt
   handling during squash recovery).

**Decode-block/unblock** (non-squash backpressure):
- `fromDecode->decodeBlock[tid]` sets `stalls[tid].decode = true`.
- `fromDecode->decodeUnblock[tid]` clears `stalls[tid].decode`.
- These only affect the fetchQueue drain (Section 2.7), not the fetch loop.

### 2.12 Pipelined I-Cache Access

To hide I-cache latency, Fetch can issue a **pipelined (prefetch) I-cache
access** for the next fetch buffer segment on the same cycle the current
buffer is exhausted:

- After the instruction extraction loop completes, if the next instruction's
  fetch buffer address (`fetchBufferBlockPC`) differs from the current buffer's
  address (`fetchBufferPC[tid]`), `issuePipelinedIfetch[tid]` is set true.
- At the end of `tick()`, for each thread with `issuePipelinedIfetch` set,
  `pipelineIcacheAccesses()` is called to issue the next I-cache request
  (subject to the same `cacheBlocked` / interrupt guard checks as
  `fetchCacheLine()`).
- The pipelined access is suppressed if the thread is in `IcacheWaitResponse`,
  `ItlbWait`, `FtqWait`, `IcacheWaitRetry`, or `QuiescePending`, or if
  there is a pending macro-op (`curMacroop`), or if the current PC is in
  micro-op ROM (`isRomMicroPC(this_pc.microPC())`).

### 2.13 Fault Handling

Faults detected during translation (ITLB page faults, access violations) are
communicated through the pipeline via **instruction objects**, not sideband
signals:

1. A NOP `DynInst` is created with `instruction->fault = fault`.
2. The NOP is marked with `instruction->setNotAnInst()` and
   `instruction->setPredTarg(fetch_pc)`.
3. The NOP is pushed onto `fetchQueue[tid]` and flows through Decode →
   Rename → IEW → Commit, where the fault is eventually handled.
4. The thread enters `TrapPending` and stalls until Commit processes the
   fault (or a squash redirects it).

If the fetchQueue is full when the fault occurs, `finishTranslationEvent`
delays fault injection by one cycle (scheduled via the event queue).

---

## 3. Interfaces

### 3.1 FTQ → Fetch: `ftq_to_fetch`

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_entries[MaxWidth]` | Struct | Array of FTQ entries (start_pc, end_pc, pred_target, is_branch, taken, hist) |
| `ftq_entry_count` | log2(MaxWidth+1) | Number of valid entries this cycle |
| `ftq_empty` | 1 | FTQ is empty (stall fetch) |
| `ftq_full[MaxThreads]` | MaxThreads | FTQ is full — back-pressure signal to BAC |

> In gem5, this interface is mediated through the `FTQ` object methods
> (`isHeadReady()`, `readHead()`, `popHead()`, `isEmpty()`, `isFull()`,
> `invalidate()`). A hardware implementation should expose these as
> synchronous read/write ports on the FTQ SRAM.

### 3.2 Fetch → Decode: `fetch_to_decode`

*(Replaces gem5 `TimeBuffer<FetchStruct>`)*

| Signal | Width | Description |
|--------|-------|-------------|
| `fd_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `fd_insts[MaxWidth]` | DynInstWidth | Dynamic instruction data (seqNum, PC, staticInst, etc.) |
| `fd_size` | log2(MaxWidth+1) | Number of valid instructions |
| `fd_fetch_fault` | FaultWidth | Fault encountered during fetch |
| `fd_fault_seqnum` | SeqNumWidth | Sequence number of faulting instruction |

> **Note:** In gem5, faults are embedded in the instruction object
> (`instruction->fault`), not in sideband signals. The `FetchStruct`
> declares `fetchFault`/`fetchFaultSN`/`clearFetchFault` fields, but these
> are **dead code** — never written or read by any pipeline stage. A
> hardware implementation may choose either approach (sideband or embedded).
> The `fd_valid[MaxWidth]` per-instruction valid signals are a **HW deviation**
> from gem5's `size`-only approach.

### 3.3 Fetch → Decode: `fd_insts` DynInst Fields

Carried in `fetch_to_decode`. Fields set by Fetch at instruction creation
time (see [buildInst](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1005)).

| Signal | Width | Description | Set by |
|--------|-------|-------------|--------|
| `fd_inst_seqnum` | SeqNumWidth | Global instruction sequence number | Fetch |
| `fd_inst_tid` | ThreadIdWidth | Thread ID | Fetch |
| `fd_inst_pc` | AddrWidth | Instruction PC address | Fetch |
| `fd_inst_pred_pc` | AddrWidth | Predicted next PC (for branches) | Fetch |
| `fd_inst_is_macroop` | 1 | Part of a macro-op sequence (derived from `staticInst->isMacroop()`) | Fetch |
| `fd_inst_static_opcode` | OpcodeWidth | Static instruction info / opcode derived from `staticInst` | Fetch |
| `fd_inst_num_srcs` | log2(MaxSrcRegs+1) | Number of source registers | Fetch |
| `fd_inst_num_dests` | log2(MaxDestRegs+1) | Number of destination registers | Fetch |
| `fd_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register indices (allocated from `staticInst` at Fetch; flattened at Rename) | Fetch |
| `fd_inst_is_nop` | 1 | Instruction is a NOP (derived from `staticInst->isNop()`) | Fetch |

### 3.4 Fetch ↔ ITLB

#### Fetch → ITLB (request)

| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_req_valid` | 1 | Translation request valid |
| `itlb_req_vaddr` | AddrWidth | Virtual address to translate |
| `itlb_req_tid` | ThreadIdWidth | Thread ID |
| `itlb_req_mode` | 2 | Access mode (Execute=0, Read=1, Write=2) |

#### ITLB → Fetch (response)

| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_resp_valid` | 1 | Translation complete |
| `itlb_resp_paddr` | AddrWidth | Translated physical address |
| `itlb_resp_fault` | FaultWidth | Translation fault (if any) |

> In gem5, translation is asynchronous via `BaseMMU::Translation` callback.
> The `FetchTranslation` callback calls `finishTranslation(fault, req)` and
> self-deletes. A hardware model should enforce that the ITLB response arrives
> within a bounded number of cycles (typically 1 for a TLB hit, 10+ for a
> page table walk).

### 3.5 Fetch ↔ I-Cache

#### Fetch → I-Cache (request)

| Signal | Width | Description |
|--------|-------|-------------|
| `icache_req_valid` | 1 | Cache request valid |
| `icache_req_paddr` | AddrWidth | Physical address (post-ITLB translation) |
| `icache_req_tid` | ThreadIdWidth | Thread ID |

#### I-Cache → Fetch (response)

| Signal | Width | Description |
|--------|-------|-------------|
| `icache_resp_valid` | 1 | Cache line data valid |
| `icache_resp_data` | CacheLineWidth | Cache line data |
| `icache_resp_retry` | 1 | Cache NACK — retry request later (cache out of MSHRs/ports) |

> In gem5, the I-cache is accessed via a `RequestPort` (`IcachePort`) with
> `sendTimingReq()`, `recvTimingResp()`, and `recvReqRetry()` methods. The
> retry mechanism is used when the cache NACKs a request (out of MSHRs).
> A hardware implementation should model the NACK as `icache_resp_retry`
> and the Fetch stage must hold the request until a retry is granted.

### 3.6 Backward Bus Signals Consumed by Fetch

Fetch reads the following signals from the backward time buffer. Signal
origins are annotated: *F = Fetch, C = Commit, D = Decode, I = IEW.

| Signal | Width | Source | Description |
|--------|-------|--------|-------------|
| `bc_commit_pc[MaxThreads]` | PCStateWidth | Commit (*C) | Corrected next PC after mispredict/squash |
| `bc_squash_inst[MaxThreads]` | SquashInfoWidth | Commit (*C) | Instruction causing non-mispredict squash (trap, TC write). Squashing instruction is **included** in the squash (`includeSquashInst = true`) |
| `bc_mispredict_inst[MaxThreads]` | BranchInfoWidth | Commit (*C) | Branch instruction that mispredicted. Mispredicting branch is **excluded** from squash (`includeSquashInst = false`) |
| `bc_done_seqnum[MaxThreads]` | SeqNumWidth | Commit (*C) | Latest retired/squashed seqNum |
| `bc_branch_taken[MaxThreads]` | MaxThreads | Commit (*C) | Branch actually taken (valid with branch mispredict squash) |
| `bc_interrupt_pending[MaxThreads]` | MaxThreads | Commit (*C) | Interrupt pending signal |
| `bc_clear_interrupt[MaxThreads]` | MaxThreads | Commit (*C) | Clear pending interrupt |
| `bc_trap_pending[MaxThreads]` | MaxThreads | Commit (*C) | Trap is pending; sets `fetchStatus[tid] = TrapPending` |
| `bc_decode_squash_to_fetch[MaxThreads]` | MaxThreads | Decode (*D) | Decode-detected squash (redirects Fetch) |
| `bc_decode_squash_inst_to_fetch[MaxThreads]` | DynInstWidth | Decode (*D) | Decode squash-causing instruction |
| `bc_decode_branch_mispredict_to_fetch[MaxThreads]` | MaxThreads | Decode (*D) | Decode-detected branch mispredict flag (consumed by BAC for BPU recovery) |
| `bc_decode_branch_taken_to_fetch[MaxThreads]` | MaxThreads | Decode (*D) | Decode-detected branch taken flag (consumed by BAC for BPU update) |
| `bc_decode_done_seqnum_to_fetch[MaxThreads]` | SeqNumWidth | Decode (*D) | SeqNum of decode-squashed instruction (consumed by BAC) |
| `bc_decode_next_pc[MaxThreads]` | PCStateWidth | Decode (*D) | Corrected PC from decode mispredict |
| `bc_decode_block_to_fetch[MaxThreads]` | MaxThreads | Decode (*D) | Decode signals Fetch to stop draining fetchQueue |
| `bc_decode_unblock_to_fetch[MaxThreads]` | MaxThreads | Decode (*D) | Decode signals Fetch to resume draining fetchQueue |

**Fetch's processing priority in `checkSignalsAndUpdate()`:**

1. **Decode block/unblock** — updates `stalls[tid].decode` (always processed,
   not gated by status).
2. **Commit squash** — highest priority squash. Triggers
   `squashFromCommit()`. Returns immediately.
3. **Commit trap pending** — sets `fetchStatus[tid] = TrapPending`. Returns.
4. **Decode squash** — triggers `squashFromDecode()` unless already
   squashing. Returns.
5. **Drain stall check** — if `checkStall(tid)` and the thread is not in
   `IcacheWaitResponse`, `IcacheWaitRetry`, `ItlbWait`, `FtqWait`, or
   `QuiescePending`, transitions to `Blocked`.
6. **Blocked/Squashing → Running** — if no squash/block signal, transitions
   to `Running` (or `FtqWait` if FTQ is empty in decoupled mode).
7. **FtqWait → Running** — if FTQ becomes non-empty.

### 3.7 BPU Placeholder Signals (BAC → BPU)

> **Note:** These signals are produced by **BAC** (not Fetch) and consumed by
> the BPU. They are listed here because they are triggered indirectly by
> Fetch via `bac->updatePC()` during the instruction extraction loop. The
> BAC block spec (Section 3.4) is authoritative for these signals.

BAC uses the following signals to interact with the BPU for branch history
management when a branch instruction was **not detected by the BTB**
(BTB miss path in `BAC::updatePreDecode()`):

| Signal | Width | Direction | Description | gem5 Method |
|--------|-------|-----------|-------------|-------------|
| `bpu_placeholder_valid` | 1 | BAC→BPU | Allocate a placeholder history entry for a BTB-miss branch | `branchPlaceholder(tid, pc, uncond, bpHistory)` at [bpred_unit.cc:618](file:///home/cp/gem5/src/cpu/pred/bpred_unit.cc#L618) |
| `bpu_placeholder_pc` | AddrWidth | BAC→BPU | PC of the branch instruction | `branchPlaceholder()` parameter |
| `bpu_placeholder_is_uncond` | 1 | BAC→BPU | Whether the instruction is unconditional control | `branchPlaceholder()` parameter |

> In gem5, `bac->updatePC()` is called per instruction during the fetch loop.
> For branch instructions, BAC checks the BTB. If the BTB has no entry for
> the branch (BTB miss), BAC creates a dummy `PredictorHistory` and calls
> `bpu->branchPlaceholder()` to allocate a placeholder in the BPU's
> speculative history, assuming the branch is not-taken. If the branch turns
> out to be taken, the normal squash mechanism will correct the history.
> For non-branch instructions, `bac->updatePC()` simply advances the PC
> via `staticInst->advancePC()` without interacting with the BPU.
> A hardware implementation should model the placeholder as a signal from
> BAC to the BPU only on BTB-miss branches.

---

## 4. Timing

### 4.1 I-Cache Hit/Miss Latency

| Event | Latency | Notes |
|-------|---------|-------|
| I-cache hit | 1–3 cycles | Depends on cache configuration (L1I hit latency). Fetch transitions: `Running` → `IcacheWaitResponse` → `IcacheAccessComplete` → `Running`. |
| I-cache miss (MSHR available) | Variable | Fetch transitions to `IcacheWaitResponse` and stalls until `processCacheCompletion()` is called. Typical: 10–40 cycles depending on L2/L3 latency. |
| I-cache NACK (MSHR full) | 0 cycles (same cycle NACK) | `sendTimingReq()` returns false. Thread enters `IcacheWaitRetry`, `cacheBlocked` set. Retry occurs when `recvReqRetry()` fires. |
| I-cache miss (pipelined prefetch) | Same as above | Prefetched on the cycle the current buffer is exhausted; hidden if the next buffer access hits. |

### 4.2 ITLB Latency

| Event | Latency | Notes |
|-------|---------|-------|
| ITLB hit | 1 cycle | `translateTiming()` callback fires same or next cycle. |
| ITLB miss (page table walk) | Variable | Multi-cycle (typically 5–30+ cycles). Fetch stalls in `ItlbWait`. |
| ITLB fault | 1+ cycle | Fault is returned immediately; Fetch creates a fault-carrying NOP and enters `TrapPending`. |

### 4.3 Fetch Queue Drain Timing

| Parameter | Value | Notes |
|-----------|-------|-------|
| Drain rate | Up to `decodeWidth` per cycle | Drained from fetchQueue to `toDecode` TimeBuffer in `tick()`. |
| Drain policy | Round-robin across active, non-stalled threads | Random starting thread each cycle (fairness). |
| Backpressure | `decodeBlock[tid]` / `decodeUnblock[tid]` | When Decode's skid buffer is full, it signals block; unblock arrives when the skid buffer drains. |
| Minimum buffer depth | `2 × MaxWidth` entries per thread | Recommended to absorb decode stalls without stalling fetch. |

### 4.4 Pipelined I-Cache Prefetch

When the fetch buffer boundary is crossed and the next buffer segment is not
already cached in `fetchBuffer[tid]`, a pipelined access is issued on the same
cycle at the end of `tick()`:

```
Cycle N:    [Fetch] Extracts last instruction from buffer B0
            [Fetch] Sets issuePipelinedIfetch[tid] = true
            [Fetch] Calls pipelineIcacheAccesses(tid)
                → Issues I-cache request for buffer B1

Cycle N+1:  [I-Cache] May still be processing B1 request
            [Fetch] Stalls (IcacheWaitResponse or ItlbWait)

Cycle N+K:  [I-Cache] Returns B1 data
            [Fetch] processCacheCompletion() populates fetchBuffer[tid]
            [Fetch] Resumes instruction extraction from B1
```

This overlapping is effective only when the next fetch buffer segment does not
require a macro-op continuation or ROM execution.

---

## 5. State Machine

### 5.1 Per-Thread Fetch FSM (12 States)

Each thread maintains an independent state in `fetchStatus[tid]`. The
following enumerates all 12 operational states (the gem5 `Fetching` state is
dead code and omitted):

```
                            +-----------+
                            |   Idle    |<------------------+
                            +-----+-----+                   |
                                  | thread activated        |
                                  v                         |
              +-------------------+-------------------+     |
              |                   |                   |     |
         +----v----+    +---------v--------+    +-----v-------+
         | Running  |--->| IcacheWaitResponse|    | Squashing   |
         +----+----+    +---------+--------+    +-----+-------+
              |                   |                   |
              | cache miss        | response          | squash done
              |                   v                   |
              |           +-------+----------+        |
              +---------->|IcacheAccessComplete|       |
              |           +------------------+        |
              |                                       |
              | ITLB request                          |
              +---->+--------+                         |
                    |ItlbWait|                         |
                    +---+----+                         |
                        |                              |
              fault     | translated                   |
              +---------+-------+                      |
              |                 |                      |
              v                 v                      |
      +----------+    +---------+-----------+          |
      |TrapPending|    | IcacheWaitRetry     |          |
      +----------+    +---------+-----------+          |
              ^                 | retry                |
              |                 v                      |
              |     +-----------+--------+             |
              +-----|    Blocked         |<------------+
                    +--------+----------+              |
                             |                         |
                    +--------v--------+                |
                    |  FtqWait        |                |
                    +-----------------+                |
                             |                         |
                    +--------v--------+                |
                    |  NoGoodAddr     |                |
                    +-----------------+                |
                             |                         |
                    +--------v--------+                |
                    | QuiescePending  |                |
                    +-----------------+                |
```

**State descriptions:**

| State | Encoding | Description |
|-------|----------|-------------|
| `Running` | 0 | Normal fetch operation. Instructions are being extracted from the fetch buffer and pushed to the fetchQueue. |
| `Idle` | 1 | Thread has no work. Transitions to `Running` when activated. |
| `Squashing` | 2 | Thread is being squashed/redirected. FetchQueue is cleared, decoder is reset. Transitions to `Running` (or `FtqWait`) on the next cycle when squash is resolved. |
| `Blocked` | 3 | Thread is blocked (drain stall from Commit). No instructions are drained from the fetchQueue. |
| `Fetching` | 4 | **Dead code** — declared in gem5 enum but never assigned or compared. Hardware should omit. |
| `TrapPending` | 5 | A fault is pending (ITLB fault or trap). Thread stalls until Commit handles the fault or a squash redirects it. |
| `QuiescePending` | 6 | A quiesce instruction was detected. Thread enters low-power state. Woken by `wakeFromQuiesce()`. |
| `ItlbWait` | 7 | ITLB translation in flight. No I-cache request can be issued until translation completes. |
| `IcacheWaitResponse` | 8 | I-cache request in flight. Thread stalls until `processCacheCompletion()` fires. |
| `IcacheWaitRetry` | 9 | I-cache NACK'd the request (MSHRs full). `cacheBlocked` is set. Thread stalls until `recvReqRetry()` fires. |
| `IcacheAccessComplete` | 10 | I-cache data is available in `fetchBuffer[tid]`. Transitions to `Running` at the start of the next `fetch()` call. |
| `FtqWait` | 11 | Waiting for FTQ to provide a fetch target (decoupled mode only). Transitions to `Running` when `ftq->isEmpty(tid)` becomes false. |
| `NoGoodAddr` | 12 | Translated physical address is outside physical memory. Thread stalls until a squash redirects it. |

### 5.2 State Transition Table

| Current State | Condition | Next State | Action |
|---------------|-----------|------------|--------|
| `Running` | I-cache buffer miss (fetch buffer invalid or different block) | `ItlbWait` | Issue `fetchCacheLine()` → ITLB translation |
| `Running` | ITLB translation succeeds, I-cache request sent | `IcacheWaitResponse` | `sendTimingReq()` |
| `Running` | ITLB translation succeeds, I-cache NACK | `IcacheWaitRetry` | Save `retryPkt`, set `cacheBlocked` |
| `Running` | ITLB translation fault | `TrapPending` | Create fault-carrying NOP DynInst |
| `Running` | Physical address out of range | `NoGoodAddr` | Warn and stall |
| `Running` | Quiesce instruction detected | `QuiescePending` | Halt fetch |
| `Running` | Commit squash arrives | `Squashing` | `doSquash()` + `squashFromCommit()` |
| `Running` | Decode squash arrives | `Squashing` | `doSquash()` + `squashFromDecode()` |
| `Running` | Drain stall | `Blocked` | `checkStall()` returns true |
| `IcacheWaitResponse` | `processCacheCompletion()` fires | `IcacheAccessComplete` (or `Blocked` if stalled) | Copy data to `fetchBuffer[tid]` |
| `IcacheWaitResponse` | Squash arrives | `Squashing` | `memReq[tid]` set to null (miss discarded) |
| `IcacheWaitRetry` | `recvReqRetry()` fires, request succeeds | `IcacheWaitResponse` | Re-send packet, clear `cacheBlocked` |
| `IcacheWaitRetry` | Squash arrives | `Squashing` | Delete `retryPkt`, clear `cacheBlocked` |
| `ItlbWait` | Translation callback fires | `IcacheWaitResponse` or `IcacheWaitRetry` or `TrapPending` or `NoGoodAddr` | Depends on fault/result |
| `ItlbWait` | Translation fault + fetchQueue full | `ItlbWait` (deferred) | `finishTranslationEvent` scheduled for next cycle; fault handling retried when queue has room |
| `ItlbWait` | Squash arrives | `Squashing` | `memReq[tid]` set to null (TLB result discarded) |
| `IcacheAccessComplete` | `fetch()` called | `Running` | Transition at start of fetch, data ready |
| `Squashing` | Next cycle, no squash/block signal | `Running` or `FtqWait` | `FtqWait` if FTQ is empty (decoupled mode) |
| `Blocked` | Drain stall released, squash/block cleared | `Running` or `FtqWait` | `FtqWait` if FTQ is empty (decoupled mode) |
| `FtqWait` | FTQ becomes non-empty | `Running` | `ftq->isEmpty(tid)` returns false |
| `TrapPending` | Commit squash arrives | `Squashing` | New squash overrides trap handling |
| `QuiescePending` | `wakeFromQuiesce()` called | `Running` | Thread resumes |
| `NoGoodAddr` | Squash arrives | `Squashing` | New PC redirect |
| `Idle` | Thread activated | `Running` | Via `clearStates()` or `resetStage()` |
| Any | Commit trap pending (`bc_trap_pending`) | `TrapPending` | Only if not already in a wait state |

### 5.3 Global Fetch Status

In addition to the per-thread `fetchStatus[tid]`, Fetch maintains a global
`FetchStatus` (`Active` or `Inactive`) used by the CPU's activity tracking:

| Status | Condition | Description |
|--------|-----------|-------------|
| `Active` | Any thread in `Running`, `Squashing`, or `IcacheAccessComplete` | Fetch stage has work to do; CPU should not deschedule. |
| `Inactive` | All threads in `Idle`, `Blocked`, `ItlbWait`, `IcacheWaitResponse`, `IcacheWaitRetry`, `FtqWait`, `NoGoodAddr`, `QuiescePending`, or `TrapPending` | Fetch stage has no immediate work; CPU may deschedule. |

`updateFetchStatus()` scans all active threads each cycle to determine the
global status. Transitions from `Inactive` to `Active` trigger
`cpu->activateStage(CPU::FetchIdx)`; reverse transitions trigger
`cpu->deactivateStage(CPU::FetchIdx)`.

---

## 6. Design Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `fetchWidth` | unsigned | 8 | Maximum number of instructions fetched per cycle (shared across all threads fetched that cycle via `numFetchingThreads`). Must be ≤ `MaxWidth`. |
| `decodeWidth` | unsigned | 8 | Maximum number of instructions drained from fetchQueue to decode per cycle. |
| `fetchQueueSize` | unsigned | 16 | Per-thread fetchQueue depth in instructions. Recommended: ≥ `2 × MaxWidth`. |
| `fetchBufferSize` | unsigned | ≤ cacheBlkSize | Size of the fetch buffer in bytes. Must be ≤ cache line size and cache line size must be a multiple of this. |
| `numThreads` | ThreadID | 1 | Number of hardware threads. Must be ≤ `MaxThreads`. |
| `numFetchingThreads` (`smtNumFetchingThreads`) | ThreadID | 1 | Number of threads fetched per cycle. |
| `fetchPolicy` (`smtFetchPolicy`) | SMTFetchPolicy | RoundRobin | SMT fetch arbitration policy. Options: `RoundRobin`, `IQCount`, `LSQCount`, `Branch` (unimplemented). |
| `decoupledFrontEnd` | bool | false | Enable decoupled front-end mode (FTQ-based). Not tested with `numThreads > 1`. |
| `decodeToFetchDelay` | Cycles | 1 | Delay for decode-to-fetch backward signal delivery in TimeBuffer. |
| `renameToFetchDelay` | Cycles | 1 | Delay for rename-to-fetch backward signal delivery. |
| `iewToFetchDelay` | Cycles | 1 | Delay for IEW-to-fetch backward signal delivery. |
| `commitToFetchDelay` | Cycles | 1 | Delay for commit-to-fetch backward signal delivery. |
| `maxFTPerCycle` | unsigned | 1 | Maximum fetch targets consumed from FTQ per cycle (decoupled mode). |
| `maxTakenPredPerCycle` | unsigned | 1 | Maximum taken predictions consumed per cycle (decoupled mode). |
| `instSize` | int | ISA-dependent | Size of one instruction in bytes (derived from `decoder->moreBytesSize()`). Fixed for fixed-width ISAs. |
| `cacheBlkSize` | Addr | CPU-configured | I-cache block size in bytes. Must be a multiple of `fetchBufferSize`. |
| `MaxWidth` | compile-time | 16 | Compiled maximum for `fetchWidth`/`decodeWidth` (limits.hh). |
| `MaxThreads` | compile-time | 8 | Compiled maximum for `numThreads` (limits.hh). |

---

## 7. gem5 Deviations

### 7.1 Dead Code Omissions

| Item | Location | Status | HW Impact |
|------|----------|--------|-----------|
| `Fetching` state | [fetch.hh:179](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L179) | Dead code: declared in `ThreadStatus` enum but never assigned to `fetchStatus[tid]` or compared in any conditional. | Omit from FSM. |
| `FetchComm.fetchInfo[tid].block` | [comm.hh:115-121](file:///home/cp/gem5/src/cpu/o3/comm.hh#L115-L121) | Dead code: the `block` field is nested inside `FetchComm` but Fetch never reads or writes it. Fetch uses `TimeStruct.decodeBlock` instead. | Use `decodeBlock`/`decodeUnblock` from `TimeStruct`. |
| `FetchStruct.fetchFault` / `fetchFaultSN` / `clearFetchFault` | [comm.hh:67-69](file:///home/cp/gem5/src/cpu/o3/comm.hh#L67-L69) | Dead code: declared in `FetchStruct` but never written by Fetch or read by Decode. Faults are carried by the instruction object (`instruction->fault`). | Either embed fault in instruction data (gem5-style) or use sideband `fd_fetch_fault`/`fd_fault_seqnum` signals (spec-style). |
| `branchCount()` policy | [fetch.cc:1567-1571](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1567-L1571) | Unimplemented: panics at runtime. | Do not implement unless extending the design. |

### 7.2 Structural Differences

| Aspect | gem5 | This Spec / HW Recommendation |
|--------|------|-------------------------------|
| Fault communication | Faults embedded in `DynInst` objects (`instruction->fault`). No sideband signals. | Sideband signals (`fd_fetch_fault`, `fd_fault_seqnum`) **or** embedded in instruction data — both equivalent. |
| Per-instruction valid | `FetchStruct.size` (single int) counts valid instructions. | `fd_valid[MaxWidth]` per-instruction valid bits — more natural for hardware multiplexing. |
| fetchQueue buffering | `std::deque<DynInstPtr>` with no hard size limit (bounded by `fetchQueueSize` parameter). | Sized FIFO buffer with explicit depth (`FetchQueueDepth`). Minimum `2 × MaxWidth`. |
| TimeBuffer communication | gem5 uses `TimeBuffer` with `getWire(delay)` for pipeline register modeling. | Direct register / valid-ready handshake between stages. |
| Single outstanding miss | Global `bool cacheBlocked` across all threads. | May be relaxed to per-thread or counter-based credit system. |
| ITLB model | Asynchronous `translateTiming()` + callback. | Request/response handshake with bounded latency. |
| Sequence number allocation | `cpu->getAndIncrementInstSeq()` — global atomic increment. | Single global counter, monotonically increasing, sized ≥ 48 bits. |
| Instruction size | `decoder->moreBytesSize()` — ISA-dependent constant. | Must be factored into fetch buffer indexing and alignment logic. |
| `decodeToFetchDelay` etc. | Configurable pipeline register delay in TimeBuffer cycles. | Typically 1 cycle in hardware; configurable for timing exploration. |
| SMT `priorityList` | `std::list<ThreadID>` with erase/push_back. | Hardware priority encoder or round-robin arbiter. |
