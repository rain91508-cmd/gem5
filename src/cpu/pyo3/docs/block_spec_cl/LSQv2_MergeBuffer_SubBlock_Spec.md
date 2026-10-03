# LSQv2_MergeBuffer — the vector gather stage (V7/V15/V16) — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §1 (merge-buffer slot definition), §2 (`MergeBufferSize`, `MaxFlowNum`), §3.5(b) (`vldout` channel), §6.4 (vector walk #3–#4)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W5/W13
> **Consumes:** VectorLSQ (`alloc_slot` + `old_vd_write`), LoadUnit s3 (`flow_data` / `flow_fault`), squash fan-out (W13)
> **Produces:** `create_vec_load` (E4b, ONE per uop), VLQ `mark_range_committed` (W5)
> **Behavioral reference:** XS `VlMergeBuffer` + the Mgu merge stage (XS spec §5.4 vector slice) — the per-element bitmap is the load-bearing structure (plan-set §1: "the main reason the merge buffer is a real structure rather than a counter")
> **v1 reference:** none — v1 has zero vector memory (this spec is entirely new)
> **Implementation:** `pymtl3/o3/lsq_v2/merge_buffer_cl.py`
> **Decisions carried:** V7 (single per-uop merge buffer), V15 (mask/`vta`/`vstart` all in), V16 (full first-fault — partial success inside the buffer), E4b, ADR 0033 §10 (completion-signal shape)

The MergeBuffer is the gather stage of the vector load path: **one slot per in-flight vector load uop** (V7), holding up to `MaxFlowNum` flow records plus a **per-element valid bitmap**. Flows arrive from the LoadUnit in any order and land by `(mb_index, elem_idx_inside_vd)`; when every participating element has arrived (or a fault truncates the uop, V16), the slot performs the Mgu-equivalent assembly — mask (`vma`), tail (`vta`), `vstart`, EEW→SEW extension — against the delivered old destination value, and fires exactly **ONE** whole-register `create_vec_load` (E4b) plus the VLQ `mark_range_committed` edge (W5). One sentence: **many flows in, one register out — and the bitmap, not a counter, defines "done".**

## 0. Inherited Frozen Decisions (no re-litigation)

- **V7:** a **single shared** per-uop merge structure (no `VlMergeBufferSize`/`VsMergeBufferSize` split — stores never use it). `MergeBufferSize` = one slot per in-flight vector load uop (Block §2: 16 XS-sized / 8 minimal).
- **V15:** element mask (`vma`), tail policy (`vta`), and `vstart` are all **in** scope and are assembly-time concerns (§3.2).
- **V16:** full first-fault (unit-stride fault-only-first) — **partial success**: elements before the faulting one commit, `vl` truncates, element-0 faults trap (§4). Vector exceptions must NOT reuse the scalar whole-instruction-fault path (plan-set §1 risk 1c).
- **E4b:** exactly one `create_vec_load(seqnum, tid, dest_vec_reg, data, squashed=False, fault_info=None)` per uop, with `fu_real_complete` + the vector-scoreboard ready-bit in the same cycle (ADR 0033 §10 shape); the PhysRegFile value write stays with WriteBack at N+1. **V16 addendum:** the completion carries a `vl_new` sideband (`None` unless a first-fault truncation fired — §4; Block §3.5(b) signature addendum, recorded at #22).
- **V15-identity:** the slot is allocated at dispatch (`mb_index` born before any `vec_flow` carries it — VectorLSQ §1.2) and released **only** by whole-uop completion or squash — a replaying flow always finds its slot (LRQ §3.1).
- **I5/I6:** ≤ 1 call per interface per cycle; det=1. Slot holds `MaxFlowNum` flow records (Block §2).

## 1. Interfaces

All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and apply in this block's `@update_once`; slot state commits at `@update_ff`.

### 1.0 Contract (normative)

| Port | Kind | Timing | Why |
|------|------|--------|-----|
| `alloc_slot` | CalleeIfcCL, combinational return | dispatch (VectorLSQ `accept_vec_uop` pass) | `mb_index` must join the uop record the same cycle (V15 identity); part of the all-or-nothing reservation (I1) |
| `flow_data` / `flow_fault` | CalleeIfcCL | LoadUnit s3 of a completing/faulting vector flow | one per flow completion; out-of-order by construction (§3.1) |
| `create_vec_load` | CallerIfcCL | the completion pass | E4b — one per uop, never two |
| `mark_range_committed` | CallerIfcCL (W5) | same completion pass | VLQ whole-range atomic mark (VLQ §3.2) |

### 1.1 CalleeIfcCL

| Port | Caller | Payload | Bound | Semantics |
|------|--------|---------|-------|-----------|
| `alloc_slot` | VectorLSQ (VectorLSQ §1.2) | `(tid, rob_idx, numLsElem, sew, eew, vma, vta, vl, vstart, vecMode, fof, sext, range_echo(start))` | ≤ `VLoadPorts` | Reserve a slot; return `(ok, mb_index)` **combinationally**. On `¬ok` (no free slot) the whole dispatch reservation NACKs — the MB slot is part of the I1 all-or-nothing reservation. |
| `old_vd_write` | VectorLSQ (VectorLSQ §1.2; value rides `execute_vec_load`, W2) | `(tid, mb_index, old_vd[VLENB bytes])` | 1 call | The old destination register value (read as a uop source operand at issue) — the undisturbed-byte source for the §3.2 assembly. Must arrive before completion; a masked/tail-undisturbed completion with no `old_vd` yet **waits** (§3.2 #4). |
| `flow_data` | LoadUnit s3 (LoadUnit §3.7) | `(mb_index, rob_idx, elem_idx_inside_vd, mask, data)` | ≤ LoadPorts vector flows | One flow's bytes landed (§3.1). `rob_idx` filters stale arrivals (§3.1 #3). |
| `flow_fault` | LoadUnit s3 (LoadUnit §3.7) | `(mb_index, rob_idx, elem_idx_inside_vd, fault_info)` | ≤ LoadPorts vector flows | One flow faulted (§4, V16). |
| `squash` | Squash fan-out (W13) | `(tid, flushed_rob_idx_set)` | 1 call | Free slots of flushed uops (§3.3). |

### 1.2 CallerIfcCL outputs

| Signal | Consumer | Payload | When |
|--------|----------|---------|------|
| `create_vec_load` | `lsq_execute_resp` (E4b) | `(seqnum, tid, dest_vec_reg, data, fault_info=None, vl_new=None)` + `fu_real_complete` + vector scoreboard set | The completion pass (§3.2/§4). `vl_new` is the V16 truncation echo (`None` on normal completion; Block §3.5(b) addendum — #22 editorial). |
| VLQ `mark_range_committed` | VLQ (W5) | `(tid, start, num, rob_idx)` | Same completion pass — the single whole-range completion edge (VLQ §3.2; LoadUnit flows never mark individually). |
| `mb_free_count` | dispatch router (W1 admission) | free slot count | Combinational read for the I1 admission check. |

## 2. Slot State

| Field | Reset | Written when | Function |
|-------|-------|--------------|----------|
| `valid`, `tid`, `rob_idx` | invalid | `alloc_slot` / completion / `squash` | Slot identity; `rob_idx` is the stale-arrival filter key. |
| `numLsElem, sew, eew, vma, vta, vl, vstart, vecMode, fof, sext` | — | `alloc_slot` (only) | Uop shape + assembly policy. |
| `range_start` | — | `alloc_slot` (only) | VLQ range echo for `mark_range_committed(start, numLsElem, rob_idx)`. |
| `old_vd[VLENB]` | — | `old_vd_write` (only) | Undisturbed-byte source. |
| `has_old_vd` | False | `old_vd_write` | Assembly precondition (§3.2 #4). |
| `data_bytes[VLENB]` | — | `flow_data` | The gather array (byte-addressed by `elem_idx_inside_vd`). |
| `elem_valid[MaxFlowNum]` | 0 | `flow_data` | **Per-element valid bitmap** — the completion definition (V16). |
| `fault_info`, `fault_elem`, `has_fault` | none/0/False | `flow_fault` (min-element wins, §4 #2) | First-fault record. |
| `done` | False | completion pass | Exactly-once guard for `create_vec_load`. |

**Participation (normative):** element `e` **participates** iff `vstart ≤ e < vl` AND its `vec_active` (mask) — the latter is known per flow from the uop mask (carried on the uop record via VectorLSQ; masked-off elements are born not-pending: they occupy VLQ entries but never arrive here — VectorLSQ §4 #1). Elements `< vstart` and `≥ vl` never arrive either; they are assembly-policy cases, not pending elements.

## 3. Functionalities

### 3.1 Flow arrival (`flow_data`)

1. **Stale filter:** drop the arrival unless `slots[mb_index].valid ∧ rob_idx == slots[mb_index].rob_idx` (the slot completed/freed underneath an in-flight flow — §4 #5 / §3.3; LoadUnit's kill discipline already prevents post-squash arrivals, so this window is the non-fof fault discard only).
2. Write `data_bytes` at `elem_idx_inside_vd` over the arrival's own byte range (flow size = `EEW/8` bytes for element modes; a whole-chunk slice flow writes its 8 B range — the former spliced-fragment special case is retired, Q-10 §8.4) and set `elem_valid[e]` (`e = elem_idx_inside_vd / (EEW/8)`; a slice flow sets the bits of the elements its range covers).
3. Duplicate arrival to an already-valid element is a hard error (LRQ's no-double-enqueue makes it impossible — defensive assert).
4. Re-evaluate completion (§3.2) after every arrival.

### 3.2 Completion → ONE `vldout` (Mgu-equivalent assembly)

1. **Completion condition** (re-evaluated per arrival): `has_fault ?` per §4 : every participating element valid.
2. **Assembly** (one pass, VLEN bits out): per element `e`:
   - `e < vstart` → **preserved** (`old_vd` bytes — `vstart` is never agnostic, RVV rule);
   - participating → gathered bytes, extended `EEW → SEW` per `sext` (zero/sign; moot when `EEW == SEW`);
   - masked-off (`vec_active = 0`, within `[vstart, vl)`) → `vma ? all-ones : old_vd`;
   - tail (`e ≥ vl_eff`) → `vta ? all-ones : old_vd` (`vl_eff` per §4 on truncation, else `vl`).
3. **Fire, one pass:** `create_vec_load(..., data, fault_info=None, vl_new)` + `fu_real_complete` + scoreboard set (E4b/ADR 0033) **and** VLQ `mark_range_committed(start, numLsElem, rob_idx)` (W5) — same pass, one edge each; set `done`; free the slot (available for `alloc_slot` from the next cycle).
4. **old_vd precondition:** if any assembly case reads `old_vd` and `has_old_vd` is still False, completion **waits** (the value rides `execute_vec_load`, which precedes any flow's completion by pipeline construction — the wait is a defensive backstop, asserted short in tests).
5. **Completion arbitration:** multiple slots completing same-cycle → oldest `rob_idx` first, `≤ VLoadPorts` `create_vec_load` per cycle; losers re-fire next cycle (they are done — no loss, no re-assembly).

### 3.3 Squash (W13)

Free every slot whose `rob_idx` is flushed (one pass). No `create_vec_load`, no `mark_range_committed` for a squashed uop — its VLQ range dies by `cancel_after` (W13 order 1) and its flows die in the pipeline (LoadUnit §3.4 row 1). A same-cycle flow arrival for a being-squashed slot is dropped by the §3.1 #1 filter.

### 3.4 First-fault (`flow_fault`, V16)

1. Latch the fault: `e = elem_idx_inside_vd / (EEW/8)`; keep the **minimum** faulting element (`fault_elem = min(fault_elem, e)` with its `FaultInfo`) — flows may fault out of order; truncation is at the smallest faulting element regardless of arrival order.
2. **`fof` uop, `fault_elem == e0`** (the first participating element, `e0 = vstart` after participation): **trap** — complete with `create_vec_load(fault_info, vl_new=None)`; no data write; gathered bytes discarded.
3. **`fof` uop, `fault_elem > e0`:** **partial success** — `vl_eff := fault_elem`; the completion condition becomes "every participating element `< fault_elem` valid" (elements `≥ fault_elem` become don't-care; their late arrivals are dropped by #5); assembly runs per §3.2 with `vl := vl_eff`; fire with `vl_new = fault_elem` (the `vl` truncation echo).
4. **Non-`fof` uop:** any fault → whole-uop fault completion (trap, as #2) as soon as the minimum fault arrives — earlier gathered bytes discarded; later arrivals dropped by #5.
5. **Post-fault-completion arrivals:** the slot frees at the fault completion; late flow arrivals for the freed/reallocated slot fail the §3.1 #1 `rob_idx` filter (that is what the filter exists for).
6. A faulting flow does **not** set its `elem_valid` bit and does **not** write `data_bytes` (the PA is moot — LoadUnit §3.4 row 2 discipline).

## 4. Timing

| Event | Latency |
|-------|---------|
| `alloc_slot` → `(ok, mb_index)` | combinational return; state at next edge |
| `flow_data` → bitmap visible | same pass applied; completion re-evaluated same pass |
| completion → `create_vec_load` + `mark_range_committed` | one pass (both edges together); register value write at WriteBack N+1 (E4b) |
| `squash` → slot freed | one pass; slot re-allocatable next cycle |
| slot freed → re-allocatable | next cycle (no same-cycle free→alloc of one slot — admission reads FF state) |

## 5. Simplifications and Explicitly Out of Scope

- **`vl_new` sideband:** the `vl` CSR write for a first-fault truncation rides the uop completion machinery; the `create_vec_load` bundle carries it as `vl_new` (Block §3.5(b) addendum — recorded for #22's editorial pass).
- **`sext` source:** the extension rule arrives on the `VecLSQUop` (`sext: bool`; Block §3.5(a) addendum alongside `fof`). Narrowing loads do not exist in RVV; `EEW > SEW` on the load path is a hard assertion at `alloc_slot`.
- **Whole-chunk granularity (retired special case, Q-10 §8.4):** a whole-chunk uop's `VLENB/8` slice flows each write their own 8 B range and set the element bits they cover — per-element precision is now natural at slice granularity (the former "per-element precision NOT modeled" limitation is lifted); `fof` whole-chunk uops truncate at the first faulting **slice's** first element.
- **Register-side MGU micro-architecture is out of scope** (card 14): `old_vd` arrives as a value (source operand, W2); the byte-merge happens **here** (§3.2 — the Mgu-equivalent); PhysRegFile write mechanics stay with WriteBack.
- **No `VlMergeBufferSize`/`VsMergeBufferSize` split** (V7): one shared structure; stores never allocate here.
- Out of scope: multi-`vl` simultaneous completions (> `VLoadPorts` per cycle are queued, §3.2 #5), compress/expand (`vcompress`) register-motion uops (no memory flows — never allocate here), segment-field assembly beyond the VectorLSQ §3.4 keying, performance counters beyond `mb_full` stalls.

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_MergeBuffer/`

| File | Obligation |
|------|-----------|
| `test_ooo_arrival.py` | Out-of-order flow arrival → exactly ONE `create_vec_load`; completion condition is the bitmap, not a counter; duplicate arrival hard-raises |
| `test_mask.py` | Masked-off elements: occupy VLQ entries (VectorLSQ side), never arrive, assemble per `vma` (ones vs `old_vd`) |
| `test_tail.py` | Tail elements per `vta` (ones vs `old_vd`); `vl < VLMAX` cases across modes |
| `test_vstart.py` | Elements `< vstart` always preserved (never agnostic); `vstart > 0` with mask+tail combined |
| `test_first_fault.py` | `fof`: element-`e0` fault → trap, no write, `vl_new=None`; fault at `k > e0` → partial success, `vl_new = k`, trap NOT taken; non-`fof` fault → whole-uop trap; two faults out of order → minimum element wins |
| `test_stale_arrival.py` | Flows in flight when a non-`fof` fault completes: late arrivals dropped by the `rob_idx` filter; slot reallocated to a new uop — stale bytes never land |
| `test_old_vd_merge.py` | Undisturbed cases read `old_vd`; completion waits for `old_vd_write`; agnostic cases ignore it |
| `test_extension.py` | Widening (`EEW < SEW`): zero/sign extension per `sext`; `EEW == SEW` passthrough; `EEW > SEW` hard-raises at alloc |
| `test_whole_chunk.py` | Whole-chunk uop: `VLENB/8` slice flows each set their own element bits (out-of-order slice arrival converges); fault truncates at the first faulting slice's first element (§5 pin) |
| `test_squash.py` | Mid-gather squash frees the slot with no outputs; same-cycle arrival for a being-squashed slot dropped |
| `test_alloc_backpressure.py` | Full buffer → `alloc_slot` NACK → dispatch all-or-nothing holds (I1); freed slot re-allocatable next cycle, not same cycle |

## 7. v1 Delta (what this retires)

Entirely new — v1 has no vector memory path. Nothing is retired. The scalar `create_load` path (LoadUnit §3.4 row 6) is untouched; `create_vec_load` is additive on the frozen `lsq_execute_resp` bundle (E4b, an approved Block §3.5(b) extension).

## 8. Open Items

None.
