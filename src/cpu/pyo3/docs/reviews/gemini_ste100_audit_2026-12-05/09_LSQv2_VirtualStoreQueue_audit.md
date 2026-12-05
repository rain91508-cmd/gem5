# STE100 Audit Report 09/16 — `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (119,015 bytes / 18,645 words; **55.4%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (215,295 bytes / 33,683 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**FAIL / NEEDS REVISION (68 Semicolons, Ruling Tags `R1`–`R4` in Headings/Prose, 95 Sentences > 25w & Weak Concision).**

`LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (VSQ) has **159/159 external 16-set cross-references resolving cleanly**, **100% active table-row parity**, **100% functional coverage** across §0–§5 (all 178 source units mapped in `COVERAGE_LEDGER.md`), and zero `RULED`/`ADR`/dates/`.md`/markdown links/contractions. However, it fails `REQUIREMENTS.md` on four fronts:
1. **68 semicolons in prose (Checklist #3):** Heavy semicolon usage across header, §0, §1, §2, §3, and §4.
2. **Ruling tags `R1`/`R2`/`R3`/`R4` & legacy `XS`/`previously` leaked (Req 3):** Ruling tags remain even in section headings (`### 3.2 ... R1's rob-keyed head walk ... (R4)`, `### 3.3a sq_snap (R1 ...)`), plus `R2/R3` in body prose (L100, L105 ×2, L228), `R1 amendment` (L58), `previously` (L160), and `XS`'s `preCommitRelease` (L273).
3. **95 sentences > 25 words (ASD-STE100 Rule 5.1):** Peaking at **149 words** (L104) and **130 words** (L55) — many §1.1/§1.2/§2 cells were left with un-split source syntax.
4. **Concision failure inside §0–§5 (Req 4):** Functional sections retain **76%–103%** of source word count (`§4.1` 103.0%, `§3.5` 98.5%, `§5` 94.1%), with **12 monolithic blocks ≥ 250w** (up to 714w at L163).

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **High** | Semicolons in prose (Checklist #3) | 68 | Throughout header, §0, §1.1–§1.3, §2, §3.2, §3.3, §4 |
| **High** | Ruling provenance tags & legacy `XS` (Req 3) | 10+ sites | `R1`/`R4` in §3.2 & §3.3a headings; `R2/R3` (L100, L105 ×2, L228); `R1 amendment` (L58); `previously` (L160); `XS`'s `preCommitRelease` (L273) |
| **High** | ASD-STE100: Sentences > 25 words | 95 | Max **149 words** (L104), 130w (L55), 96w (L105), 87w (L269), 84w (L94), 80w (L54), 74w & 70w (L46) |
| **Medium** | Concision & Clarity (Req 4 & Rule 5.5) | 12 blocks ≥ 250w | §0–§5 retain 76%–103% of source (`§4.1` 103.0%, `§3.5` 98.5%); max block 714w (L163), 620w (L167), 491w (L216) |
| **Medium** | Dictionary part-of-speech drift (Q1) | 9 terms (88×) | Verb-only terms used as nouns: `retire` (33×), `commit` (17×), `drain` (13×), `grant` (8×), `squash` (7×), `fire` (5×) |
| **Medium** | ASD-STE100: Non-simple tenses & passive voice | 28 + 83 | 9× `would`, 1× `might`, 1× `has been`, 17× present perfect; 83 genuine passive clauses |

---

## Detailed Findings

### 1. [HIGH] Semicolons in Prose (68 occurrences, Checklist #3)

`REQUIREMENTS.md` Checklist #3 bans semicolons (`;`). VSQ retains **68 prose semicolons** across the document (e.g., L9 ×2, L18, L19, L21, L22, L27, L28, L39, L40, L55, L94, L101, L104, L269). All 68 should be replaced with periods (separate short sentences) or vertical lists.

---

### 2. [HIGH] Ruling Provenance Tags & Legacy `XS` Phrasing (`REQUIREMENTS.md` Req 3)

- **Section headings:**
  - `### 3.2 Retire walk (retire_walk — R1's rob-keyed head walk) + the separate FREE/DEALLOC step (R4)` → strip `R1's` and `(R4)`.
  - `### 3.3a sq_snap (R1 — the pre-own-reserve frontier)` → strip `R1 —`.
- **Body prose:**
  - L58: `(R1 amendment...)`
  - L100, L105 (×2), L228: `R2/R3`, `R2's drain-then-trap`, `R2's vstart arithmetic`, `The R1 walk`.
  - L160: `This is the case that previously held the head forever.` (history framing).
  - L273: `XS's preCommitRelease feedback is not...` (external XiangShan provenance).

---

### 3. [HIGH] ASD-STE100 Prose Violations

1. **Sentences > 25 words (95 hits, max 149w):**
   - L104 (`canWB` cell): **149 words**; L55 (`redirect_clean` cell): **130 words**; L105 (`fault` cell): **96 words**; L269 (§4.2): **87 words**; L94 (`sc_verdict_pending` cell): **84 words**; L54: **80 words**; L46 (`set_executed` cell): **74w** & **70w**; L99: **63w**; L89: **61w**; L101: **60w**.
   - Most of these are un-split source table cells packed with semicolons, colons, and parentheticals.
2. **Non-simple tenses (28 hits):** 9× `would` (mostly counterfactual rationale: L23, L67, L132 ×2, L146, L163, L218, L228, L236), 1× `might` (L200), 1× `has been` (L167), 17× present perfect (`has landed`/`have passed`/`has fired`/`has reached`/`has arrived`).
3. **Genuine passive voice (83 hits):** e.g., L12 `be taken`/`is executed`, L16 `is declared`, L19 `are granted`/`is replayed`, L21 `are allocated`/`is released`, L48 `is matched`/`was needed`, L58 `is derived`.

---

### 4. [MEDIUM] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Verdict: FAILS Req 4 ("as concise as possible").**

#### 4a. Functional-Section Word Retention (Source §0–§5 vs. Twin)
Overall 55.4% (33,683w → 18,645w) is driven almost entirely by stripping §6–§8. Inside §0–§5, most functional sections retain **76%–103%**:
- `§4.1` **103.0%**, `§3.5` **98.5%**, `§1` **97.1%**, `§5` **94.1%**, `§3.3b` **88.5%**, `§3.4` **88.4%**, `§1.3` **85.9%**, `§3.3a` **85.5%**, `§3.3` **83.9%**, `§3.6` **83.7%**, `§2` **81.9%**, `§1.1` **79.8%**, `§3.2` **78.8%**, `§1.2` **76.2%**.

#### 4b. Wall-of-Text Blocks ≥ 250 Words (12 blocks; Rule 5.5)
- **L163 (§3.2 #3):** 714w; **L167 (§3.2 head grant):** 620w; **L216 (§3.3b (iii)):** 491w; **L160 (§3.2 placeholder carve-out):** 421w; **L177 (§3.3 cell):** 345w; **L80 (§2):** 345w; **L146 (§3.2):** 335w; **L46 (§1.1 cell):** 295w; **L198 (§3.3b):** 270w; **L158 (§3.2):** 270w; **L228 (§3.5):** 261w; **L129 (§3.2):** 251w.

#### 4c. Within-File Repetition
- Placeholder / fence / AMO / CBO (**74×**), retire walk / head walk (**44×**), `cancel_after` / cancel-marked (**26×**), `sc_verdict_pending` / `dest_release_pending` (**24×**), `resp_pending` / `resp_frontier` (**23×**), `set_executed` / `sta_done` (**19×**).

---

### 5. [MEDIUM] Dictionary POS Drift (`PROJECT_DICTIONARY.md`)

**Verb-only registered terms used as nouns (9 terms, 88 occurrences):**
`retire` (33×), `commit` (17×), `drain` (13×), `grant` (8×), `squash` (7×), `fire` (5×), `coalesce` (2×), `park` (2×), `latch` (1×).

---

## Functional Coverage & Coverage Ledger Verification

- **Cross-references:** **159/159 external 16-set refs resolve cleanly**; 0 broken local refs (L7 `§6.4a`/`§6.5` are chained under `Block`).
- **Structural & table parity:** Exact 1:1 section preservation (`§0`, `§1.1` 11/11, `§1.2` 7/7, `§1.3` 7/7, `§1.4`, `§2` 24/24, `§3.1`–`§3.6` including `§3.3a`/`§3.3b`, `§3.3` 5/5, `§4.1`–`§4.2`, `§4.2` 10/10, `§5`). Dropped §6–§8 cleanly.
- **Identifier diff:** All 14 absent single-token identifiers in source §0–§5 are XS/retired/provenance symbols (`VirtualStoreQueue.scala`, `StoreQueueMultiple`, `req_num`, `entry_end_sq_idx`, `amo_rec`, `ls_insts`, `rar_reg`, `lrq_idx`, `W4a`/`W4b`). **Zero functional mechanisms lost.**
- **Coverage Ledger (`COVERAGE_LEDGER.md` lines 2269–2539):** 151 CARRIED + 13 TEST-MAPPED + 12 DROPPED-provenance + 2 DROPPED-rationale = **178 units**, zero unclassified.
