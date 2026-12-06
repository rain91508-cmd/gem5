# STE100 2nd-Round Audit Report 15/16 — `LSQv2_TestbenchInjection_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_TestbenchInjection_Spec.md` (197 lines, 9,146 words, 60,073 bytes — **45.3%** of full source; **67.9%** of source §0–§5; −174 words / −1.9% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_TestbenchInjection_Spec.md` (239 lines, 20,202 words, 137,641 bytes; §0–§5 = 13,479 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**CRITICAL FAIL — §0–§3 AND §4 #1–#5/#7 ARE CLEAN, BUT §4 #6 (SYSTEM MONITOR) AND §4 #8–#11 CONTAIN FIVE FABRICATED / SEMANTICALLY INVERTED SPECIFICATIONS (Requires Rewrite of §4 #6 System Monitor and §4 #8–#11 from Source).**

Commit `816795bd9d` cleanly closed all Round-1 mechanical notes **and** fixed the major F1 payload defect in §4 #6(i)/(ii):
- **Closed [Critical/F1]:** §4 #6(i)/(ii) (L172, L174) now specifies the exact frozen Block §3.1 pair (`StoreToDCacheReq`, `LoadToDCacheReq`, `LoadDCacheResp`), load-side `cflow_hint` intake-and-echo, and store-side `(idx, is_frag1)` tag echo.
- **Closed [Low]:** Removed `No per-file §9.2 section exists` (L17), fixed `the parent's §3.2 fan-out` → `Parent §3.2` (L115), and sharpened F15's de-dup pointer at L98 (`§4 #3` for `tlb_hint`).
- **Clean §0–§3, §4 #1–#5/#7, and §5:** Line-by-line semantic comparison confirms §0, §1 (RAR Release Injector), §2 (PMA Injection), §3 (all 7 stub/driver tables), §4 #1–#5 & #7, and §5 match `block_spec_cl/LSQv2_TestbenchInjection_Spec.md` faithfully (all 5 de-dup edits in `COVERAGE_LEDGER.md` L4836–4848, L4943–4970 lossless; zero `RULED`/`ADR`/dates/ruling tags/`.md`/links/semicolons/contractions; **768/769 sentences ≤ 25 words**).

However, the same synthesis-from-memory failure that produced F1 in §4 #6(i)/(ii) also affected **five adjacent items in §4 (#6 System-monitor, #8, #9, #10, #11)** that commit `816795bd9d` missed:

1. **§4 #9 Control plane (L186 vs. Source L175–L181) — All five API signatures & core semantics fabricated/inverted:**
   - Invents nonexistent Block §3.1 port **`ic_tlbi_inv(tid)`** (actual frozen port is **`tlbi_inv(tid)`**, Block §3.1).
   - Replaces **`translate_nack(tag)`** (returns a Nack to exercise W4a/PSQ §3.9 entry-driven re-issue) with fabricated **`translate_nack(tid, which)`** defined as *withholding `translate_result` for a scripted cycle count and delivering late answers* (a direct semantic inversion).
   - Replaces **`translate_fault(tag, FaultInfo)`** with fabricated **`translate_fault(tid, which)`** (dropping `tag` and `FaultInfo`).
   - Replaces **`respond_after(tag, data, delay_cycles)`** with fabricated **`respond_after(cycles)`** (*"default answer latency"*).
   - Replaces **`respond_bytes(tag, round → data)`** (per-round divergent data script for MergeBuffer re-write-mismatch) with fabricated **`respond_bytes(vaddr, bytes)`** (static per-VA bytes).
2. **§4 #6 System-monitor model (L180 vs. Source L172 (iv)) — Direct semantic inversion & omissions:**
   - Replaces Source's invalidation trigger (*"any overlapping write from another hart — or a same-hart intervening store"*) with a fabricated **`snoop_resp` (RAR release of §1) clears it**.
   - Collapses read-registers (`excl=1` `LoadToDCacheReq`) vs. write-checks (`excl=1` `StoreToDCacheReq`) into *"An `excl` beat sets the monitor"*, and drops overflow → fail, unsupported-range Normal Okay + async fault record, and SC consumption of the registration either way.
3. **§4 #8 Maintenance-action responder (L184 vs. Source L174) — Fabricated counter, nonexistent CBO forms & wrong citation:**
   - Fabricates **`maintenance_action_count`** (Source L174 & Twin §4 #4 L158 use **`cbo_action_count`**), a nonexistent **"non-addressed form"**, and a false **"exclusive beat"** claim (*"The cacheable drain consumes the exclusive beat and releases the credit"*).
   - Mis-cites **`Block §0 I5`** (`I5` is the `≤ 1 call/interface/cycle` rate discipline, not CBO commands), drops the core distinction (`cbo.clean/flush/inval` = no memory mutation; `cbo.zero` = real write of zero bytes to the line), and drops the **FENCE-vs-CBO never share a VSQ entry** assertion.
4. **§4 #10 Samplers (L188 vs. Source L182) — Missing `resp_frontier_sample` & Direct inversion of `bc_free_sq_sample`:**
   - **Omits `resp_frontier_sample`** (the 6th frontier sampler tracking PSQ §3.8's `resp_frontier`), listing only 5 frontier samplers despite Twin §4 #4 L163 explicitly declaring six.
   - **Directly inverts `bc_free_sq_sample`:** Drops `min(VSQ_free[tid], free_credits_global)` and falsely asserts *"The sample is the global-pool value: the free VSQ entry count. It is not a per-thread share"* (in Source L182, `free_credits_global` is global while **`VSQ_free[tid]` stays per-thread**).
5. **§4 #11 Store-buffer absorb completion (L190 vs. Source L184) — Drops back-pressure withhold obligation & inverts drain-free edge:**
   - Drops both mandatory responder obligations (**withhold absorb completion** for full-Sbuffer back-pressure testing, and **record absorb completions per beat**), replacing them with *"No further testbench action is needed"*.
   - Falsely states *"The drain free happens at the absorption edge"* (PSQ §3.5 frees slot + credit and fires `uop_drained` at **accept-completion**; Sbuffer absorb produces the response clearing `resp_pending`).

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Critical** | Fabricated/inverted APIs & semantics in §4 #9 (Authority) | 5 APIs | L186: `ic_tlbi_inv` (port is `tlbi_inv`), `translate_nack(tid, which)` inverted to delay, `translate_fault(tid, which)`, `respond_after(cycles)`, `respond_bytes(vaddr, bytes)` |
| **Critical** | Direct semantic inversions in §4 #6, #10, #11 (Authority) | 3 | L180 (monitor cleared by `snoop_resp` instead of overlapping/same-hart store); L188 (`bc_free_sq_sample` calls VSQ free count global, drops `min(VSQ_free[tid], free_credits_global)`); L190 (drain free at absorb edge, drops withhold & per-beat recording) |
| **Critical** | Fabrications & functional omissions in §4 #8, #10 (Req 4) | 2 | L184 (`maintenance_action_count`, nonexistent non-addressed CBO, false exclusive beat, drops `cbo.zero` vs. `clean/flush/inval` & FENCE-vs-CBO); L188 (omits 6th sampler `resp_frontier_sample`) |
| **High** | Broken / wrong cross-references | 4 sites | L184 `Block §0 I5` (rate invariant, not CBO); L114 `RAW §1.4` → `RAW §1.1` *(source-inherited)*; L82 `VectorLSQ §3.4` (`VectorLSQ` has no `§3.4`, *(source-inherited)*); L156 `The PSQ's §3.9` → `PSQ §3.9` |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 7 terms (~42×) | `commit` (13×), `drain` (9×), `squash` (8×), `fire` (5×), `retire` (4×), `absorb` (2×), `coalesce` (1×) |
| **Low** | Minor omission in §3 kind-split & ledger note | 2 | L89 omits strided-segment arm from kind-split bound (`Block §2.1`); `COVERAGE_LEDGER.md` L3632 wrongly claims twin uses `_SubBlock` naming |
| **Low** | ASD-STE100: Passive voice, tenses, >25w, walls & spelling | ~38 / 4 / 1 / 3 / 11 | 1 sentence > 25w (30w L126); 1× `would` (L132), 3× perfect; ~38 passives; ~68 unapproved words; 3 walls ≥250w (max 406w L83); 11 British spellings (`behaviour*` 10×); 2 `Parent W*` missing `§1.2b` (L80, L126) |

---

## Detailed Findings

### 1. [CRITICAL] Five Fabricated / Semantically Inverted Items in §4 (`#6` System Monitor and `#8`–`#11`)

#### 1a. §4 #9 Control Plane (Twin L186 vs. Source L175–L181)
| Control | Source L175–L181 (Authoritative) | Twin L186 Defect |
|---|---|---|
| `tlbi_inv` | Drives Block §3.1's frozen **`tlbi_inv(tid)`** (1/cycle); marks entries stale and starts walk | Invents nonexistent port **`ic_tlbi_inv(tid)`** |
| `translate_nack` | **`translate_nack(tag)`** — answers one outstanding `translate_req` with a **Nack** (exercises W4a / PSQ §3.9 re-issue) | Invents **`translate_nack(tid, which)`** and defines it as **withholding `translate_result` for a scripted cycle count and delivering late answers** |
| `translate_fault` | **`translate_fault(tag, FaultInfo)`** — answers with a `FaultInfo` fault | Invents **`translate_fault(tid, which)`** (drops `tag` and `FaultInfo`) |
| `respond_after` | **`respond_after(tag, data, delay_cycles)`** — schedules response for `tag` `delay_cycles` ahead | Invents **`respond_after(cycles)`** (*"sets the default answer latency"*) |
| `respond_bytes` | **`respond_bytes(tag, round → data)`** — opt-in per-round divergent data script for MergeBuffer re-write-mismatch hard error | Invents **`respond_bytes(vaddr, bytes)`** (VA-keyed static bytes instead of per-round script) |

#### 1b. §4 #6 System-Monitor Model (Twin L180 vs. Source L172 (iv))
- **Source L172 (iv):** Registers on an `excl=1` **read** (`LoadToDCacheReq`, NC LR); checks on an `excl=1` **write** (`StoreToDCacheReq`, NC SC); returns `exok` (`EXOK` pass vs. `Normal Okay` fail — write dropped, data still transferred). Overflow → fail; unsupported range → Normal Okay on read (LR completes as plain load + async fault record). **Invalidated by any overlapping write from another hart OR a same-hart intervening store.** Registration is consumed by the SC attempt either way (pass or fail).
- **Twin L180:** Writes *"An `excl` beat sets the monitor. A `snoop_resp` that the responder owns (the RAR release of §1) clears it. The next exclusive store beat answers `exok` only if the monitor is still set."* — invents `snoop_resp` clearing, blurs read vs. write, and drops same-hart intervening store, overflow, unsupported-range async fault, and SC consumption.

#### 1c. §4 #8 Maintenance-Action Responder (Twin L184 vs. Source L174)
- **Source L174:** Addressed CBO drain beat is a maintenance action, not a data write: `cbo.clean`/`cbo.flush`/`cbo.inval` record action + line (no memory mutation); `cbo.zero` writes zero bytes to the line. Counts **`cbo_action_count`** per type; tests assert a FENCE and a CBO never share a VSQ entry.
- **Twin L184:** Fabricates **`maintenance_action_count`** (contradicting Twin §4 #4 L158 `cbo_action_count`), fabricates a **"non-addressed form"** and **"exclusive beat"** (*"The cacheable drain consumes the exclusive beat"*), mis-cites **`Block §0 I5`**, drops the `cbo.zero` vs. `clean/flush/inval` semantics, and drops the FENCE-vs-CBO assertion.

#### 1d. §4 #10 Samplers (Twin L188 vs. Source L182)
- **Missing 6th sampler:** Twin L188 omits **`resp_frontier_sample`** completely, listing only 5 frontier samplers (`drain`, `visibility`, `data_ready`, `retire_ready`, `st_addr_ready_sample`), violating Twin's own §4 #4 L163 six-frontier requirement.
- **Direct inversion on `bc_free_sq_sample`:** Source L182 defines `bc_free_sq_entries[tid] = min(VSQ_free[tid], free_credits_global)` (global credit pool, **per-thread `VSQ_free[tid]`**). Twin L188 drops the formula and writes *"The sample is the global-pool value: the free VSQ entry count. It is not a per-thread share."*

#### 1e. §4 #11 Store-Buffer Absorb Completion (Twin L190 vs. Source L184)
- **Source L184:** Responder models the absorb step, **must be able to withhold absorb completion** (full store buffer back-pressure), and **must record absorb completions per beat**.
- **Twin L190:** Drops both requirements (*"No further testbench action is needed"*) and wrongly states *"The drain free happens at the absorption edge"* (conflating PSQ §3.5's accept-completion drain free with Sbuffer absorb response completion).

---

### 2. [HIGH] Cross-Reference Defects (4 sites)

1. **L184 (`§4 #8`):** `(Block §0 I5)` — `I5` is the `≤ 1 call/interface/cycle` rate discipline, not CBO commands.
2. **L114 (`§3` Redirect API):** `RAW §1.4` — `RAW §1.4` is `Combinational reads`; `squash_cancel` is **`RAW §1.1`** *(inherited from Source L120)*.
3. **L82 (`§3` Field derivation):** `independent of the VectorLSQ §2 and §3.4 formulas` — `VectorLSQ` has no `§3.4` *(inherited from Source L82's bare `§2/§3.4`)*.
4. **L156 (`§4 #3`):** `The PSQ's §3.9 deferred RAW fire` → **`PSQ §3.9`**.

---

### 3. [MEDIUM / LOW] Functional Coverage, STE100 Prose & Polish

- **Verified lossless sections (§0–§3, §4 #1–#5/#7, §5):**
  - All 6 active tables in §1–§3 match Source's active functional rows cleanly (dropped `Relationship to v1` in §1, deleted `occupy_credits(k)` in §3 capacity table per ADR 0058, and 6 `Covers` test-mapping rows in §3 per Q2/Req 3).
  - Subsection word retention: Header 44.6%, §0 56.0%, §1 79.5%, §2 101.2% (324w→328w), §3 78.3%, §4 58.6%, §5 210.3% (87w→183w); total §0–§5 = **9,146 / 13,479 words (67.9%)**.
  - Minor omission at **L89 (`§3` kind-split paragraph):** omits the **strided-segment** bound `(nf+1) × max(1, LMUL×EEW/SEW) ≤ 8` (Block §2.1).
  - Minor ledger inaccuracy (`COVERAGE_LEDGER.md` L3632): states *"the twin keeps the set's `_SubBlock` naming"* — actual filename is `LSQv2_TestbenchInjection_Spec.md` (no `_SubBlock`). Ledger L3805–3811 also marks §4 #6 System-monitor and #8–#11 as `CARRIED` without flagging the fabrications.
- **Dictionary POS drift (7 terms, ~42×):** `commit` (13×), `drain` (9×), `squash` (8×), `fire` (5×), `retire` (4×), `absorb` (2×), `coalesce` (1×).
- **STE100 polish:** Only **1 sentence > 25w** (L126, 30w), **4 non-simple tenses** (1× `would` L132, 3× perfect L123 ×2, L156), **~38 genuine passives**, **~68 unapproved STE words** (`exists`/`exist` 37×, `therefore` 7×, `whose`/`regardless` 5×), **11 British spellings** (`behaviour*` 10×, `initialisation` 1×), **2 `Parent W*` anchors missing `§1.2b`** (L80 `Parent W31`, L126 `Parent W46`), and **3 blocks ≥ 250w** (L83 406w, L115 370w, L39 283w).
