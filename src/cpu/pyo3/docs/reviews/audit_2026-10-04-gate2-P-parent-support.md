# Gate-2 audit — family P (parent + support + predictor + harness) against ADR 0043 (2026-10-04)

Wave 2 of the Gate-2 spec-edit batch. Implementer: Gate-2 family-P agent (single assignment).
Authority: ADR 0043 (`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`) — every edit below is a translation of ruled content; no mechanism was invented. Where the ADR is silent the item is a FLAGGED GAP (g-2/g-3/g-5/g-7/g-9/g-10 carried from the Wave-1 Block audit [g-* numbering kept stable]; plus this wave's new flags), not resolved here. Vocabulary and structural homes follow the Wave-1 Block edit (`audit_2026-10-04-gate2-block.md`) and its post-audit spec: NSQ home = parent §3.6, ORB home = PSQ spec §3.6, param names `nsLsElem`/`psLsElem`/`PSQCredits`/`ORBSize`/`NSQSize`, the parent publication table (3 VSQ-id frontiers + `rob_head` + `tlb_walk_done` + `mb_free_count`; `st_data_ready_vec` RETIRED).

Files audited (this family, 6): `LSQv2_LSQParentCL_SubBlock_Spec.md`, `LSQv2_LQSupport_SubBlock_Spec.md`, `LSQv2_LoadQueueRAR_SubBlock_Spec.md`, `LSQv2_LoadQueueRAW_SubBlock_Spec.md`, `LSQv2_StoreSetCL_SubBlock_Spec.md`, `LSQv2_TestbenchInjection_Spec.md`.

Class key: **CONTRADICTS** (spec said the opposite) / **MISSING** (ruled content absent) / **SUPERSEDED** (prior ruled/specified mechanism retired) / **ALIGNED** (already consistent — verified, no edit or vocabulary-only).

## A. LSQv2_LSQParentCL_SubBlock_Spec.md

| # | ADR §clause | Spec §section (old) | Class | Edit applied |
|---|---|---|---|---|
| A-1 | §11 publication table (Q38; 3 frontiers + `rob_head` + `tlb_walk_done` + `mb_free_count`; `st_data_ready_vec` RETIRED) | §3.4 (W17 status aggregation only) | MISSING / SUPERSEDED | New §3.4 publication table (7 rows incl. the retired `st_data_ready_vec` with "no consumer may read it"); `tlb_walk_done` added to W16; §1.2a read mesh routes the frontiers/`rob_head`/`ld_wb_ptr` |
| A-2 | §6 NSQ (vector-only; VSQ-order promotion; STA+STD together; scalar IQ stall; dispatch backpressure VSQ∨NSQ) | absent (spec said "no per-entry state") | MISSING | New §3.6 (6 rules); `state_nsq` in §2; W1/W13 rows; §0 V10 note (parent never sees flows or cflows); home decision recorded per Block §3.6 |
| A-3 | §11 store admission (Q34: credit edge + NSQ slack; credits taken at admission edge; child hard-raise stays as assert; free list never negative) | §3.1 #1–#3 (`reqNum=1`, per-flow range, all-or-nothing on structure free counts) | CONTRADICTS | §3.1 rewritten: scalar 1 credit; vector conjunction `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)` at the same edge; load conjunction + `mb_free_count`; `state_psq_credits` in §2 (init PSQSize+ORBSize, STA-time release, drain frees, never negative) |
| A-4 | §2 (ONE VSQ entry/uop; free-list PSQ; STA-time cflow allocation) | §0 V1′/I1 (per-flow ranges); §3.1 #2 ("computes the range") | SUPERSEDED | §0 rows struck/annotated; W1 per-uop `enq_alloc`; W4 carries free-list allocation at STA + credit release |
| A-5 | §10 VSQ-only placeholders (Q26; supersedes ADR 0041 PSQ-slot shape; anchor rob_idx routing, C-12) | §0 ADR 0041 row (`reqNum = 1`); §3.1 #1 (store path `barrier=True`) | SUPERSEDED | §0 annotated; §3.1 #1b (no credit, never NSQ/ORB, scalar-only, anchor shares load rob_idx); §3.3 `nonSpecInstReady` routes to the VSQ placeholder entry; test row `test_placeholder_routing.py`; [g-10] setter form flagged |
| A-6 | §10 squash fan-out gains LoadUnit/StoreUnit rows (C-11; committed-redirect register publisher named) | §3.2 table (9 children; no LoadUnit/StoreUnit) | MISSING | §3.2 rows 3b/3c + 7b (NSQ); §1.2a mesh names `state_redirect_rob_idx` with the parent as publisher (L8/F-12); `state_redirect_rob_idx` in §2 |
| A-7 | §11 violation arbiter (Q31: class-pending bits; detectors never drop own; RAW>RAR loser held; same-class retry covered-window rule; StoreSet trains per PRESENTED payload) | §3.5 (one payload register; "second violation before ack dropped (v1 rule)"; W9 same wording) | CONTRADICTS / SUPERSEDED | §3.5 rewritten (5 rules); W7/W8/W9 re-worded (per PRESENTED payload); §7 records the v1 drop-rule supersession |
| A-8 | §1/§8 commit interactions (R1 executed-gate head walk; retire_pos advisory Q-6; D-1=B) | §3.3 (Σ`reqNum` physical retire pointer; `set_canWB(range)`) | CONTRADICTS | §3.3 rewritten: rob-keyed per-uop executed-gate walk; `set_canWB` on the cflow link list (VSQ link head); `retire_pos` advisory |
| A-9 | §1 operand delivery (B-6/Q39: `execute_vec_load/store` full operand set; `vec_exec_context`; ReadOperand Phase A) | W2 (`execute_vec_load` bare; `execute_vec_store_addr`) | CONTRADICTS | W2 carries the Block §3.5(a) signatures incl. `old_vd`; new W2a (`vec_exec_context` with `execute_vec_load`); W15 per-uop `create_vec_load` (Q40) |
| A-10 | §6a/§2a (LRQ generation-side backpressure; `storesInFlight` counts allocated cflows; K beats; R1 drain) | W6 ("always ready (I12)"); W10 (`storesInFlight` cap) | CONTRADICTS | W6 rewritten (LRQ-full stalls generation at source); W10 rewritten (VSQ-order beats, K = DcacheWritePorts, count = allocated cflows); W11 MergeBuffer scatter via reverse bank map |
| A-11 | §10 AMO package (C-2 RMW hook `amo_old_value`; C-10 `translate_req` 3-valued cmd; W18) | absent (no LoadUnit→StoreUnit edge) | MISSING | New W18 (`amo_old_value` at final completion, Q-5′ pairing); §1.3 `translate_req` cmd ∈ {ld, st, atom_w} + epoch-stamped responses; [g-5] beat-width flag on `dcache_store_pa_req` |
| A-12 | §11 TLBI (stale-on-entry + epoch; `tlbi_sync_comp` = zero stale across LRQ/PSQ/ORB) | W16 (`tlbi_inv` → LoadUnit+StoreUnit pipelines; `has_stale` AND over children) | CONTRADICTS | W16 rewritten (marks on LRQ/PSQ/ORB entries; `tlb_walk_done` pulse; `tlbi_sync_comp` = zero stale across three structures); §0 ADR 0013/0020 row annotated |
| A-13 | §11 `fu_early_complete` entry-deduped compensation | §3.2 (v1 compensating `fu_real_complete` only) | MISSING | §3.2 gains the LRQ-`early_fired`-deduped compensation sentence (mechanism detail in LoadUnit/LRQ specs) |
| A-14 | §11 `bc_free_sq_entries` under credit metering | §3.4 (min of VSQ virtual-free and PSQ physical-free) | CONTRADICTS / FLAG | v1 min() form struck; **[g-7]** the published quantity is ADR-silent — flagged in §2/§3.4/§8, not invented |
| A-15 | §6/§2a NSQ sizing | absent | FLAG | `NSQSize` referenced; value TBD **[g-3]** (§3.6 #4, §8) |

## B. LSQv2_LQSupport_SubBlock_Spec.md

| # | ADR §clause | Spec §section (old) | Class | Edit applied |
|---|---|---|---|---|
| B-1 | §2/§5 (PSQ + ORB free-list managed; free-list primitive shared) | §1.1 ("instantiated by RAR, RAW, LRQ"); header consumer list | MISSING | §1.1 consumer list + PSQ (STA-time per-cflow, `storeAddrPorts`-width) + ORB; header + intro re-scoped; §0 ADR 0043 row |
| B-2 | §2 credit arithmetic location (parent/PSQ, not the support lib) | absent | MISSING (boundary) | New §1.1a: `PSQCredits` is NOT a FreeList instance — parent's counter (LSQParentCL §2); FreeList = slot-id primitive; capacity-consistency assert named; the ORB linked-list boundary flagged |
| B-3 | §3 pre-computed age matrix over VSQ ids | absent (no statement) | MISSING (home check) | §3.5 cross-ref: the age matrix is the **PSQ spec's** (PSQ §3.3; Block §0 row; Wave-1 inventory) — not a support-lib primitive (keys on VSQ ids; sole consumer the forwarding CAM). §5 note added |
| B-4 | F-48 `can_allocate` wrap discipline (response doc, still applicable) | §1.1/§2/§3.5 (modular arithmetic on non-power-of-two sizes) | CONTRADICTS | Monotone-extended-counter discipline stated in §1.1 + §2 + §3.5 (the VLQ's own pattern — the per-uop VLQ and the PSQ/ORB free lists consume the same primitive); `test_freelist.py` wrap case |
| B-5 | §4 RAW line granularity (F-59/F-60 fragment slots superseded) | §5 (silent on fragments) | SUPERSEDED | §5 note: no key/mask variant added for per-fragment payload slots; keys serve line granularity |
| B-6 | §2/§5 free-list primitive at PSQ/ORB sizes | §6 (`test_freelist.py` only) | MISSING | New `test_psq_orb_freelist.py` (same primitive at both sizes; credit-vs-freelist capacity consistency) |

## C. LSQv2_LoadQueueRAR_SubBlock_Spec.md

| # | ADR §clause | Spec §section (old) | Class | Edit applied |
|---|---|---|---|---|
| C-1 | §6a registration per cflow (rides the LRQ entry; line-granular keys) | intro + §3.1 #1 (per-load-pass; fragment pairs implicit in §3.5) | CONTRADICTS / SUPERSEDED | Intro + §0 ADR 0043 §6a row; §1.1 payload gains `lrq_idx` + line-granular paddr; §3.1 #1 per-cflow rule (N cflows ⇒ N registrations); §5 fragment-pair notion struck |
| C-2 | §6a/§0 (a 64 B line never crosses a page — ONE entry per cflow, no fragment pairs) | §3.5 ("misaligned replay occupies a head+tail pair of entries") | SUPERSEDED | §3.5 re-scoped to line-crossing cflow-pair occupancy; §5 strike row; `test_per_cflow_registration.py` (incl. line-crossing scalar = ONE registration) |
| C-3 | §11 RAR/RAW throughput knobs (occupancy ≤ LRQSize; hard ≥ 2) | §0 V13 (no knob class); §3.5 (margin as a liveness matter) | MISSING | §0 + §3.5 re-classed: throughput knob, occupancy ≤ LRQSize, hard floor ≥ 2, Nack replay the liveness backstop |
| C-4 | §11 violation register (flushAfter payload via the class-pending arbiter) | §1.4/§5 (W9 merge of RAW+RAR arbitration) | ALIGNED (re-pointed) | §0 row + §5: arbitration policy is the parent's (LSQParentCL §3.5) — RAR only detects; wiring rows W9 added to header |
| C-5 | §5/§0 NC exemption unchanged (preset released; F-39 wording) | §3.1 #2 (self-contradictory justification) | ALIGNED (wording) | F-39 correction applied: the preset makes an NC entry matchable by an older same-key query ⇒ conservative benign flushAfter |
| C-6 | — | §5 `ldld_vio_check_enable` "not a CSR" | ALIGNED (wording) | F-40: XS CSR described accurately; v2's construction-time choice recorded |

## D. LSQv2_LoadQueueRAW_SubBlock_Spec.md

| # | ADR §clause | Spec §section (old) | Class | Edit applied |
|---|---|---|---|---|
| D-1 | §4 RAW per cflow (one payload slot per cflow, line-granular, conservative XS §7.3 parity; F-59/F-60 per-fragment slots superseded) | intro/§1.1 payloads (per-load; `paddr, byte_mask`); §2 CAM row (24-bit key + byte mask) | CONTRADICTS / SUPERSEDED | Header + intro re-worded (per cflow; F-59/F-60 collapsed); §1.1 `register`/`store_addr_writeback` payloads re-keyed (`paddr(line)`, `byte_present`, `vsq_id`, `lrq_idx`, per-cflow slots); §2 CAM row line-granular; §5 records the supersession + F-60 budget dissolution; `test_registration_condition.py` per-cflow row |
| D-2 | §4 intra-uop match guard at RAW query AND registration eligibility (line match ∧ bitmap overlap ∧ different VSQ uop; replaces v1 AMO self-skip and `d_sq==0` exclusion, I16) | §3.1 (no guard); §3.3 P1 (no self-skip); A-17's `d_sq==0` belt-and-braces | MISSING / SUPERSEDED | §0 I16 row; §2 `vsq_ref` field; §3.1 #1 eligibility form; §3.3 P1 guard (`entries[i].vsq_ref ≠ S.vsq_id`) with the NOT-a-load-self-skip note; §5 subsumption note; §7 records the strike; NEW `test_intra_uop_guard.py` |
| D-3 | §10 VSQ-id frontiers (I17: `sq_snap` is a VSQ id; release test `is_not_before(st_addr_ready_frontier, sq_snap)`; parent publishes) | §1.3 (`st_addr_ready_ptr` "input from PSQ"); §3.1/§3.2 (frontier space unstated) | MISSING (re-key) | §0 I17 row; §1.3 renamed `st_addr_ready_frontier`, producer = parent publication table (LSQParentCL §3.4); §3.1 #1/§3.2 #1 `is_before`/`is_not_before` over VSQ ids; §5 notes the frontier is never a PSQ-position pointer |
| D-4 | §4 matched-delay argument re-stated at cflow granularity | §4 (load/store pair granularity) | ALIGNED (re-stated) | §4 re-worded: the N/N+1 pairing holds per (load cflow, store cflow) independently of uop split count |
| D-5 | §11 RAW throughput knob (occupancy ≤ LRQSize; hard ≥ 2; Nack backstop) | §1.3 `raw_full` (no class statement) | MISSING | §0 + §1.3 knob classification |
| D-6 | §11 violation register / training (StoreSet trains per PRESENTED payload, Q31) | §3.4 ("exactly once per nuke") | CONTRADICTS | §3.4 re-worded (once per PRESENTED payload; covered same-class retry does not double-train; parent's arbiter named); §0 W7 row; `test_nuke_payload_and_mdp.py` updated |
| D-7 | §11/ADR 0018 addressed CBOs (whole-line bitmap cflows) | §0/§3.3 P1 (`whole_line` per ADR 0018) | ALIGNED (vocabulary) | §0/§3.3 P1 re-glossed "CBO store cflow" (whole-line bitmap, ADR 0043 §11); `test_cbo_line_match.py` row updated |

## E. LSQv2_StoreSetCL_SubBlock_Spec.md

| # | ADR §clause | Spec §section (old) | Class | Edit applied |
|---|---|---|---|---|
| E-1 | §9 CSR-gated vector LFST entries (Q16: per-uop NOT per-cflow; SSIT PC-indexed thrash rationale; vector-load SSIT at instruction PC; RAW query backstops; performance-only) | absent (scalar-only predictor) | MISSING | Header + intro (ADR 0043 §9 summary); §0 row; §1.1 `check_inst`/`alloc_store` vector semantics (instruction-PC query; per-uop LFST write gated on the CSR; never per-cflow; CSR-off = untracked, RAW alone orders); NEW `test_vector_lfst_csr.py`; `test_clear_lfst_fires.py` vector row |
| E-2 | §11 StoreSet trains per PRESENTED payload (Q31) | §0 W-row + §1.1 + §3.2 ("exactly once per nuke") | CONTRADICTS | Header/intro/§0 W7 pin/§1.1 `violation` row/§3.2 preamble re-worded (once per PRESENTED payload; merge + covered-window drop happen before the call; a held RAR loser is a different class and never trains RAW); `test_violation_training.py` per-payload row |
| E-3 | §9 the LFST CSR register (config parameter row; name/address = Wave-1 g-9) | §5 ("no CSR side effects modeled") | MISSING / FLAG | §5 exception carve-out (the ONE CSR-modeled control); Block §2.3 cross-ref; **[g-9]** flagged in §5 + §8, no value invented |
| E-4 | F-32 `updateLFST` misnomer (response doc; un-ruled) | §1.1 `updateLFST` (does not update the LFST) | FLAG | §5 F-32 gap row + §8 open item — **flagged, NOT renamed** (the response-doc fix was never ADR-ruled; a rename breaks the shared W4 pin) |
| E-5 | §9 `clear_lfst` unchanged | §3.4 (unconditional clear) | ALIGNED | Verified unchanged; `test_clear_lfst_fires.py` gains a vector-uop row (CSR on) |
| E-6 | §6a MDP/ordering gates per-uop (Block §6.4 step 3 — consumer side) | §3.5 strict gate (scalar framing) | ALIGNED (cross-ref) | §1.1 vector `check_inst` row points the gate at LoadUnit's per-uop form (Block §6.4 step 3) |

## F. LSQv2_TestbenchInjection_Spec.md

| # | ADR §clause | Spec §section (old) | Class | Edit applied |
|---|---|---|---|---|
| F-1 | §1/§2a responder serves cflow beats (dcache VLEN-bank-parallel beats, one per cflow; K-beat discipline; UnalignQueue second-PA drain order) | §4 (per-request `memory_type` recording only) | MISSING / FLAG | §4 #6 (cflow beats, bank-parallel, K-beat assert, VSQ-order assert, [g-5] conditional beat-width obligation) + #7 (UnalignQueue low-then-high order); §0 rows; counters `cflow_beat_count`; `test_responder_memtype.py` extended |
| F-2 | §2.5/Q-9 PMA truth-table injection (hand-written oracle) | §2 (PMA injection present; no oracle rule) | ALIGNED (+Q-9 wording) | §0 Q-9 row; §4 #1 hand-written-oracle discipline; `test_pma_injection.py` literal-table row |
| F-3 | §1 operand delivery + §8 commit (vector uop stub: E4a ports `base_vaddr/stride/idx_operand/vma_mask` (+`old_vd`); `vec_exec_context`; per-uop `create_vec_load` Q40; `nsLsElem`; instruction→uops decomposition; B-15 no-`vl`-term; B-16 vecMode-at-decode; vector unaligned raises) | §3 (stub calls `execute_vec_load(lsq_idx_start, base_vaddr, index_data, tid, ...)`; computes `numLsElem` from `(VLEN, EEW, vecMode, vl, nf)`; per-flow store data; range negative cases) | CONTRADICTS | §3 rewritten (decomposition row; E4a signatures + `vec_exec_context` + once-per-uop STD; `nsLsElem` derivation without `vl` (B-15); B-16 note; credit/admission observability; per-uop completion; bank-conflict + vector-unaligned-raises knobs); range negative case retired with the range echo |
| F-4 | §11 ADR 0022 tag + epoch on translate responses | §4 #3 (E2 responder, no epoch) | MISSING | §4 #3 (responder epoch counter advances on `tlbi_inv`; tag echoed never fabricated; stale-epoch discard asserted); §0 row; `epoch_stale_drop_count` |
| F-5 | §11 addressed CBOs (maintenance-action responder for CBO drains; cbo.zero = real zeros) | §4 (silent on CBO) | MISSING | §4 #8 (clean/flush/inval = action not write; zero = real zeros; `cbo_action_count`; FENCE≠CBO VSQ-entry assert); `test_responder_memtype.py` row |
| F-6 | D-1=B + per-uop emission (one shared rob_idx per instruction) | §3 (`emit_vec_instr` "non-overlapping ranges") | CONTRADICTS | §3 API row: consecutive `uopIdx`, ONE shared `rob_idx` (D-1=B); range language struck |

**Flagged gaps carried into this family (ADR-silent; NOT resolved here — for the architect):**
- **g-3** `NSQSize` numeric value (parent §3.6 #4, §8).
- **g-5** Cflow beat payload width vs the frozen 64-bit `StoreToDCacheReq.data` (parent §1.3/§8; TB §4 #6/§8 — the responder's obligation is conditional on the Block resolution).
- **g-7** `bc_free_sq_entries` published quantity under credit metering (parent §2/§3.4/§8).
- **g-9** Vector-store LFST CSR name/address (StoreSet §5/§8; TB §8).
- **g-10** `barrier_processed` setter form on the `nonSpecInstReady` route (parent §3.3/§8; the VSQ spec owns the ctrl-bit discipline).
- **NEW this wave:** the ORB linked-list primitive boundary (LQSupport §1.1a/§8 — FreeList-adjacent vs PSQ-internal); **F-32** `updateLFST` rename (StoreSet §5/§8 — the response-doc fix was never ADR-ruled; flagged, not applied).

**Divergence counts per file:** LSQParentCL 15 rows (2 MISSING+SUPERSEDED, 5 MISSING, 4 CONTRADICTS, 1 CONTRADICTS/SUPERSEDED, 1 SUPERSEDED, 2 FLAG-only); LQSupport 6 (2 MISSING, 1 MISSING-boundary, 1 MISSING-home-check, 1 CONTRADICTS, 1 SUPERSEDED); RAR 6 (1 CONTRADICTS+SUPERSEDED, 1 SUPERSEDED, 1 MISSING, 2 ALIGNED-wording, 1 ALIGNED-re-pointed); RAW 7 (1 CONTRADICTS+SUPERSEDED, 1 MISSING+SUPERSEDED, 2 MISSING, 1 ALIGNED-restated, 1 CONTRADICTS, 1 ALIGNED-vocab); StoreSetCL 6 (2 MISSING, 1 MISSING+FLAG, 2 CONTRADICTS, 1 FLAG, 1 ALIGNED); TestbenchInjection 6 (2 MISSING, 2 MISSING+FLAG, 1 ALIGNED+wording, 1 CONTRADICTS). Skeleton §0–§8 preserved in all six; no renumbering (new subsections only: parent §1.2a/§3.6, LQSupport §1.1a); all files verified CRLF=0.
