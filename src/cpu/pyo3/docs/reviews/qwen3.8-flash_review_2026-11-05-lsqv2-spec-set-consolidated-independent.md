# LSQv2 Spec Set — Independent Consolidated Review

**Date:** 2026-11-05
**Reviewer:** main-agent review (no subagents used)
**Scope:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*` — 15 files, ~5,010 lines / ~377k words:
`LSQv2_Block_Spec.md` (top), `LSQParentCL`, `VirtualLoadQueue`, `LoadQueueRAR`, `LoadQueueRAW`,
`LoadQueueReplay`, `LoadUnit`, `LQSupport`, `VirtualStoreQueue`, `PhysicalStoreQueue`, `StoreUnit`,
`StoreSetCL`, `MergeBuffer`, `VectorLSQ`, `TestbenchInjection`.
**Method:** full read of the Block spec; full or definition-home-priority read of every sub-block;
mechanical sweeps (symbol resolution, formula agreement, enumeration counts, banned citation form,
dead-surface census) run against the set's own stated acceptance tests.
**Independence:** no other reviewer's report in `docs/reviews/` was read before or while writing this.
**Citation style:** by section/symbol, not by line number — this set's own rule (Block §7 sweep, U-T08).

---

## 1. Verdict

| Question | Answer |
|---|---|
| Is the architecture functionally correct? | **Directionally yes, but not established.** The core ordering law (VSQ-id frontiers + `sta_done` + the R1-amended retire gate + RAW-registration-keyed-on-`visibility`) is sound in design and the spec correctly identifies and closes several real bug classes. It is **not** verified: the PSQ-full progress/liveness proof is explicitly undischarged, the ring-distance precondition that ~71 age comparisons depend on is not derivable from the argument given, and one drain-eligibility mechanism (head-only `canWB`) is self-inconsistent. 1 of 243 named test files exists on disk. |
| Is it consistent? | **No — not at the level it claims.** The set's own acceptance sweeps (frontier spelling, published-consumer completeness, single width home, gap register) currently fail, mostly because the 2026-11-04 "sixth frontier" landing was propagated to three of ~six required sites. |
| Is it clear? | **Poorly, for its own stated audience.** The dominant clarity cost is not vocabulary but *revision history rendered inline*: ~750 struck spans, 68 dated amendment callouts, and normative sentences that state a superseded ruling under the word "Ruled:". |
| Is it self-contained? | **The claim is overstated.** It is self-contained w.r.t. v1 and XiangShan source (defensibly). It is not self-contained w.r.t. ADR 0043/0044, the plan-set, spec-set S3 and `CONTEXT.md`, which the set's own authority order ranks *above* it, and 95 sites say "cited, not restated here". |
| Hardware-implementation friendly? | **Mixed.** The cflow abstraction, credit metering, clear-at-admission doctrine and per-cflow attribution are genuinely hardware-friendly. Three mechanisms are not closable as specified (single-cycle PSQ replay search, whole-uop cflow coalescing in the STA s0 cycle, six independent ≤128-entry prefix folds per cycle), and the CL-model conventions hide a serial admission chain in one combinational pass. |
| Improvement opportunity | Substantial: §7 lists 12 changes that cut area and ~6 that cut latency/stall, several of which also *simplify* the spec (retire two provably identical frontiers, unify the placeholder exclusion rule, delete dead interface surface). |

**Overall:** this is a high-quality, unusually self-critical specification that has outgrown the authoring process that produced it. The mechanisms are mostly right; the *document* is no longer a reliable statement of them, because amendment landing is inconsistent — a rule changes in its definition home and in 2–3 of its 5–8 restatement sites, and the set's own sweeps do not catch the residue. The single most valuable action is not more design work but a **landing-integrity pass** plus closing the four undischarged proofs.

---

## 2. Findings register

Severity: **S1** = blocks implementation or admits wrong behavior; **S2** = material inconsistency or quantified risk; **S3** = clarity/maintenance/area; **S4** = polish.

| # | Sev | Area | Finding |
|---|---|---|---|
| C-01 | S1 | Consistency | `resp_frontier` (added 2026-11-04) is published by nobody: absent from Parent §3.4's table, absent from Block I17, absent from Block §7 sweep (d), absent from TB §4 #10's samplers, and absent from all six load-side specs |
| C-02 | S1 | Completeness | `NSQSize` has **no value** in any configuration, yet `NSQ-slot-free` is a term of the normative admission conjunction |
| C-03 | S1 | Consistency | Three names/roles for the over-reserve cap (`EORN`, `IORN`, `eorn`) with **no Block §2 row**; the cap form is admitted to be "strictly weaker" than the Block I1 conjunction it is said not to replace |
| C-04 | S1 | Correctness | Head-only `canWB` + "drain pop clears `canWB`" + "`link_head`'s sole writer is the first `write_addr`" ⇒ a multi-cflow store loses drain eligibility for its surviving cflows after the head pops |
| C-05 | S1 | Correctness | 2026-11-04 accept-release ruling returns credit at accept but frees the slot at response, contradicting "a credit exists iff a slot is free" asserted at Block §6.6 and PSQ §3.0 |
| C-06 | S1 | Correctness | The epoch **consumption** gate is response-vs-latched-stamp in Block §3.3 and response-vs-current-level in StoreUnit §3.2 #1 / PSQ §2 — two different predicates, differing on back-to-back TLBIs |
| C-07 | S1 | Correctness | Ring-distance bound: the stated derivation bounds separation of **live** ids, while the assert measures references whose target may be **dead**, and `sq_snap` is exempt from the liveness gate. Block I19 presents it as derived; VSQ §3.2's cost note withdraws the derivation |
| P-01 | S2 | Correctness | Liveness/progress proof for the PSQ-full case is explicitly "owed and undischarged", and the cited home (PSQ §3.6) is a section marked **[DELETED]** |
| P-02 | S2 | Correctness | NC/IO head-gate predicate: Block I11 says `¬isCacheable`, LRQ §3.3 rules `side_effect = bit2 ∨ bit1` and says "plain NC does NOT wait" — they differ on `memoryPbmtNc` |
| P-03 | S2 | Correctness | NC one-shot: head authorization is checked at LRQ selection, the `dcache_load_pa_req` issues at s2 (2–3 cycles later), so a redirect landing in that window leaves the authorization stale while the device read still occurs |
| P-04 | S2 | Consistency | RAR §3.4 mirrors the **struck** four-term `P0Slots` formula (=5) as "(as amended)"; Block §2.3/RAW §2 use the three-term (=4) |
| P-05 | S2 | Consistency | VectorLSQ §2 carries the pre-2026-11-02 single `uopNum` formula while Block §2.1 (W2-F15) rules a kind-split; the indexed-segment forms differ |
| P-06 | S2 | Correctness | VectorLSQ §2 `UNIT_STRIDE_WHOLE` states "`VLENB/8 = 16`" at VLEN=128 to argue flow-count equivalence with `VLEN/EEW`; `VLENB/8 = 2`. The equivalence argument for the VEC-1 option-(a) choice is therefore not established |
| P-07 | S2 | Consistency | `execute_vec_load`/`execute_vec_store` (M4 shape group) and MB `alloc_slot` both carry `vl`, `vstart`, `eew`, `nsLsElem`, against Block §3.5(a)'s "each field has exactly one home" |
| P-08 | S2 | Consistency | LRQ §3.8 discharges the multi-generator race (C1-4) by asserting "there is one caller, not one per thread"; Parent W6a/LRQ §3.1 say the single call covers the union of `LoadPorts` scalar s0 generators **plus** the vector stage |
| P-09 | S2 | Completeness | `fu_real_complete`'s vector width `W` = "value TBD" on a frozen external port; `VSQSize/VLQSize ≥ share of ROBSize` constraint has no share value; `L1_HIT_LAT`/`ISS_LAT` unvalued |
| P-10 | S2 | Self-containment | W33 `replay_notify`'s callee-side mirror does not exist ("owed at the IQ landing"), so the ADR 0044 replay path has no cross-checked interface |
| P-11 | S2 | Coherence | ADR 0044 is labelled **PROPOSED** in Block's header while its rulings have already deleted live mechanisms (the ORB array, the standing exchange, the reader guard) across all 15 files |
| P-12 | S2 | Verification | Gates self-reported not green: I8 PENDING, Gate 2 `wrow_census` "not yet green" with `W19b` unresolved, `g-21` frontier monotonicity "STATUS: UNMET", 243 named `test_*.py` with exactly 1 on disk, 0 of 15 test plans |
| H-01 | S2 | HW | PSQ-full replay search is specified as a **single-cycle** reverse traversal that also frees the victim's whole link run, while PSQ §2 justifies `addr_arrived_cnt` by "a traversal is not single-cycle hardware" |
| H-02 | S2 | HW | StoreUnit §3.1a (D2 fork) computes the **whole** uop cflow set — address gen, line partition, max-bank-multiplicity — inside the STA s0 cycle; the load side was given s0a/s0b for the same kernel |
| F-01 | S2 | Perf | Loads that miss in L1 **park at s3 holding a pipeline instance** (LoadUnit §3.5), and RAR's staged scan (1/cycle behind a ≤3/cycle presentation) forces a multi-cycle s3 hold on *every* replay. The LRQ exists to unblock the pipeline but the common case does not use it |
| F-02 | S2 | Perf | Commit is gated at `psq_cmt_ptr` "regardless of the head instruction's type" (Parent §3.4 / VSQ §3.2) ⇒ store-side stalls (TLB miss, PSQ full, replay limbo) block retirement of unrelated integer/FP work |
| F-03 | S2 | Perf | RAW key is a **truncation** (`paddr[27:6]`, 22 line bits) with no fold, unlike the RAR 16-bit XOR fold ⇒ aliasing every 256 MB of PA space, each alias costing a squash + refetch |
| A-01 | S3 | Area | `visibility` and `retire_ready` are ruled extensionally identical (Parent §3.4, F1 2026-10-27) yet two ≤128-entry prefix folds are maintained and both are warned "must not be deduplicated" |
| A-02 | S3 | Area | PSQ `bank_map` stores per-byte `{present, bankaddr}` = 192 bits/entry; `bankaddr` is derivable from the line offset, so a 64-bit `byte_present` is sufficient and is also the forwarding key |
| A-03 | S3 | Area | PSQ keeps five `(tid, vsq_id)`-keyed side tables (`nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, `addr_arrived_cnt`, `sta_done`) at `VSQSize`=128 depth inside a 64-entry structure |
| A-04 | S3 | Area | `state_completion_q` is VLQ-sized (120) with accept rate == fire rate == `VLoadPorts`=1; backlog is bounded by faulted preemption ≤ `MergeBufferSize` |
| A-05 | S3 | Area/Hyg | Dead interface surface retained by ruling: `l1_data` on `translate_result` (RESERVED, no consumer), store-side `is_frag1` (dead tag bit kept for "encoding stability"), `VAProbeReq.memory_type` (don't-care), `ElemIdxW` (no consumer), five frozen `insert_*` fields carried-and-unread, RAR's `data_valid` fold term unreachable from its sole caller, VLQ's `dst_initialised` copy with no VLQ reader, per-entry `canWB` alias on non-head entries |
| A-06 | S3 | Area | `MaxThreads = 1` is the only configuration, yet per-owner conjuncts, per-tid heads, per-tid epoch levels, per-tid cursors, owner-partitioned arbitration and cross-thread round-robin are all normative |
| X-01 | S3 | Clarity | Revision history is rendered inline as the primary prose form (~750 struck spans, 68 dated amendment blocks); §8 exists as nine tables of which seven are pure pointer tables |
| X-02 | S3 | Clarity | "Single home" discipline is broken at the top layer: Block §0 §"Concepts and Invariants (**normative**)" contains ≥10 rows whose text is "Definition: PSQ §3.8 (cited, not restated here)"; `data_ready` has three files each nominating a different home |
| X-03 | S3 | Clarity | 13+ line-number citations survive in normative text (`PSQ :120`, `PSQ :289`, `Block :235`, `Block :259`, `LoadUnit:79`, `Block §3.1:279`, `SU:80`, `VSQ:94`) against Block §7's own U-T08 rule |
| X-04 | S3 | Coherence | Alias pairs kept by ruling: `vsq_id`/`sq_idx`/`sq_phys_idx`, `uopIdx`/`uop_idx`/`uop_id`, `ldWbPtr`/`ld_wb_ptr`, `raw-check-complete`/`raw_check_complete`/`check_complete`, `sq_snap`/`vsq_snap`, `cflow_hint`≡`tlb_hint`, `VsIdxW`≡`SQIdxW`, `ORBSize` naming a deleted array |
| X-05 | S3 | Coherence | Two agents (`redirect_clean` per PSQ §1.1/Parent §3.2 order 3, `cancel_return` per PSQ §1.1 row 8c) are each stated to add the cancel credit return to `free_credits`; the mark-time/async-free split is stated three different ways |
| X-06 | S3 | Coherence | `Block :60`'s `drained` row cites "PSQ §3.5" as its definition home while every sibling row cites PSQ §3.8, which declares itself the single operative home |
| X-07 | S4 | Coherence | §7's admitted dangling ref `LRQ :679` is dispositioned twice, contradictorily ("no action" vs "already gone") |
| X-08 | S4 | HW | `num_w_delay` takes two values in one library (RAR 1, RAW 2) with no Block §2 row; Block §7 quotes the generic form `= 2` |
| X-09 | S4 | HW | LRQ `scheduled` degenerates after the first fate (only `generation_alloc` sets it), so a second bit `pass_in_flight` exists to restore the intended meaning; the merge was rejected on churn grounds |
| X-10 | S4 | Clarity | `Block §2.3 DTLBPorts` derivation contains a truncated sentence ("…would exceed this census and `DTLBPorts`.,"), and Block §7/§8 keep struck claims under "Ruled:" headers |

---

## 3. Consistency (S1 detail)

### C-01 — the sixth frontier has no publisher

Block §0's `VSQ-id frontiers` row and Block §3.6 both state **six** frontiers, adding `resp_frontier` under the 2026-11-04 accept-release ruling. The rule then propagates into behavior: PSQ §3.5 gates clean/flush/inval CBO beats and every beat of a barrier-flagged real store on `resp_frontier` passing all strictly-older entries of the same thread; PSQ §3.8's `drain` and `visibility` barrier clauses gain a FENCE-kind `resp_frontier` conjunct; VSQ §3.2 #1a's trigger (b) fires for a FENCE only when `barrier_processed` **and** `resp_frontier` has passed it.

But:

* **Parent §3.4** — the publication home — states in its own header "**The frontier count is FIVE** … a reader who finds 'four' anywhere in the set has a stale copy (**Block §0/§3.6 both state five**)", and its published table has no `resp_frontier` row. Six lines later the same section says "The **six** frontiers' prefix walks compare VSQ ids".
* **Block I17** names five and its check is "no gate reads a frontier other than the one named here" — now unsatisfiable.
* **Block §7 sweep (d)** ("each of the **five** frontiers is referred to by one canonical symbol") is the acceptance test that would have caught this, and it encodes the stale count.
* **Block §7 `g-21`** correctly says six — so the same file carries both.
* **PSQ §3.8** internally alternates six (2 places) / five (4 places).
* **TestbenchInjection §4 #10** provides "the **five** frontier samplers", so no test can observe `resp_frontier`.
* **All six load-side specs** contain zero occurrences.

`resp_frontier` is defined (PSQ §3.8, from a `resp_pending` bit that PSQ §3.8 says lives in *the VSQ file*), consumed by three gates, and **produced by nobody**. Its fold owner, its per-cycle bound, its `sta_done`/settled-escape treatment, and its squash re-base under the I19 min-rule are all unstated — and it is the only frontier whose semantics changed under the accept-release ruling, i.e. the newest and least integrated.

**Fix:** one landing pass adding the `resp_frontier` row to Parent §3.4 (producer: which structure folds `resp_pending`, per-cycle bound, skip term, settled escape, squash re-base), renaming the VSQ field owner, updating I17/§7(d)/§4 #10, and stating whether a **marked** (cancel) entry's pending response still holds the frontier.

### C-02 / C-03 — required constants that do not exist

`NSQSize` appears in §2.2, §2.2-tier, §2.4, §2.6 and §7 as "parameter (re-derived) … **no number is stated here; the re-derivation is owed**", and Parent §8 marks it "**OPEN**". It cannot be omitted: the vector-store admission's third term is `(avail ≥ nsLsElem ∨ NSQ-slot-free)`, and `psq_resv_ptr`'s promotion rule needs the FIFO's depth. Parent §3.6 also needs it to state the `Instruction` holder count. No capacity in this design is more clearly required and less specified.

`IORN` / `EORN` / `eorn` is worse, because it appears inside a *predicate*. Block I1 says admission "reads the over-reserve threshold form (outstanding reservations below `PSQSize + EORN`)"; Parent §3.1 says "`EORN` is a separate counter initialised to `IORN` (the initial over-reserve allowance)"; PSQ §3.0 says "The counter of §2 (initialised to `IORN`)… admission requires outstanding reservations under `PSQSize + eorn`". Neither symbol has a Block §2 row, so the set's own sweep (c) ("the declared set of `IdxW`-class symbols equals the used set") does not cover them and they fall through. Worse, PSQ §3.0 then says the cap is *equivalent* to `free_credits > IORN − eorn` and that "at reset the admission threshold reads equivalently as `free_credits > 0`, **strictly weaker than `avail ≥ nsLsElem`** (reset vacuity)" — i.e. the cap form is provably not the Block conjunction, and the PSQ also says "the proposed identity stating the credit counter as physical entries plus the counter **does not hold** under the cap form… only the threshold form is normative here". Read against Block I1's "the conjunction above is unchanged as the credit test", the set currently asserts two different admission predicates and disclaims their equivalence in the same paragraph.

Parent §3.1 #2 resolves this in one word — "Admission **additionally** reads in threshold form" — i.e. both predicates must hold. That reading should be lifted into Block I1, because the conjunction's *negation* is the dispatch-stall rule quoted by IEW, and a reader who negates only the three-term conjunction gets a different front-end backpressure.

**Fix:** give `NSQSize` a derived value (the natural one is `StoreInsertPorts` parks + one maximal run, or `⌈(dispatch→promotion window) × admission rate⌉`), and add §2 rows for `IORN`/`eorn` stating which is a constant, which is a counter, and which direction it moves; then restate I1 as an explicit two-predicate conjunction and re-derive §2.6's bundle bound against the cap, not just against `free_credits`.

### C-04 — head-only `canWB` dies with the head entry

Three rules compose into a defect:

1. PSQ §3.4 (C-E02, "the F6-5 walker is DELETED"): `set_can_wb` marks `canWB` on `link_head[vsq_id]` **only**; "nothing propagates it down the link list"; "a non-head entry's own `canWB` is never set and never read".
2. PSQ §2's ctrl row: `canWB` is cleared by "**drain pop**" (and at slot re-allocation).
3. PSQ §2/§3.1: `link_head`'s **sole writer** is the `write_addr` call that allocates the uop's first cflow. It never advances; §2's link-head rule names only two events that touch it (`write_addr`, replay-free).

PSQ §3.5's cursor reads `head-marked := canWB set on link_head[this entry's vsq_id]`, and §3.5 states that a cross-line scalar store drains "in VSQ link-list order (the low line is the link head, the high side follows)" and that each cflow pops individually at accept-completion ("a line-crossing scalar store therefore contributes exactly two pops").

Therefore, once the low cflow is accepted and popped, `link_head` names an entry whose ctrl was just cleared, `canWB` reads false, and the **high cflow can never again satisfy the cursor test**. `uop_drained` — fired, per §3.5, on the pop of the *last* node of the link list — never fires, so VSQ §3.2 #1a's trigger (a) never runs, `allocated` sticks, the `retire_ready` settle never happens, and the VSQ id is never recycled. The same applies to any uop with `psLsElem > 1` that does not pop its head last, including the bank-conflict-split vector case where §3.5 says "order within a uop is free".

C-E02's justification addresses a different question — it argues that per-*successor* granularity was never observable because the only other reader (`redirect_clean`) is `vsq_id`-granular. It does not address the *lifetime* of the head's own bit. The clean resolutions are (a) `canWB` moves onto the VSQ entry (it is per-uop state stored in a per-cflow record), (b) the pop does not clear `canWB` and re-allocation-clear is relied on, or (c) `link_head` advances on each pop. (a) is the smallest change, removes the "uniform-record-shape convenience alias" that PSQ §2 apologises for, and makes the `redirect_clean`-vs-`canWB` hard raise (I4) a VSQ-side check where the range predicate already lives.

### C-05 — credits and slots are no longer the same thing

Block §6.6 (the squash contract) states as an invariant: "**credits return with the frees, never with the mark** … a credit exists iff a slot is free — **no window where admission sees returned credits against still-occupied slots**", and ADR §20 G-42's conservation property depends on it. PSQ §3.0 repeats it verbatim as the reason the cancel increment pays at async free.

The 2026-11-04 accept-release ruling changed the drain: PSQ §3.5 now returns the credit at **accept-completion**, and PSQ §2's `outstanding_beats` row now says "the slot's `idx` is reusable only after the response, so **the slot returns to `psq_free_list` at resp, not at the accept-timed pop**". That is a deliberate, correct-looking change (a beat must not be re-issued to a line whose write response hasn't landed), but it manufactures exactly the window the invariant forbids — one store-response latency per cflow, systematically, every store — and it breaks `0 ≤ free_credits ≤ PSQSize + ORBSize` as a statement about *entries*, because credits and free entries now diverge by the outstanding-response population. Consequences the spec does not yet own:

* PSQ §3.1's premise "the credit counter gates dispatch, **not** STA, so a `write_addr` call can arrive with no free PSQ slot" changes from an incidental race to a guaranteed steady-state condition; the replay search becomes the normal path rather than the exception.
* `eorn` recovery is accept-pop-only, so the cap and the credit counter now drift apart along two different event sets — and §3.0's own sentence "the accept-pop's `+1` to `free_credits` and `+1` to the cap are the same event read in two books" is precisely what stops being true.
* Block §6.6's G-42 property (3) ("store dispatch resumes on conservation … `free_credits` and free slots move together") is now false as written.

**Fix:** introduce a second counter (`resp_pending_count`) and make admission require `min(free_credits − resp_pending_count, …)`, or return credit at resp and accept that dispatch backpressure lags by a response; then restate I1, §2.6's bundle bound and §6.6 consistently. Whichever is chosen, the set should say so in Block, not only in PSQ §2.

### C-06 — two different epoch consumption gates

Block §3.3: "the epoch stamp is what the stale re-arm latches at the mark and carries on the re-issue as a generation tag, and **the response-vs-latched-stamp check is the consumption gate, not a level compare at the walk**".
StoreUnit §3.2 #1: "the **`epoch` check compares the response's stamp against the CURRENT published `state_tlb_walk_epoch[tid]` level** … the entry — and any per-entry `xlate_epoch` — need not exist when the first response returns".
PSQ §2 `xlate_epoch`: "the former consumption-gate operand use — comparing an incoming result against this stored value to gate consumption — **is STRUCK**; the live epoch check is StoreUnit §3.2 #1's comparison against the published level".

These differ whenever the level advances twice between an entry's mark and its response — i.e. back-to-back TLBIs, which is exactly the scenario the epoch mechanism exists for. Against the latched stamp, a response issued in era N+1 (after mark 1, before mark 2) is **accepted** even though N+1 has been invalidated; against the current level it is rejected. TestbenchInjection §4 #9 provides `stamp_epoch(tag, epoch)` precisely to drive this, so the two readings are separable and one of them is wrong. The level reading is the safe one and is what two of three homes state; Block §3.3 should be conformed, and the LRQ side should say explicitly which it implements (LRQ §3.6 carries the tag on the re-issue but does not name the checker).

### C-07 — the ring-distance bound proves less than it claims

This is the finding I would fix first, because ~71 comparisons across the set inherit its premise and its failure mode is silent mis-ordering, which the VSQ itself names: "the failure is a missed ordering, not a crash."

The law (Block §0 `is_before`) is textbook serial-number arithmetic and its safe distance is `2^(m−1)` = 256 at parity. The premise is stated three times: Block I19 "derived from the liveness gate: only live targets are compared, and the live entries form a contiguous allocation window of length ≤ `VSQSize`, so that window is the structural bound"; VSQ §3.3b "the sufficient condition is the ring-distance bound PLUS a liveness gate … the live entries are exactly the contiguous allocation window between the dealloc frontier and the allocation frontier … at most `VSQSize` long"; and the assert itself: "**max over live VSQ-space references of (`dealloc frontier` − the reference's `sq_snap`) < `VSQSize`**".

The derivation bounds the separation of two ids **inside** the live window. The assert measures the separation between the dealloc frontier and a `sq_snap` that, by construction, is often **outside** it — that is the whole counterexample VSQ §3.3b opens with ("a store can commit and fully drain — freeing its VSQ id — while a younger load is still in flight holding that id"). And the exempted carrier is exactly `sq_snap`: "a `sq_snap` operand is **exempt** from this gate … no target bit is read at the frontier value". So the liveness gate — the half the spec calls "the normative half, the part no width rescues" — by design does not apply to the one reference the counterexample is about.

Worst case is reachable, not theoretical: a load parked on `C_MA`/`C_SMF`/`C_FF` holds its `sq_snap` while dispatch continues at up to `StoreInsertPorts`=4 VSQ allocations per cycle. 256 dispatches is ~64 cycles; a TLB-missing older store or a PSQ-full replay exceeds that routinely. VSQ §3.2's cost note already half-concedes this — "**This ratio is a COST observation only.** The former '128 vs 64 ⇒ 2× headroom' derivation is WITHDRAWN at §3.3b(iii): credit bounds only the store-byte class, while a placeholder takes a VSQ entry at 0 credit, so the allocated window is not credit-bounded" — and Block §7's R4 states "no sizing derivation is claimed", which directly contradicts Block I19's "derived from the liveness gate … that window is the structural bound".

Two further observations:

* The load-side analogue is *not* broken: MergeBuffer §3.1 #1 replaces the span inequality for `lq_idx` with a **lifetime hold** (§20 G-48 — the VLQ entry cannot recycle while a response references it), and says the span arithmetic is then unnecessary. The store side has an obvious twin: `sq_snap` is only compared against store ids *older than it*, so its validity only needs to be guaranteed against re-issuance of that id. A "hold `sq_snap`'s id unreusable while any load references it" rule is implementable as a counter of referencing loads per VSQ id — but that is a VSQSize-wide counter array, so it is not free, which is probably why it was not considered.
* The rejected alternative — a generation bit on `sq_snap` (§20 G-18: "a tag alone still compares a stale target, only across a wider key") — is argued from a half-measure. A generation tag compared for **equality**, checked before the age compare, does not compare a stale target: it detects the alias and forces the resolve, which is exactly the resolution the liveness gate already performs for non-exempt carriers. The exemption is the problem, not the tag.

**Recommended fix (cheapest, and spec-only):** make `sq_snap` a *gated* carrier by bounding the window at the source instead of asserting it downstream. Add to the admission conjunction: stall vector/scalar **store dispatch** while any live load's `(state_enq_ptr − sq_snap) ≥ VSQSize/2`. That is one comparison against one register holding the oldest live `sq_snap` across the LRQ/RAW entries — the same population the breaker and `ld_wb_ptr` already scan — and it converts a silent mis-order into bounded front-end backpressure. It also restores a *derivation*: the window is then bounded by construction, and the assert becomes a checked property rather than a hope. If that cost is unacceptable, the honest change is to widen the key and delete the "no tag" rejection, or to promote the assert to a documented, tested hard-stop with a stated architectural configuration rule (e.g. `VSQSize ≥ 2 × worst-case in-flight loads × store dispatch rate × worst-case load latency`).

---

## 4. Coherence and self-containment

### 4.1 Self-containment as stated vs as built

Block's opening claims "every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs it maps; a reader needs no v1 spec and no XiangShan source." The v1/XiangShan scoping is legitimate and well-handled (XiangShan cites are labelled provenance, not delegation). But the same file's authority order is:

> plan-set R9 > spec-set S3 > this block spec > sub-block specs; ADR 0043 … supersedes the plan-set's vector sections and wins over any lower text it conflicts with.

So the top three authorities are **external documents**, and 3,733 in-text citations resolve to ADR 0043/0044 rulings (`§20 G-nn`, `§20 M-n`, `§14 G-nn`, `§15 R-n`, `§16/§17 [g-*]`, `SQ-Qnn`). Measured across the set: 95 "cited, not restated" deferrals, 513 uses of the word "home". A spec that is the second-ranked authority in a four-level chain, whose §0 "Concepts and Invariants (**normative**)" contains rows whose entire content is a pointer ("Definition: PSQ §3.8 (cited, not restated here)"), is not self-contained in any operational sense. It is a *well-indexed* set with an honest scoping sentence — the sentence just needs to say what it means.

**Suggested rewording** (one sentence, no restructure): "Self-contained for **mechanism**: every implementable rule lives in these 15 files. Not self-contained for **provenance**: rulings are identified by ADR §-number, and the ADR is the record of *why*, not of *what* — the *what* is always restated at its home section." The set already follows that rule in the main; it just doesn't state it.

### 4.2 The landing-integrity problem

The dominant structural defect is that a rule's definition and its restatements are edited independently. Every instance in §3 above is an instance of the same failure:

| Rule changed | Definition home updated | Publication/consumer sites updated | Stale sites |
|---|---|---|---|
| 6th frontier (2026-11-04) | PSQ §3.8 ✔, Block §0/§3.6 ✔ | Block I17 ✘, Block §7(d) ✘, Parent §3.4 ✘, TB §4 #10 ✘, 6 load specs ✘ | 5+ |
| Accept-release (2026-11-04) | PSQ §2/§3.5 ✔ | Block §6.6 ✘, PSQ §3.0's own invariant ✘, Block §0 `drained` ✘ | 3 |
| `P0Slots` re-derive (ADR 0044) | Block §2.3 ✔, RAW §2 ✔ | RAR §3.4 ✘ (states struck value 5) | 1 |
| `uopNum` kind-split (2026-11-02) | Block §2.1 ✔ | VectorLSQ §2 ✘ | 1 |
| ORB deleted (2026-11-01) | everywhere ✔ | Block header still says ADR 0044 is **PROPOSED**; `ORBSize`/`IORN` naming survives; liveness obligation's cited home is a `[DELETED]` section | systemic |
| `sq_snap` derivation withdrawn | VSQ §3.2/§3.3b, Block §7 R4 ✔ | Block I19 still claims it is derived | 1 |

Gate 4 (`applied_form_census.py`, §20 G-24/G-47) exists to catch precisely this — "one good line in one home satisfying a predicate while a sibling home keeps stale text" — and the measured status is that Gates 1–4 are not green and W19b is unresolved. The tooling is the right instinct; it currently covers §20 rulings' `asserts:` clauses and Parent W-row payload identity, and **nothing** checks count-agreement ("five" vs "six"), formula agreement, or the presence of a publication row for each named frontier.

**Concrete, cheap tooling additions** (each is a mechanical property of the text, matching the set's own sweep style):
1. *Enumeration agreement*: for each declared k-set (frontiers, VSQ pointers, PSQ mutators, NSQ rules, violation `kind` vocabulary, replay causes), extract every "the {n} {set}" phrase set-wide and fail on disagreement. C-01, C-04(X-05), the `five/six` failures all fall to this.
2. *Formula agreement*: for each `PARAM = expr` occurrence, require a single normalised RHS; C-03, P-04 fall to this.
3. *Consumer closure*: every symbol appearing in the Parent §3.4 left column must appear in some sub-block's "waits/wakes on/gate" text, and vice versa; C-01 and the unmirrored W33 fall to this.
4. *Constant resolution*: every backticked all-caps symbol used in a normative predicate must resolve to a Block §2 row or a declared-not-owned row; `IORN`, `EORN`, `W`, `NSQSize`, `num_w_delay`, `L1_HIT_LAT`/`ISS_LAT` currently fail.

### 4.3 Where the "single home" discipline has drifted

`data_ready` is the clearest case of three files nominating different homes: Block §0 says "Definition: PSQ §3.8 (cited, not restated)"; Block §3.6 says "stated in full here because this is its publication home"; LRQ §3.2 says "whose definition is **Block §0/§3.6's** (cited, not redefined)". Only one can be true, and the one that is true (PSQ §3.8) is the one LRQ — the sole consumer — does not cite.

Related: PSQ §3.8 line 303 cites "**PSQ :120**" and "**PSQ :289**" — line-number self-citations inside the section that declares itself the single operative home, copied verbatim into VSQ §2. This set explicitly banned that form (U-T08: "line numbers drift with every landing") and its own §7 census shows the drift already happened (`Block:519` "is a blank line at HEAD").

---

## 5. Functional correctness — what is right, and what is unproven

### 5.1 The ordering architecture is sound

I checked the central argument end-to-end and it holds:

* **The `sta_done` vacuity fix (M1) is a genuine bug catch and the fix is correct.** "A store that has not reached STA has zero cflows, so 'all cflows PSQ-resident ∧ RAW check complete' reads vacuously TRUE" is exactly the empty-universal error that lets a retired load read stale memory unrecoverably. Clearing at the **admission** edge rather than the dealloc edge (I20) is the right call and the stated reason (three exit paths, one of which never had the bit) is sound.
* **`visibility` ⊃ `st_addr_ready` is the correct split**, and the guard against merging them ("a `C_SMF`/AMO-DRAIN reader routed through `st_addr_ready` clears up to 3 cycles early — RAW P0–P3") is the right reason. The fifth frontier `data_ready` (moving `C_FF` off `drain`) is a clean, cheap correctness-preserving latency win.
* **Replacing the load-side visibility park with (store-retire gate + RAW nuke + squash/refetch)** is a real simplification, and the two-replay-kinds discipline (live-entry replay from stored `resolved_addr` vs nuke = fresh dynamic instance re-reading operands) is stated with unusual care at LRQ §3.2a, LoadUnit §3.4 row 6 and Block §3.5(a). The `entry_id`-keyed MergeBuffer filter with the §20 G-48 lifetime hold is sound *and* has a sound soundness argument (the hold, not the span inequality) — the store side should copy it (C-07).
* **The `sq_snap` pre-own-reserve proof** breaks the AMO-DRAIN cycle without a new gate term and makes the empty forward window *provable* rather than asserted. That is a genuinely elegant result, and §6.3 states both preconditions.
* **`C_FF`/`C_MA`/`C_SMF`/`C_ST`/`C_RAW`/`C_RAR`/`C_SO`/`C_TM` + `C_KILLED`** is a coherent 9-value set; the wake table at LRQ §3.2 correctly reads exactly the frontier I17 assigns to each cause (modulo C-01), and the liveness gate ("read `allocated` first; a stale target **resolves**, it is never compared") is applied consistently at every named carrier site.
* **Zero-participation and placeholder classes** are handled with real care — `executed ∧ ¬sta_done ∧ link list empty` as the *settled* test, with the explicit warning that reading it backwards re-opens M1, is correct reasoning. The M3 two-trigger free edge and its "128 FENCEs wedge dispatch" motivation are the kind of liveness hole a normal spec ships.

### 5.2 What is not established

1. **PSQ-full progress (P-01).** Three files say the same thing: "the liveness obligation the exchange carried transfers to the replay/search machinery **undischarged**" (Block §0), "the replacement liveness proof is **owed** in the PSQ spec and is not asserted here" (Block I18), "no replacement proof is claimed here … §3.6 is a deletion record" (PSQ §0/§3.5). The obligation's cited home is a section titled `[DELETED]`. The specific case the deleted mechanism broke is still reachable: at the ROB head, store W needs `psLsElem` contiguous slots; the search window `(W, psq_resv_ptr]` is empty when W sits at the reservation pointer (§3.1 concedes "when W sits at the floor the retreat is vacuous"); the self-replay arm waits for "drain freed enough for the whole run", but drain requires `canWB`, which requires retirement, and W is the retiring store. Under the ORB the standing exchange broke this by promoting W's own older entry; under ADR 0044 the escape is "the head case dissolves by waiting", whose premise is that older *resident* entries exist and can drain. At the floor, none do. This needs either a proof or a mechanism (e.g. allow a head store's partial run to drain, or reserve a per-owner minimum).
   Relatedly, LRQ §3.8's own liveness argument ("every cause's wake is produced by an event outside the LRQ whose progress the LRQ cannot block") is only as strong as that undischarged PSQ proof, because `C_ST`/`C_SMF`/`C_RAW` wakes are produced by PSQ drain progress.
2. **Credit/slot conservation (C-05).** Two counters (`free_credits`, `eorn`) plus a physical free list plus `outstanding_beats` now move on three partly-overlapping event sets, and §2's own assert says "its proof is owed (it rides the conservation proof)".
3. **Frontier monotonicity (`g-21`).** Named as the obligation, marked **UNMET**, and the proof for six pointers over a ring with three different movement rules (advance, skip-marked, settled-escape, min-rule re-base) is exactly the kind of argument that should not be left implicit. The `visibility`/`retire_ready` coincidence ruling (F1) makes (b) "never skips a live un-ready entry" the only substantive part — and it is the part that needs the C-07 fix.
4. **LRQ generation atomicity (P-08).** LRQ §3.8 discharges the C1-4 multi-generator race by asserting a single caller; Parent W6a describes four. Whichever is true, the other must change — and the choice determines whether `k ≤ MaxFlowNum` (16-wide atomic multi-pop) is required or `k ≤ LoadPorts+1` (4-wide) suffices.

### 5.3 Two ordering holes worth tests today

* **P-02 — NC predicate.** Implement to Block I11 (`¬isCacheable`) and every `memoryPbmtNc` load serialises at the ROB head; implement to LRQ §3.3 (`side_effect`) and it does not. The set's own §5 predicates make these differ on exactly one legal code. LRQ §3.3 is the ruled text and Block I11 contradicts it inside the same sentence pair.
* **P-03 — NC one-shot window.** Head authorization is evaluated at LRQ selection; the PA request issues from LoadUnit s2, ≥2 cycles later. A redirect landing in that window is handled by §3.4 row 1 ("drop silently"), which drops the *result* — the device read has already been issued. Block §7 G-44's property (c) ("exactly one access lands") and property (b) ("squash-before-head re-executes it — the pass never issued") only hold if authorization is re-checked at issue. Cheapest fix: re-evaluate `rob_idx == rob_head` at the s2 `dcache_load_pa_req` issue for `side_effect` passes (it is a published register, no new state), or extend the redirect kill filter to veto the issue itself.

---

## 6. Hardware implementability

### 6.1 What is hardware-friendly (deliberately so)

* **Uniform cflow representation.** Scalar = 1 (load) or 2 (store) cfows; no UnalignQueue, no high-side special path, no `paddr2`, no `xhold`, no per-flow masks. [g-6]/[g-12]/F-62 close *by construction* rather than by new state. This is the single best decision in the design.
* **One age law, one comparison.** Sign-of-subtraction MSB, with the quadrant escape struck because it was measurably wrong (50.4% inversion), the `+1`-modulus counterexample driven as a reject test (G-33: at `VLQSize=120`, `LQIdxW` gave safe distance 64 against a live window of 120), and the extension bits defined per key. Correct and cheap.
* **Clear-at-admission doctrine (I20)** with the exit-path-coverage argument is exactly right for RTL, and the "no writer table may head `Written by (single writer)`" convention is a good enforceable rule.
* **Retire ≠ free** as two pointers and two events; `canWB`'s single setter; squash as mark-and-drain with no done-gate and no dispatch admission gate — all avoid the classic recovery-FSM tangle.
* **Per-cflow attribution** (`cflow_hint := lrq_idx`, `tlb_hint`, `match-and-drop` slot free, §20 G-16's hold) replaces tag-based attribution that could not separate two cflows of one uop; §20 G-29's "routing is not identification" and the refusal to widen `ReqTagW` are the correct hardware reasoning.
* **Producer-dedicated interfaces, no arbiters** (§20 G-52/G-39 `write_addr`, `alloc_tlb_txn`, `forward_query` fan-in with callee-owned `slot`): "no arbitration exists on this interface" is the kind of sentence that makes closure tractable.

### 6.2 Three closures I do not believe as specified

**H-01 — the one-cycle replay search.** PSQ §3.1: the search "follows as the immediately following step in the same pass and returns in the same pass"; selection is "a single-cycle combinational selection, the drain-walker selection mirrored: the youngest in-window id with the retire mark clear and a non-null link head, window-masked by the Block §0 ring interval test"; the action is to "replay-free [the victim's] **whole latched run**". That is, in one cycle: a 64-entry reverse priority scan × a 128-wide ring-window mask × a link-head non-null test, followed by the *sequential* release of up to `MaxFlowNum`=16 chained entries (each needing its `link_next` dereference to find the next). PSQ §2 explicitly forbids that shape elsewhere: "**The count is MAINTAINED per call, never derived: no reader computes it by walking the `link_next` chain — a traversal is not single-cycle hardware**". The two statements cannot both stand. Suggested resolution: cap the search to one victim per pass, make replay-free a **multi-cycle** state (a `replay_walker` that pops one link node per cycle and pays mutator 5 incrementally), and state that the StoreUnit's failed `write_addr` re-presents until the free completes — the spec already says the caller "waits for the result", so a 2–16 cycle search latency costs no correctness and removes an impossible arc. Note also that a *sequential* free is cheaper for `eorn`/`free_credits` bookkeeping, which currently must credit the whole run at one edge.

**H-02 — whole-uop coalescing in STA s0.** StoreUnit §3.1a: "the uop's full cflow set is computed here, in the STA s0 cycle, for every mode (deterministic, strided, segment, indexed alike)". For `MaxFlowNum`=16 flows that is 16 address additions (indexed: 16 index elements read from `idx_operand[VLEN]` and 16 adds), 16 line-tag extractions, an associative partition by line, and — per line — a per-bank multiplicity computation over up to 16 bytes × `BankAddrW` buckets, plus the alignment three-way and the `translate_req` issue. At VLEN=512 it is 64 of each. And `psLsElem` must be *known on the first s1 `write_addr` call* (M6(a) re-homed the credit release there), so there is no slack. The spec itself flags this: "Revisit only on an implementability finding for indexed/segment whole-set compute at s0 — then prefer a separate coalesce stage feeding STA instances, not an extra STA latch." **This review is that finding.** The load side already forked (C-A14: s0 → s0a/s0b); the store side's stated reason ("Store s1 is already a multi-cycle `write_addr` run, so no s0b single-stage mapping exists") does not address s0's combinational content, only s1's. Recommend the same s0a/s0b split: s0a computes the flow address set, s0b does the line partition + bank multiplicity, s1 consumes. Cost is +1 cycle of store latency (already ≥4), benefit is a closable datapath.

**H-03 — six (or eight) independent ≤128-entry prefix folds per cycle.** `st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`, plus `psq_cmt_ptr` and `psq_resv_ptr`. Each is specified as a monotone prefix walk with the same shape ("examines at most the entries in [current pointer, first non-advancing entry)"), each re-reading per-entry facts that are themselves ORs over the entry's cflow set (`addrValid`, `dataValid`, `cflow-resident` ∧ `raw_check_settled` ∧ `addr_arrived_cnt == psLsElem_latched` ∧ ¬stale, `resp_pending`). PSQ §3.8 concedes the modelling status honestly: "**XS's ≤4-step advance is a hardware artifact, not a semantic one: a real implementation pipelines this prefix advance**". That is the right instinct but the wrong hand-wave: a **pipelined** frontier is a **stale** frontier, and every consumer's correctness argument assumes same-cycle accuracy (RAW releases a registration at `is_not_before(visibility, sq_snap)`; a stale `visibility` release is the exact stale-read scenario M1 was added to prevent). So either (a) the folds must be incremental — per-entry facts drive event-based pointer updates with a single "oldest unmet" priority structure per fold, which is a real design and is *implied* by "resume state is the pointer itself" — or (b) pipelining must be given a staleness bound and every consumer must be proven against a lagged frontier. The spec currently does neither. Recommend: state (a) explicitly as the hardware contract (facts are event-driven, pointers advance on the fact's settle edge, never re-derived), then prove monotonicity per fold, which is what `g-21` already asks for.

**A-01** makes this cheaper than it looks: F1 rules `visibility` and `retire_ready` extensionally identical, so eight folds are really seven (and if the settled-escape and the `¬drained` conjunct are unified into one candidate-set definition, probably six). Do not maintain two 128-wide walks for "consumer identity and formula presentation".

### 6.3 A serial chain hidden in one combinational pass

Parent §3.1 #2's running-`avail` rule (G-27/G-28) is correct — a stale pre-bundle read overdrawn the pool (`{16,2,2,2}` = 22 against 20 → `free_credits = −2`) — and the fix is the right one. But as specified, one combinational pass must, **in program order across up to 4 requests**, per request: evaluate `VSQ-free`, evaluate `avail − its_takes ≥ own-head.nsLsElem` (needs `its_takes` = the credits **this arrival and every earlier arrival in the bundle** take this cycle, which folds in the NSQ-promotion draw), evaluate `avail ≥ nsLsElem`, and fold in the `PSQSize + eorn` cap (C-03). That is a 4-deep chain of subtract-and-compare with a shared head term, plus a per-thread "own head" read from the shared NSQ, inside the dispatch cycle, in front of `bc_free_sq_entries` which is computed from the same counter. It will not close at frequency. Options, in order of preference: (i) take the bundle in one pass but test only the **bundle sum** against `avail` (the sum is computable without ordering), then allocate in program order — the G-27 overdraft case is prevented by the sum test alone, and the head-priority term only needs the *head's* claim versus the *bundle sum*, not per-request; (ii) restrict `reserve_credits` to 2 pairs/cycle (already ruled by G-55) and pipeline admission over two cycles with the NSQ absorbing slack; (iii) pre-compute `avail_next` on the previous cycle's committed state and accept one cycle of staleness with a bounded over-draft guard. Option (i) is both smaller and easier to state.

---

## 7. Performance and cost recommendations

Ordered by (benefit ÷ effort). Each is a proposal against the current text, with the site that would change.

**F-01 — make the D-Cache wait a replay, not a park.** LoadUnit §3.5 parks the pass at s3, holding a pipeline instance for the whole miss latency ("Structural cost: the parked instance blocks its s2→s3 handoff, so its s0/s1 stall behind it"). The LRQ already houses the cflow, already attributes returns per-cflow via `cflow_hint`, and already has a cause set — the missing piece is only that the park is declared "Not an LRQ cause". Adding a `C_DATA`-style cause (or reusing the row-3 replay machinery with `cause = C_DATA`, block_ref = own `lrq_idx`) converts L1-miss behavior from **in-order pipeline blocking** to non-blocking: with `LoadPorts=3` and `DcacheReadPorts=3`, one miss currently costs 1/3 of load issue bandwidth for its duration and two cost 2/3, which is the dominant scalar-load regression in this design. The parked pass's *registrations* already persist (RAW §3.1 #3 depends on that), so the change is where the pass waits, not what it remembers. This also removes the row-5b RAR hold's justification for occupying an instance.

**F-04 — decouple RAR scan width from `RarP0Slots`.** §20 G-37 sets `RarP0Slots = LoadPorts` (3) with a **1/cycle** scan, which structurally guarantees a ≥3-cycle `resp[slot]` lag, which C-C16 converts into an s3 **hold** for every replaying pass ("this fate executes only when this pass's RAR `resp[slot]` is valid … the pass HOLDS at s3"). Two of the three s3 hold reasons (5b, and 3's RAR gate) exist only because the scan is narrower than the presentation. Making the scan 3-wide (three parallel `RARSize`-entry CAM passes, or a single pass producing three responses since all three queries share one table scan — one scan, three `query_key` compares per entry, which is barely more than one) removes the lag, the hold, and the whole `park re-query` (U-F12) complication. This is a genuinely cheap area-for-latency trade that also simplifies three specs.

**F-05 — narrow the commit gate.** Parent §3.4 and VSQ §3.2: "ROB-head advance is blocked at `psq_cmt_ptr` **regardless of the head instruction's type**". That converts every store STA/PSQ hiccup into a global retirement stall, which is the mechanism most likely to erase this design's out-of-order benefit. The reason given is compositional elegance ("by starvation, no new Commit term"). A cheaper rule with the same correctness: block commit at the head **only when the head instruction is (or contains) a memory uop whose cflows are not resident**, and let non-memory heads retire — the ordering property R5 buys is "no younger load completes against an invisible store", which is enforced by `retire_ready`/RAW, not by freezing the whole ROB. If the all-commit form is kept deliberately, §7's perf window (±10%, report-only) should be re-baselined with a microbenchmark of integer work behind a TLB-missing store, because the current plan will not detect this class until a real kernel runs.

**F-06 — size `TLBTxnN` against latency, and make the retry non-blocking.** The store TLB transaction table is one global 16-slot table, "not tiered … because `DTLBPorts` is untiered", and full ⇒ the STA **pass holds s0** and re-presents until granted; §20 G-44-Q7 explicitly declines to add replay budget ("table-full RETRY covers the doubled demand"). Outstanding slots are also held until the response is matched-and-dropped even across a kill (§20 G-16). A full-flush TLBI (`mark_stale` is "full-flush shape") marks every translated PSQ entry, and each re-issues its **own** `translate_req` with **its own** slot — up to `PSQSize`=64 requests against 16 slots. The store issue path therefore saturates for the duration of the walk. Two changes: (i) size `2^TLBTxnN ≥ store-side translate rate × expected response latency` (the same argument the design already uses for `PSQCredits`, applied to a different resource), or make it tiered with the rest; (ii) release the s0 pass on a full table (requeue into the NSQ, which exists precisely to park stores) instead of holding an issue slot. Also: `IORN`'s "value equals the over-reserve depth parameter's value" ties a *translate* resource to a *PSQ* headroom number for no stated reason (C-03).

**F-07 — cap the stale-class preemption.** LRQ §3.3: "Whenever a stale candidate exists, the stale class takes `reissue_out`: normal candidates are ineligible that cycle", at 1 re-issue/cycle over up to `LRQSize`=120 entries. A full-flush TLBI therefore produces a multi-cycle total replay blackout, and a TLBI stream can starve the load pipeline indefinitely. XS's `replay_all` has the same shape but with `free_count`-based backpressure rather than a preemption rule. Suggest oldest-first interleaving (a stale entry competes in the same Level-2 age scan rather than preempting it) — same correctness, no starvation.

**F-08 — fold the RAW key like the RAR key.** RAW uses `paddr[27:4]` with the line test on `paddr[27:6]`: 22 line bits, exact, **not hashed** (LQSupport §3.2). A 48-bit PA space has 2^42 cache lines mapping into 2^22 key values, so **2^20 lines share each key**; two cache lines 2^28 = 256 MB apart collide. Combined with a byte-lane overlap (`entry_key[1:0] == query[1:0]` plus the mask-CAM test) that is a false violation, and the repair cost of a false RAW is a **nuke: squash + refetch** of everything from that load's instruction onward. The RAR path already XOR-folds high address bits into its 16-bit key (§3.1); do the same for RAW at no width cost. This is a performance-only change (a false nuke is architecturally safe) but it is a *silent* performance leak that no listed test constructs — a PA-space-strided scatter benchmark would show it.

**A-02 — replace PSQ `bank_map` with `byte_present[64]`.** PSQ §2 stores per-byte `{present, bankaddr[BankAddrW]}` = 64 × 3 = 192 bits per entry, then "expands combinationally to the uniform `BytePresentW = 64` line bitmap (the forwarding key)" — a 64-entry × 192→64 expansion in the forwarding compare path. The geometry itself shows the redundancy: §0's cflow row says "line offset = `n + VLENB·bankaddr[n]`", so for a byte at line offset L, `bank = L mod VLENB` and `bankaddr = L div VLENB` — both functions of L alone. Storing the 64-bit presence map (which is already the forwarding key, the RAW `byte_present`, and the drain byte-key set) is sufficient and complete: 64 bits instead of 192 per entry (8.2 Kb saved across `PSQSize`=64), no expansion network, and the "one cflow beat = one call" payload becomes a mask plus a base line address. Same change applies to the LRQ's stored `mb_link.bank_map`. This removes a stated combinational dependency from the forwarding critical path, which is the hottest path in the block.

**A-03 — relocate the per-uop credit records to the VSQ or merge them.** Five `(tid, vsq_id)`-indexed tables live inside a 64-entry structure, at depth 128. `nsLsElem` itself now exists in **three** places — the VSQ entry's `nsLsElem` (§3.1's carve), plus `nsLsElem_resv`, plus `sta_nsLsElem`; PSQ §2 concedes it directly: "`nsLsElem_resv` and `sta_nsLsElem` hold equal values at different lifecycle points; the §20 G-1 branch keys off the STA latch pair — **no merge**", and separately "(The VSQ holds the same number for its own record, but nothing reads it for the credit return: R1 moves the *computation*, not a payload)". A single field with a `written_atSTA` flag, or moving both copies onto the VSQ entry that already carries the number, removes two 128-entry arrays and shrinks I20's clear-at-admission audit from five records to two. Note the design tension worth naming: `VecUopEntries` and the VectorLSQ record were **deleted** for being the wrong home for per-uop state, and the same per-uop state now exists as (i) five PSQ tables keyed by VSQ id, (ii) a VectorLSQ `iq-idx latch` of `VLQSize + VSQSize` = 248 entries, and (iii) three parent-side tables (`state_pending_lq`, the Q-5′ pending table, the `sc_rec` reach). "The record was eliminated" is true of one file and not of the design.

**A-04 — resize `state_completion_q`.** It is VLQ-sized (120) at Block §2.2; accept rate and fire rate are both `VLoadPorts`=1 and each accepted uop produces exactly one record, so the queue can only grow when the fire port is stolen by a faulted completion, of which at most `MergeBufferSize`=16 can exist. `MergeBufferSize` (+2) is the derived bound and it is ~7× cheaper.

**D-01 — unify the placeholder/zero-participation exclusion.** Six different mechanisms currently cooperate to keep FENCE placeholders and zero-participation stores from pinning frontiers: the object-level "(with store bytes)" test, the settled `psLsElem = 0` reading, the `drained` placeholder carve-out, the `¬drained` escape, the candidate-set exclusion (BLK-1), and the per-frontier barrier clause — plus `sq_empty`'s separate barrier conjunct (PAR-5). PSQ §3.8 itself lists "the four of the five frontiers' placeholder treatments". Each is individually correct and each was added to close a real wedge. Collectively they are the reason C-01/C-07 could happen: a new frontier must know all six rules. Suggest a single per-entry **kind** field on the VSQ (`MEM`, `BARRIER_FENCE`, `BARRIER_AQ_ANCHOR`, `CBO`) plus one derived `holds_fold(kind, frontier_id)` table, published once by the VSQ, and rewrite the six folds as `oldest entry with holds_fold(i, this_frontier)`. That is one 2-bit field and one LUT in place of six scattered conjuncts, and it makes adding a seventh frontier safe.

**D-02 — separate the vocabulary from the history.** The largest usability change available, and it needs no design work: move every struck span and dated amendment callout into a per-file appendix (`## 10. Amendment history (non-normative)`), leaving normative text stating only the current rule with its ruling id. Measures: ~750 struck spans, 68 amendment blocks, and normative sentences such as StoreUnit §3.2 #1's "**Ruled:** the kept store-side `is_frag1` bit becomes the cross-line **LINE INDEX**" immediately followed by "SUPERSEDED by §20 G-31 … is not a line index anywhere". A reader (or an LLM-based implementer, which is what this project's workflow appears to be) must invert "Ruled:" from context. Block §8's nine tables (only two of which are history, and seven of which are pure pointers to §0/§2/§6/§7) should collapse to the one thing they contain that no other section does: the coverage map proving every ruling has a Block-side site.

---

## 8. What this spec set does unusually well

Worth stating plainly, because the critique above is long:

1. **Negative test obligations on nearly every rule.** §7's per-ruling "Negative:" clauses (a stale-id compare beyond the safe distance, a `C_FF` waiter asserted *not* to wake at drain, a `line_idx` assertion that must be absent, a build keyed on `tag` failing the duplicate-request test) are the strongest anti-regression device in the set and are rare in specs at this level.
2. **Defect provenance kept with the fix.** M1, M2, M3, G-1, G-12, G-18, G-27/28, G-31, G-33, C-E37, C-C21, C-C16 and the rest each state the failure they close, often numerically (the `is_before(0,100)` inversion at `VLQSize=120`; `{16,2,2,2}` = 22 against 20; "128 FENCEs wedge dispatch"; "up to 15 stranded credits"). That is a genuine institutional memory.
3. **Honest status reporting.** I8 PENDING, "Gate 2 not green", `test_frontier_monotone.py` "STATUS: UNMET … must not be read as satisfied", "no replacement proof is claimed here", "the census is stale by design", the `[g-8]` CLOSED-VOID tombstone for a never-subject flag id, and the refusal to invent a home for U-T01's five unhomed rows. I have never seen a spec set mark its own unmet gates this consistently; it is why most of the findings above were findable at all.
4. **The width-home and cite-first disciplines** (§2's "one width home" table, the sweep-(c) acceptance form that "cannot pass on a rename alone", the LQSupport correction returning `age_matrix` ownership to the VSQ) are the right architecture for a 15-file set.
5. **Cross-structure writes are declared, not hidden** — `write_addr` writing the VSQ's `link_head` (C-G02), the W19 second-listener pattern for the zero-participation credit release (G-22: "not a call, and not a new port"), the refusal to add a `credit_return` payload field in favour of PSQ-side computation (R1). Declaring the coupling is far better than pretending the edge is parent-routed.
6. **The memoryType slice model** — one encoding (§5.1), reserved codes that raise on any wire, `classify()` pseudocode with the PBMT-overrides-PMA foot-gun named, and a per-spec slice table where no sub-spec restates the encoding. Clean, testable, and a good pattern for other blocks.
7. **Determinism made executable.** I6's R3 F-41 fix (from "nothing uses id()-based scheduling" to "expected values invariant under re-run of the same seed and under shuffled construction order") and I8/I9/I10's conversion of unverifiable invariants into joins and censuses is the right kind of rigor.

---

## 9. Prioritized action list

**Must close before RTL (correctness-blocking):**
1. C-07 — fix the ring-distance premise: bound `sq_snap` staleness at dispatch admission, or re-widen the key and drop the "no tag" rejection.
2. C-04 — resolve `canWB` head lifetime (recommend moving the mark to the VSQ entry).
3. C-05 — reconcile credit-vs-slot with the 2026-11-04 accept-release ruling; restate I1, §2.6, §6.6 and PSQ §3.0 against one model.
4. C-06 — pick one epoch consumption gate (recommend the published level) and conform Block §3.3 and LRQ §3.6.
5. P-01 — discharge or mechanize the PSQ-full-at-head progress case; stop citing a `[DELETED]` section as its home.
6. C-01 — land `resp_frontier` (publisher row, I17, §7(d), TB sampler, VSQ fold owner).
7. C-02 / C-03 — `NSQSize`, `IORN`/`eorn`, `W`, `num_w_delay`, the ROBSize share, `L1_HIT_LAT`/`ISS_LAT`: values or derived formulas in Block §2.
8. P-02 / P-03 — NC head-gate predicate and the authorization-to-issue window.

**Should close before RTL (implementability):**
9. H-02 — s0a/s0b split for Vector-STA coalescing (or a documented timing budget).
10. H-01 — make the replay search multi-cycle; remove the traversal prohibition contradiction.
11. §6.3 — replace the per-request serial `avail` chain with a bundle-sum test.
12. H-03 — state frontier folds as event-driven incremental pointer updates; prove per-fold monotonicity (`g-21`).

**High value, low cost:**
13. F-01, F-04 — non-blocking D-Cache wait; RAR scan width.
14. A-02, A-01, A-04, A-03 — `byte_present[64]`, retire one identical frontier, resize the completion queue, dedupe the credit records.
15. P-04 … P-07 — the four numeric/formula/field-ownership inconsistencies (each is a one-line edit once identified).
16. D-01 — the `kind` field + one hold-table, replacing six placeholder carve-out spellings.
17. The four mechanical sweeps in §4.2 — then run them in CI next to Gates 1–4; they are the only items that prevent recurrence.

**Process:**
18. Resolve ADR 0044's status: either accept it and delete the ORB text rather than striking it, or restore the deleted sections as normative until accepted. Today the set has already executed a PROPOSED amendment.
19. D-02 — move struck text and amendment callouts to appendices.
20. Create the 242 missing test files, or re-scope I8's claim so the set's verification posture is not "243 obligations, 1 file".

---

## 10. Evidence appendix (sweeps run)

| Sweep | Method | Result |
|---|---|---|
| Frontier count agreement | token + "the {n} frontiers" phrase census | Block §0/§3.6/§7(g-21) = 6; Block I17/§7(d) = 5; Parent §3.4 header = 5 vs its own line 206 = 6; PSQ §3.8 = 6 (×2) and 5 (×4); TB §4 #10 = 5; load-side specs = 0 occurrences |
| `resp_frontier` / `resp_pending` | per-file counts | Block 5/1, Parent 1/0, PSQ 7(+`resp_frontier_gates`)/8, VSQ 8/4, others 0. `resp_frontier_gates` is a third spelling vs §7(d)'s `{bare, _frontier}` rule |
| `P0Slots` formula | normalised RHS per occurrence | Block, RAW: `(storeAddrPorts + VStoreAddrPorts) + DeferredFirePorts` (4); **RAR §3.4: `… + DcacheWritePorts + DeferredFirePorts` (5)**, labelled "as amended" |
| Constants used in normative predicates without a §2 row | symbol enumeration vs §2 tables | `NSQSize` (no value), `IORN`, `EORN`/`eorn`, `W` (TBD), `num_w_delay` (1 and 2), `ROBSize` share, `L1_HIT_LAT`, `ISS_LAT` |
| Banned writer-table heads (I20 check) | literal grep | 2 hits, both inside struck text in Block I20 itself → **passes** |
| `XIdxW = ceil(...)` outside §2 (sweep (c)) | regex + context | 1 hit: PSQ §1's widths line, which opens with "Widths per Block §2" → **passes** as a citation form; but `IORN`/`EORN`/`W` are undefined symbols the sweep does not cover |
| Line-number citations (U-T08 ban) | pattern `Name:NNN` | 13+ live in sub-block normative text (`PSQ :120`, `PSQ :289` self-cites, `Block :235`, `Block :259`, `LoadUnit:79`, `Block §3.1:279`, `SU:80`, `VSQ:94`, `RAW:41`, `RAW:102`) → **fails** |
| Admitted-owed markers | grep owed/TBD/unmet/PENDING/undischarged | 325 total (Block 81, Parent 57, LoadUnit 40, PSQ 34, MB 26 …) |
| Revision-history density | `~~` pairs, dated amendment blocks | ~750 struck spans, 68 amendment callouts, 3,733 ADR ruling cites, 95 "cited, not restated", 513 "home" |
| Test-file existence vs obligations | §7 census vs `pymtl3/o3-block-tests/` | 243 distinct `test_*.py` named; 1 on disk; Gate 2 `wrow_census` self-reported not green; `W19b` unresolved; `g-21` UNMET; 0 of 15 test plans exist |
