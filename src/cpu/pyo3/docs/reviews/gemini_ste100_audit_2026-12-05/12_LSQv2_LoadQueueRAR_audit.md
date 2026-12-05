# STE100 Audit Report 12/16 — `LSQv2_LoadQueueRAR_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LoadQueueRAR_SubBlock_Spec.md` (50,893 bytes / 8,159 words; **62.4%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md` (84,627 bytes / 13,066 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Clean STE100 Prose; 8 `XS` Provenance Leaks & Light Compression).**

`LSQv2_LoadQueueRAR_SubBlock_Spec.md` (RAR) is structurally clean and easy to read:
- **69/69 external 16-set cross-references resolve cleanly**, with **0 broken local refs**.
- **100% functional coverage & table-row parity** across §0–§5 (all 146 source units mapped in `COVERAGE_LEDGER.md`).
- **Very clean STE100 sentence discipline:** Only **2 sentences > 25 words** (max 33w), 2 `would`, 1 `has been`, 4 present perfect, and 36 passive-voice hits.

Remaining items to fix:
1. **8 `XS` external-provenance references & explicit rationale (Req 3):** L34 (2×), L46, L134, L147 (`retained XS constant. Its rationale is...`), L171, L172, L176.
2. **Concision (Partial Fail on Req 4, Pass on Clarity):** Four sections grew > 100% of source (`§1.4` 116.1%, `§3.2` 105.4%, `§4` 102.3%, `§1.2` 101.8%), though wall-of-text density is low (only 5 blocks ≥ 250w, max 385w).
3. **Dictionary POS drift (30×)** and **1 heading semicolon** (L49).

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **Medium** | External `XS` provenance & rationale leakage (Req 3) | 8 sites | L34 (`XS fidelity`), L46 (`replaces the XS...`), L134, L147 (`retained XS constant. Its rationale is...`), L171, L172, L176 |
| **Medium** | Concision & Clarity (Req 4) | 4 sections > 100%; 5 blocks ≥ 250w | `§1.4` 116.1%, `§3.2` 105.4%, `§4` 102.3%, `§1.2` 101.8%; max block 385w (L167) |
| **Medium** | Dictionary part-of-speech drift (Q1) | 6 terms (30×) | Verb-only terms used as nouns: `squash` (10×), `Nack` (8×, mixed casing), `commit` (4×), `park` (4×), `drain` (2×), `fire` (2×) |
| **Low** | ASD-STE100: Passive voice, tenses, >25w & semicolon | 36 + 7 + 2 + 1 | 36 passive hits; 2× `would`, 1× `has been`, 4× present perfect; 2 sentences > 25w (33w L82, 29w L47); 1 heading semicolon (L49) |

---

## Detailed Findings

### 1. [MEDIUM] External `XS` Provenance & Rationale Leakage (`REQUIREMENTS.md` Req 3)

`REQUIREMENTS.md` states: *"A fact sourced from an external architecture stays as a statement of the fact, without the citation wrapper."* RAR retains **8 `XS` citation wrappers** (plus explicit rationale at L147):
- L34 (×2): `- **XS fidelity.** This block reproduces the XS structure's hash, match semantics...`
- L46: `The index form replaces the XS age-windowed revokeLastCycle...`
- L134: `The XS ldld_vio_check_enable is a config...`
- L147: `...2 × factor is the retained XS constant. Its rationale is one call...`
- L171: `The behaviour is the XS structure's behaviour and stands.`
- L172: `The XS structure's 3 CAM read ports reduce...`
- L176: `The XS structure gates the flag through a...`
- *Fix:* State the functional rules directly without `XS` attribution or `Its rationale is...` framing.

---

### 2. [MEDIUM] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Verdict: PARTIAL FAIL on Req 4 (light compression inside §0–§5), PASS on Clarity.**

#### 2a. Functional-Section Word Retention (Source §0–§5 vs. Twin)
Overall 62.4% (13,066w → 8,159w). Four sections grew slightly longer than the source (`§1.4` 116.1%, `§3.2` 105.4%, `§4` 102.3%, `§1.2` 101.8%), and most others retain **74%–100%** (`§1.3` 100.0%, `§3.5` 93.8%, `§1.1` 90.5%, `§3.3` 88.4%, `§3.1` 84.1%, `§5` 80.2%, `§2` 76.1%, `§3.4` 74.5%). Only `§0` (60.2%) compressed noticeably.

#### 2b. Wall-of-Text Blocks ≥ 250 Words (5 blocks; Rule 5.5)
- **L167 (§4 Visibility matrix):** 385w; **L44 (§1.1 `alloc_and_query` cell):** 331w; **L147 (§3.5):** 315w; **L51 (§1.2):** 287w; **L99 (§3.2):** 254w.

#### 2c. Within-File Repetition
- Modest and focused: `nuke`/violation (**39×**), release fold/born-released (**29×**), `ld_wb_ptr`/`LQIdW` (**27×**), `revoke`/`C_RAR` (**15×**), `snoop` (**10×**), `flushAfter` (**10×**).

---

### 3. [MEDIUM] Dictionary POS Drift & ASD-STE100 Prose

- **Dictionary POS drift (6 verb-only terms used as nouns, 30×):** `squash` (10×), `Nack` (8× — also mixed casing vs `NACK`), `commit` (4×), `park` (4×), `drain` (2×), `fire` (2×).
- **Sentences > 25 words (2 hits, max 33w):** L82 (33w), L47 (29w).
- **Non-simple tenses (7 hits):** 2× `would` (L118, L132), 1× `has been` (L128), 4× present perfect (L78, L91, L115 ×2).
- **Genuine passive voice (36 hits):** e.g., L16 `is declared`, L23 `is stored`, L24 `is recorded`, L26 `is never dropped`, L44 `is evaluated`/`is skipped`/`is presented`, L47 `is stated`, L65 `is consumed`.
- **Semicolon (1 hit):** Heading at L49 (`### 1.2 Response (registered; read by LoadUnit at s3)`).

---

## Functional Coverage & Coverage Ledger Verification

- **Cross-references:** **69/69 external 16-set refs resolve cleanly**; **0 broken local refs**.
- **Structural & table parity:** Exact 1:1 section preservation (`§0`, `§1.1` 5/5, `§1.2`, `§1.3` 4/4, `§1.4`, `§2` 12/12, `§3.1`–`§3.5`, `§3.2` 6/6, `§4` 6/6, `§5`). Dropped §6–§8 cleanly.
- **Identifier diff:** All 8 absent single-token identifiers in source §0–§5 are XS/deleted/cross-file symbols (`LoadQueueRAR.scala`, `query.req`, `entries[i].lrq_idx` struck, `nuke_pipe.p0[]`, `RawIdxW`, `C_SMF`, `ldWbPtr`, `generation_alloc`). **Zero functional mechanisms lost.**
- **Coverage Ledger (`COVERAGE_LEDGER.md` lines 3012–3240):** 93 CARRIED + 18 TEST-MAPPED + 30 DROPPED-provenance + 5 DROPPED-rationale = **146 units**, zero unclassified.
