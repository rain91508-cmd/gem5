# STE100 Audit Report 11/16 — `LSQv2_LoadQueueRAW_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LoadQueueRAW_SubBlock_Spec.md` (70,364 bytes / 11,157 words; **60.1%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md` (120,088 bytes / 18,564 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Zero Provenance/Ref Errors; Needs Concision & Minor STE100 Polish).**

`LSQv2_LoadQueueRAW_SubBlock_Spec.md` (RAW) is structurally and functionally clean:
- **Zero banned provenance/legacy/meta tokens:** 0 hits for `RULED`, `ADR`, dates, ruling tags, `.md` names, markdown links, `source spec`, `v1`/`XS`/legacy, contractions, or `has/have been`. *(The two `superseded` hits at L138/L149 describe a live `deferred[tid]` candidate replaced by an older candidate, not spec history.)*
- **108/108 external 16-set cross-references resolve cleanly**, with **0 broken local refs**.
- **100% table-row parity & functional coverage** across §0–§5 (all 146 source units mapped in `COVERAGE_LEDGER.md`).
- **Low STE100 sentence-length error count:** Only **8 sentences > 25 words** (max 48w at L160).

Remaining issues are medium/low: light compression inside §0–§5 (70%–97% retention, 8 blocks ≥ 250w up to 745w), 3 heading semicolons, 39 verb-as-noun POS uses, 56 passive-voice clauses, and 10 counterfactual `would` clauses.

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **Medium** | Concision & Clarity (Req 4 & Rule 5.5) | 8 blocks ≥ 250w | §0–§5 retain 70%–97% of source (`§3.4` 96.8%, `§3.2` 94.0%, `§4` 93.7%); max block 745w (L138), 502w (L135), 407w (L124) |
| **Medium** | Dictionary part-of-speech drift (Q1) | 7 terms (39×) | Verb-only terms used as nouns: `squash` (21×), `fire` (5×), `latch` (4×), `park` (4×), `drain` (2×), `Nack` (2×), `census` (1×) |
| **Medium** | ASD-STE100: Passive voice, tenses & >25w sentences | 56 + 15 + 8 | 56 genuine passive clauses; 10× `would` (5× counterfactual rationale at L133), 2× `will`, 3× present perfect; 8 sentences > 25w (max 48w at L160) |
| **Low** | Semicolons in headings (Checklist #3) | 3 | L59 (`### 1.2`), L69 (`### 1.3`), L128 (`### 3.3`) |

---

## Detailed Findings

### 1. [MEDIUM] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Verdict: PARTIAL FAIL on Req 4 (light compression inside §0–§5).**

#### 1a. Functional-Section Word Retention (Source §0–§5 vs. Twin)
Overall 60.1% (18,564w → 11,157w) comes mostly from stripping §6–§8. Inside §0–§5, most functional sections retain **85%–97%**:
- `§3.4` 96.8%, `§3.2` 94.0%, `§4` 93.7%, `§1.4` 91.3%, `§3.3` 90.7%, `§2` 90.2%, `§1.2` 90.0%, `§1.3` 88.1%, `§3.1` 84.7%, `§5` 77.9%, `§1.1` 69.8%, `§0` 67.3%.

#### 1b. Wall-of-Text Blocks ≥ 250 Words (8 blocks; Rule 5.5)
- **L138 (§3.3 #5 Merge):** 745w; **L135 (§3.3 #2 P1):** 502w; **L124 (§3.2 #2 Squash):** 407w; **L55 (§1.1 `store_addr_writeback` cell):** 365w; **L103 (§2 `nuke_pipe` cell):** 346w; **L133 (§3.3 same-pass bypass):** 337w; **L130 (§3.3):** 270w; **L54 (§1.1 `register` cell):** 263w.

#### 1c. Within-File Repetition
- Settle pulse / P0–P2 (**99×**), `nuke` / `nuke_out` / deferred candidate (**66×**), `sq_snap` / owner (**53×**), `visibility` (**38×**), StoreSet / train (**36×**), fire site (**13×**), `willRevoke` / same-pass bypass (**8×**).

---

### 2. [MEDIUM] Dictionary POS Drift & ASD-STE100 Prose

- **Dictionary POS drift (7 verb-only terms used as nouns, 39×):** `squash` (21×), `fire` (5×), `latch` (4×), `park` (4×), `drain` (2×), `Nack` (2×), `census` (1×).
- **Sentences > 25 words (8 hits, max 48w):** L160 (48w, 30w), L55 (38w), L159 (35w), L84 (29w, 26w), L124 (27w), L28 (26w).
- **Non-simple tenses (15 hits):** 10× `would` (notably 5× counterfactual rationale inside L133's same-pass bypass explanation), 2× `will` (L55, L135), 3× present perfect (`has arrived` L55/L135, `has left` L123).
- **Genuine passive voice (56 hits):** e.g., L18/L30 `is stated`, L18 `are accepted`, L24 `is declared`, L34 `are defined`/`is compared`, L43 `is carried`, L55 `is not presented`/`is presented`.
- **Semicolons (3 hits):** Headings at L59 (`### 1.2`), L69 (`### 1.3`), and L128 (`### 3.3`). Replace with commas or dashes.

---

## Functional Coverage & Coverage Ledger Verification

- **Cross-references:** **108/108 external 16-set refs resolve cleanly**; **0 broken local refs**.
- **Structural & table parity:** Exact 1:1 section preservation (`§0`, `§1.1` 5/5, `§1.2`, `§1.3` 4/4, `§1.4` 5/5, `§2` 13/13, `§3.1`–`§3.4`, `§4` 6/6, `§5`). Dropped §6–§8 cleanly.
- **Identifier diff:** All 11 absent single-token identifiers in source §0–§5 are XS/discarded/cross-file symbols (`LoadQueueRAW.scala`, `Redirect.selectOldestRedirect`, `TotalSelectCycles`, `staNukeQueryReq`, discarded H16 `nuke_pipe.p0[]`/`p0_age`/`p0_occupied`, `RarIdxW`, `reader_guard` history). **Zero functional mechanisms lost.**
- **Coverage Ledger (`COVERAGE_LEDGER.md` lines 2802–3011):** 88 CARRIED + 22 TEST-MAPPED + 36 DROPPED-provenance + 0 DROPPED-rationale = **146 units**, zero unclassified.
