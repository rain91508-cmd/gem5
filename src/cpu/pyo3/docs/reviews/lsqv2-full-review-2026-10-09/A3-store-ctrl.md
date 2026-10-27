# A3 — store-control trio (`StoreUnit` / `StoreSet` / `MB`) — LSQv2 review 2026-10-09

Reviewer: Phase-1 REVIEWER, read-only. Authority: ADR 0043 (§1–§20) + the four plan-sets; specs are
the thing under test. Files (all under `src/cpu/pyo3/docs/block_spec_cl/`, HEAD `720fef444f`):

| alias | file |
|---|---|
| `SU` | `LSQv2_StoreUnit_SubBlock_Spec.md` |
| `SS` | `LSQv2_StoreSetCL_SubBlock_Spec.md` |
| `MB` | `LSQv2_MergeBuffer_SubBlock_Spec.md` |

## Verdict

Faithfulness is strong: every §20 ruling whose `Homes:` names these three files is present at (or
adjacent to) its named site — G-11/G-11a/G-16/G-19/G-20 (`SU:66/67/117/134/194/198/280`), G-12 +
G-21 (`SU:124/153/239`, `SS:111/222`, `MB:208`), G-13 (`SU:122`), M1–M6, `g-15`/`g-18`/`g-19b`/
`g-cc-split`/`g-V4`/`g-P2`/`g-frag1`, §12 R1/R2, §13, §14 G-1/G-2/G-5, §15 R1–R5, §16–§19
(`g-P5`/`g-P7`/`g-22`/`g-9`/`g-store-pc-carrier`/`g-V6`…`g-V10`). The prior FENCE/`retire_ready`
wedge class is **closed** — the placeholder is credit-free and frontier-settled set-wide
(`Block:61/80`, `VSQ:18/24`, `PSQ:24/220`), and the zero-participation store's gate is discharged
by `PSQ:47/142/255` + `Block:80`. Coherence and self-containment are **not** clean: `MB` carries two
unsound mechanisms (element-index-space contradiction; slot state never re-initialised on reuse), and
`SU`'s vector STA has no source for the `vsq_id` that every one of its own mandatory calls requires.
`SS` carries a live call-width contradiction and one stale consumer justification for the deleted
`ssid`. All line numbers below were read or `grep -n`-verified at HEAD by this reviewer.

## Findings

### F-01 [BLOCKER][D] MB: the element index space is stated two ways at once — LMUL>1 loads are either vacuous or out of range
- Where: `MB:69` + `MB:74` + `MB:77` + `MB:90` vs `MB:111`; `Block:20`
- Quote (`MB:69`): "`mask[e]` = 1 ⟺ element `e` is mask-active** (per-element bit, `e ∈ [0, VLEN/EEW)` of the slot's EEW"
- Quote (`MB:77`): "element `e` **participates** iff `vstart ≤ e < min(vl, vl_eff)` AND `mask[e]` AND `[uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))`"
- Quote (`MB:74`): "| `elem_valid[MaxFlowNum]` | 0 | cflow return beat | **Per-element valid bitmap**"
- Quote (`MB:111`): "fire with `vl_new = fault_elem` (the `vl` truncation echo)"
- Why it is a defect: premise 1 — `MB:69` bounds `e` to `[0, VLEN/EEW)`, i.e. **uop-local**; premise 2
  — `MB:77`/`MB:90` intersect that same `e` with the **instruction-global** window
  `[vstart, min(vl,vl_eff))` and with `MB:77`'s own "the uop's own element range
  `[uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))`". Inference: for `uop_idx ≥ 1` the two ranges are
  disjoint, so the participating set is empty for every uop above the first, and `MB:90`'s own rule
  ("The condition is VACUOUSLY TRUE when the participating set is EMPTY … completes … with no bytes
  gathered") fires — each sibling of every LMUL>1 load silently writes `old_vd` instead of memory.
  The alternative reading (global `e`, which `MB:111`'s `vl_new = fault_elem` **requires**, since
  `vl_new` is the instruction CSR, and which `MB:109`'s `e0` definition also assumes) contradicts the
  declared storage: `Block:20` fixes `MaxFlowNum = VLEN/8` **per uop** ("worst-case cflows per uop =
  the flow count"), so at VLEN=128/EEW=32/LMUL=8 `elem_valid` has 16 rows while global `e` reaches 32,
  and `data_bytes[VLENB]` (`MB:73`) is one register slice. No section of `MB` states a re-basing rule;
  grep `instruction-global|uop-local|re-base|global element|local element` returns only `MB:95`
  ("This is why the assembly is per-slot and not instruction-global") — which asserts the opposite of
  what `MB:77`/`MB:111` need. The set's own store-side twin proves the missing term: the VSQ head walk
  computes `vstart = uop_idx·(VLEN/EEW) + elem` (ADR §17 `g-13`), i.e. local `elem` **plus** the uop
  base — `MB` has no such law for `fault_elem`/`vl_new`. No §6 obligation catches it
  (`MB:156/158/172` test the empty set and arbitration, never a multi-uop gather).
- Restores: ADR 0043 §20 G-13 (participation third term) read against §15 R2 / §16 `g-V7` — the two
  are only jointly satisfiable with an explicit index space.
- Fix direction: declare the element index space once, and re-base at the two boundaries: bitmap and
  `data_bytes` are indexed `e_local = e_global − uop_idx·(VLEN/EEW)`; `fault_elem`, `e0`, `vl_eff`,
  `vl_new` are global, with `vl_new = uop_idx·(VLEN/EEW) + elem_local` mirroring the store-side
  `vstart` law; state which of `mask[e]` / `elem_valid[e]` / `data_bytes[]` takes which form at
  `MB:74/77/84/90/109/111`.

### F-02 [BLOCKER][D] MB: slot state is never re-initialised on reuse, so a new occupant can complete on the previous occupant's bits
- Where: `MB:46` + `MB:70/71/74` + `MB:96` + `MB:103`
- Quote (`MB:96`): "set `done`; clear `complete_pending`; free the slot (available for `alloc_slot` from the next cycle)"
- Quote (`MB:70`): "| `has_exec_context` | False | `vec_exec_context` |"
- Quote (`MB:74`): "| `elem_valid[MaxFlowNum]` | 0 | cflow return beat |"
- Why it is a defect: the only fields touched at the free are `done` and `complete_pending`
  (`MB:96`); squash likewise "clears `complete_pending`" only (`MB:103`). `elem_valid`,
  `data_bytes`, `mask`, `old_vd`, `has_exec_context`, `fault_info/fault_elem/has_fault` have a
  **Reset** column value (FF reset) and exactly one writer each (`MB:62–75`); no rule clears them at
  the free or at `alloc_slot` (`MB:46`: "Reserve a slot; return `(ok, mb_index)` **combinationally**").
  Inference: with `MergeBufferSize` = 16 slots under churn, a re-allocated slot's `elem_valid` still
  carries the predecessor's set bits, so `MB:90`'s completion condition ("every participating element
  valid") can be true at the `alloc_slot`/`vec_exec_context` edge with **zero** arrivals; and because
  `has_exec_context` also survives, `MB:97`'s precondition ("`has_exec_context` remains the
  precondition … the vacuously-completing uop still needs the context") does not stop it — the slot
  passes it with the *old* `mask`/`old_vd`. Result: a premature `create_vec_load` with wrong data plus
  a VLQ mark for a uop that never gathered, i.e. exactly the "unrepresentable state" class. Contrast
  the sibling file's own standard: `SU:106` writes a "Mutation discipline" paragraph naming every
  set/clear site; `MB` has none.
- Restores: ADR §6a / §15 R2's "the slot frees and the record frees" contract is only safe with a
  per-occupancy initialisation rule.
- Fix direction: state that `alloc_slot` (or the free) re-initialises the whole occupancy —
  `has_exec_context=0`, `complete_pending=0`, `done=0`, `elem_valid=0`, `has_fault=0`,
  `fault_elem`/`fault_info` cleared — and make it a normative sentence in `MB:46` plus a §2 "Written
  when" cell; add the §6 obligation (re-allocate a slot whose predecessor completed and assert the new
  occupant does not fire before its own context/arrivals).

### F-03 [MAJOR][B/C] SU: the vector STA has no source for the `vsq_id` that every store-side call it must make is keyed on
- Where: `SU:54` (+ `SU:29/68/135/139/198`, `SU:87`) vs `Block:381/387`, `Parent:211`
- Quote (`SU:54`): "`execute_vec_store` … `(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], **vecMode, eew, nf, vl, vstart, nsLsElem**, **field_idx, chunk_idx**, cluster_id, iq_local_id)`"
- Quote (`SU:87`): "Own reservation registers … the committed redirect register; nothing else — all store-side structures are reached through the §1.2 calls."
- Quote (`Block:387`): "it is resolved to the per-uop record key `uop_id := (entry_id, uop_idx)` (§0) exactly once, by `vsq_id_of(rob_idx, uop_idx)` store-side (VSQ §1.3)"
- Why it is a defect: premise — `SU:29` defines the vector store key as "`uop_id := (entry_id, uop_idx)` = **`(vsq_id, uop_idx)`** on the store side"; `SU:135` fires `write_addr` "`(tid, vsq_id, nsLsElem, slot: (...))`"; `SU:139` fires `mark_store_addr_ready(vsq_id)`; `SU:117` fires `alloc_tlb_txn(tid, vsq_id, is_frag1)`; `SU:198` matches the kill filter on "the full `uop_id` = `(vsq_id, uop_idx)` for a VStd pass". None of these is formed from `rob_idx`/`uop_idx` anywhere in the file, and `execute_vec_store` (`SU:54`, identical to `Block:375`) carries no `vsq_id`. Inference: the vector path cannot produce its mandatory calls. The only named resolution — `vsq_id_of(rob_idx, uop_idx)` (`Block:34/381/387`, `Parent:211`) — is a VSQ combinational read that `SU:87` affirmatively excludes ("nothing else"), and `grep vsq_id_of` over `SU` = **0**. The asymmetry is visible inside one file: the STD twin `SU:55` *does* carry the key ("vector: `(tid, uop_id, vs_value[VLEN])` with **`uop_id := (vsq_id, uop_idx)`**"), and the load side's identical problem was ruled away by `g-L15` ("`mb_index` and the vector `lq_idx` ride `execute_vec_load`", ADR §16). So the store address port is the one vector execute port in the set with no per-uop record-key carrier.
- Restores: ADR §16 `g-L15` (load-side twin), §20 M4 (the shape's carrier), §20 M6 (`write_addr`'s authoritative payload).
- Fix direction: either add `vsq_id` to `execute_vec_store` (mirroring `lq_idx` on `execute_vec_load`, with the dispatch-echo latch at `Block §3.5(a)`/`Parent W1`), or add `vsq_id_of(rob_idx, uop_idx)` to `SU:87`'s combinational-read list plus the parent mesh row, and state in `SU:122` that the vector STA performs the resolution once at the accept; either way name the site in `SU:1.1/1.2/1.3`.

### F-04 [MAJOR][D] SU: a cross-line scalar pass must issue two `translate_req`s "across cycles", but the stage contract gives it one cycle and denies any holding state
- Where: `SU:33` + `SU:35` + `SU:182` (+ `SU:117`) vs `SU:204`
- Quote (`SU:33`): "| Stage | Function (one STA instance, one pass) |"
- Quote (`SU:182`): "the **one STA pass issues both requests across cycles and collects their results as they return** — no second pass, no holding state, nothing to re-inject"
- Quote (`SU:204`): "| STA s0 accept → s1 | 1 cycle |"
- Why it is a defect: `SU:35` assigns `translate_req` issue to **s0** only, and §3.2 (`SU:132–144`,
  the s1 effect set) contains no `translate_req` issue; `SU:204` then fixes s0→s1 at one cycle, and
  §2's `sta[i]` row (`SU:97`) is a single-outcome stage latch ("+ translate outcome `{kind, paddr,
  memory_type, fault_info, xlate_epoch}`"). Inference: to present request 2 in cycle N+1 and match its
  result in N+2, the pass must either span two s0 cycles (contradicting `SU:204`/`SU:33` "one pass")
  or be re-entered as a second pass (explicitly denied: "no second pass, no holding state").
  `SU:187`'s "A uop OCCUPIES its STA pipeline for `psLsElem` cycles" covers *allocation* calls at s1
  (`SU:208`), not two request issues spread over s0, and §3.6's denial removes the very register
  (`xhold`) that the deleted model used for this. Under the CL discipline (pymtl3-modeling: a stage
  latch is committed by `@update_ff` and a registered `translate_result` returns the following cycle)
  no `@update_once` arrangement satisfies both sentences in one cycle.
- Restores: ADR §16 `g-cc-split` (cross-cycle reading, "two translates across cycles") + §20 M5's
  correction of "collects both results at s1"; §20 M6(d)'s pipeline-occupancy cost.
- Fix direction: state the obtaining mechanism — either (i) the cross-line pass holds s0 and issues
  one request per cycle with `psLsElem` admission (then re-word `SU:204` and `SU:33`'s "one pass" and
  declare the collection state in §2), or (ii) the second request is issued from s1 by the same pass
  as its own re-entry (then add it to §3.2's effect list). Both must name who holds the not-yet-returned
  line, and reconcile with the "no holding state" sentence.

### F-05 [MAJOR][B/D] MB: the `entry_id` soundness flag rests on a premise that is false at HEAD (Block I19 already lists `lq_idx`)
- Where: `MB:83`
- Quote: "**FLAGGED FOR THE ARCHITECT — not determined here:** Block I19's surviving-reference enumeration currently covers `sq_snap`/VSQ/LRQ/PSQ/ORB ids and **does not list `lq_idx`**, and the `VLQSize`-vs-max-in-flight-allocation-span inequality **has no construction guarantee stated anywhere**"
- Why it is a defect: `Block:82` now reads: "every reference carried by a surviving uop (`sq_snap`, VSQ id, **`lq_idx` in the VLQ space**, LRQ/PSQ/ORB entry ids) … **the `lq_idx` member is live under this invariant, not decorative** … ADR §20 G-18's **fifth** surviving carrier, enumerated at VSQ §3.3b(i)". So follow-up (i) of the flag has landed, and the file presents a **closed** item as an open architect ruling — precisely the class ADR §20's Status line and §19's correction name ("~21 live 'STILL OPEN' presentations for flags §14–§19 had already ruled"). The flag's surviving half (the span inequality / generation-tag alternative) is still real, so the note must be re-scoped, not deleted: `Block:82`'s bound is the VSQ-id ring (`VSQSize`), and nothing yet bounds an `lq_idx` reference span against `VLQSize` — which is why `MB:83`'s closing "the `entry_id` filter is **conditionally** sound" can stay, but only for that half.
- Restores: ADR §20 G-18 (the enumeration + liveness gate); §14 R4 AMENDMENT's `StoreSetCL §2`/`Block §0` homes.
- Fix direction: rewrite `MB:83` to cite `Block:82` as having discharged follow-up (i), and leave open exactly one question — the `lq_idx`-space span bound against `VLQSize` (or the generation bit) — with the owner named; add the same re-scope note to `MB §8`.
### F-06 [MAJOR][D][gap] MB: the `g-V10` hard error fires on a legitimate non-cacheable re-read; the file defers the ruling and the mechanism is unsound as written
- Where: `MB:85` (+ `MB:25`, `MB:48`, `MB:117`, `MB:155`)
- Quote (`MB:85`): "**SCOPE QUALIFIER — the premise is UNQUALIFIED for non-cacheable cflows, and this file cannot qualify it (F9-vector — the gap is REPORTED, not patched).** … **As written the HARD ERROR therefore fires on a legitimate NC re-write.**"
- Why it is a defect: the invariant (`MB:25`: "a replayed cflow whose re-write disagrees with already-gathered bytes is a HARD ERROR … no repair path") is derived from "the replay re-reads nothing", which holds only for cacheable lines; for `¬isCacheable` the value is responder-defined, so a legal MMIO vector load that replays raises. `MB:48`/`MB:2` carry no `memory_type`/`isCacheable` member on the beat or the slot, so the block cannot scope the assert — the file states this itself. Per IMPORTANT.md this is a STOP-on-spec-gap item, not something a reviewer may resolve; it is reported UP. Consequence if left: the §6 obligation `test_rewrite_mismatch_hard_error.py` (`MB:155`) pins the raise with no NC arm, so an implementation that exempts NC fails the test and one that does not fails real NC replays.
- Restores: ADR §17 `g-V10` + Block §5.3 / I11 (NC classification), §14 G-2 (beat shape).
- Fix direction: the architect must rule one of — (a) put `memory_type`/`isCacheable` on the return beat (LoadUnit §1.2/§3.1a #4 becomes the producer) and scope the RAISE to cacheable cflows; (b) exempt NC cflows from idempotence and state what the slot does with a divergent NC byte; or (c) forbid NC vector cflow re-issue upstream so the case is unreachable — with a §6 negative test either way.

### F-07 [MAJOR][B] SS: the predictor's inbound call width contradicts its own I5 and the dispatch/completion widths the set rules
- Where: `SS:24` + `SS:45` + `SS:46` + `SS:48` + `SS:114` vs `Block:214`, `Block:163`, `Parent:54`, `SU:139`
- Quote (`SS:24`): "**I5/I6:** ≤ 1 call per interface per cycle; det=1."
- Quote (`SS:114`): "payloads from multiple STA instances completing in one cycle are batched up to `DependentBroadcastWidth` per `tid`"
- Why it is a defect: `SS:24` bounds every callee at one call per cycle with single-entry signatures
  (`check_inst(tid, pc)` `SS:45`; `alloc_store(tid, pc, vsq_id, rob_idx, is_vector_uop?)` `SS:46`;
  `mark_store_addr_ready(vsq_id)` `SS:48`), yet (i) dispatch admits 4 inserts per direction per cycle
  (`Block:214`: "| `LoadInsertPorts` / `StoreInsertPorts` | 4 / 4 |"), and `SS:1.0`/`Parent:54` require
  `check_inst` **in** each insert and one `alloc_store` per store insert — up to 8 combinational calls
  in one cycle against a 1-call bound; and (ii) `SU:25` fixes `storeAddrPorts=2` + `VStoreAddrPorts=1`
  = three STA completions per cycle, each firing `mark_store_addr_ready` (`SU:139`), while `SS:114`
  itself assumes "multiple STA instances completing in one cycle". Two rules force two behaviours at
  the same cycle. The set already has the fix convention and `SS` is the one file that never adopted
  it: `PSQ:39` uses a slot-list payload (`reserve_credits` "`(tid, [(vsq_id, nsLsElem)] ≤
  StoreInsertPorts)`", ADR §20 M2) and `PSQ:41`/`SU:68` bound `write_addr` at "≤ `storeAddrPorts +
  VStoreAddrPorts` calls/cycle" (ADR §20 M6).
- Restores: ADR §20 M2/M6 slot-list + aggregate-bound convention; §9 (per-uop `mark_store_addr_ready`); §12 R1 (per-insert `ss_dep`).
- Fix direction: give the three inbound edges explicit per-cycle bounds in a Bound column — either slot-list forms (`alloc_store(tid, [(pc, vsq_id, rob_idx, is_vector_uop)] ≤ StoreInsertPorts)`, `check_inst` multi-request/reply form, `mark_store_addr_ready([(vsq_id)] ≤ storeAddrPorts+VStoreAddrPorts)`) or per-producer-instance interfaces — and scope `SS:24`'s I5 accordingly; state the same-cycle two-stores-one-SSID-row collision rule (LFST write winner), which the batching sentence currently leaves undefined.

### F-08 [MAJOR][B] SS: `check_inst` still names the deleted `ssid` consumer, contradicting the 2026-10-07 shrink recorded two rows below
- Where: `SS:45` vs `SS:48` and `SU:53`
- Quote (`SS:45`): "For a **store**, the `ssit_hit`/`ssid` half seeds `alloc_store` and the uop's `ssid` field (echoed to StoreUnit for the W4 call)."
- Quote (`SU:53`): "**`ssid` is REMOVED from this payload (RULED 2026-10-07): it was a DEAD field** — its only named consumer was `mark_store_addr_ready`'s second argument"
- Why it is a defect: `SS:48`/`SS:114` and ADR §20's shrink ruling delete the W4 `ssid` argument
  ("the handler reads only `vsq_id`"), and `SU:53` deletes the STA payload field on exactly that
  ground. `SS:45` nonetheless keeps a live statement that the uop's `ssid` is "echoed to StoreUnit for
  the W4 call" — the one consumer the ruling proves does not exist. Consequence: an implementer of the
  dispatch echo (Block §3.1/`Parent W1`) reads `SS:45` and keeps plumbing `ssid` into the store uop
  record, and `SU:53`'s own "no other consumer exists on the store-side scalar route" grep-attestation
  is then false at the sibling.
- Restores: ADR §20 "`mark_store_addr_ready` SHRINKS to `(vsq_id)`" (Homes: `StoreSetCL §1/§2`, `StoreUnit §1/§2`); §17 `g-P2`.
- Fix direction: strike the parenthetical at `SS:45` and state the surviving use of the returned `ssid` (`alloc_store`'s LFST row selection only), or, if `ssid` must still ride the uop record for some other consumer, name that consumer here and in `SU:53`.

### F-09 [MINOR][B] SU: the CSR gate is attached to the wrong edge
- Where: `SU:70` vs `SS:46`, `SS:111`, `SS:155`
- Quote (`SU:70`): "**`(vsq_id)`** — **per-uop, never per-cflow** (ADR 0043 §9; CSR-gated for vector stores, Block §2.3)"
- Why it is a defect: ADR §9/§18 `g-9` gate **`alloc_store`'s LFST/`storeList` effect** at dispatch (`SS:46`, `SS:155`), and `SS:111` fires `mark_store_addr_ready` for **every** STA-reaching uop with the CAM miss handled internally ("the emit is unconditional", `SS:114`). Reading `SU:70`'s parenthetical as a firing condition would suppress the STA-side call when the CSR is off — and `SU` declares **no** CSR/configuration input anywhere (§1.1/§1.2), so such a gate would have no carrier.
- Fix direction: re-word `SU:70` to "the LFST/`storeList` effect that this call lands on is CSR-gated at dispatch (StoreSetCL §3.1 #4); this call itself fires unconditionally per STA-reaching uop".

### F-10 [MINOR][B] SU: a second "ready events" row duplicates `mark_store_addr_ready` and breaks the single-sourced edge
- Where: `SU:72` vs `SU:70`, `SS:114`, `Parent:69`
- Quote (`SU:72`): "| ready events | StoreSetCL / parent (W14 context) | `(vsq_id)` addr-ready (uop-granular) | at the `write_addr` edge (**V2-F2**) |"
- Why it is a defect: `SS:114` states "the rule 'every `mark_store_addr_ready` emits' keeps the edge **single-sourced**", and `Parent:69` gives W14 (`mdp_wakeup`) the producer **StoreSet**. `SU:72` adds a second StoreUnit output to "StoreSetCL / parent" carrying the same datum at the same edge, with no declared bound and no consumer that is not already served.
- Fix direction: delete the row, or re-label it as the PSQ-frontier fact (`PSQ §3.8`, which is derived from the entry, not from an SU event) so one producer per edge stands.

### F-11 [MINOR][B] `alloc_store`'s key is spelled two ways across the W1 seam
- Where: `Parent:54` vs `SS:46`/`SS:198`
- Quote (`Parent:54`): "StoreSet `alloc_store(tid, pc, sq_idx, rob_idx, is_vector_uop?)` is the W1 store-dispatch call"
- Quote (`SS:46`): "(**PAR-28:** the argument is written `vsq_id` here to match `mark_store_addr_ready` and StoreUnit §1.2/§3.2"
- Why it is a defect: ADR §20/§17 `g-P2` made `vsq_id` the canonical spelling for this exact token; the parent's W1 row still carries `sq_idx` in the callee's signature while the callee declares `vsq_id`, so the producer/consumer spellings differ at the seam (the §0 alias gloss covers meaning, not the wire form).
- Fix direction: one spelling on both sides of W1.

### F-12 [MINOR][C] SS: the per-thread partition cited as settled exists nowhere
- Where: `SS:68` (+ `SS:2` opening), `Parent:27`
- Quote (`SS:68`): "the array is per-thread — the parent's §1 §1.1 rule is unchanged (`state_storeset[tid]`, §2's opening)"
- Why it is a defect: `grep -o "state_storeset"` over `LSQv2_LSQParentCL_SubBlock_Spec.md` returns **0**, and the parent's §1.1 (`Parent:27`) is "External (Block §3 — owned here, no child touches them)" with no per-thread rule; inside `SS`, the only occurrences of `state_storeset[tid]` are the sentence quoting itself (`SS:68`, twice) — `SS §2`'s opening (`SS:62–64`) declares `state_ssit`/`state_lfst`/`state_storeList`/`state_clearCounter`/`state_strictCounter` with **no** tid dimension and no container. The justification for omitting `tid` from the arrays therefore rests on a rule nobody states.
- Fix direction: declare the per-thread partition (a `state_storeset[tid]` container, or "one StoreSet instance per tid") in `SS §2`'s opening, and re-point `SS:68`; if the parent is meant to own it, add the row there.

### F-13 [MINOR][B/E] SS restates the very numbers its own single-source rule forbids
- Where: `SS:24` vs `SS:30`, `SS:121`, `SS:208`, `SS:230`
- Quote (`SS:24`): "every use cites a Block row and **no number is restated here**"
- Quote (`SS:208`): "(`SSITEntries = 1024`, `LFSTEntries = 64`, `StoreSetClearThreshold`, `strictResetPeriod = 8192`)"
- Why it is a defect: `SS:30` ("**`SSID`** = 6 bits") and `SS:121` ("128 + 64 at parity") restate Block values too. The values **agree** with `Block:184–187` (1024 / 64 / 250000 / 8192; `SSID` 6 bits from `LFSTSize = 64`), so nothing is wrong today — but the file asserts a rule it violates, and a Block retune would silently fork four copies.
- Fix direction: either cite-only (drop the literals) or soften the §0 rule to "Block is the single source; a restated value is a tombstone, not a use site".

### F-14 [MINOR][C] SU: the faulting store's `executed` fire is implied, never stated
- Where: `SU:143` (+ `SU:71`, `SU:140`)
- Quote (`SU:143`): "**Fault:** `write_addr(has_exception=True)` with the translated-so-far fields (**no RAW call, no LFST** …) + response `fault(FaultInfo)` (ADR 0039)."
- Why it is a defect: `SU:140` states the scalar `set_executed` fire for the **hit** effect edge only; §3.2 #4 never says the fault arm fires it, and `SU:71`'s firing list names "the `write_addr` edge" without qualifying the `has_exception` form. Since `executed` is VSQ conjunct (i) (`PSQ:181`), an implementer who reads §3.2 #4 literally leaves a faulting store's VSQ entry un-executed — the head gate the file claims is closed by the vacuous-RAW carve-out (`SU:143`, "the store **retires and drains as a no-op pop**") would not open.
- Fix direction: add one clause to §3.2 #4 — "and this is the uop's `set_executed(tid, uop_id, fault)` edge (the `fault` leg carries `FaultInfo`)" — with a §6 assert.

### F-15 [MINOR][D] MB's `done` is write-only state — the "exactly-once guard" guards nothing
- Where: `MB:72` (+ `MB:96/99/127`)
- Quote (`MB:72`): "| `done` | False | the fire pass (#3, when this slot wins arbitration) | Exactly-once guard for `create_vec_load` — set only on the **fired** completion"
- Why it is a defect: no rule in the file ever **reads** `done`; `MB:99` uses it only as an argument ("'done but re-firing' … does not arise, because `done` is set only by the fire"), and the actual exactly-once property comes from the slot free. A guard that is set and never tested is the vacuous-invariant class.
- Fix direction: either state the test that consumes it (e.g. the fire path raises if `done` is already set — the assert that would catch a double fire) or delete the field and re-word §3.2 #3/#6.

### F-16 [MINOR][C] SU: the s0 pass's own `tlb_hint` latch is not declared
- Where: `SU:97` (+ `SU:87`, `SU:134`)
- Quote (`SU:97`): "`sta[i].s0_l` / `s1_l` | invalid | stage edges | uop + `vaddr`/`byte_set`/flags or the vector operand set; + translate outcome `{kind, paddr, memory_type, fault_info, xlate_epoch}` — … + `stale`"
- Why it is a defect: `SU:134` matches the response "by `tlb_hint`, the `tlb_txn` slot this pass allocated at s0 … never by `tag`", and `SU:194` matches by "`tlb_hint` + epoch"; but §2's pass record stores no `tlb_hint`/`tlb_txn` field, and `SU:87` forbids reading any other structure. The comparison's left-hand operand has no home.
- Fix direction: add `tlb_hint` (the slot id returned by `alloc_tlb_txn`) to the `sta[i].s0_l` row and to the mutation discipline.

### F-17 [MINOR][C] SU: the mode-keyed enumeration cites no address law, and `field_idx`/`chunk_idx` are carried but never used
- Where: `SU:122` + `SU:54` vs `SU:230`, `VectorLSQ:120–126`, `Block:377`
- Quote (`SU:54`): "**`cluster_id`/`iq_local_id` ride it too … They are load-bearing here, not descriptive**" (the only load-bearing claim in the row) — and `SU:122`: "compute the uop's **active flows** (per addressing mode — UNIT_STRIDE/WHOLE/STRIDED/INDEXED/SEGMENT, keyed on `vecMode` …)"
- Why it is a defect: `Block:377` says of `field_idx`/`chunk_idx`: "without them the Vector-STA cannot address a SEGMENT store's field group or an INDEXED-with-chunking store's chunk, so the SEGMENT/INDEXED store address is uncomputable at the only stage that computes it" — yet `grep -c field_idx|chunk_idx` over `SU` = **1** (only the §1.1 payload list): §3.1a never consumes them and never states the per-mode flow-address expression. `SU:230` defers it ("vector flow ADDRESS production details (VectorLSQ §3)") and the formulas do exist at `VectorLSQ:120–126` (`base + (e × (nf+1) + field_idx) × (EEW/8)`), labelled "consumed by Vector-STA/LDU at cflow formation". So the obligation has a home, but the computing file points at the wrong section (§3, not §3.4) and never names the law it evaluates.
- Fix direction: cite `VectorLSQ §3.4` from `SU:122` and state there that `field_idx` enters the SEGMENT address law and `chunk_idx` the chunked-INDEXED one; keep `g-15`'s ownership sentence intact.

### F-18 [MINOR][A/E] The in-spec grep/absence attestations that ADR §20 ordered deleted are still live in these files
- Where: `SU:53`, `SU:255`, `SU:291`, `SS:188`, `SS:211`
- Quote (ADR §20 closing note, `ADR:289`): "The in-spec `grep = 0 / verified` attestations are **deleted rather than re-certified** — four of seven were false and two were unachievable (the token's only occurrence being inside the sentence asserting its absence)."
- Quote (`SS:188`): "**no site in this file spells `updateLFST` any more** (ADR §17 `g-P2`)"
- Why it is a defect: `grep -c updateLFST LSQv2_StoreSetCL_SubBlock_Spec.md` = **7** at HEAD (`SS:25/48/164/196/209/226`), all inside strike notes — i.e. exactly the "unachievable" form the ADR describes, and the attestation is literally false. Same class at `SU:255`/`SU:291` ("neither name appears in any port, flag or state row in this file" — `sc_released`/`non_spec_release` occur at `SU:9/255/291`, all of them the retirement sentences). `SU:53`'s `grep ssid` attestation was checked and **is** accurate (3 sites: `SU:53/70/139`, all the same call's signature), so it is the class, not every instance, that is at fault.
- Fix direction: apply ADR §20's own instruction — delete the absence claims and keep the positive rule ("the port takes `vsq_id` only"; "`sc_released`/`non_spec_release` do not exist in v2").

### F-19 [NIT][E] Rule-bearing text is packed into 1,400–4,300-character single lines/cells
- Where: `SU:9` (4269 ch), `SU:117` (3834), `SU:66` (3244), `SU:122` (3199), `SU:71` (2298), `SS:124` (3474), `SS:155` (2360), `MB:83` (3408), `MB:90` (3176), `MB:85` (3026)
- Why it is a defect: several normative decisions sit mid-cell behind prose about struck decisions (e.g. `SU:117` carries the epoch stamp, the `tlb_hint` alloc, the retry arm, the `is_frag1` line-index ruling and the cross-cycle timing in one cell; `SS:124` carries the whole second-removal-edge rule). This is where F-01/F-03/F-04-class omissions hide, and it defeats row-level review and diffing.
- Fix direction: split each interface row into payload / bound / timing / rule sub-rows; move strike history to §7/§8.

## Greps run (axis-A verification, per BRIEF §4.3)

- `grep -rn -i -E "zero-participation|zero participation|psLsElem = 0|vl = 0|vstart . vl" SU SS MB`
  → SU hits at lines 9, 124, 153, 239; SS at 111, 222; MB at 208 (and 90/156 for the load twin). G-22/G-12 present at every named home.
- `grep -n -o -E "alloc_tlb_txn" SU` → 9, 66, 67, 117, 280 (port row §1.2, s0 call §3.1 #3, §7 ledger) — G-19 present, and matched at the callee `PSQ:40`.
- `grep -n -o -E "alloc_tlb_txn|tlb_hint_id|tlb_hint|tlb_txn" SU` → `tlb_hint` at 35, 36, 66, 117, 134, 142, 194, 236, 280; `tlb_txn` also at 135, 198, 249 — G-11/G-11a/G-16/G-20 present.
- `grep -c "vsq_id_of" SU` → **0** (F-03).
- `grep -n -o -E "(instruction-global|uop-local|re-base|element_of\(key\))" MB` → only `MB:95` + the `element_of(key)` sites (F-01).
- `grep -n -o -E "(clears|cleared|resets|re-?initiali[sz]e|fresh)" MB | grep -i "elem_valid|has_exec_context"` → no clear site (F-02).
- `grep -c -E "memory_type|tlb_hint|atom_w|epoch|cmd|memoryType" DTLBProbeCL_SubBlock_Spec.md` → 19 / 28 / 7 / 26 / 15 / **0**. The E2-addendum obligations the three files hand outside the 15 are carried at HEAD: `DTLBProbeCL:39` (`translate_req` args `tag, vaddr, tid, cmd, epoch, tlb_hint, force_virt`; `cmd ∈ {ld, st, atom_w}`) and `DTLBProbeCL §1.6` (`translate_result(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch, tlb_hint)`), which is exactly the tuple `SU:66`/`SU:117` and `Block:143` assert. `memoryType` (camel) = 0 is not a gap — the set-wide spelling is `memory_type`.
- Cross-file name/payload checks that came back **consistent**: `write_addr` payload `SU:68/135` ≡ `PSQ:41`; `write_data (tid, entry_id, byte_lanes, data)` + trailing extras + early form `SU:73/148/159/170/159` ≡ `PSQ:42`; `alloc_tlb_txn` `SU:67` ≡ `PSQ:40`; `set_executed(tid, uop_id, fault)` `SU:71` ≡ `VSQ:40/82`; `mark_store_addr_ready(vsq_id)` `SU:70/139` ≡ `SS:48` ≡ `Parent:58`; `mdp_wakeup(tid, vsq_ids ≤ DependentBroadcastWidth)` `SS:56` ≡ `Parent:69` ≡ `LRQ:46`; `violation(store_vsq_id, load_pc)` `SS:10/47` ≡ `RAW:22/44/76` ≡ `Parent:62`; `free_store(tid, vsq_id)` at fan-out **8b** `SS:50/124` ≡ `Parent:147`; `uop_drained` W20 `SS:19/124` ≡ `Parent:78`; W19 zero-participation PSQ listener `SU:124` ≡ `Parent:76` ≡ `PSQ:47/142/255`; `seqnum` on `alloc_slot` `MB:46` ≡ `VectorLSQ:55` (the `g-V8` residual is genuinely landed); `squashed` = case (ii) only `MB:56/125` ≡ `Block:393/579` (G-15a); `DTLBPorts = 7` `SU:182` ≡ `Block:218` ≡ `DTLBProbeCL:41`.

## Checked and clean

1. **Faithfulness of the §9/§10 store-control rulings.** §9 per-uop CSR-gated vector LFST entries: `SS:12/20/46/175` + `SU:70` (the gate placement is F-09). §10 aq/rl/FENCE: `SU:21` (AMO-DRAIN, `aq_class`, `C_ST`, VSQ-id `sq_snap`), `SU:118` (VSQ-only placeholder short-circuit), `SU:155–165` (SC three-term verdict C-6, armed-intent C-7, `is_after` on `Block §0`), `SU:165` (squash clears `rsv` by the `(rob_idx, uop_idx)` boundary, G-4). §11 carry-overs: B-7 entry-driven retry with the PSQ as the re-issue owner (`SU:142`, `SU:194`, M8), TLBI stale + epoch (`SU:194`), CBO real entries + `cbo_zero` + `whole_line` (`SU:148`, `SU:136`), `fu_early_complete` is load-side. §12 R1 (`sq_snap` pre-own-reserve, `SU:21/150`), R2 (credit ownership, `SU:267`). §13 R5 visibility/M1 (`SU:143`), R6 (`nf = 0` — VectorLSQ-owned, correctly absent here).
2. **The FENCE wedge and the zero-participation store are closed, not merely asserted.** `SU:124/153` + `PSQ:47/142/255` + `VSQ:135/250` + `Block:80`: `sta_done` never sets, `retire_ready` excludes it by the settled `psLsElem > 0` reading, the full `nsLsElem` returns at the coalesce edge on W19, and FREE follows RETIRE (G-21). Placeholders take **0 credit** at admission (`Block:61`, `VSQ:18`, `PSQ:24`) so no credit can strand; `retire_ready`'s settled escape (`G-3` amendment) is carried at `PSQ:194`. No permanent gate found unsatisfiable for a no-bytes store.
3. **StoreSet recovery under squash is coherent.** `SS:119–125`: one-pass `VSQSize` CAM walk, `≤ LFSTEntries` derived invalidation bound, unconditional `clear_lfst` (V2-F3), SSIT untouched, `clear_lfst_fires > 0` acceptance (`SS:122/136`), and the second removal edge (`free_store`, 8b) with its negative test (`SS:177`). Invariant #1's maintainer is named; invariant #2's falsification-without-8b is stated and discharged; invariant #4 (read-before-write) is non-vacuous and matches `SS:143`.
4. **MB's ruled grill set is applied.** `g-V6` write-skip with `squashed` as the carrier (`MB:125`), `g-V7` min-faulted-element derivation (`MB:109`), `g-V8` `seqnum` pass-through (`MB:46`), `g-V9` truncating-uop-only `vl_new` (`MB:115`), `g-V10` hard error (`MB:85`, but see F-06), §20 `has_mask` deletion + `vm=1` all-ones contract (`MB:69/235`), §20 completion-fire loser re-arbitrating from the slot (`MB:96/99/236`), G-4 pair-keyed squash (`MB:103`), §15 R2 vacuous load completion (`MB:90`), and `MB:208` correctly registers that the **store** half of G-12 has no MergeBuffer expression.
5. **SU's UnalignQueue deletion is complete.** `grep -E "\buq\b|xhold|is_frag1.*class discriminator|UnalignQueue"` finds only deletion/strike text (`SU:9/19/47/103/104/177/223`); G-13 is marked superseded at every site; the `is_frag1` line-index re-use (M5/G-9) is stated consistently at `SU:66/115/117/176/182/295`.
6. **Beat/width rulings agree with Block.** `write_addr` bound `≤ storeAddrPorts + VStoreAddrPorts` one slot per call (`SU:68` ≡ `Block:163`); scalar `nsLsElem = 2` (`SU:17/112/135` ≡ `Block:521`); `VLENB` beat + per-byte bank key set (`MB:48` ≡ `Block §2.1`/ADR G-2); `SSID = 6` ≡ `Block:185`'s `LFSTEntries == 2^SSIDW`.
7. **v1/v2 authorship is distinguishable for these three files.** `SS:8` ("this file replaces it wholesale at cutover") + `SS:218`, `SU:7` (`SQStoreCL §3.4` replaced) and `MB:8` ("v1 reference: none"), each under a `LSQv2_` filename prefix, with `Block:18/629` stating the cutover-and-delete rule. An implementer can tell which is authoritative, though the v1 files still sit in the same directory.
8. **Refuted, not softened:** (a) I could not substantiate a StoreUnit/PSQ credit double-return for a zero-participation uop cancelled after its coalesce release — `PSQ:242` keys the cancel branch on `sta_nsLsElem[vsq_id]` being written, and `PSQ:47` has the W19 arm write `sta_nsLsElem := nsLsElem` and `psLsElem_latched := 0`, so the uop lands in the STA'd branch and returns 0; (b) the `mark_store_addr_ready`/`ssid` carrier question is closed set-wide (ADR §20) and `SS:237` records it correctly — the only residue is `SS:45` (F-08); (c) I found no StoreUnit↔StoreSet disagreement on per-uop vs per-cflow granularity; (d) `SU:53`'s `grep ssid` attestation is accurate, so F-18 covers only the false instances.

## Not covered / out of reach

- Not mine: `PSQ` / `VSQ` / `Block` / `Parent` / `VectorLSQ` / `VLQ` / `LRQ` / `RAW` / `RAR` / `LQSupport` / `LoadUnit` / `TBInject` were opened only to verify a producer↔consumer seam, an obligation's owner, or a cited section's existence — their internal coherence is other reviewers' slices (e.g. whether `PSQ §3.8`'s four frontier facts each carry `sta_done` correctly, or `VSQ §3.2`'s dealloc ordering).
- External blocks: `IQ_Block_Spec.md` (record split, `mb_index`, `dest_vec_reg`, `iq_local_id`/`cluster_id`, `VectorLsIqSize`), `DTLBProbeCL_SubBlock_Spec.md` beyond the four-field grep, `ReadOperand_Block_Spec`, `WriteBack_Block_Spec` — checked as consumers only; `DTLBProbeCL` was verified at HEAD rather than trusting the 2026-10-08 counts.
- I did not run the CL model, any test, or `tools/diag/homes_dependent_census.py` (GATE 3 is the orchestrator's run); I did not audit the `reviews/` consolidated gap register (`SS:238` flags it stale by design), and I did not re-check items closed by `47453ac276`/`1d3c55aaca` except where quotable live at HEAD.
- Plan-set fidelity beyond ADR-0043 cross-checks: I read the ADR sections listed in §2 and grepped the four plan-sets only for obligations naming these three files; no plan-vs-spec item was independently re-derived.
- `[gap]` items to route up (do not resolve in-spec): F-06 (NC idempotence), F-01's index-space choice, F-04's stage-hold mechanism, F-03's carrier choice — all four are design decisions the ADR has not ruled, per IMPORTANT.md's STOP rule.
