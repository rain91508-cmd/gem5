# STE100 Audit Report 13/16 — `LSQv2_LQSupport_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LQSupport_SubBlock_Spec.md` (30,841 bytes / 4,914 words; **67.1%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md` (47,424 bytes / 7,321 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Cleanest ASD-STE100 Grammar in the Entire Set).**

`LSQv2_LQSupport_SubBlock_Spec.md` (LQSupport) has the strongest ASD-STE100 grammar compliance of any file audited so far:
- **Zero prose sentences > 25 words** (only L5's `Contents` line exceeds 25w).
- **Zero non-simple tenses** (0× `would`/`will`, 0× `has/have been`, 0× present perfect) and only **8 genuine passive-voice** clauses across the entire file.
- **Zero** `RULED`, `ADR`, dates, ruling tags, `.md` names, markdown links, `source spec`, or contractions.
- **37/37 external 16-set cross-references resolve cleanly**, with **100% table-row parity** and **100% functional coverage** (all 102 source units mapped in `COVERAGE_LEDGER.md`).
- **Clear and readable:** Compact 4,914-word spec with only **1 block ≥ 250 words** (L43 at 258w).

Only two minor/medium cleanup areas remain: **7 `XS` external-provenance citations** (Req 3) and **4 table-cell semicolons** (Checklist #3), plus minor `drain`/`squash` POS drift (26×).

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **Medium** | External `XS` provenance citations (Req 3) | 7 | L11 (`to XS`), L23 (`XS §7.6 fidelity`), L67 (`XS LoadQueueNWriteBanks`), L100 (`XS §7.2`), L114 (2× `XS`), L164 (`no users in XS`) |
| **Medium** | Semicolons in table cells (Checklist #3) | 4 | L36, L37, L86, L156 |
| **Low** | Dictionary part-of-speech drift (Q1) | 2 terms (26×) | Verb-only terms used as nouns: `drain` (22×), `squash` (4×) |
| **Low** | Concision: Slight STE expansion in short sections | 7 sections > 100%; 1 block ≥ 250w | Compact overall (4,914w), but short sections grew 101%–122% (`§1.2`, `§3.1`, `§3.3`–`§3.5`, `§4`); only 1 block ≥ 250w (L43, 258w) |
| **Low** | ASD-STE100: Passive voice | 8 genuine | L17 `is declared`, L23/L100 `are dropped`, L67 `is recorded`, L89 `is delivered`, L136 `is built`, L164 `is not built`, L166 `are evaluated` |

---

## Detailed Findings

### 1. [MEDIUM] External `XS` Provenance Citations (`REQUIREMENTS.md` Req 3)

`REQUIREMENTS.md` requires facts sourced from external architectures to stand directly without citation wrappers. Seven `XS` wrappers remain:
- L11: `Bit-identical match semantics to XS is a hard requirement.`
- L23: `- **XS §7.6 fidelity.**`
- L67: `num_write = 3 is the XS LoadQueueNWriteBanks write-bank...`
- L100: `Bit i of each field is an XOR fold (XS §7.2):`
- L114 (×2): `Kinds 2 and 3 are bit-identical to XS LqPAddrModule. Kind 1 diverges from XS.`
- L164: `The virtual-address CAM has no users in XS.`

---

### 2. [MEDIUM] Semicolons in Table Cells (4 occurrences, Checklist #3)

- L36 (`§1.1`), L37 (`§1.1`), L86 (`§2`), L156 (`§4`). Replace semicolons with periods or commas.

---

### 3. [LOW] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Verdict: PASS on Clarity, MINOR POLISH on Req 4.**
- **Functional-section retention:** Overall 67.1% (7,321w → 4,914w). `§1.1a` compressed strongly (39.3%), `§1.1` to 76.3%, `§1.3` to 74.8%. Seven short sections grew slightly >100% (`§1.2` 114.1%, `§1.4` 175.0% [12w→21w], `§3.1` 101.6%, `§3.3` 106.6%, `§3.4` 122.2%, `§3.5` 101.8%, `§4` 104.0%) because short source phrases were expanded into full STE sentences.
- **Wall-of-text density:** Virtually none — only **1 block ≥ 250 words** (L43 at 258w).
- **Within-file repetition:** Minimal and well-scoped (`FreeList`/pending-free 32×, redirect/squash 10×).

---

### 4. [LOW] Dictionary POS Drift & ASD-STE100 Prose

- **Dictionary POS drift:** Only 2 verb-only terms used as nouns (`drain` 22×, `squash` 4×).
- **STE100 grammar:** **0 prose sentences > 25w**, **0 non-simple tenses**, **0 contractions**, and only **8 genuine passive-voice** hits.

---

## Functional Coverage & Coverage Ledger Verification

- **Cross-references:** **37/37 external 16-set refs resolve cleanly**; 0 broken local refs (the 2 `§7.6`/`§7.2` hits are `XS §7.6`/`XS §7.2`, flagged in Finding #1).
- **Structural & table parity:** Exact 1:1 section preservation (`§0`, `§1.1` 6/6, `§1.1a`, `§1.2` 6/6, `§1.3` 3/3, `§1.4`, `§2` 8/8, `§3.1`–`§3.6`, `§3.3` 4/4, `§4` 5/5, `§5`). Dropped §6–§8 cleanly.
- **Identifier diff:** Only 2 absent identifiers in source §0–§5 — `FreeList.scala` and `LoadQueueData.scala` (both XS source filenames). **100% functional coverage.**
- **Coverage Ledger (`COVERAGE_LEDGER.md` lines 3241–3426):** 73 CARRIED + 9 TEST-MAPPED + 20 DROPPED-provenance + 0 DROPPED-rationale = **102 units**, zero unclassified.
