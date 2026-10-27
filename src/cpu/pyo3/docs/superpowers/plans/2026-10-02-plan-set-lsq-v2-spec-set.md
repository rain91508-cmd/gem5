# Plan-Set — LSQ v2 Spec Set (all new specs, `LSQv2_` prefix)

**Date:** 2026-10-02  
**Companion plan-set:** `docs/superpowers/plans/2026-10-02-plan-set-lsq-v2.md` (R9) — the  
architecture, decisions V1–V16 and batches 0–8 live there; **this document only plans  
the specification files** and does not re-litigate any decision.  
**Trigger:** user request "plan all new specs needed; the spec need to have `LSQv2_` prefix".  
**Status:** AUTHORED (S4) — **15 specs, no deferred items**, all 15 written. **SUPERSEDED by ADR 0043 (§1–§20) wherever they conflict.** Consolidation rulings (user,  
2026-10-02): the top-level spec is **`LSQv2_Block_Spec.md`**; the **config and interface  
contract are folded into it** (§2/§3, incl. the E4a vector uop hand-off); **memoryType is a  
functionality** of the block spec (§5) plus slices in the consuming sub-block specs — **no  
standalone classifier spec**; **there is no `LSQv2_LoadQueueUncache_SubBlock_Spec.md`** — the  
Uncache queue is out of v2 entirely. ~~Authoring not started (Q9 = HOLD)~~ **Authoring complete: 15/15 (S4, plan-set R10 2026-10-03)**; order in §4;  
remaining open items in §7.

---

## 0. Naming, placement and coexistence rules

| Item             | Rule                                                                                                                                                                                                                                                                                                     |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Spec file        | `docs/block_spec_cl/LSQv2_<Block>_<Kind>_Spec.md`                                                                                                                                                                                                                                                        |
| Kinds used       | `_Block_Spec` (the top-level block spec — also carries params, the interface contract, and cross-cutting functionalities), `_SubBlock_Spec` (a CL module), `_Injection_Spec` (testbench-side obligations). **No `_Config_Spec`/`_Interface_Spec` files** — that content lives in the block spec (§2/§3). |
| Code file        | `pymtl3/o3/lsq_v2/<snake_case>_cl.py` (one file per `_SubBlock_Spec`, same `<Block>` name)                                                                                                                                                                                                               |
| Block tests      | `pymtl3/o3-block-tests/LSQv2_<Block>/test_*.py`                                                                                                                                                                                                                                                          |
| Test plan        | `docs/block_testplan/LSQv2_<Block>_Test_Plan.md` (matches the existing `BAC_Test_Plan.md` convention)                                                                                                                                                                                                    |
| Coexistence      | v1 specs (`LSQ_Block_Spec.md`, `LQCoreCL_*`, `SQStoreCL_*`, `LSQParentCL_*`, `StoreSetCL_*`) stay valid **until cutover** — v1 code lives until then. New `LSQv2_` files are added alongside; v1 specs are deleted at cutover (§6).                                                                      |
| Cross-references | by **file + section** (`LSQv2_VirtualLoadQueue_SubBlock_Spec.md §3.2`), never by line number (line refs rot; see the 2026-09-28 audit)                                                                                                                                                                   |
| Numbers          | every capacity/width/latency constant must be **referenced** to `LSQv2_Block_Spec.md §2`; a spec may not invent a local constant                                                                                                                                                                         |
| Hygiene          | CRLF = 0 on every new file; det=1 for every test referenced by a spec                                                                                                                                                                                                                                    |
| Authority order  | **ADR 0043 (`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` §1–§20) >** plan-set R9 > this spec-set > `LSQv2_Block_Spec.md §2/§3/§5` > individual sub-block spec. **SUPERSEDED (ADR 0043 §1–§20): these plan-sets are historical and are superseded by ADR 0043 wherever they conflict with it.** A spec may **not** silently contradict ADR 0043; deviations go to ADR 0043 first, then the plan-set §7.                                                                                                                   |

---

## 1. Master inventory

| #  | File                                        | Kind      | New / replaces                                                                                                                                                                           | Source of truth                                                                         | Batch   | Wave                      |
| -- | ------------------------------------------- | --------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- | ------- | ------------------------- |
| 1  | `LSQv2_Block_Spec.md`                       | Block     | **new**; v1 `LSQ_Block_Spec.md` **deleted** at cutover. **Absorbs** the former Config-and-params (§2), interface contract incl. E4a uop hand-off (§3), and memoryType functionality (§5) | v1 `LSQ_Block_Spec.md` §1.1–1.13; XS §3/§10.2; plan §0.5–0.7, §1.4, V6/V10/V13          | 0 + 8   | W0 (§2/§3/§5) + W5 (rest) |
| 2  | `LSQv2_TestbenchInjection_Spec.md`          | Injection | **new**                                                                                                                                                                                  | V2 (RAR injector), V11 (PMA inject), V14 (uop stub); `conftest.py` monkey-patch surface | 0/R/MEM | W0                        |
| 3  | `LSQv2_LSQParentCL_SubBlock_Spec.md`        | SubBlock  | replaces `LSQParentCL_SubBlock_Spec.md`                                                                                                                                                  | v1 parent spec; plan §2 tree                                                            | 1       | W1 (§1–§2) + W5 (wiring)  |
| 4  | `LSQv2_LQSupport_SubBlock_Spec.md`          | SubBlock  | **new** (shared: FreeList + PAddr CAM/hash + Mask CAM)                                                                                                                                   | XS §7.6                                                                                 | R/L     | W1                        |
| 5  | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`   | SubBlock  | **new** (absorbs part of `LQCoreCL`)                                                                                                                                                     | XS §7.1; plan §0.5.2 (per-flow range)                                                   | L       | W2                        |
| 6  | `LSQv2_LoadQueueRAR_SubBlock_Spec.md`       | SubBlock  | **new**                                                                                                                                                                                  | XS §7.2, §14.3; E1; plan §0.2.1 #1                                                      | R       | W2                        |
| 7  | `LSQv2_LoadQueueRAW_SubBlock_Spec.md`       | SubBlock  | **new** (replaces v1 `violation_check`)                                                                                                                                                  | XS §7.3; plan R2 D2-R2                                                                  | R       | W2                        |
| 8  | `LSQv2_LoadQueueReplay_SubBlock_Spec.md`    | SubBlock  | **new** (replaces v1 in-entry polling + `fu_nack` retry)                                                                                                                                 | XS §7.4, §9.1–9.3                                                                       | L       | W2                        |
| 9  | `LSQv2_LoadUnit_SubBlock_Spec.md`           | SubBlock  | **new** (the s0–s3 load pipeline; v1: inside `LQCoreCL`)                                                                                                                                 | XS §5.1–5.4, §8.3                                                                       | L       | W3                        |
| 10 | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`  | SubBlock  | **new** (replaces v1 SQ order ledger)                                                                                                                                                    | XS §7.7 **minus pre-commit** (D1-R2)                                                    | S       | W2                        |
| 11 | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | SubBlock  | **new** (replaces most of `SQStoreCL`)                                                                                                                                                   | XS §7.8, §8.1–8.5; V2-F1 (issued SC forwards)                                           | S       | W2                        |
| 12 | `LSQv2_StoreUnit_SubBlock_Spec.md`          | SubBlock  | **new** (STA/STD pipeline; v1: inside `SQStoreCL`) — **VStdExeUnit folded in (V12)**                                                                                                     | XS §6.1–6.4 + `VStdExeUnit.scala`; ADR 0027                                             | S       | W3                        |
| 13 | `LSQv2_VectorLSQ_SubBlock_Spec.md`          | SubBlock  | **new**                                                                                                                                                                                  | XS §0.5 (3-level decomposition); V6/V8/V10                                              | VEC     | W4                        |
| 14 | `LSQv2_MergeBuffer_SubBlock_Spec.md`        | SubBlock  | **new** (V7/V15/V16) — **standalone**                                                                                                                                                    | XS §0.5.5 + `Mgu.scala`; V15/V16                                                        | VEC     | W4                        |
| 15 | `LSQv2_StoreSetCL_SubBlock_Spec.md`         | SubBlock  | replaces `StoreSetCL_SubBlock_Spec.md` (strict + `clear_lfst`)                                                                                                                           | XS §11.1; V2-F3/F4; ADR 0035                                                            | M       | W3                        |

**Not in the set (user, S3):** no `LSQv2_LoadQueueUncache_SubBlock_Spec.md` — see I11.  
**Not `LSQv2_` (owned elsewhere):** PL2 Sbuffer, O3↔PL2 wiring — recorded as *future  
consequences* in `LSQv2_Block_Spec.md §3.7`; the DTLB-side memoryType field is an **addendum  
to the existing v1 `DTLBProbeCL_SubBlock_Spec.md`** (not an LSQv2 file), see §3 card 1 §5.

---

## 2. Standard spec skeleton

Every `_SubBlock_Spec` and `_Injection_Spec` uses this skeleton. v1 sub-block specs only had  
§1–§5; that is exactly why they drifted (2026-09-28 spec↔code audit: 23 findings, several  
"implemented but undocumented"). v2 adds four sections:

```
# LSQv2_<Block> — <one-line role> <Kind>_Spec
> Parent plan: plan-set 2026-10-02-plan-set-lsq-v2.md §<x>   Batch: <n>   Code: pymtl3/o3/lsq_v2/<f>_cl.py
## 0. Inherited frozen decisions        ← lists the R*/V* ids this spec must obey; NO re-litigation
## 1. Interfaces                        ← per-port: direction, ifc kind, exact signature, per-cycle call bound
## 2. Internal State                    ← field table: name | width | reset | written when | function  (+ invariants)
## 3. Functionalities                   ← numbered behaviours; Layer-1 buffer / @update_once / @update_ff split
## 4. Timing                            ← cycle-level, incl. recovery/redirect timing
## 5. Simplifications & explicitly out of scope
## 6. Test obligations (TDD)            ← the red tests that must exist BEFORE code; links the test-plan file
## 7. v1 delta                          ← which v1 spec section / code mechanism this replaces (traceability)
## 8. Open items                        ← must be empty, or listed with an owner and a blocking batch
```

The top-level `LSQv2_Block_Spec.md` uses its own extended structure (see card 1) — it is the  
block-level authority, not a sub-block.

Extra obligations:

- **§0 is mandatory** and must list every plan-set decision the spec consumes  
  (e.g. VLQ spec §0 lists: R2 D1-R2, R5, V13, V6, V9). A reviewer checks §0 first.
- **§1 must state a per-cycle call bound** for every CalleeIfcCL (project rule:  
  at most one call per interface per cycle; multi-entry payloads, not repeated calls).
- **memoryType slices:** a spec that touches memory must not restate the encoding — it  
  references `LSQv2_Block_Spec.md §5` and owns only its slice (stated in its §1/§3).
- **No-Uncache line (I11):** any memory-touching spec's §5 carries: *"No Uncache buffer in v2  
  (S3): NC/MMIO requests take the normal pipeline (L1 probe skipped per Block-Spec §5) and  
  replay through LRQ; no MMIO ROB-head ordering, no bus side-effect modelling (TB-served memory)."*
- **§6 must name concrete test files** under `pymtl3/o3-block-tests/LSQv2_<Block>/`.

---

## 3. The specs

### W0 — the block-spec core + harness (no dependencies; land first)

**1. `LSQv2_Block_Spec.md`** — *the top-level block spec; carries the folded params, the  
interface contract, and the memoryType functionality. Written in two passes:*  
**W0 = §2 + §3 + §5** (everything else consumes them); **W5 = §1/§4/§6/§7/§8** (needs the  
sub-block specs to exist so the map and flows cannot contradict them).

- §1 **Scope & role**: in/out of scope (plan §0.2). Out-of-scope must state: no Sbuffer in the  
  LSQ (R3/V4); no O3↔PL2 wiring; **no LoadQueueUncache (S3/I11)** — NC/MMIO requests take the  
  normal pipeline with the L1 probe skipped (§5) and replay through LRQ; no MMIO ROB-head  
  ordering, no bus side-effect modelling (memory is TB-served); revisit with O3↔PL2 integration.
- §2 **Parameters & configuration** *(folded Config spec)*: VLEN; EEW set {8,16,32,64};  
  `maxFlowNum = VLEN/8`; `NumLsElem` width; queue sizes (VLQ 120 / RAR 96 / RAW 56 / LRQ 120 /  
  VSQ 128 / PSQ 64 — V13); vector port params `VLoadPorts`/`VStoreAddrPorts`/`VStoreDataPorts`  
  = 1 each (V10); scalar ports; PMA injection surface (V11); the **scaled-down parity config**  
  (XS `MinimalConfig`-style 24/24/12/24, PSQ 16 — risk 1b). Derived-constant formulas; XS's  
  hardcoded `maxFlowNum = 16` inconsistency is explicitly *not* copied (V6).  
  Acceptance: no `LSQv2_*_SubBlock_Spec.md` contains a bare numeric capacity; grep audit clean.
- §3 **External interface contract** *(folded InterfaceContract — the v1 house pattern: the  
  block spec owns the interface chapter)*: §3.1 frozen v1 port list (one row per port, exact  
  signature + per-cycle call bound, from plan §1.4); §3.2 **E1** snoop/release (RAR);  
  §3.3 **E2** `DTLBToLSQResp.memoryType`; §3.4 **E3** memoryType on `VAProbeReq`/`VAProbePA`  
  and on `LoadToDCacheReq`/`StoreToDCacheReq` + **probe-skip for uncached/device**;  
  §3.5 **E4** vector: **(a) the uop hand-off contract** *(folded VectorUopHandoff — the bundle  
  `numLsElem`/`vl`/`vstart`/`sew`/`lmul`/`eew`/`nf`/`uopIdx`/`lsqIdxStart/End`/mask/`vma`/`vta`;  
  atomic range reservation, all-or-nothing; whole-range cancel on redirect; per-uop completion  
  across per-flow entries; what the LSQ may assume + the assertion that fires on violation)*,  
  (b) the `vldout` writeback channel, (c) the VStd store-data producer; §3.6 free/internal  
  interfaces (may change without an ADR); §3.7 authority order + future consequences not built  
  (PL2 buffer-empty fence visibility; O3↔PL2).
- §4 **Sub-block map**: one paragraph + link per #3–#15.
- §5 **memoryType** *(folded classifier — a functionality, not a block)*: the 5-value encoding  
  (XS §10.2: `cacheable`/`memoryPbmtNc`/`memoryPbmtIo`/`devicePbmtNc`/`deviceIo`) + derived  
  predicates (`isDeviceRegion`, `isMMIO`, `isPbmtNC`, `isCacheable`); classification = config  
  address-range PMA table (injected, V11) + PTE PBMT from the DTLB response; **precedence:  
  PBMT ≠ 0 overrides PMA** (documented foot-gun, XS §10.4); the shared classification function;  
  the propagation map (DTLB resp → entries → probe decision → PA access) with **the slice each  
  spec owns**: DTLBProbeCL addendum = E2 field + skip mechanics; `LSQv2_LoadUnit` = probe  
  decision + type on `LoadToDCacheReq`; `LSQv2_StoreUnit` = record at STA;  
  `LSQv2_PhysicalStoreQueue` = entry field + type on `StoreToDCacheReq`.  
  Out of scope here: PMP, NC write-combining (8 B window), `memBackTypeMM`.
- §6 **End-to-end flows**: scalar load; scalar store; LR/SC (V2-F1); vector uop; fence &  
  non-spec; squash/redirect (range cancel); TLBI.
- §7 **Validation & cutover gate**: parity suite **and** scaled-down config; no v1 fallback.
- §8 **v1 delta & retirement**: retires `LSQ_Block_Spec.md` + the four v1 sub-block specs.
- Tests (`LSQv2_Block/`): interface-contract test (every frozen port present with the v1  
  signature, from W0); config tests (each derived constant vs its formula; VLEN=256/512 sweep);  
  memoryType truth table per PMA range × PBMT + probe-skip + "PBMT overrides PMA" case.


**2. `LSQv2_TestbenchInjection_Spec.md`** — *what the harness must provide before behaviour is  
testable.*

- Purpose: RAR has no producer without an injector (plan risk 2); PMA must be per-test (V11);  
  vector uops have no producer until VEC-D lands (V14).
- §1 **RAR release injector** (V2): a TB-side port that asserts a line release for a chosen PA;  
  deterministic, scriptable, counts releases — plus the negative case (no release ⇒ no RAR flush).
- §2 **PMA injection** (V11): address-range table declared per test; PBMT override cases  
  (feeds Block §5 tests).
- §3 **vector uop stub** (V14) emitting synthetic VLEN-sized uops to **Block §3.5(a)**.
- §4 responder obligations: memoryType must be observable at the TB responder (assert the  
  D-Cache PA request carries it; assert **zero** `VAProbeReq` for uncached/device).
- §5 det=1 / seed discipline; the injection API must not perturb scheduling.
- Acceptance: `conftest.py` monkey-patch surface extended to the new ports; every injection  
  point has a counter asserted in at least one test.

### W1 — parent interfaces + shared support

**3. `LSQv2_LSQParentCL_SubBlock_Spec.md`** — *top-level wiring + the only owner of external ports.*

- §1 = the frozen + extended external interface (**mirrors Block §3**, with call bounds) ·  
  §2 sub-block instance list and the internal wiring table (who calls whom; one call per  
  interface per cycle) · §3 dispatch/insert, squash/redirect fan-out (**whole-range cancel**  
  for vector uops), commit fan-out · §4 status aggregation (`bc_free_lq_entries`,  
  `bc_free_sq_entries`, `bc_iew_has_stores_to_wb`, `has_stores_to_wb`) · §5 timing/recovery  
  (multi-cycle walk; `lqRecoverStall`/`sqRecoverStall`-equivalent staggering of dispatch) ·  
  §7 v1 delta: replaces `LSQParentCL_SubBlock_Spec.md` wholesale (v1's LQCore/SQStore/StoreSet  
  wiring, the drain FSM, and the `up_squash_walk` shape).
- Written in two passes: §1–§2 in W1 (children are then written against a fixed parent  
  contract), §3–§5 in W5 once the children exist.
- Tests: `LSQv2_LSQParent/` — walking-skeleton (alloc/dealloc only, zero forwarding) first.

**4. `LSQv2_LQSupport_SubBlock_Spec.md`** — *FreeList + `LqPAddrModule` (hash) + `LqMaskModule`.*

- Why a separate spec: RAR, RAW and LRQ all use them (XS §7.6, one implementer in Batch R);  
  without it, the hash and the release/violation match semantics get re-derived three times.
- §1 FreeList interface (alloc width, free width, pre-alloc on/off per user, `empty`→full signal) ·  
  §2 `genPartialPAddr` hash (RAR: 16-bit, paddr[6..49] XOR-folded; RAW: paddr[27:4]) and the CL  
  implementation of the CAM (`numRead`/`numWrite`, write-delay model) · §3 `LqMaskModule`  
  overlap semantics `(q & e).orR` · §4 the three match kinds used by RAR/RAW  
  (`violationMmask` w/ optional cache-line check, `releaseViolationMmask`, `releaseMmask`) ·  
  §5 simplification: no banked write ports; CAM is a dict/list scan in the CL model, but the  
  **match semantics must be bit-identical** to XS.
- Tests: hash golden vectors taken from XS formulas; CAM match-kind truth table; FreeList  
  alloc/free/wrap/never-double-alloc invariants.


### W2 — the six queue specs (can be authored in parallel after W1)

**5. `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`** — *load order ledger.*

- §1 dispatch enqueue (vector uop reserves `numLsElem` **consecutive** entries; wrap-aware  
  range hit test; same-cycle enqueue-cancel), writeback mark, dequeue (program-order completion  
  driven, **not** ROB-commit driven), redirect cancel (whole-range), `ldWbPtr` export ·  
  §2 entry fields (`allocated`, `robIdx`, `isvec`, `committed` = "executed & result valid",  
  per-uop completion state for vector ranges) · §3 the wrap/FreeList-free FIFO pointer model and  
  the CL simplification (no `LSQEnqWidth=8` precomputed pointer vector — see §5) ·  
  §4 recovery timing (`lqRecoverStall` equivalent) · §7 v1 delta: replaces `state_lq`  
  bookkeeping in `LQCoreCL_SubBlock_Spec.md` and the `lq_idx` allocation in  
  `LSQParentCL_SubBlock_Spec.md`.
- Named-semantics trap to state explicitly: XS `committed` here means "executed", **not** ROB commit.
- Tests: alloc/dealloc FIFO; `numLsElem` range reservation incl. wrap; redirect cancels the whole  
  range and never a suffix of it; `ldWbPtr` monotonicity.

**6. `LSQv2_LoadQueueRAR_SubBlock_Spec.md`** — *RAR: keep the older load, flush after it.*

- §1 allocate (load s2; **NC/device loads exempt — `released` preset**, type per Block §5),  
  **E1 release/probe port** (line-address release sets `released` on matching entries — the  
  involuntary source, same signal as voluntary eviction), deallocate, query (younger-than filter  
  vs `ldWbPtr`), violation output · §2 fields (`allocated`, `robIdx`, `released`, hashed paddr  
  key) · §3 the check: "any younger entry that read a released line?" → `flushAfter` from the  
  **violating load's own PC**, older load's result **preserved** · §4 timing (2-cycle detect +  
  rollback) · §5 out of scope: cache-line-granularity check (XS hashes and drops the low 6 bits  
  — keep the false-positive behaviour and document it), snoop source modelling beyond the E1 port.
- Tests **with injector #2 §1**: released set → selective flush fires; younger load replayed;  
  older load's value unchanged; no release ⇒ no flush; NC exempt case.

**7. `LSQv2_LoadQueueRAW_SubBlock_Spec.md`** — *RAW: nuke from the violating load.*

- §1 allocate (`needEnqueue` = an older un-translated store exists), release (all older store  
  addresses ready), store-side CAM query (STA address writeback drives it), violation output ·  
  §2 fields (`robIdx`, `sqIdx`, `datavalid`, `willRevoke`, paddr/mask CAM keys) ·  
  §3 selection: youngest-first is *not* used — XS picks the **oldest** violating load  
  (`RollbackGroupSize` age matrix; CL: an oldest-wins scan, same-cycle determinism rule) ·  
  §4 suppression rules (store TLB-miss suppresses rollback; `willRevoke` masks the freeing entry) ·  
  §5 payload: `rob_idx` + `sre_id` per the anchor law (ADR 0042), plus MDP training output ·  
  §7 v1 delta: replaces `violation_check` in `LQCoreCL_SubBlock_Spec.md` §3.3 / `SQStoreCL`  
  (v1 scans every load; v2 registers only loads at risk).
- Tests: registration condition; oldest-wins with two candidate loads; TLB-miss suppression;  
  `datavalid=0` loads never trigger; nuke payload correctness; MDP train fires once per violation.

**8. `LSQv2_LoadQueueReplay_SubBlock_Spec.md`** — *the retry scheduler.*

- §1 enqueue (all non-completing loads, `ready` always true — never back-pressures the pipeline),  
  wakeup inputs per cause, dequeue/re-issue selection, capacity-full handling ·  
  §2 fields (cause bits, wait targets, `vecReplay` fields: `elemIdx`, `mbIndex`,  
  `elemIdxInsideVd`, `vecActive`, mask) · §3 cause set and **priority**: `C_MA` (MDP wait),  
  `C_FF` (forward-data wait), `C_TM` (TLB miss), `C_SO`/`C_ST` (store ordering / non-spec),  
  `C_RAW` (RAW queue full); **no `C_UNCACHE` — there is no Uncache queue in v2 (I11)**;  
  data-cause-first then oldest ·  
  §4 liveness argument (why a load cannot livelock; XS's 2048-cycle special mode is **not**  
  modelled — CL replay polls next cycle, no port starvation, plan §0.2.3) ·  
  §7 v1 delta: replaces v1's in-entry polling + `fu_nack` retry path.
- Tests: each cause enqueues/wakes/dequeues; priority order under simultaneous causes;  
  `vecReplay` fields survive a replay and return to the **same** merge-buffer slot; no double  
  enqueue; never back-pressures (`ready` always true) — asserted.

**10. `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`** — *store order ledger (post-commit only).*

- §1 dispatch enqueue (`reqNum` = `numLsElem` physical slots; scalar = 1; barrier placeholders  
  per ADR 0041), retire walk driven by ROB commit, redirect recovery, pointer/physical-ptr  
  export · §2 fields (`allocated`, `robIdx`, `uopIdx`, `reqNum`, snapshot of the physical end  
  pointer) · §3 **no `preCommitPtr`** (D1-R2 pure post-commit) and the preserved  
  `squash ∩ canWB = ∅` invariant (2026-09-30) · §4 recovery: snapshot-based physical pointer  
  restore, 4-cycle `sqRecoverStall` equivalent · §5 out of scope: `EnsbufferWidth`  
  early-release feedback (that exists only because XS has an Sbuffer; v2 drains direct) ·  
  §7 v1 delta: replaces the SQ order ledger + `commit_stores` walk in `SQStoreCL_SubBlock_Spec.md`.
- Tests: `reqNum>1` allocation and retirement; placeholder slots (ADR 0041); redirect restores  
  the physical pointer exactly; post-commit-only assertion (no store leaves before commit).

**11. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`** — *store body + forwarding + drain.*

- §1 STA/STD write paths (from #12), forwarding query, drain to `dcache_store_pa_req`,  
  completion ack, squash/redirect clearing · §2 data entry (`size`, `vaddr`/`paddrHigh`,  
  `byteMask`, `data`, **`memoryType` recorded at STA (its slice of Block §5)**, `cboType`,  
  `is_sc`) + ctrl entry (`addrValid`, `dataValid`, `committed`, `canWB`, `hasException`,  
  sent-but-unacked) · §3 forwarding (XS §8.2: **single youngest full-coverage match**;  
  incomplete coverage ⇒ fail-and-replay, no multi-store merge) **+ V2-F1: an issued successful  
  SC may forward** (supersedes the 2026-08-27 decision; `sc_failed` still never forwards) ·  
  §4 drain: in-order from head, direct to the D-Cache PA interface (**no Sbuffer**), memoryType  
  carried, non-spec/fence gating, `storesInFlight` cap ·  
  §5 out of scope: Sbuffer, NC write-combining, UnalignQueue (v1 misaligned split ADR 0005  
  stays), CBO FSM beyond v1's store-as-CBO (ADR 0018) + the I11 no-Uncache line ·  
  §7 v1 delta: replaces `SQStoreCL_SubBlock_Spec.md` §3.4/§3.5/§3.6.
- Tests: forward hit/miss/incomplete-coverage; issued-SC forwards (and `sc_failed` does not);  
  head-of-line blocking by a non-spec store; memoryType on the PA request; drain order;  
  `has_stores_to_wb` truth across the drain handshake.

### W3 — pipelines and the predictor

**9. `LSQv2_LoadUnit_SubBlock_Spec.md`** — *the load pipeline that drives everything above.*

- §1 stage contract: s0 accept/address → s1 translate (+ L1 probe, **skipped for  
  uncached/device — its slice of Block §5**) + forward query → s2 RAR/RAW checks +  
  forward/merge resolution → s3 writeback or LRQ enqueue · §2 per-stage latched state and the  
  misaligned two-fragment path (ADR 0005) · §3 the "does this load complete?" decision table  
  (forward OK / D-Cache data / replay / fault) · §4 vector: a flow inside a uop is one pass  
  through this pipeline; flow issue rate default 1/cycle inside a uop (V10) ·  
  §5 out of scope: way prediction, MSHR/bank, DCache arrays + the I11 no-Uncache line ·  
  §7 v1 delta: replaces `LQCoreCL_SubBlock_Spec.md` §3.3 (the whole execute path).
- Tests: one test per completion outcome; probe-skip path; two-fragment misaligned; vector flow  
  serialized inside a uop; every replay path lands exactly one LRQ enqueue.

**12. `LSQv2_StoreUnit_SubBlock_Spec.md`** — *STA/STD pipeline (ADR 0027 carried into v2);  
VStdExeUnit folded in (V12).*

- §1 `execute_store_addr` (STA) and `execute_store_data` (STD) stages; address writeback drives  
  the RAW CAM query (#7) and **records memoryType at STA (its slice of Block §5)** ·  
  §2 data capture, `is_sc`/SC handling · §3 **vector store data path (V12 + the folded  
  VStdExeUnit)** — a dedicated VStd producer delivers a uop's flows through the same STD  
  interface, ≤64 bit per flow, once per flow, with the flow-readiness broadcast  
  (`stDataReadyVec` equivalent) · §4 ordering: STA may run before STD; a store is drainable  
  only when both are valid · §7 v1 delta: replaces `SQStoreCL_SubBlock_Spec.md` §3.2 (the  
  STA/STD split was undocumented there).
- Tests: STA-before-STD and STD-before-STA; SC; **vector multi-flow data delivery (VStd path:  
  right byte lanes, one STD per flow, replay does not re-deliver stale data)**; memoryType  
  recorded at STA and present before the RAW query.

**15. `LSQv2_StoreSetCL_SubBlock_Spec.md`** — *MDP: strict mode + `clear_lfst` fix.*

- §1 interfaces (unchanged ports + strict-mode config + LFST wakeup → LRQ `C_MA`) ·  
  §2 state (SSIT/LFST + `strict` bit + `strictResetPeriod`) · §3 dispatch prediction, violation  
  training, issue-store, squash · §4 **V2-F3 `clear_lfst` gating fix** (the three sites are  
  gated on `fsm=="idle"` and never fire — ADR 0035 deviation) · §5 **V2-F4 strict mode**  
  (wait even when the predicted dependency is not certain) and its reset period ·  
  §6 the zero-net-effect evidence (2026-08-31: prediction ON/OFF byte-identical, 1007  
  violations) as the **acceptance target**: after V2-F1/F2/F3/F4 the lrsc suite must show  
  violations → near 0.
- Tests: `clear_lfst` fires (assert a non-zero counter where v1 records zero); strict mode  
  changes the wait decision; LFST wakeup reaches LRQ as `C_MA`; the existing `StoreSet` block  
  suite migrated to the v2 file.

### W4 — vector

**13. `LSQv2_VectorLSQ_SubBlock_Spec.md`** — *uop → flows → accesses.*

- §1 interfaces: uop accept (**Block §3.5(a)**), per-flow entry allocation in VLQ/VSQ, flow  
  issue into the load/store pipelines, `vldout` writeback, readiness broadcasts  
  (`stAddrReadyVec`/`stDataReadyVec` equivalent) · §2 flow definition and count  
  (`GenRealFlowNum`: `MulDataSize(emul) >> eew` ⇒ `VLEN/EEW`; unit-stride aligned may be **one  
  whole-chunk flow**) · §3 addressing modes — **all four** (V8): unit-stride (incl. aligned  
  whole-chunk 128-bit), strided, indexed, segment (`nf`) · §4 per-flow entry lifecycle and  
  per-uop completion · §5 `vecReplay` interlock with #8 and #14 · §6 out of scope:  
  `HybridUnit`, `isLastElem` (XS leaves it `DontCare` — do not copy) · §7 v1 delta: entirely  
  new (v1 has zero vector memory).
- Tests: one test file per addressing mode; flow-count table per (VLEN, EEW, LMUL) from  
  Block §2; range allocation + whole-range cancel; flows completing out of order.

**14. `LSQv2_MergeBuffer_SubBlock_Spec.md`** — *the gather stage (V7/V15/V16).*

- §1 allocate one slot per in-flight vector uop; per-flow record keyed by `mbIndex` /  
  `elemIdxInsideVd`; release on whole-register writeback · §2 slot fields (data bytes,  
  **per-element valid bitmap**, `vecActive`, mask, `reg_offset`, `vstart` gating, tail policy) ·  
  §3 completion → one whole-register `vldout` write through the Mgu-equivalent (mask/`vta`/tail,  
  `vstart`, EEW/SEW narrowing) · §4 **V16 first-fault**: partial success — elements before the  
  fault are committed, `vl` truncated, trap reported; the per-element bitmap is what makes this  
  possible · §5 out of scope: register-side MGU micro-architecture, `VlMergeBufferSize`/  
  `VsMergeBufferSize` split (v2 uses one shared structure) · §7 v1 delta: new.
- Tests: out-of-order flow arrival → single writeback; masked-off flows (occupy entries, issue  
  no access, write nothing); tail undisturbed vs agnostic; `vstart` skip; first-fault partial  
  success + `vl` truncation + trap.

---

## 4. Authoring order (dependency DAG)

```
W0 (no deps, can be written in parallel)
  1 Block §2 params ──┬── §3 interface contract (incl. E4a uop hand-off) ──┬── §5 memoryType
  2 TestbenchInject ──┘                                                    │
W1                                                                         │
  3 LSQParentCL §1-§2 ─────────────────────────────────────────────────────┤
  4 LQSupport ─────────────────────────────────────────────────────────────┘
W2 (parallel, all depend on 1§2/§3 + 3 + 4)
  5 VLQ ──┬── 6 RAR ──┬── 8 LRQ
  7 RAW ──┘           │
 10 VSQ ──── 11 PSQ ──┘
W3
  9 LoadUnit (needs 5/4/6/7/8/11/1§5)
 12 StoreUnit (needs 10/11/1§5)
 15 StoreSetCL (needs 8)
W4
 13 VectorLSQ (needs 1§3.5a/5/9/10/12) ── 14 MergeBuffer (needs 13, V15/V16)
W5
  3 LSQParentCL §3-§5 (wiring) ── 1 Block §1/§4/§6-§8 (needs #2-#15)
```

Hard sequencing rules:

1. **Block §2 before anything** — no spec may contain a bare constant.
2. **Block §3.5(a) before #13** (vector cannot be specified without the uop contract, and  
   VEC-D must not block LSQ — V14; VEC-D reads Block §3.5(a)).
3. **#2 §1 before #6's tests are considered valid** (RAR without an injector is unvalidated).
4. **#3 §1–§2 before W2** so all children are written against one fixed parent contract.
5. **Block §5 before any test that asserts probe-skip or a memoryType field.**

---

## 5. Cross-cutting invariants every spec must carry

> **Id note (coverage-audit C34):** `I1` and `I4` are re-keyed **`P-I1`** / **`P-I4`** — bare `I1`/`I4` collided with Block §0's `I1` (one VSQ entry per store **uop** + credit reservation) and `I4` (head-early per-uop **drain**), different mechanisms under the same ids. `P-` is this plan-set's own prefix; the remaining rows keep their bare ids (no collision reported).

| #   | Invariant                                                                                                                                                                                                                                                  |
| --- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| P-I1 | One LSQ entry per **flow**; `numLsElem = flowNum`; dispatch reserves the range atomically; redirect cancels whole ranges (R5).                                                                                                                             |
| I2  | All flow-count/width constants derived from VLEN and **referenced to Block §2**; never hardcode XS's `maxFlowNum = 16` (V6).                                                                                                                               |
| I3  | memoryType: the 5-value encoding, PMA+PBMT semantics and **probe-skip rule live in Block §5**; uncached/device never initiates an L1 probe; the type travels on the D-Cache PA access (E2/E3); sub-block specs own only their slice and must reference §5. |
| P-I4 | Post-commit drain only; `squash ∩ canWB = ∅` preserved (D1-R2).                                                                                                                                                                                            |
| I5  | At most one call per interface per cycle (project rule); multi-entry payloads instead.                                                                                                                                                                     |
| I6  | det=1 for every test a spec names; no `id()`-based scheduling in anything compared.                                                                                                                                                                        |
| I7  | Every spec §7 (v1 delta) names the v1 spec section or code mechanism it replaces; nothing is "new" without saying what it retires.                                                                                                                         |
| I8  | Every spec §6 names real test files; a spec without red tests is not authored, only drafted.                                                                                                                                                               |
| I9  | Vector semantics boundary: mask + tail(`vta`) + `vstart` + full first-fault are **in**; anything beyond that is §5 out-of-scope (V15/V16).                                                                                                                 |
| I10 | No Sbuffer in the LSQ; the drain interface just carries memoryType (R3/V4).                                                                                                                                                                                |
| I11 | **No LoadQueueUncache in v2 (S3)**: NC/MMIO requests take the normal pipeline (L1 probe skipped per Block §5) and replay through LRQ; no MMIO ROB-head ordering, no bus side-effect modelling (TB-served memory); revisit only with O3↔PL2 integration.    |

---

## 6. Retirement at cutover (Batch 8)

| File                                               | Action                                                                                                                                       |
| -------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `LSQ_Block_Spec.md`                                | **delete at cutover** — replaced by `LSQv2_Block_Spec.md` (#1)                                                                               |
| `LQCoreCL_SubBlock_Spec.md`                        | **delete** — split into #5/#7/#9 (+ #4)                                                                                                      |
| `SQStoreCL_SubBlock_Spec.md`                       | **delete** — split into #10/#11/#12                                                                                                          |
| `LSQParentCL_SubBlock_Spec.md`                     | **delete** — replaced by #3                                                                                                                  |
| `StoreSetCL_SubBlock_Spec.md`                      | **delete** — replaced by #15                                                                                                                 |
| `DTLBProbeCL_SubBlock_Spec.md`                     | **keep + amend** (E2 `DTLBToLSQResp.memoryType` field + probe-skip mechanics; classification semantics per Block §5) — it is not an LSQ file |
| v1 block tests `LQCore/`, `SQStore/`, `LSQParent/` | **retire** at cutover (they assert v1 internals)                                                                                             |
| `docs/block_testplan/*`                            | add the `LSQv2_*` test plans; no v1 plan exists today                                                                                        |

---

## 7. Decisions (grill record)

| #      | Question                                                 | Resolution                                                                                                                                                                                                                                                     |
| ------ | -------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Q1** | Top-level spec name                                      | **RESOLVED (user, S3): `LSQv2_Block_Spec.md`** — takes the prefix, no "LSQ" infix; v1 `LSQ_Block_Spec.md` deleted at cutover.                                                                                                                                  |
| **Q2** | MergeBuffer standalone or folded into VectorLSQ?         | **RESOLVED (user, S2): standalone** (#14) — V15/V16 are the largest correctness risk and need their own test plan.                                                                                                                                             |
| **Q3** | VStdExeUnit standalone or folded?                        | **RESOLVED (user, S2): folded into StoreUnit** (#12 §3).                                                                                                                                                                                                       |
| **Q4** | StoreSetCL — new `LSQv2_` file or edit v1 spec in place? | **RESOLVED (S3, per the prefix rule): new `LSQv2_StoreSetCL_SubBlock_Spec.md`** (#15) — v1 code lives until cutover and its spec must keep describing it until then.                                                                                           |
| **Q5** | LoadUnit / StoreUnit — own specs or parent sections?     | **RESOLVED (user, S2): own specs** (#9/#12) — v1's drift came from pipelines living inside the queue specs.                                                                                                                                                    |
| **Q6** | Config / interface contract — standalone files?          | **RESOLVED (user, S3): folded into `LSQv2_Block_Spec.md`** as §2 (params) and §3 (contract, incl. the E4a uop hand-off); the memoryType classifier is likewise a **functionality** (Block §5 + slices), not a spec. Everything stays in `docs/block_spec_cl/`. |
| **Q7** | Test plans: per-block files or one consolidated file?    | ~~**OPEN (default: per-block `LSQv2_<Block>_Test_Plan.md`**, matching `BAC_Test_Plan.md`; plan-set §4 keeps the suite-level view).~~ **RESOLVED BY RULING (coverage-audit C34; ADR 0043 §18 `g-testplan` — "the 15 `docs/block_testplan/` files are **deferred** to their batch (stated)", recorded at Block §4's MC-17 tombstone): the per-block `docs/block_testplan/LSQv2_<Block>_Test_Plan.md` files are a settled DEFERRAL to each family's implementation batch — not an open flag and not an unowned question. The per-block default above stands as the deferred layout; no format decision remains pending.** |
| **Q8** | LoadQueueUncache in v2?                                  | **RESOLVED (user, S3): NO** — no Uncache queue and no spec; see I11.                                                                                                                                                                                           |
| **Q9** | Which spec first?                                        | **HOLD (user, 2026-10-02): do not start authoring yet.** When it opens: `LSQv2_Block_Spec.md` §2/§3/§5 (W0, everything consumes them), or #2 TestbenchInjection if the harness must unblock first.                                                             |

---

## 8. Revision history

| When               | Version | Change                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| ------------------ | ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 2026-10-02 (night) | S1      | first spec-set plan: 19 `LSQv2_` specs + 1 deferred; naming/placement rules (§0), standard skeleton with mandatory §0/§6/§7/§8 (§2), per-spec cards (§3), authoring DAG (§4), cross-cutting invariants (§5), retirement list (§6), grill Q1–Q9 (§7)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| 2026-10-02 (night) | S2      | grill Q1/Q2/Q3/Q5 resolved: top-level spec takes the prefix; MergeBuffer standalone; VStdExeUnit folded into StoreUnit; LoadUnit/StoreUnit standalone. **This revision was lost to an external reformat/revert** (same class as the 17:14 plan-set revert); superseded by S3.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| 2026-10-02 (late)  | S3      | **user consolidation rulings:** (a) top-level spec = **`LSQv2_Block_Spec.md`**; (b) **config + interface contract folded into the block spec** (§2/§3; the E4a vector uop hand-off is Block §3.5(a) — the standalone VectorUopHandoff file is withdrawn); (c) **memoryType is a functionality**: Block §5 holds the encoding/PMA+PBMT classification/probe-skip, consuming sub-block specs own only their slices — the standalone classifier spec is withdrawn; (d) **no LoadQueueUncache in v2** (I11) — deferred item removed. Final set = **15 specs, no deferred**. **Third external overwrite at 23:03:16 restored this file to S1**; S3 re-deployed at ~23:10 with the CANONICAL-S3 marker and a pristine copy at `.workbuddy/lsq-v2-spec-set-S3.canonical.md` — reload the file in the editor before viewing; do not save a stale buffer over it. |
| 2026-10-11 | S4 | coverage-audit C34: §5's `I1`/`I4` re-keyed `P-I1`/`P-I4` (bare ids collided with Block §0's different-mechanism `I1`/`I4` — the §5 id note records the convention); §7 Q7 closed from ADR 0043 §18 `g-testplan` (test plans deferred to their family's implementation batch — Block §4's MC-17 record; the per-block default stands as the deferred layout) |
