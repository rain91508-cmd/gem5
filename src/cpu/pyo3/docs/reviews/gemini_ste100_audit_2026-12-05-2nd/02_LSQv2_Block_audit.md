# STE100 2nd-Round Audit Report 02/16 — `LSQv2_Block_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_Block_Spec.md` (678 lines, 40,659 words, 262,634 bytes — 52.4% of full source; 76.6% of source §0–§6, §9; −1,160 words / −2.8% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md` (1,020 lines, 77,562 words, 514,474 bytes; §0–§6, §9 = 53,095 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**FAIL / NEEDS REVISION (Unclosed High-Severity Provenance, Meta-Commentary & Semicolon Violations + STE100/Concision Backlog).**

The fix batch closed several major Round-1 defects:
- **Closed [High]:** `MaxThreads` and `NumEnabledThreads` rows are restored to §2's width table (L128–129), repairing §2.4a's previously dangling pointer (`§2's width-table row`) and correcting `COVERAGE_LEDGER.md` (L4120–4136).
- **Closed [High]:** `XiangShan` (L89), the `ADR` governance sentence (L451), the `.md` test-plan path (L491), and the `— B9b` ruling tag (L521) are removed.
- **Closed [Low/F8]:** `state_in_flight` and `state_pending_pa` are restored in §2's `ReqTagW` row (L125).
- **Functional coverage & cross-references:** All 38 headings (§0–§6, §9, with §7–§8 dropped cleanly), all active tables, and **445 external cross-references** resolve cleanly (zero broken targets). All 29 body de-dup merges and 6 §0 adjudications in `COVERAGE_LEDGER.md` preserve functional statements at valid in-file homes.

However, **three High-severity compliance violations** remain (two carried over unfixed from Round 1, plus one newly flagged meta-commentary block), alongside substantial STE100 and concision debt:
1. **Unfixed Round-1 [High] — `I7 (v1 delta)` (L60):** Still mandates v1 delta registers and coverage ledgers in every sub-block spec — pure legacy/meta-spec text prohibited by Req 3 and directly contradicted by the twin set itself.
2. **Unfixed Round-1 [High] — 9 semicolons in prose (L149 ×6, L511 ×3):** Explicitly banned by `REQUIREMENTS.md` Checklist #3.
3. **New [High] — Spec-governance / ruling-set meta-commentary in §3.7 (L455) and §4 (L491):** §3.7 retains an entire paragraph defining the `plan-set > spec-set` and `LSQv2 ruling set` / `per-item dated-amendment order` hierarchy, and §4 (L491) still carries 4 sentences of test-plan batch deferral meta-commentary (Req 3 & Q2).
4. **STE100 prose, dictionary POS drift & concision:** 22 sentences > 25 words (up to 184 words), 41 non-simple tense forms, ~180+ genuine passive clauses, 11 verb-only dictionary terms used as nouns (~153×), ~290+ unapproved STE words, and 29 monolithic paragraphs ≥ 250 words (up to 780 words).

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **High** | Unfixed legacy/meta rule: `I7 (v1 delta)` (Req 3) | 1 | L60: mandates v1 delta registers and coverage-ledger rules stripped from the twin set |
| **High** | Unfixed semicolons in prose (Checklist #3) | 9 | L149 (`§2.1 uopNum` row, 6×), L511 (`§5.1` derived predicates, 3×) |
| **High** | Spec-governance / ruling-set meta-commentary (Req 3 / Q2) | 2 blocks | L455 (`§3.7`: `plan-set`, `LSQv2 ruling set`, `dated-amendment order`); L491 (`§4`: test-plan deferral & acceptance-rung commentary) |
| **Medium** | Concision & monolithic paragraphs (Req 4 / Q3 / Rule 6.2) | 29 blocks ≥250w | 40,659w (76.6% of source §0–§6, §9); up to 780w (L633), 662w (L71), 589w (L420), 536w (L621), 485w (L72) |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 11 terms (~153×) | `drain` (34×), `retire` (30×), `squash` (23×), `fire` (17×), `commit` (8×), `census` (7×), `grant` (7×), `coalesce` (3×), `latch` (3×), `park` (3×), `Nack` (1×) |
| **Medium** | ASD-STE100: Sentences > 25 words | 22 | Max 184w (L653), 125w (L100), 77w (L461), 72w (L471), 68w (L439), 61w (L305) |
| **Medium** | ASD-STE100: Non-simple tenses (`would`, perfect) | 41 | 19× `would` (mostly counterfactual rationale), 22× perfect (`has landed`, `has fired`, `has been initialised`, `have arrived`) |
| **Medium** | ASD-STE100: Passive voice in prose | ~180+ genuine | `is dropped`, `is released`, `is written`, `is admitted`, `is deleted`, `is taken`, `is permitted`, `is never compared` |
| **Medium** | ASD-STE100: Unapproved common words | ~290+ hits | `exists`/`exist` (137×), `whose` (26×), `still` (24×), `neither`/`nor` (22×), `via` (21×), `already` (20×), `cannot` (17×), `therefore` (8×) |
| **Low** | Legacy `v1` / `amended` / `superseded` phrasing | ~45 tokens | L42 `R1-amended`, L338/L447 `superseded`, L556 `v1's per-entry store FSM is retired`, L341 `test map's audit line` |
| **Low** | Ambiguous mixed cross-reference chain | 1 | L332 (`PSQ §3.9, §6.7's stale-clear` — mixes external `PSQ §3.9` with self `§6.7` in one comma pair) |

---

## Detailed Findings

### 1. [HIGH] Unfixed Legacy / Meta-Spec Invariant `I7 (v1 delta)` (L60)

- **Location:** `LSQv2_Block_Spec.md:60` (§0 Invariants)
- **Twin text:**
  > `- **I7 (v1 delta)** — Every sub-block spec names the v1 spec section or code mechanism it replaces. Each delta row names both the replaced v1 artifact and its v2 replacement. No v1 mechanism is dropped silently. A sub-block spec whose coverage ledger retires nothing states which v1 surface it preserves wholesale, and why.`
- **Issue:** Carried over unfixed from Round 1. Under `REQUIREMENTS.md` Req 3 (*"no history and no legacy information that contributes nothing for an implementer... Meta-commentary about the spec set"*), v1 delta registers are stripped from every twin. Keeping an invariant that commands sub-block specs to include v1 delta tables is both banned meta-commentary and false for this spec set.
- **Fix:** Drop `I7` from the twin (leaving a gap or recording it as `DROPPED-provenance` in `COVERAGE_LEDGER.md`).

---

### 2. [HIGH] Unfixed Semicolons in Prose (9 occurrences — L149, L511)

- **Locations:**
  - **L149 (§2.1 `uopNum` row, 6×):**
    - `kind-split: max(1, LMUL×EEW/SEW, LMUL) for non-segment instructions; (nf+1) × max(1, LMUL×EEW/SEW) for unit-stride segment instructions; (nf+1) × max(1, LMUL×EEW/SEW) for strided segment instructions; (nf+1) × max(1, LMUL) for indexed segment instructions.`
    - `The legality predicates are: LMUL ∈ [1/8, 8]; SEW ≤ min(LMUL, 1) × ELEN; EMUL ∈ [1/8, 8]; and the two segment-footprint bounds.`
  - **L511 (§5.1, 3×):**
    - `Derived predicates: isDeviceRegion = bit2; isMMIO = bit1; isPbmtNC = bit0 ∧ ¬bit1; isCacheable := (code == b000).`
- **Issue:** Carried over unfixed from Round 1. `REQUIREMENTS.md` Checklist #3 bans semicolons (`;`) outright (as confirmed by the F10 semicolon cleanup landed in VSQ).
- **Fix:** Split into separate sentences with periods, comma-separated clauses, or short bullet items.

---

### 3. [HIGH] Spec-Governance, Ruling-Set & Test-Plan Meta-Commentary (L455, L491)

- **Location 1 — L455 (§3.7 Authority order and future consequences):**
  > `Authority order: plan-set > spec-set > this block spec > sub-block specs. The plan-set document is authoritative for the plan set, ranked as above over the spec set, this block spec, and the sub-blocks. The plan-set's vector sections are superseded by the LSQv2 ruling set. The ruling set wins over any lower text the ruling set conflicts with. Deviations go to the plan-set first. Plan-set non-vector sections keep the top rank and are not "lower text". Within the ruling set, the order is per-item dated-amendment order: the later amendment wins on its item.`
  - **Issue:** Violates `REQUIREMENTS.md` Req 3 (*"no statement of what rule or ADR determined the specification"*, *"What never appears in a twin: Ruling provenance... History... Meta-commentary about the spec set"*). Only the second half of L455 — items (i)–(iii) recording concrete future interface consequences — belongs in an implementation spec.
- **Location 2 — L491 (§4 Sub-block Map):**
  > `The test-plan files are deferred to each family's implementation batch. The plans are implementation artifacts. The acceptance rung is the real test files under pymtl3/o3-block-tests/LSQv2_<Block>/. No reader reads the plan-set path as a satisfied obligation or as an unmet one.`
  - **Issue:** While the `.md` filename was removed in the fix batch, these 4 remaining sentences are still project-scheduling and test-plan meta-commentary (Req 3 & Q2).
- **Fix:** Strip the ruling-set/plan-set governance sentences from §3.7 (keeping the three future-consequence items) and strip the test-plan deferral sentences from §4 (L491).

---

### 4. Functional Coverage & Cross-Reference Audit (Req 2, Req 4, Q4)

- **Round-1 functional omissions confirmed closed:**
  - §2 width table now includes `MaxThreads` (L128) and `NumEnabledThreads` (L129); §2.4a's pointer resolves cleanly.
  - §2 `ReqTagW` row (L125) now names `state_in_flight` and `state_pending_pa`.
  - All 16 tables match source active row counts 1:1.
- **Section word retention (source §0–§6, §9 → twin):**

| Chapter | Source Words | Twin Words | Retention |
|---|---:|---:|---:|
| Header / Intro | 1,115 | 350 | 31.4% |
| §0 Concepts and Invariants | 12,806 | 9,536 | 74.5% |
| §1 Scope and Role | 958 | 820 | 85.6% |
| §2 Parameters and Configuration | 14,214 | 9,946 | 70.0% |
| §3 External Interface Contract | 12,983 | 10,832 | 83.4% |
| §4 Sub-block Map | 1,187 | 887 | 74.7% |
| §5 memoryType | 695 | 643 | 92.5% |
| §6 End-to-end Flows | 8,051 | 6,645 | 82.5% |
| §7–§8 (dropped per Q2/Req 3) | 24,467 | 0 | 0.0% |
| §9 CL Modeling Conventions | 1,086 | 1,000 | 92.1% |
| **Total (excl. §7–§8)** | **53,095** | **40,659** | **76.6%** |

- **Cross-references:** All **445 external references** resolve to real sections. Every de-dup pointer added in commit `816795bd9d` (29 body entries + 6 §0 adjudications in `COVERAGE_LEDGER.md` L4176–4246) points to an existing in-file home.
  - **Low polish (L332):** `(PSQ §3.9, §6.7's stale-clear)` mixes an external target (`PSQ §3.9`) and a self-reference (`§6.7`) in one comma-separated pair, which reads ambiguously as `PSQ §6.7` (which does not exist). Write `(PSQ §3.9; Block §6.7)` → without semicolon: `(PSQ §3.9 and §6.7's stale-clear)` or `(§6.7's stale-clear, PSQ §3.9)`.

---

### 5. [MEDIUM] Concision, Monolithic Paragraphs & Remaining Duplication (Req 4, Q3, Rule 6.2)

Commit `816795bd9d` trimmed only **1,160 words (−2.8%)** from Block (41,819w → 40,659w), leaving functional-section retention at **76.6%** (and 82.5%–92.5% across §1, §3, §5, §6, §9).

- **29 monolithic paragraphs/cells ≥ 250 words** violate ASD-STE100 Rule 6.2 (max 6 sentences per paragraph):
  - **L633 (§6.6 Squash / redirect):** 780 words in one unbroken paragraph.
  - **L71 (§0 I18):** 662 words in one unbroken paragraph.
  - **L420 (§3.5(b) `vldout`):** 589 words in one unbroken paragraph.
  - **L621 (§6.4a step 5):** 536 words in one unbroken paragraph.
  - **L72 (§0 I19):** 485 words in one unbroken paragraph.
  - **L637 (§6.7 TLBI):** 442 words; **L399 (§3.5(a) #3):** 439 words; **L49 (`is_before` table cell):** 433 words; **L64 (§0 I11):** 428 words; **L54 (§0 I1):** 394 words; **L441 (§3.6 `data_ready`):** 377 words; **L137 (`is_frag1` notes):** 369 words; **L574 (§6.2 step 6):** 361 words; **L618 (§6.4a step 2):** 351 words; **L70 (§0 I17):** 346 words.
- **Remaining within-file duplication:** Although 29 localized repeats were converted to pointers, core rules are still explained at full prose length across §0, §2.6, §3.6, and §6 — notably `sta_done` + `retire_ready` settled-escape (L38–42, L57, L71, L285, L441, L572), single-owner `PSQCredits` cancel-return conservation (L25, L54, L284), and `vsq_snap`/`lq_snap` sideband mechanics (L34, L317, L633).

---

### 6. [MEDIUM] Dictionary & Part-of-Speech Compliance (`PROJECT_DICTIONARY.md`, Q1)

**Verb-only registered terms used as nouns (11 terms, ~153 occurrences):**

| Term | Registered POS | Noun-Like Uses | Representative Examples |
|---|---|---:|---|
| `drain` | verb | ~34 | `by drain` (L25), `Its drain` (L48), `head drain` / `full drain` (L52), `uop drain` (L54) |
| `retire` | verb | ~30 | `head retire` (L21), `the retire` (L32, L39, L40), `Its retire` (L40) |
| `squash` | verb | ~23 | `the squash` (L25, L34, L100), `on squash` (L35), `no squash` (L64) |
| `fire` | verb | ~17 | `every fire` (L66), `the fire` (L67, L216, L420), `The fire` (L216, L420) |
| `commit` | verb | ~8 | `the commit` (L43, L71, L170), `a commit` (L64), `until commit` (L411) |
| `census` | verb | ~7 | `the census` (L209, L217), `this census` (L217, L313), `port census` (L313) |
| `grant` | verb | ~7 | `the grant` (L35, L442), `A grant` (L40), `head grant` (L51, L572) |
| `coalesce` | verb | 3 | `The coalesce` / `the coalesce` (L417, L437) |
| `latch` | verb | 3 | `Every latch` (L15), `The latch` / `the latch` (L422, L444) |
| `park` | verb | 3 | `global park` (L43), `load park` (L71 ×2) |
| `NACK` | verb | 1 | `with Nack` (L282) |

---

### 7. [MEDIUM] ASD-STE100 Issue 9 Prose Violations (Req 1, Q1)

1. **Sentences > 25 words (22 occurrences, max 184 words):**
   - **L653 (184w, table cell):** Single run-on sentence enumerating items `(1)`–`(n)` (`This row is the list only and claims no mechanism for any item: ...`).
   - **L100 (125w):** All `C_*` replay cause definitions packed into one sentence.
   - **L461 (77w):** `async_fault_record` `type` enumeration in one sentence.
   - **L471 (72w):** Cross-file timing directory packed into one sentence.
   - **L439 (68w):** Parent status publication table summary in one sentence.
   - **L305 (61w):** `insert_load` payload + explanation in one sentence.
   - Additional 26–40w sentences at L263 (40w), L235 (34w), L306 (34w), L444 (34w), L477 (33w), L605 (32w), L441 (31w), L71 (30w), L424 (30w), plus 7 more at 26–29w.
2. **Non-simple tenses (41 occurrences):**
   - **19× `would`** (almost all counterfactual rationale arguments violating Req 3 as well, e.g., L37, L40 ×3, L57, L71 ×3, L149, L150, L284 ×2).
   - **22× perfect tense** (`have arrived` L28, `has left` L45, `has advanced` L49, `has landed and has been matched` L72/L126 ×2, `has freed` / `has not yet won` L172, `has fired` L284 ×2, `has reached` L285, `has been initialised` L411).
3. **Passive voice (~180+ genuine clauses):** Pervasive across §0–§6 (`is dropped`, `is released`, `is written`, `are linked`, `is admitted`, `is attributed`, `is deleted`, `is taken`, `is permitted`, `is never compared`, `are allocated`, etc.).
4. **Unapproved common STE100 words (~290+ occurrences):** `exists`/`exist` (137×), `whose` (26×), `still` (24×), `neither`/`nor` (22×), `via` (21×), `already` (20×), `cannot` (17×), `therefore` (8×), `otherwise` (6×), `likewise` (6×), `regardless` (6×), `rather` (3×).

---

### 8. [LOW] Residual Legacy `v1` / Provenance-Adjacent Phrasing

While v1 compatibility notes are legitimately needed in §3.1 where frozen external signatures carry vestigial arguments, legacy/historical framing leaks into non-interface sections:
- **L42 (`§0`):** Table key named `**R1-amended (store retire ⇒ the load-side hold)**` (and `amended retire gate` at L620) — carries amendment-history terminology (`amended`).
- **L338, L447:** Uses `superseded` to describe retired v1/former designs (`The PSQ-slot form is superseded...`, `That disjunct is superseded...`).
- **L556 (`§6`):** `v1's per-entry store FSM is retired. ... A reader who looks for a v1-style Control FSM States table finds none.` — historical contrast with v1 rather than direct functional specification.
- **L341 (`§3.1`):** `(the test map's audit line)` — minor spec-process phrasing.
