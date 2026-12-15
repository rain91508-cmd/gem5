# STE100 2nd-Round Audit Report 12/16 — `LSQv2_LoadQueueRAR_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LoadQueueRAR_SubBlock_Spec.md` (178 lines, 7,945 words, 49,952 bytes — **60.8%** of full source; **79.1%** of source §0–§5; −214 words / −2.6% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md` (230 lines, 13,066 words, 85,995 bytes; §0–§5 = 10,039 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Functionally Exact, Zero Fabrications, 99.3% STE100 Sentence Compliance; 1 Remaining `XS` & 1 `M18` Tag to Strip).**

Line-by-line semantic comparison of Twin §0–§5 against `block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md` confirms **complete semantic fidelity**:
- **Round-1 fixes verified:** 7 of the 8 `XS` external-provenance citations and the explicit `Its rationale is...` phrasing at L147 were cleaned in commit `816795bd9d` (L46, L134, L147, L171, L172, L176).
- **Zero fabrications, zero semantic inversions, and zero functional omissions:** All 16 headings (§0–§5; §6–§8 dropped cleanly), all 5 tables (100% exact active row parity, preserving Block §0 I20's `Reset` and `Set / cleared by` headers), all 4 callee ports and `resp[slot]` (§1.1–§1.4), all 11 state rows (§2), allocation/NC exemption/born-released fold (§3.1), release marking and composed table (§3.2), 4-arm entry freeing including the liveness gate and VLQ-space bound (§3.3), violation query with `include_anchor` inter-/intra-instruction arms and park re-query (§3.4), `rar_full` margin and `C_RAR` wake (§3.5), 5-step intra-pass order and two-arm visibility matrix (§4), and §5 match source faithfully. All 10 body de-dup merges and 5 §0 adjudications in `COVERAGE_LEDGER.md` (L4607–4627, L4721–4747) are lossless.
- **Zero broken cross-references** (**75/75 external**, **125/125 internal**) and **zero prose-body semicolons** (only 1 source-mirroring heading semicolon at L49).
- **99.3% STE100 sentence-length compliance:** **707 / 712 sentences are ≤ 25 words** (only 5 sentences > 25w, max 33w).

Remaining items are minor cleanup:
1. **2 residual provenance leaks (Req 3):** 1 remaining `XS` citation wrapper at L34 (`bit-identical to XS`) and 1 ruling/review tag **`M18`** at L75 (`the M18 discriminator`).
2. **Light compression inside §0–§5** (79.1% of source §0–§5; 3 short sections > 100%; only 4 blocks ≥ 250w, max 385w).
3. **Modest dictionary POS drift (~37 verb-as-noun uses across 6 terms)**, **~36 genuine passives**, **11 non-simple tenses** (`would` 2×, perfect 9×), **~73 unapproved STE words**, and 3 source-inherited cross-file/terminology errata.

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Medium** | Residual `XS` citation & `M18` tag (Req 3) | 2 sites | L34 (`are bit-identical to XS` — 1 of 8 Round-1 `XS` leaks missed); L75 (`the M18 discriminator`) |
| **Medium** | Concision & monolithic blocks (Req 4 / Rule 6.2) | 3 subsecs >100%; 4 walls ≥250w | 7,945w (79.1% of §0–§5); `§1.4` 105.2%, `§3.2` 103.0%, `§4` 102.3%; max block 385w (L167), 311w (L147) |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 6 terms (~37×) | `squash` (12×), `Nack` (8×, mixed `Nack`/`NACK`), `park` (8×), `commit` (4×), `drain` (3×), `fire` (2×) |
| **Medium** | ASD-STE100: Passive voice, tenses & unapproved words | ~36 / 11 / ~73 | 2× `would` (L118, L132), 9× perfect; ~36 genuine passives; `exists`/`exist` (37×), `cannot` (12×), `therefore` (8×) |
| **Low** | ASD-STE100: Sentences > 25 words & heading `;` | 5 + 1 | L82 (33w), L22 (29w), L47 (29w), L32 (27w), L24 (26w); heading semicolon at L49 |
| **Low** | Source-inherited minor errata (fix in source + twin) | 3 sites | L33 (`VSQ-id frontier (ld_wb_ptr)` → VLQ frontier); L22 (`VSQ §1.2 age_matrix` → `VSQ §1.3`); L38 (`Block §2.1 width table` → `Block §2`) |
| **Low** | British spelling & informal `there` | 3 + 1 | `behaviour*` (L30, L31, L171); L157 (`stands there`) |

---

## Detailed Findings

### 1. Verification of Round-1 Fixes, Semantic Fidelity & Coverage (Req 2, Req 4, Q4)

- **Round-1 items confirmed closed:**
  - L46 (`revoke` row): stripped `replaces the XS age-windowed...` → direct fact statement.
  - L134 (`§3.4`): stripped `The XS` prefix on `ldld_vio_check_enable`.
  - L147 (`§3.5`): stripped `is the retained XS constant. Its rationale is...` → direct sizing statement.
  - L171, L172, L176 (`§5`): stripped all 3 `XS structure` comparisons.
- **Line-by-line semantic verification:** Verified §0 (17 bullets), §1.1–§1.4 (all 4 callees, `resp[slot]`, 3 reads, outputs), §2 (all 11 state rows + mutation discipline), §3.1–§3.5 (registration, NC distinct state, born-released fold, release marking + 5-row summary table, 4-arm freeing + liveness gate + VLQ-space bound, violation query + `include_anchor` + park re-query, `rar_full` margin + `C_RAR` wake), §4 (5-row timing table, 5-step intra-pass order, two-arm visibility matrix), and §5 against `block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md`. **Zero fabrications, zero semantic inversions, zero functional omissions.**
- **Subsection word retention (source §0–§5 → twin):**

| Section | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| Header / Intro | 421 | 311 | 73.9% |
| §0 Decisions in Force | 1,864 | 1,112 | 59.7% |
| §1 / §1.1–§1.4 Interfaces | 1,542 | 1,400 | 90.8% (`§1.4` **105.2%**) |
| §2 Internal State | 1,017 | 765 | 75.2% |
| §3.1 Allocation | 697 | 587 | 84.2% |
| §3.2 Release marking | 435 | 448 | **103.0%** |
| §3.3 Entry freeing | 908 | 782 | 86.1% |
| §3.4 Violation query | 1,615 | 1,171 | 72.5% |
| §3.5 Full, Nack and `C_RAR` wake | 344 | 319 | 92.7% |
| §4 Timing | 695 | 711 | **102.3%** |
| §5 Simplifications / Out of Scope | 498 | 336 | 67.5% |
| §6–§8 (dropped per Q2/Req 3) | 3,027 | 0 | 0.0% |
| **Total (§0–§5)** | **10,039** | **7,945** | **79.1%** |

- **Identifier diff & ledger:** All 10 single-token backticked identifiers absent from the twin are legitimate drops (`LoadQueueRAR.scala`, `query.req`, `ldWbPtr`, `RawIdxW`, `C_SMF`, `generation_alloc`, `test_*.py`). Zero fabricated identifiers. `COVERAGE_LEDGER.md` (L3012–3240, L4607–4627, L4721–4747) accounts for all 146 source units (93 `CARRIED`, 18 `TEST-MAPPED`, 30 `DROPPED-provenance`, 5 `DROPPED-rationale`, 0 unclassified) plus all 15 de-dup edits cleanly.

---

### 2. [MEDIUM] Residual Provenance Leaks (2 sites — Req 3)

1. **Unfixed Round-1 `XS` citation wrapper (L34, §0):**
   > `- **Hash and match.** This block's hash, match semantics, release-fold initial value, conservative full threshold, and 2-cycle detection are bit-identical to XS. §5 lists what is intentionally not modelled.`
   - **Fix:** State the functional scope directly (or drop the bullet, since every listed property is already defined in §3 and §5 covers out-of-scope items).
2. **Ruling/review tag `M18` (L75, §2 `entries[i].rob_idx / uop_idx`):**
   > `The LoadUnit latches uop_idx into its own pass as its sibling discriminator, the M18 discriminator (LoadUnit §1.1).`
   - **Fix:** Delete `, the M18 discriminator`. *(Also minor `rationale` word at L25 `The §3.5 margin rationale is...` → `The §3.5 margin covers...`.)*

---

### 3. [MEDIUM] Concision, Dictionary POS & STE100 Prose Debt

- **Monolithic blocks ≥ 250 words (4 blocks — Rule 6.2):** L167 (`§4` Visibility matrix, 385w), L147 (`§3.5`, 311w), L44 (`§1.1 alloc_and_query` cell, 297w), L51 (`§1.2`, 275w).
- **Dictionary POS drift (6 verb-only terms used as nouns, ~37×):** `squash` (12×), `Nack` (8× — also mixed casing vs. `NACK`), `park` (8×), `commit` (4×), `drain` (3×), `fire` (2×).
- **ASD-STE100 sentences > 25 words (5 hits — 99.3% compliant):** L82 (33w), L22 (29w — merged by §0 de-dup), L47 (29w), L32 (27w — merged by §0 de-dup), L24 (26w — merged by §0 de-dup).
- **Non-simple tenses (11 hits):** 2× `would` (L118, L132 counterfactual rationale), 9× perfect (`has taken` L45, `has left` L78, `has completed` L91/L115, `has passed` L115, `has been released` L128, `has appeared`/`has become` L147, `can have occurred`/`cannot have consumed` L167).
- **Passive voice (~36 genuine clauses) & unapproved STE words (~73 hits):** `exists`/`exist` (37×), `cannot` (12×), `therefore` (8×), `whose`/`already`/`occurs`/`via` (3× each).

---

### 4. [LOW] Source-Inherited Minor Errata, Heading Semicolon & British Spelling

1. **Source-inherited errata (fix in `block_spec_cl` + twin together per Q4):**
   - **L33 (§0):** `RAR reads a published VSQ-id frontier (ld_wb_ptr, §1.3)` — `ld_wb_ptr` is a **VLQ** (`LQIdW`) frontier, not a VSQ-id frontier *(inherited verbatim from Source L35)*.
   - **L22 (§0):** `(VSQ §3.4, §1.2 age_matrix)` — `age_matrix` is exported at **`VSQ §1.3`**, not `VSQ §1.2` *(inherited from Source L24)*.
   - **L38 (§1):** `the Block §2.1 width table carries the RarIdxW row` — `RarIdxW` lives in **`Block §2`** (width table), not `Block §2.1` *(inherited from Source L40)*.
2. **Heading semicolon (1×, source-mirroring):** L49 (`### 1.2 Response (registered; read by LoadUnit at s3)`).
3. **British spelling (3 hits) & informal `there` (1 hit):** `behaviour`/`Behaviour` (L30, L31, L171) → US English `behavior`; L157 (`the drain rule stands there`).
