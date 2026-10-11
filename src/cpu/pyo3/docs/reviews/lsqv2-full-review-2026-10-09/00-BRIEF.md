# LSQv2 full-set review — brief (2026-10-09)

Session: independent comprehensive review of the LSQv2 spec set against ADR 0043 and the
related plan-sets. **Review only — no spec, ADR, CONTEXT or code edits.** Each reviewer
writes exactly one file in this folder and returns a short summary.

## 1. What is being reviewed (the deliverable)

The 15 LSQv2 specs, `src/cpu/pyo3/docs/block_spec_cl/`:

| alias | file | lines |
|---|---|---|
| `Block` | `LSQv2_Block_Spec.md` | 779 |
| `PSQ` | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | 388 |
| `VSQ` | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | 332 |
| `StoreUnit` | `LSQv2_StoreUnit_SubBlock_Spec.md` | 311 |
| `StoreSet` | `LSQv2_StoreSetCL_SubBlock_Spec.md` | 239 |
| `MB` | `LSQv2_MergeBuffer_SubBlock_Spec.md` | 236 |
| `Parent` | `LSQv2_LSQParentCL_SubBlock_Spec.md` | 297 |
| `VecLSQ` | `LSQv2_VectorLSQ_SubBlock_Spec.md` | 252 |
| `LoadUnit` | `LSQv2_LoadUnit_SubBlock_Spec.md` | 307 |
| `LRQ` | `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | 263 |
| `LQSupport` | `LSQv2_LQSupport_SubBlock_Spec.md` | 166 |
| `VLQ` | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | 199 |
| `RAW` | `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | 220 |
| `RAR` | `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | 194 |
| `TBInject` | `LSQv2_TestbenchInjection_Spec.md` | 177 |

## 2. Authority (what "correct" means)

Read in this order; the spec is the thing under test, never its own evidence.

1. **ADR 0043** — `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
   (317 lines, 168 KB; **later sections amend earlier ones**). Section map by line:
   §1 21 · §2 29 · §2a 37 · §3 41 · §4 45 · §5 51 · §6 55 · §6a 59 · §7 69 · §7a 73 · §8 77 ·
   §9 89 · §10 93 · §11 109 · §12 123 · §13 132 · §14 143 · §15 168 · §16 176 · §17 190 ·
   §18 201 · §19 211 · **§20 219** (the six- and five-review grills, `G-1`…`G-22` + `M*` +
   id-less bullets) · Consequences 291 · Rejected alternatives 302.
2. **Plan-sets** — `docs/superpowers/plans/2026-10-02-plan-set-lsq-v2.md`,
   `2026-10-02-plan-set-lsq-v2-spec-set.md`, `2026-10-03-plan-set-lsq-v2-refinement.md`,
   `2026-10-01-plan-set-lsq-spec-resync-dead-ports.md`.
   A plan that was later superseded by an ADR ruling is *not* a defect in the spec — cite the
   ruling that supersedes it before calling a plan mismatch a finding.
3. **`docs/superpowers/o3_execute/CONTEXT.md`** (166 KB — grep, do not read whole) for vocabulary.
4. The specs themselves.

A ruling presented as *open* in the spec, but already decided in §12–§20, is a faithfulness
defect of the highest class: an implementer reads the spec.

## 3. Review axes (the five questions the user asked)

- **A — Faithfulness.** Every design change decided in ADR 0043 (§1–§20) and the plan-sets is
  actually present in the spec, at the site an implementer would look for it — not merely at the
  site the ruling *named*. `Homes:` is a floor, never a ceiling: check the *consumers* too.
- **B — Consistency.** Producer→consumer agreement across the 15 files: field/record names,
  widths, cycle timing, handshake protocols, state ownership (who sets, who clears), formulas and
  predicates, cross-references (`file:line` and `file §n` citations), and the same rule stated
  twice with different content.
- **C — Self-containment.** A reader who has only the 15 files can implement: no undefined term,
  no predicate used but never defined, no obligation whose owner lives outside the set without a
  pointer to the owner's spec, no citation to a section that does not exist.
- **D — Logical coherence.** Does the mechanism actually work as written: reachability of every
  state, no wedge/deadlock (credits, frontiers, drain order, squash ranges, backpressure),
  sizing assertions that hold at *every* legal configuration, invariants that are not vacuous,
  and no rule whose stated consequence contradicts another rule's precondition.
- **E — Clarity.** Normative force (must/should/may), hedges that hide a decision ("roughly",
  "typically", "TBD"), 5000-character table cells, undefined abbreviations, bold/structure noise,
  tables that render malformed.

## 4. Evidence rules (non-negotiable — these killed previous rounds)

1. Every finding cites `file:line` **you verified yourself** by reading that line (or
   `grep -n` on the exact phrase). Never reuse a line number from a previous review or ADR note —
   line drift already caused a false "fabricated quote" verdict this cycle.
2. Quote the spec **verbatim**, ≤ 10 lines per quote. A finding without a verbatim quote is an
   opinion, not a finding.
3. Before reporting "X is absent", grep for every plausible spelling (`sta_done`, `staComplete`,
   `tlb_hint`, `epoch`, and their snake/camel variants). Report the grep you ran.
4. Distinguish **stated** (the spec says it) from **derived** (you inferred it) from **absent**.
   A coherence finding must show the chain: premise quote → inference → contradiction quote.
5. Do not re-report an item closed in §20 or by the `1d3c55aaca` / `47453ac276` fix passes unless
   it is *live in the tree at HEAD*. Check `git log -1 --stat` for the file if in doubt.
6. Refute, don't soften: if you cannot prove a suspected defect, say so and drop it.
7. **Fabrication check**: if you cite the ADR, quote the ADR. If a sentence you expected is not
   there, report it as absent — do not paraphrase a neighbour into being what you wanted.

## 5. Severity

- **BLOCKER** — as written the spec is not implementable, or the mechanism is unsound
  (wedge, lost/duplicated credit, unrepresentable state, vacuous invariant, contradiction that
  forces two different behaviours at the same cycle).
- **MAJOR** — a ruled design change missing from a site an implementer must read, wrong owner,
  wrong width/formula, or an obligation with no home anywhere.
- **MINOR** — local inconsistency, bad citation, undefined term used once, weak normative force.
- **NIT** — wording, formatting.

Also tag each finding with its axis (`A`/`B`/`C`/`D`/`E`) and, for axis A, with the ADR section or
plan id it restores.

## 6. Report format (per reviewer)

```
# <your slice> — LSQv2 review 2026-10-09
## Verdict (3-5 sentences: is your slice faithful / consistent / self-contained / coherent?)
## Findings
### F-01 [BLOCKER][D] <one-line title>
- Where: `VSQ:123` (+ other sites)
- Quote: "<verbatim>"
- Why it is a defect: <premise → inference → contradiction, with quotes>
- Restores: ADR 0043 §20 G-14 / plan-set S3 §…
- Fix direction: <functional, not prose rewriting>
## Checked and clean (list what you verified and found OK — same evidence rules)
## Not covered / out of reach (state the boundary honestly)
```

Number findings `F-01…` within your file; the consolidator re-keys them globally.

## 7. Known blind spots to attack (from `status.md` and the 2026-10-08 reviews — verify, do not trust)

1. Per-ruling `Homes:` clauses under-scope *dependents* (producer/reference sites); 45 rulings in
   §20, 23 `Homes:` clauses historically. `tools/diag/homes_dependent_census.py` is GATE 3 — run it,
   then **try to defeat it** (id-less bullets, two `Homes:` formats, prefix-vs-stem aliasing).
2. Three rulings were previously *ruled but never applied at their own named home* (`G-10`, `G-11`,
   `G-12`) and only adversarial checking caught them. Re-check that class: for every §20 ruling, does
   each named home contain the change?
3. Obligations that live **outside** the 15 files: `DTLBProbeCL_SubBlock_Spec.md` (E2 addendum:
   `memory_type`/`epoch`/`tlb_hint`/`atom_w`), `IQ_Block_Spec.md` (record split, `mb_index`,
   `dest_vec_reg`, `iq_local_id`/`cluster_id`, `uopNum`). Grep them at HEAD — do not reuse the 2026-10-08 counts.
4. The v1 spec set (`LSQ_Block_Spec.md`, `LQCoreCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md`,
   `LSQParentCL_SubBlock_Spec.md`, `StoreSetCL_SubBlock_Spec.md`) still sits beside v2 in the same
   directory. Check whether an implementer can tell which is authoritative.
5. Sizing/premise assertions stated as unconditional ("at every tier") that are false at a minimal
   configuration; single-call premises that still derive two hardware widths.
6. The `§8` open-marker/register layer must be empty of ruled-open flags; the `is_before` predicate
   (once inverted) and `is_after` (once undefined) are the ~71-use frontier gate for the whole set.

## 8. Reporting

Write your report to `docs/reviews/lsqv2-full-review-2026-10-09/<your-slug>.md`.
Return to the orchestrator ≤ 30 lines: verdict, then one line per BLOCKER/MAJOR
(`F-nn [sev] file:line — title`). Everything else stays in the file. Do not edit any file
outside your own report. Do not run the CL model or tests unless your task says to.
