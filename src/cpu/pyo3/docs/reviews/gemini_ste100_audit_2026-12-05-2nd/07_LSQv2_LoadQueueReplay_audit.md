# STE100 2nd-Round Audit Report 07/16 — `LSQv2_LoadQueueReplay_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_LoadQueueReplay_SubBlock_Spec.md` (299 lines, 16,169 words, 103,919 bytes — **42.9%** of full source; **54.4%** of source §0–§5; −434 words / −2.6% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md` (350 lines, 37,659 words, 243,982 bytes; §0–§5 = 29,735 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**CRITICAL FAIL — WIDESPREAD FABRICATIONS, SEMANTIC INVERSIONS & CORRUPTED INTERFACES/PIPELINES (Requires Immediate Rewrite of §1.1, §3.3, §3.5, §3.9, and §4).**

Although commit `816795bd9d` closed the Round-1 mechanical findings (`MergeBuffer §3.6`/`W36` removed, `Block §2.4a` qualified, `— STE100 Twin` title stripped, `formerly` removed, `DTLBPorts`/`DependentBroadcastWidth` restored, and `tlbi_inv` `(va_list, inv_all)` removed), a deep line-by-line semantic diff against `block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md` uncovered **six Critical fabrication / semantic-inversion / contract-breaking defects** across the core of the spec:

1. **§3.3 Commit gate (L181) — Contradicts Block §5.1 on `memoryPbmtNc` & drops NC LR exception:** Lists **`memoryPbmtNc`** (`b001`, plain NC, where `bit2 ∨ bit1 = 0`) as a diverted side-effecting IO/device class (directly contradicting `side_effect = bit2 ∨ bit1` and Source L179), writes a garbled sentence about nonexistent *"NC cacheable-Pbmt entries"*, and omits the normative rule that **NC LR entries wait on `committed` alone (no `drain` term)**.
2. **§3.3 Banked selection & stale-class age key (L179, L185) — Wrong key (`uop.rob_idx` instead of `lq_idx`) + fabricated width `RobIdW`:** Replaces Source L179's **`lq_idx`** (`LQIdW`, against `ld_wb_ptr`) age key with **`uop.rob_idx`** and invents `(rob_idx − candidate) mod 2^(RobIdW+2) > 2^(RobIdW+1)`. Sibling vector uops share one `rob_idx`, breaking total order within a bank.
3. **§3.9 LRQ-full breaker (L259–L279) — Completely fabricated detection, victim selection & payload:** Replaces Source L241's two-class stalled-thread breaker (Class 1: IO/device not at ROB head; Class 2: oldest blocking waiter not at ROB head, selecting by smallest `lq_idx` and **explicitly sparing the ROB head**) with five invented classes — including *"head-blocked"* and *"gated-head"* that kill the ROB head, an *"echo-wait"* class with false claims about responses not landing, victim selection by `uop.rob_idx` with no IO/device-first priority, and fabricated payload `violation_signal(kind=breaker, tid, rob_idx, lq_idx)` instead of `violation_signal(kind=breaker, rob_idx, sre_id)`.
4. **§4 Intra-pass order & Selection visibility (L287–L289) — Inverted pipeline stages & reversed visibility rule:** Scrambles Source L261's intra-pass order (moves `generation_alloc` from step `(5)` to `(1)`, moves `squash_cancel` from step `(1)` to `(5)` *after* selection, moves `write_resolved_addr` from step `(0)` to `(3)`, omits `replay_kill`), and directly reverses Source L263's general selection-visibility rule by stating that same-pass TLBI marks and fates are selectable in the **same** pass instead of the **next** pass.
5. **§1.1 CalleeIfcCL signatures (L47–L58) — 6 distorted ports, Block I5 violated & `replay_kill` fabricated:** Flattens 5 `1 call` vec-form ports (`enqueue`, `write_resolved_addr`, `dcache_echo_issued`, `dcache_echo_landed`, `tlb_echo_issued`) into multi-call single-entry ports (violating Block I5); fabricates `rob_idx, flush_kind, …` on `squash_cancel`; omits `tid, cause, block_ref` from `generation_alloc`; and completely fabricates `replay_kill` as `(tid, lrq_idx)` (Source is `(tid, lq_idx)` on Parent W34 for the AMO load half).
6. **§3.5 Squash / kill (L195–L211) — Fabricated predicate `is_after_incl`, erased `replay_kill` & vacuous `lq_free_edge`, self-contradictions:** Invents `is_after_incl(..., include_inst)` (Source L193 uses `is_not_before(uop.lq_idx, lq_snap)` in **both** arms); erases `replay_kill(tid, lq_idx)` (redefining "Replay-free kill" as a never-issued entry); drops vacuous `lq_free_edge` delivery on squash and the same-pass scan rule; and contains two internal self-contradictions (L203 landing pass vs. pass after; L207 every free vs. last free).

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Critical** | Direct semantic inversions vs. source (Authority) | 5 | L181 (`memoryPbmtNc` in IO/device class + NC LR drain gate); L179/L185 (`uop.rob_idx`/`RobIdW` vs. `lq_idx`); L261–275 (breaker kills ROB head / wrong classes); L287–288 (inverted §4 order + same-pass selection visibility); L195/L209 (`is_after_incl` vs. `is_not_before` in both arms) |
| **Critical** | Fabricated mechanisms, payloads & constants (Authority) | 5 areas | §1.1 (6 distorted port signatures; `replay_kill(tid, lrq_idx)` fabricated; `flush_kind`); §3.9 (5 invented breaker classes + fabricated `violation_signal` tuple); §3.5 (`is_after_incl`, fabricated `replay-free kill` definition); §4 (`Replay-free ordering` replaced) |
| **Critical** | Major functional omissions (Req 4) | 4 | NC LR commit-only gate (L181); AMO load-half `replay_kill(tid, lq_idx)` (L52, L205); vacuous `lq_free_edge` + same-pass scan (L207); §3.5 5-row table & §4 13-row latency table still dropped (Checklist #4) |
| **High** | Broken mixed external+self cross-references (new) | 3 | `LoadUnit §1.1, §1.4` (L85, L135, L231 — `LoadUnit` has no `§1.4`; `§1.4` is LRQ's own section) |
| **High** | Newly introduced semicolon in prose (Checklist #3) | 1 | L133 (`§1.1's generation_alloc; the partial-accept rule is §3.8's` — introduced by de-dup pass) |
| **Medium** | Non-registry short name & internal contradictions | 1 + 2 | `StoreSet §3` (L171 → `StoreSetCL §3`); L203 (frees in pass after vs. landing pass); L207 (every free vs. last free delivers `lq_free_edge`) |
| **Medium** | Concision & monolithic blocks (Rule 6.2) | 12 blocks ≥250w | 16,169w (54.4% of §0–§5); max 484w (L133), 471w (L83 cell), 378w (L181), 374w (L177), 352w (L127) |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 8 terms (~82×) | `squash` (32×), `latch` (15×), `retire` (9×), `commit` (7×), `fire` (7×), `drain` (6×), `park` (4×), `coalesce` (2×) |
| **Medium** | ASD-STE100: Tenses, passive, >25w & unapproved words | 28 / ~80+ / 14 / ~195+ | 17× `would`, 11× perfect; ~80+ passives; 14 sentences > 25w (max 33w); `exists` (71×), `therefore` (51×), `whose` (24×) |
| **Low** | Residual history wording & informal `there` | 4 + 1 | `retired` (L68 ×3, L159); informal `lives there` (L67) |

---

## Detailed Findings

### 1. [CRITICAL] Six Fabrication, Semantic-Inversion & Contract-Breaking Defects

#### 1a. §3.3 Commit Gate (`memoryPbmtNc` & NC LR Exception — Twin L181 vs. Source L179)
- **Defect 1 (Contradicts `side_effect = bit2 ∨ bit1` & Block §5.1):**
  - Twin L181: `The first class is the NC/IO entries diverted at s1. Their memory_type is one of devicePbmtNc, deviceIo, memoryPbmtNc, memoryPbmtIo. The side_effect fold is bit2 ∨ bit1 of §2's stored memory_type.` Followed by: `NC cacheable-Pbmt entries are never diverted. memoryPbmtNc is the NC class, not a cacheable class.`
  - Per Block §5.1, `memoryPbmtNc` is `b001` (`bit2 = 0, bit1 = 0`), so `side_effect = 0`. Source L179 states explicitly: *"plain NC (`b001`) reads `side_effect = 0` and does not wait."* Only the 3 side-effecting codes (`devicePbmtNc`, `deviceIo`, `memoryPbmtIo`) are diverted as the IO/device class.
- **Defect 2 (Omitted NC LR no-drain-term exception):**
  - Source L179: *"An NC LR entry (discriminator `is_lr ∧ ¬isCacheable(uop.memory_type)`) is gated by the commit mark ALONE — no drain term; its gate is the commit gate of LoadUnit §3.9."*
  - Twin L181 drops this exception and states `For a gated entry the drain frontier must ALSO have passed its sq_snap... Both terms must hold`, erroneously applying the drain wait to NC LRs.
- **Fix:** Correct the IO/device enumeration to the three `bit2 ∨ bit1` codes (`devicePbmtNc`, `deviceIo`, `memoryPbmtIo`), clarify that plain NC (`memoryPbmtNc`, `b001`) is never diverted, and restore the NC LR commit-mark-only rule.

#### 1b. §3.3 Banked Selection & Stale-Class Age Key (Twin L179, L185 vs. Source L179)
- **Source L179:** Within each thread's partition of each bank (both normal and stale classes), the winner is the candidate with the **smallest `lq_idx`** under Block §0's age law against `ld_wb_ptr` (`LQIdW`).
- **Twin L179 & L185:** Replaces `lq_idx` with **`uop.rob_idx`** and fabricates a nonexistent width symbol **`RobIdW`**: `(rob_idx − candidate) mod 2^(RobIdW+2) > 2^(RobIdW+1)`. Because sibling vector uops share one `rob_idx`, `uop.rob_idx` does not even define a unique oldest candidate per thread.
- **Fix:** Restore `lq_idx` (`LQIdW`, against `ld_wb_ptr`, Block §0) at both L179 and L185 and remove the fabricated `RobIdW` formula.

#### 1c. §3.9 LRQ-Full Breaker (Twin L259–L279 vs. Source L241)
- **Source L241:**
  - Detection applies only to **stalled threads** (threads whose generation is held by `free_count == 0`) with multi-stalled rotation (`breaker_last_victim`).
  - **Class 1 (IO/device):** `(i)` `free_count == 0`, `(ii)` an IO/device cflow (`side_effect = bit2 ∨ bit1`) owned by the stalled thread, `(iii)` that thread's oldest IO/device load is **NOT at the ROB head** (head is explicitly spared).
  - **Class 2 (Extended blocking waiter, only if thread owns no squashable IO/device load):** `(i)` `free_count == 0`, `(ii′)` a cflow owned by that thread with `blocking` set (any of the 8 blocking causes — explicitly **not** `C_DM`), `(iii′)` its oldest such waiter is **NOT at the ROB head**.
  - **Victim selection:** Stalled thread's own oldest IO/device load first, else oldest blocking waiter, by **smallest `lq_idx`**, skipping ROB-head entries (never another thread's load).
  - **Invocation:** `violation_signal(kind=breaker, rob_idx, sre_id)` (W8 sticky+ack, `include_inst = True`, non-training for StoreSet, exempt from violation class-pending).
- **Twin L259–L279:** Fabricates five unrelated classes (*"(i) full-and-stalled"*, *"(ii) head-blocked"*, *"(iii) cross-thread"*, *"(ii′) gated-head"*, *"(iii′) echo-wait"* — falsely targeting the ROB head and claiming echo responses cannot land), selects victim by smallest `uop.rob_idx` with no IO/device priority and no stalled-thread filter, and fabricates `violation_signal(kind=breaker, tid, rob_idx, lq_idx)`.
- **Fix:** Rewrite §3.9 completely from Source L239–L241.

#### 1d. §4 Intra-Pass Order, Selection Visibility & Dropped Tables (Twin L283–L290 vs. Source L245–L267)
- **Inverted intra-pass order (Twin L287 vs. Source L261):**
  - Source order: `(0)` echoes + `write_resolved_addr` + `C_TM` pulse + `mdp_wakeup` → `(1)` `pending_squash_cancel` + `replay_kill` frees → `(2)` s3 `enqueue` fates → `(3)` blocking evaluation → `(3a)` `tlbi_inv` stale marks → `(4)` selection (`reissue_out`) → `(5)` `generation_alloc` (birth) → `(6)` `@update_ff` (with step-(1) and step-(2) frees OR-combined into one LQSupport `free` call).
  - Twin order puts `(1) generation_alloc` before selection, moves `write_resolved_addr` from `(0)` to `(3)`, moves `squash_cancel` from `(1)` to `(5)` *after* selection, omits `replay_kill` and blocking evaluation, and appends a fabricated `(6) breaker` step.
- **Reversed selection-visibility rule (Twin L287–L288 vs. Source L263):**
  - Source L263: No event landing in a pass that flips an entry *toward* candidacy (s1 landing, `C_TM` pulse, `mdp_wakeup`, `tlbi_inv` mark, `enqueue` fate) makes the entry a candidate at that pass's step `(4)` — first candidacy is the **next** pass.
  - Twin L287–L288 states the opposite: *"Fates of this pass are selectable only if the fate left the entry unblocked... Marks of this pass admit their entries to the stale class in this same pass... Two exceptions stand. The step-(0) head-of-pass events and the step-(3a) marks are visible to the same pass's later steps."*
- **Replaced Replay-free ordering (Twin L289 vs. Source L265):** Drops Source's PSQ-side replay-free ordering and IQ lazy squash check at LoadUnit s0.
- **Unfixed Round-1 [High] — Dropped / replaced tables (Checklist #4):** §3.5's 5-row kill-window field-state table (Source L209–L215) is still missing, and §4's 13-row operation latency table (Source L245–L259) is still replaced by a 6-row `Aspect` table.
- **Fix:** Restore Source §4's 13-row latency table, exact intra-pass order, selection-visibility rule, replay-free ordering, and layer mapping verbatim in STE; restore Source §3.5's 5-row field-state table.

#### 1e. §1.1 CalleeIfcCL Payload & Bound Distortions (Twin L47–L58 vs. Source L43–L55)
| Port | Source Payload & Bound | Twin Distortion |
|---|---|---|
| `enqueue` (L47) | `(tid, reqs: [(tid, lrq_idx, cflow, cause, block_ref, tlb_hint_id?)] ≤ LoadPorts)`, **1 call** | Flattened to single-entry `(tid, lrq_idx, is_replay, need_rep, cause, block_ref, tlb_hint_id)`, `≤ LoadPorts` (violates Block I5; adds `is_replay`/`need_rep` to wire tuple; drops `cflow`) |
| `generation_alloc` (L48) | `(tid, cflows: [(tid, cflow, uop, cause, block_ref, resolved_addr, mb_link?, cluster_id, iq_local_id)] ≤ MaxFlowNum)` | Drops `tid`, `cause`, `block_ref` from element tuple |
| `write_resolved_addr` (L50) | `(tid, resolved_addr_writes: [(tid, lrq_idx, resolved_addr, memory_type)] ≤ LoadPorts)`, **1 call** | Flattened to single-entry `(tid, lrq_idx, line_paddr, memory_type, tail_paddr?)`, `≤ LoadPorts` (violates Block I5; breaks `resolved_addr` struct) |
| `squash_cancel` (L51) | `(tid, lq_snap, include_inst)` | Fabricates `rob_idx, flush_kind, …` |
| `replay_kill` (L52) | `(tid, lq_idx)`, **1 call**, Parent §3.7 handler W34 (AMO load-half free at store replay-free) | Fabricates `(tid, lrq_idx)`, `≤ LoadPorts`, *"pass that the LoadUnit drops outside a squash"* |
| `dcache_echo_issued`, `dcache_echo_landed`, `tlb_echo_issued` (L56–L58) | Vec-form `1 call` (`(tid, issued/landed: [(tid, lrq_idx)] ≤ LoadPorts)`) | Flattened to single-entry `(tid, lrq_idx)`, `≤ LoadPorts` (violates Block I5; note `tlb_echo_landed` at L59 was fixed to vec-form in commit `816795bd9d`, leaving these 3 inconsistent) |

#### 1f. §3.5 Squash / Kill (Twin L195–L211 vs. Source L193–L207)
- **Fabricated predicate & wrong `include_inst` semantics (L195, L209):** Invents `is_after_incl(entries[i].uop.lq_idx, lq_snap, include_inst)` and treats `include_inst` as part of LRQ's comparison. Source L193 uses **`is_not_before(uop.lq_idx, lq_snap)`** in **both** arms (`include_inst` selected the start at Commit §3.7 emission, not the comparison).
- **Erased `replay_kill(tid, lq_idx)` (Source L201):** Twin L205 hijacks the heading **Replay-free kill** to describe a never-issued killed entry (`¬scheduled ∧ ¬pass_in_flight`), completely dropping the W34 AMO load-half `replay_kill` path.
- **Dropped vacuous `lq_free_edge` delivery & same-pass scan (Source L193, L203):** Drops vacuous `lq_free_edge(lq_idx)` delivery for flushed `lq_idx`s with no allocated entry and drops the same-pass scan rule (no counter).
- **Two internal self-contradictions:**
  - **L203:** *"A marked-and-drained entry therefore frees in the pass after its last echo lands."* followed two sentences later by *"§4's order therefore makes the free land in the landing pass itself."*
  - **L207:** *"Every free of an entry delivers the condition `lq_free_edge(entries[i].uop.lq_idx)`."* followed two sentences later by *"The last of a uop's entries to free delivers the condition for that uop's `lq_idx`."*

---

### 2. [HIGH] Broken Cross-References & Newly Introduced Semicolon

1. **3 broken mixed external+self references (`LoadUnit §1.1, §1.4` — L85, L135, L231):**
   - `LoadUnit` has no `§1.4` (its §1 ends at `§1.3`). `§1.4` is LRQ's own `CallerIfcCL Outputs` section. Reorder as `(§1.4, LoadUnit §1.1)`.
   - *(Note: L181's `LoadUnit §3.2 #6/§3.10` is valid in LoadUnit, though slash-chaining parses awkwardly; write `LoadUnit §3.2 #6, §3.10`.)*
2. **1 newly introduced semicolon (L133, §3.1):**
   - `The LRQ partially accepts the set (§1.1's generation_alloc; the partial-accept rule is §3.8's).` — introduced during the de-dup pass. Replace `;` with `,` or split into two sentences.
3. **1 non-registry short name (L171, §3.2):**
   - `StoreSet §3` → **`StoreSetCL §3`**.

---

### 3. [MEDIUM] Concision, Dictionary POS & STE100 Prose Debt

- **Concision & paragraph walls (Rule 6.2):** Overall compression is good (16,169w, 54.4% of source §0–§5), but **12 monolithic blocks ≥ 250w** remain (L133 484w, L83 471w cell, L181 378w, L177 374w, L127 352w, L144 340w, L287 327w cell, L171 322w, L185 313w, L199 311w, L114 297w cell, L100 279w cell).
- **Dictionary POS drift (8 verb-only terms used as nouns, ~82×):** `squash` (32×), `latch` (15×), `retire` (9×), `commit` (7×), `fire` (7×), `drain` (6×), `park` (4×), `coalesce` (2×).
- **ASD-STE100 prose debt:** 14 sentences > 25w (max 33w at L83), 28 non-simple tenses (17× `would`, 11× perfect), ~80+ genuine passives, ~195+ unapproved STE words (`exists`/`exist` 71×, `therefore` 51×, `whose` 24×, `still` 19×, `cannot` 18×, `already` 14×). Zero British spelling hits.
- **Residual history / informal wording (Low):** `retired` (L68 ×3, L159), informal `lives there` (L67).
