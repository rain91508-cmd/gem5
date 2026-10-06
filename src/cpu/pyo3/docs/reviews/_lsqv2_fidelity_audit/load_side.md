# LSQv2 Load-Side Fidelity + Coherence Audit (Phase-1, docs-only)

**Scope:** the five load-side sub-block specs
- `LSQv2_LoadUnit_SubBlock_Spec.md`
- `LSQv2_LoadQueueRAR_SubBlock_Spec.md`
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md`
- `LSQv2_LoadQueueReplay_SubBlock_Spec.md`
- `LSQv2_MergeBuffer_SubBlock_Spec.md`

**Authority:** ADR 0043 (§1, §4, §5, §6a, §10, §11, §12 R1/R3/R4, §13 R5, §14 G-1..G-13). Plan-set `2026-10-03-plan-set-lsq-v2-refinement.md` read for context. No canonical files were edited.

**Caveat on scope:** ADR §5 (ORB reader-guard), §12 R4 (VSQ retire-vs-free two events), and G-3 (`retire_ready_frontier` fourth frontier) are primarily store-side / VSQ / PSQ concerns. These five files *reference* them but do not (and arguably should not) define them; they are flagged as CROSS-REF rather than missing.

---

## A. Faithful-update gaps (ADR / plan-set -> spec evidence)

| ADR / plan ref | Status | Spec evidence (file:line) | Note |
|---|---|---|---|
| §1 symmetric load-side coalescing (Vector-LDU coalesces active flows into cflows; one translate + one dcache beat per cflow; 64 B line never crosses 4 K page; reverse-bank-map scatter to MergeBuffer) | PRESENT | LoadUnit §3.1a #1 (114), #2 (115), #4 (117); MergeBuffer §0 (12), §1.1 (47), §3.1a #4 (81) | Fully realized; byte-key-set (H13) + entry_id stale filter present. |
| §4 RAW at line granularity, one payload slot per cflow | PRESENT | RAW §0 (16), §1.1 register payload (40), §3.3 P0/P1 (102-103) | Per-cflow slot + line-granular key confirmed. |
| §4 intra-uop guard = line match AND bitmap overlap AND different VSQ uop, at forward CAM + RAW query P1, "RAW registration eligibility" DROPPED | PRESENT | RAW §0 (17), §3.3 P1 (103); LoadUnit §0 (26); RAW §3.1 #1 H12 (85); LoadUnit §3.9 (203) | Match-site-only; registration eligibility = frontier test alone. Consistent. |
| §4 "RAW registration eligibility" DROPPED | PRESENT | RAW §0 (17): "It is NOT a registration-eligibility rule: registration eligibility is the frontier test alone"; RAW §3.1 #1 (85): "There is no 'eligibility form of the same test'". | Explicitly struck. |
| §5 reader-guard on ORB swap (forward query / RAW P0-P3 / C_SMF block_ref / frontier advance / drain comparator / LFST walk) | CROSS-REF | Not defined in any of the 5 files (PSQ/LSQParentCL territory). LoadUnit/RAW reference the ORB only as a visibility class. | Out of these files' scope; no load-side defect, but the guard's load-side interaction (e.g. forward query hold during swap) is not stated here. |
| §6a VLQ per-uop ledger (mirrors VSQ); LRQ = per-cflow physical structure; every load cflow allocates one LRQ entry at generation; scalar-uniform | PRESENT | LRQ §0 (13), §0 I12 (20); LoadUnit §0 (25), §3.1a #3 (116); MergeBuffer §0 V7 (16). | Consistent across LRQ + LoadUnit. |
| §6a LRQ-full stalls cflow generation at source (no load-side NSQ/ORB); LRQSize independent throughput knob | PRESENT | LRQ §0 I12 (20), §5 (185); LoadUnit §1.0 (49-50), §3.1a #3 (116). | Confirmed. |
| §6a load commit mirrors R1-R3 (per-uop MergeBuffer writeback at ROB head; parked/failing uop holds entry open) | PRESENT | MergeBuffer §3.2 (93-95), §3.4 #7 (112); LoadUnit §0 I12 (25), §3.5 (171). | "Failing" narrowed to "park only" - consistent with F-32. |
| §6a MDP/ordering gates per-uop (ss_dep/C_MA with block_ref = predicted VSQ entry; C_SO; C_ST) | PRESENT | LoadUnit §3.3 #1 (139-141), §0 I12 (25); LRQ §3.2 C_MA/C_ST/C_SO rows (126-129). | Per-uop gate holds whole uop's cflow generation. |
| §6a MergeBuffer unchanged shape (one slot per uop, per-element byte bitmap; cflow returns write bytes via reverse bank map; re-issued idempotent; exec-context rides uop-level execute) | PRESENT | MergeBuffer §0 (12, 24), §3.1 #2/#3 (81-82); LoadUnit §1.1 vec_exec_context M17 (59). | Confirmed. |
| §10 / §12 R1 sq_snap = VSQ id, pre-own-reserve | PRESENT | RAW §0 (18), §1.1 (40); LoadUnit §1.1 (58), §3.9 (200); LRQ §2 block_ref (85). | Sampled before own SQ/LQ reserve; AMO-DRAIN proof present (LoadUnit §3.9 200-203). |
| §11 TLBI stale-on-entry on LRQ entries; epoch-stamped responses; re-arm; tlbi_sync_comp | PRESENT | LRQ §2 stale/stale_epoch (88-89), §3.6 (151); LoadUnit §3.10 (211); RAW §0 (19) (cross-ref). | Stale lives on LRQ entry; epoch-stamped translate results; OR across LRQ/PSQ/ORB. |
| §11 violation register class-pending bits | PRESENT | RAW §0 (21) (parent class-pending arbiter, Q31); RAR §0 (21). | Load-side specs consume parent arbiter; class-pending bits are parent-side. |
| §11 fu_early_complete entry-deduped by LRQ early_fired bit | PRESENT | LRQ §2 early_fired (90), §3.7 (157); LoadUnit §3.8 (192-195). | One compensating fu_real_complete per entry; replays don't re-early. |
| §11 exec-context vec_exec_context(tid,mb_index,vma_mask,old_vd) fired with execute_vec_load; MB slot gains mask/has_mask; completion counts [vstart,min(vl,vl_eff)) AND mask | PRESENT | MergeBuffer §0 B-4/Q39 (20), §2 mask/has_mask (67), §3.2 #1 (87); LoadUnit §1.1 (59) M17 ONE producer (parent W2a). | Correctly routed to parent W2a, not VectorLSQ/LoadUnit. |
| §11 per-uop create_vec_load when uop k bitmap fills | PRESENT | MergeBuffer §0 E4b/Q40 (19), §3.2 #5 (95); LoadUnit §0 Q40 (27), §3.7 (188). | Fires per-uop, not per-instruction. |
| §12 R3 LRQ entries allocate at GENERATION; s3 enqueue = replay re-enqueue only; free_count >= k atomic combined prealloc | PRESENT | LRQ §0 (20), §1.1 generation_alloc (38), §1.1 enqueue (37), §3.1 (99); LoadUnit §3.1a #3 (116), §1.2 enqueue (75). | Birth at source; s3 = fate edge only; atomic prealloc closes C1-4. |
| §12 R4 VSQ retire vs free/dealloc = TWO events | CROSS-REF | LoadUnit §3.4 row 6b struck (159) references VSQ §3.2/PSQ §3.4; not defined in these 5 files. | VSQ/PSQ authority; correctly referenced, not a load-side defect. |
| §13 R5 visibility hold re-keys RAW registration + release to visibility condition (older store neither PSQ-resident AND check-complete nor drained); subsumes addr-ready; store RAW check fires at PSQ entry; row-6b park REPLACED | PRESENT | RAW §0 (19-20), §1.1 store_addr_writeback (41), §3.1 #1 (84), §3.2 #1 (94); LRQ §3.2a (108-118); LoadUnit §3.4 row 6b struck (159). | Visibility condition defined identically in RAW and LRQ. Row-6b park struck everywhere. |
| §13 R5 "load replays from LRQ entry stored VA" - corrected by G-6 | PRESENT (as corrected) | LoadUnit §3.4 row 6 (158), §3.5 (171); LRQ §3.2a (110), §3.5 (147). All state nuke = squash+refetch, stored-VA replay = live-entry only. | The ADR §13 verbatim phrase is overridden by G-6 at the spec layer (see D / E). |
| §14 G-1 third (deferred) RAW fire site; has_exception/NC vacuous-complete; tlb_miss field + §3.3 #4 suppressor STRUCK | PRESENT | RAW §0 (21), §1.1 store_addr_writeback (41), §3.3 P3 (105); §6 test_nack_stale_fire.py (144). | Three fire sites enumerated; tlb_miss deleted. |
| §14 G-2 LoadToDCacheReq widens to VLENB symmetric with StoreToDCacheReq | PRESENT | MergeBuffer §0 (12), §1.1 (47); LoadUnit §1.2 dcache_load_pa_req (71) "one beat per cflow". | Beat = VLENB-wide + per-byte bank-address key set (E5 extension). |
| §14 G-3 retire_ready_frontier fourth VSQ-id prefix pointer | CROSS-REF | RAW §1.3 (175) explicitly: "not this file's carrier"; no load-side consumer. | Store-side/VSQ retire-gate carrier; correctly out of these files. |
| §14 G-4 RAR owns registration lifetime (born None at generation_alloc, written at s2 alloc_and_query response, freed by RAR's law; LRQ rar_reg = back-reference; strike "dies with it") | PRESENT | RAR §0 (19), §3.3 #1 (96); LRQ §0 (28), §2 rar_reg (87), §3.1 kind 1 (103); LRQ §6 test_rar_lifetime.py (199). | "Dies with it" struck at LRQ 28,103,221; RAR owns lifetime. |
| §14 G-5 I16 match-site-only (PSQ forward CAM + RAW query P1; drop "RAW registration eligibility") | PRESENT | RAW §0 (17), §3.3 P1 (103); LoadUnit §0 (26), §3.9 (203); LoadUnit §7 (280). | Two sites named; registration-eligibility site explicitly dropped. |
| §14 G-6 nuke = squash + refetch unconditionally; stored-VA replay = live-entry only; reword ADR §13 R5 + LoadUnit §3.4/§3.5; fix RAW §2 dangling lrq_idx | PRESENT | LoadUnit §0 (16), §3.4 row 6 (158), §3.5 (171); LRQ §3.2a (110), §3.5 (147); RAW §1.3 (176) (G-7 cross-ref only). RAW §1.1 register payload carries lrq_idx (40) - back-reference consistent. | No dangling lrq_idx; the nuke path re-fetches, re-reads operands. |
| §14 G-7 tlb_walk_done SPLIT: C_TM = per-request tlb_hint_id match; stale re-arm = per-tid epoch LEVEL state_tlb_walk_epoch[tid]; LRQ gains stale_epoch; LRQ §3.2 C_TM re-keys | PRESENT (with open transport) | LRQ §1.2 (54), §2 stale_epoch (89), §3.2 C_TM (125), §3.6 (151); LoadUnit §3.2 #4 (133), §3.10 (211). | Split implemented; retranslate flag transport OPEN - see B. |
| §14 G-8 promoted() folded into visibility C_SMF wake = is_not_before(drain,block_ref) OR is_not_before(visibility_frontier,block_ref) | PRESENT | LRQ §3.2 C_SMF (128); LRQ §7 (224); LoadUnit §7 (280 indirect). | Phantom promoted() deleted; two published frontiers replace it. |
| §14 G-11 load uop-record frees at execute_vec_load accept | PRESENT | LoadUnit §3.1a #4 (117), §7 (282). | Record free edge = this block's accept; mb_index/entry_id read from latched payload. |
| §14 G-12 ordering marks (sq_snap,ss_dep,aq_class,strictly_ordered,pc) ride Q-5' dispatch-latched pending table, NOT VecLSQUop | PRESENT | LoadUnit §1.1 (58-59), §3.3 #1 (138); LoadUnit §7 (283). | VecLSQUop stays shape-only (F-19 corrected). |

**Naming/binding terms:**
- uop_id := (entry_id, uop_idx) - PRESENT LoadUnit §2 (94).
- sq_snap = VSQ id - PRESENT (see R1 row above).
- nsLsElem/psLsElem - store-side terms (PSQ/VSQ). In the load-side set they appear only where a load uop's dispatch reserves: MergeBuffer §1.1 alloc_slot carries nsLsElem (45) as the worst-case credit the load uop reserves. Consistent with ADR §7a but no load-side re-definition of the pair - acceptable (store-side authority).
- PSQCredits owned by PSQ, parent reads it - NOT IN SCOPE of these 5 files (PSQ/Parent). Correctly absent from load-side specs.
- DISCREPANCY: the brief lists sq_phys_idx = VSQ id as a binding term. In the specs sq_phys_idx is the PSQ physical slot index (LoadUnit §1.1 amo_pending lq_idx -> sq_phys_idx 61; LoadUnit §1.2 amo_old_value 83; §3.9 205), NOT a VSQ id. This is a likely brief typo; the specs are internally consistent in treating sq_phys_idx as a PSQ id. Flagged for reconciliation (see C).
- Four VSQ-id prefix frontiers st_addr_ready, drain, visibility, retire_ready_frontier - three (st_addr_ready, drain, visibility) are read/consumed in these files (LoadUnit §1.3 88; RAW §1.3; LRQ §1.2); retire_ready_frontier is store-side (CROSS-REF).

---

## B. Internal inconsistencies

### BLOCKER
- None. No load-side spec asserts a nuke-replay stored-VA path; no spec contradicts the G-6 / G-4 / G-7 rulings.

### MAJOR
1. [g-L14] Stale re-translation retranslate flag transport is unstated in both interface rows (cross-block pin). LRQ §3.6 (151-153) says a stale entry's re-issue "rides the ordinary reissue_out path with a retranslate flag" and that "§1.3's output row does not yet carry the flag." LoadUnit §3.10 (211) consumes the flag but "does not state the transport," and LoadUnit §1.1 lrq_reissue (60) payload omits it. Without this pin, tlbi_sync_comp cannot reach zero (LRQ §3.6 itself admits the Block §6.7 TLBI sync would hang). Both specs flag it as OPEN ([g-L14], LoadUnit §8 292; LRQ §8 231). The mechanism is described in prose but the interface contract (which signal carries it) is missing from both lrq_reissue and reissue_out rows. Severity: MAJOR (functional completeness gap, though explicitly acknowledged).

2. [g-L11] C_FF wake key after st_data_ready_vec retirement is unresolved. LRQ §3.2 C_FF (124) re-keys C_FF onto the drain frontier (is_not_before(drain, block_ref) OR sq_empty) - conservatively, because the ADR retires st_data_ready_vec only for the C_MA disjunct and never re-keys C_FF (whose wake was st_data_ready_ptr/_vec, a data-readiness frontier). The LRQ spec flags this as architecturally unruled ([g-L11], LRQ §8 228; LoadUnit §8 291). Coherence impact: C_FF (a forward-data-miss wait) now clears on store drain rather than store data-ready - strictly conservative (a drained store's data is final) but possibly much later than necessary, and the correct key (store DATA readiness, distinct from drain) is not named anywhere. This is an open coherence question between LRQ's C_FF definition and the ADR's st_data_ready_vec retirement.

### MINOR
3. free_count >= k bound phrasing differs between LoadUnit and LRQ. LoadUnit §3.1a #3 (116) frames k per-source as "the cflows generating this cycle (<= LoadPorts)"; LRQ §1.1 (38) frames k as "the union's total" across all sources in one atomic call. The two are reconcilable (the union is what is allocated atomically) but the <= LoadPorts per-source bound and the union-wide atomic call are stated in two places without an explicit statement that the union can exceed LoadPorts when multiple generators (scalar s0 + vector coalesce + multiple instances) fire same-cycle. Not contradictory, but the combined bound deserves one sentence.

4. has_stale(tid) scope documented, but state_tlb_walk_epoch[tid] publication not defined in these files. LRQ §2 stale_epoch (89) latches state_tlb_walk_epoch[tid] and LRQ §1.2/§3.6/LoadUnit §3.10 all consume it, but the producer (the parent's aggregate of outstanding translate_req count reaching zero) is only named as a parent publication (Block §3.6 / LSQParentCL §3.4) - never defined in these 5 files. Acceptable (parent authority) but means the level-bump semantics are not fully self-contained here.

5. RAR "2 x LoadPorts" margin re-scoped to one-call multi-cflow (M15) - RAR §3.5 (110) re-frames the margin as "one call's whole multi-cflow payload plus headroom," but the literal 2 x constant is retained "as the retained XS constant." The rationale now reads as a re-scoped story; the constant's derivation is acknowledged as no longer the original line-crossing-pair story. Acceptable (throughput knob) but the constant's continued use on a changed rationale is worth a one-line reconciliation.

6. Brief's sq_phys_idx = VSQ id vs spec sq_phys_idx = PSQ id. See A naming note - a brief/spec nomenclature mismatch, not an internal spec contradiction.

---

## C. Unclear / under-specified / not self-contained

1. retranslate flag carriage (g-L14) - described in prose, absent from both lrq_reissue (LoadUnit §1.1 60) and reissue_out (LRQ §1.3 64) interface rows. The interface contract is not self-contained; an implementer reading only the interface tables cannot wire it.

2. state_tlb_walk_epoch[tid] producer (G-7 (ii)) - consumed three times (LRQ §2, §3.6; LoadUnit §3.10) but its production (parent aggregate of outstanding translate_req reaching zero) is never specified in these files. Not self-contained for the TLBI re-arm level.

3. mb_index / entry_id carrier into the coalesce stage (g-L15) - LoadUnit §1.1 (59) lists them on execute_vec_load as "the minimal carrier" but flags the choice as unruled; the alternative (combinational read of freed uops[uop_id]) is available only on the accept cycle (G-11 frees the record at that same accept). The carrier contract is under-specified.

4. C_FF wake key (g-L11) - no ruling; conservative drain re-key stated but not justified as the intended semantics (see B-2).

5. MergeBuffer g-V6 (re-write vs skip on vstart-resume, §3.5 117) and g-V7 (whole-chunk x first-fault slice mapping, §5 134) and g-V10 (wrong-value / reasoning-resume, §3.4 #8 113) - all explicitly flagged open. g-V10 in particular: a replayed cflow whose re-read disagrees with already-gathered bytes has no ruled response (idempotence is only asserted value-equal). This is a real semantic gap for the reverse-bank-map write path.

6. sq_empty (M5) - introduced as a parent publication consumed by LRQ C_FF/C_MA/C_ST disjuncts (LRQ §1.2 55), and LoadUnit §1.3 (88) says it is "not read here" - but its production/definition is never in these files. Cross-block; the LRQ C_FF/C_MA/C_ST wake disjuncts depend on a carrier not defined here.

7. ADR §13 R5 vs §14 G-6 internal contradiction in the ADR itself. ADR §13 R5 (128) still says "the load replays from its LRQ entry's stored VA," while §14 G-6 (144) rules nuke = squash + refetch and scopes stored-VA replay to live-entry only. The specs correctly follow G-6, but the ADR's own §13 line is now superseded and should be struck for consistency. (Doc-coherence note; not a spec defect.)

---

## D. Coherence assessment (LoadUnit / RAR / RAW / Replay / MergeBuffer mutual agreement)

**LRQ semantics - AGREE.** All five specs agree that:
- Every load cflow (scalar-uniform) allocates exactly one LRQ entry at generation and frees it at completion out of order (LRQ §0/§1.1; LoadUnit §3.1a #3; RAW/LoadUnit reference it).
- s3 enqueue is the fate edge only (reuse-on-replay / free-on-complete), never a birth (LRQ §1.1 37; LoadUnit §1.2 75).
- RAR registration rides the LRQ entry, but its lifetime is RAR-owned (born None at generation, written at s2 response, freed by RAR's deq_not_block/squash/revoke); LRQ rar_reg is a back-reference (RAR §0/§3.3; LRQ §0/§2/§3.1; LoadUnit §1.1/§3.6). LRQ-complete frees the slot but NOT the RAR entry (LRQ §3.1 kind 1 103; LRQ §3.5 145). Fully coherent.

**Frontiers - AGREE.** st_addr_ready, drain, visibility are VSQ-id prefix pointers published by the parent. visibility is the RAW registration/release key (RAW §1.3 58; LRQ §1.2 49; LoadUnit §1.3 88); st_addr_ready is the C_MA gate key; drain is the C_ST/C_SMF key; retire_ready is store-side. No load-side file uses visibility as a load-completion gate (row-6b struck everywhere). Coherent.

**Nuke vs replay distinction - AGREE (correctly applies G-6).** LoadUnit §3.4 row 6 (158), §3.5 (171); LRQ §3.2a (110), §3.5 (147); RAW §1.3 (176) all distinguish a nuke (RAW violation or RAR flushAfter -> redirect to load's own PC -> squash + refetch as a fresh dynamic instance, re-reads operands, no stored-VA departure, entry was freed at completion) from a live-entry LRQ replay (cause-driven re-issue, departs from the entry's stored resolved_addr, operand group never re-read). The line "replays from its LRQ entry's stored VA" survives only in the scoped live-entry sense. Coherent across all five.

**G-7 tlb_walk_done split - AGREE in definition, OPEN in transport.** C_TM wakes on per-request tlb_hint_id (LRQ §3.2 C_TM 125; LoadUnit §3.2 #4 133); stale re-arm rides the per-tid epoch LEVEL state_tlb_walk_epoch[tid] (LRQ §2 stale_epoch 89; §3.6 151; LoadUnit §3.10 211). The two are distinct and correctly never conflated. The only gap is the retranslate flag carriage (B-1 / C-1).

**Intra-uop guard scope - AGREE.** Defined at exactly two match sites: PSQ forward CAM (store-side, out of these files) and RAW query P1 (RAW §3.3 103); LoadUnit §0 (26) confirms it is not a registration-eligibility rule and is applied by the query bundle as one side of those two guarded sites. Coherent.

**MergeBuffer byte-bitmap vs cflow reverse-bank-map - AGREE.** MergeBuffer derives elem_valid[e] from the per-beat byte-key set (line + bankaddr -> element byte), never from a contiguous range or elem_idx_inside_vd (MergeBuffer §3.1 #2 81, §2 70); LoadUnit §3.1a #4 (117) scatters via the reverse bank map and carries entry_id as the stale-arrival key. The alignment invariant (§7 / ADR §7) that no element spans a 4 K line makes per-element validity sound. Coherent.

**create_vec_load per-uop + exec-context - AGREE.** MergeBuffer fires exactly one create_vec_load when that uop's bitmap fills (MergeBuffer §3.2 #5 95); LoadUnit feeds bytes only (§3.7 188); vec_exec_context is parent-fired (M17) with mask[VLEN] + old_vd[VLEN] (MergeBuffer §0 20; LoadUnit §1.1 59). Coherent.

**Naming uop_id/sq_snap/lrq_idx - AGREE**, except the brief's sq_phys_idx = VSQ id claim which contradicts the spec usage (sq_phys_idx = PSQ physical slot; see A naming note).

**G-8 C_SMF wake - AGREE.** LRQ §3.2 C_SMF (128) = is_not_before(drain, block_ref) OR is_not_before(visibility_frontier, block_ref); phantom promoted() deleted. LoadUnit §7 (280) confirms. Coherent.

**Conclusion:** The five load-side specs are mutually coherent on LRQ semantics, frontier usage, the nuke/replay distinction, the G-7 split (definition), the intra-uop guard, and the MergeBuffer byte-key discipline. The only cross-file functional seam is the unstated retranslate flag transport (B-1), and the only unresolved semantic seam is the C_FF wake key (B-2). Both are explicitly flagged as open in the specs themselves.

---

## E. Top findings summary (severity-ranked)

1. [MAJOR] retranslate flag transport missing from both interface rows (LRQ §1.3 64, LoadUnit §1.1 60) though required by G-7 / F-07 for tlbi_sync_comp to reach zero. Flagged open (g-L14) but not yet wired.
2. [MAJOR] C_FF wake key unresolved after st_data_ready_vec retirement - LRQ §3.2 (124) re-keys conservatively to drain; ADR never re-ruled C_FF's data-readiness wake. Flagged (g-L11).
3. [MINOR] free_count >= k bound stated per-source (LoadUnit) vs union-wide atomic (LRQ) without reconciling the combined bound.
4. [MINOR] state_tlb_walk_epoch[tid] producer not defined in these files (consumed 3x; parent authority only).
5. [MINOR] mb_index/entry_id carrier into coalesce stage unruled (g-L15, LoadUnit §1.1 59).
6. [OPEN] MergeBuffer g-V10 - replayed cflow with diverging re-read has no ruled response (idempotence only asserted).
7. [OPEN] MergeBuffer g-V6 / g-V7 - vstart-resume re-write-vs-skip, whole-chunk x first-fault, both unruled but flagged.
8. [DOC] ADR §13 R5 still says "replays from stored VA" while §14 G-6 rules squash+refetch; the ADR's own line is superseded and should be struck (specs correctly follow G-6).
9. [NAMING] Brief's sq_phys_idx = VSQ id contradicts spec usage (sq_phys_idx = PSQ physical slot in LoadUnit §1.1/§1.2/§3.9). Likely brief typo; specs internally consistent.
10. [OK] All G-rulings that touch these files (G-1, G-2, G-4, G-5, G-6, G-7, G-8, G-11, G-12) are present and applied coherently - verified with file:line citations in §A.
11. [OK] §1/§4/§6a/§11/§12 R1/R3 faithful - coalescing, per-cflow RAW, LRQ generation-alloc, visibility re-key, exec-context/Q40 all present.
12. [OUT-OF-SCOPE but referenced] ADR §5 reader-guard, §12 R4 (VSQ retire/free), G-3 retire_ready_frontier - correctly live in PSQ/VSQ/Parent, not load-side defects.
