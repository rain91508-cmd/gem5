# MMU Block — Block Specification

> **Normative home:** this file is the normative home for the in-core multilevel TLB/MMU design ruled in [ADR 0057](../superpowers/o3_execute/adr/0057-mmu-in-core-multilevel-tlb.md) (TLB/MMU Q1–Q18, ruled 2026-11-02 – 2026-11-04). The ADR records the decisions; this file states the mechanism.
> **Supersedes:** [ADR 0039](../superpowers/o3_execute/adr/0039-mmu-interface-outside-core.md) for walker/TLB placement (in-core walker/TLB; DTLBProbe TB-walker interface retired/replaced). ADR 0039's preserved parts — the per-request self-contained VM context, the `FaultInfo` descriptor, the fault chain to the trap — are carried here unchanged.
> **Related:** [ICache_Block_Spec.md](ICache_Block_Spec.md) §1.5/§1.6 (I-side translation ports), §2.2 (ITLB — extended here), §3.2/§3.3 (ITLB lookup/walk — extended here); [DTLBProbeCL_SubBlock_Spec.md](DTLBProbeCL_SubBlock_Spec.md) §1.1–§1.3/§1.6 (D-side translation ports; the `dtlb_req` / `dtlb_resp` producer is the MMU in this file, not the TB responder); [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2.3/§3.1 (the `translate_req` / `translate_result` census, `DTLBPorts = 7`); [PL2_Block_Spec.md](PL2_Block_Spec.md) (the walker's PTE-read path and A/D store path); [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §20 G-6/G-11/G-16/G-29 (D-side interface rules, unchanged)
> **Implementation:** none yet. The landed `pymtl3/o3/itlb_cl.py` (16-entry, 4K-only ITLB, one serialized walker) is extended by this file, not replaced in place; the TB walker is retired by follow-up work (§0).
> **Self-contained: every rule needed to implement this block is stated here.** The LSQ, fetch, and DTLBProbe specs state their own ports and consumers; this file states the MMU's side of every shared signal and owns the four TLB structures, the walker pool, the walk cache, and the fence discipline.

---

## 0. Scope and Inherited Decisions (no re-litigation)

- **One MMU (ADR 0057 Decision 1).** Split L1 ITLB + new DTLB, one shared L2 TLB, one shared walker pool. The MMU serves the I-side and the D-side; there is no per-side MMU.
- **Hierarchy (Decisions 2, 5, 6, 14, 18).** Leaf-only unified L2 TLB + separate walk cache (MMUTC) holding intermediate pointers only; the walk cache holds both pointer levels; native large pages in both L1s; all sizes build-time parameters (ITLB 16, DTLB 64, L2 2048/8-way, walk cache 64); the L2 caps at 2M.
- **Walkers (Decisions 3, 10, 11, 12, 13).** 4 walkers (parameter, default 4), duplicate-miss coalescing, work-conserving round-robin I/D; PTE reads through PL2; Svadu A/D update, ADUE-gated, as PL2 STORE-class writes; faults as responses; nested two-stage walk with one combined entry.
- **Interfaces (Decision 4).** Both wire forms kept: D-side `translate_req` / `translate_result`, I-side `txn_id`-keyed responses.
- **Tags and maintenance (Decisions 7, 8, 9, 15, 17).** ASID + VMID + global tags at all levels; RISC-V fence forms only; drain-then-sweep; overlap illegal; VM context snapshotted at acceptance.
- **Identity (Decision 16).** MMU-owned identity fast path, both sides.
- **What this file does not decide.** The `translate_req` / `translate_result` field order and the `DTLBPorts = 7` census are owned by LSQv2 Block §2.3/§3.1 and restated here, not re-decided. The `memory_type` encoding and `classify()` are owned by LSQv2 Block §5; the MMU returns `classify()`'s result on the response and restates neither the encoding nor the pseudocode. PMA/PMP checks on the walker's PTE accesses ride the PL2 path (§3.7). The TB walker code stays in place, uncalled, until the code landing removes it; this file does not describe TB behavior.
- **D-1 (naming).** The walk cache is called **MMUTC** after the Arm name; the shared second-level TLB is called the **L2 TLB**; the two L1s are the **ITLB** and the **DTLB**. The four structures together are "all four structures" wherever Decisions 8/9 use that phrase.

---

## 1. Interfaces and Signals

### 1.1 D-Side: LSQ Parent → MMU — `translate_req` (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `translate_req` | `(tag, vaddr, tid, cmd, tlb_hint, force_virt)` | Request DTLB translation. **Home: LSQv2 Block §3.1** — this file restates the row; the field order, `cmd ∈ {ld, st, atom_w}`, and `tlb_hint` (which request a response answers) are owned there. The per-request VM context of ADR 0039 (`size`, `cur_priv`, `mprv`, `mpp`, `sum`, `mxr`, `v`, `satp`, `vsatp`, `hgatp`, `hade_m`, `hade_h`) rides with the request and is latched at acceptance (§3.11). The MMU **echoes `tlb_hint` unchanged** on the response and never interprets `tlb_hint` beyond the response it answers. (The former `epoch` stamp field was removed from both tuples by the 2026-11-26 stamp-removal ruling — post-invalidation freshness at this interface is structural, Block §3.1. The `epoch` on §1.3's `dtlb_resp` belongs to this spec's own D-side mechanism and is not that stamp.) |

**Accept bound: `DTLBPorts = 7` calls/cycle** (LSQv2 Block §2.3, ADR §15 R3 census: `LoadPorts` 3 + `storeAddrPorts` 2 + `VStoreAddrPorts` 1 + entry-driven re-translation 1). The MMU accepts `min(DTLBPorts, count)` requests per cycle; excess slots wait in place at the requester and retry. `DTLBPorts` bounds the call rate, not the MMU's service latency.

**Tie to the requesting instruction.** The CSR-state capture (§2.8) is *tied to the requesting instruction's identity* (the project's no-seqnum rule: `rob_idx` / `lq_idx` / `sq_phys_idx` / `(cluster_id, iq_local_id)` / `tid` are the sanctioned keys; a sequence number is never a key). Concretely, the D-side request carries the requesting instruction's `rob_idx` and the response echoes it unchanged, so a response can only be adopted by the incarnation that requested it. The echo rides the frozen `tlb_hint` wire field (§1.1/§1.2: the MMU echoes `tlb_hint` unchanged), encoded as `((tcsr_gen + 1) << 44) | (((vaddr >> 12) & 0xFFFFFFFF) << 12) | ((ident + 1) & 0xFFF)` — the capture's translation-CSR generation tied to the requesting instruction identity AND its page (an identity alone recycles over a long run, so the page fold closes the temporal alias), with 0 reserved as the "unstamped" legacy sentinel.

**One response per request.** §1.2's one-response-per-request rule is unchanged; the capture tie adds that a response whose echoed identity does not match the current occupant of the requester's slot is a **dead incarnation** response and is discarded untouched (the live occupant's own request is in flight or already answered; no re-issue is performed for the dead response).

### 1.2 D-Side: MMU → LSQ Parent — `translate_result` (CallerIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `translate_result` | `(tag, paddr, fault, l1_hit, l1_data, memory_type, tlb_hint)` | **Seven fields, home LSQv2 Block §3.1** (ADR §20 G-6's seven minus the removed `epoch`, plus `tlb_hint`). `l1_hit` is true only when the DTLB itself answered (L1 hit). An L2 hit or a walk that refills the DTLB answers the **same outstanding request** with the translation and `l1_hit = False` — one response per outstanding `translate_req`, never a second response and never a re-issue for the same request. `l1_data` is RESERVED (C-C09/C-I12): carried, no consumer. `memory_type` is `classify()`'s result at translation time. `fault` is a `FaultInfo` descriptor; `fault_code != 0` → translation fault. Responses are matched by `tlb_hint` (ADR §20 G-11); the G-16 hold applies — a requester's identity is held until its response has landed and been matched-and-dropped. |

### 1.3 I-Side: I-Cache → MMU — `itlb_req` (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `itlb_req` | `(txn_id, vaddr, tid, cur_priv, satp, mxr, sum, v, force_virt)` | Request ITLB translation. **Home: ICache §1.5** — this file restates the row; the field list and the `tid`-ignored / ASID-from-`satp` rules are owned there. The VM context rides with the request and is latched at acceptance (§3.11). MPRV/MPP do not apply to fetch (F5). Accept bound: 1 request/cycle (the fetch side issues one translation per cycle). |

### 1.4 I-Side: MMU → I-Cache — `itlb_resp` (CallerIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `itlb_resp` | `(txn_id, paddr, perm, fault, fault_addr)` | **Home: ICache §1.6** — **census extended by ruling Q31(b), 2026-11-10: a fault response carries the FULL `FaultInfo` descriptor** (`fault_code` / `fault_addr` / `fault_addr2` / `fault_inst`), not the bare code+addr pair — I-side two-stage faults must be able to attribute `fault_addr2`/`fault_inst` exactly as the D-side does (§3.8). Responses are **`txn_id`-keyed, late/out-of-order**: a response may arrive any number of cycles after its request, and responses for different `txn_id`s may arrive in any order. The I-Cache parks a miss in its Translation-Wait Buffer and re-runs the lookup on arrival (ICache §3.4). A fault response carries mcause 12 (single-stage) or 0x14–0x17 (two-stage guest fault) with the fault VA; no MSHR is involved. |

### 1.5 MMU → PL2: PTE Read Request (CallerIfcCL)

| Signal | Description |
|--------|-------------|
| `mmu_pl2_req` | Walker PTE-table read. Payload `(paddr, size = 8, id)` where `paddr` is the table-entry address (a line address + offset), `id` is the walker slot id. The walker is another PL2 requester class (Decision 10): the read is cacheable, shares the PL2 MSHRs (`NumMSHRs = 16` at defaults, PL2 §2.2), and **stalls at read issue when no MSHR is free — it never drops**. A PTE line fetched this way is cached in PL2 like a data line. |

### 1.6 PL2 → MMU: PTE Read Response (CalleeIfcCL)

| Signal | Description |
|--------|-------------|
| `mmu_pl2_resp` | `(id, data, fault)` — the 8-byte PTE (or the fault, if the PTE read itself faults: access fault on a PMA/PMP-violating PTE address). Matched to the walker slot by `id`. The response latency is the PL2 hit contract (`L2_HIT_LAT = 10` at defaults, PL2 §4.2) when the line is in PL2, longer on a PL2 miss; the walker does not assume a fixed latency. **Any latency including a same-cycle response is legal (ruled Q29(a), 2026-11-10):** an unclaimed response is **held** until the issuing walker can claim it — a response is never dropped, and the latency contract does not license the walker to require a minimum latency. |

### 1.7 MMU → PL2: A/D Update Write (CallerIfcCL)

| Signal | Description |
|--------|-------------|
| `mmu_pl2_ad_write` | Leaf-PTE atomic compare-and-set (Decision 11, §3.7). This is a **PL2 STORE-class write**: it is merged like an LSQ store (PL2 P1/I1/I5 — forwarded to PL2, completes only on PL2 merge, dirty state only in PL2), with no bypass write path. The write carries `(paddr, expected_pte, new_pte, id)`; PL2 performs the compare-and-set against the line and returns success/failure on `mmu_pl2_ad_resp`. |

### 1.8 Fence / Invalidate Inputs (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `mmu_fence` | `(form, scope)` | A fence request from the CSR/commit side. `form ∈ {sfence.vma, hfence.vvma, hfence.gvma}`; `scope` carries the fence's address and id fields as the ISA defines them: VA + ASID, VA + all-ASID, ASID-only, or all (for `sfence.vma` / `hfence.vvma`); GPA + VMID, GPA + all-VMID, VMID-only, or all (for `hfence.gvma`). The fence's own ordering (serialize behind the store-buffer drain) is a core-side behavior, not an MMU event; the MMU's contract starts at acceptance of `mmu_fence` (§3.9). The old `tlbi_inv(tid)` full-flush-per-thread input is **retired**: its effect is the `sfence.vma`-all form scoped to that thread's ASID, and consumers must issue that form instead. The landed ITLB `itlb_invalidate` all-entries pulse is likewise retired in favour of `mmu_fence`. |

**Integration — producer and v1 form/scope (Q4, plan-set 2026-11-11 P3).** The producer of `mmu_fence` is the commit serialize-after chain — the same event that drives `icache_flush` for fence.i / `sfence.vma` / CSR squash — which emits `mmu_fence(form, scope)` at Phase 2 (squashAfter fire), the same raise that drives the icache flush. The v1 form/scope is `FENCE_SFENCE_VMA` with the all-`None` `MMUFenceScope()` (`addr = None`, `asid = None`, `vmid = None`): the ALL/ALL scope — safe over-invalidation; operand-level VA/ASID scope is a later tightening. All serialize-after events fire the fence, not just `sfence.vma` (fence.i and CSR-write serialize-afters included): this kills TLB entries unnecessarily but never incorrectly. In a bare-metal configuration (no MMU) the `mmu_fence` caller is left unconnected and the fence emission is skipped — no VM, no TLB to invalidate. The serialize-after refetch/serialization releases only after the fence completes its §3.9 sweep (§3.9 step 7).

### 1.9 DTLBProbe ↔ MMU: `dtlb_req` / `dtlb_resp` (internal to the D-side path)

| Signal | Description |
|--------|-------------|
| `dtlb_req(tag, vaddr, tid, cmd, tlb_hint, force_virt)` | DTLBProbe §1.2's row, restated: the probe forwards the request to the MMU with the per-request VM context attached (ADR 0039). The MMU neither interprets nor stores `tlb_hint` beyond the response it answers. |
| `dtlb_resp(tag, paddr, fault, miss, epoch, tlb_hint)` | DTLBProbe §1.3's row, restated: `tlb_hint` echoed unchanged (C-C01); the response also echoes the request's translation-epoch stamp `epoch` unchanged (Gap 1, ADR 0057 / §1.2 — `epoch=0` is the sanctioned unstamped-legacy sentinel, §3.9 step 4); `miss = True` → page walk in progress; `fault` is a `FaultInfo` descriptor. The MMU emits at most one `dtlb_resp` per cycle on this leg (the DTLBProbe pending buffer is single-slot). |

---

## 2. Internal Data Structures

All four structures are indexed by the same tag triple (Decision 7): `(ASID, VMID, global)`. `ASIDWidth = 16` (`satp` bits 59:44); `VMIDWidth = 14` at RV64, derived from the `hgatp` VMID field as implemented in the tree's own Spike (`riscv-isa-sim/riscv/encoding.h` `HGATP64_VMID`, mask `0x03FFF00000000000` = bits 57:44 — the earlier "53:40" transcription was off; `triggers.cc` `VMIDMAX(HSXLEN)` = 14 at HSXLEN 64, 7 at 32). A `global` entry matches any ASID; a non-global entry matches only its own ASID. VMID is matched the same way: a combined two-stage entry carries the VMID it was filled under, and a fence of either stage's form must be able to kill it (Decision 13). **Tag scope (ruled Q24(a), 2026-11-08).** Two entries are the **same tag scope** iff **some request's tag triple would match both**: `global` intersects every ASID, and a single-stage entry's VMID 0 intersects every VMID; a combined entry's VMID — including VMID 0, which is a legal `hgatp` value and does not make a combined entry single-stage — intersects only its own. Same-tag-scope entries with overlapping address ranges may never coexist (§3.10 step 2); this is what makes the D15 single-hit invariant structural.

### 2.1 ITLB Entry (`state_itlb[ITLBSize]`, `ITLBSize = 16` default)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry holds a translation |
| `vtag` | `AddrWidth - PageOffsetWidth` (52) | Block-base virtual page number, held in the landed code's convention (`itlb_cl.py`: `cfg_vpn_width = cfg_addr_width - cfg_page_offset_width`); for Sv39 the live bits are `VA[38:12]` in the low 27 bits |
| `ppn` | `AddrWidth - PageOffsetWidth` (52) | Block-base physical page number, same width convention; for Sv39 the live bits are the leaf PTE's PPN field |
| `size` | 2 | Page size: `0 = 4K, 1 = 2M, 2 = 1G` (native large pages, Decision 6; the landed 4K-only entry gains this field) |
| `asid` | `ASIDWidth` (16) | Address-space id |
| `vmid` | `VMIDWidth` (14) | Virtual-machine id (combined entries, Decision 13; 0 for single-stage fills) |
| `perm` | 3 | R/W/X from the leaf PTE (folded across stages for combined entries) |
| `a` | 1 | Leaf A bit captured at fill (the PTE's A after the §3.7 AD step). Combined two-stage entries hold the intersection of both stages' A bits. |
| `d` | 1 | Leaf D bit captured at fill (the PTE's D after the §3.7 AD step). Combined two-stage entries hold the intersection of both stages' D bits. |
| `global` | 1 | Global bit from the leaf PTE |

Organization: **fully associative, true LRU** (Decision 14, pinned). Match (§3.1): the entry's size masks the VA; one entry covers the whole block.

### 2.2 DTLB Entry (`state_dtlb[DTLBSize]`, `DTLBSize = 64` default)

Same fields as §2.1. Organization: **fully associative, true LRU** (Decision 14, pinned). The DTLB is a new structure: it has no landed code. Its lookup runs against the same match rule as the ITLB.

### 2.3 L2 TLB Entry (`state_l2[L2TLBSize]`, `L2TLBSize = 2048` default)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry holds a translation |
| `vtag` | `AddrWidth - PageOffsetWidth` (52) | Block-base virtual page number, same width convention as §2.1 (4K or 2M base; for Sv39 the live bits are `VA[38:12]`). Matched **size-masked**, the §3.1 rule restated for the L2 (ruled Q22(a), 2026-11-08): the entry's exact block-base VA, never a truncated tag — the drafted 10-bit `VA[38:29]` tag left `VA[20:12]` of a 4K VPN uncovered and let two 4K entries sharing a set alias |
| `ppn` | `AddrWidth - PageOffsetWidth` (52) | Block-base physical page number (4K or 2M base), same width convention as §2.1 |
| `size` | 1 | `0 = 4K, 1 = 2M` — **the L2 caps at 2M** (Decision 18); there is no 1G form in this array |
| `asid` / `vmid` / `perm` / `global` | as §2.1 | Tags and permissions as §2.1 |

Organization: **8-way set-associative, pseudo-LRU** (Decision 14). 2048 entries / 8 ways = 256 sets; the set index is `VA[28:21]` (uniform for both sizes, §3.3). Replacement is PLRU per set, same discipline as the ICache/PL2 PLRU.

### 2.4 Walk-Cache Entry — MMUTC (`state_mmutc[WalkCacheSize]`, `WalkCacheSize = 64` default)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry holds a pointer |
| `stage` | 2 | `0 = S-stage pointer (single-stage walk), 1 = VS-stage pointer, 2 = G-stage pointer` (Decision 13 keying) |
| `level` | 1 | `0 = root/L2 pointer, 1 = L1 pointer` (Decision 5: both levels cached) |
| `prefix` | 18 | The VA/GPA bits above the level's offset: root level `VA[38:30]` (9 bits, the 1G region, held in the low 9 bits with the high bits zero), L1 level `VA[38:21]` (18 bits, the 2M region); for a G-stage pointer the same bit positions of the GPA |
| `next_ppn` | `AddrWidth - PageOffsetWidth` (52) | PPN of the next-level table, same width convention as §2.1 |
| `asid` / `vmid` / `global` | as §2.1 | Address-space tags (Decision 7); an S-stage pointer is tagged by ASID (VMID 0, ignored), a VS pointer by (ASID, VMID), a G pointer by VMID |

Organization: **fully associative, true LRU** (Decision 14). The walk cache holds **pointer entries only, never translations** (Decision 2): a hit lets a later walk skip the levels it covers (§3.4).

### 2.5 Walker Pool (`state_walker[NumWalkers]`, `NumWalkers = 4` default, build-time parameter)

| Field | Description |
|-------|-------------|
| `busy` | Walker slot occupied by an in-flight walk |
| `side` | `I` or `D` — which side's miss this walk serves (round-robin grant, §3.11) |
| `key` | The miss key: `(vaddr, stage-regime, latched VM context)` — the coalescing key (§3.6) |
| `level` | Current walk level (Sv39: 2 → 1 → 0; two-stage: the VS level and, nested inside it, the G level) |
| `gen` | Fence generation at the walk's acceptance (§3.9) |
| `waiters` | List of attached waiter identities, each under its own key (`tlb_hint` / `txn_id`, §3.6) |
| `state` | Walker FSM state (§6.1) |

One walker serves one miss at a time. A walker is **never** time-shared between two misses; coalescing attaches waiters to a walker, it does not multiplex the walker.

### 2.6 Miss Queue and Coalescing Table (`state_missq[MissQueueDepth]`)

| Field | Description |
|-------|-------------|
| `key` | As §2.5: `(vaddr, stage-regime, latched VM context)` |
| `side` / `id` | Requester side and match datum (`tlb_hint` D-side, `txn_id` I-side) |
| `gen` | Fence generation at the miss's acceptance (§3.9) |
| `state` | `QUEUED` (awaiting a walker) or `ATTACHED` (coalesced onto an in-flight walk) |

`MissQueueDepth` is a build-time parameter with a floor, not a taped default: `MissQueueDepth ≥ NumWalkers`. Excess misses wait in the miss queue; **no miss is ever dropped** (Decision 3). A full miss queue backpressures the requester — the D-side request waits in place (DTLBProbe §1.1 discipline), the I-side request parks in the I-Cache TWB — it does not discard the request.

### 2.7 Fence Generation (`state_fence_gen`)

A single counter, incremented on every accepted `mmu_fence`. Every miss-queue entry and every in-flight walk carries the generation current at its acceptance (§3.9). The counter is the mechanism that keeps post-fence misses off pre-fence walks; it is not visible to any requester and is not carried on any response.

### 2.8 Latched Request Context (`state_ctx`, per in-flight request)

At acceptance the MMU latches the request's full VM context (Decision 17): `satp` / `vsatp` / `hgatp` roots, ASID, VMID, `cur_priv`, `mprv`, `mpp`, `sum`, `mxr`, `v`, `force_virt`, `hade_m` / `hade_h` — the capture also carries a **capture generation** `tcsr_gen`, the value of the requesting thread's translation-CSR generation counter (§3.12) at the moment the capture is taken. The capture is taken at request-emit time from committed CSR state and is latched at MMU acceptance exactly as this section and §3.11 require; `read_vm_context` stamps the current `tcsr_gen` onto every VMContext capture (the capture carries `tcsr_gen`). The walk uses the latched context even if the CSR changes mid-walk. The latch travels with the miss through the miss queue, the walker, and the fill: fills are tagged with the **latched** ASID/VMID. The MMU keeps no per-thread CSR state of its own (the landed ITLB already derives ASID from the request's `satp` and keeps no per-thread ASID state; this file extends that discipline to the whole MMU).

---

## 3. Functionalities

### 3.1 L1 Lookup and Match (ITLB / DTLB)

1. The request's latched regime is derived first (§3.2): Bare/M-mode answers on the identity fast path without consulting any array.
2. Otherwise the side's L1 is probed in parallel (fully-associative CAM): an entry matches when `valid` and the tag triple matches — `asid == request ASID or entry.global`, and the VMID rule: a **combined two-stage entry** matches only when `vmid == request VMID`; a **single-stage entry** carries VMID 0 and does not match on VMID at all (a non-virtualized request's `hgatp` value is irrelevant to it) — and the size-masked VA matches:
   - `4K`: `VA[38:12] == vtag`
   - `2M`: `VA[38:21] == vtag[26:9]` (the entry's base with its low 9 bits masked)
   - `1G`: `VA[38:30] == vtag[26:18]` (the entry's base with its low 18 bits masked)
   The physical address is the entry's `ppn` base with the VA's offset bits for the entry's size spliced in: `paddr = (ppn_base << 12) | (VA & (size - 1))`.
3. **Single-hit invariant (Decision 15).** At most one entry matches a lookup. The invariant is structural: any two entries that could jointly match one lookup are the same tag scope with overlapping ranges (§2, Q24(a)) and are forbidden to coexist by §3.10 step 2. The invariant is maintained by fill-time eviction (§3.10) and asserted on every lookup: a multi-hit is a spec violation, not a priority decision. There is no largest-wins, smallest-wins, or most-recent-wins rule anywhere in this file.
4. On a match the permission check runs against the entry's folded `perm` and the request's `cmd` / `cur_priv` / `sum` / `mxr` / `v` regime: a load on a non-readable leaf, a store/AMO on a non-writable leaf, an instruction fetch on a non-executable leaf, or a U-access from S without SUM, faults with the leaf's fault code (§3.8). A matching entry that fails permission faults — it is not refilled, and the walker is not started. **A/D rule (Q3-A).** A store/AMO command requires `d = 1`; ANY access requires `a = 1`. If the requirement fails, the hit is **treated as a MISS** and the request goes to the walk (step 5) — the walk path applies §3.7 (Svadu CAS where ADUE = 1, page fault where ADUE = 0). The entry is not answered, not touched, and not refilled from the hit path.
5. On a miss the request goes to the L2 (§3.3), then to the walk cache and walker (§3.4/§3.5). The L1 is not probed again until a fill lands.

### 3.2 Identity Fast Path (Decision 16)

When the latched context says translation is off — `satp.MODE == Bare`, or a fetch with `cur_priv == M` (MPRV/MPP do not apply to fetch, F5) — the MMU returns `paddr = vaddr` with full R/W/X and no fault, on the existing wire form, in the L1-hit latency (§4). **No walk, no walker occupancy, no fill, no TLB entry is created.** The regime is derived from the per-request VM context, never from a CSR read at the MMU. An unsupported `satp.MODE` (anything other than Bare or Sv39 mode 8 in this core) is treated as Bare on this path — the landed ITLB code's safe-identity convention, ruled as the behavior (Q20(a), §8 R19). Bare translations are never cached: caching an identity mapping would poison entries once `satp` is enabled.

### 3.3 L2 TLB Lookup and the 2M Cap (Decision 18)

1. On an L1 miss the shared L2 is probed: set index `VA[28:21]` (8 bits, 256 sets), then the size-masked match of the request VA against the entry's block-base `vtag` within the set (the §3.1 rule, Q22(a)), plus the ASID/VMID/global triple of §2.3.
2. The index rule is **uniform for both sizes the L2 holds**, and that is the whole point of the cap: for a 4K entry, `VA[28:21]` are VPN bits (part of the page number); for a 2M entry, `VA[28:21]` are offset bits inside the block (the block's identity is its block-base `vtag`, matched size-masked — Q22(a)). One probe, one set, no per-size probe sequence.
3. On an L2 hit the entry refills the requesting side's L1 (§3.10) and the request is answered from the refilled L1 entry. An L2 hit on a 2M entry refills a native 2M L1 entry; an L2 hit on a 4K entry refills a 4K L1 entry.
4. A 1G leaf never enters the L2. When the walker finds a 1G leaf, it fills the L1s with the native 1G entry and fills the L2 with **only the 2M unit containing the requested address**, derived from the same leaf (PPN base adjusted to that 2M unit, same permissions and tags), on demand. No eager 512-entry splinter ever materializes; a 1G region accrues L2 entries only for the 2M units actually touched.
5. On an L2 miss the request goes to the walk cache / walker. The L2 is not probed again until a fill lands.

### 3.4 Walk-Cache Lookup (MMUTC)

1. The walker consults the MMUTC before issuing each table read. A walk-cache hit at a level supplies the next table's PPN directly, so that level's PL2 read is skipped.
2. Key (Decision 13, derived): `(stage, level, prefix, ASID, VMID, global)` — `stage` is S, VS, or G, `level` is root/L2 or L1, `prefix` is the VA/GPA bits above the level's offset (root: `VA[38:30]`; L1: `VA[38:21]`), tags per Decision 7. An S pointer, a VS pointer, and a G pointer for the same address are distinct entries and never alias.
3. Both pointer levels are filled (§3.5 step 4): every pointer the walker reads is entered into the MMUTC, so a later walk for a neighbouring page in the same 2M region resumes from the L1 pointer and needs one table read in the best case, and a later walk in the same 1G region resumes from the root pointer.
4. A walk-cache hit never answers a translation by itself: the MMUTC holds pointers only. The walk still reads the leaf (from the L2 or from the table) and still fills the L1/L2 with the leaf.

### 3.5 Page-Table Walk (Walker FSM)

The walker is a per-slot FSM (§6.1). One walk, single-stage Sv39:

1. **Start.** Take the latched `satp` root PPN and the VA. Level starts at 2 (root).
2. **Pointer lookup.** Before reading the PTE at the current level, consult the MMUTC for `(S, level, prefix)` on a single-stage walk, or for `(VS, level, prefix)` on the guest leg of a two-stage walk. On a hit, the next table's PPN is the cached pointer: the PTE read at this level is skipped, and the walk descends to the next level with the cached PPN as its table base (repeating this step at the next level; when the hit was the L1 pointer, the next read is the leaf PTE). On a miss, issue a PL2 read for the PTE at `table_base + VA-index × 8` (§1.5) and wait for `mmu_pl2_resp`.
3. **Pointer check.** The returned PTE must be valid (`V`), not a reserved combination (`W` without `R`), and not an N-bit violation; a superpage leaf's PPN low bits must be zero-aligned. Any failure is a walk fault (§3.8). A non-leaf PTE is filled into the MMUTC (§3.4) and the walk descends one level with the PTE's PPN as the next table base.
4. **Leaf.** A leaf PTE terminates the walk at its level (level 2 → 1G, level 1 → 2M, level 0 → 4K). The A/D update runs (§3.7) before the fill.
5. **Fill.** The leaf fills the requesting side's L1 with the native size, the L2 per §3.3 (4K/2M directly; 1G as the containing 2M unit), and the waiters fan out (§3.6).

Two-stage walk (nested, Decision 13): a forced request (`force_virt`, or `v` with VS-stage active) walks the guest tables through the `vsatp` root, and **every guest table read is itself translated**: the guest table's GPA is walked through the `hgatp` tables to a host PA before the PL2 read issues. The G-stage walk is a walk in its own right — it consults the MMUTC for `(G, level, prefix)` and the L2 for the GPA→PA leaf — and its pointers are cached as G-stage MMUTC entries. The leaf guest entry gives a GPA; the stage-2 leaf gives the host PA; the effective permission is the **intersection** of the two stages'. The combined entry is filled once, tagged (ASID, VMID), and answered by one lookup thereafter. The ruled worst case is **nine dependent table reads** per two-stage miss; the mitigation is the MMUTC and L2 hits on both stages — a warm walk cache turns the worst case into the leaf reads only. The walker never issues two PL2 reads for one walk in the same cycle; each level's read depends on the previous level's pointer.

### 3.6 Duplicate-Miss Coalescing (Decision 3)

1. A miss whose key `(vaddr, stage-regime, latched VM context)` — with the VA reduced to the page/block the miss is for — equals an in-flight walk's key **and** whose fence generation equals that walk's generation (§3.9) attaches to the walk as a waiter. It does not start a second walk, and it does not occupy a walker.
2. A waiter carries its own match datum (`tlb_hint` D-side, `txn_id` I-side) and its own side. When the walk completes, the fill is made once and **each waiter is answered under its own key**: the D-side waiter receives its own `translate_result` with its own echoed `tlb_hint`/`epoch`; the I-side waiter receives its own `itlb_resp` under its own `txn_id`. The response payload is recomposed **per waiter** — both the D-side `translate_result` `paddr` fan-out and the I-side `itlb_resp` `paddr` fan-out: each coalesced waiter's response `paddr` is recomposed from **that** waiter's own `vaddr` against the filled entry — the page base of the leaf's `paddr` (masked at the leaf's size) combined with the waiter's own page offset within the leaf, `(leaf_paddr & ~(leaf_size-1)) | (vaddr_i & (leaf_size-1))`, with `leaf_size` the filled entry's size (4K / 2M / 1G, §3.5 step 5) — and is never copied from the walker's own request's `leaf_paddr`. The walker's own request keeps the leaf `paddr` as walked.
3. A miss with the same VA but a different latched context (different ASID/VMID/root) is a different key and walks separately. A miss with the same key but a newer fence generation never attaches to the older walk (§3.9).
4. If the walk faults, every attached waiter receives the fault response under its own key; no waiter is left unanswered and no waiter is re-walked automatically — the requester re-issues under its own discipline.

### 3.7 Hardware A/D Update — Svadu (Decision 11)

This section's A/D handling is reached from BOTH the walk-fresh path (§3.5 step 4) and an A/D-deficient hit converted to a miss (§3.1 step 4, Q3-A). The AD step's access class is the **command union** of the walker's own request and every coalesced waiter's command (§3.6) — a load-walk-filled entry must not release a store waiter when `d = 0` (plan-set 2026-11-11 P2).

**Per-waiter split release (P2R, revision round 1).** When the union requires a clear bit and ADUE = 0, the release is decided **per requester** (the walker's own request and every coalesced waiter), by the **kind of shortfall**:

- **A-shortage** (the leaf's `a` is clear — ANY access requires `a = 1`): **every** requester faults under **its own key and its own access type** — fault code 12 (instruction fetch) / 13 (load) / 15 (store/AMO) single-stage; the two-stage guest family 0x14/0x15/0x17 likewise by access type. No fill (§3.8 step 2), as before.
- **D-shortage** (`a` set, `d` clear, and the command union contains a store/AMO): **only the store/AMO requesters fault** (cause 15; guest 0x17 on a two-stage walk) under their own keys. **Load/fetch requesters release normally**, with the entry **filled (a=1, d=0)** — the leaf's own bits. The fill is the normal §3.5 step 5 fill (requesting side's L1, L2 per §3.3, MMUTC pointers as walked). A later store/AMO to the filled entry re-enters the walk through the §3.1 step 4 A/D rule (the hit⇒walk form of the A/D-deficient hit is unchanged); under ADUE = 1 the walk's AD step CAS-sets `d`.
- **Pure-store D-shortage** (every requester — the walker's own request and every waiter — is a store/AMO): the walk faults outright, every requester by its own key with cause 15 (guest 0x17); **no fill** (MMU-T15's "fault response, no A/D update, no fill" stands).

On a **two-stage** walk the shortfall kind is per leaf: an A-shortage on ANY leaf (its ADUE = 0) faults every requester as above; a D-shortage on a leaf whose ADUE = 0 splits the release as above (the shortfall leaf's `d` stays clear in the folded entry; a sibling leaf's AD step under ADUE = 1 still runs its CAS before the fill).

1. On reaching a leaf, the walker checks the leaf PTE's A and D bits against the access: A must be set for any access; D must be set for a store/AMO access.
2. If either required bit is clear, the walker issues a **leaf-only atomic compare-and-set** through PL2 (§1.7): compare the in-memory PTE against the value read, and if equal, set the required bits and write it back. The update is a PL2 STORE-class write — merged like an LSQ store, no bypass path. **On a two-stage walk, the AD write-back is architecturally an implicit STORE to the VS page table and is permission-checked as one (ruled Q30(a), 2026-11-10):** before issuing the CAS, the walker checks **G-stage write permission** for the VS-page-table GPA the PTE fetch was translated through (the G leaf's permissions, already in the walker's context). A denial is a **walk fault** (§3.8 — no fill) with the **guest fault code of the original access** (0x14/0x15/0x17), `fault_addr` = the GVA, `fault_addr2` = the AD-target VS-PTE GPA >> 2, `fault_inst` = 0x3020 (the fixed store pseudoinstruction, §3.8 step 1). The symmetric implicit PTE-fetch G denial takes the same shape with `fault_inst` = 0x3000.
3. **A updates may be speculative** (a walker may set A for a request that later turns out to be squashed); **D updates are exact and non-speculative**, in program order — the walker issues a D update only for a store/AMO that has reached the walker, which by construction is a non-speculative translation demand.
4. **The update is globally visible before the causing access**: the A/D write completes through PL2 before the walk's fill is made and before the response is sent. On a compare-and-set mismatch (the PTE changed under the walker), the walker returns to the leaf-read step and re-reads the leaf — the Svadu step-7 discipline.
5. **ADUE gating.** If the applicable ADUE bit is 0 (`menvcfg` bit 61 for single-stage and G-stage, `henvcfg` bit 61 for VS-stage), Svadu behaves as unimplemented: a clear A or D bit faults (§3.8) instead of being updated. ADUE read-only-zero means Svadu is unimplemented and the same fault behavior applies.
6. A store to a read-only page (leaf `W` clear, access class store/AMO) faults; it does not set D. A PTE store that violates PMA/PMP raises an access fault (§3.8 — code 7 for a store/AMO walk's AD update, 5 for a load walk's speculative A update, Q25(a)); the fault is reported **immediately as a walker fault**, never folded into the CAS-mismatch retry loop (a compare-and-set failure is a mismatch; a faulting write is not).

### 3.8 Walker Faults (Decision 12)

1. Faults are delivered as **responses on the existing wire forms** with the `FaultInfo` descriptor: `fault_code` 12 (instruction), 13 (load), 15 (store) single-stage **page faults**; **access faults 1 (instruction), 5 (load), 7 (store/AMO), attributed by the original access type (ruled Q25(a), 2026-11-08)**; 0x14–0x17 two-stage guest faults; `fault_addr` the faulting VA (GVA for two-stage), `fault_addr2` the faulting-PTE GPA >> 2 on a G-stage fail and 0 on a VS-stage fail, `fault_inst` the virtualized instruction encoding — **0x3000 when the G-stage fail was on an implicit VS-page-table PTE fetch (load) and 0x3020 when on the Svadu A/D write-back (store): fixed pseudoinstructions derived from walk context alone (ruled Q30(a), 2026-11-10); 0 on VS-stage fails, final-access G fails, single-stage faults, and hit-time faults (Spike-equivalent)**. The descriptor attributes the stage by its code range and by `fault_addr2`. **AMO requester-type pin (C3 amendment 2026-11-20, plan-set 2026-11-20-plan-set-ci-run-44614833754-p6-p7.md):** an AMO's translation presents as **store/AMO-typed** — the AMO pair (both halves) carries the store/AMO access class at the DTLB (page fault 15 / access fault 7, W-permission enforced; Spike `mmu_t::amo → store_slow_path` parity, ADR 0013 D9); **LR stays load-typed (13/5); SC stays store-typed (15/7)**. The request's own type is the authority ("the REQUESTER's own access type") — an AMO's requester type IS store/AMO.
2. **No fill, no TLB entry** on a fault. A faulting pointer is **never cached**: a pointer whose read faults is not entered into the MMUTC, and a faulting leaf fills nothing in any structure. The partial pointer fills from the levels the walk completed before the fault **stand** — they are valid pointers the walker read successfully. Likewise, on a two-stage walk that faults at the outer level, the **completed G sub-walks' GPA→PA leaf fills stand** (ruled Q27(a), 2026-11-09): the G walk is a walk in its own right (§3.5), its leaf is a valid translation read successfully, and only the faulting translation fills nothing.
3. The requester takes the fault at its normal point: the D-side through `translate_result` → `set_phys_addr` → ROB → Commit → trap; the I-side through `itlb_resp` fault → redirect. The walker does not trap, and it does not re-read the leaf before reporting.
4. A PTE read that faults at the PL2 leg (access fault on the table address itself) is a walker fault under the same rule, with the faulting address in `fault_addr` — reported with the access-fault code of the **original access type** (Q25(a)): 1 for fetch, 5 for load, 7 for store/AMO.

### 3.9 Fences — Drain-Then-Sweep (Decisions 8, 9)

1. On accepting `mmu_fence`, the MMU increments `state_fence_gen` and records the fence's form and scope. The fence's generation is the new counter value.
2. **Drain.** The fence waits for **all in-scope outstanding walks** to complete: a walk is in scope when its side/regime falls under the fence's form (an `sfence.vma` covers S-stage walks; `hfence.vvma` covers VS-stage walks; `hfence.gvma` covers G-stage walks and combined entries). Walks out of scope continue. The fence does not cancel any walk.
3. **Sweep.** Once the in-scope walks have completed, the MMU sweeps **all four structures once** (ITLB, DTLB, L2, MMUTC) and kills every entry in the fence's scope:
   - VA-scoped: every entry whose range contains the fenced address — including a **larger entry covering that address** (Decision 8 owed point, resolved by Decision 15: fence-time overlap kill is fill-time overlap eviction stated for fences).
   - ASID-only / VMID-only: every entry carrying that ASID / VMID (global entries die only to an all-ASID / all-VMID fence of matching scope, never to a single-ASID fence).
   - All: every entry in the structure, for the fence's stage scope.
   - A walk-cache pointer dies when the fenced address falls inside its covered range (root pointer: the 1G region; L1 pointer: the 2M region).
   - A combined two-stage entry dies to **both** `hfence.vvma` (VS scope) and `hfence.gvma` (G scope) (Decision 13).
4. **Fills landing during the drain are killed by that sweep.** A fill that lands after the fence was accepted but before the sweep runs is swept if it is in scope — the sweep is the last fence action, and no fill can slip past it.
5. **Coalescing across the fence mark (Decision 9 owed point, ruled Q21(a)).** A miss accepted after the fence's generation increment carries the new generation and **never attaches to a pre-fence in-flight walk**, even for the same VA and context. It queues for its own walk, which starts only after the fence's sweep (a post-fence walk must not fill an entry the sweep would have to kill). Waiters answered by pre-fence walks are covered by the consumers' stale/re-lookup discipline: the D-side re-translates on a stale epoch, the I-side re-looks-up on a stale `txn_id`. This step's D-side re-translation is pinned by the translation-epoch contract below (its consumer half; the in-MMU half — a miss accepted after the fence generation increment never attaches to a pre-fence walk, §3.6 and this step — is separate and unchanged):

   1. **Translation epoch.** A D-side **translation epoch** is a per-thread monotonically increasing counter maintained by the D-side translation front end (DTLBProbe). It is **bumped on every squash that invalidates in-flight D-side work** — the serialize-after squash / fence chains (`sfence.vma`, `fence.i`, CSR-write serialize-afters — the events that emit `mmu_fence`) included. The squash broadcast carries no source discriminator in the current front end, so *every* squash bumps the counter; that is a safe superset of the ruling trigger (a non-serialization squash's extra re-translation is functionally identical, only slower). The counter starts at 1 so 0 is the "unstamped" legacy sentinel. (An alternative source, equally conformant: reuse the MMU's `state_fence_gen`; the contract only requires a counter that advances at every serialize-after squash / fence.)
   2. **Stamp at request creation (single generation record).** The D-side translation epoch is sampled **exactly once per request, at request creation** (the same instant the consumer records the request's generation era for the tie in sub-step 3), and that single value is carried as request payload through the request queue and dequeue and stamped into the `epoch` field of `translate_req` (§1.1) **unchanged — never re-read at issue/emit**. The `epoch` field is **echoed unchanged** on `translate_result` (§1.2) — the MMU's existing echo contract; the consumer gates on it. Requests that arrive at the probe without a creation-era payload (legacy/block-test shaped callers) keep the historical dequeue-time stamp and the sub-step 4 unstamped-sentinel rules; real D-side traffic always carries its creation-era payload.
   3. **Stale-epoch responses are discarded and re-translated.** A translation response is **stale** when its echoed epoch differs from the consumer's current translation epoch — i.e. the request was issued before the last serialize-after squash / fence. (A response issued before a fence must never be adopted after it: the fence exists precisely because the mapping may have changed.) Every consumer of D-side translation responses (`translate_result` at the LSQ/IEB→ROB delivery path, and the LQ/SQ `set_phys_addr` adoption points) **MUST** check the echoed epoch:
      - **Stale epoch, prior generation (dead incarnation)** (the response's echoed epoch is **strictly older** than the creation-time era recorded for the entry's CURRENT request generation — the response answers a prior incarnation's request; `rob_idx` aliases across a squash, the era does not): the response is **discarded untouched**; the live occupant's own request is in flight or already answered. No re-issue. A response whose echoed epoch is **equal to or newer than** the current generation's recorded era is **never dropped by this tie** — it belongs to the current request generation and proceeds to the stale test below.
      - **Stale epoch, live occupant** (identity matches — a surviving older entry whose request predates the fence): the response is **discarded and the access re-translated** — re-issue of `translate_req` for that fragment with the current epoch (the fresh translation runs after the fence's drain-then-sweep and reflects the new mapping).
      - **Current epoch:** the response is adopted under the ordinary §1.2 rules.
   4. **Unstamped legacy traffic.** A response with epoch 0 (and/or an unstamped `tlb_hint`) is legacy/block-test shaped and bypasses the discipline (adopted as before). Real D-side traffic is always stamped.
   5. **I-side.** This step's I-side rule (re-look-up on a stale `txn_id`) is unchanged and already implemented: the I-Cache parks misses in the TWB keyed by `txn_id`, drops late responses whose `txn_id` is no longer parked, and re-looks-up via the ordinary fetch path.
6. The fence completes (its completion signal to the CSR/commit side) only after the sweep. A `satp` / `hgatp` change itself is not a fence: the change never flushes (Decision 7) and the mandatory fence after the change is what kills stale fills — the stale fills carry the latched ASID/VMID of the old root (§3.11), so the fence's scope matches them.
7. **Serialize-after release gate (Q4, plan-set 2026-11-11 P3; P3R, revision round 1).** The serialize-after refetch/serialization releases only after the fence completes. **Completion** requires BOTH:
   1. **the sweep (P3):** `mmu_fence.rdy()` returns True only when no fence is pending or active — i.e., after this section's drain-then-sweep; **and**
   2. **store→walk-read visibility (P3R, point-of-walk-read coherence):** every **pre-fence store** has drained into the **walk-read coherence domain** — the store-buffer positions the walker's PTE-read composition covers (the core-accept tap, the L1D intake/Sbuffer, the L1D→PL2 drain channel, and the PL2 pending-merge / MSHR-waiter / array states) — so that a walk PTE read after the release is **never older than any retired pre-fence store to that PTE**. Operationally the producer-side completion predicate is `mmu_fence.rdy() AND NOT has_stores_to_wb` (the Commit §1.7 fence-gate aggregate: no committed store remains in the store queue and none remains in the L1D Sbuffer), which places the stores at or beyond the covered domain at release.

   The MMU accepts the fence at the next `@update_ff` edge, runs the drain-then-sweep, then clears the fence-active state; the producer holds a per-thread pending flag from the fence's emission until the completion predicate above holds (the poll sees it in the following `@update_once`) and gates both the squash fire (squashAfter Phase 2) and the ROBSquashing→Running transition on the flag clearing.

   **Walker PTE-read composition (normative companion).** The walk's PTE read path (the `mmu_pl2_req`/`mmu_pl2_resp` leg served through the hierarchy) composes the **freshest view per byte lane** for the PTE word being read: the youngest covered source per lane wins, over the positions of the walk-read coherence domain above (tap queue, L1D intake/Sbuffer/arrays with per-lane cover, the L1D→PL2 drain channel, PL2 arrays and pending/MSHR store bytes with per-lane cover, then memory). A PTE read composed this way is never older than any retired pre-fence store to that PTE.

### 3.10 Fill, Eviction, Replacement

1. A fill writes the entry into the requesting side's L1 and into the L2 (§3.3/§3.5 step 5), and every pointer the walk read into the MMUTC (§3.4). A fill never writes a side's L1 it was not requested from: an I-side walk fills the ITLB, a D-side walk fills the DTLB; the L2 and MMUTC are shared and filled by either side.
2. **Overlap eviction (Decision 15).** Before writing a new entry, the MMU evicts every existing entry **in the same array, with the same tag scope** (per §2's Q24(a) intersection rule: some request's tag triple would match both), whose address range overlaps the new entry's range. The eviction is a CAM sweep on the fill path, where it is affordable; the hit path pays nothing for it (§3.1 step 3). The sweep runs on **every** fill source (walker fills and L2-hit refills alike). **Reachability (Q23(a), 2026-11-08):** a same-tag-scope overlap can only be created by a direct fill — on a live Sv39 request path the covering entry answers the inner-address lookup first (and a 2M leaf cannot coexist with inner 4K leaves in one page table; a stale covering entry after a PTE rewrite keeps answering until a fence kills it — T09's surface), so the same-tags inner-fill sequence is unreachable end-to-end. The mechanism is therefore pinned at the fill-helper level (both directions, scope rules, ITLB/DTLB symmetry), and D15's single-match invariant is pinned end-to-end on the reachable different-tag-scope case (two same-range entries in different tag scopes; a lookup matches exactly one).
3. **Replacement.** A fill into a full fully-associative array evicts the true-LRU entry (ITLB, DTLB, MMUTC). A fill into a full L2 set evicts the PLRU victim of that set. A fill that evicts an entry invalidates only that entry; no other entry's recency changes except the LRU/PLRU update for the filled entry.
4. A fill of a 1G leaf into the L2 follows §3.3 step 4 (containing 2M unit only). A fill never creates a 1G entry in the L2, and never creates an entry whose size the array does not hold.

### 3.11 Snapshot and Arbitration

1. **Snapshot (Decision 17).** The VM context is latched at acceptance (§2.8) and the walk uses the latched context even if the CSR changes mid-walk. There is no re-read of any CSR during a walk, and no walk is redirected by a CSR write. The snapshot includes the capture generation `tcsr_gen` (§2.8, §3.12).
2. **Walker arbitration (Decision 3).** When a walker frees, the miss queue grants the oldest queued miss, alternating sides work-conservingly round-robin: if one side has no queued miss, the other side's miss is granted immediately — an idle side's turn is skipped, never burns a walker slot. Within a side, misses grant oldest-first.
3. **Request arbitration.** The D-side accept bound (§1.1) and the I-side accept bound (§1.3) are independent: an I-side request never consumes a D-side `DTLBPorts` slot and vice versa. The shared L2 and MMUTC serve one lookup per cycle each; a same-cycle I/D collision on the L2 arbitrates round-robin, the loser retries next cycle without losing its place in the miss queue.

### 3.12 Translation-CSR Generation and Stale-Capture Faults

1. **Translation-CSR generation (CSRFile-side).** Each thread keeps a monotonically increasing **translation-CSR generation** `tcsr_gen` in the CSRFile, bumped when a write to any of `mstatus/sstatus (0x300/0x100)`, `satp (0x180)`, `vsatp (0x280)`, `hgatp (0x680)`, `menvcfg (0x30A)`, `henvcfg (0x60A)`, `hstatus (0x600)`, or the privilege key lands (architects). A superset is safe: a spurious bump only costs one re-translation with a fresh capture. The counter starts at 1 so 0 is the unstamped sentinel. `read_vm_context` stamps the current `tcsr_gen` onto every VMContext capture (the capture carries `tcsr_gen`, §2.8).
2. **Stale capture (definition).** A capture is **stale** when a translation-affecting CSR write has retired/architected *after* the capture was taken — i.e. the capture's `tcsr_gen` differs from the thread's current translation-CSR generation. A *fault* raised from a stale capture (e.g. a spurious SUM fault on a U=1 page: the capture read `sum=0` before the handler's `set_csr(sstatus, SUM)` landed) must **NOT** be architected.
3. **Gate location.** The gate sits where translation faults are consumed on the LSQ/IEB→ROB fault-delivery path (the `translate_result` consumer that fires the fault-carrying `lsq_execute_resp`). A stale-capture fault is **discarded and the access re-translated** with a fresh CSR-state capture (re-issue of `translate_req` for the same fragment); the fresh response is delivered and, if it still faults, the fresh fault is architected normally.
4. **Fault re-validation.** Because a translation-affecting CSR write may land *between* the response and the fault-consumption point (so the capture looks fresh at gate time but predates a write that retires before the trap), a *stamped* translation fault is re-translated at least once before it may be architected: the first delivery is discarded and the access re-translated; a fault that persists across the re-translation with an **unchanged** capture stamp (identity + `tcsr_gen`) is architected. A fault whose capture stamp changed across attempts is re-translated again until the stamp is stable. Unstamped (legacy) faults keep one-shot delivery.
5. **Non-fault results.** A *successful* translation from a stale capture is architecturally usable (the successful direction of a stale capture is conservative for the failing direction this rule targets) and is adopted under the ordinary rules of §1.2; the ruling scope is faults.
6. **Consumers.** The D-side `translate_result` consumer (LSQ/IEB→ROB fault delivery) enforces the dead-incarnation rule of §1.1 and items 2–4 above. The I-side is unchanged: the I-Cache's TWB matches responses by `txn_id` and re-looks-up on a stale `txn_id` (§3.9 step 5's I-side rule; already implemented).

### 3.13 sstatus XS/SD Derivation (CSRFile Read/Write Rules)

1. **XS hard-wired 0.** `mstatus.XS` (bits 16:15) is **read-only-zero**: this configuration enables no custom user extensions (Spike's `SSTATUS_XS` is writable only with custom extensions present). Reads of `mstatus` and of its S-mode view `sstatus` (0x100) return XS = 0. Writes to `sstatus`/`mstatus` (instruction writes and the trap/return `trap_write` path alike) mask bits 16:15 out — written XS values are dropped (the sstatus write mask drops 0x18000).
2. **SD is a derived read-only bit.** `mstatus.SD` (bit 63) is never architecturally stored. It is derived on every read of `mstatus` or `sstatus`:

   ```
   SD = 1  iff  FS == 3 (Dirty)
   SD = 0  otherwise
   ```

   (This is Spike's `adjust_sd` rule `SD = (FS==3)|(VS==3)|(XS==3)` reduced by XS = 0 and the model not maintaining VS; should the model ever maintain `mstatus.VS`, the VS==3 term joins the disjunction.) Every write to `mstatus`/`sstatus` masks bit 63 out; the stored value never holds SD.
3. **S-mode view.** `sstatus` (0x100) reads as `derive_status_view(mstatus & 0x80000003000DE122)` where `derive_status_view` applies items 1–2 (XS forced 0, SD derived from FS). `sstatus` writes fold into `mstatus` under the RW mask 0x3000C6122 (XS removed from the historical 0x3000DE122 mask; SD excluded), with the existing UXL/SXL WARL preservation. This replaces the previous CL behaviour of echoing the raw stored bits 63 and 16:15.

**Rationale (non-normative).** The prior CL derivation echoed the raw stored bits 63 (SD) and 16:15 (XS), diverging from Spike whenever software wrote them (the v-env boot writes `MSTATUS_FS | MSTATUS_XS | MSTATUS_VS`, and handler save/restore round-trips the raw value). The derived form matches Spike exactly for this configuration and keeps `csrr sstatus` round-trips stable.

---

## 4. Timing

All latencies in this section are **build-time parameters with carried defaults, flagged as starting points, not measured claims** (ADR 0057 §4). No quantitative performance evaluation is claimed; it is deferred post-implementation.

### 4.1 Pipeline Decomposition (D-side)

| Stage | Cycles | Function |
|-------|--------|----------|
| **M0: Accept + latch** | 1 | Accept `translate_req`; latch the VM context (§2.8); stamp the fence generation |
| **M1: L1 lookup** | 1 | DTLB probe; hit → schedule response; miss → L2 probe |
| **M2: L2 / walk-cache / walker** | variable | L2 hit → refill + respond; L2 miss → MMUTC/walker (§3.5); coalesced waiters attach here |
| **M3: Response send** | 1 | Send `translate_result` (or `dtlb_resp` on the probe leg) |

### 4.2 Latencies

| Event | Latency | Notes |
|-------|---------|-------|
| L1 hit (DTLB) | 1 cycle nominal (`L1HitLat = 1`) | Carried from the landed ITLB's 1-cycle hit (ICache §4.2). The D-side answer is available one cycle after accept. |
| L1 hit (ITLB) | 1 cycle translation; 2-cycle request→response | The I-side translation is issued in C0 and the result lands in C1 (ICache §4.1/§4.2: hit latency 2 cycles request→response). The translation itself is 1 cycle. |
| L2 TLB hit | `L2TLBHitLat = 6` cycles, parameter, starting point | The +6-cycle figure is the Arm Cortex-X925 L2 TLB's published added latency (research report); it is a starting point for this core, not a measured claim. Refill + respond. |
| Walk (single-stage) | Variable | Sum over levels of (MMUTC hit: 0 PL2 reads; MMUTC miss: one PL2 read at `L2_HIT_LAT = 10` at defaults when the line is in PL2, longer on a PL2 miss) + `WalkLevelLat = 2` cycles per level of walker FSM (carried from the landed ITLB `cfg_walk_latency = 2`) + the A/D compare-and-set when required (§3.7). No single taped number: a warm walk cache finishes in the leaf read only. |
| Walk (two-stage) | Variable, worst case 9 dependent reads | Nine dependent table reads is the ruled worst case (Decision 13); each read costs a PL2 access as above, and each level's G translation is served from the MMUTC/L2 when present. |
| Fault | L1-hit latency, or walk latency | A permission fault on an L1 hit answers in the hit latency; a walk fault answers when the walk reaches the faulting level. No MSHR, no fill. |
| Fence | Drain + one sweep cycle | The fence waits for in-scope walks (§3.9 step 2), then one sweep cycle across all four structures. No bound is taped: the drain length is the longest in-scope walk. |

### 4.3 Throughput

| Scenario | Throughput | Notes |
|----------|-----------|-------|
| L1 hits | `DTLBPorts`/cycle D-side; 1/cycle I-side | Pipelined: accept, lookup, and response stages overlap across requests |
| L2 hits | 1/cycle | One shared-L2 probe per cycle; I/D collisions arbitrate round-robin (§3.11 step 3) |
| Walker starts | ≤ `NumWalkers` in flight | One miss per walker; a fifth concurrent miss waits in the miss queue (Decision 3) |
| PL2 PTE reads | Bounded by free MSHRs | The walker stalls at read issue when no MSHR is free (§1.5); it never drops, so walker throughput degrades rather than losing requests |
| Fence in progress | 0 new walks start | Post-fence misses queue (§3.9 step 5); L1 hits continue during a fence — the fence gates walks and fills, not lookups |

### 4.4 Per-Cycle Phase Ordering

```
Cycle N (tick):
  Phase 1: Accept — latch contexts, stamp generations, accept ≤ DTLBPorts D-side + 1 I-side
  Phase 2: L1 lookups — ITLB / DTLB probes in parallel; identity fast path answers here
  Phase 3: L2 / MMUTC probes — one shared-L2 probe, round-robin on collision
  Phase 4: Walker issue — grant free walkers from the miss queue (round-robin I/D);
           issue at most one PL2 read per walker
  Phase 5: PL2 responses — advance walker FSMs; A/D compare-and-set issue
  Phase 6: Fills — L1/L2/MMUTC fills with overlap eviction; waiter fan-out
  Phase 7: Responses — translate_result / itlb_resp send (at most one dtlb_resp/cycle)
  Phase 8: Fence — drain check, then sweep, then fence completion
```

---

## 5. Major Data Flows

### 5.1 L1 Hit Flow

Request accepted (M0) → L1 probe hits (M1) → permission check passes → response sent (M3). The L2, the walk cache, and the walkers are untouched. D-side: `l1_hit = True` on `translate_result`. I-side: `itlb_resp` under the request's `txn_id`.

### 5.2 L2 Hit Flow

Request accepted → L1 miss → L2 probe hits → the entry refills the requesting side's L1 (§3.10) → the request is answered from the refilled entry. One shared-L2 probe, one L1 fill, one response. The walkers are untouched.

### 5.3 Walk Flow (park + refill)

Request accepted → L1 miss → L2 miss → MMUTC consulted per level → walker slot granted (or the miss queues) → PL2 reads per level, MMUTC filled per pointer → leaf found → A/D compare-and-set when required → L1 + L2 + waiter fan-out. Other requests proceed: a request is never blocked by an outstanding walk except through the miss-queue grant order, and L1 hits continue throughout.

### 5.4 Coalesced-Wait Flow

Second miss with the same key and generation attaches to the in-flight walk (§3.6) → no second walker, no second set of PL2 reads → the walk's fill fans out to both waiters, each answered under its own key. If the walk faults, both waiters receive the fault under their own keys.

### 5.5 Two-Stage Walk Flow

Forced request accepted → VS walk starts at the `vsatp` root → each guest table address is translated by a nested G walk (`hgatp` root, MMUTC/L2 consulted for the GPA→PA leaf) → the guest PTE is read from the resulting host PA → at the guest leaf, the GPA is translated by the G-stage leaf → permissions folded → one combined entry filled (L1 native, L2 2M-capped) → one-lookup hit thereafter.

### 5.6 Fault Flow

Permission fault on an L1 hit → fault response in the hit latency, no walk. Walk fault (invalid PTE, reserved combination, misaligned superpage, clear A/D with ADUE = 0, PMA/PMP-violating PTE address) → fault response when the walk reaches the faulting level, no fill, faulting pointer never cached. The requester takes the fault at its normal point (§3.8 step 3).

### 5.7 Bare / M-Mode Flow

Request accepted → latched regime says Bare/M-mode → identity answer (`paddr = vaddr`, full R/W/X) in the L1-hit latency, no array probed, no walker, no fill (§3.2).

### 5.8 Fence Flow

`mmu_fence` accepted → generation increments → in-scope walks drain (out-of-scope walks continue) → one sweep across all four structures → fence completes. Fills landing during the drain are killed by the sweep if in scope. Post-fence misses queue for their own post-sweep walks and never coalesce onto pre-fence walks.

---

## 6. Control FSM States, Transitions and Actions

### 6.1 Walker FSM (per walker slot)

| State | Meaning | Transitions |
|-------|---------|-------------|
| `IDLE` | Slot free | → `LOOKUP` on miss-queue grant |
| `LOOKUP` | MMUTC consulted for the current level | MMUTC hit → `DESCEND` (pointer from cache); MMUTC miss → `READ_PTE` |
| `READ_PTE` | PL2 read issued, awaiting `mmu_pl2_resp` | Resp arrives → `CHECK_PTE`; no MSHR free → stay (stall, never drop) |
| `CHECK_PTE` | PTE validity / reservation / alignment checked | Invalid → `FAULT`; non-leaf → `FILL_PTR` then `DESCEND`; leaf → `UPDATE_AD` |
| `FILL_PTR` | Non-leaf PTE entered into the MMUTC | → `DESCEND` (next level, or the G-stage return for nested walks) |
| `DESCEND` | Level advances; for a two-stage walk, the next guest-table address is handed to the nested G walk | Last level / leaf reached → `UPDATE_AD`; more levels → `LOOKUP` |
| `UPDATE_AD` | A/D compare-and-set issued when required (§3.7) | Bits already set, or ADUE = 0 with bits set → `FILL`; CAS success → `FILL`; CAS mismatch → `READ_PTE` (re-read the leaf); ADUE = 0 with a clear required bit → `FAULT` |
| `FILL` | L1 + L2 fills made, waiters fanned out | → `IDLE` |
| `FAULT` | Fault descriptor composed, no fill made | Response sent under each waiter's own key → `IDLE` |

A walker in `READ_PTE` holds its slot until the PL2 response arrives; there is no timeout and no cancellation. A fence never moves a walker out of its state; it only gates new grants and sweeps after the drain (§3.9).

### 6.2 MMU Test Rows

Each row names its home: the spec section that carries the mechanism, and the ADR decision that ruled it. A row fails if the stimulus does not produce the expected observable.

| Test | Stimulus | Expected | Home |
|------|----------|----------|------|
| `MMU-T01` | Issue a D-side and an I-side miss concurrently | Both are served by the one MMU; the L2 and walker pool are shared, the L1s are separate | §1, ADR 0057 D1 |
| `MMU-T02` | Walk to a 2M leaf, then request a neighbouring 4K page in the same 2M region | Second walk resumes from the cached L1 pointer: one table read | §3.4, D2/D5 |
| `MMU-T03` | Issue 5 concurrent misses with 4 walkers | 4 walk; the 5th waits in the miss queue; nothing is dropped | §2.6, D3 |
| `MMU-T04` | Issue two misses for the same VA + context while the first walks | Second attaches as a waiter; one walk; both answered under their own keys | §3.6, D3/D4 |
| `MMU-T05` | Issue D-side misses only, then I-side misses only | Round-robin grants alternate while both sides are queued; an idle side's turn is skipped | §3.11, D3 |
| `MMU-T06` | Walk to a 2M leaf; request an address in the leaf from the ITLB | ITLB hit on a native 2M entry; match masks the VA by size | §3.1, D6 |
| `MMU-T07` | Walk to a 1G leaf; request an address in the leaf from the DTLB | DTLB hit on a native 1G entry; the L2 holds only the containing 2M unit | §3.3, D6/D18 |
| `MMU-T08` | Change `satp` (same ASID, new root) with no fence; issue a request under the old ASID | Old entries still match — a root change never flushes | §2, D7 |
| `MMU-T09` | `sfence.vma` VA+ASID for an address inside a cached 2M entry | The 2M entry dies (larger covering entry killed); unrelated entries survive | §3.9, D8/D15 |
| `MMU-T10` | `hfence.gvma` VMID-only for a guest's VMID | All combined entries carrying that VMID die at all four structures | §3.9, D8/D13 |
| `MMU-T11` | Issue `mmu_fence` while two walks are in flight; arrange a fill to land during the drain | Fence waits for both walks; the sweep kills the in-scope fill that landed during the drain; fence completes after the sweep | §3.9, D9 |
| `MMU-T12` | Issue a miss for the same VA after the fence mark, while the pre-fence walk is still in flight | Post-fence miss does not attach to the pre-fence walk; it queues for its own post-sweep walk | §3.9, D9 |
| `MMU-T13` | Fill the PL2 MSHRs, then start a walk | Walker stalls at PTE-read issue; no read is dropped; the walk proceeds when an MSHR frees | §1.5, D10 |
| `MMU-T14` | Store to a page whose leaf has A set, D clear, ADUE = 1 | D set by atomic compare-and-set through PL2 before the response; the update is a STORE-class write | §3.7, D11 |
| `MMU-T15` | Same as T14 with ADUE = 0 | Fault response, no A/D update, no fill | §3.7, D11 |
| `MMU-T16` | Walk to a leaf with the `V` bit clear at level 1 | Fault response with the single-stage code; no entry filled in any structure; the faulting pointer not cached | §3.8, D12 |
| `MMU-T17` | Forced two-stage request to a guest VA | One combined VA→PA entry, tagged (ASID, VMID), permissions folded; second request for the same VA hits in one lookup | §3.5, D13 |
| `MMU-T18` | `hfence.vvma` all-ASID, then the same VA under the same VMID | The combined entry is dead (VS fence kills it); a `hfence.gvma` all-VMID likewise kills it | §3.9, D13 |
| `MMU-T19` | Fill a 2M entry, then fill a 4K entry inside its range (same tags) | The 2M entry is evicted by the fill; exactly one entry matches the 4K address afterwards. **Reachability (Q23(a)):** the same-tags inner-fill sequence is unreachable end-to-end on Sv39 request paths — pinned at the fill-helper level, with D15 pinned end-to-end via the reachable different-tag-scope case (§3.10 step 2) | §3.10, D15 |
| `MMU-T20` | Request with `satp.MODE = Bare` | Identity answer, no walk, no fill; a later request with translation on does not hit any cached identity entry | §3.2, D16 |
| `MMU-T21` | Start a walk, then change `satp` mid-walk | The walk completes under the latched root; the fill is tagged with the latched ASID/VMID | §3.11, D17 |
| `MMU-T22` | Walk to a 1G leaf for address X; request 600 distinct 2M units of the same 1G region | The L2 accrues only the units actually requested, one per request; no 512-entry splinter ever materializes | §3.3, D18 |

### 6.3 Reset and Initialization

All four structures start empty (all entries invalid); all walker slots `IDLE`; the miss queue empty; `state_fence_gen = 0`. No entry is pre-filled at reset. `VMIDWidth` / `ASIDWidth` are elaboration constants, not reset state.

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `ITLBSize` | 16 | Number of ITLB entries (landed). Fully associative, true LRU. |
| `DTLBSize` | 64 | Number of DTLB entries. Fully associative, true LRU. |
| `L2TLBSize` | 2048 | Number of L2 TLB entries. 8-way set-associative, PLRU (256 sets). |
| `WalkCacheSize` | 64 | Number of MMUTC entries. Fully associative, true LRU. Judgment starting point (no public size). |
| `NumWalkers` | 4 | Walker pool size. Build-time configuration parameter (Decision 3 amendment). |
| `MissQueueDepth` | ≥ `NumWalkers` (floor; no taped default) | Miss-queue entries. Excess misses wait; never dropped. |
| `DTLBPorts` | 7 | D-side accept bound per cycle (LSQv2 Block §2.3 census, carried not re-derived). |
| `NumMSHRs` | 16 | PL2 MSHR entries shared with the walker (PL2 §2.2 default). |
| `ASIDWidth` | 16 | `satp` bits 59:44. |
| `VMIDWidth` | 14 | `hgatp` VMID field, RV64 (derived: `HGATP64_VMID` bits 53:40; 7 at RV32). |
| `AddrWidth` | 64 | Virtual/physical address width. |
| `PageOffsetWidth` | 12 | Page offset bits (4K pages). |
| `L1HitLat` | 1 | L1 hit latency in cycles, nominal (carried from the landed ITLB). |
| `L2TLBHitLat` | 6 | L2 TLB hit latency in cycles. Starting point from the Arm X925 +6-cycle figure, not a measured claim. |
| `WalkLevelLat` | 2 | Walker FSM cycles per level (carried from the landed ITLB `cfg_walk_latency = 2`). |
| `L2_HIT_LAT` | 10 | PL2 hit latency (PL2 §4.2, carried). Bounds the walker's per-read cost when the PTE line is in PL2. |

---

## 8. Rules

| Rule | Statement | Homes |
|------|-----------|-------|
| **R1 (one MMU)** | One MMU serves both sides; the L2 TLB, the walk cache, and the walker pool are shared; the ITLB and DTLB are separate. | §1, §2, ADR 0057 D1 |
| **R2 (leaf-only L2)** | The L2 holds leaves/blocks only; the MMUTC holds intermediate pointers only and never answers a translation by itself. | §2.3, §2.4, D2 |
| **R3 (walker bound)** | At most `NumWalkers` walks are in flight; excess misses wait; no miss is ever dropped. | §2.5, §2.6, D3 |
| **R4 (both forms)** | The D-side `translate_req` / `translate_result` and the I-side `txn_id`-keyed responses are both preserved over one internal core; coalesced waiters fan out under their own keys. | §1.1–§1.4, §3.6, D4 |
| **R5 (both pointer levels)** | The walk cache fills every pointer the walker reads, root and L1 alike. | §3.4, §3.5, D5 |
| **R6 (native large pages)** | Both L1s store native 2M/1G entries; the match masks the VA by the entry's size. | §2.1, §2.2, §3.1, D6 |
| **R7 (tags)** | Every entry at every level carries ASID + VMID + global; a root change never flushes. | §2, D7 |
| **R8 (fence forms)** | Only the RISC-V fence forms invalidate, applied to all four structures; a walk-cache pointer dies when the fenced address falls inside its covered range. | §1.8, §3.9, D8 |
| **R9 (drain-then-sweep)** | A fence drains in-scope walks, then sweeps once; fills landing during the drain are killed by the sweep; post-fence misses never coalesce onto pre-fence walks. | §3.9, D9 |
| **R10 (PL2 reads)** | Walker PTE reads go through PL2, cacheable, shared MSHRs; the walker stalls when no MSHR is free and never drops. | §1.5, §3.5, D10 |
| **R11 (A/D)** | Leaf-only atomic compare-and-set through PL2 as a STORE-class write; A speculative, D exact; ADUE = 0 faults. | §1.7, §3.7, D11 |
| **R12 (faults as responses)** | Walker faults are responses with the `FaultInfo` descriptor; no fill, no entry; a faulting pointer is never cached. | §3.8, D12 |
| **R13 (combined entry)** | Two-stage walks fill one combined VA→PA entry, permissions folded, killed by both fence forms; worst case nine dependent reads. | §3.5, §3.9, D13 |
| **R14 (parameters)** | All structure sizes are build-time parameters with the §7 defaults; the L1 fully-associative organization is pinned; defaults are starting points, not performance claims. | §2, §7, D14 |
| **R15 (overlap illegal)** | No two valid entries ever match one lookup; a fill evicts every same-scope entry whose range overlaps the new entry's range. | §3.1, §3.10, D15 |
| **R16 (identity)** | Bare / M-mode answers VA as PA on the wire form with no walk, no occupancy, no fill; identity is never cached. | §3.2, D16 |
| **R17 (snapshot)** | The VM context is latched at acceptance; the walk uses the latched context even if the CSR changes mid-walk. | §2.8, §3.11, D17 |
| **R18 (L2 cap)** | The L2 holds 4K and 2M only, indexed uniformly from bits above the 2M offset; a 1G leaf fills the L1s natively and the L2 only with the containing 2M unit, on demand. | §2.3, §3.3, D18 |
| **R19 (unsupported mode)** | An unsupported `satp.MODE` is treated as Bare on the identity path (Q20(a), ruled 2026-11-06). No fault is raised; the case is unreachable through legal CSR writes (`satp` is WARL). | §3.2 |

---

## 9. Appendix — Future Work

Hit-time Svadu CAS — issuing the §3.7 compare-and-set directly from the §3.1 step-4 A/D-fail arm instead of converting the hit to a walk — is a possible future optimization; explicitly out of scope for the Q3-A v1 mechanism (the walk is the single A/D decision locus).
