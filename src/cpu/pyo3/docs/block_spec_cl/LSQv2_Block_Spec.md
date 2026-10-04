# LSQ v2 — Load/Store Queue Block Specification (CL Model)

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md) — LSQ is a datapath sibling of IEW (ADR 0007)
> **Top spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs:** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/lsq.hh`, `src/cpu/o3/lsq.cc`, `src/cpu/o3/lsq_unit.hh`, `src/cpu/o3/lsq_unit.cc`
> **XiangShan reference:** kunminghu-v3 `mem/lsqueue/` (VirtualLoadQueue / LoadQueueRAR / LoadQueueRAW / LoadQueueReplay / NewStoreQueue / VirtualStoreQueue / LoadQueueData / FreeList), `mem/pipeline/` (NewLoadUnit / NewStoreUnit / StdExeUnit / VStdExeUnit), `mem/mdp/StoreSet.scala` — behavior source: [xiangshan-lsq-spec.md](../top_spec/xiangshan-lsq-spec.md)
> **Implementation:** `pymtl3/o3/lsq_v2/` (Next-State Pattern, 5-layer CL; one file per sub-block spec)
> **ADRs carried:** [0005](../superpowers/o3_execute/adr/0005-split-access-tlb.md) (split fragments), [0007](../superpowers/o3_execute/adr/0007-iew-control-datapath-split.md), [0010](../superpowers/o3_execute/adr/0010-commit-pop-by-position.md) (retire_pos), [0013](../superpowers/o3_execute/adr/0013-full-tlbi-controller.md), [0017](../superpowers/o3_execute/adr/0017-storeset-training.md), [0018](../superpowers/o3_execute/adr/0018-cbo-as-store.md), [0020](../superpowers/o3_execute/adr/0020-lsq-owns-re-execution.md), [0022](../superpowers/o3_execute/adr/0022-tag-encoding.md), [0024](../superpowers/o3_execute/adr/0024-lsq-refactor.md), [0027](../superpowers/o3_execute/adr/0027-sta-std-split.md), [0033](../superpowers/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md), [0035](../superpowers/o3_execute/adr/0035-lfst-lifetime.md), [0039](../superpowers/o3_execute/adr/0039-fault-descriptors.md), [0041](../superpowers/o3_execute/adr/0041-sq-barrier-placeholders.md), [0042](../superpowers/o3_execute/adr/0042-sre-epochs.md) (anchor law)
> **Superseded by this spec:** ADR 0016 (blanket `possible_load_violation` — replaced by LoadQueueRAR), the 2026-08-27 "SC never forwards" decision (V2-F1), `LSQ_Block_Spec.md` at cutover
> **New ADRs required (file at implementation, per plan-set §5):** LSQ-v2 from-scratch TDD rebuild + hard cutover; per-flow vector allocation (`numLsElem = flowNum`); merge buffer; memoryType E2/E3; RAR + snoop/release E1; ADR 0035 addendum (`clear_lfst` gating)

The LSQ v2 is the Phase B2 memory-access datapath block: it maintains program order for all memory operations while letting loads execute speculatively and out of order, adds vector memory support (uops → flows → accesses), and plumbs a 5-value `memoryType` from the DTLB response through to the D-Cache PA access. It is a clean-room rebuild of v1 (XiangShan sub-queue architecture, `pymtl3/o3/lsq_v2/`), keeping the v1 **external interface frozen** except for the approved extensions E1–E4 (§3.2–§3.5). **Self-contained:** every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs it maps (§4); a reader needs no v1 spec and no XiangShan source.

> **Architectural context (plan-set 2026-10-02, R1–R9):**
>
> - **From-scratch rebuild, hard cutover, no v1 fallback (R3/R5).** v1 code and specs live untouched until cutover (Batch 8); the IEW instantiation is then swapped and v1 is deleted. The only rollback is git.
> - **One LSQ entry per flow; `numLsElem = flowNum` (R5/V5).** XiangShan's *designed* allocation, not its shipped degenerate `numLsElem = 1`. Dispatch reserves `[start, start+numLsElem)` atomically; redirect cancels whole ranges. **Deliberate deviation from the shipped XiangShan value — do not "fix" back.**
> - **All flow-count and width constants derive from VLEN (V6).** EEW set {8, 16, 32, 64}; flow ceiling `VLEN/8`. XiangShan's hardcoded `maxFlowNum = 16` is NOT copied.
> - **XiangShan queue sizes adopted verbatim (V13):** VLQ 120 / RAR 96 / RAW 56 / LRQ 120 / VSQ 128 virtual / PSQ 64 physical; a scaled-down parity config is mandatory (§2.4).
> - **No Sbuffer in the LSQ (R3/V4); no O3↔PL2 wiring in v2 (R4/V4).** The drain interface goes direct to `dcache_store_pa_req` (testbench-served today, PL2 later) and carries `memoryType`.
> - **No LoadQueueUncache in v2 (R9/I11):** NC/MMIO requests take the normal pipeline (L1 probe skipped per §5) and replay through the LRQ; no MMIO ROB-head ordering, no bus side-effect modelling.
> - **Vector uop split belongs to decode+rename (V9); the LSQ consumes VLEN-sized uops and owns the flows inside them.** The hand-off contract is §3.5(a); decode/rename work (Batch VEC-D) proceeds in parallel against that frozen contract (V14).

---

## 0. Concepts and Invariants (normative)

| Concept | Definition |
|---------|------------|
| **Flow** | One memory access inside one vector uop: one address + one byte mask + one D-Cache access. Bytes land at byte offset `elemIdxInsideVd`/`reg_offset` inside the destination (loads) or source (stores) vector register. A scalar instruction is one flow. |
| **Uop (vector)** | One VLEN-sized chunk of a vector instruction, produced by decode (LMUL/nf/EEW:SEW splitting). Carries `numLsElem` = its flow count. |
| `numLsElem` | Entries this uop reserves: `flowNum` consecutive LQ entries (loads) / `flowNum` physical PSQ slots (stores). Scalar = 1. Width `NumLsElemW` = `ceil(log2(MaxFlowNum)) + 1` (§2). |
| `ldWbPtr` | VLQ dequeue pointer = the oldest not-yet-completed load. The program-order reference point for RAR's younger-than filter and LRQ's oldest-first selection. |
| `released` | RAR per-entry flag: the line this load read has left L1 (external snoop or own eviction — same E1 signal). |
| `memoryType` | 3-bit 5-value memory classification (§5), produced by the DTLB response (PMA table + PTE PBMT) and carried to the L1 probe decision and the D-Cache PA access. |
| **Merge-buffer slot** | Per-vector-load-uop gather record (maxFlowNum flow records + per-element valid bitmap) that emits ONE whole-register `vldout` write on completion. |
| `reqNum` | PSQ physical slots consumed by one VSQ virtual entry (scalar/barrier = 1; vector = `numLsElem`). |
| `canWB` | PSQ post-commit write eligibility. Its ONLY setter is the commit walk (`commit_stores`); `squash ∩ canWB = ∅` always. |
| **Range** | The consecutive LSQ index interval `[lsqIdxStart, lsqIdxEnd)` allocated to one vector uop. Canceled only as a whole. |

- **I1 (per-flow allocation)** — one LSQ entry per flow; dispatch reserves the range atomically (all-or-nothing); redirect cancels whole ranges, never a suffix. *Check:* VLQ/VSQ allocation counters are range-arithmetic; a cancel event either clears every entry of the range or none; TB asserts range integrity after every redirect.
- **I2 (VLEN derivation)** — every flow-count/width constant is a formula over §2 parameters; no spec or code contains a bare numeric capacity. *Check:* grep audit — the only numeric literals are in §2 tables and the scaled-down config.
- **I3 (memoryType)** — the 5-value encoding, PMA+PBMT semantics and the probe-skip rule live in §5; uncached/device never initiates an L1 probe; the type travels on the D-Cache PA access (E2/E3). *Check:* TB responder asserts the type on every PA request and asserts zero `VAProbeReq` while `isCacheable == false`.
- **I4 (post-commit drain)** — no store leaves the LSQ before commit; `squash ∩ canWB = ∅`. *Check:* PSQ asserts `canWB` set only by the commit walk; squash handler skips `canWB` entries.
- **I5 (one call per interface per cycle)** — multi-entry payloads, never repeated calls. *Check:* per-port call counters in block tests.
- **I6 (determinism)** — det=1 (`PYMTL3_DETERMINISTIC_SCHED=1`) for every test any spec names; nothing compared uses id()-based scheduling.
- **I7 (v1 delta)** — every sub-block spec §7 names the v1 spec section or code mechanism it replaces.
- **I8 (red tests first)** — every sub-block spec §6 names real test files under `pymtl3/o3-block-tests/LSQv2_<Block>/`; a spec without red tests is drafted, not authored.
- **I9 (vector boundary)** — mask (`vma`) + tail (`vta`) + `vstart` + full first-fault are IN; anything beyond is §5 out-of-scope in the vector specs.
- **I10 (no Sbuffer)** — the drain interface just carries memoryType; LSQ-internal write buffering does not exist.
- **I11 (no Uncache queue)** — NC/MMIO requests take the normal pipeline (probe skipped per §5) and replay through the LRQ; no MMIO ROB-head ordering; no bus side-effect modelling (TB-served memory). Revisit only with O3↔PL2 integration.
- **I12 (LRQ non-blocking)** — LRQ enqueue is always ready; a load that holds an LQ entry can always enter the LRQ (capacity = VLQ capacity). *Check:* LRQ free-list overflow is a hard raise, never back-pressure.
- **I13 (train/lookup index identity, ADR 0042 anchor law)** — every violation redirect carries `rob_idx` + `sre_id` of the boundary load; identity anchors are commit-cancellable via SRE epochs.
- **I14 (older-result preservation, RAR)** — an RAR flush preserves the older load's result and squashes everything strictly younger (`flushAfter`); a RAW nuke squashes from the violating load inclusive. The two flavors are distinguished on `violation_signal` (§3.2).

---

## 1. Scope and Role

**In scope:** scalar load/store execute (translate → probe → forward → D-Cache), vector load/store (uop accept → per-flow allocation → flow issue → merge → `vldout`), RAW/RAR violation detection and repair, replay scheduling (LRQ), store commit + in-order post-commit drain, StoreSet prediction/training (strict mode), memoryType classification and propagation, LR/SC and AMO ordering per v1 (LQ+SQ pair, ADR 0024 D3), misaligned two-fragment accesses (ADR 0005), CBO-as-store (ADR 0018), barrier placeholders (ADR 0041), TLBI stale-translation handling (ADR 0013), snoop/release (E1).

**Out of scope (each with the owner or the re-entry trigger):**

| Excluded | Reason / owner |
|---|---|
| Sbuffer (write buffering, line merging, forceWrite) | PL2 (`pymtl3/pl2_cache.py`), future work. Future consequence (document, not build): once PL2 buffers writes, "all stores left the LSQ" stops being sufficient for a fence — Commit's `has_stores_to_wb` gate must also see PL2 buffer empty. |
| O3↔PL2 wiring | Deferred (R4/V4). The three memory interfaces stay testbench-served. |
| LoadQueueUncache | None in v2 (I11). |
| MMIO ROB-head ordering, bus side effects | TB-served memory; revisit with O3↔PL2. |
| `HybridUnit` | XiangShan disables it (`require(HyuCnt == 0)`). |
| WPU way prediction, LWT, LVP/LAP, memory rename | Off/absent in v3; no consumers. |
| LRQ cooldown (16c) and special mode (2048c) | CL replay polls next cycle; no port starvation to escape (plan §0.2.3). |
| 13-cause replay vector, `C_DM`/`C_BC`/`C_DR` | No MSHR/bank model. The v2 cause set is §3 of the LRQ spec. |
| AtomicsUnit bypass path | v1 AMO = LQ+SQ pair (ADR 0024 D3) is kept. |
| CBO state machines beyond store-as-CBO | ADR 0018 stays; no line-state modelling. |
| PMP | Not modelled; the PMA table (§5) is the only attribute source. |
| NC write-combining (8 B window) | Bus-side feature; the TB responder is the bus. |

---

## 2. Parameters and Configuration (the folded config spec — single source of every constant)

No `LSQv2_*` spec may define a local capacity/width constant; all reference this section. Widths are symbolic (`ceil(log2(N))` etc.); the numeric defaults below are the **parity configuration** (V13).

### 2.1 Vector geometry (V6)

| Parameter | Default | Formula / constraint |
|---|---|---|
| `VLEN` | 128 | Vector register width. Must equal `VecDataWidth` of the register file. |
| `EEW` set | {8, 16, 32, 64} | Supported element widths. `SEW` ∈ same set. |
| `VLENB` | `VLEN/8` | Bytes per uop chunk (16 at VLEN=128). |
| `MaxFlowNum` | `VLEN/8` | Flow ceiling per uop (EEW_min = 8): 16 / 32 / 64 at VLEN = 128 / 256 / 512. Never hardcoded. |
| `NumLsElemW` | `ceil(log2(MaxFlowNum)) + 1` | Width of `numLsElem` (5 bits at VLEN=128). |
| `ElemIdxW` | `ceil(log2(MaxFlowNum))` | Width of `elemIdx` / `elemIdxInsideVd`. |
| `ByteMaskW` | `VLENB` | Byte-mask width (16 at VLEN=128). |
| `ElemDataW` | 64 | Max bytes per store flow = 8 (`≤ 64 bit/flow`, V12 — frozen `StoreToDCacheReq.data` width). |

### 2.2 Queue capacities (V13 — XiangShan values verbatim)

| Structure | Parameter | Parity | Scaled-down (§2.4) | Organization |
|---|---|---|---|---|
| VirtualLoadQueue | `VLQSize` | 120 | 24 | strict FIFO; vector range = `numLsElem` consecutive entries |
| LoadQueueRAR | `RARSize` | 96 | 24 | FreeList + 16-bit hashed partial-PA CAM |
| LoadQueueRAW | `RAWSize` | 56 | 12 | FreeList + 24-bit partial-PA CAM + mask CAM |
| LoadQueueReplay | `LRQSize` | **= `VLQSize`** | 24 | FreeList; **invariant: `LRQSize == VLQSize`** (I12) |
| VirtualStoreQueue | `VSQSize` | 128 | 32 | FIFO of virtual entries; `StoreQueueMultiple = 2` |
| PhysicalStoreQueue | `PSQSize` | 64 | 16 | circular physical slots; **`VSQSize == PSQSize × StoreQueueMultiple`** |
| MergeBuffer | `MergeBufferSize` | 16 | 8 | one slot per in-flight vector load uop (V7); slot holds `MaxFlowNum` flow records |

### 2.3 Ports (v1 scalar values carried unchanged; vector ports are new, V10)

| Parameter | Default | Meaning |
|---|---|---|
| `LoadPorts` | 3 | scalar load execute accept slots/cycle |
| `storeAddrPorts` | 2 | scalar STA accept slots/cycle |
| `storeDataPorts` | 2 | scalar STD accept slots/cycle |
| `LoadInsertPorts` / `StoreInsertPorts` | 4 / 4 | dispatch insert slots/cycle/thread |
| `DependentBroadcastWidth` | 4 | dependents-broadcast rate limit |
| `DcacheReadPorts` | 3 | load PA-read width |
| `DcacheWritePorts` | 1 | store PA-write width; per-thread `storesInFlight ≤ DcacheWritePorts` |
| `DTLBPorts` | 5 | shared DTLB service width; upper bound `LoadPorts + storeAddrPorts` |
| `ResponseBufferDepth` | 3 | D-Cache response FIFO depth |
| `NumFUs_Mem` | `LoadPorts + storeAddrPorts` = 5 | AGU count (scalar) |
| `VLoadPorts` | 1 | vector load uops accepted/cycle (uop-granular, not flows) |
| `VStoreAddrPorts` | 1 | vector STA uops accepted/cycle |
| `VStoreDataPorts` | 1 | vector STD flows delivered/cycle (flow-granular) |
| `FlowIssueRate` | 1 | flows issued into the load pipeline per cycle inside one uop (tunable knob; serialized within the uop at 1) |

### 2.4 Scaled-down parity configuration (mandatory, risk 1b)

`MinimalLsqV2Config`: `VLQSize=24, RARSize=24, RAWSize=12, LRQSize=24, PSQSize=16, VSQSize=32, MergeBufferSize=8`, everything else unchanged. The parity suite (§7) runs under BOTH configs; a v2 win must hold in the scaled config too (XiangShan-sized queues can mask regressions by capacity alone).

### 2.5 PMA injection surface (V11)

`PMA_REGIONS`: a construction-time / testbench-injected ordered list of `{base, size, is_device_region, cacheable}` entries (last match wins; the default table covers all of physical memory as cacheable Memory). Each test declares its own device/NC ranges. Consumed only by the classification function (§5). Out of scope: PMP, `memBackTypeMM` as a separate signal (folded into `is_device_region`), YAML/CSR reconfiguration at runtime.

### 2.6 Validation constraints (machine-checkable)

- `LRQSize == VLQSize` (I12) — else the always-ready enqueue is unsound.
- `VSQSize == PSQSize × StoreQueueMultiple` — else the snapshot pointer arithmetic breaks.
- `MaxFlowNum == VLEN / 8` and `NumLsElemW == ceil(log2(MaxFlowNum)) + 1` — config sweep asserts.
- `VLQSize ≥ MaxFlowNum` (a maximal uop must fit without wrapping the reservation window) and `PSQSize ≥ MaxFlowNum`.
- `DTLBPorts ≤ LoadPorts + storeAddrPorts`; `ResponseBufferDepth ≥ 1`.
- `StoreQueueMultiple ≥ 1`; `CommitWidth ≥ StoreQueueMultiple` is NOT required (v2 has no `preCommitRelease` — see VSQ spec §5).

---

## 3. External Interface Contract (the folded interface contract)

**Frozen v1 surfaces stay callable by unchanged callers.** Internal LSQ interfaces (`forward_query`, violation push/check, dependents broadcast, pointer/FreeList shapes) are free — not part of the contract. Authority order: plan-set R9 > spec-set S3 > this §2/§3/§5 > sub-block specs.

Notation: `LQIdxW = ceil(log2(VLQSize))`, `SQIdxW = ceil(log2(VSQSize))`, `TidW = ceil(log2(MaxThreads))`, `ReqTagW = ceil(log2(max(VLQSize, VSQSize))) + 2` (ADR 0022 `[is_sq:1][is_frag1:1][idx:N]`).

### 3.1 Frozen v1 ports (signatures unchanged; per-cycle call bounds)

| Port | Dir | Transport | Signature (condensed) | Bound |
|---|---|---|---|---|
| `insert_load` | in | CalleeIfcCL | `(seqnum, tid, pc, strictly_ordered, is_atomic, mem_size, is_lr, is_data_prefetch, dest_phys_reg, is_signed, is_acquire, sq_idx, force_virt, rob_idx, alloc_no, dispatch_slot, sre_id) → lq_idx` | `LoadInsertPorts`/cycle/thread |
| `insert_store` | in | CalleeIfcCL | `(seqnum, tid, pc, is_atomic, mem_size, is_sc, is_fence_store, cache_maintenance, cbo_type, is_release, barrier, dest_phys_reg, amo_op, force_virt, rob_idx, alloc_no, dispatch_slot) → sq_idx` | `StoreInsertPorts`/cycle/thread |
| `execute_load` | in | CalleeIfcCL | `(lq_idx, vaddr, tid, squashed, predicated, cluster_id, iq_local_id)` | `LoadPorts`/cycle |
| `execute_store_addr` | in | CalleeIfcCL | `(sq_idx, vaddr, tid, squashed, cluster_id, iq_local_id)` | `storeAddrPorts`/cycle |
| `execute_store_data` | in | CalleeIfcCL | `(sq_idx, data, tid, squashed)` | `storeDataPorts`/cycle (scalar); `VStoreDataPorts`/cycle (vector flows, E4c) |
| `commit_loads` / `commit_stores` | in | CalleeIfcCL | `(tid, youngest_seqnum, retire_pos)` | 1/cycle/thread |
| `nonSpecInstReady` | in | CalleeIfcCL | `(rob_idx)` | 1/cycle |
| `ic_squash` | in | CalleeIfcCL | `(squashed_num, tid=0, boundary_pos=None)` | 1/cycle |
| `violation_ack` | in | CalleeIfcCL | `(tid)` | 1/cycle |
| `tlbi_inv` | in | CalleeIfcCL | `(tid)` | 1/cycle |
| `dcache_load_resp` / `dcache_store_resp` / `dcache_va_probe_resp` | in | CalleeIfcCL | `LoadDCacheResp(idx, is_frag1, data, fault)` / `StoreDCacheResp(idx, is_frag1, fault)` / `VAProbeResp(tag, hit, data)` | ≥ port width, FIFO'd |
| `lsq_execute_resp` | out | CallerIfcCL | bundle `LSQExecuteRespBundle` (`create_load(...)`, store/AMO/SC variants; **+ `create_vec_load(...)` per E4b**) | ≤ completions/cycle |
| `violation_signal` | out | CallerIfcCL | `(tid, load_seq, load_pc, load_rob_idx, load_sre_id, kind)` — `kind` added by E1 (§3.2) | 1/cycle (sticky+ack) |
| `translate_req` | out | CallerIfcCL | `(tag, vaddr, tid, is_load, force_virt)` — three-way shared | ≤ `DTLBPorts`/cycle |
| `dcache_load_pa_req` | out | CallerIfcCL | `LoadToDCacheReq(phys_addr, size, idx, is_frag1, memory_type)` — `memory_type` added by E3 | ≤ `DcacheReadPorts`/cycle |
| `dcache_store_pa_req` | out | CallerIfcCL | `StoreToDCacheReq(phys_addr, size, data, cbo_type, idx, is_frag1, memory_type)` — E3 | ≤ `DcacheWritePorts`/cycle |
| `dcache_va_probe_req` / `dcache_va_probe_pa` | out | CallerIfcCL | `VAProbeReq(tag, vaddr, memory_type)` / `VAProbePA(tag, paddr, memory_type)` — E3 | probe group width |
| `fu_real_complete` / `fu_early_complete` / `fu_nack` | out | CallerIfcCL | `(cluster_id, iq_local_id[, seqnum])` | per completion site (ADR 0033) |
| `sb_setReg` | out | CallerIfcCL | `(dest_phys_reg)`; vector dests use the vector-scoreboard variant (E4b) | per completion |
| `tlbi_sync_comp` | out | CallerIfcCL | `(tid)` | 1/cycle |
| `snoop_resp` | out | combinational | same-cycle ack of `snoop_inv` | 1/cycle |
| `bc_contribution` | out | CallerIfcCL (backward bus) | fills `bc_free_lq_entries[tid]`, `bc_free_sq_entries[tid]`, `bc_iew_has_stores_to_wb` | every cycle |
| Status reads | out | combinational | `free_lq_entries[tid]`, `free_sq_entries[tid]`, `has_stores_to_wb[tid]`, `update_next_cycle` | — |

Frozens inherited verbatim from v1 (ADR 0003 sticky+ack violation handshake; ADR 0010 `retire_pos` pops; ADR 0022 tag scheme; ADR 0024 dispatch-time combinational index return; ADR 0033 `fu_real_complete`/`sb_setReg`/`fu_early_complete`/`fu_nack`; ADR 0039 `FaultInfo` descriptors; ADR 0041 barrier placeholders; ADR 0042 `sre_id`). `violation_ack`/`ic_squash`/`nonSpecInstReady` semantics unchanged. The v1 dead interfaces stay dead (`ic_drain`, `fence_complete`, `squash_complete`, `ldstq_count`, `ro_inst_executed`).

### 3.2 E1 — snoop/release (RAR)

`snoop_inv(addr, is_resp)` keeps the v1 call surface but its **semantics are replaced**: the line address routes to LoadQueueRAR, which sets `released` on every entry whose hashed key matches (the involuntary source — external snoop — and the voluntary source — own eviction — are the same signal; the TB release injector is the producer until PL2 exists). The v1 blanket `possible_load_violation` + re-exec path is **removed** (supersedes ADR 0016). The repair is XiangShan's: the RAR check finds a younger released match ⇒ `violation_signal(..., kind='rar_flush_after')` — **`flushAfter` from the older (violating) load's own PC: the older load's result is preserved, everything strictly younger is squashed** (I14). `kind` defaults to `'raw_nuke'` (v1 semantics: squash from the named load inclusive) so unchanged RAW callers see no difference.

### 3.3 E2 — `memoryType` in the DTLB response

`translate_result` gains `memory_type`: `(tag, paddr, fault, l1_hit, l1_data, memory_type)`. The producer is the PMA+PBMT classifier (§5), executed in the DTLB/TB responder at translation time. `memory_type` is valid whenever `fault` is None. The DTLB-side field and skip mechanics are an **addendum to v1 `DTLBProbeCL_SubBlock_Spec.md`** (not an LSQv2 file); classification semantics are owned here (§5).

### 3.4 E3 — `memoryType` on the L1 probe and the D-Cache PA access

`VAProbeReq`/`VAProbePA` and `LoadToDCacheReq`/`StoreToDCacheReq` carry `memory_type`. **Uncached/device (`isCacheable == false`) never initiates an L1 probe** — the probe is skipped entirely and the access goes straight to the PA channel (probe-skip decision owned by LoadUnit; see §5 slice table). The type is observable at the TB responder on every PA request. **Cross stores carry per-fragment types** (F-62): the two PA requests of a `cross` slot ride the slot's `memory_type` (frag0) and `memory_type2` (frag1) — the STA head/tail passes' two E2 classifications are both preserved into the slot (PSQ §1/§3.5).

### 3.5 E4 — vector access + writeback

**(a) The uop hand-off contract** (decode/rename → LSQ; V9/V14; consumed by VectorLSQ). At dispatch, `insert_load`/`insert_store` are called with a `VecLSQUop` payload (vector variants; scalar calls omit it):

```
VecLSQUop:
  isvec: bool                       # vector uop (scalar calls do not carry the payload)
  numLsElem: int                    # flow count of THIS uop (rename-computed)
  vl, vstart: int                   # element count / start element (vstart ≤ vl ≤ VLMAX)
  sew, lmul, eew: int               # SEW, LMUL (1/2/4/8 and fractions), EEW ∈ {8,16,32,64}
  nf: int                           # segment field count − 1 (0 = non-segment), 0..7
  uopIdx: int                       # uop sequence within the instruction
  vecMode: enum                     # UNIT_STRIDE | UNIT_STRIDE_WHOLE | STRIDED | INDEXED | SEGMENT
  stride: int                       # byte stride (STRIDED); 0 otherwise
  vma, vta: bool                    # mask-aggressive / tail-aggressive policy bits
  fof: bool                         # unit-stride fault-only-first (V16)
  sext: bool                        # widening-load extension: 0=zero, 1=sign (moot when EEW == SEW)
  lsqIdxStart, lsqIdxEnd: int       # rename-reserved range echo [start, start+numLsElem)
```

What the LSQ may assume (assertions fire on violation — these are the contract):
1. `numLsElem == flowNum(uop)` per the VectorLSQ spec §2 formula (`VLEN/EEW` flows for element uops; the whole-chunk unit-stride uop is `VLENB/8` 8 B slice flows — Q-10 §8.4; segment uops enumerate `(field, elem)` pairs), capped by `vl`-derived participation.
2. `lsqIdxEnd − lsqIdxStart == numLsElem`, and the range the LSQ actually allocates equals the echo (rename and LSQ pointers agree — the two-stage allocation of XS §4.2).
3. Uops of one instruction carry consecutive `uopIdx` and non-overlapping ranges in program order.
4. `vstart ≤ vl`, `vl ≤ LMUL × VLEN/SEW` (VLMAX of the uop).

The LSQ owns everything INSIDE the uop: flow addressing, per-flow entries, forward/RAW/RAR per flow, replay, merge, `vldout`. Decode/rename own the split (V9). Range reservation is atomic (all-or-nothing, I1); redirect cancels whole ranges; per-uop completion is tracked across the per-flow entries (VLQ spec §2).

**(b) The `vldout` writeback channel.** The `lsq_execute_resp` bundle gains `create_vec_load(seqnum, tid, dest_vec_reg, data, squashed=False, fault_info=None, vl_new=None)` — ONE per vector load uop, fired by the MergeBuffer when the uop completes (whole-register write after mask/tail/`vstart` policy). `vl_new` is the V16 first-fault truncation echo (`None` on normal completion; MergeBuffer §3.4). `data` is `VLEN` bits. `fu_real_complete` and the vector-scoreboard ready-bit set fire the same cycle (ADR 0033 §10 shape); the PhysRegFile value write stays with WriteBack at N+1.

**(c) The VStd store-data producer.** Vector store data is delivered through the frozen `execute_store_data` port — **once per flow, ≤ 64 bit per flow** (V12; bounded by `ElemDataW`, no change to `StoreToDCacheReq.data`). The producer is the VStd execution unit (folded into the StoreUnit spec §3), which reads the source vector register and pushes each active flow's element bytes to its PSQ slot (`sq_idx` = the flow's physical slot). Flow-readiness is broadcast internally (`stDataReadyVec`-equivalent, VectorLSQ spec §1). A replayed flow does not re-deliver stale data.

### 3.6 Free (internal) interfaces

`forward_query`, violation push/check, dependents broadcast, all queue-internal pointer and FreeList shapes, the LoadUnit/StoreUnit stage handshakes, merge-buffer record format, readiness vectors. These may change without an ADR as long as sub-block specs are updated in the same batch.

### 3.7 Authority order and future consequences

Authority: plan-set R9 > spec-set S3 > this block spec > sub-block specs; deviations go to the plan-set §7 first. **Not built in v2, recorded as future consequences:** (i) PL2 buffer-empty fence visibility — when PL2 buffers writes, `has_stores_to_wb` must additionally see PL2 empty; (ii) O3↔PL2 wiring (the three memory interfaces move from TB-served to PL2-served, signatures unchanged per E3); (iii) a real snoop producer replaces the TB release injector on the same E1 port.

---

## 4. Sub-block Map

| # | Spec (same directory) | One-line role |
|---|---|---|
| 3 | [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) | top-level wiring; sole owner of the external ports (§3); dispatch/squash/commit fan-out; status aggregation |
| 4 | [LSQv2_LQSupport_SubBlock_Spec.md](LSQv2_LQSupport_SubBlock_Spec.md) | shared parts: FreeList, `LqPAddrModule` hash CAM (RAR/RAW keys), `LqMaskModule`, the three match kinds |
| 5 | [LSQv2_VirtualLoadQueue_SubBlock_Spec.md](LSQv2_VirtualLoadQueue_SubBlock_Spec.md) | load order ledger; range alloc; `ldWbPtr`; program-order dequeue; whole-range cancel |
| 6 | [LSQv2_LoadQueueRAR_SubBlock_Spec.md](LSQv2_LoadQueueRAR_SubBlock_Spec.md) | release marking (E1) + RAR violation check + `flushAfter` repair |
| 7 | [LSQv2_LoadQueueRAW_SubBlock_Spec.md](LSQv2_LoadQueueRAW_SubBlock_Spec.md) | registration-based RAW detection; oldest-wins nuke; MDP training |
| 8 | [LSQv2_LoadQueueReplay_SubBlock_Spec.md](LSQv2_LoadQueueReplay_SubBlock_Spec.md) | the retry scheduler; cause set + priority; `vecReplay` fields |
| 9 | [LSQv2_VirtualStoreQueue_SubBlock_Spec.md](LSQv2_VirtualStoreQueue_SubBlock_Spec.md) | store order ledger; `reqNum` slots/entry; barrier placeholders (ADR 0041); snapshot recovery |
| 10 | [LSQv2_PhysicalStoreQueue_SubBlock_Spec.md](LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) | store body + forwarding (incl. issued-SC, V2-F1) + post-commit drain (no Sbuffer) |
| 11 | [LSQv2_LoadUnit_SubBlock_Spec.md](LSQv2_LoadUnit_SubBlock_Spec.md) | the s0–s3 load pipeline; probe-skip slice; completion decision table |
| 12 | [LSQv2_StoreUnit_SubBlock_Spec.md](LSQv2_StoreUnit_SubBlock_Spec.md) | STA/STD pipeline (ADR 0027); memoryType recorded at STA; VStd folded in (V12) |
| 13 | [LSQv2_VectorLSQ_SubBlock_Spec.md](LSQv2_VectorLSQ_SubBlock_Spec.md) | uop → flows → accesses; all four addressing modes (V8); readiness broadcasts |
| 14 | [LSQv2_MergeBuffer_SubBlock_Spec.md](LSQv2_MergeBuffer_SubBlock_Spec.md) | the gather stage (V7/V15/V16): per-element bitmap, mask/tail/`vstart`, first-fault |
| 15 | [LSQv2_StoreSetCL_SubBlock_Spec.md](LSQv2_StoreSetCL_SubBlock_Spec.md) | MDP: strict mode (V2-F4), `clear_lfst` fix (V2-F3), LFST wakeup → LRQ `C_MA` |
| 2 | [LSQv2_TestbenchInjection_Spec.md](LSQv2_TestbenchInjection_Spec.md) | harness obligations: RAR release injector, PMA injection, vector uop stub, responder assertions |

Code: one `pymtl3/o3/lsq_v2/<snake_case>_cl.py` per sub-block spec, same `<Block>` name. Tests: `pymtl3/o3-block-tests/LSQv2_<Block>/`. Test plans: `docs/block_testplan/LSQv2_<Block>_Test_Plan.md`.

---

## 5. memoryType (functionality — the folded classifier)

**This section is the single authority for the encoding, classification and probe-skip.** Sub-block specs own only their slice (table below) and reference this section; none restates the encoding.

### 5.1 Encoding (3 bits, 5 values — XS §10.2)

| Code | Name | Region | Cacheability | Memory order |
|---|---|---|---|---|
| `b000` | `cacheable` | Memory | Cacheable | RVWMO weak |
| `b001` | `memoryPbmtNc` | Memory | Non-cacheable (PBMT=NC, write-through) | RVWMO weak |
| `b010` | `memoryPbmtIo` | Memory | Non-cacheable (PBMT=IO) | I/O strong |
| `b101` | `devicePbmtNc` | Device | Non-cacheable | RVWMO weak |
| `b111` | `deviceIo` | Device | Non-cacheable | I/O strong |

Derived predicates: `isDeviceRegion = bit2`; `isMMIO = bit1`; `isPbmtNC = bit0 ∧ ¬bit1`; **`isCacheable = ¬bit0 ∧ ¬bit1`** (only `b000`).

### 5.2 Classification (PMA + PBMT; V3/V11)

`classify(paddr, pbmt)` with `pbmt ∈ {PMA(00), NC(01), IO(10)}` from the PTE (Svpbmt; carried in the DTLB response path):

```text
pma = PMA_REGIONS.lookup(paddr)        # (is_device_region, cacheable) — §2.5
if pbmt == NC: return devicePbmtNc if pma.is_device_region else memoryPbmtNc
if pbmt == IO: return deviceIo        if pma.is_device_region else memoryPbmtIo
# pbmt == PMA: the table decides
if pma.is_device_region: return deviceIo
return cacheable if pma.cacheable else memoryPbmtIo
```

**Precedence: PBMT ≠ 0 overrides PMA** (documented foot-gun, XS §10.4: mapping physical I/O as PBMT=NC enables speculation but weakens ordering — legal, not recommended). PMA-non-cacheable Memory maps to `memoryPbmtIo` (matches XS `resp.mmio = !cfg.c`).

### 5.3 Propagation and the per-spec slices

```text
DTLB resp (E2, classify() runs there) → load/store entry fields →
  probe decision (LoadUnit: skip if ¬isCacheable) → PA access carries the type (E3)
```

| Owner | Slice |
|---|---|
| `DTLBProbeCL` (v1 addendum, not an LSQv2 file) | the E2 field on `translate_result`; the responder-side classify() call; probe-skip mechanics |
| [LSQv2_LoadUnit](LSQv2_LoadUnit_SubBlock_Spec.md) | probe-skip decision (`isCacheable == false` ⇒ **zero** `VAProbeReq`); `memory_type` on `LoadToDCacheReq` |
| [LSQv2_StoreUnit](LSQv2_StoreUnit_SubBlock_Spec.md) | records `memoryType` at STA (s1 — it arrives with `translate_result`, E2) before the RAW query |
| [LSQv2_PhysicalStoreQueue](LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) | the entry field; `memory_type` on `StoreToDCacheReq` |
| RAR (indirect) | NC/device loads are exempt from release tracking (`released` preset — LoadQueueRAR spec §1) |

Out of scope here: PMP, NC write-combining (8 B window), `memBackTypeMM` as a separate wire, runtime PMA reconfiguration.

---

## 6. End-to-end Flows

Each flow names its owning spec; cycle annotations are typical (CL, det=1).

### 6.1 Scalar load (hit path)

1. Dispatch: `insert_load` (IEW) — LSQParentCL §3 allocates a VLQ entry (VectorLoadQueue §1), runs StoreSet prediction (`check_inst`), returns `lq_idx` combinationally (ADR 0024 D1).
2. Issue: `execute_load` (IQ) → LoadUnit s0 accept (LoadUnit §1).
3. s0→s1: `translate_req` (shared DTLB, issued at s0) → `translate_result(paddr, memory_type)` (s1); L1 probe issued iff `isCacheable` (§5.3).
4. s2: the query bundle issues (LoadUnit §1.0) — PSQ `forward_query`, RAR alloc+query (younger-than filter), RAW registration (iff an older un-translated store exists) — plus the D-Cache PA read.
5. s3: responses evaluated (`forward_resp` / RAR `resp` / `LoadDCacheResp`) — forward hit or D-Cache data ⇒ complete: `lsq_execute_resp` (bundle, WriteBack) + `fu_real_complete` + `sb_setReg` same cycle; VLQ marks the entry `committed` (executed — NOT ROB commit); RAR registration stands until release conditions (LoadQueueRAR §1).
6. Commit: `commit_loads(tid, …, retire_pos)` pops by position (ADR 0010); VLQ head advances when `committed`; `ldWbPtr` moves.

### 6.2 Scalar store

1. Dispatch: `insert_store` (barrier/fence placeholders per ADR 0041 occupy a VSQ entry + PSQ slot with `reqNum=1`).
2. STA: `execute_store_addr` → StoreUnit STA s0–s1: translate (s0 issue, s1 result), record `memoryType` (§5.3 slice), write the PSQ data-entry address fields + `addrValid`, drive the RAW CAM query (LoadQueueRAW §1.3), `updateLFST` (StoreSet).
3. STD: `execute_store_data` (ReadOperand) → PSQ `dataValid` (order-independent vs STA, ADR 0027).
4. Commit: `commit_stores` walks the VSQ retire window; PSQ `canWB` set (I4 — only setter).
5. Drain: PSQ write engine sends head stores in program order via `dcache_store_pa_req` (memoryType carried, E3), gated by `storesInFlight ≤ DcacheWritePorts`; `dcache_store_resp` acks, head pops, VSQ retire count advances.

### 6.3 LR/SC (V2-F1/F2/F3/F4)

LR executes as a load; SC occupies both an LQ entry (result) and an SQ entry (ADR 0024 D3 pair). An **issued successful SC may forward** (V2-F1 — supersedes 2026-08-27; `sc_failed` never forwards). SC translation + violation scan run at translate-time even while `non_spec` holds execution (v1 rule kept). `nonSpecInstReady` at the ROB head sets `sc_released`; the write handshake is release → write → ack → completed. StoreSet strict mode + `clear_lfst` fix + LFST→LRQ `C_MA` wiring (V2-F3/F4) close the G1 window: acceptance = lrsc suite violations 1007/963 → near 0 (§7).

### 6.4 Vector uop (load, unit-stride; other modes in VectorLSQ §3)

1. Decode/rename split the instruction; dispatch calls `insert_load` with the `VecLSQUop` payload (§3.5(a)); VectorLSQ + VLQ reserve `[start, start+numLsElem)` atomically; assertions check the echo (I1).
2. Issue: `execute_vec_load` (one call per uop, `VLoadPorts`) → VectorLSQ computes flow addresses (base + elemIdx·EEW; whole-chunk = `VLENB/8` slice flows of 8 B at `base + 8·slice` — Q-10 §8.4) and issues flows into the LoadUnit at `FlowIssueRate` (default 1/cycle, serialized within the uop).
3. Each flow is one LoadUnit pass (probe/forward/RAR/RAW per flow); flow bytes land in the uop's merge-buffer slot keyed by `elemIdxInsideVd` (MergeBuffer §1).
4. On uop completion (all active flows valid, mask/tail/`vstart` applied): ONE `create_vec_load` whole-register write (E4b) + vector scoreboard set; VLQ marks the WHOLE range `committed` atomically (per-uop completion semantics).
5. Redirect before completion ⇒ whole-range cancel (I1) + merge-buffer slot release.

### 6.5 Fence & non-spec

FENCE/aq/rl anchor on SQ barrier placeholders (ADR 0041): younger memory ops hold via the positional gate; Commit releases the barrier when `has_stores_to_wb == 0`. Atomics/acquire/release hold via `non_spec` until `nonSpecInstReady` (ROB head + stores drained). `has_stores_to_wb` semantics change (PL2 buffer-empty) is a documented future consequence (§3.7), not built.

### 6.6 Squash / redirect (range cancel)

`ic_squash(squashed_num, tid, boundary_pos)`: the parent fans out to every sub-block (LSQParentCL §3). VLQ/VSQ cancel entries by allocation position; **vector ranges cancel whole** (I1); RAR/RAW/LRQ free matching entries; PSQ clears `addrValid/dataValid/hasException` outside the keep-window but never touches `canWB` (I4). LQ recovery ≤ 3 cycles, SQ recovery ≤ 4 cycles (snapshot-based physical pointer restore, VSQ §4); dispatch stalls via insert `rdy()` during the window.

### 6.7 TLBI

`tlbi_inv(tid)` marks in-flight translated-but-unresponded entries stale (ADR 0013/0020 full-flush); eager re-translation; `tlbi_sync_comp` when no stale entries remain. Unchanged from v1, re-homed into the LoadUnit/StoreUnit pipelines (v1 `LQCoreCL` §3.3 path).

---

## 7. Validation and Cutover Gate

Per project rule: **local targeted tests only; full regression → remote farm.**

- **Parity suite (must not regress; run in BOTH §2.2 and §2.4 configs):** `rv64ua-p-lrsc` (cap 60000), `rv64ua-v-lrsc` (cap 200000), `rv64ua-vv-lrsc` — violations 1007/963 → near 0, cycles strictly down; `rv64ui-p-sw/sh/sb/sd`.
- **Vector (new):** one test file per addressing mode — unit-stride (aligned whole-chunk + unaligned per-element), strided, indexed, segment (`nf`) — plus range-allocation, whole-range cancel, out-of-order flow arrival → single writeback, mask (masked-off flows occupy entries, issue no access), tail (`vta` preserved vs written), `vstart` skip, first-fault partial success + `vl` truncation + trap.
- **memoryType (new):** classifier truth table per PMA region × PBMT (incl. the PBMT-overrides-PMA case), probe-skip assertion, type observable at the TB responder.
- **RAR (new):** with the injector — `released` set, selective `flushAfter`, older load's value unchanged, no-release ⇒ no flush, NC exempt.
- **Metrics:** cycles, `all_squashes`, violations trained, `fwd_forwarded`, `fwd_waiting_data`, `set_dependent` success, `clear_lfst` fire count (> 0 — v1 records zero), vector element throughput, probe-skip count, LSQ entries reserved per vector uop.
- **Cutover gate (Batch 8):** full parity suite green in both configs; block tests green; then hard swap — v1 deleted, **no fallback** (R5). v1 block tests retire at cutover (they assert v1 internals).
- **Hygiene:** CRLF = 0 on every file; det=1 always.

---

## 8. v1 Delta and Retirement (cutover, Batch 8)

| v1 artifact | Disposition |
|---|---|
| `LSQ_Block_Spec.md` | **deleted** — replaced by this spec |
| `LQCoreCL_SubBlock_Spec.md` | **deleted** — split into VLQ / RAW / LRQ / LoadUnit (+ LQSupport) |
| `SQStoreCL_SubBlock_Spec.md` | **deleted** — split into VSQ / PSQ / StoreUnit |
| `LSQParentCL_SubBlock_Spec.md` | **deleted** — replaced by LSQv2_LSQParentCL |
| `StoreSetCL_SubBlock_Spec.md` | **deleted** — replaced by LSQv2_StoreSetCL |
| `DTLBProbeCL_SubBlock_Spec.md` | **kept + amended** (E2 field + skip mechanics; classification semantics per §5) |
| v1 interfaces | every §3.1 port maps 1:1 (unchanged signature); E1 re-semantics `snoop_inv`; E2/E3 add fields; E4 adds the vector variants — see each sub-block spec §7 for its slice |
| v1 mechanisms retired | in-entry LQ polling + `fu_nack` retry (→ LRQ); blanket snoop re-exec (→ RAR); SC-never-forwards (→ V2-F1); non-strict StoreSet (→ strict mode); `violation_check` full scan (→ registration-based RAW); v1 `LQSize/SQSize = 32` params (→ §2.2 structure-specific sizes) |
| v1 code files | `lq_core_cl.py`, `sq_store_cl.py`, `lsq_parent_cl.py` deleted at cutover; `store_set_cl.py` superseded by `lsq_v2/store_set_cl.py` |

---

## 9. CL Modeling Conventions

| Concern | Convention |
|---|---|
| State mutation | `state_*` mutated ONLY in `@update_ff` (Layer 5); CalleeIfcCL methods buffer into `pending_*` (Layer 1); `@update_once` (Layers 2–4) computes next state and issues CallerIfcCL calls; no interface calls inside `@update_ff` |
| Ordering | `@update_ff` runs BEFORE `@update_once` in a sim_tick |
| Calls to peers | Layer 2–4 only, point-to-point, ≤ 1 call per interface per cycle (I5) |
| Backward-bus inputs | registered `bc_*`, read in `@update_once` |
| Squash | walk-all within a structure; vector ranges cancel atomically; `canWB` entries are never squashed (I4) |
| Widths | symbolic, referencing §2 formulas; never inline numerals |
| Tests | `pymtl3/o3-block-tests/LSQv2_<Block>/test_*.py`, det=1, red-before-green (I8) |

> **Scope statement:** the LSQ makes CallerIfcCL calls only to the peers named in §3 (WriteBack bundle ports, IEW Control violation, DTLB, D-Cache/TB responder, IQ completion ports, scoreboard, TLBI controller, backward bus). No LSQ sub-block calls another block's ports directly except through the parent.
