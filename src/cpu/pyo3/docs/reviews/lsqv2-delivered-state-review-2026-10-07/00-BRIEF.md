# Shared brief — LSQv2 delivered-state review (2026-10-07)

## The question being answered

Two things, for the **whole** LSQv2 spec set:

1. **Fidelity** — has every design change in **ADR 0043** (`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`, §1–§20)
   and its **related plan-sets** (`docs/superpowers/plans/2026-10-02-plan-set-lsq-v2.md`,
   `2026-10-02-plan-set-lsq-v2-spec-set.md`, `2026-10-03-plan-set-lsq-v2-refinement.md`)
   been faithfully updated into the 15 `docs/block_spec_cl/LSQv2_*.md` specs?
2. **Quality** — is the resulting spec set **consistent, clear, self-contained and logically coherent**?

## The artifact under review (the "delivered state")

The 15 specs, at git `HEAD` = `27a31556db`:

```
docs/block_spec_cl/LSQv2_Block_Spec.md                        (747 lines — normative core: §0 concepts/invariants, §2 parameters, §3 interfaces, §6 flows, §7 validation)
docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md         (281)
docs/block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md   (323)
docs/block_spec_cl/LSQv2_VirtualLoadQueue_SubBlock_Spec.md    (196)
docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md  (357)
docs/block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md     (255)
docs/block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md        (217)
docs/block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md        (192)
docs/block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md            (305)
docs/block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md           (305)
docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md         (234)
docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md           (252)
docs/block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md          (234)
docs/block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md           (164)
docs/block_spec_cl/LSQv2_TestbenchInjection_Spec.md           (176)
```

Every `LSQv2_*_SubBlock_Spec.md` uses the skeleton
`§0 Inherited Frozen Decisions · §1 Interfaces · §2 Internal State · §3 Functionalities ·
§4 Timing · §5 Simplifications/Out-of-Scope · §6 Test Obligations · §7 v1 Delta · §8 Open Items`.
`LSQv2_Block_Spec.md` uses `§0–§9` with a different mapping (§2 parameters, §3 interfaces,
§6 flows, §7 validation, §8 v1 delta/retirement, §9 CL conventions).

## Method (mandatory — follow it exactly)

**A review finding is only valid if it is read from the current text.** A
`~~struck~~` sentence, a tombstone, a correction note, or a "CLOSED:" label is
**not** evidence that the thing is fixed — read the live normative statement
around it. Conversely, a note that says "RULED" is a *claim*; check the live
body of the spec carries the mechanism.

**Iron rule: the spec is the source of truth for the design; the ADR is the
source of truth for what the design *is*.** A disagreement between ADR and spec
is a finding — say which side is wrong and why.

**Procedure per assigned ADR section:**

1. Read your ADR section(s) end to end. Extract **every normative requirement** as
   a separate numbered item — one line each, stated as a checkable claim
   ("the PSQ entry ctrl gains `xlate_epoch`, written by `write_addr`, read by §3.9").
   Ignore pure history/motivation prose, but do **not** ignore an amendment rider
   (e.g. "AMENDED by §20 M2 …"), a "RULED" bullet, or a supersession marker —
   those are normative.
   Aim for completeness: a section can hold 5–40 requirements.
2. For **each** requirement, find its home(s). The ADR often names them
   ("Homes: PSQ §1.1/§2/§3.0/§3.7, VSQ §1.1, parent W1") — **go read those exact
   places**, and also grep the whole 15-file set for the mechanism's key tokens.
   Cross-file rulings are the known failure mode: a fix lands where the ruling was
   *named* and stops before the site that *references* it, and the referencing
   site is frequently the **producer**, not the consumer. So check both ends.
3. Classify each requirement:

   | Verdict | Meaning |
   |---|---|
   | **APPLIED** | present and correct in every home the ruling names |
   | **PARTIAL** | present in some homes, missing/weak in others — **name which** |
   | **MISSING** | absent from the spec set entirely |
   | **CONTRADICTED** | the spec says something *incompatible* with the ruling — highest severity |
   | **OVERCLAIM** | the spec (or ADR) asserts more than the text supports / a self-attestation that is false |
   | **N/A** | the requirement is purely ADR-internal history with no spec consequence |

4. **Additionally hunt for defects the ruling did not anticipate**, in your area:
   - **Required-vs-proven**: does the spec claim a property is *derived/proved/an invariant*
     when the text only *asserts* it, or the derivation is invalid? Check the
     quantifiers of any "every"/"any" fact (an empty set satisfies an empty-set
     universal — a whole class of defect in this set).
   - **Producer/consumer seams**: for every call/field your area introduces, is the
     producer declared, the consumer declared, the payload shape and key identical on
     both sides, and the call bound consistent (`calls/cycle`, port widths)?
   - **Unbounded walks / liveness**: any walk, loop, polling or retry whose termination
     is assumed rather than argued? Any state that can be set but never cleared?
   - **Sizing arithmetic**: does every bound actually hold at **both** sizing tiers
     (`MinimalLsqV2Config` and the VLEN=128 parity config)? Compute it.
   - **Internal contradiction**: two live sections of the set stating incompatible things;
     a rule stated in one file and contradicted by another file's live body.
   - **Self-containment**: does the file define every symbol it uses, or is a reader
     sent to a naming convention they cannot resolve? Are dangling section citations
     (a `§x.y` that does not exist, or a "see file F" where F no longer says it) present?
   - **Terminology**: is a mechanism spelled with two names, or one name used for two
     mechanisms? (`G-n` vs `g-n`, `vsq_id`/`sq_idx`/`sq_phys_idx`, `uops[]`/`ls_insts[]`,
     `has_mask`/`has_exec_context` are known former instances — check for survivors and new ones.)
   - **`§8 Open Items` discipline**: each must be either empty or list an item with an
     owner. A live "STILL OPEN" presentation for a flag the ADR has already ruled is a
     defect (this class recurred ~21 times once).
   - **Plausibility of ADR-to-spec mapping**: does the spec's `§7 v1 Delta` cite a v1
     section or symbol that does not exist? (e.g. a `W6`-type citation to a nonexistent row)

5. **Do not stop at the first finding.** The failure mode of the six prior review
   generations was stopping when the section "mostly looks applied". Enumerate
   exhaustively, then verify.

## Evidence rules

- Cite **`file:line`** for every verdict. Line numbers from `grep -n` / `awk`, not guesses.
- Quote **at most 2 lines** per finding in your report; never paste a table or a whole section.
- For a MISSING/CONTRADICTED finding, state the **specific consequence** in one sentence
  (what an implementer would build wrong).
- Severity: **S1** = an implementer builds the wrong hardware / a correctness hole;
  **S2** = ambiguous or incomplete, will cause rework or a wrong test;
  **S3** = clarity, naming, citation, hygiene.

## Environment

- Working dir: `/home/chenpeng/gem5_workspace2`.
- Native Linux. Run commands directly (no `wsl` wrapper).
- The specs are line-oriented markdown with **very long lines** (up to ~7.8 KB). Reading a
  file whole is fine (the largest is ~285 KB ≈ 70k tokens — for `LSQv2_Block_Spec.md` use
  `grep -n` to locate and `sed -n 'N,Mp'` to read windows, or Read with `offset`/`limit`).
  `awk '/^## 3\./,/^## 4\./' file` is the fastest way to pull one section.
- Use the **Read** tool for files you must reason over closely; use `grep -n`/`sed` for
  locating and for wide token sweeps.
- Do **not** run any test, build, or `python` command. This is a documents-only review.
- Do **not** modify any spec. You are read-only on `docs/`.
- You **may** consult `docs/superpowers/o3_execute/CONTEXT.md` (the term glossary),
  `docs/status.md`, and the prior review reports under `docs/reviews/` to understand
  intent — but the prior reviews are **not** authority and must not substitute for
  reading the text. Several of them overclaimed; `review_2026-10-07-*` and
  `verification_2026-10-07-*` are the most recent and the ones whose claims are least
  verified.

## Deliverable

Write your report to
`docs/reviews/lsqv2-delivered-state-review-2026-10-07/<YOUR-FILENAME>.md`
and then return a **≤40-line summary** to the main agent containing only:
the verdict tally, the S1/S2 findings (one line each, with `file:line`), and any
spec-gap or architect-decision flag. The main agent reads the report file for detail.

Report file format:

```markdown
# <your area>

**Scope reviewed.** <ADR sections / files> ...
**Method.** <one line: what you read, what you swept for>

## 1. Verdict tally
| Verdict | Count |
...

## 2. S1 findings (an implementer builds the wrong hardware)
### R-<n> <one-line title>  — <verdict>, S1
- **Requirement (ADR §x.y):** ...
- **Home checked:** `file:line` ...
- **What the text says:** "<≤2 lines quoted>"
- **Consequence:** ...
- **Suggested fix:** ...

## 3. S2 findings
...

## 4. S3 findings (clarity / naming / citation / hygiene — list, one line each)
...

## 5. Full requirement checklist
| # | Requirement (ADR ref) | Verdict | Evidence (file:line) |
|---|---|---|---|
...   ← this table is the backbone; make it complete

## 6. Flags for the architect (spec gaps, open decisions)
...
```
