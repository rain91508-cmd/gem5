# STE100 Audit Report 07/16 — `LSQv2_LoadQueueReplay_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LoadQueueReplay_SubBlock_Spec.md` (105,941 bytes / 16,603 words; **44.1%** of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md` (240,187 bytes / 37,659 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule on this host, so `scripts/ste-lint.py` was not run locally; all mechanical and semantic checks were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**FAIL / NEEDS REVISION (Broken Cross-References, Dropped Tables & Missing Bounds).**

While `LSQv2_LoadQueueReplay_SubBlock_Spec.md` achieves better overall compression (44.1%) and cleaner STE100 sentence lengths (only 16 sentences > 25w, zero semicolons/contractions, zero `RULED`/`ADR`/dates) than MergeBuffer/LoadUnit/StoreUnit, it has **four High-severity defects**:
1. **3 broken cross-references (including non-existent `MergeBuffer §3.6`):** L189 cites **`MergeBuffer §3.6`** twice (MergeBuffer only has §3.1–§3.5) and references `data_arrived_notify (W36)` (in Parent §1.2b, W36 is `resp_pending` PSQ → VSQ); L185 cites bare `§2.4a` instead of **`Block §2.4a`**.
2. **Tables dropped/replaced (violates Checklist #4 *"Tables keep their rows and their order"*):** §3.5 dropped its 6-row post-squash field-state table completely; §4 replaced its 14-row operation-latency table with a different 7-row `Aspect` table.
3. **2 callee bound constants omitted from §1.1 (Req 4):** `DTLBPorts` (bound on `tlb_echo_landed`) and `DependentBroadcastWidth` (bound on `mdp_wakeup`) are absent from the twin.
4. **Meta-commentary in document title (Req 3):** L1 reads `# LSQv2 LoadQueueReplay (LRQ) Sub-Block Spec — STE100 Twin`.

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **High** | Broken cross-references | 3 | L189 `MergeBuffer §3.6` (2×, does not exist; also misattributes `W36`); L185 bare `§2.4a` (should be `Block §2.4a`) |
| **High** | Tables dropped / replaced (Checklist #4) | 2 tables | §3.5 6-row field table dropped (6r → 0r); §4 14-row latency table replaced by 7-row `Aspect` table |
| **High** | Missing functional bound constants (Req 4) | 2 | `DTLBPorts` and `DependentBroadcastWidth` dropped from §1.1 |
| **Medium** | Meta-commentary & legacy phrasing (Req 3) | 2 | L1 title `— STE100 Twin`; L149 `would formerly have been gate-blocked` |
| **Medium** | Dictionary part-of-speech drift (Q1) | 6 terms (68×) | Verb-only terms used as nouns: `squash` (29×), `latch` (15×), `retire` (10×), `commit` (7×), `drain` (5×), `coalesce` (2×) |
| **Medium** | ASD-STE100: Tenses, passive voice & >25w sentences | 32 + 85 + 16 | 19× `would`, 5× `has/have been`, 8× present perfect; 85 genuine passive clauses; 16 sentences > 25w (max 35w) |
| **Medium** | Concision & Clarity (Req 4 & Rule 5.5) | 12 blocks ≥ 250w | Good overall compression (44.1%), but §1.1/§4 over-compressed (losing bounds/tables) while §2 (87.6%) & §3.2 (92.3%) remain dense; max block 551w (L133) |

---

## Detailed Findings

### 1. [HIGH] Broken Cross-References (3 occurrences)

1. **L189 (§3.4 #1, 2×):**
   > `The uop's vector destination may be released here (MergeBuffer §3.6). The LoadUnit's data_arrived_notify (W36) is the edge that fires the vector release in that case (see MergeBuffer §3.6).`
   - **Issues:** `MergeBuffer` has **no `§3.6`** (sections end at §3.5). Furthermore, `W36` in `Parent §1.2b` is `resp_pending` (PSQ → VSQ), not a LoadUnit→MergeBuffer `data_arrived_notify` edge. This entire §3.4 #1 addition (which caused §3.4 to swell to 178% of source!) appears hallucinated/garbled and must be reconciled against source §3.4 and MergeBuffer §3.2.
2. **L185 (§3.3):**
   > `The thread t is a §2.4a rotation thread id...`
   - **Issue:** `LRQ` has no `§2.4a`. Replace with **`Block §2.4a`**.

---

### 2. [HIGH] Dropped / Replaced Tables (`REQUIREMENTS.md` Checklist #4)

`REQUIREMENTS.md` Checklist #4 states: *"Tables keep their rows and their order; only prose cells are rewritten."*
1. **§3.5 (6 rows → 0 rows):** Source §3.5 contains a 6-row table (`Element`: `cause`, `allocated`, `identity + echo bits`, `pass state`, `stored address / cflow payload`) specifying each field's post-squash state. The twin removed the table entirely.
2. **§4 (14 rows → 7 rows):** Source §4 contains a 14-row `Operation` latency table (`generation_alloc → live/selectable`, `s3 enqueue → selectable`, `C_TM wake pulse`, `mdp_wakeup hit`, `replay round-trip`, `tlbi_inv → stale marks visible`, etc.). The twin discarded all 13 operation rows and substituted a 7-row `Aspect` summary table (`Blocking evaluation`, `Selection`, `Intra-pass order`, etc.).

---

### 3. [HIGH] Missing Functional Bound Constants (`REQUIREMENTS.md` Req 4)

In the identifier diff across source §0–§5 (18 absent single-token identifiers):
- 16 are legitimately dropped XS/retired/provenance symbols (`LoadQueueReplay.scala`, `hasHigherPriorityCauses`, `wakeupToLRQ`, `C_UNCACHE`, `early_fired`, `entries[i].lrq_idx`, `kill_real_complete`, `rar_reg`, `sched_index`, `sq_idxs`, `st_data_ready_ptr`, `st_data_ready_vec`, `do_allocate`, `alloc_slot`, `vsq_snap`, `entry_id`).
- **2 active bound constants were lost** when §1.1 was compressed to 20.1% of source:
  1. **`DTLBPorts`** — vector bound on `tlb_echo_landed` (`up to DTLBPorts result slots`).
  2. **`DependentBroadcastWidth`** — per-cycle bound on `mdp_wakeup` (`total vsq_ids ≤ DependentBroadcastWidth`).

---

### 4. [MEDIUM] Meta-Commentary & Legacy Phrasing (Req 3)

- **L1 (Document title):** `# LSQv2 LoadQueueReplay (LRQ) Sub-Block Spec — STE100 Twin` → Remove `— STE100 Twin` (meta-commentary about the spec set) and match the standard `# LSQv2_LoadQueueReplay ... — SubBlock_Spec` title form.
- **L149 (§3.2a):** `A pass that would formerly have been gate-blocked now **completes**` → Remove legacy `formerly` framing and state the active rule directly.

---

### 5. [MEDIUM] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Verdict: MIXED (Good 44.1% Overall Compression, but Uneven — Over-Compressed in §1.1/§4, Dense in §2/§3.2).**

#### 5a. Functional-Section Word Retention (Source §0–§5 vs. Twin)
- **Well-compressed:** `§0` (25.5%), `§3.3` (49.8%), `§3.6` (50.5%), `§3.7` (53.2%), `§3.8` (49.9%), `§3.9` (49.7%), `§5` (35.9%).
- **Over-compressed (lost bounds/tables):** `§1.1` (20.1% — lost `DTLBPorts`, `DependentBroadcastWidth`), `§3.5` (40.7% — dropped 6-row table), `§4` (33.4% — replaced 14-row latency table).
- **Under-compressed:** `§3.4` (**178.0%** — grew due to L189's erroneous `MergeBuffer §3.6` addition), `§3.2` (92.3%), `§2` (87.6%), `§1.2` (85.8%), `§1.4` (84.9%), `§3.1` (80.9%).

#### 5b. Wall-of-Text Blocks ≥ 250 Words (12 blocks; Rule 5.5)
- **L133 (§3.1 Birth):** 551w; **L83 (§1.3 `reissue_out` cell):** 471w; **L181 (§3.3 Commit gate):** 377w; **L177 (§3.3 Candidate predicate):** 374w; **L127 (§2 Mutation discipline):** 352w; **L144 (§3.2a):** 340w; **L287 (§4 Intra-pass order cell):** 327w; **L171 (§3.2 liveness gate):** 322w; **L185 (§3.3 Banked selection):** 312w; **L114 (§2 `tlb_hint_id` cell):** 297w; **L199 (§3.5 Free ownership):** 285w; **L100 (§2 `scheduled` cell):** 279w.

#### 5c. Within-File Repetition
- `stale` / TLBI / re-translation (**133×**), `bank` / `LoadPorts` / `rr_last_served` (**95×**), replay causes `C_*` (**81×**), squash-breaker (**43×**), `pass_in_flight` / fate / birth edge (**42×**), echo hold (**34×**), `kill_cflow` / `squash_cancel` (**25×**).

---

### 6. [MEDIUM] Dictionary POS Drift & ASD-STE100 Prose

- **Dictionary POS drift (6 verb-only terms used as nouns, 68×):** `squash` (29×), `latch` (15×), `retire` (10×), `commit` (7×), `drain` (5×), `coalesce` (2×).
- **Sentences > 25 words (16 hits, max 35w):** L83 (35w, 28w), L102 (31w), L144 (31w), L223 (31w), L108 (30w), L179 (30w), L113 (29w), L99/L114/L181/L221 (28w each).
- **Non-simple tenses (32 hits):** 19× `would` (mostly counterfactual rationale, e.g., L83 ×2, L115 ×3, L119, L120, L149, L171, L183), 5× `has/have been` (L135 ×2, L149, L181, L197), 8× present perfect (`has passed`/`has landed`/`has fired`).
- **Genuine passive voice (85 hits):** e.g., L37 `is carried`, L48 `is written`, L57 `is matched`/`is consumed`, L67 `was freed`, L77/L84 `is needed`, L83/L95 `is selected`.

---

## Coverage Ledger Verification

- **Ledger totals (`COVERAGE_LEDGER.md` lines 1816–2056):** 142 CARRIED + 28 TEST-MAPPED + 9 DROPPED-provenance + 4 DROPPED-rationale = **183 units**, zero unclassified.
- **Note:** Because §7 and §8 were grouped into single ledger entries and §1.1/§3.5/§4 tables were summarized, the dropped §3.5/§4 tables and missing §1.1 bounds were not flagged by the ledger.
