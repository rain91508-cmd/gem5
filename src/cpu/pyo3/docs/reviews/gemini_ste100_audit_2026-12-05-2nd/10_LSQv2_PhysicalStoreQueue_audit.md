# STE100 2nd-Round Audit Report 10/16 — `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`

- **Audit date:** 2026-12-05 (2nd round, post commit `816795bd9d`: Q3 correction, Gemini fix batch, de-dup pass, re-audit fix batch)
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (375 lines, 15,154 words, 95,824 bytes — **25.0%** of full source; **31.6%** of source §0–§5; −583 words / −3.7% vs. round 1)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (524 lines, 60,515 words, 391,240 bytes; §0–§5 = 47,987 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (151 terms), `COVERAGE_LEDGER.md`, and ASD-STE100 Issue 9 rules
- **Tooling note:** `/home/muse/gem5/.claude/skills/asd-ste100` (`.trae/skills/asd-ste100`) is an uninitialized git submodule on `phx10-muse`, so all mechanical and semantic audits were executed directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**CRITICAL FAIL — OVER-COMPRESSION INTRODUCED AT LEAST 14 SEMANTIC INVERSIONS, FABRICATIONS & SELF-CONTRADICTIONS ACROSS §2, §3.0–§3.5, §3.8, AND §4 (Requires Immediate Rewrite from Source).**

Although `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (PSQ) looked exemplary on surface metrics in Round 1 (25.0% compression, zero semicolons/contractions, zero `RULED`/`ADR`/dates, and the 4 Round-1 `struck`/`former` phrases cleaned in commit `816795bd9d`), a deep line-by-line semantic diff against `block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` revealed that its aggressive 68%-reduction rewrite of §2–§4 introduced **six Critical families of direct semantic inversions, fabrications, and internal self-contradictions**:

1. **§2 & §3.0 `eorn` (L122, L178) — Fabricated per-key counter:** Turns the single global scalar over-reserve cap counter `eorn` (`0 ≤ eorn ≤ IORN`) into a fabricated per-key array **`eorn[(tid, vsq_id)]`** (*"per-key over-reserve count"*), breaking the global threshold equation `outstanding ≤ PSQSize + eorn ⟺ free_credits ≥ IORN − eorn`.
2. **§2 State Table & Field Semantics (L100, L131, L133, L186) — 3 Direct Semantic Inversions + Set-Wide I20 Violation:**
   - **`data` park-reuse tenancy inverted (L131):** Claims *"When the entry is later allocated by `write_addr` as a real cflow entry, **the element set overwrites the parked data**"* — directly contradicting Source L139 AND Twin's own §0 L34 (*"A park-reused entry keeps its parked bytes and takes no element-set write"*).
   - **`fault_priv` wrong writer (L133):** Claims `fault_priv` is set by *"The drain's response consumption (§3.5)"* instead of Source L141's **`write_addr` (the slot's `priv`)** at STA translation.
   - **`sta_done` self-contradiction & wrong set-edge (L100, L186):** L100 claims `sta_done` *"is set by §3.0's zero-participation arm"* (directly contradicting Source L341, Block §0, VSQ §3.2 #1b, AND Twin's own §3.0 L166 *"sets neither `sta_done` nor `link_head`"* and §3.8 L303 `executed ∧ ¬sta_done`), and L100/L186 moves `sta_done`'s set edge from the allocation-beginning/marked call to *"when the arrival count reaches the latched cflow count"*.
   - **Violates Block §0 I20 column-head convention (L115, L126, L136):** Splits `Set / cleared by` into banned `| Set by | Cleared / freed by |` and drops the `Reset` column on all three §2 tables.
3. **§3.8 Ordering Frontiers & Commit Pointer (L296–L305) — 5 Direct Inversions / Gutted Formulas:**
   - **`data_ready` (L300):** Inverts **both** the settled escape (*"an entry whose **check settled** reads ready"* instead of drained/freed/deallocated leaving the candidate set) AND the TLBI staleness rule (*"A stale entry's data counts as not fully arrived until its re-issue lands"* — Source L337 states the exact opposite: `mark_stale` clears neither `addr_arrived_cnt` nor `dataValid`, so `data_ready` stays true through TLBI staleness!).
   - **`psq_cmt_ptr` (L305):** Fabricates a hold on **STD data arrival** (*"and an entry whose data has not arrived"* — directly contradicting Source L345, Block §0, and VSQ §2, where `psq_cmt_ptr` is the full-residency fold and NEVER waits for STD data), while dropping replay-limbo and partial-run holds.
   - **`st_addr_ready` (L296):** Gutted to *"The fold reads `sta_done` directly"* — dropping `addr_arrived_cnt == psLsElem_latched`, PSQ-residency, `¬stale/Nacked`, drained escape, and the barrier hold (`barrier_processed`).
   - **`visibility` (L299):** Weakened to *"its address is registered with the RAW checker"* instead of **RAW check complete** (skipping the 3-cycle RAW P0–P3 latency window) and drops the FENCE `resp_frontier` barrier term.
   - **`resp_frontier` (L301):** Claims `resp_pending` is read *"over the outstanding-beat table"* instead of the VSQ entry bit.
4. **§3.5 Drain Engine (L250, L254, L266) — 3 Direct Semantic Inversions:**
   - **Sbuffer-absorb response timing inverted (L266):** Claims *"a response for an absorbed beat arrives when the Sbuffer **relays** the beat, **not at the absorb**"* — exact opposite of Source L297 (ADR 0045: response arrives at **Sbuffer absorb**; Sbuffer drain writes are fire-and-forget with no response).
   - **Settled-outcome guard fabricated (L254):** Rewrites Source L277's `cflow-resident` withholding of `set_can_wb` (for Nacked/stale cflows) into an invented drain-time RAW-violation check reading `raw_check_settled`.
   - **Cursor follow-validation inverted (L250):** Turns Source L273's legal post-pop recycle stop (*"treats mismatch as end-of-list and stops; restarts from `link_head` to revisit deferred nodes"*) into a hard raise (*"A `link_next` that names an unallocated entry raises"*).
5. **§3.1 Cross-Line Order, §3.3 Forwarding Blocker Priority & §3.4 `has_exception` Mark (L188, L225, L236) — 3 Direct Contradictions:**
   - **§3.1 L188:** Claims *"The high line's call lands first and becomes the chain head. The low line's call lands second. The chain therefore runs from the high line to the low line."* — impossible under prepend (Source L215: low line arrives first, high line arrives second and prepends as head).
   - **§3.3 L225:** Arm (a) says *"A blocker is present in the window → `cbo_blocked`"* instead of Source L240–241's **youngest** match is a blocker (a younger supplier ahead of an older CBO must forward!); also drops `cbo_zero` from arm (b)'s `hit` condition.
   - **§3.4 L236:** Claims *"`canWB` is set regardless of `has_exception`. A faulting uop's entries are marked like any other's."* — directly contradicting Twin's own §3.9 L315 (*"The uop never commits, and `canWB` is never set for it"*) and Block §0 / VSQ §3.2 #1b.
6. **§4 Intra-Pass Order (L349–L361) — Scrambled Causal Order & Missing Core Steps:**
   - Places `replay search` (step 5) **before** `write_addr`/`write_data` (steps 6–7 — even though failed `write_addr` / Nacked park triggers the search!), places `frontiers fold` (step 4) before allocations/writes, places `responses consumed` (step 10) after `frees` (step 2) and `drain issues` (step 8), **completely omits `set_can_wb` and `forward_query`**, and drops the step-(3) `mark_stale` vs. step-(6) `set_can_wb` composition rule.

---

## Findings Summary

| Severity | Category | Count | Key Locations / Examples |
|---|---|---:|---|
| **Critical** | Direct semantic inversions vs. source (Authority) | 11 | L131 (`data` park reuse overwrites parked data), L133 (`fault_priv` writer), L100/L186 (`sta_done` zero-part & timing), L188 (cross-line arrival order), L225 (forwarding blocker priority), L236 (`canWB` on faulting uop), L250 (cursor raise on recycled `link_next`), L254 (settled-outcome guard), L266 (Sbuffer absorb vs. relay response), L300 (`data_ready` settle & TLBI staleness), L305 (`psq_cmt_ptr` data hold) |
| **Critical** | Fabricated state, mechanisms & pipeline order | 4 | L122/L178 (`eorn[(tid, vsq_id)]` per-key), L254 (invented RAW-violation drain guard), L301 (`resp_pending` on outstanding-beat table), L349–361 (scrambled §4 order omitting `set_can_wb`/`forward_query`) |
| **Critical** | Gutted normative frontier formulas (Req 4) | 2 | L296 (`st_addr_ready` drops stale/Nack, arrival count, drained, barrier), L299 (`visibility` drops RAW check-complete & FENCE `resp_frontier`) |
| **High** | Violates Block §0 I20 column-head convention | 3 tables | L115, L126, L136 use banned `| Set by | Cleared / freed by |` and drop `Reset` column (must use `Set / cleared by`) |
| **High** | Broken mixed external+self cross-reference (new) | 1 | L73: `(Block §6.7, §3.9)` — `Block` has no `§3.9`; reorder to `(§3.9, Block §6.7)` |
| **Medium** | Dictionary POS drift — verb used as noun (Q1) | 11 terms (~119×) | `drain` (34×), `fire` (22×), `commit` (15×), `park` (15×), `retire` (12×), `squash` (7×), `grant` (6×), `latch`/`NACK` (3×), `absorb`/`coalesce` (1×) |
| **Medium** | ASD-STE100: Passive voice, >25w sents & tenses | ~110 / 14 / 25 | 14 sentences > 25w (max 58w L56, 56w L117), 6× `would`, 19× perfect, ~110 genuine passives, ~99 unapproved STE words |
| **Low** | Monolithic walls, residual `deleted` & British spelling | 6 + 1 + 1 | 6 blocks ≥ 250w (max 463w L190, 414w L55 cell); L276 (`deleted forms`); L41 (`Behaviour`) |

---

## Detailed Findings

### 1. [CRITICAL] Six Families of Semantic Inversions, Fabrications & Self-Contradictions

#### 1a. `eorn` Fabricated as Per-Key Array (Twin L122, L178 vs. Source L124, L187–203)
- **Source L124 & L187–203 (and Block §2.2):** `eorn` is a **single global scalar cap counter** beside `free_credits` (`0 ≤ eorn ≤ IORN`, initialized to `IORN = ORBSize`, debited on retreat/empty-search, incremented by accept-pop up to `IORN`, reset to `IORN` on `sq_empty`).
- **Twin L122 & L178:** Writes `eorn[(tid, vsq_id)] is the per-key over-reserve count` and `The excess is the over-reserve, counted per key by eorn[(tid, vsq_id)]`, which is incompatible with the global cap formula `outstanding ≤ PSQSize + eorn ⟺ free_credits ≥ IORN − eorn`.
- **Fix:** Restore `eorn` as a single global scalar cap counter in §2 and §3.0.

#### 1b. Three Direct Inversions in §2 (`data`, `fault_priv`, `sta_done`)
1. **`data` park-reuse tenancy inverted (Twin L131 vs. Source L139 & Twin §0 L34):**
   - **Source L139:** *"a park-reused entry's buffer already holds parked data (`dataValid` on reuse), so the address-ready → data-ready tenancy is inverted — `write_addr` writes **no** element set into it (§3.1), and no routing reads its set (its STD already happened)."*
   - **Twin L131:** *"When the entry is later allocated by `write_addr` as a real cflow entry, **the element set overwrites the parked data**. The parked data's consumer is the STD path, which reads it before the allocation (§3.2)."* (Directly contradicts Source L139 and Twin §0 L34.)
2. **`fault_priv` wrong writer (Twin L133 vs. Source L141):**
   - **Source L141:** Set by **`write_addr` (the slot's `priv`)** at STA translation; carried into the outstanding-beat record at drain issue so a faulted completion after the slot pops can emit its async fault record.
   - **Twin L133:** Lists `Set by: The drain's response consumption (§3.5)` — wrong stage and wrong direction.
3. **`sta_done` self-contradiction & wrong set-edge (Twin L100, L186 vs. Source L97, L341, L373 & Twin L166, L303):**
   - **Source L97, L341, L373:** `sta_done` is set at the **allocation-beginning** `write_addr` call (batched) or **marked** call (streaming) — so `sta_done` precedes full residency (while `addr_arrived_cnt == psLsElem_latched` tracks full arrival) — and is **never set** for a zero-participation uop.
   - **Twin L100:** Claims `It is set by §3.0's zero-participation arm for a uop that never arrives` (contradicting Twin L166 *"sets neither `sta_done` nor `link_head`"* and Twin L303 `executed ∧ ¬sta_done`), and Twin L100/L186 moves the set edge to *"when the arrival count reaches the latched cflow count"*.

#### 1c. Five Direct Inversions / Gutted Definitions in §3.8 (`st_addr_ready`, `visibility`, `data_ready`, `resp_frontier`, `psq_cmt_ptr`)
| Frontier | Source PSQ §3.8 (Authoritative) | Twin PSQ §3.8 Defect |
|---|---|---|
| `st_addr_ready` (L296) | `sta_done ∧ addr_arrived_cnt == psLsElem_latched ∧ all arrived cflows PSQ-resident ∧ none stale/Nacked, or drained` + barrier hold until `barrier_processed` (L332) | Gutted to *"The fold reads `sta_done` directly"* — drops arrival-count, PSQ residency, `¬stale/Nacked`, drained escape, and barrier hold |
| `visibility` (L299) | Every cflow PSQ-resident (`¬stale/Nacked/limbo`) **AND RAW check complete** (or vacuous `has_exception`), or `drained` + barrier hold (incl. FENCE `resp_frontier`) (L335) | Weakened to *"its address is registered with the RAW checker"* (loses 3-cycle RAW P0–P3 settle window!) and omits FENCE `resp_frontier` |
| `data_ready` (L300) | Settled escape = **drained/freed/deallocated** leaves candidate set; **stays TRUE through a §3.9 TLBI stale mark** (`mark_stale` clears neither `addr_arrived_cnt` nor `dataValid`) (L337) | Inverts **both**: claims settled escape is *"whose check settled"*, AND claims *"A stale entry's data counts as not fully arrived until its re-issue lands"* |
| `resp_frontier` (L301) | Oldest VSQ id per thread with **VSQ entry bit `resp_pending`** set (L339) | Claims *"reads `resp_pending` over the outstanding-beat table"* |
| `psq_cmt_ptr` (L305) | Full-residency fold: holds on pre-STA, stale/Nacked, replay-limbo, partial runs — **NEVER** on STD data arrival (L345) | Fabricates *"and an entry whose data has not arrived"* hold; omits replay-limbo and partial runs |

#### 1d. Three Direct Inversions in §3.5 Drain Engine (Twin L250, L254, L266 vs. Source L273, L277, L297)
1. **Sbuffer-absorb response timing inverted (L266 vs. Source L297):** Source L297 (ADR 0045) specifies responses for cacheable stores arrive at **Sbuffer absorb** (`accept + 1 FIFO transit`), clearing the outstanding-beat table and advancing `resp_frontier` at absorb (Sbuffer drain writes produce no response). Twin L266 asserts the exact opposite: *"a response for an absorbed beat arrives when the Sbuffer relays the beat, not at the absorb."*
2. **Settled-outcome guard fabricated (L254 vs. Source L277):** Source L277 defines the settled-outcome guard as `cflow-resident` withholding `set_can_wb` while any cflow is Nacked/stale. Twin L254 invents a drain-time RAW-violation check reading `raw_check_settled`.
3. **Cursor follow-validation inverted & revisit omitted (L250 vs. Source L273):** Source L273 treats a `vsq_id`/`allocated` mismatch on a recycled node as end-of-list (stopping the walk and restarting from `link_head` to revisit deferred nodes). Twin L250 turns it into a hard raise (*"A `link_next` that names an unallocated entry raises"*).

#### 1e. Three More Contradictions in §3.1, §3.3, and §3.4
1. **§3.1 Cross-line arrival order (Twin L188 vs. Source L215):** Source L215 links low-line first, high-line second via prepend so high-line becomes `link_head`. Twin L188 says *"The high line's call lands first and becomes the chain head. The low line's call lands second. The chain therefore runs from the high line to the low line."* — impossible with prepend.
2. **§3.3 Forwarding blocker precedence & `cbo_zero` (Twin L225 vs. Source L240–242):** Source L240–242 evaluates the **youngest** matching entry across all three classes (`youngest is a blocker → cbo_blocked`, so a younger supplier ahead of an older CBO forwards), and `hit` holds for `dataValid ∨ cbo_zero`. Twin L225 arm (a) says *"A blocker is present in the window → `cbo_blocked`"* (letting an older CBO override a younger supplier) and omits `cbo_zero` from arm (b).
3. **§3.4 `has_exception` mark self-contradiction (Twin L236 vs. Twin L315 & Source L252/L354):** Twin L236 states *"`canWB` is set regardless of `has_exception`. A faulting uop's entries are marked like any other's"*, directly contradicting Twin §3.9 L315 (*"The uop never commits, and `canWB` is never set for it"*) and VSQ §3.2 #1b.

#### 1f. §4 Intra-Pass Order Scrambled & Core Steps Omitted (Twin L349–L361 vs. Source L389)
- **Source L389 order:** `(1) redirect_clean` → `(2) drain engine (resp arrivals, issue, pops, credit frees)` → `(3) mark_stale` → `(4) write_addr / write_data` → `(5) replay search + replay-free + window cancel + W34 fan-out` → `(6) set_can_wb` → `(7) frontier-fact walks (post-write)` → `(8) forward_query (committed state)` → `(9) §3.9 translate_req re-issues` → `(10) @update_ff`, plus the step-(3) `mark_stale` vs. step-(6) `set_can_wb` composition rule.
- **Twin L349–L361:** Places `replay search` (step 5) **before** `write_addr`/`write_data` (steps 6–7), places `frontiers fold` (step 4) before allocations/writes, puts `responses consumed` (step 10) after `frees` (step 2) and `drain issues` (step 8), **omits `set_can_wb` and `forward_query` entirely**, and omits the step-(3)/step-(6) composition rule.

---

### 2. [HIGH] Block §0 I20 Column-Head Violation & Broken Mixed Reference

1. **Violates Block §0 I20 set-wide column-head rule (3 tables — L115, L126, L136):**
   - Block §0 I20 mandates that every per-occupancy writer table in the 16-file set uses the exact column heading **`Set / cleared by`** and forbids older/other spellings.
   - All three §2 tables in PSQ replaced `| Field | Reset | Set / cleared by | Meaning |` with `| ... | Meaning | Set by | Cleared / freed by |` and dropped the `Reset` column.
   - *(Note: the 3 missing rows in `ctrl[i]` — 18→15 — are all legitimate drops of `DELETED` tombstone rows at Source L151, L153, L162.)*
2. **Broken mixed external+self cross-reference (L73, §1.2 `stale_count`):**
   - `(Block §6.7, §3.9)` — `Block` has no `§3.9` (`§3.9` is PSQ's own TLBI section). Reorder to `(§3.9, Block §6.7)`.

---

### 3. [MEDIUM] Dictionary POS Drift, ASD-STE100 Prose & Polish

- **Dictionary POS drift (11 verb-only terms used as nouns, ~119×):** `drain` (34×), `fire` (22×), `commit` (15×), `park` (15×), `retire` (12×), `squash` (7×), `grant` (6×), `latch` (3×), `NACK` (3×), `absorb` (1×), `coalesce` (1×).
- **ASD-STE100 sentences > 25 words (14 hits, down from 25):** Max 58w (L56 `write_data` payload), 56w (L117 five-mutator list), 36w (L59), 33w (L55), 31w (L53, L55), 29w (L131), 27w (L60, L64), 26w (L54, L55 ×3, L151).
- **Non-simple tenses (25 hits):** 6× `would` (L53, L71 ×3, L164, L178), 19× perfect (`have arrived`, `has reached`, `have been written`, `has landed`, `has been fired`).
- **Passive voice (~110 genuine clauses) & unapproved STE words (~99 hits):** `exists`/`exist` (35×), `whose` (23×), `therefore` (13×), `still` (9×), `already` (8×), `cannot` (7×), `neither`/`nor` (5×).
- **Low polish:** 6 monolithic blocks ≥ 250w (L190 463w, L55 414w cell, L71 380w cell, L82 293w, L56 275w cell, L188 269w); residual `deleted forms` phrasing at L276; British `Behaviour` at L41.
