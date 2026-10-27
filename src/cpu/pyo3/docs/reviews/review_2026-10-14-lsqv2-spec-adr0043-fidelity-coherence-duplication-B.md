# Comprehensive Review B — LSQv2 spec set vs ADR 0043 + plan-sets (faithfulness, coherence, self-containment, duplication)

- **Date:** 2026-10-14
- **HEAD under review:** `004886cdf8` (`docs(lsq-v2): audit-repair round — fix all 18 findings from the two G-41..G-49 audits`)
- **Authority reviewed against:** ADR `0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` (§1–§20, all 63 §20 bullets, G-1…G-49) + the four LSQv2 plan-sets under `docs/superpowers/plans/`.
- **Scope:** the 15 `docs/block_spec_cl/LSQv2_*` specs. (Rulings whose only home is an out-of-set file — DTLBProbeCL, ReadOperand, WriteBack, Commit, IQ, Dispatch — are recorded as cross-set contract items, not scored as in-set defects.)
- **Independence:** produced from a fresh per-ruling traceability index built from the ADR's `Homes:` clauses plus 7 independent reviewer passes; **no other file under `docs/reviews/` was read before the analysis was complete.** The contemporaneous sibling review `review_2026-10-14-lsqv2-spec-adr0043-comprehensive-review.md` was read only afterwards, for the reconciliation in §8.

---

## 0. Verdict summary

| Question | Verdict | Headline |
|---|---|---|
| **Q1 — Are all ADR 0043 + plan-set design changes faithfully updated into the spec?** | **Largely YES at the mechanism level, with a verified residual set — but NOT certifiable as closed.** | ~704 ruling→home assignments checked across the 15 files. The architecture's mechanisms are all present, supersession markers are used correctly, and deleted mechanisms are tombstoned. **Verified genuine residuals:** the `sta_done` conjunct of ruling M1 is absent from RAW and StoreSetCL; the ring-distance non-alias rationale (Lemma R/Lemma V) is absent from Parent, PSQ and LRQ; §14 G-1's third RAW fire site is absent from VectorLSQ; the `write_data` producer→consumer seam is missing from the Parent W-census. |
| **Q2 — Consistent, clear, self-contained, logically coherent?** | **Mostly — but there are four real coherence breaks, all local.** | (1) the G-4/G-38 squash-key carve-out is worded three incompatible ways across RAR/RAW/VLQ and no longer matches the landed LRQ kill; (2) PSQ's §3.8 header still says "four frontiers" where the set rule is five; (3) several homes carry the "§8 register claims nothing open while the ruling set has live items" defect class the ADR itself (§19/§20) keeps fighting; (4) self-containment is uneven — many homes cite a ruling id without restating the operative rule. |
| **Q3 — Duplicated / redundant specification?** | **Yes: 7 genuine near-verbatim duplications worth collapsing to one home + pointer; no unjustified redundant *functionality*; and no full-file merge is warranted.** | The home-partition discipline is otherwise sound (`is_before` predicate, `link_head`/`link_next`, xlate_epoch, StoreSet all cleanly single-homed). The risk is concentrated in **rationale paragraphs landed simultaneously into Block §0, the child, and Parent §3.x** — the frontier/`sta_done` rationale and the credit-mutator derivation are each triplicated. |

**Bottom line.** This is an unusually faithful and well-tombstoned translation of ADR 0043, and no ruling was found to have changed the architecture. It is **not yet ready to open Batch-1 on a "closed" claim.** Before that: adjudicate the squash-key family wording (it currently blocks implementing RAR/RAW/VLQ/LRQ consistently), land the four verified fidelity residuals, and run the 2-file duplication sweep (frontier rationale, credit mutators). None of these re-opens a settled mechanism; all are local to the spec text.

---

## 1. Method and coverage

**Approach.** A mechanical index (`Homes:` clauses → per-file ruling checklist) was built first (704 rulings→homes, alias table, §1–§11 topic→home map from the plan-sets). Seven independent reviewers then worked that index — six per-home fidelity+quality passes plus one cross-file duplication pass. Every headline finding was then **re-verified by direct grep against HEAD**; three claims did not survive and are rejected in §7.

**Fidelity coverage (per home; verdict counts are of the index's ruling→home rows for that file):**

| Home | rows | OK | PARTIAL | MISSING | CONTRADICTS | VAGUE-REF |
|---|---|---|---|---|---|---|
| Block | 119 | 101 | 13 | 5 | 0 | 0 |
| LSQParentCL | 91 | 65 | 21 | 4 | 0 | 1 |
| PSQ | 81 | 64 | 16 | 1 | 0 | 0 |
| VirtualStoreQueue | 59 | 37 | 14 | 8 | 0 | 0 |
| StoreUnit | 60 | 34 | 18 | 6 | 1 | 1 |
| StoreSetCL | 31 | 16 | 11 | 3 | 0 | 1 |
| LoadUnit | 55 | 31 | 14 | 2 | 2 | 6 |
| LRQ (LoadQueueReplay) | 54 | 29 | 9 | 5 | 2 | 9 |
| MergeBuffer | 30 | 21 | 1 | 8 | 0 | 0 |
| VectorLSQ | 37 | 20 | 8 | 9 | 0 | 0 |
| RAR | 18 | 8 | 5 | 5 | 0 | 0 |
| RAW | 33 | 18 | 6 | 6 | 0 | 3 |
| VLQ | 18 | 9 | 5 | 2 | 1 | 1 |
| LQSupport | 13 | (in load-support roll-up: OK 42 / PARTIAL 20 / MISSING 14 / VAGUE-REF 5 / CONTRA 1 across RAR+RAW+VLQ+LQSupport) ||||
| TestbenchInjection | 5 | 5 | 0 | 0 | 0 | 0 |
| **Total** | **704** | — | — | — | — | — |

**How to read the MISSING column — a necessary caveat.** The index is derived mechanically from the ADR's `Homes:` clauses and does **not** encode later supersessions. So a "MISSING" verdict is one of two things until triaged:
- **genuine gap** — the ruling applies and the home does not state it (confirmed examples: Parent/PSQ/LRQ ring-distance lemmas; RAW/StoreSetCL `sta_done`; VectorLSQ `epoch`);
- **correct supersession the index has not caught** — the home *rightly* does not carry the pre-supersession rule. The verified instance is StoreUnit: the index row for §20 G-4 demands the `(rob_idx,uop_idx)` squash pair, but StoreUnit correctly STRUCK it per §20 G-38 (`LSQv2_StoreUnit_SubBlock_Spec.md:60,166,199,250`). **Do not "fix" that spec — fix the index/ADR row.** Each MISSING row below was triaged into these two classes before being reported; the raw MISSING counts in the table above are therefore an upper bound.

---

## 2. Q1 — Fidelity findings

Severity: **HIGH** = a ruled mechanism is absent/contradicted in its named home and an implementer building only the spec would miss it; **MED** = partial, or a pointer with no operative rule, or a traceability break; **LOW** = wording/placement.

### 2.1 Verified genuine fidelity gaps (all re-checked by grep at HEAD)

- **[HIGH] `sta_done` conjunct of §20 M1 missing where the visibility condition is the home's own operative law.**
  - `LSQv2_LoadQueueRAW_SubBlock_Spec.md` §0/§1.4/§3.1/§3.2 state the visibility/release condition in the **exact pre-M1 vacuous form** ("neither (PSQ-resident ∧ check-complete) nor drained") that M1 proved FALSE for a pre-STA store; `sta_done` has **0 occurrences** in the file outside §7's G-12 context. This is a correctness hole in RAW's own registration/release law, not awareness-only.
  - `LSQv2_StoreSetCL_SubBlock_Spec.md` §3.5 reasons about the addr-ready frontier without the conjunct; `sta_done` **0 occurrences**.
  - Contrast: `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` carries it (5 occurrences). **Fix:** add `(… ∧ sta_done)` + the "both facts read false until PSQ sets `sta_done` at `write_addr`" clause to RAW §0/§1.4/§3.1 #1/§3.2 #1 and to StoreSetCL §3.5.
- **[HIGH] The ring-distance non-alias rationale (§14 R4 AMD + §20-L253) is absent from Parent, PSQ, and LRQ** while all three consume VSQ-id / `sq_snap` comparisons. Confirmed: `Lemma`/`ring-distance` appear in **only** Block, MergeBuffer, VirtualStoreQueue. In particular `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §2 stores `sq_snap`/`block_ref` and §3.2 compares them with **no qualification** — but §20-L253 *withdrew* the bare free-rule assumption ("a store can commit and fully drain while a younger load still holds its id"). Without the enumeration + Lemma R/Lemma V (and the honest "`< VSQSize/2` remains an assert, residual at VSQ §8 `[ring-distance-sizing]`") an implementer has no basis for the aliasing-soundness claim the wakes rest on. **Fix:** land the enumeration + both lemmas (or an explicit delegation line to VSQ §8) in LRQ §0/§2 and Parent §2/§3.4 and PSQ §1/§5.
- **[HIGH] VectorLSQ carries neither §14-G-1's third RAW-check-complete fire site nor the squash-granularity correction.** `epoch` has **0 occurrences** in `LSQv2_VectorLSQ_SubBlock_Spec.md`, so the once-per-`(cflow, epoch)` deferred-fire consequence is nowhere stated at its named home (VectorLSQ §1.1). Additionally §0's first bullet still reads "**Squash/redirect is uop-granular**" (L16), contradicting §20 G-38 (boundary is a **ROB slot / instruction-granular**) and the *same file's* §1.1/§3.5/§4/§6. **Fix:** add the G-1 load-side consequence at §1.1; strike the "uop-granular" clause.
- **[HIGH] Parent W-census has no `write_data` row** (seam matrix). `LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2b's W-table is declared EXHAUSTIVE (28 rows) but contains **no StoreUnit→PSQ `write_data` edge**, while `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §1.1 declares the callee with caller "(W2/W4)". This is precisely the Gate-2 / G-47 seam class the ADR's own §20 closing note makes blocking. (The sibling review's A-4 is a second instance of the same class: `kill_real_complete` has a producer and identity but no routing row.) **Fix:** add `write_data` to the W4 row (or a W4c) with the per-cflow signature, and reconcile the 28-row count; add the `kill_real_complete` route.
- **[MED] Five rulings that name Block as a home are not stated there.** §20-L251 (LRQ `scheduled` set-at-generation/clear-at-s3), §20-L248 (`entries[i].fault` keep + producer), §20-L237 (`mdp_wakeup`→`vsq_ids`), §18-`accept_vec_uop` (local-port-name vs W-row-route-name are different namespaces — a *set-wide convention* ruling), and §14-G-4 (RAR-registration lifetime ownership). Some are awareness-only, but the two convention rulings (naming-namespace, `vsq_ids`) set cross-file spelling and should live at the hub. Related: `LSQv2_Block_Spec.md:797` asserts "G-4 RAR lifetime … no Block-side site," contradicting the ADR's own `Block §2/§3.1` home — either the census claim or the ADR `Homes:` is stale.
- **[MED] Two LSQ-side conventions ruled by ADR §18 are absent from Parent** even though ADR L208/L210 name Parent as the home: `VEC_LFST_ENABLE` bit-9 static-config read (0 hits in Parent) and the "port name ≠ W-row route name" convention (0 hits). Add the §1.2a config-read row and a two-line §1.2b preamble.
- **[MED] VectorLSQ and MergeBuffer have the largest PARTIAL/MISSING ratio** (54% / 70% fully satisfied). MergeBuffer's 8 MISSING are carrier rulings (§14-G-12, R3AMD, §18 naming, M4/M6, G-5/G-17/G-33) — its *owned* mechanisms (G-35/G-43/G-48/G-42) are correctly landed; these are trim-to-pointer or add-one-line items.
- **[MED] LoadUnit / LRQ / RAR carry VAGUE-REF rows** (LoadUnit 6, LRQ 9, RAW 3): the operative rule lives in the ADR and the home cites the id. Per ADR §20's own "delivery unit" note a home must carry the rule, not the pointer. These are the cheapest self-containment wins.
- **[MED] StoreUnit has 8 index rows with zero local text** (g-9, M2 `reserve_credits`, G-17/G-15, L237, G-3, G-2-drained, G-22 W19) and its §7 "no-site" census omits them — triage each into "correctly absent (superseded)" vs "genuinely owed."

### 2.2 What fidelity looked like where it is *exemplary*

`cflow_hint := lrq_idx` (G-41) and the G-16 echo-hold lifetime are fully and correctly applied across LoadUnit, LRQ, PSQ, StoreUnit and the TB. The `scheduled`-at-generation law (F-04) is exemplary across LRQ §0/§2/§3.1/§3.3/§4/§6/§7. The G-33 `LQIdW` width ruling lands cleanly at every home it is owed. Supersession markers (G-10→R1, G-13→R4, g-V6→G-49, G-4→G-38) are correctly applied. The participation formula agrees at all 5 sites. This set's tombstone discipline is its strongest feature.

---

## 3. Q2 — Coherence, consistency, self-containment, clarity

### 3.1 Cross-home contradictions (must resolve before implementation)

- **[HIGH] B1 — the G-4/G-38/G-42 squash-key carve-out is worded three incompatible ways; the landed LRQ kills by a fourth form.** The ruling §20 G-38 retired `(rob_idx,uop_idx)` as the **squash-boundary key** but kept G-4's per-cflow **identity** for the kill filter. The files disagree on *where the identity survives*:
  - `VLQ:110` and `VLQ:200`: "G-4's pair key is retired **there too**" for the LRQ kill filter;
  - `VLQ:185`, `RAR:29/71/102`, `RAW:31/103`: "G-4's surviving-siblings claim **stands only for the LRQ kill filter's per-cflow identity**";
  - **landed `LRQ §3.5`** actually kills by `is_not_before(uop.lq_idx, lq_snap)` — a **range**, not a pair;
  - **ADR L325** sides with RAR/RAW ("it stands for the LRQ kill filter's per-cflow identity") — which contradicts the landed LRQ range form.
  These cannot all be implemented. **This is an architect decision, not a mechanical fix** (see §6). Likely resolution: the operative survivor of G-4's identity is the **LoadUnit pass/coalesce identity** (`LoadUnit §1.1 uop_id=(entry_id,uop_idx)`), the LRQ boundary is a range (G-38), and ADR L325's "LRQ kill filter" phrase needs correcting — but the family must agree.
- **[MED] `sta_done` storage location diverges.** Parent §3.4 says "set by the PSQ **on the VSQ entry**"; PSQ §2 says it is a PSQ per-`vsq_id` record (and omits it from the §2 state enumeration). Same signal, two owners.
- **[MED] VSQ §1.1 calls `write_addr` a "slot-list convention" that StoreUnit explicitly strikes** (per-cflow, one slot per call — M6). Direct cross-home disagreement on the same port's shape.
- **[MED] G-44 / I11 residue.** LoadUnit §5 still carries the struck "No MMIO ordering (I11)" half, and §3.1a #4 states re-write "value-identically" as a live property, whereas §20 G-43 rules value-equality a **cacheable-scoped TEST obligation** (the structural check alone is live).
- **[MED] G-49 residue in the TB.** `TB:70`/`TB:166` keep the "vstart_resume writes no destination value / is a *different* case from zero-participation" wording that §20 G-49 strikes (MB §3.1 #1 and the TB's own §6:161 carry the corrected "same case"). The TB contradicts itself.

### 3.2 Self-containment

- **[HIGH] MergeBuffer admission gate is unevaluable in-file.** `ls_insts_free` gates load admission 3× but `LsInstEntries` and its default `ceil((VectorLsIqSize + NSQSize)/2)` never appear; `VectorLsIqSize` is defined only in the IQ spec. An implementer cannot close the gate from MB alone. (The sibling review's A-3 is a second instance — VLQ `dst_initialised` is declared but its carrying port "does not exist yet," while the file's §8 claims "no open item remains.")
- **[MED] VAGUE-REF hotspots** — LRQ (9), LoadUnit (6), RAW/VLQ (3+1) — restate ruling ids without the operative rule; see §2.1.
- **[MED] PSQ epoch self-containment gap (HIGH in the parent-psq pass).** §20-G-30/G-20's re-issue epoch says it is "this structure's own stamp" but PSQ stores no epoch FF and the parent level is LRQ-tag-only (g-P10) — the source of the stamp is undefined in-set.

### 3.3 The recurring "registry-denial" class

Several homes' §7/§8 registers claim "nothing open / all RULED" while the ruling set or the sibling section contradicts them: Block `:797` no-site census; LoadUnit §8; **`TB:25` keeps `LMUL × (nf+1) ≤ 8` as a deliberately *FLAGGED* architect item while `TB:187` states "No flag in this file is open."** This is exactly the defect ADR §19/§20 was repeatedly raised to eliminate, and it recurs — worth a single mechanical sweep (the ADR's own Gate 1 `open_flag_census.py`). Note: this is **labelled tension, not necessarily an open spec bug** — LMUL is a decoder contract genuinely homed at Block §2.1; the fix is to say so at `TB:187` (a "not owned by this file" clause), not to re-open a mechanism.

### 3.4 Naming / label coherence (LOW–MED)

- `PSQ §3.8` header says "**four** ordering frontiers"; Parent §3.4 mandates "**five**" and warns "a reader who finds 'four' anywhere has a stale copy." PSQ does enumerate `data_ready` below, so this is a **stale label**, not a rule conflict — but it is precisely the smell Parent flags. Re-title.
- Wording drift on the §20 G-27 admission conjunction: PSQ "credits ≥ nsLsElem" vs Parent "avail ≥ nsLsElem"; Parent §6 "NSQ-free" vs normative "NSQ-slot-free".
- `squashed_num` vs `squashed_sq_idx`, and `data_ready` vs retired `st_data_ready_vec` — seams are documented in-file but should be renamed as a pair.

### 3.5 Index-side defect (not a spec defect)

- The `Homes:` clause of §13-R5 (load RAW visibility) names **`LSQv2_VirtualLoadQueue`** for a rule that is **LoadQueueRAW's** mechanism; RAR/RAW/LQSupport correctly state the rule and VLQ is likely not-a-dependent (grep: VLQ has 0 of `visibility_frontier`/`check-complete`/`sta_done`). The `Homes:` clause should name RAW. Fix the ADR row, not the spec.

---

## 4. Q3 — Duplication and redundancy (cross-file)

**Bottom line: the home-partition discipline is sound** — `is_before/is_not_before` predicates (`Block §0` sole-law, consumers cite-only), `link_head`(VSQ)/`link_next`(PSQ) split, xlate_epoch issue/store split, and StoreSet/MDP all show the *model* behaviour (one owner + clean cross-point). The genuine-duplication risk is concentrated where one **rationale paragraph** was landed into **Block §0, the producing child, AND Parent §3.x simultaneously.**

### 4.1 Genuine duplication — recommend collapsing to one normative home + pointers

- **[HIGH] C4 — five-frontier definitions + `sta_done`/placeholder/`psLsElem=0` rationale re-derived near-verbatim in three hubs** (Block §0 line 49 · PSQ §3.8 · Parent §3.4); the G-12 zero-participation reading is stated in full **three times**. Canonical → **PSQ §3.8** (the frontier producer); Parent §3.4 → consumer table only; Block §0 → vocabulary gloss + pointer. (Keep predicate law at Block §0, which is correctly sole-homed.)
- **[HIGH] C1a — credit accounting: the 4-mutator list + `psLsElem_latched − k` cancel-residual conservation is spelled out fully in Block §2.6, Block §0, AND PSQ §3.0** (three copies). Canonical → **PSQ §3.0** (owns the `free_credits` FF); Block keeps only the sizing equations + a one-line owner gloss.
- **[MED] C6 — the `[vstart,min(vl,vl_eff)) ∩ mask ∩ [uop-range]` participation formula + G-13 clause appears verbatim in ~7 homes** (Block §0, LoadUnit/StoreUnit/VLQ §3.1a, MergeBuffer §2, VectorLSQ). This is the highest-churn restatement in the set and has **already drifted** in VectorLSQ. Single canonical formula (Block §0 `vl_eff` row as definition; MergeBuffer §2 as the completion norm); others cite. Drift seam: the third (uop-range) term MUST match everywhere or cflow-count diverges from completion-count.
- **[MED] C1b — admission conjunction + the `{16,2,2,2}` worked example repeat across Block I1/§0 and Parent §3.1/§3.6.** Canonical → Parent §3.1 #2.
- **[MED] C10 — Block §0 ORB row re-derives PSQ §3.6's STANDING/ATOMIC rule *and* its circular-escape proof verbatim.** Canonical → PSQ §3.6.
- **[MED] C7 — the "retire ⇔ executed ∧ cflow-resident ∧ check-complete (+ `sta_done`)" gate is spelled 4×** (Block I4, Parent §3.3, VSQ §3.2, PSQ §3.4). Canonical → VSQ §3.2.
- **[MED-LOW] C3 — the load-side G-16 slot-hold rationale is near-duplicated LoadUnit↔LRQ**; store- vs load-side are correctly separate. Trim LoadUnit's restatement to a pointer to LRQ §3.5.

### 4.2 Not duplication (verified clean — leave as-is)

C2b (link list head/successor), C5 (write_addr callee-authoritative), C8 (aq/rl/FENCE — the cheap one-liner restatement is benign orientation), C9 (xlate_epoch), C11 (StoreSet/MDP). These are the templates the 4.1 items should be edited toward.

### 4.3 File-merge candidates — recommendation: **no physical merges**; extract shared laws instead

- **RAR + RAW** (strongest case): the two are flavours of the same load-side CAM check and independently restate the `block_ref` liveness gate + intra-uop guard (6× across 6 homes). **Do NOT merge the files** — the ADR deliberately keeps `flushAfter`-strictly-younger (RAR) vs nuke-inclusive (RAW) as a correctness boundary (Block I14). **Instead extract the shared liveness/intra-uop laws to one cited home** (LQSupport or Block §0 predicate area) and point RAR/RAW/LRQ/LoadUnit/VSQ at it. Kills 6 copies, preserves the boundary.
- **VLQ + LRQ**: the G-48 hold is "two structures, one condition"; keep both files (per-uop ledger vs per-cflow physical is deliberate, §6a), but cite the `lq_idx`-hold + `LQIdW` compare law from one home.
- **MergeBuffer + VectorLSQ**: keep separate; fix via the C6 pointer.
- **LQSupport + TestbenchInjection**: do NOT merge (shared primitive vs harness contract; no rule overlap).

### 4.4 Redundant *functionality* — all justified in place
MB `done`/`complete_pending` (candidate-vs-fired), LRQ `scheduled`/`pass_in_flight` (birth-vs-reselection writer pair — this is what makes the H13 kill split disjoint), `mdp_wakeup` fast-path + frontier poll (belt-and-suspenders). No unjustified duplicate mechanism found.

---

## 5. Positive findings

- **Zero architecture-level contradictions.** No ruling changes the mechanism; every reviewed producer→consumer pair co-occurs except the two named seam gaps (write_data, kill_real_complete).
- **Supersession/tombstone discipline is exemplary** (G-10→R1, G-13→R4, g-V6→G-49, G-4→G-38, §15 R4 UQ deletion) and consistently applied; the ADR even self-corrects its own phantom pointers and an overclaim.
- **The clearest wins are already fully landed** at first pass: TB §1.1a credit-owner boundary, LQSupport free-list primitive, the `cflow_hint`/G-16/G-48 identity-hold chain, and the G-33 width law.

---

## 6. Items requiring architect / user decision (STOP-on-spec-gap)

Per the pyo3-debug STOP rule, these are not mechanical:
1. **B1 (squash-key carve-out).** Which statement governs — the landed LRQ **range** kill, or the ADR/RAR/RAW "identity **stands for the LRQ kill filter**"? The answer sets the wording for RAR, RAW, VLQ, LRQ, LoadUnit **and** ADR L325. Recommended: boundary = instruction-granular range (G-38); per-cflow identity survives only as the LoadUnit pass/coalesce identity; correct ADR L325's "LRQ kill filter" phrase.
2. **`VEC_LFST_ENABLE` bit-9 read home.** Is Parent §1.2a really the LSQ-side read home (ADR L208), or does the CSR/config block own it and Parent only consumes? Determines whether the Parent row is MISSING or the index over-homed.
3. **`LsInstEntries` default home.** MB needs the value evaluable — is Block §2 the single width home that MB cites, or must MB restate the default? (Follows whichever single-source-of-widths convention the set has adopted.)
4. **`write_data` seam (and `kill_real_complete`).** Confirm these are genuinely un-routed at Parent (Gate-2 seam class) vs the sibling review's "tool false positive" reading. Recommended resolution: fix `wrow_census.py` calibration first (it currently mis-parses `\|` and interior `/`/`.` tokens), then re-check the seam matrix before adding rows.

---

## 7. Claims tested and REJECTED (recorded for honesty)

Verified against HEAD; these reviewer claims do **not** hold and must not be actioned:
1. **"DTLBProbeCL E2 addendum was never written."** REFUTED — `block_spec_cl/DTLBProbeCL_SubBlock_Spec.md` carries `memory_type` (19), `tlb_hint` (34), `epoch` (31), `atom_w` (7). LoadUnit §8's "no open item" is defensible on this ground; only the G-7/G-8 external-owner batches remain, and those are out-of-set items tracked in `status.md`, not LSQv2 spec gaps.
2. **"TB §8 falsely denies a live `LMUL × (nf+1) ≤ 8` flag."** OVERSTATED — the LMUL item is *deliberately* presented as a cross-file architect note at TB:25 and is homed at Block §2.1 / VectorLSQ; TB §8 speaks only to *its own* flags. This is a wording-clarity nit (§3.3), not a registry-denial defect. (The genuinely-struck redirect item **is** correctly marked CLOSED.)
3. **Block §8:797 RAR-lifetime "no Block-side site" as a HIGH defect.** PARTIAL — the lifetime-ownership law is genuinely RAR-owned; §8 is only a traceability contradiction against the ADR's `Block §2/§3.1` home, which is itself arguable. Held at MED in §2.1.
4. **RAR §3.3 "logically dead at its release's mark" as a fatal R3 F-06 regression.** OVERSTATED — RAR §3.4's "must stay matchable" applies to **released** entries (which remain allocated and matchable), whereas the §3.3 death is specifically for the **squash-mark** arm; the two arms are distinct. Not a contradiction; the real B4 issue is that VLQ and RAR/RAW disagree on the *squash-key mechanism* (that is B1). Dropped from HIGH to a note folded into B1.

---

## 8. Reconciliation with the contemporaneous sibling review

A second independent review of the same scope/HEAD exists at `review_2026-10-14-lsqv2-spec-adr0043-comprehensive-review.md` (read only after this analysis was complete). Cross-reference:

- **Independent agreement** (raises confidence): frontier-rationale triplication C4; credit-derivation triplication C1a; participation-formula duplication; `data_ready` four-vs-five label collision; "single normative home + citation" as the dedup method; the registry/recency staleness theme; and the ADR §14 R4 ring-distance residual being an *assert with a named gap*, not a theorem.
- **This review adds** (not in the sibling): the verified **M1 `sta_done` gaps in RAW and StoreSetCL** (§2.1), the **B1 squash-key family contradiction** (§3.1), the **§18 VEC_LFST_ENABLE/namespace conventions missing from Parent** (§2.1), the **`LsInstEntries` self-containment gap in MergeBuffer** (§3.2), the **`write_data` Parent seam** (§2.1, sibling A-4 is the same class as its kill_real_complete), the **VectorLSQ `epoch`=0 / G-1 gap** (§2.1), the §13-R5 index-homing defect (§3.5), and the per-file MISSING-vs-superseded triage rule (§1).
- **The sibling adds** (confirmed real by their re-runs; recommend the reader read both): **Gate 2 is RED at HEAD** (`wrow_census.py` exit 1 — the ADR's own §20 closing note makes all four gates the precondition for any "closed" claim; this is the top action and is why this review also says "not certifiable as closed"); **`2·VLQSize` is arithmetically false** (`LQIdW=IdxW(120)+2 ⇒ 2^(m-1)=256 ≠ 240`); `ADR §2.3` is phantom (no §2.3 exists) yet cited at 8 sites; `lq_snap` normative but undefined in Block §0; ADR Status line undercounts G-40→G-49 and carries a stale 4/20 ORB minimal-tier.
- **Where the two differ:** the sibling treats most MISSING-type items as largely index/tool noise and leans on the mechanical gates; this review triages each against grep and keeps the verified ones (sta_done, Lemma R/V, epoch) as real spec gaps. Both reject the "Gate 2 counts are stale" and "DTLBProbeCL addendum missing" claims.

**Net:** read this report for the **cross-home coherence + fidelity residuals**; read the sibling for the **mechanical-gate baseline**. The combined "must-clear-before-Batch-1" set is: sibling's Gate-2-red + `2·VLQSize` + `dst_initialised`, plus this review's B1 family adjudication + M1 `sta_done` + Lemma R/V + Parent `write_data` seam.

---

## 9. Consolidated per-file defect counts (verified, after §7 rejections)

| File | genuine fidelity defects (verified) | quality findings |
|---|---|---|
| LSQv2_Block_Spec.md | M2/M4/L248/L237/L251 partial-or-absent (MED) | I19 ring-distance over-claimed as "derived" (MED) |
| LSQv2_PhysicalStoreQueue_SubBlock_Spec.md | L253 lemmas absent (HIGH); epoch-stamp source undefined (MED) | sta_done storage divergence (MED); four-frontier label (LOW) |
| LSQv2_LSQParentCL_SubBlock_Spec.md | g-9 VEC_LFST_ENABLE + accept_vec_uop absent; write_data seam; L253 absent (HIGH×3, MED) | skip-term×5, vacuity×6 duplication (MED) |
| LSQv2_VirtualStoreQueue_SubBlock_Spec.md | sta_done present (OK); M4/L233/accept_vec_uop absent (MED) | vsq_ids spelling (LOW) |
| LSQv2_StoreUnit_SubBlock_Spec.md | 8 index rows absent, triage MISSING-vs-superseded (MED; NOT the G-4 row — that is superseded) | M1 vacuity duplication (MED) |
| LSQv2_StoreSetCL_SubBlock_Spec.md | M1 sta_done absent (HIGH) | §0 vs §7/§8 numeric restatement (MED) |
| LSQv2_LoadUnit_SubBlock_Spec.md | G-43 re-write + G-44 I11 residue (MED, verify) | G-7/G-8 external-owner — out-of-set |
| LSQv2_LoadQueueReplay_SubBlock_Spec.md | L253/R4 no-alias absent (HIGH); G-35 scatter residue ×3 (MED) | 14× nuke-law duplication (MED) |
| LSQv2_LoadQueueRAW_SubBlock_Spec.md | M1 sta_done absent (HIGH) | awareness-only rows (LOW) |
| LSQv2_VirtualLoadQueue_SubBlock_Spec.md | (G-4 "CONTRADICTS" — see §7: not a regression) | dst_initialised unwired (sibling A-3) |
| LSQv2_LoadQueueRAR_SubBlock_Spec.md | awareness-only rows (LOW/MED) | — |
| LSQv2_VectorLSQ_SubBlock_Spec.md | §0 "uop-granular" contradiction (HIGH); G-1/epoch absent (HIGH) | G-13/§5.1 restated against own no-dup rule (MED) |
| LSQv2_MergeBuffer_SubBlock_Spec.md | LsInstEntries absent → gate unevaluable (HIGH) | carrier rows absent (LOW) |
| LSQv2_TestbenchInjection_Spec.md | fidelity 5/5 OK | G-49 vstart_resume residue (MED) |
| LSQv2_LQSupport_SubBlock_Spec.md | clean | — |

---

## 10. Prioritized recommended actions

Ordered by blast-radius; none re-opens a settled mechanism.

**P0 — mechanical gate baseline (must clear before any "closed" claim):**
1. Re-run the ADR §20 four gates at HEAD; **fix Gate 2 (`wrow_census.py`) calibration** (the `\|`-in-cell parse, the interior-`/`-drop, and the Port-cell/`Signal|Width|Description` blind spots) and re-rule acceptance as `unresolved = 0 over resolvable rows`. Do not certify Batch-1 on a red Gate 2.
2. `2·VLQSize` → `2^(IdxW(VLQSize)+1)`; delete "= 2·VLQSize" on the **load side** only (store side is correct because VSQSize=128 is a power of two).
3. `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` `dst_initialised`: declare the MB→VLQ set edge + W-row **or** delete the field and name the MB bitmap as the sole first-arrival detector; fix §8 "no open item".

**P1 — cross-home coherence (architect adjudication, §6):**
4. **B1 squash-key** — settle the range-vs-identity wording across RAR/RAW/VLQ/LRQ/LoadUnit and ADR L325 together.
5. **M1 `sta_done`** — add the conjunct to RAW §0/§1.4/§3.1/§3.2 and StoreSetCL §3.5; reconcile Parent-vs-PSQ storage of `sta_done`.
6. **Ring-distance / Lemma R·V** — land the enumeration + lemmas (or an explicit delegation to VSQ §8) in LRQ §0/§2, Parent §2/§3.4, PSQ §1/§5; correct Block §0 I19's "derived" over-claim.
7. **VectorLSQ §0 "uop-granular"** — strike to instruction-granular; **add G-1 epoch fire**; **fix TB G-49 vstart_resume residue**; reconcile VSQ-vs-StoreUnit write_addr "slot-list vs per-cflow"; resolve the LRQ gather→scatter "scatter into slot" residue to the G-35 partial-write form.
8. **Parent `write_data` seam + `kill_real_complete` route** (after Gate-2 recalibration confirms they are real, not tool noise).

**P2 — fidelity at the named homes:**
9. **Parent §18** — add VEC_LFST_ENABLE config-read row (§1.2a) + the port-name/W-row-namespace convention preamble (§1.2b).
10. **Block §2.1/§2.2/§2.6** — state M2/M4; L248 fault-keep+producer; L237 vsq_ids naming; correct the :797 RAR-lifetime census claim.
11. **MergeBuffer §1.0** — add the `LsInstEntries` default (cite Block §2 as the single width source).
12. Triage StoreUnit's 8 zero-text index rows into "correctly superseded (mark the index)" vs "owed (add a line)"; fix the ADR/index G-4 row (add the G-38 supersession marker) and the §13-R5 home (→ RAW).

**P3 — dedup + hygiene:**
13. **C4 & C1a canonicalization** — collapse the frontier-rationale (→ PSQ §3.8) and the credit-derivation (→ PSQ §3.0) to one home + pointers.
14. **RAR+RAW shared-law extraction** (no file merge); trim the participation formula to one home with citations (C6/C1b/C10/C7/C3).
15. Label fixes: "four→five frontiers"; add the missing I11 boilerplate; delete the empty stray `block_spec_cl/13 order 5p`.

---

## Appendix A — artifacts produced by this review (all in /tmp, no repo file edited)

- `/tmp/lsqv2-homes-index.md` — the derived ADR 0043→LSQv2 traceability index (126 rulings, 704 home assignments, alias table, §1–§11 home map, NOT-dependent carve-outs, parsing gaps). **This is a derived artifact and carries no supersession markers** — treat its MISSING-type rows per the §1 triage rule (verified stale example: the §20 G-4→StoreUnit row, superseded by G-38).
- `/tmp/review-block.md`, `/tmp/review-parent-psq.md`, `/tmp/review-store.md`, `/tmp/review-load-exec.md`, `/tmp/review-load-support.md`, `/tmp/review-vec-mb-tb.md`, `/tmp/review-duplication.md` — the full per-home finding sheets (schema: `HOME | RULE_ID | DIM | SEV | VERDICT | file:line | EVIDENCE | RECOMMENDED_FIX`).

## Appendix B — limitations

- No test was run and no RTL/CL model was checked — this is a **specification**-fidelity review. The set has no `LSQv2_*` test directories yet (expected pre-implementation); Block §0 I8 correctly marks itself PENDING F-56.
- MISSING/CONTRADICTS verdicts derive from the mechanical index; §7 records the 4 reviewer claims that failed re-verification, and §1 records why the raw MISSING column is an upper bound. Where this review and the sibling differ (§8), both readings are surfaced rather than averaged.
