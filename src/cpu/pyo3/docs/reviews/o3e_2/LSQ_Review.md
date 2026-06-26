# LSQ CL Block Specification Review

**Reviewer:** Automated Review  
**Date:** 2025-04-25  
**Spec reviewed:** `/src/cpu/pyo3/docs/block_spec_cl/LSQ_Block_Spec.md`  
**Reference specs:**  
- gem5 spec: `/src/cpu/pyo3/docs/block_spec_gem5/LSQ_Block_Spec.md`  
- Upper-level spec: `/src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`  
**Reference source:** `/src/cpu/o3/lsq.hh`, `/src/cpu/o3/lsq.cc`, `/src/cpu/o3/lsq_unit.hh`, `/src/cpu/o3/lsq_unit.cc`

---

## 1. Summary Table of Issues

| ID | Severity | Category | Section | Line(s) | Description |
|----|----------|----------|---------|---------|-------------|
| C-01 | Critical | Correctness | §4.2 (Violation detection) | 165-168, 197-200 | Wrong completion detection logic: spec says loads report done when cache access *starts*, but gem5 completes loads on cache response |
| C-02 | Critical | Correctness | §3.3 (TSO ordering) | 114-116 | Missing `stalled` flag and global block effect; per-load resumeWait incorrectly modeled |
| C-03 | Critical | Correctness | §3.5 (SQ deallocation) | 138-142 | SQ deallocation timing wrong: gem5 deallocates after cache response, not at send; `completed` flag not modeled |
| C-04 | Critical | Correctness | §3.7 (Violation handling) | 163-165 | Post-sync flag is NOT cleared in gem5; recovery uses seqNum ordering |
| C-05 | Critical | Correctness | §3.4 (Snoop handling) | 121-126 | Snoop response incorrectly uses blkAddr/SQ_PA_CAM; gem5 snoops both LQ and SQ with full address matching |
| V-01 | Major | Coverage | §2.2 (Entry formats) | 63-68, 71-78 | Missing LQ/SQ fields: `instPriority`, `rs1Data`, `rs2Data`, `pcState`, `memExtraDataDelay`, `isSquashed`, `isUncacheable` |
| V-02 | Major | Coverage | §6 (FSM) | 326+ | Split/unaligned accesses (second half, split register handling) completely missing |
| V-03 | Major | Coverage | — | — | HTM transactional memory support entirely omitted |
| V-04 | Major | Coverage | §3.10 (Fault handling) | 173-184 | `alignFault` field missing; pre-translation fault handling absent |
| V-05 | Major | Coverage | §5.3 (Interface) | 231-246 | DcachePort snoop peer interfaces (SnoopReq/SnoopResp) missing |
| V-06 | Major | Coverage | §3.9 (Writeback) | 170-172 | `storesToWB` count and writeback throttling not modeled; `storeWBIt` cursor missing |
| V-07 | Major | Correctness | §3.1 (Entry allocation) | 96-97 | LQ free count logic wrong: gem5 only requires ≥1 free entry per operation, not ≥2 |
| V-08 | Major | Correctness | §4.1 (Forwarding) | 189-195 | Forwarding determination logic wrong: should check store age (younger/older), not just `forwarding_try` |
| V-09 | Major | Correctness | §3.6 (Store writeback) | 150-152 | Store condition (LL/SC) tracking (`storeCondFail`, `resAddr`/`resvAddr`) missing from SQ and behavior |
| V-10 | Major | Consistency | §5.3 (Interface) | 235-236 | Interface handshake protocols unspecified; no val/rdy or credit-based flow control defined |
| V-11 | Major | Consistency | §3.8 (Squash) | 166-168 | Squash propagates to DcachePort in-flight requests not described; `inflightSquash` logic missing |
| V-12 | Major | Hardware | §4.5 (CAMs) | 224-228 | CAM address widths not parameterized; `blockMask` size and alignment not defined |
| V-13 | Minor | Coverage | §2.2 | 63-68 | `req` request object pointer not modeled; address translation state missing |
| V-14 | Minor | Coverage | §3.2 | 100-103 | Store prefetch handling and non-speculative store flags missing |
| V-15 | Minor | Correctness | §3.1 | 96-97 | `IsStoreConditional` instruction check not present during allocation |
| V-16 | Minor | Correctness | §4.4 (Forward timing) | 212-217 | `FORWARDING_LATENCY=1` only applies for full overlaps; partial overlaps require more cycles in gem5 |
| V-17 | Minor | Consistency | §5.1 (Parameters) | 226-228 | No mention of `depCheckShift` parameter used in violation check address alignment |
| V-18 | Minor | Hardware | §3.7 | 160-162 | No definition of how `LSQ_B2_PHASE_DONE` is qualified for ordering (one-hot vs priority) |
| V-19 | Minor | Conciseness | §1 | 35-56 | Section 1.2 (Background) contains redundant explanatory text not needed for CL implementation |
| V-20 | Minor | Conciseness | §7 | 380-450 | Appendix A (gem5 vs CL differences) includes historical rationale that could be separate design note |

---

## 2. Detailed Findings by Category

### 2.1 Coverage Issues (V-01 through V-06, V-13, V-14)

**V-01: Missing LQ/SQ entry fields (Major, lines 63-68, 71-78)**

The CL spec defines simplified LQEntry and SQEntry structs that omit several fields present in the C++ implementation (`lsq_unit.hh:70-220`):

Missing LQ fields:
- `instPriority` (int, line 83): used for memory scheduling priority
- `rs1Data`/`rs2Data` (RegFile data, lines 85-86): source operand data captured at execution
- `pcState` (TheISA::PCState, line 88): program counter state for fault handling
- `memExtraDataDelay` (bool, line 111): delay flag for extended data
- `isSquashed` (bool, line 114): explicit squash flag per entry
- `isUncacheable` (bool, line 116): cacheability attribute

Missing SQ fields:
- All LQ fields (SQEntry inherits from LQEntry in gem5, lines 170-220)
- `resvAddr` (Addr, line 216): address reservation for load-linked/store-conditional
- `storeCondFail` (bool, line 217): store conditional failure flag
- `isAnyBlob` (bool, line 218) and related blob fields: memory extension blob support
- `request`/`sreqLow`/`sreqHigh` (RequestPtr, lines 205-207): cache request objects

The missing `isSquashed` field is significant because gem5 checks per-entry squash status throughout execution (`lsq_unit.cc:440-456`), not just relying on the `squash_sn` threshold.

**V-02: Split/unaligned accesses not modeled (Major, absent from spec)**

The gem5 spec (§2.2.2, gem5 spec lines 205-270) and C++ implementation (`lsq_unit.cc:559-660`) implement comprehensive handling for memory accesses that span two cache blocks:

1. **Second half tracking**: `haveSecond`, `isSplit`, `sreqLow`/`sreqHigh` in SQEntry (lsq_unit.hh:205-212)
2. **Split initiation**: `read()` sets up `reqLow`/`reqHigh` for unaligned accesses (lsq_unit.cc:592-612)
3. **Split completion**: `completeData()` must assemble two cache responses (lsq_unit.cc:1680-1760)
4. **Split forwarding**: Store-to-load forwarding for partial/split accesses requires data merging logic
5. **Split violation checks**: Each half of a split load must independently check for ordering violations

The CL spec has no mention of these mechanisms. A CL implementation built from this spec would not handle unaligned memory operations correctly.

**V-03: HTM/Transactional memory support omitted (Major, absent from spec)**

gem5's LSQ implements hardware transactional memory via:
- `inHtmTransactionalState()` method (lsq_unit.hh:483-488)
- `htmTransactionStarts()`/`htmTransactionStops()` (lsq_unit.hh:550-554)
- `htmSendAbortSignal()` with HtmCacheFailure codes (lsq_unit.hh:557-558)
- Transactional store tracking in SQEntry (`inHtmTransactionalState`, line 219)
- Abort on snoop hit in transactional state (lsq_unit.cc:1581-1595)
- `htmUId` tracking per thread (lsq_unit.hh:386)

None of these interfaces, states, or behaviors appear in the CL spec. This is a significant gap if the CL implementation targets architectures with HTM (x86 RTM, ARM TME).

**V-04: Fault handling incomplete (Major, lines 173-184)**

The CL spec §3.10 defines basic fault recording but omits:

1. **Alignment faults**: The C++ code generates `std::make_shared<AlignFault>()` for unaligned accesses before address translation (lsq_unit.cc:574-578). The CL spec's `fault_state` field exists but `alignFault` is not enumerated.
2. **Pre-translation faults**: Page faults are initiated during address translation via `DTLB_TRANSLATE` interface, but the spec does not define how faults are returned from the TLB and recorded *before* cache access.
3. **Fault writeback priority**: In gem5, faulting instructions are prioritized for writeback (lsq_unit.cc:1305-1308), which the spec does not mention.
4. **`isMMappedIpr` address space**: Internal processor register access (lsq_unit.hh:73) uses a different access path that is not modeled.

**V-05: DcachePort snoop interfaces missing (Major, lines 231-246)**

The CL spec defines the LSQ ↔ DcachePort interface as having only forward-channel ports (`dcache_send_req`, `dcache_resp_data`). The actual gem5 DcachePort (`lsq.hh:207-470`) implements:

1. **Snoop request channel**: `recvTimingSnoopReq(PacketPtr)` — receives snoop requests from cache hierarchy (lsq.hh:377-379, lsq.cc:260-307)
2. **Snoop response channel**: `recvTimingSnoopResp(PacketPtr)` — receives snoop responses (lsq.hh:382-383, lsq.cc:310-318)
3. **Retry signaling**: `recvReqRetry()` and `recvRespRetry()` for credit recovery (lsq.hh:389-391, 398-400; lsq.cc:321-355)
4. **Functional access**: `recvFunctional(PacketPtr)` for fast functional simulation (lsq.cc:255-258)

The CL spec's §3.4 describes snoop handling behavior (lines 121-126) but does not define the input interface to receive snoop requests. This makes snoop handling impossible to implement from the spec.

**V-06: Writeback throttling and storesToWB count missing (Major, lines 170-172)**

The CL spec §3.9 says stores write back to cache in program order but does not model:

1. **`storesToWB` counter** (lsq_unit.hh:586): Incremented at commit (`commitStores()`, lsq.cc:449), decremented at writeback (`writebackStores()`, lsq.cc:460). Controls how many committed stores are ready for cache send.
2. **`storeWBIt` cursor** (lsq_unit.hh:594): Iterator tracking the next store to write back, enabling in-order writeback traversal.
3. **Writeback bandwidth**: The spec says "writebackStores runs once per cycle" but gem5 allows multiple stores to write back per cycle subject to D-cache port availability (`wbBandwidth` parameter).
4. **Blocked state recovery**: When cache port is busy, stores stop being sent until retry arrives. The spec does not define how resumption works after port busy.

**V-13: Request object and translation state missing (Minor, lines 63-68)**

The CL spec models physical addresses (`sq_pa`, `lq_pa`) as directly stored in entries but does not model the `Request` object lifecycle:
- `req` creation at execute time (lsq_unit.cc:548-555)
- Virtual address (`effAddr`, `effSize`, `instAddr`) stored in request
- Address space ID (`asid`) and flags set on request
- Translation state (timing vs functional) selection

This makes the TLB interface (§5.3, line 244) underspecified — it is unclear what exactly is sent on `DTLB_TRANSLATE` and what is returned.

**V-14: Store prefetch handling missing (Minor, lines 100-103)**

The CL spec treats all store inserts uniformly but gem5 has special handling:
- `isStorePrefetch()`: Store prefetches allocate in SQ but do not write back to cache (lsq_unit.cc:330-334)
- `isNonSpeculativeStore()`: Non-speculative stores must only execute once committed (lsq.cc:388-390)
- `isLocalAccess()`: Local memory accesses skip L1 cache entirely (lsq_unit.cc:915-927)

These instruction flags affect SQ allocation and execution behavior but are not mentioned.

---

### 2.2 Correctness Issues (C-01 through C-05, V-07, V-08, V-09, V-15, V-16)

**C-01: Violation detection uses wrong completion signal (Critical, lines 165-168, 197-200)**

CL spec §3.7 (line 165): "After dcache access completes, issue LSQ_VIOLATION detected on the youngest completed load..."
CL spec §4.2 (lines 197-200): "load completion is marked at the beginning of the D$ access in the current cycle, and the violation check is performed immediately after the D$ access ends..."

This is incorrect. In gem5, loads are NOT considered completed when cache access *starts*. The load completion sequence in C++ is:

1. `read()` initiates D-TLB translation (lsq_unit.cc:562-670)
2. After translation, `read()` calls `sendAccess()` to send packet to L1 D-cache (lsq_unit.cc:700-730)
3. Load stays in `isOutstanding()` state while cache access is in flight
4. When cache responds, `completeData()` is called (lsq_unit.cc:1280-1400)
5. `completeData()` calls `checkViolations()` to detect ordering violations (lsq_unit.cc:1765-1845)
6. Only THEN is `loadCompleted()` set true (lsq_unit.cc:1359)

The CL spec incorrectly triggers violation checks when cache access starts (cycle N+5 in Fig. 4.1, line 198), but gem5 triggers violation checks when cache access *completes* (at data return). This changes the timing of when ordering violations are detected: the CL spec would detect violations one cache latency earlier than gem5, leading to incorrect squash timing and premature recovery.

Additionally, the CL spec line 197 states "the current load's data is written back to the physical register file in the next cycle" when the access begins. In gem5, writeback of load data happens *after* cache response and violation check clears (lsq_unit.cc:1355-1360), not when access starts.

**C-02: TSO stall mechanism incorrectly modeled (Critical, lines 114-116)**

CL spec §3.3 (lines 114-116): "If any in-flight load has `resumeWait=1`, set LSQ_TSO_BLOCK. Loads resumeWait cleared when older store address is known."

In gem5 (`lsq_unit.hh:606`), there is a single global `stalled` flag, not per-load `resumeWait` flags. The TSO blocking mechanism works as follows:

1. When TSO is enabled (`needsTSOCheck()` at lsq_unit.cc:738), a load checks all older stores
2. If any older store has unknown address (`effAddrValid == false`), the load sets `stalled = true` (lsq_unit.cc:745-750)
3. When `stalled == true`, ALL new loads are prevented from executing (not just the one that detected the condition) via the check at the top of `read()`:
   ```cpp
   if (stalled) {
       --blockedLoads;
       return false;  // Block all loads
   }
   ```
4. `stalled` is cleared in `completeData()` when the blocking store gets its address (lsq_unit.cc:1400-1420), by checking all waiting loads against all older stores again
5. There is no per-load `resumeWait`; it is a global stall signal that gates all new load initiation

The CL spec's per-load `resumeWait` mechanism would allow other loads to execute while one load is waiting, which violates TSO. TSO requires that once a load is blocked due to unknown older store addresses, no younger loads may execute either (to maintain in-order load execution appearance for TSO).

**C-03: SQ entry deallocation timing wrong (Critical, lines 138-142)**

CL spec §3.5 (lines 140-141): "On writeback send, mark SQ entry completed; SQ head moves forward; clear SQ_PA_CAM entry."

In gem5, SQ entry deallocation is NOT tied to when the write is sent to cache. From `writebackStores()` and `completeStore()`:

1. `writebackStores()` calls `write()` on the oldest committed store, which calls `sendAccess()` to send to cache (lsq.cc:459-520)
2. The store remains in SQ in `isInFlight()` state while cache processes it
3. When cache responds, `completeStore()` is called (lsq_unit.cc:1425-1443)
4. `completeStore()` sets `completed = true` (lsq_unit.hh:202) and decrements `stats.wbStalls` if applicable
5. The store is only deallocated from SQ when `commitStores()` advances the head and the entry at head is `completed` (implicit in CircularQueue advancement, see lsq.cc:420-455)

The CL spec deallocates SQ entries at cache send time, which is premature. This creates a critical correctness problem: if a snoop arrives for a store that was sent but not yet completed, the snoop would miss the SQ entry (since it was deallocated), and the store-to-load forwarding for younger loads to that store address would fail. Additionally, squash recovery needs entries to remain until completion.

The `completed` flag is not present in the CL SQEntry struct (§2.2, lines 71-78).

**C-04: post-sync flag behavior wrong (Critical, line 163-165)**

CL spec §3.7 (line 164): "clear LSQ_POST_SYNC for the violating load."

In gem5, the `postSync` flag is NOT cleared after a violation. Examining `checkViolations()` (lsq_unit.cc:1765-1845):

1. `postSync` (a typo of "post-sync" but semantically a flag indicating that the load was issued after a membar/sync) is set when a load is issued after a synchronizing operation (lsq_unit.hh:112)
2. When a violation is detected, the code calls `violation()` and returns a fault (lsq_unit.cc:1840-1844)
3. The `postSync` flag is never explicitly cleared; it persists in the LQEntry as architectural state of that load
4. Recovery proceeds by squashing the load and all younger instructions via the ROB/squash mechanism (seqNum-based rollback)
5. After squash, the violating load will be re-fetched and re-executed; its post-sync status is part of the instruction's metadata from the rename stage

The CL spec's instruction to "clear LSQ_POST_SYNC" suggests a misunderstanding of how this flag operates. It should remain associated with the load instruction through squash/replay.

**C-05: Snoop handling logic incorrect (Critical, lines 121-126)**

CL spec §3.4 (lines 122-124): "Snoop match uses blkAddr (block address) to query SQ_PA_CAM. If match, block the snoop response and enter SNOOP_STALL; if no match, reply immediately."

This is incorrect in multiple ways per the C++ implementation:

1. **LQ is also snooped**: The `recvTimingSnoopReq()` function (lsq.cc:260-307) calls both `lqSnoop()` and `sqSnoop()` (lines 268-269). Snoops check both queues:
   - LQ snoop: If a load in the LQ has a block-reserved cache line that is being snooped (invalidated), the load must be invalidated/squashed
   - SQ snoop: Stores in SQ must respond with data if they have the cache line in modified state
2. **Address matching uses full physical address, not just block address**: While the packet's block address is used for lookup, the actual data presence check verifies byte-level validity (`isByteValid()`) within the block (lsq_unit.cc:1580-1582)
3. **Invalidate vs. response logic**: Snoop invalidates in LQ (lines 1472-1494) and provides data + ownership transfer in SQ (lines 1531-1578)
4. **`isSquashed` check**: Snoop ignores already-squashed entries (lsq_unit.cc:1474)

The CL spec only snoops SQ and uses a simplified block address CAM match. Missing LQ snoop invalidation means that loads holding cache line reservations would not be properly invalidated when another core invalidates that line, leading to use of stale data.

**V-07: LQ free count requirement wrong (Major, lines 96-97)**

CL spec §3.1 (line 96): "Check LQ free count ≥ 2, SQ free count ≥ 2"

In gem5's `insertLoad()` (lsq_unit.cc:265-287):
```cpp
if (loadQueue.full()) {
    return false;
}
// ...
++lds;
```
And `insertStore()` (lsq_unit.cc:290-313):
```cpp
if (storeQueue.full()) {
    return false;
}
```

Each insertion only requires at least one free entry, not two. The "≥ 2" requirement appears to be a misunderstanding of how circular queues work. The free count check for "≥ 2" would be overly conservative and waste queue bandwidth.

Additionally, the spec line 97 says "Squash first if SQ full" — gem5 does not squash on full queue; it simply stalls/drops the instruction until space is available. The dispatch stage holds instructions until the LSQ reports free slots via `lsq_free_entries` credit return.

**V-08: Store-to-load forwarding determination wrong (Major, lines 189-195)**

CL spec §4.1 (lines 189-190): "Query SQ_PA_CAM. If hit and store is older: forwarding path can forward"

The forwarding determination in gem5 is significantly more complex (`checkAliases()`, lsq_unit.cc:1097-1112; `sendDataToDependents()`, lsq_unit.cc:1114-1251):

1. **Three outcome categories**:
   - **Full/perfect overlap** (`blkAddr == store_pa && size == store_sz && aligned`): data can forward directly from SQ with low latency
   - **Partial overlap** (any byte range overlap, including unaligned): data must be merged from multiple stores or cache, with higher latency
   - **No overlap** (older stores all have different addresses): data must come from cache
2. **Multiple older store checks**: A load must check ALL older stores, not just one CAM hit. If there are multiple older stores to overlapping addresses, the *youngest* older store (most recent) provides the data (LSQ forwarding uses youngest matching store)
3. **`forwarding_try` flag**: The `forwarding_try` counter (lsq_unit.hh:588) tracks how many loads are waiting for forward data; it is NOT a simple boolean check
4. **Byte mask logic**: `isByteValid()` (lsq_unit.hh:133-162) performs byte-granularity overlap checks, not just block address comparison

The CL spec's simple CAM hit/older check would incorrectly forward in cases where an older store partially overlaps the load (potentially giving stale data from cache for some bytes) or when a younger older-store (more recent) has valid data but an older older-store also matches.

**V-09: Load-Linked/Store-Conditional (LL/SC) missing (Major, lines 150-152)**

The CL spec §3.6 mentions "writebackStores" but omits the LL/SC mechanism:

In gem5 (`lsq_unit.hh:216-217`, `lsq_unit.cc:996-1046`):
- Load-linked (LL) records the physical address in thread-level `resAddr` (or per-SQ `resvAddr` in newer versions)
- Store-conditional (SC) checks if the reservation still holds (address matches, no intervening write to that reservation)
- If reservation failed, `storeCondFail = true` and the store is marked as failed without sending to cache
- The SC result (success=1/fail=0) is written back to the destination register

None of this behavior is in the CL spec. The SQEntry struct lacks `resvAddr`, `storeCondFail` fields, and the writebackStore logic does not check reservation validity. This breaks atomic memory operations for RISC-V (LR/SC), ARM (LDXR/STXR), and x86 (LOCK prefix uses different mechanism but CMPXCHG relies on similar).

**V-15: Store-conditional check at allocation missing (Minor, lines 96-97)**

When allocating a store, gem5 checks `inst->isStoreConditional()` and tracks `req->setStoreConditional()` (lsq_unit.cc:300-305), which sets up the reservation tracking. The CL spec does not mention this.

**V-16: Forwarding latency oversimplified (Minor, lines 212-217)**

CL spec §4.4 defines `FORWARDING_LATENCY=1` (one cycle for data forwarding). This is correct for full, aligned overlaps. However, gem5 has different forwarding latencies:
- Full overlap: 0-1 extra cycles (data read from SQ RAM in same cycle or next)
- Partial overlap with mask: 1-2 extra cycles (byte merge/shift logic)
- Partial overlap across two blocks (split): 2-3 extra cycles
- Forward from cache refill when store is still in flight: additional cache latency

The spec should specify that forwarding latency is not a fixed 1 cycle but depends on overlap type and alignment.

---

### 2.3 Consistency Issues (V-10, V-11, V-17)

**V-10: Interface handshake protocols undefined (Major, lines 235-246)**

The CL spec §5.3 defines input/output interfaces but does not specify the handshake mechanism. For a CL model (which uses `CalleeIfcCL`/`CallerIfcCL` with val/rdy or credit-based flow control per PyMTL3 conventions), the following must be specified for each interface:

1. **Direction** (given: <-/->)
2. **Handshake type**: Valid-only (no backpressure), Valid-Ready (two-way), Credit-based (queue-based)
3. **Queue depth** if credit-based
4. **Timing**: Combinational read from input vs. registered (cycle-delay)
5. **Transaction type**: Request-response pairs (e.g., D-TLB translate must return a response per request)

For example:
- `<- IEW_LSQ_INSERT` — Is this a fire-and-forget signal (write allocation) or a call-return (ack when space available)?
- `-> LSQ_FU_EXEC_REQ` to FUPool — This sends execution requests; what is the response timing? The upper-level spec says execution starts in Phase B, so this must be a call that takes a cycle.
- `<- DTLB_TRANSLATE_RESP` — Is there a transaction ID to match with outstanding translation requests?

Without these definitions, the CL implementer cannot correctly implement the interface protocols, leading to deadlocks or incorrect timing.

The upper-level spec (O3_Execution_Spec.md, §4.3.2) defines that phase interfaces use val/rdy handshakes with registered outputs. The LSQ spec should align with this.

**V-11: Squash propagation to in-flight cache requests missing (Major, lines 166-168)**

CL spec §3.8 describes the squash mechanism (entries below `squash_sn` removed) but does not describe what happens to:

1. **In-flight D-cache accesses**: When a load is squashed while its cache access is pending, the response will eventually arrive from the cache. In gem5, `recvTimingResp()` (lsq.cc:155-234) checks `instruction()->isSquashed()` and discards the response rather than writing back to the register file (lines 165-175).
2. **In-flight TLB translations**: When translation returns for a squashed instruction, gem5 discards it (lsq.cc:110-118) via the DataTranslation class.
3. **In-flight stores**: Stores that are not yet committed (i.e., younger than the squash seqNum) are squashed, but stores already sent to cache cannot be recalled; they remain in SQ until completion (lsq_unit.cc:812-813: "Squashed entries still in flight... cannot be dropped until data returns").
4. **`inflightSquash`**: The C++ code tracks `inflightSquash` (lsq_unit.hh:597) — whether a squash occurred while there are in-flight cache accesses that still need to be drained. This flag gates new operations until responses return for squashed instructions.

None of this appears in the CL spec. Without handling in-flight cache response discarding, the CL implementation would write back data for squashed loads to the wrong physical registers.

**V-17: depCheckShift parameter missing (Minor, lines 226-228)**

CL spec §5.1 lists parameters (LQ_DEPTH, SQ_DEPTH, NUM_LDQ, NUM_STQ, etc.) but omits `depCheckShift`. In gem5, the violation check uses `effAddr >> depCheckShift` (lsq_unit.cc:1772-1773) to align addresses to a configurable granularity before comparing overlap. The default value is 0 (byte-granular), but for performance, implementations may use coarser granularity. This parameter should be defined so that the address comparison logic is correctly specified.

---

### 2.4 Hardware-Friendliness Issues (V-12, V-18)

**V-12: CAM widths and blockMask undefined (Major, lines 224-228)**

CL spec §4.5 describes the forwarding CAMs (SQ_PA_CAM, SQ_VA_CAM, LQ_VIOL_CAM) but does not define:

1. **CAM address width**: The PA (physical address) width is an implementation parameter (e.g., 40 bits for 1TB physical address space). The VA width varies by ISA (e.g., 39/48/57 bits for RISC-V Sv39/Sv48/Sv57). The spec does not parameterize these.
2. **blockMask size**: `blockMask` is described as "block offset mask" but the block size (cache line size, e.g., 64 bytes = 6 bits) is not defined as a parameter. The CAMs store PA/VA at cache-line granularity (upper bits), not byte addresses. The spec says "entries store PADDR - block offset" but doesn't define how many bits that is.
3. **CAM depth**: The CAMs are defined with `SQ_DEPTH` entries but the spec does not state whether CAM is implemented as a fully-associative lookup (all entries compared in parallel) or pseudo-associative. For CL/RTL implementation, the CAM structure must be defined at a level that allows timing estimation.
4. **Match priority**: When multiple SQ entries match a load's PA (e.g., multiple partial stores to the same block), which entry's data is forwarded? This must be defined (youngest match priority).

Without these parameters, the CAMs cannot be implemented at CL level with realistic timing.

**V-18: B2 phase done signal qualification undefined (Minor, lines 160-162)**

CL spec §3.7 mentions `LSQ_B2_PHASE_DONE` output to the IEW stage, which is consistent with the phased execution model in the upper-level spec (O3_Execution_Spec.md §4.3). However, the spec does not define:
- What conditions qualify a load/store as "done" with Phase B2 (memory access phase)
- Whether multiple loads/stores can complete in the same cycle (issue width)
- Whether `LSQ_B2_PHASE_DONE` is a one-hot signal (per-instruction done) or a batch signal (count this cycle)
- How the IEW stage arbitrates between multiple completing memory operations and execute-unit completions

The upper-level spec states (O3_Execution_Spec §4.3.3) that "Phase B2 completion is signaled per-operation with a valid bit, not batch-counted," which would imply one-hot encoding. The LSQ spec should be explicit.

---

### 2.5 Conciseness Issues (V-19, V-20)

**V-19: Redundant background material (Minor, lines 35-56)**

CL spec §1.2 (lines 35-56) contains background explanation ("The LSQ is the core structure for resolving memory dependencies in out-of-order processors...") that is more appropriate for an introduction/whitepaper than a CL implementation spec. This adds about 20 lines of material that a hardware implementer already familiar with LSQ concepts does not need. Consider removing or moving to a separate design rationale document.

**V-20: Appendix A contains historical rationale (Minor, lines 380-450)**

Appendix A (lines 380-450) describes "CL vs gem5 implementation differences" and provides rationale for design decisions. While this is useful context, it is not strictly necessary for implementing the CL model from the spec. Such material could be moved to a separate design notes document to keep the specification concise. However, this is a minor issue as appendices do not impede understanding the main spec body.

---

## 3. Additional Findings

### 3.1 Positive Aspects

1. **Phased execution alignment**: The spec correctly aligns with the phased execution model (A/B/B2/C) defined in O3_Execution_Spec.md. The mapping of LSQ operations to phases (§3.1 at Phase B, §3.6 at Phase B2, §3.9 at commit Phase C) is consistent with the upper-level spec.
2. **Registered outputs**: The spec correctly assumes registered outputs (e.g., Fig. 4.1 showing forwarding latency of 1 cycle, not 0). This is consistent with CL/RTL design practice.
3. **Clear state machine definition**: The FSM in §6 provides explicit states (IDLE, SNOOP_STALL, CACHE_WAIT, FORWARD_WAIT, VIOLATION_RECOVER) that are useful for CL implementation.
4. **TSO vs. weak ordering flag**: The spec correctly identifies that TSO requires additional ordering constraints (§3.3) and defines the `LSQ_TSO_BLOCK` output signal.
5. **Forwarding CAM separation**: The separation of SQ_PA_CAM, SQ_VA_CAM, and LQ_VIOL_CAM (§4.5) is a reasonable hardware structure.

### 3.2 Issues Requiring Immediate Specification Updates

The following Critical issues must be resolved before CL implementation can proceed without fundamental errors:

1. **C-01**: Correct load completion and violation detection timing to trigger on cache response, not cache access start
2. **C-02**: Replace per-load `resumeWait` with global `stalled` flag for TSO blocking
3. **C-03**: Add `completed` flag to SQEntry, deallocate SQ entries after cache response (not at send)
4. **C-04**: Remove incorrect "clear post-sync" instruction; post-sync persists with the instruction through replay
5. **C-05**: Define snoop input interface, snoop both LQ and SQ, use full address matching

The following Major issues should be resolved for a complete implementation:

6. **V-02**: Add split/unaligned access handling or explicitly state it is deferred to later version
7. **V-03**: Add HTM support or explicitly state it is out of scope
8. **V-05**: Define missing DcachePort snoop and retry interfaces
9. **V-06**: Add `storesToWB` counter, `storeWBIt` cursor, and writeback throttling
10. **V-09**: Add LL/SC reservation tracking and store conditional failure handling
11. **V-11**: Add in-flight request squash handling (discard responses for squashed instructions)
12. **V-10**: Define all interface handshake protocols consistent with O3_Execution_Spec

---

## 4. Conclusion

The LSQ CL block specification provides a reasonable starting framework for implementing the Load Store Queue in a cycle-level model. It correctly identifies the major data structures (LQ, SQ, forwarding CAMs) and aligns with the phased execution model defined in the upper-level specification.

However, there are **5 Critical issues** related to fundamental control and data flow correctness (violation detection timing, TSO stall mechanism, SQ deallocation, post-sync behavior, snoop handling) that would lead to a functionally incorrect implementation if not addressed. These issues represent misunderstandings of how the gem5 LSQ actually operates based on the C++ source code.

There are **9 Major issues** related to missing functionality (split accesses, HTM, LL/SC, snoop interfaces, writeback throttling, in-flight squash handling, CAM parameters) and incorrect details (free count check, forwarding logic, interface handshakes). These omissions would lead to an incomplete implementation that cannot handle real workloads.

There are **6 Minor issues** related to missing fields, parameter definitions, and conciseness improvements.

**Recommendation**: The specification requires revision to address the Critical and Major issues before CL implementation begins. The current spec should be treated as a draft, not an implementation-ready specification.
