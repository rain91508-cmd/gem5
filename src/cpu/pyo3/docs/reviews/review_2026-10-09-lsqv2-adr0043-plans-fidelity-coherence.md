# Review — LSQv2 spec set vs ADR 0043 + the three plan-sets: fidelity, consistency, clarity, self-containment, coherence

**Date:** 2026-10-09 · **Baseline:** HEAD `720fef444f` (post five-review fix pass `1d3c55aaca`, G-20..G-22, census hardening `720fef444f`)
**Nature:** review only — no spec, ADR, plan, or status file was edited by this review (status.md's Current Focus was updated per the skill's tracking rule).
**Instrument:** 10 independent panels (A1–A10), each assigned a disjoint authority slice or lens; every citation re-derived by grep at HEAD (prior `docs/reviews/*` treated as unverified leads). Sub-reports: `docs/reviews/_lsqv2_adr0043_plans_review_2026-10-08/A1…A10-*.md` (1,346 lines total).
**Gates re-run this session:** Gate 3 `tools/diag/homes_dependent_census.py` → **clean=45, exit 0**; live-open-marker census over all 15 §8 registers → **0 genuinely-open entries**; LF-only 15/15.

---

## 1. Verdict — the two questions

### Q1. Were all design changes in ADR 0043 and the related plans faithfully updated to the spec?

**Yes at the mechanism level — with a quantified residue concentrated in the *record* layer, not the mechanism layer.** Every one of ADR 0043's §1–§20 ruling groups was checked bullet-by-bullet against its `Homes:` clause, with the final (post-amendment) form as the standard:

- **§1–§7 (A2), §8–§11 (A3), §12–§14 (A4), §15–§19 (A5), §20 M-series (A6), §20 G-1…G-22 (A7): 0 fidelity blockers.** All headline mechanisms verified APPLIED at their primary homes: the free-list PSQ with four exhaustive mutators and `vsq_id` keying (M2), three-branch cancel return (§15 R1 + M2 + G-1), per-cflow `write_addr` (M6), R1's amended retire gate with `sta_done`/drained/placeholder carve-outs (M1/G-2/G-3), zero-participation store vacuous retire (G-12/G-21/G-22), `(rob_idx, uop_idx)` load-side squash fan-out (G-4), the `(n+2)`-bit age key with liveness gate (G-18/G-18a), `tlb_hint` + store TLB transaction table (G-11/G-11a/G-16/G-19), epoch stamped on `translate_req` (G-20), UnalignQueue deleted with `nsLsElem=2`, LRQ alloc-at-generation with `lrq_idx` return, link-list explicit state, record split to `ls_insts[]`, DTLBProbeCL E2 addendum fully authored (G-6), ReadOperand/WriteBack external mechanisms authored (G-7/G-8).
- **Plans (A8):** a 68-row design-change inventory — **48 SPECIFIED · 15 SUPERSEDED (ADR cited) · 3 DEFERRED (cited) · 2 DROPPED-SILENTLY**. Every scope-classification decision, frozen-port promise (plan-1 §1.4), invariant (plan-2 I1–I11), and rejection with a plan antecedent is either in the specs or recorded in the ADR. **97% of plan content is accounted for.**
- **The residue, by class:**
  1. **Consumer-side prose restatements that still carry superseded rationale** — chiefly RAW (below); mechanism safe, text contradicts the ruling where the ruling says it lands.
  2. **Record/registration layer** — §8 vs body honesty in 5 files; two live defects registered only in review docs (A1-5); CONTEXT.md missing `ls_insts[]` and keeping a struck G-18 formula (A1-6/7); G-7/G-8 registration homes absent (A7-3); the Status line and §20 heading undercount the five-review round (A1-1).
  3. **Missing test obligations** — g-7's boundary assertion never added to the parent §6 row (A5-1); plan-2's W0 interface-contract test never reached any spec (A8-1, the sole plan-MAJOR).
  4. **ADR-internal stale text (authority-side, not spec-side)** — §14 G-7 and §14 G-10 read live without their §20 amendment markers (A1-3/A1-4/A7-1); §17 `g-V6` grants both skip cases against G-15a (A7-2); §15 R3's action clause contradicts its own analysis (A5-7); §6's "VSQ full OR NSQ full" unmarked (A2-7). *The specs are right; the ADR's own earlier sections are wrong unmarked* — the same inversion §20 already recorded for the UnalignQueue tombstone.
  5. **`Homes:` clause precision** — ~20 phantom or over-broad entries across §12–§20 (A4-4, A5-6, A7-4/5: e.g. `Block §1.2`, `LRQ §3.10`, `Parent §3.2`, G-1→LoadUnit) plus 8 sites citing the nonexistent `ADR §2.3` (A2-3). Gate 3 passes at *identifier* level; it does not check section numbers — this class is invisible to all three gates.

**Net:** no design change was found silently lost at mechanism level; the fidelity debt is citations, registrations, prose, and test rows.

### Q2. Is the updated spec consistent, clear, self-contained, and logically coherent?

**Consistent at the seams, mostly clear, not yet fully self-contained, and not yet logically coherent — 3 blockers and a coherence cluster stand between the set and implementation.**

- **Consistency (A9 seam matrix):** 21 W-rows payload-exact at both ends; the full G-4 squash fan-out, all key spaces, all five-frontier conjuncts at every consumer except two sites, every §2 parameter, and all four external seams (DTLB E2, IQ echo + `VectorLsIqSize`, ReadOperand, WriteBack) verified clean. Defects: **7 MAJOR seam breaks** (§3 clusters) — `execute_vec_store`'s `field_idx/chunk_idx` present at 2 of 5 declarations; W2's target list omitting StoreUnit; three cross-child edges with both endpoints but zero parent rows; W18b's forbidden `(rob_idx,uop_idx)` read; PSQ §3.8's stale "four frontiers" opener.
- **Clarity:** the five sampled load-bearing concepts (cflow, visibility frontier, credits, squash key, uop-vs-instruction records) are defined once and restated consistently — except named sites. Weaknesses: multi-KB cells mixing normative text with history (worst: StoreUnit `translate_req` ≈4.5 KB, LoadUnit header ≈1.6 KB sentence), undefined terms in normative predicates (`same-cycle-cancel`, `flushed[i]`), and test rows that state pre-ruling forms (parent §6 admission, `sq_empty`).
- **Self-containment:** 5 files' §8 declare "no open items" while their bodies carry FLAGGED/REPORTED/ARCHITECT items (MergeBuffer's NC-re-write HARD ERROR on legitimate input, TestbenchInjection's redirect-source class, RAR's contradiction, Block's load-side `field_idx` question, parent's `squashed_num` seam); review-only ids (`LOD-7`, `M-12`, `SU:80`, `F9-vector`) sit in normative text; line-number citations already rotting.
- **Coherence:** 3 blockers (§2) + the StoreUnit carrier cluster + one frontier rule collision (A10-2) — each a state/sequence that breaks or cannot be decided from the text as written.

**Overall: faithful but not yet implementation-ready.** The mechanisms the architect ruled are in the spec; what remains is a fix wave over record/registration/text plus six architect-level spec-gap rulings (§5). No settled mechanism was reopened by any finding.

**Raw tally: 144 findings — 3 BLOCKER / 51 MAJOR / 90 MINOR** (panel-summed; ≈6 are cross-panel duplicates of the same site → ≈138 unique). Per panel: A1 0/7/6 · A2 0/1/7 · A3 0/2/3 · A4 0/2/2 · A5 0/3/4 · A6 0/2/2 · A7 0/3/7 · A8 0/1/3 · A9 1/6/7 · A10 2/24/49.

---

## 2. Blockers (3) — all independently spot-verified by the synthesizer at HEAD

### B-1 (A9-1) — `kill_real_complete` cannot reach anyone: no declared consumer, and its payload cannot form the port it fires.

- **Evidence:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:71` declares the output `(tid, lrq_idxs ≤ LRQSize)` fires the compensating `fu_real_complete` "here rather than through the LoadUnit"; `LSQv2_Block_Spec.md:299` types `fu_real_complete` as `(cluster_id, iq_local_id[, seqnum])`, fired from the parent (`LSQParentCL:85`); **parent grep `kill_real_complete` = 0**; LRQ stores no `cluster_id`/`iq_local_id`; LoadUnit mentions it only in a test row (`:257`).
- **Impact:** H13's no-pass kill compensation — an `early_fired` entry killed while held on `C_MA`/`C_ST`/`C_SMF` — cannot reach the IQ: the exact "IQ entry and scoreboard pending forever" failure H13 exists to close. Also registered as M-7 in the fix-pass commit but **in no §8 or status.md Open Issues** (A1-5).
- **Fix:** declare the carrier (store `cluster_id`/`iq_local_id` on the LRQ entry at `generation_alloc`, or name the reverse map) and the routing edge (a parent W-row or a LoadUnit input), in LRQ §1.3/§1.4 + Parent §1.2b; register it until fixed.

### B-2 (A10-1) — LRQ §3.3 states two mutually exclusive writer rules for `scheduled`; the operative reading re-opens the two-pass hazard on every re-selected entry.

- **Evidence (same line, `LSQv2_LoadQueueReplay_SubBlock_Spec.md:146`):** "**The winner sets `scheduled`** and appears on `reissue_out` this cycle" vs. "**the selection pass is not a writer** (the former 'selection sets' writer is **struck**)" and "the winner's set is a **NO-OP**". The paragraph itself identifies the divergent case — a re-selected entry whose replay fate cleared the bit — then rules selection never re-sets it.
- **Impact:** under the "not a writer" reading, a re-selected entry stays `¬scheduled` while its pass sits at LoadUnit s0–s3 → selectable next cycle → two passes for one cflow: duplicated completion, double LRQ free, duplicate MergeBuffer scatter. `test_no_double_inflight` covers only birth→first-fate (`:219`).
- **Fix:** choose one writer rule and delete the other sentences; if selection sets, keep the predicate as is; if birth-only, add a re-issue-in-flight exclusion to the candidate predicate. Extend the test past the first fate.

### B-3 (F1-1) — RAR §3.4 declares an unreconciled per-cycle query-bound contradiction and forbids the implementer from choosing — while §8 says "None."

- **Evidence:** `LSQv2_LoadQueueRAR_SubBlock_Spec.md:110` — "the two halves of this claim are recorded as a **CONTRADICTION**, not reconciled … a reader must not silently pick one side" (half (a): `reqs ≤ LoadPorts`, per-request `resp[slot]`; half (b): "one query per cycle, irreducibly"); `:194` — "## 8. Open Items — **None.**"
- **Impact:** on any multi-cflow cycle the implementer cannot decide how many `resp[slot].violation` bits appear at N+1; dropped queries mean missed `flushAfter` and a stale load retires. **This is a spec gap the file itself reports for a ruling** — route through the grill gate (§5).

---

## 3. Cross-panel convergences — the fix-first list (each found independently by 2+ panels)

| # | Finding | Panels | Sites | Fix shape |
|---|---|---|---|---|
| C-1 | **RAW carries zero `sta_done` and still states the pre-M1 falsified rationale** ("addr-unknown store is outside the PSQ; one condition covers both") — a named M1 home; mechanism safe only via the parent's frontier | A2-1, A4-1, A6-1 (+ A4-3: LRQ gloss) | `LoadQueueRAW:19/65/92/102`; LRQ `:54` | one M1 sentence + strike the vacuity argument in RAW §0/§1.1/§3.1; pointer in LRQ §1.2 |
| C-2 | **`st_addr_ready` triple-contradiction + missing conjunct:** parent §3.4's gloss omits `sta_done`/stale-term (counts only "three" M1 rows); Block §3.6:404 carries a phantom "`C_ST`'s residual address-visible half" (unique hit set-wide, struck by BLK-01 elsewhere); parent over-attributes C_ST/C_SMF/AMO-DRAIN to it | A3-1, A3-2, A9-11-adjacent | `LSQParentCL:163/175`, `Block:404`, `Block:731` | restate parent row to PSQ §3.8's form; strike the residual clause; narrow the consumer column to C_MA + strict + diagnostic |
| C-3 | **NSQ head-priority missing at named/derived homes:** VectorLSQ §1 states the old two-term admission (a named §20 home); parent §6 `test_insert_routing` row states the two-term form — a red test would ship the `[g-P11]` starvation green | A6-2, A2-4, A10-9 | `VectorLSQ:16`, `LSQParentCL:257` (vs normative `:112`) | quote the three-term conjunction in both |
| C-4 | **ADR-internal unmarked supersessions** — §14 G-7 (epoch-compare wake, struck by §20 G-10), §14 G-10 ("VSQ computes", struck by §15 R1), §17 `g-V6` (both cases, narrowed by G-15a), §6 slogan, §15 R3 action clause | A1-3/4, A7-1/2/8, A2-7, A5-7 | ADR `:153/156/187/57/172` | in-place `[AMENDED/SUPERSEDED]` markers (authority-side edits) |
| C-5 | **`Homes:` phantom/over-broad cluster** (~20 entries): nonexistent sections (`LRQ §3.10`, `Block §1.2`, `Parent §3.2`, `ADR §2.3`×8) and empty homes (g-9→StoreUnit/Parent, G-1→LoadUnit/VectorLSQ, R4→VectorLSQ §0…) | A2-3, A3-4, A4-4, A5-6, A7-4/5 | see sub-reports | prune/re-aim; add section-number checking to Gate 3 |
| C-6 | **§8-vs-body honesty failures (5 files)** + defects registered only in review docs: RAR "None." over its own contradiction; MergeBuffer "no open ruling" over two FLAGGED items incl. an NC HARD ERROR on legitimate input; TestbenchInjection's redirect-source class (appears in no other spec/ADR); Block `:377`'s load-side `field_idx` question; parent's `squashed_num` seam; plus `kill_real_complete`/RAR-budget live only in commit/review prose | A1-5, A7-3, A10 (F1-2, G1-1, G3-1, A10-8/-12), A9-12 | per sub-reports | register each with owner + blocking batch, or close |
| C-7 | **`execute_vec_store` seam split:** `field_idx, chunk_idx` present at Block §3.5(a) + StoreUnit, absent at Parent W2, VectorLSQ §1.1, ReadOperand's claim of four-way agreement; W2's target list names only VectorLSQ though StoreUnit declares it as its W2 callee | A6-3, A9-2, A9-3 | `Block:375`, `Parent:55`, `VectorLSQ:48`, `ReadOperand:84` | add fields + "→ VectorLSQ/StoreUnit", or state abbreviation authority |
| C-8 | **RAW §7 W4a stranded attribution** (§20 struck form; RAW's own §3.1 says W4b) | A4-2, A5-2 | `LoadQueueRAW:212` | W4a → W4b |

---

## 4. MAJOR findings not covered by the convergences (deduped, by domain)

**Store-side coherence cluster (A10-H2, StoreUnit) — carriers the text does not support:**
- **H2-2** `write_addr`'s slot tuple has **no Nack field** on the only port performing a translate-Nack; PSQ mirrors the gap — a Nacked store either marks `addrValid` on an untrustworthy PA or is indistinguishable from a fault.
- **H2-3** the cross-line pass's **second `translate_req` has no issuing stage** (s0 issues "both across cycles" with no holding state; s1 only consumes results).
- **H2-4** the s1 **`xlate_epoch` compare has no declared input** (the entry doesn't exist yet at first response; §1.0 declares "nothing else" readable).
- **H2-5** §6 requires a **squash-clear for `amo_rec`** that §2/§3 never define — a killed AMO leaves stale RMW state for the next occupant of the `vsq_id`.
- **H2-1** StoreUnit names the shape-holder record as the deleted `uops[]` with the wrong free edge (vs `ls_insts[]`, ADR §20).

**LoadUnit coherence (A10-H1):** three incompatible statements of whether a live-entry replay issues `translate_req` (`retranslate=0`'s effect undefined); the s2 query-bundle contract vs the high-side "no registration" law (would double-register a misaligned high side); park semantics vs "high side continues"; the misaligned head's completing s3 vs `LRQ enqueue`-exactly-once.

**Frontier/record:** A3-3 (`data_ready` parent row omits `sta_done`; publication-home dispute); A9-10 (W18b's forbidden pair-key read); A9-11 (PSQ §3.8 "four frontiers" opener); A9-4 (**three cross-child edges — `set_reservation`, `lrq_reissue`, `set_early_fired` — with both endpoints but zero parent rows**, the PAR-1 shape W19 was created to fix); A9-12 (load-side `field_idx` has no carrier; question "reported" in prose, unregistered, while §8 claims zero open).

**Tests/registers:** A5-1 (g-7 boundary assertion missing from parent §6); A5-3 (Block §3.6 omits `set_store_delivery_done`; §8 denies the site §0 asserts); A5-4 (Block §8 R1 row pre-G-1 two-branch text); A10-10 (`sq_empty` assert drops PAR-5's barrier conjunct); A10-H2 (StoreSet `ssid` echo still stated at two sites post-shrink); A7-3 (G-7/G-8 registration homes absent); A8-1 (W0 interface-contract test never landed); F1-3/4/5 (RAR §0 rationale drift, undefined `same-cycle-cancel`, §6 test states registration backwards); F2-1/2/3 (RAW Nack predicate two ways, undeclared `flushed[i]`, phantom §3.3 F1-B citation); G1-1/G3-1 (§8 honesty, above).

**Authority/record (A1):** A1-1 (Status line/§20 heading undercount G-1…G-22 as "nine"), A1-2 ("Application state" stale on all four claims), A1-6/7 (CONTEXT: `ls_insts[]`=0 hits, live `VecUopEntries`, struck G-18 formula `2n=256`), A1-10 (status.md Current Focus chain stops at G-14/G-19).

*(All 51 MAJORs with evidence: sub-reports A1–A10; MINORs omitted here by design — they are citation-drift/editorial and enumerated in the sub-reports.)*

---

## 5. Spec gaps requiring an architect ruling (grill-gate items — do not code around)

1. **RAR per-cycle query bound** (B-3) — the file reports it; rule `≤ LoadPorts` responses/cycle vs one; register until then.
2. **Load-side `field_idx`/`chunk_idx` carrier** (A9-12) — extend `execute_vec_load`, or rule the `uop_idx → field_idx` derivation; SEGMENT loads are otherwise unbuildable.
3. **`st_addr_ready` placeholder precedence** (A10-2) — "(with store bytes)" exclusion and the barrier hold are mutually exclusive as written (Block §0 `:49`, PSQ §3.8:250); rule the precedence (recommend: barrier hold is a stop rule overriding the exclusion on this frontier).
4. **StoreUnit carrier set** (H2-2..H2-4) — Nack bit in the `write_addr` slot; second-translate stage; s1 epoch input source. (H2-1/H2-5 are text fixes, no ruling needed.)
5. **Testbench redirect-source class** (G3-1) — trap-vs-mispredict discrimination, registered nowhere.
6. **`kill_real_complete` routing/identity** (B-1) — decide the carrier (LRQ entry stores IQ identity vs parent-side reverse map) before wiring.

---

## 6. Coverage — what was verified clean

- **ADR fidelity:** every bullet of §1–§20 classified APPLIED / PARTIAL / SUPERSEDED-BUT-UNMARKED at its homes (per-bullet tables in A2–A7 sub-reports). Fragile items all confirmed: RAW `vsq_id` re-key, `generation_alloc` return, RAR lifetime vs LRQ free, `retire_ready` settled escape, once-per-`(cflow, epoch)` re-fire, W4a/W4b ownership (except RAW §7), UQ tombstones, `VecUopEntries` deletion, G-13's `uop_idx` participation term at every restatement (fabricated citation absent set-wide), G-14 mask drain, G-17 parameter rows, G-20 epoch on both port rows, G-21 FREE-follows-RETIRE, G-22 W19 listener.
- **Seams clean (A9):** 21 W-rows payload-exact; full G-4 fan-out; all key spaces incl. `VSQIdW = n+2`; five-frontier conjuncts at consumers (except C-2); every §2 parameter incl. `DTLBPorts=7`, `LRQSize % free_width = 0`, `ORBSize` reconciliation; all four EXTERNAL seams present and field-matching.
- **Plans (A8):** 68-row inventory (§ table in sub-report); every ADR rejection with a plan antecedent recorded; all three plan Status lines correctly superseded.
- **Gates:** Gate 3 census clean=45 exit 0; 0 live open-markers in 15 §8 sections (by register extraction); 15/15 LF; five-pass commit hashes exist; §0–§8 skeletons present (Block extends to §9 — the record's "§0–§9" claim is wrong for 14/15, A1-9).
- **Not covered:** `src/` code (out of scope — documents were the subject); exhaustive per-concept sweeps beyond A10's five sampled concepts; the 15 `block_testplan/` files (still deferred per §17 `g-testplan`).

---

## 7. Recommended fix order

1. **Wave A — the 3 blockers** (B-1 routing decision via grill for item 6 of §5; B-2 one-writer rule — text-only; B-3 grill for item 1).
2. **Wave B — convergences C-1…C-8** (each is a small, fully-specified text edit; C-1/C-2/C-3 are the correctness-adjacent ones).
3. **Wave C — §8/registration honesty (C-6) + ADR in-place markers (C-4) + Homes pruning (C-5)**; then re-run Gate 3 with a section-number check added.
4. **Wave D — StoreUnit/LoadUnit coherence clusters (§4)** and the remaining MAJORs.
5. **Wave E — MINORs** (editorial sweep: run-ons, line-number cites, undefined terms, §0 lists).
6. Re-run this review's panel on the fixed state before Batch-1.

---

## 8. Panel roster and sub-reports

| Panel | Slice | Report | Verdict (B/M/m) |
|---|---|---|---|
| A1 | Authority & record (Status line, §8 registers, gates, CONTEXT) | `A1-authority-record.md` | 0/7/6 |
| A2 | ADR §1–§7 store/load core | `A2-adr-1-7-store-core.md` | 0/1/7 |
| A3 | ADR §8–§11 commit/ordering/AMO/carry-overs | `A3-adr-8-11-commit-ordering.md` | 0/2/3 |
| A4 | ADR §12–§14 Gate-2 + closure | `A4-adr-12-14-gate2-closure.md` | 0/2/2 |
| A5 | ADR §15–§19 wave-2 + grill | `A5-adr-15-19-wave2-grill.md` | 0/3/4 |
| A6 | ADR §20 M-series + id-less bullets | `A6-adr-20-M-bullets.md` | 0/2/2 |
| A7 | ADR §20 G-1…G-22 | `A7-adr-20-G1-G22.md` | 0/3/7 |
| A8 | Plan-set fidelity inventory (68 rows) | `A8-plans-fidelity.md` | 0/1/3 |
| A9 | Cross-file seam matrix | `A9-crossfile-seams.md` | 1/6/7 |
| A10 | Clarity / self-containment / coherence (15 files) | `A10-clarity-selfcont-coherence.md` | 2/24/49 |

All sub-reports are under `docs/reviews/_lsqv2_adr0043_plans_review_2026-10-08/`. Every finding in them carries `file:line` evidence re-derived at HEAD `720fef444f`; the three blockers and the C-2/C-3 convergences were additionally re-verified by the synthesizer before inclusion here.
