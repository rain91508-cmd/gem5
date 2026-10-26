# LSQv2 Spec-Set Independent Review — Coherence, Self-Containment, and Duplication

**Date:** 2026-10-26  
**Review type:** independent, spec-text-only audit; no specification edits  
**Scope:** the 15 `LSQv2_*` normative specifications in `src/cpu/pyo3/docs/block_spec_cl/`, including the Block, Parent, TestbenchInjection, and 12 child specs. ADR 0043 was consulted only to interpret the current authority where the specs cite it. No review-folder report was opened or used as evidence.

## Executive assessment

The LSQv2 design is extensive and its major mechanisms are often carefully partitioned: the PSQ owns cflow storage and credits; the VSQ owns ordered retirement; the parent routes shared interfaces; and loads, stores, and vector completion have distinct paths. This separation is generally coherent and much of the apparent repetition is deliberate cross-reference, not duplicate hardware.

The set is **not yet fully internally consistent or implementation-ready as a self-contained contract**. I found one clear live formula/test contradiction, two high-impact event/interface seams around cancel-time free and `uop_drained`, a mismatch in the W19 listener payload, and one underspecified per-uop store-readiness event for multi-cflow stores. StoreSet’s documented LFST validity invariant also overstates its lifetime across stale/Nack retries. These are contract defects; this review does not prescribe architectural mechanisms where the text does not settle them.

## Independence and method

I reviewed current normative text, looking for live, unstruck requirements, call signatures, producers/consumers, event triggers, and test obligations. I did not inspect an existing review report. The repo’s `status.md` contains a lengthy summary of another review; I did not use its findings or conclusions. Its existence means the review environment was not wholly free of indirect prior-review context, so this report records that exposure rather than claiming a stronger blind-review condition. All findings below were independently verified against the cited primary spec passages.

I checked inter-file contracts for the Parent, StoreUnit, PSQ, VSQ and StoreSet; load/vector first-fault and completion behavior; test obligations against their normative rules; and cross-file repeated predicates. Struck text was treated as historical, not operative, except where its volume affects clarity.

## Findings

### H1 — HIGH: VSQ `vstart` test obligation contradicts the normative formula

- **Normative rule:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §3.2 #3 gives `vstart = uop_idx·(VLEN/SEW) + elem`; §3.5 repeats the same SEW-based formula. The §3.5 amendment explicitly says the earlier EEW form was corrected to SEW.
- **Conflicting obligation:** the §6 `test_r2_r3.py` row still requires `vstart = uop_idx·(VLEN/EEW) + elem`.
- **Impact:** a conforming implementation and test cannot both pass for configurations where `EEW != SEW`. The test requirement is not marked historical/struck, so it is live contradictory specification, not just duplicated history.
- **Needed resolution:** align the test obligation with the authoritative formula and cover differing EEW/SEW values.

### H2 — HIGH: VSQ cancel-free landing has no declared producer/transport; StoreSet cleanup consequently has no complete cancel path

- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §3.2 #1a defines a third deallocation landing: a cancel-marked entry’s **asynchronous physical free** clears `allocated`, advances `state_dealloc_ptr`, and returns `vsq_free`.
- `LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2b W20, however, defines `uop_drained(tid, vsq_id)` as fired by the **PSQ drain pop** for drainable entries. VSQ §1.2 likewise declares this edge as the PSQ-drain event (trigger (a)); it explicitly does not overload it for other events. No other parent input or child call is declared for the marked-entry physical-free landing (trigger/landing (c)).
- The missing edge also breaks the cancel case of StoreSet cleanup: Parent §3.2 order 8b routes `free_store(tid, vsq_id)` from the VSQ FREE/DEALLOC event, but the cancel-free landing has no declared event that reaches that row. StoreSetCL §3.4 #5 requires removal on `free_store`, including pre-STA squashed entries.
- **Impact:** the VSQ deallocation pointer can wedge behind a marked hole; the cancelled entry’s `storeList`/LFST state can remain live. This conflicts with the asserted eventual-free and uniqueness/liveness obligations.
- **Needed resolution:** specify the actual async-free producer and complete route to the VSQ dealloc step and StoreSet `free_store`. Do not silently reuse W20 unless its meaning and payload are deliberately revised; its present definition is specifically a PSQ drain pop.

### H3 — MEDIUM: `uop_drained` event cardinality differs between the caller and callee declarations

- Parent §1.2b W20 calls this a vector event: one vector call per cycle carrying up to N `vsq_id`s (the PSQ pop rate).
- PSQ §1.1’s listener description and §3.5’s drain-pop text also describe a vector call.
- VSQ §1.2 instead lists an input event `(tid, vsq_id)` and describes it as a single entry edge, without stating that multiple IDs are accumulated into a vector call.
- **Impact:** the event’s actual arity and per-cycle aggregation are not a single interface contract. An implementation may use repeated scalar calls (contrary to I5), or a single vector call (not described at the VSQ callee row).
- **Needed resolution:** declare one exact signature and bound at the callee, producer, and parent route; if vectorized, specify how different `tid`s are represented/aggregated.

### H4 — MEDIUM: W19 zero-participation PSQ listener payload conflicts with the W19 callee payload

- Parent §1.2b W19 defines `set_executed(tid, uop_id, fault)` and says the `fault` leg rides this edge.
- VSQ §1.1 declares that same callee signature.
- PSQ §1.1’s “W19 zero-participation release” listener specifies only `(tid, uop_id)`, then says the callee’s `fault` leg and arity remain VSQ’s. This is internally inconsistent: the listener’s displayed payload omits a field the same paragraph says is present and whose declared arity is unchanged.
- **Impact:** the PSQ’s zero-participation release listener has no unambiguous payload contract. This matters because the edge identifies the zero-participation event while PSQ reads the reservation and mutates credit state.
- **Needed resolution:** show the full W19 payload at the PSQ listener, with `fault` explicitly ignored/consumed, or state a distinct named projection of the fan-out and its interface semantics.

### H5 — MEDIUM: the single per-uop `mark_store_addr_ready` event has no rule for multi-cflow outcomes

- StoreUnit §1.2 and §3.2 describe `mark_store_addr_ready(vsq_id)` at STA s1 / the `write_addr` edge, per-uop and never per-cflow.
- StoreUnit §3.6 defines a cross-line scalar store as two ordinary cflows, each with its own translation result and `write_addr` call; vector uops can likewise have multiple cflows, with mixed hit/Nack outcomes explicitly allowed by §3.2 #5.
- StoreSetCL §1.1 and §3.3 require exactly one `mark_store_addr_ready` call per store uop that reaches STA, and its handler marks the uop’s `addr_ready` and clears the LFST.
- **Missing rule:** the specs do not state which cflow’s result fires the one per-uop event, whether it fires on the first successful cflow or only after all cflows have settled, or how the event is affected by a mixed hit/Nack uop. “At the `write_addr` edge” is not sufficient when a uop has multiple `write_addr` edges.
- **Impact:** the predictor readiness/LFST-clear timing can vary across conforming interpretations. It is not a proven data-correctness failure because RAW is the correctness backstop, but it is a live microarchitectural contract ambiguity.
- **Needed resolution:** define one per-uop event condition and its interaction with partial/mixed translation outcomes; keep `write_addr` and RAW fire semantics per-cflow.

### M1 — MEDIUM: StoreSet’s LFST validity equivalence is too broad for the specified retry lifecycle

- StoreSetCL §2 invariant #1 states `LFST.valid ⟺` a live tracked store exists and `addr_ready == False`, describing that as “dispatched but not yet translated.” It says the invariant is maintained by squash, free, and the initial `mark_store_addr_ready` translation clear.
- PSQ §3.9 specifies that an already allocated store cflow can later become stale/Nacked, lose valid translation, and undergo entry-driven re-translation. No corresponding StoreSet re-arm/update edge is specified; the StoreSet has only dispatch allocation and clear operations.
- **Impact:** after the initial translation clear, a later TLBI-stale/Nack interval has an address-unready store but no LFST entry. That conflicts with the literal `⟺` invariant, though the predictor can remain intentionally performance-only because the per-cflow RAW mechanism is authoritative.
- **Needed resolution:** narrow the invariant to “not yet initially translated” / dispatch-to-first-address edge if that is the intended LFST lifetime, or specify whether retry invalidation is intended to re-enter LFST prediction. Do not treat the current equivalence as true for every later translation epoch.

### M1 — LOW: test-only `ls_insts[]` terminology contradicts the current IQ-owned record model

- Block §2.2 and §3.6 and VectorLSQ §0/§2 state that the VectorLSQ record table is eliminated and per-instruction/uop state belongs to the IQ entry (SQ-Q19).
- TestbenchInjection §6 `test_empty_participation_uop.py` still names release of an `ls_insts[]` record.
- StoreUnit §6 `test_vec_sta_cflow.py` likewise says the VectorLSQ `ls_insts[]` record is freed at the last uop’s accept.
- **Impact:** current normative behavior is clear, but these live test obligations refer to absent LSQ state and can cause incorrect harness/model expectations.
- **Needed resolution:** express the test obligation in IQ-entry lifetime/address terms or remove the stale record assertion.

## Self-containment and authority

The set is **self-contained only as a coordinated spec family**, not as a standalone executable contract. The Block spec §0 says the rules are in it or one of its 14 sub-specs, while the Parent and child specs rely on external contracts and authorities: Commit/ROB/Dispatch, IQ echo behavior, the external `IQ_Block_Spec.md` capacity, DTLBProbeCL response semantics, ADR 0043, and selected XS/gem5/Spike behavior. Those dependencies are often named, but a reader implementing LSQv2 alone must still import their definitions. The report therefore treats “self-contained” as **well cross-referenced within the LSQ family**, not independent of external interface/architecture authorities.

The authority story also needs a clearer single precedence statement. Block §0/§3.7 describes a plan-set/spec-set/Block/sub-block hierarchy and separately says ADR 0043 supersedes vector/cflow portions. Child specs call ADR 0043 the authority for those mechanisms. These statements can be reconciled as subject-scoped authority, but the precedence is not represented as one unambiguous rule for conflicts involving a plan-set and an ADR.

## Duplication and merge candidates

### Keep distinct; do not merge

- `st_addr_ready` and `visibility` are not duplicate frontiers: Block §0 I17/I18 explicitly assigns different wait classes and says `visibility` is stronger because it includes the RAW-check completion window.
- `retire_ready` and `visibility` are similar but not interchangeable: the former gates VSQ store retirement and has a settled-entry candidate-set rule; the latter protects RAW registration/release and includes the drained escape.
- `set_executed` and `set_store_delivery_done` fire on the same vector-store completion edge but serve separate consumers: VSQ completion/retirement state and VectorLSQ/IQ lifetime release (Parent W19/W19b). The edge can be shared; the effects are not duplicate functionality.
- StoreSet `mark_store_addr_ready` is per-uop predictor state; RAW `store_addr_writeback` is per-cflow violation-query input. Similar names/timing do not make them mergeable.

### Reduce normative duplication

- `vstart` arithmetic and vector participation/window formulas are repeated across Block §0/§2, VSQ, MergeBuffer, VectorLSQ, LoadUnit and test tables. The `SEW`/`EEW` mismatch above demonstrates the drift risk. Keep one normative formula home per concept; other sites should cite it and state only consumer-specific behavior.
- Parent W-row table, child interface tables, Block external interface table, and test-obligation rows often restate the same payload and cardinality. Preserve the cross-file seam checks, but mechanically generated/interface-linked rows or short references would reduce divergence while keeping ownership explicit.
- Historical amendments, strike-through text, tombstones, and “current rule” summaries are interleaved with normative sections and repeated in §7/§8/test rows. They are valuable for audit history but impose high cost when determining the live contract. Move history to ADR/change log and keep each spec’s normative body and open-items register focused on current rules.

No clearly redundant hardware structure should be merged based on this text audit alone. The strongest consolidation opportunity is **single-home normative specification**, not combining distinct datapath functionality.

## Overall verdict

**Consistency:** not fully consistent; H1–H5 and M1 are current contract defects/ambiguities.  
**Clarity:** detailed, but live obligations and dense amendment history obscure some operative boundaries.  
**Self-containment:** coherent as a cross-referenced family, but dependent on external interface/architecture authorities.  
**Logical coherence:** major ownership model is coherent, but cancellation’s third free landing has no declared route and several cross-file event contracts need a single signature/trigger definition.  
**Duplication:** mostly repeated contract prose rather than redundant functionality; retain distinct frontiers and completion events, centralize their definitions, and reduce repeated history.

This report is an independent text review, not a code-fidelity audit or a proof of timing/RTL implementability. No spec, ADR, status, or code file was changed.