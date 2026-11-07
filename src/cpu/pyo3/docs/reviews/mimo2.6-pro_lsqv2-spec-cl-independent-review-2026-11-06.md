# LSQv2 Spec Set (CL) — Independent Comprehensive Review

**Date:** 2026-11-06
**Scope:** all 15 files `src/cpu/pyo3/docs/block_spec_cl/LSQv2*` (~5,030 lines):
Block, LSQParentCL, VirtualLoadQueue, LQSupport, LoadQueueRAR, LoadQueueRAW, LoadQueueReplay, LoadUnit, VirtualStoreQueue, PhysicalStoreQueue, MergeBuffer, StoreUnit, StoreSetCL, VectorLSQ, TestbenchInjection.
**Method:** every file read end-to-end in a single reviewer pass; targeted cross-file greps for signature/width/terminology consistency; arithmetic re-derivation of the credit and sizing arguments. **Independence:** no other reviewer's report in `docs/reviews/` was read at any point; all findings originate from this pass.
**Review criteria:** (1) consistency, (2) clarity, (3) self-containment, (4) logical coherence, (5) functional correctness, (6) hardware-implementation friendliness.

---

## 1. Executive Summary

The LSQv2 spec set is a **mature, heavily adjudicated, verification-oriented specification** whose dominant strength is traceability: essentially every rule carries its ruling provenance (ADR id, ruling date, supersession chain), every mechanism has named test obligations with negative controls, and past defects are preserved as dated strike/tombstone records rather than silently deleted. The design has clearly been hardened through many review rounds; the "classic" classes of spec bug — vacuous-universal correctness holes, conservation leaks, stale-key aliasing, wedge conditions — have been found and closed with explicit reasoning (the `sta_done` conjunct, the zero-participation carve-out, the placeholder free trigger, the settled escape, the `psLsElem_latched` residual, the `entry_id` lifetime invariant). On paper, the microarchitecture is **functionally coherent and implementable**; my end-to-end re-derivation of the credit arithmetic, sizing invariants, squash/redirect semantics, and the store/queue lifecycle found no contradiction.

Against the six criteria: **consistency** is good with three concrete slips found (two stale counts/values, one enumeration); **clarity** is the weakest dimension — the amend-in-place style makes the live rule expensive to extract; **self-containment** is intra-set by design and the cited homes were verified to exist and agree; **logical coherence** is high except for one load-bearing proof that the set itself declares undischarged; **functional correctness** is sound at paper level but one memory-ordering window deserves an explicit statement; **hardware friendliness** is strong — bounds, port discipline and per-cycle costs are stated pervasively.

**Verdict:** the spec set is consistent, logically coherent and hardware-implementable *as a paper design*, with one declared-but-open liveness proof, one un-stated memory-ordering assumption, and a small number of stale-text defects (listed in §4). Its biggest practical risk is not incoherence but **verification debt**: the spec names ~250 test obligations while the red-test-first invariant (I8) is PENDING, so "functionally correct" cannot yet be confirmed by execution.

---

## 2. The Architecture in Brief (for orientation)

LSQv2 splits the memory queue into: a **VSQ** (per-store-uop program-order ledger, age key, retire gate), a **PSQ** (cflow-granular store body: allocation at STA, uniform `{line PA, byte bitmap}` forwarding, VSQ-ordered drain), a load family (**VLQ** ledger, **LRQ** per-cflow replay, **RAR/RAW** check tables, **LoadUnit** s0–s3 pipeline), a **MergeBuffer** (per-element bitmap + partial writeback into the renamed destination), **StoreUnit** (STA/STD, vector cflow computation, AMO/SC), **StoreSetCL** (MDP predictor), **VectorLSQ** (dispatch router/admission agent), and a **Parent** (W-row wiring, squash fan-out, publication of six VSQ-id ordering frontiers), with **TestbenchInjection** owning every external producer surface. Key mechanisms: free-list PSQ credits (`nsLsElem` reservation, release `nsLsElem − psLsElem` at STA), six monotone VSQ-id prefix frontiers, a three-conjunct store-retire gate (`executed` ∧ PSQ-resident ∧ RAW-check-complete, published as `retire_ready`), RETIRE-vs-FREE/DEALLOC split with `uop_drained`/retire-edge triggers, ADR-0044 replay-from-NSQ replacing the ORB, and per-entry `tlb_txn`/`outstanding_beats` transaction tables.

---

## 3. Assessment by Criterion

### 3.1 Consistency — GOOD (three slips found)

Cross-file signature and payload claims were spot-checked mechanically and pass:

- `write_data(tid, entry_id, byte_lanes, data)` + trailing extras: consistent at StoreUnit §1.2/§3.3/§3.5 and PSQ §1.1/§3.2.
- `set_executed(tid, uop_id, fault)`: StoreUnit §1.2 ↔ VSQ §1.1 agree (incl. the fault leg).
- `mark_store_addr_ready(tid, vsq_id)`: StoreUnit ↔ StoreSetCL ↔ Parent W4 agree; the `ssid`/`storeSetHit` deletion is applied at all three sites; no live `updateLFST` use survives (only strike/rename notes — verified by grep).
- `violation(store_vsq_id, load_pc)` re-key (ADR §20) is live in RAW (3 occurrences) and consumed by StoreSetCL §3.2 #0's resolver.
- `alloc_tlb_txn(tid, vsq_id, is_frag1)`, `free_store` at parent fan-out row 8b, `uop_drained` (W20), `set_store_delivery_done` (W19b): all rows exist in the parent and match consumer claims.
- Squash payloads are uniformly the ADR §20 G-38 ROB-slot range `(tid, boundary_rob_idx, include_inst)` at every consumer (VSQ, PSQ, MB, LRQ, RAR, RAW, VectorLSQ, StoreUnit kill filter, StoreSet).
- `NSQSize = MaxThreads × VSQSize` is the dominant (post-2026-11-04 Q2) form; `resp_frontier` appears in Block §0 (six-frontier census).

**Slips found (detail in §4):** the VSQ per-occupancy field count says "thirteen" in two places and "fourteen" in another (the `resp_pending` landing updated only one, **M2**); the Parent §8 `[g-3]` tombstone still states the superseded `NSQSize = MaxFlowNum = 16` as the ruled value while the same file elsewhere carries the struck-old/new form (**M3**); the VSQ §0 opening enumerates five of the "six ordering frontiers" (**M7**).

### 3.2 Clarity — WEAKEST DIMENSION

The set is optimised for traceability at the expense of readability:

- **Amend-in-place density.** Live rules sit inside nested supersession histories (e.g. PSQ §3.1 `write_addr` runs ~4,000 words with strikes through M5→G-31→C-C23; MB §3.1 #2; StoreUnit §3.1 #3). A reader must perform archaeology to extract the normative rule; sentences of 300–400 words with nested parentheticals and bracketed id citations are common.
- **Multi-step supersession chains.** Some rules changed meaning 2–3 times (e.g. VectorLSQ's record: `uops[]` → per-instruction record → IQ entry; MB §8 #10's loser-carrier: slot → queue), with each generation kept inline. Dates and strikethroughs make this survivable but expensive.
- **Counter/product names survive their referents** (e.g. `retire_hold_orb_resident` post-ORB, **M6**).
- Positive: **StoreSetCL §7.1 ("Current rules … one code path each")** is the best readability device in the set and should be adopted set-wide; strike records of *previously false claims* (VSQ §8's three struck cross-file claims; PSQ §8's struck `[g-21]`) are exemplary honesty and prevent re-litigation.

### 3.3 Self-Containment — AS DESIGNED (intra-set), SEAMS HONESTLY DECLARED

Single-file self-containment is deliberately not attempted (the Block says definitions may live "in one of the 14 sub-block/injection specs"). What matters is that cited homes exist and agree; my spot checks confirm this for the load-bearing ones (the six frontier folds are homed at PSQ §3.8 with Block §0/Parent §3.4 citing rather than restating — W2-T22/W2-T23 "three homes agree" holds; `resp_pending` is defined at VSQ §2 as PSQ §3.8 claims; the participation formula is homed at LoadUnit §3.1a #1 and cited by MB/StoreUnit/VectorLSQ). External seams (Commit/ROB squash sideband and commit gate, IQ NSQ holder + replay notification, DTLBProbeCL E2 addendum, ReadOperand delivery, PL2) are declared parked/owed at Block §9 and per-file §8 registers rather than hidden. Residual drift risk is real: the two stale-count defects found (**M2**, **M3**) are exactly the failure class this delegation regime invites; the Gate-2 census tooling exists but is not green.

### 3.4 Logical Coherence — HIGH, ONE DECLARED HOLE

The reasoning chains are unusually explicit and, in my checks, sound:

- **Vacuity discipline:** the `sta_done` conjunct (ADR §20 M1) closes the empty-set-universal hole in both retire-gate facts; the zero-participation carve-out (`psLsElem = 0`, settled-form test `executed ∧ ¬sta_done ∧ link list empty`, PSQ §3.8 home) keeps the three frontiers from pinning; the placeholder retire-edge free trigger (M3) closes the 128-FENCE wedge; the settled escape (G-3 amendment) prevents the retire-walk re-admission wedge. Each is stated with the failure mode it prevents — the set reasons about *why* rules exist, not just what they are.
- **Ordering:** FREE/DEALLOC follows RETIRE for every class (G-21, with a three-point structural argument); the intra-pass orders (VSQ §4.1, PSQ §4, StoreUnit §4) are stated and consistent (cancel mark → retire → free → alloc; `redirect_clean` step 1 vs `write_addr` step 4 is explicitly what makes the partial-run cancel arithmetic well-defined).
- **Credit conservation** re-derives correctly (§5.1 below).
- **The hole:** the ADR-0044 liveness obligation — the replacement for the struck §20 G-25 head-advance proof — is **explicitly undischarged** (PSQ §3.6: "the replacement proof … is owed and undischarged"; PSQ §3.1: "the progress argument is owed … no progress proof is written here"; Block: "owed in the PSQ spec … not asserted"). The set is honest about it, but no proof exists anywhere that the replay/search + commit-gate + drain composition preserves progress. Together with the unwritten frontier-monotonicity test (g-21) this is the one substantive coherence gap (**H1**).

### 3.5 Functional Correctness — SOUND ON PAPER; ONE QUESTION; VERIFICATION DEBT

Mechanism-level correctness checks performed: forwarding (youngest-match over supplier∪blocker, CBO-blocker reachability, intra-uop guard, `in_window` + liveness gate), RAW (P0–P3 once-per-(cflow, epoch), same-pass bypass G-36, vsq_id re-key, deferred fire site), RAR (LQIdW age key, lifetime frees), AMO/SC (two-write package, three-term SC verdict, pre-own-reserve `sq_snap` AMO-DRAIN window), vector (cflow coalescing + bank-conflict split, partial writeback + first-arrival initialisation, first-fault min-element rule, below-`vstart` resume via `old_vd`), replay (whole-run re-issue, fresh epochs, orphan discard, per-entry reset lists), TLBI (entry marks, epoch-at-mark G-30, `tlb_hint` attribution, slot-outlives-kill G-16). All coherent; cross-file arithmetic and lifecycle claims verified where checked.

- **Question (H3):** PSQ frees the slot/credit and passes `drain`/`visibility` at **accept**-completion (2026-11-04 accept-release ruling), while F05(d) states "response means globally visible". A younger load whose forwarding query lands after accept sees `miss` and reads the D-cache; `resp_frontier` gates only barrier/CBO beats. Nothing in-set states the memory-ordering assumption (D-cache ordering of a younger load's read behind an accepted store beat) that closes this window. Either the assumption should be stated (Block §3.7/TB responder level) or the visibility hold extended to `resp_pending` for ordinary stores. (PSQ §3.8's `drain` bullet also conflates accept-time `drained` with the F05(d) full-drain — **M5**.)
- **Verification debt (H2):** I8 (red-tests-first) is PENDING — of the ~251 named test obligations only `test_w0_frozen_ports.py` exists on disk; g-21's frontier-monotonicity test is UNMET; Gate-2 `wrow_census` is not green (W19b residual rows); Block §9 carries owed derivations (cflow beat/fault bounds, frontier samplers — now discharged as TB §4 rows — unvalued `L1_HIT_LAT`/`L2_HIT_LAT`, assumed LRQ re-issue rate). The spec is therefore paper-verified only.

### 3.6 Hardware-Implementation Friendliness — STRONG

- **Bounded work everywhere** (the R3 F-17 sweep is complete): frontier walks are single-pass monotone prefixes with the pointer as resume state (≤ `VSQSize` examined); the drain cursor is bounded by `DcacheWritePorts` with explicit defer/pass-over rules; the StoreSet squash walk is one pass (`VSQSize` compares + ≤ `LFSTEntries` writes, bound derived not invented); VSQ retire walk ≤ `uopNum_max` per call; cancel mark = one `VSQSize` pass.
- **Port discipline:** producer-dedicated `write_addr` ports (no arbitration), aggregated FreeList confirm (one `do_allocate` per instance per cycle), one-call-per-cflow and one-beat-per-cflow forms with explicit cycle costs (M6(d) STA occupancy), declared combinational-read meshes, single-writer mutation discipline and clear-at-admission (G-23) state hygiene.
- **Sized/derived structures:** precomputed victim bitmask (not walker state), outstanding-beat tag pool with backpressure instead of overwrite, per-thread cursors with shared work-conserving round-robin, monotone extended counters with the +2 age-key extension and the liveness gate instead of generation tags.
- Known RTL-level gaps are minor: `EpochW` wrap rule left to instantiation (Block), the RAW +3 settle countdown is duplicated PSQ-locally (change-coupling flagged in-spec), and wide parallel compares (e.g. `state_pending_lq` full-array clear, 120–480 comparators) are explicitly declared acceptable.

---

## 4. Severity-Ranked Issue Register

### High

| # | Issue | Where | Recommendation |
|---|-------|-------|----------------|
| H1 | **ADR-0044 replacement liveness proof undischarged.** The struck §20 G-25 head-advance proof does not transfer to the replay/search machinery; the owed proof (victim order, eligibility, monotone measure) exists nowhere. PSQ §3.6/§3.1 declare this honestly; Block's phrasing ("owed in the PSQ spec") slightly misstates the debt's status (it is *undischarged*, not *stated there*). The replay search's own progress argument ("rides the liveness proof") inherits the hole. | PSQ §3.1/§3.6; Block §0/§8; VSQ §6 | State the proof or an explicit deadlock-freedom argument over the composition (search window floor at `psq_cmt_ptr` + commit-gate waiting + drain-funded credit recovery); or register it as a formal open risk before implementation sign-off. |
| H2 | **Verification debt.** ~251 named test obligations, one file on disk (I8 PENDING); g-21 frontier-monotonicity test UNMET; Gate-2 `wrow_census` not green (W19b rows); several bounds/latencies remain "assumed" (MergeBuffer return-beat ≤ LoadPorts; LRQ re-issue 1/cyc; L1/L2 hit latencies). | Block §0 I8/§7/§9; per-file §6/§9 | Treat the red-test suites as the critical path; the spec's correctness claims are currently paper-only. |
| H3 | **Accept-vs-global-visibility window unstated.** `drain`/`visibility`/forwarding-window all close at **accept**, while F05(d) ties global visibility to the **response**; `resp_frontier` gates only barrier/CBO beats. A younger load between accept and resp is protected only by an in-set-unstated D-cache ordering assumption. | PSQ §3.3/§3.5/§3.8; TB responder §4 | Add one normative sentence stating the memory-system assumption (or the TB responder's apply-at-accept model), or hold `visibility` until `resp_pending` clears for ordinary stores. |

### Medium

| # | Issue | Where | Recommendation |
|---|-------|-------|----------------|
| M1 | **ADR 0044 status inconsistency:** header marks it PROPOSED (2026-10-28–11-01) while body text treats it as "landed 2026-11-01"; §8 mixes both. | VSQ/PSQ/Block headers | Normalise the status token everywhere once the ADR is formally ratified. |
| M2 | **Per-occupancy field count drift:** VSQ says "all **thirteen** per-occupancy fields" (§0 ADR-carried bullet, §7 G-23 row) but §3.1 #2 carries "all **fourteen** … seven written and seven cleared" after `resp_pending` joined. | VSQ §0/§3.1 #2/§7 | Update the two stale counts to fourteen. |
| M3 | **Stale tombstone value:** Parent §8 `[g-3]` row still states "RULED by ADR §17 (sizing batch): `NSQSize = MaxFlowNum` = 16", superseded by the 2026-11-04 Q2 ruling (`NSQSize = MaxThreads × VSQSize` = 128 parity) which the same file applies elsewhere. | Parent §8 `[g-3]` | Restrike the row's replacement text to the Q2 value (keep the ruling history). |
| M4 | **Readability/normative extraction cost.** Amend-in-place style with 300–400-word sentences and 2–3-deep supersession chains; the live rule is expensive to extract and the risk of implementing struck text is non-trivial (the set itself records cases where earlier readers did exactly that). | Set-wide | Adopt StoreSetCL §7.1's "Current rules, one code path each" extraction in every file (or a generated clean-room rules digest per structure). |
| M5 | **`drain` definition conflation:** PSQ §3.8 `drain` bullet defines `drained` as accept-time link-list-empty yet glosses it "i.e. not yet at its FREE/DEALLOC event", which per F05(d) additionally requires all resps. | PSQ §3.8 | Split the two notions explicitly (`drained` accept-time fact vs `fully-drained` free condition). |
| M6 | **Stale counter name:** `retire_hold_orb_resident` retains the deleted ORB's name with only its reason-reading changed. | VSQ §3.4 | Rename (e.g. `retire_hold_residency`) or add a permanent gloss. |
| M7 | **Frontier enumeration slip:** VSQ §0 opening names five of the "six ordering frontiers" (`resp_frontier` missing from the list). | VSQ §0 | Add `resp_frontier` to the enumeration. |
| M8 | **Faulted-store predictor cleanup depends on trap delivery:** a clipped fault uop's later `has_exception=True` cflows never count toward the U-F30 translated-set completion, so `mark_store_addr_ready`/LFST cleanup is deferred to the "unconditional squash-time clear" when the trap squashes. Stated in-spec, but the dependency of LFST hygiene on trap delivery deserves a dedicated test row. | StoreUnit §3.2 #1c/#4; StoreSetCL §3.3 | Add a test obligation (faulted store's LFST entry eventually cleared without an unrelated squash). |
| M9 | **Cross-file drift risk.** M2/M3/M7 are instances of the "three homes agree" regime's known failure class; Gate-2 census tooling exists but is not green. | Set-wide | Extend the census lint to field counts, frontier census, port signatures and tombstone values; run it as a gate. |

### Low

| # | Issue | Where |
|---|-------|-------|
| L1 | `EpochW` is an unbounded CL int; the RTL wrap/large-enough rule is left to instantiation. | Block §2 |
| L2 | Unvalued/assumed parameters honestly annotated but open: `L1_HIT_LAT`/`L2_HIT_LAT`, LRQ re-issue rate (1/cyc, architect-reversible), cflow beat/fault generation bounds, MB return-beat bound ≤ LoadPorts (U-T35). | Block §9; LRQ §9; MB §1.1 |
| L3 | PSQ §3.0's rationale sentence "a credit exists iff a slot is free" is loose pre-STA (credits reserved before slots allocate); the spec itself rejects the credit≡slots identity — tighten the wording. | PSQ §3.0/§3.7 |
| L4 | DTLBProbeCL E2 addendum (the `tlb_walk_done` signal's name half of `[g-P4]`) not yet authored — declared documentation debt. | TB §8 |
| L5 | VLQ §3.5's `is_not_before` note cites the wrong space ("VSQ ids (2·VSQSize)" in an LQIdW-space file) — the law holds but the width annotation slips. | VLQ §3.5 |

---

## 5. Verified-Correct Arguments (re-derived in this pass)

1. **Credit conservation (PSQ §3.0/§3.7):** `−nsLsElem` (admission) `+ (nsLsElem − psLsElem)` (STA release, once per uop) `+ [k + (psLsElem_latched − k)]` (cancel: per-entry frees + §20 G-1 residual) `= 0`; pre-STA arm returns the whole `nsLsElem_resv`; zero-participation is mutator-2's allocation-free edge (list stays exhaustive at five); scalar lifetimes `−2/+1/+1` (aligned) and `−2/0/+1/+1` (cross-line) close. Replay-free conserves over "two closed lives" with the fresh re-promotion take. **Sound.**
2. **Data-only entry accounting:** the early-STD park moves slots, never credits (G-9); M14's four free events (STA-consumed with reuse-in-place, squash, retreat removal, replay-free victim) keep slot use ≤ reservation; the reuse-in-place rule is stated (partial-chain case included). **Sound.**
3. **Sizing invariants:** `PSQCredits ≥ MaxFlowNum` at every tier (parity 80 ≥ 16; minimal 24 ≥ 22 with the G-46 override — note the block text quotes 22 vs 16 in different constraints; both hold); `NsLsElemW`, `DTLBPorts = 7`, `P0Slots = 4`, LQIdW/VSQIdW +2 extension and safe distances all re-derive; the SEGMENT `(nf+1)·(VLEN/EEW)` overflow fix and the VEC-1 `EEW = 64` constraint are correct and the invariant they protect (`cflow_count ≤ issued flows ≤ nsLsElem`, hence `psLsElem ≤ nsLsElem`) is stated with its failure mode.
4. **No-aliasing/liveness gate:** ring-distance bound (gate-enforced, assert-checked) + the five-carrier live-reference enumeration + Lemmas R/V + stale-target-resolves rule is a coherent substitute for generation tags; the MB `entry_id` filter's lifetime invariant (G-48) matches the LRQ/VLQ hold discipline.
5. **Retire-gate satisfiability:** the three cases (PRE-STA HOLDS / DRAINED LEAVES / EXCEPTING-AT-STA PASSES) with `sta_done`, the settled escape and the vacuous carve-out compose without a wedge; the fault/NC carve-out closes the row-O ROB-head deadlock; the placeholder M3 trigger closes the 128-FENCE wedge.

---

## 6. Per-File Summaries

| File | Summary |
|---|---|
| **Block** (912) | Concepts/invariants I1–I20, sizes, ports, flows. Strong invariant set and alias governance. Issues: ADR-0044 status token (M1), I8/g-21/Gate-2 honestly open (H2), fu_real_complete width TBD. |
| **LSQParentCL** (367) | W-row mesh (~48 rows) + squash fan-out orders 1–8c + NSQ + six-frontier publication. W-row payload census consistent; W33 IQ-mirror seam honestly flagged. Issue: stale `[g-3]` tombstone value (M3). |
| **VirtualLoadQueue** (226) | Per-uop ledger; bounded retire walk; clear-at-admission discipline; G-48 hold via `lq_free_edge`. Coherent; minor wrong-space note (L5). |
| **LQSupport** (192) | FreeList + RAR/RAW hash tables; exact hash formulas; C20 two-term conservation explicitly deferred to PSQ/Block — verified present there. |
| **LoadQueueRAR** (215) | Registration lifetime, lq_idx age key (H18), `rar_p0` staging with overflow proof, cross-tid conjuncts. Coherent; unreachable-true arm honestly flagged. |
| **LoadQueueRAW** (242) | P0–P3 pipeline, visibility-frontier registration key, vsq_id age re-key, same-pass bypass (G-36), once-per-(cflow, epoch). Coherent; matched-delay relation verified consistent. |
| **LoadQueueReplay** (303) | Per-cflow residency, 9-cause wake table keyed on the six frontiers, two-pass hazard analysis, replay-free reset list (cross-checked against PSQ). Coherent. |
| **LoadUnit** (339) | s0–s3 pipeline, decision table, AMO-DRAIN window proof, cross-line splice, shift-register early (dense §3.8). Payload cross-checks passed. |
| **VirtualStoreQueue** (376) | Ledger + retire walk + placeholders + ring-distance bound. M3/G-21/G-38/G-42 rulings applied consistently. Issues: M2, M6, M7. |
| **PhysicalStoreQueue** (465) | The largest mechanism file; credit accounting, replay search, cancel return, six frontier folds, TLBI/deferred fire. Internally consistent; H1/H3/M5 originate here. |
| **MergeBuffer** (281) | Post-G-35 partial-write architecture; first-arrival initialisation; first-fault; completion queue. Coherent; heaviest supersession chains in the set. |
| **StoreUnit** (362) | Vector cflow computation + map builder (per-entry home), AMO two-write package, SC, cross-line pair, U-F30 mark duty. Signature claims all check out. |
| **StoreSetCL** (263) | MDP predictor with three clear edges + replay resurrect; uniqueness invariant honestly stated as false without `free_store`. §7.1 "Current rules" is the set's readability model. |
| **VectorLSQ** (271) | Post-SQ-Q19 role (router + iq-idx latch + free-edge resolution) is coherent and minimal; nsLsElem table with SEGMENT/VEC-1 fixes verified. |
| **TestbenchInjection** (214) | Owns every external producer; six-frontier sampler set complete; INTAKE-and-ECHO epoch/hint discipline with one named override; all prior "ownership blank" gaps closed. |

---

## 7. Recommendations (priority order)

1. **Close or formally risk-register H1** (replay/search liveness proof) — it is the only load-bearing argument the set admits it does not have.
2. **State the H3 memory-ordering assumption** in one normative sentence (cheapest fix: declare the responder's accept-ordering model in TB §4 or Block §3.7).
3. **Drive the red-test suites** (H2); the spec's §6 tables are strong enough to serve directly as the test plan.
4. **Apply the four text fixes** M2 (thirteen→fourteen), M3 (Parent `[g-3]` value), M6 (counter rename), M7 (frontier enumeration) — each is a one-line edit.
5. **Adopt the StoreSetCL §7.1 "Current rules" pattern set-wide** (M4), and extend the Gate-2 census lint to counts/tombstone values (M9).
6. **Normalise the ADR-0044 status token** (M1) at the next consolidated pass.

---

## 8. Independence Statement

This review was performed from the spec files alone. No report, analysis, or audit in `docs/reviews/` (including the `_lsqv2_*` review directories and the `consolidation_*`/`audit_*` files) was read; prior findings referenced inside the specs themselves (review codes such as F-17, STO-6, C-E37, W3-F07) were treated as part of the spec text's own provenance record, not as external review input.
