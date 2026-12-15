# STE100 2nd-Round Audit Report 04/16 — `LSQv2_LoadUnit_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LoadUnit_SubBlock_Spec.md` (304 lines, 29,435 words, 184,613 bytes — **78.8%** of full source; **93.2%** of source §0–§5; −645 words / −2.1% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md` (363 lines, 37,339 words, 241,546 bytes; §0–§5 = 31,576 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**FAIL / NEEDS MAJOR REVISION (Severe Concision Failure, Extreme STE100 Sentence Lengths & Newly Flagged Broken/Ambiguous References).**

Every Round-1 High-severity provenance and struck-history defect is cleanly closed in commit `816795bd9d`:
- **Closed [High/F2, F3]:** All 4 `Q36` ruling tags (L184 ×2, L245, L247) are removed. §3.4 Row `6b` (`STRUCK. The former row 6b...`) is rewritten into a clean direct prohibition (L204). The `deleted`/`former`/`REPLACED` narratives at L184, L206, L218, L222, L230, and L246 are restated in fact form.
- **Closed [Low/F14]:** `PhysRegFile §4.2` qualified at L94.
- **Functional coverage & structure:** 100% 1:1 heading preservation (22/22 headings across §0–§5; §6–§8 dropped cleanly), 100% active table-row parity across all 7 tables, zero semicolons/contractions, zero fabricated identifiers, and all 13 body de-dup merges + 4 §0 adjudications in `COVERAGE_LEDGER.md` (L4322–4357, L4423–4450) preserve functional content at valid in-file homes.

However, **two High-severity defects** remain unfixed from Round 1, alongside **newly flagged reference defects** and heavy STE100 debt:
1. **Unfixed Round-1 [High] — Severe concision failure (Req 4 / Rule 6.2):** The de-dup pass trimmed only 2.1% (−645w). At **29,435 words (93.2% of source §0–§5)**, **6 subsections remain LONGER than the original source** (`§1` 114.7%, `§3.10` 103.9%, `§1.0` 102.3%, `§3.8` 102.2%, `§3.2` 101.4%, `§3.6` 100.6%), and **34 monolithic blocks ≥ 250 words** persist (peaking at **1,211 words** at L242 and **873 words in one table cell** at L203).
2. **Unfixed Round-1 [High] — Extreme sentences > 25 words (Req 1 / Q1):** **55 sentences exceed 25 words**, peaking at **195 words** (L203), **105 words** (L199, L203), and **85 words** (L195) — §3.4's decision-table cells were still never converted to STE sentences.
3. **New [Medium] — Broken & ambiguous external references + non-registry short name:**
   - **`IQ §6.1a` (L244, L245):** Does not exist in `IQ_Block_Spec.md` (NACK-gated ReadOperand lives at `IQ §5.4` and `IQ §6`).
   - **3 ambiguous mixed external+self chains:** `LRQ §1.3, §3.2 #1, §3.10` (L80), `LRQ §3.6, §3.10` (L166), and `RAW §3.3, §5, §3.5` (L203) — `LRQ` has no `§3.10` and `RAW` has no `§3.5`; the trailing bare sections refer to LoadUnit's own `§3.10` / `§3.5` but read as broken sections of `LRQ` / `RAW`.
   - **2 non-registry short names:** `StoreSet §3.1 #3` and `StoreSet §3` at L182 (should be `StoreSetCL`).
4. **Heavy STE100 prose & dictionary debt:** 38 non-simple tense forms (`would` 14×, perfect 24×), ~130+ genuine passive clauses, ~170+ verb-as-noun dictionary POS violations, ~255+ unapproved STE words, and a broken bold delimiter in L203 (`the fault.**`).

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **High** | Unfixed severe concision failure (Req 4 / Rule 6.2) | 6 subsecs >100%; 34 walls ≥250w | 29,435w (93.2% of source §0–§5); L242 (1,211w), L203 (873w cell), L145 (794w), L186 (717w), L135 (705w cell) |
| **High** | Unfixed extreme sentences > 25 words (Req 1) | 55 | Max **195w** (L203), 105w (L199, L203), 85w (L195), 66w (L203), 64w (L197), 60w (L126, L133) |
| **Medium** | Broken / ambiguous cross-refs & non-registry names (new) | 7 sites | `IQ §6.1a` (L244, L245 — nonexistent); mixed chains `LRQ §..., §3.10` (L80, L166) & `RAW §3.3, §5, §3.5` (L203); `StoreSet §...` (L182 ×2) |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 9 terms (~170+×) | `park` (~58×), `NACK` (~38×, mixed `Nack`/`NACK`), `coalesce` (29×), `fire` (~24×), `commit` (~18×), `squash` (15×), `drain` (14×), `latch` (11×), `retire` (6×) |
| **Medium** | ASD-STE100: Non-simple tenses & passive voice | 38 + ~130+ | 14× `would` (mostly counterfactual rationale), 24× perfect (`has landed`, `has been initialised`, `have arrived`), ~130+ genuine passives |
| **Medium** | ASD-STE100: Unapproved common words | ~255+ hits | `exists`/`exist` (67×), `therefore` (50×), `already` (31×), `still` (27×), `whose` (23×), `via` (16×), `neither`/`nor` (14×), `cannot` (12×) |
| **Low** | Residual history / `v1` wording & Markdown bug | 10 + 1 | `retired`/`deleted`/`no longer` (L109, L182, L238 ×2, L247); `v1` (L65, L79, L92, L96); `amended` (L59); unmatched `**` at L203 (`cannot take the fault.**`) |
| **Low** | British spelling (vs. US STE100) | 11 | `initialis*` (10×), `Behaviour` (1×) |

---

## Detailed Findings

### 1. Verification of Round-1 Provenance Fixes & Functional Coverage (Req 2, Req 3, Req 4, Q4)

- **Round-1 High provenance defects confirmed closed:**
  - All 4 `Q36` tags stripped (L184 ×2, L245, L247).
  - §3.4 Row `6b` rewritten cleanly from a `STRUCK. The former row 6b...` tombstone into a direct 3-sentence prohibition (L204).
  - Historical `deleted`/`former`/`REPLACED`/`gone` narratives cleaned at L184, L206, L218, L222, L230, and L246.
  - `PhysRegFile §4.2` qualified at L94.
- **Residual low-severity history/legacy wording still present:**
  - L109 (`The value st_data_ready_vec is retired.`), L182 (`The single-slot st_data_ready_vec disjunct is retired.`), L238 (`The per-flow vec_flow transport is retired.` and `The misaligned-vector-flow split/merge rules are deleted from the vector path.`), L247 (`The record no longer frees at generation-completion alone.`), and L59 (`Those rules are not amended here.`), plus 4 `v1` surface references (L65, L79, L92, L96). Restating L109/L182/L238/L247 as direct prohibitions (`No st_data_ready_vec exists`, `No per-flow vec_flow transport exists`) finishes the Req 3 strip cleanly.
- **Functional coverage & ledger:** All 22 headings (§0–§5), all 7 tables (exact row parity), and zero fabricated identifiers. `COVERAGE_LEDGER.md` accounts for all 236 source units (166 `CARRIED`, 31 `TEST-MAPPED`, 36 `DROPPED-provenance`, 3 `DROPPED-rationale`, 0 unclassified) plus 13 body de-dup entries (`L4322–4357`) and 4 §0 adjudications (`L4423–4450`).

---

### 2. [HIGH] Unfixed Concision Failure & Monolithic Walls (Req 4, Q3, STE100 Rule 6.2)

Commit `816795bd9d` trimmed only **645 words (−2.1%)** from LoadUnit (30,080w → 29,435w). Across functional sections (§0–§5), retention remains **93.2%**, with **6 subsections still LONGER than the original source** and two others at exactly 100%:

| Section | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| §1 (lead) | 34 | 39 | **114.7%** |
| §3.10 TLBI | 1,395 | 1,450 | **103.9%** |
| §1.0 Stage contract | 1,123 | 1,149 | **102.3%** |
| §3.8 Signal discipline | 2,674 | 2,734 | **102.2%** |
| §3.2 s1 | 1,885 | 1,911 | **101.4%** |
| §3.6 Scalar misaligned | 1,230 | 1,237 | **100.6%** |
| §3.1 s0 / §3.3 s2 | 3,723 | 3,723 | **100.0%** |
| *All §0–§5 combined* | *31,576* | *29,435* | ***93.2%*** |

- **34 monolithic blocks ≥ 250 words** remain (unchanged count from Round 1), severely violating ASD-STE100 Rule 6.2 (max 6 sentences per paragraph):
  - **L242 (`§3.8 fu_early_complete`):** **1,211 words** in one unbroken bullet paragraph.
  - **L203 (`§3.4 Row 6`):** **873 words** in one Markdown table cell.
  - **L145 (`§3.1a #3`):** **794 words**; **L186 (`§3.3 #3`):** **717 words**; **L135 (`§2 state_coalesce` cell):** **705 words**; **L184 (`§3.3 NC LR hold`):** **679 words**; **L146 (`§3.1a #4`):** **610 words**; **L143 (`§3.1a #1`):** **558 words**; **L267 (`§3.10`):** **492 words**; **L218 (`§3.5 Scope`):** **487 words**; **L168 (`§3.2 #6`):** **464 words**; **L66 (`§1.1 execute_vec_load` cell):** **449 words**; **L155 (`§3.1 #2`):** **429 words**; **L163 (`§3.2 #1`):** **391 words**; **L216 (`§3.5`):** **386 words**.

---

### 3. [HIGH] Unfixed Extreme Sentences > 25 Words (55 occurrences)

**55 sentences** exceed the 25-word ASD-STE100 cap, concentrated heavily in §3.4's decision table (L195–L203), §2 (L126, L133), and §4 (L278, L285) — where raw source table prose was carried over largely unsplit:
- **L203 (`§3.4 Row 6`, 195w and 105w and 66w):** Multiple giant multi-clause sentences packed into one 873-word cell.
- **L199 (`§3.4 Row 4`, 105w):** `Then, independently: data available → complete per row 6 ...`
- **L195 (`§3.4 Row 1`, 85w):** `Both kill halves settle through this block...`
- **L197 (`§3.4 Row 3`, 64w, 52w, 51w)**; **L126 / L133 (`§2`, 60w each)**; **L196 (`§3.4 Row 2`, 58w)**; **L278 (`§4`, 52w)**; **L198 (`§3.4 Row 3b`, 50w)**; **L201 (`§3.4 Row 5c`, 48w)**; **L285 (`§4`, 47w)**.

---

### 4. [MEDIUM] Newly Flagged Cross-Reference & Short-Name Defects (7 sites)

1. **Broken external reference `IQ §6.1a` (2 sites — L244, L245):**
   - L244: `A NACK in the read cycle suppresses the read (IQ §6.1a).`
   - L245: `The NACK gates the read combinationally there (IQ §6.1a).`
   - **Issue:** `IQ_Block_Spec.md` has no `§6.1a` section (`## 6. Timing` has no numbered subsections). The combinational NACK-gated ReadOperand rule lives at **`IQ §5.4`** (and is timed in **`IQ §6`**).
2. **Ambiguous mixed external + self comma chains (3 sites — L80, L166, L203):**
   - **L80 (`§1.2`):** `(§1.1, LRQ §1.3, §3.2 #1, §3.10)` — `LRQ` has no `§3.10`; `§3.10` is LoadUnit's own TLBI section, so placing it after `LRQ §1.3, §3.2 #1` makes it parse as a broken `LRQ §3.10`. Reorder as `(§1.1, §3.10, LRQ §1.3, §3.2 #1)`.
   - **L166 (`§3.2 #4`):** `(LRQ §3.6, §3.10)` — same bug (`LRQ` has no `§3.10`). Reorder as `(§3.10, LRQ §3.6)`.
   - **L203 (`§3.4 Row 6`):** `(RAW §3.3, §5, §3.5)` — `RAW` has no `§3.5` (only §3.1–§3.4); `§3.5` is LoadUnit's own park section. Reorder as `(§3.5, RAW §3.3, §5)`.
3. **Non-registry short name `StoreSet` (2 sites — L182):**
   - `StoreSet §3.1 #3 publishes the entry...` and `The same gate is stated at StoreSet §3 (the producer).`
   - **Fix:** Replace `StoreSet` with the registered short name **`StoreSetCL`** (`StoreSetCL §3.1 #3`, `StoreSetCL §3`).

---

### 5. [MEDIUM] Dictionary POS Drift & ASD-STE100 Prose Debt

- **Verb-only registered terms used as nouns (9 terms, ~170+ occurrences):** `park` (~58×), `NACK` (~38×, also mixed casing `Nack`/`NACK`), `coalesce` (29×), `fire` (~24×), `commit` (~18×), `squash` (15×), `drain` (14×), `latch` (11×), `retire` (6×).
- **Non-simple tenses (38 occurrences):**
  - **14× `would`** (mostly counterfactual rationale violating Req 3 as well: L93 ×2, L110 ×2, L135 ×3, L184, L191, L203, L220, L244, L246 ×2).
  - **24× present perfect** (`have arrived` L22, `has popped`/`has fired` L131, `has executed` L135, `has been initialised` L146, `has landed` L155/L163/L184, `has been matched` L155/L166, `has passed` L184, `has committed or has been squashed` L184).
- **Passive voice (~130+ genuine clauses):** e.g., `is declared` (L18), `are registered` (L20), `is never derived` (L24), `is not removed` (L26), `is marked` / `is sampled` (L28), `is routed` (L32), `is taken` (L43, L45), `is consumed` / `is asserted` / `is injected` (L46), `is allocated` (L56, L57).
- **Unapproved common STE words (~255+ hits):** `exists`/`exist` (67×), `therefore` (50×), `already` (31×), `still` (27×), `whose` (23×), `via` (16×), `neither`/`nor` (14×), `cannot` (12×), `occur` (4×), `otherwise` (4×), `likewise` (4×), `whether` (3×).

---

### 6. [LOW] Markdown Formatting Bug & British Spelling

1. **Unmatched bold delimiter (`L203`, §3.4 Row 6):**
   - `...The instruction has already committed. The instruction cannot take the fault.** **is_amo_half ⇒ ...` — an extra closing `**` after `the fault.` (the bold span already closed at `data 0.**`) breaks Markdown bold rendering across the rest of the cell.
2. **British spelling (11 hits):** `initialis*` (10×) and `Behaviour` (1×) vs. ASD-STE100 US English.
