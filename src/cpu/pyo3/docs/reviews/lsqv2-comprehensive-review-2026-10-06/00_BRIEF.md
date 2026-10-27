# BRIEF — LSQv2 comprehensive spec review (2026-10-06)

You are one of five family reviewers in a **read-only, evidence-based review**
of the 15 `LSQv2_*` CL block specs. Do **not edit any spec**. Your deliverable
is a findings report written to your assigned output path.

Working dir: `/home/chenpeng/gem5_workspace2`. Repo root for paths below is
`src/cpu/pyo3/docs/`.

## 1. What is under review

Three commits, all docs-only:

| commit | what it did |
|---|---|
| `edcbfe4d96` | ADR 0043 (gather/scatter cflow architecture) + Gate-2 cflow-era re-audit of all 15 specs |
| `343ccf84b6` | Gate-2 review fixes + ADR 0043 §12 R1–R4 + §13 R5/R6 |
| `f06637c911` | 2026-10-06 closure-review text pass + ADR 0043 §14 G-1…G-13 |

**Verified fact:** the 15 spec files are byte-identical between `f06637c911`
and `HEAD` (`git diff --stat f06637c911..HEAD -- block_spec_cl/ superpowers/`
returns empty). So the working tree **is** the artifact under review. Read
files from the working tree; use `git show` only to see what changed.

## 2. The five questions you must answer for your family

1. **FAITHFULNESS** — Is every mechanism/ruling that the authority documents
   actually present, in the right file, stated with the ruled content? Report
   anything ruled-but-absent, present-but-wrong, or present-in-the-wrong-place.
2. **SUPERSESSION** — Where the authority struck/amended something, is the old
   text actually gone (or clearly marked as a supersession note)? **Live stale
   text is a finding, and correctness-relevant stale text is a HIGH finding.**
   Grep for the retired terms, do not trust the fixlogs' "all superseded terms
   now clear" claims.
3. **CONSISTENCY** — Intra-file and cross-file. Same concept must have the same
   name, same rule, same direction, same owner everywhere. Record every
   divergent definition.
4. **SELF-CONTAINMENT** — Could an RTL implementer build from this family's
   specs alone (plus the Block spec + ADR)? Report undefined identifiers,
   producers with no spec'd producer, consumers with no spec'd consumer,
   signals in an interface table whose semantics are never defined, and any
   step that reads as underspecified.
5. **COHERENCE / IMPLEMENTABILITY** — Internal logic. Cycles, ordering
   contradictions, rules that cannot both hold, liveness holes, places where
   the text asserts a property it does not prove.

## 3. Authorities (read these first, in this order)

1. `superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
   — **THE binding design authority.** Read all of it (§1–§14; short, ~180
   lines). §12 R1–R4, §13 R5/R6, §14 G-1…G-13 are the most recent rulings and
   override earlier text where they conflict.
   - `## Status:` is `Accepted`.
   - **Caution:** §14's closing line about "the literal arithmetic did not
     conserve" and the `[g-20]` registration show that not every G-ruling was
     applied literally. Check the applied form against the ruling's intent.
2. `superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md` — Rev S1–S3.
   Its vector sections (§3) are marked historical/superseded by ADR 0043 S3,
   but **§1 (cross-fix conflicts) and §5/§6 (gate plan, ownership order) still
   bind** and its Status line claims "all Gate-A/B/C review fixes AND the
   2026-10-06 closure-review text pass are APPLIED".
3. `superpowers/o3_execute/CONTEXT.md` — term records. Its "LSQv2
   gather/scatter" section is the vocabulary authority for shared names.
4. Prior rulings ADR 0041 / ADR 0042 (same `adr/` dir) — check the
   partial-supersession notes added by `343ccf84b6`; a family agent touching
   barriers/age keys must confirm the supersession direction is correct.
5. Earlier response docs, for what was *claimed* applied:
   - `reviews/response_2026-10-05-gate2-cflow-spec-reviews.md`
   - `reviews/response_2026-10-06-lsqv2-closure-reviews.md`
   - The two fixlogs per family (see §5).
6. `reviews/audit_2026-10-04-gate2-consolidated.md` — the consolidated gap
   register: "true list 40 open / 37 g-IDs". Use it as the baseline for what
   is *known* open; a `[g-*]` item you find is only a finding if it is
   (a) not on that register, or (b) on it but the spec states it as resolved.

**Do not treat the response docs or fixlogs as authority.** They are claims.
Verify each claim against the raw spec text. `343ccf84b6` itself retracted 5
claims from the earlier consolidated record, so the record layer has a history
of overstating.

## 4. Work method (per family)

1. Read the authority set (§3 items 1–4).
2. Read your family's specs **in full** (they are short: 150–620 lines each).
3. Read your family's two fixlogs (the mechanism-change tables) and the
   matching section of `response_2026-10-06-lsqv2-closure-reviews.md` §2.
4. For each authority ruling that touches your family, locate its home in the
   spec and judge it. Build a ruling→spec coverage table.
5. **Grep-driven supersession audit.** Build the retired-term list from the
   authorities (e.g. `vec_inactive`, `born-vec_inactive`, `paddr2`,
   `st_data_ready_vec`, `set_can_wb_range`, `LQ==VLQ` / `LRQ==VLQ`,
   `numLsElem` used as an allocated count, `promoted(` as a predicate,
   `reg_offset`, `ByteMaskW`, `flowNum` as a runtime count, `is_fence_store`
   dual-class, `tlb_miss` RAW payload, Scalar/Vector `LRQSize` tie, "keep-window",
   "capped by `vl`-derived participation", "dies with it", "parked uop holds
   its entry" for the *visibility* case). Grep each across **all 15 specs**,
   and classify every hit as: live (finding) / supersession note (ok) / a
   different, still-valid referent (state which).
6. Cross-check every name that two families share. The shared-name contract
   carried by `343ccf84b6` is: `uop_id := (entry_id, uop_idx)`; `sq_phys_idx`
   = VSQ id; `sq_snap` = pre-own-reserve VSQ id. Any spec still using
   `uop_id` for the *architectural* pair `(rob_idx, uopIdx)` is a finding.
7. Cross-check the numbers the authorities fix (bank geometry `VLENB`; `banks
   = VLENB`; `bankaddr` width `log2(64/VLENB)`; `PSQCredits = PSQSize+ORBSize`;
   `PSQSize ≥ MaxFlowNum`; `LRQSize ≥ MaxFlowNum`; `RARSize ≥ 2·MaxFlowNum`;
   `MB ≥ 8`; `K = DcacheWritePorts`) against every occurrence in the family.

## 5. Family assignments

| Family | Files | Fixlogs |
|---|---|---|
| **Block** | `block_spec_cl/LSQv2_Block_Spec.md` | `fixlog_2026-10-05-gateABC-block.md`, `fixlog_2026-10-06-textpass-block.md` |
| **S store** | `block_spec_cl/LSQv2_{PhysicalStoreQueue,VirtualStoreQueue,StoreUnit}_SubBlock_Spec.md` | `fixlog_2026-10-05-gateABC-S-store.md`, `fixlog_2026-10-06-textpass-S-store.md` |
| **L load** | `block_spec_cl/LSQv2_{VirtualLoadQueue,LoadQueueReplay,LoadUnit}_SubBlock_Spec.md` | `fixlog_2026-10-05-gateABC-L-load.md`, `fixlog_2026-10-06-textpass-L-load.md` |
| **V vector** | `block_spec_cl/LSQv2_{VectorLSQ,MergeBuffer}_SubBlock_Spec.md` | `fixlog_2026-10-05-gateABC-V-vector.md`, `fixlog_2026-10-06-textpass-V-vector.md` |
| **P parent** | `block_spec_cl/LSQv2_{LSQParentCL,LQSupport,LoadQueueRAR,LoadQueueRAW,StoreSetCL}_SubBlock_Spec.md` + `block_spec_cl/LSQv2_TestbenchInjection_Spec.md` | `fixlog_2026-10-05-gateABC-P-parent-support.md`, `fixlog_2026-10-06-textpass-P-parent-support.md` |

The **Block spec is the vocabulary authority** for all families (its §0 term
rows, §2 parameter/width tables, §3.5 payload tables, §3.6 publication table,
§6 control flows, §8 struck-row table). If your family disagrees with the
Block spec, say which one is right and why — do not silently defer.
Note that the Block agent also owns judging whether Block's own authority role
is well-founded (does the Block spec actually contain what the families cite it
for?).

## 6. Output

Write to `reviews/lsqv2-comprehensive-review-2026-10-06/<your-file>.md`
(filename given in your task). Use exactly this skeleton:

```markdown
# <Family> family review — LSQv2 spec set (2026-10-06)

**Files reviewed:** <list, with line counts>
**Authority read:** <list>

## Verdict
<one short paragraph answering each of the 5 questions for this family.>

## Ruling → spec coverage table
| Authority ruling | Home in spec (file:line) | Applied as ruled? | Note |
|---|---|---|---|
(one row per ruling that touches this family; use `—` for line if absent)

## Findings
| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
(| `<FAM>-n` | BLOCKER/HIGH/MEDIUM/LOW/EDITORIAL | | ≤2 sentences + ≤2 quoted lines | ADR §X / fixlog row | |

## Supersession grep audit
| Retired term | Hits in family | Classification | File:line |
|---|---|---|---|

## Cross-family claims this family makes about another family's spec
| Claim (file:line) | About | True at HEAD? | Evidence |
|---|---|---|---|
(these are the highest-value rows — the other reviewers cannot see them)

## Items I checked and found clean
<short list, so the main agent does not re-do the work>
```

Report **only** in this file; keep your final chat message to ≤15 lines
(summary + the finding counts by severity + the single most important finding).

## 7. Evidence discipline

- Every finding needs a `file:line` and (where the defect is textual) a short
  quoted fragment. Line numbers must be from the **working tree**.
- Verify before you report: re-grep the exact string before writing the row.
  A finding that turns out to be a mis-read wastes the whole panel's time.
- Distinguish **defect** from **open gap**. An ADR-silent item already flagged
  `[g-N]` and listed on the consolidated register is not a defect — unless the
  spec states it as settled, or the gap blocks implementation of a *ruled*
  mechanism. Say which.
- Do not invent mechanism. If you think a design decision is wrong, phrase it
  as "the spec does not state X, and without X the RTL cannot decide Y".
- Be adversarial about the *positive* claims too: where the text says
  "verified", "proven", "no live uses", "closed", check whether it is.
