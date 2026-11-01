# LSQv2 Spec Set — Independent Consolidated Review (main agent)

**Date:** 2026-11-01
**Scope:** the 15-file LSQv2 spec set under `src/cpu/pyo3/docs/block_spec_cl/`
(`LSQv2_Block_Spec.md` + 13 sub-block specs + `LSQv2_TestbenchInjection_Spec.md`),
provided as the current `HEAD` text.
**Method:** full read of every file, in the main agent, no sub-agents, no reads of other
reviewers' reports (`docs/reviews/` was not opened). ADRs 0043/0044 were used only
as cited-by-name authority, not read in full; every finding below is grounded in the
text of the 15 files themselves.
**Skill:** conducted under `pyo3-debug` discipline (spec-first; findings reported up as
flagged observations, no code or spec edits made).

---

## 1. Executive summary

| Question | Verdict |
|---|---|
| Is the set **internally consistent**? | Yes at the level the set itself polices with its census tools; **one concrete factual self-inconsistency found** (the W-row census count, §3.2.1) and **one normative contradiction between three files** (the `uop_drained` transport form, §3.2.2). Elsewhere, cross-file statements that look divergent are explicitly reconciled by dated amendments — the reconciliation apparatus is heavy but actually works. |
| Is it **clear**? | Mixed. Mechanisms are unambiguous; **readability is the cost**. Roughly a third of the text is strike-through adjudication history, and several load-bearing rules are restated in 4–10 files despite the set's own "cited, not restated" single-home discipline (§3.3). |
| Is it **self-contained**? | Mostly yes (mechanisms + arithmetic are stated), **with nine identified holes**: an unproven NSQ depth (no number anywhere), an unproven replay/search liveness proof (explicitly admitted), two assumed port bounds flagged by the set itself, and one TBD parameter (`W = iq_completion_port_width`). See §2 and §4.4. |
| Is it **logically coherent**? | The five-frontier / `sta_done` / settled-escape machinery is argued with real proofs (the vacuity argument for M1, the C-E37 full-arrival count, Lemma R/V, the FREE-follows-RETIRE three-point argument) and the arithmetic (credit conservation with the G-1 residual, split law `psLsElem ≤ nsLsElem`) is careful and, as far as checkable from text, sound. The **one genuinely unproven corner** is the ADR 0044 replacement for the ORB exchange — the set admits this itself and should be treated as the top open item (§4.1). |
| **Duplication / near-duplicate functionality**? | Several: (a) `retire_ready` vs `visibility` — **admittedly extensionally identical folds, published as two pointers** (§3.1); (b) the zero-participation carve-out restated in ~10 files; (c) the `sq_snap` liveness-gate exemption restated in ~8; (d) `uop_id` vs `(rob_idx, uopIdx)` re-explained ~10 times; (e) the LoadUnit generation gate vs the LRQ wake table share one condition set duplicated in both files; (f) the EORN/IORN/ORBSize triple naming for approximately one quantity; (g) four different "epoch" tokens. Concretisation candidates in §3. |
| **Architecture sound**? | The XiangShan-derived sub-queue architecture (virtual ledger / physical cflow body / replay queue / RAR / RAW / MDP) is sound and the virtual-store / physical-split with credit metering removes the v1 position-identity defect cleanly. The **functional correctness of the store-visible path (forwarding, RAW nuke, drain) is coherently specified**. Two architecture-level concerns survive: the undischarged replay liveness proof (§4.1) and the conditional ownership split of the `mark_store_addr_ready` "completing landing" duty across StoreUnit/StoreSet/PSQ (§4.6). One potential port-discipline violation (per-cflow `write_data` chain iteration vs I5, §4.7). |

Overall: **the set is in materially better shape than its raw size suggests; the residual
risks are now concentrated in a small number of named places**, most of which the set
itself already registers as owed — the review's added value is to prioritise them and to
name the duplication/margin clusters that the set's own single-home doctrine is not yet
enforcing.

---

## 2. Self-containedness: the stated holding vs what is actually closed

The Block spec claims (`LSQv2_Block_Spec.md` header): *"Self-contained: every rule needed
to implement this block is stated here or in one of the 14 sub-block / injection specs it
maps (§4); a reader needs no v1 spec and no XiangShan source."*

Findings, worst-first:

| # | Item | Where | Severity |
|---|---|---|---|
| 2.1 | **`NSQSize` — no normative value or formula exists anywhere.** ADR 0044 struck `NSQSize = MaxFlowNum` as the all-store depth and left it a "re-derived parameter"; Parent §3.6 rule 4 says "no number may be cited as the all-store depth until the re-derivation lands"; Block §2.2 tier table says "parameter (re-derived)"; the §2.4 minimal config lists `NSQSize` = **parameter**. **The set's own I2 law ("every constant is indicated by §2; no spec or code has a bare numeric capacity") is currently unsatisfiable for this structure.** Re-derivation is registered as owed in at least four files but no single home carries a formula or even the bound it must satisfy (e.g. that a parked maximal uop takes a slot at park and holds it until the commit pointer passes — the depth must at least cover in-flight parked stores between dispatch and `psq_cmt_ptr`). | Parent §8 / Parent §3.6 #4 / Block §2.2 / Block §2.4 | **HIGH** (sizing gap with a live test obligation referencing the un-it-landed value) |
| 2.2 | **The replay/search liveness proof is admitted undischarged.** PSQ §3.6's deletion record: *"The former §20 G-25 head-advance proof does not transfer … and no replacement proof is asserted here."* VSQ §0 R1-AMENDED (d) struck the ORB liveness chain and replaced it with the "waiting dissolution + replay/search" argument stated as **stated-not-proved**. The set everywhere asserts the amended R1 retire gate is satisfiable *because* "the head case dissolves by waiting" — but after a replay-free the gated store's credits come back only when either (i) drain of already-retired entries frees them, or (ii) the search's victim replay-free frees them — and there is no monotone measure showing this converges (see §4.1). | PSQ §3.6, VSQ §0, Parent §3.4 | **HIGH** |
| 2.3 | **Two port bounds are flagged by the set itself as assumed, with no derivation.** MergeBuffer §1.1's `cflow_return_beat`/`cflow_return_fault` bound: *"≤ `LoadPorts` vector cflows **(assumed — no in-set derivation located for this bound; architect to confirm/derive)**"* is attached to **both** rows. This is exactly the class of defect the set's own reviewers (the census apparatus) are meant to catch; it survived to HEAD. | MergeBuffer §1.1 (×2 rows) | **MEDIUM** |
| 2.4 | **`fu_real_complete`'s consolidated port shape carries `W = iq_completion_port_width, parameter, value TBD`** with no Block §2 row supplying the value. Under the set's own I2/I8 framing, "TBD" parameters are expected to be replaced with a stated value before the block is implementable; the census claims "zero unregistered flags" while this TBD is present without a `[g-*]` registration. | Block §3.1 `fu_real_complete` row | **MEDIUM** |
| 2.5 | **The DTLBPorts=7 derivation rests on a claim (that the load side's contribution is `LoadPorts` including vector s0b) that the spec asserts but does not prove** (it says "s0b is a phase of a load pass on a `LoadPorts` instance"). The claim is plausible under C-A14's s0a/s0b split (s0b is one pipeline stage consuming one lane), but no census row or bound table states it machine-checkably. | Block §2.3 `DTLBPorts` derivation | LOW |
| 2.6 | **`self-containedness` of mechanism *rationales* (not mechanisms) still reaches out to ADRs**: the split-law equality `cflows-per-(uop,line) == max bank multiplicity` is stated in Block §7 as an obligation with its proof *owed in an adversarial test*, but the derivation from the bank geometry (`BankAddrW` bits per byte, one byte per bank per beat) is not written in the set; the reader of Block alone has the invariant, not its proof sketch. Same for the ADR 0044 NSQ redesign's own *mechanism* (park/release/replay) which is spread across Block §3.6/Parent §3.6/PSQ §3.1 with the **authoritative** decision-letter text (ADR 0044 Decisions 1–2, Q3/Q5/Q6/Q10/Q14/Q19) referenced by decision number from at least three files but not restated. | Block §7 MC-9 bullet; PSQ §2/§3.0/§3.1; Parent §3.4/§3.6 | LOW-to-MEDIUM — the authority-order line (plan-set R9 > spec-set S3 > block > sub-block, ADR 0043 supersedes plan-set vector sections) is stated, but it is *not* true that "no ADR need be read". |
| 2.7 | Acknowledged-and-closed, not defects: `ElemIdxW` reserved-but-unconsumed, `l1_data` reserved field (C-C09/C-I12 disposition), `is_resp` on `snoop_inv` informational, `boundary_pos=None` on the frozen `ic_squash` vestigial (C-B04). These are declared as such; not counted against self-containedness but listed under §3.4 (dead-weight). |

**Verdict on self-containedness:** the *interfaces and arithmetic* are stated in-set; the
*normative constants* are incomplete (2.1, 2.4) and two *proofs* (2.2, and 4.1's NSQ replay
liveness) are owed. The claim as written is **partially overstated** and a fresh reader
who "needs no ADR" will not be able to evaluate NSQ depth or the replay/search algorithm.

---

## 3. Consistency, clarity, and duplication

### 3.1 Duplicated / near-duplicate specification that the set itself has to keep in sync

These are the highest-value merges the review identifies. The set's own doctrine
(`Set / cleared by` column heads; "cited, not restated"; canonical-spelling sweeps (d);
the "one width home") is sound and mostly realized — the clusters below are the places
where the doctrine is *declared but not practiced*.

#### 3.1.1 (REDUNDANT-FOLD) `retire_ready` ≡ `visibility` as published pointers — merge candidate

Parent §3.4 now carries an explicit **"Coincidence stated honestly"** paragraph:

> *"the two folds coincide extensionally — a drained entry passes both (visibility by its
> drain conjunct, retire_ready by settled exclusion) and every live entry reduces both to
> the same condition, so **no entry's pass/hold verdict differs**; the distinction is
> consumer identity and formula presentation, not pointer value."*

The set nevertheless rules: *"Both names stay; the no-dedup warning guards the rows'
distinct documentation ... a reader must not collapse them."* The review's dissent:
**publishing two extensionally identical pointers is a redundant specification, not a
documentation convenience** — a fresh reader who greps the two formulas (Block §0 I17;
PSQ §3.8; Parent §3.4; VSQ §1.2) has to diff four spellings to conclude the values are
the same. A single published pointer (say `retire_ready`) with two named *consumer*
faces and their distinct escape semantics in the prose achieves everything the
"keep both" rule wants, and eliminates four restatements. This is exactly the class the
set's own C-E07 fix (`st_addr_ready` struck for `visibility`'s "subsumption" wording)
already addressed on the `st_addr_ready`/`visibility` pair — the same ruling shape should
be applied here. Recommend: **merge the two published fields into one; keep distinct
documentation rows.**

#### 3.1.2 The zero-participation carve-out is restated ~10 times with *slightly different* wordings

The rule "(with store bytes) = the SETTLED cflow count `psLsElem > 0`; `psLsElem = 0` carves
out" is normatively stated (as near-verbatim restatements with per-file warnings) in:

- Block §0 (the `drained` row, `retire_ready` row, I17, I18);
- Block §3.6 (`data_ready` row's no-barrier clause); Block §6 (§20 G-22 test); Block §8;
- Parent §3.4 (`retire_ready`, `data_ready`) and the `sq_empty`-derivation paragraph;
- PSQ §3.4 (two retire classes), §3.8 (the dedicated "Zero-participation store — the
  `psLsElem = 0` reading" paragraph);
- VSQ §3.2 #1a trigger (b), VSQ §3.2 #1b (vacuous retire), VSQ §3.6 #4;
- StoreUnit §3.1a (the vacuous-completion arm), §3.2 #1a;
- LRQ §3.2's I17 table note; LoadUnit §3.1a; VectorLSQ §2 R2 paragraph;
  TestbenchInjection §0 (R2 store half with its own §20 G-12 block).

Each restatement carries the same "SETTLED is load-bearing and must not be read
backwards" warning, in slightly different phrasing. Divergence risk is real — a
clarifying edit (e.g. one that removed the word "SETTLED" in one file) would silently
re-open the M1 ruled reading. **Recommendation: single home (PSQ §3.8 is already styled
the definition home), the rest as one-line citations; today PSQ §3.8 *is* the home but
every other file that needs the rule also restates it fully "so no reader can take a
different completion instant from the two files" (VSQ's phrasing).** Choose one: either
the single-home doctrine, or the restatement doctrine — not both.

#### 3.1.3 `sq_snap`'s liveness-gate exemption is restated in 8 files

The 2026-10-26 "sq_snap exempt — a frontier bound, not a stored entry id" ruling is
declared at:

RAW §3.2 arm #4 (STRUCK inline), RAW §3.3 #1 (STRUCK inline), LRQ §3.2 (three C_MA/
C_ST/C_RAW column notes), LoadUnit §3.3 (the M-strict form), StoreSet CL §3.1 #3 and
§3.5, RAR §3.3's named-gate list, VSQ §3.3b (the gate's statement home). Each instance
is effectively "the gate applies to X's `block_ref` but NOT to `sq_snap`" — the same
clause in 8 different grammars. Likewise the liveness gate itself ("read the target's
`allocated` bit first; a stale target RESOLVES the dependency") is stated at RAW/LRQ/
Local side/LoadUnit/VSQ/StoreSet with near-identical text. Same **single-home
recommendation** as 3.1.2.

#### 3.1.4 The cflow-era `uop_id` = `(entry_id, uop_idx)` vs architectural `(rob_idx, uopIdx)` distinction

Defined once at Block §0, but *re-derived with rationale* at Block §3.5(a) #3, Block §3.5(d), Parent §1.2a, Parent §1.2b W2, Parent §1.2b W21, PSQ §1 (entry keys), VSQ §1.3, LoadUnit §1.1, VectorLSQ §0/§3, RAR §1.1 payload. This was necessary while the per-uop record still lived in VectorLSQ; **after ADR §20 + SQ-Q19 eliminated that record, the only surviving per-sibling consumers are `vstd[]`, the VSQ's `uop_idx` field, LoadUnit's `state_coalesce` and the `set_store_delivery_done` notification.** The definition could now shrink to one Block-§0 home plus a one-line consumer list — the "POS is not `rob_idx` alone" warning, which was about the *deleted* record, is being carried at ~10 sites for a record that no longer exists.

#### 3.1.5 The per-uop MDP/ordering gate: two near-identical formula sets in two files

The same wake/hold arithmetic (`is_not_before(st_addr_ready, block_ref) ∨ mdp_wakeup-hit ∨ sq_empty` etc.) is stated at:

- **LoadUnit §3.3** (the generation gate for cflow formation): verdicts `C_SO` / `C_ST` (+ the STD gate) / `C_MA` and intentionally **omits** the `mdp_wakeup`/`sq_empty` disjuncts, with an explanatory paragraph.
- **LRQ §3.2** (the wake table for resident waiters): the *full* disjunct form, plus the I17 consumer table, plus the same-cause notes.

LoadUnit's gate-vs-wake difference is *documented as intentional* (different populations), but:
- the `C_MA` "block_ref = the predicted VSQ entry (strict entries: the load's own `sq_snap`)" clause and the liveness-gate are essentially verbatim in both;
- the same document also states the *gate* has "no `mdp_wakeup`/`sq_empty` because the two gates judge different populations — adding wake disjuncts to a generation gate would be a category error, and no pass is wrongly admitted or held by the omission" — accepted and reasonable.

**The risk:** the two sets will drift. The set's own reviewers (P7b/R3 in the pre-Block text) already noted that. **Recommendation: LoadUnit's gate should state only its verdicts and *cite* the wake row for each (that is, `C_MA`'s condition = LRQ §3.2's row minus the two disjuncts, by name), rather than restating the full wake condition.**

#### 3.1.6 The "three epochs" and four epoch-like tokens (clarity, not a defect)

The set uses, without a single consolidated glossary row:
- `epoch` — the DTLB round-trip stamp (ADR §20 G-20);
- `xlate_epoch` — the stored answer-side echo on a PSQ entry;
- `stale_epoch` — the load-side generation tag latched at the TLBI mark;
- `state_tlb_walk_epoch[tid]` — the parent's monotone level;
- plus `EpochW` as a Block §2 width and ADR §20 G-30's "one quantity becomes two" split.

All five are *consistent* (each has its single writer) but they are five spellings of a
shared concept, and the re-arm timing (mark- vs walk-drain-advance) was re-litigated in
four places (Block §3.6, Parent §1.2a/§3.4/§8, LRQ §1.2/§3.2/§3.6, PSQ §3.9, RAW §0). A
single glossary row in Block §0 — "epoch vs epoch-token" table — would cut the restatements.

#### 3.1.7 (REDUNDANT-NAMING) The EORN / IORN / ORBSize triple

ADR 0044 introduced an adaptive over-reserve counter. The set now carries **three names** for related quantities:

- **`ORBSize`** — Block §2's parameter ("over-reserve depth parameter only");
- **`IORN`** — PSQ §3.0, "initialised to `IORN`", defined once as "the allowance value equals the over-reserve depth parameter's value" — **i.e. `IORN == ORBSize`** by the admission threshold's definition;
- **`EORN`** — Parent §3.1 #2 calls it "a separate counter initialised to IORN (the initial over-reserve allowance)"; PSQ §2 also lists `eorn`.

Concrete redundancy/ambiguity found: Parent §3.1 #2 says *"outstanding reservations must stay below `PSQSize + EORN`, equivalently the `free_credits` counter must stay above `IORN − EORN`"*. Substituting `IORN == ORBSize` (per the PSQ's definition) with the reset case `EORN = IORN`, the condition **at reset is `free_credits > 0`, i.e. the over-reserve allowance never binds at reset** — which is the correct behavior but is derived by reading three names together, none of which states the intended relationship explicitly in one place. Also, `IORN` is spelled the same as the "initial over-reserve name" only in ADR-0044's cited decision text, never defined locally at Block §2. **The set's one-width-home doctrine is not applied here.** Recommend: one Block-§2 row for the adaptive over-reserve counter, one formula, one name.

#### 3.1.8 Redundant (near-duplicate) *functionality* flagged, not just text

| # | Redundancy | Status | Action |
|---|---|---|---|
| 3.1.8.1 | The **`retire_ready` ≡ `visibility` fold** (3.1.1) is an admitted functional duplicate of the published *pointer* set. | Set acknowledges the coincidence; keeps both. | Merge (single home + two consumer faces). |
| 3.1.8.2 | **`data_ready` frontier is essentially `visibility`'s data half when the store is not yet `drained`** — the two are deliberately kept separate after `g-L11`; Block §3.6 already includes a "not a substitute for drain" warning and a "not `st_data_ready_vec`" warning; theAlive `data_ready` publication is the fold of the *same* per-entry facts (`dataValid`), which are also the read side of `allValid` (drain eligibility). The functional information `data_ready` publishes is derivable from `allValid ∧ ¬drained` at the same PSQ, i.e., *as a published frontier* it is the same fold the PSQ already produces for drain-eligibility; its only consumer is `C_FF`. **Similarly-similar-to-a-merge candidate**, but the set explicitly calls it not-a-substitute-for-drain and keeps it as a wake datum. Review verdict: a genuine design choice with a documented rationale; the redundancy is real but the consumer logic (the `C_FF` wake must be data- not commit-ordered) justifies keeping. | Accepted-by-ruling; not pressed. | none |
| 3.1.8.3 | **The LoadUnit `state_coalesce` per-uop record and the MergeBuffer slot overlap in the participation / mask / `old_vd` domain.** LoadUnit's coalesce record holds `uop_early_fired` + cflow-set; the MB slot holds `mask[VLEN]`, `old_vd[VLEN]`, `dst_initialised`, `elem_valid[]`, `uop_idx`; the two files' participation formulas are identical (LoadUnit §3.1a #1 vs MB §2 participation rule). **The participation formula is stated twice**, with each file claiming "cited, not restated here" of the other. After C-F03 (LoadUnit routes; MergeBuffer writes), the participation formula's single home should be one of them. | flagged; same as 3.1.2-family. | single home. |
| 3.1.8.4 | `PMA`/`classify` truth table and the PBMT-reserved check exist in Block §5 only (not duplicated); `TestbenchInjection` correctly injects, does not restate the classifier. Fine. | — | none |
| 3.1.8.5 | **The `raw_check_complete` definition, the "three fire sites" text, and the `sta_done` conjunct** appear in full at Block §0/§3.6/§6, PSQ §1.2/§3.4, VSQ §1.2/§3.2 #1b, RAW §0/§1.1/§3.3, StoreUnit §3.2 #1c — each with the `sta_done` guard. Set-wide: ≥6 full restatements + ~5 partial ones. Same single-home recommendation as 3.1.2. | — | single home. |
| 3.1.8.6 | **The `snoop_inv` "release" semantics were re-specified identically in Block §3.2, RAR §0/§1.1/§3.2, Parent §1.2a row, TestbenchInjection §1** — four restatements of one rule ("the line address routes to RAR; RAR sets `released` on the matching hashed key"). The set already has a single-home row for this (`E1`, Block §3.2); the others are restatements. | — | cite-only. |
| 3.1.8.7 | The **`scalar cross-line = 2 cflows`** mechanism is restated in ~8 places (Block §0/§3.4/§6.2, PSQ §0/§1.1/§3.5, StoreUnit §3.2 #1a, VSQ §0, TB §0, Parent §5). Set already has one normative home (PSQ §0/§3.1 + Block §0); TB §0 correctly restates only a *counter assertion*. The duplicated content is the *"no UnalignQueue"* narrative (struck text) — the memorial text ("the UnalignQueue is DELETED") is carried at every one of the 8 sites. **The memorial text adds ~20 lines/file of dead weight** (see 3.3). | — | collapse the memorial text into a single one-line pointer. |

### 3.2 Concrete consistency defects found

#### 3.2.1 The W-row census is internally inconsistent (factual defect, HIGH-confidence)

- Parent §1.2b's row-census paragraph: *"The census is EXHAUSTIVE — the table holds **46** rows ... (32 numbered rows ... plus **W26–W33** ... plus the six suffixed rows)"* — and its delta history later records: 38 → 45 (C-E31) → **46** with "W33" (ADR 0044).
- Parent §6's `test_wrow_census.py` row states: *"the census and the table list the **SAME 47** rows (W1a–W1g, W2–W25 ... plus W26–**W34**, plus W2a, W18a, W18b, W19b, W4a, W4b)"* — that is a list of **47** names (the enumeration in the test counts to 47), while its own §1.2b paragraph says the table holds **46** and only names **W26–W33** in its enumeration, leaving **W34** (replay_free) out of the numbered-row enumeration in that one place.
- Recount from the test's own list: W1a–W1g = 7, W2–W25 = 24 (or 25 if W2/W3/W4/W5/W6a/W6b/W7–W25 are counted), W26–W34 = 9, suffixed six = 6. The enumerated total is **4 + …**; the test's literal name-set clearly contains one more name than the § 1.2b paragraph claims to cover.

**Whatever the intended correct number is, the two counts disagree** and the
`test_wrow_census.py` Row itself says "the census and the table list the **SAME 47** rows
… and **no duplicate W#**," meaning a check that should be a mechanical white-box assert
(on a number) is stated against a number that the very file it lives in just declared
differently. **Action: recount and align §1.2b's preamble ↔ the enumerated 46/47 ↔ the §6
test. HIGH-confidence defect, trivial to fix.**

#### 3.2.2 The `uop_drained` transport form contradicts itself across Block/Parent/VSQ (HIGH-confidence)

- Block §6.2 step 6's 2026-10-19 amendment note: *"(a) `uop_drained` is now the **scalar form** — one call per drain pop, `uop_drained(tid, vsq_id)` (2026-10-26 ruling, six-review U-F03, superseding the 2026-10-19 vec form above: the scalar spelling is the live form, and the PSQ pop rate is the call count per cycle, not a vector width)."*
- Parent §1.2b W20 row: **"`uop_drained(tid, vsq_id)` ... **ONE VEC CALL** per cycle, up to N `vsq_id`s (bound = PSQ pop rate)"** — i.e., the punch card *vector* form, the exact one Block says was superseded.
- VSQ §1.2's `uop_drained` row: same **"ONE VEC CALL per cycle, up to N `vsq_id`s"** — again the vec form.
- Block §0's `uop_drained` (in the §6.2 step 6 bullet): same.
- Block §3.6's "the three triggers" paragraph, Parent §3.4's `retire_ready` settled-escape paragraph — `uop_drained` is called an "event edge" but its Form is only stated in the two places above.

**The Block file says the scalar form is the live one and the vec form is superseded;
the Parent and the VSQ still carry the vec form.** This is a load-bearing transport
mechanism (`free_store` fan-out, retire_frontier settlement) and an implementer who
builds to Parent's W20 row will design a vec-width interface; an implementer who builds
to Block §6.2 will design one call per pop.

**Action: pick one (U-F03 says scalar), and re-skin Parent §1.2b W20 + VSQ §1.2 + Block §6.2
step 6 to agree in wording.** HIGH-confidence cross-file contradiction.

#### 3.2.3 The `sta_done` clear edge has contradicted惰性 phrasing across PSQ/Block (minor, resolved in ADR)

- Block §0's `sta_done` row: **"CLEARED at the ADMISSION edge ... so a recycled VSQ id is born `sta_done = 0` whatever free path its previous occupant took ... **FREE/DEALLOC-clear is REJECTED**"**
- PSQ §2's `sta_done` control row: **"CLEARED at the ADMISSION edge, symmetric with `nsLsElem_resv[(tid, vsq_id)]` latch"** — same, and also **"the cancel path's clear (§3.7) is retained — it only clears earlier"**.
- PSQ §3.7 (redirect_clean): *"clears that uop's `sta_done[(tid, vsq_id)]` record"* at the mark, and says "the credit records are NOT cleared at the mark," but **does not restate that the admission edge is now the canonical clear-or-set edge** — and §3.0's reservation-clear list includes "cleared at the uop's free/dealloc".
The three spellings are reconcilable (admission edge is canonical; the mark-time clear is retained as an *earlier* clear) but the set's own 2026-10-19 amendment (PSQ §2's `addrValid`, `no_valid_translation`, `dataValid`, `canWB`, `in_flight`, `raw_check_settled`, `amo_state` rows) each note **"cleared at §3.1 `write_addr`'s allocation of this slot (ADR §20 G-23 — a recycled slot is born …)"** — i.e. those clears are on the **`write_addr`** allocation edge, not the `reserve_credits` admission edge. That is fine, but it is **the same principle carried as "clear at admission" in one file and "clear at allocation" in another file at the same CSI, without a single statement that both are the same doctrine applied at two kinds of edges.** Recommendation: one line in Block §0 I20 enumerating the three kinds of "admission edge" (VSQ `enq_alloc` carve / PSQ `write_addr` first-call / StoreUnit coalesce-edge) as the same doctrine. MEDIUM-priority polish; not a correctness defect today.

#### 3.2.4 `storeList` sizing statement vs the set's own `one width home` rule (minor)

StoreSetCL §1.2's `state_storeList` row says *"storeList = **`VSQSize`**-sized (one slot per in-flight tracked store uop — the key space is per-uop VSQ ids; **C1-21**)"*, but Block §2's capacity table does **not** have a `storeList` row at all — the constant is stated only in StoreSetCL's own §2, contradicting the set-wide rule "No `LSQv2_*` spec may define a local capacity/width constant; all reference this section" (Block §2 preamble). This is the same shape as the fixed `[g-22]` (four StoreSet sizes were orphaned in the StoreSet file and are now Block §2.2's rows); `storeList` was missed by that same repair. **Action: add a `storeList` row to Block §2.2; change StoreSetCL to cite it.** LOW-to-MEDIUM.

#### 3.2.5 The admission conjunction's `rdy()` reflection vs Parent §3.1 #4's "inserts are admitted only while ... the admission conjunction (above) holds — `rdy()` reflects it" — at Parent §3.1 #4 the Parent says "inserts are admitted only while `state_recovery[tid] is None` AND the admission conjunction (above) holds — `rdy()` reflects it; Dispatch additionally consumes the backward-bus free counts"; but the *load* admission in the same section is `VLQ-free ∧ mb_free_count` (two terms), which is **not** "the admission conjunction (above)" (the store-side one). The set does disambiguate (Block §0 I1 says "this conjunction is the VECTOR-STORE admission"; Block §6.4 step 1 says "the load admission conjunction includes `mb_free_count`"); the only inconsistency is *which* single word "the admission conjunction" refers to at §3.1 #4's plural "admits", where the sentence is ambiguous in the global-routing context. LOW.

#### 3.2.6 `pma_regions` last-match-wins declared both in Block §2.5 (regions list) and in TB §2 (`pma_regions`) and `pbmt_map` (TB §2 C-G13) — consistent. Not a defect. (Listed here to record the check.)

#### 3.2.7 W0 / frozen vs v2-scalar-payload split: Block §3.1's frozen-vs-extended paragraph says the *v2* scalar execute rows are not the frozen contract and "the exact rows are LoadUnit §1.1 and StoreUnit §1.1 — those are the authorities." Then LoadUnit §1.1 and StoreUnit §1.1 both restate Block §3.1's v2 row "verbatim" as the port payload. The same v1/v2 payloads are then carried also at Parent W2. **This is the one port-surface restatement the set cannot avoid** (the frozen-port contract must remain in Block; the sub-blocks must state their own payload). It is not a defect, but it is a real three-way call shape to keep in sync — the set already does the *field-by-field* sanity ("tuples restated verbatim from Block §3.1 — Gate 2 cross-checks them field-by-field"). No finding; recorded as context.

#### 3.2.8 `P0Slots` value: Block §2.3's row recomputes `(2 + 1) + 1 = 4`, and RAW §2's `p0` array row derives the same 4. Both agree. (Checked, fine.)

#### 3.2.9 `RAR §1.2`'s `slot` index: RAR's `resp[slot]` and RAW's `resp[slot]` and PSQ's `forward_resp[slot]` all use `slot` from the LoadUnit's "block-level vec-form call" with responses returning on `resp[slot]`. C-G19 and C-C14/RComplexed "so the `[slot]` keying stands" — the set is consistent on this. No finding.

#### 3.2.10 MergeBuffer's participation formula text-vs-LoadUnit's participation formula: same terms, same units, both documented, in two files (3.1.8.3). Single-house this (like 3.1.2).

#### 3.2.11 `RAR §3.5`'s `rar_full = free_count < 2 × LoadPorts` — vs Block §2.3's `RarP0Slots ≥ LoadPorts` (for staging). These are two unrelated budgets sharing the `LoadPorts` name — the set is correct but the proximity invites misreading. Cosmetic, no finding.

#### 3.2.12 Parent §4.4's per-operation latency row for NSQ "head → promotion — bounded by the credit-drain rate, not by arrivals" matches Parent §3.6 rule 6 — consistent.

#### 3.2.13 The set's `TestbenchInjection` says the release injector's `is_resp=True` reserved for a future piggyback producer — coherent with the frozen surface. No finding.

**Summary of consistency-defect count: 4 HIGH-confidence cross-file contradictions/defects
(3.2.1 census number, 3.2.2 `uop_drained` form, 3.1.6/3.1.7 fold and counter naming, and
3.2.4 `storeList` sizing), 3 medium (3.2.3 clear-edge grammar, 3.2.4, 3.1.6), and a set of
cosmetic ones that the set's own census tools already track.** None of these is a
correctness hole in the underlying architecture — they are **wording/transport-level
inconsistencies on load-bearing carriers** that an implementer would have to resolve at
build time.

### 3.3 Clarity: the adjudication apparatus is now the spec's own biggest readability cost

Presented neutrally:

1. **Inline strike-through adjudication is the dominant text form.** A spot-read shows
   that on a per-file normative-mechanism-laden page (Block §0, PSQ §3, VSQ §0/§3, RAW §0/§3),
   roughly **30–45% of the body text is either (a) struck text with pierced-through reasoning in
   the strikethrough itself, (b) a "STRUCK (X)" tombstone, or (c) a "cited-not-restated" caveat
   spelled inline with the same caveat being the trigger for a *full* restatement elsewhere.**
   The set's own 2026-10-25 C-I13 census counted 272 test rows alone; the *prose* density of
   amendments (C-*, X-*, PT-*, SQ-*, U-*, P*, LOD-*, BLK-*, PAR-*, LCK-*, G-*, F-*, A-*, M-*, H-*)
   is far higher.

2. **The "single home" doctrine is aspirational, not enforced.** Concretely: Block §0 I20
   bans the `Written by (single writer)` head and mandates `Set / cleared by`; yet the
   `sta_done` clear-edge doctrine appears in three grammars (3.2.3), and the participation
   / carve-out / `sq_snap`-exemption / `uop_id` / cross-line-store mechanisms (§3.1.2, §3.1.3, §3.1.4, §3.1.8.7) are each stated normatively at 4–10 sites. The doctrine's **census tools** (`applied_form_census.py`, `open_flag_census.py`, `wrow_census.py`) check *token co-occurrence*, not *semantic single-homing* — the exact gap 3.1 documents.

3. **The set's own tools measure this.** Gates 1/2/4 are the set's built-in checkers,
   and Block §7's measured-status note says **"at this pass the [wrow_census] tool is not
   yet green — the residual `mismatch` rows are Parent↔child payload seams at homes
   outside this spec"** — i.e. the set's own gate tool admits current seams (in
   *neighbor* specs, but the tool-wide runner is not green). Self-containedness of the
   *set of gates* is not yet dischargable; the set says so and that is honest.

### 3.4 Dead weight (low-value redundancy to retire)

| # | Dead text | Where struck | Benefit of retiring |
|---|---|---|---|
| 3.4.1 | The **"UnalignQueue is DELETED / no `uq`/`uq_pending`/`xhold`" memorial narrative** is carried (struck) at ~8 sites. | Block §0/§3.4/§8; PSQ §0/§3.5; StoreUnit §0/§3.1a; TB §0; VSQ §0 | collapse to one tombstone row set, per the W-row-style discipline. |
| 3.4.2 | The **"ORB is struck / replay replaces it"** memorial narrative ditto, ~8 sites (Block §0/§3.6/§6.4a; Parent §3.4/§3.6; PSQ §0/§1.2/§2/§3.5/§3.6(§3.6's own deletion record); VSQ §0/§1.2; RAW §0/§3.3; RAR §3.4 note; StoreUnit §0/§1.2; LQSupport §0/§1.1a; MergeBuffer §0; TB §0). | — | same collapse. |
| 3.4.3 | `st_data_ready_vec` is retired; the "don't confuse it with `data_ready`" warning is stated at **3 places (~4x)** (Block §3.6, Parent §3.4 footnote, LRQ §1.2). | — | one warning. |
| 3.4.4 | `ElemIdxW` is explicitly declared "Reserved: no LSQv2 normative consumer" yet still carries a full width row in the one-width-home table — fine for the width-home accounting, but the "declared-but-unconsumed" note duplicates 3 other such declarations. | — | cosmetic. |
| 3.4.5 | `RAR §3.5 "2 × LoadPorts"` margin and `RAR §3.3 #30 "rar_p0"` staging depths are two hardware-cnecpts that need not be near each other; not a defect. | — | cosmetic. |

---

## 4. Architecture soundness and functional correctness

The sub-queue architecture (virtual ledger / physical cflow body at free-list / per-cflow
replay queue / RAR / RAW / MDP) is **coherent, well-specified, and its correctness arguments
are largely real proofs rather than reaffirmations.** The strongest architectural wins:

- The **credit-metering + free-list split** (`nsLsElem` at dispatch, `psLsElem` at STA) removed the v1 physical-position identity cleanly, and the credit arithmetic (`G-1` third-branch `psLsElem_latched − k` residual; `sta_nsLsElem` vs `nsLsElem_resv` so the pre-STA cancel branch has a key; C-E37's `addr_arrived_cnt` full-arrival gate) closes the pre-ADR hole lept at every door. The additive conservation identity `−nsLsElem + (nsLsElem − psLsElem) + psLsElem = 0` is stated and auditable.
- The **`sta_done` / settled-escape** pair (M1/§14 G-3 AMENDMENT) is *argued*, not asserted: M1's vacuity-for-pre-STA argument is complete (both universals empty ⇒ otherwise-TRUE ⇒ otherwise-naked-stale-read); the settled-escape's reasoning (residency goes false at drain ⇒ naive re-inclusion wedges the head) is complete.
- The **M3 two-trigger FREE/DEALLOC** (liveness for the zero-cflow placeholder) closes the "128 FENCEs wedge dispatch" hole with a real argument.
- The **`visibility` > `st_addr_ready` strengthening** (C-E07), the **`data_ready` fifth frontier** (g-L11), and the **M5/G-31 `is_frag1` adjudication chain** are all *documented* trade-offs with the accepted costs recorded (R5's "the ORB's ROB-freeing benefit reduced"; the `visibility`/`retire_ready` coincidence; `is_frag1`'s encoding stability).

The **real architecture risks** the review raises:

### 4.1 The ORB-elimination's liveness replacement is a stated-not-proved chain (HIGH)

When ADR 0044 overturned the ORB standing exchange, a *proof* was deleted with it. The
former proof was concrete: promote-oldest/evict-youngest keeps the per-owner minimum
resident; each exchange advances the head by ≥ 1 ⇒ drain frontier monotonically advances.
The deleted exchange's **replacement** — PSQ-full `write_addr` ⇒ the PSQ-owned search over
the (W, `psq_resv_ptr`] window (youngest-first, retire-mark-clear victims) ⇒ **replay-free
the victim's whole run and re-issue from the IQ NSQ** — carries a materially different
liveness structure, and the set says so in exactly those words:

> PSQ §3.6 deletion record: *"The liveness obligation is NOT discharged … and **no
> replacement proof is claimed here**."* / *"the replacement … with victim order,
> eligibility, and a monotone measure — is **owed and undischarged**."* (ADR 0044 §3.4.)

Concretely unproven today: that a `write_addr` at a full PSQ with a partially resident
head store (or a DR-only victim class) **always converges** — the search can only pick a
victim in the (W, `psq_resv_ptr`] window whose retire mark is clear; if every such entry is
_younger_ than W and the head's own run is *larger* than what one victim's free returns,
the head waits, and the set's fallback (`self-replay`) does STA-side wait-for-whole-run-fit —
which is a valid mechanism but a **wait** whose bound is now the *drill-through of drained
credits*, i.e. the same monotone claim the set cannot easily prove without a stable
measure. This is the one place where the set's own reviewers would be right to withhold
sign-off. **Recommended resolution: the ADR 0044 follow-up that claims a monotone
measure (e.g. "victim replay-free strictly reduces Σ outstanding re-STA credits behind
W", or "each successful search either frees a PSQ slot or moves `psq_resv_ptr`,
bounded-exit"). Until then, mark GAP-HIGH in the set's own register; today it lives as an
undischarged obligation inside PSQ §3.6's own wording.

### 4.2 The five-frontier machinery is internally coherent but *extremely* intricate (MEDIUM, information-theoretic)

Counting the distinct predicate sites a reader must hold in mind to trace one
older-store-forward-vacuous-sentence through the set:

| Frontier | Clips at once (with the `sta_done` conjunct) | Files carrying the clause |
|---|---|---|
| `st_addr_ready` | `sta_done ∧ addr_arrived_cnt == psLsElem_latched ∧ resident ∧ ¬stale/Nacked, or drained; barrier clause; "(with store bytes)"` | Block §0 I17/I18, PSQ §3.8, Parent §3.4, VSQ §0 |
| `drain` | `drained := sta_done ∧ (link list empty)` + placeholder carve-out | Block §0, PSQ §1.2/§3.5/§3.8, VSQ §0/§3.2 #1a |
| `visibility` | `sta_done ∧ cflow-resident ∧ raw-check-complete ∧ ¬drained`, parenthesised `has_exception`/NC carve-out at/after STA | Block §0/I18, PSQ §3.8, RAW §3.1/§3.2, Parent §3.4, LRQ §1.2/§3.2, LoadUnit §1.3 |
| `retire_ready` | `sta_done ∧ residency ∧ check-complete` + **settled escape** + placeholder/zero-participation exclusion + `retired`-bit test | Block §0/§3.6, PSQ §3.8, VSQ §1.2/§3.2 #1b, Parent §3.4 |
| `data_ready` | `sta_done ∧` ~`retire_ready` over `dataValid` instead of residency | Block §0/§3.6, Parent §3.4, LRQ §1.2/§3.2 |

Each of the five carries *two carve-outs worth of text* at every site. The result
(the set's own tooling measures this) is that the **same predicate is restated ≥4× and
each restatement is not a cite but a full-form paragraph** — the same class 3.1.2
documents for the zero-participation carve-out. Not a defect; a **maintenance/verification
liability**: with this many restatements, one edit to one file's wording desynchronises
the set while every tool still passes its co-occurrence scans.

### 4.3 Functional correctness on the path that made R1/R5 work (the store-visible path) is well-argued

The *load sees stale memory* chain — (i) `visibility` correctly holds pre-STA store via
`sta_done`; (ii) RAW register/release keyed *on the visibility condition* + the `C-E37`
full-arrival count ensure the raw `visibility` fold cannot pass a partial run; (iii) the
RAW P0 same-cycle bypass closes the `num_w_delay=2` window; (iv) the matched-delay
argument with the release-vs-detection keystone is stated and test-pinned. **This chain
is one of the best-specified pieces in the set** — every failure mode named by the set's
own closure reviewers has a closed mechanism and a named regressive test. The review
found no remaining hole in the load-side ordering path.

### 4.4 Open arithmetic / port-sizing items the set acknowledges (and I confirm)

| Item | Status the set records | Review's read |
|---|---|---|
| 2.1 `NSQSize` — no number anywhere | owed at Block §2.2; test obligation references the value; Parent says "no number may be cited" | **Must close before the block is implementable.** |
| 2.3 `cflow_return_beat/fault ≤ LoadPorts` bound "assumed — architect to confirm/derive" | MergeBuffer §1.1 caveat | confirm or derive (probably `VLoadPorts`-driven cflow arrival; not derivable in-set today). |
| 2.4 `fu_real_complete`'s `W = iq_completion_port_width, value TBD` | Block §3.1 row | Must state (IQ-side width is the natural home, recorded there per SQ-Q19). |
| 4.1 replay/search liveness proof | unproven, set admits | ADR 0044 follow-up. |
| DTLBPorts=7 s0b-in-LoadPorts claim | asserted, plausible | add a one-line bound-table row. |

### 4.5 Architecture-level soundness of the *virtual / physical / credit* split

Confirmed. The split dissolves the v1 physical `req_num`/`StoreQueueMultiple`/`entry_end_sq_idx`
position chain and everything depending on it; `psq_cmt_ptr`/`psq_resv_ptr` are the two
pointers that replaced it, and their advance/retreat/re-base rules are fully specified
in ADR 0044's decisions restated in PSQ §2/§3.8 and Parent §3.4/§3.6. Two residual
concerns, both minor after ADR 0044:

- **The `IORN == ORBSize` aliasing ambiguity** (§3.1.7).
- The commit gate's "no new term in Commit §3.9" claim, composed by starvation of the ROB
  head — the Parent/VSQ argue this correctly, but the **Commit/ROB-side statement is
  explicitly PARKED as a neighbor consequence**; the set should not claim robustness on
  a gate whose neighboring half is not landed. Flagged; not a spec defect.

### 4.6 Conditional ownership of the `mark_store_addr_ready` "completing landing" duty (MEDIUM)

The rule (U-F30): `mark_store_addr_ready(vsq_id)` fires **only when the uop's translated
set is complete** — "via this pass or the PSQ §3.9 retry-success edge," with the duty
*carried by whichever edge completes the set*, and StoreSet's own `addr_ready` false→true
edge "happens exactly once per store uop" is the idempotency backstop. Three concrete
producer-side shapes:
- StoreUnit §3.2 #1c counts successful s1 landings.
- PSQ §3.9's fresh-epoch-stamped-result handler fires it when a retry completes the set.
- StoreUnit §3.5's replay arm; VectorLSQ's zero-participation arm (which *never* calls this).

The rule's *benign-by-idempotency* backstop is real (StoreSet §3.3 step 1's false→true edge
only-once), so double-fire cannot happen; the wording *also* prevents under-fire (a landing
that "completes the set" is always picked up). The review flags this not as a defect but
as the **one producer-visible seam where two subtle gate conditions (two latches on
`residency`) are shared across three files.** A single normative "who fires it, when,
with what predicate" paragraph in one file (StoreUnit §3.2 #1c) with the PSQ handler
*citing* — instead of restating the same count/settle rule — would collapse the duplicated text.

### 4.7 The per-cflow `write_data` chain iteration and the I5 ≤1-call/port/cycle discipline (MEDIUM, needs a one-line rule)

StoreUnit §3.3 #1's scalar STD accept *"issues one `write_data` per entry within the accept
cycle (≤ `storeDataPorts` calls — PSQ §1.1's aggregate bound)"* — i.e. a single cross-line
scalar store's accept cycle may drive **2** `write_data` calls **into one shared port**.
The *aggregate* bound `≤ storeDataPorts + VStoreDataPorts` is what the PSQ's callee row
declares, and F6-4's multi-interface doctrine (one port per *lane*, no intra-lane repeat)
is what makes two calls on two *distinct* ports legal; but the text does **not** say the
cross-line scalar store's two `write_data` calls are routed to two distinct caller ports
(one per lane) or are serialized at one port. For a store whose cflow count is
`psLsElem =MaxFlowNum`, the *vector* STD per-cflow loop is `VStoreDataPorts`-paced
(`VStoreDataPorts=1`, one call/cycle, spread over `psLsElem` cycles), so the vector path is
fine; only the **scalar STD chain-routing** has this 2-in-1-cycle-toward-1-port ambiguity.

**Action: one sentence in StoreUnit §3.3 #1 ("the two `write_data` calls of a cross-line
scalar store occupy distinct STD lanes under F6-4's multi-interface form, or serialize at
one lane"), or a one-line statement that the cross-line scalar store's STD routing is
inserted across cycles like its STA half is.** Not a correctness hole today (the set is
careful about I5 violations in ~20 other places), but it is the *one remaining surface*
where a reader can implement a same-cycle 2-call-on-1-port behavior that would trip the
I5 test counters.

### 4.8 Other architecture observations (no defects found)

- The **RAR/RAW/MergeBuffer/VectorLSQ** mechanism specs are consistent with the Set's central `uop_id` identity, and the intra-uop **match-site-only (I16 = 2 sites)** ruling is applied uniformly at PSQ §3.3 and RAW §3.3 P1 with LoadUnit's query bundle *citing* (not restating) the guard; the release-from-estimate at LoadUnit is documented as intentional (different populations from the wake table).
- The **kill/compensation path** (`kill_cflow` → LoadUnit, `fu_real_complete` once-per-per early, scalar per-cflow / vector-per-uop) is stated with a real defect-closure narrative (the H13 split, ADR §20's overturn) and is test-pinned; **the two halves cannot double-fire** (`state_early_fired` keyed by `lrq_idx`; `uop_early_fired` cleared at settlement).
- The **`atomics`** package after C-C21's two-write redesign (`amo_rec` eliminated, `rs2` captured in the PSQ entry, `old` consumed on arrival) is simpler than the record-based form, with the `STD gate` (`amo_std_done`) composing correctly with `C_ST`'s pre-own-reserve `sq_snap` proof. The M9 "forward window provably empty" argument is stated with its two named preconditions (drained ≠ candidate; own-half excluded by `sq_snap` construction).
- **A correctness-checkable cone of tests is declared for every closed defect** — the 272-row test census is unusually disciplined and carries names, not just "assert."

---

## 5. Why the set is nonetheless strong

To be fair to the authors:

1. **Reconciliation is real, not hand-waved.** Nearly every cross-file question the set has had
   was answered with a *dated amendment* citing a ruling, both halves struck and replaced,
   and the two halves *named* (`W4`/`W4a`/`W4b` attribution, `uop_drained`, `mark_store_addr_ready`,
   `sq_snap` exempt, the `retire_ready`/`visibility` fold, `retired`-bit F6-5, C-E37 count,
   §20 G-12/G-21, §17 `g-19`/`g-19b`, F-32 misnomer→`g-P2`, `g-V4` + `g-16` split).
2. **Loads of the actually-hard cases are closed** — this set handed 50+ reviewers (the
   set's own 11 grill/review batches) and the surviving set carries the surviving
   defects closed, not merely acknowledged.
3. **The M1 pre-STA vacuity argument, the C-E37 full-arrival reasoning, the `psLsElem`
   credit-conservation identity, and the M5/G-31 tag reasoning** are the strongest
   *arguments* in the set, and they did **not** rely on our reviewer's tolerance.

---

## 6. Consolidated action list (ordered)

| # | Action | Files touched | Priority |
|---|---|---|---|
| 1 | **Close the `NSQSize` re-derivation** — one Block §2.2 row with the formula (e.g. `NSQSize ≥ <in-flight parked stores bound>`), the value for parity and minimal, the SB-census form of its own liveness constraint, and remove "no number may be cited" from Parent §3.6 #4 once it exists. | Block §2.2, Parent §3.6 #4, Parent §8, Parent §6 `test_nsq_*` | **P0** |
| 2 | **Unify the `uop_drained` transport form** to the scalar per-pop call (Block §6.2 step 6's 2026-10-26/six-review ruling) at Parent §1.2b W20 and VSQ §1.2; or reverse the ruling in Block §6.2 step 6 and make vec the live form everywhere. | Block §6.2, Parent §1.2b W20, VSQ §1.2 | **P0** |
| 3 | **Fix the W-row census count** (§1.2b preamble vs `test_wrow_census.py`): one number. | Parent §1.2b, Parent §6 | **P0** (trivial) |
| 4 | **State the ADR 0044 liveness replacement** — either prove the monotone measure for the replay/search (a one-paragraph derivation at PSQ §3.6 or a new `liveness` subsection), or register a `[g-*]` flag that names the owed proof, instead of the current wording ("no replacement proof is claimed here"). | PSQ §3.6, VSQ §0(d), Block §6.4a step 4, §7 | **P0** |
| 5 | **Publish one pointer for the `retire_ready` ≡ `visibility` fold** (or write down the same fold-relation once, at PSQ §3.8 as the pair-row home, citing from the other three). | Parent §3.4, PSQ §3.8, Block §0 I17, VSQ §1.2 | **P1** |
| 6 | **Single-home the six-by-rule `psLsElem = 0` carve-out** (PSQ §3.8's paragraph the Block §0 row already cites): make every other file one-line cite. | 10 files | **P1** |
| 7 | **Single-home the `sq_snap` liveness-gate exemption** (VSQ §3.3b is the natural home); 8 files go cite-only. | RAW/LRQ/LoadUnit/StoreSet/RAR/VSQ | **P1** |
| 8 | **Add a Block §2.2 row for the `storeList` capacity** and de-local it from StoreSetCL §2. | Block §2.2, StoreSetCL §2 | **P1** |
| 9 | **Unify EORN/IORN/ORBSize naming** at Block §2: one row for the adaptive over-reserve counter (`EORN`), one formula for `IORN == ORBSize` if that's the intent, and restate Parent §3.1 #2's threshold in single-name form. | Block §2, PSQ §2/§3.0, Parent §3.1 #2 | **P1** |
| 10 | **Derive or confirm the MergeBuffer beat/fault per-cycle bounds** (currently "assumed — architect to confirm/derive"); likely `VLoadPorts`-paced, stated once. | MergeBuffer §1.1, Block §2.3 nor reviewer row | **P1** |
| 11 | **State `W = iq_completion_port_width`'s value** at Block §2 (or point to the IQ home). | Block §2 / §3.1 | **P1** |
| 12 | **One-sentence STD cross-line `write_data` routing rule** (two lanes under F6-4 or serialize at one lane). | StoreUnit §3.3 #1 | **P1** |
| 13 | **Collapse the "UnalignQueue is DELETED" + "ORB is struck" memorial narratives** to one tombstone block per structure, citing ADR §15 R4 / ADR 0044 once. | ~18 sites | **P2** (readability) |
| 14 | **Single-home the LoadUnit-vs-MB participation formula** (C-F03's split), and same for `uop_id`'s consumer list now that the record is gone. | LoadUnit §3.1a, MergeBuffer §2, Block §0 | **P2** |
| 15 | **Add the "epoch" glossary row** to Block §0 (`epoch` / `xlate_epoch` / `stale_epoch` / `state_tlb_walk_epoch` / `EpochW`). | Block §0 | **P2** |
| 16 | **One line at Block §0 I20** explaining that "clear at admission" covers three kinds of admission edges (VSQ carve / PSQ `write_addr` first-call / StoreUnit coalesce edge). | Block §0 I20, PSQ §2, StoreUnit §2 | **P2** |
| 17 | **Add a one-line bound-table entry** for the load-side `translate_req` contribution being `≤ LoadPorts` including vector s0b (the DTLBPorts=7 derivation's that-claims form). | Block §2.3 | **P2** |

---

## 7. Reviewer's disclaimer

*Every quote-or-claim in this report is either (a) a verbatim quotation of a sentence in
one of the 15 files, or (b) an arithmetic on facts the file itself states. The reviewer
did not look at ADRs other than by title/link, nor at any other reviewer report in
`docs/reviews/`, nor at any DUT code, nor at the v1 spec. Where a mechanism is described
in an ADR and only by reference in the set (ADR 0044's NSQ redesign decision text,
the split-law derivation), the review marks its absence with the file it *should* live in,
not a claim that it is absent from the system.*

*Coverage note: the set's "v1-delta / §7/§8" and lower-level parts of the tail
(VSQ §7–§8, PSQ §6–§8 per-test rows, VectorLSQ §3.1–§3.6, LoadUnit §3.4–§3.8 tail, the
TB spec §4.3–§6 tail) were scanned for consistency and did not surface additional
cross-file contradictions beyond those grounded above; a deeper pass over the tail
per-test rows is the next-review hook.*
