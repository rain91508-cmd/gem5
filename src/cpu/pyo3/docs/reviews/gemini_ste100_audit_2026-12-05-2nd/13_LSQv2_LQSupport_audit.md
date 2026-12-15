# STE100 2nd-Round Audit Report 13/16 — `LSQv2_LQSupport_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LQSupport_SubBlock_Spec.md` (169 lines, 4,781 words, 30,189 bytes — **65.3%** of full source; **82.1%** of source §0–§5; −133 words / −2.7% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md` (196 lines, 7,321 words, 48,205 bytes; §0–§5 = 5,822 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH MINOR FINDINGS (Best ASD-STE100 Grammar in the 16-File Set; Functionally Exact, Zero Fabrications).**

Line-by-line semantic comparison of Twin §0–§5 against `block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md` confirms **complete semantic fidelity and benchmark STE100 grammar**:
- **Zero fabrications, zero semantic inversions, and zero functional omissions:** All 18 headings (§0–§5; §6–§8 dropped cleanly), all 6 tables (100% exact row parity), the RAR 16-bit XOR-fold hash (§3.1), the RAW 24-bit folded key (§3.2), the 3 match kinds (§3.3), `num_w_delay` visibility (§3.4), FreeList two-phase allocation / `state_free_mask` drain / FL-1 & FL-2 / modulo-index formulas (§1.1, §3.5), the PSQ boundary (§1.1a), and the shared RAR/RAW squash-mark rule (§3.6) match source verbatim. All 5 body de-dup merges and 2 §0 adjudications in `COVERAGE_LEDGER.md` (L4756–4775, L4892–4906) are lossless.
- **Benchmark STE100 grammar:** **428 / 428 prose sentences are ≤ 25 words (100.0%)**, **0 non-simple tenses** (0× `would`, 0× `will`, 0× `has/have been`, 0× present perfect), **0 contractions**, only **~8 genuine passive-voice clauses**, and only **1 block ≥ 250 words** (L43, 258w).
- **Zero broken cross-references:** **38/38 external** and **42/42 internal** cross-references resolve cleanly.
- **Partial Round-1 fixes verified:** 2 of 7 `XS` citations stripped (`XS §7.6 fidelity` at L23, `XS §7.2` at L100) and 1 of 4 table-cell semicolons removed (L156).

Remaining items are small cleanup:
1. **5 unfixed `XS` external-provenance citations** (L11, L67, L114 ×2, L164 — Req 3).
2. **3 unfixed table-cell semicolons** (L36, L37, L86 — Checklist #3).
3. **2 source-inherited errata** (internal `psLsElem` contradiction between L41 and L134; `VSQ §1.2` → `VSQ §1.3` for `age_matrix` at L136 — fix in source + twin together).

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Medium** | Unfixed external `XS` provenance citations (Req 3) | 5 | L11 (`to XS`), L67 (`XS LoadQueueNWriteBanks`), L114 (2× `XS`), L164 (`no users in XS`) |
| **Medium** | Unfixed semicolons in table cells (Checklist #3) | 3 | L36 (`confirm; headPtr`), L37 (`size-bit mask; drain`), L86 (`idle entry ids; reset`) |
| **Low** | Source-inherited errata (fix in source + twin) | 2 | L41 vs. L134 internal `psLsElem` contradiction (`count, not the number of calls` vs. `number of calls`); L136 `VSQ §1.2` → `VSQ §1.3` (`age_matrix`) |
| **Low** | Dictionary POS drift — verb used as noun (Q1) | 2 terms (~28×) | `drain` (23×), `squash` (5×) |
| **Low** | Concision: Slight expansion in short sections | 4 subsecs >100%; 1 wall ≥250w | `§1.4` 156.2% (16w→25w), `§3.4` 120.9%, `§4` 103.9%, `§1.2` 100.5%; only 1 block ≥ 250w (L43, 258w) |
| **Low** | ASD-STE100: Passive voice, unapproved words & spelling | ~8 / ~31 / 1 | ~8 genuine passives; `exists` (11×), `therefore` (11×), `already` (5×); `Behaviour` (L22) |

---

## Detailed Findings

### 1. Verification of Round-1 Fixes, Semantic Fidelity & Coverage (Req 2, Req 4, Q4)

- **Round-1 items confirmed closed:**
  - L23 (`§0`): `XS §7.6 fidelity` → `Hash match semantics`.
  - L100 (`§3.1`): `(XS §7.2)` stripped.
  - L156 (`§4` row 3): semicolon replaced with period.
- **Line-by-line semantic verification:** Verified all formulas, bounds, state variables, and behavioral rules in §0–§5 against `block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md`. **Zero fabrications, zero semantic inversions, zero functional omissions.**
- **Subsection word retention (source §0–§5 → twin):**

| Section | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| Header / Intro | 526 | 439 | 83.5% |
| §0 Decisions in Force | 280 | 196 | 70.0% |
| §1.1 FreeList | 1,515 | 1,144 | 75.5% |
| §1.1a The PSQ Boundary | 676 | 263 | 38.9% |
| §1.2 `LqPAddrModule` | 217 | 218 | **100.5%** |
| §1.3 `LqMaskModule` | 125 | 92 | 73.6% |
| §1.4 CallerIfcCL Outputs | 16 | 25 | **156.2%** |
| §2 Internal State | 383 | 378 | 98.7% |
| §3.1–§3.3 Hash, Key & Match Kinds | 488 | 473 | 96.9% |
| §3.4 Delayed-Write Visibility | 67 | 81 | **120.9%** |
| §3.5 FreeList Allocation & Drain | 823 | 787 | 95.6% |
| §3.6 Shared Squash-Mark Rule | 259 | 255 | 98.5% |
| §4 Timing | 103 | 107 | **103.9%** |
| §5 Simplifications / Out of Scope | 338 | 317 | 93.8% |
| §6–§8 (dropped per Q2/Req 3) | 1,499 | 0 | 0.0% |
| **Total (§0–§5)** | **5,822** | **4,781** | **82.1%** |

- **Identifier diff & ledger:** All 10 absent single-token identifiers in source §0–§5 are legitimate drops (`FreeList.scala`, `LoadQueueData.scala`, `ByteMaskW` struck, `free_entries` struck, `freeMask`/`freeWidth` Scala names, `test_freelist.py`, etc.). Zero extra fabricated identifiers. `COVERAGE_LEDGER.md` (L3241–3426, L4756–4775, L4892–4906) accounts for all 102 source units (73 `CARRIED`, 9 `TEST-MAPPED`, 20 `DROPPED-provenance`, 0 `DROPPED-rationale`, 0 unclassified) plus all 7 de-dup edits cleanly.

---

### 2. [MEDIUM] Unfixed External `XS` Provenance Citations (5 occurrences — Req 3)

- **L11 (Intro):** `Bit-identical match semantics to XS is a hard requirement.` → State the exact match-semantics requirement without the `XS` citation wrapper.
- **L67 (`§1.2`):** `num_write = 3 is the XS LoadQueueNWriteBanks write-bank count.` → `num_write = 3 is the write-bank count.`
- **L114 (`§3.3`, 2×):** `Kinds 2 and 3 are bit-identical to XS LqPAddrModule. Kind 1 diverges from XS.` → Drop this comparison sentence (the table immediately below states all three kinds normatively).
- **L164 (`§5`):** `The virtual-address CAM has no users in XS.` → `The virtual-address CAM has no users.`

---

### 3. [MEDIUM] Unfixed Semicolons in Table Cells (3 occurrences — Checklist #3)

- **L36 (`§1.1 do_allocate`):** `(count) — confirm; headPtr += count at @update_ff`
- **L37 (`§1.1 free`):** `1 call/cycle carrying a size-bit mask; drain ≤ free_width/cycle`
- **L86 (`§2 state_free_list`):** `idle entry ids; reset 0..size−1`
- *Fix:* Replace `;` with `,` or `.` (matching the L156 fix already applied).

---

### 4. [LOW] Source-Inherited Errata, Dictionary POS & STE100 Polish

1. **Source-inherited internal contradiction on `psLsElem` (L41 vs. L134 — fix in source + twin):**
   - **L41 (`§1.1`):** `` `psLsElem` is the count, not the number of calls. `` *(inherited from Source L42)*
   - **L134 (`§3.5`):** `` Here `psLsElem` is the number of calls that constitute one uop's allocation. `` *(inherited from Source L131)*
   - Because `write_addr` is one slot per call, `psLsElem` is both the uop's cflow count and the number of `write_addr` calls across the uop's STA run (distinct from the single-cycle `do_allocate` call count `≤ 3`). Reconcile L41 in source + twin so the two sentences do not directly contradict each other.
2. **Source-inherited imprecise external pointer (L136, `§3.5`):** `(VSQ §3.4, §1.2)` → `age_matrix` is exported at **`VSQ §1.3`** (`Combinational reads`), not `VSQ §1.2` *(inherited from Source L133)*.
3. **Dictionary POS drift (2 terms, ~28×):** `drain` (23×), `squash` (5×).
4. **STE100 polish:** **0 sentences > 25w**, **0 non-simple tenses**, only **~8 genuine passives**, ~31 unapproved STE words (`exists` 11×, `therefore` 11×, `already` 5×), 1 block ≥ 250w (L43, 258w), and 1 British spelling (`Behaviour` at L22).
