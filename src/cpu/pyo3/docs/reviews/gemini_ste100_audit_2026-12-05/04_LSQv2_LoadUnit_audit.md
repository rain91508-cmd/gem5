# STE100 Audit Report 04/16 — `LSQv2_LoadUnit_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LoadUnit_SubBlock_Spec.md` (187,418 bytes / 30,080 words; **80.6%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md` (237,896 bytes / 37,339 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**FAIL / NEEDS MAJOR REVISION (Provenance/History Leakage & Severe Concision Failure).**

While `LSQv2_LoadUnit_SubBlock_Spec.md` achieves **100% cross-reference resolution** (312/312 external 16-set refs, 0 broken local refs), **100% table-row parity** across all sections, **zero semicolons/contractions**, and complete functional coverage (all 236 source units mapped in `COVERAGE_LEDGER.md`), it fails `REQUIREMENTS.md` on multiple fronts:
1. **Ruling provenance & struck history leaked directly into the twin (Req 3):** Ruling tag **`Q36`** appears 4 times (L184 ×2, L245, L247); §3.4 Decision Table **Row `6b`** (L204) is a full **`STRUCK. The former row 6b...`** tombstone row; and L184/L206/L218/L246 carry repeated *"former / deleted / no longer exists"* historical narratives.
2. **Severe concision failure (Req 4):** At **30,080 words (80.6% of total source, ~96% of source §0–§5)**, **ten functional sections are actually LONGER than the source spec** (`§1` 116.1%, `§1.0` 102.3%, `§3.1` 103.1%, `§3.2` 103.6%, `§3.3` 105.3%, `§3.5` 103.3%, `§3.6` 104.5%, `§3.7` 102.7%, `§3.8` 102.9%, `§3.10` 104.3%), with **34 monolithic blocks ≥ 250 words** (up to **1,211 words** at L242 and **873 words in one table cell** at L203).
3. **Heavy ASD-STE100 prose & dictionary violations:** **60 sentences > 25 words** (peaking at **200 words** at L203), 42 non-simple-tense verbs (`would` 17×, `has/have been` 5×, `has/have + past participle` 20×), **130 genuine passive-voice** clauses, and **179 verb-as-noun POS violations** across 9 dictionary terms.

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **High** | Ruling provenance & STRUCK history leakage (Req 3) | 9+ sites | `Q36` (4×: L184 ×2, L245, L247); Row `6b` `STRUCK. The former row 6b...` (L204); `former`/`DELETED` narratives (L184, L206, L218, L246) |
| **High** | Severe concision failure (Req 4) | 10 sections > 100% of source | 30,080 words (80.6% of total source; ~96% of source §0–§5); 34 wall-of-text blocks ≥ 250w (up to 1,211w at L242) |
| **High** | ASD-STE100: Extreme sentences > 25 words | 60 | Max **200 words** (L203), 112w (L203), 107w (L199), 96w (L204), 90w (L195) |
| **Medium** | Dictionary part-of-speech drift (Q1) | 9 terms (179×) | Verb-only terms used as nouns: `park` (50×), `coalesce` (29×), `NACK` (27×), `fire` (24×), `commit` (17×), `drain` (15×), `retire` (7×), `latch` (6×), `squash` (4×) |
| **Medium** | ASD-STE100: Non-simple tenses & passive voice | 42 + 130 | 17× `would` (many counterfactual rationale), 5× `has/have been`, 20× `has/have + past participle`, 130 genuine passive clauses |
| **Low** | Legacy `v1` framing | 4 sites | L65 (`The v1 predicated-load path has no consumer`), L79 (`v1 path`), L92 (`v1 surface`), L96 (`v1 payloads`) |

---

## Detailed Findings

### 1. [HIGH] Ruling Provenance & Struck-History Leakage (`REQUIREMENTS.md` Req 3)

1. **Ruling tag `Q36` (4 occurrences):**
   - L184 (§3.3): `Q36's one compensating real per early is unchanged.` and `The Q36 kill real settles the early at the kill.`
   - L245 (§3.8): `Q36's one compensating real per early is unchanged.`
   - L247 (§3.8): `- **Q36 LoadUnit-deduped compensation — SCALAR.**`
   - *Fix:* Remove all `Q36` tags.
2. **Struck decision-table row `6b` (L204, §3.4):**
   > `| 6b | STRUCK. The former row 6b made a load park at s3 until is_not_before(visibility_frontier, uop.sq_snap)... | **That gate no longer exists**: ... |`
   - *Why it violates Req 3:* `REQUIREMENTS.md` explicitly bans *"superseded or struck forms, 'formerly / previously' narratives."* Remove row `6b` entirely (preserving the row numbering of rows 1–6) and state the active visibility-gate / D-Cache-park rule directly in §3.5.
3. **Deleted/former-mechanism history narratives:**
   - L184: `The deleted head-auth (§1.1) stays deleted.`
   - L206: `The former row 6b was not a replay cause... **The row is now deleted (row 6b).** ... The promotion class is deleted.`
   - L218: `The park no longer serves the visibility case (the former row 6b). ... **The RAR-slot-valid hold is DELETED with the staging.**`
   - L246: `The former return-beat scatter is gone.`
   - *Fix:* Rewrite as direct functional prohibitions (e.g., *"A load never parks on visibility."* / *"No RAR-slot-valid hold exists."*), stripping all `former`, `deleted`, `no longer`, and `gone` history framing.

---

### 2. [HIGH] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Verdict: FAILS Req 4 ("as concise as possible") severely.**

#### 2a. Section-by-Section Word Retention (Source §0–§5 vs. Twin)
Ten functional sections **grew longer** than the original source when converted to short STE sentences without deduplicating or trimming bloat:

| Section | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| §1 (lead) | 31 | 36 | **116.1%** |
| §1.0 Stage contract | 1,118 | 1,144 | **102.3%** |
| §3.1 s0 | 1,130 | 1,165 | **103.1%** |
| §3.2 s1 | 1,876 | 1,943 | **103.6%** |
| §3.3 s2 | 2,571 | 2,707 | **105.3%** |
| §3.5 Park at s3 | 1,164 | 1,202 | **103.3%** |
| §3.6 Scalar misaligned | 1,216 | 1,271 | **104.5%** |
| §3.7 Vector cflow pass | 300 | 308 | **102.7%** |
| §3.8 Signal discipline | 2,649 | 2,725 | **102.9%** |
| §3.10 TLBI | 1,386 | 1,446 | **104.3%** |
| *Other §0–§5 sections* | *20,400* | *17,133* | *84.0%* |

#### 2b. Wall-of-Text Blocks ≥ 250 Words (34 blocks; violates Rule 5.5's 6-sentence cap)
Top monolithic blocks:
- **L242 (§3.8 `fu_early_complete` bullet):** **1,211 words** in one unbroken paragraph!
- **L203 (§3.4 Row 6 table cell):** **873 words** in one Markdown table cell!
- **L186 (§3.3 #3 PA read):** **835 words** in one paragraph
- **L145 (§3.1a #3 Generation gating):** **794 words** in one paragraph
- **L135 (§2 `state_coalesce` table cell):** **705 words** in one table cell
- **L184 (§3.3 NC LR hold):** **686 words**; **L146 (§3.1a #4):** **610 words**; **L143 (§3.1a #1):** **558 words**; **L218 (§3.5 Scope):** **512 words**; **L267 (§3.10):** **492 words**; **L168 (§3.2 #6):** **464 words**; **L66 (§1.1 `execute_vec_load` cell):** **449 words**; **L155 (§3.1 #2):** **429 words**; **L163 (§3.2 #1):** **391 words**; **L247 (§3.8):** **387 words**.

#### 2c. Within-File Repetition
- Replay causes (`C_TM`/`C_FF`/`C_MA`/`C_ST`/`C_RAR`/`C_RAW`/`C_SO`/`C_DM`) restated **96×** across §0, §1.0–§1.3, §2, §3.1–§3.5, §3.10.
- Alignment / misaligned rules restated **37×**; `uop_early_fired` / early-pair rules **22×**; `tlb_hint` / translation generation **18×**; row-5 D-Cache park **18×**; `excl_in_flight` / reservation **17×**; reverse bank map / byte-key set **17×**; `is_frag1` / cross-line **14×**; `kill_cflow` / redirect kill **14×**.

---

### 3. [HIGH] ASD-STE100 Prose Violations

1. **Sentences > 25 words (60 hits; several appear un-rewritten from source):**
   - **L203 (200 words!)** and **L203 (112 words!)** inside §3.4 Row 6 — packed with colon-chained clauses, parentheticals, and bold inline notes.
   - **L199 (107w)**, **L204 (96w)**, **L195 (90w)**, **L197 (68w)**, **L203 (67w)**, **L126 (61w)**, **L133 (61w)**, **L196 (61w)**, **L278 (54w)**, **L197 (53w)**.
   - Notice that §3.4's decision-table cells (L195–L204) were barely converted into STE sentences at all.
2. **Non-simple tenses (42 hits):**
   - **17× modal `would`** — mostly counterfactual rationale (e.g., L93 ×2, L110 ×2, L135 ×4, L184, L191, L246 ×2).
   - **5× `has/have been`** (L146, L155, L166, L184, L203).
   - **20× `has/have + past participle`** (e.g., L22 `have arrived`, L25 `has committed`/`has passed`, L131 `has fired`, L155/L163/L166/L184 `has landed`).
3. **Genuine passive voice (130 hits):** e.g., L9/L32 `is routed`, L18 `is declared`, L24 `is never derived`, L26 `is not removed`, L43/L45 `is taken`, L46 `is consumed`, L56/L57 `is allocated`.

---

### 4. [MEDIUM] Dictionary & Part-of-Speech Compliance (`PROJECT_DICTIONARY.md`)

**Verb-only registered terms used as nouns (9 terms, 179 occurrences):**

| Term | Registered POS | Noun-like Uses in LoadUnit | Examples |
|---|---|---:|---|
| `park` | verb | 50 | `A park`, `the park`, `this park` |
| `coalesce` | verb | 29 | `The coalesce`, `the coalesce` |
| `NACK` | verb | 27 | `a Nack`, `The NACK`, `the NACK` *(also mixed casing `Nack` vs `NACK`)* |
| `fire` | verb | 24 | `The fire`, `the fire` |
| `commit` | verb | 17 | `a commit`, `the commit` |
| `drain` | verb | 15 | `the drain`, `a drain` |
| `retire` | verb | 7 | `the retire`, `The retire` |
| `latch` | verb | 6 | `The latch`, `This latch` |
| `squash` | verb | 4 | `the squash`, `by squash`, `A squash` |

---

### 5. Functional Coverage & Cross-Reference Audit

- **Cross-references:** **312/312 external 16-set refs resolve cleanly**; **0 broken local refs**.
- **Structural & table parity:** Exact 1:1 section preservation (`§0`, `§1.0` 12/12, `§1.1` 8/8, `§1.2` 23/23, `§1.3`, `§2` 12/12, `§3.1a`, `§3.1`–`§3.10`, `§3.4` 11/11, `§4` 15/15, `§5`). Dropped §6–§8 cleanly.
- **Identifier diff:** All 18 absent single-token identifiers in source §0–§5 are legitimately dropped legacy/XS/deleted symbols (`LQCoreCL_SubBlock_Spec.md`, `NewLoadUnit.scala`, `TlbCmd.atom_write`, `VecUopEntries`, `uops[]`, `amo_rec`, `hold.frag0`, `kill_real_complete`, `lq_idx_of`, `ls_insts`, `state_lq`, `state_tlb_walk_epoch[tid]`, `tlb_walk_done`). **Zero functional mechanisms lost.**
- **Coverage Ledger (`COVERAGE_LEDGER.md` lines 966–1279):** 166 CARRIED + 31 TEST-MAPPED + 36 DROPPED-provenance + 3 DROPPED-rationale = **236 units**, zero unclassified.
