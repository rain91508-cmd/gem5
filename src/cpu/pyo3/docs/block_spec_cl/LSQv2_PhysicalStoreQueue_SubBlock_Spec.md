# LSQv2_PhysicalStoreQueue (PSQ) — store body + forwarding + drain — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §0 (concepts/invariants), §2 (sizes/credits), §3.4 (E3), §5 (memoryType slices), §6.4a (the vector store walk)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W1/W3/W4/W10/W11/W13/W16/W17
> **Ledger:** [LSQv2_VirtualStoreQueue_SubBlock_Spec.md](LSQv2_VirtualStoreQueue_SubBlock_Spec.md) (the VSQ-id age space; `set_can_wb`; `redirect_clean`)
> **Behavioral reference:** XS `StoreQueue.scala` (XS spec §7.8, §8 forwarding)
> **gem5 reference:** none
> **Implementation:** `pymtl3/o3/lsq_v2/physical_store_queue_cl.py`
> **ADRs carried:** **ADR 0043 (the authority for every cflow/ORB/credit mechanism — §1 geometry, §2 free list, §2a drain, §3 age, §4 forwarding, §5 ORB, §7 single address, §8 STD routing, §10 AMO/barrier, §11 stale/Nack/CBO/misaligned)**, ADR 0018 (store-as-CBO, as amended by ADR 0043 §11), ADR 0022 (resp routing by idx/is_frag1), ADR 0027 (STA/STD split), V2-F1 (issued successful SC may forward), I4 (`squash ∩ canWB = ∅`, R1 form). **Superseded by ADR 0043:** ADR 0005's in-entry `paddr2` two-fragment model (→ single address + scalar-only UnalignQueue, §11), ADR 0041's PSQ-slot barrier placeholder (→ VSQ-only, §10), v1 `sc_released`/release-≠-commit drain gate (→ R1's executed-gate, C-4; residual flagged [g-11]).

The PSQ is the store's **body and shipping dock** at **cflow granularity** (ADR 0043 §1/§2): every entry is a **cflow** — all active element bytes of one store uop that fall into one 64 B line, up to one byte per dcache bank per beat — allocated from a **free list at STA** (dispatch reserves only `nsLsElem` credits; STA releases the `nsLsElem − psLsElem` over-reservation). It answers store→load **forwarding** on one **uniform key** `{line PA, 64-bit byte-present bitmap}` with youngest-match over a **VSQ-id age matrix**, and **drains** retired cflows in **VSQ program order** straight onto the D-Cache PA interface — **no Sbuffer** (I10/I11), uniform for cacheable/NC/device/CBO. Its **smart extension, the ORB** (§3.6, this spec's home per Block §3.6), parks over-reservation and post-STA overflow with full bidirectional swap under the **visibility frontier**. One sentence: **allocate cflows at STA, forward the youngest full cover to loads by VSQ-id age, and ship committed cflows out the door in VSQ order.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **ADR 0043 §1 (bank geometry):** a PSQ entry's data buffer is **VLEN-sized**; buffer byte *n* is hard-aligned to dcache bank *n*; banks = `VLENB` always (16/32/64 at VLEN=128/256/512); per-byte `bankaddr` = `BankAddrW = log2(64/VLENB)` bits (2/1/0) — line offset = `n + VLENB·bankaddr[n]`; **one dcache beat per cflow**; a bank conflict within a line (two active bytes, same bank, different `bankaddr`) **splits** into a new cflow. Coalescing is by **line membership**, not address contiguity. Worst-case cflows per uop = the flow count.
- **ADR 0043 §2 (free list + credits):** dispatch reserves `nsLsElem` credits (free-counter decrement at the admission edge); STA allocates `psLsElem` actual entries (one per cflow) and releases the delta. `PSQCredits` init = `PSQSize + ORBSize`; Block §2.6: `PSQCredits ≥ MaxFlowNum`; **no instruction-level PSQ constraint** (credit metering + the NSQ replace it). Admission = `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)` (Block §2.6/I1) — evaluated by the parent at the same edge. **Masked-off/skipped flows allocate nothing** (no entry, no credit beyond the released over-reservation; the born-`vec_inactive` convention is deleted).
- **ADR 0043 §3 (age):** physical slot order is not program order under the free list, so age is the **VSQ id** (a pre-computed age matrix over VSQ ids); each PSQ entry carries its VSQ id; entries of one VSQ are **linked**, the VSQ entry holds the link head (usable for events such as whole-uop PSQ release).
- **ADR 0043 §4 (forwarding/RAW key):** uniform `{line PA, BytePresentW=64 byte-present bitmap}`; coverage = requested ⊆ entry bitmap, single-entry youngest match, no merge; uncovered (incl. two cflows of the same uop) → `C_SMF`, wake on promote-or-drain; RAW at line granularity — one payload slot per cflow. **Intra-uop guard (I16):** cflow-vs-cflow matching (forward CAM, RAW violation query, RAW registration eligibility) requires line match ∧ bitmap overlap ∧ **different VSQ uop**.
- **ADR 0043 §7 (single address):** ONE address per entry; the in-entry `paddr2`/`cross`/`memory_type2` model is **superseded**. Scalar in-line misalignment (any bank pattern, incl. 16 B-crossing within one line) = ONE bank-mapped entry natively; scalar line-crossing = one entry + the high-side PA in the **UnalignQueue** (StoreUnit-owned, Block §4 row 12), drain issues both sides in order. **Vector unaligned raises** (StoreUnit s0; F-61/F-62 superseded).
- **R1 / I4 (head-early per-uop drain):** no store cflow leaves the LSQ before its VSQ entry is non-speculative at the ROB head (uop granularity); `canWB`'s ONLY setter is the rob-keyed ROB-head retire walk (`set_can_wb`, VSQ §3.2); `squash ∩ canWB = ∅`.
- **V2-F1:** an **issued, successful** SC may forward; a `sc_failed` entry **never** forwards.
- **ADR 0043 §8 (STD routing):** STD is uop-granular (`vstd[uop]`, StoreUnit §3.5); a per-cflow `write_data` loop routes bytes via the STA-computed **element→cflow map**; a cflow entry is `dataValid` when its bitmap's bytes are all written. (Supersedes V12's per-flow ≤ 64-bit delivery.)
- **ADR 0043 §10 (barriers/AMO):** FENCE and aq-load anchors are **VSQ-only placeholders** — no PSQ slot, no credit, never ORB (the old §3.6 barrier text is superseded; see §3.6's supersession note). The AMO/SC SQ half is a **real PSQ entry (one cflow) holding the frontiers as an ordinary store**; STD accept for an `is_atomic` slot writes NO slot (C-3 — the RMW result is the only `write_data`); the retire-never-`committed` hang is closed by R1's executed-gate (C-4).
- **ADR 0043 §11 (marks):** TLBI-stale and translate-Nack are the **same entry state** ("entry has no valid translation"); entry-driven re-translation; both ordering frontiers hold at stale/Nacked entries; translate responses are **epoch-stamped** (ADR 0022 tag + epoch). Addressed CBOs are **real entries** (§3.1); a FENCE and a CBO are never the same VSQ entry (dual-class encoding deleted).
- **I3 / E3:** `memory_type` is recorded at STA (Block §5 slice) and rides every drain request; the 5-value encoding and `classify` live in Block §5.
- **V13 / I2:** `PSQSize = 64` parity / 16 scaled (free-list); `ORBSize` TBD [g-2]; `DcacheWritePorts` = K (§3.5); no local constants.
- **I5/I6:** ≤ 1 call per interface per cycle; det=1.
- **Parent W10/W11:** drain issues on `dcache_store_pa_req` (parent-held CallerIfcCL); responses route back by `idx`/`is_frag1` (ADR 0022).

## 1. Interfaces

Widths per Block §2: `PsIdxW = ceil(log2(PSQSize))`, `OrbIdxW = ceil(log2(ORBSize))`, `BytePresentW = 64`, `BankAddrW`, `NsLsElemW`; data buffers are `VLEN`-sized. Entry identity: a cflow entry is identified by its structure + index (`sq_phys_idx` names the allocated entry — PSQ slot or ORB slot; the cross-structure id encoding is an implementation detail the ADR does not rule).

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `reserve_credits` | Dispatch router (W1) | `(tid, counts: [nsLsElem] ≤ StoreInsertPorts)` | 1 call | Admission-edge credit decrement (§3.0). The parent has already evaluated `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`; a reserve that would drive `PSQCredits` below zero is a hard raise (tripwire, ADR 0043 §11). |
| `write_addr` | StoreUnit STA completion (W4) | `(tid, vsq_id, nsLsElem, slots: [(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, cbo_class, is_sc)] ≤ storeAddrPorts + VStoreAddrPorts)` → allocated entry ids | 1 call | **STA-time allocation + address write** (§3.1): allocates one entry per cflow slot from the free list (`psLsElem = \|slots\|`), links them to the VSQ entry, writes address fields + `memory_type` + `addrValid`, and releases `nsLsElem − psLsElem` credits. Returns the allocated entry ids combinationally (ADR 0024 D1 discipline — the StoreUnit keys `sc_rec`/`amo_rec` on them, StoreUnit §2). A Nacked slot writes the entry's Nack mark instead of the address (§3.9). |
| `write_data` | StoreUnit STD / VStd (W2/W4) | per-cflow: `(tid, entry_id, byte_lanes, data ≤ VLEN bits routed by the element→cflow map)` ≤ `storeDataPorts + VStoreDataPorts`; early form: `(tid, vsq_id, vs_value[VLEN])` | 1 call | Data write (§3.2): per-cflow byte routing (the entry's bitmap byte lands at buffer byte *n* ↔ bank *n*); the early form temp-stores pre-STA data in an **ORB data-only entry** (§3.6). `cbo_zero` forces zeros; `sc_outcome` resolves SC entries; the AMO RMW result is the slot's ONE write (C-3). |
| `forward_query` | LoadUnit s2 (W3) | `(tid, reqs: [(slot, line_paddr, byte_set[BytePresentW], sq_snap: VSQ id, pair_vsq_ref?)] ≤ LoadPorts)` | 1 call | Store→load forwarding (§3.3) on the uniform key; `sq_snap` is a **VSQ id** (I17); `pair_vsq_ref` (present only for AMO/SC LQ halves) enables the intra-uop guard. Response registered, read at the load's s3. |
| `set_can_wb` | VSQ retire walk (VSQ §1.2) | `(tid, vsq_id)` | ≤ 1/cycle | R1 retire mark (§3.4): sets `canWB` on the uop's linked entries. (The `set_can_wb_range(phys_lo, phys_hi)` form is superseded — physical ranges do not exist under the free list.) |
| `redirect_clean` | VSQ recovery (VSQ §3.3) | `(tid, boundary_vsq_id)` | ≤ 1/cycle (recovery) | Uop-granular cancel (§3.7): free the entries + credits of squashed VSQ entries. |
| `mark_stale` | TLBI router (W16) | `(tid)` | 1 call | Mark every in-flight translated entry of the tid stale (§3.9 — full-flush shape, ADR 0013; the marks live on the entries). |

### 1.2 Responses and reads

| Surface | Consumer | Value |
|---|---|---|
| `forward_resp[slot]` (registered) | LoadUnit s3 | `{outcome ∈ {hit, miss, data_invalid, incomplete, cbo_blocked}, data, mask, block_ref}` (§3.3). |
| Frontier facts | Parent status publication table (Block §3.6) | Per-VSQ-entry `{addr-visible, drained (link list empty ∧ ORB-residency empty), cflow-resident}` facts — the inputs from which the parent derives and publishes the three **VSQ-id prefix pointers** (`st_addr_ready`, `drain`, `visibility`; §3.8). |
| `entry_ctrl(entry_id)` | LRQ (`C_FF` per-entry wake polls), status | Read of `(addrValid, dataValid, canWB, sc_state, drained)`. |
| Drain/free status | Status aggregation (W17), VSQ free condition | `stores_to_wb` (retired-not-drained), `storesInFlight` (**counts allocated cflow entries**, never reserved credits), free-credit count (the admission input; the backward-bus publication quantity is [g-7]). |

### 1.3 CallerIfcCL Outputs

Via the parent bridge (W10/W11, v1 `sq_store_*_bridge` pattern): `dcache_store_pa_req` (drain issue, §3.5); the **entry-driven re-translation requests** of §3.9 (epoch-checked matching); inbound `StoreDCacheResp` routed by `idx`/`is_frag1` (ADR 0022).

**Latency rationale:** `write_addr`/`write_data` are edge-delivered (1 cycle to visible) because the frontier consumers are poll-based; `forward_query` is registered (+1) because the match scans the full window — the load consumes it at s3 alongside the RAR response (aligned 2-cycle detect); `set_can_wb` is edge-delivered so `canWB` changes exactly once per retirement.

## 2. Internal State

Per-thread: `state_psq[tid] = { data[i], ctrl[i] for i ∈ [0, PSQSize) } + { orb[j] for j ∈ [0, ORBSize) } + { free_credits, psq_free_list, orb_free_list, per-thread age-ordered link lists (VSQ-id space), youngest_psq_record, reader_guard, drain_cursor (VSQ-id + link position) }`.

**Free-list/credit state** (the ADR 0043 §2 machinery):

| Field | Reset | Written by | Meaning |
|---|---|---|---|
| `free_credits` | `PSQSize + ORBSize` | `reserve_credits` (−`nsLsElem`), STA allocation path (release `nsLsElem − psLsElem`), drain/cancel frees (+1 per freed entry) | The `PSQCredits` counter (Block §2.2). Never negative (`psLsElem ≤ nsLsElem` by construction). |
| `psq_free_list` / `orb_free_list` | full | allocation/frees | Entry id pools. ORB sizing is a dispatch→STA-window constant, independent of `PSQSize` (ADR 0043 §2; value TBD [g-2]). |

**Data entry `data[i]`** (no reset; rewritten per occupancy):

| Field | Written by | Meaning |
|---|---|---|
| `vaddr`, `paddr` | `write_addr` | Full VA (low 12 bits = page offset) and the **single** line PA (the `paddr2` second-fragment field is superseded — the cross-line high side lives in the UnalignQueue, §3.5). |
| `bank_map` / `byte_present` | `write_addr` | Per-byte `{present, bankaddr[BankAddrW]}` map; expands combinationally to the uniform `BytePresentW = 64` line bitmap (the forwarding key, §3.3). |
| `size` | `write_addr` | 1/2/4/8 (scalar) or the cflow's element-width class (vector). |
| `data` | `write_data` | **VLEN-sized** store data buffer; buffer byte *n* ↔ dcache bank *n* (§0 geometry); `cbo_zero` forced to 0. |
| `memory_type` | `write_addr` | **The Block §5 slice**: 3-bit 5-value encoding, recorded at STA from the E2 `translate_result.memory_type` (epoch-consistent, §3.9). |
| `cbo_class` | `write_addr` | NONE/ZERO/INVAL/CLEAN/FLUSH (ADR 0018 as amended by ADR 0043 §11: cbo.zero = a zero-byte cflow; clean/flush/inval = whole-line bitmap, **no data** — §3.1). |

**Control entry `ctrl[i]`** (reset as marked):

| Field | Reset | Set / cleared by | Meaning |
|---|---|---|---|
| `allocated` | `False` | STA allocation sets; drain pop / redirect clean clears | Entry occupied. |
| `vsq_id` / `link_next` | — | allocation | The owning VSQ entry (the age key) and the link-list next (the VSQ entry holds the head). |
| `addrValid` | `False` | `write_addr` sets (a Nacked slot does NOT — §3.9); clean/drain clears | Address in. |
| `no_valid_translation` (`stale`/`nacked`) | `False` | `mark_stale` / a Nacked `write_addr` slot sets; the fresh epoch-stamped result clears (§3.9) | **One state** for TLBI-stale and translate-Nack (ADR 0043 §11: "entry has no valid translation"). |
| `dataValid` | `False` | `write_data` sets (incl. `sc_failed` — the entry is *resolved*); clean/drain clears | Data resolved (a cflow entry is `dataValid` when its bitmap's bytes are all written). |
| `has_exception` | `False` | `write_addr` sets | Faulting store: never issues a PA request; drains as a no-op pop (§3.5). |
| `is_sc` / `sc_state` | `False` / `pending` | `write_addr` / `write_data` (`sc_outcome`) | SC entry and its resolution (§3.2). |
| `canWB` | `False` | `set_can_wb` (**sole setter**, R1's rob-keyed head walk — I4); drain pop clears | Drain eligibility. |
| `in_flight` / `uq_pending` | `False` | drain engine | Beat issued, awaiting resp / the UnalignQueue high side still owed (§3.5). |

Struck fields (superseded at Gate 2): ~~`cross`/`paddr2`/`memory_type2`~~ (ADR 0043 §7 — single address + UnalignQueue), ~~`vec_inactive`~~ (ADR 0043 §2 — masked-off flows allocate nothing; the entry simply does not exist), ~~`barrier`/`barrier_processed`~~ (ADR 0043 §10 — VSQ-only placeholders; the flags live on the VSQ entry ctrl), ~~`sc_released`~~ (the v1 release-≠-commit drain gate is superseded by R1's executed-gate — C-4; the SQ half drains as an ordinary store. Residual flagged [g-11]).

## 3. Functionalities

### 3.0 Credit accounting (ADR 0043 §2)

`reserve_credits` decrements at the admission edge (the parent's dispatch router, W1, after the `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)` conjunction — no within-bundle subtraction window; A-6's direction is not adopted). The STA allocation path releases `nsLsElem − psLsElem` once the cflow count is known; drain and cancel frees return one credit per freed entry. Assert: `free_credits ≥ 0` always; per-uop entry counts and credit conservation are TB-audited (Block I1's check).

### 3.1 STA write (`write_addr` — allocation + single-phase address write)

For each cflow slot in payload order: allocate an entry from the free list (`psLsElem` slots total), link it to `vsq_id`, write `vaddr`/`paddr` (single address)/`bank_map`/`size`/`memory_type`/`cbo_class`, set `addrValid`, and set `is_sc` where flagged. The `memory_type` field is written **in the same call** — E2's classifier ran inside the DTLB responder at translation (Block §3.3/§5), so there is no XS-style `waitStoreS2` window. A **Nacked** slot (translate Nack, StoreUnit §3.2 #3) allocates the entry but writes the `no_valid_translation` mark instead of the address fields (§3.9) — the entry is the retry producer. Release `nsLsElem − psLsElem` credits. **CBO classes (ADR 0043 §11):** cbo.zero = a real cflow of zero bytes (bitmap = the zeroed range; forwards zeros); clean/flush/inval = a real entry with a **whole-line bitmap and no data** — a forward/RAW candidate by the uniform key (a younger load must not read the line after it), holding the frontiers as an ordinary entry; its drain beat issues the **maintenance action** (§3.5). A FENCE and a CBO are never the same VSQ entry. Asserts: `psLsElem ≤ nsLsElem`; the VSQ entry is allocated and not yet STA-marked (double-STA = protocol bug); a slot named in this cycle's `redirect_clean` drops the write silently (StoreUnit kills its own squashed stores — backstop).

### 3.2 STD write (`write_data` — per-cflow byte routing)

The per-cflow form routes the payload's bytes into the named entry's VLEN-sized buffer at the bank-mapped positions (byte *n* ↔ bank *n*); a cflow entry is `dataValid` when its bitmap's bytes are all written (ADR 0043 §8). **Early form (STD-before-STA):** the `(tid, vsq_id, vs_value[VLEN])` payload temp-stores the uop's data in an **ORB data-only entry** (no line yet); when STA computes the cflows the data is read out and routed into the computed entries (§3.6). `cbo_zero` forces `data=0` and is forwardable as zeros. **SC two-write discipline (the producer side is StoreUnit §2):** an `is_sc` entry's first (STD) write carries `sc_outcome=none` and captures the data **without** setting `dataValid` (`sc_state` stays `pending` — the entry holds the data side and forwards as `data_invalid`, §3.3); exactly one later **resolution write** (`sc_outcome ∈ {success, failed}`, data fields absent) sets `sc_state` **and** `dataValid`: `success` → V2-F1 forwardable; `failed` → the entry is *resolved* but **excluded from forwarding and issues no PA request**. **AMO single-write (C-3):** STD accept for an `is_atomic` slot writes NO slot; the RMW result `f(old, rs2)` (completed by `amo_old_value`, StoreUnit §3.3) is the slot's ONE `write_data`. Asserts: `allocated`; the once-per-entry discipline (any second `write_data` outside the SC/AMO resolution forms is a hard error — StoreUnit §3 guarantees once-per-cflow; a replayed cflow does not re-deliver stale data).

### 3.3 Forwarding (`forward_query`; uniform line+bitmap key)

For query Q (load line `L`, requested byte set `B ⊆ 64`, age bound `sq_snap` — a VSQ id), candidates: `allocated ∧ addrValid ∧ ¬no_valid_translation ∧ PSQ-resident (never ORB) ∧ sc_state≠failed ∧ ¬cbo(clean/flush/inval) ∧ in_window ∧ key-match`, where `in_window` = the entry's `vsq_id` is strictly older than `Q.sq_snap` (VSQ-id compare via the age matrix; the entry not yet freed by drain — a drained entry's bytes are already in TB memory) and `key-match` = `L == entry.line ∧ B ∩ entry.byte_present ≠ ∅`. **Intra-uop guard (I16):** an entry whose `vsq_id` equals `Q.pair_vsq_ref` (the AMO/SC LQ half's own SQ half) never matches. Rules (evaluated in one pass):

1. **No candidate → `miss`** (the D-Cache path proceeds).
2. **Youngest match** (by VSQ-id age, not slot order):
   - **covers B fully** (`B ⊆ entry.bitmap`) ∧ (`dataValid` ∨ `cbo_zero`) → **`hit`**: assemble `data`/`mask` by byte rotation against Q's offset (v1 forwarding algebra); `cbo_zero` yields zeros.
   - youngest has **¬dataValid** (and not `cbo_zero`) → **`data_invalid`** → LoadUnit raises LRQ `C_FF` with `block_ref` = that entry (wake on its data).
   - youngest **covers B only partially** — includes two cflows of the same uop covering B together (no merge across entries, I16's same-uop pair never matches as one) → **`incomplete`** → LRQ `C_SMF` with `block_ref` = that entry (wake on its **drain** — after it drains, the TB memory has the bytes).
   - youngest is a non-zero CBO (clean/flush/inval) → **`cbo_blocked`** → LRQ `C_SMF` on that entry (line management must drain before the read).
3. Response registered; LoadUnit consumes at s3 (aligned with the RAR 2-cycle detect).

`sc_state=pending` entries count as ¬dataValid (`data_invalid`, wake when the resolution write lands). `has_exception` entries are **not** forwarding candidates (their address/content is moot).

### 3.4 Retire mark (`set_can_wb` — R1's executed-gate)

On `(tid, vsq_id)`: set `canWB` on every linked entry of the uop. The call fires only from the VSQ's rob-keyed ROB-head retire walk, which retires a uop entry only when it is **EXECUTED (fault-resolved)** — for an AMO the RMW has landed (C-4: the head drain can never pass an un-`allValid` slot); for SC/fence placeholders "executed" is the VSQ-side gate (SG-5, VSQ §3.2). The mark is set **regardless of `has_exception`** (an excepting store still retires and drains as a no-op pop). `canWB` is squash-immune by I4: `redirect_clean` never clears it (§3.7).

### 3.5 Drain engine (uniform, VSQ program order, no FSMs)

Cflow beats issue in **VSQ program order** (the drain cursor walks VSQ ids in order, then each entry's link list); **within one VSQ entry up to K = `DcacheWritePorts` beats may be in flight simultaneously**; per-cycle issue ≤ `DcacheWritePorts`. `storesInFlight` counts **allocated cflow entries** outstanding — never reserved credits. Entry eligibility at the cursor: `allocated ∧ canWB ∧ (allValid ∨ has_exception ∨ sc_failed)` (H1's two-level split, minus the deleted classes):

- **normal / NC / device / cbo.zero / successful-SC:** issue `dcache_store_pa_req(paddr, size, data, cbo_type, memory_type, idx, is_frag1=0)` — one uniform path; `memory_type` rides every request (E3; the TB responder owns device/NC semantics, I11). The beat carries up to `VLENB` bytes (one per bank) laid out by the `bankaddr` map (beat payload width vs the frozen 64-bit `data` field: [g-5]).
- **cross-line scalar (UnalignQueue, StoreUnit §3.6):** after the low side's resp, issue the high side from the UQ record (`is_frag1=1`, same `idx` — ADR 0022 routing; its `memory_type`: [g-6]) — both sides in order.
- **clean/flush/inval CBO:** issue the **maintenance action** beat (whole-line bitmap, no data).
- **`has_exception` or `sc_failed`:** **no-op pop** — no PA request (the entry must not write; it still pops in order).

~~**barrier**~~ / ~~**vec_inactive**~~ no-op-pop classes are **DELETED** (both superseded: placeholders are VSQ-only and never allocate an entry; masked-off flows never allocate — ADR 0043 §2/§10).

On the final resp of an entry (or immediately for no-op pops): pop the cursor past it, clear the ctrl entry, **free its credit**; a VSQ entry is fully drained when its whole link list is drained AND freed AND its ORB residency is empty — the fact feeds the VSQ free condition and the drain frontier (§3.8). Export `stores_to_wb` (retired-not-drained) for the parent's `bc_iew_has_stores_to_wb` aggregation and the fence.i constraint (parent §3.4; the published quantity under credit metering: [g-7]).

### 3.6 ORB — the over-reserve buffer (the PSQ's smart extension; ADR 0043 §5)

> **Supersession note (Q26):** this section was the ADR 0041 barrier-placeholder home. Pure ordering placeholders (FENCE, aq-load anchors) are now **VSQ-only** — no PSQ slot, no credit, never ORB — and their six companions live in the VSQ spec (VSQ §3.6). The PSQ no longer models barriers at all.

The ORB is a smart extension of the PSQ, not a mere parking lot: **free-list + linked-list managed per-thread with age order**; entries lacking address or data prefer to stay; the **oldest-best** entry promotes into the PSQ; a new issue may **replace the youngest PSQ entry into the ORB** (the PSQ keeps a youngest record); moves keep the PSQ in best use. **Full bidirectional swap is allowed, including addr-ready evictions** — correctness rests on the **visibility frontier** (§3.8, I18), never on bounded swap. Two entry kinds: **data-only** (early STD temp-store, no line yet — read out + routed when STA computes the cflows, §3.2) and **full post-STA cflows** (data+line, already translated) that found no real PSQ slot. **ORB entries never forward and never run the STA-time first translation**; a stale/Nacked ORB entry's re-translation is the §3.9 entry-driven path (ADR 0043 §11 names PSQ+ORB as the re-translate origin — the sole translate path that touches an ORB entry). **A cflow's RAW query fires at PSQ promotion (= visibility)** — for straight-to-PSQ entries this coincides with STA.

**Reader-guard:** a swap stalls while any reader is mid-flight on the target entry — the **nine-site vanished-entry impact surface**: (1) forward query, (2–5) RAW P0/P1/P2/P3, (6) `C_SMF` block_ref, (7) frontier advance, (8) drain comparator, (9) LFST walk.

### 3.7 Redirect clean (`redirect_clean` — uop-granular)

For every entry whose `vsq_id` is younger than `boundary_vsq_id`: clear `allocated/addrValid/dataValid/has_exception/no_valid_translation/in_flight` and **free its credit** (a not-yet-STA'd uop's whole `nsLsElem` reservation returns via the VSQ's cancel arithmetic, VSQ §3.3). **Never `canWB`** (I4: a `canWB` entry in the canceled range is a hard raise — the data-side half of the invariant). ORB entries of squashed VSQ entries are canceled the same way. In-flight PA requests of canceled entries: their responses are discarded by `idx`; assert no in-flight request belongs to a canceled VSQ entry (drain eligibility requires `canWB`, and `canWB` entries are never canceled). Frontier re-base is the VSQ-id **min-rule** (I19, §3.8).

### 3.8 Ordering frontiers (VSQ-id prefix pointers; ADR 0043 §10/Q27)

The three ordering frontiers — `st_addr_ready`, `drain`, `visibility` — are **VSQ-id prefix pointers** per thread, **published by the parent** (the Block §3.6 status publication table); this structure produces the per-VSQ-entry facts (§1.2):

- `st_addr_ready` = the oldest VSQ entry (with store bytes) not yet fully address-visible (all its cflows PSQ-resident or drained);
- `drain` = the oldest VSQ entry not fully drained (link list empty ∧ ORB-empty);
- `visibility` = **I18**: the address-ready frontier never passes a VSQ entry that has any cflow outside the real PSQ (ORB-resident, stale, or Nacked — addr-ready or not); a younger load may not complete until every older VSQ entry is PSQ-visible or drained, woken on promote-or-drain; **barrier clause** — the visibility frontier also holds at a barrier VSQ entry until `barrier_processed` (the flag is the VSQ's, VSQ §3.6).

**Both ordering frontiers hold at stale/Nacked entries** (a stale store cflow is not address-visible; the in-order drain cannot pass an entry with no valid translation). `sq_snap` is a VSQ id; `C_ST`/`C_SMF`/`C_MA`/AMO-DRAIN arithmetic is `is_not_before(frontier, sq_snap)` over VSQ ids — the age matrix's space (I17; no PSQ-position pointer is used as an age anywhere). `st_data_ready_vec` is **RETIRED** (Q21/Q38: strict and non-strict both wait on the uop-granular `st_addr_ready` frontier).

### 3.9 TLBI stale + translate Nack (entry-driven re-translation; ADR 0043 §11)

`mark_stale(tid)` sets `no_valid_translation` on every in-flight translated entry of the tid — the marks live **on the entries** (every translated thing is housed; no pipeline-latch hunting; the parked-pass problem dissolves). A **translate Nack** at STA takes the same mark (the allocated entry keeps it — the entry is the retry producer; no IQ re-issue, no STA pipeline replay, B-7). The entry drives its own re-translation: re-issue `translate_req` via the parent, matching responses by **ADR 0022 tag + epoch** (an epoch-stamped response can never be consumed by a pre-invalidation re-issue); the fresh result clears the mark and writes the address fields (`stale-clear = the fresh result`). Both ordering frontiers hold at marked entries (§3.8). `tlbi_sync_comp` asserts at **zero stale entries across LRQ/PSQ/ORB** (the parent aggregates).

## 4. Timing

| Operation | Latency |
|---|---|
| `write_addr` (N) → `addrValid` visible / frontier facts | edge N / N+1 |
| `write_data` (N) → `dataValid` visible | edge N / N+1 |
| `forward_query` (N, load s2) → response | N+1 (load s3) |
| `set_can_wb` (N) → `canWB` visible | edge N |
| drain issue → resp → pop + credit free | TB responder latency + 1 (per ADR 0022 routing) |
| `redirect_clean` → entries freed / frontier re-base | next cycle (recovery, VSQ §3.3) |
| stale/Nack mark → re-translate issue → fresh result | entry-driven, ≥ 2 cycles (epoch-checked) |

**Intra-pass order (`@update_once`, det=1):** (1) `redirect_clean`; (2) drain engine (resp arrivals, issue, pops, credit frees); (3) `mark_stale` (TLBI); (4) `write_addr`/`write_data` (allocation + release); (5) `set_can_wb`; (6) frontier-fact walks on post-write state, registered at edge; (7) `forward_query` evaluation on committed state → response register; (8) ORB promotion/swap (reader-guard checked first); (9) `@update_ff`.

## 5. Simplifications and Explicitly Out of Scope

- **Single-stage PA-based forwarding** replaces XS's 3-stage pipeline: v2 matches on the uniform `{line PA, bitmap}` key directly (the translation is in hand at the load's s2) — no `matchInvalid` VA-alias case, no `s1Resp`-vs-`s2Resp` split. Observable timing (query at s2, answer at s3) is kept.
- **The UnalignQueue exists** (scalar cross-line only — ADR 0043 §7/§11; the entry's high-side PA + drain side; owned by StoreUnit, Block §4 row 12). ~~No `UnalignQueue`~~ and the in-entry `paddr2` model are superseded. **Vector unaligned raises** (StoreUnit s0).
- **No DeqModule FSMs** (XS's CBO / uncache state machines, `rdataPtr`, `EnterSbufferQueue`, `force_write`): drain is the uniform in-order issue of §3.5 — no Sbuffer (I10), no write-combining, no MMIO busy protocol (the TB responder owns device semantics); the CBO maintenance action is a drain beat, not a state machine.
- **No `waitStoreS2`** (E2 classifies at translation; `write_addr` is single-phase).
- **No `preCommitPtr`** anything (D1-R2's descendant, R1 form: the only safety input is the rob-keyed head walk); **unbounded frontier-fact walks** (XS's ≤4-step advance is a hardware artifact — same CL simplification as VLQ §5).
- **No physical enqueue/retire pointers** (the free list + VSQ ids replace the borrowed enq pointer and `retired_ptr`; the VSQ's `entry_end_sq_idx` snapshot chain is retired with them).
- Out of scope: Sbuffer/PL2 (Block §3.7), the D-Cache/TB responder itself, StoreSet, SC reservation semantics (StoreUnit), vector flow/cflow address production (VectorLSQ), the NSQ (parent spec — Block §3.6), barrier placeholder semantics (VSQ §3.6).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_PhysicalStoreQueue/`

| File | Obligation |
|---|---|
| `test_write_paths.py` | STA-before-STD and STD-before-STA both reach `allValid`; free-list allocation + `nsLsElem − psLsElem` release at STA (credit conservation); memoryType recorded at `write_addr` and present on every drain request (E3 hook); double-STA/double-STD → hard raise; masked-off flows allocate NOTHING (no entry, credit released). |
| `test_forwarding.py` | hit (youngest full cover by **VSQ-id age**, rotation algebra golden vectors), miss, `data_invalid`→`C_FF`+`block_ref`, `incomplete`→`C_SMF` (incl. two cflows of one uop covering B together ⇒ `C_SMF`), `cbo_zero` forwards zeros, non-zero CBO → `cbo_blocked` (whole-line bitmap match), intra-uop guard (a `pair_vsq_ref` entry never matches), age-window clamp (re-executing old load sees empty window), `sc_failed` invisible, ORB entries never forward. |
| `test_sc.py` | issued **successful** SC forwards (V2-F1); `sc_failed` never forwards and drains as no-op pop; pending SC → `data_invalid`; drain under R1's executed-gate (an unresolved SC's VSQ entry never retires — C-4 shape). |
| `test_retire_mark.py` | `set_can_wb` sets exactly the uop's linked entries; sole-setter audit (no other writer); `canWB` survives redirects (I4 data half — `canWB` entry in a cancel range → hard raise); mark set regardless of `has_exception`. |
| `test_drain.py` | VSQ program-order issue; K = `DcacheWritePorts` beats in flight within one VSQ entry; `storesInFlight` counts allocated cflows (not credits); UnalignQueue low→high sequencing with `is_frag1` resp routing (ADR 0022); CBO maintenance-action beats; `has_exception`/`sc_failed` no-op pops; the barrier/`vec_inactive` no-op-pop classes NO LONGER EXIST (a placeholder never allocates an entry; a masked-off flow never allocates — assert no entry is created for either); VSQ free condition = link list drained ∧ freed ∧ ORB-empty; credit freed at pop. |
| `test_orb.py` | full bidirectional swap incl. addr-ready evictions; oldest-best promotion; youngest-PSQ replacement; visibility frontier holds the evicted VSQ entry (a younger load waits — no missed RAW); reader-guard at all nine sites (a swap mid-reader stalls); data-only early-STD temp-store read out at STA; ORB entries never forward. |
| `test_redirect_clean.py` | uop-granular cancel by VSQ id; entries + credits freed (incl. a not-yet-STA'd uop's whole reservation); no in-flight request in the canceled range (assert); `canWB` entries never canceled; frontier re-base min-rule (I19, VSQ-id space). |
| `test_stale_nack.py` | TLBI marks entries (not pipeline passes); both frontiers hold at stale entries; per-entry re-translation from PSQ **and** ORB entries; epoch-stamped response matching (a pre-invalidation result is never consumed); translate-Nack takes the same mark and the entry drives its own retry (no IQ re-issue); `tlbi_sync_comp` = zero stale across the three structures (with LRQ). |
| `test_frontiers.py` | VSQ-id frontier facts (addr-visible / drained / visible per VSQ entry); both frontiers hold at stale/Nacked entries; barrier clause consults the VSQ flag; `st_data_ready_vec` absent (retired). |

## 7. v1 Delta (what this retires)

- **Replaces `SQStoreCL_SubBlock_Spec.md` §3.4 (forwarding), §3.5 (commit/`canWB` walk data-side), §3.6 (write engine/drain):** the v1 SQ entry array becomes the PSQ data+ctrl split at **cflow granularity** (free-list, uniform key, VSQ-id age); v1's `state_sq_canWB` becomes per-uop `canWB` via `set_can_wb` (R1's rob-keyed head walk); v1's write engine becomes the uniform VSQ-ordered drain (no Sbuffer, direct PA, ADR 0022 resp routing retained).
- **ADR 0005's in-entry two-fragment model is superseded** (ADR 0043 §7/§11): single address per entry; scalar cross-line = one entry + the UnalignQueue high side; F-59/F-60's per-fragment RAW slots collapse into one payload slot per cflow; F-62's `memory_type2` is superseded ([g-6] carries its underlying need).
- **ADR 0018 store-as-CBO retained, re-shaped** (ADR 0043 §11): CBOs are real entries; the drain beat issues the maintenance action; the `fence_store` dual-class encoding is deleted.
- **v1's `sc_released`/release-≠-commit drain gate is superseded** by R1's executed-gate + the ordinary-store rule (ADR 0043 §10/C-4; residual [g-11]); V2-F1 kept.
- **v1's `has_stores_to_wb`/`storesToWB` accounting** becomes `stores_to_wb` (retired-not-drained cflows), same fence.i role (parent §3.4; published quantity [g-7]).
- **New:** the free list + `PSQCredits`, the ORB (§3.6 — this spec's home), the uniform line+bitmap key + VSQ-id age matrix + intra-uop guard (I16), VSQ-id frontiers (I17/I18), stale/Nack entry marks + epoch (§3.9); `st_data_ready_vec` retired (Q21/Q38).

## 8. Open Items

- **[g-2]** `ORBSize` numeric value (parity + scaled): ADR 0043 rules it is a dispatch→STA-window constant, independent of `PSQSize`; no value.
- **[g-5]** Cflow beat payload on `StoreToDCacheReq`: one beat carries up to `VLENB` bytes (one per bank), exceeding the frozen 64-bit `data` field at every VLEN. ADR 0043 is silent on the E3 store-request payload width (Block §2.1).
- **[g-6]** UnalignQueue high-side `memoryType` (cross-page mixed-attribute scalar stores): ADR 0043 does not state whether the UQ record carries the high side's type.
- **[g-7]** `bc_free_sq_entries` under credit metering: the internal admission conjunction is ruled; the published backward-bus quantity is not.
- **[g-11]** `sc_released` residual: ADR 0043 retires the release-≠-commit drain gate (C-4 + "the SQ half ... holding the frontiers as an ordinary store") but names no disposition for the v1 field or the `non_spec_release` PSQ port; struck here as superseded — confirm no release-ordering role survives beyond the VSQ's `barrier_processed` setter and StoreUnit's `sc_eval` arming.
- **[g-12]** Cross-line scalar's **high-side line** match coverage: one cflow ⇒ one RAW payload slot and one forwarding key, both ruling the entry's (low) line; the ADR is silent on the high side's RAW/forwarding visibility (v1's frag1 matched; F-59/F-60's two-slot form is explicitly collapsed).
- **[g-14]** `sq_phys_idx` key space: `amo_rec`/`sc_rec` and the Q-5′ pending table need a stable from-dispatch store key; under the free list the entry id exists only post-STA, so this spec re-keys them to the **VSQ id** (per Q27's VSQ-id space). ADR 0043 keeps the `sq_phys_idx` name (Block §3.6) — confirm the re-key.
