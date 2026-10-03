# LSQv2_VectorLSQ — uop → flows → accesses — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §1 (flow/uop/`numLsElem` definitions, I1/I2), §2 (V-ports, `FlowIssueRate`, `MaxFlowNum`), §3.5 (E4 hand-off contract, `vldout`, VStd channel), §6.4 (vector walk)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W1/W2/W5/W13, §3 #2 (vector variant routing)
> **Consumes:** dispatch router (`accept_vec_uop`, W1), issue router (`execute_vec_load`/`execute_vec_store`, W2), VSQ (`phys_enq_ptr` echo), VLQ/VSQ range reservation (via the W1 dispatch path)
> **Produces:** `vec_flow` → LoadUnit (per flow), vector store-address flow bundle → StoreUnit STA, MergeBuffer slot allocation (loads)
> **Behavioral reference:** XS `mem/lsqueue/VirtualLoadQueue` + `mem/pipeline` vector issue paths (XS spec §4.2, §5.1 vector slice); flow-count formula per `GenRealFlowNum`
> **v1 reference:** none — v1 has zero vector memory (this spec is entirely new)
> **Implementation:** `pymtl3/o3/lsq_v2/vector_lsq_cl.py`
> **Decisions carried:** R5/V5 (`numLsElem = flowNum`, per-flow allocation), V6 (VLEN-derived constants), V8 (all four addressing modes), V9/V14 (split is decode/rename's), V10 (V-ports), V12 (≤ 64 bit per store flow), V15 (`vecReplay` identity)

VectorLSQ is the vector agent of the LSQ: it **accepts** one VLEN-sized uop at dispatch (Block §3.5(a) contract), **validates** the hand-off echo (hard raise on violation), **reserves** the per-flow entries (loads: `numLsElem` consecutive VLQ entries; stores: one VSQ virtual entry with `req_num = numLsElem` physical PSQ slots — the deliberate XS asymmetry), then at issue **enumerates the uop's flows** — computing each flow's address by mode (V8) — and feeds them into the scalar pipelines at `FlowIssueRate`. Loads land per-flow in the MergeBuffer; stores write per-flow PSQ slots (address via STA, data via the folded VStd). One sentence: **the LSQ owns everything inside the uop; VectorLSQ is where the uop becomes flows.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **R5/V5 + I1:** one LSQ entry **per flow**; `numLsElem = flowNum` (XiangShan's *designed* allocation, not the shipped degenerate `numLsElem = 1` — do not "fix" back). Dispatch reserves `[start, start+numLsElem)` **atomically** (all-or-nothing); redirect cancels whole ranges, never a suffix.
- **V6 + I2:** every flow-count/width constant derives from VLEN: EEW ∈ {8,16,32,64}; flow ceiling `MaxFlowNum = VLEN/8` (= 16 at VLEN=128 — a formula, not XS's hardcoded `maxFlowNum = 16`). No bare numeric capacities (Block §2 grep audit).
- **V8:** all four addressing modes are normative: unit-stride (per-element + aligned whole-chunk), strided, indexed, segment (`nf`).
- **V9/V14:** the instruction → uop split belongs to decode+rename; this block **consumes** uops and the Block §3.5(a) contract — it never re-splits, never re-computes `numLsElem` beyond assertion-checking it (§3.1).
- **V10 (Block §2.3):** `VLoadPorts=1` (uop-granular), `VStoreAddrPorts=1` / `VStoreDataPorts=1` (flow-granular), `FlowIssueRate=1` (flows/cycle inside the LSQ; serialized at 1 by default).
- **E4a/E4b/E4c:** the uop payload routes here at dispatch (parent §3 #2); the load's whole-register completion is ONE `create_vec_load` fired by the **MergeBuffer** (not here); vector store data rides the frozen `execute_store_data` port to the folded VStd (StoreUnit §3.5) with the `flow_map` this block produces.
- **V15:** the `vec_replay{elem_idx, mb_index, elem_idx_inside_vd, vec_active, mask}` identity is born here and must survive replay round-trips bit-identical (LRQ §2; MergeBuffer §1).
- **I5/I6:** ≤ 1 call per interface per cycle; det=1.
- **`uop_id := rob_idx`** (assumed decision, recorded): the vector store data trigger (StoreUnit §3.5 `vstd[u]`) and the MergeBuffer slot are keyed by the uop's ROB index — unique per in-flight uop by ROB construction.

## 1. Interfaces

Widths per Block §2 (`NumLsElemW = ceil(log2(MaxFlowNum))+1`, `ElemDataW`). All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and apply in this block's `@update_once`; flow-issue state commits at `@update_ff`.

### 1.0 Contract (normative)

| Port | Kind | Timing | Why |
|------|------|--------|-----|
| `accept_vec_uop` | CalleeIfcCL (W1) | dispatch; reservation echo returned combinationally | dispatch threads the returned range into the ROB the same cycle (ADR 0024 D1 shape, VLQ/VSQ §1) |
| `execute_vec_load` / `execute_vec_store` | CalleeIfcCL (W2) | starts the flow loop; first flow may leave the same pass | issue latency budget — the flow loop then runs at `FlowIssueRate` |
| `squash` | CalleeIfcCL (W13) | buffered, same pass | flow loops of flushed uops stop before their next flow (kill precedes any further `vec_flow`) |
| `vec_flow` / store-addr flow | CallerIfcCL | 1 flow/cycle (`FlowIssueRate`) | LoadUnit s0 row 3 / StoreUnit STA s0 row 2 arbitration slots |

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Bound | Semantics |
|------|---------------------|---------|-------|-----------|
| `accept_vec_uop` | Dispatch router (W1) | the full `VecLSQUop` (Block §3.5(a)) + `(tid, rob_idx, pc, base_addr_operands, is_load)` | ≤ `VLoadPorts`+1 / cycle | Validate the §3.5(a) assertions #1–#4 (**hard raise** on violation); drive the range reservation (§3.1); latch the uop record (§2); loads also allocate the MergeBuffer slot. Returns the allocation echo combinationally. |
| `execute_vec_load` | Issue router (W2) | `(tid, rob_idx, old_vd)` | ≤ `VLoadPorts` / cycle | Start (or re-start after a partial flush-free stall) the load flow loop for the uop (§3.2). `old_vd` (the destination's old value, read as a uop source operand) is forwarded to the MergeBuffer (`old_vd_write`) the same pass. |
| `execute_vec_store` | Issue router (W2) | `(tid, rob_idx)` | ≤ `VStoreAddrPorts` / cycle | Start the store-address flow loop (§3.3). The data half arrives separately at StoreUnit's VStd (E4c). |
| `squash` | Squash fan-out (W13) | `(tid, flushed_rob_idx_set)` | 1 call | Stop flow loops and free flow-loop state of every uop whose `rob_idx` is flushed (§3.5). Range cancel itself is VLQ/VSQ's (W13 orders 1–2); the MergeBuffer slot free is MergeBuffer's own squash port (MergeBuffer §1). |

### 1.2 CallerIfcCL outputs

| Signal | Consumer | Payload | When |
|--------|----------|---------|------|
| `vec_flow` | LoadUnit (LoadUnit §1.1) | the load uop fields (incl. `ss_dep`, `sq_snap` per flow) + `vec_replay{elem_idx, mb_index, elem_idx_inside_vd, vec_active, mask}` (the `whole_chunk` bit is retired — the slice flows are ordinary passes, Q-10 §8.4) | ≤ `FlowIssueRate`/cycle during an active load flow loop |
| store-addr flow bundle | StoreUnit STA s0 (priority 2; StoreUnit §1.0) | `(tid, sq_phys_idx = phys_start + flow_idx, vaddr, size = EEW/8, rob_idx, pc, storeSetHit=False)` | ≤ `FlowIssueRate`/cycle during an active store flow loop |
| MergeBuffer `alloc_slot` | MergeBuffer (MergeBuffer §1.1) | `(tid, rob_idx, numLsElem, sew, eew, vma, vta, vl, vstart, vecMode, fof, sext, range_echo(start))` | at `accept_vec_uop` of a **load** — the `mb_index` must exist before any `vec_flow` carries it (V15) |
| MergeBuffer `old_vd_write` | MergeBuffer (MergeBuffer §1.1) | `(tid, mb_index, old_vd)` | at `execute_vec_load` — the undisturbed-byte merge source (MergeBuffer §3.2) |

**Wiring note (normative):** the VLQ `enq_alloc` / VSQ `enq_alloc` ports remain owned by the **parent dispatch router** (VLQ §1 / VSQ §1, W1). VectorLSQ is the router's agent: it computes the range request, the router issues the call, and VectorLSQ consumes + assertion-checks the returned echo against `lsqIdxStart/lsqIdxEnd` (§3.1 #2). No second physical allocation port exists.

### 1.3 Combinational reads

| Read | Provider | Use |
|------|----------|-----|
| `phys_enq_ptr` | VSQ (VSQ §1.2) | `flow_map` construction: flow `k` ↦ `sq_phys_idx = phys_start + k` (the VSQ reservation echo) |

## 2. Internal State and the Flow Count (normative)

| Variable | Shape | Written when | Function |
|----------|-------|--------------|----------|
| `uops[rob_idx]` | FF record `{valid, is_load, vecMode, numLsElem, sew, eew, nf, stride, vl, vstart, vma, vta, base, range_echo(start,end), mb_index? (load), phys_start? (store), flow_cursor, flow_done bitmap}` | `accept_vec_uop` latch; flow loop advances `flow_cursor`/`flow_done`; `squash`/completion frees | Per-uop flow-loop state (one per in-flight vector uop). |
| `pending_*` | Layer-1 regs | interface calls | Standard callee buffering. |

**Flow count (`GenRealFlowNum` equivalent — the §3.5(a) #1 formula):**

| `vecMode` | `flowNum(uop)` | Notes |
|-----------|----------------|-------|
| `UNIT_STRIDE` (per-element) | `VLEN / EEW` | one VLEN-sized chunk per uop; EEW = element width |
| `UNIT_STRIDE_WHOLE` | `VLENB / 8` | the aligned whole-chunk uop — `VLENB/8` flows of 8 B each at `base + 8·slice` (Q-10 unified ≤64-bit-flow rule, response §8.4; load-only, §4 #5) |
| `STRIDED` | `VLEN / EEW` | address varies, count same |
| `INDEXED` | `VLEN / EEW` | count follows the **data** element width |
| `SEGMENT(nf)` | `(nf+1) × (VLEN / EEW)` | enumerate `(field, elem)` pairs, field-fastest (§3.4) |

In all modes the uop's **participating** flows are further capped by `vl`-derived participation: element indices `∈ [vstart, vl)` participate; `< vstart` are skipped (§4 #3, destination preserved); `≥ vl` are tail (§4 #3, `vta` policy at merge). `numLsElem` counts **all** flows of the uop regardless of participation — masked-off/skipped flows **occupy entries but issue no access** (I1 range arithmetic stays mask-independent).

## 3. Functionalities

### 3.1 Dispatch accept (E4a; parent §3 #2)

1. **Contract assertions (Block §3.5(a) #1–#4 — hard raise):** `numLsElem == flowNum(uop)` per the §2 table; `lsqIdxEnd − lsqIdxStart == numLsElem` and the actually-allocated range equals the echo; consecutive `uopIdx`/non-overlapping ranges per instruction; `vstart ≤ vl ≤ VLMAX`.
2. **Reservation:** compute the range request; the parent router issues VLQ `enq_alloc` (loads — `numLsElem` consecutive entries) / VSQ `enq_alloc` (stores — one virtual entry, `req_num = numLsElem`) (§1.2 wiring note). On NACK the uop is not latched and the router back-pressures dispatch (all-or-nothing, I1).
3. **Latch** `uops[rob_idx]`; for a load, `alloc_slot` at the MergeBuffer the same pass (the returned `mb_index` joins the uop record); for a store, build the `flow_map` (`flow k ↦ phys_start + k`, §1.3) — it travels with the uop to the VStd trigger (E4c).
4. A store uop's VSQ reservation covers **all** flows including masked-off/skipped ones (their PSQ slots are born `vec_inactive` — PSQ §2); a load uop's VLQ range likewise (VLQ marks them with the whole range at completion, §4 #2).

### 3.2 Load flow loop (`execute_vec_load`, W2)

1. Latch the start; then `FlowIssueRate = 1` flow per cycle, `flow_cursor` ascending. Multi-uop arbitration when several loops are active: **oldest `rob_idx` first** (strict program-order priority — assumed decision, §5).
2. Per participating flow: compute the address (§3.4 by mode) and emit `vec_flow` to LoadUnit with `vec_active = mask[elem_idx]`, the flow's own `lq_idx = range_start + flow_idx`, `sq_snap` from the uop's dispatch snapshot, and the uop's `ss_dep` (the StoreSet prediction applies to vector loads unchanged — scalar PC semantics).
3. **Skipped/masked-off flows issue no access** (§2): the cursor advances past them without a `vec_flow` call (their completion arrives via the whole-range mark, §4).
4. A flow that fails in the pipeline replays through the LRQ **without VectorLSQ involvement** (§5) — the uop record does not track per-flow replays; it only awaits MergeBuffer completion.

### 3.3 Store-address flow loop (`execute_vec_store`, W2)

1. Same loop mechanics as §3.2 (cursor, `FlowIssueRate`, oldest-first).
2. Per participating flow: emit the store-addr bundle to StoreUnit STA s0 (priority 2) with `sq_phys_idx = phys_start + flow_idx`, the §3.4 address, `size = EEW/8`, and `storeSetHit = False` — **vector stores carry no MDP** (§5); the per-flow RAW query still runs (StoreUnit §3.2, safety). StoreSetCL treats the `storeSetHit=False` `updateLFST` as wakeup-only (StoreSetCL §3.3 #3).
3. Masked-off/skipped flows: no bundle (slots born `vec_inactive`; VStd delivers nothing for them — StoreUnit §3.5 #2).
4. A flow whose STA nacks (TLB miss) re-issues from the IQ (StoreUnit §3.2 #3 — there is no store replay queue); VectorLSQ's loop is **done** once all bundles are emitted — re-issue re-enters StoreUnit directly with the same `sq_phys_idx` (the flow map is re-derivable from the uop payload; the uop record may be freed at loop end).

### 3.4 Addressing modes (V8) — flow `k` ↦ address

| Mode | Address of flow `k` (element `e = k`, or pair `(f, e)` with `f = k mod (nf+1)`, `e = k div (nf+1)`) |
|------|---------------------------------------------------|
| `UNIT_STRIDE` | `base + e × (EEW/8)` |
| `UNIT_STRIDE_WHOLE` | `base + 8 × slice` for `slice ∈ [0, VLENB/8)` (each flow is one 8 B aligned slice — load-only, §4 #5; Q-10 ruling §8.4) |
| `STRIDED` | `base + e × stride` (`stride` signed byte stride from the payload) |
| `INDEXED` | `base + index_operand[e]` (index element of the uop's index width; the index vector value arrives with the uop's address operands) |
| `SEGMENT(nf)` | `base + (e × (nf+1) + f) × (EEW/8)` — field-fastest: one element's `nf+1` fields are memory-contiguous |

`elem_idx_inside_vd` (the MergeBuffer byte key) = `e × (EEW/8)` for element modes; each whole-chunk slice flow keys its own 8 B range (`8 × slice … 8 × slice + 7`); segment flows key `(f, e)` to the destination field offset per the register layout (MergeBuffer §2).

### 3.5 Squash (W13)

1. For every uop record whose `rob_idx` is in the flushed set: stop the flow loop immediately — no further `vec_flow`/bundle from this uop (kill precedes any further flow; LoadUnit/StoreUnit independently filter their in-flight passes, LoadUnit §3.4 row 1 / StoreUnit §3.9).
2. Free the uop record. The VLQ/VSQ range cancel (W13 orders 1–2) and the MergeBuffer slot free (MergeBuffer §1 squash port) are those blocks' own actions — this block neither double-cancels nor holds state for a flushed uop.

### 3.6 Per-uop completion (loads — observational only here)

VectorLSQ does **not** complete uops: the MergeBuffer observes all participating flows' bytes (its per-element bitmap), applies mask/`vstart`/tail policy, fires the ONE `create_vec_load` (E4b) and VLQ `mark_range_committed` (W5, VLQ §3.2). Store uops complete drain-side (PSQ §3.4/§3.5). This block's only completion duty is freeing the uop record when its flow loop ends (§3.2 #4 / §3.3 #4).

## 4. Ordering and Policy Rules (normative)

1. **Entry-vs-access asymmetry:** `numLsElem` entries are reserved for ALL flows (mask-independent, I1); accesses are issued only for participating, mask-active flows. Masked-off flows **occupy entries, issue no access, write nothing** (spec-set card 13/14 pin).
2. **Load completion is whole-range:** no flow calls `mark_committed` (LoadUnit §3.7); the MergeBuffer's `mark_range_committed` is the single completion edge (VLQ §3.2 atomicity).
3. **`vstart`:** elements `< vstart` never access memory and never write the destination (preserved — NOT agnostic); they are participation-skipped, not tail.
4. **Tail:** elements `≥ vl` never access memory; their destination treatment (`vta`: agnostic-1s vs undisturbed) is a **MergeBuffer** writeback-policy matter (MergeBuffer §3) — VectorLSQ only reports participation correctly.
5. **Whole-chunk is load-only:** `UNIT_STRIDE_WHOLE` never appears on the store path. (Under the Q-10 unified ≤64-bit-flow rule the original V12 bound no longer forbids it, but a whole-chunk store is exactly the flow sequence of an `EEW = 8` unit-stride store — no separate mode is warranted; rename must not emit it for stores — assertion at §3.1 #1.)
6. **Flow-order freedom:** flows of one uop may complete out of order (different pipeline fates/replays); only the MergeBuffer's bitmap defines uop completion. The `FlowIssueRate` serialization is an issue-side pacing knob, not an ordering guarantee.

## 5. Simplifications and Explicitly Out of Scope

- **`vecReplay` interlock (V15) — this block is NOT in the replay path:** a failing flow is enqueued by LoadUnit s3 → LRQ (W6) carrying the `vec_replay` identity born here; reissue rides `reissue_out` → LoadUnit directly (LRQ §3.1); completion lands in the **same** `mb_index` slot (MergeBuffer §1). VectorLSQ neither re-issues nor re-computes a replayed flow; its uop record outlives the flows only as a completion anchor (§3.6).
- **No MDP for vector stores** (`storeSetHit=False` on every store flow, §3.3 #2): StoreSet is a scalar-PC structure; vector store→load ordering safety is carried by the per-flow RAW query, not prediction. Recorded as a deliberate simplification vs a per-element MDP.
- **Oldest-first multi-uop flow arbitration** (§3.2 #1) is an assumed decision (any starvation-free order is conformant; program-order is the simplest).
- **No `HybridUnit`** (XS's fused scalar/vector unit) — scalar and vector pipelines stay separate; **`isLastElem` is not modeled** (XS leaves it `DontCare` — spec-set card 13: do not copy).
- The vector register file reads (store `vs_value`; load `old_vd`) are **not here**: the `vs_value` arrives with the E4c `execute_store_data` trigger (ReadOperand path); this block only produced the `flow_map` at dispatch.
- Out of scope: decode/rename splitting (V9), D-Cache/TLB internals, LMUL > 1 register grouping mechanics (rename's), fault-first **address** suppression subtleties beyond V16's MergeBuffer contract (MergeBuffer §4), per-flow register scoreboarding.

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_VectorLSQ/`

| File | Obligation |
|------|-----------|
| `test_mode_unit_stride.py` | Per-element addresses `base + e·(EEW/8)`; whole-chunk uop = exactly `VLENB/8` 8 B slice flows at `base + 8·slice`, load-only (store whole-chunk rejected at accept) |
| `test_mode_strided.py` | Signed stride arithmetic incl. negative strides; count `VLEN/EEW` |
| `test_mode_indexed.py` | Per-element index operand addressing; index-width vs data-width combinations |
| `test_mode_segment.py` | `nf ∈ 0..7`; field-fastest enumeration; address `base + (e·(nf+1)+f)·(EEW/8)`; flowNum `(nf+1)·(VLEN/EEW)` |
| `test_flow_count_table.py` | The §2 table across (VLEN, EEW, LMUL, nf) from Block §2 configs; no bare constants (I2 grep audit) |
| `test_range_alloc_contract.py` | §3.5(a) assertions #1–#4 hard-raise on crafted bad echoes; all-or-nothing NACK leaves no state (I1); store `flow_map` = `phys_start + k`; load `mb_index` allocated before any `vec_flow` |
| `test_flow_loop.py` | `FlowIssueRate` pacing; oldest-first multi-uop arbitration; cursor skips masked-off/`vstart`-skipped flows with **no** `vec_flow`/bundle emitted |
| `test_squash.py` | Mid-loop squash stops flows before the next cycle; uop record freed; no double-cancel against VLQ/VSQ; a replayed-then-squashed flow leaves no VectorLSQ state |
| `test_vec_replay_birth.py` | `vec_replay` fields on the emitted `vec_flow` are well-formed and unique per flow (`elem_idx`, `mb_index`, `elem_idx_inside_vd`, `vec_active`, `mask`) — the identity LRQ must preserve (LRQ §2) |

## 7. v1 Delta (what this retires)

Entirely new — v1 has no vector memory path (no vector LSQ, no flows, no merge buffer, no VStd). Nothing is retired; everything here is additive against the v1 scalar surface. The scalar `insert_load`/`insert_store` path (no `VecLSQUop` payload) bypasses this block entirely.

## 8. Open Items

None.
