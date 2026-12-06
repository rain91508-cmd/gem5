# STE100 2nd-Round Audit Report 05/16 — `LSQv2_StoreUnit_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_StoreUnit_SubBlock_Spec.md` (263 lines, 18,528 words, 117,331 bytes — **58.3%** of full source; **76.4%** of source §0–§5; −345 words / −1.8% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md` (374 lines, 31,787 words, 203,328 bytes; §0–§5 = 24,240 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**CRITICAL FAIL — MAJOR FABRICATIONS, SEMANTIC INVERSIONS & FUNCTIONAL OMISSIONS (Requires Immediate Rewrite of §3.3 #1, §3.4 #4, §3.5 #2–#4, and §3.9).**

A line-by-line semantic comparison against `block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md` uncovered **six Critical fabrication / semantic-inversion / major-omission defects** missed by both Round 1 and the internal re-audit — including three places where the twin states the **exact opposite** of the authoritative source spec and two places where `COVERAGE_LEDGER.md` falsely marks dropped normative rules as `CARRIED`:
1. **§3.4 #4 (L185) — Direct semantic inversion on `rsv` squash:** Twin states `rsv` clears **unconditionally** (`not gated on the reservation's rob_idx`, `No range test applies`), directly contradicting Source L195 (`clears rsv when the reservation's instruction is in the MARKED range — rsv.rob_idx ≥ state_redirect_rob_idx`) and `Parent §3.2` order 3c.
2. **§3.5 #2 Park-first (L194) — Fabricated mechanism:** Twin invents reading `psq_resv_ptr` (the IQ scheduling gate) to check park existence and routing into a nonexistent *"park's own chain"*, replacing Source L204's `cflow-resident` check and single whole-uop `write_data(tid, form=park, vsq_id, vs_value)`.
3. **§3.5 #3 Once-per-cflow (L195) — Contradiction + 4 core rules dropped:** Twin drops **`set_executed`**, **`vstd` normal-completion free**, the **zero-participation double-fire guard**, and **`set_store_delivery_done(tid, uop_id)`** (despite `COVERAGE_LEDGER.md` L1447 marking them `CARRIED`), and fabricates that a vector data-only park is *"one entry per cflow ... NOT one entry per uop"*.
4. **§3.5 #4 Park Nack + retry (L197) — Direct semantic inversion on empty search:** Twin claims on an empty result *"The store waits VStd-side until drain has freed enough for its whole run"*, directly contradicting Source L207's *"the `vstd` record is cancelled, `resv_ptr` retreats to pre-W, and the uop re-promotes fresh (STA+STD together) — the lane is freed, not held polling"*, while also dropping the `eorn` debit and Nack-leaves-`delivered`-unset rules.
5. **§3.3 #1 Scalar STD accept (L162) — Three major functional blocks dropped + fabricated names:** Drops Park-first (`cflow-resident` partial-chain check + same-pass STA s1 inclusion), the cross-line scalar STD accept cap (`≤ 1`/cycle, port-0 priority, port-1 deferral in `std[p]`), and the 64 B byte-split / `cbo_zero=True` / non-zero CBO marker-write rules; fabricates `form=scresolve`, `form=early`, and nonexistent `§5 error class`.
6. **§3.9 Kill / redirect discipline (L227) — Major omissions + fabricated wiring:** Drops `squashed=True` STD drop, **`No set_executed may fire for a killed pass`** (falsely marked `CARRIED` in `COVERAGE_LEDGER.md` L1485), and pass-side identity (`uop_id` / `vsq_id`); fabricates `VSQ free_store → PSQ cancel (Parent W4)` (wrong callee, wrong port, wrong W-row) and mis-cites `Parent §3.7` (pending table) twice instead of `Parent §3.2` (squash fan-out).

In addition, two **High-severity** Round-1 defects remain unfixed: **`ADR 0022`** still appears twice (L38, L72), and **71 sentences exceed 25 words** (up to 138 words).

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Critical** | Direct semantic inversions vs. source (Req 4 / Authority) | 3 | L185 (§3.4 #4 `rsv` squash unconditional vs. range-tested); L195 (§3.5 #3 park per-cflow vs. per-uop); L197 (§3.5 #4 VStd wait vs. NSQ cancel/retreat/free lane) |
| **Critical** | Fabricated mechanisms, port names & wiring (Authority) | 4 sites | L194 (`psq_resv_ptr` park check + "park's own chain"); L162 (`form=scresolve`, `form=early`, `§5 error class`); L227 (`VSQ free_store → PSQ cancel (Parent W4)`) |
| **Critical** | Major functional omissions + false ledger `CARRIED` (Req 4 / Q4) | 3 sections | L162 (§3.3 #1: Park-first, cross-line cap, 64 B split, `cbo.zero`/CBO); L195 (§3.5 #3: `set_executed`, `vstd` free, zero-part guard, `set_store_delivery_done`); L227 (§3.9: `squashed=True`, `no set_executed`, pass identity) |
| **High** | Unfixed banned `ADR` citations (Req 3) | 2 | `ADR 0022` at L38 (§1.0) and L72 (§1.2 `translate_req`) |
| **High** | Broken / wrong cross-references (new) | 8 sites | `Parent §3.7` instead of `Parent §3.2` (L185, L227 ×2); `Parent W4` instead of `W13` (L227); `§3.1 #1b` nonexistent (L38); bare `§3.9` instead of `PSQ §3.9` (L154); nonexistent `§5 error` (L162 ×2) |
| **High** | Unfixed ASD-STE100 sentences > 25 words (Req 1) | 71 | Max **138w** (L74), 78w (L38), 69w (L104), 68w (L72, L79), 67w (L72), 66w (L74), 62w (L106) |
| **Medium** | Concision & monolithic walls (Req 4 / Rule 6.2) | 16 blocks ≥250w | 18,528w (76.4% of source §0–§5; `§3.4` 99.0%, `§4` 95.2%, `§3.8` 94.0%); max 682w (L121), 628w (L153), 497w (L126) |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 10 terms (~98×) | `latch` (19×), `park` (19×), `NACK` (18×, mixed `Nack`/`NACK`), `fire` (17×), `drain` (15×), `coalesce`/`squash` (3×), `census` (2×), `commit`/`retire` (1×) |
| **Medium** | ASD-STE100: Non-simple tenses & passive voice | 21 + ~105+ | 5× `would`, 3× `will`, 13× perfect (`has landed`, `has reached`, `have drained`); ~105+ genuine passives |
| **Medium** | ASD-STE100: Unapproved common words | ~156 hits | `exists`/`exist` (45×), `therefore` (39×), `whose` (21×), `already` (14×), `neither`/`nor` (14×), `via` (11×), `still` (8×), `cannot` (4×) |
| **Low** | Unbalanced Markdown bold & residual `v1`/history phrasing | 1 + 9 | Unbalanced `**` (21 count) at L154; `v1` (L56, L57, L58, L81, L180); `retired` (L163), `amended` (L242), `deleted` (L56) |

---

## Detailed Findings

### 1. [CRITICAL] Six Fabrication, Semantic-Inversion & Major-Omission Defects

#### 1a. §3.4 #4 (`Squash (at the mark)`, Twin L185 vs. Source L195) — Direct Semantic Inversion
- **Source L195:** *"the parent's fan-out **mark** clears `rsv` when **the reservation's instruction is in the MARKED range** — `rsv.rob_idx ≥ state_redirect_rob_idx` under `ic_include_squash_inst`'s `≥` arm... **no `uop_idx` field is stored on `rsv` and none is added**; in-flight SC passes die by the §3.9 kill filter; an already-resolved SC entry is post-gate and cannot be in a cancel window."*
  - Confirmed by **`Parent §3.2` order 3c (L185):** *"The `rsv` clear tests the boundary-instruction range (StoreUnit §3.4 #4)."*
- **Twin L185:** *"the parent's fan-out **mark** clears `rsv` **unconditionally** (Parent §3.7/Parent §1.2b W2). ... **The clear is not gated on the reservation's `rob_idx` being in the marked range.** The mark reaches the whole per-thread register. **No range test applies to the clear.**"*
- **Impact:** Directly contradicts both Source StoreUnit and Twin Parent; also cites `Parent §3.7` (pending table) instead of `Parent §3.2` (squash fan-out).
- **Fix:** Restore Source L195's exact range-tested clear (`rsv.rob_idx` in the marked range under `ic_include_squash_inst`'s `≥`/`>` arm, no `uop_idx` stored on `rsv`, in-flight SC passes die by §3.9, already-resolved SC entries are post-gate) and cite `Parent §3.2` order 3c.

#### 1b. §3.5 #2 (`Park-first (vector arm)`, Twin L194 vs. Source L204) — Total Fabrication
- **Source L204:** VStd reads parent-published **`cflow-resident`** for `(tid, vsq_id)` (PSQ §3.4). If the chain is null or partial, VStd issues **one data-only park holding the whole `vs_value`** — `write_data(tid, form=park, vsq_id, vs_value)` (PSQ §3.2) — reused at STA as the first computed cflow not yet resident, in cflow order, with parked bytes routed out to the other computed entries after their element-set writes. If the chain is fully arrived, VStd routes normally.
- **Twin L194:** Fabricates reading **`psq_resv_ptr`** to determine *"whether a data-only park already exists for this uop"*, then reading a nonexistent **"park's own chain"** and routing bytes *"into the park's entries"*.
- **Fix:** Replace Twin L194 completely from Source L204.

#### 1c. §3.5 #3 (`Once-per-cflow`, Twin L195 vs. Source L205) — Contradiction + 4 Normative Rules Dropped
- **Source L205:** Defines five normative rules: (1) `delivered` is set-only per pooled key `(tid, vsq_id, uop_idx)` and resets with the new entry on replay-free; (2) **`set_executed`** fires once per vector store uop when all cflows' `write_data` have been issued and STA has landed; (3) that same edge is the **`vstd` record's normal-completion free**; (4) **zero-participation exception** (coalesce arm at §3.1a fires `set_executed` once; §3.5 #3 must not fire a second time); (5) that same edge fires **`set_store_delivery_done(tid, uop_id)`** to VectorLSQ.
- **Twin L195:** **Drops rules (2)–(5) completely** — even though `COVERAGE_LEDGER.md` L1447 explicitly records `#3 once-per-cflow + set_executed + zero-participation exception | CARRIED | §3.5 #3` — and fabricates a direct contradiction claiming *"The park is one entry per cflow... The park is **not** one entry per uop."*
- **Fix:** Replace Twin L195 completely from Source L205.

#### 1d. §3.5 #4 (`Park Nack + retry`, Twin L197 vs. Source L207) — Direct Semantic Inversion
- **Source L207:** On a victim-found search, the routing loop re-presents after the search at ordinary cadence with `vstd` persisting and `delivered` unset (a Nacked park is not a delivery). On an **empty result**, the parking uop **replays into the NSQ**: the `vstd` record is **cancelled**, `resv_ptr` **retreats to pre-W**, and the uop **re-promotes fresh (STA+STD together)** — **"the lane is freed, not held polling."** The search debits `eorn` by the parking uop's claim (PSQ §3.0).
- **Twin L197:** Directly inverts the empty-result rule: *"An empty result means this store self-replays. **The store waits VStd-side until drain has freed enough for its whole run.**"* Drops `vstd` cancel, `resv_ptr` retreat, NSQ re-promotion, `eorn` debit, and `delivered` unset on Nack.
- **Fix:** Replace Twin L197 completely from Source L207.

#### 1e. §3.3 #1 (`Scalar STD accept`, Twin L162 vs. Source L172) — Three Major Blocks Dropped + Fabrications
- **Dropped from Twin L162:**
  1. **Park-first (scalar arm):** Reading parent-published `cflow-resident` (§1.3), taking `write_data(tid, form=park, vsq_id, vs_value)` on null or partial chain, and evaluating the predicate including **same-pass STA s1 allocations** (§4 step 3 before step 4). *(Notably, Twin §3.7 L213 still cross-references `(null-chain or partial-chain — §3.3 #1)`, proving this block was accidentally dropped.)*
  2. **Cross-line scalar STD accept cap:** At most **one** cross-line scalar STD accept per cycle across the two scalar STD ports; distinct lanes per call; port-0 priority when both ports present cross-line stores, deferring port 1 in `std[p]` to next cycle; aligned scalar accepts and vector VStd unaffected.
  3. **Scalar cross-line byte split & CBO handling:** 64 B line-boundary split (`vaddr` to line end vs. remainder), `cbo_zero=True` for `cbo.zero` stores, and marker writes (data don't-care) for non-zero CBOs (clean/flush/inval).
- **Fabricated in Twin L162:** Invents `form=scresolve` (absent from Source and PSQ), writes `form=early` instead of Source's `form=park`, and invents `a §5 error` / `the §5 error class` (StoreUnit §5 defines no error classes).
- **Fix:** Rewrite Twin L162 faithfully from Source L172 and remove all fabricated form/error names.

#### 1f. §3.9 (`Kill / redirect discipline`, Twin L227 vs. Source L239) — Omissions + Fabricated Wiring
- **Dropped from Twin L227:**
  1. **`No set_executed may fire for a killed pass`** (required by VSQ §3.2 #5 hole assert — yet `COVERAGE_LEDGER.md` L1485 falsely records `no set_executed | CARRIED | §3.9`).
  2. **`squashed=True` STD calls are dropped.**
  3. **Pass-side matching identity:** `uop_id = (vsq_id, uop_idx)` for VStd, dispatch-reserved `vsq_id` for scalar STA/STD, and reservation squash-clear pointer (`§3.4 #4`).
- **Fabricated / wrong references in Twin L227:**
  - `The entries' cancel arrives via VSQ free_store → PSQ cancel (Parent W4).` — Source L239 is `VSQ cancel_after → PSQ redirect_clean` (routed by **`Parent §1.2b W13`**, not `W4`, which is STA s1; `free_store` is StoreSetCL's callee, not VSQ's, and PSQ's port is `redirect_clean`, not `cancel`).
  - Cites **`Parent §3.7`** twice (`Parent §3.7's store-arm order`, `parent's marked-range fan-out (Parent §3.7)`), when `Parent §3.7` is the **pending table** and squash fan-out is **`Parent §3.2`**.
- **Fix:** Rewrite Twin L227 faithfully from Source L239 with valid `Parent §3.2` / `W13` references and restore all dropped rules.

---

### 2. [HIGH] Unfixed `ADR 0022` Citations & Broken Cross-References (Req 3)

1. **Unfixed Round-1 `ADR 0022` (2 hits):**
   - **L38 (§1.0):** `translate_req issue (ADR 0022 tag, is_sq=1, ...)`
   - **L72 (§1.2):** `(tag=ADR 0022 is_sq=1 + is_frag1 = 0 ...)`
   - *(Note: Round-1's `previously` at L138 and `supersedes the v1 simplification` at L183 were cleaned in commit `816795bd9d`, but both `ADR 0022` tags were missed.)*
2. **Broken / wrong cross-references (8 sites):**
   - **L38 (§1.0):** `alignment three-way + the vector term (§3.1 #1b)` — `§3.1` has no `#1b`; alignment three-way is **`§3.1 #2`** (inherited from source typo).
   - **L154 (§3.2 #5):** `via this pass or the §3.9 retry-success edge` — bare `§3.9` points to StoreUnit §3.9 (Kill/redirect) instead of **`PSQ §3.9`**.
   - **L185 (§3.4 #4) & L227 (§3.9 ×2):** `Parent §3.7` — points to Parent's pending table instead of **`Parent §3.2`** (squash fan-out). *(Note: L166's `Parent §3.7` for `amo_pending` is valid.)*
   - **L227 (§3.9):** `Parent W4` — points to STA s1 instead of **`Parent §1.2b W13`**.
   - **L162 (§3.3 #1 ×2):** `a §5 error` / `the §5 error class` — nonexistent in StoreUnit §5.
   - *(Note: §2's 3 dropped rows vs. source — 8→5 — are all legitimate drops of ELIMINATED/DELETED source tombstone rows at source L112, L114, L115.)*

---

### 3. [HIGH] Unfixed ASD-STE100 Sentence Lengths (71 sentences > 25 words)

**71 sentences** exceed 25 words, with §1.0, §1.2, and §2 table cells largely unsplit:
- **L74 (`§1.2 write_addr` cell):** **138w** and **66w**
- **L38 (`§1.0 STA s0` cell):** **78w**
- **L104 (`§2 vstd` cell):** **69w** and **59w**
- **L72 (`§1.2 translate_req` cell):** **68w** and **67w**
- **L79 (`§1.2 write_data` cell):** **68w**
- **L106 (`§2 fault_latch`):** **62w**; **L105 (`§2 state_rsv`):** **58w**; **L73 (`§1.2 alloc_tlb_txn`):** **54w**; **L75 (`§1.2 store_addr_writeback`):** **50w**; **L76 (`§1.2 mark_store_addr_ready`):** **50w**; **L227 (`§3.9`):** **50w**; **L192 (`§3.5 #2`):** **49w**.

---

### 4. [MEDIUM] Concision, Dictionary POS & STE100 Prose Debt

- **Concision & paragraph walls (Req 4 / Rule 6.2):** Commit `816795bd9d` trimmed only 345 words (−1.8%; 10 body de-dup merges + 1 §0 adjudication). Functional sections (§0–§5) retain **76.4%** of source words (`§3.4` 99.0%, `§4` 95.2%, `§3.8` 94.0%, `§3.9` 87.2%), with **16 monolithic blocks ≥ 250 words** (max **682w** at L121, **628w** at L153, **497w** at L126, **458w** at L182, **397w** at L92, **395w** at L72, **373w** at L221, **364w** at L177, **342w** at L162, **332w** at L152, **313w** at L208, **308w** at L145).
- **Dictionary POS drift (Q1 — 10 verb-only terms used as nouns, ~98×):** `latch` (19×), `park` (19×), `NACK` (18×, mixed `Nack`/`NACK`), `fire` (17×), `drain` (15×), `coalesce` (3×), `squash` (3×), `census` (2×), `commit` (1×), `retire` (1×).
- **Non-simple tenses (21 hits):** 5× `would` (counterfactual rationale at L104, L121, L152, L154 ×2), 3× `will` (L116, L148, L195), 13× perfect (`has landed`, `has reached`, `has passed`, `have drained`, `to have been set`).
- **Passive voice (~105+ genuine clauses):** e.g., `is declared` (L16), `are always decomposed` (L18), `is taken` (L38), `is computed` (L47), `is needed` (L56), `is ignored` (L59), `is dropped` / `is attributed` (L72), `is served` / `is presented` (L73), `is stored` / `is derived` (L74).
- **Unapproved common STE words (~156 hits):** `exists`/`exist` (45×), `therefore` (39×), `whose` (21×), `already` (14×), `neither`/`nor` (14×), `via` (11×), `still` (8×), `cannot` (4×).
- **British spelling:** 0 hits (clean US English).

---

### 5. [LOW] Markdown Formatting Bug, Wiring Anchors & Residual Legacy Phrasing

1. **Unbalanced bold delimiter (`**`) at L154 (`§3.2 #5`):** 21 `**` markers on one line (`**The per-uop mark_store_addr_ready ... **Replay: ...**`) due to unclosed bold before `**Replay:`.
2. **Wiring-row anchor polish:** `Parent W47` / `Parent W48` (L182) omit `§1.2b` (`Parent §1.2b W47`, `Parent §1.2b W48`).
3. **Residual `v1` / history phrasing:** 5 `v1` mentions (L56, L57, L58, L81 `v1 C8 surface`, L180 `v1 1-cycle WritebackEvent failure fast-path's v2 home`), `st_data_ready_vec is retired` (L163), `amended retire gate` (L242), and `deleted` (L56).
