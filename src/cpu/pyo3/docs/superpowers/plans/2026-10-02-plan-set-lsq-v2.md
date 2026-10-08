# Plan-Set — LSQ v2 Proposal (XiangShan V3 baseline, v1-interface compatible)

**Date:** 2026-10-02
**Status:** GRILL RESOLVED rounds 1–10 (2026-10-02 → 2026-10-03; history R1–R10, §7). Round 3 was a **full audit**;
rounds 4–5 close the vector/allocation forks. **SUPERSEDED by ADR 0043 (§1–§20) wherever they conflict — this document is a historical record, not current authority.**
- **R1:** D1 = complete from-scratch rebuild (XiangShan sub-queue architecture);
  D2 = issued successful SC may forward; D3 = StoreSet strict mode; D4 = no
  Sbuffer *in the LSQ*.
- **R2:** D1-R2 = pure post-commit drain; D2-R2 = registration-based RAW queue;
  D3-R2 = lean LRQ; **LoadQueueRAR promoted INTO scope** with an aligned
  snoop/release interface; VSQ/PSQ reaffirmed.
- **R3:** vector load/store **IN scope**; `memoryType` **IN scope** (DTLB resp →
  L1 probe → D-Cache/PL2 access; uncached/device **skip** the L1 probe);
  Sbuffer **owned by PL2, not the LSQ**; interface
  **frozen-with-approved-extensions** (§1.4, E1–E4); skeleton = **from-scratch
  TDD rebuild** (options A/B withdrawn, D4-R2 superseded).
- **R4:** V2 = testbench release injector for RAR; V3 = config address-range PMA
  + PBMT as the memoryType source; V4 = O3↔PL2 wiring and PL2 Sbuffer **out of
  v2** (LSQ memory interfaces stay testbench-served).
- **R5 (this revision):** V1 **reversed** on evidence — **one LSQ entry per
  flow** (`numLsElem = flowNum`), i.e. XiangShan's *designed* allocation, not
  the shipped degenerate `numLsElem = 1` (§0.5); flow-count ceiling derived from
  VLEN (§0.5); merge buffer defined (§0.5); **no v1 fallback** — hard cutover.
- **R6 (this revision):** V5 = per-flow allocation **confirmed**; V6 = EEW ∈ {8,16,32,64}
  supported (flow ceiling `VLEN/8` = 16 at VLEN=128), all flow-count constants derived
  from VLEN; V7 = **single per-uop merge buffer** (not Vlmb/Vsmb); V8 = vector scope is
  **full**: unit-stride (incl. whole-chunk 128-bit), strided, indexed, and segment (nf).
- **R7 (this revision):** V9 = the vector uop split lives in **decode + rename**;
  the LSQ consumes **VLEN-sized uops** and owns the **flows** inside them.
  V10 = vector gets its **own port params** (`VLoadPorts`, `VStoreAddrPorts`,
  `VStoreDataPorts`, default 1 each) counted in VLEN-sized uops per cycle.
  V11 = PMA table is **injected at construction / by the testbench**.
  V12 = vector store data goes through a **dedicated VStd execution unit** (XiangShan-style).
- **R8 (this revision):** V13 = **XiangShan queue sizes adopted** (VLQ 120, RAR 96,
  RAW 56, VSQ 128 virtual / PSQ 64 physical, LRQ = VLQ by the existing invariant);
  V14 = decode/rename **stub first**, LSQ work and Batch VEC-D run in parallel;
  V15 = vector correctness boundary is **mask + tail (vta/vma) + vstart**, all in;
  V16 = **full first-fault** semantics (partial success inside the merge buffer).

**Source spec:** `docs/top_spec/xiangshan-lsq-spec.md` (昆明湖 V3 源码提取版)
**XiangShan source cross-check:** `C:\Users\chenpeng\Downloads\XiangShan-kunminghu-v3`
**Compatibility contract:** LSQ v1 external interface (LSQ_Block_Spec.md, rev
2026-09-30) — **frozen except for the approved extensions in §1.4**
**Goal:** reduce squash count & speculative (stale-read) loads; add vector
memory support and memory-type plumbing without breaking v1 callers
**Method:** test-driven, from scratch (§1)

> **Interface rule:** most v1 interfaces stay frozen; the handful that *must*
> change for new features (snoop/release, vector access, memoryType) are listed
> explicitly as **E1–E4** and grilled individually. Nothing else may move. **[SUPERSEDED 2026-10-06: ADR 0043 §14 G-2 approves a FIFTH frozen-port extension E5** — `StoreToDCacheReq` gains a `VLENB`-wide beat + bank-address map and the D-Cache data width becomes `VLEN`; the "E1–E4, nothing else" freeze is lifted to E1–E5. **SUPERSEDED (ADR 0043 §16–§17, §20 M4):** later approvals widen it further — `g-18` (barrier field on the frozen `execute_store_addr`), `g-frag1` (`is_frag1` retention), and §20 M4 (6 shape fields on the two vector execute ports) — so the E1–E4 enumeration below is incomplete.**]**
> Internal LSQ interfaces (forward_query, violation_push/check, dependents
> broadcast) are free — they are not part of the contract.

---

## 0. Investigation Summary

### 0.1 What v1 already shares with XiangShan V3 (no work needed)

| Mechanism | XiangShan | v1 status |
|---|---|---|
| STA/STD store decomposition | STA0-1/STD0-1 | ADR 0027 (`execute_store_addr` / `execute_store_data`) |
| Forwarding policy: single youngest full-coverage match; incomplete → replay | §8.2 (v3 dropped multi-store merge) | same policy |
| Misaligned split (2-fragment, per-fragment translate) | §5.4/§6.6 | ADR 0005 |
| RAW nuke semantics: squash from the violating load's PC | §9.4 | `violation_signal` → IEW Control → squash |
| MDP/StoreSet structure (SSIT/LFST, dispatch-time predict) | §11.1 | StoreSetCL (ADR 0020/0024/0035) — **ineffective, see G1** |
| StoreSets training on RAW violation | mdpTrain | ADR 0017 |
| Vector *register-file* scaffolding | Vec/VecElem/VecPred classes | `phys_reg_file_cl.py` + `rename_cl.py` freelists + vector scoreboard ifc exist (§0.4 R4) — only the **memory** path is missing |

### 0.2 Scope classification (audit, 2026-10-02)

#### 0.2.1 IN scope for v2

| # | Mechanism | Decision | Why |
|---|---|---|---|
| 1 | **LoadQueueRAR** + XiangShan-aligned snoop/release | IN (R2) | v1's `snoop_inv` only sets a coarse `possible_load_violation` on every PA-overlapping load (ADR 0016) then re-executes. No per-line `released`, no younger-than filter, cannot keep the older load's correct result. XiangShan flushes **after** the violating load (`flushAfter`, own PC) and **keeps** the older result. v1 is not an equivalent — it is a coarser approximation. |
| 2 | **Vector load/store** | IN (R3), allocation R5 | User requirement. 3-level decomposition (§0.5); no AGU module; one uop = one VLEN-sized chunk; uops → flows → accesses; shared queues; **one LSQ entry per flow** (`numLsElem = flowNum`). |
| 3 | **`memoryType` plumbing** | IN (R3), source R4/V3 | Add to `DTLBToLSQResp`; propagate to the **L1 probe** (`VAProbeReq`/`VAProbePA`) and to the **D-Cache PA access** request. **Uncached/device types do not initiate an L1 probe.** Source = config address-range PMA + PTE PBMT. |
| 4 | **VSQ/PSQ two-level store queue** | IN (R1/R2), strengthened by R5 | **Multi-slot allocation**: vector uops take `numLsElem` physical slots per virtual entry, and the same mechanism carries barrier/fence placeholders (ADR 0041). v1's SQ entry is strictly 1:1 and cannot express it. |
| 5 | Issued successful SC forwarding (V2-F1) | IN (R1 D2) | Reverses 2026-08-27 vv-lrsc decision; `sc_failed` skip retained |
| 6 | StoreSet `strict` mode (V2-F4) | IN (R1 D3) | Targets the residual ~0.5% prediction-miss violations |
| 7 | `clear_lfst` gating fix (V2-F3) | IN (G6) | ADR 0035 deviation |

#### 0.2.2 Owned by another block / deferred past v2

| Mechanism | Owner | Status in v2 |
|---|---|---|
| **Sbuffer** (write buffering / line merging / forceWrite) | **PL2** (`pymtl3/pl2_cache.py`) | **Not built in v2.** v2 only guarantees that the drain interface (`dcache_store_pa_req`) carries `memoryType`. **Future consequence to document, not build:** once PL2 buffers writes, "all stores left the LSQ" stops being sufficient for a fence, and Commit's `has_stores_to_wb` must also see PL2 buffer empty. |
| **O3 ↔ PL2 wiring** (G9) | separate future work | **Out of v2** (R4/V4). The LSQ's three memory interfaces stay **testbench-served** (§0.2.4). |

#### 0.2.3 Still OUT (re-verified)

| Mechanism | Why out |
|---|---|
| `HybridUnit` (vector hybrid load unit) | XiangShan disables it: `MemBlock.scala:457 require(HyuCnt == 0)` |
| WPU way prediction, LWT, LVP/LAP/memory rename | v3 has them off / unwired / absent |
| LRQ cooldown (16c/thr 12), special mode (2048c) | CL replay is next-cycle in-entry polling; no port contention → no starvation to escape |
| 13-cause replay vector | CL failure modes are few; no `C_DM`/`C_BC`/`C_DR` (no MSHR/bank model) |
| AtomicsUnit bypass path | v1 AMO = LQ+SQ pair (ADR 0024 D3); keep |
| CBO state machines | v1 CBO-as-store (ADR 0018); testbench has no real line state |
| MSHR / DCache bank (32) | No L1 D-Cache block exists in `o3/` (§0.4 R6) |

#### 0.2.4 Integration gaps (documented; deferred by R4/V4)

| Gap | Evidence | Status |
|---|---|---|
| **O3 ↔ PL2 is not wired at all** | `o3_core_cl.py` docstring line 24: "Integration into pyo3_cpu_cl.py (wrapping with PyO3MMUCL and PyO3PL2CacheCL) is left for future work." `pyo3_cpu_cl.py:63` does `s.core.dmem_request //= s.pl2.dmem_request`, but `O3CoreCL` has **no** `dmem_request`/`ifetch_request` — it exposes `lsq_dcache_va_probe_req/pa`, `lsq_dcache_load_pa_req`, `lsq_dcache_store_pa_req`, `lsq_dcache_load_resp`, `lsq_dcache_store_resp` (`o3_core_cl.py:236-247`). The `use_o3=True` path cannot work as written. | **Deferred (R4/V4).** v2 does not depend on it. |
| **The three LSQ memory interfaces are served by the testbench** | `o3-block-tests/Testbench/conftest.py:209-219` monkey-patches `lsq_dcache_load_pa_req`, `lsq_dcache_store_pa_req`, `lsq_dcache_va_probe_req`, `lsq_dcache_va_probe_pa` with TB responder methods; `dcache_va_probe_resp` is a core callee called by the TB. Responders are configurable-latency FIFOs (`test_o3_core_bare_metal_tb_cl.py`: load/store responders, `TestConfigurableLatency`). | **Keep this way (R4/V4).** memoryType work targets these interfaces, whoever serves them today (TB) or later (PL2). |
| **No L1 D-Cache block in `o3/`** | `ls pymtl3/o3/ | grep cache` → only `icache_cl.py`. | The "L1 probe" is exactly the `lsq_dcache_va_probe_req` → `VAProbePA` channel (`dtlb_probe_cl.py` L137-138/293-295/346-348). Adding memoryType there is a contract change, not an internal edit. |

### 0.3 The real gaps (v2 must close)

**G1 (HEADLINE) — store visibility window & StoreSet zero net effect.**
det=1 clean A/B (review_2026-08-31): lrsc prediction ON/OFF byte-identical —
54572 cycles, **1007 violations**, 1051 squashes both ways; rv64ua-v-lrsc 963
violations both ways; rv64ui-p-sw ordering is enforced entirely by
`forward_query` (32 forwards). SSIT learns the exact (SC_PC→LR_PC) pair (1007
trainings, 99.5% valid, `set_dependent` 3899/3899) — the predictor is right but
useless. Root causes: (a) the un-stall endpoint is the producer's
`fsm='executed'` broadcast, which for a non-spec SC fires at ROB-head release
(at/before the write-engine send) so the woken LR races the D-Cache write;
(b) `is_sc` never forwards — the SC's data sits in the SQ entry but cannot be
redirected to the LR; (c) `clear_lfst` never fires (3 sites gated by
`fsm=="idle"`). Fixes: V2-F1 + V2-F2 + V2-F3.

**G2 — store drain coupling.** RESOLVED (R3/R4): no LSQ Sbuffer; buffering is a
PL2 future item. v2 only carries `memoryType` on the drain interface.

**G3 — pre-commit drain.** RESOLVED (R2 D1-R2): **pure post-commit**; the
2026-09-30 `canWB` invariant (`squash ∩ canWB = ∅`) is preserved (VSQ has no
`preCommitPtr`).

**G4 — RAW structure.** RESOLVED (R2 D2-R2): registration-based RAW queue
(FreeList + CAM + same-cycle oldest-wins).

**G5 — strict mode.** V2-F4 (see G1 residual).

**G6 — `clear_lfst` gating.** Spec gap; fix regardless of scope.

**G7 — vector memory support (new).** Nothing exists: no vector memory uop, no
multi-slot allocation, no `vldout`/merge buffer, no `vecReplay`, no
vector-aware store readiness. Sub-batches: Vec-A (element addressing), Vec-I
(multi-entry insertion), Vec-W (writeback + merge), Vec-R (`vecReplay` in LRQ).
Allocation settled by R5 — see §0.5.

**G8 — memoryType (new).** No type field in `DTLBToLSQResp`; no PMA/PMP source;
no uncache/MMIO anywhere. Work: add the field, add a **config address-range PMA +
PTE PBMT classifier** (R4/V3), propagate to the L1 probe and the D-Cache PA
access, and **skip the L1 probe for uncached/device**.

**G9 — PL2 integration.** Documented; **out of v2** (R4/V4).

### 0.4 Verified model facts (audit evidence)

| # | Claim | Verified | Evidence |
|---|---|---|---|
| **R1** | Vector: declared-but-unwired | Vector cluster declared (`params.py`: `IssueWidth_Vector=1`, `Cluster_Base_Vector=56`, `VecElemDataWidth=64`, `OpClass_SimdAdd="SimdAddOp"`; `decode_cl.py` OpClass 18/19). **No vector load/store anywhere**: zero hits for `vle/vse/vluxei/VectorLoad` in `pymtl3/`; no `numLsElem`; nothing in `lsq_dcache_ifc.py` | `params.py` L224/L250/L358/L421; `decode_cl.py` L133-134 |
| **R4** | Vector register-file scaffolding **does** exist | `PhysRegFileCL` has Vec/VecElem/VecPred classes; `rename_cl.py` allocates all three freelists; `rename_scoreboard_vec_ifc.py` exists. Model vector widths: `VecDataWidth = 128` (= VLEN), `VecElemDataWidth = 64` | `phys_reg_file_cl.py` L5/L67-76/L104-115; `rename_cl.py` L258-260; `params.py` L223-226 |
| **R2** | TLB carries no memory type | `DTLBToLSQResp` = `(valid, tag, paddr, fault, miss)` only; PMP/PMA zero hits; no uncache/MMIO file in `pymtl3/` | `interfaces/lsq_dtlb_ifc.py` |
| **R5** | PL2 is a stub and is **not wired to O3** | `pl2_cache.py` = 210 lines, `pending_requests` dict, no cache arrays; wired only via `core.dmem_request` which `O3CoreCL` lacks | `pl2_cache.py` L17-97; `pyo3_cpu_cl.py` L49-64; `o3_core_cl.py` L24 |
| **R6** | No L1 D-Cache block; **interfaces are TB-served** | `pymtl3/o3/` has only `icache_cl.py`; the TB overrides all four LSQ memory callers | `dtlb_probe_cl.py` L137-138/293-295/346-348; `o3_core_cl.py` L14-17; `o3-block-tests/Testbench/conftest.py` L209-219 |
| **R3** | RAR justified despite single-core | See §0.2.1 #1 | `lq_core_cl.py` L1178-1192; `interfaces/snoop_ifc.py`; spec §7.2 |
| **R7** | XiangShan vector LS decomposition | 3 levels (instruction → uops by LMUL → flows → accesses); `numLsElem` = entries per uop; **hardwired to 1 with `GenRealFlowNum` imported-but-never-called**; merge buffers sized 16/8 but **no merge-buffer module exists**; `Mgu` does the register-side merge | `UopNumModule.scala`; `VecCommon.scala`; `VirtualLoadQueue.scala` L93/L106-108/L170-196; `VirtualStoreQueue.scala` L180; `Rename.scala` L36/L367/L378-384; `Mgu.scala` |

### 0.5 XiangShan vector LS decomposition (verified against kunminghu-v3 source)

Source: `C:\Users\chenpeng\Downloads\XiangShan-kunminghu-v3` (checked 2026-10-02).

#### 0.5.1 What a "flow" is

A **flow** is *one memory access inside one vector uop*. For `vle32.v`,
LMUL=2, VLEN=128:

1. **Instruction → uops (decode, by LMUL).** `UopNumDecoder` splits it into
   **2 uops**; each uop owns **one VLEN-sized chunk = 16 B = VLENB**
   (`MulDataSize(lmul ≥ 1) = 16`).
2. **Uop → flows.** That chunk is accessed as **4 flows** of 4 B each
   (`GenRealFlowNum = MulDataSize(emul) >> eew` = 16 / 4). Unit-stride is the
   exception: `alignTypes = 5` includes a 128-bit element type, so an aligned
   unit-stride uop can be **one flow covering the whole 16 B chunk** — the
   nearest thing to a "VLEN-size AGU".
3. **Flow → access.** One flow = one address + one byte mask + one D-Cache
   access; its bytes land at byte offset `elemIdxInsideVd` / `reg_offset` inside
   the destination register, and later merge into the whole-register write.

#### 0.5.2 Is one flow one LSQ entry? — **architecture: yes; shipped code: no**

**The architecture allocates one LSQ entry per flow.** Evidence:
- `VirtualLoadQueue.scala:93` — `vLoadFlow = numLsElem`;
- `:106-108` — `enqNumber = Σ vLoadFlow`, i.e. **the enqueue pointer advances by
  `numLsElem` per uop**;
- `:170-196` — the **whole range `[lqIdx, lqIdx + numLsElem)`** is allocated to
  one uop: every entry in the range receives the same `robIdx`, the same
  `isvec`, and `committed = false`;
- `VirtualStoreQueue.scala:180` — `dataEntries(i).reqNum := uop.numLsElem`
  (physical slots per virtual entry);
- `LSQWrapper.scala:415-416` — per-dispatch-slot element sums.

So `numLsElem` literally means "entries for this uop's flows" ⇒ **1 flow = 1
LSQ entry**.

**But the shipped snapshot drives it to 1** (one entry per uop):
- `Rename.scala:367` — `u.numLsElem := 1.U`, unconditional, no vector override;
- `Rename.scala:378-384` — `lsqIdxStart == lsqIdxEnd` (zero-length range);
- `Rename.scala:36` **imports** `GenRealFlowNum` / `GenUSWholeEmul` — and
  **`GenRealFlowNum` has zero call sites anywhere in the tree** (grep confirms);
- `NewLoadUnit.scala:1591` — `isLastElem := DontCare // TODO: remove this`.

**Decision (R5/V1′): v2 implements the designed architecture —
one LSQ entry per flow, `numLsElem = flowNum`.** Rationale: (i) it is what
VLQ's range-allocation and VSQ's `reqNum` were built for; (ii) it is the
user-stated reason for keeping VSQ (vector store insertion); (iii) the shipped
`1` reads as an unfinished state — dead import, zero-length index range,
`DontCare` last-element flag. Consequences v2 must absorb:
- dispatch must reserve `numLsElem` entries **atomically** (all-or-nothing);
- squash/redirect recovery must cancel **whole ranges**, not single entries;
- VLQ `committed` semantics must be per-uop (a uop completes when all its flows
  have written back), while entries are per-flow — define this explicitly in the
  VLQ sub-block spec.

#### 0.5.3 Level 1 — instruction → uops, at decode, by LMUL

`UopNumDecoder` (`backend/vector/Decoder/UopNumModule.scala`) emits `uopNumOH` ∈
{1,2,4,8}: non-segment `uopNum = max(1, LMUL × EEW / SEW, LMUL)`; segmented
`× (nf+1)`; widening (WVV/WVW/VVW/VWREDU/VWREDO) `LMUL × 2`. **LMUL is consumed
at decode, not inside the LSQ.** LMUL ≤ 1/2 yields 1 uop.

#### 0.5.4 How many flows — and VLEN configurability

- flows per uop = `GenRealFlowNum` = `MulDataSize(emul) >> eew`; with EMUL ≥ 1
  the chunk is `VLENB = VLEN/8` bytes, so **flows = VLEN / EEW**:
  e8 → `VLEN/8`, e16 → `VLEN/16`, e32 → `VLEN/32`, e64 → `VLEN/64`.
- **Maximum flows per VLEN chunk = VLEN / EEW_min = VLEN / 8** (e8 case).
  VLEN=128 → **16**; VLEN=256 → 32; VLEN=512 → 64.
- Per *instruction* the ceiling is `uopNum × flowsPerUop`
  ≤ `LMUL × VLEN/EEW`, capped by `vl`.
- **XiangShan hardcodes `maxFlowNum = 16`**, `maxElemNum = 8 × 16 = 128`,
  `elemIdxBits = 8` — while `NumLsElem.width = log2Up(VLEN/minVecElen)+1` **is**
  derived from VLEN. At any VLEN ≠ 128 those constants disagree.
- **v2 decision (V6):** support the full XiangShan EEW set **{8, 16, 32, 64}**.
  Flow ceiling = `VLEN / minEEW` = **VLEN / 8** → **16 flows** at VLEN=128
  (32 at VLEN=256, 64 at VLEN=512). `maxFlowNum` and `NumLsElem.width` are
  **both derived from VLEN** — never hardcoded — so the XiangShan
  inconsistency (`maxFlowNum = 16` fixed vs VLEN-derived field width) is not copied.
  The CL model's `VecElemDataWidth = 64` must therefore be replaced by a
  per-uop EEW field, not reused as the element granularity.

#### 0.5.5 What the merge buffer is

A merge buffer is the **gather stage between memory flows and the vector
register write**.

- **Why it must exist:** a uop's flows return at different times (different
  lines, replays, out of order), each carrying bytes for a byte range inside the
  destination register — but the rename/scoreboard expects **one writeback for
  the whole (VLEN-wide) destination register**, with mask + tail policy (`vma` /
  `vta`), `vstart`, and possibly first-fault semantics. Something has to hold
  per-flow bytes until the uop is complete, then emit one write.
- **In XiangShan:** `VlMergeBufferSize = 16` (load) and `VsMergeBufferSize = 8`
  (store) — `Configs.scala:113-114`; the buffer index `mbIndex` is written into
  the LQ entry (`NewLoadUnit.scala`) and carried in `vecReplay`, so a replayed
  flow returns to the **same** buffer slot.
- **Found in this snapshot:** there is **no merge-buffer module** (grep
  `class MergeBuffer` = 0 hits) — only the size params and the index fields.
  The actual merge into the destination register is done by **`Mgu`**
  (`backend/fu/vector/Mgu.scala`), a merge/gather unit that merges source data
  into `vd` handling `eew`/`vsew`/`vlmul`/`vstart`/`vl`/`narrow`/mask/tail.
  So: **memory-side buffer declared-but-absent; register-side merge present.**
- **v2 decision (V7): one merge buffer slot per vector uop** — not a Vlmb/Vsmb
  pair. The slot holds `maxFlowNum` flow records keyed by `mbIndex`/
  `elemIdxInsideVd` (plus `vecActive`, mask, `reg_offset`); when the uop's
  flows are complete it emits **one whole-register `vldout` write** through
  an Mgu-equivalent (mask/tail/`vstart` policy). Load and store share the same
  structure. Rationale: XiangShan's split pair has no implementation to copy,
  and one slot per uop keeps allocation trivially deadlock-free.

#### 0.5.6 No AGU module; queues are shared

There is **no module named AGU** anywhere in the tree (grep `AGU` = 0 hits).
Element addresses come from `base + elemIdx*eew` (unit/stride) or an
index-vector element (indexed), computed in the load/store pipeline.
Queues are **shared with scalar** — `mem/lsqueue/` has no vector-only queue
(VirtualLoadQueue, LoadQueue, LoadQueueRAR, LoadQueueRAW, LoadQueueReplay,
LoadQueueUncache, NewStoreQueue, VirtualStoreQueue all serve both). What is
separate is the execution side: `VStdExeUnit` (vector store data),
`NewLoadUnit` (loads), and `HybridUnit` (compiled out by
`MemBlock.scala:457 require(HyuCnt == 0)`).
### 0.6 Who splits what: decode / rename / LSQ (R7/V9)

The vector decomposition is split across three owners; LSQ v2 owns only the last one.

| Owner | Responsibility | Output the next stage sees |
|---|---|---|
| **Decode** | instruction → **uops** by LMUL (1/2/4/8), ×(nf+1) for segments, ×2 for widening, plus EEW:SEW ratio cases for indexed (`UopNumDecoder`-equivalent) | N uops, each carrying `lmul`, `sew`, `eew`, `vl`, `vstart`, `uopIdx`, `nf` |
| **Rename** | assigns **`numLsElem`** (= flows in this uop) and the **`lsqIdx` range** `[start, start+numLsElem)`; pre-calculates LSQ pointers | a uop with a reserved entry range |
| **LSQ v2** | consumes a **VLEN-sized uop** and owns everything **inside** it: flow addressing, per-flow entries, forward/RAW/RAR per flow, replay, merge, `vldout` writeback | — |

Consequences written into the plan:
- The decode/rename work is **required but not an LSQ-v2 file change**; it tracks as a coordinated batch with a frozen hand-off contract (the uop fields above). LSQ v2 must not silently assume those fields exist — the contract is part of E4.
- Verified today: `decode_cl.py` / `rename_cl.py` contain **zero** hits for `uopIdx`/`vtype`/`vsetvl`/`vl`/`vstart`/`numUop`, so this is greenfield there too.
- **Vector port params (R7/V10):** `VLoadPorts`, `VStoreAddrPorts`, `VStoreDataPorts` — default **1 each** — count **VLEN-sized uops accepted per cycle**, not flows. Flow issue rate *inside* one uop is a separate, tunable knob (default: 1 flow/cycle, serialized within the uop). These are new params, distinct from the scalar `LoadPorts=3` / `storeAddrPorts=2` / `DcacheWritePorts=1`.
### 0.7 Capacities and vector correctness boundary (R8)

**Queue capacities (V13 — XiangShan values adopted verbatim):**

| Structure | Size | Note |
|---|---|---|
| VirtualLoadQueue (VLQ) | **120** | strict FIFO; a vector uop reserves `numLsElem` consecutive entries |
| LoadQueueRAR | **96** | FreeList, hashed partial-PA CAM |
| LoadQueueRAW | **56** | FreeList, registration-based |
| LoadQueueReplay (LRQ) | ~~**= VLQ (120)**~~ independent | ~~follows invariant (d), LRQ capacity == VLQ capacity~~ **SUPERSEDED (ADR 0043 §6a):** `LRQSize` is an independent Block §2 throughput parameter — the LRQ==VLQ tie is superseded |
| VirtualStoreQueue (VSQ) | **128** (virtual entries) | ~~`reqNum` physical slots per entry~~ **SUPERSEDED (ADR 0043 §2/§7a):** free-list `nsLsElem`/`psLsElem` credits — no per-entry `reqNum` slot array |
| PhysicalStoreQueue (PSQ) | **64** (physical slots) | data + ctrl entries |
| Merge buffer | **1 slot per in-flight vector uop** (V7) | holds `maxFlowNum` flow records |

Rationale for copying XiangShan rather than sizing down: comparability with the spec, and the multi-entry vector reservation needs the headroom anyway. Accepted cost: larger structures hide pressure problems and slow simulation, so the parity suite must also be run with a **scaled-down config** to prove v2 is not just winning by being bigger.

**Vector correctness boundary (V15 + V16):**

| Feature | In v2? | Consequence |
|---|---|---|
| Element **mask** (`vma`) | **yes** | per-flow `vecActive`/mask must be carried on the LQ entry and in `vecReplay`; ~~masked-off flows still occupy entries but issue no access~~ **SUPERSEDED (ADR 0043 §2):** masked-off/skipped flows allocate nothing — the entry simply does not exist |
| **Tail** policy (`vta` — undisturbed/agnostic) | **yes** | the merge buffer must distinguish written bytes from preserved old bytes before the whole-register write |
| **`vstart`** | **yes** | flows before `vstart` are skipped; needs `elemIdx` ≥ `vstart` gating and the XiangShan `elemIdxMapVdIdx`-style mapping |
| **Full first-fault** (unit-stride fault-only-first) | **yes** (V16) | the merge buffer must support **partial success**: elements up to the faulting one are committed, `vl` is truncated, and the uop reports the trap — i.e. the buffer needs a per-element valid bitmap, not just a completion counter |

These four are the main reason the merge buffer is a real structure rather than a counter. They also mean vector exceptions cannot reuse the scalar 'whole instruction faults' path unchanged.



---

## 1. Skeleton — from-scratch rebuild, test-driven (replaces options A/B)

Options A (focused fix) and B (Sbuffer stage) are **withdrawn**. v2 is a
clean-room rebuild of the LSQ driven by tests.

### 1.1 Rebuild strategy

- **Clean-room package:** new `pymtl3/o3/lsq_v2/` holding VLQ, LoadQueueRAR,
  LoadQueueRAW, LRQ, VSQ, PSQ, VectorLSQ, and the v2 `LSQParentCL`. v1 files
  (`lq_core_cl.py`, `sq_store_cl.py`, `lsq_parent_cl.py`) stay untouched until
  cutover.
- **Cutover — hard swap, no v1 fallback (R5):** the LSQ instantiation in
  `IEWCL` is swapped to v2 and **v1 is deleted**; there is **no runtime A/B
  switch, no shadow v1, no fallback path**. The only rollback is git.
  Consequence: the Batch-0 parity baseline must be solid before cutover, and
  v1's block tests are retired at that moment.
- **Why not in-place:** the existing files encode v1's internal contracts
  (`older_stores_scanned`, `sq_snap/sq_alloc`, per-entry FSM). Editing them
  incrementally is exactly what produced the ADR drift recorded in the GHR work
  (ADR-0023/0042). Tests-first on a clean tree keeps the spec authoritative.

### 1.2 TDD loop

For every sub-block: **write the failing test → implement → green → refactor**.

1. **Red:** author `pymtl3/o3-block-tests/<Block>/test_*.py` from the XiangShan
   spec + the v1 external contract. Tests encode *behaviour*, not internals.
2. **Green:** implement the minimum structure that passes.
3. **Refactor:** only with tests green. det=1 (`PYMTL3_DETERMINISTIC_SCHED=1`)
   for every run — no id()-based scheduling in comparisons.

Existing `LQCore` / `SQStore` / `LSQParent` block tests assert **v1 internals**
and are **not** reusable as regression; they are retired at cutover. The parity
regression is the riscv bare-metal suite (§4), which is behaviour-level.

### 1.3 Bring-up order (walking skeleton first)

| Step | Target | Test gate |
|---|---|---|
| 0 | Freeze the **v1 det=1 baseline** for the parity suite | baseline recorded, re-runnable |
| 1 | Walking skeleton: v2 `LSQParentCL` that only allocs/deallocs | scalar loads/stores complete, zero forwarding |
| 2 | PSQ forwarding + VLQ bookkeeping | `rv64ui-p-sw/sh/sb/sd` parity |
| 3 | **LoadQueueRAW + LoadQueueRAR** + violation path | lrsc parity + RAR injector tests |
| 4 | LRQ cause codes + MDP/strict | squash count ≤ baseline |
| 5 | VSQ/PSQ multi-slot: barrier placeholders **then** vector multi-entry | placeholder + vector-alloc tests |
| 6 | Vector: uop insertion → flow addressing → writeback/merge | new vector tests |
| 7 | memoryType plumbing (PMA+PBMT classifier, probe skip) | uncache/device tests |
| 8 | Cutover + v1 removal | full parity suite green |

### 1.4 Interface contract: frozen + approved extensions

**Frozen (v1 callers must not change):**
`insert_load`/`insert_store`, `execute_load`, `execute_store_addr`,
`execute_store_data`, `commit_loads`, `commit_stores`, `nonSpecInstReady`,
`ic_squash`, `violation_ack`, `tlbi_inv`/`tlbi_sync_comp`,
`dcache_load_pa_req`/`dcache_store_pa_req` + resp channels, `translate`
(shared DTLB 3-way), `lsq_execute_resp` bundle, `violation_signal` (+payload),
`fu_real_complete`/`sb_setReg`/`fu_early_complete`/`fu_nack`,
`bc_contribution` (`bc_free_lq_entries`/`bc_free_sq_entries`/
`bc_iew_has_stores_to_wb`), status outputs.

**Approved extensions (~~each needs an ADR~~):** **SUPERSEDED (ADR 0043 §14 G-2, §16–§17, §20 M4):** the approvals live in ADR 0043, not in per-extension ADRs — E1–E3 have none, and this E1–E4 table omits E5, `g-18`, `g-frag1` and §20 M4's 6-field port widening.

| ID | Extension | Driver | Shape |
|---|---|---|---|
| **E1** | snoop/release protocol for RAR | R2 | `snoop_inv` stays v1-callable but gains XiangShan release/probe semantics: line-address release sets `released` on matching RAR entries. **Ships with a testbench release injector** (R4/V2). |
| **E2** | `memoryType` in the DTLB response | R3 | `DTLBToLSQResp` gains a 5-value type field (XiangShan §10.2), produced by a **config address-range PMA + PTE PBMT classifier** (R4/V3). |
| **E3** | `memoryType` on the L1 probe and the D-Cache PA access | R3 | `VAProbeReq`/`VAProbePA` and `LoadToDCacheReq`/`StoreToDCacheReq` carry the type. **Uncached/device never initiates an L1 probe.** Served by the TB today, by PL2 later. |
| **E4** | Vector access + writeback | R3/R7 | (a) the **uop hand-off contract**: decode/rename deliver a VLEN-sized uop carrying `numLsElem`, `vl`, `sew`, `lmul`, `eew`, `uopIdx`, `nf`, plus the reserved `lsqIdx` range; (b) vector writeback channel (`vldout` + merge); (c) a **dedicated VStd execution unit** feeds vector store data into the PSQ (V12). |

**Not in v2:** PL2 buffer-empty fence visibility; O3↔PL2 wiring.

**Free (LSQ-internal):** `forward_query`, `violation_push`/`check`, dependents
broadcast, all queue-internal pointer and FreeList shapes.

---

## 2. v2 Architecture (final)

```
LSQParentCL v2  (clean-room, pymtl3/o3/lsq_v2/)
├── VirtualLoadQueue (VLQ)      — order ledger; alloc / ldWbPtr / walk-all flush
│                                 recovery; a vector uop reserves `numLsElem`
│                                 CONSECUTIVE entries [lqIdx, lqIdx+numLsElem)
│                                 = ONE ENTRY PER FLOW (R5); `committed` is
│                                 per-uop (all flows written back)
├── LoadQueueRAR                — ← IN SCOPE (R2). Registration-based RAR
│                                 violation detection: FreeList + hashed
│                                 partial-PA CAM; `released` set by the E1
│                                 release/probe port (testbench injector);
│                                 hit → flushAfter from the violating load's
│                                 own PC; the OLDER load's result is PRESERVED
│                                 (unlike v1's blanket re-exec)
├── LoadQueueRAW                — registration-based RAW detection (FreeList;
│                                 needEnqueue = an older un-translated store
│                                 exists; store-translate CAM query;
│                                 same-cycle oldest-wins; full → C_RAW Nack
│                                 → LRQ)
├── LoadQueueReplay (LRQ)       — lean retry scheduler; C_MA / C_FF / C_TM /
│                                 C_SO / C_ST + `vecReplay` fields (elemIdx,
│                                 mbIndex, elemIdxInsideVd, vecActive, mask);
│                                 oldest-first; re-issue into the load pipeline
├── VirtualStoreQueue (VSQ)     — store order ledger; pure post-commit retire
│                                 walk; ~~`reqNum` = numLsElem physical slots per
│                                 virtual entry (vector + barrier placeholders
│                                 ADR 0041)~~ [SUPERSEDED (ADR 0043 §2/§7a):
│                                 free-list nsLsElem/psLsElem credits — no
│                                 per-entry slot array; barrier placeholders are
│                                 VSQ-only with no PSQ slot (ADR 0043 §10)];
│                                 walk-all flush recovery
├── PhysicalStoreQueue (PSQ)    — data+ctrl entries; `memoryType` recorded at
│                                 STA; forwarding (incl. issued successful SC);
│                                 write engine drains DIRECT to
│                                 dcache_store_pa_req (no Sbuffer in the LSQ)
├── VectorLSQ                   — uop (LMUL; one VLEN-sized chunk) → flows
│                                 (element accesses; ceiling VLEN/8 = 16 at
│                                 VLEN=128, derived) → accesses; addressing modes:
│                                 **unit-stride** (aligned → one 128-bit whole-chunk
│                                 flow), **strided**, **indexed**, **segment (nf)**;
│                                 flow bytes gather in ONE per-uop MERGE BUFFER slot
│                                 keyed by mbIndex / elemIdxInsideVd, then a single
│                                 whole-register `vldout` write (Mgu-equivalent);
│                                 readiness broadcasts (stAddrReadyVec /
│                                 stDataReadyVec)
├── StoreSetCL (MDP)            — + strict bit w/ strictResetPeriod;
│                                 clear_lfst fix; LFST wakeup feeds LRQ C_MA
└── DTLBProbeCL                 — + memoryType field (E2); skips the L1 probe
                                  for uncached/device (E3)
```

**Queue inventory (scalar / vector sharing — nothing is vector-only):**

| Queue | Scalar | Vector | Notes |
|---|---|---|---|
| VirtualLoadQueue | yes | yes | vector uop reserves `numLsElem` entries (1 per flow) |
| LoadQueueRAR | yes | yes | NC loads exempt (`released` preset) |
| LoadQueueRAW | yes | yes | registration-based |
| LoadQueueReplay | yes | yes | `vecReplay` fields (elemIdx, mbIndex, …) |
| LoadQueueUncache | **no** | **no** | **OUT of v2 (R9)**: no Uncache buffer; NC/MMIO use the normal pipeline (L1 probe skipped per memoryType) + LRQ replay; no MMIO ROB-head ordering (TB-served memory) |
| VirtualStoreQueue / PSQ | yes | yes | ~~`reqNum` slots per entry (vector + placeholders)~~ **SUPERSEDED (ADR 0043 §2/§7a, §10):** free-list `nsLsElem`/`psLsElem` credits; placeholders are VSQ-only |
| Merge buffer | — | yes | flow-gathering before whole-register writeback |

Upstream (not LSQ files, but required): **decode** splits instructions into VLEN-sized
uops (LMUL/nf/EEW:SEW); **rename** assigns `numLsElem` and the `lsqIdx` range; a
dedicated **VStd execution unit** delivers vector store data into the PSQ.

Downstream (not in v2): **PL2** will own the Sbuffer and, eventually, expose
buffer-empty for fence gates.
buffer-empty for fence gates.

Dropped vs XiangShan: `HybridUnit`, Uncache queue **OUT of v2** (R9: in-pipeline + LRQ replay instead),
Sbuffer *in the LSQ*, pre-commit, WPU/LWT/LVP, MSHR/bank, AtomicsUnit bypass,
LRQ cooldown/special-mode, CBO FSM (ADR 0018 stays), **O3↔PL2 wiring** (deferred).
**RAR and vector are NOT dropped.**

---

## 3. Batches (TDD-driven)

0. **Batch 0 — baseline & harness.** Record the det=1 v1 baseline; stand up the
   `lsq_v2` skeleton + a CI entry for the new block tests.
1. **Spec batch.** Author/rewrite `LSQ_Block_Spec.md` §2/§3/§6/§7 for v2; new
   sub-block specs **VLQ / LoadQueueRAR / LoadQueueRAW / LRQ / VSQ / PSQ /
   VectorLSQ**; StoreSetCL strict/clear update; `DTLBProbeCL` memoryType
   addendum; CONTEXT.md glossary. Design points to close **in spec**:
   (a) vector allocation — **RESOLVED (R5): one LSQ entry per flow,
   `numLsElem = flowNum`**; dispatch reserves ranges atomically, redirect
   cancels whole ranges, VLQ `committed` is per-uop;
   (b) flow issue rate — **RESOLVED (V10): vector ports are separate params
   `VLoadPorts` / `VStoreAddrPorts` / `VStoreDataPorts` (default 1 each), counted in
   VLEN-sized uops per cycle; flows inside a uop default to 1/cycle and are tunable**;
   vector uop, shared by load and store**;
   (d) ~~LRQ == VLQ capacity invariant (LRQ = 120, follows from V13)~~ **SUPERSEDED (ADR 0043 §6a):** `LRQSize` is an independent Block §2 throughput parameter — the LRQ==VLQ tie is superseded;
   (e) queue sizes — **RESOLVED (V13): XiangShan values adopted verbatim**; also
   require a scaled-down config in the parity suite so wins are not just size;
   (f) E1–E4 exact signatures (incl. the decode/rename → LSQ uop contract);
   (g) PMA config surface — **RESOLVED (V11): injected at construction / by the
   testbench, so each test can declare its own device/NC ranges**; (h) VLEN/EEW
   derivation — **RESOLVED (V6)**; (i) `has_stores_to_wb` future re-definition when
   PL2 buffers (document only).
2. **Batch L** — VLQ + LRQ + load pipeline: replay = LRQ re-issue; TLBI re-homed.
3. **Batch S** — VSQ + PSQ + write engine: STA/STD write paths, `memoryType` at
   STA, forwarding incl. issued-SC, pure post-commit retire walk, multi-slot for
   barrier placeholders (ADR 0041) and ~~vector `reqNum`~~ **SUPERSEDED (ADR 0043 §2/§7a):** free-list `nsLsElem`/`psLsElem` credits — no `reqNum` slot array.
4. **Batch R** — LoadQueueRAW **+ LoadQueueRAR** (one implementer; they share
   `LqPAddrModule`/FreeList per spec §7.6): RAW nuke payload `rob_idx`/`sre_id`
   per ADR 0042 anchor law; RAR `released` marking off the E1 port with the
   "keep the older load" repair. **Ships with the testbench release injector.**
5. **Batch M** — StoreSet strict mode + `clear_lfst` fix + LRQ C_MA wiring.
6. **Batch VEC** — VectorLSQ (scope V8 = **full**): range allocation → flow
   addressing → merge buffer → `vldout` writeback; vector readiness broadcasts;
   `vecReplay` in LRQ; plus the **VStd execution unit** that feeds vector store
   data into the PSQ (V12). Order: unit-stride (incl. aligned 128-bit
   whole-chunk) → strided → indexed → segment (nf, with EEW/SEW ratio uop
   splitting). Tests authored from §0.5/§0.6 before any code, one test file
   per addressing mode.
   **Batch VEC-D** (coordinated, separate files, **stub-first — V14**): a decode/
   rename **stub that emits synthetic VLEN-sized uops** is built first so LSQ vector
   block tests run from day one; the real decode-side uop splitting and
   rename-side `numLsElem`/range assignment proceed **in parallel**, against the
   frozen hand-off contract in E4(a). LSQ v2 must never block on VEC-D.
7. **Batch MEM** — memoryType: PMA+PBMT classifier, `DTLBToLSQResp` field,
   propagation to L1 probe and D-Cache PA access, **probe skipped for
   uncached/device**, PSQ stores the type.
8. **Batch V** — validation (§4), then **hard cutover and v1 deletion** (no
   fallback path).

**Explicitly not a v2 batch:** O3↔PL2 wiring and the PL2 Sbuffer (R4/V4).

---

## 4. Validation Plan

Per project rule: **local targeted tests only; full regression → remote farm.**

- **Parity suite (must not regress):** `rv64ua-p-lrsc` (cap 60000),
  `rv64ua-v-lrsc` (cap 200000), `rv64ua-vv-lrsc` — violations 1007/963 →
  near-0, cycles strictly down (V2-F1/F2/F4); `rv64ui-p-sw/sh/sb/sd`.
- **Vector (new):** no vector riscv test runs today; one test file per
  addressing mode — **unit-stride** (aligned whole-chunk 128-bit + unaligned
  per-element), **strided**, **indexed**, **segment (nf)** — plus ~~range-allocation
  tests (a uop reserving `numLsElem` entries; redirect cancelling the whole
  range)~~ **SUPERSEDED (ADR 0043 §6a):** the per-flow range reservation and its
  whole-range cancel are retired (VLQ is per-uop, LRQ is per-cflow), so
  **do not execute these two tests as written**; merge tests (flows out of order → one whole-register writeback),
  **mask tests** (~~masked-off flows occupy entries but issue no access~~ **SUPERSEDED (ADR 0043 §2):** masked-off/skipped flows allocate nothing — assert that no entry is created),
  **tail/`vta` tests** (preserved vs written bytes), **`vstart` tests**,
  and **first-fault tests** (partial success: elements before the fault committed,
  `vl` truncated, trap reported).
- **memoryType (new):** classifier unit tests (PMA range + PBMT override) with the
  PMA table **injected per test** (V11) — a test declares its own device/NC range —
  plus a probe-skip assertion (uncached/device issues **no** `VAProbeReq`) and a
  check that the D-Cache PA request carries the type (asserted at the TB responder).
- **RAR (new, with the injector):** assert `released` set, selective
  `flushAfter` fires, and the older load's result is preserved.
- **Regression:** rv64ua-p suite + rv64ui-p neighbours; det=1 A/B against the
  Batch-0 baseline via git; `PYO3_SS_STATS` / `PYO3_DISABLE_STORESET`
  instrumentation (`_ss_instrument.py` pattern, sa-*-pymtl3 copy discipline).
- **Cutover gate:** because there is **no v1 fallback**, cutover requires the
  full parity suite green, not a subset.
- **Metrics:** cycles, `all_squashes`, violations trained, `fwd_forwarded`,
  `fwd_waiting_data`, `set_dependent` success, `clear_lfst` fire count, vector
  element throughput, probe-skip count, LSQ entries reserved per vector uop.
- **Hygiene:** CRLF check on every written file (`crlf == 0`); det=1 always.

---

## 5. Spec / ADR Impact

- **Rewrite:** `LSQ_Block_Spec.md` §2.4 (forwarding matrix, SC row), §1.12
  (broadcast timing), §3.6/§3.9 (SC forward rule), §7 (violations).
- **New sub-block specs:** VLQ, **LoadQueueRAR**, LoadQueueRAW, LRQ, VSQ, PSQ,
  VectorLSQ. **Retire:** `LQCoreCL_SubBlock_Spec.md`,
  `SQStoreCL_SubBlock_Spec.md` at cutover.
- **New ADRs required:** **SUPERSEDED (ADR 0043 §14 G-2, §16–§17, §20 M4):** ADR 0043 now exists as the ruling record; where an item below concerns a frozen-port extension the approval was made there, not in a per-extension ADR — §14 G-2 adds E5, §16/§17 add `g-18` (barrier widening) and `g-frag1` (bit retention), §20 M4 adds the 6-field vector-execute-port widening.
  - **LSQ v2 from-scratch TDD rebuild; hard cutover, no v1 fallback.**
  - ~~**Vector LSQ allocation: one LSQ entry per flow** (`numLsElem = flowNum`),
    including the definition of "flow", max-flow derivation from VLEN, and
    range-cancel semantics on redirect (deviation note: XiangShan *ships* 1).~~ **SUPERSEDED (ADR 0043 §1/§2/§6a):** ADR 0043 exists and replaces the per-flow/range model with cflows, a per-uop VLQ and a free-list PSQ — range-cancel is retired.
  - **Merge buffer** — what it is, ownership, sizing.
  - **memoryType: DTLB response field + PMA/PBMT classifier + propagation +
    L1-probe skip for uncached/device** (E2/E3).
  - **RAR + snoop/release interface alignment** (E1), incl. the mandatory
    testbench release injector.
  - **ADR 0035 addendum** — `clear_lfst` gating deviation record.
  - *Future (not v2):* Sbuffer ownership in PL2 + fence visibility; O3↔PL2
    wiring.
- **Superseded/retired:** the 2026-08-27 "SC never forwards" decision (V2-F1);
  ADR 0016's blanket `possible_load_violation` (replaced by RAR).
- **Flagged spec gaps:** (i) G6 `clear_lfst`; (ii) G9 O3↔PL2 unwired
  (deferred); (iii) PMA config surface; (iv) `has_stores_to_wb` when PL2
  eventually buffers; (v) XiangShan's `maxFlowNum = 16` is hardcoded while
  `NumLsElem.width` is VLEN-derived — do not copy that inconsistency.

---

## 6. Risks & Open Items

1. **Vector is greenfield and spans three blocks.** Full addressing coverage
   (incl. segment) needs decode-side uop splitting and rename-side
   `numLsElem`/range assignment — **outside the LSQ** (§0.6, Batch VEC-D).
   Risk: LSQ v2 can be code-complete and still have no vector uop to consume.
   Mitigation: freeze the hand-off contract (E4a) first and build a decode/rename
   stub that emits synthetic VLEN-sized uops for LSQ block tests. No
   ISA-level vector test runs today either.
1b. **XiangShan-sized queues can mask regressions (V13).** With VLQ 120 /
   VSQ 128, capacity stalls largely disappear, so a v2 win may be size, not
   design. Mitigation: run the parity suite in a scaled-down config too, and
   report both.
1c. **Vector semantics are now heavy (V15/V16).** mask + tail + `vstart` +
   full first-fault means the merge buffer needs per-element state and vector
   exceptions cannot reuse the scalar path. This is the largest single
   correctness risk in v2; keep it test-first and consider landing scalar v2
   before the vector semantics are complete.
   will be model-level block tests. Acceptance criteria must precede code.
2. **RAR depends on an injector.** Structure present ≠ behaviour validated.
3. **memoryType needs a PMA config surface** — a new params-level address-range
   table.
4. **Per-flow allocation (R5) is more expensive than per-uop**: atomic range
   reservation, range-cancel on redirect, per-uop completion tracking across
   per-flow entries. This is the main new complexity in v2.
5. **XiangShan ships `numLsElem = 1`** — v2 deliberately deviates from the
   shipped value; record it as an explicit, justified deviation so nobody
   "fixes" it back later.
6. **O3↔PL2 is unwired and out of v2.** Later PL2 buffering brings the fence
   -visibility change; audit `has_stores_to_wb` consumers then.
7. **No v1 fallback** — cutover is all-or-nothing; the Batch-0 parity baseline
   and the new block tests are the only safety net.
8. **`isLastElem` is `DontCare` in XiangShan** (`NewLoadUnit.scala:1591`) —
   do not copy that field's semantics blindly.
9. **CRLF discipline** on all new files.
10. **The plan file was externally reverted once** (17:14, 2026-10-02). Keep
    §7 revision history and re-check anchors after any unexplained edit.

---

## 7. Revision history

| When | Version | Change |
|---|---|---|
| 2026-10-02 (morning) | R1 | grill round 1: scope, SC forward, strict, Sbuffer |
| 2026-10-02 (midday) | R2 | grill round 2: RAW/RAR/LRQ/pre-commit; RAR promoted in |
| 2026-10-02 (afternoon) | R3 | full audit + rewrite: vector IN, memoryType IN, Sbuffer → PL2, frozen+E1–E4, TDD skeleton; §0.5 source cross-check |
| 2026-10-02 17:14 | — | **file reverted to the R1 draft by an unexplained external write**; restored at 17:40 (copy: `.workbuddy/plan-lsq-v2-reverted-copy-20261002-1714.md`) |
| 2026-10-02 (evening) | R4 | V2 = testbench RAR release injector; V3 = config PMA + PBMT; V4 = O3↔PL2 wiring & PL2 Sbuffer out of v2 |
| 2026-10-02 (night) | R5 | V1 **reversed on evidence** → **one LSQ entry per flow** (`numLsElem = flowNum`, XiangShan's designed allocation, not its shipped 1); flow ceiling derived from VLEN; merge buffer defined; **hard cutover, no v1 fallback** |
| 2026-10-02 (late) | R6 | V5 per-flow **confirmed**; V6 = EEW {8,16,32,64}, flow ceiling VLEN/8 = 16 @ VLEN=128, all constants VLEN-derived; V7 = **single per-uop merge buffer**; V8 = vector scope **full** (unit-stride incl. whole-chunk, strided, indexed, segment) |
| 2026-10-02 (night) | R7 | V9 = vector uop split belongs to **decode + rename**, LSQ consumes VLEN-sized uops and owns flows (new §0.6 + Batch VEC-D); V10 = separate vector port params `VLoadPorts`/`VStoreAddrPorts`/`VStoreDataPorts` (1 each, uops/cycle); V11 = PMA table injected at construction / by TB; V12 = dedicated **VStd execution unit** for vector store data |
| 2026-10-02 (night) | R8 | V13 = XiangShan queue sizes adopted (VLQ 120 / RAR 96 / RAW 56 / LRQ 120 / VSQ 128 / PSQ 64) + scaled-down parity config required; V14 = decode/rename **stub first**, LSQ and VEC-D in parallel; V15 = **mask + tail + vstart** all in scope; V16 = **full first-fault** (partial success in the merge buffer) |
| 2026-10-02 (late) | R9 | **Spec-set rulings (user):** top-level spec named **`LSQv2_Block_Spec.md`** (takes the `LSQv2_` prefix; v1 `LSQ_Block_Spec.md` deleted at cutover); **config + interface contract folded into the block spec** (Block §2/§3; the E4a vector uop hand-off is Block §3.5(a), standalone VectorUopHandoff file withdrawn); **memoryType is a functionality** (Block §5 + slices in LoadUnit/StoreUnit/PSQ + the DTLBProbeCL addendum — no standalone classifier spec); **no LoadQueueUncache in v2** (NC/MMIO = normal pipeline + LRQ replay; no MMIO ROB-head ordering). Spec set = **15 files**, see `2026-10-02-plan-set-lsq-v2-spec-set.md` (S3). |
| 2026-10-03 | R10 | **All 15 LSQv2 specs authored** (spec-set S4): W0→W4 in DAG order; template `_TEMPLATE_CL_Block_Spec.md` applied throughout. Notable authoring-time rulings recorded in the specs: RAW optimistic-`datavalid` + revoke protocol; SC release≠commit drain gate (PSQ §3.5); LoadUnit park-at-s3 (D-Cache wait, `C_DM` fallback deferred); StoreSetCL LFST update point moved execute→dispatch + `clear_lfst` unconditional (V2-F3) + strict mode (V2-F4); V16 first-fault contracts (`fof`/`sext`/`old_vd`/`vl_new`). Next: Batch-1 block tests against the §6 test obligations. |
