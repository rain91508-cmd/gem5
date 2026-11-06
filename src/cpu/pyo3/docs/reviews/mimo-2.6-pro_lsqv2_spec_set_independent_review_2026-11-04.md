# LSQv2 Spec Set — Independent Comprehensive Review (2026-11-04)

**Scope:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md` + the 14 LSQv2 sub-block/injection specs (LQSupport, VirtualLoadQueue, LoadQueueRAR, LoadQueueRAW, LoadQueueReplay, LoadUnit, VirtualStoreQueue, PhysicalStoreQueue, StoreUnit, StoreSetCL, MergeBuffer, VectorLSQ, LSQParentCL, TestbenchInjection) — ~5,000 lines.

**Method & independence:** the entire review was performed in the main agent (no sub-agents), reading every spec file directly. Per the independence requirement, no other reviewer's report in `reviews/` was read or referenced; all findings below are original. Reference material consulted: only the LSQv2 spec files themselves (ADR texts were not opened; ADR behavior is assessed through its application in the specs).

**Review questions:** (1) Is the spec set consistent? (2) Clear? (3) Self-contained? (4) Logically coherent? (5) Is the architecture functionally correct and hardware-implementation friendly? (6) Suggestions to improve performance / hardware cost.

---

## 1. Executive summary

**Verdict:** This is an unusually rigorous spec set. Terminology control (single-home definitions for `uop_id`, `sq_phys_idx`, the ordering predicates, widths), explicit ruling provenance, honestly-declared open gaps, and machine-checkable test obligations are well above typical spec quality. Mechanism-level correctness appears sound: the review verified several load-bearing proofs (pre-STA vacuity fix M1, AMO-DRAIN empty-window, RAW matched-delay pairing, credit conservation arithmetic, cflow split law) and found no functional error in the mechanisms themselves.

However, the set carries four systemic problems and one architectural risk:

- **S1 — Amendment churn obscures live text.** Live rules are embedded in strike-through history that is often longer than the rule (Block §0 ORB row, §2.1 `uopNum` row, LoadUnit §0 `is_frag1` bullet). A fresh implementer cannot tell normative text from history without careful strike parsing.
- **S2 — Multi-home restatement drifts.** The "stated in 3 homes, cite-not-restate" discipline has already produced measurable drift (see §2), including one from the most recent ruling (2026-11-04 `resp_frontier`).
- **S3 — Underspecified parameters.** `NSQSize` (the all-store Instruction-holding FIFO) has **no value and no derivation** in any file; `IORN`/`EORN` counters appear without a Block §2 row; `L1_HIT_LAT`/`L2_HIT_LAT` are unvalued; the DTLBProbeCL E2 addendum — the interface authority for every `translate_req`/`translate_result` in the set — is **not yet authored**.
- **S4 — Test obligations are a second spec.** 296 obligation rows / 243 distinct test names, of which exactly 1 exists on disk (honestly declared, I8 PENDING). The TDD surface is enormous and some rows still lack a normative home (U-T01).
- **A1 — Architectural risk: ADR 0044's replacement liveness is undischarged.** Deleting the ORB moved the liveness obligation into the PSQ replay-search / NSQ promotion / commit-gate composition; the set explicitly states the replacement is "stated, not proved" in at least three places. The commit gate (`psq_cmt_ptr` blocking ROB-head advance) is a potentially large performance exposure with no owning spec inside the set.

**Consistency:** good with 5 concrete drifts (§2). **Clarity:** rigorous but dense (§3). **Self-containment:** holds *within the set modulo ADRs*, with one un-authored external dependency (§4). **Logical coherence:** high; the honest gap register is a strength (§5). **Functional correctness:** mechanisms check out; two proofs owed (§5). **HW friendliness:** good shape, moderate cost, several consolidation opportunities (§6). **Performance/cost suggestions:** §7.

---

## 2. Consistency findings (concrete, fixable)

**C1 (medium) — Stale `P0Slots` formula in RAR.** [LSQv2_LoadQueueRAR §3.4](../block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md) quotes the RAW staging mirror as `P0Slots = (storeAddrPorts + VStoreAddrPorts) + DcacheWritePorts + DeferredFirePorts` (= 5 at parity), while [Block §2.3 `P0Slots`](../block_spec_cl/LSQv2_Block_Spec.md) and [RAW §2/§3.3](../block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md) re-derived the formula after ADR 0044 **without** the `DcacheWritePorts` term (= 4). The RAR text was not updated in that landing.

**C2 (medium) — Wrong comparison space in VLQ.** [VLQ §3.5](../block_spec_cl/LSQv2_VirtualLoadQueue_SubBlock_Spec.md) says its `is_not_before` uses are "wrap-aware cyclic half-range over **VSQ ids** (`2·VSQSize`)". VLQ's own compares (retire watermark vs `deq_ptr`, the migration note) run in the **LQ space** (`LQIdW = IdxW(VLQSize)+2`, safe distance 2^(m−1) = 256 at VLQSize=120). Copy-paste from the store-side row; contradicts Block §0's Space row and §20 G-33.

**C3 (low/medium) — Five-vs-six frontier count drift.** The 2026-11-04 accept-release ruling added `resp_frontier` as the sixth VSQ-id frontier. [PSQ §3.8](../block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) intro and [Block §0](../block_spec_cl/LSQv2_Block_Spec.md) say six, but PSQ §1.2's frontier-facts row still says "the **FIVE** VSQ-id prefix pointers (…five names)", and PSQ §3.8's W2-T22 home-designation says "the same five definitions — the same five names". Enum/count drift from the newest ruling.

**C4 (medium) — The ring-distance assert is ambiguously worded and possibly wrong-signed.** Block §0 I19 states `surviving-reference span < VSQSize` with "span" undefined; [VSQ §3.3b](../block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md) states `max over live references of (dealloc frontier − the reference's sq_snap) < VSQSize`. Per VSQ's own Lemma R (`dealloc frontier ≤ sq_snap` for a surviving in-flight load) that difference is ≤ 0 — the assert is vacuous; and for surviving RAW/RAR registrations the meaningful bound is on the **other** sign (`sq_snap − dealloc ≤ live window ≤ VSQSize`). Either direction, the assert as written does not express the true safety condition (pairwise operand distance < 2^(m−1) among live/frontier values, which does hold via the live-window bound + liveness gate). The set admits the bound is "gate-enforced, no sizing derivation claimed" (W2-F11(a)) — honest, but the assert text should be re-derived and re-stated so a test can implement it.

**C5 (low) — `resp_pending` field ownership seam.** [VSQ §2](../block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md) defines `entries[i].resp_pending` ("set by the PSQ at first-beat accept") while the same file's §2 mutation discipline declares entries write-once-per-occupancy with single writers; a PSQ-written per-VSQ-entry bit is an unusual cross-structure writer (like `link_head`, which is documented as such). The `resp_pending` row should carry the same explicit "PSQ writes, VSQ owns" note `link_head` has.

Cosmetic: [RAR §6](../block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md)'s `test_park_requery.py` row sits outside its table (markdown slip); VectorLSQ §8 #8's Spike quote (`vle32_v.h`) is garbled.

**What is consistent (verified):** the M1 `sta_done` conjunct set (Block §0, PSQ §2/§3.4/§3.8, VSQ §3.2, RAW, LoadUnit §1.3) is uniform; the placeholder / zero-participation / excepting-store carve-out matrix is cross-consistent across all six frontier folds; the credit mutator list is exhaustive at five and agrees between Block §0/§2.6 and PSQ §3.0; the admission conjunction and its negation are identical in Block §0 I1 and Parent §3.1/§3.6; `is_frag1` (always-0 store side) is uniform across Block/PSQ/StoreUnit/RAW; the `uop_id`/`*_id_of()` identity law is applied uniformly (no `rob_idx`-keyed per-uop record found); the two-replay-kind rule (live-entry stored-address replay vs nuke = squash+refetch) is stated identically in every file that touches it; the 9-cause set + `C_KILLED` is uniform; `P0Slots`, `RarP0Slots`, `DTLBPorts = 7` census agree across Block/RAW/RAR.

---

## 3. Clarity findings

**L1 — Live text vs. history (the biggest readability problem).** Examples: Block §0's ORB row is ~2,500 words of which the ORB is *deleted*; §2.1's `uopNum` row buries the live contract under withdrawn derivations; LoadUnit §0's ADR 0022 bullet has four nested strikethrough layers. **Suggestion:** move superseded text to an appendix (or `history/` companion), keep §0/§2/§3 rows as pure live rules with one-line "superseded by X" pointers. This is a maintenance choice, but its cost is now visible: the C1–C3 drifts are all "a landing updated one home and not another", which is exactly what a live-text extraction pass would catch.

**L2 — Citation chains.** The "definition home / surface home / publication home" split (e.g. the visibility condition: def at PSQ §3.8, surface at Block §0 I18, publication at Parent §3.4, consumers at RAW/LRQ/LoadUnit) is disciplined but creates 3–4 hop lookups. The set already self-polices with sweep tools (Gate 4 `applied_form_census.py`) — good — but C3 shows prose counts still drift.

**L3 — The test obligation surface.** 296 rows are effectively normative (each pins a mechanism). This is a strength for verification but an implementation bottleneck; the census honestly lists 23+ rows without a unique normative home (U-T01). Suggestion: prioritize the obligations into "correctness-critical (must be red-before-green)" vs "characterization" tiers so a Batch implementation can gate on the former.

**L4 — Parameters with no value or no home:** `NSQSize` (see A1/§7), `IORN`/`EORN` (introduced in Parent §3.1's threshold form; "the rules live at PSQ §3.0" but no Block §2 row defines the symbols — violates the set's own "§2 is the single source of every constant" rule), `L1_HIT_LAT`/`L2_HIT_LAT` ("platform timing parameters valued by the implementation" — acceptable but should be listed in §9's assumptions register, which currently names only three items), `iq_completion_port_width W` ("value TBD" on Block §3.1's `fu_real_complete` row — a frozen-port-bound parameter left TBD while §2 claims single-sourcing).

---

## 4. Self-containment

**S1 — The claim is honest but narrower than it reads.** Block's intro claims "every rule needed to implement this block is stated here or in the 14 sub-block specs; a reader needs no v1 spec and no XiangShan source" — true. But the set is *not* self-contained modulo its own files: most mechanism rationale and several normative decisions live in ADR 0043/0044 (out of set), and §9 lists **six parked external dependencies** (DTLBProbeCL E2 addendum, IQ W33 mirror, Dispatch deferred insertion, Commit/ROB gate W2-PF08, ReadOperand delivery, WriteBack sinks) plus three assumed-but-undone derivations. A reader can implement from the set only if the ADR texts are available.

**S2 — The DTLBProbeCL E2 addendum is un-authored** (TB §8 records it as "a separately-flagged, not-yet-authored artifact … a documentation debt"). It is the interface authority for `translate_req`/`translate_result` (field order, `epoch` echo semantics, `tlb_hint` encoding, `atom_w`, the `miss(tlb_hint_id)` arm) — every translate path in the set depends on it. This is the single most important missing document.

**S3 — Cross-block mechanism with no in-set owner:** the `psq_cmt_ptr` commit gate ("ROB-head advance is blocked at `psq_cmt_ptr` regardless of head type") is described as "a ROB/Commit mechanism … its home, out of scope" in both VSQ §3.2 and PSQ §3.8, while Block §0 also does not own it. Whoever integrates must find/create the ROB-side rule; the load-bearing stall behavior should at least be an interface requirement row somewhere in this set (like `VectorLsIqSize` is).

---

## 5. Logical coherence and functional correctness

**Verified sound (spot-checked proofs):**
- **M1 pre-STA vacuity fix:** `sta_done` + the C-E37 `addr_arrived_cnt == psLsElem_latched` full-arrival conjunct + the settled `psLsElem = 0` reading together close both the zero-cflow and partial-run vacuity holes without breaking placeholder/zero-participation retire. The three-case discipline (PRE-STA HOLDS / DRAINED LEAVES / EXCEPTING-AT-STA PASSES) is applied uniformly.
- **AMO-DRAIN:** the pre-own-reserve `sq_snap` empties the forward window by construction (verified: own half lands at `vsq_id ≥ sq_snap`; drained entries never forward); no self-skip field needed; the STD gate composes.
- **RAW detection:** the `num_w_delay = 2` / P0–P3 matched-delay pairing and the §20 G-36 same-pass bypass close the N/N+2 window; the age re-key to `vsq_id` (MC-13) makes the PSQ-side deferred fire formable; once-per-(cflow, epoch) with `xlate_epoch` is evaluable from entry state.
- **Credit conservation:** dispatch running-`avail` (G-27) + post-take head-priority (G-28) + the 3-branch cancel return (pre-STA / STA'd per-entry + `psLsElem_latched − k` / zero-participation at coalesce edge) conserve the single `free_credits` counter; the minimal-config bundle bound (24 ≥ 22) is tight but consistent.
- **Cflow split law:** `cflows-per-(uop,line) = max bank multiplicity` gives `psLsElem ≤ nsLsElem` structurally; the per-entry `elem_to_cflow` decomposition fits the VLEN buffer at every tier (checked the VLEN=512 endpoint).
- **Ordering law:** sign-of-subtraction serial numbers with `e = 2` extension bits + liveness gate are correct and the dangerous constructions (mod-4 quadrant form, wrap-bit-equality branch, generation-tag-without-gate) are explicitly ruled out. Given the live-window structure (Lemma R: dealloc cannot pass an in-flight load's `sq_snap`; Lemma V: a RAW registration dies with its store's drain), all compared operand pairs stay within `VSQSize < 2^(m−1)` — safe, though see C4 for the assert wording.

**Oweds (honestly declared — kept here so the review is complete):**
- **A1 — ADR 0044 replacement liveness.** "The replacement liveness proof is owed in the PSQ spec and is not asserted here" (Block I18), "stated not proved" (PSQ §0), "an argument, not measured" (Parent §3.6 rule 0). The retire gate is satisfiable only if (a) the PSQ-full replay search always makes progress, (b) the NSQ head always promotes, and (c) the commit gate's hold is released by "STA progress fed by drain". These compose into the ROB-head liveness of the whole machine; no file proves the composition. **Recommendation: one cross-cutting liveness lemma document** (even informal) covering: replay-search victim existence/progress, no-replay-loop (replay-free → NSQ → re-promote → re-STA cycles), commit-gate release, and the interaction with the G-16 echo holds (which delay frees but are bounded by DTLB/D-Cache latency — stated, good).
- `0 ≤ free_credits ≤ PSQSize + ORBSize` — "its proof is owed (it rides the conservation proof)" (PSQ §2).
- The I19/§3.3b assert — gate-enforced, no derivation claimed (W2-F11(a)); see C4.
- MB `≤ LoadPorts` return bounds assumed (U-T35); cflow return-beat/fault bounds assumed (MergeBuffer §1.1).

**No functional error was found in the live mechanism text.** The residual correctness risk concentrates in (i) the unproven ADR 0044 composition and (ii) the assert wording in C4.

---

## 6. Hardware-implementation friendliness

**Good by design:** bounded prefix walks with stated per-cycle bounds and resume state everywhere (Block §9 convention); free-list allocation with monotone extended counters; mark-and-drain squash (1-cycle logical death, async physical free) removes multi-cycle recovery from the critical path; stateless-per-pass LoadUnit; per-cflow `cflow_hint`/`tlb_hint` attribution avoids wide CAM identity matching; the DTLB transaction table (16 slots) with hint-echo matching is small and simple; the MergeBuffer shed its VLEN gather (G-35) — a real cost win.

**Cost / complexity notes:**
1. **Per-(tid,vsq_id) PSQ side records:** `nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, `addr_arrived_cnt`, `sta_done` = 5 arrays over VSQSize entries. `sta_nsLsElem` ≡ `nsLsElem_resv` post-STA (the text notes they "hold equal values at different lifecycle points") and could merge with a phase bit; `psLsElem_latched` is written once at the first `write_addr` and `addr_arrived_cnt` counts to it — a single "remaining count" (decrement per call) replaces both. ~40% of this state could go.
2. **Age relation:** the VSQ export allows "a built table or a combinational compare over the enqueue/dequeue positions". A 128×128 precomputed matrix is 16 K entries; the extended-counter subtract/MSB compare is one small comparator per read port. Recommend mandating the compare form and demoting the matrix to an implementation option (it is XS provenance, not a requirement).
3. **Frontier walkers:** six published frontiers + `psq_cmt_ptr` + `psq_resv_ptr` are eight prefix folds with identical shape. One shared multi-fold walker (single scan over the live window emitting all pointers) is the natural HW shape; the spec's per-fold "walk" language should note this is one scan with N accumulators, not N scans.
4. **Dead encodings carried deliberately:** store-side `is_frag1` always 0 ("encoding stability" — ruled; 1 bit, fine), `ElemIdxW` reserved, `ElemDataW` 64-bit scalar field alongside the VLENB beat (frozen-port cost — fine).
5. **LoadUnit early/nack machinery** (L1/L2 shift registers, per-order NACK rules U-PF03, vector per-uop countdown with `expected_data` correction list) is implementable but is the highest verification-burden block; its timing contract with IQ/ReadOperand (`WAKE_LEAD = ISS_LAT+1`, NACK in the read cycle) is a cross-block interface that deserves an interface-control note.
6. **LRQ `kill_cflow` fan-out** may name up to `LRQSize` entries with compensation drained at the IQ completion-port width — a queued-drain spec with no stated queue depth; add a bound.

---

## 7. Performance and hardware-cost improvement suggestions

**P1 (perf, high value) — Quantify and mitigate the commit-gate exposure.** `psq_cmt_ptr` blocking *all* commit at an unallocated store means a TLB-miss/replay-limbo store stalls the ROB head for its whole STA pipeline, holding every younger instruction. Options: (a) measure exposure in the parity suite (the metrics list should add "commit-gate stall cycles"); (b) allow the gate to pass entries whose STA is merely *queued* behind the reservation pointer (progress-aware fold) since those clear without drain; (c) revisit whether the gate can be limited to fence/IO semantics rather than all-commit.

**P2 (perf) — Replay-search churn.** A PSQ-full victim is replay-freed as a **whole run** and re-issues through NSQ; a stream of maximal vector stores near capacity will thrash. Cheaper alternatives to evaluate: allocate a *partial* run at STA (hold the remainder in the STA pipeline — the run already occupies it for `psLsElem` cycles), or give the search a small "overflow" allowance (the deleted ORB was exactly this; the trade deserves data now that the ORB's complexity is gone but its function is re-created in pointer machinery).

**P3 (perf) — Vector store throughput.** `FlowIssueRate = 1` cflow/cycle/pipeline plus the multi-cycle `write_addr` run caps store-side issue at ~1 cflow/cycle. Since the cflow set is fully computed at s0 (whole-set compute, D2 ruling), consider `write_addr` width 2 (or 2 STA lanes) to halve the run; `DTLBPorts = 7` census would grow by 1 — a bounded change.

**P4 (cost) — Consolidate the PSQ per-uop records** (see §6 item 1): merge `nsLsElem_resv`/`sta_nsLsElem` behind one array with a phase bit; replace `psLsElem_latched` + `addr_arrived_cnt` with one decrementing remaining-count. Keeps all five mutator arithmetic identical.

**P5 (cost) — Mandate the comparator form of `age_matrix`** (§6 item 2) and the single-scan multi-fold frontier walker (§6 item 3).

**P6 (perf, fairness) — SMT credit fairness.** The SQ ruling is explicit: one global `free_credits`, first-come, no per-thread floor. Under MaxThreads=2 a store-heavy thread can starve the other's admissions (NSQ head-priority is per-thread but the pool is not). If SMT is a real target, consider a small per-thread reserve (e.g. `MaxFlowNum` credits) or an age-weighted admission; at minimum add a TB fairness metric.

**P7 (perf) — Scalar store reservation width.** Every scalar store reserves 2 credits (cross-line worst case) and releases 1 at STA for the common aligned case — doubling scalar credit pressure. Since STA is typically 1–3 cycles after dispatch, an alternative is reserving 1 + a shared contingency pool of `StoreInsertPorts` credits for the rare cross-line second cflow. This loosens the admission bound at the cost of one small counter. Optional; the current rule is correct and simple.

**P8 (doc cost) — Live-text extraction + drift gate.** Given C1–C3, the highest-leverage process change: a tool pass that extracts non-struck normative sentences per row and diffs the three homes of each shared definition (the Gate 4 census already does this for `asserts:` clauses; extend it to counted enumerations like "the N frontiers").

---

## 8. Answers to the review questions (summary)

| Question | Answer |
|---|---|
| Consistent? | **Mostly yes** — 5 concrete drifts (C1–C5), all fixable in place; core mechanism vocabulary is unusually well unified. |
| Clear? | **Rigorous but dense** — amendment churn (L1) is the barrier; live rules need extraction. |
| Self-contained? | **Within the set, modulo ADRs**; the un-authored DTLBProbeCL E2 addendum and the un-owned commit gate are the two real holes. |
| Logically coherent? | **Yes** at mechanism level; honest gap register; three proofs owed (ADR 0044 liveness composition, `free_credits` bounds, the C4 assert). |
| Functionally correct? | **No functional error found** in the live mechanisms (M1, AMO-DRAIN, RAW pairing, credits, split law all verified); correctness risk concentrates in the unproven ADR 0044 composition. |
| HW friendly? | **Yes in shape** (bounded walks, free lists, mark-and-drain); consolidation opportunities in PSQ per-uop state, age relation, and frontier walkers. |
| Improvements? | §7: commit-gate exposure, replay churn, STA width, state consolidation, comparator-form mandate, SMT fairness, scalar contingency credits, drift gate. |

*— end of report —*
