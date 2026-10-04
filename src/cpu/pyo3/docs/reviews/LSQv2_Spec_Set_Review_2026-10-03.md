# LSQ v2 Spec Set — Comprehensive Review (2026-10-03)

**Scope:** all 15 `LSQv2_*` spec files in `docs/block_spec_cl/` (authored 2026-10-03, plan-set R10 / spec-set S3–S4).
**Reviewed against:**

- `docs/superpowers/plans/2026-10-02-plan-set-lsq-v2.md` (R1–R10) — the architecture plan
- `docs/superpowers/plans/2026-10-02-plan-set-lsq-v2-spec-set.md` (S3) — the spec-set plan
- `docs/block_spec_cl/_TEMPLATE_CL_Block_Spec.md` (Variant A/B + Appendices A–C) — applied "where applicable" per the spec-set §2 skeleton (which is the project's binding adaptation of the template for this set)

**Review questions (per request):** (1) consistent? (2) concise & logical? (3) self-contained for designers? (4) feasible for hardware implementation? (5) faithful to the original plans?

---

## 1. Executive summary

**Overall verdict: APPROVE WITH REQUIRED FIXES.** The set is disciplined, unusually well cross-referenced, and faithful to the plan-set's decisions — the §0 inherited-decisions discipline, per-cycle call bounds, intra-pass orderings, and v1-delta traceability are all present and strong. However, the review found **3 high-severity internal contradictions** (all in the store-drain and vector paths) that would block or deadlock an implementation built strictly to spec, plus **13 medium** and **12 low** findings. The high items are localized (PSQ drain gate, VectorLSQ segment flow count, MDP pointer space) and fixable without architectural change. One planned deliverable of the set — the **DTLBProbeCL memoryType addendum — does not exist yet**, leaving E2's producer side unowned in documentation.

| Dimension | Rating | One-line assessment |
|---|---|---|
| Consistency | **B−** | Excellent pairwise wiring-table hygiene, but 3 contradictions that combine specs (H1–H3) and several stale cross-doc phrases |
| Concise & logical | **A−** | Dense but structured; every spec has a one-sentence role line; logic is traceable; minor redundancy is deliberate (memoryType slices) |
| Self-contained | **B** | Strong within the set; gaps at the frozen-v1 boundary (bundle/FaultInfo defined only in to-be-deleted v1 docs) and in 4 underspecified mechanisms (M2, M4–M6) |
| HW feasibility | **B+** | Widths symbolic, bounded per-cycle work, XS-parity latencies; CL-vs-HW divergences (unbounded walks, no banking) are consistently labeled — but H1/H2 as written are unimplementable |
| Plan conformance | **A−** | All S3 consolidation rulings honored; R10 authoring rulings present; 2 unrecorded deviations (L9, and H2 silently contradicts plan §0.5.3) |

**Verification performed:** all 15 files read in full; CRLF check (all 15 clean, 0 CR bytes); bare-constant grep (fails — see M3); DTLBProbeCL addendum existence check (absent — M13); `pymtl3/o3-block-tests/LSQv2_*/` existence check (absent — expected per R10, noted as L12); memoryType encoding predicates recomputed from the §5.1 table (self-consistent); RAR hash bit-coverage recomputed (covers `paddr[6..49]` exactly once — coherent); RAW key decomposition `[23:2]/[1:0]` verified against `paddr[27:4]`.

---

## 2. Findings register

Severity: **H** = blocks implementation / internal contradiction; **M** = a designer cannot proceed without a spec decision; **L** = editorial / hygiene.

### 2.1 HIGH — must fix before Batch-1 test authoring

**H1. PSQ drain-eligibility gate contradicts its own no-op-pop rules — three slot classes can deadlock the write engine.**
[LSQv2_PhysicalStoreQueue_SubBlock_Spec.md](../block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) §3.5 states the head is drain-eligible when `allocated ∧ allValid ∧ ¬has_exception ∧ (is_sc ? (sc_released ∧ sc_state≠pending) : committed)`, then immediately lists no-op pops for `has_exception`, `sc_failed`, `vec_inactive`, and `barrier` slots. The gate and the bullets contradict each other for three classes:

1. **`has_exception`**: the gate requires `¬has_exception` — a faulted store can never be eligible, yet bullet 2 pops it.
2. **`vec_inactive`** (masked-off vector flows): VectorLSQ §3.3 #3 emits *no* STA bundle and StoreUnit §3.5 #2 delivers *no* STD for them, so `addrValid`/`dataValid` never become true ⇒ `allValid` never true ⇒ `committed` never set (§3.4 requires `allValid`) ⇒ never eligible ⇒ never popped. Masked-off slots permanently consume PSQ physical slots.
3. **`barrier`** (ADR 0041 placeholders): StoreUnit §3.1 #4 issues `write_addr(barrier=True)` *only* — no STD ever arrives ⇒ `dataValid` never set ⇒ `allValid`/`committed` never true ⇒ the "no-op pop once committed" rule can never fire. Every barrier eventually head-of-line blocks the drain (and `physical_free` never returns).

Compounding it, §3.1 says `write_addr` "sets `ctrl.addrValid`" while §3.6 says a barrier is "born `addrValid=False`" and holds the addr-ready frontier until `non_spec_release` — as written, the §3.1 sentence would make barriers frontier-transparent immediately, breaking the ADR-0041 hold semantics. **Fix direction:** define eligibility disjunctively, e.g. `eligible = allocated ∧ ( (normal/SC: allValid ∧ gate) ∨ (has_exception ∧ retired) ∨ vec_inactive ∨ (barrier ∧ retired) )`, state that `write_addr(barrier=True)` does **not** set `addrValid`, and give the commit scan an explicit rule for placeholder/exception slots (they must become `committed` on retirement without `allValid`). This is the single most important fix in the set.

**H2. SEGMENT flow-count formula violates the MaxFlowNum ceiling and the one-register-per-uop writeback contract.**
[LSQv2_VectorLSQ_SubBlock_Spec.md](../block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md) §2 gives `flowNum(SEGMENT(nf)) = (nf+1) × (VLEN/EEW)` **per uop**, and §3.4 enumerates all `(field, elem)` pairs of the whole segment under one base. This contradicts, in one place:

- **Block §2.1/§2.6 + VLQ §3.1 assert #4**: `num_ls_elem ∈ [1, MaxFlowNum]` with `MaxFlowNum = VLEN/8`. Legal RVV configurations exceed it (VLEN=128: EEW=8, nf=1 → 32 > 16; EEW=32, nf=7 → 32 > 16). A legal instruction would trip a hard raise at accept.
- **E4b + MergeBuffer §2**: `create_vec_load` writes ONE VLEN-bit register; the MB slot holds `data_bytes[VLENB]` and `elem_valid[MaxFlowNum]`. A segment instruction writes `(nf+1)` registers — one uop cannot be one whole-register writeback unless uops are split per destination register.
- **Plan-set §0.5.3**: decode splits segment instructions **× (nf+1)** into VLEN-sized uops — i.e. the `(nf+1)` factor is absorbed *before* the LSQ, and per-uop flows are `VLEN/EEW ≤ MaxFlowNum`. The spec as written silently contradicts the plan's decomposition (authority order requires the deviation be recorded in plan-set §7 first — it is not).
- **Block §3.5(a)**: the hand-off contract does not define how a segment uop derives its field index / per-uop base offset (e.g. `f = uopIdx mod (nf+1)`), which the corrected per-uop model requires.

**Fix direction:** per-uop `flowNum = VLEN/EEW` for segment uops; field index derived from `uopIdx`; address `base + (e×(nf+1)+f)×(EEW/8)` with the uop's `f` fixed; `elem_idx_inside_vd = e×(EEW/8)`; amend Block §3.5(a) with the field-index derivation and per-uop `vl`/`vstart` slicing (see M4). `test_mode_segment.py` as currently specified ("flowNum `(nf+1)·(VLEN/EEW)`") would encode the contradiction.

**H3. The MDP `sq_idx` chain conflates VSQ-virtual and PSQ-physical pointer spaces.**
VSQ §1.1 defines the caller-visible `sq_idx` as the **virtual** position; StoreSetCL is re-keyed to `sq_idx` (§0/§7) and its `check_inst` returns `producer_sq_idx`, which becomes `ss_dep.sq_idx` on the load uop. But the consumers compare it against **PSQ physical** quantities: LoadUnit §3.3 `is_after(st_addr_ready_ptr, ss_dep.sq_idx) ∨ st_addr_ready_vec[ss_dep.sq_idx]`, and LRQ §3.2 `C_MA` wake `is_after(st_addr_ready_ptr, block_ref)`. The spaces diverge as soon as any `req_num > 1` virtual entry (any vector store) is allocated — physical positions run ahead of virtual ones. No spec states which space StoreSet's tables, the LFST, `mdp_wakeup`, or the parent's W13-row-8 squash boundary ("the boundary sq_idx") live in, nor any conversion. The strict-mode path is well-typed (it uses the load's own `sq_snap`, physical — RAW §1.1 ✓), which makes the non-strict path's type error clearly visible. **Fix direction:** pin StoreSet's key space to the PSQ physical start (`phys_start`, available at dispatch from the VSQ return) and define the W13-row-8 boundary as a physical boundary (the VSQ's restored `redirect_ptr` is a natural source), or export a virtual-granular ready frontier from PSQ — but pick one and state it in Block §3/§5 and StoreSet §0.

### 2.2 MEDIUM — spec decisions needed before/during implementation

**M1. Block I4 text lacks the SC release-drain carve-out.** Block §0 I4 says "no store leaves the LSQ before commit", but PSQ §3.5 (and plan R10) rule that an SC drains at ROB-head **release** (`sc_released`), before retirement — "release ≠ commit" (v1 §1.13, kept). The machinery is coherent (a released SC at the ROB head can never be inside a cancel window), but the block-level invariant as stated is false. Add the carve-out sentence to I4 (and to the D1-R2 restatement wherever it appears).

**M2. Position-space conversions for retire/redirect boundaries are unspecified.** (a) VLQ §3.5's assertion compares `retire_pos` (instruction-granular, from the frozen `commit_loads`) against `deq_ptr` (flow-granular — one vector uop owns `num_ls_elem` entries); with per-flow entries the two counts diverge and the assertion's units are undefined. (b) `cancel_after(boundary_pos)` (parent §3.2 order 1, VLQ §3.4, VSQ §3.3) receives a boundary whose space (instruction vs flow vs uop) is never defined, and no spec says who translates an IEW/ROB redirect boundary into VLQ flow positions and VSQ uop positions (per-instruction range bookkeeping is implied but not specified). v1 could lean on 1:1 entries; v2 cannot. This is exactly the kind of gap a designer cannot fill from the documents alone.

**M3. StoreSetCL violates the single-source-of-constants rule; two constants have no value.** StoreSetCL §0 defines `SSITEntries=1024`, `LFSTEntries=64`, `storeList = SQSize-class` locally; Block §2 has **no** StoreSet parameter rows, yet StoreSet §5 refers to "the `StoreSetEnable`/`LFSTEnable` params (Block §2)" — which do not exist there. `StoreSetClearThreshold` is used four times and **never given a value anywhere**. `SQSize` is a v1 parameter name that Block §8 explicitly deletes ("v1 `LQSize/SQSize = 32` params → §2.2 structure-specific sizes"). This fails the spec-set §0 Numbers rule and its stated acceptance test ("no `LSQv2_*_SubBlock_Spec.md` contains a bare numeric capacity; grep audit clean" — the grep fails: 1024, 64, 8192). Fix: add a Block §2.7 predictor parameter table (SSIT/LFST sizes, thresholds, enable flags, `strictResetPeriod`) and reference it.

**M4. `vl`/`vstart` element indexing is undefined for multi-uop (LMUL>1) instructions.** Block §3.5(a) assertion #4 is itself confused ("`vl ≤ LMUL × VLEN/SEW` (VLMAX of the uop)" — that is the *instruction's* VLMAX). VectorLSQ §2 participation ("element indices ∈ [vstart, vl)") and MergeBuffer §3.2 assembly (`e < vstart`, `e ≥ vl`) read as uop-local element indices; for a LMUL=2 instruction with `vstart=5`, uop 2's local elements 0..3 map to global 4..7, and the local test would wrongly skip/participate. Either decode pre-slices `vl`/`vstart` per uop (then say so in §3.5(a)) or the LSQ applies `uopIdx × (VLEN/EEW)` offsetting (then say so in VectorLSQ §2 / MB §3.2). LMUL>1 is squarely in scope (plan §0.5.3), so this is not an edge case.

**M5. Indexed-mode index-operand delivery is unspecified.** VectorLSQ §3.4 says `base + index_operand[e]` where "the index vector value arrives with the uop's address operands" — but the count, width, and chunking of the index elements a uop carries are never defined. When the data EEW ≠ index width (XS handles these with extra uop splitting, plan §0.6), one uop's `VLEN/EEW` data elements need up to `MaxFlowNum × indexEEW` bits of index data — more than one register chunk. Block §3.5(a) has no index-operand field at all. `test_mode_indexed.py` cannot be authored from the current text.

**M6. TestbenchInjection §3 stub signatures contradict the block specs; E4 issue ports are not in the Block §3 contract.** (a) TI §3: `execute_vec_load(lsq_idx_start, base_vaddr, index_data, tid, ...)` vs VectorLSQ §1.1: `execute_vec_load(tid, rob_idx, old_vd)` — base/index operands are latched at `accept_vec_uop` (dispatch), not carried at issue; the stub would be built against the wrong shape. (b) Port name `execute_vec_store_addr` (parent W2, TI §3) vs `execute_vec_store` (VectorLSQ §1.1). (c) The E4 extension set never enumerates the issue-side ports `execute_vec_load`/`execute_vec_store` in Block §3 (they appear only in the parent wiring table and sub-block specs) — an external-surface completeness miss against the template checklist (#2: every boundary wire appears exactly once in §1).

**M7. Parent violation-loser disposition: §3.5 and W9 contradict each other.** Parent §3.5: "a second violation before `violation_ack` is dropped (v1 rule)"; parent W9: same-cycle RAW+RAR loser "re-asserts next cycle (sticky state, not dropped)". A held RAR loser re-asserting while the RAW winner is still sticky-unacked is simultaneously "re-asserted" and "a second violation before ack". Define the precedence (e.g. the held loser asserts as soon as the sticky register frees; the v1 drop rule applies only to *newly detected* violations while sticky).

**M8. PSQ commit scan relies on an unstated "STD is unconditionally delivered" invariant.** §3.4 asserts "a retired-but-incomplete store cannot happen" — true only if faulted stores still receive their STD (else `allValid` never true ⇒ §3.4 assert fires or the head deadlocks). Neither StoreUnit §3.2 #4 (fault path) nor PSQ states that STD delivery is independent of the STA fault outcome. State it explicitly (and add it to `test_sta_miss_fault.py` / `test_commit_scan.py`).

**M9. Stale "dependents broadcast" wording.** Parent W14 says "dependents broadcast (v1 mechanism retained, `DependentBroadcastWidth` rate limit)" while StoreSetCL §7 explicitly **retires** the v1 dependents bit-vector/`pending_producers` model in favor of `ss_dep` + `C_MA` + `mdp_wakeup`. Block §2.3's description of `DependentBroadcastWidth` ("dependents-broadcast rate limit") is likewise stale — the parameter now only bounds `mdp_wakeup` payloads. Reconcile the three texts.

**M10. LoadUnit §0 adjudication note is stale about Block §6.** The note says the s2-query/s3-response adjudication "supersedes the looser wording of spec-set card 9 **and Block §6's scalar-load walk** (editorial alignment is a cutover-gate item)". Block §6.1 *as delivered* already matches the adjudication (query bundle at s2, responses at s3, probe decision at s1); only spec-set card 9 has the stale "s1 … + forward query" wording. Tighten the note so a reader does not conclude Block §6 is wrong.

**M11. Frozen-v1 surface is not fully self-contained after cutover.** Block §3.1 gives condensed signatures; the full `lsq_execute_resp` bundle field lists (`create_load`/store/AMO/SC variants), `FaultInfo` fields (ADR 0039), and several exact port semantics live only in v1 documents that Block §8 deletes at cutover. The set's own claim ("a reader needs no v1 spec") then fails for those surfaces. Add a Block §3 annex restating the frozen signatures in full, or exempt the v1 interface chapter from deletion.

**M12. LoadUnit instantiation model for vector flows is ambiguous, and LRQ's enqueue bound depends on it.** LoadUnit §1 says "`LoadPorts` independent scalar instances **plus** the vector-flow path (`VLoadPorts`...)" — but the s0 arbitration table (§1.0) has vector flows as priority-3 *sources competing for the same instances*, and `vec_flow` is bounded "1 call / instance". If vector flows share the `LoadPorts` instances, per-cycle s3 outcomes ≤ `LoadPorts` and LRQ's `enqueue` bound (`≤ LoadPorts`) holds — but then `VLoadPorts` is a dispatch-admission rate, not pipeline hardware. If they have dedicated instances, concurrent scalar+vector replays can reach `LoadPorts + VLoadPorts` and the LRQ bound undercounts. Related: VectorLSQ §1.1 `accept_vec_uop` bound "`≤ VLoadPorts`+1 / cycle" — the "+1" is unexplained (presumably `VStoreAddrPorts`).

**M13. The DTLBProbeCL memoryType addendum — a planned deliverable of the set — does not exist.** Verified: `DTLBProbeCL_SubBlock_Spec.md` contains zero occurrences of `memory_type`/`memoryType`/`LSQv2`. Spec-set §1 and §6 ("keep + amend": E2 field + skip mechanics + classification per Block §5) and Block §5.3 assign that addendum to the v1 DTLB spec. Without it, the E2 producer side (the 3-way translate result encoding with `memory_type`, the probe mechanics, and the skip hook) has no normative home — Block §3.3 defines the field and TI §4 #3 covers the TB responder, but the probe plumbing itself is described only by the un-amended v1 spec. Blocks Batch MEM authoring. Write the addendum (it does not need the `LSQv2_` prefix, per the S3 ruling).

### 2.3 LOW — editorial / hygiene (fix in the cutover-gate editorial pass)

- **L1.** Inventory numbering mismatch: spec-set §1 has #9=LoadUnit, #10=VSQ, #11=PSQ; Block §4 maps #9=VSQ, #10=PSQ, #11=LoadUnit. Cosmetic (cross-refs are file+§ based) but the set's own index disagrees with itself.
- **L2.** RAW §1 lacks the template's explicit "CallerIfcCL Outputs" heading (uses "Outputs (registered; parent W7 consumes)"); most specs use one consolidated latency-rationale paragraph instead of the template's per-interface callouts — spirit satisfied, letter not.
- **L3.** RAW §1.1 `store_addr_writeback` payload field `sq_alloc` is never consumed (age comparison is by `rob_idx`) — define or delete.
- **L4.** Block §2.6 `VLQSize ≥ MaxFlowNum` rationale ("a maximal uop must fit without wrapping the reservation window") contradicts VLQ §3.1 #2 (physical wrap is *legal*, extended-arithmetic handled, and tested across the seam). The constraint is harmless; the stated reason is wrong.
- **L5.** PSQ §2 `size` field note is garbled ("≤ 16 B slot data width `VLENB`… store flows are ≤ `ElemDataW`/8"); `st_addr_ready_vec`/`st_data_ready_vec` (LoadUnit §1.3, LRQ §1.2) are not the names PSQ §1.2 exports (frontiers + `slot_ctrl(phys_idx)` reads) — align names.
- **L6.** TI §4 #5 reads as if NC loads inherently replay ("NC/MMIO loads replay through the LRQ — the responder observes the SAME access re-issued after a replay cycle"). In v2, NC loads complete via the normal PA path and replay only on ordinary causes; reword to "when an NC load does replay, its re-issue is visible at the responder".
- **L7.** The spec-set §2 obligation to carry the verbatim I11 no-Uncache sentence in every memory-touching spec's §5 is met in substance everywhere but verbatim nowhere (paraphrases vary). Acceptable; note for the grep-based checks.
- **L8.** Parent §2's state table lacks the "committed redirect register" that LoadUnit §1.1 / StoreUnit §1.1 kill filters read every pass (owner/producer unspecified); and parent §3.2 order 3 describes a direct PSQ clear while VSQ §3.3 steps 3–4 route the same clean through `redirect_ptr` → PSQ `redirect_clean` — two descriptions of one event; keep VSQ's as authoritative.
- **L9.** Unrecorded plan deviation: plan §0.7 (V15) says the mask "must be carried on the LQ entry and in `vecReplay`"; v2 carries it on the flow/uop record + `vecReplay` only (VLQ §2 has no mask field). Functionally equivalent, but the authority order requires deviations to be recorded in plan-set §7 first.
- **L10.** Block §1 out-of-scope row points to "§3 of the LRQ spec" for the cause set; it lives in LRQ §0/§3.2.
- **L11.** The spec-set §0 Numbers rule ("every capacity/width/**latency** constant must be referenced to Block §2") is over-broad as written: behavioral latencies (`num_w_delay` 1/2, RAW P0–P3, RAR 2-cycle detect, recovery 3/4 cycles) are XS-algorithm constants that sensibly live in their owning specs. Narrow the rule to *configuration* constants, or add a Block §2.7 behavioral-latency table. (M3 is the case that actually matters.)
- **L12.** No `pymtl3/o3-block-tests/LSQv2_*/` directories exist yet — consistent with plan R10 ("Next: Batch-1 block tests"), but per I8's strict letter a spec without red tests is "drafted, not authored". The §6 tables are the red-test backlog; nothing is missing from the plan's own sequencing.

---

## 3. Review by question

### 3.1 Are the specs consistent?

**Mostly, with three genuine contradictions (H1–H3) and several stale phrases.** What works remarkably well: every cross-spec edge is double-declared (parent wiring table W1–W17 ↔ each child's §1 "Caller" column) and the two declarations agree on payload, bound, and timing for all but the cases listed above; the RAR/RAW/PSQ registered-response timings line up with LoadUnit's s2→s3 pairing; the VLQ/VSQ/PSQ recovery timelines (3/4 cycles) agree across four documents; the memoryType slice table (Block §5.3) successfully prevents encoding restatement (verified: no sub-block restates the 5-value encoding); the LRQ cause set consistently covers every producer's Nack/wake need (C_RAR from RAR §3.5, C_SMF from PSQ §3.3 — the LRQ spec explicitly documents extending spec-set card 8's list, which is the right way to deviate). The `vec_replay` identity is specified identically in all four places that touch it. The failures are concentrated where two specs *compose* rather than *reference*: the PSQ drain gate (H1), the vector segment geometry (H2), and the StoreSet key space (H3) — precisely the seams that individual-spec review would miss.

### 3.2 Are they concise and logical?

**Yes — the set is denser than v1 by design and better organized.** Every spec opens with a role paragraph ending in a one-sentence summary; §0 lists only inherited decisions with no re-litigation; per-cycle call bounds appear on every port; multi-cycle behaviors get explicit intra-pass orderings with the same-cycle hazards they close named one by one (e.g. VLQ §4.1's five-hazard list, RAW §4's matched-delay argument, RAR §4's visibility matrix — these three are exemplary normative timing specs). The "one sentence:" device, the deliberate redundancy of the memoryType slices, and the named-semantics traps (VLQ's "`committed` ≠ ROB commit") all aid logic-tracking. Weak spots: a few normative essays run long (RAW §3.1 #3, LRQ §3.6) but are argument-bearing, not padding; PSQ §3.5 packs the gate, three pop classes, and the release-vs-commit rule into one paragraph — which is arguably where H1 hid.

### 3.3 Are they self-contained for designers?

**Strong inside the set, weaker at the edges.** A designer can implement VLQ/RAR/RAW/LRQ/LQSupport/StoreUnit/StoreSet from their specs + Block §2/§3/§5 without opening v1 or XiangShan — verified for the mechanisms reviewed. The gaps are all boundary gaps: the frozen-v1 bundle/FaultInfo definitions (M11), the DTLB producer side (M13), the position-space conversions (M2), the multi-uop `vl`/`vstart` slicing (M4), the indexed index-operand format (M5), and the TI stub signatures (M6). Notably, every one of these sits on a "who converts / who carries" seam between two owners — the set's file+§ cross-reference discipline makes the gaps *findable*, which is why this review could enumerate them.

### 3.4 Are they feasible for hardware implementation?

**Broadly yes, and the CL-vs-HW divergences are consistently disclosed.** Widths are symbolic throughout; per-cycle work is bounded (one call/port/cycle, payload-bounded multi-entry); the FreeList/CAM write-delay models preserve the *behavioral* hardware timing (the RAW matched-delay argument correctly pins `num_w_delay=2` and the P0–P3 pipeline as a normative pair); recovery latencies match XS (3/4 cycles); non-power-of-two queue sizes are handled by extended monotone counters with modular wrap. Documented CL simplifications a hardware implementer must reverse: unbounded single-pass walks (VLQ dequeue, PSQ frontiers — XS caps at 4–8/cycle; cycle-parity impact flagged in VLQ §5), single-pass oldest-wins scans replacing XS's age matrices (RAW §5), no CAM banking (LQSupport §5 — match semantics preserved), `flushed_rob_idx_set` payloads (a CL convenience; hardware would use boundary compares), and polling-based LRQ wakes replacing event scoreboards (LRQ §5 — argued spurious-benign). These are all reasonable for a CL model *and* honestly labeled. The genuine feasibility failures are H1 (the drain gate as written cannot be implemented without deadlock) and H2 (the segment formula cannot be implemented at all within `MaxFlowNum`).

### 3.5 Do they follow the original plans?

**Yes, with two unrecorded deviations and one missing companion deliverable.**

- **S3 consolidation rulings — all honored:** top-level spec is `LSQv2_Block_Spec.md`; config folded to §2, interface contract (incl. E4a) to §3, memoryType a functionality at §5 + slices; no standalone classifier or VectorUopHandoff or Uncache file (verified: exactly 15 files, correct names/placement); coexistence rules respected (v1 specs untouched); I11 propagated through every memory-touching spec.
- **Skeleton and cross-cutting invariants:** all 14 sub-block/injection specs carry §0–§8 in the spec-set §2 shape; §0 decision lists are complete against the plan (VLQ §0 was spot-checked against the spec-set's example list — superset); §6 names concrete test files everywhere; §7 v1-deltas name their v1 sections (new blocks correctly state "v1 has nothing"); §8 all "None". I2 is the one invariant violated in the letter (M3).
- **R1–R16/V1–V16 decisions:** D1-R2 (no preCommitPtr — VSQ §0/§5 ✓), D2-R2 (registration-based RAW ✓), V2-F1 (issued-SC forwards — PSQ §3.3 ✓), V2-F2 (endpoint at write edge — StoreUnit §0 ✓), V2-F3 (unconditional `clear_lfst` with a >0 acceptance counter ✓), V2-F4 (strict mode + decay ✓), V5/V6 (per-flow, VLEN-derived ✓ except H2), V7 (single merge buffer ✓), V8 (four modes declared ✓ but segment broken per H2), V9/V14 (stub-first hand-off ✓), V10 (V-ports ✓ but see M12), V11 (PMA injection ✓ Block §2.5 + TI §2), V12 (VStd folded, ≤64 bit/flow ✓), V13 (queue sizes verbatim + scaled-down config ✓ — arithmetic of both configs verified), V15/V16 (mask/tail/vstart/first-fault ✓ but M4).
- **R10 authoring-time rulings — all present and argued:** RAW optimistic-`datavalid` + revoke (RAW §3.1 #3, with the soundness argument), SC release≠commit (PSQ §3.5 — but see M1), park-at-s3 with the recorded `C_DM` fallback (LoadUnit §3.5), StoreSet LFST-update-point move + `clear_lfst` + strict (StoreSet §3.4/§3.5, with the 2026-08-31 evidence as acceptance target), V16 first-fault contracts `fof`/`sext`/`old_vd`/`vl_new` (MB + Block §3.5 addenda).
- **Unrecorded deviations:** L9 (mask not on the LQ entry, contra plan §0.7's consequence line) and H2 (segment per-uop decomposition, contra plan §0.5.3) — the latter is the serious one, since the authority order requires plan-set §7 recording first.
- **Missing companion:** the DTLBProbeCL addendum (M13).
- **Pending by design:** the six new ADRs (Block preamble lists them as "file at implementation"); Batch-1 tests (L12).

---

## 4. Per-spec scorecard

| # | Spec | Template/skeleton | Consistency | Self-contained | Feasibility | Plan fidelity | Notable |
|---|---|---|---|---|---|---|---|
| 1 | Block | A | B+ | B (M11) | A− | A | I4 carve-out (M1); §4 numbering (L1); strong §5 slice table |
| 2 | TestbenchInjection | A | B− (M6) | B+ | A | A | §3 stub signatures wrong vs VectorLSQ; otherwise exemplary injector contracts |
| 3 | LSQParentCL | A | B+ (M7, M9, L8) | B+ | A | A | W1–W17 table is the set's backbone; recovery FSM well argued |
| 4 | LQSupport | A | A | A | A | A | Hash/key formulas verified coherent; FL-1/FL-2 observable; cleanest spec in the set |
| 5 | VirtualLoadQueue | A | B+ (M2, L4) | A− | A | A | The commit→completion migration is well argued; named-semantics trap well placed |
| 6 | LoadQueueRAR | A | A | A | A | A | §4 visibility matrix is the best timing spec in the set; no findings beyond editorials |
| 7 | LoadQueueRAW | A | A− (L2, L3) | A | A | A | Matched-delay argument is exemplary; optimistic-datavalid ruling sound |
| 8 | LoadQueueReplay | A | B+ (M12) | A− | A | A | §3.6 liveness argument is a highlight; cause table complete |
| 9 | VirtualStoreQueue | A | A | A | A | A | Snapshot recovery O(1) design clean; I4 assert placed correctly |
| 10 | PhysicalStoreQueue | A | **C (H1, M8)** | B+ | **C** | B+ | Forwarding/V2-F1 excellent; drain gate is the set's worst defect |
| 11 | LoadUnit | A | B+ (M10) | A− | A | A | §3.4 decision table exemplary; park divergence properly recorded |
| 12 | StoreUnit | A | A− | A | A | A | V2-F2 endpoint rule clear; contributes to M8 (unspoken STD guarantee) |
| 13 | StoreSetCL | A− (M3) | B+ | B (M3) | A | A | v1-inconsistency fixes well motivated; constants are the problem |
| 14 | VectorLSQ | A | **C+ (H2)** | **C+ (M4, M5)** | **C (H2)** | B (H2) | Unit-stride/strided/indexed solid; segment model broken; `VLoadPorts+1` (M12) |
| 15 | MergeBuffer | A | A− (M4) | A− | A | A | V16 first-fault design (min-element, `vl_eff`, stale filter) is sound and complete |

---

## 5. Recommended fix order

1. **Before any Batch-1 test authoring:** H1 (PSQ §3.5 gate + barrier/`vec_inactive`/exception pop paths), H2 (segment per-uop model + Block §3.5(a) amendment), H3 (MDP pointer space) — each also requires a plan-set §7 revision-history entry per the authority order.
2. **Before the owning batch's code:** M2 (position conversions), M4 (vl/vstart slicing), M5 (index operand), M6 (TI signatures + E4 port enumeration), M8 (STD guarantee), M12 (instantiation model), M13 (DTLBProbeCL addendum — blocks Batch MEM).
3. **Text-level, batch-agnostic:** M1, M3 (add Block §2.7 predictor params + value `StoreSetClearThreshold`), M7, M9, M10, M11.
4. **Cutover-gate editorial pass:** all L items, plus the I2 grep audit re-run after M3.

---

## 6. Positive observations worth preserving

- The **§0 inherited-decisions** pattern eliminated re-litigation drift across 14 files — every R/V/D/I ruling is traceable to its consumer specs.
- The **parent wiring table + per-child caller columns** double-declaration discipline is what made this review's consistency check mechanical; the three contradictions found are the only seams where composition was not double-declared.
- **RAR §4's visibility matrix** and **RAW §4's matched-delay argument** should become the house pattern for any spec that claims two constants are "a normative pair".
- **Assumed decisions are labeled as such** (LRQ re-issue rate, `strictResetPeriod`, oldest-first flow arbitration, store-TLB-miss Nack) with reversibility notes — exactly the template's §9.2 intent, even though the section shape differs.
- The **v1-delta sections** (esp. VLQ §7's three "semantic migrations") are honest about behavior changes (e.g. RAW's +3-cycle fire vs v1 same-cycle) instead of hiding them.
- **Verification hooks are first-class**: every invariant states its runtime check; counters (`clear_lfst_fires`, `probe_skip_count`, drop counters) are named for the test suite.

---

## 7. Verdict

The LSQv2 spec set is **architecturally sound, plan-faithful, and reviewably structured — not yet implementation-ready**. Fix H1–H3 (all localized, no architectural rework implied) and close the M-list boundary gaps, and this set will be a strong basis for the TDD rebuild. Nothing found invalidates the plan-set's R1–R10 decisions themselves; every high finding is an *editorial/specification* defect in carrying those decisions into the sub-block specs, not a flaw in the decisions.

*Review method: full-text read of all 15 specs + 2 plans + template; mechanical checks (CRLF, constant grep, addendum/test existence, encoding/hash arithmetic); cross-reference verification of every parent↔child wiring edge and every inter-spec timing claim. Findings reference file + section only, per the spec-set §0 cross-reference rule.*
