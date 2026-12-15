# STE100 2nd-Round Audit Report 03/16 — `LSQv2_LSQParentCL_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LSQParentCL_SubBlock_Spec.md` (336 lines, 13,285 words, 82,518 bytes — **29.5%** of full source; **35.9%** of source §0–§5; −61 words / −0.5% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md` (403 lines, 45,101 words, 295,919 bytes; §0–§5 = 36,956 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Benchmark Twin for Concision & Structure).**

Every Round-1 structural and reference defect is cleanly closed in commit `816795bd9d`:
- **Closed [Low/F13]:** `### 1.1 External (Block §3 — owned here, no child touches them)` heading restored (L33), achieving 100% 1:1 heading preservation across §0–§5 (23 headings, with §6–§8 dropped cleanly).
- **Closed [Low/F11, F12]:** `StoreSet §1.1` → `StoreSetCL §1.1` (L190), `L1D §1.17` → `L1DCache §1.17` (L210), and pre-qualified bare `§3.9` removed at W4b (L99: `Site 3 is the deferred re-query (PSQ §3.9).`).
- **Functional coverage & cross-references:** **112/112 external cross-references** resolve cleanly to real sections, **100% active table-row parity** holds across all 8 tables (`§1.2a` 18/18 active with struck row 3 dropped, `§1.2b` 60/60, `§2` 9/9 active with 3 deleted rows dropped, `§3.2` 15/15, `§3.4` 15/15 active with 2 deleted/retired rows dropped, `§3.8` 4/4, `§4.1` 4/4, `§4.4` 4/4), zero fabricated identifiers, and all 3 body de-dup merges + 1 §0 adjudication preserve functional content at their homes.
- **Zero banned provenance tokens & zero `would`:** Zero hits for `RULED`, `ADR`, dates, ruling tags, `.md` filenames, markdown links, contractions, or modal `would`/`will`.
- **Strongest concision in the set:** 13,285 words (**29.5%** of source; **35.9%** of source §0–§5), only **1 sentence > 25 words** (26w), and only **2 paragraphs ≥ 250 words**.

Remaining items are minor cleanup:
1. **5 semicolons in §1.2b payload column** (L80 ×2, L89 ×1, L106 ×2 — unfixed from Round 1).
2. **2 informal `there` references** newly flagged in §1.2a (L58 `LRQ (§1.3 there) and PSQ (§1.2 there)`, L59 `VSQ (§1.2, §1.3 there)`).
3. **Dictionary POS drift (~95 verb-as-noun uses across 9 terms)**, **~30 genuine passive-voice clauses**, **7 present-perfect verbs**, **~76 unapproved STE words** (mostly `exists`/`occurs`), and minor British spelling / legacy `v1` wording.

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Medium** | Unfixed semicolons in §1.2b cells (Checklist #3) | 5 | L80 (W4, 2×), L89 (W12, 1×), L106 (W24, 2×) |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 9 terms (~95×) | `drain` (20×), `squash` (20×), `retire` (15×), `commit` (11×), `park` (10×), `fire` (6×), `latch` (6×), `coalesce` (4×), `grant` (3×) |
| **Medium** | ASD-STE100: Passive voice in prose | ~30 genuine | `is executed`, `is committed`, `is serialised`, `are registered`, `is ignored`, `is not killed`, `is not blocked`, `may be given` |
| **Medium** | ASD-STE100: Unapproved common words | ~76 hits | `exists`/`exist` (58×), `occurs` (9×), `still` (3×), `already` (3×), `neither` (3×) |
| **Low** | Informal `§... there` reference form | 2 rows | L58 (`LRQ (§1.3 there) and PSQ (§1.2 there)`), L59 (`VSQ (§1.2, §1.3 there)`) |
| **Low** | ASD-STE100: >25w sentence & present perfect | 1 + 7 | L230 (26w); 7× `has landed`/`has passed`/`has fired`/`has completed` (L147 ×2, L183 ×2, L239, L295, L335) |
| **Low** | Legacy `v1` phrasing & British spelling | 3 + 10 | L17 (`No v1 fallback`), L88 (`frozen v1`), L199 (`the v1 rule`); British `Behaviour` (3×), `acknowledgement` (3×), `initialises` (2×), `serialis*` (2×) |
| **Low** | Paragraphs ≥ 250 words (Rule 6.2) | 2 | L262 (`§3.6 Rule 2`: 402w), L163 (`§3.1 #2`: 338w) |

---

## Detailed Findings

### 1. Verification of Round-1 Fixes & Functional Coverage (Req 2, Req 4, Q4)

- **Round-1 defects confirmed closed:**
  - `### 1.1 External (Block §3 — owned here, no child touches them)` restored (L33).
  - `StoreSet §1.1` → `StoreSetCL §1.1` (L190); `L1D §1.17` → `L1DCache §1.17` (L210).
  - Pre-qualified bare `§3.9` at W4b cleaned to `Site 3 is the deferred re-query (PSQ §3.9).` (L99).
- **Chapter word retention (source §0–§5 → twin):**

| Chapter | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| Header / Intro | 496 | 304 | 61.3% |
| §0 Decisions in Force | 505 | 297 | 58.8% |
| §1 Interfaces (§1.1, §1.2a, §1.2b, §1.3) | 13,321 | 3,813 | 28.6% |
| §2 State | 2,157 | 630 | 29.2% |
| §3 Behaviour (§3.1–§3.8) | 19,417 | 7,362 | 37.9% |
| §4 Timing and Layers (§4.1–§4.4) | 649 | 550 | 84.7% |
| §5 Scope Limits | 411 | 329 | 80.0% |
| §6–§8 (dropped per Q2/Req 3) | 8,145 | 0 | 0.0% |
| **Total (§0–§5)** | **36,956** | **13,285** | **35.9%** |

- **Zero fabricated identifiers:** Every backticked identifier in the twin exists in source; all 8 tables preserve 100% of active source rows (with only explicitly struck/deleted/retired source rows removed: 1 in §1.2a, 3 in §2, 2 in §3.4).
- **Ledger verification (`COVERAGE_LEDGER.md` L561–965, L4211–4218, L4234):** 283 source units (201 `CARRIED`, 18 `TEST-MAPPED`, 62 `DROPPED-provenance`, 2 `DROPPED-rationale`, 0 unclassified), plus 3 body de-dup merges (`§3.4 psq_resv_ptr`, `§3.6 Rule 0`, `§3.6 Rule 3`) and 1 §0 adjudication (`placeholder` bullet) — all verified lossless.

---

### 2. [MEDIUM] Unfixed Semicolons in §1.2b Table Cells (5 occurrences)

Carried over unfixed from Round 1 (`REQUIREMENTS.md` Checklist #3 bans semicolons):
- **L80 (`§1.2b` W4, 2×):** `RAW store_addr_writeback (per-cflow slots); PSQ write_addr (one slot per call); StoreSet mark_store_addr_ready(tid, vsq_id)` *(Note: also writes `StoreSet` instead of `StoreSetCL` inside the cell, though not before `§`.)*
- **L89 (`§1.2b` W12, 1×):** `commit_loads → VLQ pop_by_retire_pos; commit_stores → VSQ retire walk → PSQ set_can_wb(tid, vec[vsq_id])`
- **L106 (`§1.2b` W24, 2×):** `write_data, per cflow (tid, form, entry_id, byte_lanes, data ≤ VLEN bits); resolve form (tid, form, entry_id, sc_outcome); early form (tid, form, vsq_id, vs_value[VLEN]) → nack`

*Fix:* Replace `;` with `,` or `.` (or line breaks `<br>` if kept multi-arm) to satisfy mechanical semicolon scans cleanly.

---

### 3. [MEDIUM] Dictionary & Part-of-Speech Compliance (`PROJECT_DICTIONARY.md`, Q1)

**Verb-only registered terms used as nouns (9 terms, ~95 occurrences):**

| Term | Registered POS | Noun-Like Uses | Representative Examples |
|---|---|---:|---|
| `drain` | verb | ~20 | `the drain` (L48, L194, L224), `The drain` (L147), `its drain` (L223) |
| `squash` | verb | ~20 | `A squash` / `The squash` (L19, L90), `the squash` (L105, L127), `own squash` (L122) |
| `retire` | verb | ~15 | `the retire` (L47, L100, L127, L194, L195), `The retire` (L89) |
| `commit` | verb | ~11 | `A commit` (L205 ×2, L233 ×2), `the commit` (L256, L270) |
| `park` | verb | ~10 | `global park` (L163, L270), `The park` / `the park` (L270 ×4) |
| `fire` | verb | ~6 | `one fire` (L98), `The fire` / `The fires` (L100, L127, L129), `that fire` (L207) |
| `latch` | verb | ~6 | `the latch` (L96, L276, L279), `The latch` (L103, L279), `promotion latch` (L279) |
| `coalesce` | verb | 4 | `the coalesce` (L98, L207, L239, L283) |
| `grant` | verb | 3 | `head grant` (L215), `the grant` (L258), `One grant` (L262) |

---

### 4. [MEDIUM] ASD-STE100 Prose Compliance (Best in Set So Far, Minor Debt)

- **Sentence length:** **1,508 / 1,509 sentences are ≤ 25 words** (99.9%). Only **1 sentence** slightly exceeds the limit:
  - **L230 (`§3.4 resp_frontier`, 26w):** `The consumers are the CBO issue gate, the barrier-entry issue gate, and the FENCE-kind barrier terms of the drain and visibility folds (PSQ §3.5, PSQ §3.8).`
- **Non-simple tenses:** **0× `would`/`will`**, **0× `has/have been`**, and only **7× present perfect**: `has landed` (L147), `has passed` (L147, L295, L335), `has fired` (L183 ×2), `has completed` (L239).
- **Passive voice (~30 genuine clauses):** e.g., `is executed` / `is committed` (L22), `is serialised` (L50), `are registered` (L79), `is ignored` (L110), `is not killed` (L115), `is aliased` (L135), `is not blocked` (L147), `is admitted` (L159, L163), `is marked` / `is matched-and-dropped` (L187), `may be given` (L191).
- **Unapproved common STE words (~76 hits):** `exists`/`exist` (58×), `occurs` (9×), `still` (3×), `already` (3×), `neither` (3×).

---

### 5. [LOW] Reference Form, Legacy Phrasing, Spelling & Paragraph Polish

1. **Informal `§... there` reference form (2 rows, `§1.2a`):**
   - **L58 (row 17):** `LRQ (§1.3 there) and PSQ (§1.2 there)` → rewrite to `LRQ (LRQ §1.3) and PSQ (PSQ §1.2)` (matching the F14 fix applied to MergeBuffer/LoadUnit).
   - **L59 (row 18):** `VSQ (§1.2, §1.3 there)` → rewrite to `VSQ (VSQ §1.2, §1.3)`.
2. **Legacy `v1` mentions (3 hits):**
   - L17 (`The cutover is hard. No v1 fallback exists.`) and L199 (`The rule is the v1 rule.`) carry pure v1-transition framing and can be deleted cleanly (L88 `frozen v1 load-only splice selector` is acceptable as frozen-port description, or can be shortened to `frozen load-only splice selector`).
3. **British vs. US English (ASD-STE100 uses US English):** `Behaviour` / `behaviour` (3×, incl. `## 3. Behaviour`), `acknowledgement` (3×), `initialises` (2×), `serialised` / `serialisation` (2×).
4. **Two long paragraphs (Rule 6.2):** L262 (`§3.6 Rule 2 — promotion`, 402w) and L163 (`§3.1 #2 — admission conjunction`, 338w) should be broken into 2–3 concise sub-paragraphs.
