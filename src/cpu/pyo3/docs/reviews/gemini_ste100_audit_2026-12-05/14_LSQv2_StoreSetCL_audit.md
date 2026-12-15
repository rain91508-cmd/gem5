# STE100 Audit Report 14/16 — `LSQv2_StoreSetCL_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_StoreSetCL_SubBlock_Spec.md` (68,882 bytes / 10,980 words; **47.6%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md` (148,250 bytes / 23,053 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**FAIL / NEEDS REVISION (31 Semicolons, 13 `XS` Provenance Citations, 1 Bare Broken Ref & 42 Sentences > 25w).**

`LSQv2_StoreSetCL_SubBlock_Spec.md` has **87/87 external 16-set cross-references resolving cleanly**, **100% active table-row parity** across §0–§5, **zero** `RULED`/`ADR`/dates/ruling tags/`.md`/markdown links/contractions/`has/have been`, and very low dictionary POS drift (only 17×). However, it fails `REQUIREMENTS.md` on three High/Medium fronts:
1. **31 semicolons in prose (Checklist #3):** Concentrated in §1.0–§1.2 and §2 table cells.
2. **13 `XS` external-provenance references (Req 3):** L81 (6×), L96, L97, L98, L110, etc.
3. **1 broken bare local ref (L120):** `The §6.4 candidate set (PSQ §3.8)` — `StoreSetCL` has no `§6.4`.
4. **42 sentences > 25 words** (max 46w) and **17 counterfactual `would` clauses**.

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **High** | Semicolons in prose (Checklist #3) | 31 | L41, L48 (2×), L49 (2×), L50 (2×), L54, L60, L72, L75 |
| **High** | External `XS` provenance citations (Req 3) | 13 | L81 (6× `XS fold` / `XS worked example`), L96, L97, L98, L110 (`XS loadWaitStrict`) |
| **High** | Broken bare local cross-reference | 1 | L120: `The §6.4 candidate set (PSQ §3.8)` (`StoreSetCL` has no `§6.4`) |
| **Medium** | ASD-STE100: Sentences > 25 words & `would` rationale | 42 + 17 | 42 sentences > 25w (max 46w at L75, 45w at L73, 44w–39w at L75); 17× `would` (mostly counterfactual rationale) |
| **Medium** | Concision & Clarity (Req 4 & Rule 5.5) | 7 blocks ≥ 250w | Good overall 47.6%, but `§2` (87.6%), `§3.2` (93.8%), `§3.5` (97.4%), `§4` (85.4%) remain dense; max block 647w (L75 cell), 541w (L99) |
| **Medium** | ASD-STE100: Passive voice | 48 genuine | `is updated`, `is declared`, `are written`, `is routed`, `is not carried`, `is skipped`, `is removed` |
| **Low** | Dictionary POS drift (Q1) | 2 terms (17×) | Verb-only terms used as nouns: `squash` (16×), `commit` (1×) |
| **Low** | Minor parameter-name omissions (Req 4) | 2 | `LoadInsertPorts` bound on `check_inst` and `StoreSetEnable` param name absent from twin |

---

## Detailed Findings

### 1. [HIGH] Semicolons in Prose (31 occurrences, Checklist #3)

Thirty-one prose semicolons remain in §1.0–§1.2 and §2 table cells (e.g., L41, L48 ×2, L49 ×2, L50 ×2, L54, L60, L72, L75). Splitting these at the semicolons will also eliminate most of the 42 sentences > 25 words.

---

### 2. [HIGH] External `XS` Provenance Citations (13 occurrences, Req 3)

- **L81 (6×):** `The chunk-XOR is the XS fold.`, `The XS worked example uses...`, `XS folds no tid...`, `not an XS formula.`, `The parity reduction to XS exactly...`
- **L96–L98, L110:** `(the XS fold)`, `XS reads the SSIT at Decode`, `the XS rate at the same size`, `The condition is the XS loadWaitStrict behaviour.`
- *Fix:* State the hash formula, SSIT read timing, and strict-mode condition directly without `XS` wrappers.

---

### 3. [HIGH] Broken Bare Local Reference (Line 120)

- **Location:** `LSQv2_StoreSetCL_SubBlock_Spec.md:120`
- **Text:** `The §6.4 candidate set (PSQ §3.8) holds a...`
- **Issue:** `StoreSetCL` has no `§6.4`. Replace with `Block §6.4` (or `The PSQ §3.8 candidate set`).

---

### 4. [MEDIUM] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Verdict: MIXED (Good 47.6% Overall Compression, but Light in §2/§3.2/§3.5 & 2 Large Monolithic Blocks).**

- **Functional-section retention:** Good compression in `§0` (40.5%), `§5` (36.9%), `§3.4` (63.2%), `§3.3` (69.9%), and `§3.6` cleanly dropped as rationale. Light compression in `§3.5` (97.4%), `§1.0` (96.1%), `§3.2` (93.8%), `§1.2` (91.9%), `§2` (87.6%), `§4` (85.4%), `§1.1` (80.2%), `§3.1` (79.0%).
- **Wall-of-text blocks ≥ 250w (7 blocks):** **L75 (`state_storeList` cell):** 647w; **L99 (§3.1 #4):** 541w; **L49 (`alloc_store` cell):** 423w; **L131 (§3.4 #2):** 368w; **L137 (§3.4 #5):** 307w; **L97 (§3.1 #2):** 306w; **L106 (§3.2 #0):** 274w.
- **Within-file repetition:** Heavy domain-term density (`SSIT`/`LFST`/`SSID`/`storeList` 270×, `strict`/violation/train 142×, squash/cancel 70×, `mdp_wakeup`/`mark_store_addr_ready` 39×, miss-born/untracked/`VEC_LFST_ENABLE` 28×).

---

### 5. [MEDIUM] ASD-STE100 Prose & Dictionary POS Drift

- **Sentences > 25 words (42 hits, max 46w):** L75 (46w, 44w, 43w, 41w, 39w, 36w), L73 (45w), L99 (39w, 35w), L49 (35w), L118 (35w), L60 (34w).
- **Non-simple tenses (19 hits):** 17× `would` (mostly counterfactual rationale: L25, L49, L75, L78, L86 ×4, L99 ×2), 2× present perfect (`has committed` L97, L146).
- **Genuine passive voice (48 hits):** e.g., L13 `is updated`, L19 `is declared`, L22/L33 `are/is written`, L24 `is routed`, L48 `is not carried`, L49 `is skipped`, L53 `is removed`.
- **Dictionary POS drift (very low — 2 terms, 17×):** `squash` (16×), `commit` (1×).

---

## Functional Coverage & Coverage Ledger Verification

- **Cross-references:** **87/87 external 16-set refs resolve cleanly**; 1 broken bare local ref (L120 `§6.4`).
- **Structural & table parity:** Exact 1:1 preservation of §0, §1.0 (5/5), §1.1 (8/8), §1.2 (2/2), §1.3, §2 (9/9), §3.1–§3.5 (§3.6 evidence/acceptance section cleanly dropped), §4 (8/8), §5 (2/2). Dropped §6, §7, §7.1, §8 cleanly.
- **Identifier diff:** Of 39 absent single-token identifiers in source §0–§5, 37 are v1/retired/cross-block symbols (`StoreSetCL_SubBlock_Spec.md`, `MemDepUnit_Block_Spec.md`, `SQSize`, `VsIdxW`, `st_addr_ready_ptr`, `st_addr_ready_vec`, `st_data_ready_vec`, `pending_producers`, `issue_store`, `EnableMdp`, `LFSTEnable`). **Two minor parameter names** (`LoadInsertPorts` bound on `check_inst` and `StoreSetEnable` param) are absent from the twin.
- **Coverage Ledger (`COVERAGE_LEDGER.md` lines 3427–3629):** All source units accounted for, zero unclassified.
