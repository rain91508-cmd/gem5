# STE100 Audit Report 08/16 — `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (51,630 bytes / 8,204 words; **62.2%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (86,026 bytes / 13,184 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Clean STE100 Prose; Minor Legacy Column, Semicolons & Light Compression).**

`LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (VLQ) is one of the cleanest twins in the set:
- **Zero** `RULED`, `ADR`, dates, ruling tags, `.md` names, markdown links, `source spec`, or contractions.
- **61/61 external 16-set cross-references resolve cleanly**, with **100% active table-row parity** and **100% functional coverage** across §0–§5 (all 124 source units mapped in `COVERAGE_LEDGER.md`).
- **Very strong STE100 sentence discipline:** Only **3 sentences > 25 words** (max 28w), only **1 `would`**, **2 `has been`**, **5 present perfect**, and **35 passive-voice** hits.

Remaining items to fix:
1. **Legacy `XS equivalent` table column (L142) & `v1` mention (L164)** (Req 3).
2. **5 semicolons** in headings/table cells (L53, L85, L138, L174, L189) (Checklist #3).
3. **Concision (Partial Fail on Req 4):** Most §0–§5 sections retain 77%–98% of source word count, and 3 small sections grew >100% (`§HEADER` 105.0%, `§3.6` 136.2%, `§4.1` 107.1%), though wall-of-text density is low (only 5 blocks ≥ 250w).
4. **Dictionary POS drift:** 5 verb-only terms used as nouns (42×).

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **Medium** | Legacy `XS` column & `v1` reference (Req 3) | 2 | L142 `| Step | Action | XS equivalent |`; L164 `The v1 older_stores_scanned commit-hold` |
| **Medium** | Semicolons (Checklist #3) | 5 | L53, L85, L138, L174, L189 |
| **Medium** | Concision & Clarity (Req 4) | 3 sections > 100%; 5 blocks ≥ 250w | §0–§5 mostly 77%–98% of source (`§3.6` 136.2%, `§4.1` 107.1%); max block 407w (L159) |
| **Medium** | Dictionary part-of-speech drift (Q1) | 5 terms (42×) | Verb-only terms used as nouns: `squash` (19×), `retire` (13×), `drain` (6×), `commit` (3×), `NACK` (1×) |
| **Low** | ASD-STE100: Tenses, passive voice & >25w sentences | 8 + 35 + 3 | 1× `would` (L124), 2× `has been`, 5× present perfect; 35 genuine passive hits; 3 sentences of 28w (L5, L49 ×2) |
| **Low** | Informal cross-reference form | 1 | L152: `The parent's §3.7 handler` → `Parent §3.7` |

---

## Detailed Findings

### 1. [MEDIUM] Legacy `XS` Column & `v1` Reference (`REQUIREMENTS.md` Req 3)

- **L142 (§3.4 recovery table):** Retains the `XS equivalent` column from the source spec (`| Step | Action | XS equivalent |`). External XiangShan equivalence mappings contribute nothing to an implementer and should be dropped per Req 3.
- **L164 (§3.5):** `The v1 older_stores_scanned commit-hold...` — remove the `v1` historical framing.

---

### 2. [MEDIUM] Semicolons (5 occurrences, Checklist #3)

- L53 (heading `### 1.2`), L85 (`§2` cell `§1.1; Parent W22`), L138 (heading `### 3.4`), L174 (heading `### 4.1`), L189 (`§4.2` table cell `combinational return; state at next edge`). Replace semicolons with commas or periods.

---

### 3. [MEDIUM] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Verdict: PARTIAL FAIL on Req 4 (light compression inside §0–§5), PASS on Clarity (readable, few long blocks).**

#### 3a. Functional-Section Word Retention (Source §0–§5 vs. Twin)
Overall 62.2% (13,184w → 8,204w). Good compression in `§0` (49.6%) and `§3.5` (54.4%), but most other sections retain **77%–98%** (`§1.2` 97.9%, `§3.2` 95.9%, `§3.1` 93.3%, `§4.2` 92.6%, `§3.4` 88.2%, `§1.3` 85.9%, `§5` 85.0%, `§2` 84.1%, `§3.3` 80.5%), and 3 short sections grew > 100% (`§HEADER` 105.0%, `§3.6` 136.2%, `§4.1` 107.1%).

#### 3b. Wall-of-Text Blocks ≥ 250 Words (5 blocks; Rule 5.5)
- **L159 (§3.5 #2):** 407w; **L108 (§3.2 #2):** 382w; **L144 (§3.4 cell):** 300w; **L49 (§1.1 `cancel_after` cell):** 264w; **L148 (§3.4):** 262w.

#### 3c. Within-File Repetition
- Modest and reasonable: `ld_wb_ptr` / dequeue scan (**23×**), `cancel-marked` / `cancel_after` (**22×**), `mark_committed` / completion mark (**16×**), `LQIdW`/`LQIdxW` (**16×**), `pop_by_retire_pos` / retire watermark (**13×**), echo hold (**12×**), `dst_initialised` (**9×**).

---

### 4. [MEDIUM] Dictionary POS Drift & ASD-STE100 Prose

- **Dictionary POS drift (5 verb-only terms used as nouns, 42×):** `squash` (19×), `retire` (13×), `drain` (6×), `commit` (3×), `NACK` (1×).
- **Sentences > 25 words (3 hits, max 28w):** L5 (28w contents line), L49 (28w ×2).
- **Non-simple tenses (8 hits):** 1× `would` (L124 counterfactual rationale), 2× `has been` (L48, L85), 5× present perfect (`has retired` L86, `has cleared` L117/L177, `has landed` L122/L144).
- **Genuine passive voice (35 hits):** e.g., L21 `is declared`, L46 `is allocated`/`is presented`, L49 `be matched`, L50 `is committed`/`is freed`, L66 `is consumed`, L74 `are driven`.

---

## Functional Coverage & Coverage Ledger Verification

- **Cross-references:** **61/61 external 16-set refs resolve cleanly**; 0 broken local refs (L152 `The parent's §3.7 handler` → `Parent §3.7`).
- **Structural & table parity:** Exact 1:1 section preservation (`§0`, `§1.1` 7/7 active, `§1.2` 5/5, `§1.3`, `§2` 16/16 active, `§3.1`–`§3.6`, `§3.4` 4/4, `§4.1`–`§4.3`, `§4.2` 10/10, `§5`). Dropped §6–§8 cleanly.
- **Identifier diff:** All 18 absent single-token identifiers in source §0–§5 are legitimately dropped XS/v1/deleted/external symbols (`VirtualLoadQueue.scala`, `deqInSameRedirectCycle`, `enqCancel`, `enqPtrExt`, `Reg`, `ls_insts`, `ls_insts_free`, `num_ls_elem`, `recovering_step`, `VSQIdW`/`VsIdxW` cross-file note). **Zero functional mechanisms lost.**
- **Coverage Ledger (`COVERAGE_LEDGER.md` lines 2057–2268):** 85 CARRIED + 10 TEST-MAPPED + 27 DROPPED-provenance + 2 DROPPED-rationale = **124 units**, zero unclassified.
