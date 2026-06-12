# Fetch Block — Detailed Specification

> **Parent document:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md)
> **Related specs:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md) (frontend subsystem overview, StorageManager, squash flow), [BAC_Block_Spec.md](BAC_Block_Spec.md) (BAC stage, fetch target generation, pre-decode reconciliation), [BPredUnit_Block_Spec.md](BPredUnit_Block_Spec.md) (BPU sub-predictor architecture, prediction/squash algorithms), [FTQ_Block_Spec.md](FTQ_Block_Spec.md) (FTQ entry structure, popHead semantics)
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
   - 2.3a [ITLB Miss: Consolidated Timeline](#23a-itlb-miss-consolidated-timeline)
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
   - 2.14 [Micro-op ROM (`inRom`) Handling](#214-micro-op-rom-inrom-handling)
   - 2.15 [`newMacro` Flag and Macroop Transition Logic](#215-newmacro-flag-and-macroop-transition-logic)
   - 2.16 [`curFT` Lifecycle in the Fetch Loop](#216-curft-lifecycle-in-the-fetch-loop)
   - 2.17 [`fetchOffset` / `pcOffset` Semantics](#217-fetchoffset--pcoffset-semantics)
   - 2.18 [`blkOffset` and `numInsts` Calculations](#218-blkoffset-and-numinsts-calculations)
   - 2.19 [Drain Stall Mechanism](#219-drain-stall-mechanism)
   - 2.20 [`tick()` Orchestration and Output Structure Management](#220-tick-orchestration-and-output-structure-management)
   - 2.21 [Hardware Implementation Guide for the Fetch Loop](#221-hardware-implementation-guide-for-the-fetch-loop)
   - 2.22 [I-Cache Miss and Back-Pressure: Consolidated Timeline](#222-i-cache-miss-and-back-pressure-consolidated-timeline)
   - 2.23 [Fetch Bandwidth Limitation Under Branch Prediction](#223-fetch-bandwidth-limitation-under-branch-prediction)
   - 2.24 [Fetch Redirect: Consolidated Timeline](#224-fetch-redirect-consolidated-timeline)
3. [Interfaces](#3-interfaces)
   - 3.1 [FTQ → Fetch: `ftq_to_fetch`](#31-ftq--fetch-ftq_to_fetch)
   - 3.1a [Fetch → FTQ: `pop_head` Interface (Dequeue Control)](#31a-fetch--ftq-pop_head-interface-dequeue-control)
   - 3.2 [Fetch → Decode: `fetch_to_decode`](#32-fetch--decode-fetch_to_decode)
   - 3.3 [Fetch → Decode: `fd_insts` DynInst Fields](#33-fetch--decode-fd_insts-dyninst-fields)
   - 3.4 [Fetch ↔ ITLB](#34-fetch--itlb)
   - 3.5 [Fetch ↔ I-Cache](#35-fetch--i-cache)
   - 3.6 [Backward Bus Signals Consumed by Fetch](#36-backward-bus-signals-consumed-by-fetch)
   - 3.7 [Fetch → BAC: `fetch_to_bac` Backward Bus Signals](#37-fetch--bac-fetch_to_bac-backward-bus-signals)
   - 3.8 [BPU Interaction During `updatePreDecode()`](#38-bpu-interaction-during-updatepredecode-bac--bpu)
   - 3.9 [Internal Interface: Fetch → BAC (`bac->updatePC()`)](#39-internal-interface-fetch--bac-bacupdatepc)
4. [Timing](#4-timing)
   - 4.1 [I-Cache Hit/Miss Latency](#41-i-cache-hitmiss-latency)
   - 4.1a [Fetch Stage Pipeline Diagram](#41a-fetch-stage-pipeline-diagram)
   - 4.2 [ITLB Latency](#42-itlb-latency)
   - 4.3 [Fetch Queue Drain Timing](#43-fetch-queue-drain-timing)
   - 4.4 [Pipelined I-Cache Prefetch](#44-pipelined-i-cache-prefetch)
   - 4.5 [Backward Bus Signal Timing Classification](#45-backward-bus-signal-timing-classification)
5. [State Machine](#5-state-machine)
   - 5.1 [Per-Thread Fetch FSM (12 States)](#51-per-thread-fetch-fsm-12-states)
   - 5.2 [State Transition Table](#52-state-transition-table)
   - 5.3 [Global Fetch Status](#53-global-fetch-status)
   - 5.4 [Reset and Initialization Sequence](#54-reset-and-initialization-sequence)
6. [Design Parameters](#6-design-parameters)
7. [gem5 Deviations](#7-gem5-deviations)
   - 7.1 [Dead Code Omissions](#71-dead-code-omissions)
   - 7.2 [Structural Differences](#72-structural-differences)
8. [PyMTL3 CL Implementation Design Choices](#8-pymtl3-cl-implementation-design-choices)
9. [Review Issue Resolutions](#9-review-issue-resolutions)

---

## 1. Block Overview

The **Fetch** block sits between the Branch Address Calculator (BAC) / Fetch
Target Queue (FTQ) and the Decode stage. It operates in **decoupled front-end
mode only** — Fetch consumes FTQ entries to obtain fetch targets and drive
I-cache access and instruction pre-decode. Coupled mode is eliminated in the
new scheme (see Frontend Block Spec Section 6.6). Its primary responsibilities
are:

1. **Consume FTQ entries** to obtain fetch targets — start PC, end PC,
   predicted target, and branch history metadata. Each FTQ entry carries a
   `bb_idx` (universal checkpoint index) and a `bpu_history_valid` flag that
   gates `popHead()` (see Section 3.1a).

2. **Access the I-Cache and ITLB** to fetch instruction bytes for the current
   fetch target. In gem5, a global `cacheBlocked` flag enforces a single
   outstanding I-cache miss across all threads — this is a **mandatory
   deviation for SMT hardware implementations**, which must use per-thread
   miss tracking instead (see Section 2.2 and Section 7.2).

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

7. **Signal BAC to re-steer** (`bacResteer()`) on popHead failure (BPU
   history not yet reconciled), PC out-of-range, or decode-detected
   squashes, writing the squash and nextPC into the backward time buffer.

```
                +--------+     ftq_to_fetch      +---------+
     BAC / FTQ  |        | =====================> |         |  fetch_to_decode
                 | FTQ    |                        |  Fetch  | ===============> Decode
                 +--------+                        |         |
                                      ITLB req/resp |         |  backward bus
                                     <=============>|         |-------------> BAC
                                    I-Cache req/resp|         |
                                     <=============>|         |
                                                   +---------+
```

> **Decoupled-only design note:** In the new scheme, the front-end operates
> exclusively in decoupled mode. The FTQ is always active — Fetch consumes
> entries via `readHead()`/`popHead()` and the PC is always derived from FTQ
> entry ranges. The gem5 `decoupledFrontEnd` configuration parameter and all
> coupled-mode bypass logic (`ftqReady()` unconditionally returning true,
> `curFT->inRange()` guarded by `decoupledFrontEnd`, BAC driving the PC
> directly) are eliminated. See Frontend Block Spec Section 6.6 for the
> complete list of eliminated interfaces and the rationale.

---

## 2. Detailed Functionality

### 2.1 FTQ Consumption and Fetch Target Processing

The FTQ provides fetch targets to Fetch. Each fetch target defines a contiguous
PC range (`start_pc` to `end_pc`) along with prediction metadata. Fetch consumes
these targets sequentially:

1. **FTQ readiness check** (`ftqReady()`): If `ftq->isHeadReady(tid)` returns
   false, the thread transitions to `FtqWait` and stalls until the FTQ head
   becomes valid. Note: `isHeadReady()` checks whether the head entry is valid
   and ready for consumption; `isReady()` (used inside the inner fetch loop)
   additionally checks whether the FTQ has any valid entries at all. A hardware
   implementation should expose `isHeadReady()` as the primary readiness signal
   and `isReady()` as a secondary any-valid signal. **Important:** The outer-loop
   gate uses `isHeadReady()` (head entry valid and ready), while the inner-loop
   mid-fetch check uses `isReady()` (any entry valid) at
   [fetch.cc:1201](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1201) to abort
   iteration when the FTQ becomes invalid mid-fetch (e.g., due to a concurrent
   invalidation). A hardware implementation must distinguish these two checks:
   `isHeadReady()` gates entry into the fetch loop; `isReady()` gates continued
   iteration within the loop.

2. **Range check**: After reading the FTQ head (`ftq->readHead(tid)`), Fetch
   verifies that the current PC falls within the fetch target's range via
   `curFT->inRange(this_pc.instAddr())`. If the PC is outside the range, Fetch
   calls `bacResteer(this_pc, tid)` to redirect BAC and stalls with
   `FtqWait` status. The `FtqWait` state increments the `FtqWait` stat counter
   each cycle the thread spends waiting.

3. **Fetch target consumption**: When the current fetch target is exhausted
   (PC exceeds the target range), Fetch pops the FTQ head via
   `ftq->popHead(tid)` and reads the next target. This is bounded by two
   bandwidth limits per cycle:
   - `maxFTPerCycle` — maximum fetch targets consumed per cycle.
   - `maxTakenPredPerCycle` — maximum taken predictions per cycle.

4. **PopHead failure detection**: If `ftq->popHead(tid)` returns false, the
   head FTQ entry has `bpu_history_valid = True`, meaning the BPU history for
   that entry has not yet been reconciled via `updatePreDecode()` (see Frontend
   Block Spec Section 3.5.1, squash type 3). This is **not** a mispredict —
   it is a Fetch resteer that triggers BAC to perform `squashBpuHistories()` and
   `ftq.squash(tid)` without a corrective `bpu.squash()` call. Fetch calls
   `bacResteer()` to redirect BAC.

> **HW Design Note:** A hardware implementation should model the FTQ as a
> **linked-list StorageManager** (see Frontend Block Spec Section 2.2).
> The FTQ is one of five storage structures sharing the same linked-list
> management scheme with per-thread `head`/`tail` pointers and `next` links.
> The `isHeadReady()` check corresponds to a single-cycle `valid[head[tid]]`
> read; the `popHead()` corresponds to a `release_head(tid)` operation
> (advancing the head pointer and clearing the valid bit). On squash, the
> FTQ is cleared via `ftq.squash(tid)` which resets the linked list for
> that thread.
>
> **Key FTQ entry fields in the new scheme:** Each FTQ entry carries a
> `bb_idx` (BasicBlockIdxWidth, typically 8 bits) — the universal checkpoint
> index across all five StorageManager structures. This index is allocated at
> prediction time and enables O(1) squash via `squash_to(tid, bb_idx)` instead
> of per-entry seqnum comparison. The `bpu_history_valid` flag (1 bit) indicates
> whether the `bb_idx` checkpoint is still attached (not yet reconciled by
> `updatePreDecode()`). When `bpu_history_valid = True` on the head entry,
> `popHead()` fails, triggering `bacResteer()`. See Frontend Block Spec
> Section 3.1 for the `bb_idx` lifecycle and Section 3.5.2 for the
> `squashBpuHistories()` bulk squash mechanism.

### 2.2 I-Cache Access Flow

The I-cache access follows a request/response protocol. In gem5, a global
`cacheBlocked` flag enforces a **single outstanding miss** constraint across
all threads. This is a **mandatory deviation for SMT hardware implementations** —
the global flag must be replaced with per-thread miss tracking (see Section 7.2):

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
   - **`fetchBufferPC`/`fetchBufferValid` update timing**: `fetchBufferPC[tid]`
     is set to the fetch buffer block PC at translation completion time (before
     the I-cache request is sent). `fetchBufferValid[tid]` is set to `false`
     at this point. It is set to `true` only when `processCacheCompletion()`
     copies data into `fetchBuffer[tid]`. This ensures that a stale buffer
     (from a previous fetch target) cannot be used after a new request is
     issued.

4. **Completion** (`processCacheCompletion()`):
   - **Stale response discard**: Before accepting the response, Fetch verifies
     that `fetchStatus[tid] == IcacheWaitResponse` **and**
     `pkt->req == memReq[tid]`. If either check fails, the response is stale
     (e.g., from a squashed request) and is silently discarded
     (stat: `icacheSquashes`), and the packet is deleted.

     > **Edge case — response arrives after squash:** This is the most common
     > stale-response scenario. When a squash occurs while a thread is in
     > `IcacheWaitResponse`, `doSquash()` sets `memReq[tid] = NULL` and
     > transitions the thread to `Squashing`. When the I-cache response later
     > arrives, `processCacheCompletion()` detects the stale response because
     > `fetchStatus[tid] != IcacheWaitResponse` (it is now `Squashing`,
     > `Running`, or another state) **and** `pkt->req != memReq[tid]` (because
     > `memReq[tid]` is now NULL). The response is silently discarded and the
     > packet is deleted. This mechanism is critical for hardware correctness —
     > without it, a stale I-cache response could overwrite the fetch buffer
     > with data from a squashed PC, corrupting subsequent instruction
     > extraction. The C++ code confirms this at
     > [fetch.cc:365-368](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L365-L368).

   - The response packet is copied into `fetchBuffer[tid]` (size =
     `fetchBufferSize` bytes). `fetchBuffer[tid]` is a per-thread buffer;
     each thread has its own independent fetch buffer.
   - `fetchBufferValid[tid]` is set true.
   - If `checkStall(tid)` is true (drain stall), the thread enters `Blocked`;
     otherwise it enters `IcacheAccessComplete`.

   > **Edge case — response arrives while in `IcacheWaitRetry`:** If
   > `processCacheCompletion()` fires for a thread that is in
   > `IcacheWaitRetry` (rather than `IcacheWaitResponse`), the stale check
   > at [fetch.cc:365-366](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L365-L366)
   > will discard the response because `fetchStatus[tid] != IcacheWaitResponse`.
   > This is correct behavior — the retry packet is a different request from
   > the original I-cache request, and the response to the original request
   > should not be applied after a NACK has been received. In hardware, this
   > means the I-cache response valid signal should be gated by the
   > `fetchStatus[tid] == IcacheWaitResponse` check; responses arriving in
   > any other state are silently discarded.

5. **Retry** (`recvReqRetry()`):
   - When the I-cache port signals a retry, the saved `retryPkt` is
     re-sent. On success, `cacheBlocked` is cleared and the thread
     transitions from `IcacheWaitRetry` to `IcacheWaitResponse`.
   - If a trap is pending for the retrying thread (`TrapPending` state),
     the retry packet is discarded and `cacheBlocked` is cleared.
   - If the retry packet was already deleted by `doSquash()` during a
     squash (`retryPkt == NULL` when the retry fires), `cacheBlocked`
     is cleared and the retry is silently consumed.

**Key constraint (gem5):** Only one I-cache miss can be in flight at any time across
all threads. This is enforced by the `cacheBlocked` flag — while a miss is
outstanding, no other thread can issue a new cache request.

> **HW Design Note — Mandatory SMT Deviation:** The global `cacheBlocked` flag
> must be replaced with per-thread miss tracking for any SMT hardware
> implementation. **Normative requirement:** Hardware implementations
> supporting SMT (`numThreads > 1`) MUST use per-thread miss tracking
> (e.g., `cacheBlocked[tid]` flag or counter-based credit system) instead of
> the global `cacheBlocked` flag. The recommended approach is a per-thread
> `cacheBlocked[tid]` flag (or equivalently, checking
> `fetchStatus[tid] == IcacheWaitResponse || IcacheWaitRetry`), which allows
> each thread to have one outstanding I-cache miss independently. The
> `retryPkt`/`retryTid` mechanism must also be replicated per-thread (or
> replaced with a per-thread retry register). This deviation is mandatory
> because gem5 marks `decoupledFrontEnd && numThreads > 1` as fatal
> ([fetch.cc:155-157](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L155-L157)),
> and the single-miss constraint negates SMT latency-hiding benefits. In the
> new scheme, the front-end is decoupled-only, so this gem5 limitation is
> eliminated — SMT with decoupled front-end is the standard operating mode.
> For
> single-threaded configurations, the per-thread flag is equivalent to the
> global flag. An alternative approach is a counter-based credit system
> allowing N outstanding misses total (N ≥ numThreads), which provides
> back-pressure when all credits are consumed without serializing across
> threads.

> **HW Design Note — Sub-cache-line fetch buffer management:** When
> `fetchBufferSize < cacheBlkSize`, gem5 issues a separate I-cache request
> for each `fetchBufferSize`-aligned segment, even when multiple segments
> fall within the same cache line. The C++ code confirms: the request size
> is `fetchBufferSize` bytes ([fetch.cc:561](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L561)),
> and the response data buffer is allocated as `fetchBufferSize` bytes
> ([fetch.cc:612](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L612)). This means
> Fetch re-requests the I-cache for each new `fetchBufferSize`-aligned segment,
> even if the previous request already fetched the same cache line. For a
> hardware implementation, this is suboptimal — the I-cache already has the
> full cache line. Two options exist:
>
> | Option | Description | Tradeoff |
> |--------|-------------|----------|
> | **Segment-by-segment (gem5-consistent)** | Request `fetchBufferSize` bytes per segment; re-request for each new segment | Simpler Fetch buffer (only `fetchBufferSize` bytes per thread); may re-hit the I-cache for same-line segments |
> | **Full cache line buffering** | Request full `cacheBlkSize` bytes; buffer the entire line; serve multiple segments from the buffer | Larger per-thread buffer (`cacheBlkSize` bytes); eliminates redundant I-cache requests for same-line segments; requires a `cacheLineValid` flag and `cacheLinePC` register per thread |
>
> **Recommendation:** Full cache line buffering is the **preferred HW approach**.
> It eliminates redundant I-cache requests for same-line segments (up to 4×
> reduction in requests for a 64B line / 16B segment), which reduces I-cache
> port contention and MSHR occupancy. The area cost is modest: a 64B per-thread
> buffer vs. 16B (4× larger, but still small relative to the fetchQueue and
> other per-thread state). The `cacheLineValid`/`cacheLinePC` registers add
> ~1 register per thread. The segment-by-segment approach is retained for
> compatibility with gem5's behavior but is not recommended for new hardware
> implementations.
>
> The constraint `cacheBlkSize % fetchBufferSize == 0` (enforced at
> [fetch.cc:152-154](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L152-L154))
> ensures that `fetchBufferSize`-aligned segments always fall within cache line
> boundaries. A hardware implementation targeting high I-cache hit rates should
> prefer the full cache line buffering option.
>
> **Concrete example (RISC-V, 64B cache line, 16B fetch buffer, 4B instSize):**
>
> | Parameter | Value | Computation |
> |-----------|-------|-------------|
> | `cacheBlkSize` | 64 B | I-cache line size |
> | `fetchBufferSize` | 16 B | Fetch buffer segment size |
> | `instSize` | 4 B | `decoder->moreBytesSize()` = 4 for RISC-V |
> | `numInsts` | 4 | `fetchBufferSize / instSize` = 16/4 |
> | Segments per cache line | 4 | `cacheBlkSize / fetchBufferSize` = 64/16 |
> | Instructions per segment | 4 | `numInsts` = 4 |
> | Instructions per cache line | 16 | Segments × instructions per segment |
>
> With segment-by-segment buffering, Fetch issues 4 I-cache requests per cache
> line (one per 16B segment). With full-cache-line buffering, Fetch issues 1
> request and serves all 4 segments from the 64B buffer.
>
> **Concrete example (x86, 64B cache line, 16B fetch buffer, 1B instSize):**
>
> | Parameter | Value | Computation |
> |-----------|-------|-------------|
> | `cacheBlkSize` | 64 B | I-cache line size |
> | `fetchBufferSize` | 16 B | Fetch buffer segment size |
> | `instSize` | 1 B | `decoder->moreBytesSize()` = 1 for x86 (byte granularity) |
> | `numInsts` | 16 | `fetchBufferSize / instSize` = 16/1 |
> | Segments per cache line | 4 | `cacheBlkSize / fetchBufferSize` = 64/16 |
> | Byte-chunks per segment | 16 | `numInsts` = 16 |
>
> For x86, `instSize = 1` means each `moreBytes()` call feeds 1 byte to the
> decoder. A variable-length x86 instruction (1–15 bytes) may require multiple
> `moreBytes()` iterations within a single segment before `instReady()` returns
> true. The `blkOffset` increments by 1 per byte-chunk (not per instruction).

### 2.3 ITLB Translation

ITLB translation is initiated in `fetchCacheLine()` and completes
asynchronously in `finishTranslation()`:

1. **Request**: `cpu->mmu->translateTiming(mem_req, tc, trans, Execute)` is
   called with `BaseMMU::Execute` mode. The thread enters `ItlbWait`.

2. **Response**: The `FetchTranslation` callback fires with a `Fault` and
   `RequestPtr`. **Three-way stale check**: If the thread is no longer in
   `ItlbWait` **or** `mem_req != memReq[tid]` **or**
   `mem_req->getVaddr() != memReq[tid]->getVaddr()`, the result is discarded
   (stat: `tlbSquashes`). This prevents stale translations (from squashed
   requests or superseded requests) from being applied.

   **Stale-check pipeline timing:** The three-way stale check is performed
   in `finishTranslation()` ([fetch.cc:588-593](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L588-L593)),
   which fires as an asynchronous callback from the MMU. This callback can
   arrive at any point during or between `tick()` cycles:
   - **Before `tick()`**: The callback fires between cycles. `finishTranslation()`
     updates `fetchStatus[tid]` (e.g., to `IcacheWaitResponse` or `TrapPending`)
     and sets `fetchBufferPC[tid]`/`fetchBufferValid[tid]`. The next `tick()`
     will see the updated state.
   - **During `tick()`**: In gem5, the callback can fire during the same cycle
     if the ITLB hit is combinational. In this case, `finishTranslation()` runs
     before `fetch()` is called in step 4, so the fetch loop sees the updated
     state immediately.
   - **After squash**: If `doSquash()` sets `memReq[tid] = NULL` between the
     translation request and the callback, the stale check's second condition
     (`mem_req != memReq[tid]`) catches it because `memReq[tid]` is now null
     while `mem_req` still holds the original request pointer.
   - **After superseding request**: If a new `fetchCacheLine()` replaces
     `memReq[tid]` with a new request before the old callback fires, the
     second and third conditions both catch the stale result.

   For hardware implementation, the stale check maps to a comparison of the
   response's request ID against the outstanding request register
   (`memReq[tid]`), plus a status check. The check is combinational and
   occurs in the same cycle the ITLB response arrives.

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

> **HW Mechanism for `finishTranslationEvent`:** In gem5, `finishTranslationEvent`
> is a scheduled event that fires one cycle later to retry fault injection when
> the fetchQueue was full. In hardware, this maps to a **single-entry fault
> pending register** per thread with a **one-cycle retry state**:
>
> | HW Component | Description |
> |-------------|-------------|
> | `fault_pending_valid[tid]` | 1-bit register indicating a deferred fault is waiting |
> | `fault_pending_data[tid]` | Register holding the `Fault` and `RequestPtr` from the deferred translation |
> | Retry logic | At the start of each cycle, if `fault_pending_valid[tid]` is set and `fetchQueue[tid]` has room and `numInst < fetchWidth`, the fault is injected (NOP DynInst created) and `fault_pending_valid[tid]` is cleared. Otherwise, it remains pending. |
> | Priority | The retry has priority over normal fetch — if `fault_pending_valid[tid]` is set, the fetch loop must attempt fault injection before extracting new instructions from the fetch buffer. |
>
> This mechanism ensures that a translation fault is never lost: it is held in
> the pending register until the fetchQueue drains enough to accommodate the
> fault-carrying NOP. The `isDrained()` check at [fetch.cc:449](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L449)
> verifies that no `finishTranslationEvent` is pending before declaring the
> stage drained — the hardware equivalent is checking `fault_pending_valid[tid] == 0`
> for all threads.

4. **Success path**: The translated physical address is validated against
   `cpu->system->isMemAddr()`. If invalid, the thread enters `NoGoodAddr`
   and stalls until a squash redirects it.

5. **ITLB miss path (page table walk)**: When the ITLB does not contain a
   valid translation for the requested virtual address, a page table walk
   is initiated by the MMU. During the walk:
   - The thread remains in `ItlbWait` state. No other fetch operations
     proceed for this thread.
   - The walk latency is variable (typically 5–30+ cycles for L1 TLB miss
     with L2 TLB hit; potentially 100+ cycles if a full page table walk
     is required).
   - Other threads that do not have an outstanding ITLB or I-cache request
     can continue fetching (subject to the `cacheBlocked` constraint in
     gem5, or per-thread tracking in hardware — see Section 2.2).
   - If a squash arrives during the walk, `memReq[tid]` is set to null in
     `doSquash()`. When the translation callback fires, the stale check
     (`fetchStatus[tid] != ItlbWait || mem_req != memReq[tid]`) discards
     the result (stat: `tlbSquashes`).
   - The MMU's `translateTiming()` callback fires when the walk completes.
     The `FetchTranslation` callback then calls `finishTranslation()`,
     which proceeds to the I-cache request or fault path as described above.

> **HW Design Note:** The ITLB miss path is entirely handled by the MMU
> subsystem outside the Fetch block. Fetch only sees the request latency
> (variable, bounded by the page table walk depth). A hardware
> implementation should model the ITLB as a synchronous lookup (1-cycle
> hit) with a variable-latency miss response. The `ItlbWait` state in
> Fetch is a simple stall — no special logic is needed beyond the stale
> translation discard mechanism. The page table walker is an external
> component that returns the translation asynchronously.

### 2.3a ITLB Miss: Consolidated Timeline

This section consolidates the ITLB miss handling flow from Section 2.3
and Section 4.2 into a single timeline for hardware implementation
reference, complementing the I-cache miss timeline (Section 2.22) and
the fetch redirect timeline (Section 2.24).

**ITLB hit path (1 cycle):**

```
Cycle N:     Fetch detects buffer miss → fetchCacheLine() → ITLB translate
             fetchStatus = ItlbWait
Cycle N:     ITLB hit (combinational/same-cycle callback)
             finishTranslation() fires → three-way stale check passes
             → sendTimingReq() to I-cache
             fetchStatus = IcacheWaitResponse (or IcacheWaitRetry if NACK)
Cycle N+1:   processCacheCompletion() → fetchBuffer populated
             fetchStatus = IcacheAccessComplete
Cycle N+2:   fetch() → IcacheAccessComplete → Running → instruction extraction
```

> **Note:** When the ITLB hit is combinational (same-cycle), the
> `finishTranslation()` callback fires within the same `tick()` cycle as
> the `fetchCacheLine()` call. The fetch loop sees the updated state
> immediately if the callback fires before `fetch()` is called.

**ITLB miss path (page table walk, variable latency):**

```
Cycle N:     Fetch detects buffer miss → fetchCacheLine() → ITLB translate
             fetchStatus = ItlbWait
Cycle N..N+K: Page table walk in progress (K = walk latency)
             Thread stalled in ItlbWait; no instruction extraction
             Other threads may continue fetching (subject to cacheBlocked)
Cycle N+K:   MMU completes walk → finishTranslation() callback fires
             Three-way stale check: fetchStatus[tid] == ItlbWait?
                                    mem_req == memReq[tid]?
                                    mem_req->getVaddr() == memReq[tid]->getVaddr()?
             If stale (squash occurred during walk): discard (stat: tlbSquashes)
             If valid and NoFault: sendTimingReq() → IcacheWaitResponse
             If valid and Fault: create NOP DynInst → TrapPending
             If valid and bad physical address: NoGoodAddr
Cycle N+K+1: (I-cache hit path resumes from here; see Section 2.22)
```

**ITLB miss with squash during walk:**

```
Cycle N:     Fetch issues ITLB translate → fetchStatus = ItlbWait
Cycle N+M:   checkSignalsAndUpdate() processes squash
             doSquash(): memReq[tid] = NULL, fetchQueue[tid].clear()
             fetchStatus = Squashing
Cycle N+K:   ITLB callback fires (K > M, walk completed after squash)
             finishTranslation() three-way stale check:
               fetchStatus[tid] != ItlbWait → DISCARD (stat: tlbSquashes)
             No state change; squash recovery continues normally
```

**ITLB miss with fault and full fetchQueue:**

```
Cycle N:     Fetch issues ITLB translate → fetchStatus = ItlbWait
Cycle N+K:   ITLB callback fires → fault != NoFault
             fetchQueue[tid].size() >= fetchQueueSize OR numInst >= fetchWidth
             Cannot create NOP DynInst → defer via finishTranslationEvent
             fault_pending_valid[tid] = true (HW equivalent)
             fetchStatus = ItlbWait (remains; fault injection retried next cycle)
Cycle N+K+1: fetchQueue has room → fault injection retried
             NOP DynInst created → fetchStatus = TrapPending
             fault_pending_valid[tid] = false
```

**Key hardware constraints during ITLB miss:**

1. **Thread stall**: The thread with the outstanding ITLB request is stalled
   in `ItlbWait`. No instruction extraction or I-cache access occurs for this
   thread.

2. **Other-thread independence**: Other threads without outstanding ITLB
   requests can continue fetching and draining their fetchQueues (subject to
   `cacheBlocked` in gem5, or independently in the per-thread deviation —
   see Section 2.2).

3. **Stale translation discard**: The three-way stale check in
   `finishTranslation()` ([fetch.cc:588-593](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L588-L593))
   must be implemented as a combinational comparison. It prevents stale
   translations (from squashed or superseded requests) from corrupting the
   fetch buffer or triggering incorrect I-cache requests.

4. **Fault deferral**: When the fetchQueue is full at translation completion
   with a fault, the fault must be deferred (not dropped). The hardware
   `fault_pending_valid[tid]` mechanism ensures the fault is injected on the
   next cycle when the queue has room. The `isDrained()` check must verify
   `fault_pending_valid[tid] == 0` for all threads (see Section 2.19).

5. **Pipelined prefetch suppression**: Threads in `ItlbWait` suppress
   pipelined I-cache prefetches (Section 2.12).

### 2.4 Pre-Decode and Instruction Extraction

> **Terminology note:** This spec uses two distinct buffer terms that must not
> be confused: (1) **`fetchBuffer[tid]`** — a per-thread byte array (size =
> `fetchBufferSize`) holding raw instruction bytes returned by the I-cache.
> This is the buffer that the pre-decoder reads from. (2) **`fetchQueue[tid]`**
> — a per-thread FIFO of `DynInst` pointers (depth = `fetchQueueSize`) holding
> decoded instructions awaiting dispatch to Decode. The dataflow is:
> I-cache → `fetchBuffer` (raw bytes) → pre-decode → `buildInst()` →
> `fetchQueue` (DynInsts) → `fetch_to_decode` TimeBuffer.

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
   `pcOffset` are incremented by `instSize` to consume the next chunk of
   bytes from the fetch buffer. This increment occurs one `instSize` chunk at
   a time; the loop re-evaluates `needMoreBytes()` after each chunk until the
   instruction is complete. The loop continues until the instruction is
   complete or the fetch buffer is exhausted.

4. **Fixed-width handling**: For fixed-width ISAs (e.g., ARM, RISC-V),
   `instSize` is constant (typically 4 bytes) and each iteration consumes
   exactly one instruction from the fetch buffer.

5. **Fetch buffer boundary crossing**: If the inner loop exhausts the current
   fetch buffer (all bytes consumed) but more instructions are needed, the
   outer loop breaks. The pipelined I-cache prefetch mechanism (Section 2.12)
   issues the next fetch buffer access on the same cycle if possible.

> **Decoder hardware interface:** The instruction decoder is an ISA-specific
> component that encapsulates pre-decode, micro-op expansion, and ROM fetch
> logic. For hardware implementation, the decoder should be modeled with the
> following interface:
>
> | Signal | Direction | Width | Description |
> |--------|-----------|-------|-------------|
> | `dec_bytes_in` | Input | `instSize × 8` | Raw instruction bytes from fetch buffer |
> | `dec_bytes_valid` | Input | 1 | Input bytes are valid |
> | `dec_pc` | Input | AddrWidth | Current PC for decoding |
> | `dec_inst_ready` | Output | 1 | A complete instruction is decoded and available |
> | `dec_need_more_bytes` | Output | 1 | More bytes are needed to complete the current instruction |
> | `dec_static_inst` | Output | OpcodeWidth | Decoded static instruction / opcode |
> | `dec_is_macroop` | Output | 1 | Decoded instruction is a macro-op |
> | `dec_rom_microop` | Output | OpcodeWidth | ROM micro-op (valid when `isRomMicroPC` is true) |
> | `dec_latency` | Parameter | 1 cycle | Typical: 1 cycle for fixed-width ISAs, 1–2 cycles for variable-width |
>
> The decoder is a sequential state machine — it accumulates bytes across
> cycles via `moreBytes()` until `instReady()` returns true. A hardware
> implementation should model the decoder as a pipeline stage with internal
> byte-accumulation state. The `instSize` parameter determines the byte-width
> of each feed operation.
>
> **Variable-width ISA decoder pipelining:** For fixed-width ISAs (ARM,
> RISC-V), the decoder produces one instruction per cycle with 1-cycle
> latency (`dec_latency = 1`). For variable-width ISAs (x86), the decoder
> may require multiple `moreBytes()` feeds before `instReady()` returns true.
> Two hardware implementation options exist:
>
> | Option | Latency | Throughput | Description |
> |--------|---------|------------|-------------|
> | **Single-cycle decoder** | 1 cycle (after all bytes accumulated) | 1 inst/cycle (fixed-width), variable (variable-width) | Decoder completes decode in the same cycle the last byte chunk is fed. Simpler control but longer critical path for complex ISAs. |
> | **Two-cycle pipelined decoder** | 2 cycles (after all bytes accumulated) | 1 inst/cycle (steady state) | Decoder splits into pre-decode (cycle 1: prefix/opcode parsing) and full-decode (cycle 2: operand decode, micro-op selection). Adds one cycle of decode latency but shortens the critical path, enabling higher clock frequencies for complex ISAs. |
>
> With the 2-cycle option, the fetch pipeline (Section 2.21) becomes F0–F5
> with F3 expanded to 2 cycles. The `buildInst` stage (F4) is delayed by one
> cycle for each instruction, but the decoder can accept new bytes in the
> first cycle while producing the previous instruction's result in the second
> cycle, maintaining 1 inst/cycle throughput in steady state. The
> `dec_inst_ready` signal is asserted in the second cycle of the 2-cycle
> decode. A hardware implementation should choose the decoder latency based
> on the target ISA complexity and clock frequency target.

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
   `instruction->isDelayedCommit()` to gate interrupt handling. When
   `delayedCommit[tid]` is true, `checkInterrupt()` is bypassed — this
   prevents interrupts from firing in the middle of a micro-op sequence
   (e.g., a delayed-commit micro-op that must complete before an interrupt
   can be taken). It is also set conservatively to `true` during squash
   recovery (see Section 2.11, step 9).

The resulting `DynInst` carries the fields listed in Section 3.3.

> **Note on `fetchTick` assignment:** The `instruction->fetchTick = curTick()`
> assignment is **not** part of `buildInst()` itself — it occurs in the fetch
> loop at [fetch.cc:1282](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1282),
> after `buildInst()` returns and `numInst` is incremented. In the C++ code,
> the sequence is: `buildInst()` (lines 1005–1055) → `ppFetch->notify()` →
> `numInst++` → `instruction->fetchTick = curTick()`. A hardware
> implementation should set the timestamp in the same cycle as `buildInst()`
> but should not consider it part of the `buildInst()` function's critical
> path — it is a statistics-only field (see `fd_inst_fetch_tick` in
> Section 3.3) and may be omitted if performance monitoring is not required.

> **HW allocation mechanism:** In gem5, `DynInst` objects are dynamically
> allocated via `new`. A hardware implementation should replace this with a
> **fixed-size instruction buffer pool** with free-list allocation. The pool
> size must be at least `fetchQueueSize × numThreads + MaxWidth` entries to
> accommodate the fetchQueue capacity plus the current cycle's output. Each
> pool entry is a fixed-width struct containing all fields from Section 3.3.
> Allocation is a free-list head pop (combinational); deallocation (on squash
> or commit) is a free-list push. The free-list must be per-thread or
> globally shared with a credit-based allocation scheme.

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

> **Interaction with fault deferral:** When a translation fault occurs and the
> fetchQueue is full, fault injection is deferred via `finishTranslationEvent`
> (Section 2.3 HW Mechanism). The deferred fault is retried on the next cycle
> by calling `finishTranslation()` again, which then calls `buildInst()` to
> create the fault-carrying NOP. At that point, `buildInst()` allocates a
> **new** sequence number via `cpu->getAndIncrementInstSeq()` at
> [fetch.cc:1010](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1010) — this
> sequence number is assigned at injection time, not at fault detection time.
> Consequently, the fault-carrying instruction's sequence number may not be
> contiguous with the previously fetched instructions (other instructions may
> have been fetched between fault detection and injection). For hardware
> implementation, the `fault_pending_data[tid]` register should capture the
> sequence number at the time of fault detection (before deferral) if
> sequential ordering of fault instructions relative to other fetched
> instructions is required. Alternatively, the hardware can accept the
> non-contiguous numbering since the `doneSeqNum` mechanism from Commit
> correctly identifies the latest non-squashed instruction regardless of
> sequence number gaps.

### 2.7 Fetch Queue Buffering

The per-thread `fetchQueue[MaxThreads]` is a FIFO buffer (gem5:
`std::deque<DynInstPtr>`) that decouples fetch output from decode consumption:

- **Enqueue**: `buildInst()` pushes instructions onto the back of the queue.
  The queue is bounded by `fetchQueueSize` (asserted at enqueue time).

- **Dequeue**: In `tick()`, up to `decodeWidth` instructions are drained from
   the front of the fetch queues into the `toDecode` TimeBuffer. Drain order
   is round-robin across active, non-stalled threads (random starting thread
   each cycle).

   > **HW note on drain randomization:** gem5 uses a pseudo-random number
   > generator (`rng->random<uint8_t>`) to select the starting thread for
   > round-robin drain each cycle ([fetch.cc:884-885](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L884-L885)).
   > A hardware implementation can replace this with simpler alternatives:
   > - **Rotating priority**: A counter that increments each cycle, selecting
   >   the starting thread. Provides fairness without a PRNG.
   > - **Oldest-first**: Drain the thread whose oldest instruction has the
   >   lowest sequence number. Maximizes in-order progress but requires a
   >   comparison tree.
   > - **Fixed round-robin**: Always start from thread 0. Simplest but may
   >   introduce fairness bias under sustained multi-thread load.
   > The random starting point is a fairness mechanism, not a correctness
   > requirement — any scheme that prevents indefinite starvation is acceptable.

- **Depth**: In gem5, the `std::deque` has no hard size limit beyond the
  `fetchQueueSize` parameter. A hardware implementation should size the
  buffer to at least `2 × MaxWidth` entries to absorb decode stalls without
  stalling fetch. Typical values: 8–16 entries per thread.

- **Drain priority policy**: The fetchQueue drain selects threads in
  round-robin order with a random starting thread each cycle. This is a
  fairness mechanism, not a correctness requirement. A hardware
  implementation may choose any of the following drain priority policies:

  | Policy | Description | Hardware Cost | Fairness |
  |--------|-------------|---------------|----------|
  | Random-start round-robin | gem5 default: `rng->random<uint8_t>()` selects starting thread | Medium (PRNG or LFSR) | High |
  | Rotating priority | Counter increments each cycle, selects starting thread | Low (counter + mux) | High |
  | Oldest-first | Drain thread whose oldest instruction has lowest sequence number | Medium (comparison tree) | Highest in-order progress |
  | Fixed round-robin | Always start from thread 0 | Lowest (counter) | May bias under sustained load |

  Any scheme that prevents indefinite starvation of a thread is acceptable.
  The drain priority policy should be specified as a design parameter.

- **Squash behavior**: When a squash occurs (`doSquash()`), the entire
  `fetchQueue[tid]` is cleared immediately.

- **Overflow prevention**: The fetchQueue does not overflow because the
  instruction extraction loop checks `fetchQueue[tid].size() < fetchQueueSize`
  as a loop termination condition (Section 2.8). An `assert(fetchQueue[tid].size()
  <= fetchQueueSize)` in `buildInst()` ([fetch.cc:1046](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1046))
  confirms this invariant. The only exception is the ITLB fault path: when a
  translation fault occurs and the fetchQueue is full, fault injection is
  deferred via `finishTranslationEvent` (Section 2.3 HW Mechanism), which
  retries in the next cycle when the queue has drained. This ensures the
  fetchQueue size invariant is never violated.

- **SRAM microarchitecture**: For hardware implementation, the fetchQueue is a
  per-thread FIFO with the following microarchitectural considerations:
  - **Register file vs. SRAM**: For typical depths of 8–16 entries per thread,
    a register-file implementation with head/tail pointers is appropriate
    (low latency, simple addressing). For depths > 32 entries, SRAM with
    read/write pointers reduces area but adds 1-cycle read latency.
  - **Port requirements**: The fetchQueue must support simultaneous enqueue
    (from `buildInst()` during the fetch loop) and dequeue (during the drain
    phase at the end of `tick()`). This requires a dual-port SRAM or a
    register file with separate read and write ports. The maximum simultaneous
    operations per cycle are `numFetchingThreads` enqueues + `decodeWidth`
    dequeues across all threads. For per-thread FIFOs, each thread's queue
    needs at most 1 enqueue and 1 dequeue per cycle.
  - **Squash clear**: The `fetchQueue[tid].clear()` on squash maps to a
    synchronous reset of the head/tail pointers (combinational, single-cycle).

- **`fetchBuffer[tid]` SRAM port requirements**: The per-thread fetch buffer
  (`fetchBuffer[tid]`, size = `fetchBufferSize` bytes) has simpler port
  requirements than the fetchQueue:
  - **Write port**: 1 write per thread per cycle (from `processCacheCompletion()`
    when the I-cache response arrives). Only one thread's buffer is written
    per cycle since I-cache responses are processed sequentially.
  - **Read port**: 1 read per thread per cycle (from the instruction extraction
    loop, feeding bytes to the decoder via `moreBytes()`). The read is
    byte-addressable within the buffer using `blkOffset`.
  - **Implementation**: For `fetchBufferSize ≤ 64 B` (typical), a register
    file is appropriate — the buffer is small enough that a multi-port register
    file has negligible area overhead. For `fetchBufferSize = cacheBlkSize`
    (full-line buffering, see Section 2.2), an SRAM with 1 read + 1 write port
    per thread is recommended. The read port must support non-aligned byte
    extraction (mux-based for register files, bit-line masking for SRAMs).
  - **No simultaneous read/write hazard**: `processCacheCompletion()` writes
    the buffer in Phase 2 of `tick()` (before the extraction loop), and the
    extraction loop reads it in the same phase. Since the write completes before
    the read begins within the same cycle, there is no read/write hazard. In
    hardware, this maps to a write-through register file or a forwarded SRAM
    read.

- **Decode backpressure**: When Decode signals `decodeBlock[tid]` via the
  backward bus, Fetch sets `stalls[tid].decode = true` and stops draining
  that thread's queue. When `decodeUnblock[tid]` arrives, the stall is
  cleared. **Mutual exclusion**: `decodeBlock` and `decodeUnblock` are never
  asserted simultaneously in the same cycle. If `decodeUnblock` is asserted,
  `decodeBlock` is guaranteed to be deasserted (asserted in gem5 via
  `assert(!fromDecode->decodeBlock[tid])`). Note: the decode stall does
  **not** prevent Fetch from continuing to fill the fetchQueue — it only
  stops the drain to the TimeBuffer.

### 2.8 Instruction Width Handling and Loop Termination

The instruction extraction loop terminates when any of the following conditions
is met:

> **`numInst` global counter semantics:** `numInst` is a single global counter
> shared across all threads fetched in the cycle — `fetchWidth` is a total
> per-cycle budget, not per-thread. When `numFetchingThreads > 1`, the sum of
> instructions fetched across all selected threads must not exceed `fetchWidth`.
> In gem5, threads are fetched sequentially within a cycle — `fetch()` for
> thread 0 completes its full inner loop (up to `fetchWidth` instructions)
> before `fetch()` is called for thread 1 ([fetch.cc:850-854](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L850-L854)).
> The global `numInst` counter accumulates across these sequential calls. This
> means if thread 0 uses up the full `fetchWidth`, thread 1 gets no instructions.
> A hardware implementation with a single fetch datapath naturally replicates
> this behavior; a multi-threaded parallel datapath must enforce the global
> `fetchWidth` budget across all threads.

| Condition | Description |
|-----------|-------------|
| `numInst >= fetchWidth` | Fetch bandwidth limit reached for this cycle. |
| `fetchQueue[tid].size() >= fetchQueueSize` | Output buffer full. |
| `predictedBranch = true` | A predicted-taken branch was encountered (from `this_pc.branching()` or `bac->updatePC()`). |
| `quiesce = true` | A quiesce instruction was detected; thread enters `QuiescePending`. |
| Fetch buffer exhausted | `blkOffset >= numInsts`; the fetch buffer segment has been fully consumed. |
| FTQ exhausted | The current fetch target range is exceeded and no more FTQ entries are available or bandwidth limits (`maxFTPerCycle`, `maxTakenPredPerCycle`) are reached. |
| I-cache miss | The fetch buffer is invalid or points to a different cache block, requiring a new I-cache access. |
| Interrupt pending | `checkInterrupt(pc)` returns true and `delayedCommit[tid]` is false. |

The outer extraction loop condition is:
```
while (numInst < fetchWidth && fetchQueue[tid].size() < fetchQueueSize
       && !predictedBranch && !quiesce)
```

The inner extraction loop (micro-op extraction from a macro-op or ROM) is
additionally bounded by `(curMacroop || dec_ptr->instReady())` and the same
`numInst < fetchWidth` and `fetchQueue[tid].size() < fetchQueueSize` bounds.

**`fetch()` no-op states**: When `fetch()` is called for a thread that is not
in `Running` or `IcacheAccessComplete`, it returns immediately without
producing instructions. Specifically, threads in `Idle`, `IcacheWaitResponse`,
`IcacheWaitRetry`, `ItlbWait`, `Blocked`, `Squashing`, `TrapPending`,
`QuiescePending`, `FtqWait`, or `NoGoodAddr` do not execute the instruction
extraction loop. The `Idle` case increments the `Idle` stat counter; other
wait states are accounted for by their respective stat counters in
`profileStall()`.

> **PC update ordering within the inner loop:** The sequence of PC updates
> inside the inner extraction loop is critical for hardware implementation.
> The C++ code at [fetch.cc:1284-1305](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1284-L1305)
> executes in this exact order:
> 1. `set(next_pc, this_pc)` — saves current `this_pc` into `next_pc`
> 2. `predictedBranch |= this_pc.branching()` — checks if current instruction branches
> 3. `predictedBranch |= bac->updatePC(instruction, *next_pc, curFT)` — BAC may modify `*next_pc` and returns taken-prediction flag
> 4. `newMacro |= this_pc.instAddr() != next_pc->instAddr()` — detects PC discontinuity
> 5. `set(this_pc, *next_pc)` — commits the updated PC
>
> This means `bac->updatePC()` reads the current `this_pc` and the
> pre-update `next_pc` (which holds the previous `this_pc` value from step 1),
> and may write to `*next_pc`. The result is committed by `set(this_pc, *next_pc)`
> in step 5. Hardware must replicate this exact ordering — `bac->updatePC()`
> must see the pre-update PC values and its output must be committed after
> the call returns.
>
> **Interaction with `updatePreDecode()`:** In the hardware model,
> `bac->updatePC()` calls `updatePreDecode()` for branch instructions. For
> BTB-miss branches discovered during pre-decode, `updatePreDecode()` calls
> `predict()` directly (instead of the gem5 `branchPlaceholder()` pattern).
> The `predict()` call allocates a `bb_idx` in the linked-list hist_buf
> and inserts it in program order via `insert_after()`. See the Frontend
> Block Spec Section 3.3 for the full pre-decode reconciliation flow.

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
   (Fetch writes to wire index 0 at [fetch.cc:258](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L258)).
   BAC reads from wire `-fetchToBacDelay` at [bac.cc:120](file:///home/cp/gem5/src/cpu/o3/bac.cc#L120),
   where `fetchToBacDelay` defaults to **1 cycle** ([BaseO3CPU.py:81](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L81)).
   The delivery has a **1-cycle pipeline register delay** — Fetch writes in
   cycle N, BAC reads in cycle N+1.
   Maps to the top-level spec signal `bc_fetch_squash[MaxThreads]`
   (Section 3.2.1).
2. Writes the corrected `nextPC` to `toBAC->fetchInfo[tid].nextPC`.
   Maps to the top-level spec signal `bc_fetch_next_pc[MaxThreads]`
   (Section 3.2.1).
3. Invalidates the FTQ for this thread, flushing stale fetch targets.

> **`ftq_invalidate` vs `ftq.squash(tid)`:** These are two distinct operations
> that serve complementary roles in the squash flow. `ftq_invalidate` is an
> **immediate Fetch-side action** that sets the FTQ state to `Invalid`,
> preventing further consumption of FTQ entries by Fetch (providing immediate
> back-pressure). `ftq.squash(tid)` is the **subsequent BAC-side action** that
> actually clears the FTQ entries and reverts BPU histories via
> `squashBpuHistories()`. Both are needed: `ftq_invalidate` provides immediate
> back-pressure so Fetch stops consuming stale targets, while `ftq.squash(tid)`
> performs the actual cleanup. The sequence is: Fetch asserts `ftq_invalidate`
> in the same cycle as `bacResteer()`, then BAC processes the squash signal
> (arriving 1 cycle later via the backward bus) and calls `ftq.squash(tid)` as
> part of its squash handling.

**Trigger conditions:**
- PC falls outside the current fetch target range.
- `ftq->popHead(tid)` returns false (BPU history not yet reconciled — the head
  FTQ entry has `bpu_history_valid = True`, meaning the BPU history for that
  entry has not yet been reconciled via `updatePreDecode()`. This is a Fetch
  resteer, not a mispredict — see Frontend Block Spec Section 3.5.1, squash
  type 3).
- Decode-detected squash (from `squashFromDecode()`, which calls
  `doSquash()` then `bacResteer()` indirectly via the decode squash path).

**Recovery flow on `bacResteer()`:** When BAC receives the resteer signal
(in cycle N+1), it executes:
1. `squashBpuHistories(tid)` — bulk `squash_to(oldest_anchor)` across all
   five linked-list SRAMs (hist_buf, cPred checkpoint, RAS checkpoint,
   iPred checkpoint). This is O(1) for prediction restart: the tail pointer
   is updated in one cycle, and sub-predictor state is restored from a
   single checkpoint read at `oldest_anchor`. The background FSM frees
   entries over multiple cycles.
2. `ftq.squash(tid)` — resets the FTQ linked list for this thread.
3. **No** `bpu.squash()` call — for popHead-failure resteers, the BPU
   entries haven't been moved to hist_buf yet (they are still anchored in
   the FTQ). The `squashBpuHistories()` bulk squash handles cleanup.
4. BAC resumes `generateFetchTargets()` from the corrected PC.

See the Frontend Block Spec Sections 3.5.2 and 5.3 for the full squash
flow and cycle-by-cycle timeline.

> **HW Design Note:** The `bacResteer()` path is distinct from the
> Commit-originated squash path. Commit writes its own squash signals
> (`CommitComm.squash`, `CommitComm.pc`) which BAC also consumes. The
> Fetch-originated squash traverses the backward TimeBuffer with a
> 1-cycle pipeline register delay (`fetchToBacDelay = 1`) — Fetch
> writes in cycle N, BAC reads in cycle N+1. The BAC-side recovery
> uses bulk `squash_to()` for O(1) prediction restart, with background
> FSM cleanup of freed entries. See the Frontend Block Spec Section 3.5
> for the complete squash taxonomy and flow.

### 2.10 SMT Fetch Policies

When `numThreads > 1`, Fetch selects the thread to fetch each cycle via
`getFetchingThread()` ([fetch.cc:1440](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1440)):

| Policy | Selection Logic | Status |
|--------|----------------|--------|
| `RoundRobin` | Rotate through `priorityList`; select the first thread in `Running`, `IcacheAccessComplete`, or `Idle` status. Move it to the back of the list. | Implemented (default) |
| `IQCount` | Select the thread with the fewest entries in the Issue Queue (read from `fromIEW->iewInfo[tid].iqCount`). | Implemented |
| `LSQCount` | Select the thread with the fewest entries in the Load/Store Queue (read from `fromIEW->iewInfo[tid].ldstqCount`). | Implemented |
| `Branch` | Favor the thread with the fewest branches. | **Unimplemented** — panics at runtime ([fetch.cc:1569](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1569)). **Out of scope for hardware implementation.** |

All policies filter candidates to threads in `Running`, `IcacheAccessComplete`,
or `Idle` status. If no eligible thread exists, `InvalidThreadID` is returned
and the `fetch()` call is skipped.

> **HW Scope Note:** The `Branch` policy is unimplemented in gem5 and panics
> at runtime. It is **out of scope** for a hardware implementation. A hardware
> design should support `RoundRobin` (default), `IQCount`, and `LSQCount` only.
> If `Branch` policy is desired in the future, it would require a per-thread
> branch count register updated via the backward bus from IEW or Commit, and
> an arbitration comparator similar to `IQCount`/`LSQCount`.

For **single-threaded** mode (`numThreads == 1`), the policy is bypassed:
the single active thread is returned if it is in `Running`, `IcacheAccessComplete`,
or `Idle`.

The `priorityList` is maintained as a doubly-linked list (`std::list<ThreadID>`).
Threads are added at initialization and removed via `deactivateThread()`.

> **Normative requirement: thread activation must update the priority arbiter.**
> In gem5, `priorityList.push_back(tid)` in `clearStates()` is commented out
> ([fetch.cc:310-311](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L310-L311)),
> which can cause an activated thread to be skipped by `getFetchingThread()`.
> A hardware implementation **must** always add the activated thread to the
> priority arbiter (round-robin pointer or equivalent) when `clearStates(tid)`
> is called. Failure to do so results in the thread being starved indefinitely
> until it is added by other means (e.g., the next `resetStage()` call).

> **HW Design Note:** A hardware implementation should support at least
> `RoundRobin` and make the fetch policy configurable. `IQCount` and
> `LSQCount` require the backward bus to carry per-thread resource counts
> from IEW (see `fromIEW->iewInfo[tid].iqCount` and
> `fromIEW->iewInfo[tid].ldstqCount`).

**Fetch Policy Summary:**

| Policy | Arbiter Type | Backward Bus Dependency | Hardware Complexity | Default |
|--------|-------------|------------------------|--------------------| -------|
| `RoundRobin` | Priority list rotation | None | Low — circular pointer + priority mux | Yes |
| `IQCount` | Min-value comparator | `iewInfo[tid].iqCount` (IEW → Fetch) | Medium — per-thread comparator tree | No |
| `LSQCount` | Min-value comparator | `iewInfo[tid].ldstqCount` (IEW → Fetch) | Medium — per-thread comparator tree | No |
| `Branch` | N/A (unimplemented) | N/A | Out of scope | No |

> **`numFetchingThreads` interaction with SMT policy:** In `tick()`, the
> fetch loop is called `numFetchingThreads` times per cycle
> ([fetch.cc:850-854](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L850-L854)),
> and each call to `fetch()` invokes `getFetchingThread()` to select one
> thread via the configured SMT policy. When `numFetchingThreads < numThreads`,
> not all eligible threads may be fetched in a given cycle — the policy selects
> `numFetchingThreads` threads per cycle, and some threads may not be selected.
> When `numFetchingThreads >= numThreads`, all eligible threads get a chance to
> fetch each cycle (subject to the policy's priority ordering). For hardware,
> `numFetchingThreads` determines the number of parallel fetch datapaths or
> the time-multiplexing factor. A value of 1 means only one thread fetches per
> cycle; a value equal to `numThreads` allows all threads to fetch concurrently
> (if eligible). The default is 1 in gem5
> (`smtNumFetchingThreads` at [fetch.cc:134](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L134)).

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

> **Commit vs. Decode squash distinction:** The two squash sources differ in
> their CPU-level cleanup: `squashFromCommit()` calls
> `cpu->removeInstsNotInROB(tid)` ([fetch.cc:706](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L706))
> because the squash may target an instruction already in the ROB, requiring
> removal of all instructions not yet committed. `squashFromDecode()` calls
> `cpu->removeInstsUntil(seq_num, tid)` ([fetch.cc:700-707](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L700-L707))
> because the squash targets an instruction before the ROB, requiring removal
> only up to the specified sequence number. Both call the same `doSquash()`
> for Fetch-internal cleanup. This distinction is a CPU-level concern that
> affects Fetch's interface to the CPU but not Fetch-internal logic.
>
> **`doneSeqNum`/`seqnum` vs. `bb_idx` orthogonality:** The `doneSeqNum`
> (from Commit) and `seqnum` (from Decode) signals are used **exclusively**
> for CPU-level instruction removal (`removeInstsNotInROB`,
> `removeInstsUntil`). They are **orthogonal** to the `bb_idx`-based BPU
> squash mechanism — BPU squash/commit operations use `bb_idx` as the
> universal index, not `seqnum`. The `ft_seqnum` field in FTQ entries is
> pass-through only, carried for CPU-level instruction tracking; it is not
> consumed by BPU logic. See Section 3.1 (`ft_seqnum` field note) and
> Section 3.6 for the full signal-level distinction.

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
   (For the full `cacheBlocked` semantics and per-thread deviation, see
   Section 2.2.)
   **Per-thread deviation:** With per-thread `cacheBlocked[tid]`, the
   global serialization concern no longer applies. A hardware
   implementation using per-thread miss tracking **should clear
   `cacheBlocked[tid]` on squash** for the squashed thread, since no
   other thread's I-cache access is blocked by this thread's outstanding
   miss. This eliminates the unnecessary stall window between squash and
   `recvReqRetry()` that exists in gem5's global-flag design. The stale
   response from the squashed request will still be discarded by
   `processCacheCompletion()` (the `fetchStatus != IcacheWaitResponse`
   check), so clearing `cacheBlocked[tid]` on squash is safe.
7. Set `fetchStatus[tid] = Squashing`.
8. Clear `fetchQueue[tid]`.
9. Set `delayedCommit[tid] = true` (conservative — prevents interrupt
   handling during squash recovery).

**`checkSignalsAndUpdate()` priority order** ([fetch.cc:919-1002](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L919-L1002)):
The function evaluates backward bus signals in strict priority order. The
first matching condition causes an immediate return; lower-priority conditions
are skipped:

| Priority | Condition | New Status / Action | Source |
|----------|-----------|--------------------|--------|
| 1 | `fromDecode->decodeBlock[tid]` | `stalls[tid].decode = true` | Decode |
| 1 | `fromDecode->decodeUnblock[tid]` | `stalls[tid].decode = false` (assert mutual exclusion) | Decode |
| 2 | `fromCommit->commitInfo[tid].squash` | `squashFromCommit()` → `doSquash()` + `removeInstsNotInROB(tid)`. Returns. | Commit |
| 3 | `fromCommit->commitInfo[tid].trapPending` | `fetchStatus[tid] = TrapPending`. Returns. | Commit |
| 4 | `fromDecode->decodeInfo[tid].squash` && `fetchStatus[tid] != Squashing` | `squashFromDecode()` → `doSquash()` + `removeInstsUntil(seq_num, tid)`. Returns. | Decode |
| 5 | `checkStall(tid)` && not in {IcacheWaitResponse, IcacheWaitRetry, ItlbWait, FtqWait, QuiescePending} | `fetchStatus[tid] = Blocked`. Returns. | Internal |
| 6 | `fetchStatus[tid] == Blocked` or `Squashing` | `Running` (or `FtqWait` if `ftq->isEmpty(tid)`) | FSM |
| 7 | `fetchStatus[tid] == FtqWait` && `!ftq->isEmpty(tid)` | `Running` | FSM |
| — | None of the above | No change (returns `false`) | — |

> **Commit squash priority over decode squash:** If both arrive in the same
> cycle, Commit's squash is processed first (priority 2) and returns
> immediately, so the decode squash (priority 4) is skipped. This matches the
> BAC FSM priority order.
>
> **Decode `block`/`unblock` priority:** These are processed first (priority 1)
> in the function body, before squash checks. This means a `decodeUnblock` for
> a previously-blocked thread can co-occur with a Commit squash in the same
> cycle. The squash takes priority in terms of effect, but the stall flag
> update is "free."

**Decode-block/unblock** (non-squash backpressure):
- `fromDecode->decodeBlock[tid]` sets `stalls[tid].decode = true`.
- `fromDecode->decodeUnblock[tid]` clears `stalls[tid].decode`.
- These only affect the fetchQueue drain (Section 2.7), not the fetch loop.
- For the hardware stall signal mapping, see Section 2.21 (`decode_stall`).
- For the interface signal definitions, see Section 3.6 (`bc_decode_block_to_fetch`, `bc_decode_unblock_to_fetch`).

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
signals. The primary approach for a hardware implementation is to embed
the fault in the instruction data (matching gem5 behavior):

1. A NOP `DynInst` is created with `instruction->fault = fault`.
2. The NOP is marked with `instruction->setNotAnInst()` and
   `instruction->setPredTarg(fetch_pc)`.
3. The NOP is pushed onto `fetchQueue[tid]` and flows through Decode →
   Rename → IEW → Commit, where the fault is eventually handled.
4. The thread enters `TrapPending` and stalls until Commit processes the
   fault (or a squash redirects it).

If the fetchQueue is full when the fault occurs, `finishTranslationEvent`
delays fault injection by one cycle (scheduled via the event queue).

> **Sideband fault signals (optional alternative):** Sideband fault signals
> (`fd_fetch_fault`, `fd_fault_seqnum`) may be used instead of embedding the
> fault in the instruction object. However, this introduces redundancy with
> the instruction-carried `fd_inst_fault` field (Section 3.3) and requires
> additional wiring. The embedded-fault approach is **recommended as the
> primary mechanism** for consistency with the rest of the pipeline, which
> reads faults from the instruction object. If sideband signals are used,
> the `fd_inst_fault` field in the instruction data should be set to
> `NoFault` to avoid double-fault reporting. A hardware implementation must
> choose one convention (embedded or sideband), not both. See Section 3.2
> for the sideband signal definitions.

### 2.14 Micro-op ROM (`inRom`) Handling

Some ISAs (notably x86) store complex instructions in a micro-op ROM. When
the current PC's micro-op code point indicates a ROM entry
(`isRomMicroPC(this_pc.microPC())` returns true), the fetch loop takes a
different path:

1. **ROM micro-op extraction**: Instead of decoding from the fetch buffer,
   micro-ops are fetched via `dec_ptr->fetchRomMicroop(this_pc.microPC(),
   curMacroop)`. This bypasses the I-cache and decoder entirely for the ROM
   sequence. The `curMacroop` parameter provides the parent macro-op context
   to the ROM fetch, enabling the ROM micro-op to reference the original
   instruction's operands.

2. **`inRom` flag**: The `inRom` boolean is evaluated at the start of each
   outer loop iteration from `isRomMicroPC(this_pc.microPC())`. When `inRom`
   is true:
   - The `needMem` check (whether to fetch bytes from the I-cache) is
     suppressed — ROM micro-ops do not require instruction bytes
     (`needMem = !inRom && !curMacroop && !dec_ptr->instReady()` at
     [fetch.cc:1213](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1213)).
   - The `fetchBufferValid` / `fetchBufferPC` comparison is skipped.
   - The I-cache access guard in `fetch()` (`!inRom && !macroop[tid]`) ensures
     no I-cache request is issued while executing from ROM.
   - The inner `do` loop's decode-from-buffer path (`!(curMacroop || inRom)`)
     is skipped; instead, the ROM extraction path is taken unconditionally.

3. **ROM sequence lifecycle**: A ROM sequence is entered when a decoded
   macro-op's micro-PC points to a ROM address. The lifecycle proceeds as
   follows:

   | Phase | Condition | Action |
   |-------|-----------|--------|
   | **Entry** | `isRomMicroPC(this_pc.microPC())` true after macro-op decode | `inRom = true`; fetch loop takes ROM path |
   | **Iteration** | `inRom` true, not last micro-op | Extract micro-op via `fetchRomMicroop()`, build `DynInst`, advance micro-PC via `staticInst->advancePC()` (handled by `bac->updatePC()`) |
   | **Exit** | `staticInst->isLastMicroop()` true, or PC advances to non-ROM address | `newMacro = true`; `fetchAddr` and `blkOffset` recalculated from new PC; `curMacroop` cleared; `inRom` re-evaluated to `false` |
   | **Post-exit** | `inRom = false`, `newMacro = true` | Normal I-cache access resumes; `fetchAddr` may point to a different cache block, triggering a new I-cache request |

   The `inRom` flag is re-evaluated at three points in the fetch loop:
   - At the start of the outer `while` loop iteration
     ([fetch.cc:1095](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1095)).
   - After `this_pc` is updated from `next_pc` inside the inner `do` loop
     ([fetch.cc:1306](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1306)).
   - At the end of the outer loop, before the next iteration
     ([fetch.cc:1358](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1358)).

4. **ROM exit and `newMacro` interaction**: When the last ROM micro-op is
   extracted, `staticInst->isLastMicroop()` sets `newMacro = true`. The
   `newMacro` handling (Section 2.15) then recalculates `fetchAddr` and
   `blkOffset` from the new PC and clears `curMacroop`. This transition is
   **uniform** — `newMacro` handles ROM exit the same way it handles macro-op
   exit. There is no special precedence between `inRom` and `newMacro`;
   `newMacro` always drives the transition when set, regardless of whether
   the sequence was from ROM or from a macro-op. After `newMacro` processing,
   `inRom` is re-evaluated from the updated `this_pc.microPC()`, which will
   be `false` for a normal post-ROM PC.

5. **Pipelined access suppression**: Pipelined I-cache prefetches are
   suppressed while `inRom` is true. The `pipelineIcacheAccesses()` function
   checks `isRomMicroPC(this_pc.microPC())` at
   [fetch.cc:1583](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1583) and
   returns immediately if true. The `issuePipelinedIfetch` guard in `tick()`
   also suppresses prefetches for threads in `IcacheWaitResponse`, `ItlbWait`,
   `FtqWait`, `IcacheWaitRetry`, or `QuiescePending` states, or with a
   pending macro-op or ROM micro-PC.

> **HW Design Note:** The micro-op ROM is a read-only structure (typically a
> small SRAM or hardwired logic) that maps a micro-op PC to a pre-encoded
> micro-op. A hardware implementation should model the ROM as a synchronous
> read with 1-cycle latency (or combinational read if timing permits). The
> ROM address is `this_pc.microPC()`; the ROM data output is the decoded
> `StaticInst` equivalent. The ROM size is ISA-dependent (x86 typically has
> 64–256 entries). The `isRomMicroPC()` check is a simple range comparison
> on the micro-PC field.
>
> **`inRom` and fetch loop termination:** ROM micro-ops count against the
> `numInst < fetchWidth` loop termination condition exactly like normal
> instructions — each ROM micro-op increments `numInst` by 1 via `buildInst()`
> ([fetch.cc:1276-1280](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1276-L1280)).
> When `numInst` reaches `fetchWidth`, the loop terminates even if more ROM
> micro-ops remain in the sequence. The remaining micro-ops will be extracted
> in subsequent cycles. The `curMacroop` state is preserved across cycles via
> `macroop[tid]` ([fetch.cc:1383](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1383)),
> and `inRom` is re-evaluated at the start of the next cycle's fetch loop.
> Similarly, `fetchQueue[tid].size() >= fetchQueueSize` terminates the loop
> even during a ROM sequence.
>
> **FSM behavior during macro-op/ROM sequences:** While extracting micro-ops
> from a macro-op or ROM sequence, the thread remains in the `Running` state.
> The FSM does not transition — the extraction is entirely within the inner
> `do` loop of `fetch()`. The FSM only transitions when:
> - The loop terminates due to `numInst >= fetchWidth` or `fetchQueue` full
>   (thread stays `Running`, resumes next cycle)
> - A `predictedBranch` is detected from `bac->updatePC()` (thread stays
>   `Running` but the loop breaks; BAC redirect occurs)
> - A quiesce instruction is detected (thread transitions to `QuiescePending`)
> - A squash arrives from Commit or Decode (thread transitions to `Squashing`,
>   which clears `macroop[tid]` and resets the decoder)
> - An I-cache miss occurs when `newMacro` triggers a new I-cache access
>   (thread transitions to `ItlbWait`/`IcacheWaitResponse`)
>
> The key invariant is: macro-op/ROM extraction is a *within-cycle* loop
> iteration, not an FSM state transition. The FSM state (`Running`) remains
> stable throughout the sequence unless an external event (squash, interrupt)
> or a new I-cache access requirement causes a transition.

### 2.15 `newMacro` Flag and Macroop Transition Logic

The `newMacro` flag controls transitions between macro-op sequences and
new instructions within the fetch loop. It is evaluated after each instruction
is built:

```
newMacro = staticInst->isLastMicroop()  (if curMacroop or inRom)
newMacro |= this_pc.instAddr() != next_pc->instAddr()  (always)
```

When `newMacro` is true:

1. **Recalculate `fetchAddr`**: `fetchAddr = this_pc.instAddr() & pc_mask`.
   The new instruction may reside at a different cache line or fetch buffer
   segment.

2. **Recalculate `blkOffset`**: `blkOffset = (fetchAddr - fetchBufferPC[tid])
   / instSize`. This re-indexes into the fetch buffer at the new PC's
   position.

3. **Reset `pcOffset`**: `pcOffset = 0`. The byte offset within the current
   instruction is cleared since a new instruction (not a continuation of a
   macro-op) is starting.

4. **Clear `curMacroop`**: `curMacroop = NULL`. The macro-op sequence has
   ended; the next iteration will decode a new instruction from the fetch
   buffer or ROM.

When `newMacro` is false and the instruction is not a macro-op, `pcOffset`
is also reset to 0 (the instruction was fully decoded from the current
decoder state). When `newMacro` is false and the instruction **is** a
macro-op, `pcOffset` and `blkOffset` are preserved for the next micro-op
iteration.

> **`newMacro` and `inRom` interaction:** The `newMacro` flag is set from
> two sources when `curMacroop || inRom` is true:
> 1. `staticInst->isLastMicroop()` — set when the current micro-op is the
>    last in its sequence (applies to both ROM and non-ROM macro-ops).
> 2. `this_pc.instAddr() != next_pc->instAddr()` — set when the PC jumps to
>    a different instruction address (e.g., branch taken, or ROM sequence
>    exits to a new instruction).
>
> When `inRom` is true and `newMacro` becomes true (last ROM micro-op), the
> `newMacro` handling executes uniformly: `fetchAddr` is recalculated from the
> new PC, `blkOffset` is recalculated, `pcOffset` is reset, and `curMacroop`
> is cleared. After this, `inRom` is re-evaluated from the updated
> `this_pc.microPC()`, which will be `false` for a normal post-ROM PC. There
> is no special precedence — `newMacro` always drives the transition
> regardless of whether the sequence was from ROM or a macro-op.

### 2.16 `curFT` Lifecycle in the Fetch Loop

The `curFT` pointer tracks the current fetch
target entry from the FTQ. Its lifecycle within the fetch loop is:

1. **Initialization**: `curFT = ftq->readHead(tid)` at the start of `fetch()`,
   after the `ftqReady()` check passes.

2. **Range check**: Before entering the extraction loop, `curFT->inRange(
   this_pc.instAddr())` is verified. If the PC is outside the range,
   `bacResteer()` is called and the function returns.

3. **Range assertion**: Inside the inner loop, `assert(!curFT || curFT->
   inRange(this_pc.instAddr()))` ensures the PC remains within the target.

4. **Exhaustion**: When the PC advances beyond the fetch target's range
   (`!curFT->inRange(this_pc.instAddr())`), `curFT` is set to `nullptr`.

5. **FTQ pop and reload**: When `curFT` is null,
   `ftq->popHead(tid)` is called. If successful and bandwidth limits
   (`maxFTPerCycle`, `maxTakenPredPerCycle`) allow, `curFT` is reloaded via
   `ftq->readHead(tid)`. If `popHead()` fails (BPU history not yet reconciled),
   `mispredict` is set (note: this C++ variable name is a legacy misnomer —
   the condition is a Fetch resteer, not a mispredict; see Frontend Block Spec
   Section 3.5.1, squash type 3) and the loop breaks.

6. **Loop termination**: The outer loop also checks `!ftq->isReady(tid) ||
   !curFT`, breaking if the FTQ has no more valid entries.

7. **`bb_idx` extraction**: When a fetch target is consumed via `readHead()`,
   the FTQ entry's `bb_idx` and `bpu_history_valid` fields are read. The
   `bb_idx` is carried into each `DynInst` created from this fetch target
   (via `fd_inst_bb_idx`, Section 3.3) so it can reach the ROB for O(1)
   squash and commit operations. The `bpu_history_valid` flag indicates
   whether the BPU history for this entry has been reconciled via
   `updatePreDecode()` — if still `True` when `popHead()` is called, the
   pop fails (Section 3.1a).

### 2.17 `fetchOffset` / `pcOffset` Semantics

Fetch maintains two related but distinct offset variables:

- **`fetchOffset[tid]`**: A per-thread persistent state variable stored across
  cycles. It represents the byte offset from the current instruction's PC to
  the next byte to feed into the decoder. It is:
  - Reset to 0 on squash (`doSquash()`).
  - Reset to 0 on thread activation (`clearStates()`).
  - Updated each cycle by the fetch loop (set to the final `pcOffset` value
    at the end of `fetch()`).
  - Used at the start of `fetch()` to compute the initial `fetchAddr`.

- **`pcOffset`**: A local variable within the `fetch()` function. It
  represents the byte offset from the current instruction's PC to the next
  byte to feed into the decoder **within the current cycle's fetch loop**. It
  is:
  - Initialized from `fetchOffset[tid]` at the start of `fetch()`.
  - Incremented by `instSize` when `dec_ptr->needMoreBytes()` is true
    (variable-width ISA requiring more bytes).
  - Reset to 0 when a new instruction is fully decoded (non-macro-op) or
    when `newMacro` is true.
  - Written back to `fetchOffset[tid]` at the end of `fetch()`.

The relationship: `fetchAddr = (this_pc.instAddr() + pcOffset) & pc_mask`.
This computes the actual memory address from which to fetch the next chunk of
instruction bytes, accounting for any partial decode from the previous cycle.

> **Variable-width ISA note:** For variable-width ISAs (e.g., x86), a single
> instruction may span multiple `instSize` chunks. In this case, `pcOffset`
> accumulates across successive `needMoreBytes()` iterations: each iteration
> adds `instSize` to `pcOffset`, advancing the byte-feeding position within
> the current instruction. `pcOffset` thus represents the total number of
> bytes fed to the decoder beyond the instruction's start address. When the
> instruction is finally complete (`instReady()` returns true), `pcOffset` is
> reset to 0 (for non-macro-ops) or preserved (for macro-op continuations).
> The key invariant is: `this_pc.instAddr() + pcOffset` always points to the
> next byte the decoder has not yet consumed for the current instruction.
>
> **Cross-reference with FTQ spec:** The `fetchOffset[tid]` value is used in
> conjunction with the FTQ's fetch target range (`start_pc` to `end_pc`) to
> compute the effective fetch address. When a new FTQ entry is consumed
> (`popHead()` succeeds), `fetchOffset[tid]` is carried forward from the
> previous cycle — it is not reset by FTQ entry transitions. Only `doSquash()`
> resets `fetchOffset[tid]` to 0. The FTQ block spec (Section 2.2) defines
> the `start_pc`/`end_pc` fields that bound the fetch address computed from
> `fetchOffset`.

### 2.18 `blkOffset` and `numInsts` Calculations

Two key variables index into the fetch buffer:

- **`numInsts`**: `const unsigned numInsts = fetchBufferSize / instSize`.
  This is the maximum number of instruction-sized chunks that fit in one
  fetch buffer segment. It defines the upper bound of `blkOffset`.

- **`blkOffset`**: `unsigned blkOffset = (fetchAddr - fetchBufferPC[tid]) /
  instSize`. This is the index (in instruction-sized chunks) of the current
  read position within `fetchBuffer[tid]`. It is:
  - Calculated from `fetchAddr` and `fetchBufferPC[tid]` at the start of the
    fetch loop.
  - Incremented by 1 when `dec_ptr->needMoreBytes()` is true (each increment
    advances by one `instSize` chunk).
  - Recalculated when `newMacro` is true (the PC has jumped to a new address).
  - Compared against `numInsts` to detect fetch buffer exhaustion
    (`blkOffset >= numInsts` causes the loop to break).

Bytes are copied from the fetch buffer at offset `blkOffset * instSize`:
```
memcpy(dec_ptr->moreBytesPtr(), fetchBuffer[tid] + blkOffset * instSize, instSize)
```

> **Alignment invariant:** The `blkOffset` calculation
> `(fetchAddr - fetchBufferPC[tid]) / instSize` assumes that
> `fetchAddr >= fetchBufferPC[tid]` and that the difference is a multiple of
> `instSize`. This invariant holds because: (1) `fetchBufferPC[tid]` is
> aligned to `fetchBufferAlignPC()` (a `fetchBufferSize` boundary), which is
> always a multiple of `instSize`; (2) `fetchAddr` is derived from
> `(this_pc.instAddr() + pcOffset) & pc_mask`, where `pcOffset` is always a
> multiple of `instSize` (incremented by `instSize` each iteration). For
> hardware implementation, if `instSize` is a power of 2 (which is true for
> all current gem5 ISA configurations — x86 uses `instSize = 1`, ARM/RISC-V
> use `instSize = 4`), the division reduces to a right-shift. If a
> non-power-of-2 `instSize` is needed, `blkOffset` should be maintained
> incrementally (incrementing by 1 each iteration) rather than recalculated
> from the address difference.
>
> **Cross-reference with FTQ spec:** The `blkOffset` calculation depends on
> `fetchBufferPC[tid]`, which is set from the aligned fetch address at
> translation completion time (Section 2.2). The FTQ's fetch target range
> determines when `fetchAddr` crosses a fetch target boundary, which triggers
> `curFT = nullptr` and a `popHead()` operation. The `blkOffset` is
> recalculated after `newMacro` processing (Section 2.15) when the PC jumps
> to a new address, potentially in a different fetch buffer segment. The FTQ
> block spec (Section 2.2) defines the `start_pc`/`end_pc` fields that
> determine when the fetch target is exhausted.

> **`pcOffset` / `blkOffset` update site summary:** For hardware implementation,
> the following table lists all sites where these variables are modified:
>
> | Variable | Update Site | Action | C++ Reference |
> |----------|-------------|--------|---------------|
> | `pcOffset` | Start of `fetch()` | Initialize from `fetchOffset[tid]` | [fetch.cc:1092](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1092) |
> | `pcOffset` | `needMoreBytes()` true | `pcOffset += instSize` | [fetch.cc:1237](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1237) |
> | `pcOffset` | Instruction complete (non-macro) | Reset to 0 | [fetch.cc:1254](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1254) |
> | `pcOffset` | `newMacro` true | Reset to 0 | [fetch.cc:1311](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1311) |
> | `pcOffset` | End of `fetch()` | Write back to `fetchOffset[tid]` | [fetch.cc:1384](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1384) |
> | `blkOffset` | Start of fetch loop iteration | Compute `(fetchAddr - fetchBufferPC[tid]) / instSize` | [fetch.cc:1188](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1188) |
> | `blkOffset` | `needMoreBytes()` true | `blkOffset += 1` | [fetch.cc:1235](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1235) |
> | `blkOffset` | `newMacro` true | Recompute from new `fetchAddr` | [fetch.cc:1310](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1310) |

### 2.19 Drain Stall Mechanism

The `drainStall()` mechanism allows the CPU to stop fetching from a thread
that has reached a safe drain point. Key properties:

- **Same-cycle CPU-internal signal**: Unlike other backward bus signals that
  traverse the TimeBuffer with configurable delays, `drainStall()` is called
  directly by the CPU's commit stage within the same cycle. It sets
  `stalls[tid].drain = true` immediately — no pipeline register delay.

- **Check**: `checkStall(tid)` returns true when `stalls[tid].drain` is set.
  This causes the thread to transition to `Blocked` (unless already in a wait
  state like `IcacheWaitResponse`, `IcacheWaitRetry`, `ItlbWait`, `FtqWait`,
  or `QuiescePending`).

- **Release**: `drainResume()` clears `stalls[tid].drain` for all threads,
  allowing them to resume fetching.

- **Drain sanity**: `isDrained()` verifies that all threads are either `Idle`
  or `Blocked` with `drain` set, and that no `finishTranslationEvent` is
  pending. The full check at [fetch.cc:422-450](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L422-L450)
  verifies: (1) all `fetchQueue[tid]` are empty, (2) all threads are `Idle` or
  `Blocked` with `drain` set, (3) `retryPkt == NULL`, (4) `cacheBlocked ==
  false` (see Section 2.2 for `cacheBlocked` semantics and per-thread deviation), (5) `interruptPending == false`, (6) all `memReq[tid] == NULL`, and
  (7) `finishTranslationEvent` is not scheduled. A hardware implementation
  should check the equivalent conditions: `fault_pending_valid[tid] == 0` for
  all threads (replaces condition 7), plus conditions 1–6.

- **`wakeFromQuiesce()` companion mechanism**: When a thread is in
  `QuiescePending` state (halted due to a quiesce instruction),
  `wakeFromQuiesce()` transitions it back to `Running`. Like `drainStall()`,
  this is a same-cycle CPU-internal call with no TimeBuffer delay. **C++
  limitation:** gem5 hardcodes thread 0 in `wakeFromQuiesce()`
  ([fetch.cc:475](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L475)); a hardware
  implementation must accept a `tid` parameter: `wakeFromQuiesce(tid)` sets
  `fetchStatus[tid] = Running` (see Section 5.2, `QuiescePending` row, and
  Section 7.2). **SMT interaction:** When one thread is in `QuiescePending`,
  other threads can still fetch normally — the quiesce state is per-thread and
  does not affect other threads' fetch operation. A hardware implementation
  **must** support per-thread quiesce wake: `wakeFromQuiesce(tid)` must set
  `fetchStatus[tid] = Running` for the specified thread only, without affecting
  other threads' states.

### 2.20 `tick()` Orchestration and Output Structure Management

The `tick()` function orchestrates the entire fetch stage each cycle:

1. **Reset per-cycle state**: `wroteToTimeBuffer = false`, `numInst = 0`,
   `issuePipelinedIfetch[i] = false` for all threads.

2. **Check signals**: For each active thread, `checkSignalsAndUpdate(tid)`
   processes backward bus signals (squash, trap, decode block/unblock, drain
   stall) and updates `fetchStatus[tid]`.

3. **Interrupt handling** (FullSystem only): `interruptPending` is set/cleared
   from `fromCommit->commitInfo[0].interruptPending` and
   `fromCommit->commitInfo[0].clearInterrupt`. **C++ limitation:** gem5
   hardcodes thread 0 here ([fetch.cc:841](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L841));
   the spec's per-thread `bc_interrupt_pending[tid]`/`bc_clear_interrupt[tid]`
   is a deliberate SMT improvement (see Section 3.6).

4. **Fetch loop**: For up to `numFetchingThreads` iterations, `fetch()` is
   called to perform instruction extraction for the selected thread.

5. **Statistics**: `fetchStats.nisnDist.sample(numInst)` records the number
   of instructions fetched this cycle.

6. **Status update**: If any status change occurred, `updateFetchStatus()`
   recalculates the global `Active`/`Inactive` status.

7. **Pipelined I-cache**: For each thread with `issuePipelinedIfetch` set,
   `pipelineIcacheAccesses()` issues the next I-cache request.

8. **FetchQueue drain to decode**: Up to `decodeWidth` instructions are
   drained from the per-thread fetchQueues into the `toDecode` TimeBuffer.
   Round-robin across active, non-stalled threads (random starting thread).
   Each drained instruction is written to `toDecode->insts[toDecode->size++]`.

9. **Activity tracking**: If `wroteToTimeBuffer` is true (instructions were
   fetched or drained), `cpu->activityThisCycle()` is called. The
   `wroteToTimeBuffer` flag is set by `buildInst()` (when instructions are
   pushed to the fetchQueue) and by the drain loop (when instructions are
   sent to decode). It is cleared at the start of each cycle.

10. **Reset**: `numInst = 0` at the end of tick.

### 2.21 Hardware Implementation Guide for the Fetch Loop

The software-style `fetch()` loop (Section 2.8) maps to a hardware datapath
with the following pipeline decomposition:

| Stage | Cycles | Function | HW Implementation |
|-------|--------|----------|-------------------|
| **F0: PC Select** | 1 | Select thread (SMT policy), compute `fetchAddr` from `pc[tid] + fetchOffset[tid]` | Thread arbiter + PC register + adder |
| **F1: Buffer Check** | 1 | Check `fetchBufferValid[tid]` and `fetchBufferPC[tid] == fetchBufferBlockPC`. If miss, initiate I-cache request. | Comparator + valid-bit check |
| **F2: Decode Feed** | 1 | Copy `instSize` bytes from `fetchBuffer[tid]` at `blkOffset` to decoder. Check `needMoreBytes()`. | SRAM read + byte mux |
| **F3: Decode** | 1–2 | Decoder produces `staticInst`. For macro-ops, extract micro-op. For ROM, fetch from ROM. | Decoder state machine + ROM read |
| **F4: Build Inst** | 1 | Allocate sequence number, create `DynInst`, push to `fetchQueue[tid]` | Free-list alloc + register write |
| **F5: PC Update** | 1 | `bac->updatePC()` — combinational within Fetch boundary. Check `newMacro`, update `fetchAddr`/`blkOffset`/`pcOffset`. | BAC interface + PC mux |

**Loop control in hardware:**

The software loop's exit conditions (Section 2.8) map to hardware stall
signals that gate the pipeline:

| Exit Condition | HW Stall Signal | Effect |
|----------------|-----------------|--------|
| `numInst >= fetchWidth` | `bw_stall` | Pipeline stalls; no new instructions extracted |
| `fetchQueue[tid].size() >= fetchQueueSize` | `fq_full_stall` | Pipeline stalls; F4 stage blocked |
| `predictedBranch` | `branch_stall` | Pipeline drains; PC redirected next cycle |
| `quiesce` | `quiesce_stall` | Thread enters `QuiescePending` |
| `blkOffset >= numInsts` | `buf_exhausted` | Triggers pipelined I-cache prefetch (Section 2.12) |
| `!fetchBufferValid` or block mismatch | `buf_miss` | Initiates I-cache request; thread enters wait state |
| FTQ exhausted | `ftq_stall` | Thread enters `FtqWait` |
| Interrupt pending | `intr_stall` | Fetch stalls until interrupt handled |
| `stalls[tid].decode == true` | `decode_stall` | FetchQueue drain to Decode halted; fetch loop continues filling fetchQueue. Asserted when `bc_decode_block_to_fetch[tid]` is received; cleared when `bc_decode_unblock_to_fetch[tid]` is received. Does **not** stall instruction extraction — only gates the output drain path. |

**Iteration model:** In gem5, the `while` loop iterates up to `fetchWidth`
times per cycle. In hardware, this maps to a `fetchWidth`-wide superscalar
datapath where F2–F5 are replicated `fetchWidth` times (or time-multiplexed
over `fetchWidth` cycles for a narrower implementation). The `do` loop (micro-op
extraction) maps to a micro-op sequencer that can emit multiple micro-ops per
cycle from a single macro-op decode.

> **Concrete iteration model recommendations:**
>
> | `fetchWidth` | Recommended HW approach | Rationale |
> |--------------|------------------------|-----------|
> | 1 | Single-issue, no replication | Simplest; F2–F5 are a single datapath |
> | 2–4 | Replicate F2–F5 `fetchWidth` times | Area-efficient for small widths; each lane processes one instruction per cycle |
> | 6–8 | Replicate F2–F4 `fetchWidth` times; share F5 (BAC) across pairs | BAC lookup is expensive; sharing reduces area with 1-cycle penalty for paired instructions |
>
> **Micro-op sequencer:** The `do` loop for macro-op expansion maps to a
> dedicated micro-op sequencer state machine:
> - **Input:** `staticInst` (macro-op), `microPC` counter
> - **Output:** one micro-op per cycle (or per F3–F4 pipeline stage)
> - **State:** `curMacroop`, `curMicroop`, `microPC` — these are the C++
>   variables at [fetch.hh:580-583](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L580-L583)
> - **Termination:** `staticInst->isLastMicroop(microPC)` returns true
> - **HW cost:** 1 small ROM (micro-op dispatch table) + `microPC` counter +
>   `curMacroop` register per thread. For a `fetchWidth`-wide implementation,
>   one sequencer per lane is needed if multiple macro-ops can be in flight
>   simultaneously; otherwise, a single sequencer with output buffering suffices.
>
> **Time-multiplexed alternative:** For area-constrained designs, F2–F5 can
> be time-multiplexed over `fetchWidth` sub-cycles within a single clock cycle.
> This requires a clock frequency of `fetchWidth × base_frequency` and is only
> practical for `fetchWidth ≤ 4`. The micro-op sequencer must be able to
> complete one micro-op per sub-cycle.

**Key timing constraint:** Stages F0–F1 must complete before F2 can proceed.
If the buffer check in F1 detects a miss, the pipeline flushes and the thread
enters the I-cache wait state. The pipelined I-cache prefetch (Section 2.12)
hides this latency by issuing F0–F1 for the next buffer segment in parallel
with F2–F5 for the current segment.

> **Consolidated critical path budget (1 GHz target, 1 ns cycle):**
>
> | Phase | Operation | Combinational Depth | Budget (ps) | Notes |
> |-------|-----------|---------------------|-------------|-------|
> | Phase 1 | Signal processing (`checkSignalsAndUpdate`) | Mux tree + priority encoder | 100–150 | 7-level priority chain; registered inputs from backward bus |
> | Phase 2 (F0) | PC select + FTQ head read | Adder + comparator | 100–150 | `fetchAddr` computation + FTQ range check |
> | Phase 2 (F1) | Buffer check | Comparator + valid-bit | 50–100 | `fetchBufferPC` match + `fetchBufferValid` check |
> | Phase 2 (F2) | Decoder byte feed | SRAM read + byte mux | 100–150 | `fetchBuffer` read at `blkOffset` offset |
> | Phase 2 (F3) | Instruction decode | ISA-specific | 150–300 | Fixed-width: 150 ps; variable-width: up to 300 ps |
> | Phase 2 (F4) | `buildInst` | Free-list alloc + register write | 100–150 | Sequence number increment + field population |
> | Phase 2 (F5) | `bac->updatePC()` | BTB tag match + way select | 300–400 | BPU lookup + target PC generation; potential critical path |
> | Phase 3 | Pipelined prefetch | Guard checks + request construction | 100–150 | Only if `issuePipelinedIfetch` is set |
> | Phase 4 | FetchQueue drain | FIFO read + TimeBuffer write | 100–150 | Up to `decodeWidth` instructions per cycle |
>
> **Total combinational budget per cycle:** The F0–F5 path is the dominant
> critical path. For a single-issue iteration, the total combinational depth
> is approximately 800–1250 ps. For a superscalar implementation with
> `fetchWidth > 1`, the F2–F5 stages are replicated per lane, but F5
> (`bac->updatePC()`) is typically shared or time-multiplexed. The
> `bac->updatePC()` path at 300–400 ps is the single most timing-critical
> component — if it cannot fit within the budget, it should be pipelined into
> a separate cycle (see Section 3.9 for the pipelining impact analysis).

### 2.22 I-Cache Miss and Back-Pressure: Consolidated Timeline

This section consolidates the I-cache miss handling flow from Sections 2.2,
4.1, and 5.2 into a single timeline for hardware implementation reference.

**I-Cache hit path (typical 2–3 cycles from request to instruction extraction):**

```
Cycle N:     Fetch detects buffer miss → fetchCacheLine() → ITLB translate
Cycle N+1:   ITLB hit → finishTranslation() → sendTimingReq() succeeds
             fetchStatus = IcacheWaitResponse
Cycle N+2:   processCacheCompletion() → fetchBuffer populated
             fetchStatus = IcacheAccessComplete
Cycle N+3:   fetch() → IcacheAccessComplete → Running → instruction extraction
```

**I-Cache miss path (variable latency, 10–40+ cycles):**

```
Cycle N:     Fetch detects buffer miss → fetchCacheLine() → ITLB translate
Cycle N+1:   ITLB hit → finishTranslation() → sendTimingReq() succeeds
             fetchStatus = IcacheWaitResponse
Cycle N+K:   processCacheCompletion() → fetchBuffer populated (K = cache miss latency)
             fetchStatus = IcacheAccessComplete
Cycle N+K+1: fetch() → IcacheAccessComplete → Running → instruction extraction
```

**I-Cache NACK path (MSHR full):**

```
Cycle N:     Fetch detects buffer miss → fetchCacheLine() → ITLB translate
Cycle N+1:   ITLB hit → finishTranslation() → sendTimingReq() FAILS (NACK)
             retryPkt saved, cacheBlocked = true
             fetchStatus = IcacheWaitRetry
             Other threads CANNOT issue I-cache requests (global cacheBlocked)
Cycle N+M:   recvReqRetry() fires → retryPkt re-sent
             If succeeds: cacheBlocked = false, fetchStatus = IcacheWaitResponse
             If fails again: retryPkt updated, cacheBlocked remains true
             (M = variable, depends on MSHR availability)
```

> **Same-cycle retry path:** `recvReqRetry()` re-sends `retryPkt` in the same
> cycle the retry signal arrives from the I-cache
> ([fetch.cc:1402-1432](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1402-L1432)).
> A hardware implementation must support this same-cycle retry path — the
> retry request must be constructed and sent within the same cycle the I-cache
> signals readiness, without an additional pipeline register delay.

**Squash during I-cache miss:**

```
Cycle N:     Thread in IcacheWaitResponse or IcacheWaitRetry
Cycle N+1:   checkSignalsAndUpdate() processes squash
             doSquash(): memReq[tid] = NULL, fetchQueue[tid].clear()
             fetchStatus = Squashing
             If retryTid == tid: retryPkt deleted, retryTid = InvalidThreadID
             cacheBlocked remains true until recvReqRetry() fires
Cycle N+2:   When stale response arrives: processCacheCompletion() discards
             (fetchStatus != IcacheWaitResponse or pkt->req != memReq[tid])
             When recvReqRetry() fires: finds retryPkt == NULL → cacheBlocked = false
```

**Key hardware constraints during I-cache miss:**

1. **Thread stall**: The thread with the outstanding miss is stalled in
   `IcacheWaitResponse` or `IcacheWaitRetry`. No instruction extraction occurs.

2. **Global serialization (gem5)**: `cacheBlocked` prevents ALL threads from
   issuing new I-cache requests. This is a **mandatory SMT deviation** —
   hardware must use per-thread miss tracking (Section 2.2).

3. **FetchQueue independence**: Other threads without outstanding misses can
   continue fetching and draining their fetchQueues (subject to `cacheBlocked`
   in gem5, or independently in the per-thread deviation).

4. **Pipelined prefetch suppression**: Threads in `IcacheWaitResponse`,
   `IcacheWaitRetry`, or `ItlbWait` suppress pipelined I-cache prefetches
   (Section 2.12).

5. **Response validation**: `processCacheCompletion()` validates the response
   against `fetchStatus` and `memReq[tid]` to discard stale responses from
   squashed requests (Section 2.2 step 4).

**SMT I-cache miss scenario (per-thread `cacheBlocked[tid]`):**

```
Cycle N:     Thread A: buffer miss → fetchCacheLine() → ITLB translate
             Thread B: Running → extracts instructions normally
Cycle N+1:   Thread A: ITLB hit → sendTimingReq() succeeds → IcacheWaitResponse
             Thread B: Running → continues extracting; drains fetchQueue to decode
Cycle N+K:   Thread A: processCacheCompletion() → fetchBuffer populated
             Thread B: Running → continues independently
Cycle N+K+1: Thread A: IcacheAccessComplete → Running → resumes extraction
```

With per-thread `cacheBlocked[tid]`, Thread A's miss does **not** block
Thread B's I-cache access. This is the key benefit over gem5's global
`cacheBlocked` flag, which would prevent Thread B from issuing any I-cache
request while Thread A's miss is outstanding.

### 2.23 Fetch Bandwidth Limitation Under Branch Prediction

Branch prediction interacts with fetch bandwidth in two ways:

1. **Predicted-taken branch terminates the fetch loop**: When
   `bac->updatePC()` returns true (predicted taken) or `this_pc.branching()`
   is true, `predictedBranch` is set, which terminates the instruction
   extraction loop immediately (Section 2.8). This means that a
   predicted-taken branch consumes fetch bandwidth only up to and including
   the branch instruction itself — subsequent instructions in the same fetch
   buffer are not extracted in the same cycle. In the C++ code,
   `predictedBranch |= this_pc.branching()` at
   [fetch.cc:1288](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1288) and
   `predictedBranch |= bac->updatePC(...)` at
   [fetch.cc:1291](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1291) set this
   flag.

2. **FTQ consumption bandwidth limits**: Two
   parameters limit fetch target consumption per cycle:
   - `maxFTPerCycle` (default 1): Maximum fetch targets consumed from the FTQ
     per cycle. When a fetch target is exhausted and `popHead()` succeeds,
     the next target is only consumed if `num_ft < maxFTPerCycle`.
     **Note:** This is a Fetch-side consumption limit, distinct from the
     BAC-side prediction throughput limit. The BAC block spec (Section 6)
     defines its own `maxFTPerCycle` parameter controlling prediction output
     rate — the Fetch-side limit governs how many FTQ entries Fetch can
     consume per cycle, while the BAC-side limit governs how many entries
     BAC can produce per cycle. The effective throughput is
     min(Fetch-side, BAC-side). Both parameters share the same Python
     configuration name (`BaseO3CPU.py:maxFTPerCycle`) but serve different
     roles; a hardware implementation should use distinct signal names
     (e.g., `maxFTConsumedPerCycle` for Fetch, `maxFTProducedPerCycle`
     for BAC) to avoid confusion.
   - `maxTakenPredPerCycle` (default 1): Maximum taken predictions consumed
     per cycle. When a predicted-taken branch exhausts a fetch target, the
     next target is only consumed if `num_taken < maxTakenPredPerCycle`.

   These limits prevent the fetch loop from consuming an unbounded number of
   FTQ entries in a single cycle when multiple small basic blocks are
   predicted. In the C++ code, the check at
   [fetch.cc:1341-1342](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1341-L1342)
   enforces both limits.

**Effective fetch bandwidth per cycle:**

| Scenario | Max Instructions/Cycle | Limiting Factor |
|----------|----------------------|-----------------|
| No predicted branches | `fetchWidth` | Fetch bandwidth limit |
| Predicted-taken branch at position B | B (≤ `fetchWidth`) | `predictedBranch` terminates loop |
| Multiple small basic blocks | `maxFTPerCycle` targets × instructions per target | FTQ consumption limit |
| Multiple taken predictions | `maxTakenPredPerCycle` taken branches | Taken prediction limit |

> **HW Design Note:** A hardware implementation should model `predictedBranch`
> as a pipeline kill signal that flushes subsequent instruction slots in the
> same cycle. The `maxFTPerCycle` and `maxTakenPredPerCycle` parameters map
> to credit counters that decrement on each FTQ pop and taken prediction
> respectively, gating further FTQ consumption when exhausted.
>
> **Performance note on `maxFTPerCycle`/`maxTakenPredPerCycle` defaults:**
> Both parameters default to 1 in gem5, which severely limits FTQ
> throughput when the FTQ contains multiple small basic blocks. With
> `maxFTPerCycle = 1`, Fetch can consume only one FTQ entry per cycle even
> if the entry contains a single instruction — this means a taken branch
> that ends a 1-instruction basic block limits effective fetch bandwidth to
> 1 instruction/cycle regardless of `fetchWidth`. A hardware implementation
> targeting high FTQ throughput should consider:
> - `maxFTPerCycle ≥ 2` to allow consuming the next FTQ entry in the same
>   cycle when the current entry is exhausted early
> - `maxTakenPredPerCycle ≥ 2` to allow crossing multiple taken predictions
>   per cycle
> - The tradeoff is increased FTQ read port bandwidth and more complex
>   `bac->updatePC()` call sequencing within a single cycle
> - For single-threaded configurations, these parameters have less impact
>   and can remain at 1
>
> **FTQ read port bandwidth implication for `maxFTPerCycle > 1`:** The current
> FTQ interface provides a single-entry head read (`readHead()` returns one
> `FetchTargetPtr` per call). When `maxFTPerCycle > 1`, Fetch must consume
> multiple FTQ entries per cycle. Two hardware implementation options exist:
>
> | Option | Description | Tradeoff |
> |--------|-------------|----------|
> | **Multi-cycle FTQ access** | Pipeline `popHead()` and `readHead()` across consecutive cycles within the same `fetch()` call. After consuming the current entry, issue `popHead()` and read the new head in the next cycle. | Increases fetch pipeline depth by 1 cycle per additional FTQ entry consumed. Simpler FTQ SRAM (single read port). |
> | **Multi-entry FTQ read port** | Provide a wider FTQ read port that returns `maxFTPerCycle` entries in parallel, matching the top-level spec's `ftq_entries[MaxWidth]` model (Section 3.1.2). | Increases FTQ SRAM port count (multi-way read). No additional pipeline depth. Higher SRAM area and power. |
>
> For `maxFTPerCycle = 1` (the default), neither option is needed — the
> single-entry read is sufficient. For `maxFTPerCycle ≥ 2`, option (a) is
> simpler but adds latency; option (b) matches the top-level spec's parallel
> model but increases FTQ complexity. A hardware implementation should choose
> based on the target `maxFTPerCycle` and the FTQ SRAM design.

### 2.24 Fetch Redirect: Consolidated Timeline

This section consolidates the fetch redirect (squash) timing from Sections 2.9,
2.11, and 4.5 into a single timeline.

**Commit-originated squash (branch mispredict):**

```
Cycle N:     Commit detects mispredict, writes toCommit time buffer wire 0
             bc_commit_pc[tid], bc_mispredict_inst[tid], bc_done_seqnum[tid]
Cycle N+1:   Fetch reads fromCommit wire -commitToFetchDelay (-1)
             checkSignalsAndUpdate() → squashFromCommit() → doSquash()
             fetchStatus = Squashing, fetchQueue cleared, PC updated
             BAC reads fromCommit wire -commitToBacDelay (-1) simultaneously
Cycle N+2:   Fetch: checkSignalsAndUpdate() → no squash signal → Running
             Fetch resumes from corrected PC
```

**Decode-originated squash:**

```
Cycle N:     Decode detects mispredict, writes toDecode time buffer wire 0
             bc_decode_squash_to_fetch[tid], bc_decode_next_pc[tid]
Cycle N+1:   Fetch reads fromDecode wire -decodeToFetchDelay (-1)
             checkSignalsAndUpdate() → squashFromDecode() → doSquash()
             fetchStatus = Squashing, fetchQueue cleared, PC updated
             BAC reads decode signals simultaneously for BPU recovery
Cycle N+2:   Fetch: checkSignalsAndUpdate() → no squash signal → Running
             Fetch resumes from corrected PC
```

**Fetch-originated redirect (bacResteer):**

```
Cycle N:     Fetch detects PC out of FTQ range or popHead() failure
             bacResteer() writes toBAC wire 0
             bc_fetch_squash[tid], bc_fetch_next_pc[tid]
             FTQ invalidated for this thread
Cycle N+1:   BAC reads fromFetch wire -fetchToBacDelay (-1)
             BAC: squashBpuHistories(tid) → bulk squash_to(oldest_anchor)
                  across all 5 linked-list SRAMs (O(1) tail pointer update)
             BAC: ftq.squash(tid) → reset FTQ linked list
             BAC resumes generateFetchTargets() from corrected PC
             (Background FSM begins freeing entries from oldest_anchor)
Cycle N+2:   BAC produces new FTQ entries
             Fetch receives new target and resumes
```

**Key timing properties:**

1. **Commit squash → Fetch**: 1-cycle pipeline register delay
   (`commitToFetchDelay = 1`). Fetch acts on the squash in the cycle after
   Commit produces it.

2. **Decode squash → Fetch**: 1-cycle pipeline register delay
   (`decodeToFetchDelay = 1`). Fetch acts on the squash in the cycle after
   Decode produces it.

3. **Fetch redirect → BAC**: 1-cycle pipeline register delay
   (`fetchToBacDelay = 1`). BAC receives the redirect in the cycle after
   Fetch produces it.

4. **Squash-to-resume latency**: 2 cycles minimum (1 cycle for squash
   processing + 1 cycle for state transition to `Running`). During
   `Squashing`, no instructions are fetched.

5. **Squash priority**: Commit squash > Decode squash. If both arrive in the
   same cycle, Commit squash takes precedence (checked first in
   `checkSignalsAndUpdate()`).

6. **Outstanding I-cache request on squash**: `memReq[tid]` is set to NULL.
   The stale response is silently discarded when it arrives
   (Section 2.22). `cacheBlocked` is NOT cleared until `recvReqRetry()`
   fires (Section 2.2 step 6; for full `cacheBlocked` semantics and
   per-thread deviation, see Section 2.2).

---

## 3. Interfaces

### 3.1 FTQ → Fetch: `ftq_to_fetch`

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_head_entry` | Struct | Single FTQ head entry (ft_seqnum, start_pc, end_pc, pred_target, is_branch, branch_taken, bb_idx, bpu_history_valid). See FTQ Block Spec Section 2.1 for field definitions. |
| `ftq_head_valid` | 1 | FTQ head entry is valid (maps to `ftq->isHeadReady(tid)`) |
| `ftq_entry_count` | log2(FTQSize+1) | Number of valid entries for the active thread this cycle |
| `ftq_empty[MaxThreads]` | MaxThreads | FTQ is empty per thread (stall fetch) |
| `ftq_head_ready[MaxThreads]` | MaxThreads | Per-thread head entry is ready for consumption. Fetch uses this as the primary gate before reading `ftq_head_entry`. |

> **`ft_seqnum` field note:** The `ft_seqnum` field in `ftq_head_entry` is
> **pass-through only** — it is carried from the fetch target for CPU-level
> instruction tracking (e.g., `doneSeqNum` comparisons in
> `cpu->removeInstsUntil()` during decode-originated squash), but it is **not
> used for BPU squash/commit operations**, which use `bb_idx` exclusively.
> The `bb_idx` field is the universal index for all BPU operations (squash,
> commit, recovery). See Section 2.11 and Section 3.6 for the distinction
> between `doneSeqNum`/`seqnum` (CPU-level instruction removal) and
> `bb_idx`-based BPU squash.

> **ftq_full routing note:** The `ftq_full[MaxThreads]` back-pressure signal
> is routed via a **dedicated wire from FTQ to BAC**, not through Fetch.
> It is **not** part of the `ftq_to_fetch` interface. BAC reads `ftq_full`
> directly to gate prediction output. The FTQ block spec (Section 3.6) and
> BAC block spec (Section 3.5) are authoritative for this signal. Previous
> versions of this spec listed it under `ftq_to_fetch` for documentation
> convenience — it has been removed from this table to reflect the correct
> routing.

> In gem5, this interface is mediated through the `FTQ` object methods
> (`isHeadReady()`, `readHead()`, `popHead()`, `isEmpty()`, `isFull()`,
> `invalidate()`). A hardware implementation should expose these as
> operations on the FTQ's linked-list StorageManager (see Frontend Block
> Spec Section 2.2). The `ftq_head_entry` signal corresponds to a
> `get_oldest(tid)` read of the head entry's payload; only one entry is
> consumed per access (not an array). The `popHead()` operation maps to
> `release_head(tid)` on the StorageManager.

### 3.1a Fetch → FTQ: `pop_head` Interface (Dequeue Control)

The `popHead()` operation is the dequeue mechanism for FTQ entries. When Fetch
has consumed all instructions in the current fetch target's range, it asserts
`pop_head_req_valid` to advance to the next entry. The FTQ responds with
`pop_head_resp_success` indicating whether the pop succeeded. See the FTQ block
spec Section 3.4 for the full signal table and handshake protocol.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `pop_head_req_valid` | 1 | Fetch → FTQ | Request to pop the head entry |
| `pop_head_req_tid` | ThreadIdWidth | Fetch → FTQ | Thread ID |
| `pop_head_resp_valid` | 1 | FTQ → Fetch | Pop completed |
| `pop_head_resp_success` | 1 | FTQ → Fetch | Pop succeeded (true) or failed (false) |
| `pop_head_resp_fail_reason` | 2 | FTQ → Fetch | Failure reason code (0: bpu_history_valid, 1: Locked) |
| `ftq_invalidate[MaxThreads]` | MaxThreads | Fetch → FTQ | Invalidate FTQ for this thread. Asserted by Fetch's `bacResteer()` at [fetch.cc:769](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L769). Sets FTQ to `Invalid` if non-empty; idempotent if already `Invalid`. Two use cases: (1) after `popHead()` failure where FTQ is already `Invalid` (no-op), (2) after PC out-of-range detection where FTQ is `Valid` (transitions to `Invalid`). Asserted for one cycle. Combinational — takes effect immediately. **Note:** `ftq_invalidate` is distinct from `ftq.squash(tid)`: `ftq_invalidate` is an immediate Fetch-side action that sets the FTQ state to `Invalid` (preventing further consumption), while `ftq.squash(tid)` is the subsequent BAC-side action that actually clears the FTQ entries. Both are needed — `ftq_invalidate` provides immediate back-pressure, `ftq.squash(tid)` performs the actual cleanup. See Section 2.9 for the full sequence. See FTQ block spec Section 2.5 for full semantics. |

**`popHead()` failure (reason 0: `bpu_history_valid`):** When the FTQ head
entry has `bpu_history_valid = True`, the BPU history for that entry has not
yet been reconciled via `updatePreDecode()`. The pop fails, Fetch calls
`bacResteer()`, and BAC performs a bulk `squash_to(oldest_anchor)` across all
five linked-list SRAMs (see Section 2.9 recovery flow and Frontend Block Spec
Section 3.5.2). This is O(1) for prediction restart — the tail pointer is
updated in one cycle, and the background FSM frees entries over multiple
cycles. No per-entry `bpu->squash()` call is needed since the BPU entries
haven't been moved to hist_buf yet.

**`popHead()` failure (reason 1: `Locked`):** The FTQ is locked (e.g., during
complex instruction handling in `updatePreDecode()`). Fetch stalls until the
lock is released.

> **Cross-reference with top-level spec:** The top-level spec (Section 3.1.2)
> defines `ftq_entries[MaxWidth]` as an array of FTQ entries delivered in
> parallel, representing a wider multi-entry read port. This block spec models
> the gem5-consistent single-entry interface (`readHead()` returns one entry,
> loop bounded by `maxFTPerCycle`). See Section 7.2 for the deviation rationale.

### 3.2 Fetch → Decode: `fetch_to_decode`

*(Replaces gem5 `TimeBuffer<FetchStruct>`)*

**Timing classification: Registered (1-cycle pipeline register).** In gem5,
this interface uses `TimeBuffer<FetchStruct>` with a default 1-cycle delay
(`fetchToDecodeDelay`). Fetch writes instructions into `toDecode` at the end
of `tick()` (step 8); Decode reads them from the TimeBuffer in the next
cycle. The `fetchQueue` FIFO acts as a staging buffer — instructions are
enqueued by `buildInst()` during the fetch loop and drained into the
TimeBuffer at the end of the cycle. A hardware implementation should model
this as a registered pipeline stage: Fetch writes to the register at the
end of cycle N, Decode reads from it at the start of cycle N+1.

| Signal | Width | Description |
|--------|-------|-------------|
| `fd_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `fd_insts[MaxWidth]` | DynInstWidth | Dynamic instruction data (seqNum, PC, staticInst, fault, etc.) |
| `fd_size` | log2(MaxWidth+1) | Number of valid instructions this cycle. **Optional** — derivable from the popcount of `fd_valid[]`. A hardware implementation may omit this signal and derive it from `fd_valid[]`. **Recommendation:** include `fd_size` if the `fd_valid[]` popcount computation is on the critical path of the Decode stage's input processing; otherwise, omit it and let Decode derive the count locally. Retained for interface consistency with the top-level spec (Section 3.1.3) and the Decode block spec (Section 4.1). |
| `fd_fetch_fault` | FaultWidth | **Optional** sideband fault signal. Fault encountered during fetch. Valid when any instruction in `fd_insts` carries a fault. In gem5, faults are carried inside instruction objects; this sideband signal is an optional alternative for hardware implementations that prefer sideband fault communication (see Section 2.13). The embedded-fault approach (via `fd_inst_fault`) is the primary mechanism. |
| `fd_fault_seqnum` | SeqNumWidth | **Optional** sideband fault signal. Sequence number of the faulting instruction. Valid only when `fd_fetch_fault` is asserted. Only used with the sideband fault convention (see Section 2.13). |

> **Note:** In gem5, faults are embedded in the instruction object
> (`instruction->fault`), not in sideband signals. The `FetchStruct`
> declares `fetchFault`/`fetchFaultSN`/`clearFetchFault` fields, but these
> are **dead code** — never written or read by any pipeline stage. See
> Section 2.13 for the full fault communication design decision and the
> "choose one convention" rule.
>
> The `fd_valid[MaxWidth]` per-instruction valid signals are a **HW deviation**
> from gem5's `size`-only approach. The per-valid-bit approach is recommended
> for hardware since it naturally supports non-contiguous valid slots; `fd_size`
> is retained for interface consistency but may be omitted (see signal table).
>
> **Optionality convention:** Signals marked **Optional** in the table above
> (`fd_size`, `fd_fetch_fault`, `fd_fault_seqnum`) follow this convention:
> (1) they may be omitted by a hardware implementation without affecting
> functional correctness; (2) if omitted, the equivalent information must be
> derivable from non-optional signals (`fd_size` from `fd_valid[]` popcount,
> `fd_fetch_fault`/`fd_fault_seqnum` from `fd_inst_fault` in `fd_insts`);
> (3) a hardware implementation must not use both the optional sideband
> signals and their non-optional equivalents simultaneously. This convention
> applies to all `fetch_to_decode` optional signals.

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
| `fd_inst_pred_taken` | 1 | Predicted branch direction (1=taken, 0=not-taken). Set by BAC/BPU prediction. | Fetch |
| `fd_inst_is_branch` | 1 | Whether this instruction is a control flow instruction (branch/jump/call/return). | Fetch |
| `fd_inst_is_call` | 1 | Whether this instruction is a call (function entry). | Fetch |
| `fd_inst_is_return` | 1 | Whether this instruction is a return (function exit). | Fetch |
| `fd_inst_is_uncond` | 1 | Whether this instruction is an unconditional control transfer. | Fetch |
| `fd_inst_branch_type` | BranchTypeWidth (3) | Encoded branch type (NotBranch=0, Conditional=1, Unconditional=2, Call=3, Return=4, Indirect=5). | Fetch |
| `fd_inst_size` | InstSizeWidth (8) | Instruction size in bytes. Optional — derivable from opcode for fixed-width ISAs. | Fetch |
| `fd_inst_fault` | FaultWidth | Fault encountered during fetch/translation (embedded in instruction; `NoFault` for normal instructions). See Section 2.13 for fault communication design. | Fetch |
| `fd_inst_not_an_inst` | 1 | Instruction is a fault-carrying NOP, not a real instruction (`instruction->notAnInst`) | Fetch |
| `fd_inst_cur_macroop` | MacroopIdWidth | Parent macro-op identifier (null/0 if not a micro-op) | Fetch |
| `fd_inst_is_delayed_commit` | 1 | Instruction has delayed commit semantics (gates interrupt handling) | Fetch |
| `fd_inst_is_last_microop` | 1 | Instruction is the last micro-op of a macro-op sequence | Fetch |
| `fd_inst_micro_pc` | MicroPCWidth | Micro-op PC within a macro-op sequence | Fetch |
| `fd_inst_pred_targ` | AddrWidth | Predicted target address (set on fault-carrying NOPs to the faulting PC) | Fetch |
| `fd_inst_bb_idx` | BasicBlockIdxWidth (8) | Basic block checkpoint index from the FTQ entry. Carried through the pipeline (FTQ → DynInst → ROB) to enable O(1) squash and commit operations via `StorageManager.squash_to(tid, bb_idx)` and direct `hist_buf[bb_idx]` access. Replaces gem5's `PredictorHistory*` raw pointer. Set from the FTQ head entry's `bb_idx` field when the instruction belongs to a fetch target with BPU history. Zero if no BPU history is attached. See Frontend Block Spec Section 3.1 for the `bb_idx` lifecycle. | Fetch |
| `fd_inst_fetch_tick` | TickWidth | Cycle timestamp when instruction was fetched. **Statistics-only** — used for profiling/latency tracking in gem5 (`instruction->fetchTick = curTick()` at [fetch.cc:1282](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1282)); no downstream pipeline stage reads this field for functional operation. A hardware implementation may omit this field unless performance monitoring is required. | Fetch |

> **Recommended DynInst field widths for hardware:** Several field width types
> in the table above are abstract (e.g., `OpcodeWidth`, `FaultWidth`). The
> following concrete bit-width recommendations are provided for hardware
> implementation; final widths should be validated against the target ISA:
>
> | Width Type | Recommended Bits | Rationale |
> |-----------|-----------------|-----------|
> | `SeqNumWidth` | ≥ 48 | Monotonically increasing counter; 48 bits avoids wrap for billions of instructions (Section 2.6) |
> | `OpcodeWidth` | 16–32 | Encodes `StaticInstPtr` — can be an index into a decoded-instruction table or a compressed opcode |
> | `FaultWidth` | 8–16 | Fault type enumeration; typically < 256 distinct fault codes |
> | `MacroopIdWidth` | 16–32 | Pointer/index to parent macro-op; can be a table index |
> | `MicroPCWidth` | 8 | Micro-op PC within macro-op; x86 micro-op ROM typically ≤ 256 entries |
> | `TickWidth` | 48–64 | Cycle counter for `fetchTick`; can be omitted if no performance monitoring |
> | `RegIdWidth` | 12–16 | Architectural register index (≤ 256 regs for most ISAs) |
> | `BasicBlockIdxWidth` | 8 | Universal checkpoint index across all 5 StorageManager SRAMs; supports up to 256 entries per structure |

> **Cross-reference with Decode spec:** The `dr_insts` field set on the
> `decode_to_rename` interface (Decode Block Spec, Section 4.2) mirrors
> `fd_insts` with two exceptions: (1) `decodeTick` is omitted in hardware
> (software-only profiling field); (2) `setCanIssue()` for zero-source
> instructions is implicitly captured by Rename's source-ready flags. No new
> DynInst fields are added by Decode. Every field present in `fd_insts` is
> forwarded unchanged on `dr_insts` except these two. A hardware
> implementation should ensure that the `fd_insts` field widths are
> consistent with the `dr_insts` field widths defined in the Decode block
> spec to avoid interface mismatches at the Fetch→Decode boundary.

> **Cross-reference with top-level spec:** The top-level spec's `fd_insts`
> table (Section 3.4.1) now includes the union of fields from both specs.
> This block spec is the authoritative source for the complete `fd_insts`
> field set. The top-level spec previously listed only 10 of the fields
> defined here; it has been updated to include all fields from this table
> plus the branch-type fields (`fd_inst_pred_taken`, `fd_inst_is_branch`,
> `fd_inst_is_call`, `fd_inst_is_return`, `fd_inst_is_uncond`,
> `fd_inst_branch_type`, `fd_inst_size`) and the micro-op/fault fields
> (`fd_inst_not_an_inst`, `fd_inst_cur_macroop`, `fd_inst_is_delayed_commit`,
> `fd_inst_is_last_microop`, `fd_inst_micro_pc`, `fd_inst_pred_targ`)
> and the new-scheme field (`fd_inst_bb_idx`).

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
| `itlb_resp_ready` | 1 | Fetch is ready to accept the translation response. In gem5, Fetch always accepts ITLB responses (stale ones are discarded by the three-way check in `finishTranslation()`). A hardware implementation may deassert `itlb_resp_ready` for clock gating or when the Fetch stage is in a state that cannot process the response (e.g., during a squash). If deasserted, the ITLB must hold the response until `itlb_resp_ready` is reasserted. |

> In gem5, translation is asynchronous via `BaseMMU::Translation` callback.
> The `FetchTranslation` callback calls `finishTranslation(fault, req)` and
> self-deletes. A hardware model should enforce that the ITLB response arrives
> within a bounded number of cycles (typically 1 for a TLB hit, 10+ for a
> page table walk).

> **Cross-reference with top-level spec:** The top-level spec's Fetch ↔ ITLB
> interface (Section 3.3.16) now includes the `itlb_resp_ready` signal,
> added from this block spec as an optional signal for clock gating — a hardware
> implementation may omit it without affecting functional correctness (gem5
> always accepts ITLB responses, discarding stale ones via the three-way check).

### 3.5 Fetch ↔ I-Cache

#### Fetch → I-Cache (request)

| Signal | Width | Description |
|--------|-------|-------------|
| `icache_req_valid` | 1 | Cache request valid |
| `icache_req_ready` | 1 | Cache is ready to accept a request (I-cache has free MSHRs/ports). When deasserted, Fetch must hold the request and wait for `icache_req_ready` to be asserted. Maps to `sendTimingReq()` returning true (ready) or false (NACK). |
| `icache_req_paddr` | AddrWidth | Physical address (post-ITLB translation) |
| `icache_req_tid` | ThreadIdWidth | Thread ID |

#### I-Cache → Fetch (response)

| Signal | Width | Description |
|--------|-------|-------------|
| `icache_resp_valid` | 1 | Cache line data valid |
| `icache_resp_ready` | 1 | Fetch is ready to accept response data. Fetch deasserts this only when in a state that cannot accept data (e.g., squashed). Maps to `processCacheCompletion()` consuming the packet. |
| `icache_resp_data` | CacheLineWidth | Cache line data |
| `icache_resp_retry` | 1 | Cache NACK — retry request later (cache out of MSHRs/ports). Maps to `recvReqRetry()` callback. When asserted, Fetch saves the request in `retryPkt` and enters `IcacheWaitRetry`. |

> **Valid/Ready Handshake Protocol:**
>
> | Phase | `icache_req_valid` | `icache_req_ready` | Action |
> |-------|-------------------|-------------------|--------|
> | Request | 1 | 1 | Request accepted. Fetch transitions to `IcacheWaitResponse`. |
> | Request | 1 | 0 | Request NACK'd (MSHR full). Fetch saves `retryPkt`, sets `cacheBlocked`, transitions to `IcacheWaitRetry`. (For full `cacheBlocked` semantics, see Section 2.2.) |
> | Request | 0 | X | No request this cycle. |
>
> | Phase | `icache_resp_valid` | `icache_resp_ready` | Action |
> |-------|---------------------|---------------------|--------|
> | Response | 1 | 1 | Data accepted. `processCacheCompletion()` copies data to `fetchBuffer[tid]`. |
> | Response | 1 | 0 | Fetch cannot accept (squashed). Response is silently discarded (stat: `icacheSquashes`). |
> | Response | 0 | X | No response this cycle. |
>
> In gem5, the I-cache is accessed via a `RequestPort` (`IcachePort`) with
> `sendTimingReq()`, `recvTimingResp()`, and `recvReqRetry()` methods. The
> retry mechanism is used when the cache NACKs a request (out of MSHRs).
> A hardware implementation should model the NACK as `icache_resp_retry`
> and the Fetch stage must hold the request until a retry is granted.
> The `fetchBuffer[tid]` is per-thread; each thread has its own independent
> buffer of `fetchBufferSize` bytes.

> **Retry timing:** When the I-cache asserts `icache_resp_retry`, Fetch
> re-sends the saved `retryPkt` **in the same cycle** that the retry signal
> arrives. In gem5, `recvReqRetry()` calls `sendTimingReq()` immediately
> ([fetch.cc:530-540](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L530-L540)).
> If the re-send succeeds, `cacheBlocked` is cleared and the thread
> transitions to `IcacheWaitResponse`. If the re-send fails again (another
> NACK), `retryPkt` is updated and `cacheBlocked` remains set. A hardware
> implementation should use a same-cycle retry path: the retry signal
> arrives, the request is re-driven on the same cycle, and the I-cache
> accepts or NACKs in the same cycle.

> **Cross-reference with top-level spec:** The top-level spec's Fetch ↔ I-Cache
> interface (Section 3.3.17) now includes `icache_req_ready` in the
> request table and `icache_resp_ready` in the response table, added from this
> block spec to model the valid/ready handshake protocol. The valid/ready
> handshake protocol documented in this section (Section 3.5) is the
> authoritative protocol specification.

### 3.6 Backward Bus Signals Consumed by Fetch

Fetch reads the following signals from the backward time buffer. Signal
origins are annotated: *F = Fetch, C = Commit, D = Decode, I = IEW.

| Signal | Width | Source | Description |
|--------|-------|--------|-------------|
| `bc_commit_pc[MaxThreads]` | PCStateWidth | Commit (*C) | Corrected next PC after mispredict/squash |
| `bc_squash_inst[MaxThreads]` | SquashInfoWidth | Commit (*C) | Instruction associated with the squash. Set for **all** IEW-originated squashes (both branch mispredicts and memory violations), to `squashAfterInst` for squashAfter squashes, and to `NULL` for trap/TC squashes. Squashing instruction is **included** in the squash (`includeSquashInst = true`). For branch mispredicts, both `bc_mispredict_inst` and `bc_squash_inst` are non-NULL; prefer `bc_mispredict_inst` for branch-specific handling. |
| `bc_mispredict_inst[MaxThreads]` | BranchInfoWidth | Commit (*C) | Branch instruction that mispredicted. Mispredicting branch is **excluded** from squash (`includeSquashInst = false`) |
| `bc_done_seqnum[MaxThreads]` | SeqNumWidth | Commit (*C) | Latest retired/squashed seqNum. Used for CPU-level instruction removal (`removeInstsNotInROB`); orthogonal to `bb_idx`-based BPU squash/commit operations. |
| `bc_branch_taken[MaxThreads]` | MaxThreads | Commit (*C) | Branch actually taken (valid with branch mispredict squash) |
| `bc_interrupt_pending[MaxThreads]` | MaxThreads | Commit (*C) | Interrupt pending signal (**FullSystem only** — only read when `FullSystem` is true; in non-FullSystem (syscall emulation) mode, this signal is ignored and can be tied to 0). **C++ limitation:** gem5 hardcodes `commitInfo[0]` at [fetch.cc:841](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L841), reading only thread 0's interrupt status. The per-thread array `[MaxThreads]` in this spec is a **deliberate SMT improvement** — a hardware implementation should read `bc_interrupt_pending[tid]` for each thread independently, matching the per-thread semantics of all other Commit→Fetch signals. **Per-thread `delayedCommit` interaction:** The per-thread `bc_interrupt_pending[tid]` signal must be gated by the per-thread `delayedCommit[tid]` flag — when `delayedCommit[tid]` is true, the interrupt for that thread must be suppressed (see Section 2.5, step 7). This ensures that interrupts are not taken in the middle of a micro-op sequence. |
| `bc_clear_interrupt[MaxThreads]` | MaxThreads | Commit (*C) | Clear pending interrupt (**FullSystem only**). **C++ limitation:** same thread-0 hardcoding as `bc_interrupt_pending` at [fetch.cc:845](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L845). The per-thread array is a deliberate SMT improvement. |
| `bc_trap_pending[MaxThreads]` | MaxThreads | Commit (*C) | Trap is pending; sets `fetchStatus[tid] = TrapPending` |
| `bc_decode_squash_to_fetch[MaxThreads]` | MaxThreads | Decode (*D) | Decode-detected squash (redirects Fetch) |
| `bc_decode_squash_inst_to_fetch[MaxThreads]` | DynInstWidth | Decode (*D) | Decode squash-causing instruction |
| `bc_decode_done_seqnum_to_fetch[MaxThreads]` | SeqNumWidth | Decode (*D) | SeqNum of decode-squashed instruction. **Shared consumer:** Fetch reads this in `squashFromDecode()` at [fetch.cc:959](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L959) to call `cpu->removeInstsUntil()`. BAC also reads this at [bac.cc:349](file:///home/cp/gem5/src/cpu/o3/bac.cc#L349) and [bac.cc:355](file:///home/cp/gem5/src/cpu/o3/bac.cc#L355) for BPU squash/recovery. This signal is consumed by **both** Fetch and BAC — it is a pass-through on the backward bus that both stages read. **Orthogonality note:** For Fetch, this signal drives CPU-level instruction removal (`removeInstsUntil`), which is orthogonal to the `bb_idx`-based BPU squash mechanism. BPU operations use `bb_idx`, not `seqnum`. |
| `bc_decode_next_pc[MaxThreads]` | PCStateWidth | Decode (*D) | Corrected PC from decode mispredict |
| `bc_decode_block_to_fetch[MaxThreads]` | MaxThreads | Decode (*D) | Decode signals Fetch to stop draining fetchQueue |
| `bc_decode_unblock_to_fetch[MaxThreads]` | MaxThreads | Decode (*D) | Decode signals Fetch to resume draining fetchQueue |

> **No Rename→Fetch stall:** Unlike Decode, Rename does **not** send stall
> signals to Fetch. The C++ code confirms that `checkSignalsAndUpdate()` only
> processes `decodeBlock`/`decodeUnblock` from Decode and squash/trap signals
> from Commit — there are no Rename→Fetch back-pressure signals
> ([fetch.cc:922-962](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L922-L962)).
> The `fromRename` wire exists in the C++ code ([fetch.hh:405](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L405))
> but Fetch never reads any signals from it — it is **dead code** that should
> be omitted in hardware. Rename back-pressure is handled indirectly: when
> Rename stalls, Decode stalls, which eventually propagates `decodeBlock` to
> Fetch via the backward bus. This indirect path is the intended mechanism —
> a hardware implementation should not add a direct Rename→Fetch stall signal.
> Set `renameToFetchDelay = 0` and omit the `fromRename` wire entirely
> (see Section 7.1, Section 7.2).

> **IEW→Fetch signals (SMT policy only):** The `bc_iew_block`/`bc_iew_unblock`
> signals are **not consumed by Fetch** for stall control. Fetch only reads
> IEW-originated signals for SMT fetch policy arbitration: `iewInfo[tid].iqCount`
> (for `IQCount` policy) and `iewInfo[tid].ldstqCount` (for `LSQCount` policy),
> as documented in the IEW→Fetch timing group (Section 4.5). The top-level spec
> (Section 3.2.1) recommends routing `bc_iew_block`/`bc_iew_unblock` as dedicated
> IEW→Rename wires rather than through the shared backward bus — these signals
> control Rename's stall logic, not Fetch's. Fetch's `checkSignalsAndUpdate()`
> does not read any IEW stall signals.

> **BAC-consumed pass-through signals on the backward bus:** The following
> Decode→backward-bus signals are **not consumed by Fetch** — they are
> consumed exclusively by BAC for BPU recovery and are listed here for
> backward bus documentation completeness. They travel on the same backward
> time buffer as the Fetch-consumed signals but Fetch's `checkSignalsAndUpdate()`
> does not read them:
>
> | Signal | Width | Source | Description |
> |--------|-------|--------|-------------|
> | `bc_decode_branch_mispredict_to_fetch[MaxThreads]` | MaxThreads | Decode (*D) | Decode-detected branch mispredict flag. Consumed by BAC at [bac.cc:347](file:///home/cp/gem5/src/cpu/o3/bac.cc#L347) to determine whether to call `bpu->squash()` with branch direction info. Not read by Fetch. |
> | `bc_decode_branch_taken_to_fetch[MaxThreads]` | MaxThreads | Decode (*D) | Decode-detected branch taken flag. Consumed by BAC at [bac.cc:351](file:///home/cp/gem5/src/cpu/o3/bac.cc#L351) as the `branchTaken` argument to `bpu->squash()`. Not read by Fetch. |

### 3.7 Fetch → BAC: `fetch_to_bac` Backward Bus Signals

Fetch writes the following signals to the backward time buffer for BAC
consumption. These are produced by `bacResteer()` (Section 2.9) and traverse
the TimeBuffer with a 1-cycle pipeline register delay (`fetchToBacDelay = 1`).

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `bc_fetch_squash[MaxThreads]` | MaxThreads | Fetch → BAC | Registered (1 cycle) | Squash signal to BAC. Asserted by `bacResteer()` at [fetch.cc:766](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L766). Maps to `toBAC->fetchInfo[tid].squash`. BAC reads from wire `-fetchToBacDelay` at [bac.cc:120](file:///home/cp/gem5/src/cpu/o3/bac.cc#L120). |
| `bc_fetch_next_pc[MaxThreads]` | PCStateWidth | Fetch → BAC | Registered (1 cycle) | Corrected next PC for BAC redirect. Written by `bacResteer()` at [fetch.cc:767](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L767). Maps to `toBAC->fetchInfo[tid].nextPC`. Valid only when `bc_fetch_squash[tid]` is asserted. |

> **Cross-reference:** These signals are also documented in the timing
> classification table (Section 4.5, "Fetch → BAC" group). The BAC block
> spec (Section 3.2) is authoritative for how BAC consumes these signals.
> The `FetchComm` struct in [comm.hh:115-121](file:///home/cp/gem5/src/cpu/o3/comm.hh#L115-L121) also
> declares a `block` field, but this is dead code (Section 7.1).

**Signal mapping to top-level spec `bac_resteer` interface:**

The top-level spec (Section 3.3.22a) defines a dedicated point-to-point
`bac_resteer` signal bundle as the hardware replacement for the backward
TimeBuffer signals. The mapping between the two naming conventions is:

| Block Spec Signal (backward bus) | Top-Level Spec Signal (dedicated bundle) | Description |
|----------------------------------|------------------------------------------|-------------|
| `bc_fetch_squash[tid]` | `bac_resteer_req_valid` | Resteer request valid |
| `bc_fetch_next_pc[tid]` | `bac_resteer_req_pc` | New PC to redirect to |
| (implicit from `bacResteer()` tid) | `bac_resteer_req_tid` | Thread being resteered |
| (implicit: `ftq->invalidate(tid)` always called) | `bac_resteer_req_invalidate_ftq` | Also invalidate the FTQ |
| (not present in backward bus model) | `bac_resteer_ack` | BAC acknowledgment |

The top-level spec's dedicated bundle adds an explicit `bac_resteer_req_tid`
signal (instead of indexing by `[MaxThreads]`), an explicit
`bac_resteer_req_invalidate_ftq` control (instead of always invalidating),
and a `bac_resteer_ack` response (not present in the backward bus model).
A hardware implementation should use the dedicated bundle per the top-level
spec recommendation, as it provides a cleaner handshake protocol with explicit
acknowledgment and avoids contention on the shared backward control bus.

> **`bac_resteer_ack` protocol:** When using the dedicated bundle, the
> `bac_resteer_ack` signal requires Fetch to wait for BAC's acknowledgment
> before issuing a new resteer. This means Fetch must track an outstanding
> resteer via a `resteering[tid]` flag: set when `bac_resteer_req_valid` is
> asserted, cleared when `bac_resteer_ack` is received. While
> `resteering[tid]` is set, Fetch must not issue a new resteer for the same
> thread. In the backward bus model (no ack), resteers are fire-and-forget
> with a 1-cycle pipeline register delay — Fetch can issue a new resteer in
> any cycle. The ack protocol adds one cycle of resteer-to-resteer latency
> but prevents BAC from receiving conflicting resteers in consecutive cycles.
> A hardware implementation using the dedicated bundle **must** implement the
> ack protocol; one using the backward bus model does not need it.
>
> **Note:** The `resteering[tid]` flag is a hardware-specific addition not
> present in the gem5 C++ code. In gem5, `bacResteer()` writes to the
> backward TimeBuffer without tracking outstanding resteers — the 1-cycle
> pipeline delay provides implicit serialization. The `resteering[tid]`
> flag is only needed when using the dedicated bundle with the ack protocol.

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
   to `Running` (or `FtqWait` if FTQ is empty).
7. **FtqWait → Running** — if FTQ becomes non-empty.

### 3.8 BPU Interaction During `updatePreDecode()` (BAC → BPU)

> **Note:** These signals are produced by **BAC** (not Fetch) and consumed by
> the BPU. They are listed here because they are triggered indirectly by
> Fetch via `bac->updatePC()` during the instruction extraction loop. The
> BAC block spec (Section 3.4) is authoritative for these signals.

In the hardware model, the gem5 `branchPlaceholder()` interface is **eliminated**
(see Frontend Block Spec Section 6.6). When `updatePreDecode()` discovers a
BTB-miss branch during pre-decode reconciliation, it calls `predict()` directly
instead of allocating a lightweight placeholder. The `predict()` call:

1. Performs a full BTB lookup (returns miss — the BTB was already checked)
2. Allocates a cPred checkpoint at a new `bb_idx`
3. Skips RAS/iPred (not a call/return/indirect)
4. Returns not-taken
5. Inserts the new `bb_idx` into the hist_buf linked list via
   `insert_after(pred_idx)` to maintain program order
6. Clears the FTQ entry's `bb_idx` (sets to 0) and sets
   `bpu_history_valid = False` (matching Case 1's post-reconciliation
   state; see Frontend Block Spec Section 3.3, Case 4)

This eliminates one interface and one code path. The cost is identical to the
placeholder approach since the BTB miss is fast and RAS/iPred are skipped.
See the Frontend Block Spec Sections 3.3 (Case 4) and 7.4 for details.

**Eliminated interfaces in the new scheme** (see Frontend Block Spec Section 6.6):

| Eliminated Interface | gem5 Equivalent | Replacement in New Scheme | Rationale |
|---------------------|-----------------|--------------------------|-----------|
| `placeholder_req` | `bpu->branchPlaceholder()` | `predict()` called directly by `updatePreDecode()` | BTB-miss branches no longer need a lightweight placeholder; `predict()` allocates a `bb_idx` in hist_buf directly (Case 4). Eliminates a separate interface and code path. |
| `insert_req` | `bpu->insert()` (called from `BAC::generateFetchTargets()`) | Implicit via `predict()` → `alloc(tid)` + `insert_after(tid, new_idx, pred_idx)` | The `predict()` call allocates a `bb_idx` and inserts it into the hist_buf linked list in program order. No separate insert request is needed. |
| Standalone `btb_lookup_req` | `btb->lookup()` (separate from full prediction) | Merged into `predict()` | BTB lookup is performed as part of `predict()`, not as a standalone request. This simplifies the BPU interface to a single `predict_req` that handles all sub-predictor lookups uniformly. |

> In gem5, `bac->updatePC()` is called per instruction during the fetch loop.
> For branch instructions, BAC checks the BTB. If the BTB has no entry for
> the branch (BTB miss), BAC creates a dummy `PredictorHistory` (the gem5 C++
> equivalent of a `hist_buf` entry in the hardware model) and calls
> `bpu->branchPlaceholder()` to allocate a placeholder in the BPU's
> speculative history, assuming the branch is not-taken. If the branch turns
> out to be taken, the normal squash mechanism will correct the history.
> For non-branch instructions, `bac->updatePC()` simply advances the PC
> via `staticInst->advancePC()` without interacting with the BPU.
> In the hardware model, the `PredictorHistory` / `branchPlaceholder()`
> pattern is eliminated — `predict()` is called directly, allocating a
> `bb_idx` in the `hist_buf` linked-list StorageManager. The `predict_req`
> interface handles all BPU interactions uniformly. See Frontend Block Spec
> Section 6.6 for the eliminated interfaces and Section 7.4 for the
> rationale.

### 3.9 Internal Interface: Fetch → BAC (`bac->updatePC()`)

This is a **same-cycle combinational call** within the Fetch stage boundary —
not a registered inter-stage signal bundle. It is called per instruction
during the extraction loop at [fetch.cc:1291](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1291).

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `updatepc_inst` | OpcodeWidth | Fetch → BAC | Combinational (same-cycle) | Current instruction's static opcode and PC state |
| `updatepc_pred_taken` | 1 | BAC → Fetch | Combinational (same-cycle) | Branch prediction result: instruction is predicted taken |
| `updatepc_next_pc` | PCStateWidth | BAC → Fetch | Combinational (same-cycle) | Predicted next PC (valid when `updatepc_pred_taken` is asserted) |

> **HW Design Note:** In gem5, `bac->updatePC()` is a C++ method call that
> encapsulates BPU lookup and PC advancement. In hardware, this maps to a
> combinational datapath within the Fetch stage: the instruction's opcode and
> PC are presented to BAC's prediction logic, which returns a taken/not-taken
> prediction and the predicted target PC in the same cycle. This is the F5
> stage in the pipeline decomposition (Section 2.21). The combinational path
> includes BPU tag match and way selection — for high-frequency designs, this
> may need to be pipelined into a separate cycle, which would add 1 cycle of
> latency to the `predictedBranch` detection and increase the branch
> misprediction penalty by 1 cycle.
>
> **`updatePC()` → `updatePreDecode()` flow:** For branch instructions,
> `updatePC()` calls `updatePreDecode()` which performs pre-decode
> reconciliation (see Frontend Block Spec Section 3.3 and BAC Block Spec
> Section 2.5). In the hardware model:
> - **Case 1 (normal match):** The FTQ entry's `bb_idx` already has a
>   hist_buf entry allocated during `predict()`.
>   `updatePreDecode()` clears `bb_idx` (sets to 0) and sets
>   `bpu_history_valid = False`. The popHead() succeeds.
> - **Case 2 (type mismatch):** The branch type from pre-decode disagrees
>   with the BTB-predicted type stored in the hist_buf entry. `updatePreDecode()`
>   calls `squashBpuHistories(tid)` to revert all speculative BPU histories,
>   then locks the FTQ via `ftq->lock(tid)` to prevent further consumption.
>   A fresh `predict()` call allocates a new `bb_idx` for the corrected
>   branch type, and `insert_after(pred_idx)` inserts it into the hist_buf
>   linked list in program order. The FTQ remains locked until `bacResteer()`
>   resets the BAC stage via `clearStates()`.
> - **Case 3 (multi-branch microcoded):** A microcoded instruction has
>   multiple branch micro-ops, but only the last micro-op's branch was
>   predicted. `updatePreDecode()` calls `squashBpuHistories(tid)` and locks
>   the FTQ via `ftq->lock(tid)`, then calls `predict()` for the
>   non-last micro-op branch that has no history entry. The prediction's
>   taken result sets an internal `target_set` flag, and the FTQ remains
>   locked until the complex instruction completes and `bacResteer()` is
>   called.
> - **Case 4 (BTB-miss branch):** `updatePreDecode()` calls `predict()`
>   directly (instead of gem5's `branchPlaceholder()`). The `predict()` call
>   allocates a new `bb_idx` in the hist_buf linked list and inserts it in
>   program order via `insert_after()`. After the predict, the FTQ entry's
>   `bb_idx` is set to 0 and `bpu_history_valid` is set to False (matching
>   Case 1's post-reconciliation state). See Section 3.8 and the Frontend
>   Block Spec Section 3.3 for the full reconciliation flow.
>
> **Critical path budget:** The `bac->updatePC()` combinational path includes:
> (1) instruction classification (branch/non-branch), (2) BTB tag match and
> way selection, (3) target PC generation. For a typical high-frequency design
> (e.g., 1 GHz, 1 ns cycle time), this path should be budgeted at no more
> than 300–400 ps to leave margin for the decode and `buildInst()` logic in
> the same cycle. If the BTB has more than 4 ways or uses a large tag array,
> consider pipelining `bac->updatePC()` into a separate cycle (adding 1 cycle
> to the branch misprediction penalty). A 2-way set-associative BTB with
> ≤ 256 entries typically fits within this budget.
>
> **Impact of pipelining `updatePC()` on the fetch loop:** If `updatePC()` is
> pipelined to 2 cycles, the `predictedBranch` detection is delayed by 1 cycle.
> This means up to `fetchWidth` additional instructions may be fetched on a
> mispredicted path before the redirect takes effect, increasing the branch
> misprediction penalty by 1 cycle. The `maxTakenPredPerCycle` parameter would
> need to be adjusted to account for the pipeline depth. In the C++ code,
> `predictedBranch |= bac->updatePC(instruction, *next_pc, curFT)` at
> [fetch.cc:1291](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1291) is evaluated
> within the same iteration — pipelining this call requires buffering the
> prediction result and applying it one cycle later, which modifies the fetch
> loop control flow. A hardware implementation choosing this approach should
> add a prediction-valid pipeline register between the `updatePC()` call and
> the `predictedBranch` evaluation.

---

## 4. Timing

### 4.1 I-Cache Hit/Miss Latency

### 4.1a Fetch Stage Pipeline Diagram

The Fetch stage's per-cycle operation can be decomposed into the following
sub-operations with their timing relationships:

```
Cycle N (tick):
  ┌─────────────────────────────────────────────────────────────────┐
  │ Phase 1: Signal Processing (checkSignalsAndUpdate)             │
  │   - Read backward bus signals (squash, trap, block/unblock)    │
  │   - Update fetchStatus[tid] based on signals                   │
  │   - Process drain stall (same-cycle from Commit)               │
  ├─────────────────────────────────────────────────────────────────┤
  │ Phase 2: Fetch Execution (fetch)                               │
  │   - IcacheAccessComplete → Running transition                  │
  │   - FTQ head read / range check                                    │
  │   - I-cache access guard check                                 │
  │   - Inner instruction extraction loop:                         │
  │     • Decoder byte feeding (from fetchBuffer)                  │
  │     • Decode / micro-op extraction / ROM fetch                 │
  │     • buildInst() → fetchQueue enqueue                         │
  │     • bac->updatePC() (combinational, within Fetch boundary)   │
  │     • FTQ popHead() on target exhaustion                       │
  ├─────────────────────────────────────────────────────────────────┤
  │ Phase 3: Pipeline Prefetch (pipelineIcacheAccesses)            │
  │   - Issue next I-cache request if fetch buffer boundary crossed│
  ├─────────────────────────────────────────────────────────────────┤
  │ Phase 4: Output Drain                                          │
  │   - Drain fetchQueue → toDecode TimeBuffer (up to decodeWidth) │
  │   - Round-robin across active, non-stalled threads             │
  └─────────────────────────────────────────────────────────────────┘

I-Cache Access Pipeline (multi-cycle):
  Cycle N:   ITLB translate (1 cycle hit, variable miss)
  Cycle N+K: I-cache request sent (post-translation)
  Cycle N+K+L: processCacheCompletion() → fetchBuffer populated
  Cycle N+K+L+1: IcacheAccessComplete → Running → instruction extraction
```

| Event | Latency | Notes |
|-------|---------|-------|
| I-cache hit | 1–3 cycles | Depends on cache configuration (L1I hit latency). Fetch transitions: `Running` → `IcacheWaitResponse` → `IcacheAccessComplete` → `Running`. |
| I-cache miss (MSHR available) | Variable | Fetch transitions to `IcacheWaitResponse` and stalls until `processCacheCompletion()` is called. Typical: 10–40 cycles depending on L2/L3 latency. |
| I-cache NACK (MSHR full) | 0 cycles (same cycle NACK) | `sendTimingReq()` returns false. Thread enters `IcacheWaitRetry`, `cacheBlocked` set. Retry occurs when `recvReqRetry()` fires. |
| I-cache miss (pipelined prefetch) | Same as above | Prefetched on the cycle the current buffer is exhausted; hidden if the next buffer access hits. |

> **Concrete I-cache hit latency example (L1I hit latency = 2 cycles):**
> - Cycle N: Fetch issues I-cache request (PC sent to I-cache/ITLB)
> - Cycle N+1: ITLB hit (1 cycle) + I-cache tag check
> - Cycle N+2: I-cache data array read → `processCacheCompletion()` fires → `fetchBuffer` populated
> - Cycle N+3: `IcacheAccessComplete` → Fetch transitions to `Running` → instruction extraction begins
>
> Total: **3 cycles** from request to first instruction extraction (N → N+3).
> With L1I hit latency = 1 cycle, total is 2 cycles; with L1I hit latency = 3, total is 4 cycles.
> The +1 cycle between buffer population and extraction is due to the state machine transition
> (`IcacheWaitResponse` → `Running`), which occurs one cycle after `processCacheCompletion()`.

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
| Pipeline register delay | 1 cycle (`fetchToDecodeDelay`) | Fetch writes to TimeBuffer at end of cycle N; Decode reads at start of cycle N+1. This is a **registered** pipeline stage — the `fetchQueue` FIFO decouples fetch timing from decode timing, but the TimeBuffer crossing adds 1 cycle of latency. |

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

### 4.5 Backward Bus Signal Timing Classification

Fetch consumes backward bus signals from multiple sources with different
delivery delays. The table below classifies each signal by its source stage
and the pipeline register delay from the source to Fetch's read point.

**Forward Pipeline Register (Fetch → Decode):**

| Interface | Delay Parameter | Default | Classification | Notes |
|-----------|----------------|---------|----------------|-------|
| `fetch_to_decode` | `fetchToDecodeDelay` | 1 cycle | **Registered** | Fetch writes to `toDecode` TimeBuffer at end of `tick()`; Decode reads next cycle. The `fetchQueue` FIFO decouples fetch timing from decode timing, but the TimeBuffer crossing adds 1 cycle of latency. |

**Commit → Fetch** (consumed in `checkSignalsAndUpdate()`, [fetch.cc:932-962](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L932-L962)):

| Signal | Delay Parameter | Default | Notes |
|--------|----------------|---------|-------|
| `bc_commit_pc` | `commitToFetchDelay` | 1 cycle | Squash + new PC. Commit writes to wire 0, Fetch reads from wire `-commitToFetchDelay`. |
| `bc_squash_inst` | `commitToFetchDelay` | 1 cycle | Non-mispredict squash instruction. |
| `bc_mispredict_inst` | `commitToFetchDelay` | 1 cycle | Mispredicting branch instruction. |
| `bc_done_seqnum` | `commitToFetchDelay` | 1 cycle | Latest retired/squashed seqNum. Used for CPU-level instruction removal; orthogonal to `bb_idx`-based BPU operations. |
| `bc_branch_taken` | `commitToFetchDelay` | 1 cycle | Branch actually taken. |
| `bc_interrupt_pending` | `commitToFetchDelay` | 1 cycle | FullSystem only. **C++ limitation:** gem5 hardcodes `commitInfo[0]`; per-thread is a deliberate SMT improvement (see Section 3.6). |
| `bc_clear_interrupt` | `commitToFetchDelay` | 1 cycle | FullSystem only. **C++ limitation:** same thread-0 hardcoding as `bc_interrupt_pending` (see Section 3.6). |
| `bc_trap_pending` | `commitToFetchDelay` | 1 cycle | Trap pending flag. |

**Decode → Fetch** (consumed in `checkSignalsAndUpdate()`, [fetch.cc:922-962](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L922-L962)):

| Signal | Delay Parameter | Default | Notes |
|--------|----------------|---------|-------|
| `bc_decode_block_to_fetch` | `decodeToFetchDelay` | 1 cycle | Decode backpressure (stops fetchQueue drain). |
| `bc_decode_unblock_to_fetch` | `decodeToFetchDelay` | 1 cycle | Decode unblocks fetchQueue drain. |
| `bc_decode_squash_to_fetch` | `decodeToFetchDelay` | 1 cycle | Decode-detected squash. |
| `bc_decode_squash_inst_to_fetch` | `decodeToFetchDelay` | 1 cycle | Decode squash-causing instruction. |
| `bc_decode_done_seqnum_to_fetch` | `decodeToFetchDelay` | 1 cycle | SeqNum of decode-squashed instruction. **Shared consumer:** also consumed by BAC for BPU squash/recovery (see "Decode → BAC" below). Used by Fetch for CPU-level instruction removal (`removeInstsUntil`); orthogonal to `bb_idx`-based BPU operations. |
| `bc_decode_next_pc` | `decodeToFetchDelay` | 1 cycle | Corrected PC from decode mispredict. |

**Decode → BAC** (consumed by BAC at [bac.cc:347-357](file:///home/cp/gem5/src/cpu/o3/bac.cc#L347-L357); pass-through on the backward bus, not consumed by Fetch):

| Signal | Delay Parameter | Default | Notes |
|--------|----------------|---------|-------|
| `bc_decode_branch_mispredict_to_fetch` | `decodeToFetchDelay` | 1 cycle | Decode-detected branch mispredict. Consumed by BAC to determine BPU squash type. Not read by Fetch. |
| `bc_decode_branch_taken_to_fetch` | `decodeToFetchDelay` | 1 cycle | Decode-detected branch taken direction. Consumed by BAC as `branchTaken` arg to `bpu->squash()`. Not read by Fetch. |
| `bc_decode_done_seqnum_to_fetch` | `decodeToFetchDelay` | 1 cycle | SeqNum for BPU squash. **Shared with Fetch** — also consumed by Fetch in `squashFromDecode()` for CPU-level instruction removal (see "Decode → Fetch" above). BPU operations use `bb_idx`, not `seqnum`; this signal is consumed by BAC for legacy compatibility but the primary BPU squash index is `bb_idx`. |

**Fetch → BAC** (originated by Fetch, consumed by BAC):

| Signal | Delay Parameter | Default | Notes |
|--------|----------------|---------|-------|
| `bc_fetch_squash` | `fetchToBacDelay` | 1 cycle | Fetch writes to wire 0, BAC reads from wire `-fetchToBacDelay` at [bac.cc:120](file:///home/cp/gem5/src/cpu/o3/bac.cc#L120). |
| `bc_fetch_next_pc` | `fetchToBacDelay` | 1 cycle | New PC for BAC redirect. |

**Commit → Fetch (same-cycle, no TimeBuffer):**

| Signal | Delay | Notes |
|--------|-------|-------|
| `drainStall(tid)` | 0 cycles | Direct method call from Commit at [fetch.cc:461-467](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L461-L467). Sets `stalls[tid].drain` immediately — no pipeline register. |
| `drainResume()` | 0 cycles | Clears `stalls[tid].drain` for all threads. |

**IEW → Fetch** (consumed for SMT fetch policy only):

| Signal | Delay Parameter | Default | Notes |
|--------|----------------|---------|-------|
| `iewInfo[tid].iqCount` | `iewToFetchDelay` | 1 cycle | IQ occupancy for `IQCount` SMT policy. |
| `iewInfo[tid].ldstqCount` | `iewToFetchDelay` | 1 cycle | LSQ occupancy for `LSQCount` SMT policy. |

> **HW Design Note:** All TimeBuffer-delayed signals above arrive N cycles after
> they are produced, where N is the configured delay parameter (default 1).
> A hardware implementation must replicate these pipeline register delays
> explicitly. The `drainStall()` and `drainResume()` signals are the only
> same-cycle signals — they bypass the TimeBuffer entirely.

---

## 5. State Machine

> **Normative requirement (FETCH-N1):** Hardware implementations MUST use a
> single-phase FSM update per cycle. The `IcacheAccessComplete` → `Running`
> transition must be registered at the end of the cycle so that
> `checkSignalsAndUpdate()` in the next cycle sees `Running` directly. This
> adds one cycle of latency to cache-completion-to-instruction-extraction but
> eliminates the two-phase update hazard present in gem5 (see Section 5.2,
> `IcacheAccessComplete` row, and Section 8, FETCH-N1).

### 5.1 Per-Thread Fetch FSM (12 States)

Each thread maintains an independent state in `fetchStatus[tid]`. The
following enumerates all 12 operational states. The gem5 `Fetching` state is
dead code (declared in the enum but never assigned or compared) and is
omitted from the FSM. The gem5 C++ `ThreadStatus` enum has 13 values
(`Running`–`NoGoodAddr`) plus the sentinel `ThreadStatusMax` (14 total);
after removing the dead `Fetching` state, there are 12 operational states:

```
                            +-----------+
                            |   Idle    |<------------------+
                            +-----+-----+                   |
                                  | thread activated        |
                                  v                         |
              +-------------------+-------------------+     |
              |                   |                   |     |
         +----v----+    +---------v--------+    +-----v-------+
         | Running  |--->| IcacheWaitResponse|    | Squashing   |<-------+
         +----+----+    +---------+--------+    +-----+-------+        |
              |                   |                   |                 |
              | cache miss        | response          | squash done     |
              |                   v                   |                 |
              |     +=============================+   |                 |
              |     |‖IcacheAccessComplete‖(transient)|                 |
              |     +=============================+   |                 |
              |                   |                   |                 |
              | ITLB request      |                   |                 |
              +---->+--------+    |                   |                 |
                    |ItlbWait|    |                   |                 |
                    +---+----+    |                   |                 |
                        |         |                   |                 |
              fault     | translated                   |                 |
              +---------+-------+                      |                 |
              |                 |                      |                 |
              v                 v                      |                 |
      +----------+    +---------+-----------+          |                 |
      |TrapPending|    | IcacheWaitRetry     |          |                 |
      +----------+    +---------+-----------+          |                 |
              ^                 | retry                |                 |
              |                 v                      |                 |
              |     +-----------+--------+             |                 |
              +-----|    Blocked         |<------------+                 |
                    +--------+----------+              |                 |
                             |                         |                 |
                    +--------v--------+                |                 |
                    |  FtqWait        |                |                 |
                    +-----------------+                |                 |
                             |                         |                 |
                    +--------v--------+   squash       |                 |
                    |  NoGoodAddr     |----------------+                 |
                    +-----------------+                                  |
                             |                                            |
                    +--------v--------+                                  |
                    | QuiescePending  |----------------------------------+
                    +-----------------+    squash
```

> **Diagram legend:** States marked with `‖double vertical bars‖` are
> **transient states** — they resolve to another state within the same cycle
> (in gem5) or at the next cycle boundary (in the single-phase hardware FSM
> per FETCH-N1). `IcacheAccessComplete` is the only transient state; it
> automatically transitions to `Running`. All other states are stable until
> an explicit condition triggers a transition. The `NoGoodAddr → Squashing`
> and `QuiescePending → Squashing` transitions occur when a squash arrives
> from Commit or Decode (see Section 5.2).

**State descriptions:**

| State | Encoding | Description |
|-------|----------|-------------|
| `Running` | 0 | Normal fetch operation. Instructions are being extracted from the fetch buffer and pushed to the fetchQueue. |
| `Idle` | 1 | Thread has no work. Transitions to `Running` when activated. |
| `Squashing` | 2 | Thread is being squashed/redirected. FetchQueue is cleared, decoder is reset. Transitions to `Running` (or `FtqWait`) on the next cycle when squash is resolved. |
| `Blocked` | 3 | Thread is blocked (drain stall from Commit). No instructions are drained from the fetchQueue. |
| `TrapPending` | 5 | A fault is pending (ITLB fault or trap). Thread stalls until Commit handles the fault or a squash redirects it. |
| `QuiescePending` | 6 | A quiesce instruction was detected. Thread enters low-power state. Woken by `wakeFromQuiesce()`. |
| `ItlbWait` | 7 | ITLB translation in flight. No I-cache request can be issued until translation completes. |
| `IcacheWaitResponse` | 8 | I-cache request in flight. Thread stalls until `processCacheCompletion()` fires. |
| `IcacheWaitRetry` | 9 | I-cache NACK'd the request (MSHRs full). `cacheBlocked` is set. Thread stalls until `recvReqRetry()` fires. |
| `IcacheAccessComplete` | 10 | I-cache data is available in `fetchBuffer[tid]`. Transitions to `Running` at the start of the `fetch()` call (not in `checkSignalsAndUpdate()` — the transition is handled inside `fetch()` itself). |
| `FtqWait` | 11 | Waiting for FTQ to provide a fetch target. Transitions to `Running` when `ftq->isEmpty(tid)` becomes false. |
| `NoGoodAddr` | 12 | Translated physical address is outside physical memory. Thread stalls until a squash redirects it. |

**State variable initial values** (set in `resetStage()` and `clearStates()`):

| Variable | Initial Value |
|----------|---------------|
| `fetchStatus[tid]` | `Running` |
| `pc[tid]` | `cpu->pcState(tid)` |
| `fetchOffset[tid]` | 0 |
| `macroop[tid]` | `NULL` |
| `delayedCommit[tid]` | `false` |
| `memReq[tid]` | `NULL` |
| `stalls[tid].decode` | `false` |
| `stalls[tid].drain` | `false` |
| `fetchBufferPC[tid]` | 0 |
| `fetchBufferValid[tid]` | `false` |
| `fetchQueue[tid]` | empty |
| `cacheBlocked` | `false` |
| `interruptPending` | `false` |
| `retryPkt` | `NULL` |
| `retryTid` | `InvalidThreadID` |
| `wroteToTimeBuffer` | `false` |
| `_status` | `Inactive` |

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
| `IcacheWaitRetry` | Squash arrives | `Squashing` | Delete `retryPkt`, set `retryTid = InvalidThreadID`. `cacheBlocked` remains set until `recvReqRetry()` fires and finds `retryPkt == NULL`. |
| `ItlbWait` | Translation callback fires | `IcacheWaitResponse` or `IcacheWaitRetry` or `TrapPending` or `NoGoodAddr` | Depends on fault/result |
| `ItlbWait` | Translation fault + fetchQueue full | `ItlbWait` (deferred) | `finishTranslationEvent` scheduled for next cycle; fault handling retried when queue has room |
| `ItlbWait` | Squash arrives | `Squashing` | `memReq[tid]` set to null (TLB result discarded) |
| `IcacheAccessComplete` | `fetch()` called | `Running`* | Transition at start of `fetch()`, data ready. This transition occurs inside `fetch()`, not in `checkSignalsAndUpdate()`. **Cycle phase:** The transition happens during the fetch execution phase of `tick()` (step 4), after `checkSignalsAndUpdate()` (step 2) has already completed. This means that in the same cycle a thread transitions to `IcacheAccessComplete` (from `processCacheCompletion()` in a previous cycle), `checkSignalsAndUpdate()` does not see the `Running` state — only `fetch()` does. A hardware implementation must ensure that the `IcacheAccessComplete` → `Running` transition is evaluated in the fetch datapath, not in the signal-processing path. **Normative requirement:** Hardware implementations MUST use a single-phase FSM update. `IcacheAccessComplete` is a transient state that automatically resolves to `Running` at the next cycle boundary. The hardware implementation should register the `IcacheAccessComplete` → `Running` transition at the end of the cycle, so that `checkSignalsAndUpdate()` in the next cycle sees `Running` directly. This adds one cycle of latency to cache-completion-to-instruction-extraction but eliminates the two-phase update hazard and ensures a single-phase FSM update per cycle. **\*Visual indicator:** The `Running*` notation indicates that `IcacheAccessComplete` is a transient state — it resolves to `Running` within the same cycle (in gem5) or at the next cycle boundary (in the single-phase hardware FSM per FETCH-N1). Implementations using the single-phase FSM update should treat `IcacheAccessComplete` as a registered state that transitions to `Running` in the next cycle. |
| `Squashing` | Next cycle, no squash/block signal | `Running` or `FtqWait` | `FtqWait` if FTQ is empty |
| `Blocked` | Drain stall released, squash/block cleared | `Running` or `FtqWait` | `FtqWait` if FTQ is empty |
| `FtqWait` | FTQ becomes non-empty | `Running` | `ftq->isEmpty(tid)` returns false |
| `TrapPending` | Commit squash arrives | `Squashing` | New squash overrides trap handling |
| `QuiescePending` | `wakeFromQuiesce()` called | `Running` | Thread resumes. **Note:** In gem5, `wakeFromQuiesce()` hardcodes thread 0 (`fetchStatus[0] = Running` at [fetch.cc:475](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L475)); multi-thread quiesce wake is unimplemented (the code has a `@todo` comment acknowledging this). A hardware implementation must accept a `tid` parameter to wake the correct thread: `wakeFromQuiesce(tid)` should set `fetchStatus[tid] = Running`. |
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

### 5.4 Reset and Initialization Sequence

On CPU reset or thread activation, the following state must be initialized:

| State | Reset Value | Set By | C++ Reference |
|-------|-------------|--------|---------------|
| `fetchStatus[tid]` | `Idle` | `resetStage()` / `clearStates()` | [fetch.cc:448](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L448) |
| `fetchBufferPC[tid]` | 0 | `clearStates()` | [fetch.cc:454](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L454) |
| `fetchBufferValid[tid]` | `false` | `clearStates()` | [fetch.cc:455](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L455) |
| `fetchOffset[tid]` | 0 | `clearStates()` | [fetch.cc:456](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L456) |
| `cacheBlocked` | `false` | `resetStage()` | [fetch.cc:449](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L449) |
| `memReq[tid]` | `nullptr` | `clearStates()` | [fetch.cc:453](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L453) |
| `retryPkt` | `nullptr` | `resetStage()` | [fetch.cc:450](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L450) |
| `retryTid` | `InvalidThreadID` | `resetStage()` | [fetch.cc:451](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L451) |
| `stalls[tid].drain` | `false` | `resetStage()` | [fetch.cc:449](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L449) |
| `interruptPending` | `false` | `resetStage()` | [fetch.cc:449](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L449) |
| `issuePipelinedIfetch[tid]` | `false` | `clearStates()` | [fetch.hh:540](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L540) |

**Thread activation sequence** (called by the CPU when a thread starts):
1. `clearStates(tid)` resets per-thread state (fetchBufferPC, fetchBufferValid, fetchOffset, memReq, issuePipelinedIfetch).
2. Set `fetchStatus[tid] = Running`.
3. The thread begins fetching from PC = 0 (or the reset vector, depending on the ISA).

**Full-stage reset** (`resetStage()`) resets all per-thread and global state, including `cacheBlocked`, `retryPkt`, and `retryTid`. This is called during CPU initialization and when the simulation is reset.

> **HW note:** A hardware implementation should use a synchronous reset for all
> state in this table. The `resetStage()` path corresponds to a global reset
> signal; `clearStates(tid)` corresponds to a per-thread activation signal.

---

## 6. Design Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `fetchWidth` | unsigned | 8 | Maximum number of instructions fetched per cycle (shared across all threads fetched that cycle via `numFetchingThreads`). Must be ≤ `MaxWidth`. |
| `decodeWidth` | unsigned | 8 | Maximum number of instructions drained from fetchQueue to decode per cycle. |
| `fetchQueueSize` | unsigned | 16 | Per-thread fetchQueue depth in instructions. Recommended: ≥ `2 × MaxWidth`. |
| `fetchBufferSize` | unsigned | ≤ cacheBlkSize | Size of the fetch buffer in bytes. Must be ≤ cache line size. **Divisibility constraint:** `cacheBlkSize % fetchBufferSize == 0` — the cache line size must be an exact multiple of the fetch buffer size (validated at [fetch.cc:152-154](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L152-L154)). This ensures that every cache line can be fully covered by an integral number of fetch buffer segments. A hardware implementation should additionally ensure `fetchBufferSize` is a power of 2 for efficient alignment masking. |
| `numInsts` | unsigned | `fetchBufferSize / instSize` | **Derived parameter.** Maximum number of instruction-sized chunks per fetch buffer segment. Defines the upper bound of `blkOffset` and determines when the fetch buffer is exhausted. Computed as `fetchBufferSize / instSize` at [fetch.cc:1187](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1187). For fixed-width ISAs: ARM/RISC-V = `fetchBufferSize / 4`; for x86 = `fetchBufferSize / 1`. For power-of-2 `instSize`, the division reduces to a right-shift; for non-power-of-2 `instSize`, a lookup table or multiplier should be used. This parameter is typically a compile-time constant. |
| `fetchBufferMask` | Addr | `fetchBufferSize - 1` | Mask derived from `fetchBufferSize` used to align fetch addresses to fetch buffer boundaries via `addr & ~fetchBufferMask`. ISA-independent. |
| `pcMask` | Addr | ISA-dependent | Address mask applied by the decoder to fetch addresses via `addr & pcMask`. ISA-dependent (e.g., masks off low bits for alignment or high bits for address space). Used in `fetchAddr` calculation. |
| `numThreads` | ThreadID | 1 | Number of hardware threads. Must be ≤ `MaxThreads`. |
| `numFetchingThreads` (`smtNumFetchingThreads`) | ThreadID | 1 | Number of threads fetched per cycle. |
| `fetchPolicy` (`smtFetchPolicy`) | SMTFetchPolicy | RoundRobin | SMT fetch arbitration policy. Options: `RoundRobin`, `IQCount`, `LSQCount`, `Branch` (unimplemented). |
| `decodeToFetchDelay` | Cycles | 1 | Delay for decode-to-fetch backward signal delivery in TimeBuffer. |
| `renameToFetchDelay` | Cycles | 1 | Delay for rename-to-fetch backward signal delivery. **Dead wire:** the `fromRename` TimeBuffer wire is allocated but Fetch never reads any signals from it ([fetch.hh:405-406](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L405-L406)). **HW recommendation:** set to 0 and omit the wire (see Section 3.6). |
| `iewToFetchDelay` | Cycles | 1 | Delay for IEW-to-fetch backward signal delivery. |
| `commitToFetchDelay` | Cycles | 1 | Delay for commit-to-fetch backward signal delivery. |
| `fetchToBacDelay` | Cycles | 1 | Delay for fetch-to-BAC backward signal delivery. BAC reads from wire `-fetchToBacDelay` at [bac.cc:120](file:///home/cp/gem5/src/cpu/o3/bac.cc#L120). Defined in [BaseO3CPU.py:81](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L81). |
| `maxFTPerCycle` | unsigned | 1 | Maximum fetch targets consumed from FTQ per cycle. |
| `maxTakenPredPerCycle` | unsigned | 1 | Maximum taken predictions consumed per cycle. |
| `instSize` | int | ISA-dependent | Size of one instruction chunk in bytes (derived from `decoder->moreBytesSize()`). Fixed for fixed-width ISAs; represents the byte-granularity of decoder feeding, not necessarily the full instruction length for variable-width ISAs. |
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
| `FetchStruct.fetchFault` / `fetchFaultSN` / `clearFetchFault` | [comm.hh:67-69](file:///home/cp/gem5/src/cpu/o3/comm.hh#L67-L69) | Dead code: declared in `FetchStruct` but never written by Fetch or read by Decode. Faults are carried by the instruction object (`instruction->fault`). | Use embedded fault in instruction data (recommended). Sideband signals are an alternative but redundant. |
| `branchCount()` policy | [fetch.cc:1567-1571](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1567-L1571) | Unimplemented: panics at runtime. | Do not implement unless extending the design. |
| `fromRename` wire | [fetch.hh:405-406](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L405-L406) | Dead code: the `fromRename` TimeBuffer wire is allocated but Fetch never reads any signals from it. Rename back-pressure propagates indirectly: Rename stalls → Decode stalls → `decodeBlock` to Fetch. | Omit the `fromRename` wire entirely. Set `renameToFetchDelay = 0` in hardware. |
| `priorityList.push_back(tid)` in `clearStates()` | [fetch.cc:310-311](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L310-L311) | Commented out with a TODO comment. When a thread is activated via `clearStates(tid)`, it is not added to the SMT priority list. This can cause the thread to be skipped by `getFetchingThread()` until it is added by other means. | A hardware implementation must always add the activated thread to the priority list (round-robin arbiter). |
| `lastIcacheStall[tid]` | [fetch.hh:530](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L530) | Statistics-only: tracks the tick of the last I-cache stall for profiling. Not used for any functional logic. | Omit from hardware implementation. |
| `decoupledFrontEnd` parameter | [fetch.cc:155-157](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L155-L157) | Eliminated in the new scheme: coupled mode is removed. The `decoupledFrontEnd` bool parameter and all `if (decoupledFrontEnd)` guards are dead code in the new scheme. | Omit the parameter and all coupled-mode bypass logic. The FTQ is always active. |
| `branchPlaceholder()` / `placeholder_req` | [bac.cc](file:///home/cp/gem5/src/cpu/o3/bac.cc) | Eliminated in the new scheme: `predict()` is called directly for BTB-miss branches instead of allocating a lightweight placeholder. | Omit the `placeholder_req` interface. Use `predict()` directly (see Section 3.8). |
| `bpu->insert()` / `insert_req` | [bac.cc](file:///home/cp/gem5/src/cpu/o3/bac.cc) | Eliminated in the new scheme: insertion is implicit via `predict()` → `alloc()` + `insert_after()`. | Omit the `insert_req` interface. |
| Standalone `btb_lookup_req` | [btb.cc](file:///home/cp/gem5/src/cpu/o3/btb.cc) | Eliminated in the new scheme: BTB lookup is merged into `predict()`. | Omit standalone BTB lookup interface. Use `predict()` for all BPU interactions. |

### 7.2 Structural Differences

| Aspect | gem5 | This Spec / HW Recommendation |
|--------|------|-------------------------------|
| Per-instruction valid | `FetchStruct.size` (single int) counts valid instructions. | `fd_valid[MaxWidth]` per-instruction valid bits — more natural for hardware multiplexing (Section 3.2). |
| `fd_size` / `fd_fetch_fault` / `fd_fault_seqnum` signals | In gem5, `fd_size` is `FetchStruct.size` and fault sideband fields (`fetchFault`/`fetchFaultSN`) are dead code (Section 7.1). Faults are embedded in `DynInst` objects (`instruction->fault`) with no sideband signals. | `fd_size` is **optional** — derivable from `fd_valid[]` popcount; retained for top-level spec consistency but may be omitted. `fd_fetch_fault`/`fd_fault_seqnum` are **optional** sideband fault signals; the embedded-fault approach (via `fd_inst_fault`) is the primary mechanism. A hardware implementation must choose one fault convention, not both (Section 2.13). |
| FTQ interface model | `ftq->readHead(tid)` returns a single `FetchTargetPtr` per call. The inner loop processes one entry at a time, bounded by `maxFTPerCycle`. FTQ storage is `std::list<FetchTargetPtr>` per thread ([ftq.hh:261](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L261)). FTQ entries carry `PredictorHistory*` raw pointers (`bpuHistory` field) for BPU history tracking. | Single-entry head read with pop-and-reload loop. **Deviation from top-level spec** (Section 3.1.2), which defines `ftq_entries[MaxWidth]` as an array of FTQ entries delivered in parallel. The top-level spec's array model represents a wider read port; gem5 uses iterative single-entry reads. A hardware implementation may choose either approach depending on bandwidth requirements. In the hardware model, FTQ storage uses a linked-list StorageManager (Frontend Block Spec Section 2.2) instead of `std::list`. FTQ entries carry `bb_idx` (BasicBlockIdxWidth) and `bpu_history_valid` (1 bit) instead of `PredictorHistory*` raw pointers. The `bb_idx` is carried through the DynInst (`fd_inst_bb_idx`) to the ROB, enabling O(1) squash and commit via `squash_to(tid, bb_idx)` instead of seqnum-based per-entry walks. |
| fetchQueue buffering | `std::deque<DynInstPtr>` with no hard size limit (bounded by `fetchQueueSize` parameter). | Sized FIFO buffer with explicit depth (`FetchQueueDepth`). Minimum `2 × MaxWidth`. |
| TimeBuffer communication | gem5 uses `TimeBuffer` with `getWire(delay)` for pipeline register modeling. | Direct register / valid-ready handshake between stages. |
| Single outstanding miss | Global `bool cacheBlocked` across all threads. | **Mandatory SMT deviation:** Must be replaced with per-thread `cacheBlocked[tid]` flag or counter-based credit system. See Section 2.2 for the full recommendation. |
| ITLB model | Asynchronous `translateTiming()` + callback. | Request/response handshake with bounded latency. |
| Sequence number allocation | `cpu->getAndIncrementInstSeq()` — global atomic increment. | Single global counter, monotonically increasing, sized ≥ 48 bits. |
| Instruction size | `decoder->moreBytesSize()` — ISA-dependent constant. | Must be factored into fetch buffer indexing and alignment logic. |
| `decodeToFetchDelay` etc. | Configurable pipeline register delay in TimeBuffer cycles. | Typically 1 cycle in hardware; configurable for timing exploration. |
| SMT `priorityList` | `std::list<ThreadID>` with erase/push_back. | Hardware priority encoder or round-robin arbiter. |
| `drainStall()` | Same-cycle CPU-internal call (no TimeBuffer delay). | Model as same-cycle wire from Commit to Fetch, bypassing the pipeline register. |
| `wakeFromQuiesce()` | Hardcodes thread 0. | **Must be extended for SMT:** `wakeFromQuiesce(tid)` should accept a thread ID parameter and set `fetchStatus[tid] = Running`. The gem5 code has a `@todo` comment acknowledging this limitation ([fetch.cc:474](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L474)). |
| `interruptPending` | Only read in `FullSystem` mode. | Gate with FullSystem flag; ignore in non-FullSystem configurations. |
| `bc_interrupt_pending` / `bc_clear_interrupt` | gem5 hardcodes `commitInfo[0]` at [fetch.cc:841-847](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L841-L847), reading only thread 0's interrupt status. | **Deliberate SMT improvement:** Per-thread `bc_interrupt_pending[tid]`/`bc_clear_interrupt[tid]` arrays. Each thread should read its own interrupt signal independently, matching the per-thread semantics of all other Commit→Fetch signals. |
| `bc_decode_branch_mispredict` / `bc_decode_branch_taken` | Listed on the backward bus but consumed only by BAC ([bac.cc:347](file:///home/cp/gem5/src/cpu/o3/bac.cc#L347), [bac.cc:351](file:///home/cp/gem5/src/cpu/o3/bac.cc#L351)), not by Fetch. | Reclassified as **BAC-consumed pass-through signals** on the backward bus. Fetch's `checkSignalsAndUpdate()` does not read them. Documented in Section 3.6 for backward bus completeness. |
| Stale I-cache response detection | `processCacheCompletion()` checks `fetchStatus[tid] == IcacheWaitResponse` AND `pkt->req == memReq[tid]` before accepting. If either fails, the response is silently discarded. | Hardware must implement equivalent stale-response detection: compare the response's request ID against the outstanding request register, and verify the thread is still in `IcacheWaitResponse`. This prevents stale responses (from squashed or superseded requests) from corrupting the fetch buffer. |
| `FinishTranslationEvent` | gem5 uses a scheduled `Event` to defer fault injection when the fetchQueue is full. | Mapped to a per-thread `fault_pending_valid` register + `fault_pending_data` register with one-cycle retry logic (see Section 2.3 HW Mechanism). This is a structural deviation from gem5's event-queue model and should be listed here for completeness. |
| `renameToFetchDelay` / `fromRename` wire | `fromRename` TimeBuffer wire is allocated ([fetch.hh:405-406](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L405-L406)) and `renameToFetchDelay` is declared ([fetch.hh:464](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L464)), but Fetch never reads any signals from the `fromRename` wire. | **Set `renameToFetchDelay = 0` in hardware** and omit the `fromRename` wire. No Rename→Fetch signals exist; back-pressure propagates indirectly via Decode (see Section 3.6). |
| `numInst` global counter | `numInst` is a single global counter shared across all threads fetched in a cycle ([fetch.cc:857](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L857)). The `fetch()` loop increments `numInst` for whichever thread is selected, and the total is capped at `fetchWidth`. | **`fetchWidth` is a total per-cycle budget** shared across all threads, not per-thread. When `numFetchingThreads > 1`, the sum of instructions fetched across all selected threads must not exceed `fetchWidth`. A hardware implementation must enforce this global budget constraint. |
| Sub-cache-line fetch buffer management | When `fetchBufferSize < cacheBlkSize`, gem5 issues a separate I-cache request for each `fetchBufferSize`-aligned segment, even when multiple segments fall within the same cache line. The request size is `fetchBufferSize` bytes ([fetch.cc:561](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L561)). | A hardware implementation may choose either: (1) **Segment-by-segment (gem5-consistent):** Request `fetchBufferSize` bytes per segment; simpler Fetch buffer but may re-hit the I-cache for same-line segments. (2) **Full cache line buffering:** Request `cacheBlkSize` bytes; buffer the entire line; serve multiple segments from the buffer. This requires a larger per-thread buffer (`cacheBlkSize` bytes) plus `cacheLineValid`/`cacheLinePC` registers, but eliminates redundant I-cache requests for same-line segments. The constraint `cacheBlkSize % fetchBufferSize == 0` ensures segments always fall within cache line boundaries. |
| `decoupledFrontEnd` parameter | gem5 has a `decoupledFrontEnd` bool parameter (default `false`) that switches between coupled and decoupled front-end modes. Coupled mode bypasses the FTQ and drives the PC directly from BAC. | **Eliminated in the new scheme.** The front-end operates exclusively in decoupled mode. The `decoupledFrontEnd` parameter, all coupled-mode bypass logic (`ftqReady()` unconditionally returning true, `curFT->inRange()` guarded by `decoupledFrontEnd`), and the coupled-mode FTQ tie-off table are removed. See Frontend Block Spec Section 6.6. |
| `placeholder_req` / `branchPlaceholder()` | gem5 uses `bpu->branchPlaceholder()` to allocate a lightweight placeholder for BTB-miss branches during `updatePC()`. | **Eliminated in the new scheme.** `predict()` is called directly by `updatePreDecode()` for BTB-miss branches, allocating a `bb_idx` in hist_buf via `alloc()` + `insert_after()`. See Section 3.8 and Frontend Block Spec Section 6.6. |
| `insert_req` / `bpu->insert()` | gem5 uses `bpu->insert()` from `BAC::generateFetchTargets()` to insert prediction history. | **Eliminated in the new scheme.** Insertion is implicit via `predict()` → `alloc(tid)` + `insert_after(tid, new_idx, pred_idx)`. No separate insert request is needed. See Section 3.8. |
| Standalone `btb_lookup_req` | gem5 performs BTB lookup as a separate operation from full prediction. | **Eliminated in the new scheme.** BTB lookup is merged into `predict()`, which handles all sub-predictor lookups uniformly via a single `predict_req` interface. See Section 3.8. |

---

## 8. PyMTL3 CL Implementation Design Choices

This section documents the design decisions made for the PyMTL3 CL
(cycle-level) implementation of the Fetch block. These choices constrain the
implementation and resolve ambiguities in the gem5 C++ model.

### 8.1 ISA and Front-End Configuration

| Parameter | Choice | Rationale |
|-----------|--------|-----------|
| Target ISA | RISC-V 64-bit | Fixed-width 32-bit instructions (`instSize = 4`, `instShiftAmt = 2`). No variable-width or macro-op complexity. |
| Front-end mode | **Decoupled only** | FTQ-based fetch targets. BAC produces entries consumed by Fetch via FTQ. Coupled mode is eliminated in the new scheme (see Frontend Block Spec Section 6.6). No coupled-mode tie-off logic or `bac->updatePC()` direct-PC path. |
| `maxFTPerCycle` | **2** (configurable, default 2) | Higher throughput than gem5's default of 1. Requires multi-entry FTQ read port. |
| `maxTakenPredPerCycle` | **2** (configurable, default 2) | Matches `maxFTPerCycle`. Limits taken-prediction consumption per cycle. |
| `numFetchingThreads` | **numThreads** (all threads fetch concurrently) | Parallel fetch datapaths per thread. Each thread has independent I-cache request, ITLB, fetchBuffer, and fetchQueue. `fetchWidth` is a total per-cycle budget shared across all threads. |
| SMT fetch policies | **RoundRobin** (mandatory), **IQCount** + **LSQCount** (optional) | RoundRobin is the default with no backward bus dependency. IQCount/LSQCount require `iewInfo[tid].iqCount`/`iewInfo[tid].ldstqCount` from IEW backward bus. `Branch` policy is omitted (unimplemented in gem5). |

### 8.2 I-Cache and Memory Subsystem

| Parameter | Choice | Rationale |
|-----------|--------|-----------|
| `cacheBlocked` model | **Per-thread `cacheBlocked[tid]`** (mandatory for SMT) | Replaces gem5's global flag. Each thread has one outstanding I-cache miss independently. `retryPkt[tid]`/`retryTid[tid]` are per-thread retry registers. (Normative requirement FETCH-N2.) |
| Clear `cacheBlocked[tid]` on squash | **Yes** | With per-thread tracking, clearing on squash is safe (stale responses discarded by `processCacheCompletion()`). Eliminates unnecessary stall window between squash and `recvReqRetry()`. |
| Sub-cache-line fetch buffer | **Full cache line buffering** | Request `cacheBlkSize` bytes; buffer the entire line; serve multiple segments from the buffer. Eliminates redundant I-cache requests (up to 4x reduction for 64B line / 16B segment). Requires per-thread `cacheLineValid[tid]`/`cacheLinePC[tid]` registers. |
| `fetchBufferSize` | Power-of-2 (mandatory) | Enables efficient alignment masking. `cacheBlkSize % fetchBufferSize == 0` constraint enforced. |
| ITLB model | Synchronous 1-cycle hit, variable-latency miss | `ItlbWait` state is a simple stall. Stale translation discard via three-way check (`fetchStatus[tid] == ItlbWaitResponse` AND `memReq[tid]` match). |
| `itlb_resp_ready` | **Included** | For clock gating and back-pressure when Fetch cannot process the response immediately. |

### 8.3 FTQ Interface

| Parameter | Choice | Rationale |
|-----------|--------|-----------|
| FTQ read port | **Multi-entry parallel read** | Returns `maxFTPerCycle` entries in parallel. No additional pipeline latency. Higher SRAM area/power but matches the top-level spec's parallel model. |
| FTQ depth | Configurable (default 8 entries per thread) | Matches BAC spec's auto-sized FTQ depth. Linked-list StorageManager with per-thread head/tail pointers (see Frontend Block Spec Section 2.2). |
| Coupled-mode tie-off | **N/A** (decoupled only) | Coupled mode eliminated in the new scheme. All FTQ interface signals are always active. No tie-off logic needed. |

### 8.4 Fetch-to-Decode Interface

| Parameter | Choice | Rationale |
|-----------|--------|-----------|
| `fd_size` | **Included** | Retained for interface consistency. Decode may use it to avoid popcount on critical path. |
| `fd_valid[MaxWidth]` | Included | Per-instruction valid bits — primary mechanism for identifying valid slots. |
| Fault communication | **Embedded fault** (`fd_inst_fault`) only | Sideband signals `fd_fetch_fault`/`fd_fault_seqnum` are omitted. Faults carried in instruction data via `fd_inst_fault`. No redundant sideband wiring. |
| `fd_inst_fetch_tick` | **Omitted** | Statistics-only field (48-64 bits per instruction). No downstream stage uses it for functional operation. Saves significant bandwidth. |
| `fd_inst_bb_idx` | **Included** | Universal checkpoint index (8 bits) carried from FTQ entry through DynInst to ROB. Enables O(1) squash and commit via `squash_to(tid, bb_idx)` and direct `hist_buf[bb_idx]` access. Replaces gem5's `PredictorHistory*` raw pointer. Essential for the new unified StorageManager scheme. |
| `fetchQueue` depth | **Configurable** (default 32 entries per thread) | Register file for depths ≤ 32; SRAM for depths > 32. Minimum `2 × MaxWidth`. Dual-port (1 enqueue + 1 dequeue per thread per cycle). |
| `fetchQueue` drain priority | **Rotating priority** | Low cost (counter + mux), high fairness. Prevents indefinite starvation without LFSR overhead. |

### 8.5 Backward Bus and Resteer

| Parameter | Choice | Rationale |
|-----------|--------|-----------|
| `bac_resteer` protocol | **Dedicated bundle** | Explicit `bac_resteer_valid`/`bac_resteer_pc`/`bac_resteer_tid`/`bac_resteer_ack` handshake. Cleaner than shared backward bus. Requires `resteering[tid]` flag to track outstanding resteers. Matches top-level spec Section 3.3.22a. |
| `bac->updatePC()` pipelining | **Pipelined (2-cycle)** | `updatePC()` evaluated in a separate pipeline stage. `predictedBranch` detection delayed by 1 cycle, allowing up to `fetchWidth` additional instructions on mispredicted path. Branch misprediction penalty increases by 1 cycle. Requires prediction-valid pipeline register. |
| `bc_interrupt_pending` | **Per-thread `bc_interrupt_pending[tid]`** | Each thread reads its own interrupt signal independently. Gated by per-thread `delayedCommit[tid]` flag. |
| `fromRename` wire | **Omitted** | Dead code. `renameToFetchDelay = 0`. Rename back-pressure propagates indirectly via Decode. |
| `bc_decode_branch_mispredict`/`bc_decode_branch_taken` | Pass-through on backward bus | Consumed by BAC, not by Fetch. Documented for backward bus completeness only. |

### 8.6 FSM and Pipeline Structure

| Parameter | Choice | Rationale |
|-----------|--------|-----------|
| FSM update phase | **Single-phase** (mandatory, FETCH-N1) | State transitions registered at end of cycle. `IcacheAccessComplete` is a transient state resolving to `Running` at next cycle boundary. |
| FSM states | **12 states** (omit `Fetching`) | `Fetching` is dead code in gem5 (never assigned or compared). The 12 active states are: `Running`, `Idle`, `IcacheWaitResponse`, `IcacheWaitRetry`, `Blocked`, `Squashing`, `ItlbWait`, `TrapPending`, `QuiescePending`, `FtqWait`, `NoGoodAddr`, `IcacheAccessComplete` (transient). See Section 5.1 for the complete FSM diagram and state encoding table. |
| `wakeFromQuiesce(tid)` | **Accepts `tid` parameter** | Required for SMT. Sets `fetchStatus[tid] = Running`. gem5 hardcodes thread 0 (bug). |
| `priorityList.push_back(tid)` | **Always add activated thread** | Normative requirement. Failure to add results in indefinite thread starvation. |
| Micro-op ROM | **Synchronous 1-cycle read** | Adds 1 cycle to micro-op sequence start. `inRom` flag and `romPC` counter managed by dedicated micro-op sequencer state machine. |
| Fault deferral | **Per-thread registers** | `fault_pending_valid[tid]` + `fault_pending_data[tid]` with one-cycle retry logic. Replaces gem5's `FinishTranslationEvent` (event-queue model). |
| DynInst allocation | **Globally shared pool with credit-based allocation** | Pool size ≥ `fetchQueueSize × numThreads + MaxWidth`. Each thread has a credit counter; allocation decrements credit, recycle increments credit. More efficient than per-thread pools for unbalanced workloads. |

### 8.7 Omissions from Hardware

The following gem5 features are **omitted** from the PyMTL3 CL model:

| Feature | Section | Rationale |
|---------|---------|-----------|
| `Fetching` FSM state | 7.1 | Dead code — never assigned or compared |
| `FetchComm.block` field | 7.1 | Dead code — Fetch never reads/writes it; use `decodeBlock`/`decodeUnblock` instead |
| `FetchStruct.fetchFault`/`fetchFaultSN`/`clearFetchFault` | 7.1 | Dead code — never written by Fetch or read by Decode; embedded fault via `fd_inst_fault` is the primary mechanism |
| `fromRename` TimeBuffer wire | 7.1/7.2 | Dead code — Fetch never reads any signals from it |
| `lastIcacheStall[tid]` | 7.1 | Statistics-only — not used for functional logic |
| `Branch` fetch policy | 7.1/2.10 | Unimplemented in gem5 — panics at runtime |
| `fd_inst_fetch_tick` | 3.3 | Statistics-only — no downstream stage uses it for functional operation |
| `fd_fetch_fault`/`fd_fault_seqnum` sideband signals | 3.2 | Omitted in favor of embedded fault (`fd_inst_fault`) |
| Coupled-mode logic | 2.1 | Eliminated in the new scheme (Frontend Block Spec Section 6.6). FTQ bypass, `decoupledFrontEnd` parameter, and `bac->updatePC()` direct-PC path are all removed. |
| `placeholder_req` / `branchPlaceholder()` | 3.8 | Eliminated in the new scheme — `predict()` called directly by `updatePreDecode()` for BTB-miss branches (Case 4). |
| `insert_req` / `bpu->insert()` | 3.8 | Eliminated in the new scheme — implicit via `predict()` → `alloc()` + `insert_after()`. |
| Standalone `btb_lookup_req` | 3.8 | Eliminated in the new scheme — merged into `predict()`. |
| Instruction tracing | 2.5 | Simulation-only feature |
| `interruptPending` in non-FullSystem | 3.6 | Tied to 0 in non-FullSystem mode |

### 8.8 CL Model Structure

```
FetchCL
├── PerThreadFetchCL[numThreads]     # Per-thread fetch state machine
│   ├── fetchFSM: 12-state FSM       # Single-phase update
│   ├── fetchBuffer: register file    # cacheBlkSize bytes, full-line buffering
│   ├── fetchQueue: register file     # Configurable depth (default 32)
│   ├── cacheBlocked: bool           # Per-thread I-cache miss flag
│   ├── retryPkt: retry register      # Per-thread I-cache retry
│   ├── fault_pending: registers      # fault_pending_valid + fault_pending_data
│   ├── resteering: bool              # Outstanding bac_resteer tracker
│   └── cacheLineValid/cacheLinePC    # Full-line buffering state
├── DynInstPoolCL                     # Global instruction buffer pool with credit-based allocation
├── SMTArbiterCL                      # RoundRobin (default) / IQCount / LSQCount
├── MicroOpROMCL                      # Synchronous 1-cycle ROM (x86 only; omitted for RISC-V)
├── updatePCPipelineReg               # Pipeline register for 2-cycle updatePC()
└── Interfaces:
    ├── ftq_to_fetch (CalleeIfcCL)    # FTQ entry consumption (multi-entry parallel read, includes bb_idx + bpu_history_valid)
    ├── fetch_to_decode (CallerIfcCL) # fd_valid[] + fd_insts[] (incl. bb_idx) + fd_size
    ├── itlb_req/resp (CallerIfcCL/CalleeIfcCL) # ITLB translation
    ├── icache_req/resp (CallerIfcCL/CalleeIfcCL) # I-cache access
    ├── bac_resteer (CallerIfcCL)     # Dedicated resteer bundle with ack
    └── backward_bus (CalleeIfcCL)    # Commit/Decode/IEW signals
```

---

## 9. Review Issue Resolutions

This section documents each review issue raised against the Fetch block spec,
whether it was validated against the C++ source code at
[src/cpu/o3/fetch.cc](file:///home/cp/gem5/src/cpu/o3/fetch.cc) and
[src/cpu/o3/fetch.hh](file:///home/cp/gem5/src/cpu/o3/fetch.hh),
and what change was made.

### CRITICAL FETCH-C1: Single outstanding I-cache miss across all threads

**Source:** DS review, GLM review

**Issue:** Global `cacheBlocked` flag serializes I-cache access across all SMT
threads. gem5 marks `decoupledFrontEnd && numThreads > 1` as fatal. Must relax
to per-thread miss tracking for SMT.

**Validation:** **VALIDATED.** The C++ code confirms:
- `cacheBlocked` is a single `bool` ([fetch.hh:479](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L479))
- `fetchCacheLine()` returns false for all threads when `cacheBlocked` is true ([fetch.cc:537](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L537))
- `decoupledFrontEnd && numThreads > 1` is fatal ([fetch.cc:155-157](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L155-L157))
- `retryPkt`/`retryTid` are single-instance (not per-thread), reinforcing the single-miss constraint

**Change:** Updated Section 1 (Block Overview), Section 2.2 (I-Cache Access Flow),
Section 5.2 (state transition note), and Section 7.2 (Structural Differences) to
mark the global `cacheBlocked` as a **mandatory SMT deviation**. Added detailed
HW Design Note in Section 2.2 with the recommended per-thread `cacheBlocked[tid]`
approach and alternative counter-based credit system. Updated Section 7.2
structural differences table.

### SIGNIFICANT FETCH-S1: Two-phase FSM update hazard

**Source:** DS review, GLM review

**Issue:** `IcacheAccessComplete → Running` transition inside `fetch()` creates
two-phase FSM update hazard. FSM state updated twice in same cycle. Recommend
single-phase FSM update.

**Validation:** **VALIDATED.** The C++ code confirms:
- `processCacheCompletion()` sets `fetchStatus[tid] = IcacheAccessComplete` (runs as callback before `tick()`)
- `checkSignalsAndUpdate()` runs in `tick()` step 2 — does not process `IcacheAccessComplete`
- `fetch()` runs in `tick()` step 4 — transitions `IcacheAccessComplete → Running` ([fetch.cc:1114-1118](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1114-L1118))
- This is a two-phase update within a single cycle: signal-processing phase + fetch-execution phase

**Change:** Added HW recommendation in Section 5.2 (IcacheAccessComplete transition
row) to treat `IcacheAccessComplete` as a transient state that resolves to
`Running` at the next cycle boundary, enabling a single-phase FSM update. This
adds one cycle of latency to cache-completion-to-instruction-extraction but
eliminates the two-phase update hazard.

### SIGNIFICANT FETCH-S2: fd_size redundant with fd_valid[]

**Source:** DS review, GLM review

**Issue:** `fd_size` is derivable from popcount of `fd_valid[]`. Should make
`fd_size` optional.

**Validation:** **VALIDATED.** The C++ code confirms:
- `FetchStruct.size` is a single `int` ([comm.hh:64](file:///home/cp/gem5/src/cpu/o3/comm.hh#L64))
- The spec adds `fd_valid[MaxWidth]` per-instruction valid signals, making `fd_size` redundant
- `fd_size` is indeed derivable from popcount of `fd_valid[]`

**Change:** Marked `fd_size` as **Optional** in Section 3.2 (interface table),
Section 3.2 note, and Section 7.2 (Structural Differences). Updated description
to explicitly state it may be omitted by hardware implementations.

### SIGNIFICANT FETCH-S3: fd_fetch_fault sideband signals conflict with embedded-fault recommendation

**Source:** DS review, GLM review

**Issue:** `fd_fetch_fault`/`fd_fault_seqnum` sideband signals conflict with
the embedded-fault recommendation from Section 2.13 and the top-level spec.

**Validation:** **VALIDATED.** The C++ code confirms:
- `FetchStruct.fetchFault`/`fetchFaultSN`/`clearFetchFault` are dead code ([comm.hh:67-69](file:///home/cp/gem5/src/cpu/o3/comm.hh#L67-L69))
- Faults are carried in instruction objects (`instruction->fault = fault` at [fetch.cc:669](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L669))
- The spec Section 2.13 recommends embedded-fault, but Section 3.2 includes sideband signals without marking them as secondary

**Change:** Resolved the inconsistency by:
1. Section 2.13: Marked embedded-fault as the **primary mechanism** and sideband signals as **optional alternative**
2. Section 3.2: Marked `fd_fetch_fault`/`fd_fault_seqnum` as **Optional** sideband signals
3. Section 3.2 note: Clarified that a hardware implementation must choose one convention, not both
4. Section 7.2: Updated structural differences to reflect the resolved convention

### MINOR FETCH-M1: wakeFromQuiesce() hardcodes thread 0

**Source:** DS review, GLM review

**Issue:** `wakeFromQuiesce()` hardcodes thread 0, incorrect for SMT.

**Validation:** **VALIDATED.** The C++ code confirms:
- `fetchStatus[0] = Running` at [fetch.cc:475](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L475)
- The code has a `@todo` comment: "Allow other threads to wake from quiesce" ([fetch.cc:474](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L474))

**Change:** Updated Section 5.2 (QuiescePending transition) with source code
reference and explicit SMT fix: `wakeFromQuiesce(tid)` must accept a thread ID
parameter. Updated Section 7.2 structural differences table with the same
recommendation and source reference.

### MINOR FETCH-M2: fd_fetch_fault / fd_fault_seqnum signals not listed in top-level spec's fetch_to_decode interface table

**Source:** DS review

**Issue:** The Fetch spec's `fd_fetch_fault`/`fd_fault_seqnum` signals are not
listed in the top-level spec's `fetch_to_decode` interface table.

**Validation:** **NOT VALIDATED.** The top-level spec Section 3.1.3
([HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md),
lines 528-529) **does** include `fd_fetch_fault` and `fd_fault_seqnum` in the
`fetch_to_decode` interface table. The review issue is incorrect — these signals
are present in the top-level spec.

**Change:** No change needed. The signals are already listed in the top-level spec.

### MINOR FETCH-M3: Fetch loop maps poorly to hardware state machines

**Source:** DS review, GLM review

**Issue:** The fetch loop (`fetch()` inner loop) maps poorly to hardware state
machines. Need hardware implementation guide.

**Validation:** **VALIDATED** as a documentation gap. The C++ `fetch()` function
is a complex software loop with multiple exit conditions and state-dependent
branching. The spec described the loop behavior but did not provide a hardware
decomposition.

**Change:** Added Section 2.21 "Hardware Implementation Guide for the Fetch Loop"
with a 6-stage pipeline decomposition (F0–F5), a mapping of loop exit conditions
to hardware stall signals, and an iteration model description. Updated Table of
Contents.

### Kimi Issue: ITLB miss handling path needs more detail

**Source:** Kimi review

**Issue:** ITLB miss handling path needs more detail.

**Validation:** **PARTIALLY VALIDATED.** The spec Section 2.3 described the
ITLB request/response flow and the `ItlbWait` state but did not detail the
page table walk path, its variable latency, or the interaction with other
threads during the walk.

**Change:** Added item 5 in Section 2.3 documenting the ITLB miss path (page
table walk): variable latency, thread stall behavior, other-thread behavior
during walk, squash interaction, and callback flow. Added HW Design Note
explaining that the ITLB miss is handled externally by the MMU and Fetch only
sees the variable-latency response.

### Kimi Issue: Fetch queue overflow handling should be explicitly documented

**Source:** Kimi review

**Issue:** Fetch queue overflow handling should be explicitly documented.

**Validation:** **VALIDATED.** The C++ code confirms overflow is **prevented**
(not handled after the fact):
- Loop condition checks `fetchQueue[tid].size() < fetchQueueSize` ([fetch.cc:1196](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1196))
- `assert(fetchQueue[tid].size() <= fetchQueueSize)` in `buildInst()` ([fetch.cc:1046](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1046))
- The only exception is the ITLB fault path with `finishTranslationEvent` deferral

**Change:** Added "Overflow prevention" paragraph in Section 2.7 documenting
that overflow is prevented by the loop termination condition, with source
references. Documented the ITLB fault deferral as the only edge case.

### MEDIUM FETCH-M4: `bc_interrupt_pending` per-thread vs. thread 0

**Source:** Spec review

**Issue:** The spec lists `bc_interrupt_pending[MaxThreads]` as a per-thread
array, but C++ hardcodes `commitInfo[0]` at [fetch.cc:841](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L841),
reading only thread 0's interrupt status. The per-thread array may be
inconsistent with the C++ implementation.

**Validation:** **VALIDATED.** The C++ code confirms the thread-0 limitation:
- `fromCommit->commitInfo[0].interruptPending` at [fetch.cc:841](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L841) — hardcoded index 0
- `fromCommit->commitInfo[0].clearInterrupt` at [fetch.cc:845](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L845) — hardcoded index 0
- All other Commit→Fetch signals in `checkSignalsAndUpdate()` use `commitInfo[tid]` per-thread
- The thread-0 hardcoding is an oversight, not a design choice — interrupts are per-thread in FullSystem mode

**Change:** Documented the C++ limitation in Section 3.6 (signal table),
Section 2.20 (tick() interrupt handling step), Section 4.5 (timing
classification), and Section 7.2 (structural differences). The per-thread
`bc_interrupt_pending[tid]`/`bc_clear_interrupt[tid]` arrays are retained as
a **deliberate SMT improvement** — each thread should read its own interrupt
signal independently, consistent with all other Commit→Fetch signals.

### MEDIUM FETCH-M5: Backward bus signals misclassified as Fetch-consumed

**Source:** Spec review

**Issue:** `bc_decode_branch_mispredict_to_fetch`, `bc_decode_branch_taken_to_fetch`,
and `bc_decode_done_seqnum_to_fetch` are listed as "Consumed by Fetch" but
Fetch's `checkSignalsAndUpdate()` does not read `branchMispredict` or
`branchTaken` — they are consumed by BAC for BPU recovery.

**Validation:** **PARTIALLY VALIDATED.** The C++ code confirms:
- `checkSignalsAndUpdate()` (lines 919–997) does NOT read `fromDecode->decodeInfo[tid].branchMispredict` or `fromDecode->decodeInfo[tid].branchTaken`
- BAC reads `branchMispredict` at [bac.cc:347](file:///home/cp/gem5/src/cpu/o3/bac.cc#L347) and `branchTaken` at [bac.cc:351](file:///home/cp/gem5/src/cpu/o3/bac.cc#L351)
- However, `doneSeqNum` IS consumed by Fetch at [fetch.cc:959](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L959) (passed to `squashFromDecode()` → `cpu->removeInstsUntil()`)
- BAC also reads `doneSeqNum` at [bac.cc:349](file:///home/cp/gem5/src/cpu/o3/bac.cc#L349) and [bac.cc:355](file:///home/cp/gem5/src/cpu/o3/bac.cc#L355) for BPU squash
- Therefore: `branchMispredict` and `branchTaken` are BAC-only; `doneSeqNum` is shared by both Fetch and BAC

**Change:** Reclassified `bc_decode_branch_mispredict_to_fetch` and
`bc_decode_branch_taken_to_fetch` as **BAC-consumed pass-through signals**
on the backward bus (not consumed by Fetch). Moved them from the main
Section 3.6 signal table to a dedicated note block. Added `bc_decode_done_seqnum_to_fetch`
to the Fetch-consumed table with a "Shared consumer" note indicating BAC also
reads it. Added a new "Decode → BAC" timing group in Section 4.5. Updated
Section 7.2 structural differences table.

### GLM-S1: Missing signal: fetch_stall from Decode/Rename back-pressure

**Source:** GLM review

**Issue:** The block spec doesn't document the stall signal from Decode/Rename
back-pressure as a named hardware signal.

**Validation:** **PARTIALLY VALIDATED.** The C++ code confirms:
- Decode stall IS documented in the spec via `bc_decode_block_to_fetch` /
  `bc_decode_unblock_to_fetch` (Section 3.6) and `stalls[tid].decode`
  (Section 2.7, 2.11)
- However, the HW implementation guide (Section 2.21) did not map the decode
  stall to a named hardware stall signal in the stall signal table
- There is NO Rename→Fetch stall signal in the C++ code:
  `checkSignalsAndUpdate()` at [fetch.cc:922-962](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L922-L962)
  only processes `decodeBlock`/`decodeUnblock` and Commit signals
- The `fromRename` wire exists ([fetch.hh:405](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L405))
  but Fetch never reads any signals from it
- Rename back-pressure propagates indirectly: Rename stalls → Decode stalls →
  `decodeBlock` to Fetch

**Change:**
1. Added `decode_stall` entry to the HW stall signal table in Section 2.21
2. Added explicit "No Rename→Fetch stall" note in Section 3.6 documenting
   that there is no direct Rename→Fetch back-pressure and explaining the
   indirect propagation path

### GLM-S2: Fetch→FTQ interface: ftq_insert_ready timing not specified

**Source:** GLM review

**Issue:** The Fetch→FTQ interface doesn't specify `ftq_insert_ready` timing.

**Validation:** **NOT VALIDATED.** Fetch does not insert into the FTQ — BAC
inserts into the FTQ. Fetch only consumes (pops) from the FTQ and invalidates
it. The C++ code confirms:
- `ftq->popHead(tid)` is the only FTQ modification by Fetch
  ([fetch.cc:1340](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1340))
- `ftq->invalidate(tid)` is called by `bacResteer()`
  ([fetch.cc:769](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L769))
- BAC inserts into the FTQ via `ftq->pushBack()`
  ([bac.cc](file:///home/cp/gem5/src/cpu/o3/bac.cc))
- The `ftq_insert_ready` signal would be part of the BAC→FTQ interface,
  not the Fetch→FTQ interface

**Change:** No change needed. The issue is based on a misunderstanding of the
architecture — Fetch does not insert into the FTQ.

### GLM-S3 / Kimi: I-cache miss/retry mechanism not fully documented

**Source:** GLM review, Kimi review

**Issue:** The spec doesn't clearly document what happens when I-cache misses
occur. The miss/retry mechanism is not fully documented.

**Validation:** **PARTIALLY VALIDATED.** The spec documents the I-cache access
flow (Section 2.2), states (Section 5.1-5.2), and timing (Section 4.1), but
the information is scattered across multiple sections without a consolidated
timeline. The C++ code confirms the complete flow:
- Hit: `Running` → `ItlbWait` → `IcacheWaitResponse` → `IcacheAccessComplete` → `Running`
- NACK: `Running` → `ItlbWait` → `IcacheWaitRetry` → `IcacheWaitResponse` → ...
- Squash during miss: `memReq[tid] = NULL`, stale response discarded
- Global `cacheBlocked` serializes all threads

**Change:** Added Section 2.22 "I-Cache Miss and Back-Pressure: Consolidated
Timeline" with complete cycle-by-cycle timelines for hit, miss, NACK, and
squash-during-miss paths. Added key hardware constraints during I-cache miss.

### GLM-L1 / GLM-L3: Missing parameter: FetchBufferEntries

**Source:** GLM review

**Issue:** Fetch buffer size parameter not defined; missing parameter
`FetchBufferEntries`.

**Validation:** **VALIDATED.** The C++ code computes `numInsts` as
`fetchBufferSize / instSize` at [fetch.cc:1187](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1187)
and uses it as the upper bound for `blkOffset`. The spec's Section 6
(Design Parameters) listed `fetchBufferSize` but not the derived
`numInsts`/`fetchBufferEntries` parameter, even though it is referenced
throughout Sections 2.4, 2.8, 2.18, and 2.21.

**Change:** Added `fetchBufferEntries` (`numInsts`) as a derived parameter in
Section 6 (Design Parameters) with computation formula, source reference, and
ISA-specific examples.

### GLM-L2: Redundancy between pipeline stage descriptions and interface signal descriptions

**Source:** GLM review

**Issue:** Redundancy between pipeline stage descriptions and interface signal
descriptions.

**Validation:** **PARTIALLY VALIDATED.** Some redundancy exists, particularly
around the decode stall mechanism which is described in Section 2.7, Section
2.11, and Section 3.6. Complete elimination of redundancy is not desirable
for a spec document (some context-dependent repetition aids readability), but
cross-references can reduce unnecessary duplication.

**Change:** Added cross-references in Section 2.11 (decode-block/unblock)
pointing to Section 2.21 (HW stall signal) and Section 3.6 (interface
signals), replacing what would otherwise be a full re-description.

### Kimi: Fetch redirect timing could be more explicit

**Source:** Kimi review

**Issue:** Fetch redirect timing could be more explicit.

**Validation:** **PARTIALLY VALIDATED.** The spec documents redirect timing
in Section 2.9 (`bacResteer()`), Section 4.5 (backward bus timing), and
Section 5.2 (state transitions), but the information is distributed across
sections without a single consolidated timeline showing the complete
squash-to-resume path.

**Change:** Added Section 2.24 "Fetch Redirect: Consolidated Timeline" with
cycle-by-cycle timelines for Commit-originated squash, Decode-originated
squash, and Fetch-originated redirect. Added key timing properties including
squash-to-resume latency and priority.

### Kimi: Missing discussion of fetch bandwidth limitation under branch prediction

**Source:** Kimi review

**Issue:** Missing discussion of fetch bandwidth limitation under branch
prediction.

**Validation:** **VALIDATED.** The spec mentions `predictedBranch` as a loop
termination condition (Section 2.8) and `maxFTPerCycle`/`maxTakenPredPerCycle`
as parameters (Section 6), but does not explicitly discuss how branch
prediction limits effective fetch bandwidth. The C++ code confirms:
- `predictedBranch |= this_pc.branching()` at
  [fetch.cc:1288](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1288)
- `predictedBranch |= bac->updatePC(...)` at
  [fetch.cc:1291](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1291)
- `maxFTPerCycle` and `maxTakenPredPerCycle` checks at
  [fetch.cc:1341-1342](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1341-L1342)

**Change:** Added Section 2.23 "Fetch Bandwidth Limitation Under Branch
Prediction" documenting the two mechanisms (predicted-taken branch termination
and decoupled mode bandwidth limits) with a bandwidth summary table and HW
design note.

### MEDIUM FETCH-M6: `cacheBlocked` not cleared on squash causes unnecessary stalls

**Source:** GLM review

**Issue:** `doSquash()` does NOT clear `cacheBlocked` — it remains set until
`recvReqRetry()` fires. This could cause unnecessary I-cache access stalls for
other threads in gem5's global-flag design, and for the squashed thread itself
in the per-thread deviation.

**Validation:** **VALIDATED.** The C++ code confirms:
- `doSquash()` at [fetch.cc:710-759](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L710-L759) does not clear `cacheBlocked`
- `cacheBlocked` is only cleared in `recvReqRetry()` at [fetch.cc:1424](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1424) and [fetch.cc:1430](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1430)
- In gem5's global-flag design, this is intentional: the I-cache port must remain quiescent until the retry callback arrives, preventing new requests from interfering with the outstanding retry
- In the per-thread deviation (Section 2.2), clearing `cacheBlocked[tid]` on squash is safe because no other thread is affected, and stale responses are discarded by `processCacheCompletion()`

**Change:** Added per-thread deviation recommendation in Section 2.11 (step 6)
to clear `cacheBlocked[tid]` on squash when using per-thread miss tracking,
eliminating the unnecessary stall window between squash and `recvReqRetry()`.

### MEDIUM FETCH-M7: `maxFTPerCycle`/`maxTakenPredPerCycle` defaults of 1 limit decoupled-mode throughput

**Source:** GLM review

**Issue:** `maxFTPerCycle` and `maxTakenPredPerCycle` both default to 1, which
severely limits decoupled front-end throughput when the FTQ contains multiple
small basic blocks. No performance analysis or recommendation for higher values
is provided.

**Validation:** **VALIDATED.** The C++ code confirms:
- Both parameters default to 1 (from `BaseO3CPUParams`)
- The check at [fetch.cc:1341-1342](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1341-L1342) enforces both limits
- With `maxFTPerCycle = 1`, only one FTQ entry can be consumed per cycle, limiting effective bandwidth to 1 instruction/cycle for single-instruction basic blocks
- These parameters affect FTQ consumption bandwidth

**Change:** Added performance note in Section 2.23 documenting the throughput
implications of the default values and recommending `maxFTPerCycle ≥ 2` and
`maxTakenPredPerCycle ≥ 2` for high-throughput implementations,
with tradeoff analysis.

### MINOR FETCH-M8: ITLB stale-check pipeline timing not explicit

**Source:** MM review

**Issue:** The ITLB three-way stale-check mechanism is correct but the timing
of when each check is performed should be more explicit.

**Validation:** **VALIDATED.** The C++ code confirms:
- The stale check is in `finishTranslation()` at [fetch.cc:588-593](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L588-L593)
- The callback can fire asynchronously (between cycles or during a cycle)
- The three conditions cover: status change, request pointer mismatch, and virtual address mismatch
- Each condition corresponds to a specific stale scenario (squash, superseded request)

**Change:** Added "Stale-check pipeline timing" subsection in Section 2.3
documenting when each check is performed relative to the `tick()` cycle,
covering before-tick, during-tick, post-squash, and post-superseding-request
scenarios. Added HW mapping to combinational comparison logic.

### MINOR FETCH-M9: Variable-width ISA 2-cycle pipelined decoder option not elaborated

**Source:** DS review, MM review

**Issue:** The decoder interface mentions 1–2 cycle latency but does not
elaborate on the 2-cycle pipelined decoder option for variable-width ISAs.

**Validation:** **VALIDATED.** The C++ code confirms:
- The decoder accumulates bytes via `moreBytes()` until `instReady()` returns true
- For variable-width ISAs, multiple `moreBytes()` calls may be needed
- The spec's decoder interface table lists `dec_latency` as "1 cycle" typical, "1–2 cycles for variable-width" but provides no further detail
- A 2-cycle pipelined decoder is a valid hardware optimization for complex ISAs

**Change:** Added "Variable-width ISA decoder pipelining" subsection in
Section 2.4 with a comparison table of single-cycle vs. two-cycle pipelined
decoder options, including latency, throughput, and pipeline integration
details.

### MINOR FETCH-M10: `inRom` interaction with fetch loop termination not explicit

**Source:** MM review

**Issue:** The `inRom` handling does not explicitly state how ROM micro-ops
interact with the `numInst < fetchWidth` loop termination condition.

**Validation:** **VALIDATED.** The C++ code confirms:
- ROM micro-ops increment `numInst` via `buildInst()` at [fetch.cc:1276-1280](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1276-L1280)
- The `numInst < fetchWidth` condition applies equally to ROM and non-ROM instructions
- `curMacroop` is preserved across cycles via `macroop[tid]` at [fetch.cc:1383](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1383)
- `fetchQueue[tid].size() >= fetchQueueSize` also terminates the loop during ROM sequences

**Change:** Added "`inRom` and fetch loop termination" note in Section 2.14
documenting that ROM micro-ops count against `fetchWidth` and `fetchQueueSize`
exactly like normal instructions, with source references.

### MINOR FETCH-M11: Macro-op/ROM FSM impact not explicit

**Source:** MM review

**Issue:** The macro-op and ROM micro-op handling is documented but the FSM
impact (state transitions when entering/leaving a macro-op) could be more
explicit.

**Validation:** **VALIDATED.** The C++ code confirms:
- During macro-op/ROM extraction, the thread stays in `Running` state
- No FSM transitions occur during the inner `do` loop
- FSM transitions only happen on: loop termination (stay `Running`), squash
  (→ `Squashing`), quiesce (→ `QuiescePending`), or new I-cache miss
  (→ `ItlbWait`/`IcacheWaitResponse`)
- The `doSquash()` function clears `macroop[tid]` and resets the decoder,
  properly handling mid-sequence squashes

**Change:** Added "FSM behavior during macro-op/ROM sequences" note in
Section 2.14 documenting that macro-op/ROM extraction is a within-cycle loop
iteration (not an FSM state transition), with a list of conditions that do
cause FSM transitions during sequences.

### MINOR FETCH-M12: Fetch queue drain pseudo-random hardware cost

**Source:** DS review

**Issue:** The fetch queue drain uses a pseudo-random number generator to
select the starting thread each cycle, which has non-trivial hardware cost.

**Validation:** **VALIDATED.** The C++ code confirms:
- `rng->random<uint8_t>(0, activeThreads->size() - 1)` at [fetch.cc:884-885](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L884-L885)
- This is a fairness mechanism, not a correctness requirement
- Simpler alternatives (rotating priority, fixed round-robin) provide adequate fairness

**Change:** Added "HW note on drain randomization" in Section 2.7 documenting
the PRNG usage and listing simpler hardware alternatives (rotating priority,
oldest-first, fixed round-robin) with tradeoffs.

### MINOR FETCH-M13: DynInst fields cross-reference with Decode spec

**Source:** MM review

**Issue:** The `fd_insts` DynInst field set should be cross-referenced with
the Decode spec's `dr_insts` field set to ensure consistency.

**Validation:** **VALIDATED.** The Decode Block Spec (Section 4.2) confirms:
- `dr_insts` mirrors `fd_insts` with two exceptions: `decodeTick` omitted
  (software-only), `setCanIssue()` implicit (captured by Rename)
- No new DynInst fields are added by Decode
- Field widths must be consistent between `fd_insts` and `dr_insts`

**Change:** Added cross-reference note in Section 3.3 documenting the
relationship between `fd_insts` and `dr_insts`, the two exceptions, and the
requirement for consistent field widths.

### MINOR FETCH-M14: `fetchOffset`/`blkOffset` cross-references with FTQ spec

**Source:** MM review

**Issue:** The `pcOffset`/`blkOffset`/`fetchOffset` cross-references with
the FTQ spec should be made explicit.

**Validation:** **VALIDATED.** The `fetchOffset` and `blkOffset` calculations
depend on FTQ fetch target boundaries (`start_pc`/`end_pc`), and FTQ entry
transitions affect when these values are recalculated.

**Change:** Added cross-reference notes in Section 2.17 (for `fetchOffset`)
and Section 2.18 (for `blkOffset`) documenting the dependency on FTQ fetch
target range fields and the FTQ block spec section that defines them.

### SIGNIFICANT FETCH-S4: `bac_resteer` signal naming mismatch with top-level spec

**Source:** Kimi review

**Issue:** The block spec Section 3.7 uses `bc_fetch_squash`/`bc_fetch_next_pc`
naming (backward bus convention), while the top-level spec Section 3.3.22a
uses `bac_resteer_req_valid`/`bac_resteer_req_pc` (dedicated bundle convention).
No mapping between the two naming schemes is provided, creating confusion for
implementers.

**Validation:** **VALIDATED.** The C++ code confirms:
- `bacResteer()` writes `toBAC->fetchInfo[tid].squash` and `toBAC->fetchInfo[tid].nextPC` at [fetch.cc:766-767](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L766-L767)
- BAC reads from wire `-fetchToBacDelay` at [bac.cc:120](file:///home/cp/gem5/src/cpu/o3/bac.cc#L120)
- The top-level spec's dedicated bundle adds `bac_resteer_req_tid`, `bac_resteer_req_invalidate_ftq`, and `bac_resteer_ack` signals not present in the backward bus model

**Change:** Added a signal mapping table in Section 3.7 showing the
correspondence between block spec backward bus signals and top-level spec
dedicated bundle signals, with notes on the additional signals in the
dedicated bundle model.

### SIGNIFICANT FETCH-S5: `updatePC()` internal interface not in interface section

**Source:** DS review (Recommendation 7), GLM review (Section 2.5)

**Issue:** The `bac->updatePC()` combinational interface is documented in the
pipeline decomposition (Section 2.21, F5 stage) and in Section 2.9, but not
listed as a formal signal interface in Section 3 (Interfaces).

**Validation:** **VALIDATED.** The C++ code confirms:
- `bac->updatePC()` is called per instruction at [fetch.cc:1291](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1291)
- It is a same-cycle combinational call within the Fetch stage boundary
- The call encapsulates BPU lookup and PC advancement, returning a taken/not-taken prediction

**Change:** Added Section 3.9 "Internal Interface: Fetch → BAC (`bac->updatePC()`)"
with a signal table documenting the combinational interface signals
(`updatepc_inst`, `updatepc_pred_taken`, `updatepc_next_pc`), timing
classification, and a HW Design Note on the combinational path and
pipelining considerations. Updated Table of Contents.

### MEDIUM FETCH-M15: `fetchToBacDelay` missing from Design Parameters table

**Source:** Kimi review

**Issue:** The `fetchToBacDelay` parameter is not listed in Section 6 (Design
Parameters), even though it is referenced throughout the spec (Sections 2.9,
3.6a, 4.5) and defined in the C++ code.

**Validation:** **VALIDATED.** The C++ code confirms:
- `fetchToBacDelay` is defined in [BaseO3CPU.py:81](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L81) with default value 1 cycle
- BAC reads from wire `-fetchToBacDelay` at [bac.cc:120](file:///home/cp/gem5/src/cpu/o3/bac.cc#L120)
- The parameter is declared in [bac.hh:383](file:///home/cp/gem5/src/cpu/o3/bac.hh#L383)

**Change:** Added `fetchToBacDelay` to the Design Parameters table in Section 6
with default value, description, and source references.

### MEDIUM FETCH-M16: Top-level spec `fd_insts` field table incomplete

**Source:** Kimi review (S1), DS review (Section 6.2 item 2)

**Issue:** The top-level spec's `fd_insts` table (Section 3.4.1) lists only
10 of the 19 fields defined in this block spec's Section 3.3. The missing
fields are all set by Fetch and needed for correct pipeline operation.

**Validation:** **VALIDATED.** The C++ code confirms:
- `buildInst()` at [fetch.cc:1005-1055](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1005-L1055) sets all 19 fields
- The missing fields include `fault`, `not_an_inst`, `cur_macroop`, `is_delayed_commit`, `is_last_microop`, `micro_pc`, `pred_targ`, `fetch_tick`
- These fields are consumed by downstream stages (Decode, Rename, IEW, Commit)

**Change:** Added a cross-reference note in Section 3.3 documenting the
discrepancy with the top-level spec, listing the missing fields, and stating
that this block spec is the authoritative source for the complete field set.
The top-level spec's `fd_insts` table (Section 3.4.1) has since been updated
to include the 6 previously missing fields (`fd_inst_not_an_inst`,
`fd_inst_cur_macroop`, `fd_inst_is_delayed_commit`, `fd_inst_is_last_microop`,
`fd_inst_micro_pc`, `fd_inst_pred_targ`).

### MINOR FETCH-M17: Missing `itlb_resp_ready` signal in ITLB interface

**Source:** GLM review (R12)

**Issue:** The ITLB response interface (Section 3.4) lacks a `ready` signal
from Fetch. While the C++ code always accepts ITLB responses (stale ones are
discarded), a hardware implementation may benefit from a ready signal for
clock gating or power management.

**Validation:** **VALIDATED.** The C++ code confirms:
- `finishTranslation()` always processes the ITLB callback (stale results are discarded by the three-way check)
- There is no back-pressure mechanism from Fetch to the ITLB in gem5
- A hardware `ready` signal would allow Fetch to hold off ITLB responses during squash processing

**Change:** Added `itlb_resp_ready` signal to the ITLB → Fetch response table
in Section 3.4 with description noting gem5 always accepts but hardware may
deassert for clock gating.

### MINOR FETCH-M18: Explicit fetchQueue drain priority specification missing

**Source:** GLM review (R13)

**Issue:** Section 2.7 describes the round-robin drain with random starting
thread but does not explicitly state the drain priority policy as a design
parameter or provide alternatives.

**Validation:** **VALIDATED.** The C++ code confirms:
- `rng->random<uint8_t>(0, activeThreads->size() - 1)` at [fetch.cc:884-885](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L884-L885)
- This is a fairness mechanism, not a correctness requirement
- Multiple hardware alternatives exist with different cost/fairness tradeoffs

**Change:** Added "Drain priority policy" subsection in Section 2.7 with a
table of four alternative policies (random-start round-robin, rotating
priority, oldest-first, fixed round-robin), their hardware costs, and
fairness characteristics. Noted that the policy should be a design parameter.

### Normative FETCH-N1: `IcacheAccessComplete` single-phase FSM update

**Source:** GLM review (R2), DS review (Section 6.2 item 3)

**Issue:** The spec previously recommended single-phase FSM update as a "HW
recommendation," allowing implementers to choose the two-phase approach which
creates a timing hazard. This should be a normative requirement.

**Validation:** **VALIDATED.** The two-phase update hazard is confirmed in the
C++ code (Section 5.2, FETCH-S1). The single-phase approach adds 1 cycle of
latency but eliminates the hazard.

**Change:** Updated Section 5.2 (IcacheAccessComplete transition row) from
"HW recommendation" to "Normative requirement: Hardware implementations MUST
use a single-phase FSM update."

### Normative FETCH-N2: Per-thread `cacheBlocked` as SMT requirement

**Source:** GLM review (R7), DS review (Section 5)

**Issue:** The spec previously presented per-thread `cacheBlocked[tid]` as a
"recommended approach." For SMT configurations, this should be a normative
requirement.

**Validation:** **VALIDATED.** The global `cacheBlocked` flag serializes all
SMT threads and negates latency-hiding benefits. gem5 marks
`decoupledFrontEnd && numThreads > 1` as fatal.

**Change:** Updated Section 2.2 (HW Design Note) from "recommended approach"
to "Normative requirement: Hardware implementations supporting SMT
(`numThreads > 1`) MUST use per-thread miss tracking."

### MINOR FETCH-M19: `fromRename` wire and `renameToFetchDelay` are dead code

**Source:** Kimi review (Section 7.1), MM review (Section 3.6)

**Issue:** The `fromRename` TimeBuffer wire is allocated at [fetch.hh:405-406]
and `renameToFetchDelay` is declared at [fetch.hh:464], but Fetch never reads
any signals from the `fromRename` wire. This is dead code that should be
documented and removed in hardware.

**Validation:** **VALIDATED.** The C++ code confirms:
- `fromRename` wire is allocated in `setTimeBuffer()` at [fetch.cc:248]
- No code in `fetch.cc` reads from `fromRename`
- `checkSignalsAndUpdate()` at [fetch.cc:919-1002] only processes `fromDecode` and `fromCommit` signals
- Rename back-pressure propagates indirectly: Rename stalls → Decode stalls → `decodeBlock` to Fetch

**Change:** Added `fromRename` wire to Section 7.1 (Dead Code Omissions table).
Added `renameToFetchDelay` / `fromRename` wire to Section 7.2 (Structural
Differences table) with HW recommendation to set `renameToFetchDelay = 0` and
omit the wire. Updated Section 6 (Design Parameters) `renameToFetchDelay`
entry with dead wire note and HW recommendation.

### MINOR FETCH-M20: `priorityList.push_back(tid)` commented out in `clearStates()`

**Source:** Kimi review (Section 7.4), MM review

**Issue:** In `clearStates()` at [fetch.cc:310-311], the
`priorityList.push_back(tid)` call is commented out with a TODO comment.
When a thread is activated via `clearStates(tid)`, it is not added to the SMT
priority list, which can cause the thread to be skipped by
`getFetchingThread()`.

**Validation:** **VALIDATED.** The C++ code confirms:
- `priorityList.push_back(tid)` is commented out at [fetch.cc:310-311]
- The TODO comment reads: "not sure what to do with priorityList for now"
- `resetStage()` at [fetch.cc:328] calls `priorityList.clear()` but does not re-add threads
- A hardware implementation must always add the activated thread to the priority list

**Change:** Added `priorityList.push_back(tid)` to Section 7.1 (Dead Code
Omissions table) with HW impact note.

### MINOR FETCH-M21: `numInst` is a global per-cycle budget across all threads

**Source:** MM review (Section 2.1)

**Issue:** `numInst` is a single global counter shared across all threads
fetched in a cycle. The `fetchWidth` limit is a total per-cycle budget, not
per-thread. This is not explicitly documented.

**Validation:** **VALIDATED.** The C++ code confirms:
- `numInst` is declared as a class member (not per-thread) at [fetch.hh:525]
- It is reset to 0 at the start and end of `tick()` at [fetch.cc:825] and [fetch.cc:915]
- Each `fetch()` call increments `numInst` for the selected thread
- The total across all `numFetchingThreads` iterations is capped at `fetchWidth`

**Change:** Updated Section 2.8 (loop termination table) `numInst >= fetchWidth`
entry to clarify that `numInst` is a global counter and `fetchWidth` is a
total per-cycle budget. Added `numInst` global counter to Section 7.2
(Structural Differences table).

### MINOR FETCH-M22: `checkSignalsAndUpdate()` strict priority order not documented

**Source:** MM review (Section 2.2), Kimi review

**Issue:** The `checkSignalsAndUpdate()` function evaluates backward bus
signals in a strict priority order (7 levels), but this priority chain was
not explicitly documented in the spec.

**Validation:** **VALIDATED.** The C++ code at [fetch.cc:919-1002] confirms
the strict priority order: (1) decode block/unblock, (2) commit squash,
(3) commit trap pending, (4) decode squash, (5) drain stall check,
(6) blocked/squashing → running, (7) FtqWait → running. Each level returns
immediately on match, preventing lower-priority checks from executing.

**Change:** Added `checkSignalsAndUpdate()` priority order table to Section
2.11 (Squash Handling) with 7-level priority enumeration, source column,
and notes on commit-vs-decode squash priority and decode block/unblock
processing order.

### MINOR FETCH-M23: PC update ordering within inner loop not documented

**Source:** MM review (Section 2.3)

**Issue:** The exact ordering of `set(next_pc, this_pc)`,
`bac->updatePC()`, and `set(this_pc, *next_pc)` within the inner fetch loop
is critical for hardware implementation but was not explicitly documented.

**Validation:** **VALIDATED.** The C++ code at [fetch.cc:1284-1305] confirms
the ordering: (1) `set(next_pc, this_pc)`, (2) `predictedBranch |=
this_pc.branching()`, (3) `predictedBranch |= bac->updatePC(instruction,
*next_pc, curFT)`, (4) `newMacro |= this_pc.instAddr() !=
next_pc->instAddr()`, (5) `set(this_pc, *next_pc)`. `bac->updatePC()` reads
the pre-update PC values and may modify `*next_pc`; the result is committed
by step 5.

**Change:** Added "PC update ordering within the inner loop" note to Section
2.8 documenting the exact 5-step sequence with C++ references and HW
implementation requirement.

### MINOR FETCH-M24: `recvReqRetry()` same-cycle retry path not documented

**Source:** MM review (Section 2.7)

**Issue:** `recvReqRetry()` re-sends `retryPkt` in the same cycle the retry
signal arrives from the I-cache. This same-cycle path must be supported in
hardware but was not explicitly documented.

**Validation:** **VALIDATED.** The C++ code at [fetch.cc:1402-1432] confirms
that `recvReqRetry()` immediately re-sends the saved packet via
`sendTimingReq()` in the same callback invocation.

**Change:** Added "Same-cycle retry path" note to Section 2.22 (I-Cache NACK
path timeline) documenting the same-cycle retry requirement with C++ reference.

### MINOR FETCH-M25: `isDrained()` full check conditions not detailed

**Source:** MM review (Section 2.15)

**Issue:** The spec mentioned `isDrained()` briefly but did not detail all
conditions checked. A hardware implementation needs the complete list.

**Validation:** **VALIDATED.** The C++ code at [fetch.cc:422-450] confirms
7 conditions: (1) all fetchQueue empty, (2) all threads Idle or Blocked+drain,
(3) retryPkt == NULL, (4) cacheBlocked == false, (5) interruptPending == false,
(6) all memReq[tid] == NULL, (7) finishTranslationEvent not scheduled.

**Change:** Updated Section 2.19 (Drain Stall Mechanism) `isDrained()` entry
with the complete 7-condition checklist and HW mapping
(`fault_pending_valid[tid] == 0` replaces condition 7).

### MINOR FETCH-M26: Sub-cache-line fetch buffer management options not documented

**Source:** Kimi review (Section 2.2)

**Issue:** When `fetchBufferSize < cacheBlkSize`, gem5 issues separate
I-cache requests for each `fetchBufferSize`-aligned segment. A hardware
implementation could instead buffer the full cache line. This design choice
was not documented.

**Validation:** **VALIDATED.** The C++ code confirms:
- Request size is `fetchBufferSize` bytes at [fetch.cc:561]
- Response data buffer is `fetchBufferSize` bytes at [fetch.cc:612]
- The constraint `cacheBlkSize % fetchBufferSize == 0` at [fetch.cc:152-154]
  ensures segments fall within cache line boundaries

**Change:** Added "Sub-cache-line fetch buffer management" entry to Section
7.2 (Structural Differences table) documenting the two HW options
(segment-by-segment vs. full cache line buffering) with tradeoffs.

### MINOR FETCH-M27: `lastIcacheStall` and `delayedCommit` role not fully documented

**Source:** DS review

**Issue:** `lastIcacheStall[tid]` is statistics-only and `delayedCommit[tid]`
gates interrupt handling, but these were not documented in the dead code or
functional descriptions.

**Validation:** **VALIDATED.** The C++ code confirms:
- `lastIcacheStall[tid]` at [fetch.hh:530] is only used for statistics
  (`fetchStats.icacheStallCycles` computation)
- `delayedCommit[tid]` gates `checkInterrupt()` at [fetch.cc:1146] and is set
  conservatively to `true` during squash at [fetch.cc:749]

**Change:** Added `lastIcacheStall[tid]` to Section 7.1 (Dead Code Omissions
table) as statistics-only. Updated Section 2.5 (buildInst step 7) to explain
the `delayedCommit` interrupt-gating role and its conservative setting during
squash recovery.

### LOW FETCH-R1: `fd_insts` field list gap in top-level spec

**Source:** DS review, GLM review

**Issue:** The top-level spec's §3.4.1 lists only 10 of the 19 fields set by
Fetch. The block spec correctly identifies this gap in §3.3's cross-reference
note.

**Validation:** RESOLVED. The top-level spec's `fd_insts` table (Section 3.4.1)
has been updated to include the union of fields from both the original top-level
spec and this block spec. The 6 previously missing fields (`fd_inst_not_an_inst`,
`fd_inst_cur_macroop`, `fd_inst_is_delayed_commit`, `fd_inst_is_last_microop`,
`fd_inst_micro_pc`, `fd_inst_pred_targ`) have been added. This block spec
remains the authoritative source for the complete field set.

**Change:** Updated the cross-reference note in Section 3.3 to reflect that
the top-level spec now includes the complete union of fields.

### LOW FETCH-R2: Fetch buffer sizing example

**Source:** DS review, GLM review

**Issue:** The spec correctly documents the constraint `cacheBlkSize %
fetchBufferSize == 0` and `fetchBufferSize ≤ cacheBlkSize`, but the
relationship between these parameters and `instSize` could benefit from a
concrete numerical example.

**Validation:** VALID. The C++ code confirms:
- `fetchBufferSize` is set from params at [fetch.cc:130]
- `cacheBlkSize` is set from `cpu->cacheLineSize()` at [fetch.cc:129]
- `instSize` is `decoder->moreBytesSize()` at [fetch.cc:183]
- `numInsts = fetchBufferSize / instSize` at [fetch.cc:1187]
- The constraint `cacheBlkSize % fetchBufferSize == 0` at [fetch.cc:152-154]
- No concrete numerical example existed in the spec

**Change:** Added concrete numerical examples in Section 2.2 (after the
sub-cache-line fetch buffer management HW Design Note) showing parameter
relationships for two representative ISA configurations: RISC-V (64B cache
line, 16B fetch buffer, 4B instSize) and x86 (64B cache line, 16B fetch
buffer, 1B instSize), including computed `numInsts`, segments per cache line,
and instructions per segment.

### LOW FETCH-R3: FetchQueue SRAM microarchitecture

**Source:** DS review, GLM review

**Issue:** The spec correctly identifies the need for a per-thread FIFO buffer
but doesn't discuss the microarchitectural implementation (SRAM vs. register
file, read/write pointer management, multi-port requirements for simultaneous
enqueue during fetch loop and dequeue during drain).

**Validation:** VALID. The C++ code uses `std::deque<DynInstPtr>` at
[fetch.cc:1045] with no SRAM-level guidance. The spec's Section 2.7 mentions
"sized FIFO buffer" and "typical values: 8–16 entries per thread" but provides
no SRAM vs. register-file guidance, port requirements, or squash-clear
mechanism.

**Change:** Added "SRAM microarchitecture" paragraph in Section 2.7 with:
register-file vs. SRAM guidance based on depth, dual-port requirements for
simultaneous enqueue/dequeue, maximum simultaneous operations per cycle
(`numFetchingThreads` enqueues + `decodeWidth` dequeues), and squash-clear
mechanism (synchronous head/tail pointer reset).

### LOW FETCH-R4: Multi-thread interleaving with `numFetchingThreads > 1`

**Source:** DS review, GLM review

**Issue:** The spec correctly documents that `fetch()` is called
`numFetchingThreads` times per cycle and `numInst` is a global counter, but
the sequential interleaving of instruction extraction across threads is not
fully detailed.

**Validation:** VALID. The C++ code at [fetch.cc:850-854] confirms that
`fetch()` is called in a sequential loop — thread 0's `fetch()` completes its
full inner loop before thread 1's `fetch()` begins. The global `numInst`
counter accumulates across sequential calls, making `fetchWidth` a total
budget. The spec's Section 2.8 mentioned the global counter but did not
explicitly state the sequential execution order.

**Change:** Updated Section 2.8 (loop termination table, `numInst >=
fetchWidth` entry) to explicitly document sequential thread interleaving:
threads are fetched sequentially within a cycle, `fetchWidth` is a total
budget, and if thread 0 uses the full budget, thread 1 gets no instructions.
Added hardware implementation note about single vs. parallel datapath
implications.

### LOW FETCH-R5: FTQ bandwidth parameter interaction

**Source:** DS review, GLM review

**Issue:** The spec correctly documents `maxFTPerCycle` and
`maxTakenPredPerCycle` as per-cycle limits and the single-entry FTQ read
interface, but the interaction when `maxFTPerCycle > 1` with a single-entry
read port is not explored.

**Validation:** VALID. The C++ code confirms:
- `ftq->readHead(tid)` returns a single `FetchTargetPtr` at [fetch.cc:1097]
- `ftq->popHead(tid)` advances the head pointer at [fetch.cc:1340]
- With `maxFTPerCycle > 1`, Fetch would need to `popHead()` → check response
  → conditionally `readHead()` within the same cycle, or pipeline this across
  cycles
- The spec did not discuss the FTQ read port bandwidth implications

**Change:** Added "FTQ read port bandwidth implication for `maxFTPerCycle > 1`"
note in Section 2.23 documenting two hardware implementation options: (a)
multi-cycle FTQ access (pipelining popHead and readHead across consecutive
cycles, simpler SRAM but adds pipeline depth), and (b) multi-entry FTQ read
port (matching the top-level spec's `ftq_entries[MaxWidth]` model, no
additional latency but higher SRAM complexity). Noted that `maxFTPerCycle = 1`
(the default) requires neither.

### LOW FETCH-R6: FSM transition table clarity for `IcacheAccessComplete`

**Source:** DS review, GLM review

**Issue:** The FSM transition table's "Next State" column shows `Running` for
the `IcacheAccessComplete` transition without indicating the transient nature
of `IcacheAccessComplete`. The normative requirement FETCH-N1 already covers
this well, but a visual indicator would aid readability.

**Validation:** VALID. The spec already has the FETCH-N1 normative requirement
and a thorough text explanation in Section 5.2. However, the "Next State"
column simply shows `Running` without any visual distinction for this transient
state, which could mislead implementers into thinking the transition is
immediate rather than deferred to the next cycle boundary.

**Change:** Updated the `IcacheAccessComplete` transition row in Section 5.2
to use `Running*` notation (with asterisk) in the "Next State" column, and
added a visual indicator explanation: `Running*` indicates that
`IcacheAccessComplete` is a transient state that resolves to `Running` within
the same cycle (in gem5) or at the next cycle boundary (in the single-phase
hardware FSM per FETCH-N1).

### MINOR FETCH-M28: `pipelineIcacheAddr` variable name error

**Source:** DS review (DS-FCH-1), GLM review (S1, S2)

**Issue:** Section 5.4 uses `pipelineIcacheAddr[tid]` with reference
`fetch.cc:457`. The correct variable name is `issuePipelinedIfetch[tid]`
at [fetch.hh:540](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L540), and the
reference `fetch.cc:457` does not correspond to any relevant line.

**Validation:** **VALIDATED.** The C++ code confirms:
- `issuePipelinedIfetch[MaxThreads]` is declared at [fetch.hh:540]
- `pipelineIcacheAddr` does not exist in the codebase
- The variable is reset in `clearStates()` at [fetch.cc:325]

**Change:** Fixed variable name from `pipelineIcacheAddr[tid]` to
`issuePipelinedIfetch[tid]` in Section 5.4 (reset state table) and
Section 5.2 (clearStates description). Updated reference to `fetch.hh:540`.

### MINOR FETCH-M29: `numInst` global counter semantics buried in table cell

**Source:** DS review (DS-FCH-2)

**Issue:** The `numInst >= fetchWidth` table cell in Section 2.8 contained a
long explanation of `numInst` as a global budget across all threads. This
important semantic detail was buried in a table cell and hard to find.

**Validation:** **VALIDATED.** The content was accurate but poorly structured.

**Change:** Extracted the `numInst` global counter semantics into a standalone
blockquote paragraph before the loop termination table in Section 2.8, with
the table cell simplified to "Fetch bandwidth limit reached for this cycle."

### MINOR FETCH-M30: Per-thread quiesce wake SMT interaction not explicit

**Source:** DS review (DS-FCH-3)

**Issue:** Section 2.19 documents the C++ limitation of `wakeFromQuiesce()`
hardcoding thread 0, but does not explicitly state that other threads can
still fetch when one thread is in `QuiescePending`, or that a hardware
implementation must support per-thread quiesce wake.

**Validation:** **VALIDATED.** The C++ code confirms:
- `wakeFromQuiesce()` at [fetch.cc:475] only handles thread 0
- `fetchStatus[tid]` is per-thread, so `QuiescePending` on one thread does
  not affect other threads' fetch operation
- A hardware implementation must support `wakeFromQuiesce(tid)` for any thread

**Change:** Added explicit SMT interaction note in Section 2.19: when one
thread is in `QuiescePending`, other threads can still fetch normally. Added
normative requirement that hardware must support per-thread quiesce wake.

### MINOR FETCH-M31: Per-thread `interruptPending`/`delayedCommit` interaction not explicit

**Source:** DS review (DS-FCH-4)

**Issue:** The spec documents `bc_interrupt_pending` and `delayedCommit[tid]`
separately but does not explicitly state that the per-thread interrupt signal
must be gated by the per-thread `delayedCommit` flag.

**Validation:** **VALIDATED.** The C++ code confirms:
- `delayedCommit[tid]` gates `checkInterrupt()` at [fetch.cc:1146]
- Both signals are per-thread in the spec's SMT improvement
- The interaction must be explicitly stated for hardware implementers

**Change:** Added per-thread `delayedCommit` interaction note to the
`bc_interrupt_pending` signal description in Section 3.6.

### MINOR FETCH-M32: `fromRename` dead code not explicitly stated in Section 3.6

**Source:** DS review (DS-FCH-5)

**Issue:** Section 3.6 mentions the `fromRename` wire exists but does not
explicitly label it as dead code that should be omitted in hardware. The
dead code identification is in Section 7.1/7.2 but not cross-referenced from
Section 3.6.

**Validation:** **VALIDATED.** The C++ code confirms `fromRename` is never
read by Fetch ([fetch.hh:405-406]).

**Change:** Added explicit "dead code" label and cross-reference to
Section 7.1/7.2 in the "No Rename→Fetch stall" note in Section 3.6.

### MINOR FETCH-M33: Section 3.6a non-standard numbering

**Source:** DS review (DS-FCH-9), GLM review (M8)

**Issue:** Section 3.6a uses non-standard numbering. Should be renumbered
to 3.7, with subsequent sections shifted (3.7→3.8, 3.8→3.9).

**Validation:** **VALIDATED.** Non-standard numbering can confuse readers.

**Change:** Renumbered Section 3.6a → 3.7, 3.7 → 3.8, 3.8 → 3.9. Updated
cross-references in Section 8.

### MINOR FETCH-M34: `fd_size` optionality needs stronger recommendation

**Source:** DS review (DS-FCH-10)

**Issue:** `fd_size` is marked as optional but the spec does not provide
guidance on when to include vs. omit it.

**Validation:** **VALIDATED.** The `fd_valid[]` popcount is the alternative,
and its critical path impact depends on the Decode stage's input processing.

**Change:** Added recommendation in Section 3.2: include `fd_size` if the
`fd_valid[]` popcount computation is on the critical path of Decode's input
processing; otherwise, omit it.

### MINOR FETCH-M35: Concrete I-cache hit latency example missing

**Source:** DS review (DS-FCH-11), GLM review (M7)

**Issue:** Section 4.1 says "1–3 cycles" but does not provide a concrete
example with total latency from request to instruction extraction.

**Validation:** **VALIDATED.** The pipeline diagram in Section 4.1a shows
the multi-cycle access pipeline but does not provide a concrete numerical
example with cycle-by-cycle breakdown.

**Change:** Added concrete I-cache hit latency example in Section 4.1 with
cycle-by-cycle breakdown for L1I hit latency = 2 cycles, showing total
3-cycle latency from request to first instruction extraction.

### MINOR FETCH-M36: `bac->updatePC()` critical path budget not analyzed

**Source:** DS review (DS-FCH-12), GLM review (S3)

**Issue:** Section 3.9 identifies `bac->updatePC()` as combinational but
does not provide a critical path budget or concrete recommendation for
when to pipeline it.

**Validation:** **VALIDATED.** The combinational path includes BPU tag match
and way selection, which can be a critical path bottleneck for large BTBs.

**Change:** Added critical path budget recommendation in Section 3.9:
300–400 ps budget for 1 GHz design, with guidance on when to pipeline
(BTB > 4 ways or large tag array).

### MINOR FETCH-M37: `fetchBuffer[tid]` SRAM port requirements not discussed

**Source:** DS review (DS-FCH-13), GLM review (S4)

**Issue:** Section 2.7 discusses fetchQueue SRAM but not `fetchBuffer[tid]`
SRAM port requirements.

**Validation:** **VALIDATED.** The `fetchBuffer[tid]` has different port
requirements than the fetchQueue (simpler: 1 read + 1 write per thread per
cycle, no simultaneous read/write hazard).

**Change:** Added `fetchBuffer[tid]` SRAM port requirements paragraph in
Section 2.7 after the fetchQueue SRAM section, covering write/read ports,
register file vs. SRAM guidance, and no simultaneous read/write hazard.

### MEDIUM FETCH-M38: Fetch loop iteration model underspecified

**Source:** DS review (DS-FCH-14)

**Issue:** Section 2.21 mentions the iteration model but does not provide
concrete recommendations for different `fetchWidth` values or model the
micro-op sequencer as a separate HW component.

**Validation:** **VALIDATED.** The C++ code has a `do` loop for micro-op
extraction and a `while` loop for instruction extraction, but the HW mapping
is only described at a high level.

**Change:** Added concrete iteration model recommendations table in
Section 2.21 for `fetchWidth` = 1, 2–4, 6–8. Added micro-op sequencer
specification (input, output, state, termination, HW cost). Added
time-multiplexed alternative description.

### MINOR FETCH-M39: I-cache request size optimization lacks clear recommendation

**Source:** DS review (DS-FCH-15), GLM review (M5, S7)

**Issue:** Section 2.2 presents segment-by-segment and full cache line
buffering as equal trade-offs without a normative recommendation.

**Validation:** **VALIDATED.** Full cache line buffering is clearly superior
for hardware implementations (eliminates redundant I-cache requests, modest
area cost).

**Change:** Added normative recommendation in Section 2.2: full cache line
buffering is the preferred HW approach, with area cost justification.

### MINOR FETCH-M40: Interrupt handling in non-FullSystem mode not specified

**Source:** DS review (DS-FCH-16), GLM review (M6, S5)

**Issue:** The spec notes `interruptPending` is only read in FullSystem mode
but does not specify what happens in SE (non-FullSystem) mode.

**Validation:** **VALIDATED.** In gem5, `interruptPending` is only checked
when `FullSystem` is true ([fetch.cc:841]). In SE mode, the signal is
irrelevant.

**Change:** Added note in Section 3.6 (`bc_interrupt_pending` signal
description): in non-FullSystem (syscall emulation) mode, this signal is
ignored and can be tied to 0.

### MINOR FETCH-M41: `priorityList` thread activation gap needs normative requirement

**Source:** DS review (DS-FCH-17), GLM review (M4, S6)

**Issue:** Section 7.1 notes the commented-out `push_back` but does not
provide a normative requirement in the main functional description.

**Validation:** **VALIDATED.** The C++ code confirms `priorityList.push_back(tid)`
is commented out at [fetch.cc:310-311], which can cause thread starvation.

**Change:** Added normative requirement in Section 2.10 (SMT Fetch Policy):
thread activation must update the priority arbiter. Added explicit statement
that failure to do so results in thread starvation.

### MINOR FETCH-M42: Excessive `cacheBlocked` redundancy across sections

**Source:** GLM review (M1)

**Issue:** The `cacheBlocked` topic is discussed in 6+ sections with
significant overlap, making it hard to identify the primary reference.
Cross-references to Section 2.2 have been added in secondary sections.

**Validation:** **PARTIALLY VALIDATED.** Each section provides
context-specific details relevant to its topic (squash handling, I-cache
interface, FSM transitions, etc.). Complete elimination of redundancy would
lose context. Cross-references to the primary section (2.2) have been added
to improve navigability.

**Change:** Added cross-references to Section 2.2 in secondary sections
(2.5 step 6, 2.20 step 6, 3.6 I-cache interface table) pointing readers
to the primary `cacheBlocked` semantics and per-thread deviation discussion.

### MINOR FETCH-M43: `updatePC()` pipelining impact on fetch loop not analyzed

**Source:** DS review (Recommendation 3), GLM review (Section 1.9 MEDIUM finding)

**Issue:** Section 3.9 mentions the critical path budget and pipelining
consideration for `bac->updatePC()`, but does not explicitly discuss the
impact of pipelining `updatePC()` to 2 cycles on the fetch loop behavior —
specifically, the delayed `predictedBranch` detection and increased branch
misprediction penalty.

**Validation:** **VALIDATED.** The C++ code confirms:
- `predictedBranch |= bac->updatePC(instruction, *next_pc, curFT)` at
  [fetch.cc:1291](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1291) is
  evaluated within the same iteration
- If `updatePC()` is pipelined to 2 cycles, the `predictedBranch` flag
  would be delayed by 1 cycle, allowing up to `fetchWidth` additional
  instructions to be fetched on a mispredicted path
- The branch misprediction penalty increases by 1 cycle

**Change:** Added "Impact of pipelining `updatePC()` on the fetch loop"
paragraph in Section 3.9 (HW Design Note) documenting the delayed
`predictedBranch` detection, increased misprediction penalty, and the
need for a prediction-valid pipeline register.

### MINOR FETCH-M44: `processCacheCompletion()` behavior for `IcacheWaitRetry` not explicit

**Source:** DS review (Recommendation 4), GLM review (Section 6.3 MINOR GAP)

**Issue:** Section 2.2 does not explicitly state what happens when
`processCacheCompletion()` fires for a thread in `IcacheWaitRetry` state
(rather than `IcacheWaitResponse`). The C++ code discards such responses,
but this behavior should be stated explicitly for hardware implementers.

**Validation:** **VALIDATED.** The C++ code at
[fetch.cc:365-366](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L365-L366)
confirms that `processCacheCompletion()` only checks for
`IcacheWaitResponse`, so a response arriving while in `IcacheWaitRetry`
is discarded (stat: `icacheSquashes`). This is correct behavior — the
retry packet is a different request.

**Change:** Added "Edge case — response arrives while in `IcacheWaitRetry`"
note in Section 2.2 (step 4) documenting the discard behavior with C++
reference and hardware implementation guidance.

### MINOR FETCH-M45: Coupled-mode FTQ signal tie-off not documented

**Source:** DS review (Recommendation 6)

**Issue:** Section 2.1 mentions that the FTQ is bypassed in coupled mode
but does not explicitly list which FTQ interface signals can be tied to
inactive values, leaving hardware implementers to infer this.

**Validation:** **VALIDATED.** The C++ code confirms:
- `ftqReady()` unconditionally returns true in coupled mode at
  [fetch.cc:515-517](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L515-L517)
- `curFT->inRange()` is guarded by `if (decoupledFrontEnd)` at
  [fetch.cc:1099-1108](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1099-L1108)
- FTQ pop/reload logic is guarded by `if (decoupledFrontEnd)` at
  [fetch.cc:1333-1351](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1333-L1351)

**Change:** Originally added "HW Design Note — Coupled-mode FTQ signal tie-off"
in Section 2.1. **Subsequently removed** in the new-scheme update — coupled mode
is eliminated (see Frontend Block Spec Section 6.6), so FTQ signal tie-off is
no longer applicable. All FTQ interface signals are always active.

### MINOR FETCH-M46: Sequence number and fault deferral interaction not documented

**Source:** DS review (Recommendation 7, Section 1.4 MEDIUM finding)

**Issue:** Section 2.6 documents sequence number assignment but does not
discuss the interaction with the `finishTranslationEvent` fault deferral
mechanism. When a fault is deferred, the fault-carrying NOP receives a
new sequence number at injection time, not at fault detection time.

**Validation:** **VALIDATED.** The C++ code confirms:
- `finishTranslationEvent` defers fault injection by scheduling
  `finishTranslation()` for the next cycle at [fetch.cc:647-648]
- When the event fires, `buildInst()` is called at [fetch.cc:664-665],
  which allocates a new sequence number at [fetch.cc:1010]
- The sequence number is assigned at injection time, not fault detection
  time, potentially creating a gap in sequence number ordering

**Change:** Added "Interaction with fault deferral" note in Section 2.6
documenting the non-contiguous sequence number behavior and providing
hardware implementation guidance for the `fault_pending_data[tid]`
register.

### MINOR FETCH-M47: Consolidated critical path budget table missing

**Source:** DS review (Recommendation 5, Section 4.6 MINOR finding)

**Issue:** The spec identifies potential critical paths in multiple sections
(Section 2.10 for SMT policy, Section 3.9 for `updatePC()`, Section 2.4
for decoder) but does not provide a consolidated table showing the
combinational depth budget for each phase of the Fetch stage.

**Validation:** **VALIDATED.** The critical path information is scattered
across sections. A consolidated table helps hardware implementers identify
and optimize critical paths. The budget estimates are based on typical
high-frequency design targets (1 GHz, 1 ns cycle).

**Change:** Added "Consolidated critical path budget" table in Section 2.21
after the key timing constraint paragraph, showing combinational depth and
budget for each phase (signal processing, F0–F5 pipeline stages, prefetch,
drain), with total budget analysis and identification of `bac->updatePC()`
as the most timing-critical component.

### MINOR FETCH-M48: `resteering[tid]` flag is hardware-specific, not in C++

**Source:** DS review (Section 1.8 MINOR finding)

**Issue:** Section 3.7 documents the `resteering[tid]` flag for the
`bac_resteer_ack` protocol but does not note that this flag is a
hardware-specific addition not present in the gem5 C++ code.

**Validation:** **VALIDATED.** The gem5 C++ code at
[fetch.cc:762-770](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L762-L770)
shows `bacResteer()` writes to the backward TimeBuffer without tracking
outstanding resteers. The `resteering[tid]` flag is only needed for the
dedicated bundle ack protocol, which is a hardware-specific addition.

**Change:** Added note in Section 3.7 after the `bac_resteer_ack`
protocol documentation clarifying that `resteering[tid]` is a
hardware-specific addition not present in gem5's C++ code.

### MINOR FETCH-M49: `fetchTick` incorrectly listed as step 8 of `buildInst()`

**Source:** DS review (BUILDINST-1), GLM review (BUILDINST-1, CLARITY-1, CONSIST-1)

**Issue:** Section 2.5 lists "Timestamp: `instruction->fetchTick = curTick()`" as
step 8 of `buildInst()`, but in the C++ code this assignment occurs at
[fetch.cc:1282](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1282), **outside**
`buildInst()` (which ends at [fetch.cc:1055](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1055)).
The spec text says "The function performs the following" and includes the
timestamp, which is misleading — it implies `fetchTick` is set inside
`buildInst()` when it is actually set in the fetch loop after `buildInst()`
returns and `numInst` is incremented.

**Validation:** **VALIDATED.** The C++ code confirms:
- `buildInst()` ends at [fetch.cc:1055](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1055) with `return instruction;`
- `instruction->fetchTick = curTick()` is at [fetch.cc:1282](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1282)
- The sequence in the fetch loop is: `buildInst()` → `ppFetch->notify()` → `numInst++` → `instruction->fetchTick = curTick()`

**Change:** Removed step 8 ("Timestamp") from the `buildInst()` step list in
Section 2.5. Added a note after the step list clarifying that `fetchTick` is
assigned in the fetch loop at `fetch.cc:1282`, after `buildInst()` returns,
not inside the function. The note explains the exact C++ code sequence and
provides hardware implementation guidance (statistics-only field, may be
omitted if performance monitoring is not required).

### MINOR FETCH-M50: Incorrect C++ line references in `pcOffset`/`blkOffset` update site summary table

**Source:** GLM review (CLARITY-4)

**Issue:** The `pcOffset`/`blkOffset` update site summary table in Section 2.17
contains 8 C++ line references that are all incorrect — they do not correspond
to the actual lines in the current source code where these variables are
modified.

**Validation:** **VALIDATED.** Cross-checked all 8 references against the
current C++ source:

| Variable | Update Site | Spec Reference (incorrect) | Actual Line |
|----------|-------------|---------------------------|-------------|
| `pcOffset` | Start of `fetch()` | fetch.cc:1087 | fetch.cc:1092 |
| `pcOffset` | `needMoreBytes()` true | fetch.cc:1222 | fetch.cc:1237 |
| `pcOffset` | Instruction complete | fetch.cc:1240 | fetch.cc:1254 |
| `pcOffset` | `newMacro` true | fetch.cc:1264 | fetch.cc:1311 |
| `pcOffset` | End of `fetch()` | fetch.cc:1394 | fetch.cc:1384 |
| `blkOffset` | Start of fetch loop | fetch.cc:1187 | fetch.cc:1188 |
| `blkOffset` | `needMoreBytes()` true | fetch.cc:1223 | fetch.cc:1235 |
| `blkOffset` | `newMacro` true | fetch.cc:1265 | fetch.cc:1310 |

**Change:** Corrected all 8 line references in the `pcOffset`/`blkOffset`
update site summary table in Section 2.17 to match the actual C++ source
code.

### MINOR FETCH-M51: FSM diagram missing `NoGoodAddr → Squashing` transition

**Source:** DS review (FSM-1), GLM review (FSM-1)

**Issue:** The ASCII FSM diagram in Section 5.1 does not show the
`NoGoodAddr → Squashing` transition explicitly. The transition is documented
in the transition table (Section 5.2: `NoGoodAddr | Squash arrives | Squashing`)
but is missing from the visual diagram, which could lead implementers to
incorrectly assume `NoGoodAddr` can only exit via the path shown in the
diagram.

**Validation:** **VALIDATED.** The C++ code confirms:
- `NoGoodAddr` is set at [fetch.cc:605](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L605) when the translated physical address is invalid
- The only exit from `NoGoodAddr` is via a squash from Commit or Decode, which sets `fetchStatus[tid] = Squashing`
- The transition table correctly documents this, but the diagram did not

**Change:** Added `NoGoodAddr → Squashing` transition arrow in the FSM
diagram in Section 5.1. Also added `QuiescePending → Squashing` transition
arrow (same pattern — squash is the only exit from `QuiescePending` besides
`wakeFromQuiesce()`).

### MINOR FETCH-M52: FSM diagram lacks visual distinction for transient states

**Source:** DS review (FSM-2), GLM review (FSM-2)

**Issue:** `IcacheAccessComplete` is described as a transient state in the
text (it resolves to `Running` within the same cycle in gem5, or at the next
cycle boundary in the single-phase hardware FSM per FETCH-N1), but the FSM
diagram shows it as a regular box with no visual distinction from stable
states. This can mislead implementers into treating it as a stable state.

**Validation:** **VALIDATED.** The spec text in Section 5.2 already uses the
`Running*` notation and provides a thorough explanation, but the diagram
lacked any visual indicator. The `IcacheAccessComplete` state is unique — it
is the only transient state in the FSM.

**Change:** Updated the FSM diagram in Section 5.1 to mark
`IcacheAccessComplete` with `‖double vertical bars‖` and a `(transient)`
label, visually distinguishing it from stable states. Added a diagram legend
explaining the transient state notation and referencing FETCH-N1.
