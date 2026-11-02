# PL2CacheCL Block — Block Specification (Private Write-Back L2, D-Side)

> **Parent spec:** none (standalone cache-hierarchy component; serves [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md))
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) (written concurrently; the §1 interface contract is shared verbatim), [ICache_Block_Spec.md](ICache_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md)
> **gem5 reference:** `src/mem/cache/cache.cc`, `src/mem/cache/mshr.cc`, `src/mem/cache/write_queue.cc`, `src/mem/cache/base.hh` (write-back cache + coalescing MSHR + write-queue design)
> **Implementation:** `pymtl3/o3/pl2_cache_cl.py` (Next-State Pattern, 5-layer CL)
> **Interfaces:** `pymtl3/o3/interfaces/l1d_pl2_ifc.py` (new, shared with L1DCache), `pymtl3/o3/interfaces/cache_ctrl_ifc.py` (new, future CacheCtrl), `pymtl3/o3/interfaces/lsq_dcache_ifc.py` (upstream request derivation, `CboType`, `MemoryType` per ADR 0044)
> **ADRs:** [ADR 0044 — Adopt the LSQv2 §3.1 D-Cache Request Census in `lsq_dcache_ifc.py` (with v1 Tie-Offs)](../superpowers/o3_execute/adr/0044-adopt-lsqv2-31-dcache-request-census.md), [ADR 0018 — cbo as store](../superpowers/o3_execute/adr/0018-cbo-as-store.md), ADR 0033 §12 Q15 (speculative-wakeup latency contract, `L2_HIT_LAT`), ADR §20 G-44 (IO one-shot ROB-head hold, LSQ-side)

`PL2CacheCL` is the private, write-back L2 cache block for the data side of the O3 core. It sits below the read-only, write-through L1 D-Cache (L1D) and above a generic CL memory port. It owns the tag/data arrays, dirty bits, PLRU replacement, the coalescing miss-status holding registers (MSHRs), the refill-push channel into L1D, and the writeback engine. Every D-side access miss is tracked here; L1D never requests fills. The single most important behavioral contract: **PL2 is the sole owner of D-side miss tracking and dirty state, and the only mechanism that fills L1D is the post-fill / post-merge refill push on `pl2_refill_push`.** Upstream requests are derived from the frozen LSQ↔D-Cache dataclasses (`lsq_dcache_ifc.py`, plus `memory_type`/`cflow_hint` per ADR 0044) via the new L1D↔PL2 contract in `l1d_pl2_ifc.py`; downstream is one split-transaction, id-matched memory port (`pl2_mem_req` / `pl2_mem_resp`).

**Self-contained: every rule needed to implement this block is stated here.** Sub-block inventory: the request classification, MSHR table, refill-push queue, writeback buffer, and uncached transaction slots are specified inside this document (§2); the L1D-side rules (P4, P6, P7 below) are stated here by inclusion from [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §0 and are normative for the push contract; the memory-port stub behavior in block tests is specified in §9; the CacheCtrl command producer, the Sbuffer, and the instruction-fetch serving path are cross-referenced only (§10).

> **Architectural context (restated rulings):**
>
> - **ADR 0044 — Adopt the LSQv2 §3.1 D-Cache Request Census in `lsq_dcache_ifc.py` (with v1 Tie-Offs) (normative; grilled 2026-10-31):** `LoadToDCacheReq` / `StoreToDCacheReq` each carry a defaulted `memory_type: int` field with the `MemoryType` enum (`CACHEABLE=0`, `NC=1`, `IO=2`) — spec-mandated E3. ADR field notes: `cflow_hint := lrq_idx` (per-cflow attribution id; v1 tie-off: `= idx`); load-req `data` unpopulated (F4-20 — a read carries no write data); `bank_map: List[int]` per-beat-byte line offsets, `[]` = scalar contiguous (v1 tie-off: always `[]`; consumed at L1D — it does not ride the L1D↔PL2 channel). At the cache level, `NC` and `IO` receive identical uncached treatment: exactly ONE access-sized memory-port request, no allocate, no merge, no refill push — structurally impossible for an NC/IO line to reach L1D. The IO one-shot ROB-head hold is enforced LSQ-side (LSQv2 §20 G-44), not here.
> - **LSQv2 §20 G-44 — IO one-shot head-hold (normative; AMENDED I11):** an IO/device load holds until it is the ROB head with nothing older outstanding, then issues EXACTLY ONE access and retires. PL2 receives the already-authorized request and must not add replay, retry, or speculative behavior to it: an IO request produces exactly one memory-port transaction and exactly one response, ever. Bus side-effect modeling stays future work (§10).
> - **LSQv2 §3.7(i) — fence future consequence (documented, not built):** once PL2 (or an Sbuffer) buffers writes, Commit's `has_stores_to_wb` gate must additionally see the PL2/Sbuffer empty. This round PL2 performs no write buffering (every store merges before completion — I8), so the gate is untouched; the consequence is recorded in §10.

## 0. Concepts and Invariants (normative)

### 0.1 Concept Table

| Concept | Definition |
|---------|------------|
| Line | A `CacheBlkSize` = 64-byte block. Line data crosses interfaces as a 512-bit Python `int` (`line_data`); byte *i* of the line occupies bits `[8i+7 : 8i]` (little-endian). |
| `line_addr` | `phys_addr & ~(CacheBlkSize-1)` — the 64B-aligned **byte** address of a line (width `AddrWidth`; low `BlockOffsetWidth` bits zero — the form asserted in [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §1.12 and carried by `PL2RefillPush`/`CacheCtrlCmd`). `LineAddrWidth = AddrWidth - BlockOffsetWidth` is the internal line-INDEX width (`line_addr >> BlockOffsetWidth`) used by tag computation only. |
| Access | One upstream load or store request, always contained in a single 64B line (the LSQ splits cross-line accesses into per-line cflows — LSQv2 §1, ADR §15 R4 — so PL2 never splits a request). Sizes are **1–8 bytes, line-contained (v1 misaligned splits produce non-scalar pieces — R1 ruling 2026-11-01)**; this supersedes the scalar-era "1, 2, 4, or 8" assumption (a 2-frag line split such as `lw@+61` yields 3+1-byte pieces). |
| Access class | `LOAD` or `STORE`. A store request with `cbo_type == ZERO` is class `STORE`. Maintenance requests (`cbo_type ∈ {INVAL, CLEAN, FLUSH}`) are their own class and never coalesce (§3.7). |
| Waiter | One upstream access attached to an MSHR entry, awaiting the line fill or store merge. Carries `{idx, is_frag1, cflow_hint, want_refill, memory_type}` plus per-class payload (§2.2). |
| MSHR | Miss-status holding register. PL2 allocates exactly one memory transaction per MSHR entry and tracks all its waiters (§2.2). PL2 owns ALL D-side miss tracking (I2). |
| Refill push | The only fill mechanism for L1D: a `PL2RefillPush{line_addr, line_data}` on `pl2_refill_push` carrying the complete post-fill / post-merge line (I3). |
| Writeback | A full 64B `pl2_mem_req` with `is_write=True`, `size=64`, issued when a dirty victim is evicted (I1) or by `CLEAN`/`FLUSH` (§3.7). |
| `memory_type` | `MemoryType` enum carried on every upstream request (ADR 0044): `CACHEABLE=0`, `NC=1`, `IO=2`. `NC`/`IO` are never cached anywhere (P5). |
| `want_refill` | Upstream flag: the requester wants the post-fill / post-merge line pushed to L1D. Set by L1D exactly on access misses; forced `False` on NC/IO. |
| `cbo_type` | `CboType` enum carried on store requests (`lsq_dcache_ifc.py`): `NONE=0`, `INVAL=1`, `CLEAN=2`, `FLUSH=3`, `ZERO=4`. |
| CacheCtrl op | Control-plane maintenance op (`CacheCtrlCmd.op`): `INVAL=1`, `CLEAN=2`, `FLUSH=3` (same numeric encoding as `CboType`). Store-channel `cbo_type` and `cache_ctrl_cmd` are dual triggers of ONE idempotent local reaction table at PL2 (§3.7). |
| Mem id | Opaque transaction id on the memory port (`MemIdWidth` bits). Ids are allocated from the union of MSHR entries, writeback-buffer entries, and uncached slots; `PL2MemResp.id` must match an outstanding `pl2_mem_req.id` (§1.6/1.7). |
| L2 response pipeline | The fixed-depth registered pipeline that implements the `L2_HIT_LAT` hit-resolve contract (I7): every cacheable access response is emitted no earlier than accept + `L2_HIT_LAT`, and a hit exactly at accept + `L2_HIT_LAT` (§4.2). |
| L1D-side push rules | The L1D-owned rules of the shared contract (P4, P6, P7): same-cycle refill-before-classify ordering at L1D, VAProbe invisibility, clean notify-only L1D eviction. Stated here by inclusion from [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §0. |

### 0.2 Shared Protocol Rules P1–P8 (normative)

**The following text is identical in [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §0 — part of this spec by inclusion.**

- **P1 (write-through invariant):** L1D is never dirty. EVERY store is forwarded from L1D to PL2; a store completes only when PL2 has merged it (PL2 merge = store completion).
- **P2 (fill ownership):** PL2 tracks ALL misses. L1D never requests fills. The push on `pl2_refill_push` is the ONLY fill mechanism for L1D.
- **P3 (store-allocate via push):** on a store miss at L1D, the pushed refill carries the post-merge line, so L1D's "allocate on miss via refill" includes the store.
- **P4 (same-cycle ordering at L1D — L1D-owned):** refill accept before access classification; staged-refill forwarding at L1D. PL2's side of the rule: every push is a complete post-merge line, and a push may refresh an existing L1D line idempotently (a later push supersedes any earlier content for the same `line_addr`).
- **P5 (NC/IO):** NC/IO are never cached anywhere; each produces exactly ONE access-sized memory-port request; `want_refill` is `False`; no MSHR, no merge, no push.
- **P6 (VAProbe invisible):** VAProbe is L1D-internal; PL2 never sees probes.
- **P7 (L1D eviction):** L1D eviction is clean and notify-only (no data movement to PL2).
- **P8 (PL2 cbo reactions):** `INVAL` → drop the line including dirty data (Zicbom-legal discard — see §3.7 for the data-loss legality); `CLEAN` → write back if dirty, keep valid; `FLUSH` → write back if dirty + invalidate. Pending refill pushes targeting an invalidated line are suppressed; any already-pushed stale content is corrected by the L1D-side rule that a later push refreshes (P4 — assumption noted, §11.2).

> **TB peek freshness order (normative; shared text — identical in [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §0):** out-of-band TB reads (icache line fills, ITLB PTE walks) use the `peek_line` observation API (L1D §1.16, PL2 §1.12) and **check L1D BEFORE PL2**: an in-flight write-through window (a store accepted at L1D but not yet accepted at PL2) makes L1D's peek fresher than PL2's; at rest the two peeks agree. The rule is sound because every store originates at L1D and travels down through PL2 (write-through, P1), so for any line both blocks know, L1D's copy is never older than PL2's.

### 0.3 Invariants

- **I1 (write-back ownership)** — Dirty state for D-side lines exists ONLY in PL2. PL2 is a write-back cache: on eviction of a dirty victim, PL2 issues exactly one full-line (64B) writeback to the memory port; a clean victim is dropped with no memory traffic. *Check:* state census finds no dirty bit outside `state_dirty`; per eviction, memory-port trace shows exactly one `pl2_mem_req{is_write=True, size=64}` iff the victim was dirty.
- **I2 (miss-tracking ownership; P2)** — PL2 tracks every L1D access miss in an MSHR; L1D issues no fill requests; every L1D line fill arrives as a `PL2RefillPush`. *Check:* every forwarded miss with `want_refill=True` has an MSHR waiter from accept to response; a state census finds no fill-request port on L1D; every `pl2_refill_push` is preceded by a completed fill (load) or merge (store) for the same `line_addr`.
- **I3 (post-merge push; P3)** — `PL2RefillPush.line_data` equals the PL2 line content AFTER the fill merge (all coalesced store waiters merged, in arrival order) at push-enqueue time; pushes never carry pre-merge data. *Check:* field equality between the pushed `line_data` and the PL2 data-array content (post-merge) at enqueue.
- **I4 (NC/IO single-shot; P5)** — an NC/IO access produces exactly ONE access-sized (`size` = request size) memory-port request, no MSHR entry, no array write, no refill push, and exactly one response; `want_refill` is `False` on every NC/IO request. *Check:* per-NC/IO-access counters on `pl2_mem_req` (=1) and pushes (=0); assertion `memory_type != CACHEABLE ⇒ want_refill == False`; state census shows no array/MSHR mutation on the NC/IO path.
- **I5 (coalescing correctness)** — Waiters coalesce into an MSHR only when same line AND same access class (`LOAD` with `LOAD`, `STORE` with `STORE`); NC/IO never coalesce. At most one outstanding memory transaction (request not yet responded) per `line_addr` across fills and writebacks. *Check:* MSHR-CAM assertion at every coalesce (`same line ∧ same class`); mem-port trace assertion (≤1 unanswered request per `line_addr`).
- **I6 (writeback-before-refill per line)** — For any `line_addr`, a writeback request is accepted by the memory port before any later refill request for that line; and dirty victim data is captured into the writeback buffer BEFORE the fill overwrites the data-array way. *Check:* mem-port trace ordering assertion per `line_addr`; assertion that a fill's data-array write is ordered after the victim's writeback-buffer capture.
- **I7 (`L2_HIT_LAT` contract)** — Every cacheable access response is emitted no earlier than accept + `L2_HIT_LAT` cycles; a hit response is emitted at exactly accept + `L2_HIT_LAT`. Invariant `L2_HIT_LAT ≥ L1_HIT_LAT` holds (enforced at construct time; params.py). *Check:* cycle-count assertion from request accept to resp issue; construct-time parameter check.
- **I8 (no write buffering this round; fence note)** — Every store merges into the PL2 line before its `l1d_pl2_store_resp` is issued (P1); PL2 holds no store buffer, so "all stores left the LSQ" remains sufficient for a fence this round. Once PL2 (or an Sbuffer) gains write buffering, Commit's `has_stores_to_wb` must additionally see PL2/Sbuffer empty (LSQv2 §3.7(i) future consequence — documented, not built). *Check:* state census finds no store-buffer structure; every store resp is preceded by its merge commit.

## 1. Interfaces and Signals

Notation:

- `AddrWidth = 64`, `DataWidth = 64`, `CacheBlkSize = 64`, `LineWidth = 512` (bits)
- `NumSets = PL2Size / (Assoc × CacheBlkSize)`; `IndexWidth = log2(NumSets)`; `BlockOffsetWidth = log2(CacheBlkSize)`; `TagWidth = AddrWidth - IndexWidth - BlockOffsetWidth`; `LineAddrWidth = AddrWidth - BlockOffsetWidth`
- `LSQIdxWidth = max(log2(LQSize), log2(SQSize))` (5 at defaults)
- `MSHRIdWidth = log2(NumMSHRs)` (4 at defaults); `MemIdWidth = log2(NumMSHRs + NumWBEntries + NumNCSlots)` (5 at defaults)
- `LineWidthBits = CacheBlkSize × 8` (512); `FaultCodeWidth = 8`; `SizeWidth = 4` (values 1..8 — any line-contained size, R1 ruling 2026-11-01)

All combinational signals are resolved within one CL cycle (`@update_once` or direct wire). Registered signals are latched at the cycle boundary (`@update_ff`). All fields crossing interfaces are Python `int`/`bool` dataclass fields; widths above are the hardware-equivalent ranges.

The L1D↔PL2 dataclasses (1.1–1.5) live in `pymtl3/o3/interfaces/l1d_pl2_ifc.py` and are the shared contract with [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §1 — the names and fields below are normative for both blocks.

> **`cflow_hint` on the L1D↔PL2 channel (shared text — identical in [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §1):** `L1DPL2LoadReq{phys_addr, size, idx, is_frag1, memory_type, want_refill}` GAINS `cflow_hint: int = 0`; `L1DPL2LoadResp{idx, is_frag1, data, fault}` GAINS `cflow_hint: int = 0`. Semantics: `cflow_hint := lrq_idx` per-cflow attribution id (LSQv2 ADR §20 G-41); PL2 stores it in each MSHR waiter record (like idx/is_frag1 — coalesced waiters each keep their own) and echoes it on the response; the L1D stamps it on `LoadDCacheResp(idx, is_frag1, data, fault, cflow_hint)`, so the L1D keeps no per-request tracking. `bank_map` does NOT ride this channel — it is consumed at L1D (vector bank-conflict-split beats are a documented L1D follow-up; PL2 sees contiguous scalar accesses).

### 1.1 L1D → PL2: `l1d_pl2_load_req` (CalleeIfcCL, buffered — 1-cycle accept)

Load requests forwarded by L1D (access misses; NC/IO loads per P5). One call per accepted load; up to `DcacheReadPorts` calls per cycle. The request is buffered into the per-cycle accept state (Layer 1); `rdy()` is deasserted when no accept slot is free (backpressure; L1D holds the request).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `phys_addr` | AddrWidth | Physical address; always within one 64B line. |
| `size` | 4 (1..8) | Access size in bytes — any line-contained size (R1 ruling 2026-11-01; non-scalar split pieces included). |
| `idx` | LSQIdxWidth | LQ entry index; echoed on the response for matching (no seqnum). |
| `is_frag1` | 1 | True for the second fragment of a split load; echoed on the response. |
| `memory_type` | 2 | `MemoryType` (`CACHEABLE=0`, `NC=1`, `IO=2`) per ADR 0044. |
| `want_refill` | 1 | Requester wants the post-fill line pushed to L1D. Set on cacheable access misses; MUST be `False` when `memory_type != CACHEABLE` (I4). |
| `cflow_hint` | LSQIdxWidth | Per-cflow attribution id, `cflow_hint := lrq_idx` (LSQv2 ADR §20 G-41); stored per MSHR waiter (§2.2) and echoed on the response (§1.2). v1 tie-off at LSQ producers: `= idx`. |

> **Latency rationale:** buffered intake (Layer 1) — the classification (hit/miss, MSHR CAM, NC) is combinational within the accept cycle (§4.2 S0); the response is contractually `L2_HIT_LAT` cycles away (I7), so nothing must close across the L1D→PL2 boundary combinationally.

### 1.2 PL2 → L1D: `l1d_pl2_load_resp` (CallerIfcCL, registered — from `@update_once` Layers 2–4)

Load-data response. Called from `@update_once` only — never from `@update_ff`. Matching is by `(idx, is_frag1)`; responses may arrive out of request order (MSHR fills complete out of order).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `idx` | LSQIdxWidth | LQ entry index (matches request). |
| `is_frag1` | 1 | Fragment marker (matches request). |
| `data` | DataWidth | The `size` bytes at byte offset `phys_addr mod 64` of the line, little-endian, zero-extended to 64 bits. 0 when `fault != 0`. |
| `fault` | FaultCodeWidth | 0 = no fault; 1 = memory access fault (from `PL2MemResp.error`, §3.9); non-zero faults carry `data = 0`. |
| `cflow_hint` | LSQIdxWidth | Echo of the request's `cflow_hint` (per-cflow attribution id, G-41). The L1D stamps it on `LoadDCacheResp(idx, is_frag1, data, fault, cflow_hint)` — the L1D keeps no per-request tracking. |

> **Latency rationale:** registered output — the response is the exit of the `L2_HIT_LAT` response pipeline (§4.2) or the fill-completion path (miss); no consumer observes it combinationally in the accept cycle.

### 1.3 L1D → PL2: `l1d_pl2_store_req` (CalleeIfcCL, buffered — 1-cycle accept)

EVERY store is forwarded (P1), plus store-channel cbo maintenance requests (ADR 0018). Up to `DcacheWritePorts` (default 1) calls per cycle. Buffered into the per-cycle accept state (Layer 1).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `phys_addr` | AddrWidth | Physical address; within one 64B line. |
| `size` | 4 (1..8) | Store size in bytes — any line-contained size (R1 ruling 2026-11-01); the `ZERO` block form uses `size == CacheBlkSize` (§3.5). |
| `data` | DataWidth | Store data; the low `size` bytes are merged at `phys_addr mod 64`. Consumed only when `cbo_type ∈ {NONE, ZERO}` (§3.7). |
| `cbo_type` | 3 | `CboType` (0=NONE regular store, 1=INVAL, 2=CLEAN, 3=FLUSH, 4=ZERO). `ZERO` behaves as a regular store carrying write data; `INVAL/CLEAN/FLUSH` are maintenance ops that do NOT consume the `data` payload. |
| `idx` | LSQIdxWidth | SQ entry index; echoed on the response. |
| `is_frag1` | 1 | Second fragment of a split store; echoed on the response. |
| `memory_type` | 2 | `MemoryType` (ADR 0044). MUST be `CACHEABLE` when `cbo_type != NONE` (maintenance on NC/IO is a no-op — §3.7). |
| `want_refill` | 1 | Set when L1D missed and wants the post-merge line pushed (P3). `False` on store hits at L1D; MUST be `False` for NC/IO (I4). |

> **Latency rationale:** same as 1.1 — buffered intake; store completion is contractually at accept + `L2_HIT_LAT` on hit and gated on push issuance when `want_refill` (§3.4).

### 1.4 PL2 → L1D: `l1d_pl2_store_resp` (CallerIfcCL, registered — from `@update_once` Layers 2–4)

Store-completion response. Matching by `(idx, is_frag1)`. Issued only after the merge commit AND (when `want_refill`) after the refill push has been issued on `pl2_refill_push` (I8 / P1).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `idx` | LSQIdxWidth | SQ entry index (matches request). |
| `is_frag1` | 1 | Fragment marker. |
| `fault` | FaultCodeWidth | 0 = OK; 1 = memory access fault (store to NC/IO with `PL2MemResp.error`, or fill error on an allocate-and-merge store, §3.9). Reserved per `StoreDCacheResp` (ADR 0023). |

> **Latency rationale:** registered output; the gate on push issuance (not just push enqueue) exists so the requester may observe completion only once L1D has been offered the post-merge line — the ordering that makes P3 safe.

### 1.5 PL2 → L1D: `pl2_refill_push` (CallerIfcCL, registered — backpressured by L1D `rdy()`)

The ONLY fill mechanism (P2). Carries the complete post-fill / post-merge line. Called from `@update_once` Layers 2–4. Backpressure: when L1D's `rdy()` is deasserted, the push stays in the refill-push queue and the producing MSHR/flow stalls (§5.8). The queue upserts by `line_addr` (§2.3).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `line_addr` | AddrWidth | 64B-aligned byte address (`phys_addr & ~(CacheBlkSize-1)`; low bits zero). |
| `line_data` | LineWidthBits (512) | The full line, post-fill / post-merge (I3). Byte *i* = bits `[8i+7:8i]`. |

> **Latency rationale:** registered output with an explicit `rdy()` backpressure contract — a push is not "done" until L1D accepts it, and store completion waits for that acceptance (1.4); unbounded same-cycle handshaking is forbidden.

### 1.6 PL2 → Memory: `pl2_mem_req` (CallerIfcCL, registered — from `@update_once`)

The single downstream memory port. Split-transaction, id-matched (1.7). Line fills and writebacks are `size=64`; NC/IO are access-sized. Called from `@update_once` Layers 2–4 only. One request per cycle (arbitration §3.10).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `paddr` | AddrWidth | Line address for fills/writebacks (`line_addr`); the exact access address for NC/IO. |
| `size` | 4 | 64 for line fills and writebacks; the request's access size for NC/IO. |
| `is_write` | 1 | False = line fill or NC/IO read; True = writeback or NC/IO write. |
| `data` | LineWidthBits (512) | Write payload: the full line for writebacks; the access's `size` data bytes (low bytes) for NC/IO writes. 0 when `is_write=False`. |
| `id` | MemIdWidth | Transaction id, unique among outstanding requests. A response with an unmatched id is a hard error. |
| `memory_type` | 2 | `MemoryType` of the originating access (`CACHEABLE` for fills/writebacks; `NC`/`IO` for uncached). Carried now for future bus side-effect modeling (§10). |

> **Latency rationale:** registered output — the memory (stub / TB sparse memory / gem5 bridge) is an external-latency agent; PL2 must not combinationally couple to it.

### 1.7 Memory → PL2: `pl2_mem_resp` (CalleeIfcCL, buffered — 1-cycle accept)

Response to `pl2_mem_req`, matched by `id`. Arrives out of order with respect to other ids. Buffered (Layer 1); `rdy()` deasserted when the response slot is busy.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `id` | MemIdWidth | Matches a prior `pl2_mem_req.id`. Unmatched id = hard error (assertion). |
| `data` | LineWidthBits (512) | Fills: the 64B line. NC/IO reads: the access's `size` bytes in the low bytes. 0 on error or for writes. |
| `error` | 1 | Uncorrectable memory error → fault propagation (§3.9). |

> **Latency rationale:** buffered intake — the memory's latency is unbounded from PL2's view; all reaction (fill, merge, push) is staged from `@update_once`/`@update_ff`, never combinational into the caller.

### 1.8 CacheCtrl → PL2: `cache_ctrl_cmd` (CalleeIfcCL, buffered — 1-cycle accept)

Control-plane cache-maintenance entry point (dataclass `CacheCtrlCmd` in `pymtl3/o3/interfaces/cache_ctrl_ifc.py`, future file). One command per cycle; buffered (Layer 1). The CacheCtrl block itself is future work (§10); block tests may drive this port directly. This channel and the store-channel `cbo_type` field are dual triggers of ONE idempotent local reaction table at PL2 (§3.7); the L1D applies its own local reactions to the same triggers before forwarding. CacheCtrl remains the future orchestrator (icache/LSQ fan-out).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `op` | 2 | 1=INVAL, 2=CLEAN, 3=FLUSH (same encoding as `CboType`). `NONE`/`ZERO` are invalid on this port (assertion). |
| `line_addr` | AddrWidth | Target line, 64B-aligned byte address (§0.1). |
| `tag` | 16 | Opaque echo tag; returned verbatim on `cache_ctrl_ack`. |

> **Latency rationale:** buffered intake — completion is explicitly acknowledged (1.9), so no same-cycle response path exists.

### 1.9 PL2 → CacheCtrl: `cache_ctrl_ack` (CallerIfcCL, registered — from `@update_once`)

Completion acknowledgment for `cache_ctrl_cmd` (dataclass `CacheCtrlAck{tag:int}`). Issued when the operation's local effects are complete AND any required writeback has been ACCEPTED on `pl2_mem_req` (buffered in the writeback buffer — the ack does not wait for the memory's response).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `tag` | 16 | Echo of `CacheCtrlCmd.tag`. |

> **Latency rationale:** registered output with an explicit ack protocol; the command issuer needs a defined completion point without coupling to the memory's response latency.

### 1.10 Reserved — Instruction-Fetch Ports (NOT implemented this round)

PL2 is designed unified I+D capable (a future instruction-side L2 client may share the arrays and the memory port). This round is **D-side only**. The following port names are RESERVED and MUST NOT appear in the implementation until the instruction-side block spec instantiates them:

| Reserved port | Intended transport | Status |
|--------|-------|-------------|
| `ifetch_pl2_req` | CalleeIfcCL (fetch → PL2) | Reserved; dataclass and handshake to be defined by the instruction-side (icache round) block spec. |
| `ifetch_pl2_resp` | CallerIfcCL (PL2 → fetch) | Reserved; ditto. |

No fetch buffers, fetch queues, or fetch machinery are built now. The reserved section exists so the §1 completeness sweep accounts for every planned boundary wire without implying implementation.

### 1.11 Completeness sweep

Every wire/method on the block boundary appears exactly once above: 1.1–1.5 (L1D side), 1.6–1.7 (memory port), 1.8–1.9 (CacheCtrl), 1.10 (reserved, unused in this configuration), 1.12 (observation method — not a port). There are no other external wires: VAProbe is L1D-internal (P6), the LSQ never talks to PL2 directly (requests are derived from `lsq_dcache_ifc.py` dataclasses via L1D), and there is no snoop port in this round (§10).

### 1.12 TB peek (observation API): `peek_line(s, line_addr) -> Optional[int]`

A CL **method call, NOT a port** — the TB's read-through visibility hook (§10 "TB wiring" visibility sub-item). Returns the full 512-bit line (Python `int`, byte *i* at bits `[8i+7:8i]`) if the block currently knows that line's content, else `None`. Read-only: no PLRU touch, no state change. The TB checks L1D BEFORE PL2 (§0 freshness note); at rest the two peeks agree.

| Returned content | When |
|--------|-------|
| Valid array line, **including pending/unmerged store merges** | A valid way's tag matches `line_addr`; overlaid with the staged intake merges (§3.5), store requests buffered in the intake slots, and STORE-class MSHR waiter bytes — the freshest content the block will commit, i.e. what the line will be at rest. |
| Staged fill install | A fill install staged this tick (§3.3) supersedes the arrays — the freshest version the block will commit (its content already includes the merged STORE-class waiters, I3). |
| `None` | The block does not know the line (no valid way, no staged install). A fill that has not arrived is not predicted. |

> **Latency rationale:** combinational method read of committed + staged state — the TB observes the between-tick state exactly; it is not a port precisely so it cannot perturb the schedule (and cannot close the L1D↔PL2 scheduling loop).

## 2. Internal Data Structures

| Variable | Type | Description |
|----------|------|-------------|
| `state_valid[NumSets][Assoc]` | SRAM (1b/way) | Line validity. Written at fill install and cbo invalidation; read by lookup (§3.1, §3.7). |
| `state_tag[NumSets][Assoc]` | SRAM | Tag array; `TagWidth` bits/way. Written at fill install; read by lookup. |
| `state_data[NumSets][Assoc]` | SRAM | Data array; `LineWidthBits` (512b)/way. Written at fill install and store merge (byte-enabled); read by lookup extraction and writeback capture. |
| `state_dirty[NumSets][Assoc]` | SRAM (1b/way) | Dirty bits — the ONLY dirty state in the D-side (I1). Set at store merge; cleared at writeback capture (CLEAN/FLUSH/eviction). |
| `state_plru[NumSets]` | SRAM (`Assoc-1` bits/set) | Tree PLRU state; updated on every array access (hit, fill install). |
| `state_mshr[NumMSHRs]` | FF array (CAM on `line_addr`) | MSHR table (§2.2). CAM key: `line_addr`. |
| `state_wb_buf[NumWBEntries]` | FF array | Writeback buffer (§2.4). |
| `state_nc_slot[NumNCSlots]` | FF array | Uncached (NC/IO) transaction slots (§2.5). |
| `state_push_q[RefillPushQueueDepth]` | FF array (upsert CAM on `line_addr`) | Refill-push queue (§2.3). |
| `state_resp_pipe[0..L2_HIT_LAT-1]` | FF shift pipeline | The L2 response pipeline tokens (§4.2); up to `DcacheReadPorts + DcacheWritePorts` tokens per stage. |
| `state_mem_id_alloc` | FF | Round-robin id-allocation cursor over the id pool. |
| `pending_load_req[]` | wire (Layer-1 buffer) | Accepted `L1DPL2LoadReq` slots, ≤ `DcacheReadPorts` per cycle. Cleared by the consuming `@update_once`. |
| `pending_store_req[]` | wire (Layer-1 buffer) | Accepted `L1DPL2StoreReq` slots, ≤ `DcacheWritePorts` per cycle. Cleared by the consuming `@update_once`. |
| `pending_mem_resp` | wire (Layer-1 buffer) | One buffered `PL2MemResp` (§1.7). |
| `pending_ctrl_cmd` | wire (Layer-1 buffer) | One buffered `CacheCtrlCmd` (§1.8). |
| `next_mshr_*`, `next_wb_*`, `next_push_*`, `next_nc_*` | wire | Layer-2–4 next-state staging for the corresponding tables; consumed and cleared by `@update_ff`. |

### 2.1 Cache Array Geometry

`NumSets = PL2Size / (Assoc × CacheBlkSize)` = 1024 at defaults (512 KiB, 8-way, 64B). Index/tag extraction:

```
line_addr = phys_addr & ~(CacheBlkSize-1)
index     = line_addr[BlockOffsetWidth +: IndexWidth]     # 10 bits
tag       = line_addr[BlockOffsetWidth + IndexWidth +: TagWidth]  # 48 bits
byte_off  = phys_addr[0 +: BlockOffsetWidth]              # 6 bits
```

Lookup: match `state_valid[i][w] && state_tag[i][w] == tag` over `w ∈ 0..Assoc-1` (parallel compare). Replacement: tree PLRU (`Assoc-1` bits per set; walk as in [ICache_Block_Spec.md](ICache_Block_Spec.md) §3.7). Fill installs replace the PLRU victim; store merges and hits update PLRU.

> **Port budget:** the arrays must sustain `DcacheReadPorts` load lookups + `DcacheWritePorts` store lookups/merges per cycle, plus 1 fill install and 1 writeback capture/merge access per cycle (these are serialized through the single fill path and single writeback path — §3.10 — so they add at most one read and one write port each). Banking note: with `DcacheReadPorts=3`, `DcacheWritePorts=1`, a 2-bank-by-set-lsb split suffices; block tests model the arrays as flat Python state (port conflicts asserted, not timed).

### 2.2 MSHR Entry Format (`state_mshr[NumMSHRs]`, `NumMSHRs = 16` default)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry active. |
| `state` | 3 | Per-MSHR FSM state (§6.1): `ALLOCATED`, `MEM_ISSUED`, `FILL_DONE`, `PUSH_PENDING`. |
| `line_addr` | AddrWidth | Missing line, 64B-aligned byte address (CAM key; §0.1). |
| `index` | IndexWidth | Set index (for fill install / victim selection). |
| `tag` | TagWidth | Line tag (for fill install). |
| `access_class` | 1 | 0=LOAD, 1=STORE. Coalescing key component (I5). |
| `mem_id` | MemIdWidth | Id of the issued memory request (set at `MEM_ISSUED`). |
| `wb_pending` | 1 | Victim is dirty: writeback must be captured/issued before fill install (I6). Cleared when the writeback-buffer entry is captured. |
| `fill_data` | LineWidthBits | Line data from `pl2_mem_resp` (valid at `FILL_DONE`). |
| `fault` | FaultCodeWidth | Propagated memory error (§3.9). |
| `push_needed` | 1 | At least one waiter has `want_refill` (deduplicated to one push per line — §2.3). |
| `push_done` | 1 | The refill push has been ACCEPTED by L1D. |
| `waiters_valid` / `waiters[MaxWaiters]` | 1 / array | Waiter list; `MaxWaiters = 8` default. |
| `waiter{i}.idx` | LSQIdxWidth | Upstream entry index (response matching). |
| `waiter{i}.is_frag1` | 1 | Fragment marker. |
| `waiter{i}.cflow_hint` | LSQIdxWidth | Per-cflow attribution id (G-41); each coalesced waiter keeps its own; echoed on this waiter's load response (§1.2). |
| `waiter{i}.want_refill` | 1 | Contributes to `push_needed`. |
| `waiter{i}.memory_type` | 2 | Must be `CACHEABLE` (NC/IO never reach an MSHR — I4). |
| `waiter{i}.is_load` | 1 | Response channel selector (load resp vs store resp). |
| `waiter{i}.phys_addr` | AddrWidth | Byte offset for load extraction / store merge placement. |
| `waiter{i}.size` | 4 | Access size. |
| `waiter{i}.data` | DataWidth | STORE class only: merge payload (`NONE`/`ZERO`); ignored for LOAD. |
| `waiter{i}.cbo_type` | 3 | STORE class only; `NONE`/`ZERO` (maintenance never coalesces — §3.7). |
| `waiter{i}.resp_issued` | 1 | Response already emitted for this waiter. |
| `num_waiters` | `log2(MaxWaiters+1)` | Occupancy. |

> **SRAM sizing:** `NumMSHRs` = 16 (power of two, `MSHRIdWidth` = 4). Waiters are FF arrays (not SRAM): bounded `MaxWaiters` = 8 with a parallel match/insert (small-N parallel scan is intended — CL checklist exception documented in the implementation header).
>
> **State mutation discipline:** all `state_*` variables are mutated **only** in `@update_ff` (Layer 5). CalleeIfcCL methods buffer into `pending_*` (Layer 1); `@update_once` (Layers 2–4) computes next state into `next_*` and may call CallerIfcCL outputs; no interface calls are permitted inside `@update_ff`.

### 2.3 Refill-Push Queue (`state_push_q`, depth `RefillPushQueueDepth = 8` default)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry active. |
| `line_addr` | AddrWidth | Target line, 64B-aligned byte address (upsert key; §0.1). |
| `line_data` | LineWidthBits | Post-merge line content (I3). |
| `suppress` | 1 | Set when a cbo invalidation targeted this `line_addr` while queued (P8) — the entry is dropped instead of sent. |

**Upsert semantics (normative):** enqueue of `(line_addr, line_data)` for a `line_addr` already queued REPLACES the queued `line_data` and does not grow occupancy — the queue is content-addressed by `line_addr`, one pending push per line (a later push refreshes — P4). Sends are one per cycle, FIFO by enqueue order among distinct `line_addr`s.

### 2.4 Writeback Buffer (`state_wb_buf[NumWBEntries] = 8` default)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry active. |
| `line_addr` | AddrWidth | Victim line, 64B-aligned byte address (§0.1). |
| `line_data` | LineWidthBits | Captured dirty line (captured BEFORE the fill overwrites the way — I6). |
| `mem_id` | MemIdWidth | Allocated at request issue. |
| `issued` | 1 | `pl2_mem_req` accepted. |
| `source` | 1 | 0 = eviction, 1 = cbo CLEAN/FLUSH. |
| `ack_tag` / `ack_needed` | 16 / 1 | cbo-sourced: the `CacheCtrlAck` tag to emit once `issued` (1.9). |

### 2.5 Uncached Transaction Slots (`state_nc_slot[NumNCSlots] = 4` default)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Slot active. |
| `mem_id` | MemIdWidth | Id of the issued request. |
| `idx` / `is_frag1` | LSQIdxWidth / 1 | Response matching. |
| `cflow_hint` | LSQIdxWidth | Per-cflow attribution id; echoed on NC/IO load responses (§1.2) — same echo rule as MSHR waiters. |
| `is_load` | 1 | Response channel selector. |
| `phys_addr` / `size` | AddrWidth / 4 | Byte offset/size for read-data extraction. |
| `issued` | 1 | Request accepted on the memory port. |

No MSHR, no array state, no push (I4).

### 2.6 Per-Cycle Accept State

`pending_load_req[]` holds up to `DcacheReadSlots = DcacheReadPorts` accepted load requests per cycle; `pending_store_req[]` holds up to `DcacheWriteSlots = DcacheWritePorts` (1) accepted store requests. `rdy()` on 1.1/1.3 checks the corresponding Layer-1 buffer availability (CL checklist R20 — a full buffer must not silently overwrite). Accept order within a channel is program order (LSQ drains stores in order; load execute is per-port). PL2 does not order ACROSS the load and store channels; cross-channel program ordering is enforced LSQ-side (RAW checks/replay) and by merge-order commit (§4.4).

## 3. Functionalities

### 3.1 Load Request Processing (`l1d_pl2_load_req`)

**Trigger:** accepted request in `pending_load_req[]`, processed the same cycle by `@update_once` (Layer 2), classification combinational in S0 (§4.2).

1. Decode `line_addr`, `index`, `tag`, `byte_off` (§2.1).
2. If `memory_type != CACHEABLE`: assert `want_refill == False` (I4); allocate an uncached slot (§2.5); if none free, do not accept (backpressure via `rdy()`); join the NC/IO single-shot path (§3.8). DONE.
3. Assert `memory_type == CACHEABLE` hereafter. Tag lookup with same-cycle fill bypass (§4.4): a fill install committed this cycle is visible to this lookup.
4. **Hit** (`state_valid && state_tag == tag`): capture the extracted `size` bytes (`data = line[byte_off +: size]`, little-endian, zero-extended) into a response-pipeline token (§4.2); update PLRU; emit `l1d_pl2_load_resp` at accept + `L2_HIT_LAT` (I7). If `want_refill` (L1D missed but PL2 hit), additionally enqueue a refresh push of the current line content (dedup by upsert, §2.3) — the push is not gated on the response. DONE.
5. **Miss:** MSHR allocation and coalescing (§3.2). On success, the response is emitted when the fill completes (§3.3/3.4). On MSHR unavailability (full or waiter overflow), deassert `l1d_pl2_load_req.rdy()` and retry (backpressure; L1D holds the request).

> **Caller:** L1D (per [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §3), on access miss or NC/IO load.

### 3.2 MSHR Allocation and Coalescing

**Trigger:** cacheable miss in §3.1/§3.4.

```text
# Combinational (@update_once, Layer 2), per pending request:
match = CAM(state_mshr, line_addr=req.line_addr)
if match found AND match.access_class == req_class AND match.num_waiters < MaxWaiters:
    coalesce: append waiter (idx, is_frag1, cflow_hint, want_refill, memory_type,
              phys_addr, size, data, cbo_type)   # I5: same class only
    if req.want_refill: match.push_needed = 1
else if free MSHR AND (no other-class MSHR on this line OR it may retire first):
    allocate: valid, line_addr, index, tag, access_class= req_class,
              wb_pending = victim.will_be_dirty, state= ALLOCATED,
              waiters[0] = req, num_waiters=1, push_needed = req.want_refill
else:
    deassert rdy() on the intake port; retry next cycle
```

- **Same-class coalescing only (I5):** a `LOAD` waiter never joins a `STORE`-class MSHR and vice versa. A second MSHR for a line already tracked by the OTHER class MAY be allocated; its memory request is issued only after the first entry for that line has completed (fill consumed / writeback issued) — this preserves "one outstanding memory transaction per line" (I5) and the writeback-before-refill order (I6).
- **NC/IO never coalesce (I4):** they never reach this path.
- **Coalesced store waiters merge in arrival (program) order** at fill time (§3.3); overlapping byte lanes resolve later-wins, which is correct because stores drain in program order (LSQv2 R1).
- **Same-line, same-class, waiter overflow** (`num_waiters == MaxWaiters`): backpressure — the intake `rdy()` is deasserted; the request retries.

### 3.3 Memory Fetch, Fill, and Victim Install

**Trigger:** MSHR in `ALLOCATED` with no same-line predecessor outstanding (I5) and writeback-buffer capacity available when `wb_pending`.

1. **Issue** `pl2_mem_req{paddr=line_addr, size=64, is_write=False, data=0, id=alloc_id(), memory_type=CACHEABLE}` (arbitration §3.10). Transition `ALLOCATED → MEM_ISSUED` with `mem_id` recorded.
2. **Fill arrival** (`pl2_mem_resp.id == mem_id`): if `error`, set `fault` (§3.9) and skip install. Else latch `fill_data = resp.data` (`FILL_DONE`).
3. **Victim selection:** PLRU victim way of `index`. If the victim is valid and dirty (`wb_pending`), capture `{line_addr=victim.line_addr, line_data=state_data[victim]}` into the writeback buffer BEFORE the install (I6); clear `state_dirty` at capture. If the writeback buffer is full, hold the MSHR in `FILL_DONE` (stall; the writeback drains via §3.10).
4. **Install:** `state_tag[index][victim] = tag`, `state_data[index][victim] = fill_data` MERGED with all store-class waiters in arrival order (byte-enabled writes of each `waiter.data[0 +: size]` at `byte_off`), `state_valid = 1`, `state_dirty = 1` iff any store waiter merged, `state_dirty = 0` otherwise; update PLRU.
5. **Push enqueue:** if `push_needed`, upsert `(line_addr, post-merge line)` into `state_push_q` (§2.3, I3).
6. **Response relay** (§3.4); then the entry frees when all `resp_issued` are set and `push_done` (when `push_needed`).

### 3.4 Response Relay and Store Completion

- **Load waiters:** each load waiter's `l1d_pl2_load_resp{idx, is_frag1, cflow_hint, data=extract(fill_data, phys_addr, size), fault}` is emitted through the response pipeline exit (§4.2), not earlier than accept + `L2_HIT_LAT` (I7). Up to `DcacheReadPorts` load responses per cycle; the rest wait (per-waiter `resp_issued` marks the resume point). The load response is NOT gated on push acceptance (the response carries the data directly).
- **Store waiters:** each store waiter's `l1d_pl2_store_resp{idx, is_frag1, fault}` is emitted only after (a) the merge commit (step 4 of §3.3, or §3.5 hit path) AND (b) when `waiter.want_refill`, the refill push has been ACCEPTED on `pl2_refill_push` (`push_done`) — the P3 store-completion rule. Never earlier than accept + `L2_HIT_LAT` (I7).
- **want_refill=False store (L1D hit) — refresh-push suppression policy (decided):** NO push is issued. Justification: `want_refill=False` asserts L1D already holds the line and has applied the store locally under P1/P4's staged-forwarding rule; a push would be pure redundant traffic on a backpressured channel. The shared contract's "a later push refreshes" rule (P4) covers any case where L1D's copy is stale or absent (e.g. L1D evicted the line between forwarding and now); if L1D drops a line it raises `want_refill` on the next access miss. This policy is encoded in §5.4.

### 3.5 Store Request Processing (`l1d_pl2_store_req`)

**Trigger:** accepted request in `pending_store_req[]`, processed same cycle.

1. Decode; if `cbo_type ∈ {INVAL, CLEAN, FLUSH}`: run the maintenance reaction (the §3.7 idempotent local reaction table — dual-trigger rule); the `data` payload is NOT consumed; completion = `l1d_pl2_store_resp` when the reaction completes (including writeback ACCEPTED for CLEAN/FLUSH). DONE.
2. If `cbo_type ∈ {NONE, ZERO}` and `memory_type != CACHEABLE`: assert `want_refill == False` (I4); NC/IO single-shot path (§3.8) with `is_write=True`. DONE. (`ZERO` on NC/IO is an access-sized zero-data write — the payload is the store data.)
3. Cacheable store (`NONE`/`ZERO`). **ZERO block semantics (amended 2026-11-01):** a `ZERO` request at `size == CacheBlkSize` zeroes the CacheBlkSize block CONTAINING `phys_addr` (base = `phys_addr & ~(CacheBlkSize-1)`; the payload is ignored) — every merge below operates on (block base, full block size, zero data). A `ZERO` at scalar size is an ordinary byte merge of its payload. Tag lookup with fill bypass (§4.4):
   - **Hit:** merge `data[0 +: size]` at `byte_off` into `state_data` (byte-enabled; commit at N+1, §4.4), set `state_dirty = 1`, update PLRU. Completion: emit `l1d_pl2_store_resp` at accept + `L2_HIT_LAT` (I7); when `want_refill`, ALSO enqueue a post-merge refresh push (upsert, §2.3) and gate the response on its acceptance (§3.4). **No push when `want_refill=False`** (§3.4 policy).
   - **Miss (allocate-and-merge, P3):** MSHR allocation as STORE class (§3.2; existing same-class MSHR coalesces as a merge waiter). On fill: fetch the line from memory via the MSHR, merge the store (and any coalesced stores in arrival order), install, and — when `want_refill` — push the post-merge line (I3). Completion after merge + push issued (§3.4). **ZERO full-line overwrite (R3 ruling 2026-11-01):** a `size == CacheBlkSize` `ZERO` miss allocates/updates the line as **zeros (dirty) with NO memory fetch** — a full-line write needs no fetch-then-merge: the STORE-class MSHR skips the memory transaction entirely and goes straight to the install path with zero fill data, so the arrival-order waiter merge yields zeros + any later coalesced stores' bytes. Coalescing into an already-fetching MSHR stays on the normal path (the merge-at-install is equivalent). **Merges win over fill data at install (same ruling):** a fill arriving for a line the arrays already hold must not clobber the fresher content — the fill is the memory snapshot taken at issue time, older than every merge already applied — so the install refreshes the existing way (content = fresh view, §5.1 rule).

> **Caller:** L1D, forwarding EVERY store (P1) and store-channel cbo requests (ADR 0018). Store ordering across cycles is the store channel's single-slot accept order (DcacheWritePorts = 1); overlapping same-line stores merge in program order.

### 3.6 Refill-Push Management

1. **Enqueue:** upsert by `line_addr` (§2.3); content is the post-fill / post-merge line (I3).
2. **Send:** one push per cycle from `@update_once` when L1D's `pl2_refill_push.rdy()` is asserted. The consuming flow (store completion, MSHR retirement) marks `push_done` on ACCEPT.
3. **Backpressure:** when `rdy()` is deasserted, the queue holds; when the queue is full, new pushes stall their producers (MSHR stays in `PUSH_PENDING`; store completion stalls) — never dropped, except:
   *Implementation note (plan-set 2026-11-02 R2).* This clause is normative and is now what the model does: an
   upsert is emitted only when the push queue has a free entry or the line is already queued; otherwise the
   producer keeps its `PUSH_PENDING` state and retries on the next cycle. The earlier model dropped the upsert
   silently on a full queue (the producer then never left `PUSH_PENDING` and its MSHR leaked), which violated
   this clause; `o3-block-tests/PL2/test_pl2_push_full.py` pins the corrected behaviour (queue full ⇒ no drop,
   every line pushed exactly once after the queue drains).
4. **Suppression on invalidation (P8):** when a cbo `INVAL`/`FLUSH` (either dual trigger — §3.7) invalidates `line_addr` L, every queued push with `line_addr == L` sets `suppress` and is dropped instead of sent. An already-sent stale push is corrected by the L1D-side rule that a later push refreshes (P4) — assumption recorded (§11.2). A fill that completes AFTER the cbo command re-installs the line and may push normally (the command discards the pre-command copy; §11.2 assumed decision).

### 3.7 cbo Commands — Reactions (store-channel `cbo_type` and `cache_ctrl_cmd`)

Both entry points drive one reaction engine over `line_addr`. **Dual trigger (normative):** the `cbo_type` field riding `L1DPL2StoreReq` (store channel, §1.3) and the CacheCtrl `cache_ctrl_cmd` channel (§1.8) are TWO triggers of ONE idempotent local reaction table at PL2 — the table below. The L1D applies its own local reactions to the same triggers before forwarding (L1D-owned, [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md)); PL2 runs the PL2-local half of the reaction. Idempotence: re-triggering an already-applied op is a no-op (INVAL on an absent/invalid line, CLEAN on a clean line, FLUSH after FLUSH). CacheCtrl remains the future orchestrator (icache/LSQ fan-out, §10) — the store-channel path is correct without it. A maintenance request does not consume the store `data` payload, never allocates an MSHR, never coalesces, and never pushes.

| Op | Reaction (P8) | Completion |
|----|---------------|------------|
| `INVAL` (1) | Drop the line INCLUDING dirty data (no writeback). **Data-loss legality (normative):** this is Zicbom-legal — `cbo.inval` is defined to discard the copy without writeback; software that needs the data must execute `cbo.clean` first. PL2 must not "helpfully" write back. Queued refill pushes for the line are suppressed (§3.6). | Ack / `store_resp` when the local drop is committed. |
| `CLEAN` (2) | If valid AND dirty: capture the line into the writeback buffer (write-back), clear `state_dirty`, KEEP `state_valid`. If not dirty or absent: no memory traffic. | Ack / `store_resp` when the writeback is ACCEPTED on `pl2_mem_req` (or immediately if none needed). |
| `FLUSH` (3) | If valid AND dirty: writeback (as CLEAN). Then invalidate (`state_valid = 0`). Queued refill pushes for the line are suppressed. | As CLEAN + invalidate committed. |
| `ZERO` (4) | NOT a maintenance op at PL2: a store op with **block semantics** (§3.5) — at `size == CacheBlkSize` it zeroes the CacheBlkSize block CONTAINING `phys_addr` (base = `phys_addr & ~(CacheBlkSize-1)`, payload ignored), **allocating/updating the line as zeros (dirty) with NO memory fetch (R3 ruling 2026-11-01 — a full-line write needs no fetch-then-merge)**; at scalar size it is a regular store carrying write data. | As a store. |
| `NONE` (0) | Regular store (§3.5). | As a store. |

- Command on an absent line (no MSHR, no queue entry): INVAL/CLEAN/FLUSH complete immediately (nothing to drop/write/flush).
- Interplay with an in-flight MSHR for the same line: the command acts on the current array copy; an in-flight fill may complete and re-install the line afterwards (the post-command copy is fresh and consistent through normal MSHR/push machinery). Assumed decision (§11.2).
- `cache_ctrl_cmd` invalid `op` (0 or 4): assertion failure (block-test hard error).

### 3.8 NC/IO Single-Shot Path

**Trigger:** request with `memory_type ∈ {NC, IO}` (either channel).

1. Assert `want_refill == False` (I4).
2. Allocate an uncached slot (§2.5); backpressure if none free.
3. Issue exactly ONE `pl2_mem_req{paddr=phys_addr, size=size, is_write=(store), data=(store data in low bytes, else 0), id=alloc_id(), memory_type=req.memory_type}` — access-sized, no line fetch, no merge, no MSHR, no array write, no push (I4/P5).
4. On `pl2_mem_resp`: for reads, extract the `size` bytes (little-endian, zero-extended) into `l1d_pl2_load_resp.data` (the response echoes the slot's `cflow_hint`, §1.2); for writes, emit `l1d_pl2_store_resp`. `error=1` → `fault=1` (§3.9). Free the slot.
5. Exactly one response per request; no retry, no replay, no second memory transaction — matching LSQv2 §20 G-44's one-shot discipline for IO (enforced LSQ-side; PL2 must not violate it). Bus side-effect modeling (idempotence checks, device semantics) is future work (§10).

### 3.9 Error / Fault Propagation

- `PL2MemResp.error = 1` on a **fill** (store-allocated or load-allocated MSHR): `fault = 1` (memory access fault) is attached to every waiter response (`data = 0`); no array install; the MSHR frees. Load and store responses both carry `fault` (matching `LoadDCacheResp.fault` / `StoreDCacheResp.fault`, `FaultCodeWidth`).
- `PL2MemResp.error = 1` on an **NC/IO** transaction: `fault = 1` on the single response.
- `PL2MemResp.error = 1` on a **writeback**: there is no architectural consumer for a store that already completed; the implementation raises a debug assertion flag (`state_wb_err_sticky`) and continues. Assumed decision (§11.2).
- `fault` encoding: `0` = none, `1` = memory access fault. Any future fault codes append in `FaultCodeWidth` (8) without contract change.

### 3.10 Memory-Port Arbitration

One `pl2_mem_req` per cycle, one `pl2_mem_resp` intake per cycle. Three request classes: **WB** (writeback buffer), **FILL** (MSHR line fetches), **NCIO** (uncached slots). Policy (**writeback-credit priority with fairness**):

1. **WB class gets priority whenever the writeback buffer occupancy ≥ `WB_PRIO_THRESHOLD = NumWBEntries / 2`** (credit-based): continuous dirty evictions can never fill the buffer and deadlock fills (I6 liveness).
2. Otherwise **round-robin among the three classes**, with the guarantee that a backlogged class issues at least one request per 3-cycle window (fairness; no class starves).
3. Per-line serialization (I5/I6): a FILL for line L is not issued while any WB for L is unanswered; a WB for L is not issued after a FILL for L was issued — writeback-before-refill per line.
4. Responses (1.7) retire the matching entry (`MEM_ISSUED` MSHR, `issued` WB entry, `issued` NC slot) regardless of class; out-of-order across ids is legal.

### 3.11 5-Layer CL Decomposition (sketches)

```text
# Layer 1 — CalleeIfcCL methods (l1d_pl2_load_req / l1d_pl2_store_req / pl2_mem_resp / cache_ctrl_cmd)
#   Buffer ONLY into pending_* (R19); rdy() checks pending_* availability (R20).
#   e.g. l1d_pl2_load_req.recv: assert want_refill==False when memory_type!=CACHEABLE (I4)
#        -> pending_load_req.append(req); no state_* mutation.

# Layer 2-4 — @update_once (combinational; reads committed state_*)
#   up_once_intake:  for each pending_*_req: decode; CAM state_mshr (same-cycle fill bypass);
#                    classify hit/miss/NC; write next_mshr_* / next_nc_* decisions;
#                    enqueue next_push_* (upsert).
#   up_once_memport: arbitrate WB/FILL/NCIO (§3.10); call pl2_mem_req (Layer 4);
#                    mark next_* issued.
#   up_once_fill:    consume pending_mem_resp: latch fill_data into next_mshr_*;
#                    writeback-capture + install into next_array_* (byte-merge store waiters
#                    in arrival order); enqueue next_push_*.
#   up_once_push:    if pl2_refill_push.rdy() and state_push_q head not suppressed:
#                    call pl2_refill_push(line_addr, line_data); set next push_done on producers.
#   up_once_resp:    drive response-pipeline exits + fill-time waiter responses into
#                    l1d_pl2_load_resp / l1d_pl2_store_resp (≤ DcacheReadPorts load resps/cycle);
#                    emit cache_ctrl_ack when writeback ACCEPTED.
#   Each multi-cycle walk resumes from per-waiter resp_issued / per-entry issued flags.

# Layer 5 — @update_ff (only site that mutates state_*)
#   Commit next_mshr_* / next_wb_* / next_nc_* / next_push_* / next_array_* / state_resp_pipe.
#   Consume and clear the Layer-2–4 next_* staging; never clear pending_* owned by Layer 4;
#   NO interface calls inside @update_ff.
```

Constraints: `M(callee) < U(up_once_intake)`, `U(up_once_intake) < U(up_once_fill) < U(up_once_resp)`, `U(up_once_push)` consumes `next_push_*` from intake/fill (`U(intake) < U(push)`, `U(fill) < U(push)`), `U(up_once_resp)` after `U(up_once_push)` so push acceptance is visible to the store-completion gate in the same cycle. All are same-cycle data dependencies only; cross-cycle handoff is `@update_ff`'s register boundary.

## 4. Timing

### 4.1 CL Layer Mapping

| Concern | Layer / site |
|---------|--------------|
| Routing / decode / tag lookup / MSHR CAM / extraction / arbitration decision | Combinational (`@update_once`, Layers 2–4) |
| Interface request intake (1.1, 1.3, 1.7, 1.8) | Layer 1 — CalleeIfcCL method, buffered |
| State commit (arrays, MSHR, WB/NC tables, push queue, response pipeline) | Layer 5 — `@update_ff`; runs **before** `@update_once` within a sim_tick |
| CallerIfcCL calls to peers (1.2, 1.4, 1.5, 1.6, 1.9) | Layer 2–4 only |

### 4.2 `L2_HIT_LAT` Response-Pipeline Decomposition

`L2_HIT_LAT = 10` (params.py; the parameterized depth of the response pipeline). Let N be the cycle the request is accepted.

| Stage | Cycle | Function |
|-------|-------|----------|
| S0 | N | Intake decode, tag lookup, MSHR CAM, NC classification (combinational, §3.1/3.5). Hit data / response fields captured into a pipeline token. Store hit-merge commits at N+1 (array write via `@update_ff`). |
| S1 … S(L2_HIT_LAT-1) | N+1 … N+L2_HIT_LAT-1 | Registered token stages (`state_resp_pipe`). Tokens are inert; the depth exists for timing (early-ack arithmetic, ADR 0033 §12 Q15). |
| S(L2_HIT_LAT) | N+L2_HIT_LAT | Exit: `l1d_pl2_load_resp` / `l1d_pl2_store_resp` emitted (hit path). |

- **Hit:** response at exactly N + `L2_HIT_LAT` (I7).
- **Miss:** the response token enters the pipeline at fill/merge completion and exits one cycle later, and in NO case earlier than N + `L2_HIT_LAT` (I7); normative issue cycle = `max(fill_or_merge_complete + 1, N + L2_HIT_LAT)`. Since the memory round trip normally exceeds `L2_HIT_LAT`, the max is usually the fill term.
- **Store with `want_refill`:** the exit additionally waits for push ACCEPT (§3.4) — the response cycle is `max(that, push_accepted)`.
- **Invariant:** `L2_HIT_LAT ≥ L1_HIT_LAT` (construct-time check; params.py). This keeps the speculative-wakeup early-ack at `issue + L2_HIT_LAT - ISS_LAT` conservative relative to the L1 path.

### 4.3 Memory-Port Round-Trip Accounting

The memory (stub / TB sparse memory / gem5 bridge) supplies its own latency; PL2 accounts only its own stages: request issue is at most 1 cycle after eligibility (arbitration, §3.10); fill consumption is at most 1 cycle after `pl2_mem_resp` accept; install + merge + push enqueue complete in the fill cycle (commit at the next edge). End-to-end miss latency ≈ `1 (intake) + arb + mem_round_trip + 1 (fill commit) + push/resp`, with the I7 floor. The block-test memory stub is zero-latency-FIFO or scripted-latency (§9); no PL2 contract depends on the memory's latency value.

### 4.4 Per-Cycle Phase Ordering (within one `sim_tick`)

1. `@update_ff` (Layer 5) commits last cycle's `next_*` → `state_*` (including fill installs and store merges).
2. CalleeIfcCL methods may fire (Layer 1) — buffered into `pending_*` (`M(callee) < U(intake)`).
3. `@update_once` (Layers 2–4) in constraint order: intake/classify → fill/response → push → resp emission. Reads see only committed `state_*` (step 1) plus same-cycle `next_*` written earlier in step 3.
4. **Same-cycle hazard rules:** (a) fill-install bypass — a fill committed in step 1 is visible to step-3 lookups; a fill decided in step 3 becomes visible to lookups next cycle (the MSHR CAM absorbs the gap: a same-line request coalesces rather than re-missing); (b) store merge commit at N+1 means a load accepted at N does NOT see the merge — cross-channel program ordering is LSQ-owned (RAW checks), and per-line byte-lane merges commute except overlapping lanes, resolved by program-order merge (§3.2/3.3); (c) push acceptance (step 3, `up_once_push`) is visible to the store-completion gate (later in step 3) in the same cycle.
5. **Multi-writer arbitration on `state_data`:** fill install vs store merge vs writeback capture are serialized by construction — fills/merges for a line never overlap (I5), and a writeback capture for a line precedes any fill install of that line (I6). Priority when both a fill install and a same-cycle hit-merge target different ways of the same set: fill install commits first (the merge re-looks-up next cycle if its way was replaced; the MSHR/waiter path guarantees the merge is not lost — a merge to a replaced way is re-routed through allocate-and-merge).

### 4.5 Throughput Bounds

| Path | Bound |
|------|-------|
| Upstream accept (1.1) | `DcacheReadPorts` (3) load requests / cycle (bounded by `pending_load_req[]`). |
| Upstream accept (1.3) | `DcacheWritePorts` (1) store request / cycle. |
| Response emission (1.2/1.4) | `DcacheReadPorts` load resps + 1 store resp / cycle (response-pipeline width). |
| Refill push (1.5) | 1 push / cycle (single port; upsert keeps occupancy ≤ 1 per distinct pending line). |
| Memory port (1.6/1.7) | 1 request + 1 response / cycle. |
| cbo intake (1.8) | 1 command / cycle; store-channel maintenance consumes store-accept slots. |

Miss-level throughput is bounded by `NumMSHRs` (16) outstanding lines; sustained miss accept continues while any MSHR is free and any same-class coalesce slot is open.

### 4.6 Critical Paths

1. **S0 classification:** decode + 8-way tag compare + MSHR CAM (16×`AddrWidth` line-key compare) + upsert-key compare — closes because all compares are parallel and only drive token/`next_*` writes; if it slips, split S0 into S0a (lookup) + S0b (CAM) and add one pipeline stage (adjusting `L2_HIT_LAT` floor accordingly — contract keeps accept-to-resp = `L2_HIT_LAT`).
2. **Fill-cycle data merge:** up to `MaxWaiters` byte-enabled merges over 512b + writeback capture mux — closes as a bounded parallel merge tree (8 × 8-byte-lane masks); the commit happens at `@update_ff`, off the response path.
3. **Arbitration + mem-issue mux:** 3-class priority with the credit term — trivial logic ahead of a registered output.

## 5. Major Data Flows

### 5.1 Load Miss → Fill → Push → Response

1. Cycle N: L1D misses, forwards `l1d_pl2_load_req{…, want_refill=True}` (P2); PL2 classifies miss, allocates MSHR (LOAD class), `wb_pending=0` (§3.2).
2. Cycle N+1 (or arbitration slot): `pl2_mem_req{size=64, is_write=0, id}` issued (`MEM_ISSUED`, §3.3).
3. Cycle N+1+mem_lat: `pl2_mem_resp{id, data, error=0}`; `FILL_DONE`; victim selected; install (clean or dirty victim → writeback capture first, I6); push upsert enqueued (§3.3).
4. Next cycle: push ACCEPT on `pl2_refill_push` (L1D rdy) — L1D receives the line (P2). Response exits the pipeline at `max(fill+1, N+L2_HIT_LAT)` (I7): `l1d_pl2_load_resp{idx, cflow_hint, data}`.
5. MSHR frees once all `resp_issued` and `push_done` set.

> **Merges win at response/send time (R3 ruling 2026-11-01, normative):** every waiter response and every refill-push payload is computed from the **freshest merge state at response/send time** — committed/pending store merges (including `ZERO`) always win over in-flight fill data. Pending merges = STORE-class MSHR waiters (committed + same-tick staged coalesces), same-tick staged intake hit-merges, and store requests still in the intake slots; the committed array / staged install is the base when the block knows the line, and `fill_data`/queued content otherwise (overlaid with the pending merges). This closes the fill-vs-merge race: a coalesced load that fills from stale memory must answer post-merge bytes (§5.2), and a queued push reflects merges accepted after its enqueue. The same fresh-view content law is the install base (§3.5).

### 5.2 Coalesced Misses

1. Load A misses line L (MSHR m, LOAD class). Load B to L arrives while `m` pending: same-class coalesce — appended as waiter (I5), `push_needed` unchanged or set.
2. Fill of L: both waiters' data extracted (`fill_data`); both responses relayed (≤3/cycle, resume via `resp_issued`); ONE push enqueued (`want_refill` dedup — §2.3).
3. A store to L arriving while `m` (LOAD class) is pending does NOT coalesce: it allocates a STORE-class MSHR (or waits for `m` to retire — I5 one-transaction-per-line), then allocate-and-merge.

### 5.3 Store Miss → Fetch → Merge → Push → Complete

1. Cycle N: L1D misses on the store, forwards `l1d_pl2_store_req{…, want_refill=True}` (P1/P3); PL2 misses; allocates STORE-class MSHR.
2. Fill fetches the line (§3.3); store waiter merged into `fill_data` (arrival order); line installed with `dirty=1`; post-merge line upserted into the push queue (I3).
3. Push ACCEPTED on `pl2_refill_push` — L1D allocates the line INCLUDING the store (P3).
4. `l1d_pl2_store_resp` issued after merge + push accept, at `max(fill+1, N+L2_HIT_LAT)` (§3.4); store completes at L1D/LSQ.

### 5.4 Store Hit-Merge with `want_refill=False` (refresh-push suppression)

1. Cycle N: L1D holds the line, forwards the store with `want_refill=False`; PL2 hits.
2. Cycle N+1: merge commits (`dirty=1`).
3. Response at N + `L2_HIT_LAT`; **NO push issued** (policy, §3.4): L1D already holds and forwarded from its up-to-date copy; pushes only refresh when requested. If L1D later drops the line, its next miss raises `want_refill=True` and the post-merge line is pushed then (P4 refresh rule covers stale-copy correction).

### 5.5 Dirty Eviction Writeback

1. Fill of line X selects victim V (valid, dirty): V captured into the writeback buffer (data preserved), `state_dirty[V]` cleared, X installed (I6/I1).
2. Arbitration issues `pl2_mem_req{paddr=V.line_addr, size=64, is_write=1, data=V.line_data, id}` when the WB class wins (credit priority if buffer ≥ half full, §3.10).
3. `pl2_mem_resp{id, error=0}` retires the WB entry. A clean victim produces no memory traffic (I1).

### 5.6 `cbo.flush` (store channel) with Writeback

1. LSQ drains the cbo as a store cflow (ADR 0018): `l1d_pl2_store_req{cbo_type=FLUSH, …, data=unused}`.
2. PL2 finds the line valid+dirty: writeback captured (buffered), `dirty=0`, then `valid=0`; queued pushes for the line suppressed (P8).
3. `l1d_pl2_store_resp` issued when the writeback is ACCEPTED on `pl2_mem_req` (§3.7). Same flow for the `cache_ctrl_cmd` entry point with `cache_ctrl_ack{tag}` in place of the store resp.

> **Dual trigger:** this flow is the store-channel trigger of the ONE idempotent local reaction table (§3.7). The L1D applies its own local reactions to the same triggers before forwarding; a `cache_ctrl_cmd` trigger runs the identical table (idempotent), and CacheCtrl remains the future orchestrator (icache/LSQ fan-out).

### 5.7 NC Load One-Shot

1. `l1d_pl2_load_req{memory_type=NC, want_refill=False}`; uncached slot allocated.
2. Exactly one `pl2_mem_req{paddr=phys_addr, size=size, is_write=0, memory_type=NC}` (I4).
3. `pl2_mem_resp` → data extracted → one `l1d_pl2_load_resp`; slot freed. No MSHR, no array write, no push. (IO identical, with the G-44 one-shot discipline enforced LSQ-side.)

### 5.8 Refill-Push Backpressure Stall

1. L1D deasserts `pl2_refill_push.rdy()` (its intake busy).
2. The push queue holds its entries (upsert absorbs repeats); producers stall: MSHRs with `push_needed` rest in `PUSH_PENDING`; store completions gated on push acceptance stall at the pipeline exit (§3.4).
3. When `rdy()` returns, one push per cycle drains the queue; stalled flows resume. No response is lost; the I7 floor still holds (responses wait at the exit).

## 6. Control FSM — States, Transitions, and Actions

### 6.1 Per-MSHR FSM

#### State Definitions

| State | Meaning |
|-------|---------|
| `FREE` | Entry available (`valid=0`). |
| `ALLOCATED` | Entry created; memory fetch not yet issued (waiting for same-line predecessor, arbitration slot, or writeback-buffer capture). Invariant: `mem_id` unset. |
| `MEM_ISSUED` | Line-fill request accepted on `pl2_mem_req`; waiting for `pl2_mem_resp`. Invariant: exactly one unanswered mem transaction on this `line_addr` (I5). |
| `FILL_DONE` | Fill data latched; waiting for writeback-buffer capture of a dirty victim (`wb_pending=1`) and/or install. |
| `PUSH_PENDING` | Line installed; waiter responses relayed (or relaying); waiting only for refill-push acceptance (`push_needed && !push_done`) and stragglers' `resp_issued`. |

#### Complete Transition Table

| Current state | Event / condition | Next state | Actions |
|---------------|-------------------|------------|---------|
| `FREE` | Cacheable miss, allocation legal (§3.2) | `ALLOCATED` | Fill entry fields; `waiters[0]=req`; `push_needed=req.want_refill`; `wb_pending=victim.dirty`. |
| `ALLOCATED` | No same-line predecessor; WB capture possible; arb slot granted | `MEM_ISSUED` | Issue `pl2_mem_req` (§3.10); record `mem_id`. |
| `ALLOCATED` | Same-class coalesce request | `ALLOCATED` | Append waiter; `push_needed |= want_refill`. |
| `MEM_ISSUED` | `pl2_mem_resp` (`error=0`) | `FILL_DONE` | Latch `fill_data`. |
| `MEM_ISSUED` | `pl2_mem_resp` (`error=1`) | `PUSH_PENDING` | Set `fault`; skip install; relay faulted responses (no push — `push_needed` cleared). |
| `MEM_ISSUED` | Same-class coalesce request | `MEM_ISSUED` | Append waiter. |
| `FILL_DONE` | Victim dirty (`wb_pending=1`) and WB buffer has space | `FILL_DONE` → install | Capture writeback (I6); clear `wb_pending`; install + merge waiters; upsert push. |
| `FILL_DONE` | Victim clean / install complete | `PUSH_PENDING` | Relay waiter responses (≥ accept+L2_HIT_LAT floor, §4.2); set `resp_issued`. |
| `PUSH_PENDING` | Push ACCEPTED (or `push_needed=0`) and all `resp_issued` | `FREE` | Set `push_done`; clear `valid`. |
| any | Same-class coalesce with `num_waiters == MaxWaiters` | (unchanged) | Backpressure intake `rdy()` (§3.2). |

#### Transition Priority (Same-Cycle Arbitration)

1. Fill response processing (retire/advance) — highest; frees ids and unlocks same-line successors.
2. Writeback capture for a pending dirty victim (unblocks install).
3. New allocation for a cacheable miss (intake).
4. Coalesce into an existing entry (intake; only if no allocation consumed the request).
5. Push send / response relay — lowest; progress events that never drop state.

Loser behavior: deferred to the next cycle via `pending_*`/`next_*` staging or backpressure; nothing is dropped except suppressed pushes (P8).

### 6.2 Writeback Buffer and Uncached Slot FSMs

**Writeback entry:** `FREE → QUEUED (captured) → ISSUED (pl2_mem_req accepted; mem_id set) → FREE (pl2_mem_resp)`; cbo-sourced entries emit `cache_ctrl_ack` at `ISSUED`. A writeback error sets `state_wb_err_sticky` (§3.9) and still frees.

**Uncached slot:** `FREE → ISSUED (single pl2_mem_req accepted) → FREE (single response relayed)`. No other states — the one-shot contract (I4) forbids retry.

### 6.3 Reset and Initialization

| State | Reset value |
|-------|-------------|
| `state_valid[*][*]` | 0 (all lines invalid) |
| `state_tag[*][*]`, `state_data[*][*]` | 0 (unspecified while invalid) |
| `state_dirty[*][*]` | 0 |
| `state_plru[*]` | 0 |
| `state_mshr[*].valid`, `waiters_valid` | 0 |
| `state_wb_buf[*].valid`, `state_nc_slot[*].valid`, `state_push_q[*].valid` | 0 |
| `state_resp_pipe[*]` | 0 (all tokens invalid) |
| `state_mem_id_alloc` | 0 |
| `state_wb_err_sticky` | 0 |
| `pending_*` buffers | empty |

First cycle after reset: all `rdy()` inputs asserted (buffers empty); no outputs fire; the first request classifies against an all-invalid array (miss).

## 7. Design Parameters

| Parameter | Default / Typical | Description |
|-----------|-------------------|-------------|
| `PL2Size` | 512 KiB | Total capacity. |
| `Assoc` | 8 | Ways. |
| `CacheBlkSize` | 64 (bytes) | Line size (params.py; fixed memory-system property, ADR 0052). |
| `NumSets` | `PL2Size / (Assoc × CacheBlkSize)` = 1024 | Derived; must be a power of two. |
| `NumMSHRs` | 16 | MSHR entries (power of two → `MSHRIdWidth = 4`). |
| `MaxWaiters` | 8 | Coalesced waiters per MSHR. |
| `NumWBEntries` | 8 | Writeback buffer depth. `WB_PRIO_THRESHOLD = NumWBEntries / 2` (§3.10). |
| `NumNCSlots` | 4 | Outstanding NC/IO transactions. |
| `RefillPushQueueDepth` | 8 | Pending refill pushes (upsert by `line_addr`). |
| `L2_HIT_LAT` | 10 | PL2 hit-resolve latency (response-pipeline depth); params.py. |
| `L1_HIT_LAT` | 1 | L1D-owned; appears only in the `L2_HIT_LAT ≥ L1_HIT_LAT` invariant. |
| `DcacheReadPorts` / `DcacheWritePorts` | 3 / 1 | Upstream accept widths (params.py). |
| `MemIdWidth` | `log2(NumMSHRs + NumWBEntries + NumNCSlots)` = 5 | Memory-port id width. |

**Storage size (defaults):** tags 1024×8×48b ≈ 48 Kib; data 1024×8×512b = 512 KiB (the dominant term); dirty/valid 16 Kib; PLRU 1024×7b ≈ 7 Kib; MSHR 16 × (~1.2 Kib waiters) ≈ 2.4 Kib; WB/NC/push ≈ 2.4 Kib. Banking: 2 banks split by set LSB suffices for the port budget (§2.1).

### 7.1 Validation Constraints (machine-checkable)

- `L2_HIT_LAT ≥ L1_HIT_LAT` (construct-time assert; params.py).
- `PL2Size / (Assoc × CacheBlkSize)` is a power of two; `Assoc` is a power of two; `CacheBlkSize = 64`.
- `NumMSHRs`, `NumWBEntries`, `NumNCSlots`, `RefillPushQueueDepth` are powers of two ≥ 2.
- `MaxWaiters ≥ DcacheReadPorts + DcacheWritePorts` (a full-cycle intake must fit in one entry's waiter list before backpressure).
- `MemIdWidth ≥ log2(NumMSHRs + NumWBEntries + NumNCSlots)`.
- `DcacheWritePorts = 1` (store-merge commit order relies on single-slot accept order; widening requires an explicit merge-order arbiter — not specified).
- Upstream request `size ∈ {1,2,4,8}` and never crosses a 64B line (asserted at intake; guaranteed by LSQv2 per-line cflows).

## 8. CL Modeling Conventions

| Concern | Convention |
|---------|------------|
| Decode / tag lookup / MSHR CAM / extraction / arbitration choice | Combinational (`@update_once`) — pure reads of `state_*` + `next_*` writes; returns decisions consumed by Layer-4 callers |
| Request intake (1.1, 1.3, 1.7, 1.8) | `CalleeIfcCL` — buffers into `pending_*` (Layer 1); `rdy()` checks buffer availability (R20) |
| Arrays, MSHR, WB/NC tables, push queue, response pipeline | State (`@update_ff`) — `@update_once` writes `next_*`; `@update_ff` commits and clears |
| Self-generated control to peers (1.2, 1.4, 1.5, 1.6, 1.9) | Combinational (`@update_once`), point-to-point — guard conditions in §3; never from `@update_ff` |
| `@update_ff` ordering | Runs BEFORE `@update_once` in a sim_tick; no interface calls inside `@update_ff`; `@update_ff` never clears `pending_*` owned by Layer 4 |
| Same-line multi-writer on `state_data` | Serialized by construction (I5/I6); §4.4 priority rules |
| Parallel scans (MSHR CAM, push upsert, victim PLRU walk) | Bounded `for i in range(N)` with compile-time N; small-N parallel scan intended (CL checklist exception, documented in the implementation header) |
| Squash / replay | None inside PL2 — the LSQ owns squash (G-44 forbids mid-access replay of IO; cacheable replays arrive as NEW requests; an already-issued memory transaction always completes and its waiter responses may be orphaned-but-consumed by LSQ replay machinery) |

> **Scope statement:** PL2 makes no calls to the LSQ/Commit and receives no probes (P6); all upstream coordination flows through L1D (§1.1–1.5), all downstream through the single memory port (§1.6–1.7), and maintenance through CacheCtrl (§1.8–1.9). PL2 owns no fetch machinery this round (§1.10).

## 9. Verification Hooks (Block Tests)

Block tests for `PL2CacheCL` wire it between a **stub L1D requester** (a test-side driver that speaks the §1.1–1.5 contract verbatim, including `want_refill` discipline and `pl2_refill_push` rdy backpressure) and a **stub memory** (a scriptable responder on §1.6–1.7: zero-latency FIFO or per-id scripted latency, injectable `error`). No TB wiring or gem5 bridge migration is required (§10).

Obligations (each maps to an invariant):

1. **I1:** dirty-eviction walk (stream conflicting addresses) asserts exactly one `is_write, size=64` request per dirty victim and none for clean victims.
2. **I2/I3:** every forwarded miss produces an MSHR waiter; every push carries byte-exact post-merge content (field equality at enqueue).
3. **I4:** per-NC/IO-access counters assert 1 memory request, 0 pushes, 0 array writes, `want_refill==False` assertion at intake; IO and NC behave identically at the cache level.
4. **I5:** coalesce matrix test (load+load same line → one MSHR; load+store same line → two serialized; NC never coalesces); assertion at every coalesce; ≤1 unanswered mem request per `line_addr` trace check.
5. **I6:** eviction of a dirty victim followed by immediate re-request of the victim line asserts mem-port order WB-before-FILL and array-write-after-capture.
6. **I7:** cycle-count assertion accept→resp on hits (= `L2_HIT_LAT`) and on fills (≥ floor); construct-time `L2_HIT_LAT ≥ L1_HIT_LAT` failure test.
7. **P3/P4:** store-miss flow asserts the pushed line includes the store; `want_refill=False` store hit asserts NO push (§5.4).
8. **P8:** INVAL on a dirty line asserts data dropped with no writeback; CLEAN asserts writeback + still-valid; FLUSH asserts writeback + invalid; queued pushes to the line are suppressed; `cache_ctrl_ack.tag` echo.
9. **Backpressure:** held `pl2_refill_push.rdy()` stalls completion without loss (§5.8); MSHR-full and NC-slot-full backpressure via intake `rdy()`.
10. **Fault:** `error=1` on fill/NC asserts `fault=1` propagation on both response channels; writeback error sets `state_wb_err_sticky`.
11. **Arbitration:** WB-credit priority under a dirty-eviction flood (writeback buffer never overflows; fills still issue within the fairness window).

The stub L1D also plays the L1D-side rules (P4/P6/P7) by construction; a joint integration set with the real L1D is owned by [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) verification and the future O3↔PL2 wiring (§10).

## 10. Out of Scope and Open Questions

| Excluded | Reason / owner / re-entry trigger |
|----------|-----------------------------------|
| CacheCtrl block implementation | **Implemented** ([CacheCtrl_Block_Spec.md](CacheCtrl_Block_Spec.md), `o3/cache_ctrl_cl.py`): cmd fan-out + aggregated ack + `evict_notify`→`release` forwarding; the release edge is **TB-sink until LSQv2**. Only the port contract + reactions are in PL2's scope (§1.8/§3.7). | LSQv2 cutover rewires the release edge. |
| Sbuffer (write buffering, line merging, forceWrite) | Future PL2 enhancement. Re-entry: when it lands, (a) I8's "no write buffering" census flips and Commit's `has_stores_to_wb` gate must also see PL2/Sbuffer empty (LSQv2 §3.7(i)); (b) the §5.4 suppression policy must be re-examined against buffered writes. |
| Instruction-fetch serving (unified I+D) | Reserved port names only (§1.10); fetch buffers/machinery belong to the icache-side round. |
| Bus side-effect modeling (device semantics, idempotence) | Future; revisit with O3↔PL2 wiring (LSQv2 §1 out-of-scope row — G-44 discharged the ordering hook; only side effects remain). The `memory_type` field on `pl2_mem_req` is carried now for it (ADR 0044). |
| TB wiring + gem5 bridge migration | Out of scope this round (block-level scope only). **Visibility sub-item discharged:** the `peek_line` read-through (§1.12) is implemented (same in L1D §1.16), with the L1D-before-PL2 freshness order (§0). Re-entry: the O3↔PL2 wiring round (LSQv2 §3.7(ii)) migrates the three TB-served memory interfaces to PL2-served and the gem5 bridge from `pymtl3/gem5_bridge.py` to this block's memory port. |
| Legacy `pymtl3/pl2_cache.py` migration | Superseded by this block (§11.3); migrating its importers is out of scope this round. |
| Fence `has_stores_to_wb` PL2-empty gate | Documented future consequence only (I8, §0 ruling block); not built. |
| Snoop/probe port to PL2 | PL2 receives no probes (P6); if a coherent-snoop producer appears, the E1 release port (LSQv2 §3.2) is the integration point — a future decision. |
| Writeback-error reporting path | Sticky debug flag only (§3.9); any architectural reporting needs a consumer that does not exist yet. |
| Prefetching | None; only demand fills. Future PL2 enhancement. |

**v1 tie-offs (upstream; ADR 0044):** LSQ v2 is not yet implemented — the LSQ v1 producers tie `memory_type = 0` (`CACHEABLE`), `bank_map = []` (scalar contiguous), and `cflow_hint = idx` at the request sites. PL2 needs no tie-off itself: it treats the tied values as ordinary inputs and echoes `cflow_hint` as received.

**Open questions:** none blocking — every item above carries its owner and re-entry trigger; no unresolved design point remains inside the block's contract.

## 11. Cross-References and Status

### 11.1 Consistency with Top-Level / Sibling Specs

| Point | Reconciliation |
|-------|----------------|
| §1.1–1.5 dataclasses | Identical contract in [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §1 (`l1d_pl2_ifc.py`, new file). |
| P1–P8 | Identical text in [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §0 (shared protocol rules). |
| ADR 0044 | Adopt the LSQv2 §3.1 D-Cache Request Census per [ADR 0044](../superpowers/o3_execute/adr/0044-adopt-lsqv2-31-dcache-request-census.md): `memory_type` spec-mandated E3 (`CACHEABLE=0`, `NC=1`, `IO=2`); `cflow_hint := lrq_idx` (v1 tie-off: `= idx`); load-req `data` unpopulated (F4-20); `bank_map: List[int]` per-beat-byte line offsets, `[]` = scalar contiguous (v1 tie-off: always `[]`; consumed at L1D). Matches its Consequences 1–4. |
| LSQv2 E3 / §3.7(ii) | The three memory interfaces move TB-served → PL2-served at the O3↔PL2 wiring round (§10); this spec's ports are the target signatures (`pl2_mem_req`/`pl2_mem_resp`). |
| LSQv2 §20 G-44 (I11 amendment) | IO one-shot ROB-head hold is LSQ-side; PL2's §3.8 one-shot path must not add retry/replay — consistent. |
| LSQv2 §3.7(i) | Fence future consequence recorded in I8 and §10 — not built. |
| LSQv2 §1 out-of-scope row | Sbuffer future consequence stated (I8/§10); "no O3↔PL2 wiring in v2" respected (block-level scope only). |
| params.py | `CacheBlkSize`, `L1_HIT_LAT`, `L2_HIT_LAT` (+ `L2_HIT_LAT ≥ L1_HIT_LAT`), `DcacheReadPorts`, `DcacheWritePorts`, `LQSize`/`SQSize` → `LSQIdxWidth` used verbatim. |
| [ICache_Block_Spec.md](ICache_Block_Spec.md) | MSHR/coalescing method follows its §2.3/§3.4–3.6 pattern; the CL line-size/window caveat does not apply here (L1D→PL2 requests are per-line cflows). The I-side mem port remains the ICache's own — PL2 serves the D-side only this round. |

**Deviation from gem5** (CL simplification): gem5's MSHR/WB queues support speculative fills, hardware prefetching and merged writebacks per target; PL2 is demand-only, one push per line, and writebacks are per-line (§10 lists prefetching as future).

### 11.2 Assumed Decisions (grill-reversible, localized)

- **No push when `want_refill=False`** (store-hit refresh suppression, §3.4/§5.4). Alternative rejected: unconditional post-merge push — redundant traffic on a backpressured channel; the P4 refresh rule already covers stale-copy correction.
- **Load responses are not gated on push acceptance; store completions are** (§3.4). Alternative rejected: gating both — unnecessary load latency; the load response carries the data itself.
- **Coalescing is same-access-class only** (I5). Alternative rejected: load+store cross-class coalescing — a fill must merge stores in program order and answer loads pre-merge data only via per-waiter extraction; cross-class merge ordering is subtle and the two-MSHR serialization keeps per-line ordering trivially correct.
- **In-flight fill vs concurrent cbo command:** the command acts on the current copy; a later fill re-installs fresh data (§3.6/§3.7). Alternative rejected: canceling the in-flight fill — adds MSHR abort machinery for a corner the LSQ's cflow ordering already fences.
- **Already-pushed stale content is corrected by "a later push refreshes"** (P4 assumption, §3.6) — requires the L1D-side rule (owned by [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §0).
- **Writeback errors set a sticky debug flag only** (§3.9). Alternative rejected: faulting a retired store retroactively — no consumer exists.
- **`fault` encoding = 0 none / 1 memory access fault** (§3.9); aligns with the frozen `fault` fields' "0 = no fault" contract (ADR 0023 reserves the field).
- **MSHR waiter response order is FIFO within an entry, capped at `DcacheReadPorts` load resps/cycle** (§3.4); stragglers resume via `resp_issued`.

### 11.3 Delta vs Legacy Module (interface disposition)

`pymtl3/pl2_cache.py` (class `PyO3PL2CacheCL`, SimplePipeline-era mux) is **SUPERSEDED** by `pymtl3/o3/pl2_cache_cl.py` (class `PL2CacheCL`) per this spec. It is a different component, not a revision: the legacy module multiplexes ifetch + dmem onto one gem5 bridge port with no arrays, no MSHRs and no push channel. Migration of its three importers (`pymtl3/gem5_bridge.py`, `pymtl3/pyo3_cpu_cl.py`, `pymtl3/o3/o3_core_cl.py`) is **out of scope this round** (§10).

| Legacy interface (pl2_cache.py) | Disposition |
|----------|-------------|
| `ifetch_request` / `ifetch_response` (SimplePipeline mux) | Deleted — replaced by the reserved fetch ports (§1.10, future icache round). |
| `dmem_request` / `dmem_response` (SimplePipeline mux) | Deleted — replaced by `l1d_pl2_*` + `pl2_refill_push` (§1.1–1.5). |
| `mem_request` / `mem_response` (gem5 bridge) | Replaced by `pl2_mem_req` / `pl2_mem_resp` (§1.6–1.7; split-transaction with ids). |

### 11.4 Simplifications (TODO)

- Flat Python arrays in block tests; banking is guidance only (§2.1) — remove when an RTL conversion review picks up the port budget.
- Single memory transaction per line (I5) serializes same-line cross-class traffic — revisit only with evidence it bounds miss throughput (trigger: a workload counter showing same-line cross-class contention stalls).
- `MaxWaiters=8` backpressures rather than spilling — revisit with Sbuffer/merge-buffer integration (§10).
