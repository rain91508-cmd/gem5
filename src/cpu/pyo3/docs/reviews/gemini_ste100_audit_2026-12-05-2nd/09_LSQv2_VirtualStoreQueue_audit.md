# STE100 2nd-Round Audit Report 09/16 — `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (279 lines, 18,058 words, 116,325 bytes — **53.6%** of full source; **74.2%** of source §0–§5; −587 words / −3.1% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (396 lines, 33,683 words, 219,153 bytes; §0–§5 = 24,350 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS ON SEMANTIC FIDELITY — FAIL ON PROVENANCE STRIP, SEMICOLONS, STE100 SENTENCE LENGTH & CONCISION (Needs Cleanup Pass).**

Line-by-line semantic verification against `block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md` confirms **strong functional fidelity**:
- **Zero fabrications, zero semantic inversions, and zero functional omissions:** All 21 headings (§0–§5; §6–§8 dropped cleanly), all 6 tables (100% active row parity — note the two §4.2 table fragments in source were cleanly merged into one 9-row latency table), **160/160 external cross-references**, all 23 state rows (§2), the three-trigger FREE/DEALLOC step (§3.2 #1a), the retire walk and head grant (§3.2 #1b–#5), cancel-mark recovery (§3.3), `sq_snap` and the ring-distance bound / liveness gate (§3.3a–§3.3b), and barrier placeholders (§3.6) match source faithfully. All 8 body de-dup merges and 3 §0 adjudications in `COVERAGE_LEDGER.md` (L4389–4415, L4462–4490) are lossless.
- **Partial Round-1 fixes landed:** `XS's preCommitRelease` (L273) and `previously` (L160) are removed; `R1 —` is stripped from `### 3.3a` and `R1's` from `### 3.2`; `R3` is stripped from `§3.2 #4` and `R2` from `§3.5`; and 14 prose-paragraph semicolons were removed (F10).

However, **three High-severity defects** remain unclosed from Round 1, plus 4 newly flagged minor reference errors:
1. **Unfixed Round-1 [High] — 54 semicolons remain across 34 lines (Checklist #3):** Commit `816795bd9d` (F10) removed semicolons from prose paragraphs only, leaving **53 semicolons inside table cells** (§1.1, §1.2, §1.3, §2, §3.3, §4.2) plus the §3.3 heading semicolon (L173).
2. **Unfixed Round-1 [High] — 36 ruling provenance tags (`R1`–`R4`, `D-1=B`) & 11 `amended` mentions remain (Req 3):** Including `(R4)` in `### 3.2` heading (L122), `R1` / `R1 amended` / `R4` across §0–§5, `R2/R3` (L105), `R3` (L163), and `D-1=B` (L124, L146, L228).
3. **Unfixed Round-1 [High] — 89 sentences > 25 words (Req 1 / Rule 5.1):** Peaking at **145 words** (L104), **129 words** (L55), **92 words** (L105), and **84 words** (L94, L269) — §1.1/§1.2/§2/§4.2 table cells remain largely unsplit from source.
4. **Concision, reference polish & STE100 debt (Medium):** 18,058w (74.2% of §0–§5; `§4.1` 103.0%; 11 monolithic blocks ≥ 250w up to 714w), 4 imprecise/broken references (`StoreSet §3` ×2, bare `§3.9` → `PSQ §3.9`, `set_can_wb (§1.1)` → `§1.2`), ~135 verb-as-noun POS violations, 26 non-simple tenses, ~85+ genuine passives, and ~180+ unapproved STE words.

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **High** | Unfixed semicolons in table cells & heading (Checklist #3) | 54 (34 lines) | 53 in table cells (L39–L110, L178, L261–L269 — e.g. L105 5×, L101–102 4× each) + 1 in §3.3 heading (L173) |
| **High** | Unfixed ruling tags & `amended` history (Req 3) | 36 tags + 11 `amended` | `(R4)` in `### 3.2` heading (L122); `R1`/`R1 amended`/`R2`/`R3`/`R4` (33×); `D-1=B` (L124, L146, L228); `retired` history notes (L110, L182, L234, L249, L267) |
| **High** | Unfixed ASD-STE100 sentences > 25 words (Req 1) | 89 | Max **145w** (L104), 129w (L55), 92w (L105), 84w (L94, L269), 79w (L54), 68w (L46 ×2), 60w (L99) |
| **Medium** | Imprecise / wrong cross-refs & short names (new) | 5 sites | `StoreSet §3` (L198, L216 → `StoreSetCL §3`); bare `§3.9` (L59 → `PSQ §3.9`); `set_can_wb (§1.1)` (L104 → `§1.2`); `Parent's §3.7` (L97 → `Parent §3.7`) |
| **Medium** | Concision & monolithic blocks (Req 4 / Rule 6.2) | 11 blocks ≥250w | 18,058w (74.2% of §0–§5; `§4.1` 103.0%); max 714w (L163), 620w (L167), 491w (L216), 411w (L160) |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 9 terms (~135×) | `retire` (~61×), `commit` (~22×), `drain` (~18×), `grant` (~15×), `squash` (8×), `fire` (~7×), `coalesce`/`park` (2×), `latch` (1×) |
| **Medium** | ASD-STE100: Tenses, passive & unapproved words | 26 / ~85+ / ~180+ | 9× `would`, 17× perfect; ~85+ genuine passives; `therefore` (64×), `still` (27×), `already` (23×), `whose` (19×), `exists` (18×) |
| **Low** | Wiring anchors, British spelling & informal `there` | 12 + 1 + 1 | `Parent W*` without `§1.2b` (12 sites); `neighbourhood` (L80); `lives there` (L186) |

---

## Detailed Findings

### 1. Verification of Round-1 Fixes, Semantic Fidelity & Coverage (Req 2, Req 4, Q4)

- **Round-1 items confirmed closed:**
  - `XS's preCommitRelease` (L273) → `No pre-commit release feedback exists.`
  - `previously` (L160) removed; `R1 —` stripped from `### 3.3a`; `R1's` stripped from `### 3.2`; `R3` stripped from `§3.2 #4`; `R2` stripped from `§3.5`.
  - 14 semicolons removed from body prose paragraphs (68 → 54).
- **Line-by-line semantic fidelity:** Checked §1.1–§1.4 (including §1.4's latency rationale, properly logged as `DROPPED-rationale` in `COVERAGE_LEDGER.md` L2333), §2 (all 23 state rows), §3.1 (`enq_alloc` 20-field carve), §3.2 (`#1a` triggers (a)/(b) + landing (c), ordering proof (i)–(iii), `#1b` four-conjunct retire walk, placeholder/`has_exception`/zero-participation carve-outs, `#2`–`#5`, head grant), §3.3 (4-step cancel-mark recovery), §3.3a (`sq_snap`), §3.3b (5-carrier enumeration, Lemmas R & V, liveness gate), §3.4–§3.6, §4.1–§4.2, and §5 against `block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md`. **Zero fabrications, zero semantic inversions, zero functional omissions.**
- **Subsection word retention (source §0–§5 → twin):**

| Section | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| Header / Intro | 1,424 | 354 | 24.9% |
| §0 Decisions in Force | 1,751 | 818 | 46.7% |
| §1 / §1.1–§1.4 Interfaces | 4,017 | 3,170 | 78.9% |
| §2 Internal State | 4,287 | 3,507 | 81.8% |
| §3.1 Dispatch allocation | 453 | 273 | 60.3% |
| §3.2 Retire walk + FREE/DEALLOC | 6,443 | 5,070 | 78.7% |
| §3.3–§3.3b Cancel, `sq_snap`, Ring-distance | 3,591 | 3,048 | 84.9% |
| §3.4–§3.6 Exports, Uop walk, Placeholders | 1,026 | 723 | 70.5% |
| §4.1 Intra-pass order | 335 | 345 | **103.0%** |
| §4.2 Latencies | 600 | 361 | 60.2% |
| §5 Simplifications / Out of Scope | 417 | 383 | 91.8% |
| §6–§8 (dropped per Q2/Req 3) | 9,333 | 0 | 0.0% |
| **Total (§0–§5)** | **24,350** | **18,058** | **74.2%** |

- **Identifier diff & ledger:** All 21 absent single-token identifiers in source §0–§5 are legitimate drops (`VirtualStoreQueue.scala`, `StoreQueueMultiple`, `preCommitRelease`, `req_num`, `entry_end_sq_idx`, `amo_rec`, `ls_insts`, `rar_reg`, `fence_complete`, `test_*.py`, etc.). Zero extra fabricated identifiers. `COVERAGE_LEDGER.md` (L2269–2539, L4389–4415, L4462–4490) accounts for all 178 source units (151 `CARRIED`, 13 `TEST-MAPPED`, 12 `DROPPED-provenance`, 2 `DROPPED-rationale`, 0 unclassified) plus all 11 de-dup edits cleanly.

---

### 2. [HIGH] Unfixed Semicolons in Table Cells (54 occurrences across 34 lines — Checklist #3)

Although the re-audit fix batch (F10) cleaned semicolons from prose paragraphs, **53 semicolons remain inside table cells** plus 1 in the §3.3 heading (L173):
- **§1.1–§1.3 table cells (11×):** L39, L40, L46, L47, L54, L55 (2×), L59, L65 (2×), L67.
- **§2 state table cells (33×):** L88, L89, L94 (3×), L96, L97, L98, L99 (2×), L101 (4×), L102 (4×), L103, L104 (3×), L105 (5×), L106 (3×), L108, L110.
- **§3.3 & §4.2 table cells (9×):** L178 (`§3.3` step 2) and L261–L269 (`§4.2` latency table).
- **§3.3 heading (1×):** L173 (`### 3.3 Redirect cancel & recovery (cancel_after — the ONE-CYCLE mark; parent recovering state)`).

*Fix:* Split semicolon-joined clauses inside table cells into short STE sentences with periods (which simultaneously resolves most of the 89 sentences > 25 words below).

---

### 3. [HIGH] Unfixed Ruling Provenance Tags & Amendment / History Phrasing (Req 3)

**36 ruling-id tags** and **11 `amended` mentions** remain in the twin:
- **Section heading (L122):** `### 3.2 Retire walk (retire_walk — the rob-keyed head walk) + the separate FREE/DEALLOC step (R4)` → drop `(R4)`.
- **`R1` / `R1 amended` / `R2` / `R3` / `R4` in prose and tables (32×):** L12 (2×), L18, L19, L20, L40, L54, L56 (2×), L57, L58, L59, L78, L88, L102, L105 (`R2/R3`), L108, L109, L119, L138, L144, L156, L163 (`R3`), L165, L169, L182, L213, L222, L237, L250, L276 (`R4`, `R1`).
- **Option tag `D-1=B` (3×):** L124, L146, L228.
- **Amendment & retirement history phrasing:** `amended` (11×: L12, L18, L19, L54, L57–59, L102, L144 ×2, L167) and `retired` history notes (L110/L182/L249/L267 `multi-step ... squash phase is retired`, L234 `sc_released/non_spec_release are FULLY RETIRED`).

*Fix:* Strip all `R1`–`R4`, `D-1=B`, and `amended` tags, and state retired-mechanism prohibitions directly (*"No multi-step squash phase exists."*, *"No `sc_released` or `non_spec_release` field exists."*).

---

### 4. [HIGH] Unfixed ASD-STE100 Sentence Lengths (89 sentences > 25 words)

**89 sentences** exceed 25 words, heavily concentrated in §1.1/§1.2/§2/§4.2 table cells:
- **L104 (`§2 canWB` col 3):** **145 words**
- **L55 (`§1.2 redirect_clean` col 4):** **129 words** and **56 words**
- **L105 (`§2 fault` col 4):** **92 words**
- **L94 (`§2 sc_verdict_pending` col 3):** **84 words**
- **L269 (`§4.2 walk bounds` col 2):** **84 words**
- **L54 (`§1.2 set_can_wb` col 4):** **79 words**
- **L46 (`§1.1 set_executed`):** **68 words** (col 2) and **68 words** (col 5)
- Additional 50–60w sentences at L99 (60w, 53w), L89 (59w), L101 (59w), L102 (56w), L67 (52w).

---

### 5. [MEDIUM] Cross-Reference & Short-Name Defects (5 sites)

1. **Wrong self-section at L104 (`§2 entries[i].canWB`):** `set by set_can_wb (§1.1)` — `set_can_wb` is declared in **`§1.2`** (`Outputs to PSQ`), not `§1.1` (inherited from source L105).
2. **Bare `§3.9` at L59 (`§1.2 raw_check_complete`):** `and §3.9's deferred fire from the fresh post-mark result` — VSQ has no `§3.9`; qualify as **`PSQ §3.9's`**.
3. **Non-registry short name `StoreSet` (2 sites — L198, L216):** `StoreSet §3` → **`StoreSetCL §3`**.
4. **Informal possessive external reference (L97):** `the Parent's §3.7 point 8(i) handler` → `Parent §3.7`.

---

### 6. [MEDIUM] Concision, Dictionary POS & STE100 Prose Debt

- **Monolithic blocks ≥ 250 words (11 blocks — Rule 6.2):** L163 (`§3.2 #3`, 714w), L167 (`§3.2` head grant, 620w), L216 (`§3.3b (iii)`, 491w), L160 (`§3.2` placeholder carve-out, 411w), L80 (`§2` commit-pointer fold, 345w), L177 (`§3.3` step 1 cell, 345w), L146 (`§3.2 #1b` bounds, 335w), L46 (`§1.1 set_executed` cell, 295w), L158 (`§3.2` commit gate, 270w), L198 (`§3.3b` intro, 270w), L129 (`§3.2 #1a(b)`, 251w).
- **Dictionary POS drift (9 verb-only terms used as nouns, ~135×):** `retire` (~61×), `commit` (~22×), `drain` (~18×), `grant` (~15×), `squash` (8×), `fire` (~7×), `coalesce` (2×), `park` (2×), `latch` (1×).
- **Non-simple tenses (26 hits):** 9× `would` (mostly counterfactual rationale: L23, L67, L132 ×2, L146, L163, L218, L228, L236), 17× perfect (`has landed`, `have passed`, `has fired`, `has reached`, `has arrived`, `has passed`).
- **Passive voice (~85+ genuine clauses) & unapproved STE words (~180+ hits):** `therefore` (64×), `still` (27×), `already` (23×), `whose` (19×), `exists`/`exist` (18×), `neither`/`nor` (17×), `cannot` (12×), `rather` (9×), `via`/`hence` (4× each).

---

### 7. [LOW] Wiring Anchors, Spelling & Informal Phrasing

1. **Wiring-row anchor form (12 sites):** `Parent W1` (L39), `Parent W19` / `W19b` (L46), `Parent W45` (L94), `Parent W47` / `W48` (L99), `Parent W36` / `W37` (L106), `Parent W12` (L144, L152, L273), and `Parent W14` (L205) omit `§1.2b`.
2. **British spelling (1 hit):** `neighbourhood` (L80) → US English `neighborhood` (or plain STE phrasing).
3. **Informal `there` (1 hit):** `lives there` (L186).
