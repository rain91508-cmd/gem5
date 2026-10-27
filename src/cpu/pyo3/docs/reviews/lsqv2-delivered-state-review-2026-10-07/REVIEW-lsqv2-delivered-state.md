# LSQv2 spec set — complete review of the delivered state

**Date:** 2026-10-07
**Subject.** The 15 `docs/block_spec_cl/LSQv2_*.md` specs, reviewed against **ADR 0043**
(`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`, §1–§20) and the
three related plan-sets:
`docs/superpowers/plans/2026-10-02-plan-set-lsq-v2.md`,
`2026-10-02-plan-set-lsq-v2-spec-set.md`,
`2026-10-03-plan-set-lsq-v2-refinement.md`.

**State reviewed.** `HEAD` = `27a31556db` ("round-3 verification + its fixes"). Worktree clean over
`docs/` at review start.

**The two questions asked.**
1. **Fidelity** — has every design change in ADR 0043 and its plan-sets been faithfully updated into
   the specs?
2. **Quality** — is the resulting spec set consistent, clear, self-contained and logically coherent?

**Method.** Sixteen parallel reviewers under a shared brief
([`00-BRIEF.md`](00-BRIEF.md)), organised so that **every ruling in ADR 0043 has an owner** — the
assignment matrix is [`_coverage-matrix.md`](_coverage-matrix.md). Reviewers were assigned by
**ruling batch and file cluster**, not file-by-file, because the set's own recorded failure mode is
cross-file: "a cross-file ruling propagates to the files that name it and stops at the site that
*references* it — and the referencing site is frequently the **producer**" (ADR §20's closing note).
Four reviewers therefore own the **relations** rather than a file: the W-row producer→consumer seam
matrix, the citation + re-key census, the live-open-flag census, and the self-containment/hygiene
sweep; a fifth owns **requirements on blocks outside the 15 files**.

Every reviewer extracted each ruling's normative requirements as separate checkable claims, read the
**named homes** *and* swept for referencing sites, and classified each APPLIED / PARTIAL / MISSING /
CONTRADICTED / OVERCLAIM with a `file:line` citation. A `~~struck~~` note was treated as a tombstone,
**not** as evidence of a fix; every attestation found in the text was re-tested by reading. Where two
reviewers disagreed — as they did on whether the store-side `is_frag1` denial was a contradiction —
the text was read directly and the losing claim withdrawn (§6.4).

**Cross-check.** A concurrent session ran its own comprehensive review of the same commit
(`docs/reviews/review_2026-10-08-lsqv2-spec-adr0043-comprehensive-review.md`). It is **not**
authority and was not used as a source, but where it and this review converge on a finding
independently, that is noted — convergence on a finding by two independent passes is stronger
evidence than either alone.

**Artifacts.** Per-reviewer reports are in this folder:
`A1-block.md` · `A2a-parent.md` · `A2b-vsq-vlq.md` · `A3a-psq.md` · `A3b-storeunit-storeset.md` ·
`A4-load.md` · `A5-raw-rar.md` · `A6a-vector-mb.md` · `A6b-testbench.md` · `A7a-wrow-seams.md` ·
`A7b-citations-rekey.md` · `A7c-live-open-census.md` · `A8-planset-adr.md` · `A9a-hygiene.md` ·
`A9b-clarity.md` · `A10-external.md`. The main agent's own verified findings (including the three
blockers **B-1**, **B-2**, **B-6**) are in [`_main-agent-findings.md`](_main-agent-findings.md).

---

## 1. Verdict

**Fidelity to ADR 0043 is high, and no settled mechanism has been reopened.** Across the 11 reports
that carry a requirement checklist, **443 of 597 non-`N/A` rows are APPLIED (74 %)** — 71 PARTIAL,
30 MISSING, 27 CONTRADICTED, 26 OVERCLAIM (634 rows total; 36 N/A, 1 unverified). Every `Homes:`
citation A8 enumerated was applied except four (§6.1); all three `rob_idx`→`vsq_id` re-keys landed at
both ends; the §8 register layer — which round 2 left with ~21 false "STILL OPEN" presentations — is
**genuinely clean**; the W-row seam matrix is 24/30 clean with no dangling citation; and `§2`'s sizing
arithmetic recomputes correctly at both tiers with `VecUopEntries` genuinely deleted. The citation
layer (3,353 `§` citations, 45 file citations, 11 banners) is **essentially error-free**.

**But the set is not implementable, for reasons that are structural rather than editorial.** Four
conclusions, in descending importance:

1. **Three blockers are correct, not cosmetic, and two of them are created or left by §20's own
   rulings.** **B-1** — a VSQ-only FENCE never leaves `retire_ready`, so the ROB head wedges at the
   first FENCE: §20 **M3** fixed the *free* frontier's FENCE wedge and never re-touched the *retire*
   frontier. **B-2** — a mid-allocation cancel strands `psLsElem − k` credits: §20 **M6(a)**'s
   "no counter, no partial-release rule" + **M6(d)**'s multi-cycle run + §15 **R1**'s binary cancel
   taxonomy jointly do not conserve. **B-6** — `sta_done` has no clear on the normal FREE path, so
   M1's hole reopens on the second and every later occupant of a VSQ id. All three are **invisible to
   both gates §20 prescribes**: no flag names them, no seam disagrees, and in B-1 the *reading* file
   (VSQ) is correct while the *owning* file (PSQ §3.8) is not.

2. **ADR §20's own `Homes:` checklist cannot serve as the verification instrument §20 makes it.**
   The ADR carries **9 `Homes:` clauses, all inside §20**, against **92 normative bullets in
   §12–§20** (§12–§19 carry none). A census keyed on *listed* homes cannot find an *unlisted*
   dependent, and the seam matrix finds no disagreement where no row exists — so both prescribed
   gates are blind by construction. Three independent reviewers, using three methods, converged on
   the same three unlisted dependents (§6.2). **This is why five fix passes and seven review
   generations keep finding the same class.**

3. **Four obligations reach outside the 15 files and none has an owner** (§5.1). The DTLBProbeCL
   **E2 addendum** — named four times as owner of C-10's 3-valued `cmd`, E2, `tlb_hint_id` and
   `DTLBPorts=7`, and gated on by two plan-generations — **was never authored**, so `C_TM`'s wake is
   unformable (B-3) and an `atom_w` test the TB calls mandatory has no implementing artifact.
   **ReadOperand never produces the vector operand set**, so ADR §1's **B-6 operand-delivery
   mechanism** — which the ADR calls the *gather/scatter enabler* — has no producer, and this one is
   registered nowhere. *(Note on numbering: this report's blockers are `B-1`…`B-9`; the ADR's own
   `B-1`…`B-13` labels are its Analyzer-B findings and are unrelated.)*
   The **§20 IQ-entry split** has no field, no write edge, and a false addressing premise;
   `create_vec_load` has no WriteBack sink. Because they sit outside the boundary, **three rounds of
   in-set review did not see them.** The same boundary bites the plan-sets: the **declared authority
   order puts plan-set-1 first and omits the ADR entirely**, and plan-set-1 carries **0 supersession
   markers** over ~29–33 statements of mechanisms ADR 0043 struck — including a §4 test obligation
   ("masked-off flows occupy entries") that ADR §2 **explicitly reverses**.

4. **A second class: ADR §20 rules facts that nothing stores.** `raw_check_complete` (no field, no
   epoch, no settle timer — so the R5 retire gate never flips), `youngest_psq_record` (no field /
   writer / reader — the selector evict-youngest needs), `orb[j]` (no declaration at all), `sta_done`
   (no clearer). The specs *derive* these facts correctly and no table holds them.

**Quality of the text itself: mixed and getting better, but not yet readable as normative.** Three of
the set's own self-claims re-test **true** (LF-only, malformed tables, Gate 1's flag census); two
re-test **misleading** ("15/15 §0–§9 skeletons" — 14 of 15 files have no §9; Block `:716`'s M3
mapping — the text is not there). **Attestations: 8 false and 7 unachievable of 41 tested** — none
load-bearing for a §3 rule, but the class is **not closed** despite `status.md` recording it fixed;
a new instance appeared during this review. The set's worst readability defect is structural: nine
fix waves' worth of archaeology (`AMENDED`, `[CORRECTED]`, `RULED`, `~~struck~~`) sits inline with
the live rules, and in `TestbenchInjection:110` an unclosed `**` swallows five obligations entirely.

**Bottom line: the design is settled and faithful; the *specification as a build artifact* is not yet
safe to implement from.** Fix the three blockers (B-1, B-2, B-6) first — two of the three need an
**ADR amendment**, not a spec edit — then give the four external obligations an owner, and only then
open Batch-1.

---

## 2. Fidelity — ADR 0043 → the spec set

Coverage matrix: [`_coverage-matrix.md`](_coverage-matrix.md). 16 reviewers, one ruling batch /
file cluster each; **every ruling in §1–§20 has a named owner.** Aggregate over the 11 reports that
carry a requirement checklist (the other five are sweeps — seams, citations, flag census, hygiene,
clarity — tallied in the Appendix by their own units):

| Verdict | Rows | Share of non-`N/A` |
|---|---|---|
| **APPLIED** | **443** | **74.2 %** |
| **PARTIAL** | 71 | 11.9 % |
| **MISSING** | 30 | 5.0 % |
| **CONTRADICTED** | 27 | 4.5 % |
| **OVERCLAIM** | 26 | 4.4 % |
| *`N/A`* (superseded / homed elsewhere) | 36 | — |
| *unverified* | 1 | — |
| **total rows** | **634** | 597 non-`N/A` |

*(Severity counts are **not** additive across reviewers: the brief asked each to report a defect
whose home is in a sibling file, so duplicates are expected by design — deduplicate on `file:line`.)*

### 2.1 Where fidelity holds — verified, both ends, current text

- **The override chains propagate.** §14 G-10 → §15 R1 → §20 M2; §12 R4 → §14 amendment → §20
  ring-bound; §13 R5 → §14 G-6 — each reaches producer **and** consumer.
- **The six §20 MECH rulings** M1–M6 are applied at **every home the ADR names** (that is not the
  same as "complete" — see §2.3).
- **All three `rob_idx`→`vsq_id` re-keys landed at both ends** (A7b: 0 survivors over ~150 token
  sites).
- **§8 registers are genuinely clean** (A7c): 0 of ~165 entries presents a ruled flag as open; every
  `g-*` id that the ADR ruled has a closure record; the two "(register — all closed …)" annotations
  are both **true**.
- **The W-row seams agree where a seam exists** (A7a: 24/30 clean, 0 dangling W citations).
- **`§2`'s arithmetic is correct at both tiers** (A1 recomputed all of it: `PSQCredits`, `ORBSize`,
  `NSQSize`, the VLEN tier table, `LFSTEntries`, `ReqTagW`; **`VecUopEntries` is genuinely
  deleted** from the parameter table).
- **Every superseded mechanism I probed is tombstoned**, not live: the UnalignQueue/`xhold` (§15 R4),
  `sc_released`/`non_spec_release` (§17 g-11), `rar_reg` (§17 g-L13), `st_data_ready_vec` (§11),
  `tlb_miss`'s payload field (§14 G-1 iii), `promoted()` (§14 G-8), `numLsElem` as a live name.

### 2.2 The defects are not unapplied rulings — they are three narrower classes

No ruling was found **reopened**. Every S1 falls into one of three shapes:

**(i) An unlisted dependent — the ruling reached the files that *name* it and stopped.** (§6.2's
table; **MA-1** the PSQ under M5, **MA-12** the VSQ/RAW/parent-rows under M1, LQSupport/RAW under M6.)

**(ii) A new rule whose own carrier was never specified.** The set has four, all in §20 or §12:
`raw_check_complete` has no field/epoch/timer (**A3a R-2**); `youngest_psq_record` has no
field/writer/reader (**A3a R-4**); `sta_done` has no clear on the FREE path (**B-6**); the ORB array
`orb[j]` has no field declaration at all (**A3a R-5**). These are **unhoused data** — the ADR rules a
fact, the specs derive it, and nothing stores it.

**(iii) An obligation routed outside the 15-file boundary** (**B-7**, §5.1): the E2 addendum,
ReadOperand's vector operands, the IQ-entry split, `create_vec_load`'s WriteBack sink. Two of the
four are not registered as debt anywhere.

### 2.3 The six §20 MECH rulings — a per-ruling scorecard

| MECH | Named homes | Applied at named homes? | The residual |
|---|---|---|---|
| **M1** `sta_done` | Block §0 · PSQ §3.1a/§3.4/§3.8 · parent §3.4 | **partial** — PSQ ✓, Block ✓, parent **2 of 3 rows ✗** | **VSQ 0 hits, RAW 0 hits, `PSQ:229` `drain` ✗, `retire_ready`'s placeholder class ✗, no clear on FREE (B-6)** |
| **M2** `reserve_credits` keyed by `vsq_id` | PSQ §1.1/§2/§3.0/§3.7 · VSQ §1.1 · parent W1 | **✓** (A7a: W1 clean at both ends) | its *rationale* sentence survives unmarked at 4 sites (A7c EX-1: `VSQ:47/:146`, `parent:265`, `Block:243`) |
| **M3** placeholder free edge | VSQ §3.2 #1a/§3.6 #4 · PSQ §3.5 | **✓ in VSQ + PSQ** | **Block: no text at all, though `Block:716` says there is (B-8)**; and `retire_ready` was never touched (B-1) |
| **M4** uop shape on the vector ports | Block §3.5(a) · LoadUnit §1.1 · StoreUnit §1.1 · VectorLSQ §1.1 | **✓** | **the field list itself is wrong**: `field_idx`/`chunk_idx` omitted → SEGMENT addresses uncomputable (A3b R-A, A6a R-1) |
| **M5** `is_frag1` = line index | StoreUnit §3.1 #3/§3.6 #2 · Block §2.1/§2.3 | **✓** (A3b: every "distinct `idx`" is inside an explicit STRUCK span) | **the PSQ — not a listed home — still hard-wires `=0` (MA-1)**; and the owning block's tag encoding differs (A10 R-9) |
| **M6** `write_addr` per-cflow | PSQ §1.1/§3.1/§3.2 · StoreUnit §3.1a/§3.2 · Block §2.3 | **partial** — StoreUnit ✓ (`:296` correctly cites M6; the ADR's own `:292` pointer is stale), PSQ ✓ | **Block §2.3 has no `write_addr` row** though `Block:725` names it as a home (A1 R-6); the pre-M6 "released at STA" form survives at `Block:64/:503/:532` and in **LQSupport/RAW**; and M6(a)+(d) + §15 R1 jointly do not conserve (**B-2**) |

### 2.4 `Homes:` spot-check — a full enumeration, plus my own sample

**A8 checked every one of the ADR's `Homes:` citations — 31 citations, not a sample** (the nine
clauses are at `0043:221–228` and `:250`). It independently confirmed both unlisted dependents this
review had already found, and found a **third**:

- **U1 / M5 → the PSQ (`:237`) *and* the parent's `W4a` row (`parent:79`)** — the latter is a site
  no other reviewer caught. See **B-10**.
- **U2 / M6 → `LQSupport:34/:151` and `RAW:44/:83`** — the *struck* premise ("one `write_addr` call
  carries one uop's whole cflow set") still **derives two hardware widths**: the FreeList's PSQ
  `alloc_width = MaxFlowNum`-derived, and RAW's `p0Slots = MaxFlowNum + storeAddrPorts`. Under M6 no
  single call carries a whole set, so **both widths rest on a premise §20 struck.**

My own independent sample — **13 rulings carrying 9 `Homes:` clauses plus 7 implicit-home rulings;
not sampled: §12–§19 (which carry no `Homes:` clause to sample) and the ADR's §1–§11 narrative
bullets.**

| Ruling | Named home(s) checked | Verdict |
|---|---|---|
| §20 M1 | Block §0 · PSQ §3.1a/§3.4/§3.8 · parent §3.4 | **PARTIAL** — parent 2 of 3 rows miss the conjunct; VSQ/RAW absent (MA-12) |
| §20 M2 | PSQ §1.1/§2/§3.0/§3.7 · VSQ §1.1 · parent W1 | **APPLIED** (A7a: W1 clean both ends) |
| §20 M3 | VSQ §3.2 #1a/§3.6 #4 · PSQ §3.5 | **PARTIAL** — VSQ ✓, PSQ ✓, **Block has no text (B-8)** |
| §20 M4 | Block §3.5(a) · LoadUnit §1.1 · StoreUnit §1.1 · VectorLSQ §1.1 | **APPLIED** (field *list* incomplete — A3b/A6a) |
| §20 M5 | StoreUnit §3.1 #3/§3.6 #2 · Block §2.1/§2.3 | **APPLIED at named homes** (PSQ unlisted → MA-1) |
| §20 M6 | PSQ §1.1/§3.1/§3.2 · StoreUnit §3.1a/§3.2 · Block §2.3 | **PARTIAL** — Block §2.3 has no `write_addr` row |
| §17 `g-22` | Block §2.2 (4 StoreSet constants) | **APPLIED** (11 hits) |
| §18 `g-9` | StoreSetCL §5 (`VEC_LFST_ENABLE`) | **APPLIED** (14 hits) |
| §19 `g-7` | parent §2/§3.4, Block §2.3, PSQ §1.2/§8 | **APPLIED** (formula present) |
| §14 G-3 | parent §3.4 (`retire_ready_frontier`) | **APPLIED** (10 hits) |
| §16 `g-L11` | PSQ §1.2 + parent (`data_ready`) | **APPLIED** (8 + 8 hits) |
| §11 Q40 | per-uop `create_vec_load` | **APPLIED** (11 hits) |
| §10 VSQ-only placeholders | VSQ (`barrier_processed`) | **APPLIED** (20 hits) |

**Result: 10 APPLIED, 3 PARTIAL, 0 MISSING at a *named* home.** The three PARTIALs are all the
same shape — the ruling reached the section but not every row inside it, or not every file that reads
it. **Every outright MISSING found in this review was at a home the ADR does *not* name.**

### 2.5 ADR 0043's own self-consistency (A8, 114 requirement lines + main-agent checks)

**A8 read all four documents end to end: APPLIED 79 · PARTIAL 9 · MISSING 7 · CONTRADICTED 2 ·
OVERCLAIM 9 · N/A 8 → S1 = 0, S2 = 8, S3 = 14.** The ADR is internally sound on arithmetic; its
defects are **missing forward markers**, **incomplete/incorrect `Homes:` entries**, and a stale Status
line.

**Supersession integrity (Part 2a):** A8 traced **16 marker chains** — **11 land the reader on the
right rule, 5 do not**, and **no rule is amended twice incompatibly** (the G-10 → §15 R1 → §20 M2
chain is the only three-stage one and is consistent).

| Check | Result |
|---|---|
| The "55 flags (36+15+3)" arithmetic | **corrected** — "36+15+3 = 54" appears twice; 55 survives only as the quoted original being corrected |
| The UnalignQueue tombstone (§20 named three places) | **corrected** — exactly **3** `SUPERSEDED by §15 R4` markers at §7, §11, §14 G-13 |
| The `G-n`/`g-n` standing rule | **present** |
| `Homes:` clause count | **9**, all in §20 — **83 of 92 bullets (90 %) homeless** (§6.1) |
| Status line (l3/l7) | **overclaimed** on "§1–§13, §16–§20 applied" (M5 and M6 are partial) and on "~21 across 7 files" (**census = 0** at HEAD); **underclaimed** on the "1-credit" half-defect (now fully applied, `Parent:178` = "2-credit") |
| `0043:9`'s "Queued next: Pass-1→4" | **stale** — five passes are committed and verified to exist |

**A8's eight S2s:**

| # | Defect |
|---|---|
| R-1 | **§14 G-3 (`0043:147`) carries no forward marker to its own retraction**, while the amendment (`:159`) calls the stated rule one that "wedges the walk" |
| R-2 | **§14 G-10 (`0043:154`) carries no pointer to §15 R1**, which supersedes it *and deletes its `credit_return` payload field* |
| R-3 | **§12 R4 (`0043:128`) still asserts "⇒ no aliasing"**; its amendment (`:162`) says that inference "is invalid on its stated [basis]" |
| R-4 | **§20 M5 contradicted at `PSQ:237` and `parent:79`** → **B-10** |
| R-5 | **§20 M6's struck single-call premise still derives two hardware widths** → **B-10's sibling** |
| R-6 | **§17 (`0043:190`) states `VecUopEntries = uopNum_max` live**; §20 (`:234`) says DELETED — a reader of §17 alone re-creates a removed parameter |
| R-7 | plan-set-1 `:583` §5 still lists the superseded per-flow/range allocation **as an ADR to write**, 0 markers |
| R-8 | plan-set-1 `:501/:311` — `LRQ == VLQ` was superseded by `0043:62`, a **non-vector** ruling, so Block's "supersedes the plan-set's **vector sections**" qualifier does not cover it |

**Net:** the ADR's record layer is *arithmetically* clean and *structurally* incomplete — its two real
defects are the `Homes:` incompleteness (§6.1, now with three wrong targets) and a Status line that
**overstates** what is applied while **understating** what is.

### 2.6 Plan-set fidelity — A8's 47-line checklist (§5.2 carries the measurements)

**Where plan-set fidelity holds (APPLIED, verified):** the spec-set plan-set's **master inventory is
exact** — all 15 declared paths exist with declared names, kinds (1 Block + 1 Injection + 13
SubBlock) match, **no planned-but-missing and no delivered-but-unplanned** spec, §3's W0–W4 numbering
gives each of #1–#15 exactly once, and the §2 skeleton + §6 test-file rule are carried. The
**refinement plan-set's Gate lists resolve**: Gate-1, Gate-2, Gate-3 (C-6…C-12), B-14/B-15/B-16 all
landed in the specs or the ADR; §5's cross-cutting invariants **I2/I3/I4/I6/I7/I8/I9/I10** all apply.

**Where it fails (S2):**

| # | Finding |
|---|---|
| **P1.46** | **The declared authority order puts plan-set-1 FIRST and omits the ADR entirely** — `…spec-set.md:31` "Authority order: **plan-set R9** > …". A reader following the documented order never reaches ADR 0043. |
| **P1.45** | plan-set-1 carries **0 supersession markers** across its ~29–33 `reqNum` / per-flow / `LRQ==VLQ` statements — measured independently by both A8 (29 statements) and the main agent (33 token hits): **0 marked**. |
| **P1.33** | plan-set-1 §4's validation obligation **"masked-off flows occupy entries but issue no access"** is **CONTRADICTED by ADR §2** ("a masked-off flow **takes no PSQ entry** … no credit is consumed") — and the delivered specs follow the ADR (`MergeBuffer:198`, `PSQ:190`, `LoadQueue*`). The plan-set's *test obligation* therefore asks for a test of a deleted mechanism. |
| **P1.32** | §4's **range-allocation tests** ("a uop reserving `numLsElem` entries; redirect cancelling the whole range") have **no home** — superseded by §6a's per-uop model; no spec declares such a test. |
| **P1.21/P1.22** | §1.4's approved-extension **table** still enumerates **E1–E4**; E5 exists only in the `:50` blockquote rider. ADR §14 G-2's "5th extension" label is reconcilable **only** by reading the rider, not the table. *(Independently confirmed by A10.)* |
| **P1.25** | "Nothing else may move" (`:50`) vs later approvals: E5 is covered by the rider; **`g-18`'s `barrier` widening, `g-frag1`'s bit retention, and §20 M4's 6-field port widening are recorded nowhere in plan-set-1** (grep = 0). |
| **P1.27/28/29** | Batches **S**, **VEC** and §1.3 step 5 still assert `reqNum` / range-allocation content that `Block:673` strikes — three batches the delivered design does not implement as written. |
| **P1.9 / P1.19 / P1.42** | Missing markers: spec-set §5's **I1** stated flat with no ADR rider; **I11**'s verbatim §5 line ("No Uncache buffer in v2") appears in **0** files (the substance is present); refinement **SG-9** (probe-skip predicate) has no ADR home at all. |
| **A8 R-9** | **Batch-1 cannot execute plan-set-1 §4 as written** — §4 demands "masked-off flows **occupy entries**" and **range-allocation tests**, both contradicted by `0043:33`/`:61`. The validation plan tests a mechanism the ADR deleted. |
| **A8 R-10** | plan-set-1 `:394` says "**each needs an ADR**" of E1/E2/E3 — **none of the three has an ADR**; and **E5 is not in the table** (`:396`–`:401`). |

**Status lines — 2 of 3 inaccurate now:**

| File:line | Says | Accurate? |
|---|---|---|
| `2026-10-02-plan-set-lsq-v2.md:4` | "GRILL RESOLVED rounds 1–5 (2026-10-02)" | **No** — §7's history ends at R10 (2026-10-03); the document predates ADR 0043 and still presents superseded content |
| `2026-10-02-plan-set-lsq-v2-spec-set.md:8` | "**PLANNED (S3)** … **Authoring not started (Q9 = HOLD)**" | **No** — all 15 specs are authored (`…plan-set-lsq-v2.md:657`, R10) |
| `2026-10-03-plan-set-lsq-v2-refinement.md:3` | "COMPLETE (superseded by the ADR …) … §15–§20 … five-pass sequence" | **Yes** |

Plus **`0043:9`'s own "Queued next: Pass-1 → Pass-2 → Pass-3 → Pass-4"** is stale — all five passes
are committed (`fc69d93e7c`, `4df5fa3018`, `f745c2b718`, `e8cf02c66b`, verified to exist), and
`status.md`'s registered item "the plan-set Status line … omits §15–§20" is **now stale too** (the
fix landed and the register entry was never retired).

---

## 3. Quality — consistency, clarity, self-containment, coherence

Owned by **A9a** (self-containment + hygiene), **A9b** (clarity + reader-level coherence),
**A7a** (W-row seams), **A7b** (citations + re-key), **A7c** (live-open-flag census).

### 3.1 What is genuinely good — measured, not assumed

Several of the set's own self-claims were re-tested independently and **hold**:

| Claim under test | Result | Evidence |
|---|---|---|
| "15/15 specs are LF-only" | **TRUE** | `grep -c $'\r'` = 0 and `file` = ASCII/UTF-8 on all 15 |
| "0 malformed tables" | **TRUE** | the 3 naive pipe-count hits are `\|` escapes inside cells |
| "15/15 `§0–§9` skeletons" | **MISLEADING** | 14 of 15 files have no §9; true only if it means the *scheme* |
| **Gate 1 — live-open-flag census: EMPTY** | **TRUE-WITH-EXCEPTIONS** | 0 of ~165 register entries presents a ruled flag as open; 2 stale-premise residues remain (S2, below) |
| Gate 2 — W-row seam matrix | **24 of 30 seams CLEAN** | §3.3 |
| Cross-reference integrity | **essentially clean** | §3.2 |
| `sq_phys_idx ≡ VSQ id` identity | **consistent** | one normative row, 12 restatements, no drift |
| Six MECH rulings (M1–M6) | **applied at every named home** | §2 |

### 3.2 Cross-reference and keying integrity — the set's cleanest layer (A7b)

| Sweep | Checked | Failures |
|---|---|---|
| File-qualified `§` citations | **3,353** | 2 unresolvable — **both inside their own strike notes** (tombstones); 0 live |
| Bare `§` citations | all | 0 live (3 tombstones) |
| Line-number citations | 34 spec-target + 13 source-target | **1 false** (`Block:593`'s claim about `Block:519`); 2 one-line drifts |
| Citation-class banners ("Wiring parent:") | 11 | **0 stale** — all read `§1.2b`; the `§1.2`-banner class is fixed set-wide |
| File citations (incl. deleted v1 artifacts) | 45 targets | **0 dangling** |
| **Re-key token sites** (`rob_idx`/`sq_idx` → `vsq_id`) | **~150** | **0 SURVIVORS** at a field-row level |

**Sweep B's verdict: none of the three `rob_idx`→`vsq_id` re-keys survives at a normative rule or
field row.** The surviving residues are all *prose* (see §4), which is a different and lesser class.

### 3.3 The W-row seam matrix (A7a) — 30 seams, 24 clean

**Verified clean at both ends** (§2's positive control): `W4a`/`W4b` attribution · `W1`'s
`(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` re-key · `W14`'s `vsq_ids` · `W16`'s two-sided
`tlbi_sync_comp` (LRQ **and** PSQ exports) · `W7`'s `violation(store_vsq_id, load_pc)` · the `W6`
SPLIT · `8b free_store(tid, vsq_id)` · `W20`'s `uop_drained` + §20 M3's second trigger · the fifth
frontier `data_ready` · the fourth `retire_ready` with its settled escape. **0 dangling W citations.**

**Not clean (1 S1, 4 S2):**

- **S1 — `W21` is self-contradictory.** Its title routes "the Q-5′ pending table → LoadUnit /
  Vector-LDU coalesce stage" (`LSQParentCL:81`), while its own body says "THE CARRIER IS THE PORT,
  NOT THE TABLE … **no consumer performs a `(rob_idx, uop_idx)` lookup on the table**" — and
  `test_wrow_census.py:250` asserts the *title*. Consumers `LoadUnit:59`, `VectorLSQ:247`.
- **S2 — `W19`** names VectorLSQ as a route to the VSQ while the same row disclaims it.
- **S2 — `W5`** payload `mark_committed(lq_idx)` vs `VLQ:34`'s `(tid, marks:[(lq_idx, rob_idx)] ≤ LoadPorts+VLoadPorts)` — `tid`, `rob_idx` and the list shape lost (also A9b's S1 R-5: three `mark_committed` arities across three files).
- **S2 — four-to-five sibling edges have no W-row and no single-wire statement**: `set_early_fired`, `reissue_out`→`lrq_reissue`, `write_resolved_addr`, RAW/RAR `revoke`.
- **S2 — `W11`** collapses a two-hop path (D-Cache → LoadUnit → MergeBuffer) into one row with no callee port.
- **S3** — `Testbench:132/:162` still cite `W4a` for the `W4b` edge; `StoreUnit:9`'s header restates the struck "two RAW fires are `g-16`'s — `W4a` again" (§20's own strike); `LoadUnit:61` cites Block §3.6 for the Q-5′ table the rulings de-circularised.

### 3.4 Self-containment and hygiene (A9a)

**Per-file:** 15/15 carry the mandated skeleton in order; **8 of 15 have a hygiene issue**
(Block, LSQParentCL, VSQ, LoadUnit, MergeBuffer, VectorLSQ, StoreSetCL, TestbenchInjection).

- **S1 — `Block:71`'s invariant I8 is written as a satisfied acceptance test whose pass condition is unachievable** (recorded as **MA-9**): `pymtl3/o3-block-tests/LSQv2_*` = **0 dirs**, `find pymtl3 -name '*LSQv2*'` = **0 files**, and `pymtl3/o3/lsq_v2/` does not exist. The set is pre-implementation so absent tests are *expected* — but I8 says "Pass = zero dangling test paths", and `Block:432`'s deferral covers the **15 test-plan files**, a different artifact.
- **S1 — `StoreUnit:7`/`:248`** cite `SQStoreCL_SubBlock_Spec.md §3.2` as the execute path; §3.2 is `set_phys_addr` and the execute path is §3.4.
- **S1 — `LSQParentCL:258`**: `test_backward_bus_sq.py` was retracted, but the replacement row (`:245`) does **not** carry the `publish == 0 ⟺ rdy()` assert ADR §19 ordered onto it — the token occurs nowhere in the set (also A2a).
- **Attestations re-tested: 4 false + 2 unachievable of 15.** The two load-bearing-looking ones (`Block:693`'s `has_exception` census "…= 78", real 82; `Block:592`'s `IdxW` set equality, `SsIdxW` at `:129` has no row) are **not** load-bearing for a §3 rule; `Block:71` and `Block:599` are, and both are **true**.
- **Artifact existence:** all **179** named `test_*.py` absent, all **13** `LSQv2_*` test dirs absent, `pymtl3/o3/lsq_v2/` (13 `*_cl.py`) absent. Two dangling cross-spec citations, both self-acknowledged; **0 dangling `CONTEXT.md` term citations** (nothing cites it).

### 3.5 Clarity — the cost list (A9b)

**Tally: S1 = 6, S2 = 13, S3/unparseable = 10.** Read 9 files closely, skimmed 6 (named).

**Normative-vs-history separability** — variable: **good** in `MergeBuffer`, `VectorLSQ`, `LoadQueueRAW`, `VirtualLoadQueue`, `LQSupport`; **mixed** in Block, PSQ, parent, LoadUnit, StoreUnit, StoreSetCL; **bad** in `TestbenchInjection` (an unclosed `**` at `:110` swallows `:110`–`:113`, so all five harness-completion obligations are unreadable as normative text).

**The six reader-level S1s:**

1. **`flowNum(SEGMENT)` has two readings differing by `nf+1`** — `VectorLSQ:81` gives `VLEN/EEW`; `VSQ:78` invokes `flowNum(...)`; the raise at `VectorLSQ:99` hard-fires when `nsLsElem ≠ flowNum(...)`. The number is invocable from a reader who never opens VectorLSQ's §2, and `assert nsLsElem == flowNum(...)` therefore fails on every legal `vlseg*.v`.
2. **`RAW:77` vs `RAW:110`** — `sq_snap` is declared "the VLQ position (debug)" *and* "a VSQ id" in one cell; taken literally, P0's age compare becomes a **mixed-ring compare** between a VLQ id and a VSQ id → missed and spurious violations both arbitrary.
3. **`PSQ:52` "FIVE frontiers" vs `PSQ:224` "the four ordering frontiers"** — one file, one mechanism, two counts; the fifth (`data_ready`) has no producer statement in §3.8.
4. **`mark_committed` has three named arities in three files** (`VLQ:34` list-of-pairs, `LoadUnit:77` flat 3-tuple, `parent:59` scalar) — the port count is unreconcilable (same as A7a's W5).
5. **`[g-21]` carries six distinct rulings and no owner file** — `test_frontier_monotone.py` is called load-bearing by Block yet the PSQ and VSQ both record "this file uses none of it" / "cross-ref only".
6. **`is_frag1` — one sentence says both** (see §4's note on MA-7's revision).

**Deep checks passed:** PSQ §3's numbered behaviours are coherent and orderable; LoadUnit's decision table rows 1–6 reachable; **MergeBuffer §3's arbiter is implementable and terminates** (total `(rob_idx, entry_id)` order, both squash and fire remove candidates, progress argued); the **five frontiers' monotonicity law is derivable and consistent across files** — except `data_ready`, which a PSQ-only reader never sees defined.

---

## 4. The blocker set

Five blockers survive. **B-1 and B-2 were verified line-by-line by the main agent before being
recorded**; the rest are reviewer-reported with their severity as the reviewer assigned it. Note the
defining property of all five: **no flag names them, no seam disagrees, and no per-file read reveals
them** — the reading file is often *correct* and the owning file is not.

### B-1 · a VSQ-only placeholder never leaves `retire_ready` — the ROB head wedges at the first FENCE — **BLOCKER** (MA-5)

**Mechanism.** ADR §20 **M1** conjuncts both retire-gate facts on `sta_done`, which the PSQ sets
**only at the `write_addr` edge** (`PSQ:77`). A **VSQ-only placeholder** (FENCE, aq-load anchor —
ADR §10) takes "no PSQ slot, no credit" and **never calls `write_addr`** (`StoreUnit:117`), so
`sta_done` is permanently false.

- `PSQ:230` — `retire_ready` = "the oldest VSQ entry that is **live** … and **not yet (`sta_done`
  ∧ all cflows PSQ-resident ∧ its RAW check complete`)**". For a placeholder the three conjuncts are
  vacuously true, so "not yet (…)" is false → the placeholder is **always** in the candidate set →
  it is the frontier, forever.
- The walk stops at that pointer (`Block:80` I17; the VSQ reads it), so this is **not one stuck
  entry** — every store after the first FENCE becomes unretirable.

**The decisive evidence is an asymmetry inside one file:** `PSQ:228` qualifies `st_addr_ready` as
"the oldest VSQ entry **`(with store bytes)`** not yet fully address-visible" *and* gives it an
explicit barrier clause; **`PSQ:230`, two bullets later, has neither.** `Block:49` uses the same
"(with store bytes)" qualifier for `data_ready`. The **consumer** states the right rule
(`VSQ:16/:132/:108/:127` — "conjuncts 2 and 3 are vacuously true for it; its retire gate is exactly
`barrier_processed`"); the three files that **own the fold** do not.

**Why §20 M3 does not cover it.** M3 fixed the **FREE/DEALLOC** frontier's FENCE wedge (128 FENCEs
never returning `vsq_free`). `retire_ready` is the **fourth frontier**, and M3's own companion list
never re-touched it. **M3's liveness fix is partial** — 128 FENCEs still wedge the *retire* walk.

**Fix.** Add `(with store bytes)` / a placeholder carve-out to `retire_ready` at `PSQ §3.8`,
`Block §0 I17`, `Parent §3.4`. **Do not** fix it by letting `set_barrier_processed` set `sta_done` —
the PSQ owns that edge, no port exists, and it would falsely record a placeholder as "STA ran" for
`st_addr_ready`/`data_ready`.

### B-2 · a mid-allocation cancel strands `psLsElem − k` credits — **BLOCKER** (MA-6)

**Three live rules that jointly do not conserve:**
- **§20 M6(a)** — the credit release `nsLsElem − psLsElem` fires **once, at the call that begins the
  uop's allocation**, with "**no counter, no partial-release rule**";
- **§20 M6(d)** — `write_addr` is per-cflow, so `psLsElem` entries allocate across `psLsElem`
  **cycles**;
- **§15 R1** — the cancel return is **binary**: pre-STA ⇒ full `nsLsElem`; STA'd ⇒ `+1` per
  allocated entry, "and returns nothing extra".

A cancel after `k < psLsElem` calls **reached `write_addr`** (first branch n/a) but has only `k`
entries (second branch under-returns by `psLsElem − k`). Net `−nsLsElem + (nsLsElem − psLsElem) + k < 0`
→ monotone drift; `PSQ §6`'s "zero net drift" cannot pass.

**Reachability is legal, not hypothetical:** the run is explicitly multi-cycle (`PSQ:132`,
`StoreUnit:183`); **`PSQ:260`'s own intra-pass order is (1) `redirect_clean` … (4) `write_addr`**;
`PSQ:132`'s rule ("a slot named in this cycle's `redirect_clean` drops the write silently") plus the
StoreUnit kill filter prove the remaining calls never happen; and `PSQ:132`'s "double-STA =
protocol bug" makes the remainder unrecoverable. **Indivisibility is declared nowhere.**

**This is a defect in §20 M6's own ruling, not in its application** (§15 R1's taxonomy is missing
the partial-allocation case). **Fix:** latch `psLsElem` at the allocation-beginning call (already
known there, `PSQ:130`) and have mutator 4 return `+1` per freed entry **plus
`psLsElem_latched − k`** — homes: `PSQ §3.7`, §3.0's four-mutator sentence, `PSQ §2`'s
`sta_nsLsElem` row, and the ADR.

### B-3 · `tlb_hint_id` has no carrier — `C_TM` can never wake — **S1** (A4 R-1)

`Block:277`'s frozen `translate_result = (tag, paddr, fault, l1_hit, l1_data, memory_type, epoch)`
carries **no `tlb_hint`**, and `DTLBProbeCL_SubBlock_Spec.md` has **0** occurrences of it — yet
`LRQ:132` keys `C_TM`'s wake on "the DTLB response whose `tlb_hint` matches this entry's
`tlb_hint_id`", with **no other wake disjunct**. The predicate compares an id against a field the
response never carries → **every TLB-missed load cflow blocks forever**, `LRQSize` fills, generation
backpressure wedges the load path. Root cause is B-4 (the unauthored addendum).

### B-4 · the "DTLBProbeCL E2 addendum" was never authored — **S1, external** (MA-3)

ADR 0043 assigns live obligations **outward**: **§10 C-10** — `translate_req`'s `is_load` becomes a
3-valued `ld`/`st`/`atom_w` command "**owned by the DTLBProbeCL E2 addendum**"; **§17 `g-P4`** — "the
walk-drain signal's **name** is the DTLBProbeCL E2 addendum's". Plan-set-4 X-9 **gates the whole
translate-path pass** on it; the response records "**M13 — blocks Batch MEM**".

**No such artifact exists.** `DTLBProbeCL_SubBlock_Spec.md` (7.8 KB, pre-LSQv2) still declares
`translate_req(… is_load: bool …)` at `:17/:23/:56/:64-67`, `translate_result` with **5 fields** (no
`memory_type`, no `epoch`, no `tlb_hint`), `tag = "LQ index (loads) or LQSize+SQ index (stores)"`
(a different encoding from Block's `[is_sq][is_frag1][idx]`), "`DTLBPorts` upper bound = **5**", and
cites the **deleted** `LSQ_Block_Spec.md` as its parent — with a `## 5. Simplifications (TODO)`
section and no `§0–§9` skeleton.

**Six LSQv2 specs consume fields and a command class that no spec declares.** Consequences:
B-3 (`tlb_hint_id`), C-10's `atom_w` (a §6 test the TB calls **mandatory** with no implementing
artifact, A6b R-6), and `DTLBPorts` 5-vs-7.

### B-5 · the §20 record split's `ls_insts[]` gate lives in one file — **S1** (A6a R-2, A9b R-16)

The round-3 fix **added** `ls_insts[]`'s admission gate — but only at `Block:64`/`:177`/`:238`.
The conjunctions that **actually run admission** carry no such term: `VectorLSQ:100` and
`Parent:113` both read "VLQ-free ∧ MergeBuffer-slot-free". **Two normative statements of one
conjunction disagree**, and `ls_insts_free` occurs nowhere outside Block — so `BLK-09` (the defect
the restructure created) survives its own fix, and the gate's `depth` has **no value at either
sizing tier** and no §8 owner.

### B-6 · `sta_done` is never cleared on the normal path — M1's hole reopens on every VSQ-id reuse — **BLOCKER** (A1 R-2, verified by the main agent)

**ADR §20 M1 made `sta_done` load-bearing on both retire-gate facts, and the bit has no clearer
except the cancel path.**

- **Setter:** `PSQ:77/:130/:260` — set at the `write_addr` edge ("one bit per in-flight uop here").
- **Clearer:** the **only** clear in the whole set is `PSQ:220`, on the **cancel/redirect** path
  ("clear that uop's `nsLsElem_resv[vsq_id]` / `sta_nsLsElem[vsq_id]` / `sta_done[vsq_id]` records").
  I verified `PSQ §3.5` (the drain pop, where the entry is actually freed) contains **no** `sta_done`
  clear, and `Block:45` says only "…and **clear until then**" — which describes the *initial* state,
  not a FREE-edge clear. The admission edge (`PSQ:122`) latches `nsLsElem_resv` only.

**Consequence.** Store A occupies `vsq_id = k`, reaches STA (`sta_done[k] = 1`), drains and frees;
the VSQ recycles `k` to store B. **B is born with `sta_done[k] = 1`**, so
`cflow-resident` = `sta_done ∧ (zero cflows ⇒ vacuously TRUE)` = **TRUE**, and `raw-check-complete`
likewise → `visibility` and `retire_ready` **pass a pre-STA store**, a younger load releases its RAW
registration and completes, and B's late `write_addr` finds nothing in flight to nuke — **the exact
"retired load reading stale memory, unrecoverable" failure M1 was ruled to close, on the *second* and
every later occupant of every VSQ id.** `VSQSize = 128`, so it recurs every 128 stores.

**Fix (needs an architect ruling, not a text edit):** clear at the admission edge (symmetric with the
`nsLsElem_resv[vsq_id]` latch) or at FREE/DEALLOC; state it in Block `§0 sta_done` + `§2.6`, and PSQ
§2/§3.0; add a §7 obligation driving **two successive occupant uops of one VSQ id**.

### B-7 · four obligations routed outside the 15 files have **no home at all** (A10) — **S1 ×3**

A10 swept the blocks ADR 0043 obliges but no mechanism agent reads (15 obligations: **MISSING 5 ·
CONTRADICTED 4 · PARTIAL 2 · APPLIED 4 → 7 S1**). Four of its findings are of a kind the in-set
review cannot produce, because the defect is that **nothing anywhere owns the work**:

1. **ReadOperand never produces the vector operand set — and this one is not even registered.**
   Census over `ReadOperand_Block_Spec.md`: **0** hits for `base_vaddr`, `stride`, `idx_operand`,
   `vma_mask`, `old_vd`, `execute_vec*`, `vector`, `VLEN` — only the scalar
   `lsq_execute_base_data`/`_store_data` (`:81/:82`, §3.5 `:362`). Against claims at `Block:350/:377`,
   `LoadUnit:16/:59`, `StoreUnit:16/:54`, `VectorLSQ:23/:125`, `Parent:55`, all saying these are
   "**read by ReadOperand (Phase A)**".
   **Consequence: ADR §1's B-6 operand delivery — the mechanism the ADR calls the
   gather/scatter enabler — has no producer.** It appears in **no plan-set home list, not in
   `CONTEXT.md`, and not in `status.md`'s open register** — the only no-home item that is not even
   registered as debt.
2. **The §20 IQ-entry split** — `IQ_Block_Spec.md` has **0** of `entry_id`/`mb_index`/`dest_vec_reg`;
   its entry table (`:409`–`:430`) lacks them; **no LSQ→IQ write edge exists**. Registered in
   `status.md` but owned by nobody.
3. **§20's own addressing premise is false.** ADR:236 and `VectorLSQ:12/:70` claim the LSQ addresses
   the IQ "by the `iq_local_id`/`cluster_id` **every execute port carries**" — the vector rows
   (`Block:364/:365`, `LoadUnit:59`, `StoreUnit:54`, `VectorLSQ:47/:48`) carry **neither**; only the
   scalar rows (`Block:274/:275`) do. **So the IQ entry could not be named at vector issue even if it
   had the fields.**
4. **`create_vec_load` has no sink.** Declared at `Block:284`, `MergeBuffer:19/:56`, `Parent:70` (W15)
   — but `WriteBack_Block_Spec.md:49`–`:60` declares only `lsq_execute_resp_result : RegDataWidth`
   (`create_vec_load` = 0 hits) ⇒ **the VLEN load result reaches no `rf_write`.** No E-row, no Block
   §8 disposition.

**Also (S2):** **E5 is missing from the frozen-extension register** — plan-set-1 §1.4's *table*
(`:396`–`:401`) still enumerates **E1–E4 only**; the E5 correction sits in the preamble at `:50`, and
**`grep E5` in ADR 0043 = 0** while `LSQv2_Block_Spec` uses it 5×. **R-9:** `DTLBProbeCL:17`'s tag is
the pre-ADR-0022 additive scheme ("LQSize+SQ index") vs Block's `[is_sq][is_frag1][idx]` — so
**§20 M5's line-index semantics rest on a tag encoding the owning block does not have.**

**Verified clean by A10:** ADR 0041's supersession marker (`ADR 0041:12`, no live PSQ-slot
placeholder); ADR 0042's half-range compare ≡ `Block:58`; C-2 `amo_old_value` needs no external
edit; `O3_Execution`/`PhysRegFile`/`Scoreboard`/`top_spec` carry no LSQv2 obligation; no citation
falsely claims a `VecDispatchPorts` ruling.

### B-8 · ADR §20 **M3** has no Block-side text, and Block's own register says it does (A1 R-1) — **S1**

`Block:716` claims M3 lives at "§0 `PSQCredits` row / §2.6 single-owner bullet / §8 §15 R1 row" —
A1 measured **`uop_drained` = 0, `second trigger` = 0, `retire edge` = 0** at all three, no M3 row in
the §20 register (`:718`–`:727`), and the flows still state the **pre-ruling single trigger**
(`Block:507`, `:535`, `:539`). The **VSQ and PSQ are applied** — so this is a Block-only defect, and
the register's claim is a false self-attestation in the file that declares itself the vocabulary
authority. **Consequence:** a Block-only reader rebuilds the single-trigger form → placeholders get
no cflow pop → `vsq_free` never returns → 128 FENCEs wedge dispatch. (Pairs with B-1: **M3 is
incomplete in two different ways — no Block text, and the `retire_ready` frontier it never touched.**)

### B-9 · `DTLBPorts = 7`'s census charges only the store-side re-translation (A1 R-3) — **S1, OVERCLAIM**

`Block:248` charges the `+1` to the store-side entry-driven re-translation, while `LoadUnit:69/:212`
declares a **load-side** stale re-issue on the same wire; and `Block:212` ("vector path folded into
`LoadPorts`") contradicts `Block:218` ("the load-side Vector-LDU/coalesce **pipeline**") and
`LoadUnit:11` ("`LoadPorts` instances **plus** the coalesce stage"). **7 vs a legal 8, or the vector
path silently serializes.** Needs one sentence: is Vector-LDU a `LoadPorts` instance, and is the LRQ
stale re-issue a second `+1`?

### B-10 · §20 M5 is contradicted at the three declarations an implementer would read as normative — **S1** (A3a R-1, A8 U1/R-4, MA-1)

M5 re-employs the store-side `is_frag1` bit as the **cross-line line index**, because a cross-line
store's two cflows share one `idx` (the VSQ id) and `translate_result` echoes no `vaddr` — so the bit
is **the only discriminator**. M5's `Homes:` names StoreUnit §3.1 #3/§3.6 #2 + Block §2.1/§2.3, all of
which **are** correct (A3b verified every "distinct `idx`" / "collects both at s1" occurrence sits
inside an explicit STRUCK span). But the rule is *also* stated at three **unlisted** declarations,
and all three still carry the pre-M5 form:

| Site | Live text |
|---|---|
| `PSQ:237` (§1.3 — the **entry-driven re-issue output**) | "(tag = ADR 0022 `is_sq=1`/`is_frag1=0` — **the store side never sets `is_frag1`**, ADR §15 R4 …)" |
| `PSQ:61` · `PSQ:29` · `PSQ:266` · `PSQ:313` | "the store drain always presents `is_frag1 = 0`" · "**every store drain request and every store `translate_req` presents `is_frag1 = 0`**" |
| **`parent:79` — the `W4a` row** | payload `translate_req` re-issue — `… is_frag1=0` |

**Consequence:** an implementer taking PSQ §1.3 (or the `W4a` row) as the store-side tag form wires
`is_frag1 = 0` on a cross-line pair; both responses then share `idx` = the one VSQ id, and with no
`vaddr` echo the high-line PA **cannot be attributed** — the exact defect M5 exists to close, on the
re-translation path.

**Note on why the gates missed it:** A7a rated `W4a` **CLEAN** — the seam matrix checks name, payload,
key and bound, **not semantics**. A seam can agree and still be wrong.

**Fix:** add an M5 rider at `PSQ §1.3`, `PSQ:61/:266`, and `parent:79` — or, if the drain's bit is
genuinely always 0 (the drain rides the entry's own PA and needs no demux), **scope M5 explicitly to
`translate_req` only** so the two cases are distinguishable. A8 rates this **S2** unless PSQ §1.3 is
read as the tag's normative home, in which case **S1**. Either way it is a three-site text fix.

---

### Also recorded, one tier below blockers

- **`tlb_hint` / `field_idx` carriers** — A3b R-A + A6a R-1 independently: **SEGMENT store
  addresses are uncomputable** — `field_idx`/`chunk_idx` are on neither `execute_vec_store` nor
  §20 M4's shape tuple, and `grep field_idx` = 0 in LoadUnit/StoreUnit/Parent. Both reviewers name
  the **ADR's M4 field list** as the side that is wrong (written from the load-side formula).
- **LRQ `free` burst bound fails at both tiers** (A4 R-3): `free_width = 4` vs a maximal uop's
  `MaxFlowNum` LRQ entries (16 at parity, 64 at VLEN=512), all freed in one `squash_cancel`.
- **`kill_real_complete`'s payload is unroutable** (A4 R-4): `(tid, lrq_idxs)` cannot form the
  frozen `fu_real_complete(cluster_id, iq_local_id[, seqnum])`; the LRQ holds **no** IQ identity,
  there is no parent W-row, and the parent is the only legal firer of Block §3.1 outputs.
- **RAR's query budget** (A5-2): `RAR:108` budgets one query's worth of work per cycle against
  `reqs ≤ LoadPorts` (3) → 2 of 3 concurrent queries get no violation response → missed
  `flushAfter`. RAW solved the identical shape with `P0Slots`; RAR has no analogue.
- **Three fire producers → one `RAW:44` call/cycle with no named arbiter**, and `parent:80` (W4b)
  declares **no per-cycle bound** (A5-7/A5-8: also a payload mismatch — W4b has no `tid`, no
  `rob_idx`).

---

## 5. Honest open-item register

The plan-set requires every open item to carry **an owner** (`plans/2026-10-02-plan-set-lsq-v2-spec-set.md:79`).
A7c's census found **12 genuinely-open items with an owner** (legitimate) and **3 without**.

| # | Item | Class | Owner | Where |
|---|---|---|---|---|
| 1 | `[ring-distance-sizing]` — the `< VSQSize/2` proof for the two unpinned classes, or the `sq_snap` generation tag | **architect decision** | ✓ architect, alternatives named | `VSQ:319`, `§3.3b`, Block I19 |
| 2 | **The DTLBProbeCL E2 addendum** (E2 `memory_type`, epoch stamp, 3-way result incl. `tlb_hint_id`, 3-valued `cmd`, probe-skip, `DTLBPorts` = 7) | **external artifact never authored — blocks Batch MEM (M13)** | ✗ no owner beyond the addendum | `DTLBProbeCL_SubBlock_Spec.md` |
| 3 | **The LSQ→IQ interface requirement** (`entry_id`/`mb_index`/`dest_vec_reg` on the IQ entry) | cross-family requirement, **no owner** | ✗ recorded as "a requirement, not an edit" | `VectorLSQ:12/:70` |
| 4 | `ls_insts[]` depth — gate stated, **value** absent at both tiers | sizing parameter | ✗ no owner named | `Block:177/:195/:238`, `VectorLSQ:70` |
| 5 | `g-testplan` — the 15 `docs/block_testplan/` files | deferred batch (flag closed, work open) | ✓ ADR §17 | `Block:432/:584` |
| 6 | `[g-19-carry]` — the PSQ and StoreUnit each claim the *other* side carries the residue | register ambiguity | ✗ none | `PSQ:356`, `StoreUnit:303` |
| 7 | **The trap/exception/interrupt source class** on the redirect path | architect item (R3 Q-15) | ✗ **no other file names it as debt** — `vstart`'s three-case semantics unverifiable | `TB:106` |
| 8 | `g-P4`'s second half — the walk-drain signal's *name* | external naming debt, follows #2 | ✗ | `TB:175` |

**Register-discipline findings:** two `§8` headings carry "(register — all closed … unless noted)"
annotations — **both verified TRUE**. No §7 cell presents an open item. Two S2s remain: the
`VectorLSQ §8` heading omits §19/§20 though two of its items cite them, and `MergeBuffer:83` carries
a live "**FLAGGED FOR THE ARCHITECT** … *conditionally* sound" under `MergeBuffer:221`'s "**No
genuine open architect ruling remains in this file**".

### 5.1 The four items with **no home at all** (A10) — the most serious class

| Obligation | ADR source | Owner | Registered? |
|---|---|---|---|
| **The DTLBProbeCL E2 addendum** (3-valued `cmd`, E2 `memory_type`, epoch stamp, `tlb_hint_id`, `DTLBPorts=7`, tag re-spec) | §10 C-10, §17 `g-P4` | **none** — `find *addendum*` = 0 | yes (`status.md:2614`) |
| **ReadOperand's vector-operand production** (`base_vaddr`, `stride`, `idx_operand`, `vma_mask`, `old_vd`) | **§1** (B-6, the gather/scatter enabler) | **none** | **NO — not in any plan-set home list, not in `CONTEXT.md`, not in `status.md`** |
| **The §20 IQ-entry record split** (`entry_id`/`mb_index`/`dest_vec_reg`; `iq_local_id`/`cluster_id` on the vector ports) | §20 | **none** — "a requirement, not an edit" | yes (`status.md:25/:2615`) |
| **The WriteBack `create_vec_load` variant** (the VLEN load result's sink) | §11 Q40 / W15 | **none** — no E-row, no Block §8 disposition | **NO** |

All four are **outside the 15-file boundary**, which is exactly why three rounds of in-set review
did not see them. Two are not registered as debt at all.

### 5.2 Register hygiene

- **False attestations (re-tested):** A9a **4 false + 2 unachievable of 15**; A6b **4 false + 5 unachievable of 26** in the TB. None of A9a's false ones is load-bearing for a §3 rule. The class is **not closed** despite `docs/status.md` recording "6 false numeric self-attestations deleted" — a new instance appeared at `Block:593` (MA-8).
- **`status.md` itself has gone stale on one registered item:** it lists *"the plan-set Status line says COMPLETE but omits §15–§20"* — but `2026-10-03-plan-set-lsq-v2-refinement.md:3` now reads "COMPLETE (superseded by the ADR …) … **ADR 0043 §15–§20** … delivered … in the five-pass sequence". That fix landed; the register entry was never retired. (A record-layer lag of exactly the kind the set documents elsewhere.)
- **Plan-set record hygiene is the worst of the three layers** — see **§2.6** for the full A8
  checklist. In one line: **two of three plan-set Status lines are inaccurate now**, the declared
  **authority order puts plan-set-1 first and omits the ADR**, and plan-set-1 carries **0 supersession
  markers** over ~29–33 struck statements. This is the layer a reader reaches *before* the specs.

---

## 6. Process assessment — why five fix passes still leave the same class of defect

### 6.1 The instrument cannot see the failures it is failing to prevent

ADR §20's closing note **rules (process)** that a ruling is delivered as "a **per-ruling checklist**
— each ruling in this ADR names the files it must appear in — and verified by two mechanical gates:
(i) a live-open-flag census keyed on semantic status, and (ii) the W-row seam matrix."

**Measured on the ADR itself:**

| Quantity | Count |
|---|---|
| Normative bullets in §12–§20 (`^- **`) | **92** |
| Bullets in §12–§20 carrying a `Homes:` clause | **9** |
| … of which are inside §20 | **9** — i.e. **§12–§19 carry zero** |
| §20's own bullets | 39 |

So the mandated checklist exists for a minority of §20 and **none** of §12–§19 — **83 of 92 bullets
(90 %) are homeless.** And the two gates are blind to the failure by *construction*, in a way A8 put
precisely: **the gates validate the *specs*, never the *checklist*** — so a ruling with no homes-list
entry, or a homes-list entry pointing at the wrong section, is invisible to both.

The two blind spots run in **both** directions, and A8's full 31-citation enumeration produced an
example of each:

- **A listed home can be wrong:** `M6 → Block §2.3` (that section is *Ports*, 0 `write_addr`);
  `ORBSize → Block §2.3` (0 `ORBSize`); **`ORBSize → "ADR §2.3 (this section)"` (the ADR has no
  §2.3)**; `M1 → PSQ §3.1a` (**no such heading**).
- **An unlisted dependent can carry the whole consequence:** §6.2's table.

### 6.2 The proof: three independent reviewers, three methods, the same three unlisted dependents

| Ruling | Its `Homes:` list | The unlisted dependent that carries the consequence |
|---|---|---|
| **§20 M1** (`sta_done`) | "Block §0's two fact rows, PSQ §3.1a/§3.4/§3.8, **parent §3.4's frontier rows**" | **`parent:149`/`:153` — named home, rows still missing the conjunct** · the **VSQ** (A2b: "M1's Homes line does not name the VSQ — possibly the ADR's omission") · **RAW** (`grep sta_done` = 0) · `PSQ:229`'s `drain` |
| **§20 M5** (`is_frag1` → line index) | "StoreUnit §3.1 #3/§3.6 #2, Block §2.1/§2.3" | **the PSQ** (`:237/:61/:266` — sole emitter of the entry-driven re-issue) **and `parent:79`'s `W4a` row** — the latter found only by A8's full Homes enumeration (**B-10**) |
| **§20 M6** (per-cflow `write_addr`) | "PSQ §1.1/§3.1/§3.2, StoreUnit §3.1a/§3.2, Block §2.3" | **LQSupport** and **RAW** — the pre-M6 premise still **derives two hardware widths** (`LQSupport:34/:151`'s `alloc_width`, `RAW:44/:83`'s `p0Slots`) |

Note `parent §3.4` **is** a listed home and two of its rows still miss the conjunct — so even the
*listed*-home gate was not run against the **row** list, only against the section.

**And A8's full enumeration of all 31 `Homes:` citations found three *named* homes that are entirely
missing the ruling, plus one dangling:**

| Ruling | Named home | The problem |
|---|---|---|
| **M6** | `Block §2.3` | `Block §2.3` is **the Ports section** — **0** occurrences of `write_addr` |
| **ORBSize** (§20) | `Block §2.3` | **0** occurrences of `ORBSize` in that section |
| **ORBSize** (§20) | **"ADR §2.3 (this section)"** | **the ADR has no §2.3 at all** — a citation to a nonexistent section of the citing document |
| **M1** (§20) | `PSQ §3.1a` | **no such heading** in the PSQ (the file's STA section is §3.1) — a dangling home |

Score over all 31 citations: **27 APPLIED · 3 named-home MISSING · 1 dangling** — i.e. the homes-list
fails in *both* directions: unlisted dependents carry consequences **and** listed homes sometimes
point at the wrong section, a nonexistent section, or a section of the citing document itself.

### 6.3 The second structural defect: obligations routed outside the review's boundary

The 15-file review boundary is the natural scope of every in-set gate. Two classes of obligation sit
**outside** it and were therefore invisible to three rounds of in-set review:

1. **The E2 addendum** — assigned outward by §10 C-10, §17 `g-P4`, and gated on by two plan-generations. Never authored.
2. **The IQ-entry requirement** — §20 rules three fields onto the IQ entry and records it as "**an interface the LSQ requires of the IQ** (an external block; recorded as a requirement, **not an edit here**)". `IQ_Block_Spec.md` declares **zero** of them; no LSQ→IQ write edge exists anywhere; and `VectorLSQ:12/:70`'s claim that the LSQ addresses the IQ "by the `iq_local_id`/`cluster_id` **every execute port carries**" is **false for the vector ports** (those ids appear at the *scalar* rows in Block).

Both are now unowned work with no batch and no owner — a defect in the *ruling*, which no homes-list correction can fix.

### 6.4 What this review's own method added (and what it cost)

**Added:** splitting by **ruling batch** rather than file, and running three agents on the *relations* rather than a file, found things no file-scoped pass could — the W21 self-contradiction, the W5 payload-vs-callee shape loss, the `sq_phys_idx ≡ vsq_id` alias (consistent), the `sta_done` reach census, and the citation layer's overall *health* (which is itself a finding: the failure has moved on).

**Cost / failure modes of this review, recorded honestly:**
- **13 of 16 agents were killed by provider errors** (7 × HTTP 400, 10 × HTTP 429) mid-run; all were resumed from their transcripts rather than restarted, and one (A10) was first partly covered by the main agent. No report was lost.
- **One finding of mine was refuted by an independent reviewer**: my original MA-7 (M5 denied in Block/StoreUnit) was **over-called** — A3b showed those sentences are *scoped* to the v1 fragment role and every "distinct `idx`" occurrence is inside an explicit STRUCK span. **MA-7 is withdrawn as a set-wide contradiction**; only its PSQ half (MA-1) survives. A9b (reading without the ADR) called it S1; A3b (reading with it) refuted half of it. **Where two reviewers disagree, read the text.**
- **A concurrent session's independent review** (`review_2026-10-08-lsqv2-spec-adr0043-comprehensive-review.md`) converged with this one on B-1/B-2, on the E2 addendum, and on the homes-list being the binding constraint. It is cited only as *convergence*, never as authority.

---

## 7. Recommended fix order

**Tier 1 — correctness (fix before any implementation):**

1. **B-6 — `sta_done`'s missing clear.** Highest value: it is an *architect* decision (clear at the
   admission edge or at FREE/DEALLOC), and until it is taken **M1 is not closed**. Then state it in
   Block `§0`/`§2.6` + PSQ §2/§3.0, and add a §7 obligation that drives **two successive occupant
   uops of one VSQ id**.
2. **B-1** — `retire_ready`'s placeholder carve-out at `PSQ §3.8`, `Block I17`, `Parent §3.4`. One
   qualifier at three sites; do **not** touch `set_barrier_processed`.
3. **B-2** — latch `psLsElem` at the allocation-beginning call; extend §15 R1's cancel taxonomy with
   the partial-allocation case. Requires an **ADR §20 M6 amendment**, not just a spec edit.
4. **MA-12 / M1's reach** — add `sta_done` to `parent:149/:153`, `parent:152`'s gloss, `PSQ:229`
   (`drain`), the VSQ's walk read, and RAW's release key; restate `PSQ:224`'s "all four" claim; add
   the **VSQ to §20 M1's `Homes:`**. **Widen the census to four folds.**
5. **B-3 / B-4** — either author the **E2 addendum** (which fixes `tlb_hint_id`, `atom_w`,
   `DTLBPorts`) or **mark Block §8's attribution "not yet authored" and route M13 to the grill**.
   Leaving it as-is guarantees a broken `C_TM`.
6. **B-7** — give the four no-home obligations an owner and a blocking batch, starting with
   **ReadOperand's vector operand set** (the gather/scatter enabler, registered nowhere).
7. **B-5** — propagate `ls_insts_free` into `VectorLSQ:100`, `Parent:113`, and `VectorLSQ:184`'s
   test; then rule the depth.

**Tier 2 — S1s that block a single path each:** B-8 (M3's Block-side text, or amend `Block:716`);
B-9 (`DTLBPorts`: is Vector-LDU a `LoadPorts` instance?); `field_idx`/`chunk_idx` on the vector
execute ports (extend §20 **M4** — an ADR change); `RAW:118`'s `rob_idx` paragraph; A2a's R-1/R-2
(`parent:149/:153` — folded into item 4 above); A4's atomic alignment term; the LRQ `free_width`
burst; `kill_real_complete`'s route; RAR's query budget; `create_vec_load`'s WriteBack sink.

**Tier 3 — the residues and the record layer:** the six `§20 M2` "from `write_addr`" sites;
`ssid`/`storeList`/`TB:80` leftovers; `has_mask` at `Block:56/:175/:388`; `W21`'s title-vs-body;
`mark_committed`'s three arities; `[g-21]`'s owner; the four false attestations (incl. the new
`Block:593` one); `StoreUnit:7`'s `SQStoreCL §3.2` cite; `Block:71`'s I8 wording; plan-set-1's
missing supersession markers; `status.md`'s stale register entries.

**Tier 4 — process:** make `Homes:` mandatory for **every** ruling (not §20 only — §12–§19 carry
none), and require a **row-level** check *within* each named section, since all three PARTIALs in
§2.4 reached the section but not every row; add a third gate — an **unlisted-dependent search**, by
taking each shape-changing ruling and grepping the set for every file that reads or emits its inputs,
listed or not; move the external obligations into an explicit owner register with a blocking batch;
and restate §20's closing note to say that "the ruling is applied" ≠ "the concern is addressed"
(the set's own recorded lesson, which this review's B-6 and B-5 both demonstrate).

---

## Appendix — reviewer tallies

| Report | Area | Rows | APPLIED | PARTIAL | MISSING | CONTRADICTED | OVERCLAIM | S1 | S2 | S3 |
|---|---|---|---|---|---|---|---|---|---|---|
| A1-block | Block (normative core) | 107 | 68 | 12 | 3 | 2 | 5 | **3** | 12 | 22 |
| A2a-parent | LSQParentCL | 53 | 38 | 6 | 3 | 2 | 2 | **2** | 10 | 11 |
| A2b-vsq-vlq | VSQ + VLQ | 76 | 62 | 8 | 3 | 2 | 0 | **1** | 7 | 10 |
| A3a-psq | PSQ | 58 | 44 | 6 | 1 | 4 | 1 | **4** | 5 | 10 |
| A3b-storeunit-storeset | StoreUnit + StoreSetCL | 56 | 44 | 5 | 2 | 2 | 1 | **1** | 5 | 4 |
| A4-load | LoadUnit + Replay | 40 | 31 | 4 | 1 | 1 | 1 | **4** | 8 | 6 |
| A5-raw-rar | RAW + RAR + LQSupport | 29 | 23 | 3 | 0 | 2 | 1 | **2** | 6 | 5 |
| A6a-vector-mb | VectorLSQ + MergeBuffer | 37 | 20 | 9 | 2 | 3 | 2 | **3** | 7 | 8 |
| A6b-testbench | Testbench | 49 | 30 | 7 | 3 | 3 | 4 | **1** | 6 | 8 |
| A7a-wrow-seams | W-row seams | 30 seams | 24 clean | | | | | **1** | 4 | 5 |
| A7b-citations-rekey | Citations + re-keys | ~3,353 + ~150 | | | | | | **0** | 4 | 5 |
| A7c-live-open-census | Flag census | ~165 entries | 0 live opens | | | | | **0** | 2 | 2 |
| A8-planset-adr | Plan-sets + ADR | 114 | 79 | 9 | 7 | 2 | 9 | **0** | 8 | 14 |
| A9a-hygiene | Self-containment + hygiene | 15 files | | | | | | **3** | 7 | 8 |
| A9b-clarity | Clarity + coherence | 9 close + 6 skim | | | | | | **6** | 13 | 10 |
| A10-external | Blocks outside the 15 | 15 | 4 | 2 | 5 | 4 | — | **7** | 2 | 3 |
| **Main agent** | verification of contested findings, run directly | 13 recorded | | | | | | **4** (B-1, B-2, B-6, B-10's third site) | 3 | 2 |

*Counts are as reported by each reviewer; severity scales are the shared brief's. Cross-reviewer
duplicates are common by design (the brief asks every reviewer to report a defect whose home is in a
sibling file) — deduplicate on `file:line` before acting. **`_main-agent-findings.md` records all
13 of the main agent's own findings, including the one that was withdrawn** (MA-7's Block/StoreUnit
half, refuted by A3b — see §6.4).*

*Counts are as reported by each reviewer; severity scales are the shared brief's. Cross-reviewer
duplicates are common by design (the brief asks every reviewer to report a defect whose home is in a
sibling file) — deduplicate on `file:line` before acting.*
