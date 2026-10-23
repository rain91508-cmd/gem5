# I-Cache Block — Block Specification

> **Parent spec:** none (standalone component spec per ADR o3_core 0003; was previously a child of [Frontend_Block_Spec.md](Frontend_Block_Spec.md))
> **Sibling specs:** [Fetch_Block_Spec.md](Fetch_Block_Spec.md)
> **gem5 reference:** `src/mem/cache/`, `src/cpu/o3/inst_queue.hh`

---

## 1. Interfaces and Signals

### 1.1 Fetch → I-Cache: Request Port

Fetch issues **window-aligned** virtual address requests with globally unique transaction IDs: `icache_req_size`
bytes, starting at an address aligned to that size (ADR-0052 D14 rebased the fetch unit from the cache line to the
`FT_SIZE` window, and the two are equal only when `FT_SIZE == CacheBlkSize`). The I-cache performs VIVT lookup,
consults an external ITLB on misses, and returns data or fault information.

**What a sub-line request means against a line-granular cache.** Storage, tags and the index stay line-granular —
`BlockOffsetWidth = log2(CacheLineWidth)` selects the way's line, and a window request is answered *out of that
line*. The one thing the geometry must guarantee is that a request never straddles a line, and it is guaranteed by
construction rather than by a runtime split: the front end refuses, at elaboration, a window wider than the cache
line (`FT_SIZE <= CacheBlkSize`), so one request always lies inside one line. The response therefore carries the
requested width, not a line, and the line that answered it is shared by every window that names it — which is also
why coalescing is legal only at *equal* widths (§1.2, ADR-0052 D2).

| Signal | Width | Description |
|--------|-------|-------------|
| `icache_req_valid` | 1 | Request valid |
| `icache_req_ready` | 1 | I-cache ready to accept request |
| `icache_req_vaddr` | AddrWidth | Virtual address, aligned to `icache_req_size` |
| `icache_req_tid` | ThreadIdWidth | Thread ID (for ITLB ASID selection) |
| `icache_req_txn_id` | TxnIdWidth | Globally unique transaction ID |

### 1.2 I-Cache → Fetch: Response Port

Responses may arrive out-of-order relative to requests. Matched by `txn_id`. Includes fault information from ITLB translation.

| Signal | Width | Description |
|--------|-------|-------------|
| `icache_resp_valid` | 1 | Response valid |
| `icache_resp_ready` | 1 | Fetch ready to accept response |
| `icache_resp_data` | CacheLineWidth (max) | The `icache_req_size` bytes of the line the request named; the field is sized to a line because a line is the maximum width |
| `icache_resp_txn_id` | TxnIdWidth | Transaction ID (matches request) |
| `icache_resp_fault` | FaultWidth | Translation fault (0 = no fault) |

### 1.3 I-Cache → Memory: Request Port

Outstanding memory fetch requests on cache miss. Uses coalescing MSHRs — multiple misses to the same cache line **at the same requested width** are merged (ADR-0052 D2: the request carries a width, and a coalesced entry answers each waiter with *its own* window of the line).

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

ITLB lookup is performed only on a cache miss, after an MSHR has been allocated. The request carries the MSHR ID so the late response can be matched to the waiting MSHR.

| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_req_valid` | 1 | Translation request valid |
| `itlb_req_mshr_id` | MSHRIdWidth | MSHR entry ID for response matching |
| `itlb_req_vaddr` | AddrWidth | Virtual address to translate |
| `itlb_req_tid` | ThreadIdWidth | Thread ID (selects ASID) |
| `itlb_req_type` | 2 | Access type: Execute (0) |

### 1.6 ITLB → I-Cache: Response Port

| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_resp_valid` | 1 | Translation complete |
| `itlb_resp_mshr_id` | MSHRIdWidth | MSHR entry ID (matches request) |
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

Virtually indexed, virtually tagged (VIVT) SRAM array.  Execute permission from the ITLB is stored in the tag so that cache hits can be validated without a second ITLB lookup.

| Component | Description |
|-----------|-------------|
| `tag[NumSets][Assoc]` | Tag SRAM: `{vtag[VTAG_WIDTH], valid, dirty, perm[3]}` per way |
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

Track outstanding cache misses. Multiple requests to the same cache line are coalesced into one MSHR entry, provided they ask for the same width; a narrower request never joins a wider one.

| Component | Description |
|-----------|-------------|
| `mshr[NumMSHRs]` | MSHR entries (see fields below) |
| `mshr_free_list` | Free MSHR ID stack |

**MSHR entry fields:**

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | MSHR entry is active |
| `paddr` | AddrWidth | Physical address of missing line (filled after ITLB response) |
| `perm` | 3 | Execute permission from ITLB (stored in cache tag on fill) |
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

### 3.1 Cache Lookup and Permission Check

**Description:** On each request, perform VIVT cache lookup. On a hit, validate the stored execute permission; if permission is allowed, return data immediately. On a miss, allocate an MSHR and perform an ITLB lookup to obtain the physical address and permission to store in the cache tag.

**Trigger:** `icache_req_valid && icache_req_ready`.

**Input data:** `icache_req_vaddr`, `icache_req_tid`, `icache_req_txn_id`.

**Output data:** `icache_resp_data` + `icache_resp_txn_id` (hit), or MSHR allocation (miss), or `icache_resp_fault` (permission fault).

**Pseudo code:**
```
processRequest(req):
    index = req.vaddr[BlockOffsetWidth +: IndexWidth]
    vtag  = req.vaddr[BlockOffsetWidth + IndexWidth +: VTAG_WIDTH]

    // Cache tag comparison
    hit_way = -1
    for way in 0..Assoc-1:
        if tag[index][way].vtag == vtag && tag[index][way].valid:
            hit_way = way

    if hit_way >= 0:
        // Cache hit: validate stored execute permission
        if !(tag[index][hit_way].perm & PERM_EXECUTE):
            sendResponse(req.txn_id, fault=FAULT_PERM_DENIED)
            return
        data = data[index][hit_way]
        sendResponse(req.txn_id, data=data, fault=0)
        updatePLRU(index, hit_way)
        return

    // Cache miss: allocate MSHR and request ITLB translation
    allocateMSHR(req, index, vtag)
```

### 3.2 ITLB Lookup

**Description:** Fully-associative lookup of virtual page number with ASID match. Returns physical page number and permissions.  Invoked only on a cache miss, after an MSHR has been allocated.  The request and response are identified by the MSHR ID.

**Trigger:** Cache miss in `processRequest()`.

**Input data:** `mshr_id`, `vaddr`, `tid`.

**Output data:** `itlb_resp_paddr`, `itlb_resp_perm`, `itlb_resp_fault`.

**Pseudo code:**
```
itlb_lookup(mshr_id, vaddr, tid):
    vpage = vaddr[PageOffsetWidth +: VPN_WIDTH]
    target_asid = asid[tid]
    for i in 0..ITLBSize-1:
        if entries[i].valid &&
           entries[i].vpage == vpage &&
           (entries[i].global || entries[i].asid == target_asid):
            updateLRU(i)
            return {hit=True, mshr_id=mshr_id,
                    paddr=entries[i].ppage << PageOffsetWidth | vaddr[0:PageOffsetWidth],
                    perm=entries[i].perm, fault=0}
    return {hit=False, mshr_id=mshr_id}    // ITLB miss → page table walk
```

### 3.3 ITLB Miss — Page Table Walk

**Description:** On an internal ITLB miss, the external ITLB performs a page table walk.  The I-cache is unaware of the PTW details; it simply waits for the eventual ITLB response identified by the original `mshr_id`.  If the walk succeeds, the ITLB responds with a hit; if it fails, it responds with a fault.

**Trigger:** ITLB lookup returns `hit=False` inside the external ITLB.

**Pseudo code (external ITLB behavior):**
```
itlbMissWalk(mshr_id, vaddr, tid):
    // Issue page table walk request to memory
    ptw_paddr = walkBaseAddr + (vaddr[PageOffsetWidth +: VPN_WIDTH] * PTE_SIZE)
    issue memory request for PTE

    // On memory response: parse PTE, fill ITLB entry
    onPTWResponse(mshr_id, pte_data):
        pte = parsePTE(pte_data)
        if pte.valid:
            // Fill ITLB
            replace_idx = lru_replace()
            entries[replace_idx] = {vpage=..., ppage=..., asid=asid[tid],
                                     perm=pte.perm, valid=True, global=pte.global}
            // Respond to I-cache (ITLB hit)
            send_itlb_resp(mshr_id, paddr=..., perm=..., fault=0)
        else:
            // Page fault
            send_itlb_resp(mshr_id, fault=FAULT_PAGE_FAULT)
```

### 3.4 MSHR Allocation, Coalescing, and ITLB Request

**Description:** On cache miss, allocate an MSHR entry. If an MSHR already exists for the same cache line **and the same requested width**, coalesce (add txn_id and the waiter's own address to the waiter list; the fill then answers each waiter with the window it asked for).  A newly allocated MSHR initially waits for the ITLB translation; once the translation returns, the memory fetch is issued.

**Trigger:** Cache miss in `processRequest()`.

**Pseudo code:**
```
allocateMSHR(req, index, vtag):
    // Check for existing MSHR for same line (must match virtual line address)
    for i in 0..NumMSHRs-1:
        if mshr[i].valid && mshr[i].vaddr[~:BlockOffsetWidth] == req.vaddr[~:BlockOffsetWidth]:
            // Coalesce
            if mshr[i].num_waiters < MaxWaiters:
                mshr[i].waiters[mshr[i].num_waiters] = req.txn_id
                mshr[i].num_waiters++
            else:
                // Too many waiters: deassert icache_req_ready
                return
            return

    // Allocate new MSHR
    mshr_id = mshr_free_list.pop()
    if mshr_id == INVALID:
        // No free MSHRs: deassert icache_req_ready
        return

    mshr[mshr_id] = {valid=1, vaddr=req.vaddr, index=index,
                      vtag=vtag, tid=req.tid, itlb_hit=False, issued=False,
                      fault=0, num_waiters=1, waiters[0]=req.txn_id}

    // Issue ITLB translation request
    itlb_req_valid = 1
    itlb_req_mshr_id = mshr_id
    itlb_req_vaddr = req.vaddr
    itlb_req_tid = req.tid
    itlb_req_type = Execute
```

### 3.5 Memory Fetch

**Description:** Issue memory request for missing cache line after the ITLB translation has returned. One request per MSHR.

**Trigger:** MSHR allocated with `itlb_hit=True` and `issued=False`.

**Pseudo code:**
```
issueMemoryFetch(mshr_id):
    if !mem_req_ready: return
    if !mshr[mshr_id].itlb_hit: return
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

    // Fill cache line, storing execute permission from ITLB
    tag[m.index][victim_way] = {vtag=m.vtag, valid=1, dirty=0, perm=m.perm}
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

**Who drives it (2026-10-14).** In this model, nothing outside the block. Fetch used to issue
`FLUSH_INVALIDATE_ALL` on **every retired store** (ADR 0011 item 3) and that driver is deleted as
over-specification (ADR-0052 D10); the event that would legitimately want it is `fence.i`, which reaches the
front end only as a squash. The port keeps its contract and its block tests because a wired instruction-side
cache would need it — the configuration that runs the riscv-tests does not have one: the bare-metal testbench
answers `icache_req` by reading live memory, so no stored line can go stale there.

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

### 3.9 Backpressure Handling

**Description:** When all MSHRs are full or waiter list is full, the I-cache deasserts `icache_req_ready` to stall Fetch. Fetch retries naturally via the valid/ready handshake.

**Trigger:** MSHR allocation failure in `allocateMSHR()`.

**Action:** Deassert `icache_req_ready`. Fetch holds the request until `icache_req_ready` is reasserted.

---

## 4. Timing

### 4.1 Pipeline Decomposition

| Stage | Cycles | Function |
|-------|--------|----------|
| **C0: Request Accept** | 1 | Accept request, extract index/vtag, perform tag comparison |
| **C1: Lookup** | 1 | Tag comparison result. Hit: validate stored permission and schedule response. Miss: allocate MSHR, issue ITLB request |
| **C2: Response Send** | 1 | Send response data to Fetch (hit path) or wait for ITLB response / issue memory fetch (miss path) |

**Hit latency: 2 cycles** (C0 request → C2 response available).  The hit path no longer requires an ITLB lookup because execute permission is stored in the cache tag.
**Miss latency: 2 + itlb_latency + memory_latency cycles.**

### 4.2 ITLB Access Latency

ITLB lookup is performed only on cache misses.

| Event | Latency | Notes |
|-------|---------|-------|
| ITLB hit | 1 cycle | MSHR allocated in C1, translation result available in C2 |
| ITLB miss (page table walk) | Variable (5–30+ cycles) | MSHR waits for walk; other requests may proceed |
| ITLB fault | 1 cycle | Reported after ITLB lookup, fault response sent to all waiters |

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
| Cache miss (MSHR available) | 1 request/cycle | MSHR allocated, ITLB lookup issued, pipeline continues |
| MSHR full | 0 requests | Deassert `icache_req_ready` until MSHR freed |
| ITLB miss | 1 request/cycle | Only the missing MSHR waits; other hits/misses proceed |

### 4.5 Per-Cycle Phase Ordering

```
Cycle N (tick):
  Phase 1: Request Processing
    - Accept new request from Fetch (if icache_req_ready)
    - Extract index/vtag, perform tag comparison
  Phase 2: Lookup Resolution
    - Process tag comparison result
    - Hit: validate stored permission, schedule response
    - Miss: allocate MSHR, issue ITLB request
  Phase 3: ITLB Response Processing
    - Process ITLB response matched by MSHR ID
    - Translation fault: respond to all waiters, free MSHR
    - Translation OK: store paddr/perm in MSHR, issue memory fetch
  Phase 4: Memory Response Processing
    - Process memory response (cache fill)
    - Process page table walk response (ITLB fill + retry)
  Phase 5: Response Send
    - Send hit/fault responses to Fetch
  Phase 6: Flush Processing
    - Process pending flush request (if any)
```

---

## 5. Major Data Flows

### 5.1 Cache Hit Flow

```
Fetch: icache_req (vaddr, txn_id) → I-Cache
    ↓ (C0: accept request)
I-Cache: tag compare
    ↓ (C1: cache hit)
I-Cache: validate stored execute permission
    ↓ (C2: send response)
Fetch: icache_resp (data, txn_id, fault=0)
```

### 5.2 Cache Miss Flow

```
Fetch: icache_req (vaddr, txn_id) → I-Cache
    ↓ (C0-C1: cache miss)
I-Cache: allocate MSHR → issue ITLB lookup (mshr_id)
    ↓ (C2: ITLB hit)
I-Cache: issue memory fetch
    ↓ (memory latency)
Memory: mem_resp (data, mshr_id) → I-Cache
    ↓ (cache fill + respond to waiters)
I-Cache: icache_resp (data, txn_id, fault=0) → Fetch
```

### 5.3 ITLB Miss Flow

```
Fetch: icache_req (vaddr, txn_id) → I-Cache
    ↓ (C0-C1: cache miss)
I-Cache: allocate MSHR → issue ITLB lookup (mshr_id)
    ↓ (C2: ITLB miss)
I-Cache: issue page table walk to memory
    ↓ (PTW latency: 5-30+ cycles)
Memory: mem_resp (PTE data, mshr_id) → I-Cache
    ↓ (parse PTE, fill ITLB)
I-Cache: retry original request → ITLB now hits
    ↓ (proceed to cache hit or miss flow)
```

### 5.4 ITLB Fault Flow

```
Fetch: icache_req (vaddr, txn_id) → I-Cache
    ↓ (C0-C1: cache miss)
I-Cache: allocate MSHR → issue ITLB lookup (mshr_id)
    ↓ (C2: ITLB fault or execute permission denied)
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

### 6.1 I-Cache Pipeline FSM (Per-Request, 3 States)

The I-cache is pipelined — each request flows through C0→C1→C2 independently. The FSM below describes the per-request state machine.

```
    +--------+     accept      +----------+     resolve     +-----------+
    |  Idle  |---------------->| LookingUp |---------------->| Responding |
    +--------+                 +-----+----+                 +-----+-----+
         ^                                                        |
         +--------------------------------------------------------+
```

### 6.2 State Descriptions

| State | Description |
|-------|-------------|
| `Idle` | No request being processed in this pipeline slot |
| `LookingUp` | Request accepted, tag comparison in progress |
| `Responding` | Lookup complete, sending response (hit or fault) or allocating MSHR (miss) |

### 6.3 MSHR State Machine (Per-MSHR, 4 States)

```
    +------+    allocate      +------------+   itlb_resp   +-----------+
    | Free |----------------->| WaitingITLB |-------------->| Allocated |
    +------+                  +-----+------+               +-----+-----+
         ^                          |                             |
         |                          | coalesce                    | mem_req
         |                          v                             v
         |                   (waiter list)                +------------+
         |                                                | WaitingMem |
         |                                                +-----+------+
         |                                                      |
         +------------------------------------------------------+  (fill → respond → free)
```

| State | Description |
|-------|-------------|
| `Free` | MSHR entry available |
| `WaitingITLB` | MSHR allocated, ITLB request issued, waiting for translation |
| `Allocated` | ITLB translation received, memory fetch not yet issued |
| `WaitingMem` | Memory fetch issued, waiting for response |

### 6.4 MSHR State Transition Table

| Current State | Condition | Next State | Action |
|---------------|-----------|------------|--------|
| `Free` | Cache miss | `WaitingITLB` | Fill MSHR fields, add txn_id as waiter, issue ITLB request with `mshr_id` |
| `WaitingITLB` | ITLB response (hit) | `Allocated` | Store `paddr` and `perm` in MSHR |
| `WaitingITLB` | ITLB response (fault) | `Free` | Respond to all waiters with fault |
| `WaitingITLB` | Coalesced request arrives | `WaitingITLB` | Add txn_id to waiter list |
| `Allocated` | Memory request issued | `WaitingMem` | `mem_req_valid=1` |
| `Allocated` | Coalesced request arrives | `Allocated` | Add txn_id to waiter list |
| `WaitingMem` | Memory response (success) | `Free` | Cache fill (with stored `perm`), respond to all waiters |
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
