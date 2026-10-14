# A7 — Mandate Catalog: plan-set `2026-10-02-plan-set-lsq-v2.md` (earliest LSQv2 plan-set)

**Unit:** A7 (analyzer, Phase 1) · **Source document:** `src/cpu/pyo3/docs/superpowers/plans/2026-10-02-plan-set-lsq-v2.md` (663 lines, R1–R10)
**Method:** full read of the plan; independent re-derivation. No pre-existing review output consulted; no ADR text read beyond the plan's own inline citations.
**Purpose:** (a) mandates never superseded by ADR 0043 that must still hold in the 15-file `LSQv2_*` spec set; (b) mandates ADR 0043 overturned, for stale-carry-over detection.
**Home aliases:** Block = `LSQv2_Block_Spec.md`; the rest are `LSQv2_<X>_SubBlock_Spec.md` (`X` as named below).

---

## Part 1 — Mandate catalog (entries RC-A7-01 … RC-A7-30)

### RC-A7-01 — Clean-room rebuild in `lsq_v2/`; hard cutover, no v1 fallback
- **Source:** §1.1 Clean-room package / Cutover (lines 333–352)
- **Mandate:** new `pymtl3/o3/lsq_v2/` holds VLQ, RAR, RAW, LRQ, VSQ, PSQ, VectorLSQ, v2 `LSQParentCL`; v1 files stay untouched until cutover; IEWCL instantiates v2 and **v1 is deleted** — no runtime A/B switch, no shadow v1, no fallback path; the only rollback is git.
- **Key identifiers:** `pymtl3/o3/lsq_v2/`, `lq_core_cl.py`, `sq_store_cl.py`, `lsq_parent_cl.py`, `IEWCL`
- **Homes:** `must:` Block, LSQv2_LSQParentCL
- **Fate:** live
- **Check hint:** grep `hard cutover|no fallback|clean-room|lsq_v2`

### RC-A7-02 — TDD loop, det=1 always, v1 block tests retired
- **Source:** §1.2 TDD loop (lines 354–366)
- **Mandate:** write the failing test → implement → green → refactor; every run det=1 (`PYMTL3_DETERMINISTIC_SCHED=1`), no id()-based scheduling; existing LQCore/SQStore/LSQParent tests assert v1 internals and are **retired at cutover**; the parity regression is the riscv bare-metal suite.
- **Key identifiers:** `PYMTL3_DETERMINISTIC_SCHED=1`, tests-as-behaviour-not-internals
- **Homes:** `must:` Block, LSQv2_TestbenchInjection
- **Fate:** live
- **Check hint:** grep `det=1|Deterministic|PYMTL3_DETERMINISTIC_SCHED`

### RC-A7-03 — Walking-skeleton bring-up order (steps 0–8)
- **Source:** §1.3 Bring-up order table (lines 368–380)
- **Mandate:** 0 baseline → 1 alloc/dealloc skeleton, zero forwarding → 2 PSQ forwarding + VLQ bookkeeping → 3 RAW+RAR+violation → 4 LRQ cause codes + MDP/strict → 5 VSQ/PSQ multi-slot → 6 vector → 7 memoryType → 8 cutover + v1 removal.
- **Key identifiers:** walking skeleton, Batch order, `rv64ui-p-sw/sh/sb/sd`
- **Homes:** `must:` Block, LSQv2_LSQParentCL
- **Fate:** live
- **Check hint:** grep `walking skeleton|Bring-up|step 1`

### RC-A7-04 — Frozen v1 external interface ("frozen + approved extensions")
- **Source:** interface rule (lines 48–52) + §1.4 frozen list (lines 382–392)
- **Mandate:** frozen: `insert_load`/`insert_store`, `execute_load`, `execute_store_addr`, `execute_store_data`, `commit_loads`, `commit_stores`, `nonSpecInstReady`, `ic_squash`, `violation_ack`, `tlbi_inv`/`tlbi_sync_comp`, `dcache_load_pa_req`/`dcache_store_pa_req` + resp, `translate`, `lsq_execute_resp`, `violation_signal`(+payload), `fu_real_complete`/`sb_setReg`/`fu_early_complete`/`fu_nack`, `bc_contribution` (`bc_free_lq_entries`/`bc_free_sq_entries`/`bc_iew_has_stores_to_wb`), status outputs. Nothing else may move; LSQ-internal interfaces (`forward_query`, `violation_push`/`check`, dependents broadcast) stay free.
- **Key identifiers:** listed ports above; `E1`–`E4`
- **Homes:** `must:` Block, LSQv2_LSQParentCL, LSQv2_StoreUnit, LSQv2_LoadUnit
- **Fate:** partially superseded by ADR 0043 (documented in the plan itself at line 50): the "E1–E4, nothing else" freeze is widened to **E1–E5** (ADR 0043 §14 G-2: `StoreToDCacheReq` gains a `VLENB`-wide beat + bank-address map, D-Cache data width becomes `VLEN`), plus §16–§17 `g-18` (barrier field on frozen `execute_store_addr`), `g-frag1` (`is_frag1` retention) and §20 M4 (6 shape fields on the two vector execute ports). Core freeze: live.
- **Check hint:** grep `E5|g-18|is_frag1|g-frag1|frozen`

### RC-A7-05 — E1 snoop/release protocol for RAR, shipped with a testbench release injector
- **Source:** §0.2.1 #1 (line 76), §1.4 E1 row (line 398), §2 tree (lines 419–425), Batch R (lines 517–520)
- **Mandate:** `snoop_inv` stays v1-callable but gains XiangShan release/probe semantics: a line-address release sets `released` on matching RAR entries; hit → `flushAfter` from the violating load's **own** PC and the **older load's result is PRESERVED**; ships with a **testbench release injector** (V2).
- **Key identifiers:** `snoop_inv`, `released`, `flushAfter`, release injector
- **Homes:** `must:` LSQv2_LoadQueueRAR, LSQv2_TestbenchInjection, LSQv2_LQSupport
- **Fate:** live
- **Check hint:** grep `released`, `injector`, `snoop_inv`, `flushAfter`

### RC-A7-06 — E2 `memoryType` in the DTLB response, sourced from config-range PMA + PTE PBMT
- **Source:** §0.2.1 #3 (line 78), G8 (lines 146–149), §1.4 E2 row (line 399)
- **Mandate:** add a 5-value type field to `DTLBToLSQResp`, produced by a **config address-range PMA + PTE PBMT classifier** (V3); each phase owns the pieces (R9: memoryType is a *functionality* — Block §5 + slices in LoadUnit/StoreUnit/PSQ + the DTLBProbeCL addendum, no standalone classifier spec).
- **Key identifiers:** `DTLBToLSQResp`, `memoryType`, `PMA`, `PBMT`, 5-value type
- **Homes:** `must:` Block, LSQv2_LoadUnit, LSQv2_StoreUnit, LSQv2_PhysicalStoreQueue, LSQv2_LQSupport
- **Fate:** live
- **Check hint:** grep `memoryType|PMA|PBMT|DTLBToLSQResp`

### RC-A7-07 — E3 `memoryType` on the L1 probe and the D-Cache PA access; uncached/device skip the probe
- **Source:** §1.4 E3 row (line 400), Batch MEM (lines 534–536), §2 tree (lines 459–460)
- **Mandate:** `VAProbeReq`/`VAProbePA` and `LoadToDCacheReq`/`StoreToDCacheReq` carry the type; **uncached/device never initiates an L1 probe**.
- **Key identifiers:** `VAProbeReq`, `VAProbePA`, `LoadToDCacheReq`, `StoreToDCacheReq`
- **Homes:** `must:` LSQv2_LoadUnit, LSQv2_StoreUnit, LSQv2_PhysicalStoreQueue, LSQv2_TestbenchInjection
- **Fate:** live, but the D-Cache request *shape* is modified by ADR 0043 §14 G-2 (E5 beat + bank map)
- **Check hint:** grep `VAProbeReq|probe skip|uncached`

### RC-A7-08 — E4(a) vector uop hand-off contract (decode/rename → LSQ)
- **Source:** §0.6 (lines 292–300), §1.4 E4 row (line 401), R9 (line 662)
- **Mandate:** decode/rename deliver a VLEN-sized uop carrying `numLsElem`, `vl`, `sew`, `lmul`, `eew`, `uopIdx`, `nf` plus the reserved `lsqIdx` range; LSQ must not silently assume the fields — the contract is part of E4, located at Block §3.5(a) (standalone VectorUopHandoff file withdrawn, R9).
- **Key identifiers:** `uopIdx`, `numLsElem`, `lsqIdx`, `uopNum`, `§3.5(a)`
- **Homes:** `must:` Block, LSQv2_VectorLSQ, LSQv2_TestbenchInjection
- **Fate:** partially superseded — the carried payload lives as Block §3.5(a), but the `numLsElem` + `lsqIdx` **range** half is superseded by ADR 0043 §2/§6a (see RC-A7-11)
- **Check hint:** grep `3.5(a)|uopIdx|uop_idx`

### RC-A7-09 — E4(b) vector writeback: one per-uop merge buffer slot → single `vldout`
- **Source:** §0.5.5 (lines 248–275, V7), §1.4 E4(b) (line 401), §2 tree (lines 447–456)
- **Mandate:** one merge-buffer slot per in-flight vector uop holding `maxFlowNum` flow records keyed by `mbIndex`/`elemIdxInsideVd` (plus `vecActive`, mask, `reg_offset`); when the uop's flows complete it emits **one whole-register `vldout` write** through an Mgu-equivalent (mask/tail/`vstart` policy). Load and store share the same structure.
- **Key identifiers:** `mbIndex`, `elemIdxInsideVd`, `vecActive`, `vldout`, `Mgu`, merge buffer
- **Homes:** `must:` LSQv2_MergeBuffer, LSQv2_VectorLSQ, LSQv2_LoadQueueReplay
- **Fate:** partially superseded — the slot-per-uop and single `vldout` **signal** survive, but the gather/assembly is struck by ADR 0043 §20 G-35 (MergeBuffer §3.2 line 88/91: no completion-time assembly; first-arrival initialisation into the renamed destination), and the per-flow keys were renamed/re-punned to `mb_index` + byte-key sets
- **Check hint:** grep `mbIndex` (expect 0), `vldout`, `G-35`, `mb_index`

### RC-A7-10 — V12 dedicated VStd execution unit feeding vector store data into the PSQ
- **Source:** V12 (line 33), §0.5.6 (lines 285–287), §2 (line 477), Batch VEC (lines 522–528)
- **Mandate:** vector store data goes through a dedicated VStd execution unit (XiangShan-style) into the PSQ.
- **Key identifiers:** `VStdExeUnit`, `VStd`, `VStdData`
- **Homes:** `must:` LSQv2_StoreUnit, LSQv2_PhysicalStoreQueue
- **Fate:** superseded/modified by ADR 0043 §8 — StoreUnit §3.5 "the **folded** VStdExeUnit … supersedes V12's per-flow delivery" (uop-granular STD + per-cflow `write_data` routing via the element→cflow map held per PSQ/ORB entry)
- **Check hint:** grep `VStd|VStdExeUnit|folded`

### RC-A7-11 — One LSQ entry per flow (`numLsElem = flowNum`) + atomic range reserve + whole-range cancel
- **Source:** §0.5.2 decision (lines 209–219), R5 (lines 20–23), §2 tree (lines 414–418), Batch spec points (lines 498–500)
- **Mandate:** **one LSQ entry per flow**, dispatch reserves `[start, start+numLsElem)` **atomically**, squash/redirect recovery cancels **whole ranges**, VLQ `committed` is per-uop (all flows written back). Explicitly a deliberate deviation from XiangShan's shipped `numLsElem = 1` — "do not fix back".
- **Key identifiers:** `numLsElem`, `flowNum`, `[lqIdx, lqIdx+numLsElem)`, `committed`, range-cancel
- **Homes:** LSQv2_VirtualLoadQueue, LSQv2_VirtualStoreQueue, LSQv2_PhysicalStoreQueue, Block §0/§3.5
- **Fate:** **superseded by ADR 0043 §1/§2/§6a** (plan's own notes at lines 505, 555–556, 589–591): per-flow range reservation → per-uop VSQ/VLQ entries + `nsLsElem` credit reservation; PSQ entries from a free list at STA, one per cflow; squash is uop-granular, no ranges
- **Check hint:** grep `numLsElem` — see watchlist row W1 (LIVE residual at `LSQv2_Block_Spec.md:19`)

### RC-A7-12 — All flow-count/width constants derive from VLEN; EEW ∈ {8,16,32,64}
- **Source:** §0.5.4 (lines 228–246), V6 (lines 24–27)
- **Mandate:** flow ceiling = `VLEN / minEEW` = `VLEN/8` (16 at VLEN=128, 32 at 256, 64 at 512); `maxFlowNum` and `NumLsElem.width` are **both VLEN-derived, never hardcoded** — XiangShan's `maxFlowNum = 16` vs VLEN-derived field width inconsistency must not be copied; `VecElemDataWidth = 64` must NOT be reused as element granularity (use a per-uop EEW field).
- **Key identifiers:** `maxFlowNum`, `MaxFlowNum`, `VLEN`, `EEW`, `NumLsElem.width`, `VecElemDataWidth`
- **Homes:** `must:` Block, LSQv2_VectorLSQ; `should:` LSQv2_MergeBuffer
- **Fate:** live (plan line 20 records "Retained under ADR 0043")
- **Check hint:** grep `MaxFlowNum|VLEN/8|EEW`

### RC-A7-13 — Separate vector port params counted in VLEN-sized uops per cycle
- **Source:** V10 (lines 30–31), §0.6 (line 301), §3(b) (lines 501–503)
- **Mandate:** `VLoadPorts`, `VStoreAddrPorts`, `VStoreDataPorts` — **default 1 each** — count **VLEN-sized uops accepted per cycle**, not flows; flow issue rate inside a uop defaults to 1/cycle and is tunable; distinct from scalar `LoadPorts=3`/`storeAddrPorts=2`/`DcacheWritePorts=1`.
- **Key identifiers:** `VLoadPorts`, `VStoreAddrPorts`, `VStoreDataPorts`
- **Homes:** `must:` Block, LSQv2_VectorLSQ, LSQv2_LoadUnit, LSQv2_StoreUnit
- **Fate:** live
- **Check hint:** grep `VLoadPorts|VStoreAddrPorts|VStoreDataPorts`

### RC-A7-14 — PMA table injected at construction / by the testbench (V11)
- **Source:** V11 (line 32), §3(g) (lines 509–510), §4 (lines 562–565)
- **Mandate:** the PMA config surface is injected at construction / by the testbench so each test declares its own device/NC ranges; classifier unit tests (PMA range + PBMT override) plus a probe-skip assertion (uncached/device issues **no** `VAProbeReq`).
- **Key identifiers:** PMA table injection, per-test device/NC range, override order PBMT over PMA
- **Homes:** `must:` LSQv2_TestbenchInjection, LSQv2_LQSupport, Block
- **Fate:** live
- **Check hint:** grep `PMA` + `inject|per test|TB`

### RC-A7-15 — No Sbuffer in the LSQ; drain direct to `dcache_store_pa_req`; Sbuffer belongs to PL2 (out of v2)
- **Source:** §0.2.2 (line 88), G2 (lines 126–127), §2 tree (lines 443–446)
- **Mandate:** buffering is a PL2 future item; the LSQ's write engine drains **direct** to `dcache_store_pa_req` carrying `memoryType`; a documented future consequence (not built): once PL2 buffers writes, "all stores left the LSQ" stops being sufficient for a fence and Commit's `has_stores_to_wb` must also see the PL2 buffer empty.
- **Key identifiers:** `dcache_store_pa_req`, `has_stores_to_wb`, `Sbuffer`, PL2
- **Homes:** `must:` LSQv2_PhysicalStoreQueue, LSQv2_StoreUnit; `should:` Block
- **Fate:** live
- **Check hint:** grep `Sbuffer|has_stores_to_wb|dcache_store_pa_req`

### RC-A7-16 — Pure post-commit retire walk; `squash ∩ canWB = ∅`; VSQ has no `preCommitPtr`
- **Source:** D1-R2 (lines 9–10), G3 (lines 129–131), §2 tree (lines 435–442)
- **Mandate:** no pre-commit drain; VSQ has **no** `preCommitPtr`; the 2026-09-30 `canWB` invariant (no entry is both squashed and write-backable) is preserved.
- **Key identifiers:** `canWB`, `preCommitPtr`, post-commit retire walk
- **Homes:** `must:` LSQv2_VirtualStoreQueue, LSQv2_PhysicalStoreQueue, LSQv2_LSQParentCL
- **Fate:** live
- **Check hint:** grep `preCommitPtr|canWB|post-commit`

### RC-A7-17 — LoadQueueRAW registration-based detection (FreeList + CAM + `needEnqueue`)
- **Source:** D2-R2 (lines 9–11), G4 (lines 133–134), §2 tree (lines 426–430)
- **Mandate:** registration-based RAW queue: FreeList; `needEnqueue` when an older un-translated store exists; store-translate CAM query; **same-cycle oldest-wins**; full → `C_RAW` Nack → LRQ; nuke payload `rob_idx`/`sre_id` per the ADR 0042 anchor law.
- **Key identifiers:** `needEnqueue`, CAM query, `C_RAW`, `rob_idx`, `sre_id`, `LqPAddrModule`
- **Homes:** `must:` LSQv2_LoadQueueRAW, LSQv2_LQSupport; `should:` LSQv2_LoadUnit
- **Fate:** modified by ADR 0043 §10/§15/§17 — registration and `sq_snap` re-keyed onto the **VSQ id** (no `reqNum` skew; A-4 dissolves); RAW detection additionally bounded by the VSQ-id **frontiers** (I17) and the pre-STA `sta_done` gate
- **Check hint:** grep `sq_snap|C_RAW|VSQ id|frontier`

### RC-A7-18 — LoadQueueRAR in scope with XiangShan-aligned violation/repair behaviour
- **Source:** R2 (lines 9–11), §0.2.1 #1 (line 76), Batch R (lines 517–520)
- **Mandate:** RAR is IN: FreeList + hashed partial-PA CAM; a selective repair that flushes **after** the violating load and **keeps the older result** — v1's blanket `possible_load_violation` re-exec (ADR 0016) is not an equivalent and is superseded.
- **Key identifiers:** `possible_load_violation` (retired), `flushAfter`, `released`, NC loads exempt (`released` preset)
- **Homes:** `must:` LSQv2_LoadQueueRAR, LSQv2_LoadUnit
- **Fate:** live
- **Check hint:** grep `possible_load_violation` — must appear only in "retired/superseded" contexts

### RC-A7-19 — LRQ: lean retry scheduler with cause codes + `vecReplay` identity fields
- **Source:** §2 tree (lines 431–434), queue inventory (line 470), V15 (lines 322/325)
- **Mandate:** causes `C_MA` / `C_FF` / `C_TM` / `C_SO` / `C_ST` (+ plan-set R10's `C_DM` fallback deferred); `vecReplay` fields `elemIdx`, `mbIndex`, `elemIdxInsideVd`, `vecActive`, `mask`; **oldest-first**; re-issue into the load pipeline; explicitly OUT: cooldown counters, special mode, the 13-cause replay vector, `C_BC`/`C_DR`.
- **Key identifiers:** `C_MA`, `C_FF`, `C_TM`, `C_SO`, `C_ST`, `vecReplay`, `elemIdx`, `mbIndex`
- **Homes:** `must:` LSQv2_LoadQueueReplay, LSQv2_VectorLSQ; `should:` LSQv2_LoadUnit
- **Fate:** partially superseded — causes survive; the `vecReplay` **field set** is per-cflow under ADR 0043 (`mbIndex`→`mb_index`, `elemIdxInsideVd` marked "Reserved: no LSQv2 normative consumer", `vecActive` gone); capacity tie superseded per RC-A7-20
- **Check hint:** grep `vecReplay|mbIndex|elemIdxInsideVd|vecActive`

### RC-A7-20 — Invariant (d): LRQ capacity == VLQ capacity (LRQ = 120)
- **Source:** §0.7 table row (line 311), V13 (lines 34–35), §3(d) (line 505)
- **Mandate:** `LRQ = VLQ = 120`, following invariant (d)
- **Key identifiers:** `LRQSize`, `VLQSize`, invariant (d)
- **Homes:** Block §2, LSQv2_LoadQueueReplay, LSQv2_VirtualLoadQueue
- **Fate:** **superseded by ADR 0043 §6a** (plan line 311): `LRQSize` is an independent Block §2 throughput parameter
- **Check hint:** grep `LRQSize|invariant (d)|== VLQ`

### RC-A7-21 — XiangShan queue sizes adopted verbatim + mandatory scaled-down parity config
- **Source:** V13 (lines 34–35), §0.7 (lines 304–316), §3(e) (line 506), risk 1b (lines 618–621)
- **Mandate:** VLQ 120 / RAR 96 / RAW 56 / LRQ 120 / VSQ 128 virtual / PSQ 64 physical; a **scaled-down config must also be run** in the parity suite so wins are not size.
- **Key identifiers:** the six sizes; scaled-down config
- **Homes:** `must:` Block, LSQv2_LSQParentCL; `should:` each sub-block §2
- **Fate:** modified by ADR 0043 §11 (Block spec carries the correction): XS sizes are the VLEN=128 parity point; PSQ/ORB/LRQ/`MaxFlowNum` scale with VLEN; RAR/RAW are throughput knobs with hard floor ≥ 2
- **Check hint:** grep `120|96|56|128|64` in §2 tables; grep `scaled-down`

### RC-A7-22 — VSQ `reqNum`: physical slots per virtual entry (vector + barrier placeholders)
- **Source:** §0.2.1 #4 (line 79), §0.7 rows (lines 312, 472), §2 tree (lines 436–441), Batch S (line 516)
- **Mandate:** multi-slot allocation — a virtual VSQ entry holds `numLsElem`/`reqNum` physical PSQ slots per virtual entry; the same mechanism carries barrier/fence placeholders (ADR 0041).
- **Key identifiers:** `reqNum`, multi-slot, barrier placeholder, ADR 0041
- **Homes:** LSQv2_VirtualStoreQueue, LSQv2_PhysicalStoreQueue
- **Fate:** **superseded by ADR 0043 §2/§7a** (plan lines 312, 438–441, 516): free-list `nsLsElem`/`psLsElem` credits replace the per-entry slot array; barrier placeholders are VSQ-only with no PSQ slot (ADR 0043 §10)
- **Check hint:** grep `reqNum` — must appear only in "no `reqNum` skew" negations

### RC-A7-23 — Vector correctness boundary: mask + tail (`vta`) + `vstart` + full first-fault
- **Source:** V15/V16 (lines 34–38), §0.7 table (lines 318–327), risk 1c (lines 622–627)
- **Mandate:** mask (`vma`), tail (`vta`), `vstart` and **full first-fault** are all in v2; first-fault requires the merge buffer to support **partial success** (elements before the fault commit, `vl` truncated, trap reported) — a per-element valid bitmap, not a completion counter; vector exceptions cannot reuse the scalar whole-instruction fault path.
- **Key identifiers:** `vma`, `vta`, `vstart`, `vl_eff`, first-fault, per-element bitmap
- **Homes:** `must:` LSQv2_MergeBuffer, LSQv2_VectorLSQ, LSQv2_LoadQueueReplay, LSQv2_TestbenchInjection
- **Fate:** live (the<｜hy_place▁holder▁no▁813｜> `vstart`-gating and first-fault contracts were refined at R10 as `fof`/`sext`/`old_vd`/`vl_new`)
- **Check hint:** grep `vstart|vma|vta|fof|vl_eff`

### RC-A7-24 — Masked-off flows occupy entries but issue no access
- **Source:** §0.7 mask row (line 322), §4 mask tests (line 558)
- **Mandate:** masked-off flows still occupy LSQ entries but issue no access
- **Key identifiers:** masked-off flow, `vecActive`, occupancy
- **Homes:** LSQv2_VectorLSQ, LSQv2_VirtualLoadQueue, LSQv2_TestbenchInjection
- **Fate:** **superseded by ADR 0043 §2** (plan lines 322, 558): masked-off/skipped flows allocate nothing — the entry simply does not exist; the mask test must assert **no entry is created**
- **Check hint:** grep `masked-off` + `occup|entry`

### RC-A7-25 — Issued successful SC forwards (V2-F1); `sc_failed` skip retained
- **Source:** R1 D2 (lines 6–8), §0.2.1 #5 (line 80), §2 tree (lines 443–446), §5 (line 600)
- **Mandate:** a successful issued SC may forward to a younger load (reverses the 2026-08-27 "SC never forwards" decision); the `sc_failed` skip is retained. Fixes G1(b).
- **Key identifiers:** `is_sc`, `sc_failed`, forward, V2-F1
- **Homes:** `must:` LSQv2_PhysicalStoreQueue, LSQv2_StoreUnit; `should:` Block §2.4
- **Fate:** live
- **Check hint:** grep `sc_failed|is_sc|SC forward`

### RC-A7-26 — StoreSet strict mode (V2-F4) + `clear_lfst` gating fix (V2-F3/G6)
- **Source:** R1 D3 (line 8), G6 (lines 136–138), §2 tree (lines 457–458), Batch M (line 521)
- **Mandate:** StoreSet gains a **strict** bit with `strictResetPeriod`, targeting the residual ~0.5% prediction-miss violations; fix `clear_lfst`, whose three call sites are wrongly gated by `fsm == "idle"` (ADR 0035 deviation, to be recorded as an ADR addendum). R10 refinement: LFST update point moved execute→dispatch, `clear_lfst` unconditional.
- **Key identifiers:** `strict`, `strictResetPeriod`, `clear_lfst`, LFST, SSIT
- **Homes:** `must:` LSQv2_StoreSetCL; `should:` LSQv2_LoadQueueReplay, Block
- **Fate:** live
- **Check hint:** grep `strictResetPeriod|clear_lfst|strict`

### RC-A7-27 — No LoadQueueUncache in v2 (R9): NC/MMIO = normal pipeline + LRQ replay
- **Source:** queue inventory row (line 471), R9 (line 662), dropped list (line 483)
- **Mandate:** no Uncache buffer; NC/MMIO take the normal pipeline with the L1 probe skipped per `memoryType` and replay through the LRQ; **no MMIO ROB-head ordering**; (later: NC atomics fault per C-8)
- **Key identifiers:** `LoadQueueUncache`, NC/MMIO, ROB-head ordering
- **Homes:** `must:` Block, LSQv2_LoadUnit, LSQv2_TestbenchInjection
- **Fate:** partially superseded — Block §Architectural-context records ADR §20 **G-44** striking the "no MMIO ROB-head ordering" clause (an NC load holds at the ROB head and issues exactly once); bus side-effect modelling stays out
- **Check hint:** grep `Uncache|MMIO|ROB head|G-44`

### RC-A7-28 — Spec/ADR deliverables: new sub-block specs, retire v1 specs, ≥6 new ADRs
- **Source:** §5 Spec / ADR Impact (lines 580–605)
- **Mandate:** rewrite `LSQ_Block_Spec.md` §2.4/§1.12/§3.6/§3.9/§7; **new sub-block specs** VLQ, LoadQueueRAR, LoadQueueRAW, LRQ, VSQ, PSQ, VectorLSQ; **retire** `LQCoreCL_SubBlock_Spec.md` and `SQStoreCL_SubBlock_Spec.md` at cutover; new ADRs for: from-scratch rebuild/hard cutover, merge buffer, memoryType E2/E3, RAR+E1 incl. the mandatory injector, ADR 0035 addendum.
- **Key identifiers:** the 7 sub-block names, retire list, per-extension ADRs
- **Homes:** Block (set owner)
- **Fate:** partially superseded — R9 renamed the top-level spec to `LSQv2_Block_Spec.md` and set size 15; the vector-allocation ADR is superseded (ADR 0043 §1/§2/§6a); the per-extension ADR approach is superseded by ADR 0043 holding the approvals (§14 G-2 E5, §16–§17 `g-18`/`g-frag1`, §20 M4)
- **Check hint:** grep for each of the 15 file names; confirm no ADR-per-extension expectation remains

### RC-A7-29 — LSQ memory interfaces stay testbench-served; O3↔PL2 wiring out of v2
- **Source:** §0.2.2 (line 89), §0.2.4 (lines 103–109), R4/V4 (lines 17–19)
- **Mandate:** the O3↔PL2 wiring gap stays open (`O3CoreCL` exposes only the four `lsq_dcache_*` channels; `pyo3_cpu_cl.py` cannot work as written) and is **out of v2**; the LSQ's three memory interfaces are served by configurable-latency TB responders; the "L1 probe" is the `lsq_dcache_va_probe_req` → `VAProbePA` channel.
- **Key identifiers:** `lsq_dcache_va_probe_req`, `lsq_dcache_load_pa_req`, `lsq_dcache_store_pa_req`, TB responders
- **Homes:** `must:` LSQv2_TestbenchInjection, Block
- **Fate:** live
- **Check hint:** grep `testbench-served|TB responder|lsq_dcache_`

### RC-A7-30 — Validation obligations, metrics and the all-or-nothing cutover gate
- **Source:** §4 Validation Plan (lines 544–576)
- **Mandate:** parity suite `rv64ua-p-lrsc` (cap 60000), `rv64ua-v-lrsc` (cap 200000), `rv64ua-vv-lrsc` — violations 1007/963 → near-0 and cycles strictly down (V2-F1/F2/F4); one vector test file per addressing mode; CRLF check (`crlf == 0`) on every written file; det=1 always; because there is no fallback, cutover requires the **full** parity suite green; metrics include `clear_lfst` fire count, probe-skip count, LSQ entries reserved per vector uop.
- **Key identifiers:** the three lrsc tests, 1007/963, `PYO3_SS_STATS`, `PYO3_DISABLE_STORESET`, `crlf == 0`
- **Homes:** `must:` LSQv2_TestbenchInjection; `should:` every sub-block §6
- **Fate:** partially superseded — plan lines 553–558 order two obligations **not to be executed as written**: the per-flow **range-allocation/whole-range-cancel** tests (retired by ADR 0043 §6a) and the "masked-off flows occupy entries" mask test (ADR 0043 §2)
- **Check hint:** grep `60000|200000|1007|963|crlf|1007/963`

---

## Part 2 — Stale-carryover watchlist (ADR 0043-obsoletable mechanisms of this plan-set)

Hunt rule: for each token, report every **LIVE (non-`~~struck~~`)** occurrence in the 15 `LSQv2_*.md` files. A live occurrence of an obsoleted token in a *normative* sentence is a stale carry-over.
"S" = struck; "neg." = occurrence is inside a sentence that explicitly **negates/retires** the mechanism (acceptable carry-over); "STALE" = the plan's mandate still reads as live authority.

| # | grep token (plan mechanism) | ADR 0043 replacement | LIVE hits (file:line) | verdict |
|---|---|---|---|---|
| W1 | `numLsElem` (per-flow entries / range reserve) | credit count `nsLsElem` + per-uop VSQ/VLQ entry | `LSQv2_Block_Spec.md:19` (×3 on the line); `:37` (=XS name glossed, neg.); `LSQv2_TestbenchInjection_Spec.md:71` (misspelling of `nsLsElem`) | **STALE — `LSQv2_Block_Spec.md:19`**: "One LSQ entry per flow; `numLsElem = flowNum`. Dispatch reserves `[start, start+numLsElem)` atomically; redirect cancels whole ranges … **do not "fix" back**" is NOT struck — only a trailing `[SUPERSEDED by ADR 0043 §2/§6a: …]` bracket follows it. The "do not fix back" deviation now contradicts ADR 0043. Only LIVE normative hit of the token. |
| W2 | `reqNum` (PSQ slots-per-virtual-entry array) | free-list PSQ credits | `LSQv2_Block_Spec.md:80`, `:699`, `:738`; `LSQv2_LSQParentCL_SubBlock_Spec.md:274`; `LSQv2_LoadQueueRAW_SubBlock_Spec.md:24`; `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:262` | clean — every hit negates it ("VSQ ids have no `reqNum` skew", §738 "struck at Gate 2 … do not re-introduce") |
| W3 | `maxFlowNum` (XS hardcoded 16) | VLEN-derived `MaxFlowNum` | `LSQv2_Block_Spec.md:20`; `LSQv2_VectorLSQ_SubBlock_Spec.md:17` | clean — both are the "NOT copied / derived formula" form |
| W4 | `GenRealFlowNum` | `flowNum(vecMode, VLEN, EEW, nf)` | `LSQv2_VectorLSQ_SubBlock_Spec.md:7`, `:73` | clean — reference-only ("`GenRealFlowNum` equivalent") |
| W5 | `flowNum` | renamed/nsLsElem credit formula | `LSQv2_Block_Spec.md:19,:37,:78,:366`; `LSQv2_VectorLSQ_SubBlock_Spec.md:18,:75,:99,:182`; `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:21,:79` | clean except the shared `Block:19` sentence (see W1); all others are `nsLsElem = flowNum(...)` (I15, static function) |
| W6 | `mbIndex` (per-flow merge key) | `mb_index` + byte-key set | **0 hits** | clean — fully renamed |
| W7 | `elemIdxInsideVd` | byte-key set / `elem_valid` derived from keys | `LSQv2_Block_Spec.md:32` (in the **Flow** definition row), `:162` (the `ElemIdxW` row: "ceil(log2(MaxFlowNum)); **Reserved**: no LSQv2 normative consumer") | **SOFT STALE** — an explicitly reserved, consumer-less field still occupies two normative §0 rows (`Block:32`, `:162`) |
| W8 | `vecActive` (per-flow participation flag) | cflow participation rule / `elem_valid` | **0 hits** | clean — retired |
| W9 | `lqIdx` (plan's per-flow range index spelling) | `lq_idx` per-uop entry id | **0 hits** in any of the 15 files | clean — the range-allocation index is gone |
| W10 | `preCommitPtr` (pre-commit drain) | pure post-commit retire walk (this plan's own D1-R2) | `LSQv2_LSQParentCL_SubBlock_Spec.md:254`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:302`; `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:239` | clean — all three are negative assertions ("No `preCommitPtr` …") |
| W11 | `possible_load_violation` (ADR 0016 blanket re-exec) | LoadQueueRAR selective repair | `LSQv2_Block_Spec.md:10,:320`; `LSQv2_LoadQueueRAR_SubBlock_Spec.md:170,:172`; `LSQv2_LoadQueueRAW_SubBlock_Spec.md:173`; `LSQv2_LoadUnit_SubBlock_Spec.md:282` | clean — all are "retired/superseded/replaced by" statements |
| W12 | `Mgu` (completion-time register assembly) | ADR 0043 §20 G-35 first-arrival initialisation | `LSQv2_MergeBuffer_SubBlock_Spec.md:7,:12,:88,:91,:186` | clean — every live hit is annotated "SUPERSEDED (ADR §20 G-35)"; the struck `Assembly` step (`:91` item 2) carries an explicit **STRUCK (G-35)** marker. Note: my `~~`-span pairing can mis-attribute on lines containing **multiple** `~~` pairs (`MergeBuffer:85,:91,:99` contain several unbalanced-looking spans), so these were verified by reading the lines. |
| W13 | `reg_offset` (per-uop register byte offset) | one uop writes one VLEN register; byte-key routing | `LSQv2_Block_Spec.md:32` (neg.: "`reg_offset` is retired"); `LSQv2_MergeBuffer_SubBlock_Spec.md:21,:56,:65`; `LSQv2_VectorLSQ_SubBlock_Spec.md:55,:198` | **review-worthy** — MergeBuffer/VectorLSQ occurrences were not verified as negations by this unit (out of token budget); flag for A-unit follow-up |
| W14 | LRQ==VLQ capacity tie (`LRQSize` tied to VLQ) | independent Block §2 throughput parameter | *(no live occurrence of the tie found; `LRQSize` appears only as the independent parameter)* | clean |
| W15 | "masked-off flows **occupy** entries" phrasing | no entry is created | no live "occup" + masked-off co-occurrence found in the 15 files | clean |
| W16 | E1–E4 enumeration completeness | widened to E1–E5 + `g-18` + `g-frag1` + §20 M4 | `E5` LIVE at `LSQv2_Block_Spec.md:299,:300,:328,:500,:621`; `LSQv2_LoadUnit_SubBlock_Spec.md:72,:146`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:11,:63,:208,:209,:299,:315,:341,:382`; `LSQv2_MergeBuffer_SubBlock_Spec.md:12,:197,:228,:240`; `LSQv2_StoreUnit_SubBlock_Spec.md:305` | clean — the specs already carry E5 |

**Watchlist summary:** 1 hard stale carry-over (**`LSQv2_Block_Spec.md:19`**, W1), 1 soft stale (`elemIdxInsideVd`, W7), 1 unverified cluster (`reg_offset`, W13), 13 tokens clean.

---

## Part 3 — PLAN-GAP items (things this plan-set requires that no `LSQv2_*` home obviously owns)

- **PLAN-GAP-A7-1 — "Do not fix back" deviation now inverted.** `Block:19` still instructs implementers to preserve `numLsElem = flowNum` per-flow allocation and to range-cancel on redirect; ADR 0043 reversed it. Either strike the sentence (keeping the ADR pointer) or it will read as competing authority. Home: Block.
- **PLAN-GAP-A7-2 — No home for the E1 testbench **release injector**'s normative contract.** The plan makes the RAR injector *mandatory* ("Structure present ≠ behaviour validated", risk #2); `LSQv2_TestbenchInjection_Spec.md` carries `injector` heavily, but no §-level obligation tying RAR validation to injector presence was confirmed by this unit. Home: LSQv2_TestbenchInjection ↔ LSQv2_LoadQueueRAR cross-reference.
- **PLAN-GAP-A7-3 — Scaled-down parity config (V13/1b).** The plan requires the parity suite to also run at reduced queue sizes to prove wins are not size. No `LSQv2_*` parameter-set obligation for a scaled-down configuration was located. Home: Block §2 / LSQv2_LSQParentCL.
- **PLAN-GAP-A7-4 — `has_stores_to_wb` future re-definition is documented-only.** The plan asks to record (not build) the consequence that PL2 buffering changes fence visibility; no forward pointer was found in PSQ/VSQ beyond the current scalar semantics. Home: LSQv2_PhysicalStoreQueue, LSQv2_LSQParentCL.
- **PLAN-GAP-A7-5 — Retired-test obligations.** Two plan-mandated tests (per-flow range allocation, whole-range cancel) and one mask assertion were ordered "do not execute as written"; no replacement vector test obligation ("per-uop allocation + uop-granular squash") was located in the specs. Home: LSQv2_TestbenchInjection §6, LSQv2_VirtualLoadQueue.
- **PLAN-GAP-A7-6 — Barrier/fence placeholder multi-slot mechanism.** Superseded by ADR 0043 §10 (VSQ-only placeholders, no PSQ slot); this unit found no explicit VSQ treatment of the placeholder beyond `nsLsElem`-0 recordings, so the ADR 0041 interaction is unconfirmed either way. Home: LSQv2_VirtualStoreQueue.
