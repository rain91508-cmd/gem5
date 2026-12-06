# STE100 2nd-Round Audit Report 01/16 — `LSQv2_MergeBuffer_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_MergeBuffer_SubBlock_Spec.md` (199 lines, 17,599 words, 112,420 bytes — 51.2% of full source; 71.4% of source §0–§5; −591 words / −3.2% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md` (318 lines, 34,380 words, 227,686 bytes; §0–§5 = 24,661 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (and `.trae/skills/asd-ste100`) is an uninitialized git submodule (`-32511c6992ecb5f1971e46a2943f2e6adceedafe`) on `phx10-muse`, so no local `SKILL.md` or lint script is present. All mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS ON FUNCTIONAL COVERAGE & STRUCTURE — FAIL ON STRICT STE100 & CONCISION (Needs Prose/De-dup Cleanup).**

Every functional, cross-reference, and omission finding from Round 1 is cleanly fixed:
- **Zero broken cross-references:** All **109 external references** resolve to real sections across the target twins and neighbor specs (`Block`, `Parent`, `LoadUnit`, `StoreUnit`, `VectorLSQ`, `VLQ`, `LRQ`, `Commit`, `PhysRegFile`, `Scoreboard`, `WriteBack`), including the repaired `(LoadUnit §3.1a #1)` at L179 and `(PhysRegFile §4.2)` at L75.
- **100% functional coverage of source §0–§5, zero fabrications:** All sections, numbered items, table rows, and active notation are preserved. The previously omitted `no memory_type discriminator` (§3.1 #3), `nf` exclusion (§1.1, §2), and `VLENB/8` slice count (§5) are restored. All 22 body de-dup merges and 5 §0/intro compressions recorded in `COVERAGE_LEDGER.md` preserve their functional content at their mechanism homes.
- **Zero banned provenance or syntax tokens:** Zero `RULED`, `ADR`, dates, ruling tags (`g-V*`/`G-*`/`C-F*`/`U-T*`), `.md` filenames, markdown links, semicolons, or contractions.
- **Ledger complete:** 201 source units (113 `CARRIED`, 32 `TEST-MAPPED`, 54 `DROPPED-provenance`, 2 `DROPPED-rationale`, 0 unclassified), plus appended fix-batch (`L4138–4158`), de-dup (`L4500–4555`, `L4636–4665`), and re-audit (`L5023–5025`) entries.

However, four substantive non-compliance areas remain against `REQUIREMENTS.md` (Req 1, Req 3, Req 4, Q1, Q3) and ASD-STE100 Issue 9:
1. **Concision & incomplete within-file de-duplication (Req 4 / Q3):** The de-dup pass trimmed only 3.2% (−591w). Major mechanisms are still restated across 4–9 sections, and giant 500–1,250-word single paragraphs violate ASD-STE100 Rule 6.2 (max 6 sentences per paragraph).
2. **Dictionary POS & unregistered-term drift (Q1):** 8 verb-only registered terms are used as nouns (~102 occurrences, led by `fire` 44× and `squash` 31×), alongside ~45+ high-frequency unregistered technical/coined words (`truncation`, `vacuous`, `enqueue`/`dequeue`, `arbitration`, `re-write`, `re-initialisation`, `writeback`, etc.).
3. **ASD-STE100 prose violations (Req 1 / Q1):** 20 sentences exceed 25 words (up to 37 words), 31 non-simple tense forms (12 `would`, 19 perfect tense), ~60+ genuine passive-voice clauses, and heavy use of unapproved STE words (`exists` 43×, `whose` 27×, `still` 25×, `already` 20×, `therefore` 11×).
4. **Residual rationale / counterfactual leakage (Req 3):** ~10 counterfactual "why-not" `would` sentences remain.

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Medium** | Concision & within-file duplication (Req 4 / Q3) | ~12 clusters | `squashed`/`WriteBack.isSquashed` (4–7 sites), `has_exec_context` (9 lines), `LoadPorts` staging bound (6 lines), clean vs. faulted slot release (6–7 lines) |
| **Medium** | Paragraph-length walls (ASD-STE100 Rule 6.2) | 18 blocks ≥150w | L129 (`§3.1 #2`: 1,249w / ~111 sents), L136 (`§3.2 #1`: 901w / ~78 sents), L138 (`§3.2 #3`: 781w / ~64 sents), L92 (597w cell) |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 8 terms (~102×) | `fire` (44×), `squash` (31×), `grant` (13×), `latch` (5×), `commit` (4×), `drain` (2×), `offer` (2×), `park` (1×) |
| **Medium** | Unregistered technical / coined terms (Q1) | ~45 high-freq | `truncation` (28×), `enqueue*` (27×), `vacuous*` (26×), `arbitrat*` (23×), `re-write` (17×), `writeback` (17×), `re-initialisation` (14×) |
| **Medium** | ASD-STE100: Sentences > 25 words | 20 | Up to 37w (L92 37w, L121 35w, L167 32w, L75 31w, L129 31w, L100 30w) |
| **Medium** | ASD-STE100: Non-simple tenses | 31 | 12× `would` (incl. `would have occupied`), 19× perfect (`has arrived`, `has been initialised`, `had admitted`, `has superseded`) |
| **Medium** | ASD-STE100: Passive voice in prose | ~60+ genuine | `is declared`, `is allocated`, `is presented`, `is never dropped`, `is relied on`, `is indexed by`, `is handled by`, `is fired`, `is generated` |
| **Medium** | ASD-STE100: Unapproved common words | ~160+ hits | `exists` (43×), `whose` (27×), `still` (25×), `already` (20×), `therefore` (11×), `cannot` (9×), `occur*` (6×), `via` (3×), `otherwise` (3×) |
| **Medium** | Rationale / counterfactual leakage (Req 3) | ~10 | Counterfactual "why-not" arguments at L74, L94, L98, L107, L128 (2×), L129 (3×), L160 |
| **Low** | Wiring-row anchor form | 5 | `Parent W22` (L10, L56, L77), `Parent W46` (L64), `Parent W2a` (L129) omit `§1.2b` |
| **Low** | Spelling, hyphenation & typos | 6 patterns | British `initialis*` (99×) & `behaviour` (2×) vs. US STE100 (`neighbor-owned`); mixed `re-allocat*` (8×)/`reallocat*` (3×), `re-write` (22×)/`rewrite` (1×); duplicate-word typo `at at most` (L103, L141) |

---

## Detailed Findings

### 1. Verification of Round-1 Fixes & Functional Coverage (Req 2, Req 4, Q4)

- **Round-1 defects confirmed closed:**
  - L179 (§3.5 #4): `(§3.4)` corrected to `(LoadUnit §3.1a #1)`.
  - L130 (§3.1 #3): `No memory_type discriminator exists on the beat or on the slot.` restored.
  - L63 (§1.1) & L89 (§2): `nf` restored alongside `vecMode` in the `alloc_slot` exclusion statements.
  - L195 (§5): `VLENB/8` slice count restored in the whole-chunk bullet.
  - L75 (§1.2): informal `§4.2 there` replaced with `(PhysRegFile §4.2)`.
- **Identifier coverage diff (source §0–§5 vs. twin):** Of 137 single-token backticked identifiers in source §0–§5, 24 are absent from the twin — all legitimate drops: superseded/struck names (`ROBSize`, `VecUopEntries`, `data_bytes`, `has_old_vd`, `old_vd_write`, `uop_id`, `vec_active`), XS/Spike citations (`VlMergeBuffer`, `VI_CHECK_STORE`, `VI_LDST_FF`, `vleff`), test filenames/helpers (`test_*.py`, `respond_bytes`), or inline formula wrappers (`byte_arrived[VLENB]`, `element_of(key)`, `is_before(...)`, `is_after(...)`, `is_not_before(...)`). Only one minor identifier phrasing change: `resolved_addr` (source §3.1 #3) is written in prose as `"stored resolved address"` (L130).
- **Zero fabrications:** All 5 identifiers backticked in the twin that were not single-token backticked in source §0–§5 (`ic_include_squash_inst`, `ic_squash_rob_idx`, `setReg`, `wbOutstanding`, `True`) appear verbatim in the source.
- **Section word retention (source §0–§5 → twin):**

| Section | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| Header / Intro | 957 | 516 | 53.9% |
| §0 Decisions in Force | 1,591 | 995 | 62.5% |
| §1 / §1.0 Contract | 359 | 341 | 95.0% |
| §1.1 CalleeIfcCL | 1,783 | 1,402 | 78.6% |
| §1.2 CallerIfcCL outputs | 1,823 | 1,443 | 79.2% |
| §2 Slot State | 5,013 | 3,735 | 74.5% |
| §3.1 Cflow return beat arrival | 2,403 | 1,863 | 77.5% |
| §3.2 Completion | 3,661 | 2,710 | 74.0% |
| §3.3 Squash | 1,368 | 1,135 | 83.0% |
| §3.4 First-fault | 3,665 | 2,601 | 71.0% |
| §3.5 vstart-resume re-issue | 998 | 448 | 44.9% |
| §4 Timing | 361 | 206 | 57.1% |
| §5 Simplifications / Out of Scope | 676 | 201 | 29.7% |
| **Total (§0–§5)** | **24,661** | **17,599** | **71.4%** |

---

### 2. [MEDIUM] Concision, Remaining Within-File Duplication & Paragraph Walls (Req 4, Q3, STE100 Rule 6.2)

Under the corrected **Q3**, *"a statement is stated once, at its mechanism home; a source restatement of the same fact inside the same file is carried as a reference to the stating section, not as a second statement."* While commit `816795bd9d` removed 591 words across 27 localized edits, MergeBuffer remains unusually verbose (**17,599 words** for a single sub-block) because interface tables (§1.1, §1.2), state tables (§2), and §3 mechanisms still restate full multi-sentence rules instead of pointing to their mechanism homes:

- **Remaining high-duplication clusters:**
  1. **`vrf_partial_write` combined `LoadPorts` bound / within-pass staging / no backlog:** Fully explained in §1.2 `vrf_partial_write` (446-word cell), restated across §2 `state_vrf_write_q` (L103), §3.1 #2 (L129), §3.2 #1 (L136), §3.2 #3 (L138), and §3.4 #1 (L160).
  2. **`squashed = True` only for below-`vstart` / `WriteBack.isSquashed`:** Restated in full across §0 (L30), §1.0 (L53), §1.2 `create_vec_load` (L74), §2 `state_completion_q` (L102), §3.2 #3 (L138), §3.4 #2 (L161), and §3.5 (L172–176).
  3. **Clean completion releases slot at last writeback, fire from queue vs. faulted slot held until fire:** Restated across Intro (L19), §1.2 `create_vec_load` (L74), §1.2 `mb_free_count` (L80), §2 `complete_pending`/`done`/`state_completion_q` (L96–102), §3.2 #3 (L138), §3.2 #6 (L141), and §3.4 #5 (L164).
  4. **Exec context (`mask` + `old_vd` behind `has_exec_context`, no `has_mask`):** Restated across Intro (L13), §0 (L32), §1.1 (L65), §2 `mask`/`has_exec_context` (L94–95), §3.1 #2 (L129), and §3.2 #4 (L139).
  5. **Idempotent re-write structural check / no `C_FF` / no re-assembly:** Restated across §0 (L39), §1.1 `cflow_return_beat` (L66), §3.1 #3 (L130), and §3.4 #8 (L168).
- **Massive single-paragraph walls (ASD-STE100 Rule 6.2 caps descriptive paragraphs at 6 sentences):**
  - L129 (`§3.1 #2`): **1,249 words (~111 sentences)** in one unbroken paragraph.
  - L136 (`§3.2 #1`): **901 words (~78 sentences)** in one unbroken paragraph.
  - L138 (`§3.2 #3`): **781 words (~64 sentences)** in one unbroken paragraph.
  - L141 (`§3.2 #6`): **599 words (~57 sentences)** in one unbroken paragraph.
  - L92 (`§2 instr_fault_state` cell): **597 words (~54 sentences)** in one table cell.
  - L160 (`§3.4 #1`): **561 words (~43 sentences)**; L162 (`§3.4 #3`): **498 words (~42 sentences)**; L164 (`§3.4 #5`): **489 words (~34 sentences)**; L75 (`§1.2 vrf_partial_write` cell): **446 words (~36 sentences)**.

*Fix:* Trim §1.1/§1.2/§2 prose cells to concise contract summaries pointing to §3 mechanism homes, and split the §3 monolithic items into sub-bullets or ≤6-sentence sub-paragraphs.

---

### 3. [MEDIUM] Dictionary & Part-of-Speech Compliance (`PROJECT_DICTIONARY.md`, Q1)

#### 3a. Verb-Only Registered Terms Used as Nouns (8 terms, ~102 occurrences)

| Term | Registered POS | Noun-Like Uses | Representative Examples |
|---|---|---:|---|
| `fire` | verb | ~44 | `The fire` (L19), `the fault fire` (L19), `after the fire` (L30), `Each fire` (L64), `the winning fire` (L141) |
| `squash` | verb | ~31 | `at squash` (L36), `the squash key` (L37), `own squash pass` (L64), `The squash boundary` (L68) |
| `grant` | verb | ~13 | `after the grant` (L75), `its grants` (L75), `the port grant` (L103), `their grant` (L103) |
| `latch` | verb | ~5 | `fault latch` (L92), `The latch` (L160), `at latch time` (L166), `that latch` (L166) |
| `commit` | verb | ~4 | `until commit or squash` (L92), `the commit's non-commit` (L138) *(note: `Commit` capitalized is the block name)* |
| `drain` | verb | 2 | `The drain is at most...` (L102), `the drain is ordered` (L164) |
| `offer` | verb | 2 | `The one offer` (L75), `add no offer` (L75) |
| `park` | verb | 1 | `not a park` (L167), `the never-completing park` (L167) |

#### 3b. High-Frequency Unregistered Technical / Coined Terms

None of these domain-specific terms are registered in `PROJECT_DICTIONARY.md` (151 entries):
- `truncation` (28×), `enqueue` / `enqueues` / `enqueued` (27×), `vacuous` / `vacuously` (26×), `arbitration` / `arbitrates` / `re-arbitrates` (23×), `re-write` (17×), `writeback` (17×), `re-initialisation` (14×), `cacheable` / `non-cacheable` (14×), `first-fault` (10×), `in-flight` (10×), `widening` / `narrowing` (10×), `recycled` (9×), `finality` (8×), `pass-through` (7×), `deferral` (7×), `sideband` (6×), `precondition` (6×), `disjoint` (5×), `last-write-wins` (5×), `occupancy` (5×), `staging` (5×), `pre-trap` (5×), `dequeues` (4×), `combinational` (4×), `no-access` (4×), `re-allocatable` (4×), `undisturbed` (4×), `agnostic` (3×), `idempotent` (3×), `preempts` (3×), `asynchronous` (3×).

*Fix:* Register approved Technical Names/Verbs in `PROJECT_DICTIONARY.md` (or add distinct noun forms where intentional) and convert verb-only terms used as nouns into active-voice verb clauses.

---

### 4. [MEDIUM] ASD-STE100 Issue 9 Prose Violations (Req 1, Q1)

#### 4a. Sentences Exceeding 25 Words (20 sentences)
Highest-count examples:
- **L92 (37w, table col 3):** `first sibling's alloc_slot (allocation), vec_exec_context (each sibling sets its ctx_arrived bit and offers its e_first candidate), §3.4 #1 (fault latch updates vl_new), freed on the W46 fault_state_free edge...`
- **L121 (35w, prose):** `The fields are seqnum (its width lives on the frozen bundle), fault_info, rob_idx (the ROB-published extended form, its width is neighbor-owned, Block §2), and tid...`
- **L167 (32w, prose):** `A parked uop holds its VLQ entry open. A parked uop is one that never completes: a pass that waits on the D-Cache (LoadUnit row-5 park), or a uop otherwise held pending.`
- **L75 (31w, table col 3):** `The fill ranges are the first-arrival fill's whole-register set (§3.1 #2), the vacuous whole-register fill (§3.2 #1), the fault re-initialisation's restored range (§3.4 #1), and the restore's tail range (§3.2 #3).`
- **L129 (31w, prose):** `Byte-key write — a partial write into the renamed destination. For each key in the beat's byte-key set, write the byte into the renamed destination register dest_vec_reg, at that element's byte offset.`
- Additional 26–30w sentences at L100 (30w), L75 (29w), L96 (28w), L26 (27w), L66 (27w), L152 (27w), L164 (27w), L75 (26w), L97 (26w), L129 (26w), L150 (26w ×2), L162 (26w), L165 (26w), L166 (26w).

#### 4b. Non-Simple Tenses (31 occurrences)
- **`would` (12×):** L74, L94, L98, L107, L128 (2×), L129 (3×), L136, L160, L172 (`would have occupied`).
- **Perfect tenses (19×):** `has arrived` (L19, L109, L129), `has been initialised` (L77, L100, L129 ×2), `has delivered` (L92, L96), `has come` (L100), `has released` / `has not yet won` (L102), `has landed and has matched` (L128), `has drained` (L136), `has landed` (L136, L138), `had admitted` (L160), `has latched` (L162), `has superseded` (L166), `would have occupied` (L172).

#### 4c. Passive Voice (~60+ genuine clauses)
Representative sites: `is declared` (L23), `is defined` (L28), `is allocated` (L37), `is stated` (L63, L66), `is presented` / `is offered` / `is never dropped` (L75, L103, L136), `is skipped` / `is rewritten` (L76), `are squashed` / `is taken` (L78, L152, L162), `is not counted` (L80, L121), `is stored` / `is latched` / `are not latched` (L89), `is squashed` (L92), `is relied on` (L95, L97, L98, L101), `is indexed by` (L98), `are gathered` (L136, L138), `is initialised` (L136), `is written` (L137), `is handled by` / `are copied` / `was enqueued` (L138), `is selected` (L139, L141), `can still be produced` (L141), `is still owed` / `is subsumed` (L150), `is named` (L154), `is not freed` (L156 ×2), `is reserved` (L161), `is suppressed` / `are freed` / `are refetched` (L162), `is marked` / `is satisfied` / `is granted` (L164, L167), `is fired` (L166), `is freed` (L172), `is generated` (L176), `cannot be filtered` (L199).

#### 4d. Unapproved Common STE100 Prose Words
Frequent unapproved words include: `exists`/`exist` (45×), `whose` (27×), `still` (25×), `already` (20×), `therefore` (11×), `cannot` (9×), `neither`/`nor` (7×), `occur`/`occurs` (6×), `via` (3×), `whether` (3×), `otherwise` (3×), `simply` (2×), `rather` (1×), `meanwhile` (1×), `likewise` (1×), `regardless` (1×).

---

### 5. [MEDIUM] Residual Rationale & Counterfactual Leakage (Req 3)

`REQUIREMENTS.md` prohibits rationale (*"why a mechanism was chosen, what was rejected, cost arguments, proof sketches"*). About 10 counterfactual "why-not" arguments remain:
- L74: *"A per-cflow scoreboard set would arm a `vd+k` consumer against a partially written register."*
- L94: *"A second flag would name the same fact, and no rule reads one."*
- L98: *"A global index would overflow for `chunk_idx ≥ 1` at `SEW = 8`."*
- L107: *"Without the third term, every sibling would take credit for the whole instruction's range."*
- L128 (2×): *"A slot-index-only equality would alias across VLQ ring wraps."* / *"A filter on `rob_idx` alone would pass a fault-discarded late beat from the previous uop into the new uop's bitmap."*
- L129 (3×): *"A re-initialising write would re-fill every element from the policy value. That write would overwrite lanes that earlier arrivals already merged."* / *"A wait form would invent a mechanism."*
- L160: *"The `dst_initialised` flag then suppresses the first-arrival fill (§3.1 #2) that would otherwise carry those elements."*

---

### 6. [LOW] Reference Anchor, Spelling, Hyphenation & Typo Polish

1. **Wiring-row anchor form:** Interface/header definition pointers use `Parent W22` (L10, L56, L77), `Parent W46` (L64), and `Parent W2a` (L129) instead of the anchored form `Parent §1.2b W22`, `Parent §1.2b W46`, `Parent §1.2b W2a`.
2. **Duplicate-word typo (`at at most`):**
   - L103 (§2 `state_vrf_write_q`): `Grants issue in queue order at at most LoadPorts in each cycle.`
   - L141 (§3.2 #6): `It drains at at most VLoadPorts fires in each cycle, and the record fires.`
3. **British vs. American English (ASD-STE100 mandates US English):** British `initialis*` (99×) and `behaviour` (2×) appear alongside US `neighbor-owned` (L121).
4. **Hyphenation & spacing inconsistencies:** `re-allocat*` (8×) vs. `reallocat*` (3×); `re-write` (22×) vs. `rewrite` (1×); `test bench` (L130) vs. `testbench` elsewhere; non-standard hyphens `un-sets` (3×), `un-truncated`, `un-initialised`, `un-arrived`, `un-completes`.
5. **Minor provenance-adjacent verb:** L166 uses `superseded` (*"a faulting sibling the record has superseded"*); while functional rather than historical, replacing it with an active STE clause avoids triggering provenance scans.
