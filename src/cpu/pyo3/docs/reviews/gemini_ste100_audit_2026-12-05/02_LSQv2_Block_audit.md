# STE100 Audit Report 02/16 — `LSQv2_Block_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_Block_Spec.md` (268,193 bytes / 41,819 words; 53.9% of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md` (506,328 bytes / 77,562 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**FAIL / NEEDS REVISION (Multiple High-Severity Violations).**

While `LSQv2_Block_Spec.md` preserves section numbering cleanly (including the §7–§8 gap before §9), passes **357/357 external 16-set cross-references**, and maps all 336 source units in `COVERAGE_LEDGER.md`, the audit found **four High-severity compliance defects**:
1. **Dropped functional table rows + internal dangling pointer (§2 / §2.4a):** `MaxThreads` and `NumEnabledThreads` were dropped from §2's width table (violating Checklist #4 *"Tables keep their rows"*), leaving L237 (`§2.4a`) pointing to a non-existent *"§2's width-table row"* for `MaxThreads`.
2. **Banned provenance, legacy, and meta-commentary tokens leaked into the twin (Req 3):**
   - `I7 (v1 delta)` (L60) — carries an entire legacy/meta-spec rule about v1 delta registers that the twin set explicitly strips.
   - `ADR` (L451) — process meta-commentary (*"may change without an ADR"*).
   - `.md` filename + meta-commentary (L491: `docs/block_testplan/LSQv2_<Block>_Test_Plan.md`).
   - `XiangShan` (L89: `HybridUnit | XiangShan disables it.`).
   - Ruling tag `B9b` inside §5.2 code block (L521: `# pbmt == PMA: the table decides (11 never reaches here — B9b)`).
3. **Semicolons in prose (9 occurrences, L147 & L511):** Explicitly forbidden by `REQUIREMENTS.md` Checklist #3.
4. **ASD-STE100 prose, dictionary POS drift, and concision:** 37 sentences > 25 words (up to 194 words!), 51 non-simple-tense verbs (`would` 26×, `has been` 4×, `has/have + past participle` 21×), 181 genuine passive-voice clauses, 9 verb-only dictionary terms used as nouns (104×), and 30 wall-of-text blocks ≥ 250 words (up to 794 words).

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **High** | Omitted §2 table rows + internal dangling ref | 2 rows | `MaxThreads` and `NumEnabledThreads` dropped from §2 width table; L237 still cites `§2's width-table row` |
| **High** | Banned provenance / legacy / meta-commentary (Req 3) | 5 sites (+`v1` framing) | L60 `I7 (v1 delta)`, L89 `XiangShan`, L451 `ADR`, L491 `LSQv2_<Block>_Test_Plan.md`, L521 `— B9b` |
| **High** | Semicolons in prose (Checklist #3) | 9 | L147 (6×), L511 (3×) |
| **Medium** | Dictionary part-of-speech drift (Q1) | 9 terms (104×) | Verb-only terms used as nouns: `drain` (27×), `retire` (18×), `squash` (18×), `commit` (13×), `fire` (13×), `census` (5×), `grant` (4×), `coalesce` (3×), `latch` (3×) |
| **Medium** | ASD-STE100: Sentences > 25 words | 37 | Max 194 words (L653), 124w (L100), 80w (L471), 79w (L461), 68w (L437) |
| **Medium** | ASD-STE100: Non-simple tenses (`would`, perfect) | 51 | 26× `would`, 4× `has been`, 21× `has/have + past participle` |
| **Medium** | ASD-STE100: Passive voice in prose | 181 genuine | `is dropped`, `is never needed`, `is released`, `is written`, `is deleted`, `is taken`, `is permitted` |
| **Medium** | Concision & Clarity: Wall-of-text blocks ≥ 250w | 30 | Up to 794w (L633), 701w (L621), 662w (L71), 589w (L418), 485w (L72), 456w (L572) |
| **Low** | Legacy `v1` framing in prose | ~10 sites | L11 (`A reader needs no v1 spec`), L94 (`v1 AMO shape`), L202 (`v1 scalar values`) |

---

## Detailed Findings

### 1. [HIGH] Dropped §2 Table Rows & Dangling Internal Reference (`MaxThreads`, `NumEnabledThreads`)

- **Location:** `LSQv2_Block_Spec.md` §2 (width table) and L237 (§2.4a).
- **Issue:** Source §2's width table contains explicit rows for `MaxThreads` (`config (P.MaxThreads); value = 1`) and `NumEnabledThreads`. Both rows are absent from the twin's §2 width table (17 rows vs. 19 active rows in source). Meanwhile, twin §2.4a (L237) still explicitly points to the missing row:
  > `A configuration of this form states its own MaxThreads (§2's width-table row, a core parameter this set does not own), with N ≤ MaxThreads.`
- **Fix:** Restore both `MaxThreads` and `NumEnabledThreads` rows to the §2 width table (keeping notation verbatim and prose in STE).

---

### 2. [HIGH] Banned Provenance, Legacy & Meta-Commentary Leakage (`REQUIREMENTS.md` Req 3)

1. **L60 (`I7 (v1 delta)`):**
   > `- **I7 (v1 delta)** — Every sub-block spec names the v1 spec section or code mechanism it replaces. Each delta row names both the replaced v1 artifact and its v2 replacement. No v1 mechanism is dropped silently...`
   - **Why it violates Req 3:** Pure legacy/meta-spec rule about v1 delta registers — registers that `REQUIREMENTS.md` explicitly strips from every twin! An implementer of LSQv2 does not need a rule requiring v1 delta tables in spec files that have none.
2. **L451 (`ADR`):**
   > `These interfaces may change without an ADR, as long as the sub-block specs are updated in the same batch.`
   - **Why it violates Req 3:** Contains banned token `ADR` and spec-governance process commentary.
3. **L491 (`.md` filename + meta-commentary):**
   > `Test plans: docs/block_testplan/LSQv2_<Block>_Test_Plan.md. The test-plan files are deferred to each family's...`
   - **Why it violates Req 3 & Q2:** Contains a `.md` file path and test-plan scheduling meta-commentary.
4. **L89 (`XiangShan`):**
   > `| HybridUnit | XiangShan disables it. No consumer exists. |`
   - **Why it violates Req 3:** Cites external/legacy reference `XiangShan` instead of stating the functional rule directly (`No consumer exists.`).
5. **L521 (`— B9b` in §5.2 pseudocode):**
   > `# pbmt == PMA: the table decides (11 never reaches here — B9b)`
   - **Why it violates Req 3:** Carries ruling/review tag `B9b` inside the classifier code block. Strip `— B9b`.

---

### 3. [HIGH] Semicolons in Prose (9 occurrences)

`REQUIREMENTS.md` Checklist #3 explicitly prohibits semicolons (`;`). Nine prose semicolons remain:
- **L147 (§2.1, 6×):**
  - `...for non-segment instructions; ... for unit-stride segment instructions; ... for strided segment instructions; ... for indexed segment instructions.`
  - `...legality predicates are: ...; ...; EMUL ∈ [1/8, 8]; and the two segment-footprint bounds...`
- **L511 (§5.1, 3×):**
  - `Derived predicates: ...; ...; ...; ...`
- **Fix:** Replace semicolons with periods (separate sentences) or a bulleted list.

---

### 4. [MEDIUM] Cross-Reference Verification

- **16-set external references:** **357/357 resolve cleanly** to real headings in the target twin files (0 broken).
- **Unchained local `§` references (5 hits):** All 5 are valid external/chained references (`PL2 §3.9` at L465 ×3; `Parent §4.3 (with §4.1 ..., §4.2 ..., §4.4 ...)` at L471; `Parent §1.2b` inside the §9.1 cross-file port index table at L665). No broken local references.
- **Note:** Only the internal prose reference to `§2's width-table row` for `MaxThreads` (L237) is dangling (see Finding #1).

---

### 5. [MEDIUM] Functional Coverage Audit (Source §0–§6, §9 vs. Twin)

- **Section structure & numbering:** 1:1 preservation of §0, §1, §2 (§2.1–§2.6, including §2.4a), §3 (§3.1–§3.8), §4, §5 (§5.1–§5.3), §6 (§6.1–§6.7, including §6.3a and §6.4a), and §9 (§9.1). Dropped §7 (Validation and Cutover Gate) and §8 (v1 Delta and Retirement) cleanly, leaving the required §7–§8 numbering gap.
- **Table row parity:**
  - `§1` (15/15), `§2.2` (33/33), `§2.3` (23/23), `§2.4a` (5/5), `§3.1` (33/33), `§3.5` (3/3), `§4` (16/16), `§5.1` (6/6), `§5.3` (7/7), `§9` (11/11), `§9.1` (16/16) — all exact matches.
  - `§0`: 35 rows vs. 39 in source — the 4 dropped rows were 3 blank/struck rows + the dissolved `sc_rec` tombstone row (`DISSOLVED`, correctly stripped).
  - `§2.1`: 12 rows vs. 13 in source — 1 blank/struck row removed cleanly.
  - **`§2`:** 17 rows vs. 21 in source — 2 blank/struck rows removed cleanly, **but `MaxThreads` and `NumEnabledThreads` were erroneously dropped** (Finding #1).
- **Identifier diff (Source §0–§6, §9 vs. Twin):** Of 44 single-token backticked identifiers absent from the twin, 42 are legitimately dropped legacy/XS/Spike/superseded/provenance names (`CommitWidth` dissolved coupling, `LFSTSize` gem5 default, `NumLsElemW` old name, `Parameters.scala`, `StoreSet.scala`, `UopNumModule.scala`, `VI_CHECK_LOAD`/`VI_CHECK_STORE`/`VI_ELEMENT_SKIP`/`VI_LD`/`VI_ST`, `VecDispatchPorts` withdrawn proposal, `sc_rec`/`sc_eval` dissolved, `nc_head_auth` struck, `state_tlb_walk_epoch` deleted, `_TEMPLATE_CL_Block_Spec.md`, `LSQ_Block_Spec.md`, `DTLBProbeCL_SubBlock_Spec.md`). The remaining 2 are `P.MaxThreads` (tied to the dropped `MaxThreads` row in Finding #1) and `state_in_flight`/`state_pending_pa` (DTLB internal state names referenced in passing in §2's `ReqTagW` note; low impact since DTLB owns them).

---

### 6. [MEDIUM] Dictionary & Part-of-Speech Compliance (`PROJECT_DICTIONARY.md`)

**Verb-only registered terms used as nouns (9 terms, 104 occurrences):**

| Term | Registered POS | Noun-like Uses in Block | Examples |
|---|---|---:|---|
| `drain` | verb | 27 | `by drain`, `Its drain`, `This drain`, `The drain` |
| `retire` | verb | 18 | `the retire`, `Its retire`, `The retire` |
| `squash` | verb | 18 | `the squash`, `The squash` |
| `commit` | verb | 13 | `the commit`, `a commit` |
| `fire` | verb | 13 | `the fire`, `The fire` |
| `census` | verb | 5 | `the census`, `this census` |
| `grant` | verb | 4 | `the grant`, `A grant` |
| `coalesce` | verb | 3 | `The coalesce`, `the coalesce` |
| `latch` | verb | 3 | `The latch`, `the latch` |

---

### 7. [MEDIUM] ASD-STE100 Prose Violations

1. **Sentences > 25 words (37 occurrences, max 194 words):**
   - **L653 (194w):** Enumerated list of items written as one single run-on sentence inside a table cell (`This row is the list only and claims no mechanism for any item: (1)...`).
   - **L100 (124w):** All `C_*` replay cause mnemonics packed into a single 124-word sentence.
   - **L471 (80w):** Cross-reference directory packed into one sentence.
   - **L461 (79w):** `async_fault_record` `type` enumeration in one sentence.
   - **L437 (68w):** Parent status publication table summary in one sentence.
   - **L261 (46w):** Arbitration homes list in one sentence.
   - *Fix:* Convert multi-item inline enumerations (L100, L261, L437, L461, L471, L653) into vertical bulleted lists or short sentences ≤ 25 words.
2. **Non-simple tenses (51 occurrences):**
   - **26× modal `would`** (many are also counterfactual rationale sentences, e.g., L37, L40 ×3, L57, L70 ×2, L71 ×4, L147).
   - **4× present perfect passive `has been`** (L72, L126 ×2, L409).
   - **21× present perfect active `has/have + past participle`** (e.g., L28 `have arrived`, L45 `has left`, L57 `have committed`, L72 `has landed`, L170 `has freed`, L282 `has fired`, L283 `has reached`).
3. **Genuine passive voice (181 occurrences):**
   - Widespread passive constructions across §0–§6 (e.g., L15 `is dropped`, L21 `is never needed`, L24 `is released`, L25 `is written`, L48 `is deleted`, L49 `is taken`/`is permitted`, L50 `is never compared`, L54 `are allocated`/`is evaluated`).

---

### 8. [MEDIUM] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

- **Word retention inside functional sections (§0–§6, §9):** Almost every functional section retains **76%–100%** of the source's word count (`§0` 76.2%, `§1` 85.8%, `§2.4a` 98.6%, `§3.1` 85.5%, `§3.5` 85.6%, `§3.6` 88.0%, `§6.1–§6.6` 87%–98%, `§9` 89.8%). The overall 53.9% ratio is driven almost entirely by deleting §7–§8.
- **Wall-of-text blocks ≥ 250 words (30 blocks; violates ASD-STE100 Rule 5.5's 6-sentence paragraph cap):**
  - **L633 (§6.6):** 794 words in one paragraph
  - **L621 (§6.4a step 5):** 701 words in one paragraph
  - **L71 (§0 I18):** 662 words in one paragraph
  - **L418 (§3.5(b)):** 589 words in one paragraph
  - **L72 (§0 I19):** 485 words in one paragraph
  - **L572 (§6.2 step 4):** 456 words; **L70 (§0 I17):** 455 words; **L574 (§6.2 step 6):** 454 words; **L637 (§6.7):** 442 words; **L397 (§3.5(a)):** 439 words; **L49 (§0 predicate table cell):** 433 words; **L64 (§0 I11):** 428 words.
- **Clarity impact:** While individual technical statements are accurate and notation is preserved cleanly, 400–800 word monolithic paragraphs in §0 and §6 make the top-level Block spec dense to scan. Breaking each invariant (`I1`–`I20`) and flow step into short ≤ 6-sentence paragraphs or sub-bullets would dramatically improve clarity.

---

## Coverage Ledger Verification

- **Ledger totals (`COVERAGE_LEDGER.md` lines 277–560):** 160 CARRIED + 48 TEST-MAPPED + 119 DROPPED-provenance + 9 DROPPED-rationale = **336 units**, zero unclassified. Note that the ledger groups the §2 notation tables and §3.1 port table as one unit per table (which is likely how the accidental drop of the `MaxThreads` and `NumEnabledThreads` rows in §2 escaped detection).

#### 8a. Within-File Repetition (Same Mechanisms Restated Across §0, §2, §3, and §6)
| Repeated architectural rule / motif | Occurrences in Block |
|---|---:|
| `tlb_hint` / DTLB key `(is_sq, tlb_hint)` | 33× |
| Over-reservation released at STA | 29× |
| Six VSQ-id frontiers (`st_addr_ready` … `data_ready`) | 23× |
| `is_before` / sign-of-subtraction / safe distance `2^(m−1)` | 20× |
| `seqnum` pass-through / inert | 19× |
| `free_credits` global counter | 14× |
| Liveness gate / stale target resolves | 11× |
| AMO-DRAIN / non-speculative at ROB head | 11× |
| Retire distinct from free | 7× |
| Static partition of VLQ / VSQ across enabled threads | 7× |
| Instruction-granular squash / boundary is a ROB slot | 7× |

*Summary verdict on concision:* **Fails Req 4 ("as concise as possible").** At 41,819 words (76%–100% retention inside §0–§6 and §9, with several short sections like §2.5, §5, §5.1, §9.1 actually *longer* than the source at 100.5%–108.8%), the rewrite stripped §7–§8 and provenance tags but preserved nearly all within-file duplication across §0, §2, §3, and §6 and left 30 monolithic blocks of 250–794 words.
