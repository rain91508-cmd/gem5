# A2a — the LSQ parent (dispatch router, frontier publisher, W-row hub)

**Scope reviewed.** `docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md` (281 lines, read whole in three windows), against ADR 0043 §6/§11/§12 R1–R3/§13 R5/§14 G-1…G-13 + AMENDMENTs/§15 R1–R5/§16 `g-*`/§17 `g-*`/§18/§19/§20 (read end to end; highest-numbered non-superseded statement taken for every rule), plus targeted cross-checks into `LSQv2_Block_Spec.md` (§0 predicate/frontier rows, I17/I18/I19, §2.2/§2.6, §3.5(a), §3.6, §7) and the parent-facing edges of PSQ/VSQ/LRQ/StoreSetCL §1.1/§1.2/§2 tables (those files were **not** read whole — sibling agents own them).
**Method.** Extracted every parent-homed ADR requirement as a numbered claim and read its named home; swept the file for `sta_done`, `monotone`, `is_before(`, `W#` census arithmetic, `free_credits` readers, `M3`/`second trigger`, `zero references`, `pair_vsq_ref`, `test_*` rows, and every frontier name; computed the W-row census by parsing the `W#` column rather than trusting the prose; tested each self-attestation and each §8 closure against the live body.

---

## 1. Verdict tally

| Verdict | Count |
|---|---|
| APPLIED | 38 |
| PARTIAL | 6 |
| MISSING | 3 |
| CONTRADICTED | 2 |
| OVERCLAIM | 2 |
| N/A | 2 |
| **Total** | **53** |

Findings: **2 S1**, **10 S2**, **11 S3**. Cross-file spillover for siblings: **3** (listed in §6).

---

## 2. S1 findings (an implementer builds the wrong hardware)

### R-1 The `st_addr_ready_frontier` row omits ADR §20 M1's `sta_done` conjunct — CONTRADICTED, S1

- **Requirement (ADR §20 M1, homes named):** "both facts gain an explicit `sta_done` conjunct … and both facts read **false** until it is set", and Block I17 generalises it: "**Every frontier whose fold reads a cflow universe** (`st_addr_ready`'s "no cflow is address-visible", `visibility`'s and `retire_ready`'s …) **carries the `sta_done` conjunct** (ADR §20 M1)".
- **Home checked:** `docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md:149` (the §3.4 publication row — the fold's publication home); confirmed against `LSQv2_Block_Spec.md:49` ("**its fold … carries the `sta_done` conjunct (ADR §20 M1)**") and `LSQv2_Block_Spec.md:80`, and against PSQ §3.8's own fold (`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:228`, "`sta_done` AND all its cflows PSQ-resident …").
- **What the text says:** the parent's definition of the fold is `the oldest VSQ entry (with store bytes) not yet fully address-visible — a VSQ-id prefix pointer (I17; **all its cflows PSQ-resident or drained**)`. `sta_done` has **0 occurrences** on line 149.
- **Consequence:** for a **pre-STA** store (zero cflows) the parenthetical fold reads "all its cflows PSQ-resident" = vacuously TRUE, so the pointer advances past an addr-unknown store; a younger `C_MA`/`C_ST`/`C_SMF`/AMO-DRAIN waiter clears, exactly the vacuity §20 M1 was ruled to close — on a third frontier the ADR did not enumerate by name but Block's I17 did. Note the parent's own §6 census (`:245`, `:250`) only asserts `sta_done` on the **`visibility`/`retire_ready`** rows, so a test written to §6 passes while Block's rule is violated.
- **Suggested fix:** add the `sta_done` conjunct and the "pre-STA HOLDS" sentence to the §3.4 `st_addr_ready` row, and widen §6's two census asserts to the four folds Block I17 names.

### R-2 The `data_ready_frontier` row omits ADR §20 M1's `sta_done` conjunct — CONTRADICTED, S1

- **Requirement (ADR §20 M1 applied to `g-L11`'s frontier; Block §0 `data_ready` row):** "carries the **same `sta_done` conjunct as its two sibling facts** (ADR §20 M1: with zero cflows the `allValid` universe is empty and reads vacuously TRUE, so a **pre-STA entry must be held, not passed**)".
- **Home checked:** `LSQv2_LSQParentCL_SubBlock_Spec.md:153` (the parent is this frontier's **publication home** — §8 `:273`); cross-checked `LSQv2_Block_Spec.md:49`.
- **What the text says:** "`The oldest VSQ entry **(with store bytes)** not yet fully `dataValid` — i.e. **some PSQ-resident cflow of it still lacks data**`"; `sta_done` has **0 occurrences** on line 153, and the row's own scope caveat (`:153`) lists only three Block-owned inferences, not `sta_done`.
- **Consequence:** pre-STA, "some PSQ-resident cflow lacks data" is an empty existential = FALSE, so the entry is not a candidate and the frontier passes it — the `C_FF` wake (`is_not_before(data_ready_frontier, block_ref) ∨ sq_empty`) releases a load against a store whose address has not landed, contradicting Block's live `data_ready` row while both files claim to define the same frontier.
- **Suggested fix:** add the `sta_done` conjunct + the pre-STA-holds sentence to the §3.4 row, and add it to §6's `data_ready` test obligation.

---

## 3. S2 findings

### R-3 `data_ready_frontier` carries no `monotone` / `Advances on` statement — PARTIAL, S2
- **Requirement (ADR §13/PAR-21; parent §7 `:254` claims "both rows carry advance/monotonicity statements (PAR-21)"):** each frontier row states its advance condition and its monotonicity.
- **Home checked:** `LSQv2_LSQParentCL_SubBlock_Spec.md:149,150,151,152` each contain `monotone`; `:153` contains **neither** `monotone` nor `Advances on` (verified by line-wise grep).
- **Consequence:** the fifth frontier's monotonicity is asserted nowhere in its publication row, so the `test_frontier_monotone.py` obligation (§8 `:281` says "this file now publishes five frontiers, so the obligation's scope is five") has no stated advance condition to assert against.

### R-4 The `retire_ready` row's algebraic gloss contradicts its own `sta_done` sentences — CONTRADICTED-internal, S2
- **Requirement (ADR §20 M1):** the `retire_ready` fold reads false until `sta_done`.
- **Home checked:** `LSQv2_LSQParentCL_SubBlock_Spec.md:152`.
- **What the text says:** "(**`visibility` = ¬(PSQ-resident ∧ check-complete) ∧ ¬drained; `retire_ready` = ¬(PSQ-resident ∧ check-complete)**)" — neither side of the gloss conjuncts `sta_done`, while four sentences later the same cell says "`cflow-resident ∧ raw_check_complete` are FALSE until the PSQ sets **`sta_done`**".
- **Consequence:** an implementer who codes the parenthetical formula re-opens M1's hole on both frontiers while believing the row states the conjunct; the row states the requirement in prose and contradicts it in algebra. (Requirement's *carriage* is otherwise satisfied — settled escape `:152`, barrier clause `:152`, pre-STA/drained contrast `:152`.)

### R-5 `§1.2a` says `free_credits`'s read "belongs to the admission test only" — contradicted by §2 and §3.4 — CONTRADICTED, S2
- **Requirement (ADR §12 R2 + §19 g-7 + §3.6 rule 2):** the parent reads PSQ `free_credits` combinationally wherever a parent mechanism needs it.
- **Home checked:** `LSQv2_LSQParentCL_SubBlock_Spec.md:45` ("**The read belongs to the admission test only**"); `:95` ("The parent **reads** it combinationally for the admission test (§3.1 #2) **and for the NSQ promotion test (§3.6 #2)**"); `:143` (`bc_free_sq_entries[tid] = min(VSQ-free, floor(free_credits / 2))`); `:179` (rule 2, "a combinational read, R2").
- **Consequence:** three live readers are named against one that admits exactly one; a reader-constraint/`calls`-per-cycle audit or the R2 single-owner census (`test_credit_owner.py`'s "parent's admission read") can delete the NSQ-promotion or the backward-bus read as illegitimate.

### R-6 §6 `test_insert_routing.py` states the pre-`[g-P11]` admission conjunction — PARTIAL, S2
- **Requirement (ADR §20/2026-10-07 `[g-P11]`; parent §3.1 #2 `:112`, §3.6 rule 0 `:177`):** admission = `VSQ-free ∧ (NSQ-empty ∨ free_credits ≥ head.nsLsElem) ∧ (free_credits ≥ nsLsElem ∨ NSQ-slot-free)`.
- **Home checked:** `LSQv2_LSQParentCL_SubBlock_Spec.md:241` — "the admission conjunction (**`VSQ-free ∧ (free_credits ≥ nsLsElem ∨ NSQ-free)`**; load: VLQ ∧ `mb_free_count`)".
- **Consequence:** the red test for the dispatch router encodes the two-conjunct form and never exercises rule 0, so the head-priority term is untested at the insert edge (`test_nsq_park_promote.py:247` does carry it, but that is a different file).

### R-7 §19 `g-7`'s test obligation never landed on `test_status_aggregation.py` — MISSING, S2
- **Requirement (ADR §19 `g-7`, CORRECTED 2026-10-07):** "the obligation belongs on the parent's existing **`test_status_aggregation.py`** row (parent §6) … the boundary assertion **`publish == 0 ⟺ rdy() refuses a scalar store`** is **added to that row** as a test obligation, not a new file."
- **Home checked:** `LSQv2_LSQParentCL_SubBlock_Spec.md:245` (the full row: no `bc_free_sq_entries`, no contract, no boundary assert); `:258` (the contract exists only in §8).
- **Consequence:** the exact defect the ADR's correction was written to fix (an obligation on a nonexistent file) survives as a hole one move over: no test is told to assert the `== 0 ⟺ rdy()` boundary.

### R-8 `g-7`'s contract is not in §2 or §3.4 (only in §8) — PARTIAL, S2
- **Requirement (task brief + ADR §19):** "the parent §2/§3.4 carries the formula **and the contract**".
- **Home checked:** formula present at `:94` (§2) and `:143` (§3.4); contract "`== 0 ⟺ `rdy()` refuses one more scalar store.`" at `:258` **only** — absent from both §2 and §3.4.
- **Consequence:** a reader of the publication table (the section that *publishes* the number) never sees its invariant; §3.4 instead says only "This is an early-indication gate only". Also note `:258`'s contract sentence has mismatched backticks (`\`== 0 ⟺ \`rdy()\` refuses …`), which renders as broken code markup.

### R-9 §6's `sq_empty` assertion is the pre-PAR-5 (barrier-blind) form — CONTRADICTED, S2
- **Requirement (PAR-5; parent §3.4 `:158`):** `sq_empty := (no live VSQ entry carrying store bytes) ∧ (no entry HELD at the drain gate with barrier ∧ ¬barrier_processed)`.
- **Home checked:** `LSQv2_LSQParentCL_SubBlock_Spec.md:245` — "**`sq_empty` — asserted equal to "no live store-byte VSQ entry at/after `drain`" (M5)**"; §1.2a `:40` likewise mentions only the M5 fix.
- **Consequence:** a test written to §6 asserts the exact equality PAR-5 ruled unsound (the bare store-byte test is vacuous at an unprocessed FENCE), so it passes on a `sq_empty` that wakes a load past an unprocessed barrier.

### R-10 ADR §20 M3's second FREE/DEALLOC trigger is absent from the parent's W20/§8 — PARTIAL, S2
- **Requirement (ADR §20 M3):** the VSQ's FREE/DEALLOC takes **two** triggers — `uop_drained` for drainable entries **and the retire edge for a zero-cflow placeholder** — "`uop_drained` keeps its strict meaning … and is **NOT overloaded**".
- **Home checked:** `LSQv2_LSQParentCL_SubBlock_Spec.md:78` (W20: "Fired by the PSQ's drain pop … the three consumers … the VSQ's FREE/DEALLOC step"), `:267` (§8 `[g-P5]`, "`[g-dealloc-source]` closes on the same event"), `:197` (§3.7, "the routing half — the PSQ's drained fact reaching the VSQ's FREE/DEALLOC"). `M3`, "retire edge", "second trigger" all have **0 occurrences** in the file.
- **What the sibling says:** VSQ §6 already carries it (`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:244`, "on the RETIRE trigger, **not** on `uop_drained` (ADR §20 M3)").
- **Consequence:** the parent's W20 row and §8 closure present `uop_drained` as *the* dealloc carrier for **every** consumer including the VSQ step, with no placeholder carve-out; an implementer wiring W20 reads a one-trigger design in the file that owns the routing (the wedge M3 closed: 128 FENCEs never free).

### R-11 §8's live attestation re-asserts the W4a attribution ADR §20 struck — CONTRADICTED, S2
- **Requirement (ADR §20, W4a/W4b reconciliation):** "`W4a` keeps **only** the DTLB re-issue … §17's 'the PSQ's two RAW-fire port owners are `g-16`'s' is **struck**."
- **Home checked:** `LSQv2_LSQParentCL_SubBlock_Spec.md:274` — "**§17's `g-V4-adjacent` split assigns the port attribution to `g-16` (i.e. W4a's row), which is defensible** as the shared interface". Present tense, unstruck, in §8. Contrast `:50` ("which **struck** §17's assignment of them to `g-16`/W4a") and `:79`/`:80`.
- **Consequence:** §8 tells the reader the struck assignment still holds and is "defensible", directly contradicting the census and both rows; a reader following §8 lands the PSQ's RAW fires on the TLB row — the exact 13-site defect §20 reconciled.

### R-12 `§1.2b`'s census arithmetic does not close (20 + 6 ≠ 28) — OVERCLAIM, S2
- **Requirement (§1.2b `:50`, and `test_wrow_census.py` `:250`):** "the table holds **28 rows**, and every one of them is named here (**20 numbered rows** `W1`–`W21` with `W6` split into `W6a`/`W6b`, **plus the six suffixed rows**)".
- **Home checked:** parsed the `W#` column of `:54–:81` — **28 rows present** (22 "numbered" incl. W6a/W6b, + 6 suffixed). The prose's "20 numbered" + "six suffixed" = **26**, and `W1`–`W21` is 21 numbers, not 20. The parenthetical **enumeration** that follows the claim lists 22 + 6 correctly.
- **Consequence:** `test_wrow_census.py` asserts index-vs-table equality; a test that parses the census's descriptive counts rather than the enumeration fails permanently, and the "EXHAUSTIVE" self-attestation is arithmetically false as written.

---

## 4. S3 findings (clarity / naming / citation / hygiene — one line each)

- **S-1** `:245` — "`state_psq_credits` **does not exist (zero references in the parent** …)" is a **false self-attestation by letter**: the file contains 3 occurrences (`:95` struck row, `:245` itself, `:254` deletion note); the intent (no live FF) is true, the claim as a grep is not.
- **S-2** `:230` — "`grep UnalignQueue\|uq_pending\|xhold` in this file = **0 live mechanisms**": the grep returns **3** hits (`:66`, `:230`, `:254`), all tombstones; hedge makes it true but a mechanical check contradicts it.
- **S-3** `:54` (W1) — lists **NSQ** among the callees of `enq_alloc`, yet `state_nsq` is **parent** state (`:96`, `@update_ff` `:207`) with no port; W1 is otherwise a port table.
- **S-4** `:81` (W21) — occupies an Edge+Timing row of a "who calls whom, ≤1 call/port/cycle" table while its payload says "**this row adds NO third mechanism**"; the classification tension is acknowledged but not resolved.
- **S-5** `:94` vs `:143` — §2 defines `state_free_sq` as a **latched** snapshot of child free counts while §3.4's `bc_free_sq_entries` formula is written over bare (live) `free_credits`; live-vs-latched for the published figure is never stated ("never on this latched count" `:143` implies latched).
- **S-6** `:281` — §8 asserts the `g-21` obligation's scope "is five, **§3.4's preamble**", but §3.4's preamble (`:145`) states only the count, not the monotonicity obligation (that is Block §7 `:567`); wrong pointer.
- **S-7** `:241` — the load half of the admission conjunction is written "`VLQ ∧ mb_free_count`" while §3.1 #2 `:113` writes `VLQ-free ∧ MergeBuffer-slot-free (mb_free_count …)`; same fact, two spellings.
- **S-8** `:114`/`:179`/`:95` vs `:45` — `NSQ-slot-free` / `NSQ-free` / "the NSQ promotion test" used interchangeably for one term.
- **S-9** `:181`/`:245` — `NSQSize = 16` is stated unconditionally at §3.6 #4 and asserted unconditionally in §6, but Block §2.2 `:196` tiers it (16/32/64); §3.6 #4 hedges with "at the VLEN=128 parity point", §6 does not.
- **S-10** `:66` (W11) — the row's `grep UnalignQueue … = 0` claim sits inside the row that *names* `UnalignQueue` twice, so the sweep assert reads its own prose as a hit.
- **S-11** `:145`/`:38` vs `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:224` — the parent and Block say **five** frontiers; PSQ §3.8 opens "**The four** ordering frontiers … published by the parent" (it does parenthesise a fifth sibling at `:224`, and `:52`/`:226` say five) — **cross-file spillover for the PSQ agent**, listed in §6.

---

## 5. Full requirement checklist

| # | Requirement (ADR ref) | Verdict | Evidence (file:line) |
|---|---|---|---|
| 1 | §12 R1 — `sq_snap` = the instruction's pre-own-reserve frontier, sampled before its own halves reserve | APPLIED | Parent `:74` (W18a), `:190` (§3.7 #2), `:248` (test asserts own SQ half ≥ sq_snap) |
| 2 | §12 R1 — forwarding window `vsq_id < sq_snap` + `pair_vsq_ref`/I16 guard | N/A | `pair_vsq_ref` = 0 in the parent; ADR's Apply-list = Block/LoadUnit/VSQ; the term lives on PSQ §1.1 `forward_query` (`PSQ:42`), routed by parent `:57` |
| 3 | §12 R2 — `free_credits` lives in the PSQ | APPLIED | `:45`, `:95`, `:112`, `:114` |
| 4 | §12 R2 — parent's `state_psq_credits` FF DELETED; §2 has no credit FF | APPLIED | `:95` (struck row), `:207` ("No credit FF here"), `:254` |
| 5 | §12 R2 — parent **reads** PSQ `free_credits` combinationally for admission | APPLIED | `:114`, `:112`, `:45` |
| 6 | §12 R2 — the read's scope is stated consistently | **PARTIAL** | R-5: `:45` "admission test only" vs `:95`/`:143`/`:179` (3 readers) |
| 7 | §12 R3 — `generation_alloc` birth edge exists as a parent W-row | APPLIED | `:60` (W6a), `:61` (W6b fate-only); the prior "no generation_alloc in W1–W18" / "W6:57 enqueue" defect is fixed |
| 8 | §12 R3 — multi-generator race closes via `free_count ≥ k`, atomic combined prealloc | APPLIED | `:60` (`k ≤ MaxFlowNum`, hold, hard raise, `FlowIssueRate = 1`) |
| 9 | §14 R3-AMENDMENT — `generation_alloc` returns `[(lq_idx, lrq_idx)]` combinationally | APPLIED | `:60` RETURN paragraph; test `:243` |
| 10 | §13 R5 — store retires only when executed ∧ cflows-PSQ-resident ∧ RAW-check-complete | APPLIED | `:16`, `:67` (W12), `:139` (§3.3), `:254` |
| 11 | §13 R5 amended — parent publishes the two facts as `retire_ready_frontier` | APPLIED | `:152`, `:197` |
| 12 | §14 G-3 — 4th VSQ-id prefix pointer published | APPLIED | `:152`, `:38`, `:145` |
| 13 | §14 G-3 AMENDMENT — settled escape (live-only candidate set; FREE/DEALLOC settles) | APPLIED | `:152`, `:78`, `:245` (F1-A wedge test) |
| 14 | §20 M1 — `sta_done` conjunct on the `visibility` fold | APPLIED | `:151` ("both read FALSE until it is set"; pre-STA HOLDS vs drained LEAVES) |
| 15 | §20 M1 — `sta_done` conjunct on the `retire_ready` fold | APPLIED | `:152` (conjunct + carve-out scoped "AT OR AFTER STA" + contrast) |
| 16 | §20 M1 — `sta_done` conjunct on the `st_addr_ready` fold (Block I17 `:80`) | **CONTRADICTED (S1)** | R-1: `:149` (0 hits), vs `Block:49`, `Block:80`, `PSQ:228` |
| 17 | §20 M1 — `sta_done` conjunct on the `data_ready` fold (Block `:49`) | **CONTRADICTED (S1)** | R-2: `:153` (0 hits), vs `Block:49` |
| 18 | §14 G-7 — the one `tlb_walk_done` row SPLITS into two carriers (§3.4) | APPLIED | `:155` (carrier (i) per-request `tlb_hint_id`), `:156` (carrier (ii) epoch LEVEL) |
| 19 | §14 G-7 — split also at §1.2a | APPLIED | `:41` ("G-7(i) … NOT the epoch level"), `:42` |
| 20 | §14 G-7 — epoch bumped at walk-drain from the parent's aggregation that feeds `tlbi_sync_comp` | **PARTIAL** | `:71`, `:99`, `:156` state the derivation, but no §2 row declares the per-tid outstanding-`translate_req` count (see flag F-1) |
| 21 | `[g-P10]` (2026-10-07) — the level's consumer is the **LRQ only**; store side re-arms on the mark alone | APPLIED | `:42` ("the level's **ONLY** consumer"), `:156`, `:275`; PSQ `grep stale_epoch` = 0 ✓; Block `:711` clean ✓ |
| 22 | §14 G-12 — the PARENT owns the Q-5′ table (§2 state row + `insert_load`/`insert_store` fire sites) | APPLIED | `:98`, `:74` (W18a fire site), `:110`, `:190` |
| 23 | §14 G-12 AMENDMENT — no residual circular ownership | APPLIED | `:35` ("Not Block §3.6 state — W18 does not defer"), `:73`, `:187`; Block §3.6 `:394` names "the parent's Q-5′-class pending table" without deferring back ✓ |
| 24 | §14 G-12 — the five marks + operand/identity tuple present | APPLIED | `:98`/`:189` field lists; `:191` (read edge) |
| 25 | §16 g-P5 — NEW W-row "PSQ → VSQ: `uop_drained(tid, vsq_id)`", event edge | APPLIED | `:78` (W20: event edge, monotone, once per entry, 3 consumers) |
| 26 | §20 M3 — the edge must NOT fire for a placeholder; retire edge is the 2nd trigger | **PARTIAL (S2)** | R-10: absent from `:78`/`:197`/`:267`; present at `VSQ:244` |
| 27 | §16 g-16 — NEW `W4a` = entry-driven `translate_req` re-issue → DTLB only | APPLIED | `:79`, `:269`; `DTLBPorts = 7` census `:79`/`:85` matches ADR §15 R3 ✓ |
| 28 | §20 — `W4b` owns BOTH PSQ-side RAW fires (site 2 promotion, site 3 §3.9 deferred) | APPLIED | `:80`, `:50`, `:250` (census asserts it) |
| 29 | §20 — `W4` retains site-1-only scope (StoreUnit STA-s1) | APPLIED | `:58` tail: "The RAW calls here are the SITE-1 (STA-time) fire only … ride `W4b` … **not W4a**" |
| 30 | §20 — no live text assigns the PSQ fires to `W4a` | **PARTIAL (S2)** | R-11: §8 `:274` retains §17's struck claim as "defensible" |
| 31 | §16 g-L11 — 5th frontier `data_ready_frontier` in the publication table | APPLIED | `:153`, `:38`, `:145`, `:250`, `:273` — parent's count is FIVE everywhere (0 "four frontier" hits in this file) |
| 32 | §16 g-L11 — `C_FF` wake = `is_not_before(data_ready_frontier, block_ref) ∨ sq_empty`; drain disjunct drops | APPLIED | `:153` |
| 33 | §16 g-L11 — settled escape + no-barrier-clause rationale + Block-owned-inference caveat | APPLIED | `:153` |
| 34 | §16 g-L11 — frontier row carries monotonicity/advance (PAR-21 pattern) | **PARTIAL (S2)** | R-3: `:153` has neither; `:149–:152` all have `monotone` |
| 35 | §16 g-L15 — `mb_index` + vector `lq_idx` ride `execute_vec_load`; producer is the dispatch-latched echo | APPLIED | `:55` (W2 payload), `:74` (W18a latch), `:195` (§3.7 #7), `:81` (W21 carrier-is-the-port) |
| 36 | §17 g-P4 — `tlb_walk_done` = epoch LEVEL + latched `stale_epoch` | APPLIED | `:156`, `:262` (CLOSED, ratification only) |
| 37 | §17 g-P7 — removal callee `free_store(tid, vsq_id)`, parent fan-out row **8b** | APPLIED | `:133`, `:242` (test), `:270` |
| 38 | §19 g-7 — `bc_free_sq_entries` = `min(VSQ-free, floor(free_credits / 2))` in §2 **and** §3.4 | APPLIED | `:94`, `:143` |
| 39 | §19 g-7 — contract `== 0 ⟺ rdy() refuses one more scalar store` in §2/§3.4 | **MISSING (S2)** | R-8: only at `:258` |
| 40 | §19 g-7 — the boundary assertion lands on `test_status_aggregation.py` | **MISSING (S2)** | R-7: `:245` has no `bc_free_sq_entries`/contract |
| 41 | §19 g-7 — no live text mandates the nonexistent `test_backward_bus_sq.py` | APPLIED | `test_backward_bus_sq` = 0 hits |
| 42 | §19 g-10 — `barrier_processed` setter rides the existing rob-keyed ROB-head walk; no CAM, no `rob_idx→vsq_id` map, no new state | APPLIED | `:139` (§3.3), `:259` (§8); callee declared at `VSQ:39` with the parent as producer ✓ |
| 43 | §20 M2 — `reserve_credits` keyed by `vsq_id`; W1 payload `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` | APPLIED | `:54` (W1), `:112` (§3.1 #2); matches `PSQ:39` exactly ✓ |
| 44 | §20 — W14 payload field spelled `vsq_ids` | APPLIED | `:69` (`vsq_ids ≤ DependentBroadcastWidth`; `sq_idxs` = 0 as a payload field) |
| 45 | §20 — W16 `tlbi_sync_comp` reads BOTH LRQ's and PSQ's `stale_count`/`has_stale` | APPLIED | `:71` ("**AND** the PSQ's … neither side is optional"); producer exists at `PSQ:54` ✓ |
| 46 | §20 — W7 routes `violation(store_vsq_id, load_pc)` | APPLIED | `:62`, `:168`, `:246` (test asserts no `store_pc`/`store_rob_idx`) |
| 47 | §20 M6 — `write_addr` per-cflow, ≤ `storeAddrPorts + VStoreAddrPorts`, credit release on the first call | APPLIED | `:58` (W4) |
| 48 | §20 M4 — shape fields on both vector execute ports | APPLIED | `:55` (W2), `:250` (census test) |
| 49 | §11 — publication table: `rob_head`, `mb_free_count`, `st_data_ready_vec` RETIRED, `sq_empty` published | APPLIED | `:154`, `:157`, `:159`, `:158` |
| 50 | §11 — squash fan-out incl. LoadUnit/StoreUnit rows; `redirect_clean(tid, boundary_vsq_id)` with **no** `credit_return` | APPLIED | `:68`, `:124`, `:125`, `:123`; test `:242` |
| 51 | §11 — store admission = `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`; NSQ promotion in VSQ order | APPLIED | `:112`, `:179` |
| 52 | §6 — dispatch's vector-store backpressure = "VSQ full OR NSQ full" | **PARTIAL** | Spec strikes the slogan for the exact negation (`:112`, `:180`) citing PAR-3/PT-H3; **ADR §6 `:55` is the stale side** — it still carries the slogan unmarked (see F-2) |
| 53 | §11 — class-pending violation arbiter (`state_violation_hold`, §3.5, W9) | APPLIED | `:100`, `:161–:169`, `:64` |
| — | Frontier-set cleanliness: exactly five, no inverted `is_before`/`is_after` | APPLIED | 5 names at `:38`, `:145`, `:245`, `:250`, `:273`; **zero** uses of `is_before(`/`is_after(` in the file; the 2 `is_not_before(frontier, ref)` uses (`:149`, `:153`) have Block `:58`'s correct polarity |
| — | Dangling W citations | APPLIED | every `W#` token in the bodies resolves to a row of `:54–:81`; the bare `W6` hits (`:60`, `:243`, `:250`, `:254`) are quoted external text or census prose, never a parent row reference |
| — | §2 state vs §3 bodies (undeclared FF) | APPLIED | every FF written in §3 has a §2 row (`state_recovery*`, `state_stores_to_wb`, `state_free_*`, `state_nsq`, `state_redirect_rob_idx`, `state_pending_lq`, `state_tlb_walk_epoch`, `state_violation_hold`); `:207` lists them all for `@update_ff` |
| — | §8 Open Items discipline — no "STILL OPEN" for a ruled flag | APPLIED | `grep -i 'still open'` = 0; every §8 row is CLOSED/RULED/ratified/cross-ref (`:258–:281`) |

---

## 6. Flags for the architect (spec gaps, open decisions)

**F-1 — the walk-drain aggregation has no declared state or producer (spec gap).**
`state_tlb_walk_epoch` is bumped "at each **walk-drain event** … computed from the parent's own per-tid outstanding-translate count" (`:99`, `:156`, `:71`), but §2 declares **no** outstanding-`translate_req` counter (or request/response sequence pair) and §4.1's `@update_ff` list (`:207`) has nothing to commit. §8 `[g-P4]` (`:262`) acknowledges only the *signal-name* debt ("belongs to the DTLBProbeCL E2 addendum"), not the quantity's home. Decide: is the count the parent's state, DTLBProbeCL's, or a derivation from existing tag seqnums? An implementer must invent one of the three.

**F-2 — ADR §6's backpressure sentence was never amended (authority-side residue).**
ADR 0043 `:55` still says "Dispatch's vector-store backpressure = VSQ full OR NSQ full"; the parent (`:112`, `:180`) and Block §0 both STRUCK it for `VSQ-full ∨ ¬(NSQ-empty ∨ head-fits) ∨ (free_credits < nsLsElem ∧ NSQ-full)` under PAR-3/PT-H3, and the parent labels it "the ADR §6 shorthand … STRUCK". The **spec is right** (the slogan is not the conjunction's negation even pre-`g-P11` — the parent proves the divergence at `:180`), the **ADR is stale**. Either add a supersession marker at ADR `:55` or the next ADR reader reintroduces the slogan.

**F-3 — cross-file spillover for the siblings (dedup by the main agent):**
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:224` — "The **four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready` — are VSQ-id prefix pointers … **published by the parent**". Parent `:145` and Block `:49`/`:80` say five; the same line's parenthesis admits a fifth, and `PSQ:52`/`:226` say five. S2 (PSQ agent).
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:287` — "`the parent publishes the last two as the **fourth** pointer `retire_ready`**". Same class (PSQ agent).
- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:300`/`:315` — cross-references "the parent §8's own `[g-21]`" and Block §7 over **five** frontiers: consistent ✓, no action (recorded so it is not re-reported).

**F-4 — the parent's §6 census under-enumerates M1.** §6 asserts `sta_done` only on `visibility`/`retire_ready` (`:250`) while Block I17 (`:80`) requires it on every cflow-universe fold (4 rows). Fixing R-1/R-2 without widening `test_wrow_census.py`'s assert leaves the regression unguarded.

**F-5 — `test_frontier_monotone.py` / `test_frontier_rebase_min.py` have no row in parent §6.** §8 `:281` claims the `g-21` obligation's scope is this file's five frontiers and points at "§3.4's preamble", which does not state the obligation (Block §7 `:567`/`:656` does, and VSQ `:315` names Block §7 as the home). Either the parent owes a §6 row or §8 should name Block §7 explicitly. Low risk; flagged so the omission is not read as an abandoned obligation.

**F-6 — two false-by-letter self-attestations** (S-1, S-2) in `:245` and `:230`. Intent holds; a literal grep/test written to either sentence fails on the file as delivered. Prefer "0 live / 0 non-tombstone references" phrasing.
