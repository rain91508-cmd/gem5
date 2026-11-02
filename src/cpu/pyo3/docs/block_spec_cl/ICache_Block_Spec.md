# I-Cache Block — Block Specification

> **Parent spec:** none (standalone component spec per ADR o3_core 0003; was previously a child of [Frontend_Block_Spec.md](Frontend_Block_Spec.md))
> **Sibling specs:** [Fetch_Block_Spec.md](Fetch_Block_Spec.md)
> **gem5 reference:** `src/mem/cache/`, `src/cpu/o3/inst_queue.hh`
>
> **VIPT restate (2026-10-31):** this spec supersedes the VIVT design in place, per
> plan-set [`2026-10-31-plan-set-icache-vipt.md`](../superpowers/plans/2026-10-31-plan-set-icache-vipt.md).
> The cache is now **VIPT**: set index from the virtual address, tag compare on the
> **physical** tag, translation on **every** access in parallel with the set lookup.
> The execute permission is checked from the fresh translation response (the VIVT
> spec's perm-in-tag is gone). The ITLB interface is re-keyed from miss-only/`mshr_id`
> to per-request/`txn_id`. The §1.1/§1.2 tables now reflect the actual
> `fetch_icache_ifc.py` field set (plan-set DECISION 1 VM context, ADR-0052 D2/D14
> `icache_req_size`, `icache_resp_fault_addr`).

---

## 1. Interfaces and Signals

### 1.1 Fetch → I-Cache: Request Port

Fetch issues **window-aligned** virtual address requests with globally unique transaction IDs: `icache_req_size`
bytes, starting at an address aligned to that size (ADR-0052 D14 rebased the fetch unit from the cache line to the
`FT_SIZE` window, and the two are equal only when `FT_SIZE == CacheBlkSize`). The I-cache performs VIPT lookup
(translating on every access via the external ITLB) and returns data or fault information.

The request carries the per-request I-side VM context (plan-set DECISION 1, 2026-08-13) so the ITLB can run the
Sv39 walk without any other state. MPRV/MPP do NOT apply to fetch (F5) — the fetch walker uses `cur_priv`
(the actual privilege) only.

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
| `icache_req_cur_priv` | 2 | Current privilege (fetch uses actual priv; MPRV/MPP do not apply, F5) |
| `icache_req_satp` | 64 | `satp` (Sv39 walk base + mode) |
| `icache_req_mxr` | 1 | `mstatus.MXR` |
| `icache_req_sum` | 1 | `mstatus.SUM` |
| `icache_req_v` | 1 | Virtualization mode (V) |
| `icache_req_force_virt` | 1 | Force-virtualized fetch |
| `icache_req_vsatp` | 64 | `vsatp` (two-stage, VS-level) |
| `icache_req_hgatp` | 64 | `hgatp` (two-stage, G-stage) |
| `icache_req_hade_m` | 1 | Hypervisor access delegation, M-level |
| `icache_req_hade_h` | 1 | Hypervisor access delegation, H-level |
| `icache_req_size` | log2(CacheLineWidth) | Requested width in bytes (ADR-0052 D2/D14). Default = whole line; the front end requests `FT_SIZE` |

### 1.2 I-Cache → Fetch: Response Port

Responses may arrive out-of-order relative to requests. Matched by `txn_id`. Includes fault information from
ITLB translation or memory access.

| Signal | Width | Description |
|--------|-------|-------------|
| `icache_resp_valid` | 1 | Response valid |
| `icache_resp_ready` | 1 | Fetch ready to accept response |
| `icache_resp_data` | CacheLineWidth (max) | The `icache_req_size` bytes of the line the request named; the field is sized to a line because a line is the maximum width |
| `icache_resp_txn_id` | TxnIdWidth | Transaction ID (matches request) |
| `icache_resp_fault` | FaultWidth | Fault code as an mcause value (0 = none; 12 = instruction page fault; 1 = instruction access fault — execute-permission denial or uncorrectable memory error) |
| `icache_resp_fault_addr` | AddrWidth | `mtval` — the faulting VA (plan-set DECISION 1; 0 when no fault) |

### 1.3 I-Cache → Memory: Request Port

Outstanding memory fetch requests on cache miss. Uses coalescing MSHRs — multiple misses to the same **physical**
cache line **at the same requested width** are merged (ADR-0052 D2: the request carries a width, and a coalesced
entry answers each waiter with *its own* window of the line; the VIPT restate rekeys the match from the virtual
line to the physical line — see §2.3).

| Signal | Width | Description |
|--------|-------|-------------|
| `mem_req_valid` | 1 | Memory request valid |
| `mem_req_ready` | 1 | Memory ready to accept |
| `mem_req_paddr` | AddrWidth | Physical address (post-ITLB translation) |
| `mem_req_size` | log2(CacheLineWidth) | Transfer size in bytes (a full line) |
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

### 1.5 I-Cache → ITLB: Translation Request Port

**Re-keyed by the VIPT restate:** translation happens on **every** request (the physical tag is needed for the
compare), not only on misses. The request/response pair is identified by the `txn_id` of the fetch request; the
ITLB may answer out of order and late (on an internal ITLB miss it runs the Sv39 walk first — §3.3).

| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_req_valid` | 1 | Translation request valid |
| `itlb_req_ready` | 1 | ITLB ready to accept |
| `itlb_req_txn_id` | TxnIdWidth | Transaction ID (matches the fetch request; response matching) |
| `itlb_req_vaddr` | AddrWidth | Virtual address to translate |
| `itlb_req_tid` | ThreadIdWidth | Thread ID (selects ASID) |
| `itlb_req_type` | 2 | Access type: Execute (0) |
| `itlb_req_cur_priv` / `itlb_req_satp` / `itlb_req_mxr` / `itlb_req_sum` / `itlb_req_v` / `itlb_req_force_virt` / `itlb_req_vsatp` / `itlb_req_hgatp` / `itlb_req_hade_m` / `itlb_req_hade_h` | (as §1.1) | The I-side VM context, copied from the fetch request (the ITLB owns the walk and needs it) |

### 1.6 ITLB → I-Cache: Translation Response Port

| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_resp_valid` | 1 | Translation complete (may be late / out of order) |
| `itlb_resp_ready` | 1 | I-cache ready to accept |
| `itlb_resp_txn_id` | TxnIdWidth | Transaction ID (matches request) |
| `itlb_resp_paddr` | AddrWidth | Translated physical address |
| `itlb_resp_perm` | 3 | Page permissions (R/W/X bits) |
| `itlb_resp_fault` | FaultWidth | Fault code as an mcause value (0 = none; 12 = instruction page fault; 0x14–0x17 guest faults in two-stage) |
| `itlb_resp_fault_addr` | AddrWidth | `mtval` — the faulting VA / GVA (0 when no fault) |

### 1.7 Flush/Invalidate Control

Software-initiated cache maintenance operations (for self-modifying code, context switch).

| Signal | Width | Description |
|--------|-------|-------------|
| `flush_req_valid` | 1 | Flush request valid |
| `flush_req_type` | 2 | 0: invalidate all cache lines **and all ITLB entries** (Q16: `sfence.vma` must invalidate address-translation caches — the type-0 raise on the serialize-after family carries both), 1: invalidate by VA (cache lines only), 2: invalidate by VA range (cache lines only) |
| `flush_req_vaddr` | AddrWidth | Virtual address (for type 1, 2) |
| `flush_req_vaddr_end` | AddrWidth | End address (for type 2) |
| `flush_req_tid` | ThreadIdWidth | Thread ID |
| `flush_req_cur_priv` … `flush_req_hade_h` | (as §1.1) | I-side VM context for VA→PA translation of type 1/2 flushes (type 0 ignores it). When `satp = 0` translation is the identity |
| `flush_ack` | 1 | Flush complete |

---

## 2. Internal Data Structures

### 2.1 Cache Tag Array

Virtually indexed, physically tagged (VIPT) SRAM array. The execute permission is **not** stored: every access
brings a fresh permission from the ITLB translation, so no stale-permission hazard exists after `sfence.vma`, and
ASID lives only in the ITLB.

| Component | Description |
|-----------|-------------|
| `tag[NumSets][Assoc]` | Tag SRAM: `{ptag[PTAG_WIDTH], valid}` per way |
| `data[NumSets][Assoc]` | Data SRAM: `CacheLineWidth` bytes per way |
| `plru[NumSets]` | Pseudo-LRU tree state per set: `Assoc - 1` bits per set |

**Derived parameters:**
- `NumSets = CacheSize / (Assoc × CacheLineWidth)`
- `IndexWidth = log2(NumSets)`
- `BlockOffsetWidth = log2(CacheLineWidth)`
- `PTAG_WIDTH = AddrWidth - IndexWidth - BlockOffsetWidth`

**Index/Tag extraction (VIPT):**
```
index = vaddr[BlockOffsetWidth +: IndexWidth]     # legal: index ⊆ page offset (below)
ptag  = paddr[BlockOffsetWidth + IndexWidth +: PTAG_WIDTH]
```

**VIPT geometry constraint (elaboration-enforced).** The set index must lie inside the page offset so that
synonyms cannot index different sets:
```
IndexWidth + BlockOffsetWidth <= PageOffsetWidth    (i.e. NumSets × CacheLineWidth <= 4 KB)
```
A configuration violating this is refused at construction (the same class of check as
`FT_SIZE <= CacheBlkSize`). No synonym detection or handling exists — the constraint removes the hazard.

### 2.2 ITLB

Small fully-associative TLB for instruction fetch translations, with its own Sv39 page-table walker (§3.3).
Owned outside the cache (`ITLBCL`); described here because the cache's contract depends on it.

| Component | Description |
|-----------|-------------|
| `entries[ITLBSize]` | `{vpage[VPN_WIDTH], ppage[PPN_WIDTH], asid[ASIDWidth], perm[3], valid, global}` |
| `recency_counter[ITLBSize]` + `recency_clock` | True LRU as a **recency timestamp** per entry plus a monotonic touch clock; the smallest counter is the victim. Not a permutation array (plan-set 2026-11-02 R10). |

**Parameters:**
- `ITLBSize`: number of entries (default 16)
- `VPN_WIDTH = AddrWidth - PageOffsetWidth`
- `PPN_WIDTH = AddrWidth - PageOffsetWidth`
- `PageOffsetWidth = 12` (4KB pages)

**Lookup (per-request, on every cache access):**
```
vpage = vaddr[PageOffsetWidth +: VPN_WIDTH]
match = entries[i] where entries[i].vpage == vpage && entries[i].asid == asid[tid] && entries[i].valid
```

### 2.3 Coalescing MSHRs

Track outstanding cache misses. **Miss determination happens after translation** (the physical tag is needed),
so an MSHR is always allocated with the `paddr` known. Multiple requests to the same **physical** cache line are
coalesced into one MSHR entry, provided they ask for the same width; a narrower request never joins a wider one.
Synonym misses (two VPNs, one PPN) therefore merge into a single fill.

| Component | Description |
|-----------|-------------|
| `mshr[NumMSHRs]` | MSHR entries (see fields below) |
| `mshr_free_list` | Free MSHR ID stack |

**MSHR entry fields:**

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | MSHR entry is active |
| `paddr` | AddrWidth | Physical address of the missing line — **the coalescing key base** |
| `size` | log2(CacheLineWidth) | Requested width shared by all waiters (ADR-0052 D2) |
| `vaddr` | AddrWidth | Virtual address of the allocating request (window offset + fault_addr source) |
| `index` | IndexWidth | Cache set index (from the allocating request's VA) |
| `ptag` | PTAG_WIDTH | Physical tag (for tag write on fill) |
| `tid` | ThreadIdWidth | Requesting thread |
| `waiters[N]` | (TxnIdWidth + AddrWidth) × MaxWaiters | List of `(txn_id, vaddr)` waiting for this line; each is answered with the window its own `vaddr` names |
| `num_waiters` | log2(MaxWaiters+1) | Number of coalesced waiters |
| `issued` | 1 | Memory request has been issued |

**Parameters:**
- `NumMSHRs`: number of MSHR entries (default 4)
- `MaxWaiters`: max coalesced requests per MSHR (default 8)
- `MSHRIdWidth = log2(NumMSHRs)`

### 2.4 Translation-Wait Buffer

Requests whose translation has not yet arrived (ITLB miss → walk, §3.3) park here. Pinned by `txn_id`; the
set read is **not** held — the full lookup re-runs when the translation lands (§3.1, plan-set Q4 ruling:
fresh reads make concurrent fills/evictions during the walk correct with no revalidation logic).

| Component | Description |
|-----------|-------------|
| `twb[TWBSize]` | `{txn_id, vaddr, tid, size, valid}` per parked request |

An accepted request that cannot allocate an MSHR (no free entry and no coalescing match, or the matching
entry's waiter list is full) **also parks here and retries** the lookup/allocate step with a fresh set read;
`icache_req_ready` deasserts to prevent further accepts (§3.9). Every accepted request eventually receives
exactly one response — a request is never lost after accept.

**Parameters:**
- `TWBSize`: parking slots (default 4). When full, `icache_req_ready` deasserts (§3.9).

### 2.5 Per-Thread State

| Variable | Type | Description |
|----------|------|-------------|
| `asid[tid]` | ASIDWidth | Address space identifier for ITLB lookup |

### 2.6 Global State

| Variable | Type | Description |
|----------|------|-------------|
| `cacheActive` | 1 | Any MSHR active or request being processed |
| `flushInProgress` | 1 | Flush operation in progress |

---

## 3. Functionalities

### 3.1 Cache Lookup and Permission Check (VIPT)

**Description:** On each request, issue the ITLB translation and read the indexed set. When the translation
arrives (nominal latency 1), compare the ways' **physical** tags against the translated `ptag` in the same step,
validate the execute permission from the translation response, and return data on a hit. On a miss, allocate an
MSHR (the `paddr` is already known) and fetch the line. On a late translation (§3.3 walk), the request parks in
the TWB and the lookup re-runs from scratch on arrival — the set read is never held across cycles.

**Trigger:** `icache_req_valid && icache_req_ready`.

**Input data:** `icache_req_vaddr`, `icache_req_tid`, `icache_req_txn_id`, `icache_req_size`, VM context.

**Output data:** `icache_resp_data` + `icache_resp_txn_id` (hit), or MSHR allocation (miss), or
`icache_resp_fault` + `icache_resp_fault_addr` (translation/permission/memory fault).

**Pseudo code:**
```
processRequest(req):
    // Step 1 (accept cycle): issue translation; no lookup yet
    itlb_req = {txn_id=req.txn_id, vaddr=req.vaddr, tid=req.tid, type=Execute, context=req.context}
    send itlb_req

    // Step 2 (on itlb_resp with matching txn_id; nominal next cycle):
    onTranslateResp(req, t):
        if t.fault:
            sendResponse(req.txn_id, fault=t.fault, fault_addr=t.fault_addr)
            return
        if !(t.perm & PERM_EXECUTE):
            sendResponse(req.txn_id, fault=FAULT_INSTR_ACCESS, fault_addr=req.vaddr)
            return

        // Fresh set read + physical compare in this same step (Q4: never stale)
        index = req.vaddr[BlockOffsetWidth +: IndexWidth]
        ptag  = t.paddr[BlockOffsetWidth +: IndexWidth ...]
        hit_way = -1
        for way in 0..Assoc-1:
            if tag[index][way].ptag == ptag && tag[index][way].valid:
                hit_way = way

        if hit_way >= 0:
            data = data[index][hit_way]
            sendResponse(req.txn_id, data=extractWindow(data, req.vaddr, req.size), fault=0)
            updatePLRU(index, hit_way)
            return

        // Miss: allocate MSHR keyed on the physical line
        allocateMSHR(req, index, ptag, t.paddr)
```

### 3.2 ITLB Lookup

**Description:** Fully-associative lookup of virtual page number with ASID match, performed on **every**
access. Returns physical page number and permissions. The request and response are identified by the fetch
request's `txn_id`. Responses may arrive out of order.

**Trigger:** Request accept in `processRequest()`.

**Input data:** `txn_id`, `vaddr`, `tid`, VM context.

**Output data:** `itlb_resp_paddr`, `itlb_resp_perm`, `itlb_resp_fault`, `itlb_resp_fault_addr`.

**Pseudo code:**
```
itlb_lookup(txn_id, vaddr, tid):
    vpage = vaddr[PageOffsetWidth +: VPN_WIDTH]
    target_asid = asid[tid]
    for i in 0..ITLBSize-1:
        if entries[i].valid &&
           entries[i].vpage == vpage &&
           (entries[i].global || entries[i].asid == target_asid):
            updateLRU(i)
            return {hit=True, txn_id=txn_id,
                    paddr=entries[i].ppage << PageOffsetWidth | vaddr[0:PageOffsetWidth],
                    perm=entries[i].perm, fault=0}
    return {hit=False, txn_id=txn_id}    // ITLB miss → page table walk (§3.3)
```

### 3.3 ITLB Miss — Page Table Walk

**Description:** On an internal ITLB miss, the ITLB performs an Sv39 page table walk (it owns the walker).
The I-cache is unaware of the PTW details; the response simply arrives late for the parked `txn_id`. If the walk
succeeds, the ITLB fills an entry and responds with the translation; if it fails, it responds with a fault
(mcause 12; 0x14–0x17 for two-stage guest faults).

**Trigger:** ITLB lookup returns `hit=False` inside the ITLB.

> **Model note — PTE read is a combinational callback (plan-set 2026-11-02, P2).** In `ITLBCL` the PTE read is
> `cfg_mem_read(paddr)`, which returns the 8-byte word in the cycle the walk issues it; the walk engine's
> `cfg_walk_latency` timer is the only modelled latency. An RTL ITLB needs a real memory port (request/response
> handshake) and must stall the walk engine for the access latency. The callback is an injected immutable
> configuration value, not state.
>
> **Model note — `itlb_req_tid` is ignored (P2).** The ASID comes from `itlb_req_satp` (Sv39 ASID, bits 59:44);
> the ITLB keeps no per-thread ASID state, so the `tid` field is carried for interface symmetry only.
>
> **Model note — `cfg_resp_queue_size >= 2` is a construct precondition (P2).** The request path and the walk
> engine may each enqueue one response per cycle and each reserves a slot, so the usable depth is `size - 2`;
> `size < 2` deadlocks. The construct asserts the precondition.

**Pseudo code (ITLB behavior):**
```
itlbMissWalk(txn_id, vaddr, tid, context):
    // Issue page table walk request to memory (PTE reads via the walker's memory callback)
    ptw_paddr = walkBaseAddr + (vaddr[PageOffsetWidth +: VPN_WIDTH] * PTE_SIZE)
    issue memory request for PTE

    // On memory response: parse PTE, fill ITLB entry
    onPTWResponse(txn_id, pte_data):
        pte = parsePTE(pte_data)
        if pte.valid:
            // Fill ITLB
            replace_idx = lru_replace()
            entries[replace_idx] = {vpage=..., ppage=..., asid=asid[tid],
                                     perm=pte.perm, valid=True, global=pte.global}
            // Respond to I-cache (ITLB hit shape)
            send_itlb_resp(txn_id, paddr=..., perm=..., fault=0)
        else:
            // Page fault
            send_itlb_resp(txn_id, fault=FAULT_PAGE_FAULT, fault_addr=vaddr)
```

### 3.4 Translation Parking and Re-Lookup

**Description:** A request whose translation is not available within the nominal window parks in the
translation-wait buffer (TWB), pinned by `txn_id`. Nothing about the cache state is captured; when the
translation response arrives, the parked request re-runs the full §3.1 lookup (fresh set read + physical
compare). A request is never blocked from being accepted by an outstanding *transaction* (ADR-0052 D15 ruling
(3)); it is blocked only by a full TWB or full MSHR capacity (§3.9).

**Trigger:** `itlb_resp` for a parked `txn_id`, or a request accepted whose translation does not arrive in the
nominal window.

**Pseudo code:**
```
onTranslateRespLate(t):
    req = twb.pop(t.txn_id)
    onTranslateResp(req, t)     // §3.1 step 2, unchanged
```

### 3.5 MSHR Allocation, Coalescing, and Memory Fetch

**Description:** On a translated miss, allocate an MSHR entry. If an MSHR already exists for the same **physical**
cache line **and the same requested width**, coalesce (add `(txn_id, vaddr)` to the waiter list; the fill answers
each waiter with the window its own `vaddr` names). The memory fetch is issued when `mem_req_ready`.

**Trigger:** Miss in `onTranslateResp()`.

**Pseudo code:**
```
allocateMSHR(req, index, ptag, paddr):
    // Coalescing key: physical line + equal width (VIPT restate; ADR-0052 D2)
    for i in 0..NumMSHRs-1:
        if mshr[i].valid &&
           mshr[i].paddr[~:BlockOffsetWidth] == paddr[~:BlockOffsetWidth] &&
           mshr[i].size == req.size:
            // Coalesce
            if mshr[i].num_waiters < MaxWaiters:
                mshr[i].waiters[mshr[i].num_waiters] = (req.txn_id, req.vaddr)
                mshr[i].num_waiters++
                return
            else:
                // Too many waiters: deassert icache_req_ready (§3.9)
                return

    // Allocate new MSHR
    mshr_id = mshr_free_list.pop()
    if mshr_id == INVALID:
        // No free MSHRs: deassert icache_req_ready (§3.9)
        return

    mshr[mshr_id] = {valid=1, paddr=paddr, size=req.size, vaddr=req.vaddr, index=index,
                      ptag=ptag, tid=req.tid, num_waiters=1, waiters[0]=(req.txn_id, req.vaddr),
                      issued=False}
    issueMemoryFetch(mshr_id)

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

**Description:** On memory response, fill the cache line (tag = physical tag) and respond to all waiters with
their own windows.

**Trigger:** `mem_resp_valid` with matching `mshr_id`.

**Pseudo code:**
```
cacheFill(mem_resp):
    mshr_id = mem_resp.mshr_id
    m = mshr[mshr_id]

    if mem_resp.error:
        // Memory error: respond with instruction access fault to all waiters
        for w in 0..m.num_waiters-1:
            sendResponse(m.waiters[w].txn_id, fault=FAULT_INSTR_ACCESS, fault_addr=m.waiters[w].vaddr)
        freeMSHR(mshr_id)
        return

    // Select victim way (pseudo-LRU)
    victim_way = plru_replace(m.index)

    // Fill cache line with the physical tag
    tag[m.index][victim_way] = {ptag=m.ptag, valid=1}
    data[m.index][victim_way] = mem_resp.data
    updatePLRU(m.index, victim_way)

    // Respond to all waiters, each with its own window of the line
    for w in 0..m.num_waiters-1:
        sendResponse(m.waiters[w].txn_id,
                     data=extractWindow(mem_resp.data, m.waiters[w].vaddr, m.size), fault=0)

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

**Description:** Software-initiated cache maintenance. Invalidates cache lines without writing back (I-cache is
never dirty). Under physical tags a VA-keyed match needs translation — but the VIPT geometry (§2.1) keeps the
set index inside the page offset, so a VA alone still determines the set; only the tag compare needs the
translated `paddr`.

**Who drives it (2026-10-31, plan-set Q12).** **Commit** drives `FLUSH_INVALIDATE_ALL` (type 0) on the
`fence.i` squash path; the front end then refetches through the flushed cache. This is the first live driver of
the port (ADR-0052 D10 deleted the earlier store-gated flush driver as over-specification; `fence.i` is the
legitimate event). The by-VA types keep their contract for `icache.IVAU`-style maintenance (§5.6) and for the
BTB flush wiring (#55) later. The block tests drive the port directly.

**Contract note:** flush-driven translations share the per-request ITLB port with fetch translations and are
serialized against them; because the ITLB port is `txn_id`-keyed and the flush request carries none, the cache
tags flush translations with a **reserved `txn_id`** (all-ones). Fetch must never issue that value (spec §1.1
"globally unique" leaves it free).

**Reserved `txn_id` on the fetch path (plan-set 2026-11-02, P1 defect 3).** The reservation is enforced where
the two paths meet, on the fetch port: a fetch request carrying the all-ones `txn_id` is **never accepted** —
`icache_req_ready` deasserts for it and the request issues no translation, allocates no TWB slot and is answered
by nothing (it is a Fetch protocol violation, and the model asserts on it at the accept site). Without that
guard the request would be accepted, park in the TWB under the flush id, and its translation response would be
taken for a flush-path result: the request would never be answered and its TWB slot would leak. The flush FSM
keeps the reserved id for its own translations (§1.5).

**Flush wins over an in-flight fill (plan-set 2026-11-02 R1).** A memory fetch issued before a flush may return
after it; installing that line would re-validate pre-fence code after `fence.i`. The cache keeps a monotonic
`flush_epoch`, incremented on the cycle a flush leaves `FLUSH_IDLE` (i.e. at acceptance, before any invalidation
and before the `flush_ack`), and every MSHR records the epoch it was allocated in. At fill time:

- a fill whose recorded epoch equals the current epoch installs its line normally (tag, valid and data);
- a fill whose recorded epoch is **stale** predates a flush: it still answers its waiters — they were accepted
  before the fence and are owed a response — but it **skips the tag/valid/data install entirely**, so the line
  stays invalid. The MSHR is freed and its waiter list cleared exactly as for a normal fill.

Consequences: the pre-fence waiters keep the one-response-per-accepted-request guarantee (§1.2) with the
pre-fence data they were promised, and no post-flush lookup can hit pre-fence code. The flush itself does not
touch MSHRs or the TWB — it only advances the epoch and invalidates lines, so an in-flight fetch costs no
flush latency.

**Trigger:** `flush_req_valid`.

**Pseudo code:**
```
processFlush(req):
    flushInProgress = 1
    flush_epoch = flush_epoch + 1        // stamps every MSHR allocated from here on
    case req.type:
        0: // Invalidate all (no translation needed)
            for set in 0..NumSets-1:
                for way in 0..Assoc-1:
                    tag[set][way].valid = 0
        1: // Invalidate by VA: translate, index from VA, ptag match
            t = itlb_translate(req.vaddr, req.tid, req.context)   // walk if needed
            if t.fault: ack; return                                // nothing to invalidate
            index = req.vaddr[BlockOffsetWidth +: IndexWidth]
            ptag  = t.paddr[BlockOffsetWidth +: IndexWidth ...]
            for way in 0..Assoc-1:
                if tag[index][way].ptag == ptag && tag[index][way].valid:
                    tag[index][way].valid = 0
        2: // Invalidate by VA range: per-page translation + per-set scan
            for vpage in pages(req.vaddr, req.vaddr_end):
                t = itlb_translate(vpage, req.tid, req.context)    // walk if needed
                if t.fault: continue
                ptag = t.paddr[BlockOffsetWidth +: IndexWidth ...]
                for set in 0..NumSets-1:
                    for way in 0..Assoc-1:
                        if tag[set][way].ptag == ptag && tag[set][way].valid:
                            tag[set][way].valid = 0
    flushInProgress = 0
    flush_ack = 1
```

### 3.9 Backpressure Handling

**Description:** When all MSHRs are full, a waiter list is full, or the translation-wait buffer is full, the
I-cache deasserts `icache_req_ready` to stall Fetch. Fetch retries naturally via the valid/ready handshake.
Backpressure applies only to **not-yet-accepted** requests; an accepted request that cannot allocate parks in
the TWB and retries (§2.4) — it is never dropped and never re-asked from Fetch.

**Trigger:** MSHR allocation failure, waiter overflow, or TWB full.

**Action:** Deassert `icache_req_ready`. Fetch holds the request until `icache_req_ready` is reasserted.

---

## 4. Timing

### 4.1 Pipeline Decomposition

| Stage | Cycles | Function |
|-------|--------|----------|
| **C0: Request Accept** | 1 | Accept request; issue ITLB translation (`txn_id`) |
| **C1: Lookup** | 1 | Translation response (nominal): fresh set read + physical tag compare; permission check. Hit: schedule response. Miss: allocate MSHR, issue memory fetch. Late translation: park in TWB |
| **C2: Response Send** | 1 | Send response data to Fetch (hit path) |

**Hit latency: 2 cycles** (C0 request → C2 response available) — unchanged from the VIVT spec; the translation
runs in parallel with (is not serialized before) the cache access.
**Miss latency: 2 + memory_latency cycles.**
**ITLB-miss latency: 2 + walk_latency cycles** (the parked request re-runs the C1 lookup on translation
arrival).

### 4.2 ITLB Access Latency

The ITLB translation is on every access's path.

| Event | Latency | Notes |
|-------|---------|-------|
| ITLB hit | 1 cycle | Translation issued in C0, result + lookup in C1 |
| ITLB miss (page table walk) | Variable (5–30+ cycles) | Request parks in TWB; other requests proceed |
| ITLB fault | 1 cycle (or walk latency) | Fault response sent for the txn_id; no MSHR involved |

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
| Cache miss (MSHR available) | 1 request/cycle | MSHR allocated, memory fetch issued, pipeline continues |
| MSHR full / TWB full | 0 requests | Deassert `icache_req_ready` until capacity frees |
| ITLB miss | 1 request/cycle | Only the parked txn_id waits; other hits/misses proceed (ADR-0052 D15 ruling (3): a request is never blocked by an outstanding transaction) |

### 4.5 Per-Cycle Phase Ordering

```
Cycle N (tick):
  Phase 1: Request Processing
    - Accept new request from Fetch (if icache_req_ready)
    - Issue ITLB translation (txn_id)
  Phase 2: Translation Response Processing
    - Process ITLB responses matched by txn_id (nominal or late)
    - Late: dequeue TWB entry (§3.4)
    - Fault: send fault response, done
    - OK: fresh set read + physical compare
  Phase 3: Lookup Resolution
    - Hit: schedule window response
    - Miss: allocate MSHR (coalescing on paddr-line + width), issue memory fetch
  Phase 4: Memory Response Processing
    - Process memory response (cache fill, respond to all waiter windows)
  Phase 5: Response Send
    - Send hit/fault responses to Fetch
  Phase 6: Flush Processing
    - Process pending flush request (if any)
```

---

## 5. Major Data Flows

### 5.1 Cache Hit Flow

```
Fetch: icache_req (vaddr, txn_id, size) → I-Cache
    ↓ (C0: accept; issue ITLB translation)
I-Cache ↔ ITLB: itlb_req/itlb_resp (txn_id)   [nominal 1 cycle]
    ↓ (C1: fresh set read + physical tag compare + perm check)
I-Cache: hit
    ↓ (C2: send response)
Fetch: icache_resp (window of the line, txn_id, fault=0)
```

### 5.2 Cache Miss Flow

```
Fetch: icache_req (vaddr, txn_id, size) → I-Cache
    ↓ (C0: accept; translation)
I-Cache: translation OK → fresh lookup → miss
    ↓ (allocate MSHR keyed paddr-line+width → issue memory fetch)
Memory: mem_resp (data, mshr_id) → I-Cache
    ↓ (cache fill with ptag; respond to all waiter windows)
I-Cache: icache_resp (window, txn_id, fault=0) → Fetch
```

### 5.3 ITLB Miss Flow (park + re-lookup)

```
Fetch: icache_req (vaddr, txn_id) → I-Cache
    ↓ (C0: accept; translation request)
ITLB: miss → Sv39 walk (5–30+ cycles)
    ↓ (request parks in TWB, pinned by txn_id; no state captured)
ITLB: itlb_resp (paddr, perm) late
    ↓ (§3.4: dequeue TWB; full lookup re-runs — fresh set read + compare)
I-Cache: hit (window) or miss (MSHR flow) → icache_resp
```

### 5.4 Fault Flows

```
Translation fault:
Fetch: icache_req → I-Cache → ITLB
    ↓ (walk fails / entry faults)
I-Cache: icache_resp (txn_id, fault=mcause, fault_addr=vaddr) → Fetch   [no MSHR]

Execute-permission denial:
    ↓ (translation OK but !(perm & X))
I-Cache: icache_resp (txn_id, fault=INSTR_ACCESS, fault_addr=vaddr) → Fetch

Memory error at fill:
    ↓ (mem_resp_error)
I-Cache: icache_resp (txn_id, fault=INSTR_ACCESS, fault_addr=vaddr) → Fetch  [all waiters]
```

### 5.5 MSHR Coalescing Flow (paddr-line + equal width)

```
Fetch: icache_req (vaddr=A, txn_id=1, size=16) → miss → MSHR for PA-line(A)
Fetch: icache_req (vaddr=B, txn_id=2, size=16) → synonym/alias of PA-line(A): coalesced
Fetch: icache_req (vaddr=C, txn_id=3, size=32) → same line, different width: NOT coalesced (D2)
    ↓ (memory returns the line)
I-Cache: fill cache; txn_id=1 gets window(A), txn_id=2 gets window(B)
```

### 5.6 Flush Flow

```
fence.i: Commit retires the fence → flush_req (type=0) → I-Cache
    ↓ (invalidate all; flush_ack)
Frontend squash refetches through the flushed cache

IC IVAU (type=1, vaddr=X): Commit → flush_req → I-Cache
    ↓ (translate X; invalidate ptag-matching ways in the VA-derived set)
I-Cache: flush_ack → Commit
```

---

## 6. Control FSM States, Transitions and Actions

### 6.1 I-Cache Pipeline FSM (Per-Request)

The I-cache is pipelined — each request flows through C0→C1→C2 independently. A request whose translation is
late moves to `WaitingTrans` (parked in the TWB) and re-enters `LookingUp` when the translation lands.

```
    +--------+   accept + itlb_req   +-----------+   itlb_resp (nominal)   +------------+
    |  Idle  |---------------------->| LookingUp |------------------------>| Responding |
    +--------+                       +-----+-----+                         +-----+------+
         ^                                 | itlb late                             |
         |                                 v                                       |
         |                          +--------------+  itlb_resp → LookingUp         |
         |                          | WaitingTrans |-------------------------------+
         |                          +--------------+
         +--------------------------------------------------------------------------+
```

### 6.2 State Descriptions

| State | Description |
|-------|-------------|
| `Idle` | No request being processed in this pipeline slot |
| `LookingUp` | Request accepted, translation issued; on response: set read + compare |
| `WaitingTrans` | Translation late (ITLB walk); request parked in TWB; nothing else captured |
| `Responding` | Lookup complete, sending response (hit or fault) or allocating MSHR (miss) |

### 6.3 MSHR State Machine (Per-MSHR, 3 States)

Miss determination is post-translation, so no ITLB states are needed in the MSHR.

```
    +------+   allocate + issue   +------------+
    | Free |--------------------->| WaitingMem |
    +------+                      +-----+------+
         ^                              |
         +------------------------------+  (fill → respond to windows → free)
```

| State | Description |
|-------|-------------|
| `Free` | MSHR entry available |
| `WaitingMem` | Memory fetch issued (or awaiting `mem_req_ready`), waiting for response |

### 6.4 MSHR State Transition Table

| Current State | Condition | Next State | Action |
|---------------|-----------|------------|--------|
| `Free` | Translated miss (no coalescing match) | `WaitingMem` | Fill MSHR fields (`paddr` known), add `(txn_id, vaddr)` as waiter, issue memory fetch |
| `Free` | Translated miss (paddr-line + width match) | — | Coalesce: add `(txn_id, vaddr)` to waiter list |
| `WaitingMem` | Coalesced request arrives | `WaitingMem` | Add `(txn_id, vaddr)` to waiter list |
| `WaitingMem` | Memory response (success) | `Free` | Cache fill (`ptag` write), respond each waiter with its window |
| `WaitingMem` | Memory response (error) | `Free` | Respond to all waiters with instruction access fault |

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
| `twb[i].valid` | 0 (all TWB slots empty) |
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
| `IndexWidth + BlockOffsetWidth` | ≤ `PageOffsetWidth` | **VIPT geometry constraint (elaboration-enforced)** |
| `ITLBSize` | 16 | Number of ITLB entries |
| `NumMSHRs` | 4 | Number of MSHR entries |
| `MaxWaiters` | 8 | Max coalesced requests per MSHR |
| `TWBSize` | 4 | Translation-wait buffer slots |
| `PageOffsetWidth` | 12 | Page offset bits (4KB pages) |
| `ASIDWidth` | 16 | Address space identifier width |
| `AddrWidth` | 64 | Virtual/physical address width |
| `PTAG_WIDTH` | `AddrWidth - IndexWidth - BlockOffsetWidth` | Physical tag width (derived) |
| `FaultWidth` | 8–16 | Fault encoding width (mcause values) |
| `TxnIdWidth` | `log2(NumMSHRs × MaxWaiters × numThreads)` | Transaction ID width |
