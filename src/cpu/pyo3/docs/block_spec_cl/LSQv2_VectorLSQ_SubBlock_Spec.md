# LSQv2_VectorLSQ — uop → flows → cflows — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §0 (Flow/Uop/Cflow, `nsLsElem`/`psLsElem`, I1/I12/I15/I16), §2 (`VecUopEntries`, V-ports, `MaxFlowNum`, `NsLsElemW`), §3.5(a)–(c) (E4 hand-off, execute-port operand set, `vldout`, VStd channel), §3.6 (`vec_exec_context`), §6.4/§6.4a (vector walks)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W1/W2/W13, §3 #2 (vector variant routing)
> **Consumes:** dispatch router (`accept_vec_uop`, W1), issue router (`execute_vec_load`/`execute_vec_store`, W2 — the full Block §3.5(a) operand set), VLQ/VSQ per-uop reservation (via the W1 dispatch path)
> **Produces:** MergeBuffer `alloc_slot` + `vec_exec_context` (loads); the bounded uop record (the `mb_index`/`entry_id` join the vector STA/LDU cflow paths consume). **No per-flow emission** — the §3.2/§3.3 flow loops of the prior draft are superseded (ADR 0043 §1)
> **Behavioral reference:** XS `mem/lsqueue/VirtualLoadQueue` + `mem/pipeline` vector issue paths (XS spec §4.2, §5.1 vector slice); flow-count formula per `GenRealFlowNum`
> **v1 reference:** none — v1 has zero vector memory (this spec is entirely new)
> **Implementation:** `pymtl3/o3/lsq_v2/vector_lsq_cl.py`
> **Decisions carried:** V6 (VLEN-derived constants), V8 (all four addressing modes), V9/V14 (split is decode/rename's), V10 (V-ports), V15 (`vecReplay` identity), **ADR 0043** (§1 cflows + execute-port operand set, §2 per-uop reservation + credits + B-5/B-10, §6a load side, §7a naming, §8 STD routing, §9 vector LFST, §11 entry-driven Nack retry) — the authority for every vector/cflow mechanism here

VectorLSQ is the vector **uop-record agent** of the LSQ (ADR 0043): it **accepts** one VLEN-sized uop at dispatch (Block §3.5(a) contract), **validates** the reservation echo (hard raise on violation), **requests** the per-uop reservation through the parent router (loads: ONE VLQ entry + ONE MergeBuffer slot; stores: ONE VSQ entry + `nsLsElem` PSQ credits at the admission edge), **latches the bounded uop record** (`VecUopEntries`, Block §2.2 — B-10), and at issue **hands the uop to the vector STA/LDU paths**, which compute the cflows from the execute-port operand set (Block §3.5(a); the S/L pipeline families own cflow formation — Block §4 rows 11–13, §6.4/§6.4a). It fires the MergeBuffer `vec_exec_context` call (mask + `old_vd`, B-4/Q39) and states the addressing-mode formulas those paths consume (§3.4). One sentence: **the LSQ owns everything inside the uop; VectorLSQ is where the uop's record lives — the flows become cflows in the STA/LDU pipelines, not here.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **ADR 0043 §2 + I1 (per-uop allocation + credit reservation):** ONE VSQ entry per store uop / ONE VLQ entry per load uop at dispatch, in order; a vector store uop additionally reserves its worst-case `nsLsElem` PSQCredits at the admission edge (admission = `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`); actual PSQ entries are allocated from the free list at STA, one per cflow (`psLsElem ≤ nsLsElem`); the over-reservation is released at STA. Squash/redirect is uop-granular. **Masked-off/skipped flows allocate nothing** (no PSQ entry, no LRQ entry, no cflow — the Q-2(b) marker-bundle rule and the born-`vec_inactive` PSQ convention are superseded). *(Supersedes the prior R5/V5 per-flow range reservation.)*
- **V6 + I2:** every flow-count/width constant derives from VLEN: EEW ∈ {8,16,32,64}; flow ceiling `MaxFlowNum = VLEN/8` (a formula, not XS's hardcoded `maxFlowNum = 16`). Worst-case cflows per uop = the flow count (ADR 0043 §1 — the dispatch reservation stays a true upper bound). No bare numeric capacities (Block §2 grep audit).
- **I15 (static flow count):** `nsLsElem = flowNum(vecMode, VLEN, EEW, nf)` is a **static** function; `vl`, `vstart`, the mask value, index values, `stride`, and runtime alignment NEVER enter the reservation arithmetic (the "capped by `vl`-derived participation" wording is deleted — B-14). Runtime values select which already-reserved flows participate — applied at cflow formation (Vector-STA/LDU).
- **B-16 (mode selection):** `vecMode` is fixed by the instruction form at decode; alignment never selects the mode (a latent route to a runtime-dependent count — `VLENB/8` ≠ `VLEN/EEW`).
- **V8:** all four addressing modes are normative: unit-stride (per-element + whole-chunk), strided, indexed, segment (`nf`). The formulas (§3.4) are **consumed by Vector-STA/LDU at cflow formation** — the formulas live here; the loop packaging does not.
- **V9/V14:** the instruction → uop split belongs to decode+rename; this block **consumes** uops and the Block §3.5(a) contract — it never re-splits, never re-computes `nsLsElem` beyond assertion-checking it (§3.1).
- **V10 (Block §2.3):** `VLoadPorts=1` (uop-granular), `VStoreAddrPorts=1` (uop-granular), `VStoreDataPorts=1` (per-cflow `write_data` delivery pacing of the VStd loop — STD itself is uop-granular, Block §3.5(c)); `FlowIssueRate` is retained as a cflow-generation pacing knob pending a ruling (Block §2.3 gap g-1).
- **ADR 0043 §1 (B-6/Q39 operand delivery):** the address-operand set (`base_vaddr`, `stride`, `idx_operand`, `vma_mask` — all register-sourced) rides the **execute ports** (Block §3.5(a)), read by ReadOperand (Phase A). **VectorLSQ never reads a register and never uses a dispatch-time register value for addressing**; dispatch carries only what the per-uop reservation needs (Q-2). A replayed cflow re-translates and re-queries from its LRQ entry's stored resolved address — the operand group is never re-read on replay.
- **E4a/E4b/E4c:** the uop payload routes here at dispatch (parent §3 #2); the load's completion is ONE **per-uop** `create_vec_load` fired by the **MergeBuffer** when that uop's bitmap fills (Q40 — Block §3.5(b)); vector store data rides the frozen `execute_store_data` port **once per uop** to the VStd latch (`VStdEntries`, Block §2.2) and is routed per cflow via the STA-computed element→cflow map (Block §3.5(c)).
- **V15:** the `vec_replay` identity must survive replay round-trips bit-identical (LRQ §2; MergeBuffer §1). Its `mb_index` is born here (the `alloc_slot` echo); the per-cflow identity fields are stamped at cflow generation by the vector STA/LDU paths (their specs own the field list).
- **I5/I6:** ≤ 1 call per interface per cycle; det=1.
- **`uops[]` keyed by `rob_idx`** (assumed decision, recorded): the record index is the uop's ROB index — unique per in-flight uop by ROB construction. The store-side entry/trigger keying is the VSQ entry (`entry_id`, ADR 0043 §2 — the VSQ-id age space, Block §0).

## 1. Interfaces

Widths per Block §2 (`NsLsElemW = ceil(log2(MaxFlowNum))+1`, `ElemDataW`, `BankAddrW`). All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and apply in this block's `@update_once`; record state commits at `@update_ff`.

### 1.0 Contract (normative)

| Port | Kind | Timing | Why |
|------|------|--------|-----|
| `accept_vec_uop` | CalleeIfcCL (W1) | dispatch; reservation echo returned combinationally | dispatch threads the returned `entry_id` into the ROB the same cycle (ADR 0024 D1 shape, VLQ/VSQ §1) |
| `execute_vec_load` / `execute_vec_store` | CalleeIfcCL (W2) | uop accept, one pass; **no per-flow emission follows** | cflow generation is the vector STA/LDU pipelines' (Block §6.4/§6.4a); the exec-context call fires with the load accept (B-4) |
| `squash` | CalleeIfcCL (W13) | buffered, same pass | whole-record kill of flushed uops (kill precedes any further effect) |

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Bound | Semantics |
|------|---------------------|---------|-------|-----------|
| `accept_vec_uop` | Dispatch router (W1) | the full `VecLSQUop` (Block §3.5(a)) + `(tid, rob_idx, pc, is_load)` — **no address operands** (they ride the execute ports, Q-2/B-6) | ≤ `VLoadPorts`+1 / cycle | Validate the §3.5(a) assertions #1–#4 (**hard raise**); drive the per-uop reservation request (§3.1); latch the uop record (§2; admission folded into the W1 echo — B-10); loads also allocate the MergeBuffer slot. Returns the `entry_id` echo combinationally. |
| `execute_vec_load` | Issue router (W2) | `(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])` — the Block §3.5(a) E4a operand set | ≤ `VLoadPorts` / cycle | Uop accept: fire `vec_exec_context` (the mask + `old_vd` reach the MergeBuffer — B-4/Q39; never dispatch); the address-operand half is consumed by the Vector-LDU cflow formation (LoadUnit spec; Block §6.4 step 2). **No flow loop starts here** (superseded). |
| `execute_vec_store` | Issue router (W2) | `(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN])` — the Block §3.5(a) operand set | ≤ `VStoreAddrPorts` / cycle | Uop accept: mark the record `sta_issued`; Vector-STA (the StoreUnit path, Block §6.4a step 2) computes the cflows, allocates the PSQ entries from the free list, releases the over-reservation, and builds the element→cflow map. **This block emits no STA bundle** (superseded). |
| `squash` | Squash fan-out (W13) | `(tid, flushed_rob_idx_set)` | 1 call | Whole-record kill of every uop whose `rob_idx` is flushed (§3.5). The VLQ/VSQ uop-granular cancel is those blocks' (W13 orders 1–2); the MergeBuffer slot free is MergeBuffer's own squash port. |

### 1.2 CallerIfcCL outputs

| Signal | Consumer | Payload | When |
|--------|----------|---------|------|
| MergeBuffer `alloc_slot` | MergeBuffer (MergeBuffer §1.1) | `(tid, rob_idx, dest_vec_reg, nsLsElem, sew, eew, vma, vta, vl, vstart, vecMode, fof, sext, entry_id)` | at `accept_vec_uop` of a **load** — the `mb_index` must exist before any cflow carries it (V15). `dest_vec_reg` rides the slot (B-5; **`reg_offset` is retired by construction — one uop writes exactly one VLEN register**) |
| MergeBuffer `vec_exec_context` | MergeBuffer (MergeBuffer §1.1; Block §3.6) | `(tid, mb_index, vma_mask[VLEN], old_vd[VLEN])` | with `execute_vec_load` (B-4/Q39) — generalizes the former `old_vd_write`; the mask value never rides dispatch (Q-2) |

**Wiring note (normative):** the VLQ `enq_alloc` / VSQ `enq_alloc` ports remain owned by the **parent dispatch router** (VLQ §1 / VSQ §1, W1). VectorLSQ is the router's agent: it computes the reservation request (ONE VLQ entry + MB slot for loads; ONE VSQ entry + `nsLsElem` credits for stores), the router issues the calls, and VectorLSQ consumes + assertion-checks the returned `entry_id` echo (§3.1 #2). No second physical allocation port exists.

### 1.3 Record-adjacent inputs (free internal interfaces, Block §3.6 class)

The store-side record's free condition (§3.3 #3) consumes two notifications whose surface ADR 0043 does not name (flagged, §8): the **STA ack** (the Vector-STA path's completion — cflows computed, element→cflow map built) and the **STD trigger delivered** flag (the VStd latch's `vstd[uop]` accept). Both are set-only flags on the record. The **element→cflow map** is stored on the record / reachable via the VSQ link head (Q25) — the VSQ entry holds the link head of the uop's PSQ cflow entries (Block §0 `VSQ id` row).

## 2. Internal State and the Flow Count (normative)

| Variable | Shape | Written when | Function |
|----------|-------|--------------|----------|
| `uops[rob_idx]` | FF record `{valid, tid, is_load, vecMode, nsLsElem, sew, eew, nf, vl, vstart, vma, vta, fof, sext, entry_id, mb_index? (load), dest_vec_reg? (load), sta_issued/sta_acked/std_trigger_delivered? (store), elem_to_cflow? (store — STA-computed)}` | `accept_vec_uop` latch; execute accept + the STA-ack/STD-trigger flags advance; `squash`/free-condition frees | Per-uop record (one per in-flight vector uop), bounded by **`VecUopEntries`** (Block §2.2 — B-10; admission folded into the W1 reservation echo). The former `flow_cursor`/`flow_done` loop state is retired (no loop). |
| `pending_*` | Layer-1 regs | interface calls | Standard callee buffering. |

**Flow count (`GenRealFlowNum` equivalent — the §3.5(a) #1 formula; `nsLsElem` = the credit count, ADR 0043 §7a):**

| `vecMode` | `flowNum(uop)` | Notes |
|-----------|----------------|-------|
| `UNIT_STRIDE` (per-element) | `VLEN / EEW` | one VLEN-sized chunk per uop; EEW = element width |
| `UNIT_STRIDE_WHOLE` | `VLENB / 8` | the whole-chunk uop — `VLENB/8` flows of 8 B each at `base + 8·slice` (Q-10 unified ≤64-bit-flow rule, response §8.4; load-only, §4 #5). The mode is fixed by the instruction form at decode — alignment never selects it (B-16) |
| `STRIDED` | `VLEN / EEW` | address varies, count same |
| `INDEXED` | `VLEN / EEW` | count follows the **data** element width |
| `SEGMENT(nf)` | `(nf+1) × (VLEN / EEW)` | enumerate `(field, elem)` pairs, field-fastest (§3.4) |

In all modes `nsLsElem` counts **all** flows of the uop regardless of participation — a static function of `(vecMode, VLEN, EEW, nf)` (I15; the "capped by `vl`-derived participation" wording is deleted — B-14). **Participation is applied at cflow formation** (Vector-STA/LDU): element indices in `[vstart, min(vl, vl_eff)) ∩ mask` participate; elements `< vstart` are skipped (preserved, §4 #3); `≥ vl` are tail (§4 #4, `vta` policy at merge). Non-participating flows **never form cflows and allocate nothing** — no PSQ entry, no LRQ entry, no credit consumed beyond the worst-case reservation released at STA (`free += nsLsElem − psLsElem`, ADR 0043 §2). *(Supersedes the prior "masked-off/skipped flows occupy entries but issue no access".)*

## 3. Functionalities

### 3.1 Dispatch accept (E4a; parent §3 #2)

1. **Contract assertions (Block §3.5(a) #1–#4 — hard raise):** `nsLsElem == flowNum(uop)` per the §2 table — a **static** function of `(vecMode, VLEN, EEW, nf)` (I15; B-14's "capped by `vl`-derived participation" is deleted); the uop holds exactly ONE VSQ entry (stores) / ONE VLQ entry (loads) and the returned `entry_id` echo names it (a store uop's `nsLsElem` credits are taken at the admission edge — I1); consecutive `uopIdx` per instruction; `vstart ≤ vl ≤ VLMAX`; `vecMode` is fixed by the instruction form at decode — alignment never selects the mode (B-16), and `UNIT_STRIDE_WHOLE` never appears on the store path (§4 #5).
2. **Reservation request:** loads — ONE VLQ entry + the MergeBuffer `alloc_slot` the same pass (the admission conjunction includes `mb_free_count`, Q38 — a load uop reserves its VLQ entry AND its MB slot at dispatch); stores — ONE VSQ entry (in order) + `nsLsElem` PSQCredits at the admission edge (`VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`, I1 / ADR 0043 §11; on credit shortfall the STA/STD halves park in the NSQ — parent-owned, Block §0 NSQ row). On NACK the uop is not latched and the router back-pressures dispatch (all-or-nothing, I1).
3. **Latch** `uops[rob_idx]` — a `VecUopEntries` slot is part of the same all-or-nothing W1 admission (B-10); for a load, the returned `mb_index` joins the record.
4. **Masked-off/skipped flows allocate nothing** (supersedes the prior born-`vec_inactive` rule): the worst-case credits are reserved mask-independently at dispatch and released down to `psLsElem` at STA; a non-participating flow forms no cflow, takes no PSQ entry and no LRQ entry (ADR 0043 §2).

### 3.2 Load uop issue (`execute_vec_load`, W2)

1. Uop accept, one pass: fire `vec_exec_context(tid, mb_index, vma_mask, old_vd)` to the MergeBuffer (B-4/Q39 — generalizes `old_vd_write`; Block §3.6). No further per-flow action exists here.
2. **Vector-LDU coalesces the uop's active flows into cflows** from the operand set — one translation + one dcache beat per cflow; the return beat scatters into the MergeBuffer slot via the reverse bank map (LoadUnit spec; Block §0 Cflow row, §6.4 step 2). Every load cflow allocates ONE LRQ entry at generation; **LRQ-full stalls cflow generation at the source** (I12 — no load-side NSQ, no load-side ORB). MDP/ordering gates are **per-uop** (`ss_dep`/C_MA with `block_ref` = the predicted VSQ entry, C_SO, C_ST): the uop's whole cflow generation is held until the gate passes (Block §6.4 step 3).
3. A cflow that fails in the pipeline replays through the LRQ **without VectorLSQ involvement** (§5) — a replayed cflow re-translates and re-queries from its LRQ entry's stored resolved address; the operand group is never re-read (Block §3.5(a)).
4. **Load-record lifetime:** the record's last producing duty is the exec-context fire at accept; completion tracking lives on the VLQ entry (uop-granular) and the MergeBuffer slot. ADR 0043 is silent on the load-record free condition — flagged (§8), not invented.

### 3.3 Store uop issue (`execute_vec_store`, W2) and the record free condition

1. Uop accept: mark the record `sta_issued`. **This block emits no per-flow STA bundle** (superseded — the prior loop and its `sq_phys_idx = phys_start + flow_idx` arithmetic are retired with the `flow_map`).
2. **Vector-STA computes the uop's cflows** (line-membership coalescing; bank conflicts split into new cflows; worst case = the flow count — Block §0), allocates the actual PSQ entries from the free list at STA (one per cflow, linked per VSQ entry — the VSQ entry holds the link head), and releases the over-reservation (`free += nsLsElem − psLsElem`; `psLsElem` = the cflow count). The **element→cflow map** is computed at STA and stored on the uop record / reachable via the VSQ link head (Q25) — the VStd delivery loop routes bytes through it (Block §3.5(c)).
3. **Record free condition (Q25/B-10):** the record frees when STA completion (cflows computed, element→cflow map built — `sta_acked`) **∧** STD trigger delivered (`std_trigger_delivered`). Safe because the cflow-translate Nack retry is **entry-driven** (ADR 0043 §11): a Nacked cflow keeps its mark in the PSQ/ORB entry and drives its own re-translation — no IQ re-issue path exists that would need the record. *(ADR §2's compressed wording "frees at loop-end ∧ all-STA-acked" predates the loop's supersession; the STD-trigger conjunct is Analyzer B-10's full form — flagged §8.)*
4. A Nacked cflow never re-enters this block; the VSQ addr-ready frontier holds at Nacked entries (same rule as TLBI stale — Block §6.4a step 2).

### 3.4 Addressing modes (V8) — flow `k` ↦ address (**consumed by Vector-STA/LDU at cflow formation**)

| Mode | Address of flow `k` (element `e = k`, or pair `(f, e)` with `f = k mod (nf+1)`, `e = k div (nf+1)`) |
|------|---------------------------------------------------|
| `UNIT_STRIDE` | `base + e × (EEW/8)` |
| `UNIT_STRIDE_WHOLE` | `base + 8 × slice` for `slice ∈ [0, VLENB/8)` (each flow is one 8 B slice — load-only, §4 #5; Q-10 ruling §8.4; mode fixed at decode, B-16) |
| `STRIDED` | `base + e × stride` (`stride` signed byte stride from the **execute-port operand set**, Block §3.5(a) — never a dispatch-time value, Q-2/B-6) |
| `INDEXED` | `base + index_operand[e]` (index element of the uop's index width; `idx_operand` is one register slice read by ReadOperand Phase A on the execute port — never a dispatch-time register value, Q-2/B-6) |
| `SEGMENT(nf)` | `base + (e × (nf+1) + f) × (EEW/8)` — field-fastest: one element's `nf+1` fields are memory-contiguous |

`elem_idx_inside_vd` (the MergeBuffer byte key) = `e × (EEW/8)` for element modes; each whole-chunk slice flow keys its own 8 B range (`8 × slice … 8 × slice + 7`); segment flows key `(f, e)` to the destination field offset per the register layout (MergeBuffer §2).

### 3.5 Squash (W13)

1. For every uop record whose `rob_idx` is in the flushed set: **whole-record kill** — the record frees; no further effect from this uop (kill precedes everything; the in-flight cflows die via the redirect kill filter — LRQ freed with cause=killed, ORB/PSQ entries of squashed VSQ entries canceled — Block §6.6).
2. Squash is **uop-granular** (no ranges to split — B-13 closes by construction): the VLQ/VSQ uop-granular cancel (W13 orders 1–2) and the MergeBuffer slot free (whole-slot) are those blocks' own actions — this block neither double-cancels nor holds state for a flushed uop.
3. **vstart three-case (cross-ref — Block §0; the VSQ/commit rules R1–R3, Block §6.4a step 5):** redirect/RAW-nuke ⇒ `vstart = 0` at re-execution by invariant (vstart is set only by a taken trap; R2 computes it at trap time at the head, never speculatively); traps ⇒ the R2 drain-then-trap / R3 post-vstart cancel mechanism (`vstart = uop_idx·(VLEN/EEW) + elem`); interrupts mid-R1-drain ⇒ drain-then-interrupt. Re-execution restarts cflow generation from scratch.

### 3.6 Per-uop completion (observational only here)

VectorLSQ does **not** complete uops: the MergeBuffer observes the uop's cflow return beats (its per-element byte bitmap), applies mask/`vstart`/tail policy, and fires the ONE **per-uop** `create_vec_load` (E4b/Q40 — when that uop's bitmap fills) plus the VLQ uop-granular completion mark (W5). Store uops complete drain-side (PSQ; R1's head-early per-uop drain — Block §6.4a step 5). This block's only completion duty is freeing the record per the §3.3 #3 free condition (stores; loads — the §3.2 #4 flag).

## 4. Ordering and Policy Rules (normative)

1. **Reservation-vs-participation:** `nsLsElem` credits (stores) and the per-uop VLQ/MB entries (loads) are reserved for the whole uop, mask-independent (I1/I15); cflows are formed only for participating, mask-active flows — **at cflow formation (STA/LDU)**. Masked-off flows **allocate nothing** — no PSQ entry, no LRQ entry, no cflow; credits reserved at dispatch are released to `psLsElem` at STA. *(Supersedes the prior "occupy entries, issue no access, write nothing".)*
2. **Load completion is per-uop:** no cflow marks the VLQ; the MergeBuffer's per-uop completion edge (ONE `create_vec_load`, Q40) is the single completion event; the VLQ entry frees at uop completion (Block §6.4 step 4).
3. **`vstart`:** elements `< vstart` never access memory and never write the destination (preserved — NOT agnostic); they are participation-skipped, not tail. Three-case semantics: §3.5 #3.
4. **Tail:** elements `≥ vl` never access memory; their destination treatment (`vta`: agnostic-1s vs undisturbed) is a **MergeBuffer** writeback-policy matter (MergeBuffer §3) — VectorLSQ only reports participation correctly.
5. **Whole-chunk is load-only:** `UNIT_STRIDE_WHOLE` never appears on the store path (a whole-chunk store is exactly the flow sequence of an `EEW = 8` unit-stride store — no separate mode is warranted; rename must not emit it for stores — assertion at §3.1 #1).
6. **Cflow-order freedom:** cflows of one uop may complete out of order (different pipeline fates/replays); only the MergeBuffer's bitmap defines uop completion (loads). Stores: within one VSQ entry up to K = `DcacheWritePorts` beats may be in flight simultaneously; cflow drain is VSQ-ordered (ADR 0043 §2a). *(Supersedes the per-flow order-freedom-at-`FlowIssueRate` rule.)*
7. **No same-uop matching (cross-ref):** the intra-uop match guard (I16 — line match ∧ bitmap overlap ∧ different VSQ uop, at all three match sites) is the PSQ/RAW sites' rule, not this block's; two uops of one instruction are different VSQ entries, so cross-uop ordering within an instruction stays enforced.

## 5. Simplifications and Explicitly Out of Scope

- **This block is NOT in the replay path** (V15 re-scoped): a failing cflow replays through the LRQ carrying the identity stamped at generation; re-issue rides the LRQ `reissue_out` directly; the record is not consulted. A Nacked **store** cflow retries entry-driven from its PSQ/ORB entry (ADR 0043 §11 — no IQ re-issue; supersedes the prior "STA nack re-issues from the IQ" rule, old §3.3 #4).
- **Cflow formation is not here** (the prior §3.2/§3.3 flow loops are superseded): line-membership coalescing, bank-conflict splits, per-cflow PSQ/LRQ allocation, and the reverse bank map belong to the vector STA/LDU paths (LoadUnit/StoreUnit specs; Block §4 rows 11–13, §6.4/§6.4a). Cross-referenced, not duplicated.
- **Vector-store LFST entries are CSR-gated** (ADR 0043 §9 — **reverses** the prior "no MDP for vector stores" simplification): entries per-uop (never per-cflow — the SSIT is PC-indexed); vector-load SSIT query/training stays at instruction PC; the LFST path is performance-only (the per-cflow RAW query backstops); owned by StoreSetCL (Block §2.3, §4 row 15).
- **No register reads here:** `vs_value` arrives with the E4c `execute_store_data` trigger (ReadOperand path, once per uop); `old_vd`/`vma_mask` ride `execute_vec_load` and leave via `vec_exec_context`.
- **No `HybridUnit`** (XS's fused scalar/vector unit) — scalar and vector pipelines stay separate; **`isLastElem` is not modeled** (XS leaves it `DontCare` — spec-set card 13: do not copy).
- Out of scope: decode/rename splitting (V9), D-Cache/TLB internals, LMUL > 1 register grouping mechanics (rename's), fault-first **address** suppression subtleties beyond V16's MergeBuffer contract (MergeBuffer §4), the MergeBuffer gather/assembly (its spec), per-uop register scoreboarding (Scoreboard).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_VectorLSQ/`

| File | Obligation |
|------|-----------|
| `test_mode_unit_stride.py` | Per-element addresses `base + e·(EEW/8)`; whole-chunk uop = exactly `VLENB/8` 8 B slice flows at `base + 8·slice`, load-only (store whole-chunk rejected at accept) — the formulas consumed by Vector-LDU (block test drives a stub cflow former) |
| `test_mode_strided.py` | Signed stride arithmetic incl. negative strides; count `VLEN/EEW`; `stride` from the execute-port operand set (never dispatch — Q-2 assert) |
| `test_mode_indexed.py` | Per-element index operand addressing; index-width vs data-width combinations; `idx_operand` from the execute port (never dispatch — Q-2 assert) |
| `test_mode_segment.py` | `nf ∈ 0..7`; field-fastest enumeration; address `base + (e·(nf+1)+f)·(EEW/8)`; flowNum `(nf+1)·(VLEN/EEW)` |
| `test_flow_count_table.py` | The §2 table across (VLEN, EEW, LMUL, nf) from Block §2 configs; no bare constants (I2 grep audit); **static** — no `vl`/mask/`stride`/alignment term (I15/B-14 pin) |
| `test_alloc_contract.py` | (was `test_range_alloc_contract`) §3.5(a) assertions #1–#4 hard-raise on crafted bad echoes; ONE VSQ/VLQ entry + the `entry_id` echo; `nsLsElem` credits taken at the admission edge; a `VecUopEntries` slot in the all-or-nothing W1 admission (B-10); all-or-nothing NACK leaves no state; load `mb_index` allocated before any cflow carries it; `dest_vec_reg` on `alloc_slot` (B-5) |
| `test_exec_context.py` | `vec_exec_context` fired with `execute_vec_load` carrying `vma_mask` + `old_vd`; never at dispatch (Q-2/B-4) |
| `test_uop_record_free.py` | Store record frees at STA-ack ∧ STD-trigger-delivered (§3.3 #3); a Nacked cflow does NOT hold the record (entry-driven retry); squash frees the whole record |
| `test_cflow_formation.py` | **Cross-ref only — do not duplicate:** coalescing / bank-conflict-split / LRQ-allocation / reverse-bank-map tests are LoadUnit/StoreUnit's (their §6; Block §7) |
| `test_squash.py` | Mid-flight squash kills the whole record (no further effects); no double-cancel against VLQ/VSQ/MergeBuffer; vstart case-1 (`vstart = 0` at re-execution, by invariant) |
| `test_vec_replay_birth.py` | The `mb_index` join well-formed and unique per uop; the identity fields stamped at cflow generation survive round-trips bit-identical (LRQ §2 cross-ref) |

## 7. v1 Delta (what this retires)

Entirely new vs v1 — v1 has no vector memory path (no vector LSQ, no flows, no merge buffer, no VStd); everything here is additive against the v1 scalar surface. The scalar `insert_load`/`insert_store` path (no `VecLSQUop` payload) bypasses this block entirely.

**Superseded v2-draft mechanisms (struck at Gate 2 per ADR 0043; do not re-introduce):** the per-flow load/store **flow loops** (old §3.2/§3.3 — → STA/LDU cflow formation); `vec_flow` / store-addr bundle emission at `FlowIssueRate`; the `flow_map` (`phys_start + k`) and the `phys_enq_ptr` read (→ the STA-computed element→cflow map / VSQ link head); per-flow `lq_idx` range arithmetic and `lsqIdxStart`/`lsqIdxEnd` (→ ONE per-uop VLQ/VSQ entry + `entry_id`); Q-2(b) marker bundles + born-`vec_inactive` PSQ entries (→ masked-off flows allocate nothing); `reg_offset` (→ `dest_vec_reg`; one uop writes exactly one VLEN register, B-5); `old_vd_write` (→ `vec_exec_context`); the whole-range VLQ completion mark (→ per-uop); the "no MDP for vector stores" posture (→ CSR-gated per-uop LFST entries, ADR 0043 §9); oldest-first multi-uop flow arbitration (no loop to arbitrate); STA-nack IQ re-issue (→ entry-driven retry).

## 8. Open Items (flagged — ADR-silent; for the architect)

1. **Load-record free condition [g-V1]:** ADR 0043 rules the store-side free (§2/§11) but is silent on when a LOAD uop record frees (its last duty is the exec-context fire at accept; completion lives on the VLQ entry + MergeBuffer slot).
2. **Uop-record free-condition wording [g-V2]:** ADR §2 says "frees at loop-end ∧ all-STA-acked"; Analyzer B-10's full form (and §3.3 #3 here) adds the STD-trigger-delivered conjunct; "loop-end" is undefined once the loop is superseded.
3. **`VecUopEntries` sizing rule [g-V3]:** the ADR mandates a Block §2 parameter (B-10) but no value/basis; Block §2.2's parity default (8 = uopNum cap) conflates per-instruction uop count with in-flight uop count.
4. **STA-ack / STD-trigger notification surface [g-V4]:** the flags are ruled (the free condition), the interface is not named (Block §3.6 free-interface class).
5. **Operand-set transport W2 → STA/LDU [g-V5]:** the execute ports carry the operand set (Block §3.5(a)); the wiring that delivers it from the W2 uop accept to the vector STA/LDU cflow formers is the parent / S-family / L-family specs' (cross-family flag).
