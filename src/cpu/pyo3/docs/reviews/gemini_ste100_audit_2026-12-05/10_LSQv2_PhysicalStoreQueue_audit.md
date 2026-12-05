# STE100 Audit Report 10/16 — `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (98,826 bytes / 15,737 words; **26.0%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (385,348 bytes / 60,515 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Co-Benchmark With Parent for Concision & Clarity).**

`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (PSQ) is one of the strongest twins in the set:
- **Zero banned provenance/meta tokens:** 0 hits for `RULED`, `ADR`, dates, ruling tags, `.md` filenames, markdown links, `source spec`, semicolons, or contractions.
- **90/90 external 16-set cross-references resolve cleanly** (0 broken local refs).
- **100% active table-row parity** (`§1.1` 13/13, `§1.2` 6/6, `§2` 27/27 active, `§4` 14/14) and complete functional coverage across §0–§5.
- **Strong concision & clarity (Passes Req 4):** Compressed from 60,515 → **15,737 words (26.0%)**, with only **6 wall-of-text blocks ≥ 250w** (max 463w) and crisp, readable §3 sections.

Remaining polish items are medium/low: dictionary POS drift (106×), 111 passive-voice clauses, 25 sentences > 25w, 24 non-simple tenses, and 4 legacy `struck`/`former` phrases.

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **Medium** | Dictionary part-of-speech drift (Q1) | 11 terms (106×) | Verb-only terms used as nouns: `drain` (29×), `commit` (17×), `fire` (17×), `park` (15×), `retire` (12×), `squash` (7×) |
| **Medium** | ASD-STE100: Passive voice in prose | 111 genuine | `are allocated`, `is carried`, `is released`, `are written`, `are matched`, `is recorded`, `is never dropped` |
| **Medium** | ASD-STE100: Sentences > 25 words & tenses | 25 + 24 | 25 sentences > 25w (max 62w at L117, 60w at L56); 7× `would`, 3× `has/have been`, 14× present perfect |
| **Low** | Legacy `struck`/`former` phrasing (Req 3) | 4 | L154 (`The struck fields of earlier forms`), L274 (3× `The former ... does not exist`) |
| **Low** | Concision: Wall-of-text blocks ≥ 250w | 6 | Max 463w (L190), 414w (L55 cell), 380w (L71 cell) |

---

## Detailed Findings

### 1. [MEDIUM] Dictionary & Part-of-Speech Compliance (`PROJECT_DICTIONARY.md`)

**Verb-only registered terms used as nouns (11 terms, 106 occurrences):**

| Term | Registered POS | Noun-like Uses in PSQ | Examples |
|---|---|---:|---|
| `drain` | verb | 29 | `The drain`, `the drain` |
| `commit` | verb | 17 | `the commit` |
| `fire` | verb | 17 | `the fire`, `a fire`, `The fire` |
| `park` | verb | 15 | `A park`, `the park` |
| `retire` | verb | 12 | `the retire`, `at retire` |
| `squash` | verb | 7 | `a squash`, `the squash`, `A squash` |
| `latch` | verb | 3 | `the latch` |
| `coalesce` / `NACK` | verb | 2 each | `the coalesce`, `the Nack` |
| `absorb` / `grant` | verb | 1 each | `the absorb`, `the grant` |

---

### 2. [MEDIUM] ASD-STE100 Prose Violations

- **Sentences > 25 words (25 hits, max 62w):** L117 (62w five-mutator list), L56 (60w `write_data` payload), L5 (46w contents), L59 (35w, 30w, 28w), L55 (33w, 32w), L53 (31w), L64 (31w), L131 (29w), L118 (28w).
- **Non-simple tenses (24 hits):** 7× `would` (L31, L53, L71 ×3, L164, L178 — mostly counterfactual rationale), 3× `has/have been` (L98, L141, L198), 14× present perfect (`has committed`/`has reached`/`have arrived`/`has landed`/`has settled`).
- **Genuine passive voice (111 hits):** e.g., L12 `are allocated`, L16 `is carried`, L20 `is declared`, L32 `is released`, L34 `are written`, L37 `are matched`, L38 `is recorded`, L54 `is retained`/`is presented`/`is never dropped`.

---

### 3. [LOW] Legacy `struck` / `former` Phrasing (`REQUIREMENTS.md` Req 3)

- **L154 (§2):** `The struck fields of earlier forms do not exist.` → Drop or replace with direct state statement.
- **L274 (§3.6):** `The former exchange mechanism does not exist. The former promotion-fire mechanism does not exist. The former over-reserve buffer array does not exist.` → State directly without `former` (e.g., `No exchange mechanism, promotion-fire mechanism, or over-reserve buffer array exists.`).

---

### 4. Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Verdict: PASSES Req 4 ("as concise as possible") — co-benchmark with Parent.**

#### 4a. Functional-Section Word Retention (Source §0–§5 vs. Twin)
Overall **26.0%** (60,515w → 15,737w), with genuine compression across every heavy functional section:
- `§2` 36.3%, `§3.0` 18.3%, `§3.1` 33.1%, `§3.2` 29.1%, `§3.3` 41.4%, `§3.4` 21.2%, `§3.5` 21.2%, `§3.6` 10.0%, `§3.7` 22.5%, `§3.8` 16.0%, `§3.9` 17.9%, `§4` 36.7%, `§5` 25.5%.
- Only `§1.1` (79.0%) and `§1.3` (76.2%) remain somewhat dense.

#### 4b. Wall-of-Text Blocks ≥ 250 Words (6 blocks; Rule 5.5)
- **L190 (§3.1 replay search):** 463w; **L55 (§1.1 `write_addr` cell):** 414w; **L71 (§1.2 Frontier facts cell):** 380w; **L82 (§1.3):** 293w; **L56 (§1.1 `write_data` cell):** 275w; **L188 (§3.1):** 269w.

#### 4c. Within-File Repetition
- Compact and well-scoped across §1–§3: `drain`/`drain_frontier`/`absorb` (79×), `free_credits`/over-reserve (38×), replay search/replay-free (33×), frontiers (31×), AMO/CBO/SC (26×), `redirect_clean` (22×), `tlb_txn`/re-translation (15×), `forward_query` (10×).

---

## Functional Coverage & Coverage Ledger Verification

- **Cross-references:** **90/90 external 16-set refs resolve cleanly**; 0 broken local refs (L7 `§6.4a` chained under `Block`).
- **Structural & table parity:** Exact 1:1 section preservation (`§0`, `§1.1` 13/13, `§1.2` 6/6, `§1.3`, `§2` 27/27 active, `§3.0`–`§3.9`, `§4` 14/14, `§5`). Dropped §6–§8 cleanly.
- **Functional verification:** Verified §3.3 Forwarding (all 3 classes, type gate, owner conjunct, AMO/SC intra-uop guard, `in_window`/key match, and all 5 outcome arms intact) and identifier diff (absent symbols are XS/retired/cross-block names such as `StoreQueue.scala`, `EnterSbufferQueue`, `entry_end_sq_idx`, `VecUopEntries`, `bc_free_sq_entries`, `bc_iew_has_stores_to_wb`).
- **Coverage Ledger (`COVERAGE_LEDGER.md` lines 2540–2801):** All source units accounted for, zero unclassified.
