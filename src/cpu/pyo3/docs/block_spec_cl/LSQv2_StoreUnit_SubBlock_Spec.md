# LSQv2_StoreUnit — STA/STD pipelines + folded VStd + the AMO package — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §0 (cflow concept), §2 (ports/sizes), §3.3–§3.4 (E2/E3 memoryType), §3.5(c) (STD routing), §5 (memoryType authority), §6.3 (LR/SC walk), §6.4a (the vector store walk)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W2/W4/W16, §3.3 (`nonSpecInstReady` SC branch → `sc_eval`)
> **Consumes:** PSQ (`reserve_credits`-adjacent `write_addr`/`write_data`/entry ids), RAW (`store_addr_writeback`), StoreSet (`updateLFST` + ready events), LoadUnit (`set_reservation`, `amo_old_value`), VSQ (the VSQ-id age key)
> **Behavioral reference:** XS `NewStoreUnit.scala` + `StdExeUnit.scala` + `VStdExeUnit.scala` (XS spec §6.1–§6.3)
> **v1 reference:** `SQStoreCL_SubBlock_Spec.md` §3.2 (the execute path this replaces); `LSQ_Block_Spec.md` §1.2/§3.9
> **Implementation:** `pymtl3/o3/lsq_v2/store_unit_cl.py`
> **ADRs carried:** **ADR 0043 (the authority — §1 cflow computation + operand set, §2 STA-time allocation/credit release, §8 STD routing, §7 vector unaligned raises, §10 the AMO package)**, ADR 0002 (reservation/address fields), ADR 0018 (store-as-CBO, as amended by ADR 0043 §11), ADR 0022 (req tag + epoch), ADR 0024 D3 (AMO pair), ADR 0027 (STA/STD decomposition), V2-F1/V2-F2. **Superseded by ADR 0043:** ADR 0005's two-fragment misaligned store (→ scalar in-line native / cross-line UnalignQueue; vector raises), V12's per-flow ≤ 64-bit VStd delivery (→ uop-granular STD + per-cflow routing), v1's "SC verdict = reservation_valid only" simplification (→ C-6 three terms).

The StoreUnit executes the two halves of every store (ADR 0027): the **STA** pipeline (`storeAddrPorts` + `VStoreAddrPorts` instances) translates and drives the store's whole speculative effect — and for a **vector store uop it computes the cflows** (line-membership coalescing, bank-conflict splits — the architect's core mechanism, ADR 0043 §1), allocates the PSQ entries, releases the credit over-reservation, builds the **element→cflow map**, and fires the RAW queries (one payload slot per cflow); the **STD** pipeline (`storeDataPorts` + the folded **VStd** producer) delivers the data — uop-granular `execute_store_data` latches `vstd[uop]`, and a per-cflow `write_data` loop routes bytes via the map (ADR 0043 §8). It owns the LL/SC reservation registers (ADR 0002) and the **AMO package** (`amo_rec`, the RMW completion, the SC verdict — ADR 0043 §10). One sentence: **STA makes the cflow addresses visible to everything; STD routes the bytes into them; SC/AMO resolve here.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **ADR 0027 (STA/STD split, carried):** stores are ALWAYS decomposed — STA (`execute_store_addr`, sourced from the AddressCalcFU through IQ issue; vector STA via `execute_vec_store`, Block §3.5(a)) and STD (`execute_store_data`, sourced from ReadOperand, **bypassing** the IQ/FUPool). The halves arrive order-independently; the drain self-gates on the PSQ's per-entry state (PSQ §3.4/§3.5).
- **ADR 0043 §1 (the vector operand set, B-6/Q39):** `execute_vec_store` carries `base_vaddr`, `stride` (signed, STRIDED), `idx_operand[≤VLEN bits]` (INDEXED, one register slice), `vma_mask[VLEN bits]` — all read by **ReadOperand (Phase A)**. VectorLSQ/this block never reads a register and never uses a dispatch-time register value for addressing; dispatch carries only what the reservation needs (Q-2).
- **ADR 0043 §2/§2a (allocation + release):** STA allocates `psLsElem` PSQ entries from the free list (one per cflow) and releases `nsLsElem − psLsElem`; drain is VSQ-program-order with K = `DcacheWritePorts` beats in flight per VSQ entry (PSQ-owned).
- **ADR 0043 §4 (RAW shape):** line-granular, **one payload slot per cflow** (conservative; XS §7.3 parity); the **intra-uop guard** (I16) applies at the RAW query/registration sites (same-uop cflow pairs never match).
- **ADR 0043 §7 (alignment):** the s0 alignment three-way **gains a vector term** — a vector element/flow whose address is not naturally aligned to its EEW raises `addr_misaligned` (no split, no UnalignQueue; F-61's misaligned-vector-flow merge is deleted). **Scalar** in-line misalignment (any bank pattern, incl. 16 B-crossing within one line) is ONE bank-mapped entry natively; scalar line-crossing = one entry + the high-side PA in the **UnalignQueue** (§3.6).
- **E2/E3 + the Block §5.3 slice:** `memoryType` arrives **with** `translate_result` (E2 — no XS `waitStoreS2` backfill); this block records it at STA into the PSQ entry **before** the RAW query leaves (single-phase `write_addr`, PSQ §3.1) and it rides every drain request (E3, PSQ-owned).
- **ADR 0043 §10 (AMO-DRAIN, scope AMO+LR+SC):** the atomic's load half is marked `aq_class` at dispatch (from the frozen `is_atomic`), so the existing `C_ST` cause holds its PA read until `drain_frontier ≥ sq_snap` (**VSQ ids**, I17) — the SQ half is a real PSQ entry (one cflow) holding the frontiers as an ordinary store; this block's §3.3/§3.4 carry the RMW/SC package.
- **V2-F2 (normative endpoint rule):** every store readiness event this block emits fires at the `write_addr`/`write_data` **edge** — never at `fsm='executed'`/ROB-release. Consumers: the PSQ frontier facts, StoreSet LFST wakeup (W14), the dependents broadcast.
- **ADR 0002 partitioning:** the LL/SC reservation registers (`reservation_valid/addr/rob_idx` per `tid`) live **here**; LoadUnit's LR calls `set_reservation` at its writeback; squash clears reservations younger than the flush point (the parent's fan-out row, C-11).
- **ADR 0024 D3:** AMO = LQ+SQ pair, kept; the pair transport is the Q-5′ dispatch-latched pending table keyed by `lq_idx` (dispatch allocates the SQ half first — §3.3 #3).
- **I5/I6:** ≤ 1 call per interface per cycle per instance; det=1. `storeAddrPorts=2` / `storeDataPorts=2` (v1 Issue 14), `VStoreAddrPorts=1` / `VStoreDataPorts=1` (V10) — Block §2 values; `VStdEntries` bounds the in-flight uop delivery state (Block §2.2).

## 1. Interfaces

Widths per Block §2 (`VsIdxW` = the VSQ id; `ReqTagW`; `BankAddrW`; `BytePresentW = 64`; `NsLsElemW`). All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and apply in the StoreUnit's `@update_once`. **Entry keys:** the PSQ allocates at STA, so from-dispatch references (`sc_rec`, `amo_rec`, the Q-5′ table's `sq_phys_idx`) are keyed on the **VSQ id** (the Block §3.6 calls them `sq_phys_idx`; the re-key is flagged [g-14]).

### 1.0 Stage contract (normative)

| Stage | Function (one STA instance, one pass) |
|---|---|
| **STA s0** | Source arbitration (table below); vaddr + byte-set computation (scalar) / **cflow computation** (vector, §3.1a); alignment three-way **+ the vector term** (§3.1 #1b); `translate_req` issue (ADR 0022 tag, `is_sq=1`); barrier uops short-circuit (§3.1 #4). |
| **STA s1** | `translate_result` (3-way, E2, **epoch-checked**); classification consumed; hit → the §3.2 effect set (`write_addr`-with-allocation + `store_addr_writeback` + `updateLFST`); miss → **entry-driven** Nack mark (B-7 — no IQ re-issue); fault → `write_addr(has_exception)` + fault completion; stale re-translate (§3.8). |

STD is **single-stage** (XS §6.3 parity): accept → §3.3. The VStd producer is a per-uop delivery loop feeding the STD path (§3.5).

**STA s0 source arbitration (fixed priority, high → low):**

| Priority | Source | Interface |
|---|---|---|
| 1 | Misaligned tail (the UnalignQueue high-side translate) of this instance's in-flight head | internal (scalar cross-line only, §3.6) |
| 2 | Vector store-address uop | `execute_vec_store` (the uop's whole cflow set, §3.1a) |
| 3 | New scalar STA | `execute_store_addr` (W2) |

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Bound | Semantics |
|---|---|---|---|---|
| `execute_store_addr` | Issue router (W2) | `(tid, vsq_id, vaddr_operands, size, rob_idx, pc, flags{is_sc, is_atomic, is_release, is_cbo, cbo_class}, ssid, cluster_id, iq_local_id)` | 1 call / instance | New scalar STA into s0 (row 3). `vsq_id` = the dispatch reservation (VSQ §1 echo; the PSQ entry id is returned at s1, §3.2 #1a). `ssid` = the StoreSet set id for `updateLFST`. |
| `execute_vec_store` | Vector issue router (W2; Block §3.5(a) E4a) | `(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN])` | `VStoreAddrPorts`/cycle | Vector STA into s0 (row 2): the full address-operand set (ReadOperand Phase A). |
| `execute_store_data` | ReadOperand path (v1 surface — **not** IQ/FUPool) | scalar: `(tid, vsq_id, data, squashed=False)`; vector: `(tid, uop_id, vs_value[VLEN])` — **ONE call per uop** (§3.5) | 1 call / port | STD data for one scalar cflow or a vector uop's whole data delivery trigger. |
| `set_reservation` | LoadUnit s3 (LoadUnit §3.9) | `(tid, paddr, size, rob_idx)` | 1 call | LR completed with data → set the LL reservation (§3.4 #1). |
| `amo_old_value` | LoadUnit s3 (C-2, Block §3.6) | `(sq_phys_idx, data, size)` | 1 call | The completing `is_amo_half` cflow's old value — completes `amo_rec` and triggers the slot's ONE `write_data` (§3.3 #3). |
| `sc_eval` | parent §3.3 (`nonSpecInstReady` SC branch) | `(tid, rob_idx)` — **armed intent** | 1 call | The SC at the ROB head: arm the evaluation; poll-and-resolve under `sc_rec.valid ∧ addrValid` (§3.4 #2, C-7). |
| `tlbi_inv` | TLBI router (W16) | `(tid)` | 1 call | Mark in-flight STA passes stale (§3.8 — the pipeline half; the entry half is PSQ §3.9). |
| (redirect kill filter) | global redirect (W13 context) | flushed `rob_idx` set | — | Not a call: reads the committed redirect register (§3.9; the parent's fan-out row also clears `rsv`, C-11). |

### 1.2 CallerIfcCL outputs

| Port | Consumer (row) | Payload | Fired |
|---|---|---|---|
| `translate_req` | DTLBProbeCL (shared) | `(tag=ADR 0022 `is_sq=1`, vaddr, tid, cmd ∈ {st, atom_w})` — the 3-valued command class (C-10; `atom_w` for non-LR atomics so store-only pages fault with the store class) | STA s0; stale/Nack re-issue (§3.8, entry-driven) |
| PSQ `write_addr` | PSQ (W4) | PSQ §1 payload — the cflow slot set: `(vsq_id, nsLsElem, slots: [(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, cbo_class, is_sc)])` → entry ids | STA s1 (§3.2 #1a) |
| RAW `store_addr_writeback` | RAW (W4) | RAW §1 payload — **one payload slot per cflow**, line-granular, intra-uop-guarded (I16; the F-59/F-60 per-fragment slots collapse) | STA s1 (at PSQ promotion for ORB-routed cflows — PSQ §3.6) |
| StoreSet `updateLFST` | StoreSetCL (W4) | `(vsq_id, ssid, storeSetHit)` — **per-uop, never per-cflow** (ADR 0043 §9; CSR-gated for vector stores, Block §2.3) | STA s1 (StoreSetCL §3) |
| ready events | StoreSetCL / parent (W14 context) | `(vsq_id)` addr-ready (uop-granular) | at the `write_addr` edge (**V2-F2**) |
| PSQ `write_data` | PSQ (W2/W4) | per-cflow: `(entry_id, byte_lanes, routed data)` (§3.5); the AMO RMW result; the SC resolution write | STD/VStd accept; `amo_old_value`; `sc_eval` resolution |
| STA response | issue router | `accept / fault(FaultInfo)` — no store-side Nack response (a Nacked cflow keeps its entry mark and re-translates entry-driven, B-7) | STA s1 |
| SC completion | WriteBack/IQ/scoreboard via the parent bridges (v1 C8 surface) | `lsq_execute_resp` (rd = 0 success / 1 fail) + `fu_real_complete` + `sb_setReg` | `sc_eval` resolution (§3.4 #2) |
| `has_stale` | parent (W16) | bool per `tid` | combinational (§3.8 — pipeline passes only; entry marks aggregate at the PSQ) |

### 1.3 Combinational reads

Own reservation registers (§3.4); the committed redirect register (kill filter); nothing else — all store-side structures are reached through the §1.2 calls.

**Latency rationale:** STA is two stages (s0 request / s1 result-and-effects) because the translate result is registered and the s1 effect set must fire from a stable PA; STD is single-stage because data capture is a plain entry write; the SC resolution is edge-delivered so the PSQ drain gate reads the resolved state the next cycle (PSQ §4).

## 2. Internal State

Per-thread: `state_su[tid] = { sta[], std[], vstd[], rsv, sc_rec, amo_rec, uq }`.

| Field | Reset | Written by | Meaning |
|---|---|---|---|
| `sta[i].s0_l` / `s1_l` | invalid | stage edges | uop + `vaddr`/`byte_set`/flags or the vector operand set; + translate outcome `{kind, paddr, memory_type, fault_info, xlate_epoch}` + `stale` (§3.8) |
| `std[p]` | free | `execute_store_data` accept → PSQ write | per-port pending scalar STD slot (v1 `pending_exec_store_data` shape) |
| `vstd[u]` | free | vector `execute_store_data` | VStd per-uop delivery state: `{uop_id, vs_value[VLEN], delivered-cflow bitmap}` — **the element→cflow map lives on the uop record / is reachable via the VSQ link head** (§3.5) |
| `rsv.valid / addr / rob_idx` | invalid | `set_reservation` sets; SC resolution / squash clears | the LL reservation (ADR 0002) |
| `sc_rec[vsq_id]` | invalid | STA s1 (is_sc) records `{paddr, rob_idx, armed, cluster/iq ids}`; `sc_eval` arms; resolution clears | the SC record — polled, never a single-shot (C-7) |
| `amo_rec[sq_phys_idx]` | invalid | **STD accept** writes `{rs2, amo_op, size, old, fired}` (C-2); `amo_old_value` completes it | the AMO record; `sq_phys_idx` = the VSQ id ([g-14]); reached from LoadUnit via the Q-5′ pending table (§3.3 #3) |
| `uq` | empty | the scalar cross-line path (§3.6) | **the UnalignQueue**: the high-side `{paddr, memory_type?}` record ([g-6]) of a line-crossing scalar store |
| `xhold` | invalid | STA s1 of a scalar cross-line head | the low-side translate result awaiting the high side (§3.6) |

**Mutation discipline:** stage latches by their stage only; `rsv` has exactly three mutators (`set_reservation` / resolution / squash-clear); `sc_rec`/`amo_rec` write-once-per-occupancy (arming/`old` are the two fill steps); `vstd[u].delivered` is set-only per uop occupancy; **no IQ re-issue state exists** (a Nacked cflow's retry state is the PSQ/ORB entry's mark, §3.8).

## 3. Functionalities

### 3.1 STA s0 — arbitration, address, alignment, translate issue

1. Arbitrate per §1.0. Scalar: compute `vaddr` from the address operands (the LSQ does not compute the EA — the AddressCalcFU does, v1 rule), the byte set from `size`, and the alignment three-way. Vector: compute the uop's **active flows** from the operand set (§3.1a), then the alignment three-way **with the vector term**.
2. **Alignment three-way (scalar + vector, ADR 0043 §7):**
   a. **Scalar aligned / in-line misaligned:** ONE cflow — an in-line misalignment (any bank pattern, incl. 16 B-crossing within one 64 B line) is one bank-mapped entry natively (the per-byte map represents it; no UnalignQueue, one beat). One `translate_req` (the low line).
   b. **Scalar line-crossing:** one entry + the high-side PA in the UnalignQueue — **two** `translate_req`s (low and high side, independently; §3.6), drain issues both sides in order.
   c. **Vector misaligned:** a vector element/flow whose address is not naturally aligned to its EEW → **`FaultInfo(addr_misaligned)`** — no split, no UnalignQueue, no second translate (F-61 deleted). **Misaligned AMO/SC raises the same way** (C-9 — no fragment split ever).
3. Issue `translate_req(tag, vaddr, cmd)` (`is_sq=1`, `idx` = the VSQ id; `cmd = st`, or `atom_w` for a non-LR atomic/SC — C-10; `is_frag1` per the UnalignQueue high side).
4. **Barrier uop short-circuit:** a `barrier`-flagged pass needs no translation and no effects at all — the placeholder is **VSQ-only** (ADR 0043 §10): no `write_addr`, no PSQ slot, no credit. No RAW query, no LFST.

### 3.1a Vector-STA cflow computation (the architect's core mechanism, ADR 0043 §1)

From the execute-port operand set (`base_vaddr`/`stride`/`idx_operand`/`vma_mask`), compute the uop's **active flows** (per addressing mode — UNIT_STRIDE/WHOLE/STRIDED/INDEXED/SEGMENT, VectorLSQ §3; masked-off flows are simply not active — they allocate nothing), then **coalesce by line membership** into cflows: all active element bytes of the uop falling into ONE 64 B line form one cflow, up to **one byte per dcache bank per beat**; a bank conflict within a line (two active bytes, same bank, different `bankaddr`) **splits** into a new cflow — cflows-per-(uop,line) = max bank multiplicity; worst case = the flow count. Then at s1 (hit): allocate `psLsElem` entries from the PSQ free list, release `nsLsElem − psLsElem` credits, build the **element→cflow map** (stored on the uop record / reachable via the VSQ link head), and fire the RAW queries — **one payload slot per cflow**, line-granular, intra-uop-guarded (I16). Coalescing is by **line membership, not address contiguity**.

### 3.2 STA s1 — translate result and the effect set

1. **Hit** (epoch-checked — a pre-invalidation result is never consumed, §3.8): classify per Block §5 (the encoding arrives with the response, E2). Fire, in this order (det=1):
   a. PSQ `write_addr` — single-phase **with allocation**: `(vsq_id, nsLsElem, slots[...])` → the allocated entry ids — the **memoryType record precedes the RAW query** (Block §5.3 slice, normative ordering for tests).
   b. RAW `store_addr_writeback` — one payload slot per cflow (`tlb_miss=False`; `whole_line` for clean/flush/inval CBO stores per ADR 0043 §11 — their bitmap IS whole-line).
   c. StoreSet `updateLFST(vsq_id, ssid, storeSetHit)` — **per-uop** (§1.2) + the addr-ready event (V2-F2).
   For an SC: record `sc_rec[vsq_id]`. For an AMO: the SQ half is a real PSQ entry (one cflow) holding the frontiers as an ordinary store (ADR 0043 §10).
2. The STA pass then completes: response `accept` to the issue router (the store uop's ROB-side completion is the FUPool's business — boundary note, §5).
3. **Miss (translate Nack):** **no IQ re-issue** — the Nacked cflow keeps its mark in the PSQ/ORB entry and drives its own re-translation (B-7, ADR 0043 §11; PSQ §3.9). This block still performs the entry allocation at s1 (the entry is the retry producer) — no RAW call, no LFST (the TLB-missing cflow's address is untrustworthy), the entry holds the addr-ready frontier until the fresh result lands.
4. **Fault:** `write_addr(has_exception=True)` with the translated-so-far fields (no RAW call, no LFST — the PA is moot) + response `fault(FaultInfo)` (ADR 0039). The entry drains later as a no-op pop (PSQ §3.5). **NC/MMIO atomics (C-8):** a non-LR atomic/SC classified `¬isCacheable(memory_type)` completes the SQ half with `write_addr(has_exception=True)` + no-op drain and no RMW (the load half faults at LoadUnit; applies to LR/SC alike — I11).

### 3.3 STD — single-stage data delivery (scalar) + the AMO package

1. Scalar accept (`execute_store_data`, `squashed=False`): shape the data onto the entry's byte lanes and call PSQ `write_data(entry_id, data, byte_lanes, sc_outcome=none, cbo_zero)`; a `cbo.zero` store sets `cbo_zero=True` (forces zeros, forwardable as zeros — PSQ §3.2); a non-zero CBO (clean/flush/inval) delivers a marker write (data don't-care) so the entry reaches `allValid` (the TB responder owns the CMO semantics, I11).
2. **Data-ready edge (V2-F2):** the `write_data` edge is THE store-data-ready event — the PSQ frontier facts advance from the next edge (PSQ §4), and the event rides to StoreSet (W14 wakeup) in the same pass. No event may be keyed on executed/ROB-release. (`st_data_ready_vec` is retired — Q21/Q38; consumers wait on the uop-granular `st_addr_ready` frontier.)
3. **AMO (`is_atomic`) — the RMW package (C-2/C-3, ADR 0043 §10):** STD accept writes **`amo_rec[sq_phys_idx] = {rs2, amo_op, size, old=?, fired=False}` and calls NO PSQ `write_data`** — the RMW result is the slot's only data write (C-3 single-write; PSQ §3.2's double-write assert holds by construction). The Q-5′ dispatch-latched pending table (keyed by `lq_idx`; dispatch allocated the SQ half first and stamped its position) carries the pairing to LoadUnit; when the atomic's load half completes (its `aq_class` `C_ST` gate has passed — `drain_frontier ≥ sq_snap` in VSQ ids, at which point the forward window is provably empty), LoadUnit fires `amo_old_value(sq_phys_idx, data, size)`; this block computes `new = f(old, rs2)` and issues the slot's ONE `write_data(new)` — the RMW fires exactly once (no post-gate replay cause can fire).
4. **SC STD:** the first `write_data` to an `is_sc` entry carries `sc_outcome=none` and does **not** set `dataValid` (PSQ §3.2 two-write discipline — the entry forwards as `data_invalid` and holds the data side until resolution).
5. Once-per-entry: a second data write outside the resolution forms is a hard error (PSQ §3.2 assert; §3.5 guarantees once-per-cflow for vectors).

### 3.4 SC — reservations and the release resolution (C-6/C-7, ADR 0043 §10)

1. **`set_reservation` (from LoadUnit):** set `rsv.{valid, addr, rob_idx}`. (The LR itself executed as a normal load — LoadUnit §3.9.)
2. **`sc_eval` (parent §3.3, SC at the ROB head) — armed intent, never a single-shot (C-7):** the release call sets `sc_rec.armed = True`; this block evaluates in its own `@update_once` each cycle, gated by `sc_rec.valid ∧ PSQ-addrValid` (STA s1 has landed), and clears `armed` when it performs the resolution write — a release that arrives before the SC's STA can never be lost. Then:
   a. **Resolution write:** PSQ `write_data(entry_id, sc_outcome=success|failed)` (data fields absent — PSQ §3.2): sets `sc_state` + `dataValid`; success → the PA request at drain; failed → no-op pop (PSQ §3.5).
   b. **SC completion:** `lsq_execute_resp` (rd = 0 success / 1 fail) + `fu_real_complete` + `sb_setReg` through the parent bridges (v1 C8 surface) — the v1 1-cycle `WritebackEvent` failure fast-path's v2 home.
   c. **Clear the reservation** (success or fail — v1 rule).
   The `sc_rec` entry (written at STA s1) supplies `paddr`/completion ids.
3. **SC verdict — three terms (C-6; supersedes the v1-simplification "reservation_valid only"):**
   **`rsv.valid ∧ same_line(rsv.addr, sc_rec.paddr) ∧ is_after(sc_rec.rob_idx, rsv.rob_idx)`** — the line compare at 64 B granularity and the WAR/age guard (the reservation must have been set by an LR **older** than the SC). The "single-hart simplified it" claim is retired as a simplification, not a faithful v1 statement.
4. **Squash:** the parent's fan-out row clears `rsv` when `rsv.rob_idx` is younger than the flush point (C-11); in-flight SC passes die by the §3.9 kill filter; an already-resolved SC entry is post-gate and cannot be in a cancel window (I4 class).

### 3.5 VStd — the folded VStdExeUnit (ADR 0043 §8; supersedes V12's per-flow delivery)

1. **Trigger:** a vector `execute_store_data` call (**once per uop**, ReadOperand path) latches `vstd[u] = {uop_id, vs_value[VLEN]}` — bounded by `VStdEntries` (one per in-flight vector store uop in delivery; delivery back-pressure = the ReadOperand-path call stalls, B-9).
2. **Per-cflow routing loop:** paced by `VStoreDataPorts`, route each element byte into the cflow entry holding its line via the **STA-computed element→cflow map** (on the uop record / reachable via the VSQ link head): `write_data(entry_id, byte_lanes, routed_bytes)`. A cflow entry is `dataValid` when its bitmap's bytes are all written. Masked-off flows route nothing (no entry exists — PSQ §2). **STD-before-STA:** if the data arrives before STA, the early form temp-stores the uop's data in an **ORB data-only entry** (PSQ §3.2/§3.6); when STA computes the cflows the data is read out and routed into the computed entries.
3. **Once-per-cflow (hard rule):** `delivered` is set-only; a re-triggered uop finds delivered cflows already set and skips them — **a replay never re-delivers stale data**. A second data write to a `dataValid` entry remains a hard error (PSQ §3.2).

### 3.6 Scalar misaligned store — in-line native / cross-line UnalignQueue (ADR 0043 §7/§11; supersedes ADR 0005's in-entry `paddr2`)

1. **In-line (any bank pattern within one 64 B line, incl. 16 B-crossing):** ONE bank-mapped entry — the per-byte bank map represents the misalignment natively (no UnalignQueue, no derived address, one beat). One translate, one `write_addr` slot.
2. **Line-crossing:** the low and high sides translate as two STA passes (the high side injected at this instance's s0, priority 1); the low side's hit result waits in `xhold`. Both hit → one `write_addr` slot (the low line) + the **UnalignQueue record** (`uq`: the high-side `{paddr[, memory_type — g-6]}`, keyed by the entry); the RAW call carries the slot's low-line key (one payload slot per cflow; the high side's RAW coverage: [g-12]). Either side faults → one `write_addr(has_exception=True)` (the faulting side's FaultInfo answers the STA response). A low-side **Nack** drops the injected high side and its pending state (zero side-effects; the entry's mark drives the retry, §3.2 #3).
3. **Drain of both sides in order** is PSQ machinery (PSQ §3.5 — the high side issues from the UQ record after the low side's resp, `is_frag1=1`, ADR 0022 routing) — not this block's.
4. **Vector misaligned never reaches here** (raises at s0, §3.1 #2c; F-61 deleted).

### 3.7 Ordering rules (normative)

- STA may run before STD and vice versa (order-independent, ADR 0027); the PSQ entry reaches `allValid` in either order (PSQ §3.1/§3.2) — including STD-before-STA via the ORB data-only temp-store (§3.5 #2).
- A store is drainable only under the PSQ's R1 gate (PSQ §3.4/§3.5) — PSQ-owned.
- Double-STA (two `write_addr` to one uop) / double-STD (§3.3 #5) are hard errors (PSQ asserts).
- STA instances never reorder `write_addr` effects into the same cycle's RAW query of another instance beyond the payload merge (RAW §3.3 #5 oldest-wins covers it).

### 3.8 TLBI + translate Nack (W16; the pipeline half of ADR 0043 §11)

On `tlbi_inv(tid)`: every in-flight STA pass that already consumed a translate result is marked `stale`; a stale pass re-issues `translate_req` and suppresses all effects until the fresh result (a stale PA must not reach PSQ/RAW). s0 passes translate normally post-invalidation. Responses are matched by **ADR 0022 tag + epoch** (a re-issue can never consume the pre-invalidation result). **Entry-driven retry (B-7):** a cflow whose translate Nacked keeps its mark in the PSQ/ORB entry; the ENTRY (not this block, not the IQ) drives the re-translation request — this block's pipeline half covers only passes that are still in flight; the uop record may free at loop-end because the entry is the retry producer. `has_stale(tid)` exported combinationally (pipeline passes; the entry marks aggregate at the PSQ into `tlbi_sync_comp`).

### 3.9 Kill / redirect discipline

An STA/STD/VStd pass whose `rob_idx` (uop id for VStd) is flushed by the committed redirect drops silently — no `write_addr`/`write_data`/RAW/LFST effects (the entries' cancel arrives via VSQ `cancel_after` → PSQ `redirect_clean`, I4). `squashed=True` STD calls are dropped (v1 surface rule). Reservation squash-clear is §3.4 #4 (the parent's fan-out row, C-11).

## 4. Timing

| Operation | Latency |
|---|---|
| STA s0 accept → s1 | 1 cycle |
| `translate_req` (s0) → `translate_result` (s1) | 1 cycle (registered, LoadUnit §7 parity; epoch-checked) |
| STA s1 `write_addr` → `addrValid` / frontier facts | edge of the call / next cycle (PSQ §4) |
| STA s1 `store_addr_writeback` → `nuke_out` | +3 cycles (RAW §4 P0→P3) |
| Vector STA: cflow compute (s0) → allocation + RAW (s1) | 1 cycle (the cflow set is computed at s0 from the operand set) |
| STD accept → `dataValid` | edge of the call / next cycle (PSQ §4) |
| VStd: uop trigger → first cflow routed | next cycle; pacing = `VStoreDataPorts` |
| `sc_eval` arm → resolution visible | ≥ 1 cycle (polled; fires the first cycle `sc_rec.valid ∧ addrValid`) |
| `amo_old_value` → the ONE `write_data` | same pass (Layer 2–4) |
| stale/Nack mark → entry-driven re-translate | ≥ 2 cycles (epoch-checked; no IQ round trip) |

**Intra-pass order (det=1):** (1) kill filter; (2) `tlbi_inv` stale marking; (3) STA s1 effects in the §3.2 #1 order (write_addr → RAW → LFST/events); (4) STD/VStd accepts (VStd-priority, then scalar ports in index order); (5) `sc_eval` polling/resolution, `set_reservation`, `amo_old_value`, squash-clear on `rsv` (set-vs-clear same cycle: clear wins — the flush is authoritative); (6) stage edges commit at `@update_ff`.

## 5. Simplifications and Explicitly Out of Scope

- **The UnalignQueue EXISTS** (scalar cross-line only — ADR 0043 §7/§11; this block owns the `uq` record + the two-pass translate). ~~No `UnalignQueue`~~ (the old §5 bullet) and ADR 0005's in-entry `paddr2`/`cross`/`memory_type2` model are **superseded**. **Vector unaligned raises** (§3.1 #2c; F-61/F-62 superseded).
- **No `youngCrossHead` kill** (XS's page-cross ordering guard): the CL's deterministic per-instance staging + the UQ model make the XS hazard unreachable; recorded for parity review.
- **No `waitStoreS2`** (E2 classifies at translation — Block §3.3).
- **No store replay queue / IQ re-issue for translate Nacks** (B-7, ADR 0043 §11: the entry-driven retry replaces it; the LSQ-owns-re-execution principle (ADR 0020) is honored by the entry's own re-translation).
- **No AtomicsUnit block** (G-3(a), ADR 0043 §10: the RMW is `amo_rec` + `amo_old_value` inside the LSQ — the v1/plan-set R9 bypass port is deleted; the old §3.3 #3 bypass row and its test are superseded).
- **No `mmioStout`-style commit-time store writeback** (XS §6.2 s3 note): MMIO/CBO store ROB-side completion rides the normal STA response; NC/MMIO **atomics fault** (C-8).
- **No `staNukeQueryReq` broadcast** (RAW §5 — the registration window covers it).
- Out of scope: the FUPool-side store-uop completion (boundary: this block's STA response is accept/fault only); StoreSet prediction/training internals (StoreSetCL); PSQ drain/forwarding internals; the VSQ ledger; vector flow ADDRESS production details (VectorLSQ §3); the Q-5′ pending table's dispatch-side writer (parent/Dispatch).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_StoreUnit/`

| File | Obligation |
|---|---|
| `test_sta_hit_effects.py` | Hit pass fires write_addr(+allocation) → RAW(one slot per cflow) → LFST(per-uop) in order; `memory_type` present on `write_addr` BEFORE the RAW call (Block §5.3 ordering assert); `sc_rec` recorded for SC; barrier short-circuit (no translate, no write_addr, no RAW — VSQ-only). |
| `test_sta_miss_fault.py` | TLB miss → the entry keeps its Nack mark and re-translates **entry-driven** (zero IQ re-issue; RAW/LFST suppressed; frontier holds — RAW §3.1 #1 observable); fault → `has_exception` write, no RAW, `FaultInfo` response (ADR 0039); NC/MMIO atomic → `has_exception` + no RMW (C-8). |
| `test_vec_sta_cflow.py` | Cflow computation per addressing mode: line-membership coalescing (NOT contiguity — golden vectors), bank-conflict splits (same bank, different `bankaddr`), worst case = flow count; `psLsElem ≤ nsLsElem` allocation + credit release; the element→cflow map built and used by §3.5; masked-off flows allocate nothing; RAW one-slot-per-cflow + intra-uop guard (I16); vector misaligned raises (no split, no second translate). |
| `test_sta_std_order.py` | STA-before-STD and STD-before-STA both reach `allValid` (the early form via the ORB data-only temp-store); double-STA/double-STD → hard raise. |
| `test_std_delivery.py` | Byte-lane shaping per size; `cbo_zero` forces zeros; non-zero CBO marker write; `squashed=True` dropped; once-per-entry assert. |
| `test_raw_drive.py` | RAW payload keys/masks golden — one slot per cflow (the F-59/F-60 two-slot form is collapsed); miss/fault → no call; `whole_line` for clean/flush/inval CBO; cross-line scalar's low-line slot (high-side coverage: [g-12]). |
| `test_sc.py` | `set_reservation` sets; `sc_eval` **armed-intent** (armed before STA ⇒ resolution only after `addrValid`, release never lost — C-7); the three-term verdict (fails on a different line; fails on a younger LR — C-6); success → resolution write + rd=0 + reservation cleared; fail → rd=1 + cleared; squash clears younger reservations (the parent's fan-out row, C-11). |
| `test_vstd.py` | Uop-granular trigger latches `vstd[uop]` (`VStdEntries` bound); per-cflow routing via the element→cflow map (right bytes to the right entry's bank lanes); `VStoreDataPorts` pacing; masked-off flows route nothing; re-triggered uop does NOT re-deliver (stale-data pin); STD-before-STA temp-store + read-out at STA. |
| `test_amo.py` | STD accept latches `amo_rec` and sends **zero** `write_data` (C-3); `amo_old_value` completes it → exactly ONE `write_data` (the RMW result, fired once); the SQ half holds the frontiers as an ordinary store; `atom_w` translate class (C-10); misaligned AMO raises (no split — C-9); NC/MMIO faults (C-8); a squashed AMO (redirect between load completion and the RMW) writes nothing and leaves no `amo_rec` residue. |
| `test_misaligned_scalar.py` | In-line (incl. 16 B-crossing within a line) = ONE bank-mapped entry, one translate, one beat; line-crossing = entry + UQ record, two independent translates, low→high drain order (with PSQ); high-side Nack/fault disposition; vector misaligned raises at s0 (F-61 path deleted). |
| `test_tlbi.py` | Stale marking, effect suppression while stale, epoch-checked response matching, `has_stale` truth; entry-driven retry for Nacked cflows (no IQ re-issue). |
| `test_v2f2_endpoint.py` | Data-ready event timing = the `write_data` edge (never at release/executed); a load woken via the frontier on the next edge can already forward (with PSQ + LRQ). |

## 7. v1 Delta (what this retires)

- **Replaces `SQStoreCL_SubBlock_Spec.md` §3.2's execute path** — the STA/STD decomposition (ADR 0027) is its normative home; v1's per-entry store FSM is gone; execution is two STA stage latches + a single-stage STD per port, plus the vector cflow computation (§3.1a) and the per-cflow routing loop (§3.5).
- **Reservation registers re-homed** from the LSQ parent state to this block, with `rob_idx` for the squash-age rule; the **three-term SC verdict** (C-6) restores v1's line compare + LR-age guard that the v2 draft's simplification dropped.
- **SC flow re-plumbed:** `sc_eval` is armed-intent (C-7 — v1's Fix-B gate re-homed), polled under `sc_rec.valid ∧ addrValid`; the completion bundle keeps v1's shape; the release-≠-commit drain gate is superseded by R1 (PSQ [g-11]).
- **V2-F2 endpoint fix:** v1's `fsm='executed'` broadcast is replaced by the write-edge events.
- **VStd re-shaped:** uop-granular STD + per-cflow `write_data` routing via the element→cflow map (ADR 0043 §8) supersedes the once-per-flow ≤ 64-bit delivery (V12); the XS `VStdExeUnit` stays folded here.
- **AMO re-shaped:** the AtomicsUnit bypass port is deleted; the RMW is `amo_rec` + `amo_old_value` inside the LSQ (C-2/C-3), the pair transport is the Q-5′ pending table, the ordering is AMO-DRAIN (`aq_class` → `C_ST` at the LoadUnit — this block's SQ half is an ordinary store), the translate class is `atom_w` (C-10), NC/MMIO faults (C-8), misaligned raises (C-9).
- **Misaligned re-shaped:** scalar in-line native / cross-line UnalignQueue (ADR 0043 §11) supersedes ADR 0005's in-entry `paddr2`; vector misaligned raises (F-61/F-62 superseded).
- **v1 port surfaces kept** (`execute_store_addr`/`execute_store_data` signatures, Block §7's 1:1 mapping; `execute_store_data`'s vector form is the ONE-call-per-uop E4c shape, Block §3.5(c)).

## 8. Open Items

- **[g-5]** Cflow beat payload on `StoreToDCacheReq`: one beat carries up to `VLENB` bytes (one per bank), exceeding the frozen 64-bit `data` field at every VLEN — ADR 0043 is silent on the E3 store-request payload width (Block §2.1). Affects §3.5's routed-bytes payload and PSQ §3.5's beat.
- **[g-6]** UnalignQueue high-side `memoryType` (§3.6 #2): F-62's underlying need (per-side types on mixed-attribute cross-page scalar stores) survives the `paddr2` supersession; ADR 0043 does not state whether the UQ record carries the high side's type.
- **[g-12]** Cross-line scalar's **high-side line** RAW/forwarding coverage: ADR 0043 §11 collapses the F-59/F-60 two-slot RAW form into one payload slot per cflow and rules the single forwarding key per entry — the high side's visibility is unstated ([g-12] at the PSQ; this block's §3.6 #2 keys the RAW slot on the low line).
- **[g-14]** `sq_phys_idx` key space: `amo_rec`/`sc_rec` and the Q-5′ pending table need a stable from-dispatch key; under the free list the PSQ entry id exists only post-STA. §1 keys them on the **VSQ id** (Q27's VSQ-id space); ADR 0043 keeps the `sq_phys_idx` name (Block §3.6) — confirm the re-key.
- **[g-15]** Vector-STA **cflow-compute placement**: ADR 0043 §1 rules the mechanism (Vector-STA computes cflows from the execute-port operand set) and Block §4 assigns "Vector-STA/LDU cflow computation" to VectorLSQ — this spec's §3.1a places the compute in the STA s0 pass (row 2 of the arbitration) with the allocation/RAW at s1, reading as the StoreUnit-side execution of the same mechanism. The VectorLSQ-vs-StoreUnit boundary for the compute (who owns the element→cflow map builder) is not separately ruled — flagged rather than invented.
