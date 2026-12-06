# STE100 2nd-Round Audit Report 11/16 — `LSQv2_LoadQueueRAW_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LoadQueueRAW_SubBlock_Spec.md` (177 lines, 10,649 words, 67,584 bytes — **57.4%** of full source; **78.6%** of source §0–§5; −508 words / −4.6% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md` (251 lines, 18,564 words, 122,020 bytes; §0–§5 = 13,542 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Functionally Exact, Zero Fabrications, Clean Provenance & 99.3% STE100 Sentence Compliance).**

Line-by-line semantic comparison of Twin §0–§5 against `block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md` confirms **complete semantic fidelity**:
- **Zero fabrications, zero semantic inversions, and zero functional omissions:** All 15 headings (§0–§5; §6–§8 dropped cleanly), all 5 tables (100% exact active row parity, with Block §0 I20's `Reset` and `Set / cleared by` column headings preserved), every port payload and bound (§1.1–§1.4), all 12 state rows (§2), registration/optimistic-`datavalid` (§3.1), entry release and in-pipe/deferred kill annulment (§3.2), the full P0–P3 pipeline with `willRevoke` / same-pass bypass / `P0Slots = 4` / oldest-wins + round-robin merge + `deferred[tid]` (§3.3), nuke payload and `store_vsq_id` training (§3.4), matched-delay pair and 7-step intra-pass order (§4), and all §5 simplifications match source accurately. All 9 body de-dup merges and 3 §0 adjudications in `COVERAGE_LEDGER.md` (L4585–4606, L4691–4720) are lossless.
- **Zero banned provenance/legacy/meta tokens:** Zero hits for `RULED`, `ADR`, dates, ruling tags, `.md` filenames, markdown links, `v1`/`XS`, contractions, `has/have been`, or prose-body semicolons. *(The two `superseded` hits at L138/L149 describe live `deferred[tid]` replacement, not spec history.)*
- **99.3% STE100 sentence-length compliance:** **954 / 961 sentences are ≤ 25 words** (only 7 sentences > 25w, max 48w).

Remaining items are minor cleanup:
1. **1 broken bare local ref (`§3.9` at L151 → `PSQ §3.9`) + 2 source-inherited imprecise external section pointers** (`Block §2.1` → `Block §2` for `RawIdxW` at L48; `VSQ §1.2` → `VSQ §1.3` for `age_matrix` at L171).
2. **Light compression inside §0–§5** (78.6% of source §0–§5; 0 subsections > 100%; 7 blocks ≥ 250w, max 720w at L138).
3. **Modest STE100 & dictionary debt:** 3 source-mirroring heading semicolons (L59, L69, L128), ~55 verb-as-noun POS uses across 7 terms, ~55 genuine passives, 16 non-simple tenses (`would` 9×, `will` 1×, perfect 6×), and ~107 unapproved STE words.

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Medium** | Broken bare ref & imprecise external pointers (new) | 3 sites | L151 bare `§3.9` → `PSQ §3.9`; L48 `Block §2.1` → `Block §2` (`RawIdxW`); L171 `VSQ §1.2` → `VSQ §1.3` (`age_matrix`) *(latter 2 inherited from source)* |
| **Medium** | Concision & monolithic blocks (Req 4 / Rule 6.2) | 7 blocks ≥250w | 10,649w (78.6% of §0–§5; 0 subsecs >100%); max 720w (L138), 467w (L135), 407w (L124), 337w (L133) |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 7 terms (~55×) | `squash` (24×), `fire` (19×), `latch` (4×), `park` (4×), `drain` (2×), `census` (1×), `NACK` (1×) |
| **Medium** | ASD-STE100: Passive voice, tenses & unapproved words | ~55 / 16 / ~107 | 9× `would` (4× counterfactual rationale at L133), 1× `will` (L55), 6× perfect; ~55 genuine passives; `therefore` (23×), `exists` (19×), `still` (18×) |
| **Low** | ASD-STE100: Sentences > 25 words | 7 | L160 (48w, 28w), L55 (36w), L159 (33w), L84 (28w), L32 (27w), L124 (27w) |
| **Low** | Heading semicolons, informal `there` & British spelling | 3 + 1 + 1 | Headings L59, L69, L128 (`;`); L151 (`reads it there`); L40 (`Behaviour`) |

---

## Detailed Findings

### 1. Semantic Fidelity, Coverage & Ledger Verification (Req 2, Req 4, Q4)

- **Line-by-line semantic verification:** Verified §0 (19 bullets), §1.1–§1.4 (all 4 callees, `resp[slot]`, `nuke_out` + both settle pulses, `visibility_frontier`), §2 (all 12 state rows including `nuke_pipe.p0/p1/p2` bypass mask and `deferred[tid]` entry identity), §3.1 (visibility condition, `same-cycle-cancel`, optimistic `datavalid`, `C_RAW` Nack), §3.2 (visibility release, squash mark + `deferred[tid]` + in-pipe annulment, revoke annulment, `sq_snap` exemption), §3.3 (2-site `P0Slots = 4` census, P0 `willRevoke` + same-pass bypass, P1 intra-uop guard + oldest-wins, P2–P3 settle pulses, same-thread/cross-thread merge + fresh-vs-deferred + accepted training loss), §3.4 (`store_vsq_id` re-key), §4 (5-row timing table, matched-delay pair, 7-step intra-pass order), and §5 against `block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md`. **Zero fabrications, zero inversions, zero functional omissions.**
- **Subsection word retention (source §0–§5 → twin):**

| Section | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| Header / Intro | 602 | 337 | 56.0% |
| §0 Decisions in Force | 2,268 | 1,475 | 65.0% |
| §1 / §1.1–§1.4 Interfaces | 2,709 | 2,008 | 74.1% |
| §2 Internal State | 1,378 | 1,172 | 85.1% |
| §3.1 Registration | 843 | 622 | 73.8% |
| §3.2 Entry release | 1,062 | 971 | 91.4% |
| §3.3 Store-side violation detection | 2,993 | 2,557 | 85.4% |
| §3.4 Nuke payload and MDP training | 514 | 498 | 96.9% |
| §4 Timing | 587 | 550 | 93.7% |
| §5 Simplifications / Out of Scope | 583 | 456 | 78.2% |
| §6–§8 (dropped per Q2/Req 3) | 5,022 | 0 | 0.0% |
| **Total (§0–§5)** | **13,542** | **10,649** | **78.6%** |

- **Identifier diff & ledger:** All 21 single-token backticked identifiers absent from the twin are legitimate drops (`LoadQueueRAW.scala`, `Redirect.selectOldestRedirect`, `TotalSelectCycles`, `staNukeQueryReq`, discarded H16 `p0_age`/`p0_occupied`, `reader_guard`, `RarIdxW`, `test_*.py`, or prose/unbackticked mentions). Zero extra fabricated identifiers. `COVERAGE_LEDGER.md` (L2802–3011, L4585–4606, L4691–4720) accounts for all 146 source units (88 `CARRIED`, 22 `TEST-MAPPED`, 36 `DROPPED-provenance`, 0 `DROPPED-rationale`, 0 unclassified) plus all 12 de-dup edits cleanly.

---

### 2. [MEDIUM] Cross-Reference Defects (3 sites)

1. **Broken bare local ref (L151, §3.4):** `One of the two fire sites is the PSQ's: the §3.9 deferred fire, site 3.` — `RAW` has no `§3.9`; qualify as **`PSQ §3.9`**.
2. **Imprecise external section pointer — `RawIdxW` home (L48, §1):** `Block §2.1's width table carries the RawIdxW row.` — `RawIdxW` lives in **`Block §2`** (the width table), not `Block §2.1` (Vector geometry) *(inherited from Source L42)*.
3. **Imprecise external section pointer — `age_matrix` home (L171, §5):** `the VSQ owns and exports it (VSQ §3.4, §1.2)` — `age_matrix` is exported at **`VSQ §1.3`** (`Combinational reads`), not `VSQ §1.2` (`Outputs to PSQ`) *(inherited from Source L151)*.

---

### 3. [MEDIUM] Concision, Dictionary POS & STE100 Prose Debt

- **Monolithic blocks ≥ 250 words (7 blocks — Rule 6.2):** L138 (`§3.3 #5` Merge, 720w), L135 (`§3.3 #2` P1, 467w), L124 (`§3.2 #2` Squash, 407w), L133 (`§3.3 #1` same-pass bypass, 337w), L55 (`§1.1 store_addr_writeback` cell, 302w), L103 (`§2 nuke_pipe` cell, 275w), L130 (`§3.3` intro census, 270w).
- **Dictionary POS drift (7 verb-only terms used as nouns, ~55×):** `squash` (24×), `fire` (19×), `latch` (4×), `park` (4×), `drain` (2×), `census` (1×), `NACK` (1×).
- **ASD-STE100 sentences > 25 words (7 hits — 99.3% compliant):** L160 (48w, 28w), L55 (36w), L159 (33w), L84 (28w), L32 (27w), L124 (27w).
- **Non-simple tenses (16 hits):** 9× `would` (notably 4× counterfactual rationale in L133's same-pass bypass explanation plus L32, L75, L126, L138, L151), 1× `will` (L55), 6× perfect (`has advanced` L34, `has arrived` L55, `has not reached`/`had reached` L113, `has left` L123, `has killed` L124, `has trained` L138).
- **Passive voice (~55 genuine clauses) & unapproved STE words (~107 hits):** `therefore` (23×), `exists`/`exist` (19×), `still` (18×), `already` (14×), `whose` (13×), `cannot` (8×), `neither`/`nor` (8×), `whether`/`likewise` (2× each).

---

### 4. [LOW] Heading Semicolons, Informal Wording & British Spelling

1. **Heading semicolons (3×, source-mirroring):** L59 (`### 1.2`), L69 (`### 1.3`), L128 (`### 3.3`). Zero semicolons in prose body or table cells.
2. **British spelling (1 hit):** `Behaviour` (L40) → US English `Behavior`.
3. **Informal `there` (1 hit):** `reads it there` (L151).
