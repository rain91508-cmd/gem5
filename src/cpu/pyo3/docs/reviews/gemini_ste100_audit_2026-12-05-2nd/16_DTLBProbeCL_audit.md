# STE100 2nd-Round Audit Report 16/16 — `DTLBProbeCL_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/DTLBProbeCL_SubBlock_Spec.md` (183 lines, 4,481 words, 29,045 bytes — **56.8%** of full source; **75.7%** of source §0–§5; −186 words / −4.0% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/DTLBProbeCL_SubBlock_Spec.md` (249 lines, 7,888 words, 53,328 bytes; §0–§5 = 5,917 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS (Cleanest Overall Twin in the Entire 16-File Set — Zero Semantic Defects, Zero Banned Tokens, Zero Monolithic Blocks).**

Line-by-line semantic verification against `block_spec_cl/DTLBProbeCL_SubBlock_Spec.md` confirms **100% semantic fidelity and top-of-set craftsmanship**:
- **Round-1 finding closed:** The lone `legacy` word at L55 (`The DTLBPorts = 1 legacy default does not stand`) is cleaned to `The DTLBPorts = 1 default does not stand (Block §2.6).`
- **Re-audit fix F15 verified:** §3.4 step 2 (L152) now cleanly separates the two de-dup pointers (`The abort's consumption stands at §3.3. The abort's synthesis stands at §1.4.`).
- **Zero fabrications, zero semantic inversions, and zero functional omissions:** All 18 headings (§0–§5; §6–§8 dropped cleanly), all 10 tables (100% exact active row parity — dropped rows are strictly the `DELETED` tag-allocation tombstone in §2 and the provenance `Naming home` row in §3.5), every port and bit-field formula (§1.1–§1.6), both identity-keyed tables `(is_sq, tlb_hint)` (§2), `translate_req` + miss arm + unoccupied-slot assert (§3.1), `dtlb_resp` key formation + PBMT=11 fault + `classify()` (§3.2), `dcache_va_probe_resp` in-order attribution + miss-abort discard + multi-slot arbitration (§3.3), DTLB miss recovery (§3.4), `tlb_walk_drain(tid)` (§3.5), timing (§4), and simplifications (§5) match source accurately. All 7 body de-dup merges and 4 §0 adjudications in `COVERAGE_LEDGER.md` (L4849–4884, L4983–5003) are lossless.
- **Zero banned tokens & zero punctuation/spelling violations:** 0 hits for `RULED`, `ADR`, dates, ruling tags, `.md` filenames, markdown links, `v1`/`XS`/`legacy`, semicolons, contractions, or British spellings.
- **Zero broken cross-references:** **52/52 external** and **79/79 internal** cross-references resolve cleanly (L7/L9/L163 `§3.6`/`§1.2a` are chained under `Block`/`LRQ`/`Parent`).
- **Outstanding STE100 & Clarity compliance:** **411 / 412 prose sentences are ≤ 25 words (99.8%)** (only 1 sentence at 26w, L99), **0 blocks ≥ 250 words** (the only file in the 16-file set with zero monolithic blocks), only **3 non-simple tenses** (1 `would`, 2 perfect), only **~20 genuine passives**, and only **3 verb-as-noun POS hits** (`census` 3×).

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Low** | Dictionary POS drift — verb used as noun (Q1) | 1 term (3×) | `census` (verb only in `PROJECT_DICTIONARY.md`) used as noun 3× (L40, L42, L182) |
| **Low** | ASD-STE100: >25w sentence, tenses, passive & unapproved words | 1 / 3 / ~20 / ~48 | L99 (26w — 1 word over cap); 1× `would` (L36), 2× perfect (`has landed and has been matched-and-dropped` L108, L120); ~20 genuine passives; `exists` (24×), `therefore` (8×) |
| **Low** | Concision: Slight STE expansion in 2 tiny subsections | 0 walls ≥250w | 4,481w (75.7% of §0–§5); `§1.4` 101.3% (154w→156w), `§1.5` 112.7% (63w→71w); **0 blocks ≥ 250w** |
| **Low** | Source-inherited minor pointer (`Block §2.1`) | 3 sites | L18, L36, L91 cite `Block §2.1` for `ReqTagW` (lives in `Block §2` width table; inherited verbatim from Source) |

---

## Detailed Findings

### 1. Verification of Round-1 Fixes, Semantic Fidelity & Coverage (Req 2, Req 4, Q4)

- **Closed Round-1 & F15 items:**
  - `legacy` stripped from L55 (`The DTLBPorts = 1 default does not stand`).
  - L152 de-dup pointer split cleanly into `The abort's consumption stands at §3.3. The abort's synthesis stands at §1.4.`
- **Subsection word retention (source §0–§5 → twin):**

| Section | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| Header / Intro | 397 | 223 | 56.2% |
| §0 Decisions in Force | 1,091 | 596 | 54.6% |
| §1.1 `translate_req` & `DTLBPorts` census | 727 | 613 | 84.3% |
| §1.2–§1.3 `dtlb_req` / `dtlb_resp` | 389 | 330 | 84.8% |
| §1.4–§1.5 Speculative L1 Probe / Resp | 217 | 227 | **104.6%** (`§1.4` 101.3%, `§1.5` 112.7%) |
| §1.6 `translate_result` | 477 | 378 | 79.2% |
| §2 Internal State | 208 | 198 | 95.2% |
| §3.1–§3.4 Translation, Probe & Recovery | 1,820 | 1,541 | 84.7% |
| §3.5 Walk-Drain Signal | 433 | 265 | 61.2% |
| §4 Timing | 49 | 49 | 100.0% |
| §5 Simplifications / Out of Scope | 103 | 55 | 53.4% |
| §6–§8 (dropped per Q2/Req 3) | 1,971 | 0 | 0.0% |
| **Total (§0–§5)** | **5,917** | **4,481** | **75.7%** |

- **Identifier diff & ledger:** All 13 single-token backticked identifiers absent from the twin are legitimate drops (`LSQv2_LSQParentCL_SubBlock_Spec.md`, `LSQv2_LoadQueueReplay_SubBlock_Spec.md`, `TlbCmd.atom_write` XS ref, `TLB`, superseded single-slot `up_process`/`up_fire_result`/`up_clear`, or unbackticked terms like `FaultInfo`/`L1D`). Zero fabricated identifiers. `COVERAGE_LEDGER.md` (L3882–end, L4849–4884, L4983–5003) accounts for all 113 source units (72 `CARRIED`, 9 `TEST-MAPPED`, 31 `DROPPED-provenance`, 1 `DROPPED-rationale`, 0 unclassified) plus all 11 de-dup edits cleanly.

---

### 2. [LOW] Minor STE100 & Dictionary Polish

- **Sentences > 25 words (1 hit — 99.8% compliant):** L99 (`§2 state_in_flight`, 26 words — 1 word over cap).
- **Dictionary POS drift (lowest in set — 1 term, 3×):** `census` (verb only) used as noun at L40, L42, L182.
- **Non-simple tenses (3 hits):** 1× `would` (L36: `Two cflows of one vector uop on different pages would return indistinguishably`), 2× perfect (`has landed and has been matched-and-dropped` at L108 and L120).
- **Passive voice (~20 genuine clauses) & unapproved STE words (~48 hits):** `exists` (24×), `therefore` (8×), `neither`/`nor` (8×), `cannot` (4×), `whose`/`via` (2× each).
- **Source-inherited pointer precision (3 sites):** `Block §2.1` at L18, L36, L91 for `ReqTagW` (lives in `Block §2` width table; inherited from Source — optional source + twin alignment).
