# A9: cross-file seam matrix

**Verdict:** 1 B / 6 MAJOR / 7 MINOR

Slice: cross-file consistency (producer side ⇄ consumer side) at HEAD 720fef444f (specs last changed 1d3c55aaca). Authority: ADR 0043 §12–§20; every citation re-derived from the live files. Analysis only; no spec edited.

File abbreviations (all under `docs/block_spec_cl/` unless noted):
`Block` = LSQv2_Block_Spec.md · `Parent` = LSQv2_LSQParentCL_SubBlock_Spec.md · `PSQ` = LSQv2_PhysicalStoreQueue_SubBlock_Spec.md · `VSQ` = LSQv2_VirtualStoreQueue_SubBlock_Spec.md · `VLQ` = LSQv2_VirtualLoadQueue_SubBlock_Spec.md · `LRQ` = LSQv2_LoadQueueReplay_SubBlock_Spec.md · `RAR` = LSQv2_LoadQueueRAR_SubBlock_Spec.md · `RAW` = LSQv2_LoadQueueRAW_SubBlock_Spec.md · `LoadUnit` = LSQv2_LoadUnit_SubBlock_Spec.md · `StoreUnit` = LSQv2_StoreUnit_SubBlock_Spec.md · `VectorLSQ` = LSQv2_VectorLSQ_SubBlock_Spec.md · `MergeBuffer` = LSQv2_MergeBuffer_SubBlock_Spec.md · `StoreSet` = LSQv2_StoreSetCL_SubBlock_Spec.md · `LQSupport` = LSQv2_LQSupport_SubBlock_Spec.md · `TB` = LSQv2_TestbenchInjection_Spec.md · `ReadOperand` = ReadOperand_Block_Spec.md · `WriteBack` = WriteBack_Block_Spec.md · `IQ` = IQ_Block_Spec.md · `DTLB` = DTLBProbeCL_SubBlock_Spec.md. ADR = `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`.

---

## BLOCKER

### A9-1 [BLOCKER][COHERENCE] A9-1 — LRQ's `kill_real_complete` has no declared consumer or routing edge, and its payload cannot form the `fu_real_complete` it claims to fire.

- Evidence: LRQ:71 — `` `kill_real_complete` | `(tid, lrq_idxs ≤ LRQSize)` … "the owed compensating `fu_real_complete` is fired **here** rather than through the LoadUnit" ``; Block:299 — `fu_real_complete / fu_early_complete / fu_nack | out | (cluster_id, iq_local_id[, seqnum])`, fired from the parent (Parent:85: "All Block §3.1 CallerIfcCL rows are fired **from the parent**").
- Corroboration (bare cites): Parent has **0** occurrences of `kill_real_complete`; LoadUnit mentions it only in a test row (LoadUnit:257); LRQ has **0** occurrences of `cluster`/`iq_local_id`, and its §2 entry table (LRQ:83-97) stores no cluster/iq addressing; `generation_alloc`'s payload (LRQ:40) does not carry it either.
- Authority: ADR 0033 §10/§12 (the frozen `fu_real_complete` payload, carried by Block §3.1); ADR 0043 §17/§20 (H13's no-pass split is ruled, so the path is live).
- Impact: the no-pass kill compensation (an `early_fired` entry killed while held on `C_MA`/`C_ST`/`C_SMF`) cannot reach the IQ — exactly the "IQ entry and scoreboard stayed pending forever" failure H13 exists to close — and no file declares who receives `(tid, lrq_idxs)` or how `lrq_idx → (cluster_id, iq_local_id)` resolves. Fix: declare the consumer edge (a W-row into the parent, or a LoadUnit input) plus the id carrier (store `cluster_id`/`iq_local_id` on the LRQ entry at `generation_alloc`, or name the existing reverse map), and state it in LRQ §1.3/§1.4 and Parent §1.2b.

---

## MAJOR

### Seam class: W-row routing (parent §1.2b ⇄ child callee tables)

#### A9-2 [MAJOR][CONSISTENCY] A9-2 — `execute_vec_store`'s payload disagrees field-for-field across five declarations of the same W2 edge: `field_idx, chunk_idx` present at two, absent at three.

- Evidence: Block:375 (the interface contract) — ``execute_vec_store | in | (tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], vecMode, eew, nf, vl, vstart, nsLsElem, **field_idx, chunk_idx**, cluster_id, iq_local_id)`` (also StoreUnit:54, which is the callee that needs them); vs Parent:55 (W2, the router) — `execute_vec_store(tid, …, nsLsElem, cluster_id, iq_local_id)` — and VectorLSQ:48 (same edge, other callee) with the identical reduced form.
- Authority: Block:377 states the ruling the router misses: "The **STORE port carries two more members** … `field_idx` and `chunk_idx` … without them the Vector-STA cannot address a SEGMENT store's field group … Mechanism homes: LoadUnit §1.1, StoreUnit §1.1, **VectorLSQ §1.1**" — and VectorLSQ §1.1 is one of the sites that does not carry them. ReadOperand:84 compounds it: it claims its shown shape is "the same field spellings LoadUnit §1.1, StoreUnit §1.1, VectorLSQ §1.1 and the parent's W2 carry" — false across those four sites (StoreUnit alone adds the two fields).
- Impact: an implementer wiring from the router (W2) or from VectorLSQ under-delivers the port; SEGMENT/INDEXED store addressing becomes uncomputable at STA (Block's own consequence). Fix: add `field_idx, chunk_idx` to Parent W2, VectorLSQ §1.1, and ReadOperand's store signature (or state, in all three, that StoreUnit/Block are authoritative and the others are abbreviated views).

#### A9-3 [MAJOR][CONSISTENCY] A9-3 — W2's `execute_vec_store` target list names only VectorLSQ, while StoreUnit declares the same port as its W2 callee and no VectorLSQ→StoreUnit edge exists.

- Evidence: Parent:55 — "`execute_vec_store(...)` → VectorLSQ (E4a; same §20 M4 shape fields)" (the load side of the same row explicitly reads "→ VectorLSQ/LoadUnit"); vs StoreUnit:54 — `` `execute_vec_store` | Vector issue router (W2; Block §3.5(a) E4a) | … | `VStoreAddrPorts`/cycle ``.
- Corroboration: VectorLSQ §1.2's outputs (VectorLSQ:51-55) are `alloc_slot` only — no forward to StoreUnit; Block:551 routes "Issue/STA: `execute_vec_store` … → Vector-STA computes the uop's cflows (StoreUnit §3.1a)".
- Authority: ADR §20 M4 (the shape must reach "the two computations that need it" — one of them StoreUnit's flow enumeration).
- Impact: reading the router's payload cell alone, the vector-STA never receives its uop; the callee declares an edge the router does not fan out. Fix: write "→ VectorLSQ/StoreUnit" in W2's payload cell, symmetric with the load side.

#### A9-4 [MAJOR][CONSISTENCY] A9-4 — three cross-child edges exist at both child endpoints but have zero presence in the parent's W-table (the table the parent itself calls "who calls whom").

- Evidence: `set_reservation` — LoadUnit:83 `` | `set_reservation` | StoreUnit | `(tid, paddr, size, rob_idx)` …`` and StoreUnit:56 `` | `set_reservation` | LoadUnit s3 (LoadUnit §3.9) | `(tid, paddr, size, rob_idx)` ``; Parent grep: **0** occurrences of `set_reservation`. Same for `lrq_reissue`/`reissue_out` (LoadUnit:60 ↔ LRQ:68; Parent: 0) and `set_early_fired` (LoadUnit:85 ↔ LRQ §1.1; Parent: 0).
- Authority/precedent: Parent:76 (W19's own text) records that `set_executed` once "had 0 occurrences in this spec while VSQ §1.1 names StoreUnit as its producer" and was fixed as a defect (PAR-1) — the identical shape, three more times. ADR §20 G-19 is the counter-example of a sanctioned direct edge: it explicitly routed `alloc_tlb_txn` around the W-table *with a ruling*; these three have no ruling and no row.
- Impact: an implementer wiring from the parent misses three live LoadUnit↔LRQ/StoreUnit edges (LR value set at LR completion; the LRQ re-issue path; the `early_fired` write edge that H13 made load-bearing). Fix: add three rows (or one combined row) to §1.2b, or record a direct-edge ruling of the G-19 form.
- Related inconsistency: LRQ:42 asserts "the parent's W-table carries no W# for it [`write_resolved_addr`], and LoadUnit §1.2's row claims none" — but LoadUnit:71's row claims exactly that: "LRQ `generation_alloc` / `generation_hold` / `write_resolved_addr` | LRQ (**parent W6a**; LRQ §1.1)". One of the two statements is stale; pick one.

#### A9-5 [MINOR][CONSISTENCY] A9-5 — both endpoints cite parent W3 for the s3 `revoke` call; W3's payload cell does not carry it.

- Evidence: RAR:43 — `` `revoke` | LoadUnit s3 (W3 return path) | `(tid, entry_ids ≤ LoadPorts)` ``; RAW:45 — the same declaration; vs Parent:57 (W3) whose payload lists only `alloc_and_query`, `register`, `forward_query`.
- Impact: the row both callees name omits one of the two calls made on those ports; wiring from the row drops `revoke` (registrations never released on the replay/exception path). Fix: append "and the s3 `revoke(tid, entry_ids)` on the same ports" to W3's payload cell. (Responses `forward_resp`/`resp[slot]` are call returns, not separate routed edges — not flagged.)

#### A9-6 [MINOR][CONSISTENCY] A9-6 — `alloc_tlb_txn`'s two endpoints and Block's census all cite "(W4…)", but parent W4's payload never names it.

- Evidence: PSQ:40 — `` `alloc_tlb_txn` | StoreUnit STA s0 (W4 — the `write_addr` family) | `(tid, vsq_id, is_frag1)` → the allocated `tlb_txn` slot id …``; StoreUnit:67 — `` `alloc_tlb_txn` | PSQ (W4) ``; vs Parent:58 (W4), whose payload enumerates `store_addr_writeback`, `write_addr`, free-list/credit calls, `mark_store_addr_ready` — no `alloc_tlb_txn`, no `tlb_txn`.
- Authority: ADR §20 G-19 ruled the edge direct ("**Rejected:** a new parent W-row …" and "Parent §1.2b (the W4-family row **if one is needed** to carry it)"), Block:286 carries it in the census as an internal edge. So directness is sanctioned — but the citations then point at a row that does not carry the payload, and nothing in Parent acknowledges the direct edge exists.
- Impact: a reader following the citations into W4 finds no payload; a reader following Parent alone never learns the edge exists. Fix: either add a one-line clause to W4 ("plus `alloc_tlb_txn` — direct per ADR §20 G-19") or reword both citations to "(direct, ADR §20 G-19)".

#### A9-7 [MINOR][CONSISTENCY] A9-7 — Parent's W1 spells `alloc_store`'s key `sq_idx`; the callee declares `vsq_id`.

- Evidence: Parent:54 — "StoreSet `alloc_store(tid, pc, sq_idx, rob_idx, is_vector_uop?)` is the W1 store-dispatch call"; vs StoreSet:46 — `` `alloc_store` | `(tid, pc, vsq_id, rob_idx, is_vector_uop?)` ``.
- Authority: ADR §20's spelling sweep ("the former `sq_idx` spelling is the same key space and is now written as `vsq_id`" — applied to W4/`mark_store_addr_ready`, Parent:58); W1 was not swept. The value is identical (Block:122-123: `sq_idx`/`VsIdxW` are the same entry id), so drift is naming-only.
- Fix: rewrite W1's argument as `vsq_id`.

#### A9-8 [MINOR][CONSISTENCY] A9-8 — StoreSet declares `violation`'s first parameter as `store_pc` while its value everywhere else is a `vsq_id`.

- Evidence: StoreSet:47 — `` `violation` | `(store_pc, load_pc)` — the first operand's **meaning** is the store's PC; its **transport** is the store's `vsq_id` ``; vs Parent:62 (W7) — "the training call routes `violation(store_vsq_id, load_pc)`" (and StoreSet:93's own §3.2 heading uses `violation(store_vsq_id, load_pc)`).
- Authority: ADR §18 `[g-store-pc-carrier]` + §20's `nuke_out` re-key — the carrier is the VSQ id; the PC is resolved inside (§3.2 #0).
- Impact: the declared arity names a type the caller never sends; self-documented, but the signature row is the thing a callee-table reader trusts. Fix: rename the parameter to `store_vsq_id` in §1.1 (keep a gloss that its *meaning* is the store PC).

#### A9-9 [MINOR][CLARITY] A9-9 — W7's `violation_signal` payload description does not match Block §3.1's six-field external row.

- Evidence: Block:294 — `` `violation_signal | out | (tid, load_seq, load_pc, load_rob_idx, load_sre_id, kind)` ``; vs Parent:62 — "parent fires `violation_signal(kind='raw_nuke', payload=oldest violating load, rob_idx+sre_id per I13)`".
- Note: RAW's `nuke_out` (RAW:56) supplies `load_rob_idx/load_sre_id/load_pc/store_vsq_id` but no `load_seq`/`tid` on any detector path (`seqnum` is pass-through-only per Block:311); neither W7 nor W8 enumerates the external fields. Not raised higher because the port is frozen-v1 and the parent §1.1 deliberately does not restate external signatures.
- Fix: one sentence in W7/W8 naming which of Block §3.1's six fields each detector path supplies and what fills `load_seq`/`tid`.

### Seam class: key-space discipline

#### A9-10 [MAJOR][CONSISTENCY] A9-10 — the parent's W18b declares a `(rob_idx, uop_idx)` read of the Q-5′ table that its own W21, its own §3.7, Block §6.4 step 3, and the consumer (LoadUnit) all forbid or omit.

- Evidence: Parent:75 (W18b) — "**combinational reads keyed `lq_idx` (and `(rob_idx, uop_idx)` for the vector path — Block §6.4 step 3)**"; vs Parent:81 (W21) — "no consumer performs a `(rob_idx, uop_idx)` lookup on the table".
- Corroboration (bare cites): Parent:207 (§3.7 #3) — "The read edge (W18b): combinational, keyed `lq_idx`" (no pair); LoadUnit:140 — "keyed `lq_idx` … read combinationally here by both the scalar and the **vector** halves"; Block:543 (§6.4 step 3, the cited authority) states no key at all; Parent:98 declares the array `lq_idx`-indexed.
- Authority: ADR §17 `g-V5` / §16 `g-L15` — the pair resolves to `lq_idx` once, and the carrier is the `execute_vec_load` port, not a table read.
- Impact: three of four statements say `lq_idx` only; W18b's parenthetical invites a CAM keyed the architectural pair over an `lq_idx`-indexed array — the exact lookup W21 was ruled to forbid; the citation to Block §6.4 step 3 does not support it. Fix: delete the parenthetical from W18b (the vector path arrives at `lq_idx` via W2's payload, as W21 says).

### Seam class: frontier publication (seam 5)

#### A9-11 [MAJOR][CONSISTENCY] A9-11 — PSQ §3.8, the producer-side frontier section, opens with "The **four** ordering frontiers" while every other restatement (including PSQ's own §1.2) says five, and §3.8's bullet list has no `data_ready` bullet.

- Evidence: PSQ:246 — "The **four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready` — are VSQ-id prefix pointers per thread, **published by the parent**"; vs Parent:159 — "**The frontier count is FIVE** — … `data_ready (ADR §16 g-L11's fifth)`; a reader who finds "four" anywhere in the set has a stale copy".
- Corroboration (bare cites): PSQ:54 (same file's §1.2) — the parent derives "the **FIVE** VSQ-id prefix pointers"; PSQ:247's own walk says "the five pointers"; Block:80 (I17) lists five; LRQ:25 and VSQ:19 both say five; PSQ:368 (§8) registers `g-L11` as folding PSQ's `dataValid` fact. The §3.8 bullets (PSQ:250-253) enumerate only the four.
- Authority: ADR §16 `g-L11` (the fifth frontier; the count is load-bearing — "a consumer that reads the field as a closed set of four will not find the `C_FF` datum", Parent:38).
- Impact: the structure that produces the `dataValid` fact states its own frontier home as a closed set of four — precisely the stale-copy failure mode the ruling names. Fix: retitle to five and add the `data_ready` bullet (or point at §1.2's five-pointer row) in §3.8.

### Seam class: payload completeness at a declared consumer (seam 2/record)

#### A9-12 [MAJOR][SELFCONT] A9-12 — the load side has no carrier for `field_idx`/`chunk_idx`, and the open question is reported inside Block §3.5(a) but unregistered while §8 asserts zero open items.

- Evidence: Block:377 — "They ride `execute_vec_store` alone (**the load side's carrier is not ruled here — the load port row above is deliberately unchanged and the question is reported, not settled**)"; vs Block:626 (§8's gap register) — "**`g-7`, `g-9`, `g-10`, `g-13` are all RULED — no id in this file is open.**"
- Gap derivation (bare cites): `field_idx` exists on `VecLSQUop` at dispatch (Block:339) but no live load-side edge carries it — `execute_vec_load` omits it at Block:374, LoadUnit:59, VectorLSQ:47; it is per-uop, so `ls_insts[]` (VectorLSQ:70, cross-uop config only) cannot hold it; the IQ trio is `{entry_id, mb_index, dest_vec_reg}` (Block:383); yet the SEGMENT address formula the LDU consumes needs it (VectorLSQ:126 — `base + (e × (nf+1) + field_idx) × (EEW/8)`, "consumed by Vector-STA/LDU at cflow formation", VectorLSQ:118), and no derivation from `uop_idx` is stated anywhere.
- Authority: ADR §20 M4 (shape-on-port) ruled the shape group but not these two fields; ADR §13 R6/Q-4 gave `field_idx` its per-uop payload home on `VecLSQUop` only.
- Impact: SEGMENT loads have no specified carrier for the field selector — blocker-class if anyone trusts §8's "no open" claim; the defect against *this review's* rubric is that the question is "reported" in prose with no flag id and absent from the register. Fix: either extend `execute_vec_load` with `field_idx[, chunk_idx]` (mirroring the store row) or rule the `uop_idx → field_idx` derivation, and register it in Block §8 until ruled.

---

## MINOR

#### A9-13 [MINOR][SELFCONT] A9-13 — PSQ's interface tables declare no output row for `uop_drained`; the fire exists only in §3.5 prose, while both other endpoints declare the edge formally.

- Evidence: PSQ:61 (§1.3 CallerIfcCL Outputs) lists `dcache_store_pa_req`, the `translate_req` re-issue and `StoreDCacheResp` — no `uop_drained`; the fire is stated at PSQ:214 ("The pop FIRES the drained fact out … fires the parent's NEW W-row `uop_drained(tid, vsq_id)`"); vs VSQ:48 which declares the input row `` `uop_drained(tid, vsq_id)` — an INPUT the parent delivers (event edge) `` (Parent W20, Parent:78).
- Authority: the set's own H14 precedent — a port consumed/produced but absent from the interface table was ruled a defect (LRQ:164's H14 note); payload agreement itself is fine (`(tid, vsq_id)` at all three sites).
- Impact: the producer endpoint's port table cannot be read as the contract for this edge; a table-driven implementation of PSQ has no `uop_drained` output. Fix: add a §1.3 row `uop_drained(tid, vsq_id) → VSQ (W20)`.

#### A9-14 [MINOR][CLARITY] A9-14 — the ADR-assigned walk-drain signal name `tlb_walk_drain(tid)` appears only in DTLBProbeCL; its declared producer (the parent) and its cited consumer (LRQ) never use the token.

- Evidence: DTLB:151 — "**`tlb_walk_drain(tid)`**" with DTLB:156-158 naming "Producer: **The parent** … `LSQParentCL` §3.4 carrier (ii) / §1.2a W16" and "Consumers: … `LSQv2_LoadQueueReplay` §3.6/§3.10"; vs Parent:71/99, which describe the same event only as "walk-drain event (no outstanding `translate_req` of `tid` unanswered)" — the token `tlb_walk_drain` occurs 0 times in Parent and 0 times in LRQ.
- Authority: ADR §17 `g-P4` ("the walk-drain signal's name is the DTLBProbeCL E2 addendum's"); ADR §20 G-6 carried the naming assignment.
- Impact: cross-file joins by name fail: the producer's own rows cannot be found from the assigned name, and DTLBProbe's consumer pointer leads to a file that never names it. Fix: parent W16/§2 and LRQ §3.6 each cite `tlb_walk_drain(tid)` once at the definition site.

---

## Coverage (seams verified clean)

- **W-rows, payload-exact at both ends:** W1 `enq_alloc` fan-out (VLQ:33 / VSQ:36 / VectorLSQ:46 route-name split sanctioned by ADR §18) + W1's IQ echo `{cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg}` ⇄ Block:301 `iq_dispatch_echo` ⇄ Block §3.5(d):383-385 requirement (satisfied at Parent:54) ⇄ IQ:423-427 dispatch-echo write edge; W1 `reserve_credits` `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` (PSQ:39 = Parent:54 = VSQ:280, ADR §20 M2 landed); W1 `check_inst(tid, pc)` → `ss_dep{valid, sq_idx, strict}` composition (StoreSet:45 = Parent W18a = LoadUnit:140); W2a `vec_exec_context(tid, mb_index, vma_mask, old_vd)` (MergeBuffer:47 = Parent:56 = Block:402); W4 `write_addr` slot tuple and `≤ storeAddrPorts + VStoreAddrPorts` bound (PSQ:41 = Parent:58, ADR §20 M6); W4 `mark_store_addr_ready(vsq_id)` shrunk payload (StoreSet:19/46 = StoreUnit:70 = Parent:58, ADR §20); W4b `store_addr_writeback(tid, stores:[(rob_idx, vsq_id, paddr, byte_present, whole_line)])` (RAW:44 = Parent:80); W5 `mark_committed(tid, marks:[(lq_idx, rob_idx)] ≤ LoadPorts + VLoadPorts)` (VLQ:34 = MergeBuffer:57 = Parent:59); W6a `generation_alloc` payload + combinational `[(lq_idx, lrq_idx)]` return (LRQ:40 = LoadUnit:71/287 = Parent:60, ADR §14 R3-AMENDMENT); W6b/`enqueue` fate-edge (LRQ:39 = LoadUnit:76); W7 `nuke_out (…, store_vsq_id)` re-key (RAW:56 = StoreSet:93/97 = Parent:62, ADR §20); W12 `set_can_wb(tid, vsq_id)` with R1-amended triple gate (VSQ:46 = PSQ:44 = Parent:67); W14 `mdp_wakeup(tid, vsq_ids ≤ DependentBroadcastWidth)` (StoreSet:56 = LRQ:46 = Parent:69, ADR §20 field-name ruling landed); W15 `create_vec_load(seqnum, tid, dest_vec_reg, data, squashed, fault_info, vl_new)` (MergeBuffer:56 = WriteBack:63; G-15a narrowing consistent — `squashed` = below-vstart case only, `isSquashed` = redirect case, WriteBack:283/631); W16 `tlbi_inv(tid)`/`mark_stale(tid)` route-name split (Parent:71 = PSQ:46 = LRQ:44 = LoadUnit:62 = StoreUnit:59) and `stale_count`/`has_stale` symmetric exports (PSQ:56 = LRQ:70 = Parent:71, ADR §20 reconciliation landed); W18 `amo_old_value(sq_phys_idx, data, size)` (LoadUnit:84 = Parent:73); W18a/§2/§3.7 #1 Q-5′ field lists all end at `mb_index` (Parent:74/98/205 — C1-3 holds); W19 `set_executed(tid, uop_id, fault)` arity + zero-participation arm (VSQ:40 = Parent:76 = StoreUnit §3.5); W19b `set_store_delivery_done(tid, uop_id)` (VectorLSQ:64/148 = StoreUnit = Parent:77); W20 `uop_drained(tid, vsq_id)` payload agreement (Parent:78 = VSQ:48 = PSQ:214); W21/§3.7 #7 identity resolution via the W2 port (Parent:81/209 = Block:389).
- **Squash fan-out (seam 4, ADR §20 G-4):** the `(rob_idx, uop_idx)` pair key is carried consistently by every endpoint — Parent §3.2 preamble + orders 1-7c (Parent:117-148), VLQ `boundary_pos` (VLQ:36), VSQ/PSQ `boundary_vsq_id` (VSQ:38 / PSQ:45), LRQ:43/154, RAR:44, RAW:46, MergeBuffer:50, VectorLSQ:49, LoadUnit kill filter (LoadUnit:63/155), StoreUnit `rsv` clear (StoreUnit:165), StoreSet `squashed_sq_idx` (StoreSet:49, PAR-23 name seam self-documented). No consumer reads a key the producer does not carry.
- **Key-space elsewhere:** `nuke_out → store_vsq_id` (RAW:56 ⇄ StoreSet §3.2 #0); `block_ref` as VSQ id (LRQ:92, I17); `ss_dep.sq_idx` VSQ-id (StoreSet:45); `age_matrix` home VSQ (VSQ:59) consumed not owned (PSQ §3.8); `VSQIdW = n+2` (Block:124 = VSQ:158/190, ADR §20 G-18); `sq_phys_idx ≡ VSQ id` at PSQ:33, StoreUnit:101-102, W18/W18b; redirect register holds the pair (Parent:97 = §3.2 orders 3b/3c).
- **Frontier publication (seam 5), all five sites except PSQ §3.8's opener:** Parent §3.4 (Parent:159-173) ⇄ Block §0 I17 (Block:80) and §3.6 (Block:403-411) ⇄ producer facts PSQ §1.2/§3.8 conjuncts (`sta_done` ∧ universals; `drained = sta_done ∧ (link list empty ∧ ORB-empty)` with placeholder carve-out; settled escape; `psLsElem > 0` reading) ⇄ consumers: RAW registration/release on `visibility` with `st_addr_ready` diagnostic-only (RAW:61-63/100), LRQ `C_FF` on `data_ready ∨ sq_empty` / `C_ST` on `drain ∨ sq_empty` / `C_SMF` two-disjunct (LRQ:131-135), VSQ retire walk three-conjunct + live-set escape (VSQ:121-131), AMO-DRAIN `drain_frontier ≥ sq_snap` (LoadUnit:140/142, Block:528). Conjuncts identical everywhere checked.
- **Parameters (seam 3):** every child restatement checked agrees with Block §2 — `PSQSize=64/16`, `ORBSize = PSQSize/4` (16/4) with §20's size-vs-rationale split, `NSQSize = MaxFlowNum = 16` (Parent:197), `DTLBPorts = 7` (Block:218 = DTLB:41/176/205/222 = Parent:85 = PSQ:40 cite), `LRQSize=120/24` with `% free_width == 0` (Block:242; LQSupport/LRQ cite symbolically), `free_width=4`, `SSITEntries=1024 / LFSTEntries=64 / strictResetPeriod=8192 / StoreSetClearThreshold=250000` (Block:184-187 = StoreSet:24 CITOR), `VecUopEntries` fully tombstoned (0 live non-DELETED occurrences across the 15 specs), `LsInstEntries = ceil((VectorLsIqSize + NSQSize)/2)` (Block:183 = VectorLSQ:3), `MaxFlowNum = VLEN/8`, `NsLsElemW`, `TLBTxnN=4` (Block:134, PSQ defers), `TlbHintW`/`EpochW` off-tag both directions (Block:135-136), `LoadPorts=3 / storeAddrPorts=2 / VStoreAddrPorts=1 / VLoadPorts=1 / DependentBroadcastWidth=4 / VStoreDataPorts=1 / FlowIssueRate=1`, `MaxThreads=1`, `SSID=6`/`SSIDW` coupling. No divergent numeric restatement found; no "holds at every tier" claim survives where ADR §20 struck it (ORB absorb-claim correctly re-scoped at Block:176/196/245, VSQ:182).
- **External seams (all EXTERNAL, verified present and content-matching):** `DTLBProbeCL` — E2 addendum fully authored per ADR §20 G-6: `cmd ∈ {ld, st, atom_w}` (DTLB:25/39/60), `epoch` + `tlb_hint` on req and result with echo (DTLB:39/85/88-89/107), 8-field `translate_result` in identical order at Block:285 and DTLB:85, ADR-0022 tag `[is_sq][is_frag1][idx]` with M5 line-index note (DTLB:18, Block:133/143), `DTLBPorts=7` census (Block:218/256 = DTLB:41 = Parent:85), walk-drain name §3.5 (DTLB:147-160), `test_service_width.py` 7+1 case (DTLB:191). `IQ_Block_Spec` — dispatch-echo trio + addressing (IQ:423-429 ⇄ Block §3.5(d)), `VectorLsIqSize` declared IQ §9 (IQ:1278) and cited, not redefined (Block:182), G-5(ii) pair on both vector ports (Block:273/374-375). `ReadOperand` — five-operand vector set + full `execute_vec_load` signature matches Parent/LoadUnit/Block field-for-field (ReadOperand:87-92); only the store-side omission noted under A9-2. `WriteBack` — `create_vec_load` sink with `squashed`/`fault_info`/`vl_new` (WriteBack:63-66/627-631), `VLoadPorts` fire bound (WriteBack:969), §20 G-15a narrowing applied consistently.
- **TestbenchInjection:** `redirect(boundary …)` presented in `(rob_idx, uop_idx)` form as Parent §3.2's preamble claims (TB:104 ⇄ Parent:119); five frontier samplers incl. `data_ready` (TB:137); credit/ORB knobs are test-only watermarks (TB:115).

**Note on absent findings:** no ADR-§12–§20 ruling checked here is contradicted by the spec text on a payload or key (M1/M2/M3/M5/M6/G-1…G-22 application reads landed at every site sampled); the defects above are seam-declaration defects — mismatched or missing wiring declarations — not mechanism reversals.
