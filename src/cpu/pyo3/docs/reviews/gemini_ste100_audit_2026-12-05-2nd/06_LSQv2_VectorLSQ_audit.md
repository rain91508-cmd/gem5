# STE100 2nd-Round Audit Report 06/16 — `LSQv2_VectorLSQ_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_VectorLSQ_SubBlock_Spec.md` (194 lines, 11,177 words, 71,785 bytes — **51.5%** of full source; **71.0%** of source §0–§5; −623 words / −5.3% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md` (284 lines, 21,708 words, 141,539 bytes; §0–§5 = 15,743 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Functionally Sound, Zero Fabrications, Needs Semicolon / Reference / Concision Polish).**

Every Round-1 High-severity and legacy-`former` finding is cleanly closed in commit `816795bd9d`:
- **Closed [High]:** Bare `§3.1a` at L183 (§4.1 #5) is fixed to `StoreUnit §3.1a`.
- **Closed [Low]:** Both `former` phrases (L82 `The former last test`, L130 `The former indirection`) are restated cleanly in fact form.
- **Deep semantic fidelity verified:** Line-by-line comparison against `block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md` across §0–§5 confirms **zero fabrications, zero semantic inversions, and zero functional omissions**. All 18 headings (§0–§5; §6–§8 dropped cleanly), all 8 tables (100% active row parity), **147/147 external cross-references**, all addressing-mode formulas (§3.4), and all 12 body de-dup merges + 4 §0/intro compressions in `COVERAGE_LEDGER.md` (L4556–4584, L4666–4690) are sound.
- **Zero banned provenance tokens:** Zero hits for `RULED`, `ADR`, dates, ruling tags (`g-V*`/`G-*`/`C-F*`/`U-T*`/`Q-*`), `.md` filenames, markdown links, contractions, `will`, or `has/have been`.

Remaining items are moderate-to-low cleanup:
1. **4 unfixed semicolons in prose (L82)** — explicitly prohibited by `REQUIREMENTS.md` Checklist #3.
2. **6 imprecise section-number pointers (new):** 5 references to `§4 #3/#4/#5` (L91, L98 ×2, L115, L141) should point to **`§4.1 #3/#4/#5`** (`§4` is the Timing table, which has no numbered items), and `Parent §3 #2` (L29) should point to **`Parent §3.1 #2`**.
3. **Concision & paragraph length (Req 4 / Rule 6.2):** Functional sections retain **71.0%** of source §0–§5 (0 subsections >100%), with **12 blocks ≥ 250 words** (max 448w at L82).
4. **Modest STE100 & dictionary debt:** Only **5 sentences > 25 words** (max 39w), 8 non-simple tenses (`would` 3×, perfect 5×), ~45–50 genuine passives, ~43 verb-as-noun dictionary uses, and ~69 unapproved STE words.

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Medium** | Unfixed semicolons in prose (Checklist #3) | 4 | L82 (`§2 iq-idx latch` cell, `uopNum` kind-split enumeration) |
| **Medium** | Imprecise section pointers (new) | 6 sites | `§4 #5` (L91, L115, L141), `§4 #3`/`§4 #4` (L98) → `§4.1 #3/#4/#5`; `Parent §3 #2` (L29) → `Parent §3.1 #2` |
| **Medium** | Concision & monolithic blocks (Req 4 / Rule 6.2) | 12 blocks ≥250w | 11,177w (71.0% of source §0–§5); max 448w (L82 cell), 353w (L116), 347w (L117), 317w (L91 cell), 303w (L148) |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 9 terms (~43×) | `latch` (~24×, incl. bare `the latch`/`this latch`), `squash` (10×), `coalesce`/`drain` (2×), `commit`/`fire`/`NACK`/`park`/`retire` (1×) |
| **Medium** | ASD-STE100: Passive voice & unapproved words | ~48 + ~69 | ~48 genuine passives; `exists`/`exist` (29×), `via` (14×), `whose` (7×), `neither`/`nor` (6×), `still`/`already`/`therefore` (3×) |
| **Low** | ASD-STE100: >25w sentences & non-simple tenses | 5 + 8 | L51 (39w), L194 (37w), L82 (33w), L52 (26w), L148 (26w); 3× `would` (L70, L141, L183), 5× perfect (L124, L130, L168, L184, L189) |
| **Low** | Minor legacy phrasing, wiring anchors & British spelling | 4 + 2 + 6 | `old per-uop row` (L82), `old sta_issued` (L170), `is gone` (L70), `R1–R3` (L157); `Parent W19b` (L70, L100); `initialis*` (3×), `behaviour*` (2×), `serialises` (1×) |

---

## Detailed Findings

### 1. Verification of Round-1 Fixes, Semantic Fidelity & Coverage (Req 2, Req 4, Q4)

- **Round-1 defects confirmed closed:**
  - L183 (§4.1 #5): `the §3.1a zero-participation arm` → `the StoreUnit §3.1a zero-participation arm`.
  - L82 & L130: both `former` phrases stripped.
- **Deep semantic verification:** Checked §1.2 (`alloc_slot`, `vec_exec_context` non-production), §2 (`iq-idx latch`, `fs_idx` dispatch latch, `flowNum` table, zero-participation uops, alignment invariant, `nf` domain), §3.1 (dispatch contract assertions, reservation conjunction, `iq_idx` latch), §3.2–§3.3 (load/store uop issue and free conditions), §3.4 (all 7 addressing-mode formulas and `SEW≠EEW` composition), §3.5 (squash range test, replay-free, `vstart` three-case), and §4.1 (all 7 ordering/policy rules) directly against `block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md`. Every formula, payload tuple, and functional rule matches source accurately with **zero fabrications**.
- **Subsection word retention (source §0–§5 → twin):**

| Section | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| Header / Intro | 1,089 | 481 | 44.2% |
| §0 Decisions in Force | 1,401 | 1,029 | 73.4% |
| §1 Interfaces (§1.0–§1.3) | 2,839 | 2,074 | 73.1% |
| §2 Internal State and the Flow Count | 3,352 | 2,294 | 68.4% |
| §3.1–§3.6 Functionalities | 5,200 | 4,041 | 77.7% |
| §4 Timing & §4.1 Ordering/Policy Rules | 1,360 | 982 | 72.2% |
| §5 Simplifications / Out of Scope | 348 | 276 | 79.3% |
| §6–§8 (dropped per Q2/Req 3) | 5,965 | 0 | 0.0% |
| **Total (§0–§5)** | **15,743** | **11,177** | **71.0%** |

- **Identifier diff & ledger:** All 37 single-token backticked identifiers absent from the twin are legitimate drops (Spike/XS symbols `GenRealFlowNum`/`VI_*`/`vle*`/`vlse*`/`vl1re64.v`, deleted `VecUopEntries`/`iq_dispatch`/`vecReplay`, test filenames `test_*.py`, or prose/unbackticked mentions). Zero extra fabricated identifiers. `COVERAGE_LEDGER.md` (L1550–1815, L4556–4584, L4666–4690) accounts for all 171 source units (102 `CARRIED`, 22 `TEST-MAPPED`, 47 `DROPPED-provenance`, 0 `DROPPED-rationale`, 0 unclassified) plus all 16 de-dup edits cleanly.

---

### 2. [MEDIUM] Unfixed Semicolons in Prose (4 occurrences — L82)

Carried over unfixed from Round 1 (`REQUIREMENTS.md` Checklist #3 bans semicolons):
- **L82 (`§2 iq-idx latch` cell):**
  > `` `uopNum` (the last-uop discriminator): Block §2.1's `uopNum` is kind-split — non-segment `max(1, LMUL×EEW/SEW, LMUL)`; unit-stride segment `(nf+1) × max(1, LMUL×EEW/SEW)`; strided segment `(nf+1) × max(1, LMUL×EEW/SEW)` (the EMUL arm, shared with unit-stride); indexed segment `(nf+1) × max(1, LMUL)`; `≤ 8` in every case (widening forms: `LMUL×2`). ``
- **Fix:** Replace semicolons with periods (short separate sentences) or a concise reference to `Block §2.1`'s `uopNum` row (which already defines the kind-split formula in full — eliminating both the 4 semicolons and the 33-word sentence at L82).

---

### 3. [MEDIUM] Imprecise Section-Number Pointers (6 sites)

1. **`§4 #3`, `§4 #4`, `§4 #5` → should be `§4.1 #3`, `§4.1 #4`, `§4.1 #5` (5 sites):**
   - **L91 (`§2 UNIT_STRIDE_WHOLE`):** `The mode is load-only (§4 #5).`
   - **L98 (`§2`):** `Elements < vstart are skipped (preserved, §4 #3). Elements ≥ vl are tail (§4 #4 — the vta policy applies at merge).`
   - **L115 (`§3.1 #1`):** `UNIT_STRIDE_WHOLE never appears on the store path (§4 #5).`
   - **L141 (`§3.4 UNIT_STRIDE_WHOLE`):** `The mode is load-only (§4 #5).`
   - **Reason:** `§4` is the Timing table (no numbered items); items `#1–#7` live under **`§4.1 Ordering and Policy Rules`**. Source §4.1 included an explicit numbering note bridging `§4 #N` to `§4.1 #N`, which the twin dropped without updating these 5 self-references.
2. **`Parent §3 #2` → should be `Parent §3.1 #2` (1 site — L29):**
   - **L29 (`§0`):** `The uop payload routes here at dispatch (Parent §3 #2).`
   - **Reason:** `Parent §3` is the `## 3. Behaviour` chapter heading; dispatch/admission lives at **`Parent §3.1 #2`**.

---

### 4. [MEDIUM] Concision, Monolithic Blocks & STE100 Prose Debt

- **Monolithic blocks ≥ 250 words (12 blocks — Rule 6.2 caps descriptive paragraphs at 6 sentences):**
  - **L82 (`§2 iq-idx latch` cell):** 448w; **L116 (`§3.1 #2`):** 353w; **L117 (`§3.1 #3`):** 347w; **L91 (`§2 UNIT_STRIDE_WHOLE` cell):** 317w; **L148 (`§3.4` offsets):** 303w; **L100 (`§2` zero-part):** 298w; **L130 (`§3.3 #2`):** 292w; **L51 (`§1.1 execute_vec_load` cell):** 289w; **L152 (`§3.5 #1`):** 284w; **L70 (`§1.3`):** 273w; **L125 (`§3.2 #4`):** 252w; **L83 (`§2 fs_idx` cell):** 251w.
- **Dictionary POS drift (9 verb-only terms used as nouns, ~43×):** `latch` (~24× — `dispatch latch` is registered as a noun, but bare `the latch`/`this latch` is used repeatedly), `squash` (10×), `coalesce` (2×), `drain` (2×), `commit` (1×), `fire` (1×), `NACK` (1×), `park` (1×), `retire` (1×).
- **ASD-STE100 sentences > 25 words (5 hits, down from 9):** L51 (39w payload tuple + gloss), L194 (37w out-of-scope list), L82 (33w `uopNum` enumeration), L52 (26w payload tuple + gloss), L148 (26w).
- **Non-simple tenses (8 hits):** 3× `would` (counterfactual rationale: L70 `A bare vsq_id would collide siblings.`, L141 `one flow would yield two cflows`, L183 `A whole-chunk store would cover...`), 5× present perfect (`has ended` L124/L189, `has left` L130, `has turned over` L168, `have completed` L184).
- **Passive voice (~48 genuine clauses) & unapproved STE words (~69 hits):** `exists`/`exist` (29×), `via` (14×), `whose` (7×), `neither`/`nor` (6×), `still` (3×), `already` (3×), `therefore` (3×), `hence` (2×), `likewise` (2×).

---

### 5. [LOW] Minor Legacy Phrasing, Wiring Anchors & British Spelling

1. **Residual history/ruling wording (4 sites):** L82 (`The per-uop fields of the old per-uop row keep their homes`), L170 (`The old sta_issued row bit does not exist`), L70 (`The per-uop state the notification was paired with is gone`), and L157 (`the VSQ/commit rules R1–R3` — ruling-id tags).
2. **Wiring-row anchor form (2 sites):** `Parent W19b` (L70, L100) omits `§1.2b` (`Parent §1.2b W19b`).
3. **British spelling (6 hits):** `initialis*` (3×), `Behaviour`/`behaviour` (2×), `serialises` (1×) vs. ASD-STE100 US English.
