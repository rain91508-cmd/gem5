# I-Cache Block — Block Specification

> **Parent spec:** [O3_Control_Spec.md](O3_Control_Spec.md)
> **Sibling specs:** [Fetch_Block_Spec.md](Fetch_Block_Spec.md)
> **gem5 reference:** `src/mem/cache/`, `src/cpu/o3/inst_queue.hh`

---

## 1. Interfaces and Signals

### 1.1 Fetch → I-Cache: Request Port

Fetch issues cache-line-aligned virtual address requests with globally unique transaction IDs. The I-cache handles ITLB translation internally and returns data or fault information.

| Signal | Width | Description |
|--------|-------|-------------|
| `icache_req_valid` | 1 | Request valid |
| `icache_req_ready` | 1 | I-cache ready to accept request |
| `icache_req_vaddr` | AddrWidth | Virtual address (cache-line-aligned) |
| `icache_req_tid` | ThreadIdWidth | Thread ID (for ITLB ASID selection) |
| `icache_req_txn_id` | TxnIdWidth | Globally unique transaction ID |

### 1.2 I-Cache → Fetch: Response Port

Responses may arrive out-of-order relative to requests. Matched by `txn_id`. Includes fault information from ITLB translation.

| Signal | Width | Description |
|--------|-------|-------------|
| `icache_resp_valid` | 1 | Response valid |
| `icache_resp_ready` | 1 | Fetch ready to accept response |
| `icache_resp_data` | CacheLineWidth | Cache line data |
| `icache_resp_txn_id` | TxnIdWidth | Transaction ID (matches request) |
| `icache_resp_fault` | FaultWidth | Translation fault (0 = no fault) |
| `icache_resp_retry` | 1 | NACK — MSHR full, retry later |

### 1.3 I-Cache → Memory: Request Port

Outstanding memory fetch requests on cache miss. Uses coalescing MSHRs — multiple misses to the same cache line are merged.

| Signal | Width | Description |
|--------|-------|-------------|
| `mem_req_valid` | 1 | Memory request valid |
| `mem_req_ready` | 1 | Memory ready to accept |
| `mem_req_paddr` | AddrWidth | Physical address (post-ITLB translation) |
| `mem_req_size` | log2(CacheLineWidth) | Transfer size in bytes |
| `mem_req_mshr_id` | MSHRIdWidth | MSHR entry ID for response matching |
| `mem_req_tid` | ThreadIdWidth | Thread ID |

### 1.4 Memory → I-Cache: Response Port

| Signal | Width | Description |
|--------|-------|-------------|
| `mem_resp_valid` | 1 | Memory response valid |
| `mem_resp_ready` | 1 | I-cache ready to accept |
| `mem_resp_data` | CacheLineWidth | Cache line data from memory |
| `mem_resp_mshr_id` | MSHRIdWidth | MSHR entry ID |
| `mem_resp_error` | 1 | Memory error (uncorrectable) |

### 1.5 I-Cache → ITLB: Request Port

ITLB lookup happens in parallel with cache tag comparison. The ITLB is internal to the I-cache block.

| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_req_valid` | 1 | Translation request valid |
| `itlb_req_vaddr` | AddrWidth | Virtual address to translate |
| `itlb_req_tid` | ThreadIdWidth | Thread ID (selects ASID) |
| `itlb_req_type` | 2 | Access type: Execute (0) |

### 1.6 ITLB → I-Cache: Response Port

| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_resp_valid` | 1 | Translation complete |
| `itlb_resp_paddr` | AddrWidth | Translated physical address |
| `itlb_resp_fault` | FaultWidth | Translation fault (0 = no fault) |
| `itlb_resp_perm` | 3 | Page permissions (R/W/X bits) |

### 1.7 Flush/Invalidate Control

Software-initiated cache maintenance operations (for self-modifying code, context switch).

| Signal | Width | Description |
|--------|-------|-------------|
| `flush_req_valid` | 1 | Flush request valid |
| `flush_req_type` | 2 | 0: invalidate all, 1: invalidate by VA, 2: invalidate by VA range |
| `flush_req_vaddr` | AddrWidth | Virtual address (for type 1, 2) |
| `flush_req_vaddr_end` | AddrWidth | End address (for type 2) |
| `flush_req_tid` | ThreadIdWidth | Thread ID |
| `flush_ack` | 1 | Flush complete |

---

## 2. Internal Data Structures

### 2.1 Cache Tag Array

Virtually indexed, virtually tagged (VIVT) SRAM array.

| Component | Description |
|-----------|-------------|
| `tag[NumSets][Assoc]` | Tag SRAM: `{vtag[VTAG_WIDTH], valid, dirty}` per way |
| `data[NumSets][Assoc]` | Data SRAM: `CacheLineWidth` bytes per way |
| `plru[NumSets]` | Pseudo-LRU tree state per set: `Assoc - 1` bits per set |

**Derived parameters:**
- `NumSets = CacheSize / (Assoc × CacheLineWidth)`
- `IndexWidth = log2(NumSets)`
- `BlockOffsetWidth = log2(CacheLineWidth)`
- `VTAG_WIDTH = AddrWidth - IndexWidth - BlockOffsetWidth`

**Index/Tag extraction:**
```
index = vaddr[BlockOffsetWidth +: IndexWidth]
vtag  = vaddr[BlockOffsetWidth + IndexWidth +: VTAG_WIDTH]
```

### 2.2 ITLB

Small fully-associative TLB for instruction fetch translations.

| Component | Description |
|-----------|-------------|
| `entries[ITLBSize]` | `{vpage[VPN_WIDTH], ppage[PPN_WIDTH], asid[ASIDWidth], perm[3], valid, global}` |
| `lru` | True LRU counter for replacement |

**Parameters:**
- `ITLBSize`: number of entries (default 16)
- `VPN_WIDTH = AddrWidth - PageOffsetWidth`
- `PPN_WIDTH = AddrWidth - PageOffsetWidth`
- `PageOffsetWidth = 12` (4KB pages)

**Lookup:**
```
vpage = vaddr[PageOffsetWidth +: VPN_WIDTH]
match = entries[i] where entries[i].vpage == vpage && entries[i].asid == asid[tid] && entries[i].valid
```

### 2.3 Coalescing MSHRs

Track outstanding cache misses. Multiple requests to the same cache line are coalesced into one MSHR entry.

| Component | Description |
|-----------|-------------|
| `mshr[NumMSHRs]` | MSHR entries (see fields below) |
| `mshr_free_list` | Free MSHR ID stack |

**MSHR entry fields:**

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | MSHR entry is active |
| `paddr` | AddrWidth | Physical address of missing line |
| `vaddr` | AddrWidth | Original virtual address (for tag write on fill) |
| `index` | IndexWidth | Cache set index |
| `vtag` | VTAG_WIDTH | Virtual tag (for tag write on fill) |
| `tid` | ThreadIdWidth | Requesting thread |
| `waiters[N]` | TxnIdWidth × MaxWaiters | List of txn_ids waiting for this line |
| `num_waiters` | log2(MaxWaiters+1) | Number of coalesced waiters |
| `issued` | 1 | Memory request has been issued |
| `itlb_hit` | 1 | ITLB translation completed |
| `fault` | FaultWidth | Translation fault (if any) |

**Parameters:**
- `NumMSHRs`: number of MSHR entries (default 4)
- `MaxWaiters`: max coalesced requests per MSHR (default 8)
- `MSHRIdWidth = log2(NumMSHRs)`

### 2.4 Per-Thread State

| Variable | Type | Description |
|----------|------|-------------|
| `asid[tid]` | ASIDWidth | Address space identifier for ITLB lookup |

### 2.5 Global State

| Variable | Type | Description |
|----------|------|-------------|
| `cacheActive` | 1 | Any MSHR active or request being processed |
| `flushInProgress` | 1 | Flush operation in progress |

---

## 3. Functionalities

### 3.1 Cache Lookup and ITLB Translation (Parallel)

**Description:** On each request, perform VIVT cache lookup and ITLB translation in parallel. Cache hit returns data immediately. Cache miss allocates MSHR. ITLB fault overrides cache hit (permission denied).

**Trigger:** `icache_req_valid && icache_req_ready`.

**Input data:** `icache_req_vaddr`, `icache_req_tid`, `icache_req_txn_id`.

**Output data:** `icache_resp_data` + `icache_resp_txn_id` (hit), or MSHR allocation (miss), or `icache_resp_fault` (ITLB fault).

**Pseudo code:**
```
processRequest(req):
    index = req.vaddr[BlockOffsetWidth +: IndexWidth]
    vtag  = req.vaddr[BlockOffsetWidth + IndexWidth +: VTAG_WIDTH]

    // Parallel: ITLB lookup + cache tag comparison
    itlb_result = itlb_lookup(req.vaddr, req.tid)    // 1-cycle
    hit_way = -1
    for way in 0..Assoc-1:
        if tag[index][way].vtag == vtag && tag[index][way].valid:
            hit_way = way

    // Wait for both results (same cycle for ITLB hit)
    if !itlb_result.hit:
        // ITLB miss: page table walk needed
        allocateMSHR_for_ITLBMiss(req, index, vtag)
        return

    // ITLB hit: check permission
    if itlb_result.fault != 0:
        // Translation fault (page fault, permission denied)
        sendResponse(req.txn_id, fault=itlb_result.fault)
        return

    if !(itlb_result.perm & PERM_EXECUTE):
        // Execute permission denied
        sendResponse(req.txn_id, fault=FAULT_PERM_DENIED)
        return

    // ITLB OK, check cache
    if hit_way >= 0:
        // Cache hit
        data = data[index][hit_way]
        sendResponse(req.txn_id, data=data, fault=0)
        updatePLRU(index, hit_way)
    else:
        // Cache miss
        paddr = itlb_result.paddr
        allocateMSHR(req, index, vtag, paddr)
```

### 3.2 ITLB Lookup

**Description:** Fully-associative lookup of virtual page number with ASID match. Returns physical page number and permissions.

**Trigger:** Part of `processRequest()` (parallel with cache lookup).

**Pseudo code:**
```
itlb_lookup(vaddr, tid):
    vpage = vaddr[PageOffsetWidth +: VPN_WIDTH]
    target_asid = asid[tid]
    for i in 0..ITLBSize-1:
        if entries[i].valid &&
           entries[i].vpage == vpage &&
           (entries[i].global || entries[i].asid == target_asid):
            updateLRU(i)
            return {hit=True, paddr=entries[i].ppage << PageOffsetWidth | vaddr[0:PageOffsetWidth],
                    perm=entries[i].perm, fault=0}
    return {hit=False}    // ITLB miss → page table walk
```

### 3.3 ITLB Miss — Page Table Walk

**Description:** On ITLB miss, initiate a page table walk via memory interface. The requesting MSHR waits for the walk to complete.

**Trigger:** ITLB lookup returns `hit=False`.

**Pseudo code:**
```
itlbMissWalk(mshr_id, vaddr, tid):
    // Allocate MSHR in ITLB-miss state
    mshr[mshr_id].itlb_hit = False
    mshr[mshr_id].issued = False

    // Issue page table walk request to memory
    ptw_paddr = walkBaseAddr + (vaddr[PageOffsetWidth +: VPN_WIDTH] * PTE_SIZE)
    mem_req_valid = 1
    mem_req_paddr = ptw_paddr
    mem_req_mshr_id = mshr_id
    mem_req_tid = tid

    // On memory response: parse PTE, fill ITLB entry
    onPTWResponse(mshr_id, pte_data):
        pte = parsePTE(pte_data)
        if pte.valid:
            // Fill ITLB
            replace_idx = lru_replace()
            entries[replace_idx] = {vpage=..., ppage=..., asid=asid[tid],
                                     perm=pte.perm, valid=True, global=pte.global}
            // Retry the original request (now ITLB will hit)
            retryRequest(mshr_id)
        else:
            // Page fault
            mshr[mshr_id].fault = FAULT_PAGE_FAULT
            respondToWaiters(mshr_id)
```

### 3.4 MSHR Allocation and Coalescing

**Description:** On cache miss, allocate an MSHR entry. If an MSHR already exists for the same cache line, coalesce (add txn_id to waiter list).

**Trigger:** Cache miss in `processRequest()`.

**Pseudo code:**
```
allocateMSHR(req, index, vtag, paddr):
    // Check for existing MSHR for same line
    for i in 0..NumMSHRs-1:
        if mshr[i].valid && mshr[i].paddr[~:BlockOffsetWidth] == paddr[~:BlockOffsetWidth]:
            // Coalesce
            if mshr[i].num_waiters < MaxWaiters:
                mshr[i].waiters[mshr[i].num_waiters] = req.txn_id
                mshr[i].num_waiters++
            else:
                // Too many waiters: NACK
                sendResponse(req.txn_id, retry=1)
            return

    // Allocate new MSHR
    mshr_id = mshr_free_list.pop()
    if mshr_id == INVALID:
        // No free MSHRs: NACK
        sendResponse(req.txn_id, retry=1)
        return

    mshr[mshr_id] = {valid=1, paddr=paddr, vaddr=req.vaddr, index=index,
                      vtag=vtag, tid=req.tid, itlb_hit=True, issued=False,
                      fault=0, num_waiters=1, waiters[0]=req.txn_id}

    // Issue memory request
    issueMemoryFetch(mshr_id)
```

### 3.5 Memory Fetch

**Description:** Issue memory request for missing cache line. One request per MSHR.

**Trigger:** MSHR allocated with `issued=False`.

**Pseudo code:**
```
issueMemoryFetch(mshr_id):
    if !mem_req_ready: return
    mem_req_valid = 1
    mem_req_paddr = mshr[mshr_id].paddr
    mem_req_size = CacheLineWidth
    mem_req_mshr_id = mshr_id
    mem_req_tid = mshr[mshr_id].tid
    mshr[mshr_id].issued = True
```

### 3.6 Cache Fill

**Description:** On memory response, fill the cache line and respond to all waiters.

**Trigger:** `mem_resp_valid` with matching `mshr_id`.

**Pseudo code:**
```
cacheFill(mem_resp):
    mshr_id = mem_resp.mshr_id
    m = mshr[mshr_id]

    if mem_resp.error:
        // Memory error: respond with fault to all waiters
        for w in 0..m.num_waiters-1:
            sendResponse(m.waiters[w], fault=FAULT_MEMORY_ERROR)
        freeMSHR(mshr_id)
        return

    // Select victim way (pseudo-LRU)
    victim_way = plru_replace(m.index)

    // Fill cache line
    tag[m.index][victim_way] = {vtag=m.vtag, valid=1, dirty=0}
    data[m.index][victim_way] = mem_resp.data
    updatePLRU(m.index, victim_way)

    // Respond to all waiters
    for w in 0..m.num_waiters-1:
        sendResponse(m.waiters[w], data=mem_resp.data, fault=0)

    freeMSHR(mshr_id)
```

### 3.7 Pseudo-LRU Replacement

**Description:** Tree-based pseudo-LRU for way selection on cache fill.

**Pseudo code:**
```
plru_replace(index):
    // Walk tree: 0 = go left, 1 = go right
    way = 0
    for level in 0..log2(Assoc)-1:
        bit = plru[index][way]
        way = way * 2 + 1 + bit    // left child or right child
    return way

updatePLRU(index, accessed_way):
    // Update tree: set bits to point AWAY from accessed way
    way = 0
    for level in 0..log2(Assoc)-1:
        bit = accessed_way[log2(Assoc)-1-level]    // MSB first
        plru[index][way] = !bit    // point away
        way = way * 2 + 1 + bit
```

### 3.8 Flush/Invalidate

**Description:** Software-initiated cache maintenance. Invalidates cache lines without writing back (I-cache is never dirty).

**Trigger:** `flush_req_valid`.

**Pseudo code:**
```
processFlush(req):
    flushInProgress = 1
    case req.type:
        0: // Invalidate all
            for set in 0..NumSets-1:
                for way in 0..Assoc-1:
                    tag[set][way].valid = 0
        1: // Invalidate by VA
            index = req.vaddr[BlockOffsetWidth +: IndexWidth]
            vtag = req.vaddr[BlockOffsetWidth + IndexWidth +: VTAG_WIDTH]
            for way in 0..Assoc-1:
                if tag[index][way].vtag == vtag:
                    tag[index][way].valid = 0
        2: // Invalidate by VA range
            for set in 0..NumSets-1:
                for way in 0..Assoc-1:
                    if tag[set][way].vtag in range(req.vaddr, req.vaddr_end):
                        tag[set][way].valid = 0
    flushInProgress = 0
    flush_ack = 1
```

### 3.9 NACK Handling

**Description:** When all MSHRs are full or waiter list is full, NACK the request. Fetch must retry.

**Trigger:** MSHR allocation failure in `allocateMSHR()`.

**Action:** `sendResponse(txn_id, retry=1)`. Fetch sets `cacheBlocked[tid]=1` and retries later.

---

## 4. Timing

### 4.1 Pipeline Decomposition

| Stage | Cycles | Function |
|-------|--------|----------|
| **C0: Request Accept** | 1 | Accept request, extract index/vtag, initiate ITLB lookup + tag comparison |
| **C1: Lookup + ITLB** | 1 | Tag comparison result, ITLB result. Hit: schedule response. Miss: allocate MSHR |
| **C2: Response Send** | 1 | Send response data to Fetch (hit path) or issue memory fetch (miss path) |

**Hit latency: 2 cycles** (C0 request → C2 response available).
**Miss latency: 2 + memory_latency cycles.**

### 4.2 ITLB Access Latency

| Event | Latency | Notes |
|-------|---------|-------|
| ITLB hit | 1 cycle | Parallel with cache lookup, result available in C1 |
| ITLB miss (page table walk) | Variable (5–30+ cycles) | MSHR waits for walk; other requests may proceed |
| ITLB fault | 1 cycle | Reported in C1, response sent in C2 |

### 4.3 Memory Access Latency

| Event | Latency | Notes |
|-------|---------|-------|
| L2 hit | 4–8 cycles | Depends on L2 configuration |
| L2 miss (memory access) | 30–100+ cycles | Depends on memory system |
| Memory error | Same as hit/miss | Reported via `mem_resp_error` |

### 4.4 Throughput

| Scenario | Throughput | Notes |
|----------|-----------|-------|
| Cache hit | 1 request/cycle | Pipelined: C0/C1/C2 can process 3 requests simultaneously |
| Cache miss (MSHR available) | 1 request/cycle | MSHR allocated, pipeline continues |
| MSHR full | 0 requests | NACK all incoming requests until MSHR freed |
| ITLB miss | 1 request/cycle | Other requests with ITLB hits continue |

### 4.5 Per-Cycle Phase Ordering

```
Cycle N (tick):
  Phase 1: Request Processing
    - Accept new request from Fetch (if icache_req_ready)
    - Extract index/vtag, initiate ITLB lookup + tag comparison
  Phase 2: Lookup Resolution
    - Process ITLB result + tag comparison result
    - Hit: schedule response
    - Miss + ITLB hit: allocate MSHR, issue memory fetch
    - Miss + ITLB miss: allocate MSHR, issue page table walk
    - Fault: schedule fault response
  Phase 3: Memory Response Processing
    - Process memory response (cache fill)
    - Process page table walk response (ITLB fill + retry)
  Phase 4: Response Send
    - Send hit/fault responses to Fetch
    - Send NACK responses to Fetch
  Phase 5: Flush Processing
    - Process pending flush request (if any)
```

---

## 5. Major Data Flows

### 5.1 Cache Hit Flow

```
Fetch: icache_req (vaddr, txn_id) → I-Cache
    ↓ (C0: accept request)
I-Cache: parallel ITLB lookup + tag compare
    ↓ (C1: ITLB hit + cache hit)
I-Cache: permission check OK
    ↓ (C2: send response)
Fetch: icache_resp (data, txn_id, fault=0)
```

### 5.2 Cache Miss Flow

```
Fetch: icache_req (vaddr, txn_id) → I-Cache
    ↓ (C0-C1: ITLB hit + cache miss)
I-Cache: allocate MSHR → issue memory fetch
    ↓ (memory latency)
Memory: mem_resp (data, mshr_id) → I-Cache
    ↓ (cache fill + respond to waiters)
I-Cache: icache_resp (data, txn_id, fault=0) → Fetch
```

### 5.3 ITLB Miss Flow

```
Fetch: icache_req (vaddr, txn_id) → I-Cache
    ↓ (C0-C1: ITLB miss)
I-Cache: allocate MSHR → issue page table walk to memory
    ↓ (PTW latency: 5-30+ cycles)
Memory: mem_resp (PTE data, mshr_id) → I-Cache
    ↓ (parse PTE, fill ITLB)
I-Cache: retry original request → ITLB now hits
    ↓ (proceed to cache hit or miss flow)
```

### 5.4 ITLB Fault Flow

```
Fetch: icache_req (vaddr, txn_id) → I-Cache
    ↓ (C0-C1: ITLB hit but fault or permission denied)
I-Cache: icache_resp (txn_id, fault=FAULT) → Fetch
```

### 5.5 MSHR Coalescing Flow

```
Fetch: icache_req (vaddr=A, txn_id=1) → I-Cache (miss, MSHR allocated)
Fetch: icache_req (vaddr=A, txn_id=2) → I-Cache (same line, coalesced into same MSHR)
Fetch: icache_req (vaddr=B, txn_id=3) → I-Cache (different line, new MSHR)
    ↓ (memory returns line A)
I-Cache: fill cache, respond to txn_id=1 and txn_id=2
    ↓ (memory returns line B)
I-Cache: fill cache, respond to txn_id=3
```

### 5.6 Flush Flow

```
Software: IC IVAU instruction → Commit
    ↓
Commit: flush_req (type=1, vaddr=X) → I-Cache
    ↓ (invalidate matching lines)
I-Cache: flush_ack → Commit
```

---

## 6. Control FSM States, Transitions and Actions

### 6.1 I-Cache Pipeline FSM (Per-Request, 4 States)

The I-cache is pipelined — each request flows through C0→C1→C2 independently. The FSM below describes the per-request state machine.

```
    +--------+     accept      +----------+     resolve     +-----------+
    |  Idle  |---------------->| LookingUp |---------------->| Responding |
    +--------+                 +-----+----+                 +-----+-----+
         ^                           |                            |
         |                           | ITLB miss                  |
         |                           v                            |
         |                    +------+------+                     |
         |                    | WaitingPTW |                     |
         |                    +-----+------+                     |
         |                          | PTW complete                |
         +--------------------------+----------------------------+
```

### 6.2 State Descriptions

| State | Description |
|-------|-------------|
| `Idle` | No request being processed in this pipeline slot |
| `LookingUp` | Request accepted, ITLB lookup + tag comparison in progress |
| `Responding` | Lookup complete, sending response (hit or fault) or allocating MSHR (miss) |
| `WaitingPTW` | ITLB miss, waiting for page table walk to complete |

### 6.3 MSHR State Machine (Per-MSHR, 4 States)

```
    +------+    allocate     +-----------+    mem_req     +------------+
    | Free |---------------->| Allocated |--------------->| WaitingMem |
    +------+                 +-----+-----+                +------+-----+
         ^                         |                             |
         |                         | ITLB miss                   |
         |                         v                             |
         |                  +------+------+                      |
         |                  | WaitingPTW |----------------------+
         |                  +------+------+
         |                         |
         +-------------------------+  (fill complete → respond → free)
```

| State | Description |
|-------|-------------|
| `Free` | MSHR entry available |
| `Allocated` | MSHR allocated, ITLB hit, memory fetch not yet issued |
| `WaitingPTW` | ITLB miss, page table walk in progress |
| `WaitingMem` | Memory fetch issued, waiting for response |

### 6.4 MSHR State Transition Table

| Current State | Condition | Next State | Action |
|---------------|-----------|------------|--------|
| `Free` | Cache miss + ITLB hit | `Allocated` | Fill MSHR fields, add txn_id as waiter |
| `Free` | Cache miss + ITLB miss | `WaitingPTW` | Fill MSHR fields, issue PTW request |
| `Allocated` | Memory request issued | `WaitingMem` | `mem_req_valid=1` |
| `Allocated` | Coalesced request arrives | `Allocated` | Add txn_id to waiter list |
| `WaitingPTW` | PTW response (valid PTE) | `Allocated` | Fill ITLB entry, retry request |
| `WaitingPTW` | PTW response (fault) | `Free` | Respond to all waiters with fault |
| `WaitingMem` | Memory response (success) | `Free` | Cache fill, respond to all waiters |
| `WaitingMem` | Memory response (error) | `Free` | Respond to all waiters with memory error |
| `WaitingMem` | Coalesced request arrives | `WaitingMem` | Add txn_id to waiter list |

### 6.5 Global Status

| Status | Condition |
|--------|-----------|
| `Active` | Any MSHR in non-Free state, or pipeline slot in non-Idle state |
| `Idle` | All MSHRs Free, all pipeline slots Idle |

### 6.6 Reset and Initialization

| State | Reset Value |
|-------|-------------|
| `tag[set][way].valid` | 0 (all lines invalid) |
| `plru[set]` | 0 |
| `mshr[i].valid` | 0 (all MSHRs free) |
| `itlb.entries[i].valid` | 0 (all ITLB entries invalid) |
| `asid[tid]` | 0 |
| `flushInProgress` | 0 |

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `CacheSize` | Configurable | Total I-cache size in bytes |
| `Assoc` | Configurable | Associativity (ways) |
| `CacheLineWidth` | 64 | Cache line size in bytes |
| `NumSets` | `CacheSize / (Assoc × CacheLineWidth)` | Number of sets (derived) |
| `ITLBSize` | 16 | Number of ITLB entries |
| `NumMSHRs` | 4 | Number of MSHR entries |
| `MaxWaiters` | 8 | Max coalesced requests per MSHR |
| `PageOffsetWidth` | 12 | Page offset bits (4KB pages) |
| `ASIDWidth` | 16 | Address space identifier width |
| `AddrWidth` | 40–64 | Virtual/physical address width |
| `FaultWidth` | 8–16 | Fault encoding width |
| `TxnIdWidth` | `log2(NumMSHRs × MaxWaiters × numThreads)` | Transaction ID width |
