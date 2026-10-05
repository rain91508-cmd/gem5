# LSQ v2 — Load/Store Queue Block Specification (CL Model)

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md) — LSQ is a datapath sibling of IEW (ADR 0007)
> **Top spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs:** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/lsq.hh`, `src/cpu/o3/lsq.cc`, `src/cpu/o3/lsq_unit.hh`, `src/cpu/o3/lsq_unit.cc`
> **XiangShan reference:** kunminghu-v3 `mem/lsqueue/` (VirtualLoadQueue / LoadQueueRAR / LoadQueueRAW / LoadQueueReplay / NewStoreQueue / VirtualStoreQueue / LoadQueueData / FreeList), `mem/pipeline/` (NewLoadUnit / NewStoreUnit / StdExeUnit / VStdExeUnit), `mem/mdp/StoreSet.scala` — behavior source: [xiangshan-lsq-spec.md](../top_spec/xiangshan-lsq-spec.md)
> **Implementation:** `pymtl3/o3/lsq_v2/` (Next-State Pattern, 5-layer CL; one file per sub-block spec)
> **ADRs carried:** [0005](../superpowers/o3_execute/adr/0005-split-access-tlb.md) (split fragments), [0007](../superpowers/o3_execute/adr/0007-iew-control-datapath-split.md), [0010](../superpowers/o3_execute/adr/0010-commit-pop-by-position.md) (retire_pos), [0013](../superpowers/o3_execute/adr/0013-full-tlbi-controller.md), [0017](../superpowers/o3_execute/adr/0017-storeset-training.md), [0018](../superpowers/o3_execute/adr/0018-cbo-as-store.md), [0020](../superpowers/o3_execute/adr/0020-lsq-owns-re-execution.md), [0022](../superpowers/o3_execute/adr/0022-tag-encoding.md), [0024](../superpowers/o3_execute/adr/0024-lsq-refactor.md), [0027](../superpowers/o3_execute/adr/0027-sta-std-split.md), [0033](../superpowers/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md), [0035](../superpowers/o3_execute/adr/0035-lfst-lifetime.md), [0039](../superpowers/o3_execute/adr/0039-fault-descriptors.md), [0041](../superpowers/o3_execute/adr/0041-sq-barrier-placeholders.md) (superseded for pure placeholders by ADR 0043 §10), [0042](../superpowers/o3_execute/adr/0042-sre-epochs.md) (anchor law), [0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) (cflows, free-list PSQ + ORB + NSQ, load-side redesign, D-1=B + R1–R3, VSQ-id frontiers — **the authority for every vector/cflow mechanism in this spec**)
> **Superseded by this spec:** ADR 0016 (blanket `possible_load_violation` — replaced by LoadQueueRAR), the 2026-08-27 "SC never forwards" decision (V2-F1), `LSQ_Block_Spec.md` at cutover
> **New ADRs required (file at implementation, per plan-set §5):** LSQ-v2 from-scratch TDD rebuild + hard cutover; ~~per-flow vector allocation (`numLsElem = flowNum`)~~ (superseded by ADR 0043 §2: per-uop VSQ/VLQ entries + `nsLsElem` credit reservation + STA-time cflow allocation); merge buffer; memoryType E2/E3; RAR + snoop/release E1; ADR 0035 addendum (`clear_lfst` gating)

The LSQ v2 is the Phase B2 memory-access datapath block: it maintains program order for all memory operations while letting loads execute speculatively and out of order, adds vector memory support (uops → flows → **cflows** — ADR 0043), and plumbs a 5-value `memoryType` from the DTLB response through to the D-Cache PA access. It is a clean-room rebuild of v1 (XiangShan sub-queue architecture, `pymtl3/o3/lsq_v2/`), keeping the v1 **external interface frozen** except for the approved extensions E1–E4 (§3.2–§3.5). **Self-contained:** every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs it maps (§4); a reader needs no v1 spec and no XiangShan source.

> **Architectural context (plan-set 2026-10-02, R1–R9):**
>
> - **ADR 0043 (2026-10-04, Q1–Q40) supersedes this plan-set's vector sections.** Where a bullet below conflicts with ADR 0043 (and with §0/§2 of this spec as amended), the ADR wins.
> - **From-scratch rebuild, hard cutover, no v1 fallback (R3/R5).** v1 code and specs live untouched until cutover (Batch 8); the IEW instantiation is then swapped and v1 is deleted. The only rollback is git.
> - **One LSQ entry per flow; `numLsElem = flowNum` (R5/V5).** XiangShan's *designed* allocation, not its shipped degenerate `numLsElem = 1`. Dispatch reserves `[start, start+numLsElem)` atomically; redirect cancels whole ranges. **Deliberate deviation from the shipped XiangShan value — do not "fix" back.** **[SUPERSEDED by ADR 0043 §2/§6a:** ONE VSQ/VLQ entry per uop + `nsLsElem` credit reservation at dispatch; PSQ entries allocated from a free list at STA, one per cflow; squash is uop-granular — no ranges.]
> - **All flow-count and width constants derive from VLEN (V6).** EEW set {8, 16, 32, 64}; flow ceiling `VLEN/8`. XiangShan's hardcoded `maxFlowNum = 16` is NOT copied. **Retained under ADR 0043** (`MaxFlowNum = VLEN/8`; worst-case cflows per uop = the flow count).
> - **XiangShan queue sizes adopted verbatim (V13):** VLQ 120 / RAR 96 / RAW 56 / LRQ 120 / VSQ 128 virtual / PSQ 64 physical; a scaled-down parity config is mandatory (§2.4). **[MODIFIED by ADR 0043 §11:** XS sizes are the VLEN=128 parity point; PSQ/ORB/LRQ/MaxFlowNum scale with VLEN above; RAR/RAW are throughput knobs (hard floor ≥ 2); `LRQSize` is independent of `VLQSize` (I12 tie superseded).]
> - **No Sbuffer in the LSQ (R3/V4); no O3↔PL2 wiring in v2 (R4/V4).** The drain interface goes direct to `dcache_store_pa_req` (testbench-served today, PL2 later) and carries `memoryType`.
> - **No LoadQueueUncache in v2 (R9/I11):** NC/MMIO requests take the normal pipeline (L1 probe skipped per §5) and replay through the LRQ; no MMIO ROB-head ordering, no bus side-effect modelling. (NC/MMIO **atomics** fault per C-8, §5.)
> - **Vector uop split belongs to decode+rename (V9); the LSQ consumes VLEN-sized uops and owns the flows inside them** — and their runtime coalescing into cflows (ADR 0043 §1). The hand-off contract is §3.5(a); decode/rename work (Batch VEC-D) proceeds in parallel against that frozen contract (V14).

---

## 0. Concepts and Invariants (normative)

| Concept | Definition |
|---------|------------|
| **Flow** | One element access inside one vector uop: one address + one byte mask. A scalar instruction is one flow. Flows are the **static** reservation unit (`nsLsElem` = the uop's flow count, I15); the **runtime** access unit is the cflow. Bytes land at byte offset `elemIdxInsideVd` inside the destination (loads) or source (stores) vector register (`reg_offset` is retired — one uop writes exactly one VLEN register, B-5). |
| **Cflow (coalesced flow)** | A Vector-STA / Vector-LDU output unit: ALL active element bytes of one uop that fall into ONE 64 B cache line, up to one byte per dcache bank per beat. Banks = `VLENB` always (16/32/64 at VLEN=128/256/512); a PSQ entry's data buffer is `VLEN`-sized, buffer byte *n* hard-aligned to dcache bank *n*; per-byte `bankaddr = log2(64/VLENB)` bits (2/1/0) — line offset = `n + VLENB·bankaddr[n]`. **One dcache beat per cflow.** A bank conflict within a line (two active bytes, same bank, different `bankaddr`) SPLITS into a new cflow — cflows-per-(uop,line) = max bank multiplicity, and worst-case cflows per uop = the flow count (the dispatch reservation stays a true upper bound). Cflow count is known only at Vector-STA time (`cflow_count ≤ issued flows ≤ nsLsElem`); coalescing is by **line membership**, not address contiguity. Symmetric on the load side: Vector-LDU coalesces the uop's active flows into cflows — one translation + one dcache beat per cflow (a 64 B line never crosses a 4 K page) — and the return beat scatters to the MergeBuffer via the reverse bank mapping. |
| **Uop (vector)** | One VLEN-sized chunk of a vector instruction, produced by decode (LMUL/nf/EEW:SEW splitting). Carries `nsLsElem` = its static worst-case flow count. All uops of one instruction share ONE ROB entry (D-1=B, XS parity — ADR 0043 §8); the head retire walk is per-uop (R1). |
| `nsLsElem` | **Non-scheduling** count (ADR 0043 §7a): the static worst-case credit count reserved at dispatch (XS's `numLsElem` repurposed) = `flowNum(vecMode, VLEN, EEW, nf)`. Scalar = 1. Width `NsLsElemW` (§2). |
| `psLsElem` | **Post-scheduling** count (ADR 0043 §7a): the actual allocated PSQ entry count — the cflow count — known at STA. `psLsElem ≤ nsLsElem` by construction (the free list can never go negative); the over-reservation `nsLsElem − psLsElem` is released at STA. |
| `PSQCredits` | The PSQ free counter: init = `PSQSize + ORBSize`; decremented `nsLsElem` at the admission edge; incremented by the STA-time release and by drain frees. |
| **VSQ id (age key)** | The per-uop VirtualStoreQueue entry id — the store-side age space. Physical slot order is not program order under free-list allocation, so store-to-load youngest-match uses a **pre-computed age matrix over VSQ ids**; each PSQ entry carries its VSQ id; entries of one VSQ are linked (the VSQ entry holds the link head — usable for events such as whole-uop PSQ release). |
| **VSQ-id frontiers** | The three ordering frontiers — `st_addr_ready`, `drain`, `visibility` — are VSQ-id prefix pointers (per thread), published by the parent (§3.6): `st_addr_ready` = the oldest VSQ entry (with store bytes) not yet fully address-visible; `drain` = the oldest not fully drained (link list empty ∧ ORB-empty); `visibility` = I18's rule + the barrier clause. |
| **ORB (over-reserve buffer)** | The PSQ's **smart extension** (ADR 0043 §5): free-list + linked-list managed per-thread with age order; entries lacking address or data prefer to stay; the oldest-best entry promotes into the PSQ; a new issue may replace the youngest PSQ entry into the ORB (PSQ keeps a youngest record) — **full bidirectional swap, including addr-ready evictions**, with the visibility frontier (I18) as the sole correctness pillar. ORB entries never forward and never translate. |
| **NSQ (non-scheduling queue)** | **Vector-only** parking (ADR 0043 §6): when the free counter cannot admit a vector store uop's worst case, its STA/STD halves park in the NSQ; promotion is in VSQ order when the counter covers the head uop's worst case; STA+STD halves promote together. Scalar stores stall their separate scalar IQ instead. Dispatch's vector-store backpressure = VSQ full OR NSQ full. |
| `ldWbPtr` | VLQ dequeue pointer = the oldest not-yet-completed load uop. The program-order reference point for RAR's younger-than filter and LRQ's oldest-first selection. |
| `released` | RAR per-entry flag: the line this load read has left L1 (external snoop or own eviction — same E1 signal). |
| `memoryType` | 3-bit 5-value memory classification (§5), produced by the DTLB response (PMA table + PTE PBMT) and carried to the L1 probe decision and the D-Cache PA access. |
| **Merge-buffer slot** | Per-load-uop gather record (ONE slot per uop; per-element byte bitmap; mask/has_mask via `vec_exec_context`, §3.6) that emits ONE **per-uop** `create_vec_load` when the uop's bitmap fills (Q40). |
| **UnalignQueue** | Scalar-only second-address home (ADR 0043 §7/§11): engages ⟺ a scalar access crosses a 64 B line. In-line misalignment (any bank pattern, incl. 16 B-crossing) is ONE bank-mapped entry — the per-byte bank map represents it natively; line-crossing = one entry + the high-side PA in the UnalignQueue, drain issues both sides in order; loads symmetric (high-side completion splice at line granularity). **Vector unaligned raises** (§1). |
| `canWB` | Drain eligibility. Its ONLY setter is the rob-keyed ROB-head retire walk (`commit_stores`, R1's executed-gate — for SC/fence placeholders "executed" = `barrier_processed`, SG-5); `squash ∩ canWB = ∅` always. |
| **vstart (three-case)** | (1) redirect/RAW-nuke: `vstart = 0` at re-execution BY INVARIANT (vstart is set only by a taken trap; R2 computes it at trap time at the head, never speculatively — assertable); (2) trap-resume: `vstart` IS the R2/R3 mechanism (Spike `VI_ELEMENT_SKIP` shape — uops fully below `vstart` are no-access no-ops); (3) interrupt mid-R1-drain: drain-then-interrupt (the interrupt waits for the head's full drain + commit — R2's shape; latency architecturally invisible). |
| ~~`reqNum`~~ | **SUPERSEDED (ADR 0043 §2/§11):** credit metering replaces the PSQ-slot identity — a vector store uop takes ONE VSQ entry + `nsLsElem` credits at dispatch and `psLsElem` actual entries at STA; a pure ordering placeholder takes ONE VSQ entry and no credit; scalar = 1 credit. |
| ~~**Range**~~ | **SUPERSEDED (ADR 0043 §6a):** per-uop VLQ/VSQ entries replace per-flow ranges (`lsqIdxStart`/`lsqIdxEnd` retired); squash is uop-granular — no ranges to split (B-13 closes by construction). |

- **I1 (per-uop allocation + credit reservation)** — ONE VSQ entry per store uop / ONE VLQ entry per load uop at dispatch, in order; a vector store uop additionally reserves its worst-case `nsLsElem` PSQCredits at the admission edge (free-counter decrement); actual PSQ entries are allocated from the free list at STA, one per cflow (`psLsElem ≤ nsLsElem`); the over-reservation is released at STA. **Masked-off/skipped flows allocate nothing** (no PSQ entry, no LRQ entry, no cflow — the Q-2(b) marker-bundle rule and the born-`vec_inactive` PSQ convention are superseded). Squash/redirect is uop-granular. *Check:* admission is `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)` at the same edge (no within-bundle subtraction window); TB asserts per-uop entry counts and credit conservation after every dispatch/STA/redirect.
- **I2 (VLEN derivation)** — every flow-count/width constant is a formula over §2 parameters; no spec or code contains a bare numeric capacity. *Check:* grep audit — the only numeric literals are in §2 tables and the scaled-down config.
- **I3 (memoryType)** — the 5-value encoding, PMA+PBMT semantics and the probe-skip rule live in §5; uncached/device never initiates an L1 probe; the type travels on the D-Cache PA access (E2/E3). *Check:* TB responder asserts the type on every PA request and asserts zero `VAProbeReq` while `isCacheable == false`.
- **I4 (head-early per-uop drain, R1)** — no store cflow leaves the LSQ before its VSQ entry is non-speculative at the ROB head (uop granularity): at the head, each EXECUTED (fault-resolved) uop's VSQ entry retires and its cflows drain immediately in uop order (the liveness mechanism that feeds NSQ/ORB and closes the B-3 deadlock); `squash ∩ canWB = ∅`. *Check:* PSQ asserts `canWB` set only by the rob-keyed head walk; squash handler skips `canWB` entries.
- **I5 (one call per interface per cycle)** — multi-entry payloads, never repeated calls. *Check:* per-port call counters in block tests.
- **I6 (determinism)** — det=1 (`PYMTL3_DETERMINISTIC_SCHED=1`) for every test any spec names; nothing compared uses id()-based scheduling.
- **I7 (v1 delta)** — every sub-block spec §7 names the v1 spec section or code mechanism it replaces.
- **I8 (red tests first)** — every sub-block spec §6 names real test files under `pymtl3/o3-block-tests/LSQv2_<Block>/`; a spec without red tests is drafted, not authored.
- **I9 (vector boundary)** — mask (`vma`) + tail (`vta`) + `vstart` + full first-fault are IN; anything beyond is §5 out-of-scope in the vector specs.
- **I10 (no Sbuffer)** — the drain interface just carries memoryType; LSQ-internal write buffering does not exist.
- **I11 (no Uncache queue)** — NC/MMIO requests take the normal pipeline (probe skipped per §5) and replay through the LRQ; no MMIO ROB-head ordering; no bus side-effect modelling (TB-served memory). NC/MMIO **atomics fault** (C-8, §5) instead of draining. Revisit only with O3↔PL2 integration.
- **I12 (LRQ generation-side backpressure)** — the LRQ is the load's per-cflow physical structure (the PSQ+ORB analog): EVERY load cflow — scalar or vector — allocates ONE LRQ entry at generation and frees it at completion, out of order; replay reuses the same entry with a cause code; RAR registration rides the entry. **LRQ-full stalls cflow generation at the source** (a stalled generator holds no LRQ entry and blocks no wake producer — no-cycle); there is NO load-side NSQ and NO load-side ORB (loads need no CAM visibility). `LRQSize` is an independent throughput parameter (the `LRQSize == VLQSize` tie is superseded). *Check:* LRQ free-list exhaustion stalls generation, never a mid-pipeline hold; scalar loads are uniform (1 flow = 1 cflow = 1 LRQ entry).
- **I13 (train/lookup index identity, ADR 0042 anchor law)** — every violation redirect carries `rob_idx` + `sre_id` of the boundary load; identity anchors are commit-cancellable via SRE epochs.
- **I14 (older-result preservation, RAR)** — an RAR flush preserves the older load's result and squashes everything strictly younger (`flushAfter`); a RAW nuke squashes from the violating load inclusive. The two flavors are distinguished on `violation_signal` (§3.2).
- **I15 (static flow count)** — `nsLsElem = flowNum(vecMode, VLEN, EEW, nf)` is a STATIC function (adversarially verified across every legal RVV mode — plan-set §3.1a); `vl`, `vstart`, the mask value, index values, `stride`, and runtime alignment NEVER enter the reservation arithmetic. Runtime values select which already-reserved flows participate, how each is addressed, and how many occupancy side-records (cflows, RAR/RAW entries, replay entries) they generate (`psLsElem ≤ nsLsElem`; RAR/RAW occupancy ≤ `LRQSize`). *Check:* the only runtime-dependent counts are cflows and RAR/RAW occupancy. (Supersedes the "capped by `vl`-derived participation" wording struck from §3.5(a) #1 — B-14.)
- **I16 (intra-uop match guard, uniform — three sites)** — cflow-vs-cflow matching (forwarding CAM, RAW violation query, RAW registration eligibility) requires line match ∧ bitmap overlap ∧ **different VSQ uop**; same-uop cflow pairs never match. One rule replacing v1's AMO self-skip, A's HD-2, and the forwarding half of C-1. NOT a load self-skip: two uops of one instruction are different VSQ entries, so cross-uop ordering within an instruction stays enforced. *Check:* one test matrix covering all three match sites.
- **I17 (VSQ-id ordering frontiers)** — `st_addr_ready`, `drain`, and `visibility` are VSQ-id prefix pointers per thread, published by the parent (§3.6); `sq_snap` is a VSQ id (VSQ ids have no `reqNum` skew — A-4 dissolves); `C_ST`/`C_SMF`/`C_MA`/AMO-DRAIN arithmetic is `is_not_before(frontier, sq_snap)` over VSQ ids — the same space as the age matrix. *Check:* no PSQ-position pointer is used as an age anywhere (physical slot order is not program order under the free list).
- **I18 (visibility frontier + barrier clause)** — the address-ready frontier never passes a VSQ entry that has any cflow outside the real PSQ (ORB-resident, stale, or Nacked — addr-ready or not); a younger load may not complete until every older VSQ entry is PSQ-visible or drained, woken on promote-or-drain. **Barrier clause:** the visibility frontier also holds at a barrier VSQ entry until `barrier_processed` (a zero-cflow entry would otherwise be vacuously passed). **Reader-guard:** a PSQ↔ORB swap stalls while any reader is mid-flight on the target entry (forward query, RAW P0–P3, `C_SMF` block_ref, frontier advance, drain comparator, LFST walk). *Check:* ORB eviction of an addr-ready entry followed by a younger load ⇒ the load waits (no missed RAW).
- **I19 (INV-RECOVER, VSQ-id form)** — after redirect, every reference carried by a surviving uop (`sq_snap`, VSQ id, LRQ/PSQ/ORB entry ids) denotes an entry that is either still allocated or lies in the surviving range; newly allocated ids never alias a surviving reference; ready-frontier re-base must not skip any surviving un-ready entry: `frontier := min(frontier, redirect_boundary)` in VSQ-id space (F-58's min-rule, re-keyed). *Check:* `test_frontier_rebase_min.py` — surviving older store with un-issued STA + flush + surviving younger RAW-registered load ⇒ the load is not released early.

---

## 1. Scope and Role

**In scope:** scalar load/store execute (translate → probe → forward → D-Cache; a scalar access is one cflow), vector load/store (uop accept → per-uop entry + credit reservation → cflow generation at Vector-STA/LDU → merge → per-uop `create_vec_load`), RAW/RAR violation detection and repair, replay scheduling + per-cflow load residency (LRQ), store retire + R1 head-early per-uop cflow drain, StoreSet prediction/training (strict mode; CSR-gated vector LFST entries), memoryType classification and propagation, LR/SC and AMO ordering under AMO-DRAIN (ADR 0043 §10; LQ+SQ pair shape kept, ADR 0024 D3), scalar misaligned accesses (in-line native; cross-line UnalignQueue) — **vector unaligned raises address-misaligned at s0** (the LoadUnit/StoreUnit s0 alignment check gains a vector term — ADR 0043 §7; supersedes F-61's misaligned-vector-flow merge rules and F-62's dual-address fix direction), CBO-as-real-PSQ-entries (ADR 0018 as amended by ADR 0043 §11), VSQ-only barrier placeholders (ADR 0041 superseded for pure placeholders by ADR 0043 §10), TLBI stale-on-entry + epoch (ADR 0013 as amended by ADR 0043 §11), snoop/release (E1), PSQ free-list + credit reservation + ORB + NSQ (ADR 0043 §2/§5/§6).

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
| AtomicsUnit bypass path | v1 AMO = LQ+SQ pair (ADR 0024 D3) is kept; ordering is AMO-DRAIN (ADR 0043 §10). |
| CBO state machines beyond store-as-CBO | ADR 0018 stays (as real PSQ entries, ADR 0043 §11); no line-state modelling. |
| PMP | Not modelled; the PMA table (§5) is the only attribute source. |
| NC write-combining (8 B window) | Bus-side feature; the TB responder is the bus. |
| Vector unaligned / misaligned support | Raises at s0 (ADR 0043 §7); the UnalignQueue is scalar-only. |

---

## 2. Parameters and Configuration (the folded config spec — single source of every constant)

No `LSQv2_*` spec may define a local capacity/width constant; all reference this section. Widths are symbolic (`ceil(log2(N))` etc.); the numeric defaults below are the **parity configuration** (V13 — XS sizes at the VLEN=128 parity point, ADR 0043 §11).

### 2.1 Vector geometry (V6)

| Parameter | Default | Formula / constraint |
|---|---|---|
| `VLEN` | 128 | Vector register width. Must equal `VecDataWidth` of the register file. |
| `EEW` set | {8, 16, 32, 64} | Supported element widths. `SEW` ∈ same set. |
| `VLENB` | `VLEN/8` | Bytes per uop chunk (16 at VLEN=128). Also the dcache bank count (ADR 0043 §1 bank geometry). |
| `MaxFlowNum` | `VLEN/8` | Flow ceiling per uop (EEW_min = 8): 16 / 32 / 64 at VLEN = 128 / 256 / 512. Never hardcoded. **Retained under ADR 0043** (worst-case cflows per uop = the flow count). |
| `NsLsElemW` | `ceil(log2(MaxFlowNum)) + 1` | Width of `nsLsElem` (5 bits at VLEN=128). (Renamed from `NumLsElemW` — ADR 0043 §7a naming sweep.) |
| `ElemIdxW` | `ceil(log2(MaxFlowNum))` | Width of `elemIdx` / `elemIdxInsideVd`. |
| `BankAddrW` | `log2(64/VLENB)` | Per-byte bankaddr width (2/1/0 bits at VLEN=128/256/512) — which of a bank's line-positions the byte occupies (ADR 0043 §1). |
| `BytePresentW` | 64 | Width of the uniform forwarding key's byte-present bitmap — one bit per byte of the 64 B line (ADR 0043 §4); a cflow's bank map expands combinationally to it. (Parameter name coined at Gate 2 — ADR names the 64-bit bitmap, not the symbol.) |
| `ElemDataW` | 64 | Scalar store data width (frozen `StoreToDCacheReq.data`). A cflow's PSQ data buffer is `VLEN`-sized (§0 bank geometry). **[GAP g-5:** ADR 0043 is silent on the E3 store-request payload width for a cflow beat — one beat carries up to `VLENB` bytes (one per bank), which exceeds the frozen 64-bit `StoreToDCacheReq.data` at every VLEN. Flagged, not resolved.] |
| ~~`ByteMaskW`~~ | ~~`VLENB`~~ | **SUPERSEDED (ADR 0043 §4):** the forwarding coordinate space is the uniform line+bitmap key (`BytePresentW`); per-flow byte masks no longer key the CAM. |

### 2.2 Queue capacities (V13 at the VLEN=128 parity point; credit-metered sizing — ADR 0043 §11)

| Structure | Parameter | Parity (VLEN=128) | Scaled-down (§2.4) | Organization |
|---|---|---|---|---|
| VirtualLoadQueue | `VLQSize` | 120 | 24 | strict FIFO; **ONE entry per load uop** (scalar = 1 uop = 1 entry; per-flow ranges superseded — ADR 0043 §6a); completion-driven in-order free |
| LoadQueueRAR | `RARSize` | 96 | 24 | FreeList + 16-bit hashed partial-PA CAM; **throughput knob** (hard floor ≥ 2, §2.6); RAR registration rides the LRQ entry |
| LoadQueueRAW | `RAWSize` | 56 | 12 | FreeList + 24-bit partial-PA CAM + mask CAM; **throughput knob** (hard floor ≥ 2); RAW at line granularity — one payload slot per cflow |
| LoadQueueReplay | `LRQSize` | 120 | 24 | **the load's per-cflow physical structure**: one LRQ entry per load cflow (scalar-uniform), allocated at generation, freed at completion out of order; LRQ-full stalls cflow generation at the source; **independent throughput parameter** (the `LRQSize == VLQSize` tie is superseded — I12) |
| VirtualStoreQueue | `VSQSize` | 128 | 32 | FIFO of per-uop virtual entries (one per store uop, allocated in order); the VSQ-id age space (§0) |
| PhysicalStoreQueue | `PSQSize` | 64 | 16 | **free-list managed**; cflow entries allocated at STA, one per cflow, linked per VSQ entry; uniform line+bitmap forwarding key |
| PSQ ORB | `ORBSize` | **TBD [g-2]** | **TBD [g-2]** | the PSQ's smart extension (§0) — sizing is a constant for the dispatch→STA window only, independent of `PSQSize` (ADR 0043 §2); spec home: PSQ spec (§3.6) |
| — (composite) | `PSQCredits` | `PSQSize + ORBSize` | derived | the free counter's init and bound (ADR 0043 §2/§7a) |
| Vector NSQ | `NSQSize` | **TBD [g-3]** | **TBD [g-3]** | parent-owned parking for vector-store STA/STD halves (§0); never holds scalar; spec home: parent spec (§3.6). Parameter name coined at Gate 2 — ADR 0043 names no symbol. |
| MergeBuffer | `MergeBufferSize` | 16 | 8 | one slot per in-flight vector load uop (V7); per-element byte bitmap + mask/has_mask; bound ≥ 8 (uopNum_max) |
| vstd (StoreUnit) | `VStdEntries` | 8 (= uopNum cap at parity) | 8 | one entry per in-flight vector store uop in STD delivery (B-9/Q-3-amended); delivery back-pressure = the ReadOperand-path call stalls |
| Vector-uop record table (VectorLSQ) | `VecUopEntries` | 8 (= uopNum cap at parity) | 8 | bounds the VectorLSQ `uops[]` table (B-10; name coined at Gate 2 — ADR mandates "a Block §2 parameter", no symbol); record frees at loop-end ∧ all-STA-acked |

**VLEN tiers (D-6 / ADR 0043 §11):** the XS sizes above are the **VLEN=128 parity point**; above parity, `PSQSize`/`ORBSize`/`LRQSize`/`MaxFlowNum` scale with VLEN. **[GAP g-4:** ADR 0043 rules the scaling principle, not the tier values — the 256/512 numbers are set at parameterization. Flagged, not invented.]

### 2.3 Ports (v1 scalar values carried unchanged; vector ports are new, V10)

| Parameter | Default | Meaning |
|---|---|---|
| `LoadPorts` | 3 | scalar load execute accept slots/cycle |
| `storeAddrPorts` | 2 | scalar STA accept slots/cycle |
| `storeDataPorts` | 2 | scalar STD accept slots/cycle |
| `LoadInsertPorts` / `StoreInsertPorts` | 4 / 4 | dispatch insert slots/cycle/thread |
| `DependentBroadcastWidth` | 4 | dependents-broadcast rate limit |
| `DcacheReadPorts` | 3 | load PA-read width |
| `DcacheWritePorts` | 1 | store PA-write width; **K = DcacheWritePorts cflow beats may be in flight simultaneously within one VSQ entry** (ADR 0043 §2a); `storesInFlight` counts **allocated cflow entries**, not reserved credits |
| `DTLBPorts` | 5 | shared DTLB service width; upper bound `LoadPorts + storeAddrPorts` |
| `ResponseBufferDepth` | 3 | D-Cache response FIFO depth |
| `NumFUs_Mem` | `LoadPorts + storeAddrPorts` = 5 | AGU count (scalar) |
| `VLoadPorts` | 1 | vector load uops accepted/cycle (uop-granular, not flows) |
| `VStoreAddrPorts` | 1 | vector STA uops accepted/cycle |
| `VStoreDataPorts` | 1 | per-cflow `write_data` delivery rate of the VStd loop (ADR 0043 §8; STD itself is uop-granular — §3.5(c)) |
| `FlowIssueRate` | 1 | per-uop flow/cflow generation pacing into the access pipelines. **[GAP g-1:** ADR 0043 is silent on whether cflow generation is rate-limited by a parameter — it rules only LRQ-full stalling generation at the source (§6a) and store-side credit/NSQ admission. The knob is retained pending a ruling; flag, do not remove.] |
| Vector-store LFST enable | default TBD at parameterization | a **custom CSR register** controlling whether vector stores get LFST entries (ADR 0043 §9; CSR-gated — entries are per-uop when enabled, never per-cflow; vector-load SSIT query/training stays at instruction PC; the LFST path is performance-only for vectors, backstopped by the per-cflow RAW query). CSR name/address TBD [g-9]. |

### 2.4 Scaled-down parity configuration (mandatory, risk 1b)

`MinimalLsqV2Config`: `VLQSize=24, RARSize=24, RAWSize=12, LRQSize=24` (value unchanged; the tie to `VLQSize` is gone — independent knob)`, PSQSize=16, VSQSize=32, MergeBufferSize=8, VStdEntries=8, VecUopEntries=8`, everything else unchanged (`ORBSize`/`NSQSize` scaled values TBD — [g-2]/[g-3]). The parity suite (§7) runs under BOTH configs; a v2 win must hold in the scaled config too (XiangShan-sized queues can mask regressions by capacity alone).

### 2.5 PMA injection surface (V11)

`PMA_REGIONS`: a construction-time / testbench-injected ordered list of `{base, size, is_device_region, cacheable}` entries (last match wins; the default table covers all of physical memory as cacheable Memory). Each test declares its own device/NC ranges. Consumed only by the classification function (§5). Out of scope: PMP, `memBackTypeMM` as a separate signal (folded into `is_device_region`), YAML/CSR reconfiguration at runtime.

### 2.6 Validation constraints (machine-checkable — credit-metered sizing, ADR 0043 §11)

- `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` — the per-uop bound (a maximal vector store uop's worst case must be admissible). **NO instruction-level PSQ constraint exists** — credit metering + the NSQ replace it (B-3 was closed by D-1=B + R1, not by sizing; SG-8 closes).
- `LRQSize ≥ MaxFlowNum` — a uop's cflows are all LRQ-resident simultaneously (cflows ≤ flows).
- `MergeBufferSize ≥ 8` (uopNum_max).
- `VSQSize` / `VLQSize` ≥ their ROB share (unchanged).
- `RARSize ≥ 2` and `RAWSize ≥ 2` — the only hard rule (a line-crossing cflow pair); otherwise RAR/RAW are **throughput knobs** with Nack replay, NOT correctness bounds (occupancy ≤ `LRQSize` by construction).
- `MaxFlowNum == VLEN / 8` and `NsLsElemW == ceil(log2(MaxFlowNum)) + 1` — config sweep asserts.
- `DTLBPorts ≤ LoadPorts + storeAddrPorts`; `ResponseBufferDepth ≥ 1`.
- ~~`LRQSize == VLQSize` (I12)~~ — **SUPERSEDED** (ADR 0043 §6a): LRQ is an independent throughput knob.
- ~~`VSQSize == PSQSize × StoreQueueMultiple`~~ / ~~`StoreQueueMultiple ≥ 1`~~ — **SUPERSEDED** (ADR 0043 §2): the free-list PSQ + credit metering dissolve the position identity; `CommitWidth` coupling with it goes too.
- ~~`VLQSize ≥ MaxFlowNum` / `PSQSize ≥ MaxFlowNum`~~ — **SUPERSEDED**: per-uop bounds replace them (VLQ holds one entry per uop; the PSQ bound is `PSQCredits ≥ MaxFlowNum`).

---

## 3. External Interface Contract (the folded interface contract)

**Frozen v1 surfaces stay callable by unchanged callers.** Internal LSQ interfaces (`forward_query`, violation push/check, dependents broadcast, pointer/FreeList shapes) are free — not part of the contract. Authority order: plan-set R9 > spec-set S3 > this §2/§3/§5 > sub-block specs; **ADR 0043 supersedes the plan-set's vector sections** (its Status line).

Notation: `LQIdxW = ceil(log2(VLQSize))`, `SQIdxW = ceil(log2(VSQSize))`, `TidW = ceil(log2(MaxThreads))`, `ReqTagW = ceil(log2(max(VLQSize, VSQSize))) + 2` (ADR 0022 `[is_sq:1][is_frag1:1][idx:N]`); translate responses additionally carry an **epoch stamp** (ADR 0022 tag + epoch — ADR 0043 §11, see §3.3).

### 3.1 Frozen v1 ports (signatures unchanged; per-cycle call bounds)

| Port | Dir | Transport | Signature (condensed) | Bound |
|---|---|---|---|---|
| `insert_load` | in | CalleeIfcCL | `(seqnum, tid, pc, strictly_ordered, is_atomic, mem_size, is_lr, is_data_prefetch, dest_phys_reg, is_signed, is_acquire, sq_idx, force_virt, rob_idx, alloc_no, dispatch_slot, sre_id) → lq_idx` | `LoadInsertPorts`/cycle/thread |
| `insert_store` | in | CalleeIfcCL | `(seqnum, tid, pc, is_atomic, mem_size, is_sc, is_fence_store, cache_maintenance, cbo_type, is_release, barrier, dest_phys_reg, amo_op, force_virt, rob_idx, alloc_no, dispatch_slot) → sq_idx` | `StoreInsertPorts`/cycle/thread |
| `execute_load` | in | CalleeIfcCL | `(lq_idx, vaddr, tid, squashed, predicated, cluster_id, iq_local_id)` | `LoadPorts`/cycle |
| `execute_store_addr` | in | CalleeIfcCL | `(sq_idx, vaddr, tid, squashed, cluster_id, iq_local_id)` | `storeAddrPorts`/cycle |
| `execute_store_data` | in | CalleeIfcCL | `(sq_idx, data, tid, squashed)` | `storeDataPorts`/cycle (scalar); vector = **ONE call per uop** (`VLEN` bits — the `vstd[uop]` latch, E4c/§3.5(c)) |
| `commit_loads` / `commit_stores` | in | CalleeIfcCL | `(tid, youngest_seqnum, retire_pos)` | 1/cycle/thread |
| `nonSpecInstReady` | in | CalleeIfcCL | `(rob_idx)` | 1/cycle |
| `ic_squash` | in | CalleeIfcCL | `(squashed_num, tid=0, boundary_pos=None)` | 1/cycle |
| `violation_ack` | in | CalleeIfcCL | `(tid)` | 1/cycle |
| `tlbi_inv` | in | CalleeIfcCL | `(tid)` | 1/cycle |
| `dcache_load_resp` / `dcache_store_resp` / `dcache_va_probe_resp` | in | CalleeIfcCL | `LoadDCacheResp(idx, is_frag1, data, fault)` / `StoreDCacheResp(idx, is_frag1, fault)` / `VAProbeResp(tag, hit, data)` | ≥ port width, FIFO'd |
| `lsq_execute_resp` | out | CallerIfcCL | bundle `LSQExecuteRespBundle` (`create_load(...)`, store/AMO/SC variants; **+ `create_vec_load(...)` per E4b — ONE per load uop, Q40**) | ≤ completions/cycle |
| `violation_signal` | out | CallerIfcCL | `(tid, load_seq, load_pc, load_rob_idx, load_sre_id, kind)` — `kind` added by E1 (§3.2) | 1/cycle (sticky+ack) |
| `translate_req` | out | CallerIfcCL | `(tag, vaddr, tid, cmd ∈ {ld, st, atom_w}, force_virt)` — three-way shared; `cmd` is the **3-valued command class** (C-10: supersedes `is_load`; XS `TlbCmd.atom_write` parity for non-LR atomics, so store-only pages fault with the store class) | ≤ `DTLBPorts`/cycle |
| `dcache_load_pa_req` | out | CallerIfcCL | `LoadToDCacheReq(phys_addr, size, idx, is_frag1, memory_type)` — `memory_type` added by E3 | ≤ `DcacheReadPorts`/cycle |
| `dcache_store_pa_req` | out | CallerIfcCL | `StoreToDCacheReq(phys_addr, size, data, cbo_type, idx, is_frag1, memory_type)` — E3 (cflow-beat payload width: [g-5], §2.1) | ≤ `DcacheWritePorts`/cycle |
| `dcache_va_probe_req` / `dcache_va_probe_pa` | out | CallerIfcCL | `VAProbeReq(tag, vaddr, memory_type)` / `VAProbePA(tag, paddr, memory_type)` — E3 | probe group width |
| `fu_real_complete` / `fu_early_complete` / `fu_nack` | out | CallerIfcCL | `(cluster_id, iq_local_id[, seqnum])` | per completion site (ADR 0033) |
| `sb_setReg` | out | CallerIfcCL | `(dest_phys_reg)`; vector dests use the vector-scoreboard variant (E4b) — **ready-bit is per-uop-destination** (Q40) | per completion |
| `tlbi_sync_comp` | out | CallerIfcCL | `(tid)` — asserts at zero stale entries across LRQ/PSQ/ORB (§6.7) | 1/cycle |
| `snoop_resp` | out | combinational | same-cycle ack of `snoop_inv` | 1/cycle |
| `bc_contribution` | out | CallerIfcCL (backward bus) | fills `bc_free_lq_entries[tid]`, `bc_free_sq_entries[tid]`, `bc_iew_has_stores_to_wb` (the SQ free figure under credit metering: [g-7] — ADR 0043 is silent on the published quantity; admission itself is §2.6's credit-edge conjunction) | every cycle |
| Status reads | out | combinational | `free_lq_entries[tid]`, `free_sq_entries[tid]`, `has_stores_to_wb[tid]`, `update_next_cycle` | — |

Frozens inherited verbatim from v1 (ADR 0003 sticky+ack violation handshake; ADR 0010 `retire_pos` pops; ADR 0022 tag scheme; ADR 0024 dispatch-time combinational index return; ADR 0033 `fu_real_complete`/`sb_setReg`/`fu_early_complete`/`fu_nack`; ADR 0039 `FaultInfo` descriptors; ADR 0041 barrier placeholders; ADR 0042 `sre_id`). `violation_ack`/`ic_squash`/`nonSpecInstReady` semantics unchanged. The v1 dead interfaces stay dead (`ic_drain`, `fence_complete`, `squash_complete`, `ldstq_count`, `ro_inst_executed`). Post-ADR-0043 notes on the frozen surface:

- **Retire key (Q-6, §8.1 — subsumed by R1):** `retire_pos` is demoted to an advisory assertion watermark; the authoritative retire key is `youngest_seqnum` (semantically youngest `rob_idx`). Q-6's rob-keyed VSQ retire walk is subsumed by ADR 0043 R1 — the per-uop rob-keyed head walk (one ROB entry per instruction, D-1=B; uops retire in order at the head).
- **Seqnum ban (Q-6 §8.2, set-wide):** `seqnum` is a frozen-signature pass-through only — never a functional match key. Functional logic keys on `rob_idx` / VSQ id / `lq_idx` / `sq_phys_idx` / `(cluster_id, iq_local_id)` / `tid` (§7 audit line).
- **CBO/FENCE encoding (ADR 0043 §11):** a FENCE and a CBO are **never the same VSQ entry**; addressed CBOs are real PSQ entries (whole-line bitmap, no data; drain issues the maintenance action); addressless ops stay VSQ-only. The `fence_store` dual-class resolution direction (A-12/HD-3) is superseded — no `fence_store` bit is produced.
- **Vector execute ports:** not v1-frozen — the canonical signatures are §3.5(a) (E4a).

### 3.2 E1 — snoop/release (RAR)

`snoop_inv(addr, is_resp)` keeps the v1 call surface but its **semantics are replaced**: the line address routes to LoadQueueRAR, which sets `released` on every entry whose hashed key matches (the involuntary source — external snoop — and the voluntary source — own eviction — are the same signal; the TB release injector is the producer until PL2 exists). The v1 blanket `possible_load_violation` + re-exec path is **removed** (supersedes ADR 0016). The repair is XiangShan's: the RAR check finds a younger released match ⇒ `violation_signal(..., kind='rar_flush_after')` — **`flushAfter` from the older (violating) load's own PC: the older load's result is preserved, everything strictly younger is squashed** (I14). `kind` defaults to `'raw_nuke'` (v1 semantics: squash from the named load inclusive) so unchanged RAW callers see no difference. (ADR 0043 §11: the parent arbiter's violation register carries RAW/RAR class-pending bits — §3.6; ADR 0003's frozen sticky+ack port is untouched.)

### 3.3 E2 — `memoryType` in the DTLB response

`translate_result` gains `memory_type`: `(tag, paddr, fault, l1_hit, l1_data, memory_type)` — **and an epoch stamp** (ADR 0043 §11: ADR 0022 tag + epoch, so a re-issue after TLBI can never consume the pre-invalidation result; stale-clear = the fresh result). The producer is the PMA+PBMT classifier (§5), executed in the DTLB/TB responder at translation time. `memory_type` is valid whenever `fault` is None. The DTLB-side field and skip mechanics are an **addendum to v1 `DTLBProbeCL_SubBlock_Spec.md`** (not an LSQv2 file); classification semantics are owned here (§5). The atomic command class (`atom_w`, C-10) rides `translate_req` (§3.1); the addendum owns its E2 slice.

### 3.4 E3 — `memoryType` on the L1 probe and the D-Cache PA access

`VAProbeReq`/`VAProbePA` and `LoadToDCacheReq`/`StoreToDCacheReq` carry `memory_type`. **Uncached/device (`isCacheable == false`) never initiates an L1 probe** — the probe is skipped entirely and the access goes straight to the PA channel (probe-skip decision owned by LoadUnit; see §5 slice table). The type is observable at the TB responder on every PA request. **Scalar cross-line stores (ADR 0043 §11):** in-line misalignment is one bank-mapped entry (native in the per-byte map); line-crossing = one entry + the high-side PA in the **UnalignQueue**, drain issues both sides in order — the in-entry `paddr2`/`memory_type2` shape (F-62's fix direction) is **superseded**. **[GAP g-6:** ADR 0043 does not state whether the UnalignQueue entry carries the high side's `memoryType`; F-62's underlying need (per-side types on mixed-attribute cross-page stores) survives the re-homing. Flagged, not resolved.] Loads are symmetric (high-side completion splice at line granularity).

### 3.5 E4 — vector access + writeback

**(a) The uop hand-off contract** (decode/rename → LSQ; V9/V14; consumed by VectorLSQ). At dispatch, `insert_load`/`insert_store` are called with a `VecLSQUop` payload (vector variants; scalar calls omit it):

```
VecLSQUop:
  isvec: bool                       # vector uop (scalar calls do not carry the payload)
  nsLsElem: int                     # static worst-case flow count of THIS uop (rename-computed) — the credit count reserved at dispatch (§2)
  vl, vstart: int                   # element count / start element (vstart ≤ vl ≤ VLMAX; decode pre-slices per uop)
  sew, lmul, eew: int               # SEW, LMUL (1/2/4/8 and fractions), EEW ∈ {8,16,32,64}
  nf: int                           # segment field count − 1 (0 = non-segment), 0..7
  uopIdx: int                       # uop sequence within the instruction
  vecMode: enum                     # UNIT_STRIDE | UNIT_STRIDE_WHOLE | STRIDED | INDEXED | SEGMENT
                                     # (fixed by the instruction form at decode; alignment never selects the mode — B-16)
  vma, vta: bool                    # mask-aggressive / tail-aggressive policy bits
  fof: bool                         # unit-stride fault-only-first (V16)
  sext: bool                        # widening-load extension: 0=zero, 1=sign (moot when EEW == SEW)
  entry_id: int                     # the W1 reservation echo: the uop's ONE VSQ (stores) / VLQ (loads) entry id —
                                     # same value as the insert_* return; admission is folded into this echo (B-10)
```

The address-operand set (`base_vaddr`, `stride`, `idx_operand`, `vma_mask` — all register-sourced) does **NOT** ride dispatch: it rides the execute ports (below), read by ReadOperand Phase A (Q-2/B-6). The former `stride` payload field and the `lsqIdxStart`/`lsqIdxEnd` range echo are retired — dispatch carries only what the per-uop reservation needs.

What the LSQ may assume (assertions fire on violation — these are the contract):
1. `nsLsElem == flowNum(uop)` per the VectorLSQ spec §2 formula (`VLEN/EEW` flows for element uops; the whole-chunk unit-stride uop is `VLENB/8` 8 B slice flows — Q-10 §8.4; segment uops enumerate `(field, elem)` pairs) — a **static** function of `(vecMode, VLEN, EEW, nf)` (I15; the "capped by `vl`-derived participation" wording is deleted — B-14).
2. The uop holds exactly ONE VSQ entry (stores) / ONE VLQ entry (loads), allocated in program order; a store uop additionally takes `nsLsElem` PSQCredits at the admission edge (§2.6 credit rule, I1); a load uop reserves its VLQ entry and its MergeBuffer slot (`mb_free_count` is part of the admission conjunction).
3. Uops of one instruction carry consecutive `uopIdx` in program order.
4. `vstart ≤ vl`, `vl ≤ LMUL × VLEN/SEW` (VLMAX of the uop).

The LSQ owns everything INSIDE the uop: flow addressing from the execute-port operand set, Vector-STA/LDU **cflow computation** (line-membership coalescing, bank-conflict splits — §0), STA-time credit release (`psLsElem`), per-cflow PSQ/LRQ entries, forward/RAW/RAR per cflow, replay, merge, per-uop `create_vec_load`. Decode/rename own the split (V9). Reservation is per-uop + credits (I1); squash is uop-granular (no ranges); per-uop completion is tracked on the uop's VSQ/VLQ entry (VLQ/VSQ spec §2).

**The vector execute-issue ports (E4a operand set — B-6/Q39, the gather/scatter transport):**

| Port | Dir | Transport | Signature | Bound |
|---|---|---|---|---|
| `execute_vec_load` | in | CalleeIfcCL | `(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])` | `VLoadPorts`/cycle |
| `execute_vec_store` | in | CalleeIfcCL | `(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN])` | `VStoreAddrPorts`/cycle |

`stride` is signed (STRIDED); `idx_operand` is one register slice (INDEXED, ≤ VLEN bits). All operands are read by **ReadOperand (Phase A)** — symmetric with the frozen vector `execute_store_data` producer. VectorLSQ never reads a register and never uses a dispatch-time register value for addressing. A replayed cflow re-translates and re-queries from its **LRQ entry's stored resolved address** (line + bank map) — the operand group is never re-read on replay.

**(b) The `vldout` writeback channel.** The `lsq_execute_resp` bundle gains `create_vec_load(seqnum, tid, dest_vec_reg, data, squashed=False, fault_info=None, vl_new=None)` — ONE per load uop, fired by the MergeBuffer when **that uop's bitmap fills** (Q40 — not the whole instruction's; a consumer of `vd+k` issues as soon as uop k's write lands: the vector scoreboard ready-bit is **per-uop-destination**). `vl_new` is the V16 first-fault truncation echo (`None` on normal completion; MergeBuffer §3.4). `data` is `VLEN` bits. Completion counts elements in `[vstart, min(vl, vl_eff)) ∩ mask` — the mask and `old_vd` reach the MergeBuffer via the `vec_exec_context` call (§3.6), never the dispatch payload (Q-2). `fu_real_complete` and the vector-scoreboard ready-bit set fire the same cycle (ADR 0033 §10 shape); the PhysRegFile value write stays with WriteBack at N+1. vstart-resume: uops fully below `vstart` re-issue `create_vec_load` with no-access semantics.

**(c) The VStd store-data producer (STD routing under cflows — ADR 0043 §8).** STD delivery stays **uop-granular**: `execute_store_data` fires **once per vector store uop** (ReadOperand path) and latches `vstd[uop]` — bounded by `VStdEntries` (§2; one entry per in-flight vector store uop in delivery; delivery back-pressure = the ReadOperand-path call stalls). A per-cflow `write_data` loop then routes each element byte into the cflow entry holding its line via the **STA-computed element→cflow map** (stored on the uop record / reachable via the VSQ link head); ORB entries carry their own data bytes. **STD-before-STA:** early STD data is temp-stored in an ORB entry (data-only, no line yet) and read out + routed when STA computes the cflows. Pacing = `VStoreDataPorts`; a cflow entry is `dataValid` when its bitmap's bytes are all written. A replayed cflow does not re-deliver stale data. (Supersedes the prior draft's once-per-flow ≤ 64-bit delivery, V12/E4c-as-written.)

### 3.6 Free (internal) interfaces

`forward_query`, violation push/check, dependents broadcast, all queue-internal pointer and FreeList shapes, the LoadUnit/StoreUnit stage handshakes, merge-buffer record format, readiness vectors, plus the ADR 0043 additions:

- **`amo_old_value(sq_phys_idx, data, size)`** — LoadUnit §1.2 internal call fired at the completing `is_amo_half` cflow's final completion (C-2 RMW hook; same once-per-completion discipline as `set_reservation`); StoreUnit keeps `amo_rec[sq_phys_idx] = {rs2, amo_op, size, old, fired}` written at STD accept and completed by that call, then issues the slot's ONE `write_data` with `f(old, rs2)` (C-3 single-write). Pair transport: the AMO's `sq_phys_idx` reaches LoadUnit via the Q-5′ dispatch-latched pending table keyed by `lq_idx` (dispatch allocates the SQ half first and stamps its position into the LQ half's pending record).
- **`vec_exec_context(tid, mb_index, vma_mask[VLEN], old_vd[VLEN])`** — fired with `execute_vec_load` (B-4/Q39, ratified normative); the MergeBuffer slot gains mask/has_mask.
- **The parent status publication table** (per tid): the three VSQ-id frontiers (`st_addr_ready`, `drain`, `visibility` — I17/I18), `rob_head` (a rob_idx — the C_SO wake: a strictly-ordered load completes only when it IS the head; v1's `nonSpecInstReady` analog, no new mechanism), `tlb_walk_done` (an epoch/event pulse re-arming all stale entries' re-translation — Q30's machinery, XS's replay_all shape), and `mb_free_count` (part of the load admission conjunction). **`st_data_ready_vec` is RETIRED** — its only consumer (the non-strict C_MA single-slot-vector disjunct) is superseded by the per-uop gate (Q21: strict and non-strict both wait on the uop-granular `st_addr_ready` frontier; XS's single-slot shortcut dropped for the stricter uniform rule).
- **The violation register's class-pending bits** — one payload register + RAW/RAR class-pending bits; detectors never drop their own detections; same-class retry dropped only when its window is covered (RAW always — inclusive-squash anchor law; RAR only vs an older-or-equal pending anchor); StoreSet trains per presented payload. ADR 0003's frozen sticky+ack port is untouched.
- **ORB** — spec home: a section of [LSQv2_PhysicalStoreQueue_SubBlock_Spec.md](LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) (the PSQ's smart extension; ADR 0043 §5). One file: the PSQ's.
- **NSQ** — spec home: [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) (parent-owned parking structure; ADR 0043 §6 — admission and VSQ-order promotion are parent wiring). One file: the parent's.

These may change without an ADR as long as sub-block specs are updated in the same batch.

### 3.7 Authority order and future consequences

Authority: plan-set R9 > spec-set S3 > this block spec > sub-block specs; **ADR 0043 supersedes the plan-set's vector sections**; deviations go to the plan-set §7 first. **Not built in v2, recorded as future consequences:** (i) PL2 buffer-empty fence visibility — when PL2 buffers writes, `has_stores_to_wb` must additionally see PL2 empty; (ii) O3↔PL2 wiring (the three memory interfaces move from TB-served to PL2-served, signatures unchanged per E3); (iii) a real snoop producer replaces the TB release injector on the same E1 port.

---

## 4. Sub-block Map

| # | Spec (same directory) | One-line role |
|---|---|---|
| 3 | [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) | top-level wiring; sole owner of the external ports (§3); dispatch/squash/commit fan-out; status aggregation; **the NSQ (vector-store STA/STD parking — its spec home, §3.6); the status publication table (§3.6); the violation register's class-pending bits** |
| 4 | [LSQv2_LQSupport_SubBlock_Spec.md](LSQv2_LQSupport_SubBlock_Spec.md) | shared parts: FreeList, `LqPAddrModule` hash CAM (RAR/RAW keys), `LqMaskModule`, the three match kinds |
| 5 | [LSQv2_VirtualLoadQueue_SubBlock_Spec.md](LSQv2_VirtualLoadQueue_SubBlock_Spec.md) | **per-uop** load order ledger (ONE entry per load uop, scalar = 1); `ldWbPtr`; completion-driven in-order dequeue; uop-granular cancel |
| 6 | [LSQv2_LoadQueueRAR_SubBlock_Spec.md](LSQv2_LoadQueueRAR_SubBlock_Spec.md) | release marking (E1) + RAR violation check + `flushAfter` repair (registration rides the LRQ entry) |
| 7 | [LSQv2_LoadQueueRAW_SubBlock_Spec.md](LSQv2_LoadQueueRAW_SubBlock_Spec.md) | registration-based RAW detection (line granularity, one payload slot per cflow); oldest-wins nuke; MDP training |
| 8 | [LSQv2_LoadQueueReplay_SubBlock_Spec.md](LSQv2_LoadQueueReplay_SubBlock_Spec.md) | **the load's per-cflow physical structure (the PSQ+ORB analog)**: one LRQ entry per load cflow — scalar-uniform — allocated at generation, freed at completion out of order; replay reuses the entry with a cause code; RAR registration rides it; LRQ-full stalls generation at the source; also the retry scheduler (cause set + priority; `vecReplay` fields) |
| 9 | [LSQv2_VirtualStoreQueue_SubBlock_Spec.md](LSQv2_VirtualStoreQueue_SubBlock_Spec.md) | store order ledger (one entry per store uop); **the VSQ-id age space**; VSQ-only barrier placeholders (ADR 0041 superseded for pure placeholders by ADR 0043 §10); snapshot recovery |
| 10 | [LSQv2_PhysicalStoreQueue_SubBlock_Spec.md](LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) | store body: **free-list cflow entries + `nsLsElem` credit reservation / STA-time release; uniform line+bitmap forwarding key + VSQ-id age matrix + intra-uop guard** (incl. issued-SC, V2-F1); **the ORB (its smart extension — its spec home, §3.6)**; R1 head-early per-uop drain (no Sbuffer) |
| 11 | [LSQv2_LoadUnit_SubBlock_Spec.md](LSQv2_LoadUnit_SubBlock_Spec.md) | the s0–s3 load pipeline; probe-skip slice; completion decision table; **the s0 vector-alignment term (vector unaligned raises, §1); `amo_old_value` (C-2); Vector-LDU cflow coalescing + return-beat scatter via the reverse bank map** |
| 12 | [LSQv2_StoreUnit_SubBlock_Spec.md](LSQv2_StoreUnit_SubBlock_Spec.md) | STA/STD pipeline (ADR 0027); memoryType recorded at STA; **VStd: uop-granular STD + per-cflow `write_data` routing (ADR 0043 §8); `amo_rec` (C-2); the UnalignQueue (scalar cross-line)** |
| 13 | [LSQv2_VectorLSQ_SubBlock_Spec.md](LSQv2_VectorLSQ_SubBlock_Spec.md) | uop → flows → **cflows**: Vector-STA/LDU cflow computation (line-membership coalescing, bank-conflict splits), STA-time credit release (`psLsElem`), all four addressing modes (V8); the bounded uop record table (`VecUopEntries`, B-10) |
| 14 | [LSQv2_MergeBuffer_SubBlock_Spec.md](LSQv2_MergeBuffer_SubBlock_Spec.md) | the gather stage (V7/V15/V16): per-uop slot, per-element byte bitmap (cflow return beats write via the reverse bank map; re-issued cflows re-write idempotently), mask/tail/`vstart`, first-fault; **per-uop `create_vec_load` (Q40); `vec_exec_context` (B-4)** |
| 15 | [LSQv2_StoreSetCL_SubBlock_Spec.md](LSQv2_StoreSetCL_SubBlock_Spec.md) | MDP: strict mode (V2-F4), `clear_lfst` fix (V2-F3), LFST wakeup → LRQ `C_MA`; **CSR-gated vector-store LFST entries (per-uop, ADR 0043 §9)** |
| 2 | [LSQv2_TestbenchInjection_Spec.md](LSQv2_TestbenchInjection_Spec.md) | harness obligations: RAR release injector, PMA injection, vector uop stub, responder assertions |

Code: one `pymtl3/o3/lsq_v2/<snake_case>_cl.py` per sub-block spec, same `<Block>` name (the ORB lives in the PSQ's file; the NSQ in the parent's — §3.6). Tests: `pymtl3/o3-block-tests/LSQv2_<Block>/`. Test plans: `docs/block_testplan/LSQv2_<Block>_Test_Plan.md`.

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
DTLB resp (E2, classify() runs there; epoch-stamped — §3.3) → load/store entry fields →
  probe decision (LoadUnit: skip if ¬isCacheable) → PA access carries the type (E3)
```

| Owner | Slice |
|---|---|
| `DTLBProbeCL` (v1 addendum, not an LSQv2 file) | the E2 field on `translate_result`; the responder-side classify() call; probe-skip mechanics; the epoch stamp (§3.3); the `atom_w` command class (C-10) |
| [LSQv2_LoadUnit](LSQv2_LoadUnit_SubBlock_Spec.md) | probe-skip decision (`isCacheable == false` ⇒ **zero** `VAProbeReq`); `memory_type` on `LoadToDCacheReq` |
| [LSQv2_StoreUnit](LSQv2_StoreUnit_SubBlock_Spec.md) | records `memoryType` at STA (s1 — it arrives with `translate_result`, E2) before the RAW query |
| [LSQv2_PhysicalStoreQueue](LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) | the entry field; `memory_type` on `StoreToDCacheReq` |
| AMO/SC (C-8, ADR 0043 §10) | **NC/MMIO atomics fault, never drain-gated** (I11): the predicate is `¬isCacheable(memory_type)`; the load half completes with the access-fault `FaultInfo`, the store half takes `write_addr(has_exception=True)` + no-op drain; applies to LR/SC alike |
| RAR (indirect) | NC/device loads are exempt from release tracking (`released` preset — LoadQueueRAR spec §1) |

Out of scope here: PMP, NC write-combining (8 B window), `memBackTypeMM` as a separate wire, runtime PMA reconfiguration.

---

## 6. End-to-end Flows

Each flow names its owning spec; cycle annotations are typical (CL, det=1).

### 6.1 Scalar load (hit path)

1. Dispatch: `insert_load` (IEW) — LSQParentCL §3 allocates ONE VLQ entry (per-uop ledger; scalar = 1 uop = 1 entry), runs StoreSet prediction (`check_inst`), returns `lq_idx` combinationally (ADR 0024 D1).
2. Issue: `execute_load` (IQ) → LoadUnit s0 accept (LoadUnit §1).
3. s0→s1: `translate_req` (shared DTLB, `cmd = ld`) → `translate_result(paddr, memory_type, epoch)` (s1); L1 probe issued iff `isCacheable` (§5.3).
4. s2: the query bundle issues (LoadUnit §1.0) — PSQ `forward_query` (uniform line+bitmap key, §0), RAR registration (rides the LRQ entry), RAW registration (iff an older un-translated store exists) — plus the D-Cache PA read. The cflow allocates ONE LRQ entry at generation (scalar-uniform, I12).
5. s3: responses evaluated (`forward_resp` / RAR `resp` / `LoadDCacheResp`) — forward hit or D-Cache data ⇒ complete: `lsq_execute_resp` (bundle, WriteBack) + `fu_real_complete` + `sb_setReg` same cycle; the LRQ entry frees at completion; the VLQ entry frees at uop completion (in order).
6. Commit: `commit_loads(tid, youngest_seqnum, retire_pos)` — `retire_pos` is advisory (Q-6; the authoritative key is `youngest_seqnum` ≡ youngest `rob_idx`); `ldWbPtr` moves with the in-order completion-driven dequeue; a failing uop holds the entry open (the load's R2 analog).

### 6.2 Scalar store

1. Dispatch: `insert_store` → ONE VSQ entry (in order) + 1 PSQCredit at the admission edge (scalar `nsLsElem = 1`). A FENCE/aq-load anchor occupies ONLY a VSQ entry (VSQ-only placeholder — no PSQ slot, no credit, never NSQ/ORB; ADR 0043 §10). An addressed CBO is a real PSQ entry (whole-line bitmap, no data; drain issues the maintenance action).
2. STA: `execute_store_addr` → StoreUnit STA s0–s1: translate (`cmd = st`), record `memoryType` (§5.3 slice), allocate the PSQ entry from the free list at STA (scalar = 1 cflow), write the address fields + `addrValid`, drive the RAW registration (line granularity, one payload slot per cflow), `updateLFST` (StoreSet).
3. STD: `execute_store_data` (ReadOperand) → PSQ `write_data` (order-independent vs STA, ADR 0027).
4. Retire (R1): at the ROB head, each EXECUTED (fault-resolved) uop's VSQ entry retires via the rob-keyed `commit_stores` walk (Q-6 subsumed by R1) and its cflows drain immediately in uop order; PSQ `canWB` set (I4 — only setter; "executed" = `barrier_processed` for placeholders, SG-5).
5. Drain: cflow beats issue via `dcache_store_pa_req` (memoryType carried, E3) in VSQ program order; within one VSQ entry up to K = `DcacheWritePorts` beats may be in flight simultaneously; `dcache_store_resp` acks; `storesInFlight` counts allocated cflow entries (not reserved credits); a VSQ entry retires/frees only when its whole cflow link list is drained AND freed (and its ORB residency empty).

### 6.3 LR/SC / AMO (AMO-DRAIN — ADR 0043 §10)

The LQ+SQ pair shape is kept (ADR 0024 D3): the load half is an ordinary load cflow (one LRQ entry); the SQ half is a real PSQ entry (one cflow) that holds the frontiers as an ordinary store. The atomic's load half is marked `aq_class` at dispatch (derived from the frozen `is_atomic`), so the existing `C_ST` cause holds its PA read until `drain_frontier ≥ sq_snap` (VSQ ids — AMO-DRAIN, scope **AMO+LR+SC**; one drain wait per atomic). At pass the forward window is provably empty (subsumes v1's AMO self-skip — no self-skip field; the intra-uop guard I16 plus the empty window covers C-1's forwarding half) and the RMW hook fires exactly once (no post-gate replay cause can fire): LoadUnit `amo_old_value(sq_phys_idx, data, size)` at the completing cflow's final completion → StoreUnit `amo_rec[sq_phys_idx]` → the slot's ONE `write_data` with `f(old, rs2)` (C-2/C-3; STD accept for an `is_atomic` slot does NOT call PSQ `write_data`). `sq_phys_idx` reaches LoadUnit via the Q-5′ dispatch-latched pending table keyed by `lq_idx` (§3.6). SC verdict = `valid ∧ same-line ∧ LR-older` (C-6); `sc_eval` is armed-intent, polled under `sc_rec.valid ∧ addrValid` (C-7). NC/MMIO atomics FAULT (C-8, §5 — not drain-gated, per I11); a misaligned AMO/SC raises `addr_misaligned` (C-9 — no fragment split, no second translate); the atomic's translate command class is `atom_w` (C-10, §3.1). C-4's retire-but-never-`committed` hang is closed by R1's executed-gate (an AMO's VSQ entry retires only when executed — the RMW has landed).

### 6.4 Vector load uop (unit-stride; other modes in VectorLSQ §3)

1. Decode/rename split the instruction; dispatch calls `insert_load` with the `VecLSQUop` payload (§3.5(a)); ONE VLQ entry + ONE MergeBuffer slot reserved (the admission conjunction includes `mb_free_count`).
2. Issue: `execute_vec_load` (one call per uop, `VLoadPorts`, full operand set §3.5(a)); the `vec_exec_context(tid, mb_index, vma_mask, old_vd)` call rides it (B-4). Vector-LDU coalesces the uop's active flows into cflows — one translation + one dcache beat per cflow (a 64 B line never crosses a 4 K page); the return beat scatters its bytes into the MergeBuffer slot via the reverse bank map.
3. Every load cflow allocates ONE LRQ entry at generation (masked-off flows generate no cflow and no LRQ entry); LRQ-full stalls cflow generation at the source (no load-side NSQ, no load-side ORB — I12). MDP/ordering gates are **per-uop** (`ss_dep`/C_MA with `block_ref` = the predicted VSQ entry, C_SO, C_ST): the uop's whole cflow generation is held until the gate passes.
4. On uop completion (bitmap fills — participating = `[vstart, min(vl, vl_eff)) ∩ mask`): ONE `create_vec_load` per uop (E4b/Q40) + per-uop-destination vector scoreboard set; the VLQ entry frees.
5. Redirect before completion ⇒ uop-granular cancel; in-flight cflows die via the redirect kill filter (LRQ freed with cause=killed); re-execution restarts cflow generation from scratch (`vstart = 0` by invariant — §0 three-case, case 1).

### 6.4a Vector store uop (scatter — ADR 0043 §1/§2/§8)

1. Dispatch: `insert_store` with `VecLSQUop` → ONE VSQ entry (in order) + `nsLsElem` PSQCredits taken at the admission edge (I1: `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`); on credit shortfall the uop's STA/STD halves park in the NSQ (vector-only), promoting in VSQ order when the counter covers the head uop's worst case.
2. Issue/STA: `execute_vec_store` (operand set §3.5(a)) → Vector-STA computes the uop's cflows (line-membership coalescing; bank conflicts split into new cflows; worst case = the flow count) and releases the over-reservation (`free += nsLsElem − psLsElem`); actual PSQ entries are allocated from the free list at STA, one per cflow, linked per VSQ entry (the VSQ entry holds the link head). A Nacked cflow keeps its mark in the PSQ/ORB entry and drives its own re-translation (entry-driven retry — the same machinery as TLBI stale; the VSQ addr-ready frontier holds at Nacked entries; the uop record frees at loop-end ∧ all-STA-acked).
3. STD: `execute_store_data` once per uop latches `vstd[uop]` (`VStdEntries`); the per-cflow `write_data` loop routes bytes via the STA-computed element→cflow map; STD-before-STA temp-stores in an ORB entry (§3.5(c)).
4. A cflow finding no free PSQ slot parks in the ORB (post-STA: data+line, already translated) until promotion; a new issue may swap the youngest PSQ entry into the ORB — **full bidirectional swap, including addr-ready evictions**, with the visibility frontier (I18) + reader-guard carrying all correctness; ORB entries never forward and never translate; a cflow's RAW query fires at PSQ promotion (= visibility).
5. Retire/drain (D-1=B + R1/R2/R3): at the ROB head, each EXECUTED uop's VSQ entry retires and its cflows drain immediately in uop order (freeing credits — the liveness mechanism that feeds NSQ/ORB and closes the B-3 deadlock); a later uop's fault waits until every older sibling uop's cflows have drained, then traps with `vstart = uop_idx·(VLEN/EEW) + elem` (byte-exact Spike: elements < `vstart` in memory, ≥ `vstart` not written); the fault cancels younger siblings' VSQ entries and undrained cflows pre-drain; re-execution from `vstart` treats uops fully below `vstart` as no-access no-ops. Squash is uop-granular.

### 6.5 Fence & non-spec (VSQ-only placeholders — ADR 0043 §10)

FENCE and aq-load anchors occupy ONLY a VSQ entry — no PSQ slot, no free-list credit, never NSQ/ORB (supersedes ADR 0041's PSQ-slot shape for pure placeholders). Six companions: (1) `barrier_processed` on the VSQ entry ctrl **[GAP g-10:** ADR 0043 names the flag but not its setter — v1's `fence_complete` is listed dead in §3.1; the parent/VSQ spec must own the producer]; (2) the addr-ready frontier holds at `barrier ∧ ¬processed`; (3) the visibility frontier gains the barrier clause (I18); (4) the drain gate holds/skips on the VSQ flag (a processed barrier retires with its `rob_idx` — no pop exists; H1's no-op-pop classes lose the barrier class); (5) placeholders are scalar-only (RVV vector memory carries no aq/rl — vector ordering is via FENCE); (6) rl-stores and aq-AMOs keep REAL PSQ entries (they have bytes; they hold the frontiers as ordinary stores). A placeholder VSQ entry carries the anchor's `rob_idx` (an aq-load anchor SHARES the load's rob_idx — C-12; this is what makes `nonSpecInstReady` routing work). Retention package: per-instruction aq/rl marks + placeholders are kept (XS's blanket NoSpec+BlockBack REJECTED, G-5 — recorded with its per-atomic full-drain cost); the ROB-head aq-disable timing is kept with the delta recorded (younger loads held longer; the Q-8 window absorbs it, G-6). The squash fan-out carries LoadUnit/StoreUnit rows (rsv clear via the rob_idx boundary; the committed-redirect register's publisher named — C-11). `has_stores_to_wb` semantics change (PL2 buffer-empty) is a documented future consequence (§3.7), not built.

### 6.6 Squash / redirect (uop-granular)

`ic_squash(squashed_num, tid, boundary_pos)`: the parent fans out to every sub-block (LSQParentCL §3). Squash is **uop-granular** on both queues (per-uop marks — no ranges to split; B-13 closes by construction): a half-executed uop's in-flight cflows die via the redirect kill filter (LRQ freed with cause=killed; ORB/PSQ entries of squashed VSQ entries canceled); re-execution restarts cflow generation from scratch. `vstart` three-case (§0): redirect/RAW-nuke ⇒ `vstart = 0` at re-execution by invariant; trap-resume ⇒ `vstart` IS the R2/R3 mechanism; interrupt mid-R1-drain ⇒ drain-then-interrupt. RAR/RAW/LRQ free matching entries; PSQ clears `addrValid/dataValid/hasException` outside the keep-window but never touches `canWB` (I4). LQ recovery ≤ 3 cycles, SQ recovery ≤ 4 cycles (snapshot-based VSQ restore, VSQ §4); dispatch stalls via insert `rdy()` during the window. INV-RECOVER (I19) governs surviving references.

### 6.7 TLBI (stale-on-entry + epoch — ADR 0043 §11)

`tlbi_inv(tid)` marks stale the matching in-flight translated entries ON their housing structures: load cflows in their **LRQ** entries, store cflows in their **PSQ/ORB** entries (every translated thing is housed — no pipeline-latch hunting; no unhoused pipeline passes exist, so the parked-pass problem dissolves). Both ordering frontiers hold at stale entries (a stale store cflow is not address-visible); per-entry re-translation (a stale load cflow re-issues its translate replay-shaped from its LRQ entry; a stale store cflow re-translates from its PSQ/ORB entry); translate responses carry an **epoch stamp** (ADR 0022 tag + epoch, §3.3) so a re-issue can never consume the pre-invalidation result; stale-clear = the fresh result. `tlbi_sync_comp` asserts at zero stale entries across LRQ/PSQ/ORB (the parent aggregates).

---

## 7. Validation and Cutover Gate

Per project rule: **local targeted tests only; full regression → remote farm.**

- **Parity suite (must not regress; run in BOTH §2.2 and §2.4 configs):** `rv64ua-p-lrsc` (cap 60000), `rv64ua-v-lrsc` (cap 200000), `rv64ua-vv-lrsc` — violations 1007/963 → near 0, cycles strictly down; `rv64ui-p-sw/sh/sb/sd`.
- **Vector (new):** one test file per addressing mode — unit-stride (aligned whole-chunk + unaligned per-element), strided, indexed, segment (`nf`) — plus per-uop allocation + credit reservation, uop-granular cancel, out-of-order cflow arrival → single per-uop writeback, mask (**masked-off flows allocate nothing — no PSQ entry, no LRQ entry, no cflow**), tail (`vta` preserved vs written), `vstart` skip, first-fault partial success + `vl` truncation + trap, **vector unaligned raises**.
- **ADR 0043 mechanisms (new; the sub-block specs carry the per-test detail):** cflow coalescing + bank-conflict splits (both sides); `nsLsElem`/`psLsElem` credit reservation + STA-time release; ORB full-bidirectional swap + visibility frontier (incl. the barrier clause) + reader-guard; NSQ park/promotion (VSQ order, vector-only); K-beat cflow drain order + `storesInFlight` counts allocated cflows; R1 head-early per-uop drain / R2 drain-then-trap / R3 post-vstart cancel + the `vstart` three-case semantics; per-uop `create_vec_load` + per-uop-destination scoreboard bits; `vec_exec_context`; LRQ generation-side backpressure (no load NSQ/ORB); the intra-uop guard at all three match sites; uniform line+bitmap key coverage (two cflows of one uop ⇒ `C_SMF`); VSQ-id frontiers + `sq_snap` re-key; AMO-DRAIN (AMO+LR+SC) with C-2 RMW hook / C-3 single-write / C-6 SC three-term verdict / C-7 `sc_eval` armed-intent / C-8 NC fault / C-9 misaligned raise / C-10 `atom_w`; VSQ-only barrier placeholders (six companions) + CBOs as real PSQ entries; TLBI stale-on-entry + epoch; violation class-pending bits; scalar misaligned in-line native / cross-line UnalignQueue; admission credit-edge + NSQ slack; cflow-translate Nack entry-driven retry; `fu_early_complete` entry-deduped compensation (one per early, deduped by the LRQ entry's `early_fired` bit); INV-RECOVER frontier min-rule (`test_frontier_rebase_min.py`).
- **memoryType (new):** classifier truth table per PMA region × PBMT (incl. the PBMT-overrides-PMA case) — **hand-written oracle only** (Q-9: importing the model's own classifier as the test oracle is forbidden) — probe-skip assertion, type observable at the TB responder; **NC/MMIO atomics fault (C-8)**.
- **RAR (new):** with the injector — `released` set, selective `flushAfter`, older load's value unchanged, no-release ⇒ no flush, NC exempt.
- **Perf window (Q-8, report-only):** same-ELF v1/v2 cycle diff per benchmark module, tolerance ±10%; over-window ⇒ open investigation ticket (no merge block) with counter evidence. **The window must be RE-BASELINED after ADR 0043 implementation** (multi-beat drain, NSQ park latency, ORB swap churn — ADR 0043 Consequences); the 2026-08-31 StoreSet acceptance numbers are not inherited.
- **Seqnum ban (set-wide audit, Q-6 §8.2):** `grep seqnum` in functional code = 0 matches — seqnum is a frozen-signature pass-through only; functional keys are `rob_idx` / VSQ id / `lq_idx` / `sq_phys_idx` / `(cluster_id, iq_local_id)` / `tid`.
- **Metrics:** cycles, `all_squashes`, violations trained, `fwd_forwarded`, `fwd_waiting_data`, `set_dependent` success, `clear_lfst` fire count (> 0 — v1 records zero), vector element throughput, probe-skip count, PSQ credits reserved/released per vector store uop (`nsLsElem − psLsElem`), ORB residency, NSQ occupancy.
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
| `DTLBProbeCL_SubBlock_Spec.md` | **kept + amended** (E2 field + epoch stamp + skip mechanics + `atom_w`; classification semantics per §5) |
| v1 interfaces | every §3.1 port maps 1:1 (unchanged signature); E1 re-semantics `snoop_inv`; E2/E3 add fields; E4 adds the vector variants — see each sub-block spec §7 for its slice |
| v1 mechanisms retired | in-entry LQ polling + `fu_nack` retry (→ LRQ); blanket snoop re-exec (→ RAR); SC-never-forwards (→ V2-F1); non-strict StoreSet (→ strict mode); `violation_check` full scan (→ registration-based RAW); v1 `LQSize/SQSize = 32` params (→ §2.2 structure-specific sizes) |
| v1 code files | `lq_core_cl.py`, `sq_store_cl.py`, `lsq_parent_cl.py` deleted at cutover; `store_set_cl.py` superseded by `lsq_v2/store_set_cl.py` |

**Superseded v2-draft mechanisms (struck at Gate 2 per ADR 0043; do not re-introduce):** per-flow range reservation + whole-range marking (→ per-uop VSQ/VLQ entries + credit reservation, §0/§2); `reqNum` / `StoreQueueMultiple` PSQ-slot identity (→ free list + credits); `LRQSize == VLQSize` (I12 tie → independent throughput knob); Q-2(b) marker bundles + born-`vec_inactive` PSQ entries (→ masked-off flows allocate nothing); per-flow VLQ ranges (→ per-uop VLQ); in-entry `paddr2`/`memory_type2` dual-address stores (F-62's fix direction → scalar-only UnalignQueue second PA); F-61 misaligned-vector-flow fragment merge (→ vector unaligned raises); ADR 0041 PSQ-slot barrier placeholders (→ VSQ-only pure placeholders); PSQ-position ordering frontiers (→ VSQ-id prefix pointers); `st_data_ready_vec` (→ per-uop gate + the publication table); once-per-flow ≤ 64-bit STD delivery (→ uop-granular STD + per-cflow routing).

---

## 9. CL Modeling Conventions

| Concern | Convention |
|---|---|
| State mutation | `state_*` mutated ONLY in `@update_ff` (Layer 5); CalleeIfcCL methods buffer into `pending_*` (Layer 1); `@update_once` (Layers 2–4) computes next state and issues CallerIfcCL calls; no interface calls inside `@update_ff` |
| Ordering | `@update_ff` runs BEFORE `@update_once` in a sim_tick |
| Calls to peers | Layer 2–4 only, point-to-point, ≤ 1 call per interface per cycle (I5) |
| Backward-bus inputs | registered `bc_*`, read in `@update_once` |
| Squash | walk-all within a structure; **squash is uop-granular** (per-uop marks — no ranges to split); `canWB` entries are never squashed (I4) |
| Widths | symbolic, referencing §2 formulas; never inline numerals |
| Tests | `pymtl3/o3-block-tests/LSQv2_<Block>/test_*.py`, det=1, red-before-green (I8) |

> **Scope statement:** the LSQ makes CallerIfcCL calls only to the peers named in §3 (WriteBack bundle ports, IEW Control violation, DTLB, D-Cache/TB responder, IQ completion ports, scoreboard, TLBI controller, backward bus). No LSQ sub-block calls another block's ports directly except through the parent.
