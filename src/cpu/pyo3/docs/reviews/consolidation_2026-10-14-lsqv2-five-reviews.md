# Consolidation: Five LSQv2 Reviews — Unified Issues, Validity Adjudication, Grill List

**Date:** 2026-10-14. **Repo HEAD:** `2102975a21`. **Reviewed baseline:** `004886cdf8`
(G-41..G-49 applied + audit-repair round). All five reviews claim baseline `004886cdf8`;
verified per review below. Spec/ADR/gate/status sources are byte-identical between
`004886cdf8` and HEAD `2102975a21` (intervening commits touch review docs only), so
verification at HEAD equals verification at the claimed baseline.

**Id-allocation note (2026-10-18):** this report is the definition home of the
consolidation-grill G-family: its internal `G-1…G-11` rulings are now cited
elsewhere as `CG-1…CG-11`. The ADR carries two other G-families with the same
bare spelling — `§14 G-1…§14 G-13` (closure-review rulings) and
`§20 G-1…§20 G-63` (grill rulings) — so every cite outside this report carries
its family prefix. The internal numbering of this report is NOT renumbered.

**The five reviews** (all under `src/cpu/pyo3/docs/reviews/`):

| # | File | Lines | Self-reported verdict |
|---|---|---|---|
| R1 | `review_2026-10-14-lsqv2-spec-latest-fidelity-coherence.md` ("my" review) | 829 | 1 HIGH / 16 MEDIUM / 29 LOW + Q5 duplication (11 candidates) |
| R2 | `review_2026-10-14-lsqv2-spec-adr0043-comprehensive-review.md` ("comprehensive A") | 203 | 2 blockers (Gate 2 FAIL, 2·VLQSize) |
| R3 | `review_2026-10-14-lsqv2-spec-adr0043-fidelity-coherence-duplication-B.md` ("Review B") | 246 | 4 fidelity residuals, 7 duplications |
| R4 | `review_2026-10-15-lsqv2-spec-adr0043-independent-comprehensive.md` ("independent", 10 units U1–U9) | 185 | 1 blocker / 20 majors / 48 minors (69 raw, 67 rows after 2 merges) |
| R5 | `_lsqv2_independent_2026-10-14/00-MASTER-INDEPENDENT-REVIEW.md` (IN CHINESE; "Master", 16 sub-reports A1–A8, B1–B6, C1–C2) | 229 | 0 BLOCKER / 4 MAJOR / 21 MINOR / 13 NIT (38) |

**Method.** Coordinator + 8 workers (4 review extractors, 4 theme verifiers: gates/records,
sta_done/visibility, duplication, numeric/formula). Every finding was re-verified against
PRIMARY sources (spec text at HEAD, ADR 0043, plan-sets, gate tools re-run) — never taken
on a review's word. Spec-first + ADR-supersession discipline per
`.trae/skills/pyo3-debug/IMPORTANT.md`. Docs-only; no spec/ADR/code file modified.

**Known correction applied throughout (do not repeat the error):** R1's B-1 scope "4 sites"
is wrong. Verified B-1 is **6 sites**: RAW:19, RAW:65, RAW:92 (the operative
`need_enqueue` gate formula — R1 mentions RAW:92 only as frontier consumer, not defect
site), RAW:171 (draft labeled :167, line drifted +4), Parent:169, Replay:54. Plus 2
further restatement sites in the same family: RAW:102 (release rule) and Parent:167
(`st_addr_ready` row). See F2-1.

---

## 1. Headline

- **178 unified issues** (same underlying defect reported by N reviews = ONE issue).
- **Validity: 131 VALID · 28 PARTIAL · 12 INVALID · 7 UNVERIFIABLE.**
  (VALID includes 2 items confirmed FIXED: R1 H-A, R1 L-5.)
- **Cross-review agreement is high on substance, low on severity labels.**
  All five agree: the ADR 0043 mechanism kernel is faithfully landed; the set is NOT
  certifiable as "closed"; duplication is extensive and is the drift engine.
  They disagree on: whether anything is a BLOCKER (R5: none; R2: 2; R4: 1; R1: 1 HIGH),
  probe-skip severity (HIGH vs MINOR), `dst_initialised` severity (BLOCKER vs MAJOR vs
  MEDIUM), and Gate 2's meaning ("closed in real-seam sense" vs "FAILing tool").
- **The "0 blockers vs blockers" disagreement largely dissolves on inspection:**
  R5 never examined the cross-set probe-skip gate (DTLBProbeCL is outside its 15-file
  scope), never ran the gate tools, and missed both 2·VLQSize and R4's U3-1 blocker.
  The one genuine severity dispute is `dst_initialised` (BLOCKER vs MAJOR vs MEDIUM) —
  Grill G-3.
- **11 grill items** need the user's ruling (§5). Everything else is a fix item with a
  determined remedy, an intentional/justified pattern, or a refuted claim.

## 2. Baseline verification per review

| Review | Baseline claim | Verified |
|---|---|---|
| R1 | HEAD `004886cdf8`, delta `720fef444f..HEAD` | ✓ Confirmed (scope line verbatim). |
| R2 | HEAD `004886cdf8` | ✓ Confirmed. |
| R3 | HEAD `004886cdf8`; sibling read only afterwards for §8 reconciliation | ✓ Confirmed. §8 agreement claims checked in F6/D-disagreements. |
| R4 | Baseline `004886cdf8` | ✓ Confirmed. Unit reports in `_lsqv2_independent_2026-10-15/` (U1–U9, 10 files incl. double-blind U2/U2b). No unit finding dropped; 2 named merges (U7-4 ⊂ U8-01; U2a-4/U2b-6 merged). |
| R5 | Date-based only ("2026-10-15, continuing 10-14 unit reviews"), **NO git hash** | ⚠ Traceability gap: not hash-pinned. Date anomaly confirmed (lives in a `2026-10-14` folder, dated 10-15; sub-reports B3/B5 also dated 10-15). Content consistent with `004886cdf8`. |

## 3. Agreement summary (by family)

| Family | Reviews finding it | Consensus |
|---|---|---|
| Gate 2 FAIL / cannot certify closed | R1, R2, R3, R4 | Unanimous: tool FAILs (28/1/17/10, exit 1). "Closed" claims barred by ADR §20 closing note. |
| status.md stale + ADR record stale | R1, R2 | Agree. One `status.md` entry factually false (field_idx). |
| Audit counts without record file | R1 | Uncontested, verified. |
| B-1 sta_done (6+2 sites) | R1 (4, undercount), R3 (HIGH, mis-located StoreSetCL half), R4 (U2a-1), R5 (B2-F-2 MINOR) | Agree it is real. Disagree on scope/count and severity. |
| Probe-skip gate | R1 (HIGH), R2 (B-13 MINOR) | Agree on ownership contradiction. Disagree on severity (HIGH vs MINOR). |
| `dst_initialised` unwired | R2 (BLOCKER), R1 (MEDIUM), R4 (MEDIUM), R5 (MAJOR) | Agree it is real and unwired. Disagree on severity. |
| 2·VLQSize arithmetic | R2 (BLOCKER) | Uncontested (R5 missed it). Verified. |
| Duplication as drift engine | R1 (Q5), R2 (Q3), R3 (§4), R4 (C3), R5 (Q3/C2) | Agree text is extensively duplicated; agree NO unjustified redundant *functionality*. Disagree on individual candidates (see §4). |
| `uopNum` formula vs prose | R2 | Uncontested, verified. |
| Squash-key carve-out wording | R3 (HIGH) | Uncontested, needs architect ruling (Grill G-5). |
| U3-1 VLQ §3.5 self-contradiction | R4 (BLOCKER) | Uncontested (others missed it). Verified. |
| Lemma R/V absent | R3 (HIGH) | Uncontested, verified. |
| Master "0 BLOCKER" | R5 | Compatible once scope/definitions are accounted for (see §1). |

---

## 4. Unified issue table

Verdicts: **VALID** = confirmed in current text. **PARTIAL** = real but overstated /
mis-scoped / mis-located (the correction is stated). **INVALID** = refuted, with the
contradicting evidence. **UNVERIFIABLE** = no evidence supplied and not reproducible.
"Found by" uses R1–R5. Severity shown is as assigned by the finding review(s).

### F1 — Gates, records, closure (9 issues: 5 VALID, 4 PARTIAL)

| ID | Issue | Found by | Severity | Verdict | Evidence |
|---|---|---|---|---|---|
| F1-1 | Gate 2 FAILs at HEAD; set cannot be mechanically certified closed | R1, R2, R3, R4 | BLOCKER (R2) / MEDIUM (R1) | VALID | Tool re-run: `wrow_census.py` exit 1, `rows=28 ok=1 mismatch=17 unresolved=10 comparisons=51`. Block §7:617 carries the acceptance row + measured-status note. |
| F1-2 | "Gate 2 closed" claims in record layer (`status.md:9`, commit messages `9a2376667e`, `004886cdf8`) | R1, R2 | — | PARTIAL | True only in the **real-seam** sense (W12 `set_can_wb` OK ×2, W13 order-2 OK). False as a tool verdict; false for W1 specifically (still MISMATCH: parent-only `insert_load`, `insert_store`). |
| F1-3 | `status.md` Open Issues register stale in bulk; one entry factually false | R1, R2 | MEDIUM (R1) / MAJOR (R2 B-9) | VALID | 2026-10-09 entries still bare OPEN (no RESOLVED marker though the mechanism exists). False entry `status.md:2696` (`field_idx` "not ruled") refuted by Block:377 (`execute_vec_load` carries `field_idx, chunk_idx` per ADR §20 M4) + LoadUnit:59. Honestly-open items (`VectorLsIqSize`, section-level `Homes:`) correctly remain open. |
| F1-4 | ADR record layer stale: Status line ends at G-40, §17/§20 ORB numbers pre-G-46, §20 header "63 bullets" | R1, R2 | MAJOR (R2 B-7/B-8) / LOW (R1) | VALID | ADR:3 Status line enumerates "(G-23…G-40)" but §20 runs to G-49 (:346). ADR:195 "`ORBSize = 4 < MaxFlowNum = 16`", ADR:233 "minimal: 20 ≥ 16" — neither carries a G-46 tombstone (G-46 at ADR:340 rules 8 / pool 24; its Homes never retarget the §17/§20 bullets). ADR:222 header "63 bullets" vs direct count 72. |
| F1-5 | Audit-count claims have no record file | R1 | LOW | VALID | `cc583ea9d5` ("12 coherence breaks (3 severe), 12 unaddressed, 16 partial") and `004886cdf8` ("18 findings, 9+9") live only in commit message + `status.md` prose. Control case with a record: `681eb75cd3`'s "57 claims" is recorded at `response_2026-10-09-lsqv2-four-review-response.md:25`. |
| F1-6 | Gate 4 "clean=22/8-failures" (`e2a390fdcb`) irreconcilable with 27 asserts-carrying rulings | R1 (L-NEW-13) | LOW | PARTIAL (adjudicated) | The arithmetic objection is **invalid**: tool source shows `failures` counts failed **predicate checks** (`failures += 1` per failed check, 4 increment sites), while `clean` counts **rulings** fully passing — different units cannot be added (22 clean rulings + 8 failed checks across ≤8 rulings is consistent with 27). But the commit message is genuinely misleading as written (no unit explanation; parenthetical ties "8" to the G-41..G-49 queue). Fix the message's wording, not the gate. |
| F1-7 | "ZERO OPEN FLAGS" at the delivery-contract level | R4 (qualification) | — | PARTIAL (resolved) | True as a Gate-1 census statement (`live=0`, `closed=344`, `struck=52`). False as a closure claim: (a) ADR §20 closing note (ADR:349) bars any "closed" claim until all four gates pass, and Gate 2 FAILs; (b) Gate 1 PASS excludes the register — 30 OPEN entries in `status.md`; (c) Gate 4 PASS covers only 27/72 rulings. R1's "true as a textual claim" is accurate in exactly the Gate-1 scope. |
| F1-8 | Gate 4 covers only 27/72 rulings; 45 carry no `asserts:` clause | R2 (A-5), R1 | MAJOR (R2) | VALID (nuance) | Tool output: 45× `NO asserts: CLAUSE` (6 M + 18 id-less + 21 G-1..G-22), `clean=27 failures=0`. Nuance: G-24's own Homes limit it to "every `asserts:` clause below it", so pre-G-24 absence is by design, not violation — fix is "retrofit, or rule them out of scope" (Grill G-10). R2's "16 id-less" count is wrong — it is 18 (ADR header agrees). |
| F1-9 | Block §7 Gate 2 acceptance row | R1 (M-NEW-3) | MEDIUM | PARTIAL | Row claims "`mismatch=0 unresolved=0` (exit 0)" vs tool FAIL — true as a tool-verdict mismatch. But R1's "no residual note" sub-claim is false: the same row carries "(Measured status note: at this pass the tool is not yet green … this row states the acceptance line, not a claim that today's run passes…)". |

### F2 — sta_done / visibility family (11 issues: 8 VALID, 1 PARTIAL, 1 INVALID, 1 UNVERIFIABLE)

| ID | Issue | Found by | Severity | Verdict | Evidence |
|---|---|---|---|---|---|
| F2-1 | **B-1: `sta_done` conjunct missing from visibility-condition restatements — 8 sites** (CORRECTED scope) | R1 (4, undercount), R3 (HIGH), R4 (U2a-1), R5 (B2-F-2 MINOR) | MEDIUM (R1) / HIGH (R3) / M (R4) / MINOR (R5) | VALID | `grep -c sta_done` in RAW = 0. All sites state the pre-M1 form "neither (PSQ-resident ∧ check-complete) nor drained" + the falsified subsumption rationale. Sites: (1) RAW:19 R5 key; (2) RAW:65 §1.4 `visibility_frontier` row; (3) **RAW:92 §3.1 #1 `need_enqueue` — the operative gate**, missed by R1 (cited only as consumer) and by the draft; (4) RAW:171 §7 Gate-2 follow-up (draft labeled :167, drifted +4); (5) Parent:169 Consumer-column shorthand (same row's Meaning column DOES carry the full M1 text — R1's "delete the definitional clause" remedy is over-broad: correct the shorthand, keep the Meaning column); (6) Replay:54 consumer row (no definition column — delete-and-cite-I18 is appropriate); (7) RAW:102 §3.2 #1 release rule ("every older store is (PSQ-resident ∧ check-complete) or drained"); (8) Parent:167 `st_addr_ready` row ("all its cflows PSQ-resident or drained", also drops "none stale/Nacked"). Operative frontier value is correct (PSQ §3.8 producer carries the conjunct) — definition/prose drift, not live divergence; RAW is the weight exception (it is the R5 home, so its prose is operative law text). |
| F2-2 | **Probe-skip gate: declared by LoadUnit, disclaimed by DTLBProbeCL, timing incoherent** | R1 (H-NEW-1 HIGH), R2 (B-13 MINOR) | HIGH vs MINOR | VALID (severity dispute → Grill G-1) | LoadUnit §1.2:70 "`probe-skip decision` … `(tag, skip)` … `skip = ¬isCacheable`; zero `VAProbeReq` observable"; LoadUnit §3.2 #2:133 "assert `skip = ¬isCacheable(memory_type)`". DTLBProbeCL:237 (§8 Open Items, **not** §3.5 as R1 cited): "declared by a consumer, absent here, not realised by this pass". DTLBProbeCL §1.4:73 `dcache_va_probe_req(tag, vaddr)` — no `skip` input; §3.1:110 sends probe unconditionally. Timing: probe fires at translate-req accept (cycle N); classification (`memory_type`) arrives at `dtlb_resp` — the probe fires before the skip input exists. Block §5.3 assigns DTLBProbeCL "probe-skip mechanics" — the mechanics half has no implementer. R2 understates (MINOR, "not independently re-derived"); its §8 cite is correct. |
| F2-3 | StoreSetCL `sta_done` gap: ADR §20 M1 names StoreSetCL §8 as home; §8 says nothing; §3.3 never links `addr_ready` to `sta_done`/M1 | R3 (HIGH) | HIGH | PARTIAL (framing) | `grep -c sta_done` in StoreSetCL = 0 — file-level gap real. But R3's §3.5 framing is the wrong section: §3.5 is a *consumption* site (strict gate reads the published `st_addr_ready_frontier`, whose definition at PSQ §3.8:254 carries `sta_done`) — no conjunct is owed *in* §3.5's text. The real gap is the unfulfilled §8 home + missing §3.3 linkage. |
| F2-4 | M1 `Homes:` over-claimed: all five named secondary homes contain 0 `sta_done` in the named sections | Sta_done theme (R2 10-09 antecedent) | — | VALID | RAW §1: 0; LRQ §6/§0: 0 (whole file 0); StoreSetCL §8: 0 (whole file 0); StoreUnit §1/§4: 0 (file total 4, all in §3.1a/§3.2/§3.4/§6); VSQ §1/§2: 0 (file total 5, all in §3.2/§8). Substance exists in StoreUnit §3.x and VSQ §3.2/§8 instead. |
| F2-5 | PSQ §3.8 M1-falsified tail (:257) | R1 (M-3) | MEDIUM | VALID | PSQ:257 verbatim: "the one condition that covers **both** the TLB-miss store and the ORB-evicted store, **since an addr-unknown store has no PSQ entry yet…**". Same section's :254–:256 carry the correct conjunct; :257's closing paraphrase reverts to the pre-M1 form. |
| F2-6 | RAW W4a/W4b port-attribution mismatch | R1 (M-4), R4 (U7-2) | MEDIUM / M | VALID | RAW:221 "port attributions ride **W4a**" vs Parent:79–80 (W4a = DTLB re-issue only; W4b = both PSQ RAW fires) and RAW:109 itself ("Site 2 (**W4b**…)"). |
| F2-7 | LRQ §3.2a + VSQ §3.2 #1b shorthand drops of `sta_done` | Sta_done theme | MINOR | VALID | LRQ §3.2a:119 "(a store retires only when its cflows are PSQ-resident [∧ check-complete])" — drops `sta_done`. VSQ §3.2 #1b bullets ("every cflow … has a real PSQ entry", "RAW check has completed — or is vacuous") omit it. Consumer shorthand; operative gate reads the published frontier, so no live divergence. |
| F2-8 | PSQ:257 closing per-entry quote drops `sta_done` | Sta_done theme | MINOR | VALID | :257's closing quote reverts to "neither (PSQ-resident ∧ its RAW check complete) nor drained" inside an otherwise-correct bullet. |
| F2-9 | M1 `sta_done` storage location diverges (Parent vs PSQ) | R3 (§3.1) | MEDIUM | INVALID | Premise false: PSQ §2:81 DOES enumerate it ("`sta_done[vsq_id]` — the M1 conjunct's carrier … **SET by this structure at the `write_addr` edge**"). Parent paraphrases M1's own wording ("the PSQ sets `sta_done` on the VSQ entry"). A VSQ-entry-indexed record stored in the PSQ is not two owners. Residual wording difference only. |
| F2-10 | Block:554 says `sta_done` "holds" for a never-`write_addr` store | 10-09 review (antecedent) | — | UNVERIFIABLE at HEAD | Block:554 is now blank (line drift); no Block sentence states this. Live statements are the opposite (Block:49: FENCE "`sta_done` stays 0 forever"; G-12 carve-out). The 10-09 review itself had downgraded this to MINOR phrasing. |
| F2-11 | `sta_done` storage-location wording (Parent "on the VSQ entry" vs PSQ "PSQ-owned") | Sta_done theme | NIT | VALID (wording) | Block §0:45 reconciles: "`sta_done[vsq_id]` is a **PSQ-owned** per-VSQ-entry fact, **set at the `write_addr` edge**". All three agree PSQ sets it at `write_addr`. |

### F3 — Fidelity residuals, prior findings, misc (28 issues: 21 VALID incl. 2 FIXED, 6 PARTIAL, 1 UNVERIFIABLE)

| ID | Issue | Found by | Severity | Verdict | Evidence |
|---|---|---|---|---|---|
| F3-1 | G-23 clear-at-admission heads: 4 tables still use "`Written by`" head | R1, R4 (U2b-1) | PARTIAL (R1) / M (R4) | VALID | Replay:83, RAR:68, LoadUnit:98, RAW:73 all still "`Written by`"; Block I20/§7:594 carries the doctrine. |
| F3-2 | G-25 standing ORB exchange: VSQ home missing | R1 | PARTIAL | VALID | VSQ: 0 hits "G-25"/"standing"/"exchange"; mechanism at PSQ:230 "the exchange is STANDING, not issue-triggered". |
| F3-3 | G-30 mark-advance unstated in PSQ | R1 | PARTIAL | VALID | PSQ: 0 `state_tlb_walk_epoch`; DTLB:27 "AT THE MARK — the TLBI router increments it at the mark". |
| F3-4 | G-41 home citation points at wrong Block section | R1 | PARTIAL | VALID | Mechanism at LoadUnit:146 "`cflow_hint := lrq_entry_id`"; ADR G-41 Homes cite "Block §2.1" = "Vector geometry (V6)" (Block:151); dcache rows live in §3.1. |
| F3-5 | G-42 VectorLSQ gap (no `test_mark_drain`, no G-42 text) | R1 | PARTIAL | VALID | VectorLSQ: 0 "G-42", 0 `test_mark_drain`; §1.1:40 "whole-record kill"; G-42 requires "each child §6 (`test_mark_drain.py`)". |
| F3-6 | `kill_real_complete`: identity fixed (G-34), routing residue — no W-row routes LRQ→IQ; no carrier for `uop_early_fired` gate | R1 (H-B PARTIAL / M-NEW-6), R2 (A-4), R4 (U2a-3) | MEDIUM / MAJOR / m | VALID | LRQ:71 declares `kill_real_complete (tid, lrq_idxs)` → `fu_real_complete(cluster_id, iq_local_id)`; :89 stores the pair (G-34). Parent: exactly 1 occurrence (:60, inside W6a prose). No W-row routes LRQ→IQ; W15 routes only the MergeBuffer's `fu_real_complete` to WriteBack. R4 U2a-3: LRQ §3.7 gates on `uop_early_fired` (LoadUnit §2 bit); LRQ:71 row carries `(tid, lrq_idxs)` only — no carrier for the bit. |
| F3-7 | Parent W-census has no `write_data` row | R3 (HIGH) | HIGH | VALID | Parent: 3 `write_data` hits, none a W-row (:76 W19, :77 W19b, :155 `commit_loads`). PSQ:42 declares the `write_data` callee with caller "(W2/W4)" — neither W2 nor W4 carries it. Same Gate-2/G-47 seam class as F3-6. |
| F3-8 | Ring-distance non-alias rationale (Lemma R/V) absent from Parent, PSQ, LRQ; remains ASSERT with named residual, not theorem | R3 (HIGH) | HIGH | VALID | `Lemma` appears only in VSQ (7); `ring-distance` only in Block (5), MB (2), VSQ (12); Parent/PSQ/LRQ 0. ADR:253: enumeration + Lemma R/V land; "`< VSQSize/2` assertion remains an ASSERT with a named residual, not a theorem" (residual at VSQ §8 `[ring-distance-sizing]`). LRQ:133 wakes on `block_ref`/`sq_snap` with no lemma qualification. |
| F3-9 | VectorLSQ: G-1 third RAW fire site absent | R3 (HIGH) | HIGH | VALID | G-1 Homes (ADR:150) explicitly include "VectorLSQ §1.1"; `epoch` = 0 occurrences in VectorLSQ, so the once-per-`(cflow, epoch)` deferred-fire consequence is nowhere at its named home. (R3's companion "§0 uop-granular contradiction" is INVALID — L16 is the I1 allocation bullet; the uop-granular squash text at :133 is STRUCK: "Squash is ~~uop-granular~~ **instruction-granular** (G-38)".) |
| F3-10 | Five rulings naming Block as home not stated there (L251/L248/L237/§18-accept_vec_uop/§14-G-4) | R3 (MED) | MED | VALID | L251 Homes incl. Block §8 — Block has 0 `scheduled`. L248 Homes incl. Block §2/§3 — 0 `entries[i].fault`. L237 Homes incl. Block §3/§2 — 0 `vsq_ids`. §18 accept_vec_uop Homes incl. Block §2.3 — 0 namespace-convention statement. §14 G-4 Homes incl. Block §2/§3.1 — Block has 0 `rar_reg`/lifetime text (Block:797 "no Block-side site" is factually accurate; the ADR Homes is the stale side). |
| F3-11 | Two §18 conventions absent from Parent (VEC_LFST_ENABLE, namespace) | R3 (MED), R4 (U6-7) | MED / m | VALID | g-9 Homes (ADR:208) include "Parent §1.2a/§1.2b" — Parent has 0 `VEC_LFST_ENABLE` hits. accept_vec_uop Homes include "Parent §1.2b" — §1.2b has 0 namespace/route-name-convention text. |
| F3-12 | ADR 0035 §3 "LFST clear at translation" relocation unrecorded (implicitly superseded by ADR 0043 cflow model) | R5 (M-1 MAJOR) | MAJOR | VALID | ADR 0035 Decision 3 mandates clear at translation (Status: Accepted). StoreSetCL clears LFST only at squash (:122) and FREE/DEALLOC; `mark_store_addr_ready` "The LFST table is **not** modified here" (StoreSetCL:115). Spec cites only "ADR 0035 addendum" (StoreSetCL:10,22). No supersession sentence exists. Conservative-correct (longer LFST validity ⇒ loads wait longer). |
| F3-13 | StoreUnit `uops[]` record survives as live text + stale rationale; ADR:229 premise; M-1 6-field residue | R5 (M-3 MAJOR), R4 (U4-1), R1 (M-1 PARTIAL / L-2) | MAJOR / M / MEDIUM | VALID (citation fix) | StoreUnit:16/:54 carry live "`uops[]` record … freed at this very accept"; :239/:261 carry the stale rationale without the literal token. Live record is per-instruction `ls_insts[rob_idx]`, freed at the instruction's **last** uop accept (Block:257-258, :633). ADR:229 premise ("shape lives in `uops[]` … freed at the very accept") stale. R1 M-1 residue: StoreUnit:16/:261 restate 6-field shape vs normative §1.1. **Citation fix:** R5's "consistent with LoadUnit:108's re-scope" is wrong — LoadUnit:108 is the `state_coalesce` row; actual re-scope text is LoadUnit:288/296 + Block:257-258. |
| F3-14 | `dst_initialised` (G-35) specified-but-unwired; VLQ §8 "no open item" vs `[dst-init-edge]` residual | R2 (A-3 BLOCKER), R1 (M-NEW-8 MED), R4 (U3-2 M, U3-4 m), R5 (M-2 MAJOR) | BLOCKER vs MAJOR vs MEDIUM | VALID (severity dispute → Grill G-3) | VLQ:65 "no VLQ port carries it today"; :206 "the port/W-row that carries that set … does not exist yet"; :210 "No open item remains in this file". `dst_initialised` occurs only in VLQ (4 hits), zero readers elsewhere; zero in MergeBuffer. ADR G-35: "the VLQ records whether the destination has been initialised". MB:74 `elem_valid` bitmap is the de-facto detector. |
| F3-15 | ADR g-V6 vs §20 G-49 (no-value-write half struck, g-V6 bullet unmarked) | R1 (M-NEW-1) | MEDIUM | VALID | ADR:190 "g-V6 — a below-`vstart` re-issued uop SKIPS the value write", 0 "G-49" markers; ADR:346 (G-49) "g-V6's no-value-write half is struck"; G-49 Homes omit the ADR g-V6 bullet. |
| F3-16 | G-11 "freed at this very accept" residues | R1 (M-2) | MEDIUM | PARTIAL | Real residues: StoreUnit:16/:54/:261 + Parent W2:55 (no last-sibling qualifier). Overstated sites: Block:621 reads consistently as last-sibling accept; LoadUnit:307 is a tombstone *quoting* the rejected form, not live prose. |
| F3-17 | G-7/G-8 (§20) registration: Homes exist, no owner/batch, no CONTEXT/Block mapping | R1 (M-7) | MEDIUM | VALID | Homes exist (ReadOperand:84/417 §20 G-7; WriteBack:63 §20 G-8); status.md:2683 registers gap, names no owner/batch; CONTEXT.md 0 hits for `§20 G-7`/`§20 G-8`; Block:776–777 rows are §14-family G-7/G-8 (ADR:156), not §20's. |
| F3-18 | `alloc_tlb_txn` routing vs G-19 (no new parent W-row) | R1 (M-NEW-5) | MEDIUM | VALID | Block:289 "Routing: StoreUnit STA **s0** → PSQ on the parent's **W4** family"; G-19 rejects "a new parent W-row"; Parent: 0 `alloc_tlb_txn` hits. R1's downgrade-to-LOW caveat (pattern-only reading) is fair. |
| F3-19 | G-16/G-20 trailing Homes gaps | R1 (L-NEW-7) | LOW | PARTIAL | Real gaps: DTLB §1 = 0 G-16; RAR = 0 G-16/G-20/epoch; RAW §1/§2 = 0 G-16; VSQ §3 = 0 G-16; Parent §1 = 0 G-16. **But two headline claims are false:** Parent has **3** G-16 hits (:127, :143, :265 — substantive §3 text), not "zero G-16 hits in Parent"; and G-20's trailing home is LRQ §1/§2, where Replay:69 carries "ADR §20 G-20" + 16 `epoch` hits (R1 conflates RAR with LRQ). |
| F3-20 | G-43 qualification (LoadUnit re-write "value-identically" unqualified) | R1 (L-NEW-10), R5 (B4-M-3) | LOW / MINOR | VALID substance (R5 quote PARTIAL) | LoadUnit:119 "Re-issued cflows re-write idempotently … re-written value-identically" unqualified; MB:85 "LIVE check is STRUCTURAL only, value-equality is a TEST-layer obligation". R5's quoted phrase "re-written value-identically" at :119 was not found verbatim — :119 is the partial-write paragraph; quote error, gap real. |
| F3-21 | G-33 `LQIdW` absent from MergeBuffer | R1 (L-NEW-11) | LOW | VALID | MB: 0 "LQIdW" hits. |
| F3-22 | M-6 identifier collisions: rule fixed, residue unenforced | R1 (M-6) | PARTIAL | VALID | Rule fixed: ADR:266 "ID NOTE … bare `G-n` ids are double-booked across two families…". Residue (no gate enforces; bare `G-n` in prose) plausible — 171 `G-[0-9]` hits in Block alone. |
| F3-23 | WriteBack §2.15 citation (Block §2 has only §§2.1–2.6) | R1 (L-1) | LOW | VALID | WriteBack:63/:969 "LSQv2 Block §2.15's shared vector-dispatch budget"; `VLoadPorts` at Block §2.3:223. |
| F3-24 | Block §7 `LqIdxW` citations point at wrong lines | R1 (L-4) | LOW | VALID | Block `LqIdxW` at 149/658/754/761 (naming/strike/sweep notes), not 143/593/689/696; RAW:37 is the widths line (that citation verified). |
| F3-25 | MB §3.1 #1 I19 presentation | R1 (L-5) | — | VALID (FIXED) | MB:83: "STRUCK (ADR §20 G-48): both follow-ups are discharged — Block I19 lists `lq_idx` as a lifetime-protected reference". |
| F3-26 | H-A §15 R3 body vs Homes | R1 | — | VALID (FIXED) | ADR:175 "update Block ~~§2.2~~ **[CORRECTED: the update target is §2.3, not §2.2]**". |
| F3-27 | B-2 / B-3 / B-7 / G-12 "confirmed still fixed" (R1, no evidence supplied) | R1 | — | UNVERIFIABLE as stated | No evidence or citations supplied in R1 for these four; not re-verified in this consolidation. (B-2's fix was verified in a prior cycle, 10-10, but that is not evidence in R1.) |
| F3-28 | G-49 residue in TB (`:70` live struck wording vs `:161`/`MB:119`) | R3 (§3.1) | MED | PARTIAL (citation) | TB:70 states LIVE the G-49-struck wording ("writes **no destination value** … distinguished explicitly from the zero-participation vacuous completion"), contradicting TB:161 and MB:119/:121 ("the no-value-write half is STRUCK"). Second cite should be :161, not :166 (:166 is the empty-participation-store test). |

### F4 — R4 C2/C5 half-applied + residual-clarity items (30 issues: 26 VALID, 4 PARTIAL)

All from R4 unless noted. Compact rows; evidence as verified by the R4 worker.

| ID | Issue | Sev | Verdict | Evidence |
|---|---|---|---|---|
| F4-1 | StoreSetCL `ssid` echo survives the `(vsq_id)` shrink (U4-2) | M | VALID | StoreSetCL:45 "the uop's `ssid` field (echoed to StoreUnit for the W4 call)"; :189 "the uop `ssid` echo (W4)". ADR §20 shrinks `mark_store_addr_ready` to `(vsq_id)`. |
| F4-2 | `redirect_clean` two-branch form omits latched-residual third branch (U5-1) | M | VALID | VSQ:47 two branches only; VSQ:151 §3.3 step 3 repeats; PSQ §3.7 carries the third: "PLUS the latched residual `psLsElem_latched[vsq_id] − k`". |
| F4-3 | TB teaches pre-G-30 epoch semantics; G-30 never landed (U6-2) | M | VALID | `G-30` count in TB = 0; TB:18 "the epoch is the DUT's **walk-drain** level, never a `tlbi_inv` bump"; ADR §20 G-30 "the generation tag advances at the TLBI MARK, not at walk-drain". |
| F4-4 | Block `translate_result` fan-out keys on non-unique `tag` (U1-2) | M | VALID | Block:288 "the parent fans it out to LoadUnit / StoreUnit (their `translate_result` inputs, matching their outstanding `translate_req` `tag`)"; ADR G-29/G-11 rule identity keying (`tlb_hint`). |
| F4-5 | StoreUnit:99 cites phantom `PSQ §3.1a` (U7-1) | M | VALID | StoreUnit:99 "…PSQ §2/§3.1/§3.2, §3.1a"; PSQ has no §3.1a heading (§3.x runs §3.0–§3.9); ADR §20 M1 declared the former cite phantom. |
| F4-6 | Block cites `set_store_delivery_done` it never declares (U1-1) | M | VALID | Block:41 cites it (§3.6); count in Block = 1 (the citation itself); declared nowhere in Block §3.6. |
| F4-7 | VectorLSQ §0 lacks §15 R4 scalar-store `nsLsElem = 2` home (U6-6) | m | VALID | `nsLsElem = 2` count in VectorLSQ = 0; §0:16 covers vector-store reservation only; :18 I15 states `nsLsElem = flowNum(...)` (vector static function). |
| F4-8 | Parent lacks g-7 boundary assertion in §6 (U6-1) | m | VALID | Parent §6:265 `test_status_aggregation.py` row lacks it; `publish == 0` / boundary assertion absent; `refuses` only at :278 (§8 g-7 row). |
| F4-9 | Block §3.6 lacks `stale_count`/`has_stale` exports; `vsq_ids` absent (U1-4) | m | VALID | Block:308–309 Status-reads row lists only `free_lq_entries` / `free_sq_entries` / `has_stores_to_wb` / `update_next_cycle`; `vsq_ids` count in Block = 0. |
| F4-10 | Block §8 missing six §11/§18/§19/§20 delta rows (U1-5) | m | VALID | §8 lacks §11-TLBI register row; §18 rows; §19 g-7/g-10 rows; §20 LRQ `scheduled` row; §20 G-6 C-10 addendum row; §20 G-7/G-8 producer-citation rows. (§8's §14 G-7/G-8 rows are §14's, not §20's.) |
| F4-11 | Six stale/mis-located Block §2/§3 homes (U1-6) | m | VALID | (a) §3.1 `dcache_store_pa_req` row :300 states E5 beat text only, nothing about PSQ-resident-only issue; (b) NSQ HEAD PRIORITY lives at §0 I1:64 and §6.4a:557, not in §3; (c) Block `write_data` hits descriptive only, no `(tid, entry_id, byte_lanes, data)` signature row; (d) §3.1 RAR hits only `snoop_inv`/E1 routing, no G-4 RAR-lifetime statement; (e) Block §7 grep `G-8\|promoted` empty; (f) `has_mask` only at :56 (deletion note) and :407, no losing-slot re-arbitration rule. |
| F4-12 | Seven mis-located ADR homes in VSQ/PSQ (U5-5) | m | PARTIAL | (a),(b),(d),(e),(f),(g) VALID as stated. (c) OVERSTATED: R4 claims "PSQ全文无 `free_store`/`8b`出现" — false: PSQ:246 (§3.7) does mention "`free_store(tid, vsq_id)` row, W-8b". What holds: g-P7's named homes PSQ §1.1/§2/§3.5 lack `free_store`, and PSQ §7's no-site row does not list g-P7. |
| F4-13 | LRQ:152 still says "MergeBuffer byte-fill" post-G-35 (U2b-4) | m | VALID | LRQ:152 "complete (→ **MergeBuffer byte-fill** or scalar writeback…)"; G-35 superseded byte-fill with direct partial write. |
| F4-14 | StoreUnit:137 cites `write_data` discipline for the RAW fire instead of F1-B form (U4-5) | m | VALID | StoreUnit:137 "the **once-per-cflow** discipline (§3.5 #3) is what keeps the split safe" — cites `write_data` delivery discipline; F1-B's once-per-(cflow, epoch) form is not at the ruled home (§3.2 #1b). |
| F4-15 | G-28's "VectorLSQ §1" home is empty (U6-5) | m | VALID (pointer drift) | VectorLSQ §1 (:30–:65) grep `admission\|avail` returns only :46 `accept_vec_uop` row; §0:16 carries the conjunction in `avail` form; §3.1 #2:100 carries a live restatement (both struck `credits` form and live `avail` form). |
| F4-16 | VectorLSQ §7 says `ls_insts[]` depth "left open by the ADR" — §8 #3 says it is NOT open (U6-3) | m | VALID | :206 "The new bound is the in-flight vector-**instruction** count — stated, with the exact value **left open by the ADR** (§8 #3)"; §8 #3:245 "The `ls_insts[]` depth is **NOT open any more**: Block §2's `LsInstEntries` row defaults it to `ceil((VectorLsIqSize + NSQSize) / 2)`." Direct contradiction. |
| F4-17 | VectorLSQ "LAST" rule vs record-read statements (U6-4) | m | PARTIAL | Confirmed: :109 (§3.2 #4) and :115 (§3.3 #3) "**'LAST' is the declared test `uop_idx == uopNum − 1`**". But the alleged internal contradiction does not hold: :101 (latch edge) vs :146 (free edge) are different edges; no "never read for participation" statement exists. Residue is only labeling ("RULED, not a flag" without deriving it from per-instruction sharing). |
| F4-18 | Which STA-stage `write_addr` edge fires the single per-uop `mark_store_addr_ready` is never pinned (U4-4) | m | VALID | StoreUnit:140 #1c "StoreSet `mark_store_addr_ready(vsq_id)`… — **per-uop** + the addr-ready event" never pins which stage's edge fires it; :70 "per-uop, never per-cflow… STA s1" likewise unpinned; StoreSetCL §6 asserts one call per uop. |
| F4-19 | LoadUnit §3.7 "per-cflow, not per-uop-destination" vs §3.8 per-uop (U2b-3) | m | VALID | LoadUnit:190 "the per-request `fu_early_complete` / `fu_nack` pair of §3.8 (which are per-cflow, not per-uop-destination)"; §3.8 heading :192 "scalar per-entry, VECTOR per-uop — ADR §20 G-45" with per-uop vector form at :194–:197. |
| F4-20 | `LoadToDCacheReq.data` has no request-side semantics (U2b-2) | m | VALID | LoadUnit:72 "`data` is the **`VLENB`-wide cflow beat**" — no statement of who populates it on the read-request path (reserved / unused unstated). |
| F4-21 | `lrq_reissue` payload omits stored VA (U2b-5) | m | VALID | LoadUnit:60 `lrq_reissue` "incl. its stored resolved address — line + bank map" (no VA); LRQ:30 "stored resolved address (**VA + line PA + bank_map** — the VA is stored because the re-translate needs it, M3)". |
| F4-22 | Ordering marks dual carrier — payload + pending table (U2a-4 / U2b-6, merged) | m | VALID | LoadUnit:58 payload lists `aq_class` etc. AND "carried to this execute call by the **dispatch-latched pending table**"; :140 "reach this pass on the **parent's Q-5′-class dispatch-latched pending table**". |
| F4-23 | RAW §6 negative control vs §8 tombstone (U2a-5) | m | PARTIAL | Substance confirmed: RAW:154 enumerates four `reader_guard` sites; a fifth mention exists at :229 tombstone (`[g-PE]`). But the verbatim "every occurrence… none is a carrier" census sentence could not be located, and :229 is a closed-record tombstone, so the "falsification" is weak. |
| F4-24 | Bare `§3.2a` / `§3.1a` cites resolve nowhere in-file (U7-3) | m | VALID | VSQ:171 "(§3.2a)"; VSQ §§3.x are 3.1, 3.2, 3.3, 3.3b, 3.3a, 3.4, 3.5, 3.6 — no §3.2a. VectorLSQ:237 "(§3.1a"; §§3.x are 3.1–3.6 — no §3.1a. |
| F4-25 | `tlb_hint` wire vs `tlb_hint_id` latched — name drift (U7-5) | m | VALID | LoadUnit:101 latch carries "`tlb_hint_id`"; LRQ:95 "`entries[i].tlb_hint_id`"; the wire spelling is `tlb_hint` (Block:288 / Parent §1.3). |
| F4-26 | MB §5:140 "`sext` arrives on the VecLSQUop" — stale carrier (U3-3) | m | PARTIAL | Sentence confirmed. But attribution is at most ambiguous, not stale: MB's actual input is `alloc_slot` (:46 payload carries `sext`; :67 "`alloc_slot` (only)"), and `VecLSQUop` is the upstream shape carrier. Defect is ambiguous attribution, not a wrong carrier. |
| F4-27 | StoreSetCL §2:68 cites parent `state_storeset[tid]` — grep 0 in parent (U4-3) | m | VALID | StoreSetCL:68 cites it; `state_storeset` count in Parent = 0. |
| F4-28 | StoreUnit §2:101 `sc_rec` "armed" vs G-23 clear (U4-6) | m | VALID | StoreUnit:101 "`sc_eval` arms; resolution clears; **cleared when the record is (re)armed at the admission edge (ADR §20 G-23…)**" — conflates arming with the admission-edge clear; §1.2 says "`sc_rec` armed at STA s1 (is_sc)". |
| F4-29 | Block authority order stated 3× with different strength; §3 omits ADR 0043 from ordered list (U1-7) | m | VALID | Block:17 "Where a bullet below conflicts with ADR 0043…, the ADR wins"; :268 "Authority order: plan-set R9 > spec-set S3 > this §2/§3/§5 > sub-block specs; **ADR 0043 supersedes the plan-set's vector sections**"; :426 "Authority: plan-set R9 > spec-set S3 > this block spec > sub-block specs" — ADR never appears in the ordered list itself. |
| F4-30 | Amendment narrative in operative cells; stale `§2:134` cite (U1-8) | m | VALID | Block:49 (6,348 chars) carries amendment narrative inside a rule cell; :773 §8 G-3 row records amendment history; :657 cites "(§2:134, `IdxW(N) := ceil(log2(N))`)" while the formula sits at :141. |

### F5 — R5 Master MINOR/NIT items not covered elsewhere (31 issues: 28 VALID, 2 PARTIAL, 1 INVALID)

All from R5 (Master) unless noted. Compact rows.

| ID | Issue | Sev | Verdict | Evidence |
|---|---|---|---|---|
| F5-1 | §15 R4 has no home in VectorLSQ (B1-F-1) | MINOR | VALID | `grep -c "R4\|UnalignQueue\|cross-line"` on VectorLSQ = 0. |
| F5-2 | VectorLSQ carries bank-conflict split but not `banks=VLENB` geometry (B1-F-2) | MINOR | VALID | VectorLSQ:114 states split only; `bankaddr` count = 0 in VectorLSQ; geometry lives at Block:33. |
| F5-3 | Old per-flow allocation model survives UNSTRUCK at Block:19 (B1-F-3) | MINOR | VALID | Block:19 "One LSQ entry per flow; `numLsElem = flowNum`…" — UNSTRUCK, only trailing `[SUPERSEDED by ADR 0043 §2/§6a…]` marker. |
| F5-4 | LQSupport capacity formula is an orphaned invariant (B2-F-3) | MINOR | VALID | LQSupport:43 asserts "capacity bound"; :153 re-assigns it to "PSQ §6/§7 and Block §7 R2"; :168 records it as RECORDED GAP. `grep "credits ≤"` finds no live normative statement of the bound in PSQ/Block. |
| F5-5 | NSQ stall-negation third disjunct operand spelling drift (B2-F-4) | MINOR | PARTIAL | Substance confirmed: Block:52 stall ⇔ "… ∨ (`credits < nsLsElem` ∧ NSQ-full)" (raw counter) vs Parent §3.1 #2 (:112) evaluated against running `avail` (G-27). But R5's exact claim that Parent §3.6 rule 3 spells "`(avail < nsLsElem ∧ NSQ-full)`" is not verbatim at Parent:200 (rule 3 defers to §3.1 #2's conjunction). Operand drift real; Parent citation imprecise. |
| F5-6 | LRQ never states masked-off flows allocate nothing (B2-F-5) | MINOR | VALID | `masked-off` count in LRQ = 0; only `free_mask`/`pending-free mask` hits. Rule exists at LoadUnit §3.1a #1 / VectorLSQ:102. |
| F5-7 | VLQ squash port spells `include` vs `include_inst` elsewhere (B3-G-38) | MINOR | VALID | VLQ:36 "`cancel_after`… `(tid, boundary_rob_idx, boundary_pos, include)`". RAR/RAW/LRQ/MB use `include_inst`. |
| F5-8 | Parent W3 names only RAW query P1 site; no nine-site guard (B3-I16) | MINOR | VALID | Parent:57 "the intra-uop guard's site is the RAW query P1 only…". No nine-site enumeration at that row. |
| F5-9 | MergeBuffer `must` home has zero `LQIdW` tokens (B3-G-33) | MINOR | VALID | `LQIdW` count in MergeBuffer = 0; MB:67 compares `entry_id` by equality. |
| F5-10 | MergeBuffer states no head-authorization / NC-at-ROB-head rule (B3-G-44) | MINOR | VALID | `head-authorization` count in MergeBuffer = 0 (whole file). |
| F5-11 | VSQ never states STD-before-STA / ORB-park lifecycle (B4-M-4) | MINOR | VALID | `STD-before-STA` / `data-only ORB` count in VSQ = 0; only `set_store_delivery_done` refs (:40, :309). |
| F5-12 | vstart tri-state not propagated to three `should:` homes (B4-M-5) | MINOR | VALID | Tri-state tokens = 0 in LoadUnit, StoreUnit, VLQ; present at Block:60, VectorLSQ:134. |
| F5-13 | Parent never declares D-1=B one-ROB-entry rule (B4-M-6) | MINOR | VALID | "one ROB entry per vector" count in Parent = 0; Parent:55 states only the `uop_idx` consequence. |
| F5-14 | seqnum "authoritative key" wording equivocation (B5-M-2) | MINOR | VALID (as MINOR) | VSQ:37 "the authoritative key is `youngest_seqnum` ≡ youngest `rob_idx`"; Parent:155 same; Block:313 same phrase. Functional walk is rob-keyed (VSQ:123 "rob-keyed, per `youngest_seqnum`") and next Block bullet bans seqnum as functional key. Wording defect, not functional defect. R5 sub-report A8 had rated this BLOCKER — overstated; the downgrade to MINOR is defensible, but R5 never acknowledges the downgrade or mentions Block:313. |
| F5-15 | `lqRecoverStall` unpinned while VSQ recover-stall pinned at 4 (B6-B6-1) | MINOR | INVALID | Premise false: VSQ:154 shows the ≤4-cycle `sqRecoverStall` bound **STRUCK/RETIRED** ("the multi-step ≤4-cycle squash sequence… are RETIRED (G-42(i))"); VLQ:112 likewise strikes the ≤3-cycle `lqRecoverStall` equivalent; Parent:232 describes XS ≈3/≈4-cycle staggering as struck context. No live "pinned at 4" vs unpinned asymmetry exists — both retired by G-42(i). |
| F5-16 | ORBSize clause readability — two tiers in one sentence (B6-B6-2) | MINOR | VALID | PSQ:27 packs "16 parity (`PSQSize/4`) / 8 at `MinimalLsqV2Config` (`PSQSize/2`)" into one clause. Readability judgment; factually accurate. |
| F5-17 | PAR-23 naming seam `squashed_num` vs `squashed_sq_idx` (C1-C1-1) | MINOR | VALID (caveat) | Block:292/569 `ic_squash(squashed_num, …)` vs StoreSetCL:49 `squash (squashed_sq_idx, tid)`. Caveat: Block's form is the frozen v1 IEW-facing port (Block:292: "the port is UNCHANGED"), so the seam may be intentional — still a real two-spelling seam. Distinct from the refuted R2/R3 claim (F6-7) that Parent vs StoreSetCL use two names — both use `squashed_sq_idx`. |
| F5-18 | LQSupport:128 restates a RAR/RAW row — second source (C2-C2-2) | MINOR | VALID | LQSupport:128 FL-2 row duplicates RAR:129/RAW:129 ("the edge after **its own** drain step (FL-2, **per drained slot**…)"). |
| F5-19 | Block/sub-block interface overlap uncontrolled by tooling (C2-C2-3) | MINOR | VALID | Block:418 ↔ Parent:64 overlap confirmed (violation class-pending bits restated near-verbatim). "No tooling" is a process claim accepted as stated (C1 itself did not run `wrow_census`). |
| F5-20 | G-13 StoreUnit text in §3.1a, not catalog's §3.2 (B1-F-4) | NIT | VALID | StoreUnit:123 carries the participation formula in §3.1a (content correct, section differs from catalog). |
| F5-21 | StoreSetCL carries only §15 R4 credit consequence, not cflow form (B1-F-5) | NIT | VALID | StoreSetCL:169 "The scalar store's static credit count is **2** (ADR §15 R4…)" — no two-cflows/UQ-deleted sentence. |
| F5-22 | VSQ:30 local `VsIdxW` width definition vs Block §2 single width home (B2-N-1) | NIT | VALID | VSQ:30 "`VsIdxW = ceil(log2(VSQSize))` — the **entry-id** half…". Local definition confirmed. |
| F5-23 | TB:115 misattributes four mutators to M2 (actually §12 R2) (B2-N-2) | NIT | VALID | TB:115 tail: "…M2's four) remain the only credit arithmetic…". Attribution confirmed. |
| F5-24 | StoreUnit has 0 `psLsElem_latched` — PSQ-internal, no mechanism missing (B2-N-3) | NIT | VALID | Count = 0 in StoreUnit. |
| F5-25 | Block:649 G-4 carve-out points to LRQ §3.5, but LRQ is uop-granular (B3-N-1) | NIT | VALID | Block:649 "…per-cflow identity — … asserted on its own (LRQ §3.5)"; LRQ:156 kill filter keys on `uop.lq_idx` range (G-38 form). |
| F5-26 | FL-2 drain row triplicated (LQSupport:128 / RAR:129 / RAW:129) (B3-N-2) | NIT | VALID | All three rows verified identical in substance (RAR:129 = RAW:129 verbatim). |
| F5-27 | RAR/RAW copied rows differ only in internal pointer — merge would mis-point (B3-N-3) | NIT | VALID | `diff` RAR:29 vs RAW:31 and RAR:44 vs RAW:46: near-identical, differing later in line (incl. §3.3 vs §3.2 pointers). |
| F5-28 | Partial-drain rejection itself unrecorded (B4-N-7) | NIT | VALID | `grep "unsound\|REJECTED"` in Block: 5 hits, none a rejection record for the partial-drain claim near §3.5/§6.4a. |
| F5-29 | `seqnum` survives in frozen `commit_loads`/`commit_stores` signatures — diagnostic (B5-N-3) | NIT | VALID | Block:290 "`commit_loads` / `commit_stores` … `(tid, youngest_seqnum, retire_pos)`". |
| F5-30 | ADR-left-open widths parameterized without named defaults (B6-B6-3) | NIT | VALID (weak) | E.g. `RollbackGroupSize` has no literal in Block §2; `NsLsElemW` is derived (Block:161). Process/readability NIT as stated. |
| F5-31 | Full W-row payload diff not exhaustively re-run — sample only (C1-C1-2) | NIT | VALID | Self-evident from C1 text (sampled 14 rows, all AGREE; no full census run). |
| F5-32 | StoreSetCL intra-file 1.000 pair (:203↔:226) should be single-sourced (C2-C2-4) | NIT | VALID | StoreSetCL:203 and :226 open with the identical "[g-*] grill… carried five [g-*] flags…" sentence. |
| F5-33 | **DROPPED by R5 Master — A4 WARN-2:** `VectorLSQ:102` carries an **unstruck** `vec_inactive` token | NIT | VALID (recovered) | VectorLSQ:102 "**Masked-off/skipped flows allocate nothing** (supersedes the prior born-`vec_inactive` rule)" — unstruck token. Same strike-sweep-miss class as carried F5-3 (Block:19). R5's Master dropped it; it belongs in the consolidated list. |
| F5-34 | **DROPPED by R5 Master — A4 ADR-GAP register (10 items):** gaps in the ADR's `Homes:` clauses | — | VALID (catalog-level) | E.g. G-49 "faulting instruction's destination commits at trap entry" has **no LSQv2 home**; G-38 ROB/Commit homes outside the set; G-47 homes are tooling-only. These are gaps *in the ADR's Homes clauses*, not spec defects — arguably out of R5's spec scope — but R5 never mentions them, so a consolidation reader loses them. |

### F6 — R4 C1 cross-ruling interaction gaps (7 issues: 7 VALID)

| ID | Issue | Sev | Verdict | Evidence |
|---|---|---|---|---|
| F6-1 | **U3-1 (BLOCKER):** VLQ §3.5 hard raise fires on legal fault-completion path (G-48 hold vs dequeue assert) | B | VALID | VLQ §3.5 "every position in `(old watermark, retire_pos]` must be dequeued by the end of this cycle"; Q1 "A faulting uop is not this case: it completes and marks, so it is dequeued on the ordinary path" vs VLQ §4.1 step 2 "a FAULT-completed entry's dequeue advance waits that same hold" and §4.2 "the hold BINDS there". ADR §20 G-48: "the VLQ entry… is not freed… until every D-Cache response… has landed… it binds only the kill/fault/discard paths". A fault-completed uop can mark, retire (trap at head) while the hold pins `deq_ptr` — the assert fires on a legal path. Spec self-contradiction. → Grill G-4. |
| F6-2 | U5-2: Cancel return has no PSQ-observable paying event for pre-STA zero-entry uop | M | VALID (precision note) | PSQ §3.7 "FIRES at the entry's asynchronous physical free… NEVER at the mark"; §3.7 names "this arm PAYS on the VSQ's FREE/DEALLOC edge (the existing `free_store(tid, vsq_id)` row, W-8b)" — but Parent:149 scopes 8b to the R4 drain-based free, its consumer is StoreSetCL, and PSQ declares no `free_store` listener. Phrase as "no PSQ-observable paying event". |
| F6-3 | U2a-2: Deferred RAR response carrying `violation` can be silently dropped (LoadUnit has no hold row) | M | VALID | RAR:48 "answers the cycle after its own scan… the LoadUnit parks at s3 until its slot is valid — LoadUnit §3.5"; LoadUnit §3.5:173 "this park is the D-Cache wait ONLY"; LoadUnit §3.4 rows 1–6 contain no hold row for a pending staged RAR response. |
| F6-4 | U1-3: Block rules multi-call shapes with no I5 carve-out | M | VALID | Block:68 I5 "one call per interface per cycle — multi-entry payloads, never repeated calls"; :790 M6 "`write_addr` delivers ONE cflow per call… `≤ storeAddrPorts + VStoreAddrPorts` calls/cycle"; :289 `alloc_tlb_txn` "≤ the store side's `translate_req` issues/cycle (≤ `DTLBPorts`/cycle)"; :302 `fu_real_complete` "at the IQ completion-port width per cycle; the remainder is QUEUED". |
| F6-5 | U5-3: `set_can_wb` ≤1/cycle vs per-retired-uop VSQ retire walk | m | VALID | PSQ:44 `set_can_wb` bound "≤ 1/cycle"; VSQ:46 `set_can_wb` "≤ 1/cycle", "Fired per retired uop"; VSQ §3.2 #1b retire walk bounded "≤ `uopNum_max` entries per call" — an 8-uop head store yields up to 8 fires in one pass. |
| F6-6 | U5-4: `uop_drained` ≤1/cycle vs two PSQ pops in one cycle | m | VALID | VSQ:48 `uop_drained` "≤ 1/cycle"; VSQ §3.2 #1a derives "≤ 1 entry/cycle"; PSQ §3.5 allows both resp-driven pop and immediate no-op pop, with multiple beats in flight (≤ `DcacheWritePorts`) and no per-cycle bound stated. |
| F6-7 | U5-6: `reserve_credits` "1 call" bound vs two-call decrement | m | VALID | PSQ:39 `reserve_credits` bound "1 call" alongside "**Two-call** credit decrement: the dispatch admission edge and the NSQ promotion edge"; ADR §20 G-27 "the two edges draw from that **one** balance" — both-edge same-cycle draws are legal, conflicting with "1 call". |

### F7 — R4 C4 template/structure conformance (8 issues: 8 VALID)

| ID | Issue | Sev | Verdict | Evidence |
|---|---|---|---|---|
| F7-1 | U9-1: "Assumed decisions" section absent from all 15 files | M | VALID | `assumed decisions` count = 0 in all 15 spec files. |
| F7-2 | U9-2: 14 sub-blocks use "Inherited Frozen Decisions" §0 instead of template concept table + observable I-invariants | M | VALID | 14 sub-blocks carry "## 0. Inherited Frozen Decisions (no re-litigation)"; Block alone carries "## 0. Concepts and Invariants (normative)"; no concept table / observable I-invariants in sub-block §0s; variant undeclared. |
| F7-3 | U9-3: Block section set diverges from template §0–§9 without in-file variant statement | M | VALID | Block §§: 1 Scope and Role, 2 Parameters and Configuration, 3 External Interface Contract, 4 Sub-block Map, 5 memoryType, 6 End-to-end Flows, 7 Validation and Cutover Gate, 8 v1 Delta and Retirement, 9 CL Modeling Conventions — diverges from template without in-file variant statement. |
| F7-4 | U9-4: §6-Test / §8-Open-Items pair in all sub-blocks not defined in template Variant-B appendix | m | VALID | PSQ (and all sub-blocks) carry §6 Test Obligations + §8 Open Items; template `_TEMPLATE_CL_Block_Spec.md` Appendix A (:324) defines neither. |
| F7-5 | U9-5: Supersession notes as 1,000–2,000+ char single rows | m | VALID | Mega-rows exist — Block:49 = 6,348 chars, :58 = 5,190 chars; Parent:78 (W20 row) = 1,895 chars. |
| F7-6 | U9-6: CONTEXT.md:760 still defines `VecUopEntries` unstruck | m | VALID | CONTEXT.md:760 "**VecUopEntries**: named Block §2 bound on the VectorLSQ `uops[]` record table (B-10); admission folded into the W1 reservation echo." — unstruck, while VectorLSQ uses `ls_insts[]` and `VecUopEntries` is DELETED per ADR §20. |
| F7-7 | U9-7: TB breaks template naming variants | m | VALID | TB H1 "# LSQv2_TestbenchInjection — what the harness must provide before behaviour is testable — Injection_Spec" — breaks template naming variants. |
| F7-8 | U9-8: Verified pass — one §0 per file, no changelogs/TODO/boilerplate, no broken tables | m | VALID (pass) | One `## 0.` per file across all 15 files; TODO/FIXME/XXX grep empty. |

### F8 — R4 C3 restatement drift / duplication volume (14 issues: 12 VALID, 2 PARTIAL)

| ID | Issue | Sev | Verdict | Evidence |
|---|---|---|---|---|
| F8-1 | U8-01: Admission conjunction's third term drifted to `credits ≥ nsLsElem` in live copies — re-opens G-27 overdraft | M | VALID | Drifted third conjunct `credits ≥ nsLsElem ∨ NSQ-slot-free` live (unstruck) at PSQ:16, :39, :98, :140 and VSQ:18, :97; Block:52 carries it in stall⇔negation form. Ruled `avail ≥ nsLsElem` copies at Block:64, :557; Parent:45, :112; VectorLSQ:16, :100. G-27: bundle `{16, 2, 2, 2}` = **22** against pool **20** drove `free_credits` to **−2**, tripping PSQ §3.7's `free_credits ≥ 0` assert. When NSQ is empty the middle conjunct is vacuous, so the drifted third conjunct is the sole gate — read literally against the pre-bundle `free_credits` counter, a bundle's requests each pass and drive `free_credits` negative. Owning evaluator (Parent §3.1 #2) is correct, so no live overdraft — an implementer working from PSQ/VSQ copies alone would reproduce it. PSQ:39 additionally drops the head-priority middle conjunct without the scalar-store qualifier. (R5's count "7 sites incl. Block:52" is wrong on Block:52 — Block:52 carries the *middle* conjunct in ruled form, not a copy of the third; 6 drifted copies.) |
| F8-2 | U8-02: G-13 uop-range formula restated ~35× / 12 files | M | VALID (count-method note) | Grep for G-13 term `uop_idx·(VLEN/EEW)` returns **43 matching lines** in 9 files (Block 10, Parent 1, LoadUnit 2, MergeBuffer 12, StoreUnit 1, TB 2, VectorLSQ 5, VLQ 2, VSQ 8); all carry the G-13 third term; currently identical everywhere. Discrepancy is counting method (lines vs copies), not substance. |
| F8-3 | U8-03: Five VSQ-id frontier definitions restated ~25× / 6 files | M | VALID | Definition sites exist as cited (Block §0:49–52 + §3.6; Parent §3.4:167–179; PSQ §3.8:250–254; LRQ §1.2:52–60 + §3.2:133–140; VSQ §0 I17:19); substantively identical. |
| F8-4 | U8-04: `sta_done` lifecycle restated ~104× / 8 files | m | PARTIAL | Count not reproduced: `sta_done` = **210 occurrences / 83 lines** (Block 82, PSQ 82, Parent 24, VSQ 10, StoreUnit 7, TB 3, LRQ 1, LoadUnit 1) vs "~104× / 8 files (PSQ owner 36)". Neither lines (83) nor occurrences (210) reproduces ~104 (the figure traces to ADR §20 G-3's own count). Substance — heavy restatement, identical today — VALID. |
| F8-5 | U8-05: Site-6 `block_ref` swap-invariance sentence missing from PSQ nine-site list | m | VALID | PSQ:242 nine-site list contains no site-6 swap-invariance sentence; its lead ("a swap stalls while any reader is mid-flight on the target entry") reads as guarding all nine; Parent:37 likewise lacks it. |
| F8-6 | U8-06: Four-mutator sentence restated ~8× / 5 files | m | PARTIAL | Verbatim "four mutators"/"exhaustive at four" = **6 hits, all in PSQ** (not ~8×/5 files). The enumeration also appears in other words at Block:254 and TB:115/:132. StoreUnit:107 is **not** a copy — it is `rsv`'s three mutators. Substance (identical list, single-source PSQ §3.0) holds for the actual copies. See also F10-2. |
| F8-7 | U8-07: `C_MA` `mdp_wakeup` fast path vs `st_addr_ready` poll — keep both | m | VALID (keep both) | Ruled deliberate dual mechanism: `mdp_wakeup` at Parent:69 (W14) and LRQ:46 (callee port); recorded as deliberate dual, not a merge candidate. |
| F8-8 | U8-08: RAR/RAW staging-array sizing rows missing from Block §2 — keep as ruled dual mechanisms | m | VALID | Block §2 grep `RarP0Slots\|P0Slots\|nuke_pipe` empty; RAR:79 "`RarP0Slots ≥ LoadPorts`"; RAW `nuke_pipe.p0[]` with `P0Slots = MaxFlowNum + storeAddrPorts`. |
| F8-9 | U8-09: Within-file §0 vs §2/§3 restatements (VectorLSQ:16 vs :100) | m | VALID | Both :16 and :100 carry live "`avail ≥ nsLsElem`" (§0 summary + §3.1 #2 body restatement, identical). |
| F8-10 | U8-10: Test-obligation text rewritten at §6 vs Block §7 vs TB §4 | m | VALID | Test-obligation text exists at all three levels (`test_` lines: PSQ 33, Block 40, TB 34); duplication structure confirmed; "no missing/contradicting" negative is U8's sweep result, accepted with spot-check. |
| F8-11 | U8-11: Superseded-model sweep clean | m | VALID (recorded sweep) | `SUPERSEDED` markers present and marked in 12 files; no superseded-model leftover found by U8's sweep. |
| F8-12 | U8-12: No orphans / no dangling consumers | m | VALID (recorded sweep; spot-checked) | Spot-check `has_stale` appears in 6 files with producer + consumers; no orphans found by U8's sweep. |
| F8-13 | U3-5: VLQ §15 R2 and G-38 mechanisms restated 4–5× within one file | m | VALID | R2 restatements at §1.1, §3.2 #2, §3.5, §7; G-38 at §0, §1.1, §3.4, §7. Duplication within one file, identical. |
| F8-14 | U2b-7: "Nuke = squash + refetch" restated ≥15 sites across four load files | m | VALID | "nuke is squash / squash + refetch" family = 17 matching lines (LoadUnit 5, RAW 6, LRQ 6; RAR 0 for these patterns — restates the mechanism in other words). |

### F9 — Numeric / formula (13 issues: 9 VALID, 4 PARTIAL)

| ID | Issue | Found by | Severity | Verdict | Evidence |
|---|---|---|---|---|---|
| F9-1 | Load-side safe distance `2·VLQSize` arithmetically false | R2 (A-2 BLOCKER) | BLOCKER | VALID | Block §2 `LQIdW` row :123: "Safe distance `2^(m−1)` = `2·VLQSize`"; same strict identity at VLQ:27, :198. Arithmetic: `VLQSize = 120` (Block §2.2:172 / tier table :200); `IdxW(120) = 7`; `m = 9`; `2^8 = 256` **≠** `2·120 = 240`. False because 120 is not a power of two. Store side holds only because `VSQSize = 128`. Using 240 as the bound would be *conservative* (more restrictive than 256) — a false identity, not an unsound bound. Minor cite error: R2's "Block :172, V13" for `VLQSize=120` is wrong (120 is at Block :200/:602); Block :58 is the *store*-side identity (correct), not a load-side site. |
| F9-2 | `uopNum` formula clamps while prose forbids clamping | R2 (B-2 MAJOR) | MAJOR | VALID | Block §2.1:159: formula "`min(max(1, LMUL×EEW/SEW, LMUL) × (nf+1), 8)`" in the same cell as "judged an **ILLEGAL INSTRUCTION at decode**, i.e. a **reject, not a clamp**" and "the field clamps derivation is **withdrawn**". The trailing `, 8)` *is* a clamp. Nuance: the decoder contract in the same cell (`LMUL×(nf+1) ≤ 8`) makes `min()` a no-op for legal instructions — formal contradiction, behaviorally vacuous on legal inputs. |
| F9-3 | ORBSize tiers: PSQ:99 "4 scaled" stale literal + ADR stale 4/20 | R1 (M-NEW-4), R2 (B-7), R5 (withdrawal) | MEDIUM / MAJOR | VALID | PSQ:99 states both tiers ("`ORBSize = PSQSize/4` … 16 parity / 4 scaled … minimal-tier override `ORBSize = PSQSize/2` = 8 (G-46)") — so the original B2-F1 "contradiction" framing was overclaimed and withdrawal was justified. But the row retains a stale literal: **"4 scaled"**. G-46's Homes say "Block §2.4 (the scaled config's `ORBSize=4` → `8`)"; Block §2.4 now reads `ORBSize=8`; Block §2.2's scaled-down column reads 8; PSQ §0:27 and §8:381 both read "16 parity / 8 minimal". Fix: "16 parity / 4 scaled" → "16 parity / 8 minimal (§2.4)". Separately, the ADR itself still carries pre-G-46 numbers (§17 sizing, §20 ORBSize bullet "minimal: 20 ≥ 16") with no G-46 tombstone — specs correct, ADR stale. |
| F9-4 | Frontier count: PSQ §3.8 "four" vs set-wide five | R3, R2 (B-6) | LOW–MED / MINOR | VALID (stale label) | PSQ §3.8:250: "The **four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready`" (with a parenthetical noting "a fifth sibling, `data_ready`"). Same section's walk (:252) says "the **five** pointers" — §3.8 contradicts itself. Parent §3.4:161: "The frontier count is **FIVE** … a reader who finds 'four' anywhere in the set has a stale copy." Count verified: five. |
| F9-5 | `lq_snap` normative in 4 files but "defined nowhere" | R2 (B-3 MAJOR) | MAJOR | PARTIAL | Headline "defined nowhere" is **refuted**: Block §6.6:569 — "The ROB entry stores the dispatch-time frontiers `vsq_snap` … and `lq_snap` (the LQ allocation frontier)"; Commit §2/§3 record the fields. Residues that stand: (i) Block §0 has a `sq_snap` row (:48) but no `lq_snap` row; (ii) VLQ:110 and LRQ:43 cite "Block §2", where no `vsq_snap`/`lq_snap` row exists. Fix = re-point those two citations to Block §6.6 / Commit §2. |
| F9-6 | `vsq_snap` and `sq_snap`: same frontier, two unreconciled names | R2 (B-4 MAJOR) | MAJOR | VALID | Block:48 `sq_snap`: "the VSQ allocation frontier at the instruction's dispatch position, taken BEFORE the instruction's own SQ/LQ halves reserve". Squash path uses `vsq_snap` exclusively (Parent §3.2 orders 2/3/7b/8; VSQ:38/:47; PSQ:45/:246). No file states the two are identical (parallel definitions, no alias sentence). |
| F9-7 | `cflow_hint` and `tlb_hint` carry same `lrq_idx`, no alias statement | R2 (B-5 MAJOR) | MAJOR | VALID (load-side) | Block §3.1:299: "`cflow_hint := lrq_idx`"; :295: `LoadDCacheResp` "`cflow_hint := lrq_idx`"; :137: "Load side: the hint *is* `lrq_idx`" (`tlb_hint`). No alias/reconciliation sentence anywhere. Nuance: distinct interfaces/consumers, and store-side `tlb_hint` is a `tlb_txn` slot id, *not* `lrq_idx` — so "same value" holds load-side only, which partly justifies distinct names. |
| F9-8 | Phantom `ADR §2.3` cited as authority | R2 (B-1 MAJOR) | MAJOR | PARTIAL | Core claim VALID: ADR has sections `### 2.` then `### 2a.` — no §2.3; ADR:233 itself concedes "the ADR has **no** §2.3, so the former 'this section' pointer was phantom". Enumeration wrong: literal "ADR §2.3" hits total **8** (Block :178, :198, :207, :242, :248, :710; PSQ :99, :381); R2 claims "8 hits" but lists :240 (not a hit) while missing :207. Plus **1** substantive "§2.3" reference without the "ADR" prefix at Block:788 ("§2.3's 'independent of `PSQSize`'"), for **9** sites citing the phantom section. All 8–9 are *corrective* mentions, not live authority citations — R2's "cited as authority" framing overstates. |
| F9-9 | R2 A-5 "all 16 id-less §20 bullets" | R2 | — | PARTIAL (count) | It is **18** id-less, not 16 — the ADR's own header says "M1–M6 + 18 id-less". Substance holds (0/6 M and 0/18 id-less carry `asserts:`). |
| F9-10 | §20 header "63 bullets" vs 72; ADR Status line omits G-41..G-49 | R1 (L-6/L-7), R2 (B-8) | LOW / MAJOR | VALID | ADR:222 header still reads "— **63 bullets**" (written when §20 ended at G-40); G-41..G-49 added 9 bullets without updating the header; direct count = 72 (6 M + 18 id-less + 48 G-bullets; G-7/G-8 share one bullet). ADR:3 Status line enumerates §20 only through "G-23…G-40". |
| F9-11 | Gate 4: 45/72 rulings carry no `asserts:` clause | R2 (A-5) | MAJOR | VALID | Direct enumeration of ADR §20 (lines 222–350): **72 bullets**; **27** carry `asserts:` — exactly the G-23..G-49 bullets; 21 G-bullets (G-1..G-22) + 6 M + 18 id-less = **45** without. (28 literal `asserts:` occurrences; the 28th is a prose mention inside one bullet.) |
| F9-12 | B2-F1 withdrawal (PSQ:99 ORBSize contradiction) | R5 | — | VALID (withdrawal correct) | R5 withdrew its own sub-report's B2-F1 after direct re-read: PSQ:99 gives both tiers in one self-reconciling sentence. Correctly withdrawn. Residual: the "4 scaled" stale literal (F9-3) survives in the same row — R5 missed it. |
| F9-13 | "100% of ADR §1–§20 rulings have a mapped home" (R5) / "~380 ruling-home checks ~92% VERIFIED" (R4) | R5, R4 | — | PARTIAL (split) | R5's claim VALID **at the `Homes:` level**: all **72/72** §20 bullets carry `Homes:` clauses (0 without). §1–§19 not enumerated — only §20. And "mapped home" ≠ "content verified at home": R4 itself reports ~20 rulings with ≥1 home where content is absent/stale/displaced. R4's 380/92% is a **process statistic, UNVERIFIABLE by re-derivation** (redoing 380 checks out of scope); seeded-random spot-check of 5 §20 rulings: **5/5 have a `Homes:` clause AND content at ≥1 named home** (G-47, nuke_out, LRQ `scheduled`, G-39, G-43). The gap between R5's 100% and R4's 92% is exactly R4's C2 class. |

### F10 — Duplication (13 issues: 7 VALID, 4 PARTIAL, 2 INVALID)

| ID | Issue | Found by | Verdict | Evidence |
|---|---|---|---|---|
| F10-1 | Five-frontier definitions + `sta_done`/placeholder/`psLsElem=0` rationale triplicated (Block §0 / PSQ §3.8 / Parent §3.4) | R3 (C4 HIGH), R1 (Q5), R4 (U8-03) | VALID (strongest) | All three carry full frontier definitions with shared phrasing: Block:49 ("The **five** ordering frontiers …"), Parent:168–179 (four `*_frontier` rows + `(with store bytes)` reading at :179), PSQ:250 ("The **four** ordering frontiers …" + carve-out). Canonical home: split as R4 U8-03 has it — facts → PSQ §3.8, publication → Parent §3.4, vocabulary only → Block §0 (R3's "PSQ §3.8 only" is too narrow). |
| F10-2 | Credit 4-mutator list + `psLsElem_latched − k` residual spelled out in Block §2.6 AND PSQ §3.0 | R3 (C1a HIGH), R4 (U8-06) | PARTIAL (adjudicated) | **Duplication real between 2 full copies:** Block §2.6:254 carries the full derivation (single-owner + all four mutators enumerated + conservation form + latched residual `psLsElem_latched − k` + third branch); PSQ §3.0:144 carries the four mutators exhaustively. "Triplication" overstates: Block §0:39 is only a summary + pointer (acceptable). Verbatim phrase "four mutators" is PSQ-only (6 hits). R3's §8 claim of agreement on "C1a triplication" is wrong on the Block copies — the coordinator verified Block:254 directly. |
| F10-3 | Participation formula + G-13 clause restated in ~8 files | R3 (C6 MED), R4 (U8-02), R2 (§5.1) | VALID as duplication; drift sub-claim INVALID | Three-term formula (`[vstart, min(vl,vl_eff)) ∩ mask ∩ [uop_idx·(VLEN/EEW), …)`) appears in 8 files (Block 10, MB 12, VectorLSQ 5, LoadUnit 2, VLQ 2, TB 2, StoreUnit 1, Parent 1 hits for the uop-range term). "Already drifted in VectorLSQ" is **INVALID**: VectorLSQ:83 and :107 carry the full three-term formula verbatim ("the third term is G-13's"). R3 also undercounts ("~7 homes" vs 8 files / ~35–43 sites). |
| F10-4 | Admission conjunction + `{16,2,2,2}` worked example repeated (Block I1/§0, Parent §3.1/§3.6) | R3 (C1b MED) | PARTIAL | Conjunction duplication confirmed (Block:64 I1; Parent:112, :261). The "`{16,2,2,2}` worked example" was **not found** anywhere (no such literal; no "worked example" hits) — that half is unverifiable. |
| F10-5 | Block §0 ORB row re-derives PSQ §3.6 STANDING/ATOMIC rule + circular-escape proof verbatim | R3 (C10 MED) | VALID | Block:51: "STANDING and ATOMIC (ADR §20 G-25)… that is what closes the circular escape — retire needs `cflow-resident`, `canWB` needs the retire walk, drain needs `canWB`, promote-oldest needs a drain pop…"; PSQ:230: "the exchange is STANDING… ATOMIC… every escape is circular — retire needs `cflow-resident` (§3.4 conjunct (ii)), `canWB` needs the retire…". Block:51's copy is shorter and already points at PSQ §3.6 — trim it to a one-liner + pointer. |
| F10-6 | Retire gate spelled 4× (Block I4, Parent §3.3, VSQ §3.2, PSQ §3.4) | R3 (C7 MED) | VALID | Gate conjuncts (`executed` ∧ cflow-resident ∧ check-complete (+`sta_done`)) stated at Block:561, VSQ:16, PSQ:44 ("three gate conjuncts"), Parent:170 (retire_ready row + `executed` conjunct). Keep one formula home (Block I4 or VSQ §3.2) + cites. |
| F10-7 | Cflow-coalescing kernel stated in full twice (LoadUnit §3.1a + StoreUnit §3.1a); VectorLSQ §3.4 as third site | R1 (Q5-D2 / M-NEW-9 MEDIUM) | VALID pair; third-site claim INVALID | LoadUnit §3.1a #1–2 (:114–118): participation formula + "Coalesce by line into cflows … coalescing by **line membership**, not address contiguity … bank conflict … SPLITS". StoreUnit §3.1a (:121–123): same formula ("the store twin of LoadUnit §3.1a #1"), "coalesce by line membership", same bank-conflict split — near-verbatim kernel pair. **VectorLSQ §3.4 (:118–129) is NOT a third kernel copy:** it states per-flow *addresses* (the kernel's **input**), not the kernel (no participation set, no line-membership coalescing, no bank-split rule). Merge recommendation assessed: REJECT VectorLSQ §3.4 as the home — VectorLSQ is a shape/record file that executes nothing; the kernel belongs to the executors. Better: single home in one §3.1a (or Block §0) with the other citing it, keeping each side's distinct side effects (LoadUnit: LRQ birth + generation gating; StoreUnit: PSQ alloc + credit release). |
| F10-8 | Load-side G-16 slot-hold rationale near-duplicated LoadUnit↔LRQ | R3 (C3 MED-LOW) | INVALID | No G-16 rationale paragraph exists in either file. LoadUnit's 6 G-16 hits are incidental; LRQ's is a one-line free rule (:162). The load-side G-16 hold rationale lives in PSQ:90 (store side), not duplicated LoadUnit↔LRQ. The two files state complementary halves (pass latch vs entry poll). |
| F10-9 | CONTEXT.md triple-homing: ADR declares "§12–§20 plus CONTEXT.md term records" normative | R1 (Q5-D4 / M-NEW-11 MEDIUM) | PARTIAL (scope) | ADR sentence verified verbatim (ADR:5-7): "The normative record is §12–§20 plus the `CONTEXT.md` term records." Triple-homing is real **only for rules whose ADR home is in §12–§20**: five frontiers (CONTEXT:684 + ADR §14 G-3/§16 g-L11 + Block §0/Parent §3.4) and `kill_real_complete` (CONTEXT:981-983 + ADR §20 G-34 + Replay §1.3). R1's other two examples are only **double**-homed: cflow (CONTEXT:592 + Block §0:33; ADR §1 is narrative §1–§11, excluded by the sentence itself) and forwarding key (CONTEXT:607-609 + PSQ §0:18; ADR §4 is narrative). "Every rule in three places" overstates it. Aggravating: CONTEXT mixes struck superseded wordings alongside live ones (:616, :640) and CONTEXT:760 still defines `VecUopEntries` unstruck although ADR §20 deletes it (F7-6). R1's premise citation is ALSO mis-cited: the sentence does not exist at ADR:5-7 as R1's line refs imply (those lines carry the Qnnn note + application state); ADR:12 merely lists "Terms recorded in CONTEXT.md…". The dedup observation stands; the "three normative homes" framing is overstated. |
| F10-10 | RAR↔RAW gate-application text duplicated (G-18(2) liveness gate restated per consumer) | R5 (M-4 MAJOR / C2-1), R3 (§4.3), R1 (Q5-I4) | VALID (text); mechanisms INTENTIONAL | The G-18(2) liveness gate is restated per consumer: RAR:105 (`lq_idx`), RAW:105/111 (`sq_snap`), LRQ:144 (`block_ref`), LoadUnit:143 (`block_ref`), StoreSetCL:87 (`ss_dep.sq_idx`) — 5 sites verified (R3's "6×" is approximate). Each instantiation has a *different target* — the right fix is R3's own prescription (extract the shared law to one cited home), not deletion. RAR vs RAW as mechanisms are distinct CAMs, opposite directions (RAR: `flushAfter` strictly-younger; RAW: nuke-inclusive), different keys/consumers. Merging files would conflate a correctness boundary — R3 says "Do NOT merge the files", R1 Q5-I4 and R5 U8-08 agree. |
| F10-11 | Twin-bit pairs justified in place (report-only) | R2 (§5.2) | VALID (judgment) | MB `done`/`complete_pending` (:71): `complete_pending` = completed-but-not-yet-fired; arbitration loser keeps it and re-arbitrates. LRQ `scheduled`/`pass_in_flight` (:31, :110): disjoint writers; the split prevents double-selection. StoreSetCL `mdp_wakeup` + LRQ frontier poll (:39): event = fast path, poll = normative backstop. Neither alone suffices. |
| F10-12 | R2 §5.1 "duplicated normative specification (7 rules), drift-prone — drift M3/M5/M7/M8" | R2 | INVALID (dangling) | R2's findings are labeled A-1..A-6, B-1..B-14; no M3/M5/M7/M8 findings exist anywhere in the file, and §5.1 says the opposite of the Q3 summary: "no two restatements were found to disagree in mechanism." (If "M3/M5/M7/M8" meant ADR §20 M-rulings: M7/M8 don't exist — §20 has M1–M6 only. Either reading fails.) The drift R2 actually documents is B-2 (`uopNum`), B-4/B-5 (naming), B-6 (frontier label), B-7 (ADR stale 4/20) — naming/label/record drift + one formula/prose contradiction, not mechanism divergence. |
| F10-13 | R1 Q5-D5/D6/D7/D8/D9/D10/D15 (W-row edges 2–3×, G-42 restated ~10×, `drained` triplicated, credit accounting 4+ places, Q36 3×, squash vocabulary, Homes dual-index) + Q5-I1..I5 intentional splits | R1 | VALID | Spot-verified: `generation_alloc` in Parent W6a:60 + LoadUnit:71 + Replay:40, all agreeing incl. G-34 pair (D5); "G-42" in 13 files (D6); `drained = sta_done ∧ (link list empty ∧ ORB-empty)` + G-2 carve-out at Block:49, Parent:168/169, PSQ:54 (D7); credit accounting at Block:254/39/696, PSQ:98, Parent §3.1 #2/§3.6 (D8); Q36 at LoadUnit:197, Replay §3.7, Parent:151 (D9); squash vocab MB:99 vs Replay:156 (D10); Homes dual-index — ADR 118 bold `**Homes:**`, PSQ 2 bold Homes (only spec file with any), Block §8 "Where this spec states it" tables (D15). Intentional: `retire_ready` vs `visibility` (Parent:170 + Block:414 "deliberately NOT deduplicated … different escapes, different consumers"), ORB vs NSQ, VSQ vs VLQ, RAR vs RAW (Block:173–174: 16-bit vs 24-bit CAMs), Homes indexing. |

### F11 — INVALID standalone (9 issues: 8 INVALID, 1 PARTIAL)

| ID | Issue | Found by | Verdict | Refuting evidence |
|---|---|---|---|---|
| F11-1 | R1 L-NEW-12: PSQ `data_only` is a derived predicate lacking a home | R1 | INVALID | PSQ:134 carries `data_only` as a **stored** ORB-entry discriminator — "plus one ORB-only discriminator, `data_only`", "its **setter** is §3.2…", "a recycled `orb[j]` is born `data_only = 0`". |
| F11-2 | R5 B6-B6-1: `lqRecoverStall` unpinned while VSQ recover-stall pinned at 4 | R5 | INVALID | VSQ:154 shows the ≤4-cycle `sqRecoverStall` bound **STRUCK/RETIRED** (G-42(i)); VLQ:112 likewise strikes the `lqRecoverStall` equivalent. Both retired. |
| F11-3 | R3 §3.1: M1 `sta_done` storage location diverges (Parent vs PSQ) | R3 | INVALID | See F2-9. |
| F11-4 | R3 §3.1: VSQ §1.1 calls `write_addr` a "slot-list convention" StoreUnit strikes | R3 | INVALID | No "slot-list" statement exists in VSQ §1.1. VSQ:81/:91/:301 state the per-cflow M6 form, fully consistent with StoreUnit:68 ("one cflow slot per call"). |
| F11-5 | R3 §3.1: G-44/I11 residue in LoadUnit (§5 struck half; §3.1a #4 "value-identically") | R3 | INVALID | The "No MMIO ordering (I11)" clause appears only **struck** (LoadUnit:20, in §0, not §5) — tombstone convention. No "value-identically" re-write statement exists in §3.1a #4 (LoadUnit:119 is the G-35 "Direct partial write" paragraph). |
| F11-6 | R3 §3.5: §13-R5 `Homes:` names VLQ, should name RAW | R3 | INVALID | §13 R5 Homes (ADR:137) name "VLQ §7" — and VLQ §7 **does** carry the rule's reference (:194: "whose release key is the **visibility condition**"). VLQ has **2** `visibility_frontier` hits (:125, :194), not 0 as R3 claims. RAR is not in R5's Homes at all. |
| F11-7 | R2 B-12 / R3 §3.4: `squashed_num` vs `squashed_sq_idx` seam (Parent vs StoreSetCL) | R2, R3 | INVALID | Parent §3.2 row 8 (:148) uses `squash(squashed_sq_idx, tid)` and StoreSetCL §1.1 (:49) uses `(squashed_sq_idx, tid)` — **the same name**. The only `squashed_num` survivors are the deliberately frozen v1 `ic_squash(squashed_num, …)` port (Block:292, per G-40) and a historical note (StoreSetCL:188). Distinct from F5-17 (Block frozen port vs StoreSetCL — real spelling difference, intentional). |
| F11-8 | R3 §4.1 C3: Load-side G-16 slot-hold rationale near-duplicated LoadUnit↔LRQ | R3 | INVALID | See F10-8. |
| F11-9 | R2 §5.3: Retirements are clean (14 terms tombstone-only) | R2 | PARTIAL | Correct for 12 terms (e.g. `xhold` 0, `paddr2` superseded, `VecUopEntries` DELETED, `has_mask` DELETED, `UnalignQueue` notes, `boundary_vsq_id` 0). **Wrong for two**: `ssid` is LIVE — StoreSetCL:45 `check_inst` returns `(ssit_hit, ssid, …)`, :85/:88 use it as the SSIT/LFST key; `credit_return` is LIVE — Block:696: "the PSQ computes `credit_return`" (only the owner changed VSQ→PSQ). |

### F12 — UNVERIFIABLE standalone (5 issues)

| ID | Issue | Found by | Verdict | Reason |
|---|---|---|---|---|
| F12-1 | R3 index-derived counts: VAGUE-REF rows (LoadUnit 6, LRQ 9, RAW 3); StoreUnit 8 index rows with zero local text; VectorLSQ/MergeBuffer largest PARTIAL/MISSING ratio | R3 | UNVERIFIABLE | Derived from R3's traceability index (`/tmp/lsqv2-homes-index.md`, Appendix A) — **not present** (no such file in `/tmp`; not in repo). Not reproducible from primary sources. Literal token check contradicts "zero text" for two of the eight StoreUnit rows (`reserve_credits` 1 hit, `G-3` 17 hits). |
| F12-2 | R2 B-14: Empty stray file `block_spec_cl/13 order 5p` | R2 | UNVERIFIABLE | No such file exists in the working tree at HEAD; `git status` shows no such untracked file. Cannot confirm it ever existed; no action needed as of HEAD. |
| F12-3 | R1: B-2 / B-3 / B-7 / G-12 "confirmed still fixed" | R1 | UNVERIFIABLE as stated | No evidence or citations supplied in R1; not re-verified in this consolidation. (See F3-27.) |
| F12-4 | R4: "~380 ruling-home checks, ~92% VERIFIED" process statistic | R4 | UNVERIFIABLE by re-derivation | Redoing 380 checks out of scope. Seeded-random spot-check of 5 §20 rulings: 5/5 have a `Homes:` clause AND content at ≥1 named home. Supports but does not reproduce the statistic. |
| F12-5 | R3 §3.3: LoadUnit §8 registry-denial ("nothing open" sentence) | R3 | UNVERIFIABLE | LoadUnit §8 (:302+) contains no "nothing open"/"no open item" sentence; all visible entries are struck/tombstoned. |

---

## 5. Cross-review disagreements — resolved / unresolved

### Resolved by evidence

1. **Gate 4 "22/8" (R1 VALID vs gates-worker INVALID).** Resolved: **PARTIAL**
   (F1-6). Tool semantics decide it — `failures` counts predicate checks, `clean`
   counts rulings. R1's arithmetic is invalid; the commit message is still misleading.
2. **C1a credit triplication (R2+R3 agree triplicated vs duplication-worker/R4 nuanced).**
   Resolved: **PARTIAL** (F10-2). Coordinator verified Block:254 directly — it carries
   the full derivation. Duplication is real between 2 full copies; "triplication"
   overstates (Block §0:39 is summary+pointer).
3. **`squashed_num` seam (R2+R3 agree Parent-vs-StoreSetCL vs Master Block-vs-StoreSetCL).**
   Resolved: R2/R3 claim **INVALID** (F11-7); Master's distinct claim **VALID with
   caveat** (F5-17, frozen v1 port, intentional).
4. **FLAGGED LMUL (R2 §7.3 "NOT FOUND" vs R3 "wording nit").** Resolved: **R3 right**
   — TB:25 carries the live "deliberately FLAGGED" LMUL note; TB:187 speaks only to
   its own flags. Wording nit, not registry-denial.
5. **`lq_snap` "defined nowhere" (R2 VALID vs numeric-worker PARTIAL).** Resolved:
   **PARTIAL** (F9-5). Block §6.6:569 defines it; residues (no §0 row, wrong §2
   cites) stand.
6. **B-1 scope (R1 "4 sites" vs corrected 6+2).** Resolved: **8 restatement sites**
   (F2-1). R1's count is PARTIAL (undercount); R3's StoreSetCL §3.5 framing is
   PARTIAL (wrong section); the file-level gap is real.
7. **Master "0 BLOCKER" vs others' blockers.** Resolved: **compatible** (see §1).
   R5's scope excludes DTLBProbeCL (probe-skip), it ran no gates, and it missed
   2·VLQSize and U3-1. The one genuine severity dispute is `dst_initialised`
   (Grill G-3).
8. **"No functional redundancy" (R5) vs duplication findings (R1/R2/R3/R4).**
   Resolved: **no contradiction** — they measure different things. R5 is right on
   functionality (every twin pair examined is justified); the others are right on
   text (duplication is extensive). The redundancy is in *specification text*, not
   mechanisms.
9. **R5's "no behavioral errors" vs latent risks.** Resolved: soften to **"no
   demonstrated behavioral error"** — M-2/`dst_initialised` (no wire to set the
   flag, so it can never become true) and F2-1/B-1 (a RAW-only implementer omits
   the `sta_done` conjunct) are latent behavioral risks, not merely editorial.
10. **R5 sub-report A8 seqnum BLOCKER vs Master downgrade to MINOR.** Resolved:
    **MINOR wording defect** (F5-14). Each site equates the key to youngest
    `rob_idx`; the walk is rob-keyed; the next Block bullet bans seqnum as a
    functional key. A8's BLOCKER was overstated; R5's downgrade is defensible but
    R5 never acknowledges it or mentions Block:313.
11. **R5 B2-F1 withdrawal.** Resolved: **correctly withdrawn** (F9-12), with the
    "4 scaled" stale literal (F9-3) surviving in the same row — R5 missed it.

### Unresolved (evidence alone cannot settle — all go to the grill list)

- Probe-skip gate remedy (Grill G-1), "closed"/Batch-1 standard (G-2),
  `dst_initialised` severity + fix (G-3), U3-1 remedy (G-4), squash-key wording
  (G-5), B-1 fix scope (G-6), duplication merge scope (G-7), CONTEXT normative
  status (G-8), Lemma R/V assert-vs-theorem (G-9), Gate 4 retrofit scope (G-10),
  "ZERO OPEN FLAGS" slogan (G-11).

---

## 6. GRILL LIST — issues needing the user's ruling

Ordered: decision-blocking first (gating a "closed"/Batch-1 claim), then architect
decisions, then merge/scope decisions.

### G-1. Probe-skip gate — who implements the mechanics half? [DECISION-BLOCKING]

**Question:** LoadUnit declares a `probe-skip decision` port (`skip = ¬isCacheable`,
zero `VAProbeReq` observable) that DTLBProbeCL disclaims ("declared by a consumer,
absent here, not realised by this pass"), and the probe fires before the skip input
exists. What is the ruling?

- **Option A (recommended): Rule DTLBProbeCL owns the mechanics.** Add a `skip` input
  to the DTLB probe path (or gate `dcache_va_probe_req` on the LoadUnit decision),
  and fix the timing (skip must be available at translate-req accept, or the probe
  must defer until classification). *Why:* preserves the specified observable (zero
  `VAProbeReq` for non-cacheable) and Block §5.3's division of labor. *Cost:* a
  real interface + timing change.
- **Option B:** Move the decision into DTLBProbeCL (it classifies `memory_type` at
  `dtlb_resp`; it suppresses its own probe). *Cost:* LoadUnit's decision port is
  deleted; Block §5.3 rewritten.
- **Option C:** Strike the observable (probe-skip becomes a non-normative
  optimization, no zero-`VAProbeReq` guarantee). *Cost:* concedes a specified
  observable; weakest.
- **What rides on it:** a specified observable is currently unimplementable as
  written. R1 rates HIGH, R2 MINOR — the ruling also settles the severity.

### G-2. What counts as "closed" / Batch-1 entry standard? [DECISION-BLOCKING]

**Question:** Gate 2 (the ADR's own cross-file acceptance gate) FAILs at HEAD
(28/1/17/10, exit 1), while the record layer repeatedly claims "Gate 2 closed"
in the real-seam sense. Does Batch-1 require tool-green Gate 2?

- **Option A (recommended): Batch-1 requires Gate 2 tool-green OR a ruled
  recalibration.** Either fix the 17 mismatches + 10 unresolved (several are
  naming/prose artifacts, but the gate cannot prove no real seam hides among
  them), or rule explicitly which mismatch classes are accepted (naming/prose)
  and re-baseline the gate to enforce the rest. *Why:* the ADR §20 closing note
  (ADR:349) bars any "closed" claim until all four gates pass — the current
  "closed in real-seam sense" is a workaround, not a ruling.
- **Option B:** Accept real-seam closure (record the W-row resolutions, leave the
  tool red, and stop citing Gate 2 as an acceptance gate). *Cost:* weakens the
  ADR's own process rule; future "closed" claims lose their mechanical anchor.
- **What rides on it:** every "closed" claim and the Batch-1 go/no-go. All four
  gate-running reviews agree the tool FAILs; the disagreement is only about what
  the failure *means*.

### G-3. `dst_initialised` — severity and fix [DECISION-BLOCKING]

**Question:** G-35's `dst_initialised` flag is specified (VLQ:65) with a clear but
no setter, no port/W-row, no reader anywhere; VLQ §8 simultaneously claims "No
open item remains in this file". Is it a BLOCKER (R2), MAJOR (R5), or MEDIUM
(R1/R4), and what is the fix?

- **Option A (recommended): BLOCKER; wire it.** Add the MB→VLQ port/W-row carrying
  the first-arrival set (the edge VLQ:206 says "does not exist yet"), and correct
  VLQ §8's "no open item" sentence. *Why:* an unwired specified flag is a hole
  an implementer cannot fill by inference — it meets the blocker bar.
- **Option B:** MAJOR; strike the flag and specify VLQ-side detection via MB's
  `elem_valid` bitmap (the de-facto detector at MB:74). *Cost:* deletes a ruled
  (G-35) mechanism; needs an ADR amendment.
- **Option C:** Downgrade to MEDIUM; leave as a recorded residual. *Cost:* the
  hole ships.
- **What rides on it:** the severity label determines whether "closed" is blocked
  on this item, and whether the fix is a wire (new interface) or a deletion.

### G-4. U3-1 VLQ §3.5 — which side yields? [ARCHITECT]

**Question:** VLQ §3.5's hard raise ("every position in `(old watermark,
retire_pos]` must be dequeued by the end of this cycle") fires on a legal
fault-completion path (faulting uop marks, retires, trap at head, while the G-48
hold pins `deq_ptr`). Which side yields?

- **Option A (recommended): Weaken the raise — exempt the fault path.** The
  fault-completed uop is dequeued on the ordinary path (VLQ §3.5's own Q1 says
  so); the assert must not fire when the hold binds the fault path. *Why:* the
  hold (G-48) is the ruled mechanism; the assert over-fires.
- **Option B:** Strengthen the hold — the fault path also dequeues within the
  cycle (hold binds dequeue, not just free). *Cost:* changes G-48's semantics;
  needs re-derivation of the hold's interaction with trap-at-head retire.
- **What rides on it:** a genuine spec self-contradiction (R4's only blocker).
  Either fix is a behavior-visible rule change.

### G-5. Squash-key carve-out — which wording wins? [ARCHITECT]

**Question:** The G-4/G-38/G-42 squash-key carve-out is worded three incompatible
ways (RAR/RAW: "stands only for the LRQ kill filter's per-cflow identity"; VLQ:
"G-4's pair key is retired there too" — STRUCK; ADR L325 sides with RAR/RAW),
while the landed LRQ kill (LRQ §3.5:156) kills by range
`is_not_before(uop.lq_idx, lq_snap)` with no `(rob_idx,uop_idx)` pair identity —
a fourth form. Which wording is the law?

- **Option A (recommended): Rule the landed LRQ form is the law; conform the
  prose.** RAR/RAW's "stands only" and VLQ's retired reading both give way to
  the range kill as implemented; rewrite the three wordings to state the range
  kill + the carve-out's actual scope. *Why:* the landed mechanism is the
  ground truth; prose must follow it.
- **Option B:** Rule the RAR/RAW wording is the law; the LRQ kill must gain the
  per-cflow pair identity. *Cost:* a mechanism change to the landed kill.
- **What rides on it:** RAR/RAW/VLQ/LRQ cannot currently be implemented
  consistently from the spec text. R3 rates this HIGH.

### G-6. B-1 fix scope — apply to all 8 sites, or single-home + cites? [SCOPE]

**Question:** The `sta_done` conjunct is missing from 8 restatement sites (F2-1).
Does "applying B-1" mean editing all 8, or fixing the canonical homes and
replacing the restatements with cites?

- **Option A (recommended): Fix the 2 definition-grade sites + cite the rest.**
  Edit RAW:19 (R5 home) and RAW:171 (Gate-2 follow-up) to carry the conjunct;
  convert RAW:65/:92/:102, Parent:169 shorthand, Parent:167, Replay:54 to
  cite Block I18 / PSQ §3.8 (the producer) instead of restating the formula.
  *Why:* stops the drift at its source — every future restatement is a future
  B-1. *Cost:* 8 edits, but 6 are mechanical cite-swaps.
- **Option B:** Edit all 8 in place (keep the restatements, add the conjunct to
  each). *Cost:* preserves 8 hand-synced copies; the next drift is a matter of
  time.
- **Option C:** Hold (do not apply) — upstream is running active fix passes
  that could collide. *Note:* this apply-vs-hold decision has been pending
  since 10-10; this grill item only settles the *scope* of what "applying B-1"
  entails.
- **What rides on it:** the most cross-cutting correctness-adjacent fix in the
  set; the wrong scope (R1's "4 sites") would miss the operative RAW:92 gate.

### G-7. Duplication merge scope — which candidates merge now? [SCOPE]

**Question:** 7+ verified text duplications are merge candidates (F10-1/2/3/4/5/6/7,
F10-10). Merge now, cite-first, or leave?

- **Option A (recommended): Cite-first now, merge in a dedicated pass.**
  Immediately: convert the 6 drifted admission-conjunction copies (F8-1) to cites
  of Parent §3.1 #2 (the one correctness-relevant drift — G-27 overdraft).
  In a dedicated duplication pass: single-home the frontier rationale (→ PSQ §3.8
  facts / Parent §3.4 publication / Block §0 vocabulary), the credit derivation
  (→ PSQ §3.0), the retire gate (→ Block I4 or VSQ §3.2), the admission
  conjunction (→ Parent §3.1 #2), the participation formula (→ one home), the
  cflow kernel (→ one §3.1a), the ORB proof (→ PSQ §3.6, Block:51 → one-liner +
  pointer), and the RAR/RAW shared law (extract to one cited home, keep both
  files). *Why:* the cite-first step closes the only correctness-relevant drift
  immediately; the merge pass is editorial and should not block Batch-1.
- **Option B:** Merge everything now. *Cost:* a large editorial diff touching
  every file, colliding with active fix passes.
- **Option C:** Leave all duplications (document as intentional). *Cost:*
  accepts the drift engine that produced F8-1, F2-1, and F9-3.
- **What rides on it:** duplication is the set's biggest structural liability
  (all five reviews agree) but no duplication is a *functional* redundancy —
  nothing here blocks Batch-1 except F8-1.

### G-8. CONTEXT.md normative status — strike, pointer-ize, or keep? [SCOPE]

**Question:** The ADR sentence "The normative record is §12–§20 plus the
`CONTEXT.md` term records" makes §12–§20 rules normative in three places
(ADR + spec + CONTEXT), and CONTEXT mixes struck superseded wordings alongside
live ones plus an unstruck deleted term (`VecUopEntries`, CONTEXT:760).

- **Option A (recommended): Strike the clause; CONTEXT becomes grill record +
  pointers.** CONTEXT terms become one-line pointers to the spec home. *Why:*
  removes the third normative home entirely; the "triple-homing" defect class
  disappears by construction.
- **Option B:** Reduce CONTEXT terms to one-line pointers but keep the ADR
  sentence (CONTEXT stays normative but minimal). *Cost:* the third home
  remains, thinly.
- **Option C:** Keep as-is; accept CONTEXT as a third normative home and
  maintain it. *Cost:* every future ruling must be landed in three places.
- **What rides on it:** whether the set has two normative homes (ADR + spec)
  or three. R1 rates MEDIUM; the fix is editorial but the *status* question is
  architectural (it determines the landing burden for every future ruling).

### G-9. Lemma R/V — assert-with-residual acceptable, or must-be-theorem? [ARCHITECT]

**Question:** The ring-distance non-alias rationale (Lemma R/V) is absent from
Parent, PSQ, LRQ, and where it exists it remains "an ASSERT with a named
residual, not a theorem" (VSQ §8 `[ring-distance-sizing]`). Is
assert-with-residual acceptable for Batch-1, or must the lemma be landed as a
theorem?

- **Option A (recommended): Accept assert-with-residual for Batch-1; land the
  rationale text in Parent/PSQ/LRQ now.** The assert is explicit, named, and
  bounded; the missing rationale text is a landing task. *Why:* the
  `< VSQSize/2` bound is checkable as an assert; proving it as a theorem is a
  research task, not a Batch-1 gate.
- **Option B:** Require the theorem before Batch-1. *Cost:* blocks Batch-1 on
  a proof obligation.
- **What rides on it:** whether Batch-1 ships with a named residual assert or
  waits for a proof.

### G-10. Gate 4 retrofit — retrofit `asserts:` to pre-G-24 rulings, or rule them out of scope? [SCOPE]

**Question:** 45/72 §20 rulings carry no `asserts:` clause (6 M + 18 id-less +
21 G-1..G-22), so Gate 4 verifies only 27 rulings. G-24's own Homes limit it
to "every `asserts:` clause below it" — pre-G-24 absence is by design.

- **Option A (recommended): Rule pre-G-24 rulings out of Gate 4's scope;
  require `asserts:` for all post-G-24 rulings.** Record the scoping in the
  ADR. *Why:* matches G-24's own text; Gate 4 then covers 27/27 in-scope
  rulings and the "45 uncovered" stops reading as a gap.
- **Option B:** Retrofit `asserts:` clauses to all 45. *Cost:* 45 new
  clauses, each needing a predicate — a large, error-prone pass for rulings
  written before the clause convention existed.
- **What rides on it:** whether Gate 4's PASS means "27/27 in scope" or
  "27/72 of the rulings" — the difference between a green gate and a 62%
  coverage hole.

### G-11. "ZERO OPEN FLAGS" slogan — drop, qualify, or keep as Gate-1-only? [SCOPE]

**Question:** "ZERO OPEN FLAGS" is true as a Gate-1 census statement (`live=0`)
but false as a closure claim (Gate 2 FAILs, 30 OPEN `status.md` entries, 45
rulings without `asserts:`). The slogan appears in dated `status.md` entries
(10-06) that a reader can mistake for current.

- **Option A (recommended): Qualify it everywhere it appears — "ZERO OPEN
  FLAGS (Gate-1 census only; not a closure claim)".** Mark the 10-06 entry as
  historical. *Why:* preserves the true census fact while killing the
  misreading that has recurred across review cycles.
- **Option B:** Drop the slogan entirely. *Cost:* loses a useful Gate-1
  shorthand.
- **Option C:** Keep as-is. *Cost:* the misreading will recur.
- **What rides on it:** the slogan is the single most-misquoted claim in the
  record layer; every review cycle has had to re-litigate it.

---

## 7. Review-quality notes (errors in the reviews themselves)

These are defects in the *reviews*, not the spec. They matter because the
reviews are becoming part of the record.

| Review | Error | Correction |
|---|---|---|
| R1 | B-1 "4 sites" | 8 sites (F2-1). R1's Part G action item inherits the undercount. |
| R1 | Q2 LOW count "29" | Direct count = 30 (6 carried + 3 PARTIAL residues + 14 L-NEW-1..14 + 7 L-NEW-15..21). Off-by-one; R1 never shows its LOW arithmetic. |
| R1 | L-NEW-13 Gate 4 "22/8" arithmetic | Invalid — different units (F1-6). |
| R1 | M-NEW-3 "no residual note" on Block §7 Gate 2 row | False — the measured-status note exists (F1-9). |
| R1 | M-NEW-11/D4 CONTEXT premise mis-cited | The normative-record sentence is not at ADR:5-7 as cited; "three homes" overstated (F10-9). |
| R1 | L-NEW-7 "zero G-16 hits in Parent" + G-20/RAR conflation | Parent has 3 G-16 hits; G-20 home is LRQ, not RAR (F3-19). |
| R1 | L-NEW-9 "VectorLSQ §3.2 #2 ('unobstructed')" | "unobstructed" = 0 hits in VectorLSQ; §3.2 #2 (:107) is the coalesce bullet (F3-20 context). |
| R1 | M-2 overstated sites (Block:621, LoadUnit:307) | Block:621 reads consistently; LoadUnit:307 is a tombstone quoting the rejected form (F3-16). |
| R1 | L-NEW-12 `data_only` | Refuted (F11-1). |
| R1 | B-2/B-3/B-7/G-12 "still fixed" without evidence | Unverifiable as stated (F12-3). |
| R2 | B-1 enumeration (8 hits, lists :240, misses :207) | 8 literal + 1 substantive = 9 sites (F9-8). |
| R2 | A-5 "16 id-less" | 18 (F9-9). |
| R2 | A-2 cite "Block :172, V13" for `VLQSize=120` | 120 is at Block :200/:602; :58 is the store-side identity (F9-1). |
| R2 | B-12 `squashed_num` seam | Refuted (F11-7). |
| R2 | B-13 "DTLBProbeCL §8" | DTLBProbeCL has no §8; substance at :237 (§5). Severity understated (MINOR vs HIGH). |
| R2 | B-14 stray file | File does not exist at HEAD (F12-2). |
| R2 | §5.1 "M3/M5/M7/M8 drift" | Dangling citation (F10-12). |
| R2 | §5.3 "14 terms tombstone-only" | 2 terms live (`ssid`, `credit_return`) (F11-9). |
| R2 | §7.3 "FLAGGED LMUL NOT FOUND" | Wrong — TB:25 carries it; R3's wording-nit treatment is correct. |
| R3 | C1a "triplication" | 2 full copies, not 3 (F10-2). §8 agreement on C1a is wrong. |
| R3 | C3 G-16 duplication | Refuted (F10-8). |
| R3 | C6 "already drifted in VectorLSQ" | Refuted — :83/:107 carry the full formula (F10-3). |
| R3 | §3.1 sta_done storage location | Refuted (F11-3). |
| R3 | §3.1 VSQ "slot-list" | Refuted (F11-4). |
| R3 | §3.1 G-44/I11 residue | Refuted (F11-5). |
| R3 | §3.5 R5 Homes | Refuted — VLQ §7 carries the reference (F11-6). |
| R3 | §3.1 VectorLSQ "§0 L16 uop-granular" | False — L16 is the I1 bullet; the text at :133 is STRUCK (F3-9). |
| R3 | §3.2 MB admission gate "unevaluable" | Overstated — closable via Block §2.2 cite (F3-28 context / F4-18 note). |
| R3 | Index-derived counts (VAGUE-REF, StoreUnit 8 rows, ratios) | Unverifiable — index artifact missing (F12-1). |
| R3 | B1 citation "VLQ:185" for "stands only" wording | :185 contains no G-4 text; VLQ's G-4 text is at :110/:200 (STRUCK, opposite reading). |
| R4 | "~66 unique" | Actual row count after 2 named merges is 67 (1 B / 20 M / 46 m). Off-by-one presentation inconsistency. |
| R4 | U8-04 "~104×" | Actual 210 occurrences / 83 lines (F8-4). |
| R4 | U8-06 "~8×/5 files" | Verbatim 6 hits, all in PSQ (F8-6). |
| R4 | U8-01 "7 sites incl. Block:52" | Block:52 is not a drifted copy (F8-1). |
| R4 | U5-5(c) "PSQ全文无 `free_store`" | False — PSQ:246 mentions it (F4-12). |
| R5 | Not hash-pinned (date-only baseline) | Traceability gap (§2). |
| R5 | "no behavioral errors" (unqualified) | Soften to "no demonstrated behavioral error" — M-2 and B-1 are latent risks (§5.9). |
| R5 | B6-B6-1 | Refuted (F11-2). |
| R5 | M-3 citation "LoadUnit:108" | Wrong — actual re-scope text at LoadUnit:288/296 + Block:257-258 (F3-13). |
| R5 | Dropped A4 WARN-2 (VectorLSQ:102 `vec_inactive`) | Recovered as F5-33. |
| R5 | Dropped A4 ADR-GAP register (10 items) | Recovered as F5-34. |
| R5 | A8 seqnum BLOCKER downgraded without acknowledgment | Downgrade defensible; omission noted (F5-14). |

---

## 8. What is NOT in dispute (settled, for the record)

- The ADR 0043 mechanism kernel is faithfully landed. No review found an
  architectural error; all findings are landing/traceability/wording/record
  defects or unwired seams.
- There is **no unjustified redundant functionality** in the set. Every twin
  pair examined (RAR/RAW, ORB/NSQ, VLQ/VSQ, `retire_ready`/`visibility`,
  `done`/`complete_pending`, `scheduled`/`pass_in_flight`, `mdp_wakeup`+poll)
  is justified. The redundancy is in *specification text*.
- The supersession/tombstone discipline is working: superseded models show
  zero functional residual (R5 sweep, R4 U8-11).
- Gates 1, 3, 4 pass at HEAD. Only Gate 2 fails.
- The record layer (ADR Status line, `status.md` register, commit-message
  tallies) is the least reliable layer: it lags the mechanism by one to two
  fix passes in every cycle.

---

*End of consolidation. 178 unified issues: 131 VALID · 28 PARTIAL · 12 INVALID ·
7 UNVERIFIABLE. 11 grill items (§6) need the user's ruling. Docs-only; no
spec/ADR/code file modified; nothing committed.*
