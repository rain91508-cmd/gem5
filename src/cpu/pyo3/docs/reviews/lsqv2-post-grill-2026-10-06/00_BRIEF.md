# BRIEF — LSQv2 spec review **after** the `[g-*]` grill and the final rulings (2026-10-06, wave 3)

You are one of six reviewers in a **read-only, evidence-based review** of the 15
`LSQv2_*` CL block specs at HEAD. **Do not edit any spec.** Your deliverable is a
findings report written to your assigned output path.

Repo root for all paths below: `src/cpu/pyo3/docs/`. Working dir:
`/home/chenpeng/gem5_workspace2`.

## 0. Why this review exists (what is different from the last one)

Five reviews were run at `f06637c911`
(`reviews/lsqv2-comprehensive-review-2026-10-06/`) and one at the Gate-A/B/C
batch. Their findings were then applied in **two large doc commits**, and two
further ADR sections were written:

| commit | content |
|---|---|
| `62797e0b89` | wave-2 fix pass — ADR §14's seven amendments + §15 R1–R5 + ~92 review findings, all 15 specs |
| `148ebc5a0b` | ADR 0043 §16 + §17 — all **36** open `[g-*]` grill items ruled |
| `0443565e1c` | the `[g-*]` grill **applied** to all 15 specs (+ ADR §18, three architect rulings) |
| `eabc1d9e62` | ADR §19 — the **final two** flags ruled; applied to 4 specs |

ADR 0043's own Status line now claims: *"ALL SECTIONS APPLIED to the 15 `LSQv2_*`
specs; ZERO OPEN FLAGS … The pass found three defects the per-file waves had
missed, all via cross-file checking."*

**The question this review answers is therefore not "is the set close?" — it is
"is the set NOW faithful, consistent, self-contained and coherent, after a very
large machine-applied edit."** Two specific hazards, both already observed in
this project's history:

1. **The record layer overstates.** `343ccf84b6` retracted 5 claims from the
   prior consolidated record. Assume the fixlogs and the ADR Status line are
   *claims*. Verify each against raw spec text.
2. **A big mechanical edit creates new cross-file divergence** (a term renamed in
   4 files and missed in the 5th; a rule applied in the producer and not the
   consumer; a deletion that orphans a citation). The last pass found three of
   exactly this kind — look for the fourth.

## 1. The five questions (answer all five for your family)

1. **FAITHFULNESS** — Is every mechanism/ruling the authority documents actually
   present, in the right file, with the ruled content? Report ruled-but-absent,
   present-but-wrong, present-in-the-wrong-place.
2. **SUPERSESSION** — Where the authority struck/amended/deleted something, is the
   old text actually gone, or clearly marked as a supersession note? **Live stale
   text is a finding; correctness-relevant stale text is HIGH.** Grep the retired
   terms; do not trust "all superseded terms now clear".
3. **CONSISTENCY** — Same concept ⇒ same name, same rule, same direction, same
   owner, everywhere. Record every divergent definition.
4. **SELF-CONTAINMENT** — Could an RTL implementer build from this family's specs
   alone (plus the Block spec + ADR)? Report undefined identifiers, producers with
   no spec'd producer, consumers with no spec'd consumer, interface signals whose
   semantics are never defined, steps that read as underspecified.
5. **COHERENCE / IMPLEMENTABILITY** — Cycles, ordering contradictions, rules that
   cannot both hold, liveness holes, assertions the text does not actually prove.

## 2. Authorities (read in this order; ADR 0043 is binding)

1. **`superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`**
   — **THE binding authority.** Read **all** of it (§1–§19). The later sections
   override earlier ones where they conflict: §12 R1–R4 · §13 R5/R6 · §14 G-1…G-13
   **plus its four AMENDMENTS** (G-1, G-3, G-10, G-12) and the R4/R3 amendments ·
   §15 R1–R5 · §16 (g-1…g-L15, batches 1–2) · §17 (batches 3–4 + singletons) ·
   §18 (the three closing rulings) · §19 (the final two).
   Note the *internal* override chain — e.g. §15 R4 **deletes** the UnalignQueue
   that §11 and §14 G-13 describe; §15 R1 **supersedes** G-10's wording; §16
   `g-L11` adds a **fifth** frontier to the four of §14 G-3. A spec that applied
   the earlier section and not the later one is a finding.
2. **`superpowers/o3_execute/CONTEXT.md`** — term records; its "LSQv2
   gather/scatter" section is the vocabulary authority for shared names.
3. **`superpowers/o3_execute/adr/0041-*.md`** and **`0042-*.md`** — check the
   partial-supersession notes; ADR 0041's PSQ-slot placeholder shape is superseded
   for pure placeholders by ADR 0043 §10, and ADR 0042 owns the age-key/half-range
   discipline ADR 0043 §14's R4 amendment builds on.
4. **The immediately-preceding review of this same spec set**, for the findings the
   two fix commits claim to have fixed:
   `reviews/lsqv2-comprehensive-review-2026-10-06/00_CONSOLIDATED_REVIEW.md`,
   `00_MAINAGENT_REVIEW.md`, and the per-family `NN_*.md`.
   **For each finding in your family's prior report: go to the spec and check
   whether it is actually fixed.** Report a finding that is claimed-fixed-but-still-live.
5. **The claim documents** (treat as claims, never authority):
   `reviews/fixlog_2026-10-06-grill-<fam>.md`,
   `reviews/fixlog_2026-10-06-fixpass-<fam>.md`,
   `reviews/fixlog_2026-10-06-textpass-<fam>.md`,
   `reviews/response_2026-10-06-lsqv2-closure-reviews.md`,
   `reviews/response_2026-10-06-lsqv2-wave2-reviews.md`,
   `audit_2026-10-04-gate2-consolidated.md` (the gap register; note the Block
   fixlog itself flags this register as **stale** on the now-closed ids — do not
   use it to excuse a live defect).
6. The plan-set `superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md` —
   §1/§5/§6 still bind; its vector §3 is historical.

## 3. Work method

1. Read ADR 0043 **in full** and the Block spec in full, before your family files.
2. Read your family's files **in full** (150–620 lines each).
3. Build a **ruling → spec home** coverage table for every ruling that touches
   your family. Include the §16/§17/§18/§19 grill rulings and the four §14
   amendments — that is the newest, least-reviewed text.
4. **Grep-driven supersession audit.** Grep each retired term across **all 15
   specs** (not just your family) and classify every hit: `live` (finding) /
   `supersession note` (ok) / `different, still-valid referent` (say which).
   Retired-term seed list — the authorities delete or supersede at least:
   `UnalignQueue`, `uq_pending`, `xhold`, `paddr2`, `memory_type2`, `ByteMaskW`,
   `vec_inactive` (born-`vec_inactive` PSQ convention), `st_data_ready_vec`,
   `numLsElem` used as an allocated/reserved count, `set_can_wb_range`,
   `promoted(` as a predicate, `reg_offset`, `flowNum` as a *runtime* count,
   `is_fence_store` dual-class, the `tlb_miss` RAW payload field,
   the `LRQSize == VLQSize` tie, `rar_reg`, `sc_released` / `non_spec_release`,
   `possible_load_violation`, `reqNum`, `lsqIdxStart`/`lsqIdxEnd`,
   "parked uop holds its entry" for the *visibility* case, the role-6b load park,
   the `[g-20]` VSQ-computes-`credit_return` form, `W6` (as a cited row that may
   not exist), `sq_phys_idx` used for a PSQ/ORB *entry* id.
   For each retired term also grep the **near-miss** spellings a mechanical rename
   would leave behind (e.g. `UnalignQueue` vs `Unalign` / `unalign_queue`).
5. Cross-check the shared-name contract: **`uop_id := (entry_id, uop_idx)`**;
   **`sq_phys_idx` = the VSQ id** (one key space); **`sq_snap` = a VSQ id taken
   before the instruction's own reserves**; **`ps_idx`/`orb_idx` = entry ids,
   never ages**. Any spec using `uop_id` for the architectural pair
   `(rob_idx, uopIdx)`, or `sq_phys_idx` for a PSQ entry, is a finding.
6. Cross-check every number the authority fixes, against every occurrence in your
   family: banks = `VLENB`; `bankaddr` width `log2(64/VLENB)`; one beat per cflow;
   `PSQCredits = PSQSize + ORBSize` (init); `PSQSize = 4·MaxFlowNum`;
   `ORBSize = PSQSize/4`; `NSQSize = MaxFlowNum`; `VecUopEntries = uopNum_max = 8`;
   `LRQSize ≥ MaxFlowNum`; `MB ≥ 8`; `K = DcacheWritePorts`; `DTLBPorts = 7`;
   `FlowIssueRate = 1`; `LFSTEntries = 2^SSID`; scalar store `nsLsElem = 2`,
   scalar load `= 1`.
7. **Adversarial on the positive claims.** Where the text says "verified",
   "proven", "no live uses", "closed", "by construction", "0 occurrences" — check
   it. Several such claims in this set have already been wrong once.

## 4. Output — write to your assigned path, exactly this skeleton

```markdown
# <Family> family review — LSQv2 spec set (2026-10-06, post-grill)

**Files reviewed:** <list, with line counts>
**Authority read:** <list>

## Verdict
<one short paragraph per question §1.1–1.5, for this family>

## Ruling → spec coverage table
| Authority ruling | Home in spec (file:line) | Applied as ruled? | Note |
|---|---|---|---|
(one row per ruling touching this family; `—` for line if absent)

## Findings
| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
| `<FAM>-n` | BLOCKER/HIGH/MEDIUM/LOW/EDITORIAL | | ≤2 sentences + ≤2 quoted lines | ADR §X / fixlog row | |

## Supersession grep audit
| Retired term | Hits in family | Classification | File:line |
|---|---|---|---|

## Prior-review findings: fixed or not
| Prior finding ID | Claimed fixed by | Still live at HEAD? | Evidence |
|---|---|---|---|

## Cross-family claims this family makes about another family's spec
| Claim (file:line) | About | True at HEAD? | Evidence |
|---|---|---|---|
(these are the highest-value rows — no other reviewer can see them)

## Items checked and found clean
<short list, so the main agent does not redo the work>
```

Report **only** in this file. Keep your final chat message to ≤12 lines: family,
finding counts by severity, and the single most important finding.

## 5. Evidence discipline

- Every finding needs a **working-tree `file:line`** and, where the defect is
  textual, a short quoted fragment (≤2 lines).
- **Re-grep the exact string immediately before writing the row.** A finding that
  turns out to be a mis-read wastes the whole panel's time.
- Distinguish **defect** from **known-open gap**. A mechanism the ADR does not
  rule and that is still flagged `[g-N]` is not a defect — *unless* the spec states
  it as settled, or it blocks implementation of a mechanism that IS ruled
  (then say exactly that). `[g-7]`/`[g-9]`/`[g-10]` are ruled in §18/§19; `[g-20]`
  is closed by §15 R1.
- Do not invent mechanism. If a design decision looks wrong, phrase the finding as
  "the spec does not state X; without X the RTL cannot decide Y".
- Prefer 10 certain findings over 40 speculative ones. **Severity:** BLOCKER =
  an implementer cannot proceed / a correctness rule is contradictory;
  HIGH = correctness-relevant stale text, or a ruled mechanism absent/wrong;
  MEDIUM = consistency/self-containment defect with a workaround;
  LOW/EDITORIAL = naming, citation, wording.
