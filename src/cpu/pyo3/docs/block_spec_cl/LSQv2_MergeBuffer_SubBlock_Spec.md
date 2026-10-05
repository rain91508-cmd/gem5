# LSQv2_MergeBuffer — the vector gather stage (V7/V15/V16) — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §0 (merge-buffer slot), §2 (`MergeBufferSize`, `MaxFlowNum`, `BytePresentW`, `BankAddrW`), §3.5(b) (`vldout` channel, Q40), §3.6 (`vec_exec_context` — parent-fired, M17; `mb_free_count`), §6.4 (vector walk #2–#4)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows **W2a** (`vec_exec_context`)/W5/W13
> **Consumes:** VectorLSQ (`alloc_slot` — the `mb_index` join), the **parent's W2a row** (`vec_exec_context` — Block §3.6; **not** VectorLSQ, M17), Vector-LDU s3 (cflow return beats / cflow return faults), squash fan-out (W13)
> **Produces:** `create_vec_load` (E4b, ONE per load uop — fired when THAT uop's bitmap fills, Q40), VLQ uop-granular completion mark (W5)
> **Behavioral reference:** XS `VlMergeBuffer` + the Mgu merge stage (XS spec §5.4 vector slice) — the per-element bitmap is the load-bearing structure (plan-set §1: "the main reason the merge buffer is a real structure rather than a counter")
> **v1 reference:** none — v1 has zero vector memory (this spec is entirely new)
> **Implementation:** `pymtl3/o3/lsq_v2/merge_buffer_cl.py`
> **Decisions carried:** V7 (single per-uop merge buffer), V15 (mask/`vta`/`vstart` all in), V16 (full first-fault — partial success inside the buffer), E4b, ADR 0033 §10 (completion-signal shape), **ADR 0043** (§6a MergeBuffer unchanged-in-shape + exec-context, §11 `vec_exec_context` ratified + `mb_free_count` in admission, Q40 per-uop `create_vec_load`) — the authority for every vector/cflow mechanism here

The MergeBuffer is the gather stage of the vector load path: **one slot per in-flight vector load uop** (V7), holding a **per-element byte bitmap** (shape unchanged — ADR 0043 §6a) plus the exec-context state (`mask[VLEN]` + `has_mask`, B-4/Q39). **Cflow return beats arrive in any order and write their bytes via the reverse bank map** (line + bankaddr → element byte); re-issued cflows re-write idempotently; the per-element byte bitmap is unchanged. **A beat carries a byte-KEY SET, not a single contiguous range** (H13): a bank-conflict-split cflow's bytes sit at unrelated element offsets, so the beat carries the set of per-byte keys (line + bankaddr → element byte, one byte per bank per beat) and `elem_valid[e]` is derived from the keyed bytes — never from `elem_idx_inside_vd / (EEW/8)`. When every participating element has arrived (or a fault truncates the uop, V16), the slot performs the Mgu-equivalent assembly — mask (`vma`), tail (`vta`), `vstart`, EEW→SEW extension — against the delivered old destination value, and fires exactly **ONE `create_vec_load` per uop** (E4b) — **for uop k when uop k's bitmap fills, not the whole instruction's** (Q40) — plus the VLQ uop-granular completion mark (W5). One sentence: **many cflows in, one register out per uop — and the bitmap, not a counter, defines "done".**

## 0. Inherited Frozen Decisions (no re-litigation)

- **V7:** a **single shared** per-uop merge structure (no `VlMergeBufferSize`/`VsMergeBufferSize` split — stores never use it). `MergeBufferSize` = one slot per in-flight vector load uop (Block §2: 16 XS-sized / 8 minimal; bound ≥ 8 = uopNum_max, Block §2.6).
- **V15:** element mask (`vma`), tail policy (`vta`), and `vstart` are all **in** scope and are assembly-time concerns (§3.2).
- **V16:** full first-fault (unit-stride fault-only-first) — **partial success**: elements before the faulting one commit, `vl` truncates, element-0 faults trap (§4). Vector exceptions must NOT reuse the scalar whole-instruction-fault path (plan-set §1 risk 1c).
- **E4b + Q40 (per-uop `create_vec_load`):** exactly one `create_vec_load(seqnum, tid, dest_vec_reg, data, squashed=False, fault_info=None, vl_new=None)` per uop — **fired when THAT uop's bitmap fills** (Q40; required by R1-load: the head commits uop k's register while younger siblings still gather), with `fu_real_complete` + the **per-uop-destination** vector-scoreboard ready-bit in the same cycle (ADR 0033 §10 shape); the PhysRegFile value write stays with WriteBack at N+1. A consumer of `vd+k` issues as soon as uop k's write lands. vstart-resume: uops fully below `vstart` re-issue `create_vec_load` with no-access semantics (§3.5). **V16 addendum:** the completion carries a `vl_new` sideband (`None` unless a first-fault truncation fired — §4; Block §3.5(b) signature, recorded at #22).
- **B-4/Q39 (exec-context, ratified — ADR 0043 §11; producer M17):** the slot gains `mask[VLEN]` + `has_mask`; the mask and `old_vd` reach the MergeBuffer via the **`vec_exec_context(tid, mb_index, vma_mask[VLEN], old_vd[VLEN])`** call — generalizing the former `old_vd_write`; **never the dispatch payload** (Q-2: a dispatch-time register value is unreadable). Completion counts elements in `[vstart, min(vl, vl_eff)) ∩ mask`. **ONE producer (M17):** the call is fired by the **parent's W2a row** on the `execute_vec_load` edge (LSQParentCL §1.2 W2a, Block §3.6) — **not** by VectorLSQ (its §1.2 now states this explicitly) and not by LoadUnit (its §1.1 reference is to the parent's call, not a second one).
- **B-5 (`dest_vec_reg` on the slot):** `dest_vec_reg` rides the `alloc_slot` payload; **`reg_offset` is retired by construction** — one uop writes exactly one VLEN register.
- **V15-identity:** the slot is allocated at dispatch (`mb_index` born before any cflow carries it — VectorLSQ §1.2; `mb_free_count` is part of the load admission conjunction, Q38 — a load uop reserves its VLQ entry AND its MB slot at dispatch) and released **only** by whole-uop completion or squash — a replaying cflow always finds its slot (LRQ §3.1).
- **ADR 0043 §6a (shape unchanged):** per-uop slot, per-element byte bitmap; cflow return beats write their bytes via the reverse bank map; re-issued cflows re-write idempotently; the exec-context call rides the uop-level execute call.
- **I5/I6:** ≤ 1 call per interface per cycle; det=1.

## 1. Interfaces

All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and apply in this block's `@update_once`; slot state commits at `@update_ff`.

### 1.0 Contract (normative)

| Port | Kind | Timing | Why |
|------|------|--------|-----|
| `alloc_slot` | CalleeIfcCL, combinational return | dispatch (VectorLSQ `accept_vec_uop` pass) | `mb_index` must join the uop record the same cycle (V15 identity); part of the all-or-nothing load admission (I1 + `mb_free_count`, Q38) |
| `vec_exec_context` | CalleeIfcCL | with `execute_vec_load` (W2) — **fired by the parent's W2a row (M17)** | the mask + `old_vd` are issue-time register reads (Q-2); the exec-context precondition must be satisfiable before any cflow completes |
| cflow return beat / cflow return fault | CalleeIfcCL | Vector-LDU s3 of a completing/faulting cflow | one per cflow completion; out-of-order by construction (§3.1) |
| `create_vec_load` | CallerIfcCL | the completion pass | E4b — one per uop, never two; per-uop timing (Q40) |
| VLQ uop completion mark | CallerIfcCL (W5) | same completion pass | the uop-granular completion edge (VLQ §3; one per-uop entry) |

### 1.1 CalleeIfcCL

| Port | Caller | Payload | Bound | Semantics |
|------|--------|---------|-------|-----------|
| `alloc_slot` | VectorLSQ (VectorLSQ §1.2) | `(tid, rob_idx, dest_vec_reg, nsLsElem, sew, eew, vma, vta, vl, vstart, vecMode, fof, sext, entry_id)` | ≤ `VLoadPorts` | Reserve a slot; return `(ok, mb_index)` **combinationally**. On `¬ok` (no free slot) the whole dispatch reservation NACKs — the MB slot is part of the I1 all-or-nothing admission (Q38: a load uop reserves its VLQ entry AND its MB slot at dispatch). `dest_vec_reg` latches on the slot (B-5). `entry_id` = the uop's VLQ entry (`lq_idx`) — already uop-unique, so the slot identity (`mb_index`) plus `entry_id` names the uop without a separate `uop_idx` on this payload (the VectorLSQ record key is `uop_id = (entry_id, uop_idx)`, VectorLSQ §0). |
| `vec_exec_context` | **Parent W2a row** (LSQParentCL §1.2 W2a; fired on the `execute_vec_load` edge) — **M17: ONE producer** | `(tid, mb_index, vma_mask[VLEN], old_vd[VLEN])` | 1 call | The exec-context write (B-4/Q39): latches `mask`/`has_mask` + `old_vd` on the slot. Must arrive before completion; an assembly case needing the context with `has_exec_context` still False **waits** (§3.2 #4). Generalizes the former `old_vd_write` (mask rides the same call — a dispatch-time mask is unreadable, Q-2). **Not fired by VectorLSQ** (its §1.2 states the same); the exact delivery wiring (the parent's call into this callee) is the parent's row. |
| cflow return beat | Vector-LDU s3 (LoadUnit §3.7-class; LoadUnit §3.1a #4) | `(mb_index, rob_idx, byte-key set from the reverse bank map, data)` — the beat's bytes **pre-scattered by the reverse bank map**, carried as a **set of per-byte keys** (line + bankaddr → element byte), **not** a single contiguous element range (H13) | ≤ LoadPorts vector cflows | One cflow's bytes landed (§3.1). `rob_idx` filters stale arrivals (§3.1 #3). **`elem_valid[e]` derives from the keyed bytes** — each key names the element whose byte it is; a **bank-conflict-split cflow legitimately carries keys at unrelated element offsets**. **Idempotent re-write:** a re-issued cflow's beat re-writes the same bytes — a duplicate write to an already-valid element is legal and value-identical (re-issue re-reads nothing — Block §3.5(a)), asserted value-equal in tests. |
| cflow return fault | Vector-LDU s3 (LoadUnit §3.1a; the LoadUnit return-fault channel) | `(mb_index, rob_idx, faulting byte-key set / faulting element set, fault_info)` | ≤ LoadPorts vector cflows | One cflow faulted (§3.4, V16). **Naming (M20):** this is the live signal; the pre-Gate-2 names `flow_fault` (LoadUnit's signal name) and `flow_data` denote **this** channel and the cflow return beat above — they are historical spellings, not a second interface (§7). |
| `squash` | Squash fan-out (W13) | `(tid, flushed_rob_idx_set)` | 1 call | Free slots of flushed uops (§3.3) — whole-slot (uop-granular). |

### 1.2 CallerIfcCL outputs

| Signal | Consumer | Payload | When |
|--------|----------|---------|------|
| `create_vec_load` | `lsq_execute_resp` (E4b) | `(seqnum, tid, dest_vec_reg, data, fault_info=None, vl_new=None)` + `fu_real_complete` + the **per-uop-destination** vector-scoreboard set (Q40) | The completion pass (§3.2/§4), **when THAT uop's bitmap fills** (Q40 — not the whole instruction's). `vl_new` is the V16 truncation echo (`None` on normal completion; Block §3.5(b) — #22 editorial). `dest_vec_reg` from the slot (B-5; `reg_offset` retired by construction). |
| VLQ uop completion mark | VLQ (W5) — via the parent W5 row | **`(tid, [(lq_idx, rob_idx)])`** — one `(entry id, flush filter)` pair per completing uop (VLQ §1.1 `mark_committed(tid, marks: [(lq_idx, rob_idx)])`; C1-6/M16) | Same completion pass — the single completion edge for the uop's ONE VLQ entry (VLQ §3; per-uop allocation, ADR 0043 §6a). The slot's `entry_id` **is** the `lq_idx`; the `rob_idx` rides along as the flush filter. **The prior `(tid, rob_idx)` payload is struck** — it cannot name which sibling uop to mark under D-1=B (siblings share `rob_idx`), and the datum (`entry_id` = the VLQ entry) was already on the slot (§2). |
| `mb_free_count` | parent status publication table (Block §3.6) → dispatch admission (W1) | free slot count | Combinational read; part of the load admission conjunction (Q38). |

## 2. Slot State

| Field | Reset | Written when | Function |
|-------|-------|--------------|----------|
| `valid`, `tid`, `rob_idx` | invalid | `alloc_slot` / completion / `squash` | Slot identity; `rob_idx` is the stale-arrival filter key. |
| `dest_vec_reg` | — | `alloc_slot` (only) | The uop's destination register (B-5) — rides the completion (`create_vec_load`); one uop writes exactly one VLEN register (`reg_offset` retired by construction). |
| `nsLsElem, sew, eew, vma, vta, vl, vstart, vecMode, fof, sext, entry_id` | — | `alloc_slot` (only) | Uop shape + assembly policy; `entry_id` = the VLQ entry (the uop-granular mark target, W5). |
| `old_vd[VLEN]` | — | `vec_exec_context` (only) | Undisturbed-byte source. |
| `mask[VLEN]` + `has_mask` | 0 / False | `vec_exec_context` (only) | The exec-context mask (B-4/Q39) — the participation test's mask source (never the dispatch payload, Q-2). **`mask[e]` = 1 ⟺ element `e` is mask-active** (per-element bit, `e ∈ [0, VLEN/EEW)` of the slot's EEW; RVV `vma_mask`, block §3.5(a)). It is the **single** mask carrier into this block: it is why the old beat-field `mask` (Q1 nit) is gone — the per-beat `mask` was never defined and had no producer; participation is `mask[e]` ∧ the `[vstart, min(vl, vl_eff))` window and is evaluated **locally** at completion, not carried per beat. |
| `has_exec_context` | False | `vec_exec_context` | Assembly precondition (§3.2 #4) — **generalizes `has_old_vd`**: the mask and `old_vd` arrive as one context. |
| `data_bytes[VLENB]` | — | cflow return beat | The gather array (byte-addressed by the beat's **byte-key set**; the beat's bytes arrive reverse-bank-mapped). |
| `elem_valid[MaxFlowNum]` | 0 | cflow return beat | **Per-element valid bitmap** — the completion definition (V16); re-issued beats re-write idempotently (value-identical). **Set from the beat's keyed bytes** (`e = element_of(key)`), **not** from `elem_idx_inside_vd / (EEW/8)` — a bank-conflict-split cflow's keys lie at unrelated element offsets (H13). |
| `fault_info`, `fault_elem`, `has_fault` | none/0/False | cflow return fault (min-element wins, §4 #2) | First-fault record. |
| `done` | False | completion pass | Exactly-once guard for `create_vec_load`. |

**Participation (normative):** element `e` **participates** iff `vstart ≤ e < min(vl, vl_eff)` AND `mask[e]` — the mask is the exec-context mask (B-4/Q39; masked-off elements are **born not-pending and allocate nothing** — no cflow, no LRQ entry — VectorLSQ §4 #1; their bytes come from the assembly rule below, never from memory). Elements `< vstart` and `≥ vl` never arrive either; they are assembly-policy cases, not pending elements. (This generalizes the former per-flow `vec_active` knowledge — under cflow formation the mask is applied at the Vector-LDU, and the slot holds its own copy via the exec-context.)

## 3. Functionalities

### 3.1 Cflow return beat arrival

1. **Stale filter:** drop the arrival unless `slots[mb_index].valid ∧ rob_idx == slots[mb_index].rob_idx` (the slot completed/freed underneath an in-flight cflow — §4 #5 / §3.3; the Vector-LDU kill discipline already prevents post-squash arrivals, so this window is the non-fof fault discard only).
2. **Byte-key write (H13 — the beat carries a key set, not a range):** for each key in the beat's **byte-key set** (`line + bankaddr → element byte`, the reverse bank map, up to one byte per dcache bank per beat): write the byte into `data_bytes` at that element's byte offset and **set the corresponding bits of `elem_valid`**. The key names the element (`e = element_of(key)`) — a bank-conflict-split cflow's keys sit at unrelated element offsets, so **`elem_valid` is derived from the keys, never from `elem_idx_inside_vd / (EEW/8)`** and never from a per-beat contiguous byte range. (An element-mode beat whose bytes happen to be contiguous keys exactly its `EEW/8` bytes; a whole-chunk slice beat keys its 8 B range — the former spliced-fragment special case stays retired, Q-10 §8.4. **Flow size is not assumed to be `EEW/8`.**) The beat carries **no `mask` field**: participation is evaluated locally from the exec-context `mask` (§2), so a masked-off element's arriving byte is written but never gates completion.
3. **Idempotent re-write (normative):** a re-issued cflow's beat re-writes its bytes — legal, value-identical (a replayed cflow re-translates and re-queries from its LRQ entry's stored resolved address; nothing is re-read, so the bytes cannot differ), and never un-sets bits. Assert value-equality on the re-write path. The per-element byte bitmap is unchanged (ADR 0043 §6a).
4. Re-evaluate completion (§3.2) after every arrival.

### 3.2 Completion → ONE per-uop `vldout` (Mgu-equivalent assembly)

1. **Completion condition** (re-evaluated per arrival): `has_fault ?` per §4 : every participating element valid (`[vstart, min(vl, vl_eff)) ∩ mask` — B-4/Q39).
2. **Assembly** (one pass, VLEN bits out): per element `e`:
   - `e < vstart` → **preserved** (`old_vd` bytes — `vstart` is never agnostic, RVV rule);
   - participating → gathered bytes, extended `EEW → SEW` per `sext` (zero/sign; moot when `EEW == SEW`);
   - masked-off (`mask[e] = 0`, within `[vstart, vl)`) → `vma ? all-ones : old_vd`;
   - tail (`e ≥ vl_eff`) → `vta ? all-ones : old_vd` (`vl_eff` per §4 on truncation, else `vl`).
3. **Fire, one pass:** `create_vec_load(..., dest_vec_reg, data, fault_info=None, vl_new)` + `fu_real_complete` + the per-uop-destination vector-scoreboard set (E4b/ADR 0033; Q40) **and** the VLQ uop completion mark **`(tid, [(lq_idx, rob_idx)])`** (W5; the slot's `entry_id` is the `lq_idx` — VLQ §1.1's payload, C1-6/M16) — same pass, one edge each; set `done`; free the slot (available for `alloc_slot` from the next cycle).
4. **Exec-context precondition (generalizes the old_vd precondition):** if any assembly case reads `old_vd` or the participation test needs `mask`, and `has_exec_context` is still False, completion **waits** (the context rides the parent's W2a `vec_exec_context` on the `execute_vec_load` edge, which precedes any cflow's completion by pipeline construction — the wait is a defensive backstop, asserted short in tests). Since every completion's participation test reads `mask`, `has_exec_context` is in effect required by all completions.
5. **Per-uop timing (Q40, normative):** the ONE `create_vec_load` for uop k fires when **uop k's bitmap** fills — NOT when the whole instruction completes (required by R1-load: the head commits uop k's register while younger siblings still gather; a consumer of `vd+k` issues as soon as uop k's write lands — the vector scoreboard ready-bit is **per-uop-destination**). Sibling uops' slots are independent; whole-instruction writeback is the exact stall R1-load removes.
6. **Completion arbitration:** multiple slots completing same-cycle → **oldest `(rob_idx, uop_idx)` first — ascending `uop_idx` breaks the tie among siblings of one instruction** (Block §3.5(a) #3: the MB arbitration key is the `uop_id` pair, not `rob_idx` alone — under D-1=B sibling slots share `rob_idx` and plain `rob_idx` ordering cannot order them; H4/C1-1 aggravator). The slot carries its `uop_idx` **implicitly via `entry_id`** (the VLQ entry id — allocated in program order per uop, VLQ §1.1/§2). `≤ VLoadPorts` `create_vec_load` per cycle; losers re-fire next cycle (they are done — no loss, no re-assembly).

### 3.3 Squash (W13)

Free every slot whose `rob_idx` is flushed (one pass, whole-slot — uop-granular). No `create_vec_load`, no VLQ mark for a squashed uop — its VLQ entry dies by the uop-granular cancel (W13 order 1) and its cflows die in the pipeline (the redirect kill filter; LRQ freed with cause=killed). A same-cycle cflow arrival for a being-squashed slot is dropped by the §3.1 #1 filter. **The `rob_idx` filter for late arrivals is unchanged** — it is what makes the whole-slot free safe against beats still in flight.

### 3.4 First-fault (the cflow return fault channel, V16)

*(M20: this section's heading previously read `flow_fault` — a pre-Gate-2 per-flow name the file's own §7 strikes. The channel is the **cflow return fault**; `flow_fault` survives only as LoadUnit's live signal *name* for the same edge (LoadUnit §1.2/§3.4), which is a cross-family naming item, not a second interface — §7.)*

1. Latch the fault: **`e = element_of(key)` from the faulting beat's byte-key set** (the same reverse-bank-map derivation as §3.1 #2 — **not** `elem_idx_inside_vd / (EEW/8)`, H13); keep the **minimum** faulting element (`fault_elem = min(fault_elem, e)` with its `FaultInfo`) — cflows may fault out of order; truncation is at the smallest faulting element regardless of arrival order. **Min-element logic unchanged** (V16).
2. **`fof` uop, `fault_elem == e0`** where **`e0` = the first element that participates** — i.e. **the smallest `e' ≥ vstart` with `mask[e'] = 1`**, *not* `vstart` itself: if `mask[vstart] = 0` the element at `vstart` is masked-off and never participates (it is not a fault candidate), so `e0 > vstart`. Since participation is `[vstart, min(vl, vl_eff)) ∩ mask`, `e0 = min{ e' ∈ [vstart, min(vl, vl_eff)) : mask[e'] = 1 }`. **The prior "`e0 = vstart` after participation" wording was ambiguous exactly in the `mask[vstart] = 0` case** (Q1 nit — it read as if `vstart` were always the first participating element); the corrected reading is above. A `fof` uop with no participating element never reaches this rule (nothing can fault). **Trap** — complete with `create_vec_load(fault_info, vl_new=None)`; no data write; gathered bytes discarded.
3. **`fof` uop, `fault_elem > e0`:** **partial success** — `vl_eff := fault_elem`; the completion condition becomes "every participating element `< fault_elem` valid" (elements `≥ fault_elem` become don't-care; their late arrivals are dropped by #5); assembly runs per §3.2 with `vl := vl_eff`; fire with `vl_new = fault_elem` (the `vl` truncation echo). Elements in `[vstart, fault_elem)` that are masked-off still take their `vma` treatment at assembly (§3.2 #2).
4. **Non-`fof` uop:** any fault → whole-uop fault completion (trap, as #2) as soon as the minimum fault arrives — earlier gathered bytes discarded; later arrivals dropped by #5.
5. **Post-fault-completion arrivals:** the slot frees at the fault completion; late cflow arrivals for the freed/reallocated slot fail the §3.1 #1 `rob_idx` filter (that is what the filter exists for).
6. A faulting cflow does **not** set its `elem_valid` bit and does **not** write `data_bytes` (the PA is moot — Vector-LDU discipline).
7. **The load's R2/R3 mirror (cross-ref — ADR 0043 §6a/§8):** the load's own fault (or vleff's `vl` truncation) plays the R2/R3 role with vstart-resume semantics (Spike VI_LD leaves `vd[0..i-1]` dirty at traps — the same ISA blessing as stores); a parked/failing uop holds its VLQ entry open. The trap-time `vstart` computation is the parent/commit rules' (Block §6.4a step 5 shape), not this block's.
8. **Reasoning-resume note (GAP g-V10, flagged):** a **reasoning / data-mismatch resume** (a replayed cflow whose re-read disagrees with the bytes already gathered) has **no ruled behavior** in this block. The idempotent re-write rule (§3.1 #3) is *asserted value-equal* — a genuine mismatch (a forwarding-vs-memory divergence) fires the assert, but whether the correct response is value-equality-assumed, a re-assembly of the whole slot, a `C_FF`-class replay, or a hard protocol error is not stated by ADR 0043. The idempotence claim itself rests on the replay path re-reading nothing (Block §3.5(a)); that is the load's replay-cause set's business (LRQ §3.2). **Flagged, not invented.**

### 3.5 vstart-resume re-issue (Q40)

On trap-resume re-execution, uops fully below `vstart` **re-issue `create_vec_load` with no-access semantics** (R3's no-access no-ops; Block §3.5(b)). The vector scoreboard ready-bit is per-uop-destination, so each such uop's re-write must land to re-arm its consumers. **[GAP g-V6 — FLAGGED, not resolved:** whether a below-`vstart` uop's re-issue **re-writes** its destination register (a real value write, preserving nothing — the register was already written by the pre-trap execution) or **skips the value write** while still firing the scoreboard/completion edges is NOT ruled by ADR 0043 (its Q40 line says only "re-issue with no-access semantics"; CONTEXT's per-uop-create_vec_load record says "the spec pins re-write vs skip" — this is that pin, and it is open). Do not implement either silently; take it to the architect.]

## 4. Timing

| Event | Latency |
|-------|---------|
| `alloc_slot` → `(ok, mb_index)` | combinational return; state at next edge |
| `vec_exec_context` → context visible | same pass applied; edge-committed; the call is the **parent W2a** row's (M17), fired on the `execute_vec_load` edge |
| cflow return beat → bitmap visible | same pass applied; completion re-evaluated same pass |
| completion → `create_vec_load` + VLQ mark | one pass (both edges together); register value write at WriteBack N+1 (E4b) |
| `squash` → slot freed | one pass; slot re-allocatable next cycle |
| slot freed → re-allocatable | next cycle (no same-cycle free→alloc of one slot — admission reads FF state) |

## 5. Simplifications and Explicitly Out of Scope

- **`vl_new` sideband:** the `vl` CSR write for a first-fault truncation rides the uop completion machinery; the `create_vec_load` bundle carries it as `vl_new` (Block §3.5(b) addendum — recorded for #22's editorial pass).
- **`sext` source:** the extension rule arrives on the `VecLSQUop` (`sext: bool`; Block §3.5(a) alongside `fof`). Narrowing loads do not exist in RVV; `EEW > SEW` on the load path is a hard assertion at `alloc_slot`.
- **Whole-chunk granularity (retired special case, Q-10 §8.4):** a whole-chunk uop's `VLENB/8` slice cflows each write their own 8 B range and set the element bits they cover — per-element precision is natural at slice granularity; `fof` whole-chunk uops truncate at the first faulting **slice's** first element. **[GAP g-V7** — the mapping from the fault's key set into "the slice's element range" is carried from the prior draft; ADR 0043 is silent on whole-chunk × first-fault under cflows — §8 #2**]**.
- **Register-side MGU micro-architecture is out of scope** (card 14): `old_vd` + `mask` arrive as the exec-context value (issue-time reads, W2a — the **parent** fires the call, M17); the byte-merge happens **here** (§3.2 — the Mgu-equivalent); PhysRegFile write mechanics stay with WriteBack.
- **No `VlMergeBufferSize`/`VsMergeBufferSize` split** (V7): one shared structure; stores never allocate here.
- Out of scope: multi-`vl` simultaneous completions (> `VLoadPorts` per cycle are queued, §3.2 #6), compress/expand (`vcompress`) register-motion uops (no memory cflows — never allocate here), segment-field assembly beyond the VectorLSQ §3.4 keying, performance counters beyond `mb_full` stalls, **cflow formation / the forward bank map** (Vector-LDU's — its spec; the reverse map and the byte-key set are consumed, not computed, here), **the byte-key set's generation** (LoadUnit §3.1a #4 / §1.2 own it; this block consumes keys).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_MergeBuffer/`

| File | Obligation |
|------|-----------|
| `test_ooo_arrival.py` | Out-of-order cflow return beats → exactly ONE `create_vec_load`; completion condition is the bitmap, not a counter; idempotent re-write of a re-issued beat (value-equal assert) |
| `test_mask.py` | Masked-off elements: born not-pending (allocate nothing — no cflow ever arrives), assemble per `vma` (ones vs `old_vd`); the mask comes from `vec_exec_context` (B-4) — a mask arriving only at issue unblocks completion (the B-4 deadlock regression) |
| `test_tail.py` | Tail elements per `vta` (ones vs `old_vd`); `vl < VLMAX` cases across modes |
| `test_vstart.py` | Elements `< vstart` always preserved (never agnostic); `vstart > 0` with mask+tail combined |
| `test_first_fault.py` | `fof`: element-`e0` fault → trap, no write, `vl_new=None`, with **`e0` = the smallest participating element** (the `mask[vstart] = 0` case: `e0 > vstart`, §3.4 #2); fault at `k > e0` → partial success, `vl_new = k`, trap NOT taken; non-`fof` fault → whole-uop trap; two faults out of order → minimum element wins |
| `test_stale_arrival.py` | Cflows in flight when a non-`fof` fault completes: late arrivals dropped by the `rob_idx` filter; slot reallocated to a new uop — stale bytes never land |
| `test_exec_context_merge.py` | (was `test_old_vd_merge`) Undisturbed cases read `old_vd`; the participation test reads the exec-context mask; completion waits for `vec_exec_context` (`has_exec_context`); agnostic cases ignore it |
| `test_per_uop_writeback.py` | (new, Q40) uop k's `create_vec_load` fires when uop k's bitmap fills while younger siblings still gather; the scoreboard ready-bit is per-uop-destination (consumer of `vd+k` issues on uop k's write, not the instruction's); uop k's VLQ mark fires with it |
| `test_reverse_bank_map.py` | (new) a beat's **byte-key set** lands at the reverse-bank-mapped element offsets (line + bankaddr → element byte) across VLEN tiers (VLEN=128 bankaddr=2b … 512 bankaddr=0b); a **bank-conflict-split cflow's keys at unrelated element offsets** both land and set the right `elem_valid` bits (H13 — `elem_valid` derived from keys, never `elem_idx_inside_vd/(EEW/8)`) |
| `test_extension.py` | Widening (`EEW < SEW`): zero/sign extension per `sext`; `EEW == SEW` passthrough; `EEW > SEW` hard-raises at alloc |
| `test_whole_chunk.py` | Whole-chunk uop: `VLENB/8` slice cflows each set their own element bits (out-of-order slice arrival converges); fault truncates at the first faulting slice's first element (§5 pin, g-V7) |
| `test_squash.py` | Mid-gather squash frees the slot whole (no outputs); same-cflow-cycle arrival for a being-squashed slot dropped |
| `test_w5_mark_payload.py` | **(new, C1-6/M16)** the VLQ completion mark fires as **`(tid, [(lq_idx, rob_idx)])`** with `lq_idx` = the slot's `entry_id` (VLQ §1.1 shape) — a sibling-uop pair (shared `rob_idx`) marks the **correct** entry; the struck `(tid, rob_idx)` payload is asserted absent |
| `test_completion_arbitration.py` | **(new, H4/C1-1 aggravator)** multiple slots completing same-cycle order by `(rob_idx, uop_idx)` — ascending `uop_idx` orders **sibling uops of one instruction** (shared `rob_idx`); `≤ VLoadPorts` fires per cycle, losers re-fire next cycle |
| `test_exec_context_producer.py` | **(new, M17)** `vec_exec_context` is fired **exactly once** per `execute_vec_load` edge, by the **parent W2a** row — a second producer (VectorLSQ or LoadUnit firing it) throws |
| `test_alloc_backpressure.py` | Full buffer → `alloc_slot` NACK → dispatch all-or-nothing holds (I1 + `mb_free_count` in the admission conjunction, Q38); freed slot re-allocatable next cycle, not same cycle |

## 7. v1 Delta (what this retires)

Entirely new vs v1 — v1 has no vector memory path. Nothing is retired against v1. The scalar `create_load` path (LoadUnit) is untouched; `create_vec_load` is additive on the frozen `lsq_execute_resp` bundle (E4b, an approved Block §3.5(b) extension).

**Superseded v2-draft mechanisms (struck at Gate 2 per ADR 0043; do not re-introduce):** `old_vd_write` (→ `vec_exec_context(tid, mb_index, vma_mask, old_vd)`, B-4/Q39 — now **parent-fired**, M17); `has_old_vd` (→ `has_exec_context`); the whole-**range** VLQ completion mark `mark_range_committed(start, num, rob_idx)` (→ the uop-granular mark on the uop's ONE VLQ entry — per-uop allocation, ADR 0043 §6a); whole-instruction-gated writeback (→ per-uop Q40); `flow_data`/`flow_fault` per-flow arrival semantics (→ cflow return beats, reverse-bank-mapped, idempotent on re-issue); the `range_echo(start)` alloc payload field (→ `entry_id`); the duplicate-arrival hard error (→ legal idempotent re-write — a re-issued cflow re-writes value-identically; the defensive assert moves to value-equality).

**Gate-2 review pass — struck at this wave (V family; each with its replacement):**

| Struck | Replacement |
|--------|-------------|
| Beat payload `(mb_index, rob_idx, elem_idx_inside_vd, mask, data)` and "write at `elem_idx_inside_vd` over the beat's own byte range; flow size = `EEW/8`" (H13) | the beat carries the **byte-key set** (line + bankaddr → element byte, up to one byte per bank per beat, matching LoadUnit §1.2/§3.1a #4's "byte-key set from the reverse bank map"); `elem_valid[e]` derives from the keys, never from a contiguous range |
| The per-beat **`mask` field** (Q1 nit — never defined, no producer) | **deleted**; participation is `mask[e]` from the exec-context (`vec_exec_context`) ∧ `[vstart, min(vl, vl_eff))`, evaluated **locally** at completion (§2/§3.1 #2) |
| W5 VLQ mark payload `(tid, rob_idx)` (C1-6/M16 — non-wireable under D-1=B) | **`(tid, [(lq_idx, rob_idx)])`** with `lq_idx` = the slot's `entry_id` (VLQ §1.1) |
| `flow_fault` as this block's live channel name (M20) | "cflow return fault" (§1.0/§1.1/§3.4); `flow_fault` remains only as LoadUnit's live signal name for the same edge (cross-family naming item) |
| `~vec_exec_context` produced by VectorLSQ (M17) | **parent W2a** is the one producer (§0 B-4 row/§1.1) |
| Completion arbitration "oldest `rob_idx` first" alone (H4/C1-1 aggravator) | oldest **`(rob_idx, uop_idx)`**, ascending `uop_idx` for siblings; the slot's `entry_id` carries the order (§3.2 #6) |
| `e0 = vstart` "after participation" as the first participating element (Q1 nit) | `e0` = the smallest **participating** element (`≥ vstart` with `mask[e0] = 1`) — the `mask[vstart] = 0` case is stated (§3.4 #2) |

## 8. Open Items (flagged — ADR-silent; for the architect)

1. **Q40 re-write-vs-skip pin [g-V6]:** below-`vstart` uops re-issue `create_vec_load` with no-access semantics — but whether the re-issue re-writes the destination register value or skips the value write (firing only the completion/scoreboard edges) is not ruled (§3.5). ADR 0043's Q40 line and the CONTEXT record both defer to "the spec pins it" — this flag IS that pin, unresolved.
2. **Whole-chunk first-fault slice mapping [g-V7]:** V16 truncation at "the first faulting slice's first element" assumes the fault's key set maps into the slice's element range — carried from the prior draft; ADR 0043 is silent on whole-chunk × first-fault interaction under cflows.
3. **`create_vec_load` `seqnum` field [g-V8]:** the frozen E4b bundle carries `seqnum` (pass-through only, Block §3.1 seqnum ban); its producer here is unstated — the uop payload carries no seqnum (Block §3.5(a)). Presumed the dispatch-pass-through on `alloc_slot` (Block §3.1 discipline); flagged, not invented.
4. **Multiple uops of one instruction, one `vl_new` [g-V9]:** on a first-fault truncation, `vl_new` is fired with the truncating uop's completion; whether sibling uops' completions (older, already-gathered) also fire `vl_new` or only the youngest/truncating one is not ruled (Spike writes `vl` once at the trap; the load-mirror R2 shape says one trap).
5. **Wrong-value / reasoning resume [g-V10, NEW]:** a replayed cflow whose re-read disagrees with the already-gathered bytes has no ruled response (§3.4 #8). The idempotent re-write rule asserts value-equality; whether a mismatch is a hard protocol error, a whole-slot re-assembly, or an LRQ-cause replay is unstated. **Also unflagged-set-wide:** the `K`-beat/multi-beat store-side drain and the load-side multi-beat return have no shared "how many bytes may a single beat carry" ruling here — that is Block §2.1's [g-5] (cflow beat width vs the frozen 64-bit port) and is the reason a beat's byte count is expressed as a key set rather than a width (§1.1).
6. **`alloc_slot` bound / `mb_free_count` admission (M6-adjacent — CONFIRMED consistent, recorded not flagged):** this block's `alloc_slot` bound is `≤ VLoadPorts` (§1.1 — one uop per accept, never per flow), and `mb_free_count` is published for the parent's load-admission conjunction (Block §3.6, Q38; VectorLSQ §3.1 #2; LSQParentCL §1.2/**§3.1 #2** "load uop: VLQ-free ∧ MergeBuffer-slot-free"). `MergeBufferSize ≥ uopNum_max` (Block §2.6) is the capacity basis, and the slot free → re-allocatable delay is one cycle (§4). **Verified against Block §2/§3.6 — no defect; recorded here so the next audit does not re-open it.**
