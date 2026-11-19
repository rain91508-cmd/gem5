# LSQv2 Spec-Set — Independent Comprehensive Consolidated Review

- **Date:** 2026-11-19
- **Scope:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2*` — 15 files, 5,178 lines, ~2.6 MB (individual lines up to ~11.9 KB).
- **Reviewer stance:** INDEPENDENT. No prior review, audit, fix-log, analysis, response, triage or consolidation document in `docs/reviews/` (or elsewhere) was read. All findings below derive from the spec text itself, mechanical cross-file checks, and first-principles architectural analysis.
- **Execution environment:** all shell inspection ran in WSL (Ubuntu-22.04, `/home/cp/gem5`); file access via the `\\wsl.localhost\Ubuntu-22.04\...` share.

---

## 1. Method

1. **Direct read** of the Block spec's load-bearing sections (§0 concepts/invariants I1–I20, §1 scope, §2 parameters/widths/ports/constraints, §4 ownership map, §5 memoryType, §6 flows, §8 open-items register, §9 conventions/external deps).
2. **Eleven parallel deep-review passes** over the full file set, grouped by cluster: Block-core (L1–489), Block-flows (§4–§9), LoadQueueReplay, TestbenchInjection, ParentCL+LQSupport, LoadUnit, RAR+RAW+StoreSet, VLQ+VSQ, StoreUnit, PSQ, MergeBuffer+VectorLSQ. Each pass applied the same seven criteria and the spec's own amendment conventions (struck text = history; dated bold amendments = live; ADR 0043/0058 supersede).
3. **Mechanical cross-file consistency pass** (grep-based): single-source-of-constants rule, frontier naming, replay-cause encoding, memoryType authority, retired-token residue, test-file census.
4. **Spot-verification** of the two highest-severity findings against the actual text before asserting them (§12). Finding RP-01 was downgraded/refined as a result; BF-01 was confirmed.

**Reading conventions used throughout this report.** The spec set is an *amendment archaeology*: live rules are interleaved with `~~struck~~` history and dated bold amendments citing ADR 0043 (§12–§20), ADR 0058, and a long tail of `Q-xx`/`G-xx`/`C-xx`/`U-xx` rulings. A "live-vs-live" contradiction means two *non-struck* statements disagree; a struck statement contradicting a live one is a *conformance residue* (the strike was not propagated), which is still a defect but of a different kind. Severity ladder:

| Severity | Meaning |
|---|---|
| CRITICAL | A live rule is unsatisfiable or functionally wrong as written; implementing it literally wedges the machine or corrupts architectural state. |
| HIGH | A live-vs-live contradiction, a missing normative home for a load-bearing mechanism, or a liveness/coverage hole that a reasonable implementer can fall into. |
| MED | Underspecification, ambiguity, wrong bound/width, stale citation, or test/obligation gap that blocks unambiguous implementation but has an obvious intended reading. |
| LOW | Naming, formatting, mislabel, drift, cosmetic residue. |

---

## 2. Executive summary

*(Final counts and verdict table are assembled in §13 after all cluster findings are consolidated.)*

The LSQv2 spec set describes a sophisticated, XiangShan-derived split-queue LSQ for a pymtl3 cycle-level model: per-uop order ledgers (VLQ/VSQ), a shared free-list physical store queue (PSQ) with static credit reservation, per-cflow load replay (LRQ), registration-based RAW/RAR violation queues, a strict StoreSet dependence predictor, vector gather (MergeBuffer), and a parent wiring/NSQ/squash-fan-out layer. The **mechanical consistency discipline is genuinely strong** — constants have a single source, frontier names and replay-cause encodings agree across files, and the amendment history is meticulously recorded.

However, the set is **not yet implementable as-written** without architect intervention, for three reasons:

1. **One confirmed CRITICAL functional defect** in the store trap path (BF-01): the live §6.4a step-5 text still describes *drain-then-trap with byte-exact Spike semantics*, which the 2026-11-14 Q-17 commit rule struck. Under D-1=B (one ROB entry per vector instruction) the described wait is unsatisfiable and the RVV below-fault memory state is undefined.
2. **Several HIGH liveness/coverage holes and normative-home gaps** — the IO/device diversion path (RP-01, refined), the C_TM wake carrier (RP-02), cross-thread frontier wakes (RP-03), the LRQ-full squash-breaker induction base (RP-04), the post-ORB liveness proof (owed, ADR 0058), and live ORB residue in §7 (BF-03).
3. **A clarity/self-containment crisis**: live rules are buried under struck history and cross-citations; many normative definitions are *cited, not restated* (the six frontiers point at PSQ §3.8; the C_TM wake cites circularly between LoadUnit and LRQ); the ADR documents carry live rules that the spec set only references. An implementer needs the ADR set open alongside the specs, which violates the self-contained goal.

**Functional-correctness verdict:** the architecture's *core ordering model* (speculative loads + RAW-nuke repair, store retire gate holding the ROB head, instruction-granular squash, epoch-tagged TLBI) is sound and well-reasoned. The defects are concentrated in (a) the vector-store trap/resume corner, (b) the IO/device non-speculative path, (c) the ORB-elimination transition, and (d) the vacuous-truth family of frontier bugs (M1/G-2/G-12/G-3) — the last is a *recurring design smell* of prefix-fold frontiers over a free-list PSQ with placeholders, not a one-off.

**Hardware-friendliness verdict:** functionally implementable but **timing-hostile as written**: six per-cycle combinational prefix folds over 128-entry VSQ space, an O(N²) age matrix, line+bitmap forwarding CAMs, and VLEN-wide merge networks, with the timing-budget obligation (PT14) still owed and L1/L2 hit latencies unvalued. §10 gives concrete cost/performance mitigations.

---

## 3. Architecture recap (for report self-containment)

- **Order ledgers.** VLQ (120/24 entries) and VSQ (128/32) are per-thread, per-uop ring queues allocating in program order at dispatch. They carry order/identity, not data. `ld_wb_ptr` (VLQ) and the retire/drain/dealloc pointers (VSQ) live in widened id spaces (`LQIdW = IdxW(VLQSize)+2`, `VSQIdW = IdxW(VSQSize)+2 = 9`).
- **Physical store queue.** PSQ (64/16, free-list) holds store cflows (PA + data + byte mask), shared across threads. `PSQCredits` (80/24) is a single counter owned by the PSQ, read combinationally by the parent; `nsLsElem` is reserved at dispatch (scalar store = 2 for cross-line, load = 0), `psLsElem` allocated at STA, the over-reservation released at the first/marked `write_addr` call. Five mutators conserve credits. `ORBSize` (16 = PSQ/4 parity, 8 = PSQ/2 minimal) survives **only as an over-reserve depth parameter** — the ORB array was deleted by ADR 0058, replaced by a PSQ-full victim search + NSQ replay.
- **Load replay.** LRQ (120/24, shared) houses per-cflow load residency and replay; `generation_alloc` (W6a) atomically reserves k slots at cflow generation; the s3 `enqueue` (W6b) is the replay re-enqueue, never an allocation. Selection is a two-level rule (data-class preemption, then per-thread oldest by `lq_idx`, then work-conserving cross-thread round-robin), 1 re-issue/cycle.
- **Violation queues.** RAR (96/24) registers per-cflow on a line key, age key `lq_idx` in VLQ space (H18 fix — `rob_idx` collides under D-1=B). RAW (56/12) is registration-based; fires once per (cflow, epoch); deferred re-query via parent W4b after PSQ §3.9 fresh translation.
- **Dependence prediction.** StoreSet strict mode: SSIT 1024, LFST 64, `strictResetPeriod` 8192, clear threshold 250000 (gem5 provenance). `C_ST`/`C_SMF` replay causes gate on `st_addr_ready_frontier`.
- **Vector.** uop → flows → cflows (64 B line-membership coalescing, bank-conflict splits). MergeBuffer (16/8 slots) gathers beats into VLEN-wide destinations; arrival-only completion trigger; zero-participation uops complete vacuously. The per-instruction `ls_insts[]` record was eliminated (SQ-Q19) — the instruction record is the IQ entry; VectorLSQ is now assertions/derivations only.
- **Frontiers.** Six VSQ-id prefix pointers published by the parent: `st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`. All but `resp_frontier` carry the `sta_done` conjunct (M1 pre-STA vacuity fix). The `retire_ready` walk has a *settled escape* (live-only candidate set; FREE/DEALLOC is the settling event).
- **Ordering law.** `is_before(a,b) ⇔ MSB((a−b) mod 2^m) == 1`; safe distance `2^(m−1)` (a distance, not a modulus); a liveness gate resolves stale targets instead of comparing; I19 bounds surviving-reference span ≤ VSQSize.
- **Commit/squash.** R5: no load-completion gate — loads complete speculatively, repaired by RAW nuke (squash + refetch). Store retire gate = `executed ∧ sta_done ∧ PSQ-resident ∧ RAW-check-complete ∧ instruction-committed` (Q-17). Squash is instruction-granular (G-38 ROB-slot boundary + exclusive `vsq_snap`/`lq_snap` frontiers on Commit's sideband), one-cycle mark-and-drain (G-42), forward-only allocation, pointers never roll back, credits return with frees not marks, `owner == tid` conjunct on shared structures.
- **TLBI.** Stale-on-entry + epoch bumped AT THE MARK (G-30/G-10); retired stores drain under the old mapping (U-002); `tlbi_sync_comp` at zero stale entries across LRQ/PSQ.
- **memoryType.** 3-bit, 5 live values (b000 cacheable, b001 NC, b010 IO, b101 device-NC, b111 device-IO; b011/b100/b110 reserved-raise). `isCacheable = (code == b000)`; `side_effect = bit2 ∨ bit1`. NC atomic fault C-8; IO/device loads hold at ROB head (G-44) and are re-issued non-speculatively.

Canonical capacities (parity / minimal): VLQ 120/24, RAR 96/24, RAW 56/12, LRQ 120/24, VSQ 128/32, PSQ 64/16, PSQCredits 80/24, NSQ 128/32, MB 16/8, VStd 8/8. Ports: Load 3, STA 2, STD 2, Insert 4+4, DcacheRd 3, DcacheWr K=1, DTLB 7, VLoad/VSTA/VSTD 1 each, FlowIssueRate 1, free_width 4, P0Slots 4. MaxThreads = 1 (parameterized).

---

## 4. Block spec — core sections (L1–489)

No CRITICAL or HIGH finding in the core parameter/invariant/port region; credit arithmetic, squash identity, and ordering predicates verify consistent. The findings are MED/LOW underspecifications.

| ID | Sev | Site | Finding |
|---|---|---|---|
| BC-01 | MED | §0 I1 | The admission conjunction omits the admit-vs-park distinction: `avail ≥ nsLsElem` fixes `its_takes`, but I1's prose does not separate "admitted with credits taken" from "parked on shortfall" as cleanly as §6.4a step 1 / Parent §3.6 do. Align I1 with the running-`avail` per-request evaluation (G-27/G-28). |
| BC-02 | MED | §2.2 `VStdEntries` | The "exact" sizing rationale conflates per-instruction and per-uop categories. `VStdEntries = 8` is a per-uop STD-latch depth; the justification should say so, not claim an exact per-instruction bound. |
| BC-03 | MED | §2 / §3.1 | `fu_real_complete` width `W = iq_completion_port_width` is TBD and absent from §2's width table; the compensation queue depth (LoadUnit §3.8's "remainder queued") is unstated. Both are needed for implementation. |
| BC-04 | MED | §3.1 | "Frozen, callable by unchanged callers" overclaims for the execute ports: E2/E3 added fields and E4 added vector variants, so callers did change. Scope the freeze claim to the port *signatures that survived*, not all callers. |
| BC-05 | LOW | §3.1 `write_data` | The lane clause (which bytes route to which PSQ entry lane) is missing from the port row. |
| BC-06 | LOW | §2.1 `EpochW` | No default value stated. |
| BC-07 | LOW | §2.2 tier note | "Biggest tier" mislabel (the tier table's largest VLEN is not the largest queue tier in every column). |
| BC-08 | LOW | §3.1 `bc_free_sq` | ~2× overstate of the free-count semantics. |
| BC-09 | LOW | §3.1 | Response width unnamed on one port row. |
| BC-10 | LOW | various | Stale line-number citations (the set's own §9 warns about drift). |
| BC-11 | LOW | §3.1 | Load D-cache tag width — needs-check against the PA width. |
| BC-12 | LOW | §3.1 | "flushAfter store" misnomer (RAR's flush is load-anchored). |
| BC-13 | MED (needs-check) | §6.4 / G-49 | "No MB slot activity" for the zero-participation vacuous completion vs. the actor that writes `old_vd` via the degenerate initialising write — if the write touches the MB slot, the "no activity" claim is false; if it bypasses MB, name the bypass actor. |

---

## 5. Block spec — flows, register, conventions (§4–§9)

| ID | Sev | Site | Finding |
|---|---|---|---|
| **BF-01** | **CRITICAL** | §6.4a step 5, L628 (vs I4 L90, §6.2 step 4 L596, §8 g-13 L802) | **Live drain-then-trap text contradicts the Q-17 commit rule.** The step header says "R2 STRUCK, 2026-11-14 commit rule, Q-17", and §8's g-13 row says "the R2/R3 drain-then-trap half is STRUCK" — yet the body still reads, as live text: *"A later uop's fault waits until every older sibling uop's cflows have drained, then traps with `vstart = …` (byte-exact Spike: elements < `vstart` in memory, ≥ `vstart` not written)"* and *"The R2/R3 drain-then-trap … are OWNED by the VSQ head walk."* Under Q-17 (L596: *"a faulted store never reaches the walk: it never commits, so `canWB` is never set"*) and I4 (cflows drain **after the instruction's commit**), a faulting instruction never commits, so its older siblings' cflows never drain — **the wait is unsatisfiable and the ROB head wedges** (D-1=B puts all siblings in one ROB entry). Separately, the "elements < `vstart` in memory" claim is false under Q-17 (no bytes land), and the below-fault elements of the faulting uop are never written yet `vstart`-resume skips them — an **RVV memory-state hole**; the store side lacks the load side's `old_vd`/G-49 twin. **Fix:** conform L628's body to the strike — delete the drain-then-trap wait and the byte-exact-Spike claim, keep the `vstart` ownership (Q-57(a) SEW-unit pin is live), and specify the below-fault store memory state on trap-resume (either re-execute from `vstart = 0` for the faulting instruction, or define an architectural old-value preservation rule). The C-E01 no-op-pop residue at L50/L564/L706 is part of the same un-conformed cluster. **Verified against source — see §12.** |
| BF-02 | HIGH | §7 G-18(i) L664 vs §6.6 L640 | "Tail id retracts" (G-18 barrier-widening test) contradicts G-42's live "enqueue pointers do not roll back". Reconcile: the barrier widening must not retract a tail pointer. |
| BF-03 | HIGH | §7 L672 (G-26), L697, §8 L819 | **Live ORB residue after ADR 0058.** G-26's evict-youngest/promotion justification, the reader-guard + ORB-no-drain statement at L697, and the L819 register pointer still read as live mechanism although the ORB array is deleted. These are not struck; they must be conformed to the PSQ-full-search + NSQ-replay replacement (or struck with a dated note). |
| BF-04 | MED | §3.6 L502, §8 L835 | "Subsumes addr-ready" survives although C-E07 struck it; the correct live relation is "strictly stronger", not "subsumes". |
| BF-05 | MED | §9 external-deps list | Under-scoped: the IQ-entry instruction-record carrier (SQ-Q19), the ROB `vsq_snap`/`lq_snap` fields + extended key, and the `classify()` MMU home are external dependencies the list does not name. |
| BF-06 | MED | §9 L910 | The "PSQSize entries/cycle" publication bound is wrong for the VSQ(128)/VLQ(120) id spaces the frontiers actually walk. |
| BF-07 | MED (needs-check) | §6.7 / U-002 | Retired stores drain under the old mapping *after* `tlbi_sync_comp` may have asserted; the safety rationale (why a late old-mapping drain is benign) is not stated. |
| BF-08 | LOW | §7 | "Gate 3" referenced but never defined in the set. |
| BF-09 | LOW | §8 header | "4 live items" is misleading given the register's tombstone density; line-cites drift. |
| BF-10 | LOW | §6.5 | The fence subsection is not a flow; "companion-(4)" is a phantom reference. |
| BF-11 | LOW | §5.2 | Formatting; the no-PTE default classification is unstated. |
| BF-12 | LOW | §7/§9 | Stale test-plan census; stray quote at L919. |
| BF-13 | MED (needs-check) | §6.4 / RAR | RAR `lq_idx` recycling while a registration is live — confirm the liveness gate covers it (overlaps the ordering cluster's RAR review). |

---

## 6. LoadQueueReplay (LRQ)

| ID | Sev | Site | Finding |
|---|---|---|---|
| **RP-01** | **HIGH** (refined from CRITICAL) | LoadUnit §3.2 L151–157, §3.3 #3 L167, §1.3 L105; LRQ §1.1 `write_resolved_addr` L46, §3.3 L172 vs W4-F02(a) L176; LoadUnit §4 L257 | **The IO/device diversion is split across two files with an unstated re-issue exemption and a `scheduled`-writer contradiction.** The diversion's normative home is LRQ's `write_resolved_addr` port row (L46: "when the carried `memory_type` is NC/IO … this edge also diverts the entry … `scheduled` is cleared … the s0/s1 pass ended at the diversion, before s2") — but LoadUnit's own s1 decision list (§3.2 #1–#5) has **no diversion item**; the LoadUnit side describes it only in prose (§1.3, §3.3 #3). W4-F02(a) says the head-fired re-issue *"re-enters LoadUnit s0 with `retranslate=0`, PA read at s2 — exactly once, at the head"*, yet no clause exempts a re-issued pass from re-diversion; the guarantee holds only under the implicit reading "diversion rides the translate-HIT path, and a `retranslate=0` re-issue never translates". And the diversion clearing `scheduled` at an s1 edge contradicts §3.3's ruled discipline *"`scheduled`'s writers are the birth edge (set) and the s3 fate (clear)"* (L172) and §4 step (2) ("the s3 `enqueue` fates … clear `scheduled` and `pass_in_flight`"). An implementer can build a re-diversion loop or a `pass_in_flight` leak. **Fix:** add the diversion to LoadUnit §3.2 with an explicit first-translation-only condition, reconcile the `scheduled`/`pass_in_flight` clear edge with the writer discipline (name the diversion as a fate kind or amend the discipline), and state the `retranslate=0` skip-translate path in §3.1. **Verified — see §20.** |
| RP-02 | HIGH | LRQ §3.2 C_TM row L155, §1.1 port table L43–55; LoadUnit §3.2 #4 L156 | **The `C_TM` wake pulse has no input port.** The wake row says the per-request `translate_result` hint match *"CLEARS `blocking` directly … the pulse itself is the clear edge"*, but the LRQ port table has no `translate_result`/C_TM-wake input: `tlb_echo_landed` (W44) clears `tlb_echo_pending`, not `blocking`; `write_resolved_addr` (W35) fires only on HIT and clears `stale`, not the C_TM hold (and a walk may answer with a fault). LoadUnit §3.2 #4 cites LRQ §3.2 and LRQ §3.2 cites the DTLB response — circularly, with no carrier named. A walk-miss entry can wedge. **Fix:** name the carrier (a DTLB→LRQ response port, or a LoadUnit→LRQ `C_TM` wake call distinct from `tlb_echo_landed`), covering hit and fault outcomes. **Verified — see §20.** |
| RP-03 | HIGH | LRQ §3.2 wake rows | Shared-structure frontier wakes lack tid selection: a frontier advance for tid A can release tid B's waiter (cross-thread false hold / false release). Add the owner conjunct to the wake predicates, matching the squash fan-out's discipline. |
| RP-04 | HIGH | LRQ §3.9 (G-59 squash-breaker) | Breaker induction-base hole: LRQ full of `C_SO` waiters + an ungenerated head load + no resident IO/device entry ⇒ no squash fires and the base case of the liveness induction breaks. The breaker needs a trigger that does not presuppose a resident head-gated entry. |
| RP-05 | MED | LRQ §3.3 Level 1 | Data-class preemption (`C_FF ∨ C_TM` always wins) can starve the general pool unboundedly under a continuous data-class stream. Add an aging/anti-starvation bound. |
| RP-06 | MED | LRQ §4 | The intra-pass order omits `write_resolved_addr` and the `C_TM` pulse edges. |
| RP-07 | MED | LRQ §2/§3.6 | `stale_epoch` is dead state under G-10 (the epoch is a generation tag, never a wake condition; the re-arm fires on the mark). Delete it or name its live consumer. |
| RP-08 | MED | LRQ §1.1 `enqueue` | The payload lacks the `uop` record fields the entry needs on a replay re-enqueue. |
| RP-09 | MED | LRQ §6 tests | Tests pin retired VLQ-head / `is_after` rules. |
| RP-10 | MED | LRQ §6 tests | Same class — a test asserts a struck selection rule. |
| RP-11 | MED | LRQ §3.3 liveness | The "cannot deadlock" argument rests on the PSQ drain-progress proof that ADR 0058 left OWED; the dependency is not flagged. |
| RP-12..14 | LOW | various | Naming/citation drift. |

---

## 7. TestbenchInjection

| ID | Sev | Site | Finding |
|---|---|---|---|
| TB-01 | HIGH | §2/§3 drivers | No `commit_loads`/`commit_stores` driver (0 grep hits) — the NC-head-hold and store-retire scenarios are unconstructible in the testbench as specified. |
| TB-02 | HIGH | §3 constructors | The interrupt/trap arm (d) of the `vstart` three-case has no constructor. |
| TB-03 | MED | payload lists | `ordered`/`idx_eew` missing from the execute-port payload lists (Q-42(a) added them). |
| TB-04 | MED | §3 | K-beat / in-flight / within-uop-order semantics misstated. |
| TB-05 | MED | cause→constructor map | Wrong mapping for some causes; no `C_DM` non-accept control. |
| TB-06 | MED | responders | No default responder latency stated. |
| TB-07 | MED | §3 | `mb_index` source (`iq_dispatch_echo`) unmentioned. |
| TB-08 | MED | §6 | g-21 frontier-monotonicity test unwired. |
| TB-09 | MED | §6 | Liveness watchdog unwired. |
| TB-10 | MED | §6 | PT01 EORN/IORN invariant unwired (`eorn` 0 occurrences). |
| TB-11 | MED | §3 | `ic_include_squash_inst` sideband not driven. |
| TB-12 | MED (needs-check) | §3 | `stamp_epoch` without a mark — confirm the constructor pairs them. |
| TB-13..16 | LOW | various | Cosmetic. |

---

## 8. ParentCL + LQSupport

The Parent's credit/admission/squash core is unusually well-policed (running-`avail`, post-take head priority, keyed cancel-return, six-frontier publication). The defects are two potential deadlock/leak holes plus seam hygiene.

| ID | Sev | Site | Finding |
|---|---|---|---|
| **PAR-01** | **HIGH (needs-check; potential CRITICAL)** | Parent :157, :226, :258–260; Block :57/:67 | **`psq_resv_ptr` has no advance event for dispatch-admitted stores.** The IQ-scheduling gate forbids any VSQ entry younger than `psq_resv_ptr` from scheduling, and "an admitted store waits in the IQ … until the pointer reaches it" (:157). But the pointer "advances past exactly the granted head on each **promotion grant**" (:226/:260), the promotion head is the oldest **parked** entry (:140/:256: "admitted holders are not heads"), and rule 2 grants only when `avail` covers a parked head's `nsLsElem`. In the common never-parked case no grant fires, the pointer stays at reset 0, and every store with `vsq_id > 0` (plus FENCE/aq placeholders, which also occupy VSQ ids) is permanently unschedulable ⇒ `barrier_processed` never sets ⇒ drain stalls ⇒ deadlock. Block :57/:67 carries identical wording, so no cross-file rescue. **Fix:** define a zero-take grant/advance for admitted (and placeholder) heads, or state the walk grants every head in VSQ order with credit take only for parked ones. **Verify before asserting as CRITICAL — see §20.** |
| PAR-02 | HIGH (needs-check) | Parent :198 (order 8c), :260 (rule 2, Q-31(b)), :113 (W34) | **Replay-free credit return has no trigger row.** Rule 2's retreat removal says an issued entry's reserve "returns through the existing keyed cancel-return", but order 8c fires only on the VSQ entry's FREE/DEALLOC, and replay-free explicitly does not free the VSQ entry (the holder survives and re-promotes with "no second VSQ allocation", :263; W34 kills only the AMO load half). No W-row fires `cancel_return` at the replay-free edge. If the PSQ pays internally (PSQ §3.7/§4 step 5) this file must say so; otherwise re-promotion's fresh `reserve_credits` on the same `vsq_id` overwrites `nsLsElem_resv` before the old reservation returns (leak) or pays twice. **Fix:** name the replay-free payment edge. |
| PAR-03 | MED | Parent :19 vs :72/:157 (W1f), :95 (W19) | I5 (≤1 call/interface/cycle) contradicted by live port text: W1f allows "≤ StoreInsertPorts reservations per cycle **across calls**" (two same-cycle calls breach I5); Block's G-55 example spreads the bundle over **two cycles**, conflicting with this file's single-cycle running-`avail` semantics. W19 takes "up to five fires in one cycle" against unconditional I5. **Fix:** state a per-port exemption list or vectorize. |
| PAR-04 | MED | Parent :93–94, :142, :275–277, :282 | Q-5′ table underspecified: `lq_idx`-keyed "one record per in-flight **load** uop", yet W18a latches on `insert_store` too (returns `sq_idx`, no `lq_idx`) — store-insert keying never stated; `sc_rec_ref` has no latch source; `amo_std_done` setting needs an associative scan (≤3 STD accepts/cycle × VLQSize) against §2's "no CAMs" self-description. **Fix:** state store-insert keying, `sc_rec_ref` producer, and a `vsq_id → lq_idx` reverse index (or cost the scans). |
| PAR-05 | MED | Parent :63, :282 (§3.7 #8(iii)), :204/:356 | "EXHAUSTIVE" 57-row census omits live parent→child calls: `replay_kill(tid, lq_idx)`→LRQ and `set_barrier_processed(tid, vsq_id)`→VSQ have no W-row and ride neither W13 nor W12. The exhaustiveness claim and `test_wrow_census.py` are false as stated (note: Block L693 reports Gate-2 GREEN 57/57 — so either the tool's row set differs from the prose census, or these calls are folded somewhere the prose does not name; reconcile). |
| PAR-06 | MED | Parent :43 | `reader_guard` mesh row keeps a live g-PE classifier note ("the read is a **stall gate** only …") for a bit ADR 0058 deleted; the row survives only as an attribution record. **Fix:** strike/rewrite the classifier note. |
| PAR-07 | MED | Parent :98 | W4b "three producers" survives site-2's deletion (leaving two); W4 (≤3 STA slots) and W4b (1 slot) are distinct W-rows onto the one 1-call/cycle `store_addr_writeback` port, and no row names who merges them. **Fix:** "two producers"; name the merge point. |
| PAR-08 | MED (needs-check) | Parent :245 (rule 3) | RAW class-pending "always drop" justified only via "the inclusive squash covers every **younger** violation", but the rule drops **every** same-class RAW retry; a second store's STA can violate a load **older** than the pending anchor, which the anchor's squash does not cover. A dropped (not held) presentation leaves a completed load with stale data. May be an inherited soundness hole. **Fix:** hold retries older than the anchor, or prove they cannot occur. |
| PAR-09 | MED (needs-check) | Parent :129 vs Block :258 | DTLB arbitration conflict: Parent says the three alias paths share "one DTLB port" the parent must **arbitrate**; Block's DTLBPorts row says each of the 7 edges has a **dedicated port**, "no arbitration order exists". Opposite wiring. **Fix:** align on Block's dedicated-edge form. |
| PAR-10 | LOW | Parent :334 vs :224; :137 | `retire_ready` test asserts the two folds "distinct (never deduplicated)" but F1 RULED they "coincide extensionally" — a value-distinctness assert fails by construction (assert distinct rows/consumers, not values). `state_stores_to_wb` FF has no stated set/clear events. |
| PAR-11 | LOW | Parent :63, :347 | Stale census labels ("W26–W40" for W26–W44; "a–f" for a–g; §7 still "W1a–W1f, W2–W24"). |

**LQSupport.** The FreeList primitive (extended counters, full-width accept + drained reuse, exactly-once mask) is sound and deterministic; the match-CAM half is weaker.

| ID | Sev | Site | Finding |
|---|---|---|---|
| SUP-01 | MED | LQSupport :68, :174 vs :119 | `whole_line` lives on in the `violation_match` signature and `test_match_kinds.py` after Q-06 struck it — a live test exercises a deleted parameter. **Fix:** drop the parameter, rewrite the test to the pure line-match truth table. |
| SUP-02 | MED | LQSupport :25/:42/:131/:177 vs Block :265 | `free_width = 4` restated locally (Block §2.3 says no sub-block restates it) and `size % freeWidth == 0` elevated to "all four consumers" though Block binds it to **LRQSize** only. Violates single-source + scope. **Fix:** cite Block §2.3; rule the generalization into Block or scope to LRQ. |
| SUP-03 | MED | LQSupport :44 vs :131 | Pacing bullet contradicts itself: "the coalesce stage emits one uop's **whole set per pass**" vs the ratified `FlowIssueRate = 1` (1 cflow/cycle, maximal set born over MaxFlowNum cycles, union ≤ 4). The 16-wide reservation rationale is vacuous under the pacer. **Fix:** strike "whole set per pass"; keep the width as a declared safe bound. |
| SUP-04 | MED (needs-check) | LQSupport :66–72, :163 | CAM query bounds (1/cycle, num_read/write=3) don't cover the ruled per-lane (Q-48 RAR) / per-slot (P0Slots=4) traffic; §1.2 never updated. **Fix:** restate bounds per-lane/per-slot for both consumers. |
| SUP-05 | MED | LQSupport :113, :173 | RAW-key collision claim "only rare hash collisions" is false for an XOR fold: line numbers differing in bits *j* and *j+22* alias **deterministically** (structural stride false-violations). The fold hard-codes bit 49 (implied 50-bit PA) — a constant belonging in Block §2. **Fix:** correct the claim, add a multi-bit-alias golden vector, home PA width in Block §2. |
| SUP-06 | LOW | LQSupport :184, :194 | Unstruck ORB text in §7/§8 ("PSQ free list + ORB free list"; the ORB-primitive sentence struck at :60 but live at :194). **Fix:** strike both. |
| SUP-07 | LOW | LQSupport :48 vs :135 | FL-2 "N+1 at the earliest" reuse is unreachable under the stated drain timing (mask commits N, drain never same-cycle, popped slots join next edge ⇒ true earliest N+2). **Fix:** state N+2. |

## 9. LoadUnit

*(Cluster findings LU-xx consolidated here on completion.)*

## 10. RAR + RAW + StoreSet

*(Cluster findings RAR-xx / RAW-xx / SS-xx consolidated here on completion.)*

## 11. VLQ + VSQ

*(Cluster findings VLQ-xx / VSQ-xx consolidated here on completion.)*

## 12. StoreUnit

Largely coherent; credit arithmetic correctly conserved by the PSQ-side Q-34(A1) residual rules; zero-participation and replay paths well closed. Four live HIGH defects need targeted amendments before implementation.

| ID | Sev | Site | Finding |
|---|---|---|---|
| SU-01 | HIGH | SU §3.2 #4 L165, #1c L162 vs §3.4 #2 L193 (G-64), §5 L275; PSQ §3.5 L252/260 | **NC SC fault-mark contradicts the G-64 monitor path (live-vs-live).** The C-8 bullet still rules a ¬isCacheable atomic/SC "completes the SQ half with `write_addr(has_exception=True)` + no-op drain … LR/SC alike", but the newer G-64 NC arm requires a real drain beat with `excl=1` whose Comp `exok` delivers `nc_sc_verdict`; PSQ makes `has_exception` a no-op pop with no PA request and `nc_sc_ready` requires `addrValid`. Sending `has_exception=True` for an NC SC ⇒ no beat, no verdict, armed `sc_rec` never resolves, completion bundle never fires ⇒ wedge. §5 correctly splits "NC AMOs fault" from "NC LR/SC take the monitor path", confirming the C-8 bullet is stale. **Fix:** carve SC/LR out of the has_exception arm per G-64; only non-LR AMOs keep C-8. |
| SU-02 | HIGH (needs-check) | SU §3.2 #1b L158, F1-B L168, §3.8 L236; PSQ §2 L148, §3.9 L323; RAW L162 | **"A replay re-fire is a new epoch" has no minting mechanism.** The epoch is the TLB-walk era stamp (G-20: "the ECHOED REQUEST STAMP … never a generation this structure assigned") and the level advances only at the TLBI mark (G-30). A PSQ-full replay with no intervening TLBI re-stamps the **same** era ⇒ identical (cflow, epoch) pair, contradicting F1-B's once-per-pair discipline and RAW's duplicate suppression. The re-fire is either suppressed as a duplicate (missing the RAW check on the re-translated address) or double-registers. PSQ §3.9 "each replay mints a fresh epoch" names no minter. **Fix:** add a per-occupancy replay-generation component to the epoch key, or state replay-free withdraws the old RAW registration so the re-fire is fresh; strike the "new epoch" phrasing. |
| SU-03 | HIGH | SU §3.6 #2 L213, test L296, §3.2 #4 L165; PSQ §3.1 L188 (Q-11), §3.5 L256 | **Cross-line link-head / drain-order claims superseded by Q-11 prepend.** SU says "the lower line's cflow is the VSQ link head" and the test asserts "lower line first", but PSQ Q-11 (RULED 2026-11-14) rules every `write_addr` **prepends** (reverse arrival order, high line may be head). Arrival order isn't payload order anyway (DTLB miss latency multi-cycle ⇒ high-line hit can land first). "In-order generation / link-list order coincide" is false under prepend. **Fix:** strike the low-line-head claim + test assertion; state reverse-arrival link order, within-uop order free. (PSQ §3.5 L256 carries the same stale sentence.) |
| SU-04 | HIGH (needs-check) | SU §3.3 #1 L173; PSQ §1.1 `write_data` L50, I5 L31 | **Cross-line STD's two same-cycle `write_data` calls violate the callee's per-port bound.** SU claims the two calls "occupy DISTINCT lanes (per-port reading, I5)", but PSQ bounds "1 call per caller port" and I5 is ≤1 call/interface/cycle/instance. One STD port emitting two calls breaks the per-caller-port bound; "distinct lanes" borrows the other STD port's lane, which no ruling authorizes (C-G01 producer-dedicated ports exist for `write_addr` only). The aggregate cite is also wrong (3, not 2). **Fix:** rule a 2-slot burst form at PSQ §1.1, or serialize the second call to the next cycle and re-derive Q-20(a). |
| SU-05 | MED | SU §3.3 #1 L173 vs §1.2 `write_addr` L77 (Q-37(a)) | Scalar cross-line byte split keys on "the first entry's element-set boundary", but Q-37(a) rules "a scalar cflow carries the **empty set**" — the split rule has no input for the scalar pair it names, and "first entry" is ambiguous under Q-11. **Fix:** define the scalar split from `vaddr`/`size` against the 64 B boundary, independent of chain order/elem_set. |
| SU-06 | MED (needs-check) | SU §3.1a L136/138/155/161/319 | **"Batched" vs "streaming" never defined at the kernel's normative home.** The credit-release edge (first call batched / marked call streaming) is conservation-critical (PSQ §3.7's branch key is "release fired"), yet no spec enumerates which stores are batched; only "deterministic modes register the plan computed at port accept" hints at it. **Fix:** state the partition normatively in §3.1a (e.g. scalar + UNIT_STRIDE/WHOLE = batched; STRIDED/INDEXED/SEGMENT = streaming) or cite its ADR home. |
| SU-07 | MED (needs-check) | SU §4 L247/250/257 vs §1.3 L100, W4-F16(a) L138/375 | Timing rows stale: "1 cycle to first write_addr" vs the ruled +1 via s0a; flat "translate 1 cycle" holds only for hits (misses multi-cycle). A cross-line pair's two results can land the **same** cycle, and one STA lane cannot fire two `write_addr` calls then (C-G01). **Fix:** correct the rows; add a per-lane depth-2 result queue / serialization rule. |
| SU-08 | MED (needs-check) | SU §3.1 L112/124/188 | `sc_rec` poll matches by stored-`rob_idx` equality; `rob_idx` is a wrapping ROB slot, and a committed NC SC's record survives until the next STA s0 on that `vsq_id` (Q-18(b)) — a new SC at a different `vsq_id` can present the same `rob_idx` after wrap and arm/resolve the stale record. **Fix:** age the match with the wrap-aware predicate + occupancy generation, or clear `sc_rec` at VSQ FREE/DEALLOC as a backstop. |
| SU-09 | MED (needs-check) | SU §3.8 L234 | Stale re-issue granularity for a multi-cflow vector run unclear: does the stale mark suppress the whole run or only the current cflow, and does re-issue cover one cflow or many? The coherent per-cflow reading is never stated. **Fix:** state per-cflow scope; confirm the pass latch's `stale` bit is per-cflow. |
| SU-10 | LOW | SU §3.1a L140, §3.3 #6 L183, §1.2 | Zero-participation release transport unnamed here (PSQ §3.0 declares it via parent W19/G-22). **Fix:** cite W19/G-22 so the release is not port-less from this file. |
| SU-11 | LOW | SU §3.1a L136 | Bank-conflict split gives the count (max bank multiplicity) but no canonical byte→cflow assignment or s0a enumeration order; det=1 + `is_last` need one. **Fix:** state assignment + order (e.g. ascending-element greedy first-fit). |
| SU-12 | LOW | SU L208/224, L371, L62, L64 | Residue/dead fields: `eorn` used live with no cite (home Block §2 L213, whose `IORN = ORBSize` naming is ORB-residue); `[g-19b]` tombstone cites the deleted `ps_idx`/`orb_idx` discriminator as live rationale; `set_reservation.size` is dead (verdict line-granular); §1.1 NC SC "fires set_executed at the head" loose vs §3.4 #2's addr_valid-gated fire. |

## 13. PSQ

*(Cluster findings PSQ-xx consolidated here on completion.)*

## 14. MergeBuffer + VectorLSQ

**MergeBuffer** is mechanically the most mature file (arrival-path write model, stale-arrival filter, SQ-Q24 split are coherent), but the fault/truncation corner is under-closed: three HIGH findings sit where Q40 out-of-order completion meets V16 first-fault.

| ID | Sev | Site | Finding |
|---|---|---|---|
| MB-01 | HIGH | MB L101, L112, L138 | **Truncation racing a completed younger sibling leaves live data past `vl`.** The truncation guard fires only on arrival and the Q-14 restore only at that uop's own completion. A younger sibling can complete cleanly **before** an older sibling's fault lowers `vl_new` (Q40 permits out-of-order per-uop completion; §3.4 #6a blesses it). That sibling's register then holds live memory data at elements ≥ final `vl`, violating `vta=0` tail semantics; no mechanism re-writes it (slot freed, `old_vd` gone, no destination-read port). **Fix:** order truncation knowledge ahead of any sibling's completion (hold fof clean fires until all siblings' fault status settles), or rule a post-completion tail-restore with a retained `old_vd`; add the younger-clean-then-older-faults test. |
| MB-02 | HIGH | MB L80, L137 (cf. L82, L92) | **`e_first` cannot be derived from one sibling's register-local mask.** `instr_fault_state.e_first` is the instruction-wide first active element "computed from the exec-context mask … written by the first sibling's context to arrive", but `vma_mask[VLEN]` is one register's mask; for LMUL>1 / multi-chunk fof no single sibling covers the instruction's range, and out-of-order issue means the first-arriving context may be a younger chunk ⇒ wrong `e_first`, wrong trap-vs-truncate decision. The participation formula indexes `mask[e]` with global `e` while §2 defines `e ∈ [0, VLEN/SEW)` local; no local-index ruling exists (unlike `elem_valid`, Q-15). **Fix:** define `e_first` as a min across siblings' arrivals (`chunk_base + first-set-bit`, with sentinel), state the mask index space, wait for all older siblings' contexts before the trap decision. |
| MB-03 | HIGH | MB L64, L90, L112 | **Pending-completion record omits `seqnum` and `squashed`.** The record is "the fired path's full payload identity, copied out at release so the fire needs nothing from the freed slot", but it is `{tid, rob_idx, uop_idx, entry_id, dest_vec_reg, fault_info, vl_new}` — no `seqnum` (g-V8 requires verbatim re-emit) and no `squashed` (the below-`vstart` re-issue takes this queue path and must fire `squashed=True`). The slot frees at enqueue ⇒ both unrecoverable at fire. **Fix:** add both fields to `state_completion_q` and the payload-intact test. |
| MB-04 | MED | MB L81, L86, L112, L223 | Q-14 completion-time restore contradicts slot-release timing and the "consumed once" `old_vd` rule: the clean slot (and its `old_vd`) frees at bitmap-fill, cycles before the queue-drain fire; the restore must ride the release pass (unstated). §2 says `old_vd` "consumed once … never at a completion-time assembly" — the restore is a completion-time re-read. Storage claim "~VLEN + MaxFlowNum" drops the still-latched `old_vd[VLEN]` (true ≈ 2·VLEN + MaxFlowNum). **Fix:** pin restore to release; amend "consumed once"; correct storage math. |
| MB-05 | MED (needs-check) | MB L90, L112, L142 | Record `vl_new` provenance unspecified: if per-instruction, every younger sibling completing after truncation fires `vl_new ≠ None` (violates g-V9 truncating-uop-only); if slot-local, the restore's source and the fire's source are two fields conflated under one name. **Fix:** split into `vl_new_fire` (slot-local) and state the restore reads the shared record at release. |
| MB-06 | MED | MB L88, L136, L141, L207 | Fault-first initialisation enumeration misses below-`vstart` elements: Q-13/W2-PF13 enumerate writes for elements ≥ `fault_elem` and masked-off below it, but elements < `vstart` (undisturbed, never arriving) are in neither clause while `dst_initialised` is set (suppressing later fill). A fault-first partial-success uop leaves below-`vstart` lanes uninitialised in a fresh renamed register. **Fix:** state the fault-time fill covers every non-live lane (incl. < `vstart` → `old_vd`); extend the fault-first test. |
| MB-07 | MED | MB L65, L67, L110, L136 | `vrf_partial_write` port row encodes only beat arrivals; the vacuous/degenerate whole-register write, fault-time re-init, and Q-14 restore are non-beat writes with a different shape (per-element policy mux over full VLEN) — no port encoding/bound/When covers them. **Fix:** extend the row to a union write form (policy-fill mask + source selector) with its bound. |
| MB-08 | LOW | MB L65, L101 | "The slot's `mb_link`" misattributes state — `mb_link` lives in the LRQ entry; the MB slot holds none and the beat arrives pre-scattered. **Fix:** reword to "keys resolved upstream by the cflow's LRQ `mb_link` reverse bank map". |
| MB-09 | LOW (needs-check) | MB L101 | Q-43 same-cycle disjointness ("a re-issue cannot coincide with the original") asserted, not derived — cite the LRQ `pass_in_flight` single-in-flight invariant, else a legal idempotent replay becomes a structural RAISE. |
| MB-10 | LOW | MB L80 | `instr_fault_state` is a per-instruction structure homeless in a per-slot table: keyed `(tid, rob_idx)`, no sizing parameter, no allocation mechanism, ambiguous free edge. **Fix:** explicit row/bound (≤ MergeBufferSize) and free at last sibling's fire-or-squash. |

**VectorLSQ.** The record elimination (SQ-Q19) is clean at the payload level and the VEC-1/g-P9 whole-register fix + flow-count table are solid derivations, but the time-last free condition is a mechanism in name only.

| ID | Sev | Site | Finding |
|---|---|---|---|
| VLSQ-01 | HIGH | VLSQ L83, L114, L122, L128, L215 | **Outstanding-sibling count is mechanism without a home; both readings broken.** U-F19's time-last free needs a per-instruction count "seeded from the accept payload … decremented per free edge", yet §2's only state row is the per-uop iq-idx latch and `test_iq_entry_record.py` asserts **no per-instruction structure exists**. A stored counter contradicts that (re-creates the eliminated record); a derived count-of-live-latches reaches zero prematurely when a younger sibling is still un-admitted (NACK) while the older's free lands. Store replay: first delivery-done drops the latch/decrements; W2-PF12(a) re-latches at re-issue but **no rule re-increments** ⇒ second delivery-done double-decrements; `test_vec_replay_relatch.py`'s "no duplicate free" has no mechanism. **Fix:** pick one home (a per-instruction counter explicitly admitted as state, seeded at first accept, re-incremented on re-latch), conform the test, state the replay re-arm. |
| VLSQ-02 | HIGH | VLSQ L57–64, L157, L167 | **The free edge has no consumer wire.** The sole declared output is `alloc_slot`, yet the "only completion duty" is ending the **IQ entry's** residence — an external effect. For stores the residence must outlive issue (until STA-ack ∧ STD-trigger), which the IQ cannot observe alone; no notification port, W-row, or IQ-side contract is named. The spec claims a mechanism it cannot deliver. **Fix:** name the output edge (e.g. `residence_done(tid, cluster_id, iq_local_id)` + parent W-row) or restate residence as IQ-internal and reduce this block to dropping its own latches. |
| VLSQ-03 | MED | VLSQ L98, L157, L179, L192, L210, L251 | Pre-G-35/G-49 residue in live text: below-`vstart` "never write the destination" (struck by G-49 — they ARE written via `old_vd`); `create_vec_load` "fires with the undisturbed `old_vd`" (the call is signal-only, data don't-care); §5 still scopes out "MergeBuffer gather/assembly" (retired); §3.6 "applies mask/vstart/tail policy" reads as completion-time assembly. **Fix:** sweep to the arrival-path/signal-only wording MB carries. |
| VLSQ-04 | MED (needs-check) | VLSQ L143; MB L94, L101, L172 | Widening model vs RVV EEW-native loads: the Spike citation (W4-F15(a)) says loads write EEW-native, yet the widening half models several EEW beats AND-ing into one SEW element with `sext`. RVV 1.0 has no extending loads (EEW redefines element width via EMUL); G-60's SEW-unit `vstart` for EEW≠SEW conflicts with Spike's EEW-element trap indexing. **Fix:** rule whether widening loads exist in this model; if not, strike the widening/sext path and state the EEW-unit `vstart` conversion. |
| VLSQ-05 | LOW | VLSQ L62 vs L61 | Tombstone routing claim contradicts the live row: struck `vec_exec_context` row says "both parent-routed", but the live §1.2 row makes VectorLSQ the `alloc_slot` caller. **Fix:** correct the tombstone prose. |

---

## 15. Cross-file mechanical consistency (strengths and residue)

The mechanical pass confirms the set's core discipline holds:

- **Single source of constants.** Every sub-block cites Block §2/§2.4 and states "no local constants"; no sub-block redefines a canonical size. This is a genuine strength and rare in spec sets of this size.
- **Frontier naming.** The six frontier names (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`) are spelled consistently across Block, Parent, PSQ, VSQ, LRQ, LoadUnit.
- **Replay-cause encoding.** `C_FF=0, C_TM=1, C_MA=2, C_ST=3, C_SMF=4, C_SO=5, C_RAR=6, C_RAW=7, C_KILLED=8, C_DM=9` agrees everywhere.
- **memoryType authority.** Block §5 is the single authority; the 5-value encoding and `isCacheable`/`side_effect` folds are cited, not redefined.
- **Struck quadrant form** is not live anywhere.

**Retired-token residue to confirm** (likely strike-notes, flagged for the cluster passes): `has_mask` (MergeBuffer ×10), `VecUopEntries` (VectorLSQ ×7), `orb_idx` (StoreUnit ×6), `VsIdxW`/`LqIdxW` (old width spellings). Each must be either struck or confirmed as a live alias.

**Test coverage.** I8 is PENDING: only **1 of 251** referenced test files exists on disk (`test_w0_frozen_ports.py`). The spec set's verification claims are therefore almost entirely aspirational; the four §8 live obligations (g-21 UNMET, post-ORB liveness, PT01, PT14) and §9's four owed derivations (MB beat/fault bounds, frontier samplers, `L1_HIT_LAT`/`L2_HIT_LAT` unvalued, LRQ re-issue 1/cycle) are unbacked by executable checks.

---

## 16. Architectural assessment (independent analysis)

**ARCH-01 — Clarity crisis (HIGH, cross-cutting).** The set reads as amendment archaeology: a live rule can require parsing three struck alternatives and five ADR citations to extract. Lines reach 11.9 KB; §6.6 (squash) is a single ~9 KB paragraph. This is not cosmetic — it directly caused BF-01 (a strike not propagated into the body) and RP-01 (a mechanism living only in an amendment note). **Recommendation:** a periodic "conformance sweep" that rewrites each section to state ONLY the live rule, moving struck history to a dated appendix; and a hard line-length limit (e.g. 400 chars) enforced by a lint, splitting mega-paragraphs into numbered clauses.

**ARCH-02 — Qualified self-containment (HIGH, cross-cutting).** Many normative definitions are *cited, not restated*: the six frontiers' definitions live in PSQ §3.8 and are only pointed at by Block/VSQ/Parent; the C_TM wake cites circularly (RP-02); live rules reside in ADR 0043/0058 which the set references but does not include. A reader needs the ADR set open alongside. **Recommendation:** designate a single normative home per mechanism and restate the definition there in full (the set already does this for `sq_snap` — §0 row + §6.3 proof — generalize that pattern); add an ADR-rule extraction appendix so the specs are readable standalone.

**ARCH-03 — Post-ORB liveness is the load-bearing open proof (HIGH).** ADR 0058 deleted the ORB and its "oldest-in-flight stays PSQ-resident" invariant, which was the premise of the drain-frontier liveness argument. The replacement (PSQ-full victim search + NSQ replay) has its liveness proof OWED (§8 L819). Until it lands, the R1-amended retire gate (which holds the ROB head until cflows are PSQ-resident) has no guaranteed progress argument — a potential deadlock, not merely a missing test. RP-11 shows the LRQ's "cannot deadlock" claim already silently depends on it. **Recommendation:** prioritize this proof above all other owed items; it gates the correctness of the whole store path.

**ARCH-04 — The vacuous-truth family is a design smell (MED, architectural).** M1 (pre-STA store), G-2/G-12 (zero-participation load/store), G-3 (recycled-id `sta_done` birth) are all instances of one pattern: a prefix-fold frontier over a free-list PSQ reads an empty-set universal as TRUE and passes an entry that should hold. Each was fixed by adding a conjunct or a carve-out. The recurrence suggests the frontier abstraction is fighting the free-list + placeholder representation. **Recommendation:** consider making "entry has settled work" an explicit per-entry state bit (rather than re-deriving it from `psLsElem > 0` / `sta_done` / link-list emptiness at every fold), so the vacuity carve-outs become one invariant instead of five scattered conjuncts.

**ARCH-05 — R5 puts full correctness burden on RAW coverage (MED, architectural).** With no load-completion gate, a load completes speculatively and is repaired only by RAW nuke. Any RAW coverage hole (pre-STA store, placeholder, NC/device carve-out, cross-line two-cflow store, late translation) is a *silent stale read*, not a stall. The M1 fix closed one such hole; the ordering cluster's RAW review must confirm the rest. **Recommendation:** enumerate the RAW registration coverage cases as a matrix (store class × translation state × epoch) and assert completeness mechanically.

**ARCH-06 — SMT credit QoS (LOW, forward-looking).** `PSQCredits` is a single global counter with first-come admission; at MaxThreads > 1 one thread's store burst can starve another's parked head. The head-priority term (G-27/G-28) is per-thread, not cross-thread. MaxThreads = 1 today, so this is not a live defect, but the parameterization invites it. **Recommendation:** if SMT is enabled, add per-thread credit floors or a weighted admission arbiter.

**ARCH-07 — Mechanical consistency is a real strength.** The single-source rule, naming discipline, and meticulous amendment provenance are above average for a spec set of this complexity and should be preserved through any conformance rewrite.

---

## 17. Hardware implementation friendliness

The model is a pymtl3 cycle-level (CL) model, so "hardware friendliness" here means: would the described structure map to a sane RTL implementation, and are the per-cycle combinational costs bounded?

- **Six per-cycle frontier folds.** Each of the six VSQ-id frontiers is a combinational prefix fold over the live VSQ entries (up to 128), per thread, per cycle, consuming PSQ per-entry facts. Naively this is six O(N) scans with per-entry fact production — a wide, deep combinational cloud feeding the parent's publication table. The set acknowledges a shared ready-mask mechanism (PSQ §3.8, W3-F07) but scopes it away from the LRQ scan. **Risk:** timing closure at the publication edge; PT14 (timing budgets) is owed.
- **Age matrix.** The VSQ-id age ordering is described via an age matrix (O(N²) bits) in places, while the ordering law itself is just subtract-and-MSB. A materialized 128×128 age matrix is ~16 Kbit of state plus update logic; the subtract+MSB form needs only the widened id and a comparator per compare site. **Recommendation:** drop the materialized matrix; compute age on demand (BC perf note).
- **Forwarding CAM.** PSQ forward query is a line+bitmap CAM over 64 entries with byte-mask overlap matching; RAR is a 96-entry line-key CAM; RAW 56. These are reasonable sizes but the bitmap-overlap match is wider than a plain address CAM. **Recommendation:** bank the PSQ CAM by line-index low bits; precompute a per-entry "any byte valid" summary to prune.
- **Vector merge network.** MergeBuffer gathers VLEN-wide (128-bit parity, wider tiers) destinations from per-cflow beats with byte enables; the coalesce stage builds an element→cflow map per STA (up to MaxFlowNum=16 elements) at 2 STA ports/cycle. This is the most expensive datapath: a 16-element crossbar-ish coalesce network ×2 plus VLEN-wide byte-enable merge ×16 slots. **Recommendation:** pack `vma_mask` to VLEN/8 granularity where semantics allow; share one coalesce network across the two STA ports with arbitration (FlowIssueRate=1 already paces generation).
- **Unvalued latencies.** `L1_HIT_LAT`/`L2_HIT_LAT` are unvalued (§9 owed), so the pipeline depth and the s0→s3 latency rationale cannot be timing-checked. PT14 owed.

**Overall:** implementable, but the publication/fold cloud and the vector coalesce/merge datapath need explicit pipelining/budgeting before RTL. The CL model can hide combinational depth that real hardware cannot.

---

## 18. Performance and cost improvement suggestions (consolidated)

Deduplicated across all passes; each is optional and architect-reversible.

**Cost reductions**
1. Drop the materialized VSQ age matrix; use subtract+MSB comparators at the compare sites (ARCH/BC).
2. Share one fold tree across the six frontiers where the candidate sets overlap (they share the live-entry walk) — compute the live mask once, fold six predicates over it (BC).
3. Pack `vma_mask` to VLEN/8 where undisturbed semantics allow (BC).
4. Delete `stale_epoch` dead state (RP-07).
5. Bound the LoadUnit compensation queue by MB size rather than leaving it unbounded (BC-03).
6. Share the element→cflow coalesce network across STA ports (FlowIssueRate=1 paces it) (§17).

**Performance improvements**
7. Two-level / stale frontier publication: publish a coarse frontier every cycle and a fine one lazily, reducing the per-cycle fold depth (BF).
8. Release over-reservation credits at s0 where the shape is known, rather than waiting for STA (BF) — increases effective credit availability.
9. Widen the `uop_drained` vector edge so multiple drains settle in one cycle (BF).
10. Issue the cross-line store's two translates in the same cycle (they are independent) instead of cross-cycle (BF) — halves cross-line STA latency.
11. Register the AMO RMW result to break the AMO-DRAIN combinational loop (BF).
12. Maintained ready bitmasks instead of full per-cycle scans in LRQ selection (RP).
13. 2-wide re-issue (the 1/cycle rate is an assumed, architect-reversible decision) (RP).
14. Chunk `kill_cflow` notifications rather than per-cflow calls (RP).
15. Aging counter to bound data-class preemption starvation (RP-05).
16. K=2 DcacheWritePorts to double drain bandwidth (BC) — weigh against the CAM/port cost.

**Verification leverage**
17. Wire the four owed proofs (g-21, post-ORB liveness, PT01, PT14) to testbench constructors first (TB-08/09/10), so the proofs become executable rather than prose.
18. Seeded random stress with always-on invariants (credit conservation, exactly-once free, frontier monotonicity) (TB).
19. Protocol monitors + a kill-then-drop alias test for the G-16 identity hold (TB).
20. A cause→constructor coverage matrix so every replay cause is constructible (TB-05).

---

## 19. Open obligations register (as the spec set itself records them)

| Item | Status | Risk if unmet |
|---|---|---|
| g-21 frontier monotonicity test (`test_frontier_monotone.py`) | UNMET — file not on disk | Frontier walks could regress silently; the settled escape is unverified. |
| Post-ORB liveness proof (ADR 0058) | OWED (§8 L819) | **Deadlock risk on the R1-amended retire gate** (ARCH-03). Highest priority. |
| PT01 EORN/IORN invariant proof | OWED | Exclusive-monitor correctness unverified. |
| PT14 timing budgets | OWED | Publication/fold cloud and vector datapath untimed (§17). |
| I8 test coverage | PENDING — 1/251 files on disk | Nearly all verification claims aspirational. |
| §9 four derivations (MB beat/fault bounds, frontier samplers, L1/L2_HIT_LAT, LRQ re-issue rate) | OWED | Latency/depth uncheckable. |
| §9 six external deps | named, under-scoped (BF-05) | IQ-entry carrier, ROB snap fields, classify() home need explicit contracts. |

---

## 20. Spot-verification notes (trust-but-verify)

**BF-01 — CONFIRMED CRITICAL.** Read Block L624–632 directly. L628's header carries "R2 STRUCK, 2026-11-14 commit rule, Q-17" but the body retains, unstruck: the older-sibling drain wait, the "byte-exact Spike: elements < `vstart` in memory" claim, and "The R2/R3 drain-then-trap … OWNED by the VSQ head walk". L596 (§6.2 step 4) states Q-17 live: "a faulted store never reaches the walk: it never commits, so `canWB` is never set". L90 (I4) states cflows drain "after the instruction's commit". §8 L802 (g-13) states "the R2/R3 drain-then-trap half is STRUCK". The four live statements are mutually unsatisfiable under D-1=B. The `vstart` ownership and Q-57(a) SEW-unit pin (2026-11-18) remain live and correct; only the drain-then-trap half is the defect.

**RP-01 — REFINED to HIGH.** Read LoadUnit §3.2 L151–157 (no diversion item in the normative s1 list), §3.3 #3 L167 ("diverted … at s1 … re-enters LoadUnit s0, PA read at s2 — exactly once, at the head"), §1.3 L105, §4 L257 (re-issue "departs from the stored resolved address"); LRQ §3.3 L172 (ruled `scheduled` writer discipline: birth sets, s3 fate clears, selection never writes) vs L176 (W4-F02(a): "the diversion … clears `scheduled`"). The "every IO/device load hangs forever" framing is too strong — a consistent reading exists (retranslate=0 re-issues skip the translate-result path and thus the diversion). But the mechanism is normatively homeless, the exemption is unstated, and the `scheduled`-clear contradicts the ruled writer discipline. A reasonable implementer can build a re-diversion loop or a `pass_in_flight` leak. HIGH, with a concrete fix.

**BF-02 — CONFIRMED HIGH.** Block L664 (G-18(i)) live: "assert that … a squash **retracts the tail id with the tail pointer** so the sequence stays contiguous". Block L640 (§6.6, G-42) live: "the enqueue pointers **do not roll back** (new dispatch allocates forward-only, behind the marked entries…)". Both non-struck; direct contradiction.

**BF-03 — CONFIRMED HIGH.** Block L672 (G-26) keeps live, unstruck prose: the cursor "defers rather than blocks on **ORB-resident** or stale/Nacked nodes" and the cross-uop order "is justified by **evict-youngest** taking the globally youngest PSQ entry (an older uop cannot be driven **all-ORB** while a younger one still holds PSQ entries)" — although the ORB array is deleted (the "~~ORB-resident~~ leg struck" earlier in the same bullet was not propagated to these clauses). Block L697 (mechanism census) lists "**reader-guard** + **the ORB-no-drain liveness invariant**" as live bold items, although §6.4a step 4 (L627) states "the park, the standing exchange, the reader-guard and the ORB-no-drain invariant are deleted with the array" (ADR 0058). L697 also lists "R2 drain-then-trap" live — the same un-conformed cluster as BF-01.

**RP-04 — CONFIRMED HIGH (premise noted).** LRQ §3.9 L218 (G-59 breaker) detection requires ALL THREE: (i) `free_count == 0`, (ii) an IO/device cflow owned by the stalled thread **resident** in the LRQ, (iii) that thread's oldest IO/device load NOT at ROB head. The no-victim fallback states: "if no candidate thread owns one, **no squash fires**, and the case resolves by the stalled threads' own forward progress (their entries complete and free slots in the ordinary way)." A ring full of `C_SO` waiters with an ungenerated head load and no resident IO/device entry fails clause (ii); the "forward progress" claim is unjustified for that case (C_SO waiters complete only at head; the head load cannot generate into a full ring). Whether program-order cflow generation can actually produce this occupancy depends on the multi-instance generation semantics — flagged needs-check on the premise, but the fallback's liveness claim is unproven as written.

**Mechanical strength corroborated.** Block L693 records Gate-2 (W-row census, `wrow_census.py`) GREEN at HEAD `e015981e40` (2026-11-18): `rows=57 ok=57 mismatch=0 unresolved=0`. The diagnostic census tools (Gates 1/2/4) are real and passing; they are distinct from the 251 functional test files of I8 (1 on disk). The set's *structural* consistency is machine-checked; its *functional* verification is not.

---

## 21. File inventory

| File | Lines | ~Bytes | Review pass |
|---|---|---|---|
| LSQv2_Block_Spec.md | 941 | ~600 KB | direct read + block-core + block-flows |
| LSQv2_LSQParentCL_SubBlock_Spec.md | 383 | 274 KB | parent cluster |
| LSQv2_LQSupport_SubBlock_Spec.md | 196 | 48 KB | parent cluster |
| LSQv2_LoadUnit_SubBlock_Spec.md | 348 | 202 KB | loadunit cluster |
| LSQv2_LoadQueueRAR_SubBlock_Spec.md | 218 | 77 KB | ordering cluster |
| LSQv2_LoadQueueRAW_SubBlock_Spec.md | 246 | 108 KB | ordering cluster |
| LSQv2_StoreSetCL_SubBlock_Spec.md | 271 | 135 KB | ordering cluster |
| LSQv2_VirtualLoadQueue_SubBlock_Spec.md | 227 | 84 KB | virtual cluster |
| LSQv2_VirtualStoreQueue_SubBlock_Spec.md | 386 | 202 KB | virtual cluster |
| LSQv2_StoreUnit_SubBlock_Spec.md | 375 | 205 KB | storeunit cluster |
| LSQv2_PhysicalStoreQueue_SubBlock_Spec.md | 484 | 344 KB | psq cluster |
| LSQv2_MergeBuffer_SubBlock_Spec.md | 292 | 191 KB | vector cluster |
| LSQv2_VectorLSQ_SubBlock_Spec.md | 277 | 129 KB | vector cluster |
| LSQv2_LoadQueueReplay_SubBlock_Spec.md | 319 | — | replay pass |
| LSQv2_TestbenchInjection_Spec.md | 215 | — | testbench pass |

*(End of report — cluster sections §8–§14 and the executive-summary verdict table are finalized once all deep-review passes complete.)*