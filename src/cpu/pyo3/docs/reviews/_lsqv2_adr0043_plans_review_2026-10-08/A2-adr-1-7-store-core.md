# A2: ADR §1–§7 architecture fidelity (store/load core)

**Verdict:** 0 BLOCKER / 1 MAJOR / 7 MINOR

Scope: ADR 0043 lines 19–76 (§1 split hierarchy/bank geometry/Vector-STA coalescing/B-6 · §2 PSQ free-list + dispatch reservation + STA-time release + masked-off + B-mechanics · §2a drain order Q5 · §3 age matrix/link list · §4 forwarding+RAW key/two match sites/intra-uop guard · §5 ORB · §6 NSQ · §6a load-side VLQ/LRQ · §7 single-address/UQ-deleted/vector-unaligned · §7a nsLsElem/psLsElem), read against the §12–§20 amendments as the live authority. Every citation re-derived at HEAD 720fef444f. All paths relative to `docs/`.

---

## Findings

### A2-1 [MAJOR][CONSISTENCY] — RAW is a named ADR §20 M1 home but carries zero `sta_done`/M1 text, and its operative gloss still states the pre-M1 falsified rationale

ADR §20 M1 (`superpowers/o3_execute/adr/0043-...md:223`) rules that both retire-gate facts gain an explicit `sta_done` conjunct because the universals read vacuously TRUE pre-STA, and names its homes: "· RAW §1, LRQ §6/§0, StoreSetCL §8, StoreUnit §1/§4, VirtualStoreQueue §1/§2". The RAW spec contains **0 occurrences of `sta_done` and 0 of `M1`** (its two "M1" grep hits are the ids M14/M18). Worse, its §3.1 #1 states the exact reasoning M1 struck:

> `LSQv2_LoadQueueRAW_SubBlock_Spec.md:92` — `"Still invisible" = the older store is **neither (PSQ-resident ∧ its RAW check complete) nor drained** — which covers the **TLB-miss store** (no PSQ entry yet — allocation is at STA) ... with **ONE condition** (Block I18; PSQ §3.8).`

ADR: "`cflow-resident` ... and `raw_check_complete` ... are **empty-set universals**: a store that has not reached STA has **zero** cflows, so both read **TRUE**" (ADR:223).

Impact: RAW's operative key is `is_before(visibility_frontier, sq_snap)` — behavior is only correct because the parent's `visibility_frontier` row carries M1 (`LSQv2_LSQParentCL_SubBlock_Spec.md:165`). But RAW is where a reader (or a test author reconstructing the frontier from RAW's own gloss) re-derives the condition, and there the `sta_done` conjunct is absent while the "no PSQ entry yet ⇒ outside the PSQ" argument is presented as normative. Fix: add the one-line M1 note to RAW §1/§3.1 — "'still invisible' additionally requires `sta_done` (ADR §20 M1); the frontier read, not this gloss, is authoritative."

### A2-2 [MINOR][RECORD] — ADR §20 M1's remaining named homes carry no M1 record

`LRQ §6/§0` (`LSQv2_LoadQueueReplay_SubBlock_Spec.md`): M1 = 0 hits; its single `sta_done` mention (line 25) is the G-12 zero-participation context, and §6's `test_visibility_gate.py` pins only the R5 park-strike, not the pre-STA hold. `StoreSetCL §8`: M1 = 0 (all ten grep hits are the ids M11/M12). `VirtualStoreQueue §1/§2`: `sta_done` appears only at §3.2/§8 (line 282 is the G-3 cross-ref), not at the named §1/§2. All three consume published frontiers, so no behavioral hole — but the ADR's home list is unmet at three of six non-PSQ homes (PSQ and Parent and Block are full: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:246` "Each of the four carries the `sta_done` conjunct of ADR §20 M1", `LSQv2_Block_Spec.md:45`). Fix: one register line each in LRQ §6, StoreSetCL §8, VSQ §1/§2 recording M1 as cross-ref-consumed.

### A2-3 [MINOR][CLARITY] — Phantom citation "ADR §2.3" at 8 sites; ADR 0043 has no §2.3

`LSQv2_Block_Spec.md:176,196,205,240,245,676` and `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:99,374` all cite **`ADR §2.3`'s "independent of `PSQSize`"** as the ORB-size rationale (Block:245: "ADR §2.3's \"independent of `PSQSize`\" names the **dispatch→STA window**"). The ADR's numbered sections are §1, §2, §2a, §3…§20 — `grep -c '### 2.3' ADR = 0` — and ADR §20's ORBSize bullet itself concedes the pointer: "the ADR has **no** §2.3, so the former \"this section\" pointer was phantom" (ADR:230). The quoted sentence also survives nowhere in the current ADR (ADR §2 already carries the reconciled text, my slice line 31). One further ambiguity: Block:754 writes bare "§2.3's" inside an ADR-application table. Impact: a reader chasing the rationale lands on a nonexistent section — exactly the phantom class the ADR flagged. Fix: re-point all 8 to "ADR §2 (its dispatch→STA-window sentence, reconciled at §20) / §17 `g-2`".

### A2-4 [MINOR][CONSISTENCY] — Parent's `test_insert_routing.py` obligation states the two-term admission conjunction, omitting the head-priority conjunct the same file rules normative

> `LSQv2_LSQParentCL_SubBlock_Spec.md:257` — "the admission conjunction (`VSQ-free ∧ (free_credits ≥ nsLsElem ∨ NSQ-free)`; …)"

versus the normative form at `LSQv2_LSQParentCL_SubBlock_Spec.md:112`: "`VSQ-free ∧ (NSQ-empty ∨ free_credits ≥ head.nsLsElem) ∧ (free_credits ≥ nsLsElem ∨ NSQ-slot-free)` — the middle conjunct is the head-priority term RULED 2026-10-07", and §3.6 rule 3 (line 196) which declares the two-term "VSQ full OR NSQ full" slogan **STRUCK**. Authority: ADR §20 NSQ-head-priority (ADR:248) — "admission gains `∧ (NSQ empty ∨ the head's promotion fits this cycle)`". Impact: an implementer writing the test from §6's row asserts a conjunction that never pins rule 0, so a head-priority regression passes. Fix: quote the three-term form in the test row.

### A2-5 [MINOR][CONSISTENCY] — Block §0's `PSQCredits` row repeats §15 R1's pre-M2 rationale ("knows `nsLsElem` from `write_addr`") without the M2 keying

> `LSQv2_Block_Spec.md:39` — "The squash increment's AMOUNT is computed by the PSQ (ADR §15 R1: it knows `nsLsElem` from `write_addr` and `psLsElem` from its own allocations …); the VSQ carries no `credit_return` field — §2.6)."

ADR §20 M2 is precisely the ruling that this sentence is false: "§15 R1 ruled that 'the **PSQ** computes the whole cancel return — it knows `nsLsElem` (from `write_addr`)'. **For the class R1 exists to serve … neither term is available**" (ADR:224) — hence `reserve_credits` keyed by `vsq_id`. The corrected, complete form is at Block §2.6 (`LSQv2_Block_Spec.md:251`, "PLUS the latched residual `psLsElem_latched − k` … `reserve_credits` is keyed by `vsq_id`"), to which §0 defers. Impact: §0 is the vocabulary authority's first read; the stale clause is the literal defect M2 found, presented unmarked. Fix: swap the parenthetical to "from `nsLsElem_resv[vsq_id]` (admission-keyed, §20 M2) or `sta_nsLsElem[vsq_id]` (post-STA) — §2.6".

### A2-6 [MINOR][CLARITY] — Parent W3 says "the intra-uop guard's site is the RAW query P1 only" — reads as a one-site set against G-5's two

> `LSQv2_LSQParentCL_SubBlock_Spec.md:57` — "RAW `register` (per cflow; **the intra-uop guard's site is the RAW query P1 only — registration eligibility is the frontier test alone, ADR §14 G-5/H12**); PSQ `forward_query` (uniform line+bitmap key, Block §0)"

ADR §14 G-5 named Parent W3 as a home to align to the narrowed set: "ADR §4's list narrows to the forward CAM (PSQ §3.3) + the RAW query P1 (RAW §3.3)" (ADR:151). The row's intent (registration carries no guard) is correct, but "the guard's site is … P1 only" on its face denies the forward-CAM site, and the row's own `forward_query` clause names no guard. Every other home states two sites correctly (`LSQv2_Block_Spec.md:79` "match-site only, two sites"; `LSQv2_LoadUnit_SubBlock_Spec.md:26`; `LSQv2_LoadQueueRAW_SubBlock_Spec.md:93` "The guard is **a MATCH-site (P1) rule ONLY**"). Fix: rephrase W3 to "not a registration condition; the guard's two sites are PSQ §3.3 forward CAM + RAW §3.3 P1 (G-5)".

### A2-7 [MINOR][RECORD] — Spec asserts a strike of "the ADR §6 shorthand" that the ADR itself never marks in place

> `LSQv2_LSQParentCL_SubBlock_Spec.md:196` — "The sentence \"**VSQ full OR NSQ full**\" (the ADR §6 shorthand) is **STRUCK**"

ADR §6 (line 57) still reads, unmarked: "Dispatch's vector-store backpressure = VSQ full OR NSQ full." ADR §20's NSQ-head-priority ruling amends the mechanism (adds a conjunct) but carries no in-place `[SUPERSEDED]` marker on §6's sentence, while the spec claims the strike as done. Substance is right (§20 is live authority; specs implement it); the record is split — the spec documents a supersession the authority does not. Fix: add the in-place marker at ADR §6 (authority-side edit; no spec change).

---

## Coverage — mechanisms verified fully APPLIED at their homes

**(a) Free-counter ownership + exhaustive mutators + M2/G-1/M6 arithmetic — APPLIED.**
- Single owner: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:144` "**Single owner (ADR 0043 §12 R2).** `free_credits` … is the ONE `PSQCredits` storage site"; parent FF deleted (`LSQv2_LSQParentCL_SubBlock_Spec.md:95` `state_psq_credits` DELETED); Block census at `LSQv2_Block_Spec.md:251,622`.
- Exactly four mutators, all PSQ-side (`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:144`): W1 `reserve_credits(−nsLsElem)` keyed `vsq_id` (§20 M2 — payload `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` at PSQ:39, echoed at Parent:54 and VSQ:97); STA release `+(nsLsElem − psLsElem)` **once at the allocation-beginning call** (PSQ:98, PSQ:150, StoreUnit `test_sta_hit_effects` line 236); drain `+1`/pop (PSQ:212); cancel computed here (PSQ §3.7:242, three-branch incl. `psLsElem_latched − k` = ADR §20 G-1, indivisibility-not-assumed stated). G-9: ORB data-only adds no fifth mutator (PSQ:146). G-12/G-22 zero-participation release as mutator-2's allocation-free edge via listener row W19 (PSQ:47, PSQ:142; StoreUnit §3.1a:124). Full three-branch also restated at `LSQv2_Block_Spec.md:251`.

**(g) M6 per-cflow `write_addr` — APPLIED, no residual multi-slot form anywhere.**
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:152` "One call, one cflow … ONE slot per call … bound ≤ `storeAddrPorts + VStoreAddrPorts`"; the old `slots[…]`-payload bound struck in place at PSQ:154; caller adopted verbatim (`LSQv2_StoreUnit_SubBlock_Spec.md:68,135`); release-once at first call and `psLsElem`-cycle pipeline occupancy at StoreUnit:187/211; Block §6.4a step 2 and §6.2 step 2 align; LQSupport `test_psq_orb_freelist` line 153 derives `psLsElem` calls.

**(b) Two match sites only (G-5) — APPLIED at every home.** Block I16 (`LSQv2_Block_Spec.md:79`), LoadUnit §0/§3.9 (`LSQv2_LoadUnit_SubBlock_Spec.md:26,205,294`), RAW §0 + §3.3 P1 guard with "applied **here and only here**" and registration excluded (`LSQv2_LoadQueueRAW_SubBlock_Spec.md:93,113`), VectorLSQ cross-ref (line 164). "registration eligibility" appears only as the frontier test (RAW:92) or as struck text — no third site survives. (Parent W3 phrasing: A2-6.)

**(c) `sta_done` conjunct + drained/placeholder carve-outs (M1/G-2/G-3) — APPLIED at PSQ, Parent, Block, VSQ, StoreUnit** (RAW/register homes: A2-1/A2-2).
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:246` "Each of the four carries the `sta_done` conjunct of ADR §20 M1 — but not all four … the same way (ADR §20 G-2)"; `drained = sta_done ∧ (link list empty ∧ ORB-empty)` with mandatory placeholder carve-out (PSQ:251); `retire_ready` live-clause settled escape + fourth placeholder carve-out (PSQ:253); `visibility`'s pre-STA HOLDS / DRAINED LEAVES / EXCEPTING-AT-STA PASSES trichotomy (PSQ:253); `st_addr_ready` restates `sta_done` + stale/Nacked term (PSQ:249); G-12 `psLsElem = 0` settled reading (PSQ:255); set-edge at `write_addr` + admission-edge clear (G-3) at PSQ:81/140; Parent `visibility_frontier` row full M1 statement (Parent:165); Block §0 rows 45/46/49/50, I18 at Block:81, §6.4a step 5.

**(d) Link list explicit state (§20) — APPLIED.** `link_next` on PSQ entries (`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:120`), `link_head[vsq_id]` on the VSQ entry with PSQ as writer at the first `write_addr` (`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:80`), incremental threading in arrival order at PSQ:150 and PSQ §4:275, drain follows `link_head → next` (PSQ §3.5:198), VSQ mutation discipline names the PSQ writer (VSQ:90), `[link-head]` tombstone closed (VSQ:327). StoreUnit carries the corrected "head is the chain, not a map accessor" clause (StoreUnit:127).

**(e) Cross-line scalar = two cflows; UQ fully deleted; `nsLsElem = 2` — APPLIED.** No live `uq`/`uq_pending`/`xhold`/`paddr2`/`memory_type2` occurrence survives (grep: only tombstones). `LSQv2_StoreUnit_SubBlock_Spec.md:115` two one-slot calls; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:292` "There is NO UnalignQueue"; `nsLsElem = 2` for every scalar store at VSQ:78, Block:521, Parent:109/194, Block:604 conservation complement; vector-unaligned raises at StoreUnit:116 and LoadUnit:127 (`FaultInfo(addr_misaligned)`, no split). M5's `is_frag1` line-index + drain-stays-0 scoping carried (PSQ:122, StoreUnit:66, PSQ §3.9).

**(f) LRQ alloc-at-generation + `lrq_idx` return (R3 + R3-amendment) — APPLIED.** Birth at source (`LSQv2_LoadQueueReplay_SubBlock_Spec.md:106`), `generation_alloc` returns `[(lq_idx, lrq_idx)]` combinationally (LRQ:218 test + LoadUnit:71 callee row "returns `[(lq_idx, lrq_idx)]` combinationally"; latched as `lrq_entry_id` with named producer at LoadUnit:38/102), s3 `enqueue` is fate-only (LRQ:39, Parent W6b:61), generation-side hold `free_count ≥ k` atomic (LRQ:174, LoadUnit:118), `test_generation_handle.py` + `test_no_double_inflight.py` (LRQ:218-219), `rar_reg` deleted per G-4/g-L13 (LRQ:94).

**Other slice mechanisms verified APPLIED:**
- **§1** bank geometry (`banks = VLENB always`, `BankAddrW = log2(64/VLENB)` — Block:33/161, PSQ:15); line-membership coalescing + bank-conflict split law (StoreUnit §3.1a:122, LoadUnit §3.1a:117); B-6 operand set on both execute ports with shape per M4 (Block:374-377, StoreUnit:54, VectorLSQ:47-48, VectorLSQ:23 "VectorLSQ never reads a register"); replay from LRQ `resolved_addr` (LRQ:88) with G-6 nuke-refetch carve-out stated at LRQ §3.2a.
- **§2** masked-off allocates nothing + born-`vec_inactive` deleted (`LSQv2_VectorLSQ_SubBlock_Spec.md:102`; PSQ:210 struck no-op-pop classes); B-9 `VStdEntries` (Block:180); B-10 record replaced by §20's `ls_insts[]`/`LsInstEntries` with `VecUopEntries` tombstoned (VectorLSQ:28, Block:181-183).
- **§2a** VSQ-program-order drain, K = `DcacheWritePorts`, `storesInFlight` counts allocated cflows (PSQ:198, Block:217, Parent W10:65); R4 RETIRE/FREE two-pointer split with G-21 FREE-follows-RETIRE proof and M3 second trigger (`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:102-141`); I4 at uop granularity (Block:67).
- **§3** `age_matrix` owned by VSQ, consumed (not owned) by PSQ (VSQ:59, PSQ:83/167); per-entry `vsq_id` as parent pointer (PSQ:120).
- **§4** uniform `{line PA, bitmap}` key, coverage/no-merge, `C_SMF` wake promote-or-drain (PSQ §3.3:160-176), G-8's wake folded to `drain ∨ visibility` (PSQ:230, LRQ test_smf_wake:218), RAW line-granular one-slot-per-cflow (RAW:16).
- **§5** ORB bidirectional swap incl. addr-ready evictions, promote-oldest/evict-youngest with global-minimum invariant, reader-guard nine sites, `youngest_psq_record`, `free_credits` init `PSQSize + ORBSize`, no-forward + no-own-translate (with the §3.9 entry-driven re-translation carve-out correctly scoped per ADR §11/M5) — PSQ §3.6:222-238, PSQ:100, PSQ §0 liveness bullet:21.
- **§6** vector-only NSQ, VSQ-order promotion with STA+STD together, credits at promotion edge, scalar-IQ stall, withdrawn VLD-side NSQ, §20 head-priority admission term — Parent §3.6:192-197, Block §0 NSQ row:52 (slogan superseded: A2-7 is record-side only).
- **§6a** VLQ per-uop ledger + `mark_range_committed`/`vec_head` retired (`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:34-65`), LRQ = PSQ+ORB analog scalar-uniform (LRQ:13, Block:75/173), no load NSQ/ORB (Block:544), LRQSize independent (Block:257), per-uop MDP gates (Block:544).
- **§7/§7a** one address per entry (PSQ:132 struck `cross`/`paddr2`/`memory_type2`); `nsLsElem`/`psLsElem` naming at Block §0:32-37 with scalar=2 and E4a payloads carrying `nsLsElem` (StoreUnit:54, MergeBuffer:46).

**Not a defect (recorded so it is not re-raised):** ADR §2a's "retires/frees only when … drained" is superseded in place by §12 R4's RETIRE/FREE split, which the specs implement; ADR §5's "younger load may not complete until…" is re-scoped by §13 R5 (program-order hold + RAW nuke; row-6b struck at `LSQv2_LoadUnit_SubBlock_Spec.md:161`) — both follow the amendment rule.
