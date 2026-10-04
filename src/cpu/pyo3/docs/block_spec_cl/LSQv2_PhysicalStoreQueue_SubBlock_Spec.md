# LSQv2_PhysicalStoreQueue (PSQ) — store body + forwarding + drain — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (sizes), §3.4 (E3), §5 (memoryType slices)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W3/W4/W10/W11/W13/W17
> **Ledger:** [LSQv2_VirtualStoreQueue_SubBlock_Spec.md](LSQv2_VirtualStoreQueue_SubBlock_Spec.md) (physical enq pointer borrowed; `set_can_wb_range`; `redirect_ptr`)
> **Behavioral reference:** XS `StoreQueue.scala` (XS spec §7.8, §8 forwarding)
> **gem5 reference:** none
> **Implementation:** `pymtl3/o3/lsq_v2/physical_store_queue_cl.py`
> **ADRs carried:** ADR 0005 (in-entry two-fragment misaligned), ADR 0018 (store-as-CBO), ADR 0022 (resp routing by idx/is_frag1), ADR 0027 (STA/STD split), ADR 0041 (barrier placeholder), V2-F1 (issued successful SC may forward), D1-R2 (post-commit only), I4 (`squash ∩ canWB = ∅`)

The PSQ is the store's **body and shipping dock**: it receives address (STA) and data (STD) on separate paths, answers store→load **forwarding** queries, and **drains** retired stores in program order straight onto the D-Cache PA interface — **no Sbuffer** (I10/I11), uniform for cacheable/NC/device/CBO. It owns the store-side readiness frontiers (`st_addr_ready_ptr` / `st_data_ready_ptr`) that RAW registration, LRQ wakes and RAR windows all key on. One sentence: **collect address and data, forward the youngest full cover to loads, and ship committed stores out the door in order.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **D1-R2 / I4:** drain eligibility is post-commit only (`ctrl.committed`, driven solely by VSQ `set_can_wb_range`); the cancel window never covers a committed slot (VSQ §3.3 asserts its half, this spec enforces the data half).
- **V2-F1:** an **issued, successful** SC may forward (supersedes the 2026-08-27 no-SC-forward decision); a `sc_failed` slot **never** forwards.
- **V12 / E4(c):** vector store data arrives **per flow, ≤ 64 bit per flow**, via the frozen `execute_store_data` port (Block §3.5(c)); masked-off flows occupy slots but are born transparent (`vec_inactive`).
- **I3 / E3:** `memory_type` is recorded at STA (this spec's Block §5 slice) and rides every drain request; the 5-value encoding and `classify` live in Block §5.
- **V13 / I2:** `PSQSize = 64` parity / 16 scaled; `DcacheWritePorts` caps in-flight drains per thread (Block §2.3); no local constants.
- **I5/I6:** ≤ 1 call per interface per cycle; det=1.
- **Parent W10/W11:** drain issues on `dcache_store_pa_req` (parent-held CallerIfcCL); responses route back by `idx`/`is_frag1` (ADR 0022).
- **Parent §3.3:** `nonSpecInstReady(rob_idx)` routes here — clears the non-spec (barrier) stall and is the **sole setter** of `sc_released` (v1 rule).

## 1. Interfaces

Widths: `PsIdxW = ceil(log2(PSQSize))`; physical pointers monotone extended (slot = `ptr mod PSQSize`). Data width per slot: `ElemDataW`-based store data (≤ 64 bit per flow) plus `ByteMaskW = VLENB` mask (Block §2.1 — the slot mask covers the flow's byte range within its chunk).

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `write_addr` | StoreUnit STA completion (W4) | `(tid, slots: [(sq_phys_idx, vaddr, paddr, paddr2, memory_type2, byte_mask, size, cross, is_cbo, cbo_type, memory_type, has_exception, barrier)] ≤ storeAddrPorts)` | 1 call | Single-phase address write (§3.1): sets the data-entry address fields + `ctrl.addrValid` + `memory_type` (E2 delivers it with the translation — no s2 backfill, §5). `paddr2`/`memory_type2` present only for the in-entry two-fragment case (ADR 0005; `memory_type2` = the tail pass's own E2 classification, F-62). |
| `write_data` | StoreUnit STD / VStd (W2/W4) | `(tid, slots: [(sq_phys_idx, data, byte_mask, sc_outcome, cbo_zero)] ≤ storeDataPorts + VStoreDataPorts)` | 1 call | Data write (§3.2): `≤ 64 bit` per flow (V12); `cbo_zero` forces zeros; `sc_outcome ∈ {none, success, failed}` resolves SC slots. |
| `forward_query` | LoadUnit s2 (W3) | `(tid, reqs: [(slot, paddr, byte_mask, sq_snap)] ≤ LoadPorts)` | 1 call | Store→load forwarding (§3.3). Response registered, read at the load's s3. |
| `set_can_wb_range` | VSQ (VSQ §1.2) | `(tid, phys_lo, phys_hi)` | ≤ 1/cycle | Commit scan input (§3.4). |
| `non_spec_release` | Commit router (parent §3.3) | `(tid, rob_idx, is_sc)` | ≤ 1/cycle | Barrier DISABLE (§3.6) + `sc_released` sole setter (§3.5). |
| `redirect_clean` | VSQ recovery (VSQ §3.3) | `(tid, redirect_ptr)` | ≤ 1/cycle (recovery) | Clear the canceled physical range; re-base ready pointers (§3.7). |

### 1.2 Responses and reads

| Surface | Consumer | Value |
|---|---|---|
| `forward_resp[slot]` (registered) | LoadUnit s3 | `{outcome ∈ {hit, miss, data_invalid, incomplete, cbo_blocked}, data, mask, block_ref}` (§3.3). |
| `st_addr_ready_ptr` / `st_data_ready_ptr` | RAW (register/release), LRQ (`C_MA/C_FF/C_RAW`), RAR | Monotone ready frontiers (§3.8). |
| `slot_ctrl(phys_idx)` | LRQ (`C_FF/C_SMF` per-slot wake), status | Read of `(addrValid, dataValid, committed, sc_state, drained)`. |
| `drain_status` | Status aggregation (W17), VSQ `physical_free` | `deq_ptr`, committed-not-drained count (`stores_to_wb`), `head_popped_this_cycle`, `empty`. |

### 1.3 CallerIfcCL Outputs

Via the parent bridge (W10/W11, v1 `sq_store_*_bridge` pattern): `dcache_store_pa_req` (drain issue, §3.5); inbound `StoreDCacheResp` routed by `idx`/`is_frag1` (ADR 0022).

**Latency rationale:** `write_addr`/`write_data` are edge-delivered (1 cycle to visible) because the frontier consumers are poll-based; `forward_query` is registered (+1) because the match scans the full window — the load consumes it at s3 alongside the RAR response (aligned 2-cycle detect); `set_can_wb_range` is edge-delivered so `committed` changes exactly once per retirement.

## 2. Internal State

Per-thread: `state_psq[tid] = { data[i], ctrl[i] for i ∈ [0, PSQSize) } + { deq_ptr, addr_ready_ptr, data_ready_ptr, in_flight }`. The physical **enq** pointer and the retire frontier are **borrowed reads** from VSQ (XS parity: PSQ holds no enq pointer).

**Data entry `data[i]`** (no reset; rewritten per occupancy):

| Field | Written by | Meaning |
|---|---|---|
| `vaddr`, `paddr`, `paddr2` | `write_addr` | Full VA (low 12 bits = page offset), PA, and the second-fragment PA (ADR 0005 in-entry model — `paddr2` valid iff `cross`). |
| `memory_type`, `memory_type2` | `write_addr` | Per-fragment E2 classifications; `memory_type2` valid iff `cross` (a page-crossing store may straddle two attribute sets — F-62). |
| `byte_mask` | `write_addr` | Byte enables of the flow (frag0; frag1's mask is derived from `size`/`vaddr` at use). |
| `size` | `write_addr` | 1/2/4/8 (scalar) or chunk (vector whole flows; ≤ 16 B slot data width `VLENB`… store flows are ≤ `ElemDataW/8` = 8 B, V12). |
| `data` | `write_data` | Store data (`cbo_zero` forced to 0). |
| `memory_type` | `write_addr` | **The Block §5 slice**: 3-bit 5-value encoding, recorded at STA from the E2 `translate_result.memory_type`. |
| `cbo_type` | `write_addr` | NONE/INVAL/CLEAN/FLUSH/ZERO (ADR 0018). |

**Control entry `ctrl[i]`** (reset as marked):

| Field | Reset | Set / cleared by | Meaning |
|---|---|---|---|
| `allocated` | `False` | VSQ `enq_alloc` marks via the borrowed enq pointer; drain pop / redirect clean clears | Slot occupied. |
| `addrValid` | `False` | `write_addr` sets; clean/drain clears | Address in. |
| `dataValid` | `False` | `write_data` sets (incl. `sc_failed` — the slot is *resolved*, see §3.2); clean/drain clears | Data resolved. |
| `has_exception` | `False` | `write_addr` sets | Faulting store: never issues a PA request; drains as a no-op pop (§3.5). |
| `cross` | per-occupancy | `write_addr` | Two-fragment misaligned (ADR 0005). |
| `is_cbo` / `cbo_zero` | per-occupancy | `write_addr` / `write_data` | CBO kind; zero-data marker (forwardable as zeros). |
| `is_sc` / `sc_state` | `False` / `pending` | `write_addr` / `write_data` (`sc_outcome`) | SC slot and its resolution. |
| `sc_released` | `False` | `non_spec_release` (**sole setter**, v1 rule) | ROB-head release of the SC — a drain gate, never set by commit. |
| `barrier` / `barrier_processed` | `False` | `write_addr` / `non_spec_release` | ADR 0041 placeholder: born holding the addr-ready frontier (ACTIVE); processed → transparent (DISABLE). |
| `vec_inactive` | `False` | `write_addr` (from VectorLSQ dispatch info) | Masked-off flow slot: born transparent (ready-frontier and drain), excluded from forwarding. |
| `committed` | `False` | commit scan (§3.4) sets; drain pop clears | **The canWB bit** — sole setter is the VSQ-driven scan (D1-R2). |
| `in_flight` / `frag1_pending` | `False` | drain engine | PA request issued, awaiting resp / second fragment. |

## 3. Functionalities

### 3.1 STA write (`write_addr`, single-phase)

Sets the address half of the slot(s) named by `sq_phys_idx` (the VSQ-allocated physical slot). The `memory_type` field is written **in the same call** — E2's classifier ran inside the DTLB responder at translation (Block §3.3/§5), so there is no XS-style `waitStoreS2` window (§5). Sets `ctrl.addrValid`; a `barrier` payload marks the ADR-0041 placeholder (no address content; §3.6). Asserts: the slot is `allocated` and not yet `addrValid` (double-STA = protocol bug); a slot named in this cycle's `redirect_clean` drops the write silently (StoreUnit kills its own squashed stores — backstop).

### 3.2 STD write (`write_data`)

Writes `data` (+ derived mask); `cbo_zero` forces `data=0` and is forwardable as zeros. **SC two-write discipline (the producer side is StoreUnit §2):** an `is_sc` slot's first (STD) write carries `sc_outcome=none` and captures the data **without** setting `dataValid` (`sc_state` stays `pending` — the slot holds the data-ready frontier and forwards as `data_invalid`, §3.3); exactly one later **resolution write** (`sc_outcome ∈ {success, failed}`, data fields absent — the reservation verdict at the ROB-head release echo, StoreUnit §2) sets `sc_state` **and** `dataValid`: `success` → V2-F1 forwardable; `failed` → the slot is *resolved* (frontiers must not stall on it) but **excluded from forwarding and issues no PA request**. Asserts: `allocated`; a data write targets a not-yet-`dataValid` slot and (for vector flows) carries ≤ `ElemDataW` bits (V12); a resolution write targets `is_sc ∧ sc_state=pending ∧ ¬dataValid`; any other second `write_data` to a slot is a hard error (StoreUnit §3 guarantees once-per-flow — a replayed flow never re-delivers).

### 3.3 Forwarding (`forward_query`; v2 single-stage PA-based)

For query Q (load byte range `R`, age bound `sq_snap`), candidates: `allocated ∧ addrValid ∧ ¬vec_inactive ∧ sc_state≠failed ∧ ¬is_cbo(clean/flush/inval) ∧ in_window ∧ overlap`, where `in_window = slot ∈ [deq_ptr, min(Q.sq_snap, phys_enq_ptr))` (cyclic half-range; slots older than the load, not yet drained) and `overlap` = (Q.mask ∧ slot.mask) ≠ 0 over **frag0 or frag1** byte ranges (PA-based exact — no VA aliasing, no `matchInvalid`, v1 parity, §5). Rules (evaluated in one pass):

1. **No candidate → `miss`** (the D-Cache path proceeds).
2. **Youngest match** (XS `findYoungest`; multiple matches with the youngest fully covering is fine — older shadowed matches are irrelevant):
   - **covers R fully** ∧ (`dataValid` ∨ `cbo_zero`) → **`hit`**: assemble `data`/`mask` by byte rotation against Q's offset (v1 forwarding algebra); `cbo_zero` yields zeros.
   - youngest has **¬dataValid** (and not `cbo_zero`) → **`data_invalid`** → LoadUnit raises LRQ `C_FF` with `block_ref` = that slot's position (wake on its data).
   - youngest **covers R only partially** (includes the multi-match ambiguity case — no multi-store merge in v2, XS v3 rule) → **`incomplete`** → LRQ `C_SMF` with `block_ref` = that slot (wake on its **drain** — after it drains, the TB memory has the bytes).
   - youngest is a non-zero CBO (clean/flush/inval) → **`cbo_blocked`** → LRQ `C_SMF` on that slot (line management must drain before the read).
3. Response registered; LoadUnit consumes at s3 (aligned with the RAR 2-cycle detect).

`sc_state=pending` slots count as ¬dataValid (`data_invalid`, wake when STD resolves them). `has_exception` slots are **not** forwarding candidates (their address/content is moot).

### 3.4 Commit scan (`set_can_wb_range`)

For slots in `[phys_lo, phys_hi)` (the VSQ-retired range): set `ctrl.committed` when `addrValid ∧ dataValid` (the `allValid` condition) — **regardless of `has_exception`** (an excepting store still retires and must drain — as a no-op pop, §3.5). Slots in the range not yet `allValid` are **not** marked now; they are re-examined every cycle against the current retire frontier (a retired-but-incomplete store cannot happen — ROB retires completed stores only — so this is an assert, not a mechanism). An **unallocated** slot in the range (an already-drained SC — the v1 "commit never sees `is_sc`" chkassert) is skipped silently; an allocated `is_sc` slot still `pending` in the range is a hard error (the resolution precedes retirement by construction, StoreUnit §2). `committed` is squash-immune by I4: `redirect_clean` never clears it (§3.7).

### 3.5 Drain engine (uniform, in-order, no FSMs)

Head slot `deq_ptr` is drain-eligible when: `allocated ∧ allValid ∧ ¬has_exception ∧ (is_sc ? (sc_released ∧ sc_state≠pending) : committed)` — **release ≠ commit** (v1 §1.13): an SC drains on its ROB-head release, before its ROB retirement ever reaches `set_can_wb_range`; a `sc_state=success` SC issues the PA request below, a `sc_state=failed` SC takes the no-op pop. Each cycle, in order from the head while `in_flight < DcacheWritePorts` (per thread):

- **normal / NC / device / CBO / successful-SC:** issue `dcache_store_pa_req(paddr, size, data, cbo_type, memory_type, idx, is_frag1=0)` — one uniform path; `memory_type` rides every request (E3; the TB responder owns device/NC semantics, I11). `cross` slots then issue frag1 (`paddr2`, `memory_type2`, `is_frag1=1`) after frag0's resp (ADR 0005/0022) — each fragment rides its **own** classification (F-62).
- **`has_exception` or `sc_failed` or `vec_inactive`:** **no-op pop** — no PA request (the slot must not write; it still pops in order).
- **barrier:** no-op pop once committed (in-order drain guarantees all older stores are already drained — the fence's drain condition is satisfied by construction at the head; the barrier's *frontier* role is §3.6).

On the final resp of a slot (or immediate for no-op pops): pop `deq_ptr`, clear the ctrl entry, export `head_popped_this_cycle` and the updated `stores_to_wb` (committed-not-drained count) for the parent's `bc_iew_has_stores_to_wb` aggregation and the fence.i constraint (parent §3.4: a store committed or acked this cycle is already reflected — `M(commit) < U(bc)`).

### 3.6 Barrier placeholder (ADR 0041, the frontier hold)

A barrier slot is born `addrValid=False`, `barrier=True` → the addr-ready frontier **holds** (younger loads keep RAW-registering as if an older un-translated store existed — v1's ACTIVE-counts-as-un-scanned semantics). `non_spec_release(rob_idx)` (the barrier executing at the ROB head) sets `barrier_processed` → the slot becomes frontier-transparent (v1's DISABLE) and later no-op-pops at the head (§3.5). This preserves v1's ordering guarantee without any fence-specific machinery.

### 3.7 Redirect clean (`redirect_clean`)

For slots in `(redirect_ptr, old_phys_enq)` (the canceled range): clear `allocated/addrValid/dataValid/has_exception/in_flight` — **never `committed`** (I4: the range provably contains no committed slot; a `committed` slot found in the range is a hard raise — the data-side half of the invariant). `addr_ready_ptr`/`data_ready_ptr` re-base to `redirect_ptr` (monotone counters only move forward logically; the re-base is the recovery event). In-flight PA requests of canceled slots: their responses are discarded by `idx` (the slot is gone; the TB responder's write already landed — this is acceptable because the canceled store never became visible-ordered... **no** — a canceled store's PA request must never have been issued: drain eligibility requires `committed`, and committed slots are never canceled (I4). Assert: no in-flight request belongs to the canceled range.)

### 3.8 Ready frontiers and exports

`st_addr_ready_ptr`: maximal contiguous prefix from the last frontier over slots with `addrValid ∨ barrier_processed ∨ vec_inactive`, advanced each cycle (unbounded single-pass walk — the CL simplification of XS's ≤4-step; consumers are combinational). `st_data_ready_ptr`: same over `dataValid ∨ vec_inactive`. Both registered (edge-visible next cycle — the RAW matched-delay of RAW §4 depends on this registration; do not combinationally advance them). Exports: §1.2 table.

## 4. Timing

| Operation | Latency |
|---|---|
| `write_addr` (N) → `addrValid` visible / frontier advance | edge N / N+1 (registered frontier at N+1) |
| `write_data` (N) → `dataValid` visible / frontier advance | edge N / N+1 |
| `forward_query` (N, load s2) → response | N+1 (load s3) |
| `set_can_wb_range` (N) → `committed` visible | edge N |
| drain issue → resp → pop | TB responder latency + 1 (per ADR 0022 routing) |
| `redirect_clean` → frontiers re-based | next cycle (recovery step 4, VSQ §3.3) |

**Intra-pass order (`@update_once`, det=1):** (1) `redirect_clean`; (2) drain engine (resp arrivals, issue, pops — reads committed `committed`/frontier state); (3) `non_spec_release`; (4) `write_addr`/`write_data`; (5) `set_can_wb_range` commit scan (post-write so a same-cycle STA+retire composes — retired stores were complete by construction, so this order only tightens asserts); (6) frontier walks on post-write state, registered at edge; (7) `forward_query` evaluation on committed state → response register; (8) `@update_ff`.

## 5. Simplifications and Explicitly Out of Scope

- **Single-stage PA-based forwarding** replaces XS's 3-stage (s0 age-mask → s1 VA-match → s2 PA-check) pipeline: v2 matches on PA directly (the translation is in hand at the load's s2), so there is **no `matchInvalid` VA-alias case** (v1 has none either) and no `s1Resp`-vs-`s2Resp` split. Observable timing (query at s2, answer at s3) is kept.
- **No `UnalignQueue`**: the second-fragment PA lives in-entry (`paddr2`, ADR 0005's v1 model); forwarding matches both fragments (XS's "UnalignQueue hit → forwardInvalid" case does not exist).
- **No DeqModule FSMs** (XS's CBO / uncache state machines, `rdataPtr`, `EnterSbufferQueue`, `force_write`): drain is the uniform in-order issue of §3.5 — no Sbuffer (I10), no write-combining, no MMIO busy protocol (the TB responder owns device semantics), `mmioBusy`/ROB-writeback sideband retired (the fence.i-visible accounting is the `stores_to_wb` status).
- **No `waitStoreS2`** (XS's s2 PMP/PMA backfill): E2 classifies at translation (Block §3.3); `write_addr` is single-phase.
- **No `preCommitPtr`** anything (D1-R2, VSQ §5); **unbounded frontier walks** (XS's ≤4-step ready-pointer advance is a hardware artifact — same CL simplification as VLQ §5).
- **No `physicalQueueUpper` register** (the forward window clamps arithmetically against `phys_enq_ptr`/`deq_ptr`).
- Out of scope: Sbuffer/PL2 (Block §3.7), the D-Cache/TB responder itself, StoreSet, SC reservation semantics (LoadUnit/StoreUnit LR/SC concern), vector flow production (VectorLSQ/StoreUnit).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_PhysicalStoreQueue/`

| File | Obligation |
|---|---|
| `test_write_paths.py` | STA-before-STD and STD-before-STA both reach `allValid`; memoryType recorded at `write_addr` and present on every drain request (E3 assertion hook); double-STA/double-STD → hard raise. |
| `test_forwarding.py` | hit (youngest full cover, rotation algebra golden vectors), miss, `data_invalid`→`C_FF`+`block_ref`, `incomplete`→`C_SMF`, multi-match youngest-covered, `cbo_zero` forwards zeros, non-zero CBO → `cbo_blocked`, frag1 matches, age-window clamp (re-executing old load sees empty window), `sc_failed` invisible. |
| `test_sc.py` | issued **successful** SC forwards (V2-F1); `sc_failed` never forwards and drains as no-op pop; pending SC → `data_invalid`; `sc_released` gate on drain (unreleased successful SC does not drain). |
| `test_commit_scan.py` | `set_can_wb_range` marks only `allValid` slots; retired-but-incomplete → assert; `committed` survives redirects (I4 data half — committed slot in a cancel range → hard raise). |
| `test_drain.py` | in-order issue; `storesInFlight ≤ DcacheWritePorts`; frag0→frag1 sequencing with `is_frag1` resp routing (ADR 0022); `has_exception`/`sc_failed`/`vec_inactive`/barrier no-op pops; head-of-line blocking by a non-spec store (barrier holds the head until `non_spec_release`); `stores_to_wb`/`head_popped` truth across the handshake (parent §3.4 fence.i constraint). |
| `test_barrier.py` | ADR 0041: born frontier-holding (younger loads keep registering — RAW-side observable), `non_spec_release` → transparent, no-op pop at head after all older drained. |
| `test_redirect_clean.py` | cancel range cleared; frontiers re-based to `redirect_ptr`; no in-flight request in the canceled range (assert); committed slots outside the range untouched; ready-frontier consumers (RAW release) observe the re-base next cycle. |
| `test_frontiers.py` | `st_addr_ready_ptr`/`st_data_ready_ptr` monotone, registered (never combinationally advanced), correct over wrap, holes block the walk. |

## 7. v1 Delta (what this retires)

- **Replaces `SQStoreCL_SubBlock_Spec.md` §3.4 (forwarding), §3.5 (commit/`canWB` walk data-side), §3.6 (write engine/drain):** the v1 SQ entry array becomes the PSQ data+ctrl split; v1's `state_sq_canWB` becomes `ctrl.committed` (VSQ-driven, D1-R2); v1's write engine becomes the uniform drain (no Sbuffer, direct PA, ADR 0022 resp routing retained).
- **Forwards v1's in-entry two-fragment model** (ADR 0005) and **store-as-CBO** (ADR 0018: `cbo_type` on the drain request; CBO FSMs retired into the TB responder).
- **`sc_released` sole-setter rule retained** (parent §3.3 routes `nonSpecInstReady` here); the v1 chkassert "commit never sees `is_sc` on a not-yet-`canWB` entry" becomes the §3.4/§3.5 gating (`committed` requires retirement; drain additionally requires `sc_released`).
- **v1's `has_stores_to_wb`/`storesToWB` accounting** becomes `stores_to_wb` (committed-not-drained), same fence.i role (parent §3.4).
- **New:** readiness frontiers (`st_addr_ready_ptr`/`st_data_ready_ptr` — XS-derived; v1 pushed `state_sq_oldest_unscanned` instead), the forwarding block_ref taxonomy (`C_FF`/`C_SMF`), barrier frontier-hold re-expression of the ADR-0041 watermark.

## 8. Open Items

None.
