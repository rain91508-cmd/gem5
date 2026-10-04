# LSQv2_StoreUnit — STA/STD pipelines + folded VStd — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (ports/sizes), §3.3–§3.4 (E2/E3 memoryType), §5 (memoryType authority), §6.3 (LR/SC walk)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W2/W4/W16, §3.3 (`nonSpecInstReady` SC branch → `sc_eval`)
> **Consumes:** PSQ (`write_addr`/`write_data`), RAW (`store_addr_writeback`), StoreSet (`updateLFST` + ready events), LoadUnit (`set_reservation`)
> **Behavioral reference:** XS `NewStoreUnit.scala` + `StdExeUnit.scala` + `VStdExeUnit.scala` (XS spec §6.1–§6.3)
> **v1 reference:** `SQStoreCL_SubBlock_Spec.md` §3.2 (the execute path this replaces — the STA/STD split was undocumented there); `LSQ_Block_Spec.md` §1.2/§3.9
> **Implementation:** `pymtl3/o3/lsq_v2/store_unit_cl.py`
> **ADRs carried:** ADR 0002 (reservation/address fields), ADR 0005 (two-fragment split), ADR 0018 (store-as-CBO), ADR 0022 (req tag), ADR 0024 D3 (AMO pair), ADR 0027 (STA/STD decomposition), V2-F1/V2-F2

The StoreUnit executes the two halves of every store (ADR 0027): the **STA** pipeline (`storeAddrPorts` instances) translates the address and drives the store's whole speculative effect — PSQ address write, RAW violation-detection query, StoreSet LFST update; the **STD** pipeline (`storeDataPorts` + the folded **VStd** producer, V12) delivers the data. The halves arrive order-independently; a store is complete (drainable) only when the PSQ slot is `allValid` (PSQ §3.4). It also owns the LL/SC reservation registers (ADR 0002 partitioning) and the SC resolution at ROB-head release. One sentence: **STA makes the address visible to everything; STD makes the data visible to everything; SC resolves at release.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **ADR 0027 (STA/STD split, carried):** stores are ALWAYS decomposed — STA (`execute_store_addr`, sourced from the AddressCalcFU through IQ issue) and STD (`execute_store_data`, sourced from ReadOperand, **bypassing** the IQ/FUPool). The halves arrive order-independently; the violation scan runs at PA-known regardless of data; the drain self-gates on `allValid` (PSQ §3.4/§3.5). The legacy unified `execute_store` does not exist.
- **E2/E3 + the Block §5.3 slice:** `memoryType` arrives **with** `translate_result` (E2 — no XS `waitStoreS2` backfill); this block records it at STA into the PSQ slot **before** the RAW query leaves (single-phase `write_addr`, PSQ §3.1) and it rides every drain request (E3, PSQ-owned).
- **W4:** STA s1 → RAW `store_addr_writeback` + PSQ `write_addr` + StoreSet `updateLFST` (one call each, I5).
- **V2-F1:** an issued, successful SC may forward; `sc_failed` never forwards (PSQ §3.3).
- **V2-F2 (normative endpoint rule):** every store readiness event this block emits fires at the `write_addr`/`write_data` **edge** — the cycle the effect becomes PSQ-visible — never at `fsm='executed'`/ROB-release. This closes the v1 G1 window (the woken LR racing the D-Cache write; plan-set root cause (a)). Consumers: the PSQ ready frontiers (C_FF/C_MA polls), StoreSet LFST wakeup (W14), the dependents broadcast.
- **ADR 0002 partitioning:** the LL/SC reservation registers (`reservation_valid/addr/rob_idx` per `tid`) live **here**; LoadUnit's LR calls `set_reservation` at its writeback (LoadUnit §3.9); squash clears reservations younger than the flush point (v1 §3.9 rule).
- **ADR 0024 D3 + plan-set R9:** AMO = LQ+SQ pair, kept; STD bypasses AMO source data to the AtomicsUnit (§3.3); the pair allocation is dispatch machinery (Block §3.5).
- **ADR 0005 for stores:** the misaligned store is the PSQ **in-entry two-fragment** model (`cross` + `paddr2`, PSQ §1/§3.5) — per-fragment translate at STA, one combined `write_addr` (§3.6).
- **SC release path (PSQ §3.2/§3.4/§3.5, amended):** two-write discipline (STD data write, then the resolution write); drain on **release** (`sc_released`, sole setter = PSQ `non_spec_release`), never on commit; the parent routes `nonSpecInstReady`'s SC branch to this block's `sc_eval` (parent §3.3).
- **I5/I6:** ≤ 1 call per interface per cycle per instance; det=1. `storeAddrPorts=2` / `storeDataPorts=2` (v1 Issue 14), `VStoreAddrPorts=1` / `VStoreDataPorts=1` (V10) — Block §2 values.

## 1. Interfaces

Widths per Block §2 (`SQIdxW` physical, `ReqTagW`). All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and apply in the StoreUnit's `@update_once`.

### 1.0 Stage contract (normative)

| Stage | Function (one STA instance, one pass) |
|---|---|
| **STA s0** | Source arbitration (table below); vaddr + byte-mask computation; alignment three-way (aligned / misaligned head — ADR 0005); `translate_req` issue (ADR 0022 tag, `is_sq=1`); barrier uops short-circuit (§3.1 #4). |
| **STA s1** | `translate_result` (3-way, E2); classification consumed; hit → the §3.2 effect triple (`write_addr` + `store_addr_writeback` + `updateLFST`); miss → Nack (§3.2 #3); fault → `write_addr(has_exception)` + fault completion (§3.2 #4); TLBI-stale re-translate (§3.8). |

STD is **single-stage** (XS §6.3 parity): accept → §3.3. The VStd producer is a per-uop delivery loop feeding the STD path (§3.5).

**STA s0 source arbitration (fixed priority, high → low):**

| Priority | Source | Interface |
|---|---|---|
| 1 | Misaligned tail (frag1) of this instance's in-flight head | internal (deadlock avoidance, ADR 0005) |
| 2 | Vector store-address flow | VectorLSQ flow bundle (VectorLSQ §1) |
| 3 | New scalar STA | `execute_store_addr` (W2) |

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Bound | Semantics |
|---|---|---|---|---|
| `execute_store_addr` | Issue router (W2) | `(tid, sq_phys_idx, vaddr_operands, size, rob_idx, pc, flags{is_sc, is_atomic, is_release, barrier, is_cbo, cbo_type}, ssid, vec_echo?, cluster_id, iq_local_id)` | 1 call / instance | New scalar STA into s0 (row 3). `sq_phys_idx` = the dispatch reservation (VSQ §1 echo). `ssid` = the StoreSet set id for `updateLFST`. |
| `execute_store_data` | ReadOperand path (v1 surface — **not** IQ/FUPool) | `(tid, sq_phys_idx, data, squashed=False)` scalar; `(tid, uop_id, vs_value, flow_map)` vector (routes to VStd, §3.5) | 1 call / port | STD data for one slot (§3.3) or a vector uop's data delivery trigger. |
| `set_reservation` | LoadUnit s3 (LoadUnit §3.9) | `(tid, paddr, size, rob_idx)` | 1 call | LR completed with data → set the LL reservation (§3.4 #1). |
| `sc_eval` | parent §3.3 (`nonSpecInstReady` SC branch) | `(tid, rob_idx)` | 1 call | The SC at the ROB head: evaluate the reservation, resolution-write PSQ, fire the SC completion (§3.4 #2). |
| `tlbi_inv` | TLBI router (W16) | `(tid)` | 1 call | Mark in-flight STA passes stale (§3.8). |
| (redirect kill filter) | global redirect (W13 context) | flushed `rob_idx` set | — | Not a call: reads the committed redirect register (§3.9). |

### 1.2 CallerIfcCL outputs

| Port | Consumer (row) | Payload | Fired |
|---|---|---|---|
| `translate_req` | DTLBProbeCL (shared) | `(tag=ADR 0022 `is_sq=1`, vaddr, tid)` | STA s0; stale re-issue (§3.8) |
| PSQ `write_addr` | PSQ (W4) | PSQ §1 payload (incl. `memory_type`, `has_exception`, `cross`/`paddr2`, `barrier`) | STA s1 |
| RAW `store_addr_writeback` | RAW (W4) | RAW §1 payload (per-port stores: key/mask/`rob_idx`/`tlb_miss`/`whole_line`; a cross store occupies **two** payload slots — §3.6) | STA s1 |
| StoreSet `updateLFST` | StoreSetCL (W4) | `(sq_idx, ssid, storeSetHit)` | STA s1 (StoreSetCL §3) |
| ready events | StoreSetCL / parent (W14 context) | `(sq_idx)` addr-ready / data-ready | at the `write_addr`/`write_data` edges (**V2-F2**) |
| PSQ `write_data` | PSQ (W2/W4) | PSQ §1 payload (`≤64 bit`/flow; `sc_outcome`; `cbo_zero`) | STD accept; SC resolution write (§3.4 #2) |
| STA response | issue router | `accept / nack(tlb_miss) / fault(FaultInfo)` | STA s1 |
| SC completion | WriteBack/IQ/scoreboard via the parent bridges (v1 C8 surface) | `lsq_execute_resp` (rd = 0 success / 1 fail) + `fu_real_complete` + `sb_setReg` | `sc_eval` resolution (§3.4 #2) |
| AMO data bypass | AtomicsUnit (plan-set R9) | `(sq_idx, rs2_data, amo_op)` | STD accept of an `is_atomic` slot (§3.3 #3) |
| `has_stale` | parent (W16) | bool per `tid` | combinational (§3.8) |

### 1.3 Combinational reads

Own reservation registers (§3.4); the committed redirect register (kill filter); nothing else — all store-side structures are reached through the §1.2 calls.

**Latency rationale:** STA is two stages (s0 request / s1 result-and-effects) because the translate result is registered (v2 staging, LoadUnit §7 records the v1 same-cycle retirement) and the s1 effect triple must fire from a stable PA; STD is single-stage because data capture is a plain slot write; the SC resolution is edge-delivered so the PSQ drain gate sees `sc_state`+`sc_released` together the next cycle (PSQ §4).

## 2. Internal State

Per-thread: `state_su[tid] = { sta[], std[], vstd[], rsv, sc_rec, xhold }`.

| Field | Reset | Written by | Meaning |
|---|---|---|---|
| `sta[i].s0_l` / `s1_l` | invalid | stage edges | uop + `vaddr`/`byte_mask`/flags; + translate outcome `{kind, paddr, memory_type, fault_info, tlb_hint_id}` + `stale` (§3.8) |
| `std[p]` | free | `execute_store_data` accept → PSQ write | per-port pending STD slot (v1 `pending_exec_store_data` shape) |
| `vstd[u]` | free | vector `execute_store_data` | VStd per-uop delivery state: `{uop_id, vs_value, flow_map (flow → sq_phys_idx), delivered bitmap}` (§3.5) |
| `rsv.valid / addr / rob_idx` | invalid | `set_reservation` sets; SC resolution / squash clears | the LL reservation (ADR 0002) |
| `sc_rec[sq_phys_idx]` | invalid | STA s1 (is_sc) records `(paddr, pc, rob_idx, cluster/iq ids)`; resolution clears | the SC record for `sc_eval` + completion |
| `xhold` | invalid | STA s1 of a misaligned head | frag0 translate result awaiting the tail (§3.6) |

**Mutation discipline:** stage latches by their stage only; `rsv` has exactly three mutators (`set_reservation` / resolution / squash-clear); `sc_rec` write-once-per-SC; `vstd[u].delivered` is set-only per uop occupancy.

## 3. Functionalities

### 3.1 STA s0 — arbitration, address, alignment, translate issue

1. Arbitrate per §1.0. Compute `vaddr` from the address operands (the LSQ does not compute the EA — the AddressCalcFU does, v1 rule), the byte mask from `size`, and the alignment three-way.
2. Issue `translate_req(tag, vaddr)` (`is_sq=1`, `is_frag1` per fragment, `idx=sq_phys_idx`).
3. Misaligned head: latch tail-pending; inject the tail at this instance's s0 next cycle (priority 1), re-translating independently (page-crossing, §3.6).
4. **Barrier uop short-circuit:** a `barrier`-flagged pass needs no translation and no effects except the placeholder write: skip `translate_req`; at s1 issue `write_addr(barrier=True)` only (the ADR-0041 frontier-hold semantics are PSQ §3.6's). No RAW query, no LFST.

### 3.2 STA s1 — translate result and the effect triple

1. **Hit:** classify per Block §5 (the encoding arrives with the response, E2). Fire, in this order (det=1):
   a. PSQ `write_addr` — single-phase: `(sq_phys_idx, vaddr, paddr[, paddr2, cross], byte_mask, size, is_cbo, cbo_type, memory_type, has_exception=False, barrier=False)` — the **memoryType record precedes the RAW query** (Block §5.3 slice, normative ordering for tests).
   b. RAW `store_addr_writeback` — the store-side violation query (RAW §3.3; `tlb_miss=False`, `whole_line` for CBO stores per ADR 0018).
   c. StoreSet `updateLFST(sq_idx, ssid, storeSetHit)` (StoreSetCL §3) + the addr-ready event (V2-F2).
   For an SC: record `sc_rec[sq_phys_idx]` (§2) — translation and the RAW query run **speculatively** even while `non_spec` holds execution (Block §6.3, v1 rule kept); the non-spec gate is drain-side only (PSQ §3.5).
2. The STA pass then completes: response `accept` to the issue router (the store uop's ROB-side completion is the FUPool's business — boundary note, §5).
3. **Miss:** response `nack(tlb_miss)` to the issue router — the store re-issues `execute_store_addr` later (the XS slow-replay-to-IQ analog; **there is no store replay queue in v2** — assumed decision, reversible). **No** `write_addr`, **no** RAW call (the TLB-missing store's address is untrustworthy — this is stronger than XS's `DelayN` suppression, same observable: RAW §3.3 #4), **no** LFST. The PSQ slot stays `addrInvalid` and holds the addr-ready frontier — exactly what RAW's registration condition (RAW §3.1 #1) reads.
4. **Fault:** `write_addr(has_exception=True)` with the translated-so-far fields (no RAW call, no LFST — the PA is moot) + response `fault(FaultInfo)` (ADR 0039). The slot drains later as a no-op pop (PSQ §3.5).

### 3.3 STD — single-stage data delivery

1. Scalar accept (`execute_store_data`, `squashed=False`): shape the data onto the slot's byte lanes and call PSQ `write_data(sq_phys_idx, data, byte_mask, sc_outcome=none, cbo_zero)` — `≤ 64 bit` per write (V12); a `cbo.zero` store sets `cbo_zero=True` (forces zeros, forwardable as zeros — PSQ §3.2); a non-zero CBO (clean/flush/inval) delivers a marker write (data don't-care) so the slot reaches `allValid` (the TB responder owns the CMO semantics, I11).
2. **Data-ready edge (V2-F2):** the `write_data` edge is THE store-data-ready event — the PSQ frontier export (`st_data_ready_ptr`/`st_data_ready_vec`) advances from the next edge (PSQ §4), and the event rides to StoreSet (W14 wakeup) in the same pass. No event may be keyed on executed/ROB-release.
3. **AMO (`is_atomic`):** bypass `rs2_data` + `amo_op` to the AtomicsUnit (ADR 0024 D3 pair, plan-set R9); the AMO result data returns through this same port tagged with the SQ half's `sq_phys_idx` (v1 surface kept; the AtomicsUnit itself is out of scope).
4. **SC STD:** the first `write_data` to an `is_sc` slot carries `sc_outcome=none` and does **not** set `dataValid` (PSQ §3.2 two-write discipline — the slot forwards as `data_invalid` and holds the data-ready frontier until resolution).
5. Once-per-slot: a second data write to a `dataValid` slot is a hard error (PSQ §3.2 assert; §3.5 guarantees once-per-flow for vectors).

### 3.4 SC — reservations and the release resolution

1. **`set_reservation` (from LoadUnit):** set `rsv.{valid, addr, rob_idx}`. (The LR itself executed as a normal load — LoadUnit §3.9.)
2. **`sc_eval` (parent §3.3, SC at the ROB head):** the verdict is `rsv.valid` (v1 rule — the address compare is §5). Then:
   a. **Resolution write:** PSQ `write_data(sq_phys_idx, sc_outcome=success|failed)` (data fields absent — PSQ §3.2): sets `sc_state` + `dataValid`; the PSQ drain gate sees `sc_released ∧ sc_state≠pending` from the next edge (PSQ §3.5: success → PA request, failed → no-op pop).
   b. **SC completion:** `lsq_execute_resp` (rd = 0 success / 1 fail) + `fu_real_complete` + `sb_setReg` through the parent bridges (v1 C8 surface, LSQ_Block §1 note) — the v1 1-cycle `WritebackEvent` failure fast-path's v2 home.
   c. **Clear the reservation** (success or fail — v1 rule).
   The `sc_rec` entry (written at STA s1) supplies `paddr`/completion ids.
3. **Squash:** clear `rsv` when `rsv.rob_idx` is younger than the flush point (v1 §3.9 rule — cyclic half-range compare); in-flight SC passes die by the §3.9 kill filter; an already-resolved SC slot is post-release and cannot be in a cancel window (I4 class).

### 3.5 VStd — the folded VStdExeUnit (V12, Q3)

1. **Trigger:** a vector `execute_store_data` call latches `vstd[u] = {uop_id, vs_value, flow_map}` — the flow map echoes the VSQ allocation (`phys_start` + flow index, VSQ §1/VectorLSQ §3).
2. **Delivery loop:** one flow per cycle (`FlowIssueRate = 1`) through the STD path with **VStd priority** over scalar STD (XS `vstdIn` arbitration): slice `vs_value` into the flow's `≤ 64 bit` lanes (V12; `ElemDataW` assert, PSQ §3.2) and `write_data` the flow's slot. Masked-off flows deliver nothing (their slots are born `vec_inactive` — PSQ §2).
3. **Once-per-flow (hard rule):** `delivered[flow]` is set-only; a re-triggered uop (re-issue) finds delivered flows already set and skips them — **a replay never re-delivers stale data** (the spec-set pin). A second data write to a `dataValid` slot remains a hard error (PSQ §3.2).
4. **Flow-readiness broadcast (`stDataReadyVec` equivalent):** each delivered flow's slot becomes `dataValid` at the write edge; the per-slot readiness vector consumers (LRQ C_FF polls) read PSQ's `st_data_ready_vec` export (PSQ §1.2) — this block produces no separate vector.

### 3.6 Misaligned store (ADR 0005, in-entry two-fragment)

1. Head and tail translate as two STA passes (§3.1 #3); the head's hit result waits in `xhold`.
2. Both hit → **one** `write_addr(paddr=frag0, paddr2=frag1, cross=True, …)` (single-phase, PSQ §3.1) carrying **both** fragments' E2 classifications (`memory_type` = head pass, `memory_type2` = tail pass — F-62); the RAW call carries **two** payload slots (frag0 key+mask, frag1 key+mask — same `rob_idx`), counted against the `storeAddrPorts` width (replaces XS's `UnalignQueue`, §5). If the two instances' combined RAW payload slots exceed the per-cycle budget, the second instance's RAW call defers one cycle, its addr-ready event firing at the deferred call's edge (F-60).
3. Either fragment faults → one `write_addr(has_exception=True)` (the faulting fragment's FaultInfo answers the STA response); no RAW call.
4. Drain of a `cross` slot (frag0 resp → frag1 issue, `is_frag1` routing) is PSQ §3.5/ADR 0022 machinery — not this block's.
5. **Head outcome vs tail disposition (F-59):** a head **Nack** (TLB miss → §3.2 #3) or head **fault** drops the injected tail and its pending state (zero side-effects — no write, no RAW, no LFST); the STA re-issue restarts the pair from s0. The tail injects during the head's s1 — **before** the Nack/fault verdict — so the drop is the only sound disposition.

### 3.7 Ordering rules (normative)

- STA may run before STD and vice versa (order-independent, ADR 0027); the PSQ slot reaches `allValid` in either order (PSQ §3.1/§3.2).
- A store is drainable only when `allValid` **and** the §3.5-of-PSQ gate (`committed`, or `sc_released ∧ sc_state≠pending` for SC) holds — both PSQ-owned.
- Double-STA (two `write_addr` to one slot) / double-STD (§3.3 #5) are hard errors (PSQ asserts).
- STA instances never reorder `write_addr` effects into the same cycle's RAW query of another instance beyond the payload merge (RAW §3.3 #5 oldest-wins covers it).

### 3.8 TLBI (W16; mirror of LoadUnit §3.10)

On `tlbi_inv(tid)`: every in-flight STA pass that already consumed a translate result is marked `stale`; a stale pass re-issues `translate_req` and suppresses all effects until the fresh result (a stale PA must not reach PSQ/RAW — RAW §3.3 #4 class). s0 passes translate normally post-invalidation. `has_stale(tid)` exported combinationally.

### 3.9 Kill / redirect discipline

An STA/STD/VStd pass whose `rob_idx` (uop id for VStd) is flushed by the committed redirect drops silently — no `write_addr`/`write_data`/RAW/LFST/bypass effects (the slots' cancel arrives via VSQ `cancel_after` → PSQ `redirect_clean`, I4). `squashed=True` STD calls are dropped (v1 surface rule). Reservation squash-clear is §3.4 #3.

## 4. Timing

| Operation | Latency |
|---|---|
| STA s0 accept → s1 | 1 cycle |
| `translate_req` (s0) → `translate_result` (s1) | 1 cycle (registered, LoadUnit §7 parity) |
| STA s1 `write_addr` → `addrValid` / addr-ready frontier | edge of the call / next cycle (registered frontier, PSQ §4 — the RAW matched-delay depends on this) |
| STA s1 `store_addr_writeback` → `nuke_out` | +3 cycles (RAW §4 P0→P3) |
| STD accept → `dataValid` / data-ready frontier | edge of the call / next cycle (PSQ §4) |
| VStd: uop trigger → first flow | next cycle; one flow per cycle (`FlowIssueRate=1`) |
| `sc_eval` (N) → resolution visible → drain-eligible | edge N / N+1 (PSQ §3.5 gate reads both `sc_released` and `sc_state`) |
| Nack (STA s1 TLB miss) → re-issue | issue-router scheduling (out of scope) |

**Intra-pass order (det=1):** (1) kill filter; (2) `tlbi_inv` stale marking; (3) STA s1 effects in the §3.2 #1 order (write_addr → RAW → LFST/events); (4) STD/VStd accepts (VStd-priority, then scalar ports in index order); (5) `sc_eval`/`set_reservation`/squash-clear on `rsv` (set-vs-clear same cycle: clear wins — the flush is authoritative); (6) stage edges commit at `@update_ff`.

## 5. Simplifications and Explicitly Out of Scope

- **No `UnalignQueue`:** the cross store is the PSQ in-entry `paddr2` model; the RAW echo uses two payload slots of the same call (§3.6).
- **No `youngCrossHead` kill** (XS's page-cross ordering guard): the CL's deterministic per-instance staging + the in-entry model make the XS hazard (a young cross head translating before an older one) unreachable; recorded for parity review.
- **No `waitStoreS2`** (E2 classifies at translation — Block §3.3).
- **SC verdict = `reservation_valid` only** (v1 rule; no address compare, no same-address store invalidation — single-hart TB; the multi-hart/PL2 future is RAR §5's note, mirrored here).
- **Store TLB-miss = Nack-and-reissue** (no store replay queue; assumed decision, reversible — the LSQ-owns-re-execution principle (ADR 0020) covers re-execution correctness either way).
- **No `mmioStout`-style commit-time store writeback** (XS §6.2 s3 note): MMIO/CBO store ROB-side completion rides the normal STA response; the TB responder owns device/CMO semantics (I11).
- **No `staNukeQueryReq` broadcast** (RAW §5 — the registration window covers it).
- Out of scope: the FUPool-side store-uop completion (boundary: this block's STA response is accept/nack/fault only); AtomicsUnit internals; StoreSet prediction/training internals (StoreSetCL); PSQ drain/forwarding internals; VSQ ledger; vector flow ADDRESS production (VectorLSQ).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_StoreUnit/`

| File | Obligation |
|---|---|
| `test_sta_hit_effects.py` | Hit pass fires write_addr → RAW → LFST in order; `memory_type` present on `write_addr` BEFORE the RAW call (the Block §5.3 ordering assert); `sc_rec` recorded for SC; barrier short-circuit (no translate, no RAW, `barrier=True`). |
| `test_sta_miss_fault.py` | TLB miss → Nack, zero side-effects (no write_addr/RAW/LFST), frontier holds (RAW §3.1 #1 observable); fault → `has_exception` write, no RAW, `FaultInfo` response (ADR 0039). |
| `test_sta_std_order.py` | STA-before-STD and STD-before-STA both reach `allValid` (with PSQ); double-STA/double-STD → hard raise. |
| `test_std_delivery.py` | Byte-lane shaping per size; `cbo_zero` forces zeros; non-zero CBO marker write; `squashed=True` dropped; once-per-slot assert. |
| `test_raw_drive.py` | RAW payload keys/masks golden; cross store = two frag slots same `rob_idx`; miss/fault → no call; `whole_line` for CBO (ADR 0018); dual cross-store same-cycle ⇒ second call deferred one cycle within the slot budget (F-60). |
| `test_sc.py` | `set_reservation` sets; `sc_eval` success → resolution write + rd=0 completion + reservation cleared; fail → rd=1 + cleared; unresolved SC never drains (with PSQ); squash clears younger reservations; reservation-valid-only verdict (§5 pin). |
| `test_vstd.py` | Multi-flow delivery: right byte lanes per flow, one `write_data` per flow, `FlowIssueRate` pacing, masked-off flows skipped (`vec_inactive` slots untouched), re-triggered uop does NOT re-deliver (stale-data pin), VStd-priority arbitration. |
| `test_amo.py` | STD bypass carries `rs2_data`+`amo_op`; result data returns via the same port and writes the SQ-half slot. |
| `test_misaligned.py` | Two independent translates (page-cross pair); combined single `write_addr` with `paddr2/cross` carrying both `memory_type`/`memory_type2` (F-62); frag-fault merges; tail priority (deadlock-free); head Nack/fault ⇒ tail dropped with zero side-effects (F-59); dual cross-store same-cycle RAW deferral (F-60). |
| `test_tlbi.py` | Stale marking, effect suppression while stale, eager re-translate, `has_stale` truth. |
| `test_v2f2_endpoint.py` | Data-ready event timing = the `write_data` edge (never at release/executed); a load woken via the frontier on the next edge can already forward (with PSQ + LRQ). |

## 7. v1 Delta (what this retires)

- **Replaces `SQStoreCL_SubBlock_Spec.md` §3.2's execute path** — the STA/STD decomposition (ADR 0027) was implemented but undocumented there; this spec is its normative home. v1's per-entry store FSM (`idle → translated → executed`) is gone; execution is two STA stage latches + a single-stage STD per port.
- **Reservation registers re-homed** from the LSQ parent state (`reservation_valid/addr[tid]`, LSQ_Block §3.9) to this block, gaining `rob_idx` for the squash-age rule (v1 cleared younger reservations — the age key is now explicit).
- **SC flow re-plumbed, semantics kept:** v1's write-engine-walk reservation check (SQStoreCL §3.5) becomes `sc_eval` at the release echo + the PSQ resolution write (PSQ §3.2); v1's failure `WritebackEvent` becomes the §3.4 #2 completion bundle; `sc_released` sole-setter rule unchanged (PSQ §3.5).
- **V2-F2 endpoint fix:** v1's un-stall endpoint (`fsm='executed'` broadcast, ROB-head release for non-spec SC) is replaced by the write-edge events (§1.2/§3.3 #2) — the G1-window root cause (a).
- **VStd is new** (v1 has no vector memory); the XS `VStdExeUnit` is folded here (Q3), not a separate spec.
- **AMO bypass kept** (v1/plan-set R9); **v1 port surfaces kept** (`execute_store_addr`/`execute_store_data` signatures, Block §7's 1:1 mapping).

## 8. Open Items

None.
