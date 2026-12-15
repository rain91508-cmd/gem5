# STE100 Audit Report 05/16 — `LSQv2_StoreUnit_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_StoreUnit_SubBlock_Spec.md` (118,283 bytes / 18,873 words; **59.4%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md` (199,973 bytes / 31,787 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**FAIL / NEEDS REVISION (Banned `ADR` Citations, Heavy STE100 Sentence-Length Violations & Weak Concision).**

`LSQv2_StoreUnit_SubBlock_Spec.md` is functionally complete with **200/200 external 16-set cross-references resolving cleanly**, **100% active table-row parity**, **zero semicolons/contractions**, and all 233 source units mapped in `COVERAGE_LEDGER.md`. However, it fails `REQUIREMENTS.md` on three fronts:
1. **Banned `ADR` citations & history phrasing leaked (Req 3):** `ADR 0022` appears twice (L38, L72), alongside `previously` (L138), `supersedes the v1 simplification` (L183), and `v1 C8 surface` (L81).
2. **80 sentences > 25 words (ASD-STE100 Rule 5.1):** Peaking at **140 words** (L74) and **82 words** (L38), with §1.1/§1.2/§2 table cells left with long un-split compound clauses.
3. **Concision failure inside functional sections (Req 4):** Functional sections (§0–§5) retain **72%–99.6%** of source word count (`§3.4` 99.6%, `§3.8` 95.3%, `§4` 95.2%, `§3.9` 94.2%), with **17 monolithic blocks ≥ 250 words** (up to 682w at L121).

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **High** | Banned `ADR` & legacy/history tokens (Req 3) | 9 sites | `ADR 0022` (L38, L72); `previously` (L138); `supersedes the v1 simplification` (L183); `v1 C8 surface` (L81); 4 other `v1` mentions |
| **High** | ASD-STE100: Sentences > 25 words | 80 | Max **140 words** (L74), 82w (L38), 72w (L72, L79), 71w (L72), 70w (L104), 66w (L74), 62w (L104, L106) |
| **Medium** | Concision & Clarity (Req 4 & Rule 5.5) | 17 blocks ≥ 250w | §0–§5 retain 72%–99.6% of source (`§3.4` 99.6%, `§3.8` 95.3%); max block 682w (L121), 628w (L153), 551w (L126) |
| **Medium** | Dictionary part-of-speech drift (Q1) | 10 terms (79×) | Verb-only terms used as nouns: `park` (18×), `Nack` (14×, mixed casing), `drain` (12×), `fire` (11×), `latch` (11×), `census` (5×) |
| **Medium** | ASD-STE100: Non-simple tenses & passive voice | 24 + 108 | 7× `would`, 3× `will`, 1× `have been`, 13× `has/have + past participle`; 108 genuine passive clauses |

---

## Detailed Findings

### 1. [HIGH] Banned `ADR` Citations & Legacy/History Phrasing (`REQUIREMENTS.md` Req 3)

1. **`ADR 0022` (2 hits):**
   - L38 (§1.0): `translate_req issue (ADR 0022 tag, is_sq=1, + the tlb_hint...)`
   - L72 (§1.2): `(tag=ADR 0022 is_sq=1 + is_frag1 = 0...)`
   - *Fix:* Replace `ADR 0022 tag` with `Block §2 ReqTagW tag` (or simply `tag`).
2. **History / superseded narratives:**
   - L138 (§3.1a): `...is the *last* input this stage previously had to reach the VectorLSQ record...`
   - L183 (§3.4): `— three terms (supersedes the v1 simplification "reservation_valid...")`
   - L81 (§1.2): `via the parent bridges (v1 C8 surface)`
   - L180 (§3.4): `This completion is the v1 1-cycle WritebackEvent failure...`
   - L56–L58 (§1.1): 3 `v1` references (`v1 caller`, `v1-frozen port`, `v1 surface`).

---

### 2. [HIGH] ASD-STE100 Prose Violations

1. **Sentences > 25 words (80 hits, max 140w):**
   - L74 (`write_addr` cell): **140 words** and **66 words**
   - L38 (§1.0): **82 words**
   - L72 (`translate_req` cell): **72 words** and **71 words**
   - L79 (`write_data` cell): **72 words**
   - L104 (`vstd` cell): **70 words** and **62 words**
   - L106 (`fault_latch` cell): **62 words**; L105 (`state_rsv` cell): **59 words**; L57 (`execute_vec_store` cell): **56 words**; L73: **56 words**.
2. **Non-simple tenses (24 hits):**
   - **7× `would`** (mostly counterfactual rationale: L104 ×3, L121, L152, L154 ×2)
   - **3× `will`** (L116, L148, L195)
   - **1× `have been`** (L184)
   - **13× `has/have + past participle`** (L121 ×2, L137, L147, L148, L152, L153 ×2, etc.)
3. **Genuine passive voice (108 hits):** e.g., L16 `is declared`, L38 `is taken`, L47 `is computed`, L56 `is needed`, L59 `is ignored`, L72 `is dropped`, L73 `is presented`, L74 `were skipped`/`is stored`/`is derived`.

---

### 3. [MEDIUM] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Verdict: FAILS Req 4 ("as concise as possible").**

#### 3a. Functional-Section Word Retention (Source §0–§5 vs. Twin)
Overall 59.4% (31,787w → 18,873w) comes mostly from stripping §6–§8. Inside §0–§5, most functional sections barely compressed:
- `§3.4` **99.6%** (1,675w → 1,668w)
- `§3.8` **95.3%** (507w → 483w)
- `§4` **95.2%** (771w → 734w)
- `§3.9` **94.2%** (292w → 275w)
- `§3.5` **87.5%**, `§3.1` **85.2%**, `§3.7` **84.6%**, `§3.2` **82.9%**, `§0` **81.9%**, `§3.1a` **81.7%**, `§1.3` **80.2%**.

#### 3b. Wall-of-Text Blocks ≥ 250 Words (17 blocks; violates Rule 5.5's 6-sentence cap)
- **L121 (§3.1 #3 `translate_req`):** 682 words in one paragraph
- **L153 (§3.2 #4 Fault):** 628 words in one paragraph
- **L126 (§3.1a):** 551 words in one paragraph
- **L182 (§3.4):** 458 words; **L92 (§1.3):** 397 words; **L72 (§1.2 `translate_req` cell):** 395 words; **L221 (§3.8):** 373 words; **L177 (§3.4 #2):** 364 words; **L162 (§3.3 #1):** 356 words; **L152 (§3.2 #3):** 332 words; **L208 (§3.6):** 313 words; **L145 (§3.2 #1a):** 308 words.

#### 3c. Within-File Repetition
- SC / verdict / reservation / `exok` / `nc_sc_verdict`: **109×** across §0, §1.1–§1.3, §2, §3.3, §3.4, §4
- `VStdEntries` / vector store data / STD: **59×** across §0, §1.0–§1.2, §2, §3.3, §3.5
- Park / re-STA / replay-free / over-reserve: **53×** across §0, §1.2, §3.1, §3.2, §4
- RAW check / fire site / settle pulse: **50×**; `tlb_hint` / stale / annul / TLBI: **37×**; cross-line / misaligned: **24×**.

---

### 4. [MEDIUM] Dictionary & Part-of-Speech Compliance (`PROJECT_DICTIONARY.md`)

**Verb-only registered terms used as nouns (10 terms, 79 occurrences):**

| Term | Registered POS | Noun-like Uses in StoreUnit | Examples |
|---|---|---:|---|
| `park` | verb | 18 | `the park`, `A park` |
| `NACK` | verb | 14 | `a Nack`, `the Nack`, `The Nack` *(mixed casing `Nack` vs `NACK`)* |
| `drain` | verb | 12 | `The drain`, `the drain` |
| `fire` | verb | 11 | `its fire`, `The fire`, `the fire` |
| `latch` | verb | 11 | `the latch`, `The latch`, `One latch` |
| `census` | verb | 5 | `the census`, `The census` |
| `coalesce` | verb | 3 | `the coalesce` |
| `squash` | verb | 3 | `A squash`, `the squash`, `The squash` |
| `commit` | verb | 1 | `at commit` |
| `retire` | verb | 1 | `The retire` |

---

### 5. Functional Coverage & Cross-Reference Audit

- **Cross-references:** **200/200 external 16-set refs resolve cleanly**; **0 broken local refs** (L7 `§6.3`/`§6.4a` are chained under `Block`).
- **Structural & table parity:** Exact 1:1 section preservation (`§0`, `§1.0` 6/6, `§1.1` 10/10, `§1.2` 12/12, `§1.3`, `§2` 6/6 active, `§3.1`–`§3.9` including `§3.1a`, `§4` 18/18 active, `§5`). Dropped §6–§8 cleanly.
- **Identifier diff:** All 26 absent single-token identifiers in source §0–§5 are legitimately dropped legacy/XS/deleted/struck symbols (`NewStoreUnit.scala`, `StdExeUnit.scala`, `VStdExeUnit.scala`, `SQStoreCL_SubBlock_Spec.md`, `LSQ_Block_Spec.md`, `ls_insts`, `orb_idx`, `paddr2`, `memory_type2`, `sc_released`, `non_spec_release`, `updateLFST`, `state_tlb_walk_epoch[tid]`, `pending_exec_store_data`, `addr_valid`). **Zero functional mechanisms lost.**
- **Coverage Ledger (`COVERAGE_LEDGER.md` lines 1280–1549):** 149 CARRIED + 18 TEST-MAPPED + 65 DROPPED-provenance + 1 DROPPED-rationale = **233 units**, zero unclassified.
