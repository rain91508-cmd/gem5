# LSQv2 Vector-Spec Fidelity + Coherence Audit (Phase-1, docs-only)

- **Scope:** `LSQv2_VectorLSQ_SubBlock_Spec.md` (VL), `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (VLQ), `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (VSQ) vs ADR 0043 (§1–§14) + plan-set + closure reviews.
- **Verdict summary:** The three specs are *high-fidelity* to ADR 0043 on every *rated* vector/cflow mechanism (cflow model, nsLsElem/psLsElem, free-list PSQ, R1/R4/R5/R6, G-11/G-12, CSR-gated LFST, NSQ vector-only, VLD-NSQ withdrawn). Residuals are **one in-spec inconsistency** (nuke-replay vs B-6 operand-no-reread), **one MISSING faithful-update** (vector-unaligned-raises, ADR §7, absent from all three), and several **ADR-silent / open items** the specs themselves flag (g-V4, g-10/g-20, g-21). No canonical file was edited.

---

## A. Faithful-update gaps (ADR/plan ref → status → spec evidence → note)

Legend: PRESENT = stated + correct; CONTRADICTED = stated but fights the ADR; MISSING = not stated where it should be; PARTIAL = stated only by cross-ref/owner-spec, not in these three.

| # | ADR/plan ref | Status | Spec evidence (file:line) | Note |
|---|---|---|---|---|
| A1 | §1 Vector-STA coalesces by 64B line membership; ≤1 byte/bank/beat; reverse bank map | PRESENT | VL:24 (cflow-compute boundary, line-membership coalescing + bank-conflict split); VL:124 (per-byte key set, "up to one byte per bank"); VL:110 (element→cflow map, STA-computed) | Bank geometry itself lives in ADR §1 / Block §0; the three specs reference it correctly. |
| A2 | §1 B-6 operand delivery: execute_vec_load/store carry base_vaddr/stride/idx_operand[≤VLEN]/vma_mask[VLEN]; read by ReadOperand Phase A; VectorLSQ never reads a reg; dispatch carries only reservation needs | PRESENT | VL:23 (B-6/Q39 operand delivery, "never reads a register"); VL:47-48 (execute payloads with uop_idx + full operand set); VL:120-121 (stride/idx from execute port, "never dispatch-time") | Fully present. |
| A3 | §1 replayed cflow re-translates from LRQ stored resolved addr; operand group never re-read on replay | PARTIAL (see B1) | VL:23, VL:104 ("operand group is never re-read on replay"); VL:130 ("Re-execution restarts cflow generation from scratch") | Conflict with G-6 nuke=refetch (B1). |
| A4 | §2 free-list PSQ: nsLsElem reserved at dispatch, released free += nsLsElem−psLsElem at STA; one PSQ entry/cflow | PRESENT | VL:16, VL:73 (nsLsElem ≤ MaxFlowNum), VL:96/VL:110 (release from PSQ free_credits); VSQ:18 (I1 reservation at admission edge); VSQ:95 (parent reads PSQ free_credits) | Correct. |
| A5 | §2 each uop allocates ONE VSQ entry at dispatch, in order | PRESENT | VSQ:18 (I1), VL:96 (ONE VSQ entry), VSQ:93-97 (enq_alloc carve) | Correct. |
| A6 | §2 ORB sizing = dispatch→STA window only, constant, independent of PSQSize | PARTIAL | Not restated in these three; referenced indirectly via PSQ/Block. VL:16 ("park in the NSQ — parent-owned") | Owner = PSQ/Block §2; these three correctly avoid asserting ORB sizing themselves. Acceptable but unverifiable from the three specs alone. |
| A7 | §2 masked-off/skipped flows allocate nothing; born-vec_inactive deleted | PRESENT | VL:16, VL:83 ("no PSQ entry, no LRQ entry, no credit consumed"), VL:98 ("supersedes prior born-vec_inactive"), VL:177/196 (vec_inactive retired) | Fully present; vec_inactive residue explicitly retired (grep: no live occurrence). |
| A8 | §2 dest_vec_reg rides MergeBuffer alloc_slot; reg_offset retired; one uop writes one VLEN reg | PRESENT | VL:55 (dest_vec_reg on alloc_slot, reg_offset retired by construction), VL:70 (record field) | Correct. |
| A9 | §2 STD pacing VStoreDataPorts + VStdEntries; B-10 admit folded into W1 echo; (old "loop-end ∧ all-STA-acked" struck) | PRESENT | VL:22 (V10 VStoreDataPorts=1; VStdEntries Block §2.2), VL:111/189/201 (old "loop-end" wording struck, replaced by STA-ack ∧ STD-trigger) | Spec correctly superseded the ADR §2 prose (see B2). |
| A10 | §2a Q5 drain order: cflows drain in VSQ order; ≤K=DcacheWritePorts beats/uop in flight; entry frees only when link-list drained∧freed∧ORB-empty | PRESENT | VL:143 (K=DcacheWritePorts, VSQ-ordered drain); VSQ:103 (FREE/DEALLOC = drained∧freed∧ORB-empty) | Correct. |
| A11 | §2a storesInFlight counts allocated cflow entries (not reserved credits) | PARTIAL | Owner = PSQ; not in these three. VSQ:103 references PSQ §3.5 drained fact. | Acceptable (PSQ territory) but not verifiable from the three. |
| A12 | §3 age matrix over VSQ ids; PSQ entry carries VSQ id; entries linked; VSQ holds link head | PRESENT | VSQ:59 (age_matrix HOME = this structure, M6), VL:110 ("linked per VSQ entry — the VSQ entry holds the link head") | Correct. |
| A13 | §6 NSQ vector-only; STA/STD halves park on credit shortfall; promotion in VSQ order; STA+STD promote together; VLD-NSQ WITHDRAWN; backpressure = VSQ full OR NSQ full | PARTIAL | VL:16/96 ("park in the NSQ — parent-owned"); VL:103 ("no load-side NSQ, no load-side ORB"); VSQ:18/95 (admission conjunction credits≥nsLsElem ∨ NSQ-slot-free) | Promotion-in-VSQ-order + STA+STD-together + explicit "VLD-NSQ withdrawn" sentence live in PSQ/parent, not these three. Backpressure formula in VSQ:95 is *more precise* than ADR §6's "VSQ full OR NSQ full" (see B3). |
| A14 | §6a VLQ per-uop mirror of VSQ; LRQ per-cflow | PRESENT | VLQ:10 (ONE entry per load uop, mirror of VSQ), VLQ:10/34 ("cflows never enter the VLQ; LRQ houses them"); VL:103 ("every load cflow allocates ONE LRQ entry at generation") | Correct. |
| A15 | §7 vector unaligned RAISES; UnalignQueue scalar-only; s0 check gains vector term; supersedes F-61/F-62 | **MISSING** | No statement in VL/VLQ/VSQ. grep: only "alignment never selects mode" (B-16) and "runtime alignment NEVER enter reservation" (I15) — neither states the raise. | **Gap:** the vector-unaligned-raise scope cut is absent from all three Vector specs. ADR §7 explicitly rejects F-61/F-62 (vector UnalignQueue merge) and routes the raise to LoadUnit/StoreUnit s0 — but a vector-spec reader has no pointer to it. Recommend VL §5 add "no vector alignment split; vector unaligned ⇒ raise (scalar UnalignQueue does not apply)". |
| A16 | §7a nsLsElem/psLsElem naming | PRESENT | VL:73 ("nsLsElem … ADR 0043 §7a"), VSQ:18/78 | Correct; naming sweep complete. |
| A17 | §8 D-1=B one ROB entry per vector INSTRUCTION | PRESENT | VL:28 (rob_idx shared, NOT uop-unique), VLQ:15, VSQ:15/77 | Correct; drives uop_id=(entry_id,uop_idx). |
| A18 | §8 R1 head-early per-uop drain; AMENDED §13 R5 store retire needs cflows PSQ-resident ∧ RAW-complete | PRESENT | VSQ:15-16 (R1 + R1-AMENDED), VSQ:105-115 (three-conjunct gate), VL:134 (store completes drain-side) | Correct. |
| A19 | §8 R2 drain-then-trap; vstart=uop_idx·(VLEN/EEW)+elem | PRESENT | VSQ:117, VL:130 | Correct. |
| A20 | §8 R3 post-vstart cancel; re-exec below vstart = no-access no-op | PRESENT | VSQ:118, VL:130, VLQ:86 | Correct. |
| A21 | §8 vstart three-case semantics (redirect/RAW-nuke=0; trap-resume; interrupt mid-drain) | PRESENT | VL:130, VSQ:132 | Correct (but nuke-replay address source under-specified, see B1). |
| A22 | §8 STD routing uop-granular vstd[uop] latch; per-cflow write_data via element→cflow map; ORB entries carry own data bytes; STD-before-STA temp-stored in ORB, routed at STA | PARTIAL | VL:25 (VStd latch, uop-granular), VL:110 (element→cflow map routes VStd loop); VL:64 (sta_acked/std_trigger_delivered flags) | The "ORB entry carries own data bytes / STD-before-STA temp-store in ORB" detail lives in PSQ/ORB spec, only hinted here (VL:64 "STD trigger delivered flag"). Acceptable (ORB ownership) but the three specs alone don't carry the STD-before-STA/ORB-data-only mechanism. |
| A23 | §9 vector stores DO get LFST entries; CSR-gated custom register; per-uop not per-cflow; SSIT PC-indexed; per-cflow RAW backstop | PRESENT | VL:150 (CSR-gated, per-uop, reverses "no MDP for vector stores"; SSIT PC-indexed; LFST perf-only, RAW backstop) | Correct and explicit. |
| A24 | §10 VSQ-only barrier placeholders; no PSQ slot/credit/NSQ/ORB; barrier_processed on VSQ ctrl | PRESENT | VSQ:146-157 (six companions; aq-load anchor shares load rob_idx), VSQ:24 | Correct. |
| A25 | §10 VSQ-id ordering frontiers; sq_snap becomes VSQ id; C_ST/C_SMF/C_MA/AMO-DRAIN arithmetic is_not_before over VSQ ids | PRESENT | VSQ:19 (I17 four pointers), VSQ:136 (sq_snap = VSQ id, sampled pre-own-reserve), VSQ:59 (age_matrix/is_not_before) | Correct. |
| A26 | §10 AMO-DRAIN scope = AMO+LR+SC; load half marked aq_class at dispatch; C_ST holds PA read until drain≥sq_snap; RMW once; NC/MMIO fault | PARTIAL | VSQ:24/155 (rl-stores/aq-AMOs keep real PSQ entries; aq-load anchor shares rob_idx); VSQ:233 ([g-14] sq_phys_idx re-key) | AMO-DRAIN mechanics (aq_class at dispatch, C_ST hold, C-2..C-10) live in PSQ/StoreUnit. VSQ references placeholders + aq-load anchor but does NOT list store-side aq_class/ss_dep/strictly_ordered fields in §2 state — these are carried by PSQ entry / parent pending table. Partially coherent (see C4). |
| A27 | §10 retention pkg: XS blanket NoSpec+BlockBack REJECTED; per-instruction aq/rl kept | PRESENT | VSQ:157 ("XS's blanket NoSpec+BlockBack is REJECTED") | Correct. |
| A28 | §10 squash fan-out gains LoadUnit/StoreUnit rows | PRESENT | VSQ:157 ("squash fan-out's LoadUnit/StoreUnit rows … are the parent's (C-11)") | Correct (cross-ref). |
| A29 | §11 TLBI stale-on-entry + epoch | PARTIAL | Owner = LRQ/PSQ; not in these three. VL:103 ("re-translates from LRQ stored resolved address" implies TLBI carriage). | Acceptable (LRQ/PSQ). |
| A30 | §11 cflow Nack entry-driven retry | PRESENT | VL:111 ("entry-driven retry — a Nacked cflow keeps its mark in the PSQ/ORB entry"), VL:148 (Store §5: Nacked store retries entry-driven) | Correct. |
| A31 | §11 credit-metered sizing PSQCredits≥MaxFlowNum, LRQ≥MaxFlowNum, MB≥8, RAR/RAW≥2; no instruction-level PSQ constraint | PARTIAL | VL:73 ("nsLsElem ≤ MaxFlowNum", Block §2.6 pin); VLQ:17 (VLQSize≥MaxFlowNum SUPERSEDED → per-uop bounds); explicit ≥8 / ≥2 numbers not restated in these three (Block §2.6 territory) | The three specs cite Block §2.6 for the pin but do not themselves restate the numeric config constraints. Coherent by reference; flagged PARTIAL for audit completeness. |
| A32 | §11 exec-context call ratified (vec_exec_context fired by parent W2a) | PRESENT | VL:56 (NOT produced here, parent W2a), VL:102-103 (parent fires it), VL:165 (assert NOT double-fired) | Correct. |
| A33 | §11 per-uop create_vec_load (Q40): fires when uop k bitmap fills; per-uop scoreboard ready-bit; vstart-resume below vstart re-issue no-access | PRESENT | VL:134 (ONE per-uop create_vec_load at bitmap fill), VLQ:34/86 (vstart-resume no-access), VL:167 (test) | Correct. |
| A34 | §12 R2 PSQ owns PSQCredits; parent reads it (no parent FF) | PRESENT | VSQ:95 ("credit term is the PSQ's free_credits, read combinationally by the parent; ADR 0043 §12 R2"), VSQ:190 ("No credit accounting here") | Correct. |
| A35 | §12 R3 LRQ entries allocate at GENERATION; s3 = replay re-enqueue only | PARTIAL | VL:103 ("every load cflow allocates ONE LRQ entry at generation; LRQ-full stalls at source") | Full R3 ruling (s3=re-enqueue only, free_count≥k combined prealloc) lives in LRQ spec; these three state the generation-site half. Acceptable. |
| A36 | §12 R4 RETIRE vs FREE are two named events; slot frees at fully-drained | PRESENT | VSQ:17/71/75/103 (three pointers, two events, allocated cleared only at dealloc), VSQ:199 (test_r4) | Correct and explicit. |
| A37 | §13 R6 vecMode=SEGMENT ∧ nf=0 is HARD RAISE (VectorLSQ §3.1 #1 contract assertion) | PRESENT | VL:85-89 (nf domain + R6 hard-raise), VL:95 (§3.1 #1 assert), VL:171/196 (test + HARD RAISE) | Correct and Spike-grounded. |
| A38 | §13 liveness invariant (ORB cflows cannot drain; promote-oldest keeps PSQ holding oldest ⇒ monotone) | PRESENT | VSQ:16(d) ("ORB cflows cannot drain … monotone, no deadlock"), VSQ:224 (liveness invariant cross-ref) | Correct. |
| A39 | §14 G-11 load uop-record frees at execute_vec_load accept | PRESENT | VL:105 (§3.2 #4, "frees at execute_vec_load accept"), VL:70/167/200 (record + test + CLOSED) | Correct. |
| A40 | §14 G-12 ordering marks (sq_snap/ss_dep/aq_class/strictly_ordered/pc) ride parent Q-5′ pending table; VecLSQUop shape-only | PRESENT | VL:47/103/70 (marks in parent pending table keyed lq_idx; record shape-only), VL:193 (struck from record) | Correct. |
| A41 | §14 G-13 cross-line scalar store high-side pipeline half | N/A (scalar) | Out of scope of the three Vector specs (vector unaligned raises, so no cross-line vector store). Owner = StoreUnit/Unify. | Not applicable; correctly not present in vector specs. |
| A42 | Binding term: nuke = squash + refetch unconditionally (G-6) | MISSING/Contradicted | VL:23/104 ("operand group never re-read on replay") vs VL:130 ("Re-execution restarts cflow generation from scratch") | G-6 not stated; the two sentences implicitly cover nuke (refetch, re-read operands) vs live-entry replay (no reread) but never disambiguate. See B1. |

---

## B. Internal inconsistencies (BLOCKER / MAJOR / MINOR)

**B1 — MINOR→MAJOR: "operand group never re-read on replay" (B-6) contradicts nuke = squash+refetch (G-6).**
- Evidence: VL:23 and VL:104 assert "a replayed cflow re-translates and re-queries from its LRQ entry's stored resolved address — the operand group is never re-read on replay." VL:130 states "Re-execution restarts cflow generation from scratch" for a redirect/RAW-nuke.
- The ADR §14 G-6 rules nuke = *squash + refetch, unconditionally* — a fresh dynamic instance with a fresh generation-time LRQ entry that **re-executes and therefore re-reads the operand group**; the "never re-read" sentence applies ONLY to live-entry LRQ replays (cause-driven re-issue, G-6's second clause). The VectorLSQ spec uses "replay"/"re-execution" interchangeably and never marks the operand-group-no-reread as live-entry-only. A vector implementer following VL:104 literally would omit the operand re-read on a RAW-nuke, breaking the G-6 fresh-instance contract.
- Fix: in VL:23/104 split "replay" into (a) live-entry LRQ re-issue (no operand re-read; re-translate from stored VA) and (b) nuke/redirect (squash+refetch; fresh LRQ entry; operands re-read by ReadOperand Phase A, per G-6). Add a G-6 cross-ref.

**B2 — MINOR: ADR §2 prose retains superseded "frees at loop-end ∧ all-STA-acked".**
- Evidence: ADR §2 (line 29) still reads "frees at loop-end ∧ all-STA-acked (the entry-driven Nack retry of §11 makes loop-end safe)"; the finalized spec struck it (VL:111/189/201 → "STA-ack ∧ STD-trigger-delivered"). The three specs are *correct*; the ADR prose is stale. Not a spec defect, but a doc-coherence dangling pointer — the ADR claims "all spec edits applied / consistent end-to-end" while carrying pre-R4 wording. Recommend the ADR §2 sentence be amended to point at the G-11/C1-2 form. (No canonical file edited per mandate.)

**B3 — MINOR: ADR §6 "backpressure = VSQ full OR NSQ full" is imprecise vs the spec's admission conjunction.**
- Evidence: VSQ:95 admission = `vsq_free ≥ |reqs|` AND `(PSQ credits ≥ nsLsElem ∨ NSQ-slot-free)`. The real backpressure is VSQ-full OR (credits<nsLsElem AND NSQ-full). ADR §6's "VSQ full OR NSQ full" drops the credit term and the AND. The spec is more correct; flag for ADR precision only.

**B4 — MINOR: store-side ordering marks (aq_class/ss_dep/strictly_ordered) have no home in the VSQ state table.**
- Evidence: VSQ §2 (Internal State, lines 73-85) enumerates `allocated/rob_idx/uop_idx/nsLsElem/barrier*/executed/fault` but **no aq_class / ss_dep / strictly_ordered** fields. ADR §10 marks the AMO load half `aq_class` at dispatch; G-12 routes the *load* uop's marks to the parent pending table, but the *store* uop's aq_class/ss_dep have no stated carrier in VSQ. They plausibly live on the PSQ entry (forwarding key, PSQ §3.3) — but VSQ never says so, and §1.3 frontier-facts row lists only `{executed, retired, barrier, barrier_processed}`. Coherence gap: the store-side aq_class carrier is unnamed in VSQ (cross-ref to PSQ pending). Not contradictory, just under-specified (see C4).

**B5 — NONE BLOCKER/MAJOR beyond B1.** The credit-flow, cflow, frontier, R1/R4/R5/R6, G-11/G-12 narratives are internally consistent across the three specs.

---

## C. Unclear / under-specified / not self-contained

- **C1 — nuke-replay address source not reconciled (see B1).** VL:23/104/130 must distinguish live-entry LRQ replay (re-translate from stored VA, no operand re-read) from nuke/refetch (fresh instance). Currently three sentences that can be read as one mechanism.
- **C2 — g-V4 (store-side completion/STA-ack/STD-trigger notification surface) is ADR-silent and flagged open in BOTH VL and VSQ.** VL:64 ("the general STA-ack/STD-trigger notification surface is unnamed — flagged §8 #4"); VL:203 (g-V4 open); VSQ:40 ([g-V4-adjacent], `set_executed` shape flagged). The *rule* (fire at uop completion edge, StoreUnit sole producer) is given; the physical callee shape is not. Not self-contained for implementation; needs the parent W-table row.
- **C3 — g-10 / g-20 credit_return composition pending ratification.** VSQ:47/129/237 ([g-20]) states the conserving composition (outstanding credit: full nsLsElem for not-yet-STA'd, per-psLsElem for STA'd) and flags it for ratification. The mechanism (one carrier, VSQ-computed) is G-10-ratified; the *arithmetic* is not yet architect-ratified. The spec implements it but labels it unratified — a live open item, not a contradiction.
- **C4 — store-side aq_class/ss_dep/strictly_ordered carrier unnamed (see B4).** VSQ §2 state omits them; ADR §10 expects them at dispatch. Needs either a VSQ field or an explicit "carried by PSQ entry / parent pending table" statement.
- **C5 — g-21 (parent-side G-3 publication row unedited).** VSQ:238 ([g-21]) notes the parent §3.4 publication table still lists only three frontiers (no `retire_ready`), and Block §0 is the only home of the fourth pointer. The VSQ walk reads `retire_ready` (VSQ:49/109) but the carrier row is not yet in the parent/Block specs. Cross-family open item — this audit's three specs are internally consistent but depend on an unedited parent.
- **C6 — g-dealloc-source (PSQ drained-fact back to VSQ).** VSQ:235 ([g-dealloc-source]) — the physical surface carrying the PSQ per-VSQ drained fact to the VSQ FREE/DEALLOC step has no parent W-row yet. Mechanism stated (§3.2 #1a), routing row pending parent edit.
- **C7 — vector unaligned raise not stated (see A15).** No self-contained pointer from the Vector specs to the LoadUnit/StoreUnit s0 vector-alignment term; an implementer of VL could assume a vector UnalignQueue path (which ADR §7 explicitly deletes). Add an explicit "vector unaligned ⇒ raise; no vector UnalignQueue" sentence to VL §5.
- **C8 — §8 STD-before-STA / ORB data-only entry detail absent from the three specs.** The mechanism (early STD temp-stored in ORB entry data-only, routed at STA) is only hinted (VL:64 std_trigger_delivered flag). The three Vector specs reference but do not define it. Acceptable (ORB ownership) but not self-contained.
- **C9 — v1 residues:** grep confirms no live `numLsElem`, `paddr2`, or `vec_inactive` in the three specs (all explicitly retired at VL:177-196). Clean. No dangling v1 term remains.

---

## D. Coherence assessment (VectorLSQ ↔ VLQ ↔ VSQ ↔ Parent/Store/Load)

- **Naming:** `uop_id := (entry_id, uop_idx)` is ONE definition used identically in VL:28/70, VLQ:34, VSQ:77/H5. `nsLsElem`/`psLsElem` consistent across VL/VSQ. `sq_phys_idx` re-keyed to VSQ id (VSQ:233 [g-14] status: agreed). `lq_idx`/`vsq_id` as the record keys consistent. No naming drift.
- **Cflow model:** VL asserts cflow compute is NOT here (VL:24, M2) and lives in StoreUnit/LoadUnit §3.1a; VLQ and VSQ consume the produced LRQ/PSQ entries. Coherent: VL = record agent, VLQ/VSQ = ledgers, cflow physical structs = LRQ/PSQ (external). The three specs do not over-step ownership.
- **Credit flow:** reservation at dispatch (VL:96, VSQ:95/97), release at STA (VL:110), free-counter owned by PSQ read by parent (VSQ:95/190, ADR §12 R2). The cancel return (G-10) computed in VSQ, added in PSQ (VSQ:47/129). Coherent across VL/VSQ/PSQ boundary; [g-20] arithmetic the only open.
- **Frontiers:** four VSQ-id prefix pointers (st_addr_ready/drain/visibility/retire_ready) stated in VSQ:19/49; `sq_snap` = VSQ id sampled pre-own-reserve (VSQ:136, R1). The VSQ walks `retire_ready` for the R1-amended gate (VSQ:109). Coherent with ADR §10/§13/G-3 — *except* the parent publication row for `retire_ready` is unedited ([g-21], C5).
- **NSQ:** vector-only, STA/STD park on credit shortfall (VL:96, VSQ:95); VLD-NSQ withdrawn, LRQ-full stalls at source (VL:103, VLQ:10). Coherent; NSQ promotion mechanics live in parent/PSQ (not in these three, acceptable).
- **R1/R4/R5/R6:** fully coherent across VL (§3.6 store completion, §3.2 load free), VLQ (completion-driven dequeue, R2 analog hold), VSQ (retire/free split, amended gate, R6 assert). No cross-spec contradiction.
- **G-11/G-12:** load record free at execute_vec_load accept (VL:105) and ordering marks in parent pending table (VL:47/103) are coherent and self-consistent; VSQ carries the store-side `executed`/credit but not the store-side aq_class (B4/C4).
- **Verdict:** The three Vector specs are *mutually coherent and coherent with the Parent/Store/Load contract on every rated mechanism*. The only cross-boundary looseness is (a) the unedited parent `retire_ready` row [g-21] and (b) the unnamed store-side aq_class carrier [B4] — both are parent/PSQ edits, not defects in these three. The single genuine in-spec defect is **B1** (nuke-replay vs operand-no-reread).

---

## E. Top findings summary (severity)

1. **[MINOR→MAJOR] B1** — VL:23/104 "operand group never re-read on replay" contradicts G-6 nuke=squash+refetch (operands re-read). Split live-entry replay vs nuke-refetch; add G-6 cross-ref.
2. **[MISSING] A15** — Vector-unaligned-raises (ADR §7) absent from all three Vector specs; add explicit "vector unaligned ⇒ raise; no vector UnalignQueue" pointer.
3. **[MINOR] B2** — ADR §2 prose still says "frees at loop-end ∧ all-STA-acked"; spec correctly superseded it (VL:111/189/201). ADR-documentation drift only.
4. **[MINOR] B3** — ADR §6 "backpressure = VSQ full OR NSQ full" imprecise vs VSQ:95 admission conjunction (drops credit term + AND).
5. **[MINOR] B4/C4** — VSQ §2 state omits store-side aq_class/ss_dep/strictly_ordered carrier (ADR §10 expects them at dispatch). Name the carrier (PSQ entry / pending table).
6. **[OPEN] C3/g-20** — credit_return composition (G-10) implemented but flagged unratified in VSQ:47/129/237; needs architect sign-off on the arithmetic.
7. **[OPEN] C2/g-V4** — store-side STA-ack/STD-trigger / set_executed notification shape ADR-silent; flagged open in VL:64/203 + VSQ:40. Parent W-row needed.
8. **[OPEN] C5/g-21** — parent §3.4 publication table lacks `retire_ready` row; VSQ:49/109 already consumes it. Cross-family parent edit pending.
9. **[OPEN] C6/g-dealloc-source** — PSQ→VSQ drained-fact routing row unedited in parent. Mechanism stated, routing pending.
10. **[PARTIAL] A22/C8** — STD-before-STA / ORB data-only entry mechanism only hinted in the three specs (owner = PSQ/ORB); not self-contained from these three alone.
11. **[PASS]** nsLsElem/psLsElem reservation+release, free-list PSQ, R1/R4/R5/R6, G-11, G-12, CSR-gated LFST, NSQ vector-only, VLD-NSQ withdrawn, age_matrix/VSQ-id frontiers, create_vec_load Q40 — all PRESENT and correct.
12. **[CLEAN] C9** — no live v1 residues (numLsElem/paddr2/vec_inactive) in the three specs; all explicitly retired at VL:177-196.
