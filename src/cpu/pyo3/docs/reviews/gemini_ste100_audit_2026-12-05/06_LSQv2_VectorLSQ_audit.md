# STE100 Audit Report 06/16 — `LSQv2_VectorLSQ_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_VectorLSQ_SubBlock_Spec.md` (75,177 bytes / 11,800 words; **54.4%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md` (139,036 bytes / 21,708 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH FINDINGS (Cleanest After Parent, Needs Minor Cleanup & Concision Polish).**

`LSQv2_VectorLSQ_SubBlock_Spec.md` has **zero banned provenance tokens** (`RULED`, `ADR`, dates, ruling tags, `.md` names, markdown links, `source spec`, contractions, `has/have been`), **144/144 external 16-set cross-references resolving cleanly**, **100% table-row parity** and **100% functional coverage** across §0–§5 (all 171 source units mapped in `COVERAGE_LEDGER.md`), and low STE100 error counts (only 9 sentences > 25w, 3 `would`, 3 present perfect).

Remaining issues to fix:
1. **1 broken bare local cross-reference (High):** L183 cites `the §3.1a zero-participation arm` — `VectorLSQ` has no `§3.1a` (target is **`StoreUnit §3.1a`**).
2. **4 semicolons in prose (Medium):** L82 (§2 `uopNum` enumeration).
3. **2 legacy `former` mentions (Low):** L82 (`The former last test`), L130 (`The former indirection`).
4. **Concision & Clarity (Medium — Partial Fail on Req 4):** Functional sections (§0–§5) still retain **66%–96%** of source word count, with **14 wall-of-text blocks ≥ 250w** (up to 449w in a single §2 table cell).

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **High** | Broken local cross-reference | 1 | L183: bare `§3.1a` (VectorLSQ has no §3.1a; should be `StoreUnit §3.1a`) |
| **Medium** | Semicolons in prose (Checklist #3) | 4 | L82 (4× in `uopNum` kind-split enumeration) |
| **Medium** | Concision & Clarity (Req 4 & Rule 5.5) | 14 blocks ≥ 250w | §0–§5 retain 66%–96% of source; max block 449w (L82 cell), 353w (L116), 347w (L117) |
| **Medium** | Dictionary part-of-speech drift (Q1) | 6 terms (28×) | Verb-only terms used as nouns: `latch` (18×), `squash` (6×), `drain` (2×), `commit` (1×), `fire` (1×), `retire` (1×) |
| **Medium** | ASD-STE100: Passive voice & >25w sentences | 49 + 9 | 49 genuine passive clauses; 9 sentences > 25w (max 41w at L51, 40w at L194, 34w at L82) |
| **Low** | Legacy `former` phrasing & minor tenses | 2 + 6 | L82 & L130 (`former`); 3× `would` (L70, L141, L183); 3× present perfect (L130, L131, L184) |

---

## Detailed Findings

### 1. [HIGH] Broken Local Cross-Reference (Line 183)

- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md:183` (§4.1)
- **Twin text:** `...whole-register store never takes the §3.1a zero-participation arm.`
- **Issue:** `VectorLSQ` has no `§3.1a` section. The zero-participation arm for vector stores is defined in **`StoreUnit §3.1a`**.
- **Fix:** Replace `§3.1a` with `StoreUnit §3.1a`.

---

### 2. [MEDIUM] Semicolons in Prose (4 occurrences, Line 82)

- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md:82` (§2 `uopNum`)
- **Excerpt:** `non-segment ...; unit-stride segment ...; strided segment ...; indexed segment ...; ... in every case`
- **Fix:** Split into separate short sentences or a vertical bullet list (which also fixes the 34-word sentence at L82).

---

### 3. [MEDIUM] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Verdict: PARTIAL FAIL on Req 4 ("as concise as possible") — noticeably cleaner than LoadUnit/StoreUnit, but still less compressed than Parent (29.6%).**

#### 3a. Functional-Section Word Retention (Source §0–§5 vs. Twin)
Overall 54.4% (21,708w → 11,800w) is driven mostly by dropping §6–§8. Inside §0–§5, sections retain **66%–96%** of source word count:
- `§1` 96.4%, `§3.6` 93.9%, `§1.0` 91.8%, `§4` 90.1%, `§1.3` 89.9%, `§3.4` 86.9%, `§4.1` 85.8%, `§3.1` 82.7%, `§5` 80.6%, `§3.5` 79.3%, `§0` 78.5%, `§3.3` 78.1%, `§3.2` 77.7%, `§1.2` 69.4%, `§2` 68.4%, `§1.1` 65.8%.

#### 3b. Wall-of-Text Blocks ≥ 250 Words (14 blocks; violates Rule 5.5's 6-sentence cap)
- **L82 (§2 `iq-idx latch` table cell):** 449 words in one cell
- **L116 (§3.1 #2):** 353 words; **L117 (§3.1 #3):** 347 words; **L70 (§1.3):** 332 words; **L131 (§3.3 #3):** 330 words; **L91 (§2 `UNIT_STRIDE_WHOLE` cell):** 317 words; **L148 (§3.4):** 303 words; **L100 (§2):** 298 words; **L130 (§3.3 #2):** 296 words; **L125 (§3.2 #4):** 291 words; **L51 (§1.1 `execute_vec_load` cell):** 289 words; **L152 (§3.5 #1):** 284 words; **L32 (§0):** 279 words; **L83 (§2 `fs_idx` cell):** 251 words.

#### 3c. Within-File Repetition
- Segment / `field_idx` / `chunk_idx` / `nf`: **92×** across §0, §1.1, §2, §3.1, §3.4
- `alloc_slot` / `mb_index`: **41×**; `vstart` / tri-state: **34×**; indexed / `idx_eew` / ordered: **29×**; `accept_vec_uop` / pass-through: **14×**; dispatch latch / `fs_idx` / fault record: **12×**.

---

### 4. [MEDIUM] Dictionary & Part-of-Speech Compliance (`PROJECT_DICTIONARY.md`)

**Verb-only registered terms used as nouns (6 terms, 28 occurrences):**
`latch` (18× — note `dispatch latch` is registered as a noun, though bare `the latch`/`this latch` is used repeatedly), `squash` (6×), `drain` (2×), `commit` (1×), `fire` (1×), `retire` (1×).

---

### 5. [MEDIUM] ASD-STE100 Prose & Legacy Polish

- **Sentences > 25 words (9 hits, max 41w):** L51 (41w payload tuple + prose), L194 (40w out-of-scope list), L82 (34w), L5 (31w contents line), L52 (28w), L117 (27w), L190 (27w), L70 (26w), L148 (26w).
- **Non-simple tenses (6 hits):** 3× `would` (L70, L141, L183 — counterfactual rationale), 3× present perfect (`has left` L130, `has landed` L131, `have completed` L184).
- **Genuine passive voice (49 hits):** e.g., L10 `is not produced`, L17 `is declared`, L19–L20 `are allocated`/`is released`, L29 `is routed`, L32 `is kept`/`is dropped`, L51 `are latched`, L59 `are not carried`.
- **Legacy `former` phrasing (2 hits):** L82 (`The former last test`), L130 (`The former indirection through the VSQ link head`).

---

## Functional Coverage & Coverage Ledger Verification

- **Cross-references:** **144/144 external 16-set refs resolve cleanly**; 1 broken local ref (L183 `§3.1a` → `StoreUnit §3.1a`).
- **Structural & table parity:** Exact 1:1 section preservation (`§0`, `§1.0` 4/4, `§1.1` 5/5, `§1.2` 3/3, `§1.3` 2/2, `§2` 12/12, `§3.1`–`§3.6`, `§3.4` 8/8, `§4` 8/8, `§4.1`, `§5`). Dropped §6–§8 cleanly.
- **Identifier diff:** All 21 absent single-token identifiers in source §0–§5 are legitimately dropped Spike/XS/deleted/provenance symbols (`GenRealFlowNum`, `VI_CHECK_LOAD`/`VI_CHECK_STORE`/`VI_CHECK_ST_INDEX`/`VI_LD`/`VI_LD_INDEX`/`VI_ST`, `vl1re64.v`/`vle`/`vlse`/`vlse32.v`, `VecUopEntries`, `uops[]`, `vecReplay`, `iq_dispatch`, `W18a`/`W18b`). **Zero functional mechanisms lost.**
- **Coverage Ledger (`COVERAGE_LEDGER.md` lines 1550–1815):** 102 CARRIED + 22 TEST-MAPPED + 47 DROPPED-provenance + 0 DROPPED-rationale = **171 units**, zero unclassified.
