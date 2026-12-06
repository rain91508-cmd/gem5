# STE100 2nd-Round Audit Report 08/16 — `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (212 lines, 7,963 words, 50,503 bytes — **60.4%** of full source; **75.9%** of source §0–§5; −241 words / −2.9% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (228 lines, 13,184 words, 87,501 bytes; §0–§5 = 10,495 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Functionally Sound, Zero Fabrications, Top-Tier STE100 Sentence Discipline).**

Every Round-1 provenance and reference finding is cleanly closed in commit `816795bd9d`:
- **Closed [Medium/F9]:** The `XS equivalent` column in §3.4's recovery table (L142–146) is removed.
- **Closed [Medium]:** The legacy `v1` mention at L164 (`The v1 older_stores_scanned commit-hold`) is restated directly as `No older_stores_scanned commit-hold exists here.`
- **Closed [Low]:** Informal `The parent's §3.7 handler` (L152) is fixed to `The Parent §3.7 handler`.
- **Deep line-by-line semantic verification passed:** Full comparison of Twin §0–§5 against `block_spec_cl/LSQv2_VirtualLoadQueue_SubBlock_Spec.md` confirms **zero fabrications, zero semantic inversions, and zero functional omissions**. All 19 headings (§0–§5; §6–§8 dropped cleanly), all 6 tables (100% active row parity — the 1 dropped row in §1.1 and 1 in §2 were explicitly `SUPERSEDED` source tombstones), **69/69 external cross-references**, **117/117 internal references**, and all 9 body de-dup merges + 2 §0 adjudications in `COVERAGE_LEDGER.md` (L4793–4835, L4929–4942) are lossless.
- **Zero banned provenance tokens:** Zero `RULED`, `ADR`, dates, ruling tags, `.md` filenames, markdown links, `v1`, contractions, or `will`.
- **99.7% STE100 sentence-length compliance:** **701 / 703 sentences are ≤ 25 words** (only 2 sentences at 27w).

Remaining items are minor polish:
1. **5 unfixed semicolons** (2 in table cells at L85 and L189; 3 in source-mirroring headings at L53, L138, L174).
2. **Light compression inside §0–§5** (75.9% of source §0–§5; 3 short sections > 100%; 4 blocks ≥ 250w).
3. **Modest dictionary POS drift (~36 verb-as-noun uses across 5 terms)**, **~35 genuine passives**, **7 non-simple tenses** (1 `would`, 6 perfect), **~69 unapproved STE words**, and **16 British spellings**.

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Medium** | Unfixed semicolons (Checklist #3) | 5 (2 cells + 3 headings) | Table cells: L85 (`§1.1; Parent W22`), L189 (`combinational return; state at next edge`); headings: L53, L138, L174 |
| **Medium** | Concision & monolithic blocks (Req 4 / Rule 6.2) | 3 subsecs >100%; 4 walls ≥250w | 7,963w (75.9% of §0–§5); `§3.6` 132.7%, `§4.1` 107.4%, `Header` 101.6%; max block 407w (L159), 382w (L108) |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 5 terms (~36×) | `squash` (15×), `retire` (12×), `drain` (5×), `commit` (2×), `NACK` (2×) |
| **Medium** | ASD-STE100: Passive voice & unapproved words | ~35 + ~69 | ~35 genuine passives; `exists`/`exist` (29×), `therefore` (13×), `already` (7×), `whose` (6×), `still`/`cannot` (5×) |
| **Low** | ASD-STE100: >25w sentences & non-simple tenses | 2 + 7 | L49 (27w ×2); 1× `would` (L124 rationale), 6× perfect (`has been initialised` L48/L85, `has retired` L86, `has cleared` L117/L177, `has landed` L122) |
| **Low** | Residual rationale (Req 3) | 2 sites | L124 (`a counter would copy state that the LRQ already owns`), L134 (`Why completion-driven and not retire-driven`) |
| **Low** | Cross-file stale note (inherited from source) | 1 | L209 (`§5` bullet 3): claims `RAR registration` and `early_fired dedupe bit` live on the LRQ entry (contradicts `LRQ §2` & `LoadUnit §2`, inherited verbatim from Source L187) |
| **Low** | Wiring-row anchors & British spelling | 4 + 16 | `Parent W22` without `§1.2b` (L8, L9, L48, L85); `initialis*` (12×), `behaviour*` (4×) |

---

## Detailed Findings

### 1. Verification of Round-1 Fixes, Semantic Fidelity & Coverage (Req 2, Req 4, Q4)

- **Round-1 defects confirmed closed:**
  - §3.4 recovery table `XS equivalent` column dropped (L142–146).
  - Legacy `v1` mention at L164 replaced with `No older_stores_scanned commit-hold exists here.`
  - Informal `The parent's §3.7 handler` fixed to `The Parent §3.7 handler` (L152).
- **Line-by-line semantic verification:** Checked all ports (§1.1–§1.3), all 15 state rows (§2), dispatch allocation (§3.1), completion marking and vacuous zero-participation / `vstart` three-case (§3.2), three-class dequeue scan and echo/AMO holds (§3.3), cancel-mark / forward-only / range derivation / replay-free no-VLQ-kill (§3.4), `pop_by_retire_pos` watermark and 4 retire-ordering exemptions (§3.5), exports (§3.6), intra-pass order and latencies (§4.1–§4.3), and §5 against `block_spec_cl/LSQv2_VirtualLoadQueue_SubBlock_Spec.md`. Every rule matches source faithfully with **zero fabrications**.
- **Subsection word retention (source §0–§5 → twin):**

| Section | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| Header / Intro | 322 | 327 | **101.6%** |
| §0 Decisions in Force | 751 | 325 | 43.3% |
| §1 / §1.1–§1.3 Interfaces | 1,821 | 1,354 | 74.4% |
| §2 Internal State | 1,770 | 1,474 | 83.3% |
| §3.1–§3.2 Alloc & Marking | 740 | 704 | 95.1% |
| §3.3 Completion-driven dequeue | 1,338 | 1,053 | 78.7% |
| §3.4 Redirect cancel & recovery | 1,084 | 931 | 85.9% |
| §3.5 `pop_by_retire_pos` | 1,651 | 848 | 51.4% |
| §3.6 Exports and observability | 52 | 69 | **132.7%** |
| §4.1–§4.3 Timing | 489 | 472 | 96.5% (`§4.1` **107.4%**) |
| §5 Simplifications / Out of Scope | 474 | 403 | 85.0% |
| §6–§8 (dropped per Q2/Req 3) | 2,689 | 0 | 0.0% |
| **Total (§0–§5)** | **10,495** | **7,963** | **75.9%** |

- **Identifier diff & ledger:** All 23 absent single-token identifiers in source §0–§5 are legitimate drops (XS symbols `VirtualLoadQueue.scala`/`LsqEnqCtrl`/`lqRedirect`/`deqInSameRedirectCycle`/`enqCancel`/`enqPtrExt`/`Reg`, deleted `ls_insts`/`ls_insts_free`/`num_ls_elem`/`recovering_step`, test files `test_*.py`, or cross-file note symbols). Zero fabricated identifiers. `COVERAGE_LEDGER.md` (L2057–2268, L4793–4835, L4929–4942) accounts for all 124 source units (85 `CARRIED`, 10 `TEST-MAPPED`, 27 `DROPPED-provenance`, 2 `DROPPED-rationale`, 0 unclassified) plus all 11 de-dup edits cleanly.

---

### 2. [MEDIUM] Unfixed Semicolons (5 occurrences — Checklist #3)

- **Inside table cells (2× — should be fixed):**
  - **L85 (`§2 dst_initialised`):** `The dst_initialised_set port sets the bit (§1.1; Parent W22).` → `(§1.1, Parent §1.2b W22)`.
  - **L189 (`§4.2`):** `combinational return; state at next edge` → `combinational return, state at next edge` (or two sentences).
- **Inside section headings (3× — source-mirroring):** L53 (`### 1.2 ... (no call; read by ...)`), L138 (`### 3.4 ... boundary; per-uop marking)`), L174 (`### 4.1 ... deterministic; det=1)`).

---

### 3. [MEDIUM] Concision, Dictionary POS & STE100 Prose

- **Monolithic blocks ≥ 250 words (4 blocks — Rule 6.2):** L159 (`§3.5 #2`, 407w), L108 (`§3.2 #2`, 382w), L144 (`§3.4 step 1` cell, 290w), L148 (`§3.4` cancel-range derivation, 262w).
- **Dictionary POS drift (5 verb-only terms used as nouns, ~36×):** `squash` (15×), `retire` (12×), `drain` (5×), `commit` (2×), `NACK` (2×).
- **ASD-STE100 sentence length (2 hits — 99.7% compliant):** Both at **L49 (`§1.1 cancel_after` cell, 27w each)**:
  - `The marked entries die logically at once: §3.4 step 1 clears their fields in this pass, and the entries are dead to every test from this pass.`
  - `The dequeue advance and the free-pool return (§3.3) wait for the echo hold: every D-Cache response under the entry's cflows must land and be matched or dropped.`
- **Non-simple tenses (7 hits):** 1× `would` (L124: `a counter would copy state that the LRQ already owns`), 6× perfect (`has been initialised` L48/L85, `has retired` L86, `has cleared` L117/L177, `has landed` L122).
- **Passive voice (~35 genuine clauses) & unapproved STE words (~69 hits):** `exists`/`exist` (29×), `therefore` (13×), `already` (7×), `whose` (6×), `still` (5×), `cannot` (5×), `neither` (2×), `otherwise` (2×).

---

### 4. [LOW] Inherited Cross-File Stale Note, Rationale, Anchors & British Spelling

1. **Cross-file staleness inherited from source (L209, `§5` bullet 3):**
   - Twin L209 (verbatim from Source L187): `Per-cflow residency, replay, RAR registration, TLBI staleness, and the early_fired dedupe bit all live on the LRQ entry (LRQ §2).`
   - **Note:** Both `LRQ §2` and `LoadUnit §2` explicitly specify that **no `early_fired` bit** and **no RAR registration handle** live on the LRQ entry (`early_fired` lives in `LoadUnit §2`; RAR registrations live in `RAR §2`). Because this is inherited from `block_spec_cl`, fix it in the source spec first and mirror to the twin per `REQUIREMENTS.md` Q4.
2. **Minor rationale leakage (Req 3):** L124 (`a counter would copy state that the LRQ already owns`) and L134 (`Why completion-driven and not retire-driven` bullet — design justification rather than functional requirement).
3. **Wiring-row anchor form (4 sites):** `Parent W22` at L8, L9, L48, L85 omits `§1.2b` (`Parent §1.2b W22`).
4. **British spelling (16 hits):** `initialis*` (12×) and `behaviour*` (4×) vs. ASD-STE100 US English.
