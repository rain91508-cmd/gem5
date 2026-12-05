# STE100 Audit Report 03/16 — `LSQv2_LSQParentCL_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LSQParentCL_SubBlock_Spec.md` (82,418 bytes / 13,346 words; **29.6%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md` (291,042 bytes / 45,101 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Strongest Twin Audited So Far).**

`LSQv2_LSQParentCL_SubBlock_Spec.md` is a dramatic improvement over MergeBuffer and Block in both STE100 discipline and concision:
- **Zero banned provenance/meta tokens:** 0 hits for `RULED`, `ADR`, dates, ruling tags (`g-*`/`G-*`/`C-F*`/`U-T*`/`Q-*`), `.md` filenames, markdown links, `source spec`, contractions, `would`/`will`, or `has/have been`.
- **104/104 external 16-set cross-references resolve cleanly.**
- **100% active table-row parity** across all carried tables (`§1.2a` 19/19 active, `§1.2b` 61/61, `§2` 10/10 active, `§3.2` 16/16, `§3.4` 16/16 active, `§3.8` 5/5, `§4.1` 5/5, `§4.4` 5/5), and all 283 source units are accounted for in `COVERAGE_LEDGER.md`.
- **Genuinely concise and readable:** Compressed to **29.6%** of source word count, with only **1 sentence > 25 words** (28w) and only **2 paragraphs ≥ 250 words**.

Remaining issues are minor and straightforward to clean up: 5 semicolons inside §1.2b table cells, dictionary verb-as-noun drift (83×), 29 passive-voice clauses, 7 present-perfect verbs, and 3 small reference/heading polish items.

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **Medium** | Semicolons in §1.2b table cells (Checklist #3) | 5 | L76 (2×), L85 (1×), L102 (2×) |
| **Medium** | Dictionary part-of-speech drift (Q1) | 10 terms (83×) | Verb-only terms used as nouns: `drain` (17×), `squash` (16×), `retire` (13×), `commit` (10×), `park` (8×), `latch` (7×) |
| **Medium** | ASD-STE100: Passive voice in prose | 29 genuine | `is executed`, `is committed`, `is ignored`, `is not killed`, `is not blocked`, `is deferred`, `is drained` |
| **Low** | ASD-STE100: Present perfect & >25w sentence | 7 + 1 | 7× `has landed`/`has passed`/`has fired`/`has completed`; 1 sentence of 28w (L226) |
| **Low** | Reference-form & heading-preservation polish | 4 | L189 `StoreSet §1.1` (should be `StoreSetCL §1.1`), L98 bare `§3.9` before `(PSQ §3.9)`, `### 1.1` folded into `## 1.` lead, 3 minor `v1` mentions (L17, L84, L195) |
| **Low** | Concision: Monolithic paragraphs ≥ 250w | 2 | L258 (§3.6 rule 2, 402w), L159 (§3.1 #2, 338w) |

---

## Detailed Findings

### 1. [MEDIUM] Semicolons in §1.2b Table Cells (5 occurrences)

`REQUIREMENTS.md` Checklist #3 prohibits semicolons (`;`). Five semicolons appear in §1.2b payload/notation cells:
- **L76 (2×):** `RAW ... (per-cflow slots); PSQ ... (one slot per call); StoreSet ...`
- **L85 (1×):** `... → VLQ ...; ... → VSQ retire walk → PSQ ...`
- **L102 (2×):** `..., per cflow ...; resolve form ...; early form ...`
- *Fix:* Replace semicolons with periods or commas (or split into short clauses) if treated as prose, or confirm whether these payload-column enumerations are exempt notation.

---

### 2. [MEDIUM] Dictionary & Part-of-Speech Compliance (`PROJECT_DICTIONARY.md`)

**Verb-only registered terms used as nouns (10 terms, 83 occurrences):**

| Term | Registered POS | Noun-like Uses in Parent | Examples |
|---|---|---:|---|
| `drain` | verb | 17 | `the drain`, `The drain` |
| `squash` | verb | 16 | `A squash`, `The squash`, `the squash` |
| `retire` | verb | 13 | `the retire`, `The retire` |
| `commit` | verb | 10 | `A commit`, `the commit` |
| `park` | verb | 8 | `The park`, `the park` |
| `latch` | verb | 7 | `the latch`, `The latch` |
| `fire` | verb | 5 | `one fire`, `The fire`, `The fires` |
| `coalesce` | verb | 4 | `the coalesce` |
| `grant` | verb | 2 | `the grant`, `One grant` |
| `census` | verb | 1 | `the census` |

---

### 3. [MEDIUM] ASD-STE100 Prose Violations (Very Low Count)

- **Sentences > 25 words (1 hit):**
  - **L226 (28w):** `The consumers are the CBO issue gate, the barrier-entry issue gate, and the FENCE-kind barrier terms of the drain and visibility folds (PSQ §3.5, PSQ ...).`
- **Non-simple tenses:** **0× `would`/`will`/`shall`/`should`/`might`**, **0× `has/have been`**, and only **7× present perfect** (`has landed` L143, `has passed` L143/L291/L331, `has fired` L179 ×2, `has completed` L235).
- **Genuine passive voice (29 hits):** e.g., L22 (`is executed`, `is committed`), L106 (`is ignored`), L111 (`is not killed`), L143 (`is not blocked`), L183 (`is matched-and-dropped`), L187 (`No resume point may be given`), L201 (`is deferred`), L220/L223 (`is drained`).

---

### 4. [LOW] Reference-Form, Heading & Legacy Polish

1. **Short-name typo (L189):** `StoreSet §1.1 declares squashed_sq_idx.` → `REQUIREMENTS.md` specifies the short name **`StoreSetCL`** (`StoreSetCL §1.1`).
2. **Pre-qualified bare local ref (L98):** `Site 3 is the §3.9 deferred re-query (PSQ §3.9).` → Rewrite as `Site 3 is the PSQ §3.9 deferred re-query.` so `§3.9` does not appear bare before `PSQ`.
3. **External non-16 doc spelling (L209):** `L1D §1.17` (uses `L1D` rather than `L1DCache`).
4. **Heading folding (`### 1.1`):** Source `### 1.1 External` (32 words) was folded into the `## 1. Interfaces` lead paragraph. All functional content (`pending_*` Layer 1 buffering, `@update_once` Layers 2–4 outputs, combinational `snoop_resp`) is carried, and a repo-wide grep confirmed **0 references to `Parent §1.1`** in any other twin, so there is no broken link. Restoring the `### 1.1` subheading would strictly satisfy `REQUIREMENTS.md`'s heading-preservation rule.
5. **Minor `v1` mentions (3 hits):** L17 (`The cutover is hard. No v1 fallback exists.`), L84 (`the frozen v1 load-only splice selector`), L195 (`The rule is the v1 rule.`). L17 and L195 are pure legacy framing and can be trimmed.

---

### 5. Functional Coverage Audit (Source §0–§5 vs. Twin)

- **Section & table parity:** Every active table row in `§1.2a` (19/19, cleanly preserving the numbering gap for struck row 3), `§1.2b` (61/61 wiring rows), `§2` (10/10 active state rows), `§3.2` (16/16), `§3.4` (16/16 active published values), `§3.8` (5/5), `§4.1` (5/5), and `§4.4` (5/5) is carried.
- **Identifier diff:** All 31 absent single-token identifiers in source §0–§5 are either legacy/XS/deleted symbols (`LSQParentCL_SubBlock_Spec.md`, `LSQWrapper.scala`, `LoadQueue.scala`, `kill_real_complete`, `sc_eval`, `iq_dispatch`), provenance/summary-commentary names (`W1`/`W6` overview prose), or callee-owned detail fields (`ElemDataW`, `VLENB`, `amo_outcome`, `cbo_zero`, `field_idx`, `idx_eew`, `cflow_return_beat`/`cflow_return_fault` named by prose description in the compressed W-rows while remaining fully specified in their owning sub-block twins). No Parent-owned mechanism, wiring row, NSQ rule, or pending-table invariant is lost.

---

### 6. Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

- **Verdict:** **PASSES Req 4 ("as concise as possible") and sets the benchmark for the spec set.**
- At **13,346 words (29.6% of source)**, the twin genuinely compressed bloated wiring-table cells (`§1.2b`: 11,081w → 2,684w, 24.2%), state descriptions (`§2`: 29.1%), dispatch (`§3.1`: 29.0%), squash (`§3.2`: 30.6%), status (`§3.4`: 35.4%), and NSQ (`§3.6`: 36.7%) without losing active rows or functional rules.
- Only **2 paragraphs ≥ 250 words** remain across the entire file: **L258 (§3.6 Rule 2 — promotion, 402w)** and **L159 (§3.1 #2 — admission conjunction, 338w)**, which could be split into 2–3 short sub-paragraphs for ideal Rule 5.5 compliance.

---

## Coverage Ledger Verification

- **Ledger totals (`COVERAGE_LEDGER.md` lines 561–965):** 201 CARRIED + 18 TEST-MAPPED + 62 DROPPED-provenance + 2 DROPPED-rationale = **283 units**, zero unclassified.

#### 6a. Within-File Repetition Check
| Mechanism / topic | Mentions across Parent | Assessment |
|---|---:|---|
| NSQ (`wait-behind`, `global park`) | 38× | Expected cross-references between §1.2b W-rows, §2 state, and §3.6 home; no verbatim rule-block duplication |
| Violation arbitration / class-pending | 25× | Wiring rows (§1.2b W7–W9) + §3.5 home; concise |
| Squash fan-out / mark pass | 20× | §1.2b W13 + §3.2 home; concise |
| Commit gate (`psq_cmt_ptr`, `psq_resv_ptr`) | 17× | §1.2b + §3.4 publication table + §3.6; concise |
| Dispatch-latched pending table (`state_pending_lq`) | 16× | §1.2a + §2 + §3.7 home; concise |
| Status publication table (`st_addr_ready`) | 16× | §1.2a + §3.4 home; concise |
| `tlb_hint` | 11× | §1.2a + §1.2b + §3.4; concise |
| Credit running balance / over-reserve | 8× | §3.1 + §3.6; concise |

*Unlike MergeBuffer and Block, Parent keeps §1.2b/§2 cells short and avoids restating full §3 rule paragraphs multiple times.*
