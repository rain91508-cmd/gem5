# LSQv2 Spec Set — Independent Consolidated Review (2026-10-27)

**Scope:** the LSQv2 specification set — `docs/block_spec_cl/LSQv2_Block_Spec.md` plus its 14 sub-block / injection specs (LSQParentCL, LQSupport, VirtualLoadQueue, VirtualStoreQueue, PhysicalStoreQueue, LoadQueueReplay, LoadQueueRAR, LoadQueueRAW, LoadUnit, StoreUnit, MergeBuffer, VectorLSQ, StoreSetCL, TestbenchInjection) — reviewed as one set for **consistency, clarity, self-containment, logical coherence**, and **duplicated specification / redundant functionality (candidates for merge)**.

**Method & independence:** the full set (~5,300 lines) was read end-to-end by one reviewer in one pass, cross-checking every rule against its restatements in sibling files. **No other reviewer's report was read** — nothing in `docs/reviews/` (including the 2026-10-26 reviews, the closure/response documents, and the fidelity audits) was consulted, and no prior finding list was carried in. Findings below are the product of this read alone. The ADR corpus (`superpowers/o3_execute/adr/`) was not read as an authority; where the spec set defers to an ADR, that deferral is itself treated as a finding about the set (see H-1).

**Verdict at a glance**

| Dimension | Assessment |
|---|---|
| Consistency | **Mixed.** The set is broadly consistent — most mechanisms are stated identically across their homes — but a long tail of incomplete edit sweeps leaves ~8 live contradictions and ~12 divergent restatements (H-2..H-4, M-1..M-19). The dominant failure mode is *supersession applied at some sites and not others*. |
| Clarity | **Weak in form, strong in content.** The engineering content is unusually precise, but normative text is interleaved with amendment history, strike-throughs and ruling provenance; many single rules are 20–60-line constructions a reader must mentally filter (B-1..B-3, L-1..L-4). |
| Self-containment | **Claimed but not delivered (H-1).** The Block header claims the set is self-contained; in practice a large body of normative rules lives only in ADRs ("the authority for every vector/cflow mechanism"), the plan-set, and at least one v1 file slated for deletion (M-18). |
| Logical coherence | **Mostly sound.** The load-bearing proofs (AMO empty-forward-window, ORB liveness, ring-distance/liveness-gate, credit conservation, split law) are coherent and often admirably derived. Gaps: an unexplained encoding (M-9), an open assumed bound (M-15), a wrap-unsafe compare (H-3), a stale-quote-based partition argument (M-12). |
| Duplication / redundancy | **The central problem.** The same rules are restated with full rationale at 5–15 sites each (D-1); history shows those copies drifting apart — nearly every contradiction found is a drifted copy. `visibility` vs `retire_ready` is a designed near-duplicate (D-2); per-file §8 closure registers are a third (D-3). |

---

## 1. High-severity findings

### H-1. The "self-contained" claim is false as written (self-containment)
`LSQv2_Block_Spec.md` header (:13) states: *"**Self-contained:** every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs it maps; a reader needs no v1 spec and no XiangShan source."* In fact:
- ADR 0043 is declared *"the authority for every vector/cflow mechanism in this spec"* (Block header) and every sub-block header, and dozens of load-bearing rules exist in the set only as "cited, not restated" pointers to ADR §1/§2/§4–§20 (`sta_done`'s rationale, the split law's ruling, the participation formula's ruling basis, G-38's boundary ruling, G-42's mark-and-drain, G-48's hold, …).
- The authority chain `plan-set R9 > spec-set S3 > block > sub-blocks` (Block :17/:305/:475) names two documents outside the set (`docs/superpowers/plans/…`, a "spec-set S3" never defined in these files).
- LoadUnit §3.8 makes `ISS_LAT`/`L1_HIT_LAT`/`L2_HIT_LAT` ranges normative via `LQCoreCL_SubBlock_Spec.md` §3.13 — a v1 file Block §8 marks **deleted at cutover** (see M-18).

**Recommendation:** either (a) restate the ADR-ruling content the set actually depends on inside the set (the §8 delta tables already summarize most of it), or (b) amend the claim to name the true authority chain ("self-contained modulo ADR 0043 and the plan-set"). As written, a reader cannot tell which statements are complete rules and which are summaries of external rulings.

### H-2. `vstart` trap formula: `VLEN/EEW` vs `VLEN/SEW` (consistency)
The R2/R3 trap-resume value is stated two ways:
- **`uop_idx·(VLEN/SEW) + elem`** — Block §6.4a step 5; VSQ §3.2 #3 (per the 2026-10-19 C-D08 amendment "corrected here and in the §8 g-13 row"); LoadUnit §3.1a #1; StoreUnit §3.1a; VectorLSQ §3.5 #3 (C-D08 applied).
- **`uop_idx·(VLEN/EEW) + elem`** — VSQ §3.5; VSQ §8 `[g-13]` row and `[fault-carrier]` row; VLQ §3.2 #2; VLQ §6 `test_r2_r3.py` ("golden vectors per uop_idx/elem").

C-D08 claimed to fix the formula "here and in the §8 g-13 row" but did not touch those rows. Since C-D08 also fixes the unit of `vstart` (SEW-unit, ADR §20 G-60), the stale sites encode the wrong formula in test golden vectors. **Fix: apply SEW at the four stale sites** (VSQ §3.5, VSQ §8 ×2, VLQ §3.2/§6).

### H-3. Squash-membership compare: raw `≥` vs the wrap-aware predicate (consistency + coherence)
The set's own law (Block §0 predicate row; LQSupport §1.1 F-48: *"a bare modular `<` on wrapped pointers is wrong across a wrap"*) requires sign-of-subtraction compares over extended counters. The shared squash-membership test is written as raw `entries[i].rob_idx ≥ boundary_rob_idx` / `>` in **LQSupport §3.6 — the shared rule's normative home**, and quoted from there by RAR §3.3 #2 / RAW §3.2 #2, with the same raw form at LoadUnit §1.1/§3.4 row 1, StoreUnit §1.1/§3.9, VectorLSQ §1.1/§3.5, and TB §3's redirect row. The wrap-aware rewrite (C-B06, 2026-10-19: `is_not_before`/`is_after` per Block §0) landed only at **StoreUnit §6 `test_redirect_key.py`, StoreSetCL §3.4 #1, MergeBuffer §3.3**. `rob_idx` is a ROB ring index that wraps, so the majority form is unsafe across a wrap. **Fix: rewrite LQSupport §3.6 (and its quoters) to the wrap-aware predicate, or state explicitly that rob_idx compares run on an extended counter.**

### H-4. `create_vec_load.data`: value hand-off vs signal-only (consistency)
MergeBuffer §3.2 #3 carries a live paragraph: *"**PRODUCER EDGE (C-F04):** `create_vec_load.data` is the MergeBuffer → WriteBack handoff of the assembled destination value … WriteBack commits it as `rf_write_data[VecReg][p]` at N+1 … no other block produces this data"* — while the **2026-10-26 consolidation** note (below it), Block §3.5(b), MB §1.2 and the MB tests all rule **signal-only**: `data` is don't-care on a clean vector completion and *"WriteBack performs no vector register write from this call"*. The consolidation note only *"qualifies"* C-F04; the contradictory paragraph body survives unstruck in §3.2 #3. MB §7's G-35 table row likewise still says the payload question is *"flagged there, not changed here"*. **Fix: strike the C-F04 value-edge claims (keep only the completion-signal edge) and update the §7 "flagged" phrasing.**

---

## 2. Medium-severity findings

### Consistency / contradiction
- **M-1 "uop-granular" squash wording survives.** ADR §20 G-38 made the squash boundary a ROB slot (instruction-granular) and Block §9 (C-B07) struck "squash is uop-granular", but the phrase survives as live text at Block §0 I1 (*"Squash/redirect is uop-granular"*), Block §2.2 VLQ row (*"uop-granular cancel"*), Block §6.4 step 5, and VectorLSQ §0 (quoting I1). Two senses (per-uop **entry marking** vs **boundary granularity**) share one phrase. Fix: at minimum reconcile Block §0 I1; consider retiring the bare phrase set-wide.
- **M-2 `st_addr_ready` consumer set.** Block §3.6's per-frontier list gives `st_addr_ready` the consumers *"C_MA … **and `C_ST`'s residual address-visible half**"*, but Parent §3.4's `st_addr_ready_frontier` row explicitly **strikes** the C_ST/C_SMF/AMO-DRAIN sites (BLK-01 split) and LRQ §3.2 agrees (C_ST waits on `drain`). Which is live?
- **M-3 NSQ head-priority term: `NSQ-empty` vs `own-head-empty`.** Block §0 I1 / NSQ row write the admission conjunction with `(NSQ-empty ∨ avail − its_takes ≥ head.nsLsElem)`; Parent §3.1 #2 / §3.6 rule 0 write `(own-head-empty ∨ avail − its_takes ≥ own-head.nsLsElem)` under SQ-Q12(c). With ≥2 threads these differ (thread B's parked head blocks A under the Block form, not the Parent form). Block should adopt the per-owner form or state the degeneracy.
- **M-4 `reserve_credits` payload bound.** Block §2.6/§0 write `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` (= 4); PSQ §1.1, Parent W1f, VSQ §1.1 and Block §7 (§20 G-55) say *"up to 2 pairs … (bound = draw rate)"*. One bound must win.
- **M-6 Which bound is "the" liveness constraint.** PSQ §8 `[g-2]`, PSQ §0 and Block §2.2's tier note say *"the only/tier-invariant liveness constraint is `PSQCredits ≥ MaxFlowNum`"*; Block §2.6 (C-D03) says the dispatch-bundle bound `≥ MaxFlowNum + 2·(StoreInsertPorts−1)` *"strictly dominates"* it and is binding. Three homes name "the" constraint differently.
- **M-7 Seqnum ban vs VSQ retire key.** Block §3.1/§7 (Q-6 §8.2) rule *"`seqnum` is a frozen-signature pass-through only — never a functional match key"*, but VSQ §1.1's `retire_walk` row says *"the authoritative key is `youngest_seqnum` (semantically youngest `rob_idx`)"* and §3.2 #1b walks "rob-keyed, per `youngest_seqnum`". Either the ban or the VSQ wording must give (suggest: VSQ states the key as youngest `rob_idx`, with `youngest_seqnum` as the frozen echo it decodes).
- **M-8 Cause-count wording.** LRQ §2: *"one of the 9 causes"*; LoadUnit §3.4 row-6 note: *"the LRQ's 8-cause set is unchanged"*; LoadUnit §6 clarifies (8 replay causes + `C_KILLED`). Also LRQ §0's heading phrase *"locked — UNCHANGED by ADR 0043, as widened by C-B05"* is self-contradictory. Pick one vocabulary ("9 values, 8 replay causes + the kill mark").
- **M-11 `sta_done`/`data_ready` characterization drift.** Block §3.6 says the `sta_done` conjunct *"applies to all five folds"*; PSQ §3.8's preamble says *"each of the **first four** carries it … but not all four the same way"*; PSQ §1.2's `data_ready` producer note states no `sta_done` at all. One statement of which folds carry the conjunct, and how, is needed.
- **M-13 Stale `ls_insts_free` term.** VLQ §3.1 #1 still lists *"the `ls_insts_free` term — Block §0 I1/§2.2, the per-INSTRUCTION record gate"* as part of load admission, although SQ-Q19 eliminated `ls_insts` and Block/Parent/MB §8 all state the load gate is `VLQ-free ∧ mb_free_count` with no record term.
- **M-14 LoadUnit §7 lists `early_fired` among LRQ-entry durable state** *"(resolved address, replay, RAR registration, `stale`, `early_fired`)"* while LoadUnit §0/§2/§3.8 and LRQ §2 all strike the LRQ-entry `early_fired` bit (authorship moved to the LoadUnit record).
- **M-16 `vstart_resume` vs zero-participation unification (TB file).** TB §3's `vstart_resume` knob says the re-issue *"writes no destination value"* and *"is distinguished explicitly from the zero-participation vacuous completion"*; TB §6 `test_vec_uop_stub` correctly carries G-49 (*"the preserved value is carried by the `old_vd` initialisation … no third behaviour"*), but TB §6 `test_empty_participation_store` still calls `vstart_resume` *"a *different* case"*. ADR §20 G-49 says the two are the **same** vacuous completion (MB §3.5 #3(ii)).
- **M-19 "subsumes" survives the set-wide strike.** Block's C-E07 amendment struck "subsumes" (visibility is *strictly stronger* than `st_addr_ready`; both kept, not merged), but the word survives in PSQ §3.8 (*"the addr-ready condition is subsumed …"*) and through RAW (§0 ADR line, intro, §1.4, §3.1 #1, §7 table).

### Coherence / specification gaps
- **M-5 `DTLBPorts = 7` census vs the vector-LDU translate edge.** Block §2.3 derives 7 as `LoadPorts(3) + storeAddrPorts(2) + VStoreAddrPorts(1) + retry(1)` and excludes vector-load cflow translates because *"one of the scalar load instances also serves the vector cflow path"*, while `LoadPorts = 3` is also *"scalar load execute accept slots/cycle"* and the Vector-LDU is a separate pipeline paced at `FlowIssueRate = 1`. If 3 scalar accepts + 1 vector cflow translate can coexist in a cycle, the census is 8. The sharing claim needs the accept-bound consequence stated (or the census re-derived).
- **M-9 `uopNum = 8` in a 3-bit field.** Block §2.1: *"the 3-bit `uopNum` field holds values 0–7; 8 is the `maxSplitUopNum` count ceiling, not a field value."* How is an 8-uop instruction encoded? The spec never states the field encoding; as written a legal 8-uop instruction is unrepresentable. (Log2 encoding? `uopNum−1`? State it.)
- **M-10 Tier naming collision.** "Scaled" is used for two different things: §2.4's `MinimalLsqV2Config` (the "Scaled-down parity configuration", where `ORBSize = PSQSize/2`) and §2.2/§2.6's *"parity and **scaled** tiers keep `PSQSize/4`"*. The §2.2 `ORBSize` row's parenthetical ("minimal only; parity/scaled keep PSQSize/4") sits inside the "Scaled-down (§2.4)" column that shows `/2`. One vocabulary ("minimal / parity / VLEN-tiers") would remove the collision.
- **M-12 StoreSetCL partition argument rests on a superseded quote.** StoreSetCL §2's `state_storeList` row justifies "No `tid` DIMENSION" by quoting Parent §5 — *"Per-thread partitioning of all structures follows the v1 model"* — but Parent §5's SQ ruling explicitly **replaces** that sentence ("This replaces the former v1-model sentence — per-thread partitioning of all structures no longer holds"). Meanwhile within StoreSetCL itself: SSIT = one shared table (tid hashed in), LFST = shared with owner-tid field, `storeList` = "the caller's per-thread instance" — three different sharing forms, one of them justified by retired text. The SQ ruling's coverage of StoreSet structures should be stated once, in Parent §5's list.
- **M-15 Open assumed bound (the set's own admission).** MergeBuffer §1.1: the `cflow_return_beat`/`cflow_return_fault` bounds are *"≤ `LoadPorts` vector cflows **(assumed — no in-set derivation located for this bound; architect to confirm/derive)**"* (C-D12). A normative interface bound is an acknowledged open item.
- **M-17 Liveness-gate scope drift.** VSQ §3.3b(i) enumerates `sq_snap` as *"the primary carrier"* of the liveness gate and says the gate *"is stated at each consumer's own compare site — LRQ §3.2, RAW §3.3, StoreSet §3, RAR §3.3, LoadUnit §3.3"*; but RAW §3.2 #4/§3.3 P0, LRQ §3.2 and LoadUnit §3.3 (all 2026-10-26) **exempt `sq_snap`** from the gate (a frontier bound, no target entry) and RAW deleted its stale-release arm. VSQ §3.3b's enumeration/gate-scope text is stale relative to the exemption (RAR's `deq_not_block` over `lq_idx` remains gated, so the two "primary carriers" are now treated differently — worth one restated rule).
- **M-18 Normative dependence on a to-be-deleted v1 file.** LoadUnit §3.8 pins the shift-register latency ranges (`ISS_LAT ∈ [1,3]`, `L1_HIT_LAT`, `L2_HIT_LAT`) to `LQCoreCL_SubBlock_Spec.md` §3.13 — *"it lives in its own file … and is NOT edited here"* — while Block §8 deletes `LQCoreCL_SubBlock_Spec.md` at cutover. The constants must move into Block §2 (or LoadUnit §3.8) before cutover.

---

## 3. Low-severity findings

- **L-1 Line-number citations.** `Block :235`, `Block :50`, `RAW:37/RAR:35`, `LRQ :679`, `Block:709`, `ADR 0033 :367`, `Block §3.1:276`… are used as references across the set. The set itself records this as a defect class ("LRQ :679 not locatable", "Block:519 is a blank line at HEAD"). Cite sections, not lines.
- **L-2 Parent §7 stale W-row census** — "the W1a–W1f, W2–W24 wiring table" vs the 45-row census of §1.2b/§6 (W1a–W1g, W2–W25 + W26–W32 + 6 suffixed).
- **L-3 Structure nits** — §4 sub-block map rows numbered 2–15 with no row 1 (presumably the Block itself, unstated); Block §3.5 letters run (a) → unlettered table → (d) → (b) → (c); VSQ §3.2 #1b's list numbers 1,2,3 then restarts at 2,3.
- **L-4 Alias sprawl.** Each alias is individually "closed by design" but collectively large: `squashed_num`/`squashed_sq_idx`; two different `boundary_pos` (frozen `ic_squash` arg vs VLQ's live range bound); `sq_idx`/`sq_phys_idx`/`vsq_id`; `uopIdx`/`uop_idx`/`uop_id`; `raw-check-complete`/`raw_check_complete`/`check_complete`; `LqIdxW`/`LQIdxW`; `updateLFST`/`mark_store_addr_ready`. A single glossary (Block §0 already hosts several) covering all of them would let readers stop re-deriving which spelling is canonical.
- **L-5 Flag-id collisions.** The set documents `[g-21]` (grill flag) vs `ADR §20 G-21` (ruling), `[g-22]` double-booked between PSQ and StoreSetCL, `g-11` vs `g-L11` one character apart — with per-file §8 notes "for the register pass". One central id register would eliminate the class.
- **L-6 VLQ §3.5 re-glosses `is_not_before`** ("wrap-aware cyclic half-range over **VSQ ids** (`2·VSQSize`)") in a load-side section whose compares run at `LQIdW` — a second statement of Block §0's law using the form Block's Space row narrows.
- **L-7 Stale "to be wired" notes.** VLQ §1.1/§8 say `dst_initialised_set` rides "the Parent W-row (new) … the Parent owner's to number" although Parent W22 exists and names the port.
- **L-8 LRQ §3.3's candidate predicate** is 5-conjunct in the section text (`… ∧ ¬head_gated`) but 4-conjunct in §4's intra-pass restatement.
- **L-9 StoreUnit §3.1 #3** states the tlb_txn-full rule twice with different verbs ("re-presents `alloc_tlb_txn` at s0 until an id is granted — no NACK, no drop" vs "schedules a RETRY of the TLB transaction").
- **L-10 TB §6 `test_vec_uop_stub`**'s `execute_vec_load` payload list omits `field_idx`/`chunk_idx` while the `execute_vec_store` list includes them (Block §3.5(a): both carry them).
- **L-11 `MaxThreads = 1` vs the two-thread rules.** The only parameterized configuration has one thread (`TidW = 0`), yet SQ-Q1/Q10/Q12/Q13 write shared-structure rules for two threads ("both threads together", per-tid heads). The degeneracy is acknowledged once (Block §2.1) but the rules read as if two threads exist today.
- **L-12 `execute_store_data` v2 scalar payload retains `squashed=False`** while Block §3.1's note says "v2 drops `squashed`/`predicated`" (scoped to `execute_load`/`execute_store_addr`, but the note reads broadly).
- **L-13 "Globally youngest" vs per-owner.** Block §7's §20 G-25 bullet says *"`evict-youngest` takes the globally youngest PSQ entry"*, then its own SQ note and PSQ §3.6 say the exchange is *"strictly per-owner"* (SQ-Q13). The word "globally" should go (or be marked degenerate at 1 thread).
- **L-14 Parent §3.4's short formula restatements** (`visibility` = "…∧ ¬drained"; `retire_ready` = "¬(PSQ-resident ∧ check-complete)") omit the `sta_done` conjunct their own text says is load-bearing — the shorthand reads as if it contradicts the rule.

---

## 4. Duplication and redundancy (merge candidates)

**D-1 (the root cause): cross-file restatement of the same rules with full rationale.** The set's dominant content pattern is "state the rule at every site that touches it, with its reasoning and its ruling provenance". Representative counts from this read: the `sta_done`/pre-STA-vacuity rule (~12–15 sites across Block/PSQ/VSQ/Parent/StoreUnit/LoadUnit); the settled escape / placeholder carve-out / zero-participation `psLsElem = 0` carve-out (8–10 sites each); the two-cflow R4 cross-line rule (10+ sites); the per-cflow `write_addr` M6 rule (8 sites); the one-registration-per-cflow law (5 sites); the mark-and-drain G-42 rule (12+ sites); the W4/W4a/W4b attribution (6 sites). **Every contradiction found in this review (H-2, H-3, H-4, M-1..M-4, M-11, M-13, M-14, M-16, M-19) is a drifted copy of this kind.** The set already knows the cure — "cite, not restate" is its own stated discipline, and LQSupport's C20 strike (one strike home + citing sites) and VSQ §3.3b (rule home + consumer cites) are working models. **Recommendation:** for each of the ~10 highest-copy rules, designate exactly one normative home (most already claim one — "single home" phrases abound) and reduce sibling sites to one-line pointers; keep rationale and ruling history only at the home.

**D-2 `visibility` vs `retire_ready` (designed near-duplicate).** Parent §3.4 says the two are *"deliberately near-identical … they must not be deduplicated"* (different consumers: RAW key vs retire gate; different escapes: `¬drained` vs settled). The refusal is reasoned, but the pair's exact difference is itself restated differently in Block §0, PSQ §3.8, Parent §3.4 and VSQ §1.2. **Recommendation:** keep both frontiers if the consumers require them, but state the pair's relation (`retire_ready` = `visibility` minus the `¬drained` escape / plus the settled escape — whichever the intended relation is) in one place, and make the four short-form restatements quote it.

**D-3 Per-file §8 closure registers.** Every file carries a 30–150-line §8 of tombstones, closure provenance ("the grill closed four; the architect ruled the fifth at §18"), and "flagged to the register pass" notes. This is historical record duplicated 15 ways — and it is where the id collisions (L-5) breed. **Recommendation:** one central changelog/flag register (e.g. `docs/block_spec_cl/LSQv2_CHANGELOG.md` or a register under `superpowers/o3_execute/`); per-file §8 keeps only genuinely open items (today: M-15's assumed bound and the register-pass leftovers).

**D-4 Inline amendment history vs §7/§8 delta tables.** Both exist for the same edits: "2026-10-19 amendment (C-x)" blocks sit inline in normative sections while §7/§8 tables record the same rulings again. The inline blocks are what make the normative text unreadable (B-2). **Recommendation:** amendments land in §7/§8 (or the central changelog) only; normative sections carry the current rule.

**D-5 v1 spec files still in `block_spec_cl/`.** `LSQ_Block_Spec.md`, `LSQParentCL_SubBlock_Spec.md` (and the cited-but-deleted `LQCoreCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md`, `StoreSetCL_SubBlock_Spec.md`) are marked "deleted at cutover" yet remain beside their replacements, and are still cited as normative (M-18). A reader cannot tell live from dead without checking Block §8. **Recommendation:** move v1 files to a `block_spec_cl/_v1_retired/` folder (or head-mark them "SUPERSEDED — see LSQv2_*") before the next review cycle.

---

## 5. Clarity findings (form, not content)

- **B-1 Live rule vs history inseparable.** Typical §0 rows are 20–60-line single cells mixing the live rule, its rationale, its ruling provenance, and the text it replaced (with nested strike-throughs — e.g. PSQ §0's ADR §15 R4 bullet, MB §3.5, RAW §3.3's struck contradiction paragraph). A reader must mentally filter struck text to recover the rule. Pattern fix: rule sentence first, then "History:" — or move history to §7/§8 per D-4.
- **B-2 Nested supersessions inside single sentences.** e.g. Block §0's cross-line-store row contains three generations of struck text inside one definition; StoreUnit §0's `is_frag1` bullet has M5 → G-31 → C-C23 layered in one paragraph. Even a reviewer who knows the history cannot quickly state the current rule.
- **B-3 Cross-reference density.** A single sentence routinely cites 3–6 homes ("§0 I18 / PSQ §3.8 / §2.6 / §3.6 / VSQ §3.2 #1b / ADR §20 M1"), making it hard to tell which is normative and which is confirmation. The "cited, not restated" convention helps but is applied unevenly.
- **B-4 Positives to keep:** the per-file "one sentence" role summaries; the `Set / cleared by` column-head doctrine; the declared Template-B deviations; walk bounds/stop/resume statements (VLQ §3.3, PSQ §3.5/§3.8, RAW §3.3, StoreSetCL §3.4); the "Rejected" lists recording alternatives not taken; and the Q-9 hand-written-oracle discipline.

---

## 6. Logical coherence — what checks out

Stated for balance; these were traced end-to-end and hold together:
- **AMO-DRAIN empty-forward-window proof** (Block §6.3 / LoadUnit §3.9): pre-own-reserve `sq_snap` + strictly-older-only drain wait + SQ-half-first allocation ⇒ provably empty window; the STD gate (`amo_std_done`) composes with `C_ST` correctly ("neither subsumes the other").
- **Credit conservation**: four mutators (reserve / STA release / drain free / PSQ-computed cancel incl. the §20 G-1 residual) conserve exactly, and the zero-participation edge is correctly modeled as mutator 2's allocation-free edge (not a fifth).
- **Split law & `psLsElem ≤ nsLsElem`**: the natural-alignment invariant (VEC-1 `EEW=64` domain for whole-chunk; ADR §7 raise otherwise) genuinely guarantees "no flow straddles a line", which is what the credit argument rests on — and the spec says so.
- **ORB liveness**: promote-oldest/evict-youngest (per-owner) keeps the per-owner minimum PSQ-resident; the standing atomic exchange (G-25) closes the zero-credit circular wedge; the spec is careful to state the weaker (true) premise and disclaim the stronger false one.
- **Ring-distance + liveness gate** (VSQ §3.3b): assert + enumerated carriers + named lemmas + an honestly-stated residual class resolved by the gate rather than a hand-wave — the best-constructed argument in the set (subject to the M-17 scope drift).
- **Mark-and-drain (G-42)**: conserved resources (slots/credits) drain, non-conserved side effects fire at the mark — the dividing principle is stated once and applied consistently (StoreSetCL §3.4 is a good example).

---

## 7. Suggested remediation order

1. **Correct the four live contradictions** (H-2 SEW formula; H-3 wrap-aware membership at LQSupport §3.6 + quoters; H-4 `create_vec_load.data`; M-2/M-3/M-4's two-sided pairs) — each is a one-or-few-site text fix.
2. **Resolve the open specification items**: M-9 (`uopNum` encoding), M-15 (MB beat bound — derive or rule), M-5 (DTLBPorts census), M-18 (latency constants out of LQCoreCL).
3. **One-pass staleness sweep** for the by-construction classes: terms eliminated but still live (`ls_insts_free` M-13, `early_fired` M-14, "uop-granular" M-1, "subsumes" M-19, "flagged/pending" phrasings H-4/L-7), each with a set-wide grep rule stated as a live-use property (the set already has this pattern — LQSupport §6's `ByteMaskW` guard).
4. **Deduplication pass** on the top-10 copy-heavy rules (D-1), following the LQSupport-C20 / VSQ-§3.3b model; fold per-file §8 registers into one changelog (D-3, L-5).
5. **Clarity pass** (B-1/B-2): separate rule from history; retire inline amendment blocks into §7/§8; add the alias glossary (L-4).
6. **Housekeeping**: tier vocabulary (M-10), line-number citations (L-1), v1-file quarantine (D-5), Parent §7 census (L-2).

*End of review.*
