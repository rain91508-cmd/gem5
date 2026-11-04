# L1D Cache Block (L1DCacheCL) — Block Specification

> **Parent spec:** none (standalone cache component; paired with [PL2_Block_Spec.md](PL2_Block_Spec.md))
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [PL2_Block_Spec.md](PL2_Block_Spec.md) (paired L2, written concurrently — the shared contract in §0/§1 is identical on both sides), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md), [ICache_Block_Spec.md](ICache_Block_Spec.md) (format precedent)
> **gem5 reference:** `src/mem/cache/cache.hh`, `src/mem/cache/base.hh`, `src/mem/cache/tags/`, `src/cpu/o3/lsq_unit.hh`
> **Implementation:** `pymtl3/o3/l1dcache_cl.py` (Next-State Pattern, 5-layer CL)
> **Interfaces:** `pymtl3/o3/interfaces/lsq_dcache_ifc.py` (frozen), `pymtl3/o3/interfaces/l1d_pl2_ifc.py` (new, future impl), `pymtl3/o3/interfaces/cache_ctrl_ifc.py` (new, future impl)
> **ADRs:** [ADR 0044 — Adopt the LSQv2 §3.1 D-Cache Request Census in `lsq_dcache_ifc.py` (with v1 Tie-Offs)](../superpowers/o3_execute/adr/0044-adopt-lsqv2-31-dcache-request-census.md) (accepted)

L1DCacheCL is the cycle-level L1 data cache between the LSQ (LSQv2) and the private L2 (PL2). It serves the LSQ's two-phase VIPT VA-probe path and the load/store PA-access path, and it is a **write-through, never-dirty** cache: it holds clean line copies only, updates them on store hits, and allocates lines **only** from refill lines that PL2 pushes to it. It owns **no miss tracking** — no MSHRs, no fill-request port; every miss is forwarded to PL2 (which owns all miss tracking) with `want_refill=True`, and PL2 returns the access response on the response channels and pushes the resulting line on the refill channel. It also exposes a small control surface (`cache_ctrl_cmd`/`cache_ctrl_ack`/`evict_notify`) for a future centralized CacheCtrl block that owns cbo fan-out and release coordination; this round the block defines the ports and the local reactions only. **Self-contained:** every rule needed to implement this block is stated here; the paired PL2 spec states the same shared contract (§0.3) and the PL2-owned halves of it.

**Deviation from gem5** (design decisions 1–3, fixed at grilling): gem5's L1 caches are write-back, dirty-tracking, MSHR-based, and issue their own fill requests (`src/mem/cache/base.hh` `Cache`/`BaseCache`); L1DCacheCL is write-through with no dirty state, no MSHRs, no fill-request port, and push-only fills. The gem5 C++ is cited for the tag/data array, PLRU replacement, and line-granular storage structure only.

> **Architectural context (cross-cutting rulings, restated normatively):**
>
> - **Write-through, never dirty (design decision 1).** L1D never holds dirty state and never generates memory or writeback traffic for its own reasons. Consequence: no dirty bit exists in the tag array (I1); eviction is always a clean drop (P7).
> - **PL2 owns all miss tracking (design decision 3).** L1D has no MSHRs and no fill-request port; its only fill source is the PL2 refill push (I3). On any cacheable access miss L1D forwards the access to PL2 with `want_refill=True`; PL2 returns the access response and pushes the post-fill/post-merge line.
> - **The §3.1 request census (ADR 0044).** The LSQ↔D-Cache dataclasses carry the LSQv2 §3.1 census shape — `LoadToDCacheReq(paddr, size, data, bank_map, idx, is_frag1, memory_type, cflow_hint)`, `StoreToDCacheReq(phys_addr, size, data, bank_map, cbo_type, idx, is_frag1, memory_type)`, `VAProbeReq(tag, vaddr, memory_type)` / `VAProbePA(tag, paddr, memory_type)`, `LoadDCacheResp(idx, is_frag1, data, fault, cflow_hint)` — with v1 tie-offs at the LSQ producers (`memory_type=0`, `bank_map=[]`, `cflow_hint=idx`; LSQ v2 not yet implemented, §10). `MemoryType`: `CACHEABLE=0`, `NC=1`, `IO=2`. L1D never allocates or updates its arrays for NC/IO accesses, forces `want_refill=False` on them, and passes them through to PL2 (I6, P5).
> - **`cflow_hint` end-to-end (ADR 0044, G-41).** The load request carries `cflow_hint := lrq_idx` (v1 tie-off: = `idx`); it rides the L1D↔PL2 load channel both ways (`L1DPL2LoadReq`/`L1DPL2LoadResp` gain `cflow_hint: int = 0`; PL2 echoes it via its MSHR waiter records) and L1D stamps it on `LoadDCacheResp`. L1D keeps **no** per-request tracking for it; the G-16 drop logic is LSQ-side. `bank_map` does NOT ride the PL2 channel (consumed at L1D; §1.4/§1.8).

## 0. Concepts and Invariants (normative)

### 0.1 Concepts

| Concept | Definition |
|---------|------------|
| **Line** | The L1D storage granule: `CacheBlkSize = 64` bytes = `LineDataWidth = 512` bits. `line_addr` everywhere means the 64 B-aligned address (`addr & ~(CacheBlkSize-1)`). |
| **VIPT** | Virtually-Indexed, Physically-Tagged lookup: the set index comes from vaddr bits (probe path) and the tag compare uses the paddr. Legal because of the no-alias invariant (I2): the index bits lie inside the page offset, so vaddr and paddr agree on them. |
| **No-alias geometry** | `NumSets × CacheBlkSize ≤ 4 KiB` (per-way size ≤ page size). The default 32 KiB / 8-way geometry gives `NumSets = 64`, and `64 × 64 B = 4 KiB` is exactly at the limit. Enforced at construct time (I2, §7.2). |
| **MemoryType** | ADR 0044 enum carried on the LSQ↔D-Cache request/probe dataclasses (§3.1 census shape): `CACHEABLE=0`, `NC=1` (non-cacheable), `IO=2` (device/MMIO). Only `CACHEABLE` may touch the L1D arrays. On probes the **PA leg's** value is the meaningful one (the VA leg's is don't-care — LSQv2 §3.1 B5). The upstream PMA/PBMT classification is owned by LSQv2 (§5, E2/E3); L1D consumes the reduced 3-value enum. |
| **CboType** | Cache-maintenance op type carried on `StoreToDCacheReq.cbo_type` (`lsq_dcache_ifc.py`): `NONE=0`, `INVAL=1`, `CLEAN=2`, `FLUSH=3`, `ZERO=4`. Store-channel `cbo_type` and the `cache_ctrl_cmd` channel are **dual triggers of ONE L1D-local reaction table** (§3.6): `INVAL`/`FLUSH` invalidate the line (+ `evict_notify`), `CLEAN` is a no-op (never dirty), `ZERO` is ordinary store data (P3 write-through path). The access is still forwarded to PL2, which applies its own reaction table (P8) from the same dual triggers. `CacheCtrlCmd.op` accepts `INVAL`/`CLEAN`/`FLUSH` only. |
| **Staged refill** | The single-entry buffer holding a refill line accepted from `pl2_refill_push` in the current cycle, before its commit to the tag/data arrays at the cycle boundary. It is the P4 same-cycle merge target and the forwarding source for probes/loads. Fields: §2.3. |
| **want_refill** | The flag on a forwarded access telling PL2 to push the post-fill/post-merge line afterwards. Forced `False` for NC/IO (P5) and for cbo maintenance ops (§3.2), and used with value `True` exactly on cacheable access misses (P2). |
| **Eviction** | A line leaving L1D: either a PLRU victim dropped at a refill allocation, or a cbo-driven invalidation. L1D victims are always clean (P7). Every eviction fires `evict_notify` — voluntary and involuntary departures are indistinguishable on that port (I8). |
| **Response FIFO** | The single FIFO (`ResponseBufferDepth = 3`) through which every LSQ-bound response (`VAProbeResp`, `LoadDCacheResp`, `StoreDCacheResp`) transits. Delivery is one cycle after enqueue. Fields: §2.5. |
| **Fault** | `FaultCodeWidth = 8`-bit code, `0 = no fault`. L1D never generates faults; it passes PL2/memory faults through verbatim (I7). |

### 0.2 Invariants

- **I1 (write-through, never dirty)** — No dirty state exists: the tag array holds `{valid, tag}` only. Every accepted store is forwarded to PL2 on `l1d_pl2_store_req` unconditionally, in its accept cycle, hit or miss (P1). *Check:* field census (no dirty bit); per-cycle assertion `stores_accepted == stores_forwarded_to_pl2`; no writeback-related port exists (§1 completeness sweep).
- **I2 (no-alias VIPT)** — `NumSets × CacheBlkSize ≤ 4096` (equivalently `BlockOffsetWidth + IndexWidth ≤ PageOffsetWidth = 12`). Enforced at construct time: the constructor raises on violation (§7.2). *Check:* constructor assertion; unit test T10.
- **I3 (no MSHR, no fill request)** — L1D exposes no fill-request port and keeps no miss-tracking structure. Its only fill source is `pl2_refill_push` (P2). *Check:* interface census (§1 lists every boundary wire exactly once; no fill-request port appears); data/tag array write-site census (only the refill commit writes tags, and only the refill commit and store update-on-hit write data).
- **I4 (push-only fills, allocate-via-refill)** — A cacheable access miss never allocates; it is forwarded with `want_refill=True` and the line is allocated only when PL2 pushes it. *Check:* assertion "no tag write in the access-classification path"; directed test T4.
- **I5 (update-on-hit)** — A store hit writes only the addressed `size` bytes of the hit line (local merge); a store miss writes no array byte at all. *Check:* assertion on data-array write events vs store size/offset; directed tests T3/T4.
- **I6 (NC/IO exclusion)** — For `memory_type ≠ CACHEABLE`: no array read-miss→push (`want_refill` is forced `False` on the forwarded access), no array write, and no allocation ever; a VA probe of an NC/IO region can never hit (the arrays never hold such lines). *Check:* assertion `want_refill == False` whenever `memory_type != CACHEABLE`; assertion "no array write event names an NC/IO access"; directed tests T6/T11.
- **I7 (fault pass-through)** — `LoadDCacheResp.fault` equals the fault on the corresponding `L1DPL2LoadResp` (or `0` on a hit); `StoreDCacheResp.fault` equals the fault on the corresponding `L1DPL2StoreResp`. L1D never synthesizes a non-zero fault. *Check:* field equality on the relay path; assertion "hit response ⇒ fault == 0"; directed test T12.
- **I8 (clean-drop eviction + notify completeness)** — Every line departure (PLRU victim at refill allocation, cbo INVAL, cbo FLUSH) fires exactly one `evict_notify{line_addr}`, and no memory traffic of any kind leaves L1D because of a departure. *Check:* count `evict_notify` calls == count of departures; interface census (no writeback port); directed tests T7/T8.
- **I9 (P4 same-cycle ordering)** — Within a cycle, refill accept is ordered before access classification: an access naming a line whose refill is accepted in the same cycle classifies as a hit against the staged content, and a same-cycle store merges into the staged line data, which commits with the merge. *Check:* directed test T5 (push + same-cycle store to the same line ⇒ allocated line contains the store bytes).
- **I10 (response completeness)** — Every accepted request (load PA, store PA, VA probe) produces exactly one LSQ response, matched by `idx`/`is_frag1` or `tag`. *Check:* accept-vs-respond credit counter in the block tests.

### 0.3 Shared protocol rules (normative; identical text in [PL2_Block_Spec.md](PL2_Block_Spec.md) §0)

- **P1 (write-through invariant)** — Every accepted store is forwarded to PL2 unconditionally (hit or miss); `lsq_dcache_store_resp` completes only after PL2's store completion (uniform completion = PL2 merge). Early-complete-on-L1-hit is a documented future optimization, not built (§10).
- **P2 (fill ownership)** — L1D's only fill source is `pl2_refill_push`; access misses are forwarded with `want_refill=True`; PL2 returns access data on the resp channels.
- **P3 (store allocate)** — The refill pushed after a store miss carries the POST-merge line, so the allocated line includes the store. (Generalized form used by L1D: every pushed line carries PL2's post-merge content as of the push call, including every store PL2 accepted before it — this closes the store-vs-refill race on the PL2 side; P4 closes the L1D side. See §11.2.)
- **P4 (same-cycle ordering)** — Refill accept is ordered BEFORE access classification within a cycle; a load/store/probe to a line whose refill is accepted the same cycle sees the line; a same-cycle store merges into the staged (pending) refill content, which commits with the merge. The staged refill is readable by probes/loads (forwarding).
- **P5 (NC/IO)** — Never in L1D arrays; `want_refill=False`; probe fires regardless (CG-1) but cannot hit.
- **P6 (VAProbe two-phase)** — Index by vaddr bits (VIPT), tag compare on the `VAProbePA` paddr; `hit` requires a tag match (against the arrays or via staged-refill forwarding), and NC/IO can never hit (P5: never cached). The PA leg's `memory_type` is the meaningful one (the VA leg's is don't-care — LSQv2 §3.1 B5). Response carries `(tag, hit, data)`.
- **P7 (eviction)** — L1D victim is always clean → drop + `evict_notify`; no memory traffic from L1D.
- **P8 (PL2 cbo reactions — owned by the PL2 spec, listed for cross-reference only)** — INVAL → drop incl. dirty; CLEAN → wb-if-dirty keep valid; FLUSH → wb-if-dirty + invalidate; pending refill pushes of an invalidated line suppressed.

> **TB peek freshness order (normative; shared text — identical in [PL2_Block_Spec.md](PL2_Block_Spec.md) §0):** out-of-band TB reads (icache line fills, ITLB PTE walks) use the `peek_line` observation API (L1D §1.16, PL2 §1.12) and **check L1D BEFORE PL2**: an in-flight write-through window (a store accepted at L1D but not yet accepted at PL2) makes L1D's peek fresher than PL2's; at rest the two peeks agree. The rule is sound because every store originates at L1D and travels down through PL2 (write-through, P1), so for any line both blocks know, L1D's copy is never older than PL2's.

## 1. Interfaces and Signals

Notation:

- `BlockOffsetWidth = log2(CacheBlkSize) = 6`
- `IndexWidth = log2(NumSets)` (default `6`)
- `TagWidth = AddrWidth − IndexWidth − BlockOffsetWidth` (default `52`)
- `LineDataWidth = CacheBlkSize × 8 = 512`
- `N_rd = DcacheReadPorts = 3` (load/probe accept width), `N_wr = DcacheWritePorts = 1` (store accept width), `D_resp = ResponseBufferDepth = 4` (response FIFO depth; a power of two so the ring wrap is a mask — plan-set 2026-11-02 R11)

All combinational signals are resolved within one CL cycle (`@update_once` or direct wire). Registered signals are latched at the cycle boundary (`@update_ff`). Every `CalleeIfcCL` port buffers into `pending_*` (Layer 1); every `CallerIfcCL` call is issued from `@update_once` (Layers 2–4) only — never from `@update_ff`. `rdy()` on every callee port checks the target `pending_*` slot availability (R20).

**Frozen-vs-new status:** the seven `lsq_dcache_*` ports use the frozen dataclasses of `pymtl3/o3/interfaces/lsq_dcache_ifc.py` — the LSQv2 §3.1 census shape adopted by ADR 0044 (with v1 tie-offs at the LSQ producers, §10) — and the frozen port names of `o3_core_cl.py`. The five `l1d_pl2_*`/`pl2_refill_push` ports and the three `cache_ctrl_*`/`evict_notify` ports are new (future files `l1d_pl2_ifc.py`, `cache_ctrl_ifc.py`) and defined by this spec and [PL2_Block_Spec.md](PL2_Block_Spec.md) jointly.

### 1.1 LSQ → L1D: `lsq_dcache_va_probe_req` (CalleeIfcCL, `VAProbeReq`, Registered intake)

Phase A of the two-phase VIPT probe (P6). The LSQ calls it from the LoadUnit probe issue (LSQv2 §3.1); L1D buffers one request per accept slot and performs the vaddr index extraction. The `tag` field is the probe's transaction key, echoed on `VAProbePA` and `VAProbeResp`.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `tag` | `TagWidth`-free int (probe txn key; ADR 0022 decomposed form — callers do not build bit-field tags) | Probe transaction key. Must be unique among in-flight probes; matched exactly (missing key = hard protocol error, asserted). |
| `vaddr` | `AddrWidth` | Probe virtual address; `index = vaddr[BlockOffsetWidth +: IndexWidth]` (VIPT). |
| `memory_type` | 2 (int ∈ 0..2) | §3.1 census field; **don't-care on the VA leg** (LSQv2 §3.1 B5) — the meaningful type rides the PA leg (§1.2). Carried for census-shape parity. |

> **Latency rationale:** buffered intake (Layer 1) so the probe accept is decoupled from the array read; the hit/miss result is observable to the LSQ one cycle later (L1_HIT_LAT = 1), which is the budget the ADR-0033 speculative-wakeup timing assumes.

### 1.2 LSQ → L1D: `lsq_dcache_va_probe_pa` (CalleeIfcCL, `VAProbePA`, Registered intake)

Phase B of the probe. Supplies the translated paddr for the tag compare. Per LSQv2 §3.1 B5, both probe legs carry `memory_type` for census-shape parity, but the **PA leg's value is the meaningful one** (the VA leg's is don't-care). NC/IO lines can never be in the arrays (P5), so the probe misses naturally regardless.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `tag` | probe txn key | Must match an in-flight `VAProbeReq` entry (§2.4). A `VAProbePA` whose key is absent is a protocol violation (asserted); the LSQ guarantees Phase A ≤ Phase B order per probe. |
| `paddr` | `AddrWidth` | Translated physical address; `paddr[BlockOffsetWidth+IndexWidth +: TagWidth]` is compared against the indexed set's ways. |
| `memory_type` | 2 (int ∈ 0..2) | §3.1 census field; **the meaningful one** (B5): `MemoryType` of the translated access. NC/IO can never hit (P5/I6). |

> **Latency rationale:** registered intake; the tag compare runs in the classification `@update_once` of the accept cycle, and the response is delivered one cycle later (uniform response FIFO, §2.5).

### 1.3 L1D → LSQ: `lsq_dcache_va_probe_resp` (CallerIfcCL, `VAProbeResp`, Registered delivery)

Probe completion. Issued from the response FIFO drain `@update_once` (one call per cycle for this channel; guarded by the LSQ side's `rdy()`).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `tag` | probe txn key | Echo of the probe key. |
| `hit` | 1 | `True` iff the paddr tag matched a valid way **or** the staged refill names the line (P4/P6 forwarding). NC/IO regions can never produce `hit=True` (I6). |
| `data` | `DataWidth` = 64 | The 64-bit word containing the probed address, i.e. line bytes at offset `vaddr[BlockOffsetWidth-1:3] << 3`; from the hit way or the staged (merged) refill content. `0` when `hit=False`. Valid whenever delivered; the consumer extracts its own width. |

> **Latency rationale:** the response transits the response FIFO so a not-ready LSQ applies backpressure through one uniform structure (§2.8) instead of a bespoke probe hold register; delivery = enqueue + 1 cycle keeps probe latency exactly `L1_HIT_LAT = 1`, matching the wakeup-shift-register assumptions in LSQv2 LoadUnit.

### 1.4 LSQ → L1D: `lsq_dcache_load_pa_req` (CalleeIfcCL, `LoadToDCacheReq`, Registered intake)

Physical load request from the LSQ drain (LSQv2 §3.1 s2 PA-read issue). Accept width `N_rd = DcacheReadPorts = 3` per cycle (one buffered slot per accept slot, §2.7). The request is line-contained: a line-crossing load arrives as two fragments (`is_frag1`), never as one straddling request (asserted). Field list is the LSQv2 §3.1 census (ADR 0044) — note the `paddr` name (the store request's is `phys_addr`; the asymmetry is carried literally).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `paddr` | `AddrWidth` | Physical address; `index = paddr[BlockOffsetWidth +: IndexWidth]` (equal to the vaddr index by I2). |
| `size` | `SizeWidth` | Bytes, 1..8. Response data is these bytes right-justified. |
| `data` | `DataWidth` | **Reserved / unpopulated on requests** (F4-20: a read carries no write data); the D-Cache populates `data` on `LoadDCacheResp` (§1.6). |
| `bank_map` | `List[int]` | Per-beat-byte bank-address key set: `bank_map[i]` = the byte offset within the 64 B line of beat byte *i*. **Empty list = scalar degenerate (contiguous) case** — byte *i* sits at `paddr + i` (the tested case). Consumed at L1D for array routing only; it does NOT ride the PL2 channel (§1.8). Non-empty (vector bank-conflict-split beats) = documented follow-up (§10). |
| `idx` | LQ entry index | Matching key echoed on `LoadDCacheResp` (ADR 0022 routing — no seqnum). |
| `is_frag1` | 1 | `True` for the second fragment of a split (line-crossing) load. |
| `memory_type` | 2 (int ∈ 0..2) | `MemoryType`: `CACHEABLE=0`, `NC=1`, `IO=2` (§3.1 census field, ADR 0044). Values outside the enum are a protocol error (asserted). NC/IO never touch the arrays and force `want_refill=False` (I6). |
| `cflow_hint` | key-width int | Per-cflow attribution id, `cflow_hint := lrq_idx` (G-41); v1 tie-off: = `idx` (§10). Echoed on `LoadDCacheResp` (§1.6) end-to-end via PL2 (§1.8/§1.9); L1D keeps no per-request tracking for it. |

> **Latency rationale:** registered intake with per-slot `pending_*` buffers; classification completes in the accept cycle and the response is delivered at accept + 1 (`L1_HIT_LAT = DCACHE_HIT_CYCLES = 1`), which is what the LSQ s2→s3 handoff expects.

### 1.5 LSQ → L1D: `lsq_dcache_store_pa_req` (CalleeIfcCL, `StoreToDCacheReq`, Registered intake)

Physical store request from the SQ/PSQ drain (LSQv2 §3.5 drain engine; PSQ-resident cflows only). Accept width `N_wr = DcacheWritePorts = 1` per cycle (store width is the TSO issue cap). Field list is the LSQv2 §3.1 census (ADR 0044).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `phys_addr` | `AddrWidth` | Physical address (as 1.4; the store req field name is `phys_addr`, literally per §3.1). |
| `size` | `SizeWidth` | Bytes, 1..8; the low `size` bits of `data` are stored at `phys_addr`. |
| `data` | `DataWidth` | Store data, right-justified. |
| `bank_map` | `List[int]` | Per-beat-byte bank-address key set (encoding as 1.4). Empty = scalar contiguous (the tested case); consumed at L1D for array routing only and NOT forwarded on the PL2 channel (§1.10). Non-empty (vector beats) = follow-up (§10). |
| `cbo_type` | 3 (int ∈ 0..4) | `CboType` value (0=NONE, 1=INVAL, 2=CLEAN, 3=FLUSH, 4=ZERO). **Dual trigger of the L1D-local reaction table** (§3.6) together with `cache_ctrl_cmd`: INVAL/FLUSH invalidate the line (+ `evict_notify`), CLEAN is a local no-op (never dirty, I1), ZERO is ordinary store data (P3). The access is still forwarded to PL2 (§1.10), which applies its own reaction table (P8) from the same trigger. |
| `idx` | SQ entry index | Matching key echoed on `StoreDCacheResp`. |
| `is_frag1` | 1 | Second fragment of a split store. |
| `memory_type` | 2 | §3.1 census field (as 1.4). NC/IO stores update no array byte and force `want_refill=False`. |

> **Latency rationale:** registered intake, one accept slot (`N_wr = 1`); the store is classified and forwarded to PL2 in its accept cycle (P1), and completion is delivered only after PL2's merge (P1) — see §1.11/§1.7.

### 1.6 L1D → LSQ: `lsq_dcache_load_resp` (CallerIfcCL, `LoadDCacheResp`, Registered delivery)

Load completion. Issued from the response FIFO drain `@update_once` (up to `N_rd = 3` calls per cycle, each guarded by the LSQ side's `rdy()`).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `idx` | LQ entry index | Echo of the request. |
| `is_frag1` | 1 | Echo of the request. |
| `data` | `DataWidth` | The `size` bytes at `paddr`, right-justified, upper bits zero. Hit: extracted from the hit way or staged refill. Miss: relayed verbatim from `L1DPL2LoadResp.data`. Populated by L1D (the request's `data` is unpopulated, F4-20). |
| `fault` | `FaultCodeWidth` | `0` on a hit; verbatim PL2/memory fault on the miss path (I7). L1D never generates faults. |
| `cflow_hint` | key-width int | Echo of the request's `cflow_hint` (G-41 per-cflow attribution). Hit: stamped from the request; miss: relayed from `L1DPL2LoadResp.cflow_hint` (PL2 echoes via its MSHR waiter records). L1D keeps no per-request tracking for it; the G-16 drop logic is LSQ-side. |

> **Latency rationale:** uniform FIFO delivery (§2.5) — hit at accept + 1 (`L1_HIT_LAT = 1`), miss at PL2-response + 1. The +1 on the miss path is the price of uniformity and is negligible against `L2_HIT_LAT = 10`.

### 1.7 L1D → LSQ: `lsq_dcache_store_resp` (CallerIfcCL, `StoreDCacheResp`, Registered delivery)

Store completion. Issued from the response FIFO drain `@update_once` (at most `N_wr = 1` call per cycle, guarded by `rdy()`). Fires only after PL2's store completion (P1: uniform completion = PL2 merge).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `idx` | SQ entry index | Echo of the request. |
| `is_frag1` | 1 | Echo of the request. |
| `fault` | `FaultCodeWidth` | Verbatim `L1DPL2StoreResp.fault` (I7); `0` = no fault. |

> **Latency rationale:** P1 fixes completion at PL2 merge; the FIFO adds the uniform delivery cycle and provides the backpressure point (a full FIFO holds off the PL2 response channel, §2.8).

### 1.8 L1D → PL2: `l1d_pl2_load_req` (CallerIfcCL, `L1DPL2LoadReq`, combinational issue from `@update_once`)

Forwarded load access (hits are never forwarded). Called from the classification `@update_once` in the accept cycle — never from `@update_ff`. Carries the ADR 0022 decomposed identity (`idx`, `is_frag1`) so PL2 can answer without re-deriving it. `bank_map` does NOT ride this channel: it is consumed at L1D for array routing only (§1.4); PL2 sees contiguous scalar accesses (vector bank-conflict-split beats = follow-up, §10).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `phys_addr` | `AddrWidth` | The request's `paddr` (line-contained). (Channel field name `phys_addr` — the shared L1D↔PL2 contract, identical in the PL2 spec.) |
| `size` | `SizeWidth` | As received. |
| `idx` | LQ entry index | Echo identity. |
| `is_frag1` | 1 | Echo identity. |
| `memory_type` | 2 | Verbatim (ADR 0044). |
| `want_refill` | 1 | `True` iff `memory_type == CACHEABLE` and the access missed (P2); forced `False` for NC/IO (P5). PL2 uses it to decide the post-fill push. |
| `cflow_hint` | key-width int | Echo identity: the request's per-cflow attribution id (G-41). PL2 stores it in the MSHR waiter record and echoes it on `L1DPL2LoadResp` (§1.9), so L1D needs no per-request tracking. (Field order matches the PL2 spec §1.1 and `l1d_pl2_ifc.py`.) |

> **Latency rationale:** combinational issue from the classification pass keeps miss detection and forwarding in one cycle (L1 miss known at accept; PL2 begins its `L2_HIT_LAT = 10` budget at the same edge the LSQ would otherwise stall).

### 1.9 PL2 → L1D: `l1d_pl2_load_resp` (CalleeIfcCL, `L1DPL2LoadResp`, Registered intake)

Load access response from PL2. Buffered (Layer 1) and relayed into the response FIFO. `rdy()` reflects FIFO availability (§2.8).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `idx` | LQ entry index | Matches the forwarded request (no seqnum; ADR 0022). |
| `is_frag1` | 1 | Echo identity. |
| `data` | `DataWidth` | The `size` bytes at `phys_addr`, right-justified (same extraction as §1.6). |
| `fault` | `FaultCodeWidth` | PL2/memory fault, relayed verbatim (I7). |
| `cflow_hint` | key-width int | Echo of `L1DPL2LoadReq.cflow_hint` (PL2 MSHR waiter record); relayed verbatim into `LoadDCacheResp.cflow_hint` (§1.6). |

> **Latency rationale:** registered intake; PL2 responses arrive at PL2's own latency (`L2_HIT_LAT` or memory) and are delivered to the LSQ one cycle later through the uniform FIFO.

### 1.10 L1D → PL2: `l1d_pl2_store_req` (CallerIfcCL, `L1DPL2StoreReq`, combinational issue from `@update_once`)

Forwarded store — unconditional, hit or miss (P1). Issued in the store's accept cycle.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `phys_addr` | `AddrWidth` | As received. |
| `size` | `SizeWidth` | As received. |
| `data` | `DataWidth` | As received. |
| `cbo_type` | 3 | Verbatim `CboType` value (including ZERO's memory-write semantics — owned by PL2, P8). |
| `idx` | SQ entry index | Echo identity. |
| `is_frag1` | 1 | Echo identity. |
| `memory_type` | 2 | Verbatim (ADR 0044). |
| `want_refill` | 1 | `True` iff `memory_type == CACHEABLE` and the store missed (P2/P3: PL2 then pushes the post-merge line); forced `False` for NC/IO (P5). |

> **Latency rationale:** combinational issue in the accept cycle is what makes "write-through" unconditional (I1): there is no later window in which a hit store could skip the forwarding.

### 1.11 PL2 → L1D: `l1d_pl2_store_resp` (CalleeIfcCL, `L1DPL2StoreResp`, Registered intake)

Store completion from PL2 (the merge point — P1's uniform completion). Buffered and relayed into the response FIFO.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `idx` | SQ entry index | Matches the forwarded request. |
| `is_frag1` | 1 | Echo identity. |
| `fault` | `FaultCodeWidth` | Relayed verbatim into `StoreDCacheResp.fault` (I7). |

> **Latency rationale:** registered intake + FIFO delivery; the completion cannot be produced earlier than this response (P1 — early-complete-on-L1-hit is a future optimization, §10).

### 1.12 PL2 → L1D: `pl2_refill_push` (CalleeIfcCL, `PL2RefillPush`, Registered intake, `rdy()` backpressure)

The ONLY fill source of L1D (I3). Full 64 B line, one push per cycle accepted. `rdy()` = staged-refill slot free (§2.3); when deasserted PL2 holds the push. The push carries PL2's post-fill/post-merge content (P3).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `line_addr` | `AddrWidth` | 64 B-aligned line address (`line_addr & (CacheBlkSize-1) == 0`, asserted). |
| `line_data` | `LineDataWidth` | The 512-bit line as a Python int: byte *i* of the line is bits `[8i +: 8]`. |

> **Latency rationale:** buffered intake with backpressure is the only flow control between PL2's miss machinery and L1D's arrays; P4 requires the accepted push to be visible to same-cycle classification, which the staged-refill forwarding (§2.3, §3.4) provides.

### 1.13 CacheCtrl → L1D: `cache_ctrl_cmd` (CalleeIfcCL, `CacheCtrlCmd`, Registered intake)

Control-plane command from the (future) centralized CacheCtrl block — the cbo fan-out and release coordinator (design decision 7). One command per cycle accepted; local reactions in §3.6.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `op` | 2 | `CboType` value restricted to `INVAL=1`, `CLEAN=2`, `FLUSH=3` (2-bit field). `NONE`/`ZERO` are not valid `CacheCtrlCmd` ops (ZERO is a store-channel memory op). Invalid values are a protocol error (asserted). |
| `line_addr` | `AddrWidth` | 64 B-aligned line address of the target line. |
| `tag` | 16 | 16-bit opaque transaction key echoed on `cache_ctrl_ack` (PL2 spec §1.8). |

> **Latency rationale:** registered intake; the local reaction is a single-line array operation that commits at the next cycle boundary, and the ack fires on the commit cycle (§3.6) — one command per cycle pipelines through.

### 1.14 L1D → CacheCtrl: `cache_ctrl_ack` (CallerIfcCL, `CacheCtrlAck`, Registered delivery)

Completion of the local reaction to the matching `cache_ctrl_cmd`, issued on the commit cycle (accept + 1) from `@update_once`.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `tag` | 16 | Echo of `CacheCtrlCmd.tag` (16-bit). |

> **Latency rationale:** the ack must not precede the effect it certifies; firing it on the commit cycle (after the `@update_ff` that applied the invalidation) keeps "ack ⇒ done" exact without putting interface calls in `@update_ff`.

### 1.15 L1D → LSQ (via CacheCtrl wiring): `evict_notify` (CallerIfcCL, `EvictNotify`, Registered delivery)

"Line left L1" notification — fires on PLRU eviction AND cbo-driven invalidations; voluntary/involuntary departures are indistinguishable on this port (I8). This feeds the LSQv2 LoadQueueRAR `released` semantics (LSQv2 §3.2 E1 hook: `snoop_inv(addr, is_resp)` → RAR sets `released` on hashed-key matches — the wiring replaces the TB release injector per LSQv2 §3.7 (iii)). Issued on the commit cycle of the departure from `@update_once`.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `line_addr` | `AddrWidth` | 64 B-aligned line address of the departed line. |

> **Latency rationale:** the notification certifies a completed departure, so it fires on the cycle after the departure decision (the cycle whose `@update_ff` edge dropped/invalidated the line), not on the decision cycle (§11.2).

### 1.16 TB peek (observation API): `peek_line(s, line_addr) -> Optional[int]`

A CL **method call, NOT a port** — the TB's read-through visibility hook (§10 "TB wiring" visibility sub-item). Returns the full 512-bit line (Python `int`, byte *i* at bits `[8i+7:8i]`) if the block currently knows that line's content, else `None`. Read-only: no PLRU touch, no state change. The TB checks L1D BEFORE PL2 (§0 freshness note).

| Returned content | When |
|--------|-------|
| Valid array line, **post update-on-hit** | A valid way's tag matches `line_addr` (any byte address in the line maps to the line); staged update-on-hit store merges are included. |
| Staged refill, **post the same-cycle merge** | `pending_refill` names the line (P4): the post-merge staged content (`next_refill_line_data`) wins over the arrays. |
| Accepted-but-unmerged store bytes | Store bytes in the intake slot or staged but uncommitted are overlaid — the freshest content the block will commit (the write-through in-flight window of the §0 note). |
| `None` | The block does not know the line (no valid way, no staged refill). Pending maintenance (cbo) ops are not reflected — peek reports content knowledge, not validity futures. |

> **Latency rationale:** combinational method read of committed + staged state — the TB observes the between-tick state exactly; it is not a port precisely so it cannot perturb the schedule (and cannot close the L1D↔PL2 scheduling loop).

**Completeness sweep:** the port census above is the complete L1D boundary — 7 LSQ ports (frozen), 5 PL2 ports (new), 3 control ports (new), plus the §1.16 observation method (not a port). There is no fill-request port (I3), no writeback port (I1/P7), no MSHR-status port, and no probe-skip decision port (CG-1 struck probe-skip: the probe fires regardless, P5).

## 2. Internal Data Structures

| Variable | Type | Description |
|----------|------|-------------|
| `state_tag[NumSets][Assoc]` | SRAM | Tag array entry `{valid:1, tag:TagWidth}` per way. Read by classification (§3.1–§3.3); written only by refill commit and cbo invalidate (§3.4/§3.6). **No dirty bit (I1).** |
| `state_data[NumSets][Assoc]` | SRAM | `LineDataWidth`-bit line per way. Written by refill commit and by store update-on-hit; read by load/probe hit extraction. |
| `state_plru[NumSets]` | FF array | Tree-PLRU state, `Assoc − 1` bits per set (7 bits at 8-way). Updated on load/store PA hits and refill allocation; not updated on probe hits (§11.2). Victim = tree walk (§3.7). |
| `pending_refill` | Layer-1 buffer (1 entry) | Staged refill (§2.3). Written only by `pl2_refill_push.recv`; consumed and cleared by `@update_ff`. |
| `pending_probe[N_rd]` | Layer-1 buffer (3 entries) | Probe track (§2.4). Written by `va_probe_req.recv`/`va_probe_pa.recv`; consumed by classification and the FIFO enqueue. |
| `pending_load_req[N_rd]` | Layer-1 buffer (3 entries) | Buffered `LoadToDCacheReq` (§2.7). Written only by `lsq_dcache_load_pa_req.recv`. |
| `pending_store_req[N_wr]` | Layer-1 buffer (1 entry) | Buffered `StoreToDCacheReq` (§2.7). Written only by `lsq_dcache_store_pa_req.recv`. |
| `pending_pl2_load_resp` / `pending_pl2_store_resp` | Layer-1 buffers (1 entry each) | Buffered PL2 responses (§1.9/§1.11) awaiting FIFO enqueue. |
| `pending_ctrl_cmd` | Layer-1 buffer (1 entry) | Buffered `CacheCtrlCmd` (§2.6). |
| `pending_resp_fifo` | FIFO, depth `D_resp = 3` | The response FIFO (§2.5). |
| `state_ctrl_commit` | FF (1 entry) | Committed ack/evict staging for a cbo command: `{valid, tag, evict_valid, evict_line_addr}` (§2.6). |
| `state_evict` | FF (1 entry) | Committed eviction staging for a PLRU victim: `{valid, line_addr}` (§2.6). |
| `next_*` | wire | Layer 2–4 next-state staging computed by the single classification `@update_once`; consumed and cleared by `@update_ff`. |

### 2.1 Tag / Data Array Geometry

- `NumSets = L1DSize / (Assoc × CacheBlkSize)` (default 64), `Assoc` default 8.
- Index extraction: `index = addr[BlockOffsetWidth +: IndexWidth]`; tag: `addr[BlockOffsetWidth + IndexWidth +: TagWidth]`.
- Per-way size = `NumSets × CacheBlkSize` = 4 KiB at the default geometry — exactly the I2 limit; the construct-time check (§7.2) is why 32 KiB/8-way (64 sets) is the largest default geometry and 128 sets would be illegal.

### 2.2 PLRU State

Tree PLRU: `Assoc − 1` bits per set; `plru_walk(set)` returns the victim way; `plru_touch(set, way)` points bits away from the accessed way (algorithm as [ICache_Block_Spec.md](ICache_Block_Spec.md) §3.7). Touched on: load hit, store hit, refill allocation/refresh. Not touched on VA probe hits (speculative — §11.2).

### 2.3 Staged Refill (`pending_refill`) — fields and purpose

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Slot occupied (accepts at most one push per cycle; `pl2_refill_push.rdy() == not valid` at intake). |
| `line_addr` | `AddrWidth` | 64 B-aligned address of the pushed line. |
| `line_data` | `LineDataWidth` | Line content; the P4 same-cycle store merge writes into this field before commit. |
| `victim_way` | `log2(Assoc)` | Way chosen at staging (PLRU victim, or the existing way on refresh); set at staging, used at commit. |
| `evict_valid` | 1 | The commit will drop a valid victim (allocation into an occupied victim way). |
| `evict_line_addr` | `AddrWidth` | Line address of that victim (captured at staging — the arrays are overwritten at the commit edge, so the address must be captured before it). |

**Why it exists (P4):** the push is accepted at cycle N but the array write commits at the N→N+1 edge. Without the staged entry, an access at cycle N to the pushed line would miss against empty arrays, and a same-cycle store would have nowhere to merge. The staged entry makes the accepted line visible in its accept cycle (hit classification + forwarding from `line_data`) and is the merge target for a same-cycle store; it commits with the merge.

### 2.4 Probe Track (`pending_probe[N_rd]`)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry occupied. |
| `tag` | probe txn key | Matched against `VAProbePA.tag`. |
| `index` | `IndexWidth` | Set index extracted from `vaddr` at Phase A. |

Phase B reads the arrays/staged refill at `index` and compares the paddr tag; the entry frees when the response is enqueued. A `VAProbePA` whose key matches no valid entry is a protocol violation (asserted).

### 2.5 Response FIFO (`pending_resp_fifo`, depth `D_resp = ResponseBufferDepth = 3`)

| Entry Field | Width | Description |
|-------|-------|-------------|
| `chan` | 2 | `PROBE | LOAD | STORE` — selects the drain port (`lsq_dcache_va_probe_resp` / `lsq_dcache_load_resp` / `lsq_dcache_store_resp`). |
| `key` | max key width | `tag` (probe) or `idx` (load/store) — the response matching key. |
| `is_frag1` | 1 | Echo (load/store; `0` for probe). |
| `data` | `DataWidth` | Response data (probe word / load bytes). |
| `aux` | 2 | `hit` for PROBE; unused for LOAD/STORE. |
| `fault` | `FaultCodeWidth` | LOAD/STORE fault (I7); `0` for PROBE. |
| `cflow_hint` | key width | LOAD only: per-cflow attribution id for `LoadDCacheResp` (G-41) — stamped from the request on the hit path, relayed from PL2's echo on the miss path. `0` for PROBE/STORE. (Payload relay only — not per-request tracking.) |

**Behavior:** every LSQ-bound response transits this FIFO (uniform delivery = enqueue + 1 cycle). Enqueue sites: classification (hit responses), the PL2-response relay (miss responses), probe Phase B (probe responses). Drain: `@update_once`, up to `N_rd = 3` entries per cycle with at most `N_wr = 1` STORE entry and at most 1 PROBE entry; each call guarded by the destination's `rdy()`. Per-channel order is FIFO order; cross-channel order is not architecturally visible (LSQ matches by key).

### 2.6 Control / Eviction Staging

Both notification paths are **bounded staging queues** drained by Phase C, not single-entry registers (the queue depths are fixed at construct and are not `O3Params` knobs):

- `state_ack_data[1]` + `state_ack_head/count` — the CacheCtrl cbo acknowledgement queue (depth 1: at most one CacheCtrl cbo per cycle). Pushed from the classification phase; popped by the ack call in Phase C.
- `state_evict_data[4]` + `state_evict_head/count` — the eviction-notify queue (depth 4 = the 3-wide response-push cap plus one slot of staging slack). Pushed when a refill victim is dropped or a cbo invalidates a line; popped by `evict_notify` in Phase C.

Both are reset to `head = count = 0` and both carry a construct-time `assert count <= depth` at the commit site. A full queue is backpressure (the producer holds its pending slot and retries), never a drop.

`pending_refill` is cleared by its **last consumer**, `up_once_stage_refill` (Layer 4), in the same cycle it consumes it (plan-set 2026-11-02 R5) — it does not survive to the commit edge.

### 2.7 Per-Cycle Accept State

`pending_load_req[N_rd]` / `pending_store_req[N_wr]` hold at most one request per accept slot; each `recv` writes exactly one slot (R14a) and `rdy()` deasserts when no slot is free (R20). A slot frees when the classification `@update_once` has consumed it (last consumer clears — the `@update_ff` must not clear a `pending_*` that Layer 4 consumes).

### 2.8 State Mutation Discipline

All `state_*` variables are mutated **only** in `@update_ff` (Layer 5). CalleeIfcCL methods buffer into `pending_*` (Layer 1); `@update_once` (Layers 2–4) reads committed `state_*`, computes next state into `next_*`, and issues all `CallerIfcCL` calls; no interface calls are permitted inside `@update_ff`. The last consumer of each `pending_*` clears it. Backpressure chain (§3.8) is derived from these structures only.

## 3. Functionalities

Ordering follows the pipeline events: intake → classify → forward/relay → refill → control → eviction → backpressure.

### 3.1 `lsq_dcache_load_pa_req` handling — load classification (hit / miss / NC)

1. Layer 1 `recv` buffers the request into a free `pending_load_req` slot (`rdy()` = slot free).
2. Classification `@update_once` (accept cycle, after refill staging — P4):
   a. If `memory_type != CACHEABLE` (NC/IO): no array access. Forward via `l1d_pl2_load_req` with `want_refill=False` (P5, I6). Skip to step 4.
   b. Extract `index`, `ptag` from `paddr`. Compare `ptag` against `state_tag[index][*]` valid ways; also compare against `pending_refill` (staged hit — P4): hit iff `pending_refill.valid and pending_refill.line_addr == line_addr(paddr)`. (`bank_map` is empty in the tested scalar case — §1.4/§10.)
   c. Hit → extract `size` bytes at the request offset from the hit way (or `pending_refill.line_data` on a staged hit, with any same-cycle merged store bytes — §3.4); `plru_touch(index, hit_way)` (skip for a staged hit — the allocation touches at commit); enqueue `{chan=LOAD, key=idx, is_frag1, data, fault=0, cflow_hint}` (I7: hit ⇒ fault 0; `cflow_hint` stamped from the request, G-41).
   d. Miss → forward via `l1d_pl2_load_req` with `want_refill=True` (P2, I4). No allocation, no array write (I4).
3. Layer 5 commits the PLRU touch.
4. Miss completion: `l1d_pl2_load_resp.recv` (§3.5) enqueues `{chan=LOAD, key=idx, is_frag1, data, fault, cflow_hint}` (fault relayed verbatim, I7; `cflow_hint` = PL2's echo, G-41).

> Called by: LSQv2 LoadUnit s2 PA-read issue (LSQv2 §3.1/§6.1). Split (line-crossing) loads arrive as two fragments; each is an independent request (ADR 0022).

```text
# Layer 1 — CalleeIfcCL method (buffers only)
def load_pa_req_recv(s, msg):
    slot = first free pending_load_req slot (rdy() asserted iff one exists)
    s.pending_load_req[slot] = msg          # R14a: one writer

# Layer 2-4 — up_once_classify (@update_once; reads state_* + pending_*, after up_once_stage_refill)
for slot in range(N_rd):                    # R23: bounded
    req = s.pending_load_req[slot]
    if not req.valid: continue
    if req.memory_type != CACHEABLE:
        s.l1d_pl2_load_req(req.paddr, req.size, req.idx, req.is_frag1,
                           req.memory_type, cflow_hint=req.cflow_hint,
                           want_refill=False)   # P5
    else:
        hit, way = lookup(req.paddr)        # arrays OR pending_refill (P4); bank_map=[] scalar (§1.4)
        if hit:
            data = extract(s, req, way)     # staged-refill forwarding included
            s.pending_resp_fifo.push(LOAD, req.idx, req.is_frag1, data,
                                     fault=0, cflow_hint=req.cflow_hint)   # G-41
            s.next_plru_touch = (index(req), way)          # staged hit: no touch
        else:
            s.l1d_pl2_load_req(req.paddr, req.size, req.idx, req.is_frag1,
                               req.memory_type, cflow_hint=req.cflow_hint,
                               want_refill=True)   # P2
    s.pending_load_req[slot] = None         # last consumer clears

# Layer 5 — up_ff_commit (@update_ff; the only state mutator)
s.state_plru[...] = apply(s.next_plru_touch); consume/clear next_* ; reset branch (§6.4)
```

### 3.2 `lsq_dcache_store_pa_req` handling — write-through, update-on-hit, miss→forward

1. Layer 1 `recv` buffers into `pending_store_req[0]` (`rdy()` = slot free).
2. Classification `@update_once` (accept cycle; after refill staging — P4):
   a. NC/IO (`memory_type != CACHEABLE`): no array access of any kind. Forward with `want_refill=False` (P5).
   b. Cacheable: lookup as §3.1 step 2b (including staged-refill hit).
   c. Hit → **update-on-hit** (I5) for store data (`cbo_type ∈ {NONE, ZERO}`): merge the low `size` bytes of `data` at the request offset into the hit way's line (staged hit: merge into `pending_refill.line_data` — P4's same-cycle merge, which commits with the refill). The `ZERO` **block form** (`size == CacheBlkSize`) merges zeros over the whole containing block instead (see 2e). `plru_touch` (committed way only). No response yet.
   d. Miss → **no array write** (I5). Do not allocate (I4).
   e. **Store-channel cbo (`cbo_type != NONE`) — dual trigger of the §3.6 local reaction table:** `INVAL`/`FLUSH` invalidate the addressed line if present and valid (+ `evict_notify`, I8); `CLEAN` is a local no-op (never dirty, I1); `ZERO` is store data (steps 2b–2d + the P3 write-through path) with **block semantics pinned (amended 2026-11-01)**: at scalar size (`size ∈ {1,2,4,8}`) it is an ordinary byte merge of its payload; at `size == CacheBlkSize` (64 B — the v1 `cbo.zero` sender shape) it **zeroes the CacheBlkSize block CONTAINING `phys_addr`** (base = `phys_addr & ~(CacheBlkSize-1)`; the payload is ignored and the merge covers the full block). Write-through rules are unchanged: L1D zeroes its copy if present and forwards to PL2, which zeroes its line and issues the memory effect per its rules. The step-2c merge applies to `NONE`/`ZERO` only (INVAL/CLEAN/FLUSH consume no `data` payload). **R3 ruling 2026-11-01:** the `size == CacheBlkSize` `ZERO` form is a **full-line overwrite** — PL2 allocates/updates the line as zeros (dirty) with NO memory fetch (PL2_Block_Spec §3.5/§3.7), and PL2 waiter responses / refill-push content reflect store-merge state at response time (merges win over in-flight fill data, PL2 §5.1).
   f. **Forward unconditionally** (P1, I1): `l1d_pl2_store_req(...)` with `want_refill = (cbo_type ∈ {NONE, ZERO} and memory_type == CACHEABLE and miss)` (a cbo maintenance op never requests a push). PL2 applies its own reaction table (P8) from the same `cbo_type` trigger. On a cacheable store miss PL2 merges and then pushes the POST-merge line (P3) — the store's bytes are in the allocated line by construction.
3. Layer 5 commits the line merge (hit) and PLRU touch.
4. Completion (P1): `l1d_pl2_store_resp.recv` (§3.5) enqueues `{chan=STORE, key=idx, is_frag1, fault}`; `lsq_dcache_store_resp` fires from the FIFO drain. Completion is never produced earlier than PL2's store response (§10 for the future optimization).

> Called by: LSQv2 PSQ drain engine (PSQ-resident cflows only — ORB-resident cflows have no D-Cache path, LSQv2 §3.5). `cbo_type != NONE` rides the same path to PL2 **and** dual-triggers the §3.6 local reaction table (ZERO's memory write is PL2's, P8).

```text
# Layer 1 — CalleeIfcCL method (buffers only)
def store_pa_req_recv(s, msg):
    assert s.pending_store_req[0] is None   # R20 rdy guard
    s.pending_store_req[0] = msg

# Layer 2-4 — up_once_classify
req = s.pending_store_req[0]
if req is not None:
    store_data = req.cbo_type in (NONE, ZERO)   # ZERO = ordinary store data (P3)
    cacheable = (req.memory_type == CACHEABLE)
    hit, way = lookup(req.phys_addr) if cacheable else (False, -1)
    if cacheable and hit and store_data:
        merge_bytes(s, req, way)            # way == STAGED ⇒ into pending_refill.line_data (P4)
        s.next_plru_touch = (index(req), way) if way != STAGED else None
    if req.cbo_type in (INVAL, FLUSH):
        s.next_ctrl_commit = invalidate(line_addr(req.phys_addr))   # §3.6 table (dual trigger)
    # CLEAN: local no-op (never dirty, I1)
    s.l1d_pl2_store_req(req.phys_addr, req.size, req.data, req.cbo_type,
                        req.idx, req.is_frag1, req.memory_type,
                        want_refill = store_data and cacheable and not hit)   # P1 unconditional, P2/P3/P5
    s.pending_store_req[0] = None

# Layer 5 — up_ff_commit: merge into state_data / commit staged refill with merge
```

### 3.3 `lsq_dcache_va_probe_req` / `lsq_dcache_va_probe_pa` — two-phase VIPT probe (P6)

1. Phase A (`va_probe_req.recv`, Layer 1): buffer `{tag, index=vaddr[Index-extract]}` into a free `pending_probe` entry. `rdy()` = entry free.
2. Phase B (`va_probe_pa.recv`, Layer 1): buffer the `{tag, paddr}`.
3. Classification `@update_once` (accept cycle of Phase B; ordered after refill staging — P4): match `tag` to the track entry; compare `paddr` tag against `state_tag[index][*]` and `pending_refill` (staged-refill forwarding — P6/P4). Compute `hit`, and on hit extract the 64-bit word containing the probed address (§1.3) from the hit way or `pending_refill.line_data`.
4. Enqueue `{chan=PROBE, key=tag, data, aux=hit}`; the FIFO delivers `lsq_dcache_va_probe_resp` at Phase B + 1 (L1_HIT_LAT = 1).
5. NC/IO: no special casing is needed — such lines are never in the arrays and never staged, so the probe misses (P5, CG-1: the probe fires regardless). PLRU is not touched by probe hits (§11.2).
6. **Probe-pair completion contract (amended 2026-11-01):** every accepted `VAProbeReq` is completed by exactly one `VAProbePA`, even on fault/cancel. The producer (DTLBProbe) must send the PA leg to complete the pair even when the probe is cancelled (translation fault result or DTLB-miss recovery); the two-phase pairing (§2.4, I10 — req+PA matched by tag, both clear together) parks the track entry forever otherwise. A cancelled probe's late response is ignored by the producer on its cancel path.

> Called by: LSQv2 LoadUnit s0b/s2 probe issue (LSQv2 §3.1, E3). `VAProbeReq`/`VAProbePA`/`VAProbeResp` are the frozen dataclasses (§3.1 census shape: both probe legs carry `memory_type`, but the VA leg's value is don't-care per LSQv2 §3.1 B5 — the meaningful type rides the PA leg).

### 3.4 `pl2_refill_push` — accept, staged visibility, allocate/refresh, same-cycle merge (P4)

```text
# Layer 1 — pl2_refill_push.recv (buffers only; rdy() = pending_refill is None)
s.pending_refill = {valid: True, line_addr: msg.line_addr, line_data: msg.line_data,
                    victim_way: unset, evict_valid: False, evict_line_addr: 0}

# Layer 2-4 — up_once_stage_refill (@update_once; runs BEFORE up_once_classify)
#   (a) decide allocate vs refresh: matching valid way? victim_way := that way (refresh),
#       else victim_way := plru_walk(index); evict_valid := tag[index][victim_way].valid
#       and evict_line_addr := that victim's line_addr  (captured BEFORE the overwrite)
#   (b) same-cycle store merge (P4): any pending_store_req naming this line merges its
#       bytes into pending_refill.line_data here (the classify pass then sees the merged
#       content and classifies the store as a staged hit)
#   (c) if a pending cbo (store-channel `cbo_type` or `cache_ctrl_cmd`, §3.6) invalidates
#       this line (same-cycle cbo), suppress the commit of the invalidated line — the cbo
#       reaction wins (§3.6 priority)

# Layer 2-4 — up_once_classify (after (a),(b)): staged hit/forwarding for all accesses

# Layer 5 — up_ff_commit
#   commit: state_tag[index][victim_way] = {valid: 1, tag}, state_data[index][victim_way]
#   = pending_refill.line_data (merged), plru_touch(index, victim_way);
#   if evict_valid: state_evict = {valid: 1, line_addr: evict_line_addr}   (fires §3.7)
#   clear pending_refill
```

Rules: a push whose line is already valid **refreshes** that way (data overwrite + PLRU touch, no eviction, no `evict_notify`); a push into an unoccupied/wrong-tag way **allocates** at the PLRU victim and drops a valid victim with `evict_notify` (P7). The staged line is readable by loads and probes in its accept cycle (P4). Throughput: one push accepted per cycle (pipelined commit).

### 3.5 `l1d_pl2_load_resp` / `l1d_pl2_store_resp` — relay

1. Layer 1 `recv` buffers into `pending_pl2_load_resp` / `pending_pl2_store_resp` (`rdy()` = slot free **and** response FIFO not full — §2.8).
2. `@update_once`: push `{chan=LOAD/STORE, key=idx, is_frag1, data, fault, cflow_hint}` into the response FIFO (fault verbatim, I7; `cflow_hint` = the PL2 echo on LOAD, `0` on STORE — G-41). Clear the pending slot (last consumer).
3. The FIFO drain delivers `lsq_dcache_load_resp` / `lsq_dcache_store_resp` one cycle later (§2.5). For stores this is the P1 completion point (after PL2's merge).

### 3.6 Cbo local reactions — dual triggers, ONE reaction table (store-channel `cbo_type` + `cache_ctrl_cmd`)

The store channel's `cbo_type` and the `cache_ctrl_cmd` channel are **dual triggers of ONE L1D-local reaction table** (design decision 7 scopes the *orchestration* to CacheCtrl — icache/LSQ fan-out — not the reactions themselves; the store-channel trigger is the LSQ-side path). The PL2-side reactions are P8, applied by PL2 from the same triggers (cross-ref only):

| `op` | L1D local reaction |
|------|--------------------|
| `INVAL` | Invalidate the named line if present and valid (+ `evict_notify{line_addr}`); complete. |
| `CLEAN` | **No-op** — L1D is never dirty (I1); complete. |
| `FLUSH` | Invalidate if present and valid (+ `evict_notify{line_addr}`); complete. |
| `ZERO` | Store data with block semantics — the P3 write-through path (§3.2 steps 2b–2d); no invalidation. Scalar size = ordinary byte merge; at `size == CacheBlkSize` the op zeroes the CacheBlkSize block CONTAINING `phys_addr` (base = `phys_addr & ~(CacheBlkSize-1)`, payload ignored). (Store-channel only; not a valid `CacheCtrlCmd.op`.) |

Trigger-specific completion: the `cache_ctrl_cmd` trigger completes with `cache_ctrl_ack{tag}`; the store-channel trigger completes with the ordinary `lsq_dcache_store_resp` (P1 — after PL2's completion) and issues **no** ack. `evict_notify` fires identically for both triggers (I8). L1D still forwards every store-channel access — including cbo ops — to PL2 (P1), which applies its own reaction table (P8) from the same `cbo_type` trigger.

1. Layer 1 `recv` buffers into `pending_ctrl_cmd` (1 entry; `rdy()` = free) — the store-channel trigger arrives in `pending_store_req[0]` (§3.2).
2. `up_once_stage` (accept cycle): compute the reaction target (`index`/tag match) and write `next_ctrl_commit = {valid, tag, evict_valid, evict_line_addr}` (capture the departed line's address before the overwrite; `tag` = the cmd's ack key — unused for the store-channel trigger).
3. Layer 5 (`@update_ff`, accept+1 edge): apply the invalidation (`state_tag[index][way].valid = 0`) and commit `state_ctrl_commit`.
4. `up_once` (accept+1): issue `cache_ctrl_ack{tag}` (cmd trigger only); if `evict_valid` issue `evict_notify{line_addr}` (I8); clear staging via `next_*`.
5. Throughput: one cbo per cycle (either trigger; pipelined). Same-cycle access vs cbo: the invalidation commits at the cycle boundary, so an access classified in the accept cycle may still observe the line; CacheCtrl serializes cbo against accesses at the system level (fence semantics) — §11.2. A same-cycle refill push of a line the cbo invalidates is suppressed at staging (§3.4 (c)).

### 3.7 Eviction and `evict_notify` (P7, I8)

- **PLRU eviction:** at refill allocation with a valid victim, the victim is dropped at the commit edge (clean → dropped outright, **no** memory traffic, P7) and `evict_notify{victim line_addr}` fires on the commit cycle from `state_evict` (§2.6).
- **Cbo invalidation:** §3.6 steps 3–4.
- The port makes voluntary (replacement) and involuntary (snoop/cbo) departures indistinguishable — this is the E1 `release` feed for LSQv2 LoadQueueRAR (§1.15).

### 3.8 Backpressure handling

| Pressure point | Effect |
|----------------|--------|
| `pending_load_req` full | `lsq_dcache_load_pa_req.rdy()` deasserts; LSQ holds (valid/ready handshake). |
| `pending_store_req` full | `lsq_dcache_store_pa_req.rdy()` deasserts. |
| `pending_probe` full | `lsq_dcache_va_probe_req.rdy()` deasserts. |
| `pending_refill` occupied | `pl2_refill_push.rdy()` deasserts; PL2 holds the push. |
| Response FIFO full | `l1d_pl2_load_resp.rdy()` / `l1d_pl2_store_resp.rdy()` deassert (PL2 holds); and — because a new accept would need a FIFO entry — accept `rdy()`s deassert once staging would overflow the FIFO (admission control: an access is admitted only if a response entry is reserved or available). |
| LSQ resp ports not ready | FIFO holds; drain retries each cycle (`rdy()`-guarded calls). |

No request is ever dropped; every accepted request completes exactly once (I10).

## 4. Timing

### 4.1 CL Layer Mapping

| Concern | Layer / site |
|---------|--------------|
| Request intake (load/store/probe/PL2 resp/refill/ctrl cmd) | Layer 1 — CalleeIfcCL methods, buffered into `pending_*` |
| Refill staging (victim choice, same-cycle merge, cbo suppression) | `up_once_stage_refill` (`@update_once`, Layers 2–4) |
| Access classification, forwarding, FIFO enqueue, relay | `up_once_classify` (`@update_once`, Layers 2–4) |
| CallerIfcCL calls to peers (`l1d_pl2_*_req`, `lsq_dcache_*_resp`, `cache_ctrl_ack`, `evict_notify`) | Layers 2–4 only — never `@update_ff` |
| State commit (arrays, PLRU, staging, FIFO-slot clear) | Layer 5 — `up_ff_commit` (`@update_ff`); runs **before** `@update_once` within a sim_tick |

Ordering constraints (same-tick combinational data flow): `M(recv) < U(up_once_stage_refill) < U(up_once_classify) < U(up_once_drain)`.

### 4.2 Operation Latency

| Operation | Latency | Notes |
|-----------|---------|-------|
| Load/store/probe accept → classification (hit/miss known) | Combinational within the accept cycle | Classification runs in the accept cycle's `@update_once`; hit/miss is known to L1D at accept. |
| Accept → LSQ response delivery (hit or probe) | 1 cycle (`L1_HIT_LAT = DCACHE_HIT_CYCLES = 1`) | FIFO delivery = enqueue + 1. The ADR-0033 wakeup shift register (`issue + L1_HIT_LAT − ISS_LAT`) assumes this value. |
| Load/store miss → PL2 request issue | Same cycle as accept (combinational forwarding) | PL2's `L2_HIT_LAT = 10` budget starts at the accept edge. |
| PL2 resp → LSQ response delivery | 1 cycle | Uniform FIFO (miss adds +1 to PL2's latency — §11.2). |
| `pl2_refill_push` accept → arrays committed | 1 cycle (staged → `@update_ff`) | Visible to same-cycle accesses via staging (P4). |
| `cache_ctrl_cmd` accept → ack / `evict_notify` | 1 cycle (accept+1 = commit cycle) | Pipelined, 1 cmd/cycle. |
| Refill allocation with victim drop → `evict_notify` | 1 cycle (commit cycle) | Notify fires exactly when the line has left (§2.6). |

### 4.3 Per-Cycle Phase Ordering (within `tick()`)

`@update_ff` runs **before** `@update_once` in a sim_tick. Within the `@update_once` phase the blocks run in constraint order. Full cycle:

```text
tick N:
  @update_ff(up_ff_commit):
    1. fold the staged response pushes into the response FIFO ring (head/count)
    2. notification queues: pops first, then this cycle's staged pushes (evict depth 4, ack depth 1)
    3. cbo invalidations (next_ctrl_inval -> tag invalidate) — BEFORE the refill commit, so a refill
       victim way survives the edge (§6.2 priority 1)
    4. store update-on-hit merges (next_store_merge) — also before the refill commit: a merge into a
       victim way dies with the victim (the store is already at PL2 — P1)
    5. PLRU touches
    6. refill commit (pending_refill tag/data write at (index, victim_way), evict staging)
    7. reset branch when s.reset
  @update_once:
    Phase A — up_once_stage_refill:      (P4: refill accept ordered BEFORE classification)
      accept pending_refill; choose victim/refresh; capture evict_line_addr;
      apply same-cycle store merge into pending_refill.line_data;
      suppress staging content invalidated by a same-cycle pending_ctrl_cmd
    Phase B — up_once_classify:          (access classification)
      for each pending_load_req / pending_store_req / pending_probe entry:
        classify against state_* arrays + pending_refill (staged forwarding);
        hit  -> extract/merge data; enqueue response; stage PLRU touch
        miss -> CallerIfcCL forward to PL2 (want_refill per P2/P5)
      relay pending_pl2_*_resp into the FIFO; stage cbo reactions (§3.6)
    Phase C — up_once_drain:             (response delivery + notifications)
      drain FIFO entries into lsq_dcache_{va_probe,load,store}_resp (rdy-guarded);
      issue cache_ctrl_ack / evict_notify from the ack/evict staging queues
```

**`rdy()` contract (plan-set 2026-11-02 R7).** The Layer-1 `rdy()` guards are ordered **before** the
classification block that stages this cycle's reservations (`M(<intake>.rdy) < U(up_once_classify)`, plus
`M(pl2_refill_push.rdy) / M(store_pa_req.rdy) / M(cache_ctrl_cmd.rdy) < M(evict_notify)` and
`M(cache_ctrl_cmd.rdy) < M(cache_ctrl_ack)`). Consequently `rdy()` reflects **registered** occupancy only;
same-cycle reservations are the push site's job — `_fifo_push` re-checks admission and returns False, and the
caller keeps its `pending_*` slot and retries next cycle (I10: nothing is dropped). The opposite ordering
(producer block before the rdy guard) is a combinational loop in hardware (`recv -> pending -> classify ->
staged count -> rdy -> recv`) and must not be reintroduced.

Same-cycle hazard rules: (1) an access in Phase B sees a refill accepted in Phase A (P4/I9); (2) a same-cycle store's merge lands in `pending_refill.line_data` in Phase A and is visible to Phase B (the store classifies as a staged hit) and to the commit (P4); (3) the FIFO enqueue (Phase B) is never drained before the next cycle (delivery = enqueue + 1; the drain phase reads committed FIFO state); (4) arbitration when several Phase-B events name one line in one cycle: refill-staged content > committed arrays (the staged line is newer); a same-cycle cbo cmd suppresses the refill commit (cmd wins) and invalidates; two stores to one line cannot occur (accept width `N_wr = 1`).

### 4.4 Critical Paths

1. **Classify path (accept → hit/miss + forwarding):** `pending_*` read → tag compare (8-way) + staged compare → data mux/extract → FIFO push, or PL2 req call. Closes in one cycle because it is one bounded parallel compare + one mux; banking: tag compare per way in parallel, data read one way.
2. **Refill-staging path:** push intake → victim PLRU walk (7-bit tree) → same-cycle store byte-merge into 512-bit staging. Bounded and pure combinational.
3. **Drain path:** FIFO head → up to 3 `rdy()`-guarded calls. Structural, no datapath depth.

## 5. Major Data Flows

Cycle numbers use accept cycle = N. PL2 latency `L2 = L2_HIT_LAT = 10` (typical PL2 hit).

### 5.1 Load hit

1. LSQ: `lsq_dcache_load_pa_req` @N (§1.4). L1D buffers (§2.7).
2. `up_once_classify` @N: tag match on the committed way (or staged hit) → extract `size` bytes; enqueue FIFO (§3.1).
3. L1D: `lsq_dcache_load_resp{idx, is_frag1, data, fault=0, cflow_hint}` @N+1 (§1.6). Total: **1 cycle** (`L1_HIT_LAT`).

### 5.2 Load miss → PL2 relay

1. `lsq_dcache_load_pa_req` @N → classify miss @N → `l1d_pl2_load_req{..., want_refill=True}` @N (P2).
2. PL2 serves (`L2 = 10`): `l1d_pl2_load_resp{idx, is_frag1, data, fault, cflow_hint}` @N+10 (§1.9; `cflow_hint` = the echoed G-41 id) → FIFO enqueue @N+10.
3. `lsq_dcache_load_resp` @N+11 (I7: fault relayed).
4. Separately, `pl2_refill_push{line_addr, line_data}` @N+10 (post-fill, P2/P3) → staged @N+10 → arrays committed at the N+11 edge (§3.4). Later accesses hit from the N+11 classification onward.

### 5.3 Store hit (write-through)

1. `lsq_dcache_store_pa_req` @N → classify hit @N: local merge of `size` bytes (committed at the N+1 edge) + `l1d_pl2_store_req{..., want_refill=False}` @N (P1, I1/I5).
2. PL2 merges (`L2`): `l1d_pl2_store_resp{idx, is_frag1, fault}` @N+10 → FIFO @N+10.
3. `lsq_dcache_store_resp` @N+11 — **completion = PL2 merge** (P1; no early complete).

### 5.4 Store miss → refill allocate (post-merge line)

1. `lsq_dcache_store_pa_req` @N → classify miss @N: **no array write** (I5) → `l1d_pl2_store_req{..., want_refill=True}` @N (P1/P2).
2. PL2 merges the store and pushes: `pl2_refill_push` @N+10 carries the **POST-merge** line (P3) — the allocated line includes the store.
3. `l1d_pl2_store_resp` @N+10 → `lsq_dcache_store_resp` @N+11 (P1).
4. Refill staged @N+10 → allocated at the N+11 edge (PLRU victim; `evict_notify` @N+11 if the victim was valid — §5.8).

### 5.5 Refill push racing a same-cycle store (P4)

1. `pl2_refill_push{X, D}` accepted @N → staged (§2.3). `lsq_dcache_store_pa_req` to X @N.
2. `up_once_stage_refill` @N: the store's bytes merge into `pending_refill.line_data` (P4).
3. `up_once_classify` @N: the store classifies as a **staged hit** (sees the line, P4/I9) and is still forwarded to PL2 (P1) with `want_refill=False`.
4. Commit at the N+1 edge writes the merged content; the allocated line contains the store. (A load/probe to X @N likewise returns the staged, merged data — P4 forwarding.)

### 5.6 NC/IO pass-through

1. `lsq_dcache_load_pa_req{memory_type=NC}` @N → no array access (I6) → `l1d_pl2_load_req{want_refill=False}` @N (P5).
2. `l1d_pl2_load_resp` @N+L2 → `lsq_dcache_load_resp` @N+L2+1. **No push follows** (want_refill False) and the arrays never gain the line (I6).
3. A VA probe of the same region fires normally (CG-1) and returns `hit=False` (P5).

### 5.7 `cbo.inval` via CacheCtrl + `evict_notify`

1. `cache_ctrl_cmd{op=INVAL, line_addr=X, tag=T}` accepted @N (§1.13).
2. @N: staging computes the target (§3.6 step 2). At the N+1 edge the line's `valid` clears.
3. @N+1: `cache_ctrl_ack{tag=T}` and (line was present) `evict_notify{line_addr=X}` (I8) — the RAR `released` feed (LSQv2 E1, §1.15).
4. `CLEAN` follows the same timing with no array effect and no `evict_notify`; `FLUSH` behaves as `INVAL` for L1D. The store-channel trigger (`cbo_type` on `lsq_dcache_store_pa_req`) takes the same reaction table with the same timing from the store's accept cycle, completing via `lsq_dcache_store_resp` instead of `cache_ctrl_ack` (§3.6).

### 5.8 PLRU eviction

1. Refill allocate @N where the PLRU victim way is valid: victim captured into the staged entry (`evict_valid`, `evict_line_addr`) @N (§3.4).
2. At the N+1 edge the victim is overwritten — dropped clean, **no memory traffic** (P7).
3. @N+1: `evict_notify{line_addr of the victim}` (I8) — indistinguishable from the cbo case on the port.

## 6. Control FSM — States, Transitions, and Actions

### 6.1 Scope — stateless classification + buffers (justification)

L1D has **no per-request FSM**: every request is classified and forwarded in its accept cycle, and all multi-cycle behavior is carried by buffers (probe track, staged refill, response FIFO) whose lifecycles are single-shot (occupy → consume). There is no walk, no retry state, no miss state — miss tracking is PL2's (design decision 3). The only sequencing worth naming is the one-cycle staging lifecycle below; a per-request accept/forward FSM would add states that never branch.

#### Staged-refill / control-staging lifecycle

| State | Meaning |
|-------|---------|
| `FREE` | `pending_refill` empty (`pl2_refill_push.rdy() == 1`); `state_evict`/`state_ctrl_commit` invalid. |
| `STAGED` | Push accepted this cycle; visible to classification/forwarding (P4); commit armed at the next edge. |
| `COMMITTED` | Arrays written at the edge; eviction/ack notifications fire this cycle; slot returns to `FREE`. |

| Current | Event | Next | Actions |
|---------|-------|------|---------|
| `FREE` | `pl2_refill_push.recv` | `STAGED` | Buffer line; choose victim/refresh; capture `evict_line_addr`; apply same-cycle store merge (P4). |
| `STAGED` | same-cycle cbo (store-channel `cbo_type` or `cache_ctrl_cmd`) naming the line | `FREE` | Suppress the commit (cbo wins, §3.4 (c)); the cbo reaction proceeds. |
| `STAGED` | cycle boundary | `COMMITTED` | `@update_ff`: tag/data write at `victim_way`, PLRU touch, `state_evict` staged if victim valid. |
| `COMMITTED` | `@update_once` of the commit cycle | `FREE` | Fire `evict_notify` if staged; clear. |

The control-command lifecycle is the same shape with `pending_ctrl_cmd` → `state_ctrl_commit` → ack/evict (§3.6).

#### Probe-track entry lifecycle

| Current | Event | Next | Actions |
|---------|-------|------|---------|
| `FREE` | `va_probe_req.recv` | `PHASE_A` | Buffer `{tag, index}`. |
| `PHASE_A` | `va_probe_pa.recv` (matching `tag`) | `PHASE_B` | Buffer `{tag, paddr}`. |
| `PHASE_B` | classification (`up_once_classify`) | `FREE` | Tag compare + staged forwarding; enqueue probe response; entry freed. |

A `VAProbePA` with no matching `PHASE_A` entry is a protocol violation (asserted).

### 6.2 Transition Priority (Same-Cycle Arbitration)

1. Cbo reaction (invalidate/suppress; either trigger — store-channel `cbo_type` or `cache_ctrl_cmd`, §3.6) — wins over a same-cycle refill of the same line and over same-cycle access classification effects on that line's validity at the commit edge.
2. Refill accept/staging (incl. same-cycle store merge into the staged line) — ordered before access classification (P4).
3. Access classification (load/store/probe) — sees staged content; stores merge into staged content.
4. Response drain and notifications (`cache_ctrl_ack`, `evict_notify`).

Loser behavior: the suppressed refill push is acknowledged to PL2 (the push was accepted; its commit is dropped — PL2 is the coherence owner and a later push refreshes); access classification against a line whose invalidation commits at the same edge may still report `hit=True` for the accept cycle (§3.6 step 5, §11.2).

### 6.3 Reset and Initialization

| Structure | Reset value |
|-----------|-------------|
| `state_tag[*][*].valid` | 0 (all lines invalid; tag bits unspecified) |
| `state_data[*][*]` | unspecified (no line valid) |
| `state_plru[*]` | 0 |
| `pending_refill` | empty (`valid=0`) |
| `pending_probe[*]` | empty |
| `pending_load_req[*]`, `pending_store_req[*]` | empty |
| `pending_pl2_load_resp`, `pending_pl2_store_resp`, `pending_ctrl_cmd` | empty |
| `pending_resp_fifo` | empty |
| `state_ctrl_commit`, `state_evict` | invalid |

Reset is synchronous (`@update_ff` `s.reset` branch; R17). First cycle after reset: all `rdy()`s assert (buffers empty), all lookups miss, no response is outstanding.

## 7. Design Parameters

| Parameter | Default / Typical | Description |
|-----------|-------------------|-------------|
| `L1DSize` | 32 KiB | Total data capacity (constructor parameter). |
| `Assoc` | 8 | Ways; power of two (PLRU tree). |
| `NumSets` | `L1DSize / (Assoc × CacheBlkSize)` = 64 | Derived; power of two. |
| `CacheBlkSize` | `O3Params.CacheBlkSize` = 64 | Line size (bytes); fixed system property. |
| `PageOffsetWidth` | 12 | 4 KiB pages; bounds the VIPT geometry (I2). |
| `DCACHE_HIT_CYCLES` / `L1_HIT_LAT` | 1 | Hit latency (params.py: `L1_HIT_LAT = DCACHE_HIT_CYCLES`). |
| `L2_HIT_LAT` | 10 | PL2 hit latency (params.py; consumed for budgeting only — L1D's timing is event-driven). |
| `DcacheReadPorts` | 3 | Load/probe accept width; load-response drain cap. |
| `DcacheWritePorts` | 1 | Store accept width; store-response drain cap (W-wide TSO issue cap). **Only 1 is implemented**: the construct asserts `cfg_write_ports == 1`; a multi-port store datapath is a TODO, not a silent no-op. |
| `ResponseBufferDepth` | 4 | Response FIFO depth (independent parameter; power of two so the ring wrap is a mask — plan-set 2026-11-02 R11). |
| `AddrWidth` / `DataWidth` / `SizeWidth` / `FaultCodeWidth` | 64 / 64 / 4 / 8 | From `O3Params`. |
| `LineDataWidth` | `CacheBlkSize × 8` = 512 | Line data as Python int. |

**Storage size (default config):** data 32 KiB; tags 64 sets × 8 ways × (52 + 1) bits ≈ 3.3 KiB; PLRU 64 × 7 bits = 56 B. Total ≈ 35.4 KiB. Banking guidance: tag compare 8-way parallel; data array 1 read + 1 write port (the single writer is `up_ff_commit`).

### 7.1 Validation Constraints (construct-time / config-sweep)

- `NumSets × CacheBlkSize ≤ 4096` — VIPT no-alias (I2). The constructor **raises** on violation.
- `BlockOffsetWidth + IndexWidth ≤ PageOffsetWidth` — equivalent form of the above.
- `L1DSize == NumSets × Assoc × CacheBlkSize` (consistency).
- `NumSets` and `Assoc` are powers of two (indexing; PLRU tree).
- `L2_HIT_LAT ≥ L1_HIT_LAT` (params.py invariant; enforced at construct).
- `ResponseBufferDepth ≥ 1`; recommended `== DcacheReadPorts` (current config satisfies both).
- `L1_HIT_LAT ≥ ISS_LAT` (ADR 0033 shift-register depth; consumer-side constraint, recorded here for the sweep).

## 8. CL Modeling Conventions

| Concern | Convention |
|---------|------------|
| Routing / classification / forwarding | Combinational (`@update_once`) — `up_once_stage_refill` then `up_once_classify`, ordered by `U<U` constraints |
| Buffers, arrays, staging | State (`@update_ff`) — `@update_once` computes into `next_*`; `up_ff_commit` commits and clears |
| Self-generated control to peers | Combinational (`@update_once`), point-to-point — all `CallerIfcCL` calls in Phases A–C (§4.3), guard conditions stated per port |
| Callee ports (`lsq_dcache_*_req`, `l1d_pl2_*_resp`, `pl2_refill_push`, `cache_ctrl_cmd`) | `CalleeIfcCL` — buffer into `pending_*` (Layer 1); `rdy()` checks `pending_*` availability (R20); last consumer clears |
| `@update_ff` ordering | Runs BEFORE `@update_once` in a sim_tick; no interface calls inside `@update_ff` (R16/R18) |
| Bounded iteration | All scans are `for i in range(Assoc)` / `range(N_rd)` (R23); no while/recursion; way-parallel compare is the CL of an 8-way CAM compare |
| Types | All messages are `@dataclass` (R28); `MemoryType`/`CboType` enums have explicit integer values; bit widths explicit or derived (§1 Notation) |
| Naming | `state_*` committed, `pending_*` Layer-1 staging, `next_*` Layer 2–4 next-state (R_VAR) |

> **Scope statement:** L1D is a pure slave-and-forwarder datapath: it makes no coherence decisions (PL2 is the coherence/miss owner, P8), issues no memory requests, and never generates faults. Its only `CallerIfcCL` outputs are the PL2 access requests, the LSQ responses, and the `cache_ctrl_ack`/`evict_notify` control pair. There is no hidden caller/callee edge: the port census in §1 is complete.

## 9. Verification and Test-Plan Hooks

Block tests (`pymtl3/o3-block-tests/L1DCache/`, per the repo convention) **stub PL2 and CacheCtrl** — a scripted PL2 responder (fixed `L2_HIT_LAT`-style latency, programmable faults, scripted refill pushes) and a scripted CacheCtrl command driver. TB wiring and gem5 bridges are out of scope (§10). Suggested cases (map 1:1 to §5 and the §0.2 invariants):

| Test | Covers | Assertions |
|------|--------|------------|
| T1 load hit | §5.1, I10 | Response at accept+1; `fault=0`; PLRU touched. |
| T2 load miss relay + refill | §5.2, P2, I3/I4 | `l1d_pl2_load_req.want_refill=True`; resp relayed (fault verbatim, I7); push allocates; subsequent access hits. |
| T3 store hit write-through | §5.3, P1, I1/I5 | `l1d_pl2_store_req` fired **regardless of hit**; local bytes merged; `lsq_dcache_store_resp` **only after** `l1d_pl2_store_resp` (no early complete). |
| T4 store miss allocate | §5.4, P3, I4/I5 | No array write at miss; push carries post-merge content (allocated line includes the store). |
| T5 push + same-cycle store | §5.5, P4, I9 | Staged hit; merged bytes present at commit; staged forwarding visible to a same-cycle load/probe. |
| T6 NC/IO pass-through | §5.6, P5, I6 | `want_refill==False`; no array write; no push; subsequent probe misses. |
| T7 cbo INVAL/CLEAN/FLUSH | §5.7, §3.6 dual triggers, I8 | Drive **both triggers** (store-channel `cbo_type` and `cache_ctrl_cmd`). INVAL/FLUSH: line invalid + `evict_notify` (+ `ack{tag}` on the cmd trigger / `lsq_dcache_store_resp` on the store trigger); CLEAN: no-op (ack/resp only), no notify, no array change; ZERO: ordinary store data (P3). |
| T8 PLRU eviction | §5.8, P7, I8 | Victim dropped clean; exactly one `evict_notify`; zero memory traffic. |
| T9 backpressure | §3.8 | FIFO full → PL2 resp `rdy()` deassert; accept `rdy()` deassert; no request lost (I10 credit check). |
| T10 geometry check | I2, §7.1 | Constructor raises when `NumSets × CacheBlkSize > 4096`; `L2_HIT_LAT < L1_HIT_LAT` raises. |
| T11 probe two-phase | §5.x probe, P6 | Phase A/B pairing; staged-refill forwarding; NC probe always `hit=False` (CG-1); probe key mismatch asserted. |
| T12 fault pass-through | I7 | PL2 fault appears verbatim on `LoadDCacheResp.fault`/`StoreDCacheResp.fault`; hit path always 0. |
| T13 invariant probes | I1–I10 | Runtime assertions of the "Check" clauses in §0.2 (store-forwarding counter, array write-site census, notify==departures counter). |

## 10. Open Questions and Out of Scope (with re-entry triggers)

| Item | Status | Re-entry trigger |
|------|--------|------------------|
| **CacheCtrl implementation** (centralized cbo fan-out icache/dcache/pl2/lsq + release coordination) | **Implemented** ([CacheCtrl_Block_Spec.md](CacheCtrl_Block_Spec.md), `o3/cache_ctrl_cl.py`): cmd fan-out + aggregated ack + `evict_notify`→`release` forwarding. Release edge is **TB-sink until LSQv2** (v1 has no correct release consumer); L1D defines `cache_ctrl_cmd`/`cache_ctrl_ack`/`evict_notify` and the local reactions only (decision 7). | LSQv2 cutover rewires `release` → LoadQueueRAR. |
| **Store-channel `cbo_type` ↔ `cache_ctrl_cmd` orchestration** | Resolved (2026-10-31 ruling): the two are **dual triggers of ONE L1D-local reaction table** (§3.6) — INVAL/FLUSH invalidate + `evict_notify`, CLEAN is a no-op (never dirty), ZERO is ordinary store data (P3) — and L1D still forwards the access to PL2, which applies its own reaction table (P8) from the same triggers. CacheCtrl remains the orchestrator (icache/LSQ fan-out; the store-channel trigger stays at the caches — CacheCtrl spec §10). | — (must stay reconciled against PL2 P8). |
| **TB wiring** (`O3CoreBareMetalTbCL`) | Out of scope; the TB keeps its D$ responder stub. **Visibility sub-item discharged:** the `peek_line` read-through (§1.16) is implemented (same in PL2 §1.12), with the L1D-before-PL2 freshness order (§0). The `release` edge is TB-sink until LSQv2 (§10 row 1). | TB rewire milestone (LSQv2 §3.7 (ii): O3↔PL2 wiring, signatures unchanged per E3). |
| **gem5 bridge** | Out of scope. | gem5 cosim integration scheduled. |
| **Sbuffer (store buffer)** | Not built; P1's uniform completion (PL2 merge) is the contract. | Store-buffering reintroduction — would amend P1 and the store completion path. |
| **Early-complete-on-L1-hit store response** | Documented future optimization, **not built** (P1). Interface unchanged if built. | Store completion latency measured as a bottleneck. |
| **Vector / VLEN data width + non-empty `bank_map` routing** | This round the data fields are scalar `DataWidth = 64` and `bank_map` is always empty (scalar contiguous — the tested case, §1.4/§1.5). `bank_map` is consumed at L1D for array routing only and does NOT ride the PL2 channel (PL2 sees contiguous scalar accesses). The **vector bank-conflict-split beat** case (non-empty `bank_map`; bytes at unrelated line offsets) requires per-beat-byte routing across the banked arrays and is the documented follow-up; the LSQv2 E5 reshape (VLEN-wide beats) is a future consequence (LSQv2 §3.4). | Vector memory wiring (ADR 0043 §14 G-2/E5); re-entry when a producer emits non-empty `bank_map` (banked-array routing work). |
| **LSQ v1 tie-offs on the census fields (ADR 0044 §3)** | LSQ v2 is not implemented yet (the v1 trio serves the pipeline; cutover pending), so the v1 producers tie the census extras: `memory_type = 0` (`CACHEABLE` — no PMA exists yet, preserving today's behavior), `bank_map = []` (scalar contiguous), `cflow_hint = idx` (the v1 LQ entry index plays the `lrq_idx` role). L1D is written against the full §3.1 shape and treats these as ordinary data. | LSQ v2 cutover — producers drive real PMA types, vector bank maps, and true `lrq_idx`-keyed `cflow_hint`. |
| **Fetch-side integration (ifetch)** | Out of scope; owned by [ICache_Block_Spec.md](ICache_Block_Spec.md). | — |

## 11. Cross-References and Status

### 11.1 Consistency with Top-Level / Sibling Specs

- **[PL2_Block_Spec.md](PL2_Block_Spec.md)** — §1 port names/dataclasses must match this §1 exactly (shared contract); §0.3 P1–P8 identical; P8's reactions are PL2-owned and cross-referenced only here. **Deviation check at pairing time:** if the two §0.3 texts diverge, both specs are defective.
- **[LSQv2_Block_Spec.md](LSQv2_Block_Spec.md)** — §3.1: the frozen D-Cache port census this spec's §1 rows implement (B5 probe `memory_type` legs, G-41 `cflow_hint`, G-2/E5 `bank_map`/`data`); E1 (§3.2): `evict_notify` is the future producer of the `released` marking on LoadQueueRAR (the wiring replaces the TB release injector, §3.7 (iii)); E3 (§3.4): `memory_type` on the PA access paths (this spec's `memory_type` fields per ADR 0044) and probe-skip struck (CG-1 — probe fires regardless, P5); §3.7: PL2 wiring future consequence matches §10.
- **[ICache_Block_Spec.md](ICache_Block_Spec.md)** — format precedent (§2.1 array/PLRU notation, §3.7 PLRU algorithm cited verbatim by reference); the I$ is VIVT with MSHRs — L1D is VIPT without them (I2/I3), deliberate.
- **params.py** — every timing/width constant in §7 is a named `O3Params` constant (`DCACHE_HIT_CYCLES`, `L1_HIT_LAT`, `L2_HIT_LAT`, `CacheBlkSize`, `DcacheReadPorts`, `DcacheWritePorts`, `ResponseBufferDepth`).

### 11.2 Assumed Decisions (grill-reversible, localized)

1. **Uniform response transit (FIFO, delivery = enqueue + 1).** All three LSQ-bound responses transit `pending_resp_fifo`; miss responses therefore cost +1 over PL2's latency. Alternative rejected: same-cycle relay of PL2 responses with a registered hit path — two timing classes for one port, harder to verify. Reversible without interface change.
2. **PLRU is not updated on VA probe hits** (speculative accesses may be squashed). Alternative rejected: touch on every access. Reversible policy.
3. **`VAProbeResp.data` = the 64-bit word containing `vaddr`** (`vaddr & ~(DataWidth/8 - 1)` offset), because the frozen field is 64-bit (`_u64` in `to_dict`) and carries no size. Alternative (full line) rejected by the frozen width. If the frozen dataclass widens, revisit.
4. **`evict_notify` fires on the commit cycle** (the cycle whose edge dropped the line), not the decision cycle — "notify ⇒ departed" stays exact. Early firing would be conservative but imprecise for RAR `released`.
5. **Cbo cmd latency = 1 (ack on commit cycle), 1 cmd/cycle pipelined.**
6. **Store-channel `cbo_type` and `cache_ctrl_cmd` are dual triggers of ONE local reaction table** (§3.6; the 2026-10-31 ruling — supersedes the earlier "no store-channel local reaction" reading). The store-channel trigger completes via `lsq_dcache_store_resp` (no `cache_ctrl_ack`); `evict_notify` fires identically for both triggers (I8). CacheCtrl remains the future orchestrator (icache/LSQ fan-out). Reversible by routing all reactions behind CacheCtrl (the §10 orchestration trigger).
7. **P3 generalization:** every pushed line carries PL2's post-merge content as of the push call, including stores PL2 accepted earlier — this is the PL2-side half of the store-vs-refill race; P4 is the L1D-side half. The fixed P3 wording covers the store-miss case; this generalization is what makes cross-cycle races (older push vs newer store) unreachable. Must be stated identically in the PL2 spec (§11.1 deviation check).
8. **Accesses are line-contained** (no straddling requests; split loads/stores arrive as `is_frag1` fragments) — asserted at intake. **Size law (R1 ruling 2026-11-01): 1–8 bytes, line-contained (v1 misaligned splits produce non-scalar pieces)** — this supersedes the scalar-era "1/2/4/8" assumption: the v1 2-frag line split yields non-scalar pieces (e.g. `lw@+61` → 3+1), and the byte-granular data paths accept any such piece. Only the scalar-size validation assert was relaxed; the line-containment assert is unchanged.

### 11.3 Cross-Reference Table

| Document | What it supplies to this spec |
|----------|-------------------------------|
| `pymtl3/o3/interfaces/lsq_dcache_ifc.py` | Frozen dataclasses (LSQv2 §3.1 census shape) `LoadToDCacheReq`/`LoadDCacheResp`, `StoreToDCacheReq`/`StoreDCacheResp`, `VAProbeReq`/`VAProbePA`/`VAProbeResp`, `CboType`, `MemoryType` (§1.1–§1.7) |
| [ADR 0044 — Adopt the LSQv2 §3.1 D-Cache Request Census in `lsq_dcache_ifc.py` (with v1 Tie-Offs)](../superpowers/o3_execute/adr/0044-adopt-lsqv2-31-dcache-request-census.md) | The §3.1 census adoption + field semantics: `MemoryType` enum, `cflow_hint := lrq_idx` (G-41) end-to-end, `bank_map` encoding (empty = scalar contiguous), load-req `data` unpopulated (F4-20), and the v1 tie-offs (§0.1, §1.4–§1.6, §10) |
| `pymtl3/o3/interfaces/l1d_pl2_ifc.py` (future impl) | `L1DPL2LoadReq/Resp`, `L1DPL2StoreReq/Resp`, `PL2RefillPush` (§1.8–§1.12; identical in PL2 spec) |
| `pymtl3/o3/interfaces/cache_ctrl_ifc.py` (future impl) | `CacheCtrlCmd`, `CacheCtrlAck`, `EvictNotify` (§1.13–§1.15) |
| [PL2_Block_Spec.md](PL2_Block_Spec.md) (sibling, concurrent) | Shared contract (§0.3 P1–P8, §1 names); PL2-owned miss tracking, merge, P8 cbo reactions |
| [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) | §3.1 frozen D-Cache port census (B5, G-41, G-2/E5), E1 release semantics (§3.2 → LoadQueueRAR `released`), E3 `memory_type`/CG-1 (§3.4), authority order + future consequences (§3.7) |
| [ICache_Block_Spec.md](ICache_Block_Spec.md) | Spec-format precedent; PLRU algorithm (§3.7) |
| `pymtl3/o3/params.py` | `O3Params` constants (§4.2, §7) |
| `pymtl3/o3/o3_core_cl.py` | Frozen `lsq_dcache_*` port names (§1) |
| `.trae/skills/pymtl3-modeling/SKILL.md`, `CL_MODELING_CHECKLIST.md` | 5-layer CL rules encoded in §2.8/§4.1/§8 (R14/R16–R20/R23/R28/R_VAR) |

### 11.4 Delta vs v1

N/A — new block; no v1 L1D spec exists. (The gem5 C++ comparison is the "Deviation from gem5" note in the preamble.)
