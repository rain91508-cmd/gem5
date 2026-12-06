# LSQv2 `block_spec_cl_ste100` — Independent Consolidated Spec-Set Review

**Reviewer:** MiMo-V2.6-Pro (main agent, independent)
**Date:** 2026-12-07
**Scope:** the 15 `LSQv2*` files in `block_spec_cl_ste100/` (Block skeleton + 13 sub-block specs + TestbenchInjection)
**Method:** full read of every `LSQv2*` file in the ste100 set, then cross-file coherence, correctness, and hardware assessment.

## Independence statement

This review was produced independently in the main agent. It did **not** read any other reviewer's report in the `reviews/` folder, and it did **not** read the original spec set at `block_spec_cl/LSQv2*` (which the task states contains the same functionality). Every finding below derives solely from the ste100 spec text.

## Verdict (executive)

The LSQv2 ste100 spec set is a **mature, unusually rigorous, and functionally well-reasoned** load/store-queue specification. It is internally consistent across almost all of its many cross-references, the core ordering/credit mechanisms are logically coherent and their subtle failure modes (pre-STA vacuity, id aliasing, AMO deadlock, replay-limbo) are explicitly closed, and it is written to be deterministic and machine-checkable. The architecture is **functionally correct to the level a spec can establish**, and it is **implementation-friendly in structure** (clear state tables, symbolic widths, per-cycle bounds, clear-at-admission discipline).

The cost of that rigor is **extreme density**: the set leans on heavy forward/backward cross-referencing and a project dictionary, so it is self-contained *within the set* but not standalone for a cold reader, and several per-cycle combinational folds and CAM structures are implementation-expensive and left with an "area/timing is a separate derivation" deferral. A small number of genuine cross-file inconsistencies and one definitional tension (the VSQ age matrix) should be fixed before the set is frozen.

I find **no functional correctness bug**; the findings are consistency/clarity issues and hardware cost/timing risks. Severity-ranked findings are in §8.

---

## 1. Consistency

**Overall: very good.** For a set with ~60 wiring rows, six ordering frontiers, a 5-mutator credit model, and hundreds of `§x.y` cross-references, contradictions are rare and the authors have clearly done repeated reconciliation passes (many seams carry explicit "the two spellings name one quantity" bridging notes). The widths are single-homed in Block §2; the `memoryType` encoding is single-homed in Block §5; the predicate law is single-homed in Block §0. These "one home" disciplines are the backbone of the set's consistency and are enforced well.

Findings (genuine inconsistencies / off-by-one / definitional tension):

- **C1 (Medium) — StoreSet clear/decay counter basis is stated two ways.** Block §2.2 ("StoreSet clear period" and "strict decay" rows) says `clearCounter` / `strictCounter` "increments by 1 for each `alloc_store` effect, that is, **for each store record allocated**." StoreSetCL §3.1 #4 and §3.2 #5 say the counters advance **only on hit effects** ("On miss … skip the LFST write **and counter advance**"). Miss-born `storeList` records *are* allocated, so the two phrasings disagree on whether a miss-born record advances the threshold/decay counters. StoreSetCL is internally consistent (hit-effect); Block §2.2 is the outlier. Fix: change Block §2.2 to "for each `alloc_store` **hit** effect" (or make StoreSetCL advance on every inserted record). This matters because the SSIT-clear period and strict-decay cadence are sized off these counters.

- **C2 (Medium) — The store-side age mechanism is described as both a "pre-computed age matrix" and "no PSQ-side age matrix."** PSQ §0 ("Age" row) reads "Age is the VSQ id, read from a **pre-computed age matrix** over VSQ ids." PSQ §2 reads "This structure holds **no PSQ-side age matrix**. Age is VSQ-id order alone, compared on the shared ID ring under the Block §0 interval test." VSQ §1.3 and LQSupport §3.5 describe `age_matrix(a,b)` as a VSQ-owned, VSQ-exported relation that PSQ forwarding consumes. These three statements are individually plausible (the "matrix" can be read as a VSQ-exported combinational age-comparison *function*, not a stored PSQ table), but on their face PSQ §0 and PSQ §2 contradict each other, and it is left ambiguous whether PSQ forwarding youngest-match (PSQ §3.3) calls a VSQ `age_matrix` primitive or does its own ring subtraction. Fix: pick one model and align PSQ §0/§2, VSQ §1.3, and LQSupport §3.5 to it (recommended: "age is a VSQ-exported `age_matrix(a,b)` combinational compare; PSQ stores no age table").

- **C3 (Low) — Replay-cause ordinal naming is off by one.** Block §1: "`C_KILLED` = 8 is the 8th value and `C_DM` = 9 is the 9th replay cause." Value 8 is the 9th of the 10 values; LRQ §0 correctly lists `C_FF..C_RAW`=0–7, `C_KILLED`=8, `C_DM`=9. The set is consistent that `C_DM` is the 9th *replay* cause (excluding `C_KILLED`, a kill mark), but "8th value" is loose. Cosmetic.

- **C4 (Low) — Invariant numbering skips I7.** Block §0 lists I1–I6 then I8–I20. Either I7 was deleted without renumbering or the gap is intentional; the reader cannot tell. Cosmetic, but a spec this disciplined should close the gap or note it.

- **C5 (Low) — Section numbering jumps §6 → §9.** The Block contents/section list runs 0…6 then 9 (CL Modeling Conventions); §7/§8 are absent (template remnants). Cosmetic.

- **C6 (Low) — RAR-hash comment inaccuracy.** LQSupport §3.1 says the high fold "covers paddr[6..49] once each," but `low` also folds paddr[6..10] and paddr[45..49], which are already in `high`. The fail-safe direction (false-positive-only, never false-negative) still holds because the hash is a deterministic function of the PA; only the comment over-claims disjointness. Cosmetic.

Everything else I checked reconciles: `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` evaluates consistently at parity (80≥22) and minimal (24≥22); `is_frag1` is uniformly presented-0 on the store side across Block/StoreUnit/PSQ/Parent; the `VSQIdW`/`LQIdW` safe-distance reasoning is coherent (256 at depth 128, and the depth-120 case is explicitly called out as 256≠240); the credit lifetime arithmetic (scalar −2/+1/+1, cross-line −2/+0/+1/+1) is consistent between PSQ §3.0 and TestbenchInjection §4 #4; the `sta_done` born-clean rule is uniform across PSQ/VSQ/Block; and the identity law `(rob_idx,uop_idx) → uop_id=(entry_id,uop_idx)` is consistently enforced.

---

## 2. Clarity

**Overall: accurate but hard to read.** The specification is precise — tuples, formulas, and identifiers are exact and distinguished from prose — but the writing style optimizes for completeness and single-homing over readability:

- The Block §0 concept rows are very long single paragraphs that pack several interlocking rules (the `PSQCredits`, `sta_done`, `is_before`, and `sq_snap` rows each run to hundreds of words). They are thorough but a reader must parse nested qualifications in one breath.
- Cross-referencing is pervasive: a sub-block will "cite, not restate" a rule whose home is two files away (e.g., the visibility condition's home is PSQ §3.8, its Block-surface home is §0 I18, its consumer is RAW §3.1/§3.2). This avoids duplication but forces constant navigation; the "Contents" lines help but the dependency graph is dense.
- The `is_before`/`is_not_before` sign-of-subtraction law and its `(frontier, reference)` operand convention are defined once and relied on everywhere; they are stated precisely, but a couple more worked micro-examples of the operand order at first use would prevent the most likely implementation inversion.
- Positive: the use of "decisions in force," "mutation discipline," "Set / cleared by" columns, and explicit "no X exists / do not re-add Y" negative statements is excellent for clarity of *intent* and prevents drift. The cause-arbitration order, the intra-pass order tables, and the timing tables are clear and valuable.

No rule was *unintelligible*; the issue is effort-to-understand, not ambiguity. A short top-level "architecture overview + one end-to-end trace per path" primer before §0 (or a dependency map) would materially improve clarity without touching normative text.

---

## 3. Self-containment

**Within the LSQv2 set: good. Relative to a cold reader / whole core: partial.**

- The Block claims "A reader needs no v1 spec for this block," and within the set that largely holds: the vocabulary (§0), widths (§2), memoryType (§5), predicate law, and flows (§6) are all internal. Sub-blocks correctly cite Block §2 for widths rather than redefining them.
- However, the set is explicitly **not** standalone: it depends on a project dictionary ("words … have the meanings in the project dictionary"), and §9 lists ten external dependencies plus the prose is saturated with references to DTLBProbeCL, Commit/ROB, IQ, WriteBack, MMU, PL2, L1DCache, Scoreboard, ReadOperand, PhysRegFile. The "external dependencies are the only exceptions" claim is technically true but understates how much a reader must already know about the surrounding core to follow the retire gate, squash fan-out, IQ-echo, and Sbuffer interactions.
- Cross-file internal references were, in my reading, resolvable — every `§x.y` I followed existed. That is a notable achievement given the volume.

Recommendation: either soften the "no v1 spec needed" claim to "no v1 LSQ spec needed, but core-level familiarity with Commit/ROB/IQ/MMU/PL2 and the project dictionary is assumed," or add a one-page dependency primer. This is a documentation-framing issue, not a spec defect.

---

## 4. Logical coherence

**Overall: strong.** The set's hardest logical problems are named and closed rather than hand-waved:

- **Pre-STA vacuity** (empty-set universals `cflow-resident`/`raw-check-complete` reading true before `sta_done`): the `sta_done` conjunct is introduced as a first-class fix, with the born-clean-at-admission rule (I20) making it structural. Coherent and well argued.
- **Id aliasing** (I19): the widened age key + liveness gate + hard span assert is a coherent three-part scheme; the pinning lemmas (R, V) and residual classes (placeholders, cancel-marked, predicted-store carriers) are enumerated rather than assumed.
- **AMO-DRAIN deadlock-freedom:** the pre-own-reserve `sq_snap` construction and its proof that the AMO's own SQ half lies at `vsq_id ≥ sq_snap` (breaking the drain⇐RMW⇐load cycle and emptying the forward window) is logically sound.
- **Credit conservation:** five mutators with a three-branch cancel return and replay-free residual is intricate but the arithmetic closes (TestbenchInjection §4 #4's five-term form).
- **Store-load ordering** rests on the visibility frontier + RAW nuke (squash+refetch) with no load-completion gate; the "program-order hold on the store, repair-by-nuke on the load" split is coherent, and the RAW `num_w_delay=2` + P0–P3 "matched-delay pair" is explicitly shown to be the correctness keystone.

Coherence caveat: coherence is achieved by *very* tight coupling of timing constants (e.g., RAW `num_w_delay=2` must pair with the 3-stage pipeline; `FlowIssueRate=1` is what the LRQ no-cycle argument is written against). These are coherent as written but fragile — a downstream implementer who changes one constant breaks a proof that lives in another file. The set should state these cross-file timing couplings in one place (a "timing-coupling invariants" list) so they are not silently broken.

---

## 5. Functional correctness

**No functional correctness bug found.** The mechanisms that establish correctness are present and, as far as a spec can demonstrate, sound:

- Multi-core load-load ordering (RAR `flushAfter`, older-result-preserving inter-instruction arm + intra-instruction `include_anchor`).
- Store-to-load ordering (visibility frontier + RAW registration/release + nuke; `C_SMF`/`C_FF`/`C_SMF` wake split onto `drain`/`visibility`/`data_ready`).
- Post-commit memory ordering (`canWB` drain with `squash ∩ canWB = ∅`, head-early per-uop drain).
- Atomics/LL-SC (`sq_snap` pre-own-reserve, AMO two-write RMW, SC verdict poll, LR/SC reservation with the closed four-mutator loss list).
- TLBI freshness (stale-on-entry, structural no-era-stamp rejection, entry-driven re-translation, `tlbi_sync_comp`).
- Fault/`vstart` handling (three-case `vstart`, trap grant, post-`vstart` cancel, first-fault `fof` truncation with `vl_new` single-carrier).

Areas where correctness is **load-bearing on precise timing** (flagged for implementers, not bugs):
- The RAW detection correctness depends on `num_w_delay = 2` pairing with the P0→P3 pipeline and the same-pass bypass closing the N/N+2 window (RAW §4). If either half is retimed independently, the last-blocking-store case can be missed.
- Optimistic `datavalid=True` registration + revoke discipline (RAW §3.1 #3) is sound but relies on every non-productive pass revoking; the `willRevoke` mask is the guard.
- RAR born-released fold covers the allocation-time release window; correctness of the load-load ordering across the CAM write latency rests on that fold being exactly the {N−1, N} window.

---

## 6. Hardware implementation friendliness

**Structurally friendly; a few structures are expensive and a few paths are timing-critical.**

Friendly aspects:
- Symbolic VLEN-derived widths, no bare capacities (I2), single width home (Block §2).
- Explicit per-occupancy state tables with "Set / cleared by" columns and the clear-at-admission doctrine (I20) — directly translatable to RTL and assertion-friendly.
- Determinism (`det=1`), one-call-per-interface-per-cycle (I5), per-cycle bounds on every port, and named intra-pass order tables.
- FreeList / CAM / prefix-walk conventions are stated once and reused.

Hardware cost / timing concerns:
- **H1 (High, timing):** the six ordering frontiers (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`) plus `psq_cmt_ptr` are **combinational prefix folds over up to `VSQSize` = 128 entries recomputed every cycle** (PSQ §3.8, Block §0 "VSQ-id frontiers"). The set explicitly defers "the timing and area budget of the combinational fold." A 128-entry, seven-fold-wide combinational prefix reduce is a long critical path; this is the single biggest timing risk and needs a concrete derivation (e.g., tree/hierarchical fold or registered staging) before RTL.
- **H2 (High, area/power):** CAM-heavy structures — RAR (96-entry hashed-PA CAM + release/query ports), RAW (56-entry 24-bit key + mask CAM, `P0Slots`=4 wide), PSQ forward CAM (64-entry line+bitmap, `LoadPorts` wide), StoreSet `storeList` (128-entry CAM) — plus the `elem_set` two-tenant reuse in the PSQ `data` buffer. These are content-addressable over full arrays; banking is mentioned only as "floorplanning." Area and match-line power need sizing.
- **H3 (Medium):** single global `free_credits` counter with **five mutators** resolving in one cycle (reserve / STA-release / accept-pop / cancel-return / replay-free) plus the parallel `eorn` cap counter; correct multi-writer arbitration/summation per cycle is non-trivial.
- **H4 (Medium):** the two-tenant PSQ `data` buffer (`elem_set` between `write_addr` and `write_data`, then store bytes) with read-before-write and the park-reuse tenancy inversion is clever storage reuse but is a subtle RTL hazard (ordering of STD read vs same-cycle `write_data` overwrite).
- **H5 (Low):** per-`(tid, vsq_id)` records (`nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, `addr_arrived_cnt`) need a keyed home alongside the VSQ slot; the spec keys them by `(tid, vsq_id)` but the physical storage/access (indexed by `sq_idx`?) should be stated.

---

## 7. Performance & hardware-cost improvement suggestions

Ordered by likely impact:

1. **Widen the serialized 1-wide vector datapath (biggest perf lever).** The set's own costing note (Block §2.3) admits `VLoadPorts=VStoreAddrPorts=FlowIssueRate=DcacheWritePorts=1` compose to a maximal uop taking `MaxFlowNum`=16 drain cycles and `psLsElem` STA cycles. Raise `FlowIssueRate` and `DcacheWritePorts` (and/or allow multi-cflow issue per pipeline) to cut vector memory latency/throughput; the spec's `alloc_width=MaxFlowNum` and partial-accept machinery already tolerate wider generation.

2. **Pipeline or hierarchically fold the six VSQ-id frontiers + `psq_cmt_ptr`.** Replace the flat 128-entry combinational prefix fold with a two-level (or registered) fold so the release/retire/visibility gates meet timing. This is a timing win with minimal functional change (the published pointers stay monotone).

3. **Reduce CAM cost.** For RAR/RAW, exploit the documented fail-safe direction (false-positive-only): a narrower hashed pre-filter feeding a smaller exact stage, or banked/partitioned match lines, can cut area/power without correctness loss (no false negatives is preserved). For the PSQ forward CAM, a partial-tag + `byte_present` pre-filter can prune the full-array compare.

4. **Dynamic scalar-store credit reservation.** `nsLsElem = 2` for *every* scalar store over-reserves the aligned-majority case; only the STA release returns the second credit. If even a cheap alignment predictor (or dispatch-time EA low-bit hint) is available, reserve 1 for predicted-aligned stores to shrink the effective PSQ occupancy window and reduce NSQ parking. (Optional; the current worst-case reservation is safe.)

5. **Consider a bounded per-thread credit slice or age-based admission** instead of one fully global first-come counter, if cross-thread credit starvation shows up in the NSQ round-robin; the current global design is simple but a blocked head can convoy (Parent §3.6 rule 0). Trade simplicity vs fairness deliberately.

6. **Simplify the delayed-write CAM visibility if hardware allows.** The RAR `num_w_delay=1` / RAW `num_w_delay=2` model is behaviorally load-bearing and forces the born-released fold and same-pass bypass. If the physical CAM provides same-cycle write-match (or the design accepts a one-cycle match latency uniformly), the born-released fold and P0 same-pass bypass can be simplified, reducing the RAW correctness fragility noted in §5.

7. **Optional store-data forwarding / multi-store merge for `C_SMF`.** The set explicitly excludes multi-store merge (an uncovered request takes `C_SMF`). Allowing a load to be covered by the union of two same-line stores (or a small coalescing buffer) would cut `C_SMF` replays for split stores; this is a pure performance feature and correctly backstopped today.

---

## 8. Findings (severity-ranked)

| ID | Sev | Area | Finding |
|----|-----|------|---------|
| H1 | High | HW/timing | Six VSQ-id frontiers + `psq_cmt_ptr` are per-cycle combinational prefix folds over ≤128 entries (PSQ §3.8); timing/area budget explicitly deferred. Needs a derivation / pipelining. |
| H2 | High | HW/area | CAM-heavy: RAR(96)+RAW(56)+PSQ forward(64)+StoreSet storeList(128) full-array content match; banking deferred to "floorplanning." Needs sizing. |
| C1 | Medium | Consistency | StoreSet clear/decay counter basis: Block §2.2 says "per `alloc_store` effect / per store record allocated"; StoreSetCL §3.1 #4/#3.2 #5 say "per hit effect" (miss skips counter). Contradiction. |
| C2 | Medium | Consistency | Store-side age mechanism described as both "pre-computed age matrix" (PSQ §0, VSQ §1.3, LQSupport §3.5) and "no PSQ-side age matrix" (PSQ §2). Align the model. |
| H3 | Medium | HW | Single global `free_credits` with 5 mutators + `eorn` cap resolving per cycle; multi-writer arbitration needs care. |
| H4 | Medium | HW | PSQ `data` buffer two-tenant reuse (`elem_set`→store bytes) with read-before-write and park-reuse inversion is a subtle RTL hazard. |
| S1 | Medium | Self-cont. | "No v1 spec needed" claim understates reliance on project dictionary + ~10 external core blocks; add a dependency primer or soften the claim. |
| C3 | Low | Consistency | Replay-cause ordinal "C_KILLED = 8 is the 8th value" off-by-one (value 8 is 9th). |
| C4 | Low | Consistency | Invariant numbering skips I7. |
| C5 | Low | Consistency | Section numbering jumps §6 → §9. |
| C6 | Low | Consistency | RAR-hash "covers paddr[6..49] once each" comment ignores `low`'s overlap. |
| H5 | Low | HW | Per-`(tid,vsq_id)` credit/arrival records: physical storage/access not stated. |
| T1 | Low | Clarity | `is_before` operand-order convention would benefit from worked first-use examples. |
| T2 | Low | Coherence | Cross-file timing couplings (`num_w_delay=2`↔RAW pipeline, `FlowIssueRate=1`↔LRQ no-cycle) should be listed in one "timing-coupling invariants" place. |

---

## 9. Conclusion

The LSQv2 `block_spec_cl_ste100` set is production-quality specification work: consistent to a high degree, logically coherent on its hardest problems, functionally sound, and built for deterministic, assertion-checkable implementation. My only "must-fix-before-freeze" items are the two Medium consistency findings (**C1** StoreSet counter basis, **C2** age-matrix definitional tension); the two High items (**H1** frontier-fold timing, **H2** CAM area) are hardware risks the spec itself flags as deferred derivations and should be driven to concrete numbers before RTL; the rest are polish. The largest performance opportunity is the deliberately serialized 1-wide vector memory pipeline (§7.1). With the two consistency fixes and a concrete timing/area derivation for the frontier folds and CAMs, the set is ready to move forward.

*End of independent review.*
