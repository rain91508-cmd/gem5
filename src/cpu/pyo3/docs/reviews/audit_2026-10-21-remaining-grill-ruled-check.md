# Audit 2026-10-21 — remaining grill items checked against the tree and the rulings

Scope: every remaining item from `triage_2026-10-19-consolidation-grill-list.md` (queue + re-verification set + held set), audited against the **working tree** (uncommitted landings included), the 15 `LSQv2_*.md` files + `DTLBProbeCL_SubBlock_Spec.md`, ADR 0043 (§10/§14/§20/CG families, always family-prefixed), and the MEMORY ruling record. Method per item: premise verified against current text first (line numbers re-grepped — triage cites drift), then ruling coverage checked by operative text, not by topic. Partial coverage is classified by the uncovered remainder.

**Counts (40 audit units): RULED 2 · RESOLVED-BY-TREE 16 · SELF-DECIDE 11 · NEEDS-RULING 11 · BLOCKED 0.**

Headline: of the 40, only 11 still need an architect ruling. 2 are already ruled and need only their landing (C-D02, C-C12(4)); 16 triage premises are false or already satisfied in the current tree; 11 are wording/cite/homekeeping fixes landable on judgment.

---

## C-E01 — canWB `allValid` gate vs exception entries

- Triage claim: Block's `canWB` gloss bars the mark for non-`allValid` uops while PSQ cursor eligibility `(allValid ∨ has_exception ∨ sc_failed)` promises it to exception/failed-SC entries — one side is dead and a head entry wedges.
- Classification: **RESOLVED-BY-TREE**
- Evidence: The walk gate has no `allValid` term (VSQ §3.2 #1b conjuncts = `executed` ∧ cflow-resident ∧ check-complete, the last "vacuous" for `has_exception`/NC per ADR §14 G-1); PSQ `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:196` states the operative rule — "The mark is set **regardless of `has_exception`** (an excepting store still retires and drains as a no-op pop)" — and :229 no-op-pops `has_exception`/`sc_failed` entries under the :223 eligibility, so the disjuncts are live, not dead (option (a)-for-exceptions / (c) outcome, already in text).
- Required action: Wording-only residue — strike/align the stale gloss sentence at `LSQv2_Block_Spec.md:50` ("`canWB` … is never set for a uop whose cflows are not `allValid`"), which still contradicts PSQ :196; no mechanism change.

## C-E06 — `drained` vs `drain_frontier` barrier term

- Triage claim: PSQ's `drained` definition lacks the barrier hold that Parent's `drain_frontier` asserts — same quantity with a missing term, or two quantities with the difference stated nowhere.
- Classification: **RESOLVED-BY-TREE**
- Evidence: `LSQv2_LSQParentCL_SubBlock_Spec.md:202` now states both halves explicitly: "`drained` is PSQ §3.5's definition (cited, not restated here — ADR §20 G-2 carve-out…)" and, separately, "**Barrier clause (PAR-12/BLK-06):** the row **also holds at a barrier VSQ entry until `barrier_processed`** … Advances on: … ∧ `barrier_processed` for a placeholder"; PSQ :277 defines `drained` = `sta_done ∧ (link list empty ∧ ORB-empty)` (ADR §20 G-2) with no barrier term.
- Required action: None — the distinction the triage found unstated is now written: one base quantity (PSQ-owned `drained`); the barrier hold is a publication-level clause on the parent's frontier row, not part of `drained`.

## C-E29 — `recovering` clear timing (three faces)

- Triage claim: `recovering`'s clear is stated at three literally different cycles (marks-written cycle / next cycle / cycle-after in the test) with R5's reconciliation written nowhere.
- Classification: **SELF-DECIDE**
- Evidence: All three faces persist — Parent :269 (§4.2) "clears the cycle the marks are written", :283 (§5) "`recovering` clears the next cycle and dispatch resumes", :303 (§6) "re-admitted the cycle after the mark pass" — but the mechanism is already ruled (ADR §20 G-42 one-cycle mark pass) and the reconciliation is mechanical under the set's own FF discipline: `state_recovery` commits at `@update_ff` (Parent :264), so write-in-mark-cycle ⇒ visible-clear next cycle ⇒ re-admission the cycle after; no functional choice remains between the triage's options.
- Required action: Editorial fix only — write the three-face convention into Parent §4.2 (FF-write cycle at :269 vs visible clear at :283 vs test expectation at :303), per triage option (a); no text's timing changes.

## C-E34 (shape-fields half) — uop shape record fields

- Triage claim: The VectorLSQ record's shape fields (`vecMode`, `eew`, `nf`, `vl`, `vstart`, `nsLsElem`, + `uopNum` read at free) may be unread — the per-field reader audit was never completed.
- Classification: **SELF-DECIDE**
- Evidence: Reader audit now completed from the tree. Premise partly stale: `nsLsElem` is already off the record (`LSQv2_VectorLSQ_SubBlock_Spec.md:81` — "genuinely per-uop … therefore **not** on this record"). Post-latch readers exist for exactly three fields: `rob_idx` (key + §3.5 #1 squash-range filter), `uopNum` (the LAST test `uopIdx == uopNum − 1` at both free edges, §3.2 #4 :120 / §3.3 #3), `valid` (the `ls_insts_free` admission gate). The 10 config fields (`vecMode`, `sew`, `eew`, `nf`, `fof`, `sext`, `vl`, `vstart`, `vma`, `vta`) have **no** post-latch reader anywhere in the set: §3.2 #2 (:118) "this block's record is never consulted for it" and §1.1 "nothing downstream reads the record after it" (shape rides the execute ports, ADR §20 M4 / §20 G-13); they are read only at the latch edge, from the payload, to derive `uopNum`.
- Required action: Homekeeping fix, no ruling needed — strike the 10 unread config fields from the `ls_insts[]` record at VectorLSQ §2 :81 (keep `valid`/`tid`/`rob_idx`/`uopNum`), and correct the contradicting lifetime justification at §3.2 #4 / §4 ("the config its siblings still read") to match §1.1/§3.2 #2.

## C-F05 — `vstart` boundary: raise vs vacuous

- Triage claim: Boundary conflict at `vstart == vl` — Block asserts `vstart ≤ vl` (raise on violation) while TB/MB texts say `vstart ≥ vl` completes vacuously as legal RVV.
- Classification: **RESOLVED-BY-TREE**
- Evidence: The split the triage recommends (option (a)) is the tree's operative behavior: raise iff `vstart > vl` — Block :416 #4 "`vstart ≤ vl`" contract assert, enforced at admission in VectorLSQ §3.1 #1 (:110), with TB negative cases driving exactly that trip (`LSQv2_TestbenchInjection_Spec.md:90` "`vstart > vl`", :184 test row); vacuous completion for admitted zero-participation uops — i.e. `vstart == vl` / `vl = 0` — per ADR §15 R2 / §20 G-12 (TB :188/:189; MergeBuffer §3.2; VectorLSQ §2 R2 note), since a `> vl` uop never passes the admission assert to reach the vacuous path.
- Required action: Wording-only residue — narrow the surviving `vstart ≥ vl` "legal RVV" phrasings (ADR §20 G-12 gloss; TB :188/:189; VectorLSQ §2 R2 note; MergeBuffer §3.2) to note `vstart > vl` is unreachable past the Block §3.5(a) #4 / VectorLSQ §3.1 #1 admission raise; no behavior change.

## C-F06 — `dst_initialised` consumer

- Triage claim: CG-3's ruled `dst_initialised_set` MB→VLQ port is wired and the VLQ records the flag, but no rule in VLQ/Parent/MB reads `dst_initialised` — a write-only signal.
- Classification: **NEEDS-RULING**
- Evidence: Ruled part: the wire only — CG-3 (MEMORY, 2026-10-15) "wire MB→VLQ port/W-row carrying first-arrival set", port shape `(tid, lq_idx)` simplified same day; ADR §20 G-35 (ADR :324) rules only that "the **VLQ records whether the destination has been initialised**". Uncovered remainder: a full-set grep finds no consumer — VLQ :70 (§2) states set/clear only, VLQ §6 carries no test observable for it, and unlike the sibling `retired` bit (:70, "No mechanism gates on this bit — record-only by design") no record-only statement exists for `dst_initialised`; Parent W22 (:100) routes it with no read site.
- Required action: Architect ruling needed, one question: name the consumer rule that reads `entries[i].dst_initialised` (what it gates/asserts, to what effect), or declare the flag record-only with a §6 test observable (the `retired`-bit precedent), or delete flag + port (revisiting CG-3).

## C-F13 — `nsLsElem`/`flowNum` single home

- Triage claim: `nsLsElem`/`flowNum` has a circular canonical home — Block §3.5(a) #1 defers to VectorLSQ §2, VectorLSQ §2 points back, and per-mode values are restated in both.
- Classification: **SELF-DECIDE**
- Evidence: Block:411 "`nsLsElem == flowNum(uop)` per the VectorLSQ spec §2 formula" plus a full per-mode restatement; VectorLSQ:84 "Flow count (`GenRealFlowNum` equivalent — the §3.5(a) #1 formula…)" under §2's heading at VectorLSQ:77 "Internal State and the Flow Count (normative)". The two tables agree value-for-value (`VLEN/EEW`; `VLENB/8`; `VLEN/EEW`), so no functional divergence. Partially ruled: ADR §17 `g-P9` makes VectorLSQ §2 the normative home for `UNIT_STRIDE_WHOLE` only (Block:774 "Cross-ref only — VectorLSQ §2/§3.1 #1/§3.4 is the mode's normative home"); the general home is unruled.
- Required action: Homekeeping fix per triage (a): make VectorLSQ §2 the single home, delete its §3.5(a) #1 back-pointer at :84, and reduce Block:411's per-mode restatement to a cite (retaining the `EEW = 64` domain clause that §17 `g-P9` requires Block to carry).

## C-C09 — orphan ports (`force_virt`, `dcache_va_probe_resp`, `l1_data`)

- Triage claim: Three orphan ports, each lacking a consumer; decide wire / mark reserved / delete for each.
- Classification: **NEEDS-RULING** (one of three parts resolved by tree)
- Evidence: The `dcache_va_probe_resp` part is RESOLVED-BY-TREE: DTLBProbeCL:82 declares it as this block's CalleeIfc and DTLBProbeCL:135 (§3.3, 2026-10-21 probe-attribution ruling) consumes it — "each response completes the channel's oldest outstanding probed request" — emitting `translate_result` at :139–140. The remainder is live: `force_virt` is carried on `insert_load`/`insert_store` (Block:321–322) and on `translate_req` (Block:339; DTLBProbeCL:42, default `False`, "overrides the CSR-derived `VMContext.force_virt` so the TB walker keys on it for hlv/hsv"), but the chain breaks mid-way — zero hits in LoadUnit/StoreUnit, their `translate_req` rows (LoadUnit:78, StoreUnit:72) omit it, Parent:129's `state_pending_lq` field list has no `force_virt`, and Parent:97 (W4a) takes "its declared default" on re-issue. `l1_data` is produced (DTLBProbeCL:139 `l1_data=data`) but no consumer reads it: LoadUnit:43/:143's s1 outcome is `(paddr, memory_type, l1_hit, epoch)` and its §2 `s1_l` latch holds no data field.
- Required action: Ruling question: must v2 deliver insert-carried `force_virt` (hlv/hsv, ADR 0039) through the pending table / execute payloads to `translate_req`, or is it reserved/deleted at the DTLB default? Wording residue once ruled: state at Block:328/DTLBProbeCL:88 that `l1_data` is carried on `translate_result` but unconsumed by LoadUnit (its data path is the PA channel).

## C-C10 — five undefined carriers

- Triage claim: Five undefined carriers — RAW `¬flushed[i]`, RAR/RAW `¬same-cycle-cancel`, RAR `data_valid` producer, the RAR Nack-owner conflict (`rar_full` vs `can_allocate`), and LRQ `lq_free_edge` with no port/mesh row.
- Classification: **NEEDS-RULING** (one part genuinely open; three parts wording-only; one part resolved)
- Evidence: (v) is RESOLVED-BY-TREE: Parent:58 mesh row — "LRQ §3.5 delivers it as a condition, not a port and not a combinational read" (LRQ:176; VLQ:219 "the §20 G-48 delivery by the ruled `lq_free_edge` form" — closed). (i)/(ii)/(iv) are wording-only residues: RAW:115 still uses `¬flushed[i]` with no `flushed` field in RAW §2, but ADR §20 G-42's mark + RAW §3.2 #2 ("dead to §3.3's P0 `allocated[i]` gate") and RAW:141's order (squash_cancel applied before P0) already define the behavior; `same-cycle-cancel` (RAR:91, RAW:96) is defined nowhere, but both files' intra-pass orders (RAR:136, RAW:141) apply `pending_squash_cancel` before alloc evaluation; RAR:58 §1.3 labels `rar_full` "LoadUnit s2 (Nack → `C_RAR`)" while RAR:94 §3.1 #4 Nacks only on `¬free_list.can_allocate` and RAR:124 §3.5 documents `rar_full` as margin/wake — LoadUnit never reads `rar_full`. (iii) is genuinely open: `data_valid` rides `alloc_and_query` (RAR:45) and gates the born-released fold (RAR:93 "`data_valid ∧ (release line-matches this cycle ∨ last cycle)`"), but LoadUnit §3.3 #2 (:155) states the s2 bundle with no computation of it, and LoadUnit:82 merely forwards "RAR §1 payloads".
- Required action: Ruling question (iii only): what event/value does LoadUnit s2 present as `data_valid` on `alloc_and_query`? Self-decide landings for the rest: drop `¬flushed[i]` at RAW:115 in favour of the G-42 mark/`allocated` gate; define `same-cycle-cancel` as "the req's instruction is in this pass's `pending_squash_cancel` range (§20 G-38 test)" at RAR §3.1 #1 / RAW §3.1 #1; fix RAR §1.3's consumer label so `rar_full` is wake/status only and §3.1 #4's `can_allocate` is the sole Nack owner. No action on (v).

## C-C11 part (c) — W4/W4b arbiter

- Triage claim: Parent W4 and W4b fire the same 1-call/cycle RAW `store_addr_writeback` port with no arbiter/priority named; options were (a) name an arbiter, (b) state RAW's P0 merge absorbs the collision, (c) prove W4/W4b never fire same-cycle.
- Classification: **RESOLVED-BY-TREE**
- Evidence: Option (b) is verified in the current tree, so neither an arbiter nor mutual exclusion is needed (the three sites are independent producers — STA s1, PSQ promotion, PSQ §3.9 fresh-result — and can coincide). Parent:98 (W4b): "a single shared call taken by three producers… the one-call bound is a capacity statement about the callee"; RAW:48: the per-call capacity is "sized to dominate the three-site census stated in §3.3"; RAW:113 (§3.3 census): site 1 ≤ `storeAddrPorts+VStoreAddrPorts`, site 2 ≤ `DcacheWritePorts+storeAddrPorts+VStoreAddrPorts`, site 3 ≤ `storeAddrPorts+VStoreAddrPorts+1`, sum = 11 at parity vs `P0Slots = MaxFlowNum + storeAddrPorts` = 18 — "a contributor that cannot enter P1 this cycle waits its turn in a free `p0` slot, so nothing is dropped"; RAW:135 (§4): "a merged call of up to `P0Slots` contributors".
- Required action: No mechanism action. Wording-only residue: Parent W4 (:76) / W4b (:98) should cite RAW §3.3's three-site census as the merge statement, since neither row currently points at it.

## C-C12 part (2) — StoreUnit `entry_id` source at STD accept

- Triage claim: StoreUnit's scalar STD accept calls `write_data(tid, entry_id, …)` with no stated source for `entry_id`, and no §2 field stores an `entry_id` resolver; the vector loop's disclaimers bar the uop-map and VSQ link-head routes.
- Classification: **NEEDS-RULING**
- Evidence: StoreUnit:164 (§3.3 #1) calls "`write_data(tid, entry_id, byte_lanes, data, …)`" with no producer for `entry_id`; StoreUnit §2 (:100–115) has per-`vsq_id` records only for `sc_rec`/`amo_rec`/`fault_latch` — nothing latches `write_addr`'s returned id(s) for the STD side (StoreUnit:57 notes the entry id "is returned at s1" — to the STA pass). The STD-before-STA case is covered PSQ-side by the early form (PSQ:48, PSQ:173: "`(tid, vsq_id, vs_value[VLEN])`… temp-stores the uop's data in an ORB data-only entry"), but §3.3 #1 never invokes it, and the STA-before-STD case — including a cross-line store's two ids and byte split — has no carrier. PSQ:173 / StoreUnit:187: the routing reads the entry's own element set, "not a uop-level map and not via any VSQ link-head indirection". No ADR ruling covers this (ADR §20's `write_data` ruling, ADR:262, fixes only the signature).
- Required action: Ruling question: what supplies `entry_id` at scalar STD accept when STA has already allocated (and the two ids/byte split for a cross-line store) — a new StoreUnit §2 per-`vsq_id` latch of `write_addr`'s returned ids, or another carrier, given `execute_store_data`'s producer cannot know a PSQ entry id?

## C-C12 part (4) — StoreUnit dangling RETRY arm

- Triage claim: StoreUnit :120's "a full table returns no id and the pass takes the RETRY arm stated below" points at RETRY-arm text that exists nowhere else in StoreUnit, with no §2 retry/hold state.
- Classification: **RULED**
- Evidence: ADR §20 G-11 (iv) (ADR:274): "table full ⇒ the requester schedules a RETRY of the TLB transaction — back-pressure, never a dropped or orphaned translate", with the slot "NOT freed on kill — only once the response it issued has landed and been matched-and-dropped (§20 G-16)" and the no-wedge argument ("slots drain on the DTLB's own answer, which always comes"). Landed at PSQ:101 "Full ⇒ RETRY (§20 G-11 (iv)/(v))… the requester schedules a RETRY of the TLB transaction — back-pressure at the issue side" and PSQ:46 (`alloc_tlb_txn` row). StoreUnit:126 restates the substance ("Table full ⇒ this pass schedules a RETRY of the TLB transaction — back-pressure at issue") but its "RETRY arm stated below" pointer is still dangling — no arm text follows in the file.
- Required action: Landing only, at StoreUnit §3.1 #3: replace the dangling pointer with the arm in place — the pass re-presents `alloc_tlb_txn` at s0 until an id is granted (no NACK, no drop, no bounded counter; the bound is §20 G-16's slot drain on DTLB answers). No new §2 hold field is required by the ruling.

## C-C14 — s2 fan-in unspecified

- Triage claim: LoadUnit §3.3 #2's s2 query bundle (RAR `alloc_and_query`, RAW `register`, PSQ `forward_query` — one call each per I5) has no per-cycle assembler across the LoadPorts instances, unlike §3.1a's `generation_alloc` union; decide per-instance interfaces vs shared port + assembler/arbiter.
- Classification: **SELF-DECIDE**
- Evidence: Not covered by a ruling: ADR §20 G-52 (ADR:358) enumerates its multi-call cases (`write_addr`, `alloc_tlb_txn` multi-interface; `fu_real_complete` consolidate) and the s2 bundle is not among them, so the F6-4 per-STA-lane precedent does not decide this case. The tree already presupposes the shared-vec form at every callee — RAR:45, RAW:47, PSQ:49 each declare one call with `reqs ≤ LoadPorts` and a per-req `slot` field; Parent:75 (W3) states the same form — so per-instance interfaces (triage (a)) would contradict three callee tables and §20 G-52's no-multi-call rule. No arbiter is needed by construction: LoadUnit:11/:19–24 — `LoadPorts` independent instances, one pass per instance per stage, and vector cflows ride an instance pass (§1.0 s0 arbitration row 3), so each instance contributes ≤ 1 req per query port per cycle into a disjoint slot.
- Required action: Wording fix at LoadUnit §3.3 #2 (and §1.2's RAR/RAW/PSQ rows): state that the s2 bundle is one block-level call per query port per cycle, formed from the instances with `slot` = the presenting instance's index (responses return on `resp[slot]` to that instance) — shared port, no assembler/arbiter, no priority.

## C-C15 — generation gate omits `sq_empty`/`mdp_wakeup`

- Triage claim: LoadUnit §3.3 generation gate omits the `sq_empty`/`mdp_wakeup` disjuncts present in LRQ §3.2's wake table.
- Classification: **RESOLVED-BY-TREE**
- Evidence: LoadUnit:98 — "`sq_empty` (M5) is *not* read here: it is the parent's publication of store-side liveness, consumed only by the LRQ's `C_FF`/`C_MA`/`C_ST` wake disjuncts (LRQ §1.2/§3.2)"; LoadUnit:154 (§3.3 itself) — "W14's `mdp_wakeup` event and the frontier polls wake either form (LRQ §3.2)", i.e. `mdp_wakeup` is named only as a wake, never as a gate condition; the wake forms themselves are LRQ:141 (`C_FF … ∨ sq_empty`), LRQ:143 (`C_MA … ∨ mdp_wakeup-hit ∨ sq_empty`), LRQ:144 (`C_ST … ∨ sq_empty`). The generation-vs-wake split the triage recommends (option b) is already stated.
- Required action: None — the rationale sits at LoadUnit §1.3:98 and §3.3:154, the two sites a reader checks.

## C-C16 — row 3 can revoke a not-yet-allocated RAR registration

- Triage claim: LoadUnit §3.4 row 3 (replay → revoke RAR/RAW registrations) evaluates before row 5b (hold until RAR response slot valid), so a replay can revoke a RAR registration whose `alloc_id` has not yet landed.
- Classification: **NEEDS-RULING**
- Evidence: Ruled part: ADR §20 G-37 (ADR:328 — allocation ≤LoadPorts parallel, query ≤1/cycle staged) and §20 G-51 (ADR:356 — "the LoadUnit parks at s3 until its RAR slot is valid"; Homes: LoadUnit §3.4 "rows 5/6, the hold row") cover completion/hold only. Uncovered: LoadUnit:160-162's table is "evaluated in priority order; the first matching row wins", row 3 at LoadUnit:168 ("revoke this pass's RAR/RAW registrations") outranks row 5b at LoadUnit:171; RAR:47 `revoke` takes "entry ids … from the query response (§1.2)" and RAR:52 `resp[slot]` is "valid the cycle after that request's query is scanned", while the allocation itself lands at edge N (RAR:115, RAR:130) — so the entry exists RAR-side but the LoadUnit has no id to revoke when a row-3 cause (the reachable ones are `C_FF`/`C_SMF` from `forward_resp`; s1/s2 causes either skip the query bundle, LoadUnit:155, or Nack with `alloc_id=None`) fires on a staged query. LoadUnit:183's park exit ("leave park into row 3, revoking the held registrations") likewise states no RAR-slot-valid precondition.
- Required action: Ruling needed: when a row-3 replay cause fires while `resp[slot]` is not yet valid, is row 3 gated on response-valid (option a, replay delayed by query latency, no new state) or does a pending-revoke fire when the `alloc_id` lands (option b, new state)?

## C-C21 — `amo_op` has no carrier

- Triage claim: StoreUnit's `amo_rec` write needs `amo_op` (and named `rs2`), but no input port carries `amo_op`.
- Classification: **NEEDS-RULING**
- Evidence: Premise confirmed in current tree: StoreUnit:110 `amo_rec[vsq_id]` written at STD accept as `{rs2, amo_op, size, old, fired}` and StoreUnit:166 computes `new = f(old, rs2)`; but StoreUnit:57 `execute_store_addr` flags are `{is_sc, is_atomic, is_release, is_cbo, cbo_class, barrier}` (no `amo_op`), StoreUnit:59 `execute_store_data` is `(tid, vsq_id, data, squashed=False)` (unnamed `data`, no `amo_op`), StoreUnit:61 `amo_old_value` is `(sq_phys_idx, data, size)`. `amo_op` does reach the LSQ at dispatch — Block:322 `insert_store(…, amo_op, …)` — but no onward carrier is stated: the Q-5′ record's field list (Parent:129, Parent:246) is `{valid, lq_idx, rob_idx, uop_idx, sq_snap, ss_dep, aq_class, strictly_ordered, pc, is_vector_uop, amo_sq_phys_idx, sc_rec_ref, mb_index}` (no `amo_op`). ADR §10 C-2 (ADR:102-104) rules the `amo_rec` contents and the RMW hook but never names `amo_op`'s carrier into StoreUnit.
- Required action: Ruling needed: which input carries `amo_op` to the STD-accept write — (a) `execute_store_addr` flags, latched STA→STD, or (b) the `execute_store_data` payload with `data` renamed `rs2` (triage recommendation)?

## C-D04 — combined generation bound (16+3=19 > 16)

- Triage claim: Combined per-cycle generation (vector 16 + scalar 3 = 19) exceeds the `alloc_width = MaxFlowNum = 16` bound, defeating "k > MaxFlowNum unreachable".
- Classification: **NEEDS-RULING**
- Evidence: Ruled part: ADR §16 `g-1`/`g-P6` (ADR:190) — "cflow generation is paced at 1 cflow/cycle per pipeline (`FlowIssueRate = 1`); the LRQ FreeList `alloc_width = MaxFlowNum` (one uop's whole set reserved atomically)". Uncovered: that ruling's unreachability argument is per-uop only — LQSupport:41 "`k > MaxFlowNum` is unreachable by construction (a uop's cflow count ≤ its flow count)"; but LRQ:44's `generation_alloc` arbitration makes k the multi-source union: "covers the union of all sources' generation sets for that cycle … k is the union's total", with payload bound `≤ MaxFlowNum`, and LQSupport:36 `do_allocate` is `count ≤ alloc_width`. Sources can coincide on the face of the specs: Block:243 `LoadPorts = 3` scalar accepts/cycle plus Block:253 `VLoadPorts = 1` vector accept/cycle, and no text states vector and scalar generation never coincide. Residue inconsistency: Block:684 still states the multi-generator case as "k = cflows generating this cycle ≤ `LoadPorts`".
- Required action: Ruling needed: what bounds the combined per-cycle union, and is vector+scalar same-cycle generation reachable — record an explicit non-coincidence/serialization assumption (option b), widen the bound to 19 (option c), or prove the bound from the dispatch model (option a)?

## C-D10 — ORB occupancy not metered by credits

- Triage claim: ORB data-only entries consume ORB slots but no credits (§14 G-9), so credits do not meter ORB occupancy and no ORB-full rule exists for data-only allocation.
- Classification: **NEEDS-RULING**
- Evidence: Premise confirmed: PSQ:33 `ORBSize = 16` parity; PSQ:110 `free_credits` init `PSQSize + ORBSize` = 80; PSQ:161 — "an ORB data-only entry adds no fifth mutator (ADR §14 G-9) … gets its slot from the ORB free list but takes no new credit decrement: it draws on the uop's already-reserved `nsLsElem` pool"; ADR §14 G-9 (ADR:162) operative text covers credit only: "no new decrement — it draws from the uop's already-reserved `nsLsElem` pool". PSQ:173 states the data-only entry's two-event free rule (consumed at STA, or squash) and PSQ:243 lists data-only as an ORB entry kind, but neither PSQ §3.2/§3.6 nor StoreUnit:186 (STD-before-STA early form) states any backpressure, hold, or Nack when `orb_free_list` is empty — `write_data` (PSQ:48) declares no response/Nack arm.
- Required action: Ruling needed: what backpressures data-only allocation when the ORB is full — explicit ORB occupancy counter + ORB-full hold/Nack at the early `write_data` (option a; option b, charging credits, is foreclosed by §14 G-9)?

## C-D11 — 1/cycle shared `do_allocate` vs 3/cycle PSQ demand

- Triage claim: LQSupport's shared `do_allocate` is 1 call/cycle, yet PSQ STA-time allocation demands up to 3 `do_allocate(1)` calls/cycle (one per `write_addr`, ≤ `storeAddrPorts + VStoreAddrPorts` = 3).
- Classification: **SELF-DECIDE**
- Evidence: LQSupport:36 `do_allocate` bound "1/cycle, `count ≤ alloc_width`"; PSQ:47 `write_addr` bound "≤ `storeAddrPorts + VStoreAddrPorts` calls/cycle" with one slot per call; LQSupport:40 "the PSQ instance's `do_allocate` sees `count = 1` on every call" and LQSupport:173 "one `do_allocate(1)` per `write_addr` call". The conflicting call shape is already foreclosed by ruled constraints: ADR §20 G-52 (ADR:358) "Multi-call is NOT allowed — it is not hardware implementable", and serializing would break §20 M6's 3-call/cycle STA form; the batched form is functionally identical (same slots, same order — LQSupport:34's `can_allocate` already accounts `prior_confirmed_this_cycle` offsets within one cycle, and `headPtr += count` at the edge is count-additive).
- Required action: Fix (no ruling): state at LQSupport:173 and LQSupport:128's PSQ consumer sentence that PSQ aggregates each cycle's `write_addr` allocations into ONE `do_allocate(count)` per FreeList instance per cycle (count = that cycle's allocations from that list, ≤ 3 ≤ `alloc_width`), with per-call `allocate_slot(offset)` previews; reword "one `do_allocate(1)` per `write_addr` call" accordingly.

## C-G01 — `write_addr` port dedication vs sharing

- Triage claim: F6-4 made `write_addr` multi-interface (one port per STA lane, "2 scalar + 1 vector at parity"), but nothing states whether the port set is producer-dedicated or a shared pool with arbitration when scalar/vector STA producers collide.
- Classification: **NEEDS-RULING**
- Evidence: Port *shape* is ruled — ADR §20 G-52(a) (ADR:358): "one `write_addr` port per STA lane (2 scalar + 1 vector at parity), ≤1 call/port/cycle, payload unchanged; the port count is configurable, not fixed at 3" (also §20 M6, Block:849; PSQ:47 bound "≤ `storeAddrPorts + VStoreAddrPorts` calls/cycle"). The *budgeting* question is uncovered: no spec/ADR text says "dedicated" or names a PSQ-side write_addr arbiter (grep: zero hits), and the only arbitration in the set is issue-side — StoreUnit:44–49 gives one STA instance both sources at fixed priority (1 = vector, 2 = scalar), which does not state whether that sharing extends to the PSQ port set.
- Required action: Architect question — are the write_addr ports bound 1:1 to STA lanes (producer-dedicated at parity, no PSQ-side arbitration), or a shared pool needing a named arbiter + priority + starvation rule?

## C-G03 — `ic_free_lrq_entries`: internal, routed, or dropped

- Triage claim: LRQ defines `ic_free_lrq_entries` ("out", CalleeIfcCL) as its echo of `ic_squash` delivering `lq_free_edge`; unclear whether it is LRQ-internal, a parent-routed edge with a consumer, or should be dropped.
- Classification: **RESOLVED-BY-TREE**
- Evidence: Premise is stale — `ic_free_lrq_entries` has zero grep hits across all 15 LSQv2 files + DTLBProbeCL (same stale-vocabulary class verified in the 2026-10-20 C-G06 session for `ic_free_lrq_entries`/`born-selectable`/`state_free_entries`); LRQ §1.1's port list (LRQ:41–51) contains no such port. The successor mechanism is already landed: LRQ:170 "Free ownership — one free per entry, owned by this squash (C-G06 — RULED 2026-10-20, option (a): LRQ owns the free)" and LRQ:176 delivers `lq_free_edge(lq_idx)` as a condition; Parent:58 states it verbatim: "LRQ §3.5 delivers it as a condition, not a port and not a combinational read … the in-LSQ echo counter is REJECTED."
- Required action: None — close the triage entry as stale; the echo-port framing is already dropped and the free is stated directly on `squash_cancel`/`lq_free_edge`.

## C-G05 — P0-full behavior

- Triage claim: RAW `p0[]` is sized "`P0Slots ≥ LoadPorts`", P0 takes 1/cycle per `defer_query` fire, claimed peak is 11/cycle, and no full-case behavior is stated.
- Classification: **RESOLVED-BY-TREE**
- Evidence: All three premise parts are false in the current tree: `defer_query` has zero hits in the set (the driver is `store_addr_writeback`); RAW:87 sizes "`P0Slots = MaxFlowNum + storeAddrPorts`" = 16 + 2 = 18, not ≥ LoadPorts; RAW:113 (§3.3 census) derives the legal worst-case arrival as "`3·(storeAddrPorts + VStoreAddrPorts) + DcacheWritePorts + 1` = 11 at parity and at MinimalLsqV2Config … 18 ≥ 11 at both tiers — the retained capacity dominates … nothing is dropped", with excess contributors staged in a free `p0` slot behind the 1/cycle P1 admission (RAW:87, `p0_occupied`/`p0_age`). This is triage option (c), bounded-by-construction, landed via H16 with the owed proof in the text.
- Required action: None — the full case is bounded by construction (18 ≥ 11, staging, never dropped); tests already named at RAW §6 (`test_staging_p0.py`, `test_merged_call_bound.py`).

## C-G13 (tie-break half) — `pbmt_map` tie-break rule

- Triage claim: (Tie-break half only) The `pbmt_map` tie-break rule for overlapping entries is not stated anywhere.
- Classification: **NEEDS-RULING**
- Evidence: Still true for `pbmt_map` specifically: its only definition in the set is TestbenchInjection:68 — "`pbmt_map(list_of_{vaddr_or_pte_tag, pbmt})` — the TB MMU walker returns the given PBMT value in `translate_result` for matching translations" — with no order rule for multiple matches; no ADR §10/§14/§20/CG ruling or MEMORY entry mentions `pbmt_map`. The set's only tie-break is scoped to the sibling table: Block:270 (§2.5) "`PMA_REGIONS` … ordered list … (last match wins)" and TestbenchInjection:71 "Regions may overlap — last match wins (Block §2.5)" — both name PMA regions, not `pbmt_map`, and the triage's tentative option (a) first-match would contradict that in-set convention, so analogy alone does not settle it.
- Required action: Architect question — when ≥2 `pbmt_map` entries match one translation, which PBMT wins: first-in-list, last-in-list (the §2.5 PMA_REGIONS convention), or most-specific region?

## C-G18 — LSQ insert payload: Block :311 vs Parent :126

- Triage claim: Block carries the LSQ insert payload as a spec row and Parent carries it as a note, and the set never states whether the two describe the identical payload.
- Classification: **RESOLVED-BY-TREE**
- Evidence: Field-by-field verification against the current tree: they are identical. Block:321 `insert_load` = `(seqnum, tid, pc, strictly_ordered, is_atomic, mem_size, is_lr, is_data_prefetch, dest_phys_reg, is_signed, is_acquire, sq_idx, force_virt, rob_idx, alloc_no, dispatch_slot, sre_id)` + `{cluster_id, iq_local_id}` + `VecLSQUop` → `lq_idx`, and Parent:92 (W18a) restates that exact tuple in the same order with the same additions and cites "(Block §3.1)"; Block:322 `insert_store` = `(seqnum, tid, pc, is_atomic, mem_size, is_sc, is_fence_store, cache_maintenance, cbo_type, is_release, barrier, dest_phys_reg, amo_op, force_virt, rob_idx, alloc_no, dispatch_slot)` + pair + `VecLSQUop` → `sq_idx`, likewise restated verbatim at Parent:92 with a "(Block §3.1)" cite. This is triage option (a), already satisfied in substance.
- Required action: No payload change; wording-only residue (optional) — W18a could replace the verbatim restatement with a pure cite of Block §3.1 to prevent future drift.

## C-G19 — pending-slot index space owner

- Triage claim: LoadUnit §3.3 #2 (the query bundle) uses pending-slot (`resp[slot]`) indices, but no spec text states which structure owns that index space (allocates/retires the indices).
- Classification: **SELF-DECIDE**
- Evidence: No ownership sentence exists, but the payload shape leaves exactly one possible minter, verified by grep: `slot` appears as the first field of a request tuple only on LoadUnit-s2 calls — RAR:45 `alloc_and_query` (caller "LoadUnit s2 (W3)"), RAW:47 `register` (caller "LoadUnit s2 (W3)"), PSQ:49 `forward_query` (caller "LoadUnit s2 (W3)"), all mirrored at Parent:75 (W3); the callees only index by it (RAR:52 `resp[slot]`, RAW:54 `resp[slot]`, PSQ:61 `forward_resp[slot]`). No other structure mints `slot` anywhere in the set, so triage option (a) is forced by the existing payloads — no design choice remains.
- Required action: Wording-only landing — add one sentence at LoadUnit §3.3 #2 (cross-cited at RAR §1.2 / RAW §1.2 / PSQ §1.1) stating LoadUnit allocates the per-call slot indices (one per req, ≤ `LoadPorts`) and retires each on `resp[slot]` consumption at s3; callees only index their response buffers by it.

## C-I16 — plan-set authority rung

- Triage claim: Plan-set authority rung R9/S3 is open — no document rung says which document is authoritative for the plan set.
- Classification: **RESOLVED-BY-TREE**
- Evidence: LSQv2_Block_Spec.md:17 (repeated :304, §3.7 :475): "Authority order: plan-set R9 > spec-set S3 > this block spec > sub-block specs; ADR 0043 (2026-10-04, Q1–Q40) supersedes the plan-set's vector sections and wins over any lower text it conflicts with." ADR 0043:13 names the plan-set document itself (`docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md` (§3, Rev S3)). A rung exists and assigns authority — the premise is false in the current tree; the triage's single-document options (Parent/Block/ADR §20) do not match the already-stated multi-level order.
- Required action: None. Do not land the Parent-authoritative option; the stated order stands.

## C-J13 — SC two deciders

- Triage claim: Commit text and StoreSet text both claim the store-conditional success decision; name the single decider.
- Classification: **RESOLVED-BY-TREE**
- Evidence: LSQv2_StoreSetCL_SubBlock_Spec.md contains no SC-decision claim at all (0 hits for `sc_eval` / SC verdict / store-conditional). The sole in-set decider is the StoreUnit: LSQv2_StoreUnit_SubBlock_Spec.md:93 "Own reservation registers (§3.4 — `rsv` and `sc_rec`'s local `addr_valid`…)"; :174 `sc_eval` is "armed intent, never a single-shot"; :179 "SC verdict — three terms (C-6)": `rsv.valid ∧ same_line(…) ∧ is_after(…)`. The Commit side only arms: Parent :108 (W30) "Commit router → StoreUnit — `sc_eval(tid, rob_idx)` — armed intent … the StoreUnit polls locally and self-clears."
- Required action: None in the LSQv2 set — StoreUnit decides, Commit/parent only arms. Caveat: Commit_Block_Spec.md is a neighbor outside the audit's allowed sources, so its current text was not verified; any residual claim there is neighbor wording, not an LSQv2 defect.

## C-K09 — v1 retention scope (covers C-K01–C-K08)

- Triage claim: v1 files are marked "deleted" but still cited elsewhere ("6 live refs" unconfirmed); decide delete-now vs retain as non-normative history.
- Classification: **RESOLVED-BY-TREE**
- Evidence: Retention-as-history (triage option (b)) is already the landed state: every named v1 file carries a SUPERSEDED tombstone — LSQ_Block_Spec.md:3, StoreSetCL_SubBlock_Spec.md:3, SQStoreCL_SubBlock_Spec.md:3, MemDepUnit_Block_Spec.md:12 — each "retained as historical record only — do not implement from it," pointing at its LSQv2 replacement (this also supplies the C-K01–C-K08 one-line tombstones in substance). LSQv2-set citations of v1 files are §7 v1-delta/historical rows, not live normative refs. Deletion timing is already stated: LSQv2_Block_Spec.md:18 "v1 code and specs live untouched until cutover (Batch 8); … v1 is deleted," :722 cutover gate, §8 (:727–735) disposition rows "deleted — replaced by…".
- Required action: None now; file deletion is a Batch-8 cutover act, not a grill decision. (Consistent with the MEMORY 2026-10-19 scope ruling: v1 files are out of the LSQv2 landing scope.)

## C-B08 — RAR/RAW/LRQ squash-free key (re-verification)

- Triage claim: Correct Block :588's tail — RAR/RAW/LRQ free by the boundary slot's emitted `lq_snap` frontier, not by boundary-instruction range membership on `rob_idx`.
- Classification: **SELF-DECIDE**
- Evidence: Triage premise is half-wrong (parent's doubt confirmed). Parent :158 (order 4, RAR/RAW): "entries are freed by their `rob_idx`'s membership in the squashed instruction range" — payloads confirm: LSQv2_LoadQueueRAR_SubBlock_Spec.md:48 and LSQv2_LoadQueueRAW_SubBlock_Spec.md:50 `squash_cancel(tid, boundary_rob_idx, include_inst)`. Only the LRQ takes `lq_snap`: Parent :159 (order 5); LSQv2_LoadQueueReplay_SubBlock_Spec.md:47 `squash_cancel(tid, lq_snap, include_inst)`, :168 `is_not_before(uop.lq_idx, lq_snap)`. The actual defect is narrower: LSQv2_Block_Spec.md:626 (§6.6 tail) still lumps all three — "RAR/RAW/LRQ free the matching entries by boundary-instruction range membership on `rob_idx`" — which is correct for RAR/RAW but false for the LRQ.
- Required action: Wording-only fix at Block :626: split the sentence — RAR/RAW by `rob_idx` instruction-range (§20 G-38), LRQ by the emitted `lq_snap` frontier. Do NOT apply the triage's blanket `lq_snap` correction to RAR/RAW.

## C-E25 — Block §4 sub-block map numbering (re-verification)

- Triage claim: Renumber the Block §4 sub-block map so TestbenchInjection's `2` sits in sequence.
- Classification: **SELF-DECIDE**
- Evidence: Premise verified still true in the current tree: LSQv2_Block_Spec.md §4 (:479) rows run 3, 4, …, 15 (Parent through StoreSetCL), and the TestbenchInjection row numbered `2` sits last, out of sequence, at :498. No design content is involved — pure map numbering/ordering.
- Required action: Renumber/reorder the §4 map so the sequence reads in order (TestbenchInjection's `2` in its sequential position); no other file or ruling affected.

## C-I09 — §20 G-45 marker home (re-verification)

- Triage claim: Attach the §20 G-45 marker to the Block §11 rule.
- Classification: **SELF-DECIDE**
- Evidence: Premise partly false (parent's doubt confirmed): LSQv2_Block_Spec.md has no §11 — its sections run §0–§9 (headings at :32–:875). The §11 rule that §20 G-45 amends is ADR 0043 §11's, at ADR:119: "`fu_early_complete`: entry-deduped compensation (closes SG-6): one compensating real-complete per early, deduped by the LRQ entry (`early_fired` bit)…" — it carries no §20 G-45 marker, while ADR:344 (§20 G-45) rules "the vector early and its compensation re-base to the UOP… (iv) the scalar path is untouched — 1 cflow = 1 uop, Q36's entry-unit rule reads verbatim." Block's own §20 G-45 sites (:343 producer note, :673 test obligation) are already marked.
- Required action: Marker-only fix at ADR:119 — annotate the §11 entry-deduped-compensation bullet with the §20 G-45 qualification (per-uop on the vector path; entry-unit verbatim for scalar). No Block edit; per §20 G-45's Homes/NOT-dependents, Parent :183 is not a dependent and needs no change.

## C-G04 — PSQ→RAW promotion bound (re-verification)

- Triage claim: PSQ→RAW promotion bound ("exactly `StoreInsertPorts` P0Entries/cycle when s3 active") rests on the struck G-25 one-cycle-promotion premise; no live per-cycle bound stated at the PSQ→RAW edge.
- Classification: **RESOLVED-BY-TREE**
- Evidence: The "exactly `StoreInsertPorts` / no more, no less" text has zero hits in the 16-file set; PSQ §3.6 :255 now states a live-derived bound — "Per-cycle width of the promotion fire … ≤ `DcacheWritePorts + storeAddrPorts + VStoreAddrPorts` payload slots per cycle" from §3.5's drain-pop rate + §1.1's `write_addr` swap rate — and RAW §3.3 :113's site-2 census states the same bound; the exchange premise itself is now the live §20 G-25 standing rule (ADR 0043:303; PSQ :247).
- Required action: None — the bound is already restated on live premises at PSQ :255 / RAW :113.

## C-G08 — PSQ §1.1 mutation-discipline callout (re-verification)

- Triage claim: PSQ §1.1 lacks the mutation-discipline callout Parent states — "`write_data` (the ONLY mutation of a state_data/ctrl/data block in the whole set — no second writer)".
- Classification: **RESOLVED-BY-TREE**
- Evidence: The quoted statement, `state_data`, "ONLY mutation" and "no second writer" all have zero hits across the 16 files — no such statement exists in the current LSQv2 Parent; the literal claim is also false in the current PSQ: §2 :122–141 has `write_addr` setting the `data`/`ctrl` fields, and :125 rules the data buffer two-tenant in time — "`write_addr` (the element set) then `write_data` (the bytes)".
- Required action: Do not add the callout as worded (it would import a false statement); wording-only residue — any future callout must be reworded to the `state_psq` two-tenant form.

## C-B11 — StoreSet training paths (re-verification)

- Triage claim: Two StoreSet-training paths are asserted (IEWControl→IQ forward vs LSQ-internal); keep only the verified LSQ-internal path and strike/flag the IEWControl→IQ path.
- Classification: **RESOLVED-BY-TREE**
- Evidence: `IEWControl` has zero hits in LSQv2_LSQParentCL and exactly one hit in the whole 16-file set — LSQv2_Block_Spec.md:5, a sibling-spec link list; no IEWControl→IQ training assertion exists anywhere to strike. The verified path is live: Parent W7 :80 "`violation(store_vsq_id, load_pc)` — the training call the parent routes to StoreSetCL" and Parent §3.5 :222 "StoreSet trains per PRESENTED payload".
- Required action: None — nothing in Parent (or the set) asserts the unlocated path.

## C-C11 part (b) — `tlbi_sync_comp` restatement (re-verification)

- Triage claim: A per-tid outstanding-translate counter has no §2 row, no increment/decrement rule and no publication row yet feeds `tlbi_sync_comp`; restate `tlbi_sync_comp` via Block's zero-stale condition — "no live counter row exists".
- Classification: **RESOLVED-BY-TREE**
- Evidence: The restatement is already live — Block :346 "`tlbi_sync_comp` … asserts at zero stale entries across LRQ/PSQ/ORB (§6.7)", repeated at Block §6.7's close and Parent W16 :89 (aggregates LRQ + PSQ `stale_count`); live counter rows do exist: LRQ §1.3 :77 and PSQ §1.2 :64 (`stale_count[tid]`/`has_stale[tid]`), Block §3.1 :350, Parent §1.2a :56 mesh row. The outstanding-translate count is a different quantity under §20 G-30 (ADR 0043:313, "one quantity becomes two"); it survives only in struck text at Parent :130 / W16 :89.
- Required action: None for (b); wording-only residue — Parent :130 and Block :460 still call the walk-drain aggregation "feeding `tlbi_sync_comp`" alongside the zero-stale definition, alignable in a wording pass.

## C-I13 — "settled" test rows (re-verification)

- Triage claim: Some "settled" test rows assert behavior the spec does not state; give each a normative spec home or downgrade it to draft.
- Classification: **RESOLVED-BY-TREE**
- Evidence: No "settled" status marker exists on any test row — marker-form searches (`settled test`, `[settled]`, "tests are settled") return zero across the 16 files; every "settled" hit is mechanism terminology (the §14 G-3 settled escape, Block :63 / PSQ :211; settled `psLsElem` count, Parent :213; `raw_check_settled`, PSQ :145), and the consolidation named no instance ("full enumeration not done"). §6 test rows carry their §/ADR homes inline (e.g. PSQ §6, Parent §6 rows).
- Required action: None as triaged — there is no identifiable "settled" row set to re-home; if a specific row is later named, audit that row individually.

## C-D02 — `reserve_credits` bound (held set)

- Triage claim: `reserve_credits` bound stated as ≤2 (PSQ :41 / Parent W1f) vs ≤`StoreInsertPorts` (=4, Block :246) at Block M2 / VSQ, with Block's `{MaxFlowNum,2,2,2}` bundle test needing 4 pairs/cycle — held pending the ruling it leans on.
- Classification: **RULED**
- Evidence: The ruling it leans on exists — ADR §20 G-55 (ADR 0043:364): "the `reserve_credits` bound matches the draw rate: one vec call, up to 2 (`vsq_id`, `nsLsElem`) pairs (F6-7)"; same ruling in MEMORY.md, F6-6/F6-7 (2026-10-16, A): "`reserve_credits`: one vec call, up to 2 (`vsq_id`, `nsLsElem`) pairs (draw rate)". The hold is released.
- Required action: Landing still needed — Block :755 (§8 M2 row) and VSQ :40/:83/:255/:299 still state `≤ StoreInsertPorts`; change to ≤2 / cite §20 G-55 (PSQ :45 and Parent W1f :71 already ≤2). Open consequence remains the Block :656 bundle test: re-scope it to a legal bundle or a multi-cycle draw, since 4 pairs cannot ride one ≤2 call.

## C-E22 — `free_store` listener identity (held set)

- Triage claim: Listener-identity conflict on the VSQ FREE/DEALLOC edge — VSQ says PSQ is the `free_store` listener, PSQ says the listener is StoreSetCL's `free_store`; triage leans SELF-DECIDE on F6-2 + g-P7/ADR §17 jointly yielding StoreSetCL as sole listener.
- Classification: **NEEDS-RULING**
- Evidence: The rulings it leans on both exist but do not jointly yield the lean: ADR §17 `g-P7` (ADR:206) rules only "the removal callee is `free_store(tid, vsq_id)`, parent fan-out row 8b"; F6-2 = ADR §20 G-50 (ADR:354) rules "Parent order 8b fires for squashed pre-STA uops too" but its operative listener text is the opposite side — "PSQ declares itself the `free_store` listener on that edge" — matching VSQ:152 verbatim, and contradicting PSQ:55 ("The VSQ FREE/DEALLOC edge's listener is StoreSetCL's `free_store(tid, vsq_id)`") and the StoreSetCL callee rows (StoreSetCL:54; Parent:181, row 8b = StoreSetCL). MEMORY F6-2 (2026-10-16) restates the same ambiguity; no 2026-10-19→21 ruling and no CG ruling touches `free_store` listener identity. Dependency NOT satisfied: the architect reading of F6-2 that the triage itself flags ("flag if the architect reads F6-2 differently") is exactly what is missing, and §20 G-50 as written is that different reading.
- Required action: Question for ruling: is StoreSetCL the sole `free_store` listener (PSQ merely declares/originates the edge), or is PSQ itself the §20 G-50 listener with StoreSetCL a distinct removal callee on the same edge (two listeners)? Land the one identity sentence at VSQ:152/PSQ:55 only after that ruling; do not land the triage lean as-is — it contradicts ADR:354.

## C-A06 — `fu_or_lsq_done_idx` supersession (held set)

- Triage claim: `fu_or_lsq_done_idx` supersession unstated in LSQv2 (v1-mandated, Block mentions it 0×); decision folds into the C-A05 single-wake-path ruling.
- Classification: **SELF-DECIDE**
- Evidence: Dependency verified (triage:26, :1582 — grill C-A02 before C-A05/C-A06), but it is severed for the LSQv2 set by the MEMORY scope ruling 2026-10-19: "C-A06 + C-A13 moved to SELF-DECIDE (LSQv2-side recording only)" with neighbor-block and v1 files out of scope. The FUPool keep-as-is ruling 2026-10-19 does not rule C-A05 — it closes the FUPool grill for canonical only ("it does NOT require a canonical FUPool change; LSQv2 rulings govern the LSQv2 spec, not canonical code") — so nothing cross-file remains blocking. In-tree: `fu_or_lsq_done_idx` has 0 hits across the 15 LSQv2 files + DTLBProbeCL and 0 hits in ADR 0043 (premise still true, not stale), while the LSQv2 completion path is already stated/ruled — Block:343 `fu_real_complete` as "`vec[W]` of `{valid, cluster_id, iq_local_id}` — one call/cycle (F6-4 CONSOLIDATE)" per ADR §20 G-52(c) (ADR:358), and Block:354 freezes "ADR 0033 `fu_real_complete`/`sb_setReg`/`fu_early_complete`/`fu_nack`". No ruling names `fu_or_lsq_done_idx` itself, so it is not RULED.
- Required action: LSQv2-side recording only — add one supersession sentence at Block §3.1 (near :343/:354): `fu_or_lsq_done_idx` is not retained in LSQv2; LSQ completion/wake is the ADR 0033 `fu_real_complete` (+ `sb_setReg`) path. No FUPool, v1 LSQ, or IQ edits.

## C-A13 — seqnum ban scope (held set)

- Triage claim: Block's seqnum ban bans seqnum as anything but frozen-signature pass-through "set-wide," while IQ/WB/RO use seqnum as a functional key; the ban's scope needs a choice.
- Classification: **SELF-DECIDE**
- Evidence: No ruling already fixes the ban's scope: ADR 0043 has zero hits for the seqnum ban / "never a functional match key" across §10/§14/§20/CG — the ban is Q-6 §8.2 carried in-spec at Block:357 ("Seqnum ban (Q-6 §8.2, set-wide): `seqnum` is a frozen-signature pass-through only — never a functional match key") and Block:712. Within the in-scope set the ban holds with no exception needed: every LSQv2 seqnum use is pass-through/inert (MergeBuffer:74 "Functionally inert … never compared, never an ordering key, never decoded"; VLQ:129 `youngest_seqnum` "is a diagnostic mirror (v1 parity), ignored functionally"). The conflicting functional uses cited by the triage are only in neighbor files (IQ/WB/RO), which the MEMORY scope ruling 2026-10-19 placed out of scope and moved C-A13 to "SELF-DECIDE (LSQv2-side recording only)."
- Required action: LSQv2-side recording only — qualify Block:357 and :712 so the ban governs the LSQv2 set's functional keys and the frozen signatures it carries, and does not purport to rule IQ/WB/RO internal seqnum keys (neighbor specs, out of scope). No neighbor-file edits and no enumerated-exception pass in LSQv2 files.
