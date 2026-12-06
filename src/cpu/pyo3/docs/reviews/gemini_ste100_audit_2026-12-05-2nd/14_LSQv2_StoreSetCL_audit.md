# STE100 2nd-Round Audit Report 14/16 — `LSQv2_StoreSetCL_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_StoreSetCL_SubBlock_Spec.md` (180 lines, 10,783 words, 68,233 bytes — **46.8%** of full source; **68.0%** of source §0–§5; −197 words / −1.8% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md` (279 lines, 23,053 words, 150,712 bytes; §0–§5 = 15,861 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**CRITICAL FAIL — MAJOR FABRICATIONS, DIRECT SEMANTIC INVERSIONS & LEDGER CORRUPTION ACROSS §3.1–§3.5 AND §4 (Requires Immediate Rewrite from Source).**

Although commit `816795bd9d` fixed Round-1's bare `§6.4` at L120 (by prefixing `Block §6.4`) and added `LoadInsertPorts` at L97, a deep line-by-line semantic diff against `block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md` uncovered **five Critical families of fabrications and direct semantic inversions** — plus evidence that **`COVERAGE_LEDGER.md` (L3506–3563) was written from the fabricated twin rather than from the source**:

1. **§3.2 Violation Training (L108–L114) — Five Direct Inversions / Fabrications:**
   - **Rule 4 fabricates an LFST write on `violation` (L111):** Directly contradicts Source L120 (*"The violation path deliberately does **not** touch the LFST"*) and breaks §2 Invariant 1 (LFST holds dispatched-but-not-translated stores, whereas a violating store has already translated!). Source Rule 4 (L115) is the absent-record drop rule, not an LFST write.
   - **Rule 3 fabricates the `strict` set formula (L110):** Replaces Source L114's **SSIT** check (`load SSIT valid ∧ store SSIT valid ∧ same ssid` before merge) with a fabricated **LFST** check (`state_lfst[store_ssid].slot0.valid ∧ slot1.valid ∧ slot0.vsq_id == slot1.vsq_id`), contradicting Source L114 AND Twin's own §3.5 L144 (which itself garbles "both SSIT slots" into *"both LFST slots ... named the same `ssid`"*).
   - **Rules 1–3 fabricate LFST eviction, full-SSIT merge sweeps & drop the load-has-SSID branch (L108–L110):** Source L113 simply links both SSIT slots to `store's ssid, else load's ssid, else LRU` (explicitly preserving false sharing without evicting LFST rows or sweeping SSIT). Twin omits the load-has-SSID branch and invents LFST eviction on LRU allocation plus full-SSIT re-pointing and absorbed-LFST invalidation.
   - **Drops `kind=breaker` non-training rule (Source L108)** and **mis-cites `Parent §3.6 rule 0`** (NSQ WAIT-BEHIND) instead of **`Parent §3.5`** (Violation arbitration) at L114.
2. **§3.3 Zero-Participation Uop & Replay Resurrect (L120, L125) — Two Direct Semantic Inversions:**
   - **Zero-participation rule inverted/mangled (L120 vs. Source L126):** Source L126 rules that a zero-participation store (`vl = 0` or `vstart ≥ vl`) receives **ZERO `mark_store_addr_ready` calls**, `addr_ready` stays `False`, and `st_addr_ready_frontier` excludes settled `psLsElem = 0` uops. Twin drops the zero-call rule entirely, rewrites the block about *"untracked stores"*, and fabricates the nonsensical claim *"The Block §6.4 candidate set (PSQ §3.8) holds a strict load's producer as a settled `psLsElem = 0` uop."*
   - **§3.3 Step 4 Replay resurrect guard inverted (L125 vs. Source L132):** Source L132 forbids overwriting a different live producer (*"both valid and neither names this store → no-op. Never overwrite a slot naming a different, younger same-`ssid` store"*). Twin L125 says *"writes the slot that the allocation pointer names... exactly as an `alloc_store` effect does"*, directly violating the no-overwrite rule. Also drops `DependentBroadcastWidth` no-overflow derivation (Source L129) and U-F30 re-STA `has_exception=True` suppression (Source L132).
3. **§3.4 `free_store` Pointer Repair & Dropped #2/#6 Rules (L131, L137, L139 vs. Source L142, L145–L146):**
   - **Direct inversion on `free_store` pointer repair (L131, L137):** Source L145 explicitly states **"No pointer repair here (J3)"** (`free_store` drains in VSQ order and clears the older slot first). Twin L131 and L137 explicitly assert that `free_store` runs the pointer repair rule.
   - **Drops §3.4 #2's per-cycle work bound (`VSQSize / NumEnabledThreads + 2·LFSTEntries`, Source L142)** and **replaces §3.4 #6 (`clear_lfst_fires` 3-edge accounting: squash + `free_store` + translation clear, Source L146)** with a fabricated "same-cycle composition" item. Also drops `free_store`'s two-trigger agnosticism (drainable `uop_drained` vs. zero-cflow retire edge, Source L145).
4. **§3.1 #2/#4/#5 & §4 Same-Cycle Composition (L97–L100, L160 vs. Source L98–L102, L171):**
   - **§3.1 #5 (L100) fabricated:** Replaces Source §3.1 #5 (`Same-cycle ordering` + `check_inst` bounds `≤ LoadInsertPorts` and `≤ StoreInsertPorts`) with a fabricated 2-sentence *"Not the update point"* note. (F6 restored only `LoadInsertPorts` at L97, leaving `StoreInsertPorts` dropped.)
   - **§3.1 #2/#4 omissions:** Drops `check_inst` miss tuple `(False, 0, False, False, 0)`, SSIT no-owner-check collision rules (Source L98), and `k = 3/4` same-SSID wrap-overwrite rule (Source L101).
   - **§4 Same-cycle composition (L160) contradicts Source L168/L171:** Places `free_store` inside a fixed 6-step pass order right after `squash`, directly contradicting Source L171's *"`free_store` stays explicitly not ordered against the squash fan-out"*.
5. **Unfixed Round-1 [High] defects:** **31 semicolons in prose/tables** (Checklist #3) and **13 `XS` external-provenance citations** (Req 3) remain completely unfixed from Round 1, alongside **36 sentences > 25 words**.

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Critical** | Direct semantic inversions vs. source (Authority) | 6 | L111 (`violation` writes LFST vs. never touches LFST); L110/L144 (`strict` on LFST `vsq_id` vs. SSIT `ssid`); L120 (zero-part uop zero calls mangled); L125 (resurrect overwrites `allocPtr` vs. no-op when both valid); L131/L137 (`free_store` runs pointer repair vs. explicitly no repair); L160 (`free_store` ordered after `squash` vs. explicitly unordered) |
| **Critical** | Fabricated mechanisms & corrupted ledger (Authority / Q4) | 5 areas | §3.2 rules 1–4 (LFST eviction, SSIT merge sweep, LFST write, LFST `strict_new`); §3.1 #5 fabricated; §3.4 #6 fabricated; §4 6-step order fabricated; `COVERAGE_LEDGER.md` L3514/L3523–3526/L3553 index the fabricated twin items instead of source |
| **Critical** | Major functional omissions (Req 4) | 6 | `kind=breaker` non-training (§3.2); load-has-SSID merge branch (§3.2); zero-participation zero-call rule (§3.3); §3.4 #2 work bound (`VSQSize/N + 2·LFSTEntries`); §3.4 #6 3-edge `clear_lfst_fires` accounting; `StoreInsertPorts` `check_inst` bound & `StoreSetEnable` param |
| **High** | Unfixed semicolons in prose/tables (Checklist #3) | 31 | L41, L48–50, L54, L60, L72–75, L78, L151–158 |
| **High** | Unfixed external `XS` provenance citations (Req 3) | 13 | L81 (6×), L96, L97, L98, L110, L164 (2×), L166 |
| **High** | Wrong cross-reference & §5 table schema change | 2 + 1 | L114 `Parent §3.6 rule 0` → `Parent §3.5`; L176 contradictory `reader_guard` mesh claim; §5 table changed from `Input/Kind/Read/Why` to `Bit/Name/Reset/Effect` (Checklist #4) |
| **Medium** | ASD-STE100: Sentences > 25w, `would` & passive voice | 36 / 14 / ~48 | Max 44w (L73), 42w–39w (L75 ×5), 38w/35w (L99); 14× `would` (mostly counterfactual rationale), 2× perfect; ~48 genuine passives |
| **Medium** | Concision & monolithic walls (Req 4 / Rule 6.2) | 6 blocks ≥250w | 10,783w (68.0% of §0–§5); max 647w (L75 cell), 541w (L99), 423w (L49 cell), 368w (L131) |
| **Low** | Dictionary POS drift, non-standard refs & British spelling | ~22 / 4 / 4 | `squash` (16×), `fire` (~5×), `commit` (1×); `§5 of PSQ` (L178), 3× `there` (L75, L106, L124); `behaviour*` (4×) |

---

## Detailed Findings

### 1. [CRITICAL] Five Families of Fabrications, Inversions & Omissions

#### 1a. §3.2 Violation Training (Twin L108–L114 vs. Source L108–L120)
1. **Fabricated LFST write (Rule 4, Twin L111 vs. Source L115, L120):**
   - **Source L120:** *"The violation path deliberately does **not** touch the LFST — the producer relationship for future dynamic instances is re-established by the next `alloc_store` of either PC."*
   - **Source L115 (Rule 4):** Absent-record drop rule (store not in `storeList` → drop training, never mis-train, no retroactive insert).
   - **Twin L111 (Rule 4):** Fabricates `state_lfst[store_ssid][state_lfst_allocPtr[store_ssid]] ← {valid, tid, store_vsq_id}` + pointer advance — directly breaking §2 Invariant 1 (`dispatched-but-not-translated`), because the violating store already translated!
2. **Fabricated `strict_new` formula (Rule 3, Twin L110 & §3.5 L144 vs. Source L114, L151):**
   - **Source L114:** Reads **pre-merge SSIT slots**: `load_ssit.valid ∧ store_ssit.valid ∧ (load_ssit.ssid == store_ssit.ssid)` → writes `strict` on the load's SSIT slot only (1 if true, 0 if false); store slot's `strict` untouched.
   - **Twin L110:** Fabricates comparing **`state_lfst[store_ssid].slot0` and `slot1`** on `vsq_id` equality — impossible for one `vsq_id` to occupy both slots! Twin §3.5 L144 then contradicts L110 by saying *"both LFST slots were already valid and named the same `ssid`"*.
3. **Fabricated LFST eviction, SSIT merge sweep & missing load-SSID branch (Rules 1–3, Twin L108–L110 vs. Source L113):**
   - **Source L113:** Shared SSID = `store's ssid` if valid, **else `load's ssid` if valid**, else LRU (`state_ssid_recency` rank 0). On LRU reuse, evicted SSID's old holder rows stay (accepted false sharing) and no LFST slots are invalidated or SSIT table swept.
   - **Twin L108–L110:** Always allocates fresh LRU SSID on store miss (dropping the `else load's ssid` branch), fabricates invalidating `state_lfst[ssid]` on LRU allocation, and fabricates sweeping the entire SSIT to re-point all `load_ssid` rows + invalidating absorbed LFST slots.
4. **Dropped `kind=breaker` non-training rule (Source L108)** and **wrong cross-reference at L114** (`Parent §3.6 rule 0` is NSQ WAIT-BEHIND; violation arbitration is **`Parent §3.5`**).

#### 1b. §3.3 Zero-Participation Uop & Replay Resurrect (Twin L120, L125 vs. Source L126, L129, L132)
1. **Zero-participation zero-call rule erased & mangled (Twin L120 vs. Source L126):**
   - **Source L126:** A zero-participation store (`vl = 0` or `vstart ≥ vl`) never calls `write_addr`, receives **ZERO `mark_store_addr_ready` calls**, keeps `addr_ready == False`, and is excluded from `st_addr_ready_frontier` (PSQ §3.8) so no strict load waits and no `mdp_wakeup` is owed; its `storeList` entry leaves via `free_store`.
   - **Twin L120:** Erases the `vl = 0` / `vstart ≥ vl` zero-call rule, renames the paragraph *"Zero participation of untracked stores"*, claims `mark_store_addr_ready` fires for every store uop, and writes the garbled claim *"The Block §6.4 candidate set (PSQ §3.8) holds a strict load's producer as a settled `psLsElem = 0` uop."*
2. **Replay-free resurrect guard inverted (Twin L125 vs. Source L132):**
   - **Source L132:** Restore only into an **invalid** slot (if both invalid → `allocPtr`); **if both slots are valid and neither names this store → no-op; never overwrite a slot naming a different, younger same-`ssid` store.**
   - **Twin L125:** Claims resurrect writes `state_lfst[ssid][state_lfst_allocPtr[ssid]]` unconditionally *"exactly as an `alloc_store` effect does"*, overwriting a live younger producer whenever `allocPtr` points to a valid slot.
3. **Omissions:** Drops `DependentBroadcastWidth` no-overflow derivation (Source L129) and U-F30 re-STA `has_exception=True` suppression of `mark_store_addr_ready` (Source L132).

#### 1c. §3.4 `free_store` Pointer Repair & Dropped #2/#6 Rules (Twin L131, L137, L139 vs. Source L142, L145–L146)
1. **Direct inversion on `free_store` pointer repair (Twin L131, L137 vs. Source L145):** Source L145 explicitly states **"No pointer repair here (J3)"** because `free_store` fires in drain order (clearing the older slot first). Twin L131 and L137 explicitly state `free_store` runs the pointer repair rule.
2. **Omitted per-cycle work bound (Source L142):** Drops the normative one-pass bound **`VSQSize / NumEnabledThreads + 2·LFSTEntries`** (and `≤ 2·LFSTEntries` slot-invalidating writes) from §3.4 #2 and §4.
3. **Replaced §3.4 #6 (Twin L139 vs. Source L146):** Source §3.4 #6 mandates that `clear_lfst_fires` counts invalidations from **all three** clear edges (squash, `free_store`, translation clear). Twin replaced §3.4 #6 with a fabricated same-cycle composition paragraph and dropped the 3-edge counter rule.
4. **Omitted two-trigger agnosticism (Source L145):** Twin L137 cites only `uop_drained` and omits the retire-edge trigger for zero-cflow placeholders.

#### 1d. §3.1 #2/#4/#5, §4 Same-Cycle Composition & §5 (Twin L97–L100, L160, L170–L176 vs. Source L98–L102, L171, L179–L189)
- **§3.1 #5 fabricated (L100 vs. Source L102):** Replaces Source's `Same-cycle ordering` + `check_inst` bounds (`≤ LoadInsertPorts` on load path AND `≤ StoreInsertPorts` on store path) with *"Not the update point"*. Commit `816795bd9d` (F6) added only `LoadInsertPorts` to L97, leaving `StoreInsertPorts` omitted.
- **§3.1 #2/#4 omissions:** Drops `check_inst` miss tuple `(False, 0, False, False, 0)`, SSIT no-owner-check fold-collision rule (Source L98), and `k = 3/4` same-SSID wrap-overwrite rule (Source L101).
- **§4 Same-cycle composition inverted (L160 vs. Source L168, L171):** Orders `free_store` right after `squash` in a fabricated 6-step pass order, contradicting Source L171's *"`free_store` stays explicitly not ordered against the squash fan-out"*.
- **§5 Table & `StoreSetEnable` / `reader_guard` (L170–L176 vs. Source L179–L189):** Replaces Source §5's `| Input | Kind | Read | Why |` table with `| Bit | Name | Reset | Effect |` (violating Checklist #4), drops `StoreSetEnable`, and introduces a self-contradictory `reader_guard` bullet at L176 (*"Another block reads the guard only through the Parent §1.2a mesh... PSQ §3.6 is the guard's deletion home"*).
- **Ledger corruption (`COVERAGE_LEDGER.md` L3514, L3523–3526, L3553):** Ledger unit names copy the fabricated twin headings (`Item 5 (not the update point)`, `Rule 4 (LFST write)`, `#6 (same-cycle composition)`) instead of the real source units.

---

### 2. [HIGH] Unfixed Round-1 Semicolons (31×) & `XS` Provenance Citations (13×)

- **31 unfixed semicolons (Checklist #3):** L41, L48 (2×), L49 (2×), L50 (2×), L54, L60, L72 (2×), L73 (3×), L74 (2×), L75 (7×), L78 (1×), L151–L158 (`§4` table cells, 7×).
- **13 unfixed `XS` external-provenance citations (Req 3):** L81 (6×: `the XS fold`, `XS worked example`, `XS folds no tid`, `not an XS formula`, `reduction to XS`), L96 (`the XS fold`), L97 (`XS reads the SSIT at Decode`), L98 (`the XS rate`), L110 (`the XS loadWaitStrict behaviour`), L164 (2×: `XS reads the SSIT`, `not an XS behaviour`), L166 (`the XS fold`).

---

### 3. [MEDIUM] Concision, STE100 Prose & Polish

- **Sentences > 25 words (36 hits, max 44w):** Concentrated in §2 (`L73` 44w, `L75` 42w/41w/41w/40w/39w/35w, `L78` 32w), §3.1 (`L99` 38w/35w), §1.1 (`L49` 33w, `L51` 30w ×2), and §1.2 (`L60` 34w).
- **Monolithic blocks ≥ 250w (6 blocks — Rule 6.2):** L75 (`state_storeList` cell, 647w), L99 (`§3.1 #4`, 541w), L49 (`alloc_store` cell, 423w), L131 (`§3.4 #2`, 368w), L97 (`§3.1 #2`, 319w), L106 (`§3.2 #0`, 274w).
- **Non-simple tenses & passive voice:** 14× `would` (mostly counterfactual rationale: L49, L75, L78, L86 ×4, L99 ×2, L106), 2× perfect (`has committed` L97, L146), ~48 genuine passives, ~76 unapproved STE words (`whose` 18×, `therefore` 14×, `already` 13×, `still` 12×, `exists` 11×).
- **Low polish:** Dictionary POS drift is very low (`squash` 16×, `fire` ~5×, `commit` 1×); non-standard ref `§5 of PSQ` (L178 → `PSQ §5`); 3× informal `there` (L75, L106, L124); British `behaviour*` (4×).
