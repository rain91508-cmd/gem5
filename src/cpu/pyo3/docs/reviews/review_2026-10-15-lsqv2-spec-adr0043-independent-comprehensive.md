# LSQv2 Spec Set — Independent Comprehensive Review (2026-10-15)

**Baseline:** commit `004886cdf8` (G-41..G-49 applied + audit-repair round).
**Subject:** the 15-file LSQv2 spec set (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md`, ~4,900 lines).
**Authorities checked against:** ADR 0043 (`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`, §1–§20) and plan-set Rev S3 (`docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md`), plus the CONTEXT.md LSQv2 term records (`:589–:1011`) and `_TEMPLATE_CL_Block_Spec.md`.
**Review questions:** (1) Is every design change in ADR 0043 + related plans faithfully reflected in the specs? (2) Is the updated spec set consistent, clear, self-contained, logically coherent? (3) Is there duplicated specification or redundant functionality that should merge?

**Independence:** ten review units were dispatched in parallel. **No unit read anything under `docs/reviews/`** — no prior review report, response/adjudication doc, fixlog, or `_lsqv2_*` subfolder was opened by any unit; every finding derives solely from the primary sources above. Unit reports do not cite each other (they ran concurrently); this document is the first synthesis.

**Unit reports:** `_lsqv2_independent_2026-10-15/U1..U9*.md` (10 files, ~295 KB). Note on U2: the load pipeline was reviewed twice by accident (an early-dispatched instance completed before a rate-limit abort; the re-dispatch could not overwrite the file and wrote a second report). Both passes are retained — `U2-load-pipeline.md` (findings relabeled **U2a-***) and `U2b-load-pipeline.md` (**U2b-***) — an unplanned double-blind check of the same four files whose findings are consistent.

---

## 1. Executive verdict

**The ADR 0043 mechanism kernel is faithfully landed.** Across the ten units, roughly **380 ruling-x-home checks** were performed against the ADR's `Homes:` clauses; **~92% resolved VERIFIED** (mechanism as ruled, with amendment chains, at the cited section). Three independent sweeps (U1, U2a, U2b, U3, U4, U5, U7, U8) of ~25 superseded-model tokens (per-flow PSQ slots, marker bundle, born-`vec_inactive`, `paddr2`/`cross`, LRQ==VLQ, `st_data_ready_vec`, whole-chunk splice, F-59..F-62, seqnum-as-key, UnalignQueue/`xhold`, per-flow ranges, `sc_released`/`non_spec_release`, `VecUopEntries`, `mark_store_addr_ready`'s `ssid`/`storeSetHit`, phantom `promoted()`, `rar_reg`, `sq_idxs`, `uops[]`, per-uop vl/vstart pre-slices, `line_idx`, within-bundle subtraction, ...) found **zero live normative occurrences** — every hit sits in a strike, tombstone, or quoted-absence note. All 15 files are LF-only (CRLF = 0). The 15 §8 registers are honest (no ruled flag presented open, no open flag presented ruled). The W-row seam (Parent §1.2b W1–W21 + 6 suffixed rows vs child callee rows) passes on payload identifier sets, with one residue in register prose (U7-2). Cross-reference resolution: ~6,000 `§` citations mechanically checked; 3 unresolved instances total.

**But "ZERO OPEN FLAGS" remains not fully true at the delivery-contract level.** The residual defect population is **1 blocker, 20 majors, 48 minors** (~66 unique after removing cross-unit duplicates), concentrated in four recurring classes:

- **C1 — cross-ruling interaction gaps** (each ruling applied, but two rulings together produce an unowned event or an unsound assert): 1 B + 4 M.
- **C2 — half-applied rulings / unlanded ADR homes** (the exact "per-ruling checklist" failure class the ADR's own closing note rules on): ~12 M + ~10 m.
- **C3 — restatement drift and duplication volume** (the set's biggest structural liability): 3 M + ~10 m; one drifted restatement family (the admission conjunction's credit term) re-opens G-27's overdraft if read literally.
- **C4 — template/structure/vocabulary conformance** (3 M + 5 m from U9; sanctioned variants not declared, one stale CONTEXT.md term record).

**Recommended fix order:** U3-1 (B) → C1 majors → C2 half-applications → C3 single-sourcing restructure → C4 template conformance. None of the findings questions the architecture itself; all are localized, single-point repairs except the C3 restructure, which is a deliberate refactor.

---

## 2. Review units and coverage

| Unit | Scope | Ruling-home checks | VERIFIED / DEFECT / NOT-FOUND | B | M | m |
|---|---|---|---|---|---|---|
| U1 | `LSQv2_Block_Spec.md` | ~70 Block homes | 61 / 8 (+1 partial) / 0 | 0 | 3 | 5 |
| U2a | LoadUnit + RAR + RAW + LRQ | 79 | 77 / 2 / 0 | 0 | 2 | 3 |
| U2b | LoadUnit + RAR + RAW + LRQ (2nd pass) | ~75 | ~70 / 1 / 3 (ADR-side over-listed homes) | 0 | 1 | 6 |
| U3 | VLQ + LQSupport + MergeBuffer | 55 | 51 / 2 / 2 (catch-all cites) | **1** | 1 | 3 |
| U4 | StoreUnit + StoreSetCL | ~70 | ~68 / 2 / 0 | 0 | 2 | 4 |
| U5 | PSQ + VirtualStoreQueue | ~75 | ~72 / 2 / 1 | 0 | 2 | 4 |
| U6 | VectorLSQ + LSQParentCL + TestbenchInjection | 62 | 56 / 5 / 1 (not-a-defect) | 0 | 1 | 6 |
| U7 | All 15 (cross-file, grep-driven) | ~6,000 citations + ~60 tokens + W1–W21 seam | all PASS except findings | 0 | 2 | 3 |
| U8 | All 15 (duplication/redundancy) | 16 duplication clusters | cluster table in report | 0 | 3 | 9 |
| U9 | All 15 (template/hygiene) + ADR mandate catalog | 168-ruling catalog built | Job A: 8 findings | 0 | 3 | 5 |

Totals: **B 1 · M 20 · m 48** (69 raw; U2a-4 = U2b-6 and U7-4 ⊂ U8-01 are the overlaps).

---

## 3. Findings by class

Full detail (quotes, expected authority text, fix directions) is in each unit report. This section lists every finding once, grouped by the four classes above plus a fifth residual class.

### C1 — Cross-ruling interaction gaps (fix first)

| ID | Sev | Category | Location | One-line finding |
|---|---|---|---|---|
| **U3-1** | **B** | coherence | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:119-120` (§3.5 item 2) vs `:94` (§3.3), `:137-138` (§4.1) | The retire-ordering **hard raise** (`retire_pos < deq_ptr_after_this_pass`) fires on a legal path: a fault-completed uop can complete-and-mark and retire (trap at head) while G-48's echo hold still pins `deq_ptr` (a fault completion marks at the minimum-fault arrival with sibling echoes in flight — §3.3/§4.1 say the FAULTED class is held). §3.5's G-48 adjudication covers only the cancel-MARKED hole class, and its own Q1 assumption ("a faulting uop ... is dequeued on the ordinary path") directly contradicts §3.3/§4.1's fault-hold statement. `test_retire_watermark.py` has no fault-with-outstanding-echo case. Fix: scope the assert to non-held positions (gate on `lq_free_edge`, or accept the retire-vs-dequeue reorder for fault holds) and add the fault+echo test case. |
| U5-2 | M | coherence | PSQ §3.7 (:246), §3.0 (:140/:144), §6 (:317); ADR §20 G-42 x G-1/M2 | Under G-42 ("credits return with the async free, NEVER at the mark"), a **pre-STA (zero-entry) canceled uop has no entry whose physical free could carry its whole-`nsLsElem` mutator-4 return** — the mark pass simultaneously clears the `nsLsElem_resv`/`sta_nsLsElem` records. No paying event exists; PSQ §6's own conservation obligation is unconstructible for that class. Fix: name a definite settlement event for the zero-entry class. |
| U2a-2 | M | consistency/coherence | RAR §1.2 (:48), §3.4 (:111) vs LoadUnit §3.4/§3.5 (:149-159, :171-173); ADR §20 G-37 | G-37's staged-RAR-query deferral assigns absorption to "the LoadUnit parks at s3 (LoadUnit §3.5)", but that park is scoped **D-Cache wait only** and §3.4's decision table has no hold for a pending staged RAR response — a deferred response (carrying `violation` + `alloc_id`) can be silently dropped (missed `flushAfter`). Fix: add the hold row or a merge bound keeping responses s3-valid. |
| U1-3 | M | consistency | Block §0 I5 (:68) and §9 (:807); ADR §20 M6/G-19/G-34 | I5 ("one call per interface per cycle, never repeated calls") is unreconciled with three §20-ruled multi-call interfaces in the same file (`write_addr` per-cflow ≤ 3/cycle, `alloc_tlb_txn` ≤ DTLBPorts/cycle, `fu_real_complete` at port width, remainder queued); I5's own stated check would fail the ruled shapes. Fix: amend I5 with the explicit carve-outs. |
| U5-3 | m | coherence | PSQ §1.1 (:44) / VSQ §1.2 (:46) vs VSQ §3.2 #1b, §4.1 | `set_can_wb` ports declare "≤ 1/cycle" while the retire walk fires it per retired entry (≤ `uopNum_max`/pass) — an 8-uop head store produces 8 fires in one pass. |
| U5-4 | m | coherence | VSQ §1.2 (:48), §3.2 #1a (:105) vs PSQ §3.5 | `uop_drained` declared "≤ 1/cycle" by the consumer, but the producer's pop sources (resp pop + immediate no-op pop) can both land in one pass — the second edge would be dropped and `allocated` never clears (liveness hole). |
| U5-6 | m | clarity | PSQ §1.1 (:39); ADR §20 G-27 | `reserve_credits` bound says "1 call" while its own semantics and G-27 rule the two-edge same-cycle draw ("two-call decrement", one shared balance) as legal. |

### C2 — Half-applied rulings / unlanded ADR homes

| ID | Sev | Category | Location | One-line finding |
|---|---|---|---|---|
| U2a-1 | M | faithfulness | RAW §1.4 (:65), §3.1 #1 (:93), §0 (:19); ADR §20 **M1** (home: RAW §1) | RAW states the §13 R5 visibility key **without M1's `sta_done` conjunct** and re-asserts the falsified "one condition covers the TLB-miss store" subsumption (`sta_done` = 0 occurrences in the file); RAW's own §6 test pins the corrected behaviour the text denies. |
| U4-1 | M | faithfulness | StoreUnit §0:16, §1.1:54, §6:239, §7:261 (vs :276 correct); ADR §20 record split | The deleted per-uop `uops[]` record and its "freed at this very accept" rationale survive **as live text in 4 sites** of the same file that elsewhere cites `ls_insts[]` — self-contradictory. |
| U4-2 | M | faithfulness | StoreSetCL §1.1:45, §7:189; ADR §20 (`mark_store_addr_ready` shrinks to `(vsq_id)`) | "uop `ssid` field (echoed to StoreUnit **for the W4 call**)" survives in 2 sites; the same file seals the shrink everywhere else. |
| U5-1 | M | faithfulness | VSQ §1.2 (:47), §3.3 step 3 (:151); ADR §20 G-1 (home: VSQ §1/§5) | VSQ still states the **two-branch** cancel return; G-1's third branch (`+ psLsElem_latched − k`) is missing at the ADR-named home (PSQ §3.7 has it correctly). |
| U6-2 | M | faithfulness | TB §0:18, §4:138/:143, §6:162/:170, §8:185; ADR §20 **G-30** (grep = 0 in file) | TestbenchInjection teaches the pre-G-30 epoch semantics ("the epoch is the walk-drain level, never a `tlbi_inv` bump") in 4+ places; the harness's stale-case recipe misdescribes the DUT. |
| U2b-1 | M | faithfulness | LoadUnit/RAR/RAW/LRQ §2 table headers; ADR §20 G-23 | All four load-family §2 tables still use the pre-G-23 `Written by` column head that "cannot express a clearer"; several fields have exit-path clearers the head cannot represent. |
| U1-2 | M | consistency | Block §3.1 `translate_result` row (:288); ADR §20 G-29/G-11/G-41 | The census row still says responses are "**matched by tag**", contradicting G-29's identity keying (tags explicitly non-unique) and the file's own G-29 test obligation — an implementer keying on the tag recreates the defect G-29 closed. |
| U7-2 | M | consistency | RAW §7:221; ADR §20 W4a/W4b reconciliation | RAW (the consumer of both PSQ-side RAW fires) still attributes them to `W4a`; every other file carries the corrected `W4b` form. |
| U7-1 | M | self-containment | StoreUnit §:99; ADR §20 M1 | A live `PSQ §3.1a` phantom cite survives, though M1 explicitly declared that cite phantom and corrected. |
| U1-1 | M | faithfulness | Block §0:41 vs §3.6 (:402-422); ADR §17 g-V4 | `set_store_delivery_done(tid, uop_id)` — ruled a Block §3.6 free-internal interface — is declared nowhere; the §0 cross-ref dangles and the store record's free edge has no declared callee. |
| U6-6 | m | faithfulness | VectorLSQ §0 (absence); ADR §15 R4 | R4's declared "VectorLSQ §0" home (scalar `nsLsElem = 2`) has zero occurrences in the file. |
| U6-7 | m | faithfulness | Parent §1.2a (:46, absence); ADR §18 g-9 | `VEC_LFST_ENABLE` appears nowhere in the parent though g-9 homes it at Parent §1.2a/§1.2b. |
| U6-1 | m | faithfulness | Parent §6 (:265); ADR §19 g-7 | The g-7 boundary assertion (`publish == 0 ⟺ rdy() refuses a scalar store`) was never added to the `test_status_aggregation.py` row as ordered. |
| U1-4 | m | faithfulness | Block §3.1 (:308-309), §3.6 (:408) | Two §20 homes absent from Block §3: the PSQ `stale_count`/`has_stale` export rows and any `vsq_ids` spelling (0 occurrences in the self-declared "vocabulary authority"). |
| U1-5 | m | faithfulness | Block §8 (:668-798) | Block §8's ADR register omits rows for §11-TLBI, §18 (three rulings), §19 (g-7/g-10), and six §20 rulings whose Homes name Block §8 (`scheduled` set-at-generation, G-6 C-10 addendum, G-7/G-8 producer citations, ...). |
| U1-6 | m | duplication | Block :300, :64/:557, :44/:400, et al. | Six rulings' content exists in the Block but not at the ADR-cited home (§13 liveness invariant "Block §3.1", NSQ head priority "Block §3", `write_data` signature "Block §2/§3", G-4 "§3.1", G-8 "§7", `has_mask` re-arbitration "Block §3/§2") — §8's "where stated" pointers mislead. |
| U5-5 | m | self-containment | VSQ §7/:270-317, §1/§4/§5; PSQ §7:363-377 | Seven ADR-named homes in PSQ/VSQ are empty or displaced (G-4 §7, g-10 §7, g-P7 not-in-PSQ-and-unregistered, NSQ-head-priority §1, `vsq_ids` §1/§5, record-split §4, g-13 §3.6). |
| U2b-4 | m | faithfulness | LRQ §3.4 (:152); ADR §20 G-35 | The complete-fate return path still names the superseded "MergeBuffer byte-fill" as the data path (the only live superseded-model phrase found by any sweep). |
| U4-5 | m | faithfulness | StoreUnit §3.2 #1b (:137); ADR §14 F1-B | §1b cites the once-per-cflow `write_data` discipline for the RAW fire; F1-B re-keyed it to once-per-(cflow, epoch) and named §3.2 #1b as the alignment home. |
| U6-5 | m | faithfulness | VectorLSQ §0:16 / §3.1 #2:100 vs §1; ADR §20 G-28 | G-28's "VectorLSQ §1" home is empty (restatements live at §0/§3.1 #2) — pointer drift, content correct. |
| U6-3 | m | consistency | VectorLSQ §7:206 vs §8 #3:245; ADR §20 G-17 | §7's g-V3 row still says the `ls_insts[]` depth is "left open by the ADR"; §8 #3 states the opposite (G-17 closed it). |
| U6-4 | m | clarity/faithfulness | VectorLSQ §3.2 #4:109, §3.3 #3:115, §2:70 | The "LAST-uop" record-free test is presented as ruled; the ADR rules free-at-accept with no qualifier, and the file's own rationale ("siblings still read the config") contradicts its own "nothing reads the record" statements. |

### C3 — Restatement drift and duplication volume

| ID | Sev | Category | Location | One-line finding |
|---|---|---|---|---|
| **U8-01** (= U7-4, expanded) | **M** | consistency | Drifted: PSQ :16/:39/:98/:140, VSQ :18/:97, Block :52; Ruled: Parent §3.1 #2:112, Block :64/:557, VectorLSQ :16/:100 | The admission conjunction's third conjunct is spelled **`credits ≥ nsLsElem ∨ NSQ-slot-free`** in 7 copies (the pre-bundle `free_credits` reading — the exact spelling whose drift produced G-27's −2 overdraft) against the ruled **`avail ≥ nsLsElem ∨ NSQ-slot-free`** (running balance) in the owning copy and 5 others. Read literally, the drifted copies re-open G-27 for one term. PSQ:39 additionally drops the head-priority middle conjunct without the scalar-store qualifier. |
| U8-02 | M | duplication | ~35 copies / 12 files (MergeBuffer 13, Block 8, ...) | The participation formula is restated ~35x; all copies currently carry the G-13 third term (identical), but there is no mechanical co-occurrence gate over the set's most-copied formula. |
| U8-03 | M | duplication | ~25 copies / 6 files | The five VSQ-id frontier definitions (each with `sta_done` conjunct, placeholder carve-out, settled escape, `psLsElem > 0` reading, mark-skip term) exist in 4-6 copies per frontier — substantively identical today; M1→G-2→G-12 each had to reach ~6 sites and the next amendment will too. |
| U8-04 | m | duplication | `sta_done` lifecycle restated ~104x / 8 files (PSQ owner 36) | Identical today (G-3 even counts 104); deliberate per-file register density, but each copy is an independent drift site. |
| U3-5 | m | duplication | VLQ §1.1/:88/:127/:197 and §0/:36/:106-110/:200 | §15 R2 and G-38 mechanisms each restated near-verbatim 4-5x within one file. |
| U2b-7 | m | duplication | ≥15 sites across the four load files | The "nuke = squash + refetch; stored-VA departure is live-entry-replay only" mechanism restated in full (G-6's Homes name 2 sites). |
| U8-09 | m | duplication | §0 vs §2/§3 in VectorLSQ/MB/PSQ/VSQ/Block | Within-file: §0 summaries restate body rules (identical today) — the "register says open while body says ruled" recurrence class one level down. |
| U8-10 | m | duplication | §6 tables vs Block §7 vs TB §4 (~30 test names x 2-3 levels) | Test-obligation text rewritten rather than referenced at each level; no missing/contradicting row found. |
| U8-06 | m | duplication | Four-mutator sentence ~8x / 5 files | Identical; the credit-conservation spine. Single-source at PSQ §3.0. |
| U8-05 | m | faithfulness | PSQ §3.6:242, Parent §1.2a:37; ADR §16 g-PE | The reader-guard nine-site list omits the ADR's site-6 swap-invariance nuance in both spec copies. |
| U8-08 | m | duplication | RAR `rar_p0[]` vs RAW `nuke_pipe.p0[]` | Deliberate G-37 mirror — keep both; but neither staging array has a Block §2 sizing row, so they cannot be retuned together. |

**Redundant functionality examined and NOT to merge (ruled dual mechanisms, recorded so future passes do not collapse them):** `mdp_wakeup` fast path vs `st_addr_ready` frontier poll (spurious-benign fast path + normative backstop, U8-07); `rar_p0[]` vs `nuke_pipe.p0[]` (two genuine structures, U8-08); the W4a/W4b split; the `tlb_walk_done` two-carrier split. U8-12 additionally verified **no orphaned rules and no dangling consumers** among the swept field/edge pairs.

### C4 — Template / structure / vocabulary conformance (U9)

| ID | Sev | Category | One-line finding |
|---|---|---|---|
| U9-1 | M | self-containment | The template-mandated **"Assumed decisions" section is absent from all 15 files** (grep = 0). Either add it or record a documented ruling that §8 subsumes it. |
| U9-2 | M | consistency | All 14 sub-blocks replace the template's §0 (concept table + observable I-invariants) with "Inherited Frozen Decisions" without declaring the variant. |
| U9-3 | M | consistency | The Block's top-level section set diverges from the template §0-§9 (renamed §1-§7, no FSM section, no Cross-References section) without an in-file variant statement. |
| U9-4 | m | consistency | The §6-Test/§8-Open-Items pair exists in all sub-blocks but is not defined in the template's Variant-B appendix. |
| U9-5 | m | clarity | Supersession notes stretched to 1,000-2,000+ character single rows (W20, TB redirect row) — defeats row-level `asserts:` gating and tooling truncation. |
| U9-6 | m | consistency | **CONTEXT.md:760 still defines `VecUopEntries` unstruck** although ADR §20 deletes it — a stale vocabulary-authority entry that can re-introduce the parameter. |
| U9-7 | m | consistency | `LSQv2_TestbenchInjection_Spec.md` breaks the template's two naming variants. |
| U9-8 | m | duplication | Verified pass, recorded: one §0 per file, no changelogs, no TODO/boilerplate, no broken tables, all strikes conforming one-line supersession notes. |

U9 Part 2 also delivers the **168-row ADR mandate catalog** (§1-§11: 38, §12-§15: 32, §16-§19: 36, §20: 62 incl. M1-M6 and G-1..G-49 + closing process rulings; plan-set S3: 7) with per-ruling homes and amendment chains — the coverage backbone for any future repair pass.

### C5 — Residual clarity / implementability findings

| ID | Sev | Location | One-line finding |
|---|---|---|---|
| U4-4 | m | StoreUnit §3.2 #1c:140, §1.2:70; ADR §20 M6 | For a vector uop whose M6 STA run spans `psLsElem` s1 stages, no spec pins which stage's `write_addr` edge fires the single per-uop `mark_store_addr_ready` (first-edge firing would wake `C_MA` waiters early). |
| U2a-3 | m | coherence | LRQ §3.7:172, §1.3:71 vs LoadUnit §2:108; ADR §20 G-45 | The LRQ's `kill_real_complete` is gated on `uop_early_fired`, a LoadUnit `state_coalesce` field with **no declared carrier** to the LRQ (the same producer-gap class G-34 closed by naming the payload). |
| U2b-3 | m | consistency | LoadUnit §3.7:190 vs §3.8:194; ADR §20 G-45 | §3.7 calls the early "per-cflow, not per-uop"; §3.8 states the ruled per-uop form — an implementer reading §3.7 alone would fire per vector cflow. |
| U2b-2 | m | clarity | LoadUnit §1.2:72 | `LoadToDCacheReq.data` (the VLENB beat) has no request-side semantics defined (unfillable on a read). |
| U2b-5 | m | clarity | LoadUnit §1.1:60 | The `lrq_reissue` payload enumeration omits the stored VA that §3.10 and LRQ §1.3 require. |
| U2a-4 / U2b-6 | m | clarity/dup | LoadUnit §1.1:58 vs §3.3 #1:140 | The scalar path's five ordering marks have two unreconciled declared carriers (payload tuple vs G-12 pending table) in the same file. |
| U2a-5 | m | clarity | RAW §6:154 vs §8:229 | A negative control asserts an exhaustive `reader_guard` census that its own §8 tombstone falsifies (the retired "grep = 0 attestation" class). |
| U7-3 | m | self-containment | VSQ:171, VectorLSQ:237 | Two bare internal cites (`§3.2a`, `§3.1a`) do not exist in their own files. |
| U7-5 | m | clarity | LoadUnit:101, LRQ:95 vs Parent §1.3 | The DTLB response's identity field is spelled `tlb_hint` on the wire but latched as `tlb_hint_id` in the two consumers — the seam would fail the set's own Gate-2 identifier-set rule. |
| U3-2 | M→(listed here for flow) | self-containment | VLQ §2:65/§3.1 #2:81/§8:206 vs MB §3.1 #2:84 | G-35's `dst_initialised` flag has **no declared set edge anywhere in the set**; VLQ §8 claims "the MB names the edge" while MB §3.1 #2 explicitly disclaims it — the two files point at each other. (Counted in the M totals.) |
| U3-3 | m | clarity | MB §5:140 | `sext` "arrives on the VecLSQUop" is a stale carrier attribution after the record split. |
| U3-4 | m | clarity | VLQ §8:210 vs :206 | "No open item remains ... both closed" is contradicted by the `[dst-init-edge]` residual conceded in the same paragraph. |
| U4-3 | m | self-containment | StoreSetCL §2:68 | Cites the parent's `state_storeset[tid]`, which occurs nowhere in the parent. |
| U4-6 | m | clarity | StoreUnit §2:101 | The `sc_rec` row conflates G-23's admission-edge clear with an "arming" verb; self-contradictory next to "resolution clears". |
| U1-7 | m | consistency | Block :268/:426 vs :17 | The authority order is stated three times with different strength; §3's ordered list omits ADR 0043 from the list itself. |
| U1-8 | m | clarity | Block :64, :49-50, :773, :657 | Amendment narrative interleaved into operative rule cells; one stale precision-cite (`§2:134`). |

---

## 4. Verdict per review question

**Q1 — Fidelity to ADR 0043 + plans.** Faithful at the mechanism level: every §1-§11 narrative ruling, R1-R6, G-1..G-13, the g-* grill, M1-M6 and G-1..G-49 are present with their amendment chains at ~92% of their declared homes, and no superseded model survives as live text anywhere. The fidelity residuals are exactly the delivery-contract class: ~20 rulings have at least one declared home where the content is absent, stale, or displaced (C2), and three cross-ruling interactions leave an event unpaid or an assert unsound (C1). The plan-set's live content (Q-1 strict-only, Q-8 window, Q-9 PMA, seqnum ban, etc.) is carried in the specs and verified by U1/U7 token checks.

**Q2 — Consistency / clarity / self-containment / logical coherence.** Consistency is strong where it matters most (the four restatement families the ADR flags are identical everywhere except one spelling family — U8-01; tokens single-meaning; W-row payloads equal; §8 registers honest). Self-containment is good: 3 unresolved citations in ~6,000 (U7-1/U7-3, U4-3), plus one undeclared interface (U1-1) and one unwired flag (U3-2). Logical coherence has the one blocker (U3-1) and the unpaid-event gaps (U5-2, U2a-2); the ORB/NSQ/credit/drain liveness chains the ADR closed are restated consistently (U7 check c/e all PASS). Clarity residuals are localized (C5).

**Q3 — Duplication / redundant functionality.** Duplication is the set's dominant structural property: 16 clusters, ~230 restatement sites above the normative homes. It is *currently consistent* everywhere except the admission-conjunction credit term (U8-01) — but the set's own history (M1→G-2→G-12 each reaching ~6 sites; the "restatements go stale" lesson of G-13 and the closing note) says the next amendment will re-create drift unless the C3 single-sourcing restructure lands. Redundant functionality: the deliberate dual mechanisms are ruled and must be kept; no accidental redundancy, no orphans, no dangling consumers were found (U8-11/U8-12 clean sweeps).

---

## 5. Recommendations

1. **Fix U3-1 first** (B): reconcile the VLQ §3.5 retire-ordering assert with the G-48 fault-completion hold (scope the assert or accept the reorder explicitly), and add the fault+echo case to `test_retire_watermark.py`.
2. **Repair C1** as one batch (U5-2, U2a-2, U1-3, U5-3, U5-4, U5-6) — each is a one-sentence mechanism ruling; route through a short grill since two of them (U5-2, U2a-2) need an architect decision on the paying event / hold row.
3. **Repair C2 as a per-ruling checklist pass** (the ADR's own delivery rule): for each of the ~20 findings, land the content at the cited home or record the realized location in §8. U9's 168-row mandate catalog in `U9-template-catalog.md` is the ready-made checklist backbone.
4. **Single-source the four biggest restatement families** (participation formula → LoadUnit §3.1a #1; admission conjunction → Parent §3.1 #2 — re-spelling the 7 drifted copies is urgent regardless; frontier definitions → Parent §3.4 + PSQ §3.8; `sta_done` lifecycle → PSQ §2/§3.1) and add the two mechanical gates that would have caught this round's defect classes: a **restatement co-occurrence gate** and a **home-resolution gate** (every `Homes:` clause resolves or is registered), alongside ADR §20 G-47's four gates.
5. **Template conformance (C4)** is one template edit away for U9-1/U9-2/U9-3/U9-4 (declare the variants) and one CONTEXT.md strike for U9-6.
6. **Do not** deduplicate the ruled dual mechanisms (U8-07/U8-08) or collapse the W-row discipline's intentional restatements — U7 verified the discipline is currently drift-free except U7-2.

---

## 6. What this review verified clean (for the record)

- Superseded models: 0 live occurrences across ~25 token families, 4 independent sweeps.
- §8 registers: 15/15 honest vs bodies (sensitive cases spot-verified: TB G-40, MB items 11-12, VectorLSQ, Block G-44/I11, PSQ W4a/W4b + G-1).
- W-row seam: W1-W21 + 6 suffixed rows — producer/consumer identifier sets equal (1 prose residue: U7-2).
- Cross-references: ~6,000 citations, 3 unresolved.
- Restated-rule families (participation, admission conjunction except the credit term, frontier/sta_done rows, credit arithmetic + G-1 third branch, clear-at-admission, G-38 squash keying): identical at every site.
- Hygiene: LF-only 15/15; no changelogs, no TODO/boilerplate, no broken tables, no duplicated §0.
- Term conformance vs CONTEXT.md: all load-bearing coined symbols used with recorded meaning; `LsInstEntries`/`LQIdW`/`VSQIdW`/`is_frag1`-as-line-index/`tlb_hint`/`cflow_hint`/`uop_drained`/`barrier_processed`/`bc_free_sq_entries`/`VEC_LFST_ENABLE` all present at their record-named files (exceptions itemized in C2).
- Sizing arithmetic: ORB 16/8 (G-46 minimal override), NSQ 16, `LsInstEntries = ceil((VectorLsIqSize + NSQSize)/2)`, `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)`, StoreSet sizes 1024/64/250000/8192, DTLBPorts = 7 — present and arithmetically consistent in Block §2.

---

## 7. Method note

Orchestrated per the `pyo3-debug` skill's Phase-1 pattern: the main agent scoped and dispatched, never analyzed; ten independent units (8 file-scope fidelity/coherence units, 2 set-wide grep-driven units, 1 template/catalog unit) each read the full ADR + plan-set S3 + their scope files and wrote self-contained reports. The orchestrator spot-verified the blocker (U3-1) and the drift family (U8-01) against the raw spec text before publishing. The U2 double-run (U2a/U2b) gives one unplanned independent replication of the load-pipeline scope; its two finding sets are disjoint in the main and mutually consistent where they overlap (the ordering-marks dual carrier).

Severity scale: **B** = correctness/liveness/spec gap blocking implementation; **M** = real defect (wrong/missing/contradictory content); **m** = clarity, hygiene, duplication.
