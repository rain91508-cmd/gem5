# Independent Review of the LSQv2 Specification — 2026-10-19

**Report file:** `docs/reviews/review_2026-10-19-lsqv2-spec-independent-review.md`
**Review type:** Independent, re-derived from current spec text. This is a review, not a grill: no options, no rulings requested, no finding presented as a ruling.

---

## 1. Baseline

- **Baseline commit:** `ce6fd93f58` (`docs(lsq-v2): land status strikes, latency ranges (G-58 amend), test_w0; all gates PASS`).
- **Review date:** 2026-10-19.
- **File set reviewed (50 files, 28,787 lines):**
  - `docs/block_spec_cl/*.md` — 49 files, 28,385 lines. The full directory was enumerated; there are no subfolders.
  - `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` — ADR 0043, 402 lines, the governing decision record for LSQv2.
- **Method:** Six extraction passes, one per spec subset, run independently with neutral briefs (no prior findings shared between passes). Each pass re-derived findings from the current text with exact `file:line` + verbatim quotes and operative-site evidence (the formula/gate that drives behavior, not only restatements). The coordinator then deduplicated the same defect across passes into one issue, verified a sample of 8 findings directly against the spec text (see §6), and reconciled every count against the lists that produced it.
- **Coverage:** 35 files deep-read (34 spec files, 17,634 lines + ADR 0043, 402 lines = 18,036 lines). The remaining 15 spec files (10,751 lines) were mention-swept by targeted grep only (see §6 for the list and the limit this imposes). ~2,280 statements/rules checked across the deep-read set, plus 68 ADR assert predicates sampled.
- **Independence statement — files NOT read:** No file under `docs/reviews/` (any prior reviewer's report), no `docs/status.md`, no `docs/superpowers/o3_execute/CONTEXT.md`, no `MEMORY.md`, no memory file, no daily note. Every finding below is derived from the spec + ADR text alone. Where a claim would need a source outside the spec + ADR, it is marked **UNVERIFIABLE from the spec** — that itself is recorded as a self-containment finding.
- **Scope note on "the spec":** The reviewed set includes the v1 LSQ files (`LSQ_Block_Spec.md`, `LSQParentCL_SubBlock_Spec.md`, `StoreSetCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md`), the FUPool / MemDepUnit / testbench specs, and the non-LSQv2 neighbor blocks (Commit, Dispatch, IEW, IEWControl, IQ, O3 Execution, PhysRegFile, ROB, ReadOperand, Scoreboard, WriteBack). The v1 files are in scope because the LSQv2 spec's supersession claims about them are part of LSQv2's coherence. Findings about v1-internal contradictions are marked as such; they matter only insofar as the v2 spec relies on, cites, or claims to supersede them.

---

## 2. Verdict

**Consistent?** No — not yet. The spec contains 9 BLOCKER-grade contradictions in which two operative sites cannot both be implemented, plus 60 MAJOR defects in which an operative formula, gate, or producer is missing, duplicated with drift, or contradicted by a restatement. The dominant pattern is not careless writing: it is *supersession notices that outran their operative sections*. ADR 0025 (CAM elimination), ADR 0028/0033 (wakeup supersession), ADR 0012 (monolithic elimination), and the LoadUnit-owned early/NACK ruling are all stated correctly in update banners — while the operative pseudocode, filter tables, and timing chains in the same files still drive the superseded mechanisms. An implementer following the notices and an implementer following the operative sections would build different machines.

**Clear?** Partially. The spec's core mechanisms (admission credits, PSQ/ORB drain, LRQ kill filters, frontier folds, head-gated IO/dev selection) are stated precisely and are often pinned by exact formulas. But clarity breaks down at the seams: at least 46 MINOR findings are undefined terms, unresolvable cross-references ("1a's trigger (b)", "ADR §302"), parameters with no value (`iq_completion_port_width`, `VectorLsIqSize`, `StoreSetClearThreshold`), and gate conditions whose terms have no definition in the file that uses them. Struck-text tombstones are thorough but create a live/struck confusion hazard: several operative sections are readable only by skipping struck paragraphs that state the opposite rule.

**Self-contained?** No. The spec leans on documents outside the reviewed set for load-bearing claims: ADRs 0022/0025/0028/0033/0041/0042 (cited as authority, conclusions restated, rules not reproduced), gem5 C++ line numbers used as traceability evidence, and cross-file citations to sections that turn out not to carry the rule (e.g. LQCore §3.13 cited as the normative home for shift-register timing while its own header says "do not implement"). Several findings are explicitly marked UNVERIFIABLE from the spec because the only evidence offered lives in one of those outside sources. The ADR 0043 sample audit found its `asserts:` predicates 61/68 passing, but the 7 failures are mostly *form* mismatches (case, struck text, unscoped union semantics) — the gate that is supposed to verify ADR↔spec agreement cannot reliably distinguish a live rule from a struck tombstone.

**Logically coherent?** Largely, at the mechanism level — the design's invariants (credit conservation, squash ∩ canWB = ∅, one-cflow-one-entry, vacuous completion for zero-participation uops) are stated and mostly hold. But coherence fails at the system level: the spec simultaneously contains two wakeup transports for the same event (double-wake if both fire), two completion models in WriteBack (CAM vs WBInfo), two squash-boundary mechanisms (IEWControl seqnum vs Commit SRE/range), two StoreSet-training paths, and a deprecated IEWControl that is still the live producer/consumer of `iew_to_commit`/`ic_*`. The spec is a coherent design with an incoherent *recording* of it: the rulings exist, but the operative text has not been carried through.

---

## 3. Findings

Severity: **BLOCKER** = two operative sites cannot both be implemented, or an interface has no producer/consumer so the mechanism cannot be built. **MAJOR** = an operative formula/gate/producer is missing, contradicted, or drifted between copies. **MINOR** = undefined term, unresolvable reference, missing value, or wording hazard that does not by itself break an operative site. **NOTE** = informational, no defect. Finding IDs: `B-` = BLOCKER, `M-` = MAJOR, `m-` = MINOR, `n-` = NOTE. Cross-references like `(→ D-T7)` point to the duplication section.

### 3.1 BLOCKER (9)

#### B-01 — Scoreboard-ready vs PhysRegFile-value timing contradiction
- **Files:** `PhysRegFile_Block_Spec.md:373` (§6.2) vs `PhysRegFile_Block_Spec.md:383` (§6.4) + `Scoreboard_Block_Spec.md:23`.
- **Quotes.** §6.2: "The Scoreboard `setReg` and the PhysRegFile `writeReg` are invoked in the same cycle (N) by Writeback. Both take effect at the N→N+1 boundary — the Scoreboard bit flips to ready and the SRAM commits the value simultaneously, so a dependent [reads the value]." §6.4: "ADR 0033 §10 moves `sb_setReg` (Scoreboard ready-bit) to FU/LSQ, fired at the completion cycle N. But WriteBack's `rf_write` (PhysRegFile value write) **stays with WriteBack** and commits at N+1."
- **Analysis:** §6.2 states a no-bypass invariant (ready-bit + value commit together). §6.4 states the split ADR 0033 model (ready at N, value visible N+2). A consumer issuing at N+1 reads stale unless it uses `bypass_query` — but `bypass_query` is not defined in the set. The two sections describe different machines; the §6.2 invariant is false under the §6.4 model. **Operative site:** the §6.2 invariant vs the §6.4 hazard. Verified by coordinator sample V1.

#### B-02 — `iew_to_commit` cannot carry what Commit's SRE guard hard-errors on
- **Files:** `Commit_Block_Spec.md:40` (§1.1), `:393` (§3.7) vs `IEWControl_Block_Spec.md:35–40` (§1.1), `:214` (§2.5).
- **Quotes.** Commit §1.1: missing `sre_id` = hard error. Commit §3.7: `sre_id` is derived from `ic_mispredict_inst` or `ic_squash_sre_id`. IEWControl `iew_to_commit` table + `pending_ic_squash` carry no `rob_idx`/`sre_id`.
- **Analysis:** The producer bundle lacks the fields the consumer's guard requires; the violation candidate (§3.1) is reconstructed from seqnum+PC only. Either the bundle must gain `rob_idx`/`sre_id`, or the guard must be restated in terms of what the bundle actually carries. **Operative site:** Commit §3.7 SRE guard vs IEWControl §1.1 bundle definition.

#### B-03 — IEWControl consumes a signal Commit never produces
- **Files:** `IEWControl_Block_Spec.md:49` (§1.2), `:321` (§3.3) vs `Commit_Block_Spec.md` §1.6.
- **Quotes.** IEWControl consumes `bc_iew_squash_seqnum`. Commit §1.6 produces `bc_squash_boundary`, `vsq_snap`/`lq_snap` — no `bc_iew_squash_seqnum`.
- **Analysis:** A live consumer input has no producer in the set. **Operative site:** IEWControl §3.3 squash handling. Related to M-04 (two squash-boundary mechanisms) but distinct: this is a missing producer, that is a mechanism mismatch.

#### B-04 — DTLBProbe cannot route `dtlb_resp`/probe responses to the right cflow
- **Files:** `DTLBProbeCL_SubBlock_Spec.md:69` (`dtlb_resp`), `:75`/`:82` (probe req/resp), `:22` (tables).
- **Quotes.** `dtlb_resp`: "`tag: int, paddr: int, fault: FaultInfo, miss: bool`". Tables keyed `(is_sq, tlb_hint)`.
- **Analysis:** Responses carry tag only, but the tables are keyed by `(is_sq, tlb_hint)`. The tag is `[is_sq][is_frag1][idx]` with `idx = lq_idx` (load), which cannot name one cflow — all cflows of one vector uop share `lq_idx` — and `lq_idx ≠ tlb_hint` (`tlb_hint = lrq_idx`). No `lq_idx → lrq_idx` map exists in the load-path files. A response cannot be routed to its requesting cflow. **Operative site:** §3.2 `dtlb_resp` handler + §3.3 probe-response handler. Verified by coordinator sample V3 (core claim: tag-only response vs hint-keyed tables).

#### B-05 — Stale re-translation overwrites an in-flight entry under the same hint
- **Files:** `DTLBProbeCL_SubBlock_Spec.md` §3.1 (save) + §1.6 (echo).
- **Quotes.** §3.1 save is an unconditional overwrite with no duplicate-in-flight assert.
- **Analysis:** A second `translate_req` under the same `(is_sq, tlb_hint)` overwrites `epoch`; the first response then echoes the new era, and the consumer accepts a pre-invalidation result as fresh. **Operative site:** §3.1 save + §1.6 echo. Owed: a duplicate-in-flight rule or an epoch check that distinguishes the two translations.

#### B-06 — FUPool defines no `fu_real_complete` / `fu_early_complete` / `fu_nack` / `sb_setReg` producer
- **Files:** `FUPool_Block_Spec.md:77` (`fu_complete_valid`) + §3.4 vs §1.2, §1.9.
- **Quotes.** Only outputs defined: "`fu_complete` → WriteBack (§1.2)", "`fu_or_lsq_done_idx` → IQ (§1.9, itself marked eliminated)".
- **Analysis:** No port, payload, timing, or firing rule for any ADR 0033 direct signal. A non-LDA FU has no specified path to IQ deallocation or Scoreboard set. **Operative site:** §3.4 — the only operative completion gate is `fu_complete_valid` to WriteBack. Owed: FUPool-side definitions + whether FUPool ever emits early/NACK. Verified by coordinator sample V5: the only 3 `fu_real_complete` mentions in the file are inside supersession-update banners, not operative definitions.

#### B-07 — MDU `issue` vs StoreSet `issue_store` do opposite things to LFST on the same event
- **Files:** `MemDepUnit_Block_Spec.md:314–322` vs `StoreSetCL_SubBlock_Spec.md:102` (v1 pair).
- **Quotes.** MDU: invalidates the LFST entry pointing at that store. StoreSetCL: "writes `LFST[ssid] ← seqnum`."
- **Analysis:** Two v1 files assign opposite predictor semantics to the same event. This is a v1-internal contradiction; it matters because the LSQv2 StoreSet spec replaces both with dispatch-time `alloc_store` without stating which v1 semantic (if either) the replacement preserves. **Operative site:** MDU §2.4 vs StoreSetCL §3.1.

#### B-08 — Three mutually incompatible DTLB/D-Cache tag encodings in the v1 set
- **Files:** `SQStoreCL_SubBlock_Spec.md:98` vs `LSQ_Block_Spec.md:157` vs `SQStoreCL_SubBlock_Spec.md` §3.10 (v1 set).
- **Quotes.** `LQSize + sq_idx` vs ADR 0022 bit-field `(1<<(N+1))|idx` vs `idx+LQSize+(LQSize+SQSize)`.
- **Analysis:** Three tag encodings for the same wire, mutually incompatible. V1-internal; recorded because the LSQv2 DTLB spec redefines the tag scheme without explicitly superseding these three. **Operative site:** the three tag-construction sites.

#### B-09 — WriteBack holds two mutually exclusive models: ADR 0025 eliminates the in-flight CAM, but §§3.1–3.6, 3.8, 4.2 still operate it
- **Files:** `WriteBack_Block_Spec.md:82`, `:244`, `:308` (elimination notices) vs `:386`, §3.1–§3.2, `:684`, §3.8, §4.2 (operative).
- **Quotes.** :244: "This entire subsection is **eliminated**. … the in-flight tracking CAM described here is **eliminated** … `ro_inst_executed` (§1.4) is eliminated — completion arrival IS the executed signal." Operative §3.1: "`entry = inflight_table.CAM(seqnum)`". §3.6: "Allocate entry | `ro_inst_issued` … `pinned_writes_remaining=initial_pinned`, `op_latency=ro_inst_issued_op_latency`".
- **Analysis:** §1.3/§2.1/§2.3 carry the ADR 0025 elimination notices, but the operative sections were never rewritten to the counter+WBInfo model. An implementer cannot build both: either a CAM keyed by seqnum with `dest_phys_reg`/`pinned_writes_remaining`/`op_latency` fields, or a per-thread counter plus WBInfo bundles. ReadOperand §1.5 agrees with the ADR 0025 model, so WB §§3.x contradict both its own §§1.3/2.1/2.3 and ReadOperand. **Operative site:** §3.1 CAM lookup, §3.2 Phase C reads, §3.6 allocation, §3.8 drain condition (`inflight_table.empty(tid)`), §4.2. Owed: a ruling stating which model is normative + rewrite of the losing sections. Verified by coordinator sample V2.

### 3.2 MAJOR (60)

**Commit / dispatch / neighbors (M-01 – M-19)**

#### M-01 — Commit thread selection latched vs mid-loop backfill advance
- **Files:** `Commit_Block_Spec.md:276` (§3.2) vs `:249`/`:251` (§2.4). §3.2 latches thread selection; §2.4 advances backfill mid-loop. The two orderings can pick different threads for the same commit slot. **Operative site:** §3.2 vs §2.4.

#### M-02 — `commitWidth` 8 vs structurally 1
- **Files:** `Commit_Block_Spec.md:650` (§7: `commitWidth` 8) vs `:251` (§2.4: structurally 1). The parameter and the structure disagree on how many instructions commit per cycle. **Operative site:** §2.4 loop bound.

#### M-03 — Non-spec/fault guard in four drifting forms
- **Files:** `Commit_Block_Spec.md:301`, `:326`, `:338`, `:357` — three distinct formulas across four copies. (→ D-T1, DRIFT.)

#### M-04 — Squash invalidation: seqnum `>` (IEWControl) vs SRE/range `≥` vs `>` (Commit)
- **Files:** `IEWControl_Block_Spec.md` §3.3 vs `Commit_Block_Spec.md` §3.7. IEWControl never mentions `vsq_snap`/`lq_snap`/`ic_include_squash_inst`. Two squash-boundary mechanisms coexist; see functionality merge R-F1. (→ D-T2.)

#### M-05 — StoreSet violation forward superseded in one place, operative in two
- **Files:** `Commit_Block_Spec.md:124` (§1.6b: superseded) vs `:258` (§3.1), `:638` (§5.2: operative). Double training path; see merge R-F2. (→ D-T6.)

#### M-06 — Dispatch atomicity: combined `lsq_insert_full` vs per-queue `lsq_lq_full`/`lsq_sq_full`
- **Files:** `Dispatch_Block_Spec.md:161` (§3.1) vs `:203–204`. The combined-full test and the per-queue tests admit different instruction mixes under partial fullness. (→ D-T16.)

#### M-07 — Dispatch IQ insert: batched call vs per-slot `.insert` pseudocode
- **Files:** `Dispatch_Block_Spec.md:46` (§1.2: batched call) vs `:220` (§3.1: per-slot `.insert`). The batching boundary (one call vs N calls) is unspecified at the operative site.

#### M-08 — NOP path: IQ insert (O3) vs IQ bypass (Dispatch)
- **Files:** `O3_Execution_Spec.md:234` (§3.1: NOP path IQ insert) vs `Dispatch_Block_Spec.md:171`, `:188–191` (IQ bypass). A NOP either occupies an IQ slot or it does not. (→ D-T22.)

#### M-09 — `setReg` caller named as Writeback in normative tables, FU/LSQ under ADR 0033
- **Files:** `O3_Execution_Spec.md:215` (§2.7), `:83` (§1.3), `:357` (§3.4); `Scoreboard_Block_Spec.md:20` (§1.1); `PhysRegFile_Block_Spec.md:308` (§5.3) — all name Writeback — vs ADR 0033 (FU/LSQ at N). Companion to B-01: the tables were never updated to the split model. **Operative site:** the normative caller tables.

#### M-10 — Scoreboard same-cycle bypass priority contradicts commit priority
- **Files:** `Scoreboard_Block_Spec.md:151` (§3.4 `getReg`) vs `:172–174` (§3.5 `up_commit`). `getReg`'s bypass priority and `up_commit`'s commit priority order the same-cycle set vs commit differently. (→ D-T18.)

#### M-11 — Commit interrupt guard references undefined `iq_empty` / `lsq_empty` / `rename_skid_empty`
- **Files:** `Commit_Block_Spec.md:534` (§3.11) vs §1.2 (no such inputs declared). The guard's inputs have no producer or definition. **Operative site:** §3.11 interrupt guard.

#### M-12 — IEWControl non-spec forward uses `!= 0` as the valid test for seqNum
- **Files:** `IEWControl_Block_Spec.md:456` (§3.8). No sentinel is defined for seqNum, so `!= 0` as a validity test is unfounded. **Operative site:** §3.8 forward.

#### M-13 — Trap-entry destination commit (G-49) has no operative step
- **Files:** `Commit_Block_Spec.md:367` (§3.6: G-49) vs `:357–376` (fault sequence: no step commits the trap-entry destination). The ruled outcome has no mechanism. **Operative site:** §3.6 fault sequence.

#### M-14 — FIP drain reservation can exceed `N_free`; `RmapSquashWidth` undefined
- **Files:** `Commit_Block_Spec.md:510` (§3.10) vs `:21–23` (§1.1), §7. The reservation formula is unbounded by the free count it draws from, and its width parameter has no value. **Operative site:** §3.10 reservation.

#### M-15 — Commit squash-range read uses undeclared `rob_entry(anchor)`; `VSQSize`/`VLQSize` undefined
- **Files:** `Commit_Block_Spec.md:408–409` (§3.7) vs §1.2 (no `rob_entry` declared). `VSQSize`/`VLQSize` are used but never valued in the set. **Operative site:** §3.7 range read.

#### M-16 — Scoreboard pending-slot indices not derivable from declared arguments
- **Files:** `Scoreboard_Block_Spec.md` §3.1–§3.3. The slot formulas need `(i,d)` / `wb_slot` / `sq_slot`, but the methods take only `phys_reg`. The indices cannot be computed from the declared interface. **Operative site:** §3.1–§3.3 slot formulas.

#### M-17 — IQ shadow-scoreboard combination rule missing
- **Files:** `O3_Execution_Spec.md:132` (§2.2), `:216` (§2.7). No formula combines `readySrcIdx[]` + shadow scoreboard into a select decision. **Operative site:** §2.2/§2.7 select logic.

#### M-18 — Dispatch LSQ insert payload omits `dispatch_slot` / `alloc_no` / `rob_idx` its own note requires; no `tid` on inserts
- **Files:** `Dispatch_Block_Spec.md:54–57` (§1.3: note requires the fields) vs `:67` (payload omits them). The payload does not carry what the file's own note says the consumer needs. **Operative site:** §1.3 insert payload.

#### M-19 — IEWControl marked DEPRECATED / "Do NOT use" yet is the live producer/consumer in this set
- **Files:** `IEWControl_Block_Spec.md:14` (ADR 0032 deprecation) vs Dispatch (consumes `ic_squash`/`ic_drain`) and Commit (consumes `iew_to_commit`).
- **Quote.** :14: "**DEPRECATED by ADR o3_execute 0032 (2026-07-23).** IEWControl is merged into IEWCL. This spec is retained only for historical reference. Do NOT use as a design reference for new code."
- **Analysis:** The deprecated file is the only producer/consumer definition for signals the live blocks depend on. Either IEW's spec must carry the live `iew_to_commit`/`ic_*` definitions, or the deprecation must be scoped to exclude them. As written, the live interface has no live home. Verified by coordinator sample V8.

**Load path (M-20 – M-29)**

#### M-20 — RAW oldest-select uses `rob_idx` as primary key, contradicting "tie-break, not age key"
- **Files:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md:116` (§3.3 P1: `rob_idx` primary) vs `:39`, `:78`, test `:161` ("tie-break, not age key"). **Operative site:** RAW §3.3 P1.

#### M-21 — Scalar L1→L2 can fire two `fu_early_complete` for one cflow but only one `fu_real_complete`
- **Files:** `LSQv2_LoadUnit_SubBlock_Spec.md:201` (L2 pop → early, no first-pop-only guard) vs §3.8 ("ONE real per early" + single s3 fire). The vector path has an explicit at-most-ONE rule; the scalar path has none. **Operative site:** LoadUnit §3.8 / L2 pop path.

#### M-22 — Vector `expected_data` has no producer/formula
- **Files:** `LSQv2_LoadUnit_SubBlock_Spec.md:201` (depth `(predicted_fill + 1) − WAKE_LEAD − now`; no formula, writer, or increase event). **TBD/owed:** the producer and update events for `expected_data`. **Operative site:** §3.8 shift-register push.

#### M-23 — First-pass IO/device loads bypass the LRQ head-gate
- **Files:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.3 (gate covers re-issue selection only) vs `LSQv2_LoadUnit_SubBlock_Spec.md` §3.3 #3 (NC pass issues immediately), §1.0 (no head-gate source).
- **Analysis:** The head-gate (G-44, corrected form) applies at LRQ selection, but a first-pass IO/device load is born in LoadUnit and never goes through selection. The corrected G-44 rule is unenforced on the first pass. Companion to M-57 (ADR G-44 asserts stale) — different defect: this is the missing first-pass gate, that is the stale assert text.

#### M-24 — LoadUnit row 3 can revoke a RAR registration whose `alloc_id` does not exist yet
- **Files:** `LSQv2_LoadUnit_SubBlock_Spec.md` §3.4: row 3 (replay) outranks row 5b (hold for RAR slot); staged query has no `alloc_id` yet. No revoke-before-alloc rule. **Operative site:** §3.4 row ordering.

#### M-25 — s2 fan-in unspecified
- **Files:** RAR/RAW allow 1 call/cycle total; LoadUnit has `LoadPorts` instances. The generation edge has an explicit assembler (LoadUnit §3.1a #3); the s2 query bundle has none. **Operative site:** LoadUnit §3.1a / s2 fan-in.

#### M-26 — RAW `p0` staging claims "never dropped" but has no full case; store-side producers have no backpressure
- **Files:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md` (no full case for `p0`) vs StoreUnit/PSQ (no backpressure). RAR's gap is closed by LoadUnit s3 park; RAW's producers are not LoadUnit, so the gap is open. **Operative site:** RAW `p0` staging.

#### M-27 — LQCore "do not implement" yet LoadUnit cites it as normative home for live timing/ranges
- **Files:** `LSQv2_LQCoreCL_SubBlock_Spec.md:3` ("do not implement" — historical record only) vs `LSQv2_LoadUnit_SubBlock_Spec.md:201` (→ LQCoreCL §3.13 for shift-register timing/ranges).
- **Analysis:** The live home should be LoadUnit §3.8 alone. A cited-as-normative section that says "do not implement" cannot carry live timing. **Operative site:** LoadUnit §3.8 citation.

#### M-28 — LoadUnit ordering gate omits `sq_empty` / `mdp_wakeup` disjuncts LRQ wake includes
- **Files:** `LSQv2_LoadUnit_SubBlock_Spec.md` §3.3 (frontier-only) vs `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.2 (`∨ sq_empty`, `∨ mdp_wakeup-hit ∨ sq_empty`). The two gates admit different pass sets. **Operative site:** LoadUnit §3.3 vs LRQ §3.2.

#### M-29 — NACK timing assumes s3 of a miss lands exactly at `E + ISS_LAT`
- **Files:** `LSQv2_LoadUnit_SubBlock_Spec.md:202`. No link between shift-register pop and pipeline stage is established; parked pass re-executes s2 only, s3 recurs. **Operative site:** §3.8 NACK timing.

**FUPool / v1 / SQStore / testbench (M-30 – M-44)**

#### M-30 — Three live wakeup paths for the same event
- **Files:** `FUPool_Block_Spec.md` §1.2, §1.9, §5.1 (`wb_wake_seqnum`), §1.2 (`wb_wake_destreg`), §1.2 banner (`fu_real_complete`).
- **Quotes.** §1.2 banner says `wb_wake_seqnum` is "superseded twice", yet §1.9/§5.1/§9 restate it as live; §5.1 ends with "`signal IQ (wb_wake_seqnum)`"; no step fires `fu_real_complete`/`sb_setReg`.
- **Analysis:** Companion to M-51 (WriteBack still drives the old path): FUPool's operative text drives the superseded path and never fires the direct signals. **Operative site:** §5.1 completion path.

#### M-31 — `fu_complete` width self-contradictory
- **Files:** `FUPool_Block_Spec.md:77` (scalar `fu_complete_valid`, 1 bit) + scalar `seqnum` vs `:79–88` (`[WritebackWidth]`-arrayed metadata) vs `:91` (`CompletionWidth = Min(IssueWidth, NumFUs)`); `WritebackWidth` never valued or related to `CompletionWidth`; §3.4 operative per-FU valid matches neither. **Operative site:** §3.4.

#### M-32 — Divide-by-zero correction vs uncorrected operative copies
- **Files:** `FUPool_Block_Spec.md:274` (clarification: non-trapping) vs `:84` (table), `:328` (`completionFaultDetect` still lists div-by-zero). (→ D-E10, DRIFT.)

#### M-33 — Same-cycle issue+squash: suppression promised, escape specified
- **Files:** `FUPool_Block_Spec.md` §4.5 (suppression promised) vs §4.6:809 (same-edge allocation reads old `completionSeqNum`, runs to completion). Only an asserted "design contract" (issue+squash cannot coincide) prevents the escape; no mechanism derives it. **Operative site:** §4.6.

#### M-34 — Violation training merge rule present in MDU, absent in StoreSetCL
- **Files:** `MemDepUnit_Block_Spec.md:345`, `:359` (higher→lower, partial, orphans persist) vs `StoreSetCL_SubBlock_Spec.md:93` ("assign/lookup shared SSID" — no merge rule). Two v1 predictor files disagree on what training does to an existing entry.

#### M-35 — Clear-counter trigger / parameter / value all differ
- **Files:** MDU §2.9: every `insertStore` (dispatch) + `store_set_clear_period` = 250000 (`:620`) vs StoreSetCL §2: stores issued + §3.2: every violation + `StoreSetClearThreshold` (no value). Three-way disagreement on the same counter.

#### M-36 — SSIT indexing: tagged set-associative vs untagged hash
- **Files:** MDU §2.1 (`set_index`/`tag`, mismatch = no-SSID) vs StoreSetCL §3.1 (`hash(pc) & (SSITEntries-1)`, hash undefined, aliasing collides silently). Same predictor, incompatible indexing.

#### M-37 — v1 `fu_or_lsq_done_idx` at every completion NOT clearly superseded in text
- **Files:** `LSQ_Block_Spec.md:233`, `:522` (v1 pseudocode still calls it) vs `LSQv2_Block_Spec.md` §3.1 (no port for it). LSQv2 says the area is "free" without a retain/delete ruling for this signal. **Operative site:** v1 completion pseudocode.

#### M-38 — v1 dependents bit-vector + `pending_producers` stall NOT superseded in text
- **Files:** `LSQ_Block_Spec.md:255`, `:259`. LSQv2 says the area is "free" without retain/delete. Owed: an explicit LSQv2 retain/delete for the dependents broadcast. Related to merge R-G1 (MDU `dependInsts` vs SQ `dependents`).

#### M-39 — SQStore unified `execute` cannot express order-independent STA/STD halves
- **Files:** `SQStoreCL_SubBlock_Spec.md` §3 (v1). One `execute` entry point cannot carry the two halves' independent readiness/ordering. **Operative site:** §3 execute.

#### M-40 — SQStore `commit_stores` seqnum walk vs positional `retire_pos` walk
- **Files:** `SQStoreCL_SubBlock_Spec.md` §3.11 (seqnum walk) vs top-level/parent positional `retire_pos` walk ("no seqnum fall-back"). Two walk keys for the same retire.

#### M-41 — SQStore `completed=True` optimistic on issue for aligned stores vs ack-gated split path
- **Files:** `SQStoreCL_SubBlock_Spec.md` §3.11 (batch-pop + `storesInFlight`) vs §3.4 (ack-gated split). The two paths assign `completed` at different times with different gates.

#### M-42 — SQStore forwarding scan direction backwards as written
- **Files:** `SQStoreCL_SubBlock_Spec.md`: "from `sq_head` to tail (youngest first)" — `sq_head` is oldest. The scan as written starts at the oldest while claiming youngest-first. **Operative site:** forwarding scan.

#### M-43 — SQStore violation-scan trigger: STA+STD vs PA-known
- **Files:** `SQStoreCL_SubBlock_Spec.md` §3.5. The trigger is stated two ways (both halves done vs PA known) with different firing times.

#### M-44 — SQStore reads deleted `is_all_zeros` field in operative write-engine path
- **Files:** `SQStoreCL_SubBlock_Spec.md:488`, `:506` (reads `is_all_zeros`) vs `LSQ_Block_Spec.md:187` (DELETED). A deleted field is still read by live pseudocode. **Operative site:** §3.8 write engine.

**Core (M-45 – M-54)**

#### M-45 — WriteBack §3.2 Phase C lacks the two vector guards its own notes state; §3.4 contradicts the §3.2 note on `wb_sb_set`
- **Files:** `WriteBack_Block_Spec.md:517` ("Step 2 (`setReg`) is **gated off for an entry flagged `is_vec`**") vs `:641` ("`wb_sb_set` **still fire**") vs §3.2 `writebackInsts()` (`:411–470`: no `is_vec` test; only skip test is `inst.isSquashed()`).
- **Analysis:** Three-way inconsistency: (i) §3.2 note says no WB-side `wb_sb_set` for `is_vec`; (ii) §3.4 says `wb_sb_set` still fires on the below-`vstart` (`is_vec`) path; (iii) §3.2 code implements neither the `is_vec` setReg gate nor the `squashed`-member write skip. As written, a below-`vstart` re-issue's unmeaningful `data` reaches `rf_write`. **Operative site:** §3.2 `writebackInsts()`.

#### M-46 — Two fault sentinels for the same field: `None` (vector producer) vs `NoFault` (Phase C filter)
- **Files:** `WriteBack_Block_Spec.md:67` (`fault_info=None`), `:577`, `:637` (`fault_info ≠ None`) vs `:426` ("`if inst.fault != NoFault:`"), `:535`, `:784`.
- **Analysis:** The spec nowhere states `None ≡ NoFault`. Under a strict reading, every non-faulting vector completion (`fault_info=None`) satisfies `None != NoFault`, takes the fault path, and suppresses `rf_write` while asserting a fault to the ROB. **Operative site:** §3.2 filter. Owed: one canonical sentinel, or an explicit `None ≡ NoFault` definition.

#### M-47 — SC success has two deciders: LSQ (`resp.result`) vs WriteBack Phase C (`check_llsc_reservation`)
- **Files:** `WriteBack_Block_Spec.md` §3.5 table (`result` = SC success bit) vs `:670` ("`sc_succeeded = check_llsc_reservation(inst.thread, inst.seqnum)`"), `:671` (`ic_sc_complete.succeeded`).
- **Analysis:** §3.4 pushes an SC-failure result (0) into the pending WB queue on LSQ's verdict, then §3.5 re-decides success at Phase C from reservation state. If reservation state changes between the LSQ check and Phase C, `ic_sc_complete.succeeded` can contradict the pushed result bit. Exactly one structure may own the verdict. **Operative site:** §3.5.

#### M-48 — IEW §4.4/§4.2/§4.3 state the pre-ADR-0012 monolithic model and Phase A at Issue; ReadOperand states the opposite
- **Files:** `IEW_Block_Spec.md` §4.4 ("fall back to the monolithic `inst.execute(xc)` path **inside FUPool** (ReadOperand hands off with a `monolithic` flag …)") vs `ReadOperand_Block_Spec.md` §6 ("**No `MonolithicFallbackCategories` parameter (ADR 0012 + pyisa ADR 0002).** … The `fu_operand` interface carries no `DynInst`, no `monolithic` flag …").
- **Analysis:** IEW §4.3/§4.2 also place Phase A (Read Operands) in the Issue stage; ReadOperand §4.3: "Cycle N (Issue) … **ReadOperand: NO `rf_read_req`, NO `rf_read_data`, NO handoff** (Phase A has not started)" — Phase A runs in the Execute cycle (N+D). IEW's phased-execution section is stale pre-ADR-0012/pre-C1-fix text and cites ReadOperand §3.1 / FUPool §3.2 for a fallback model those sections no longer carry. **Operative site:** IEW §4.2–§4.4. Companion to m-08 (O3's retained monolithic text) — different file, different operative site.

#### M-49 — Wakeup→operand-read latency stated as 2, 3, and 4 cycles in different places
- **Files:** `IEW_Block_Spec.md:335` (header: "`WAKE_LEAD = ISS_LAT + 1 = 3`") vs `:341` (same section's table: "**Total (signal-fire → operand-read)** … **2 cycles = `ISS_LAT`**") vs `WriteBack_Block_Spec.md:776` ("reach ReadOperand at N+D+L+4 (`WAKE_LEAD = ISS_LAT + 1 = 3`)") vs `IQ_Block_Spec.md:1012` ("consumer's ReadOperand lands at `early + ISS_LAT + 1`") vs `IQ_Block_Spec.md:30` (fire→read = 2) vs `IEW_Block_Spec.md:274` (selectable at N+3, implying fire→read = 2).
- **Analysis:** IEW contradicts itself within §5.3 (header 3 vs table 2). WB:776 and IQ:1012 support 3 (with the +1 as the NACK-guard cycle); IQ:30's registered-select chain yields 2; IQ:1014 says "The `+1` is the early path's cost", leaving whether the real path uses 2 or 3 unresolved. Separately, WB §4.2 vs §4.4 disagree on Phase C latency after a response (§4.2: completion at N+D+L → Phase C at N+D+L+1; §4.4: push at N+D+L+1, Phase C at N+D+L+2), and §4.4 says WriteBack "sets `ro_inst_executed`" though §3.6 assigns that signal to LSQ/FUPool. **Operative site:** IEW §5.3, WB §4.2/§4.4, IQ §6.1a. (→ D-T3, D-T4, DRIFT.)

#### M-50 — Block's set-wide seqnum ban vs seqnum-keyed operative paths in WB / IQ / RO
- **Files:** `LSQv2_Block_Spec.md:327`, `:674` ("`seqnum` is a frozen-signature pass-through only — never a functional match key. Functional logic keys on `rob_idx` / VSQ id / `lq_idx` / `sq_phys_idx` / `(cluster_id, iq_local_id)` / `tid`") vs `IQ_Block_Spec.md:24` ("**Seqnum is the identifier**"), `:469–479` (seqnum CAM routing `wb_wake_seqnum`); `WriteBack_Block_Spec.md:386` (CAM keyed by seqnum), `:699` (squash filter `seqnum > ic_squash_seqnum`); `ReadOperand_Block_Spec.md` §3.6 (squash gate `inst.seqNum > ic_squash_seqnum[entry_tid]`).
- **Analysis:** If the ban covers the O3 execution blocks, WB's CAM, WB/RO squash comparisons, and IQ's seqnum CAM all violate it. (ROB is the partial exception: ROB:113/408 say seqnum is a diagnostic mirror that never decides squash, and ROB:531 re-keys the walk comparison to positions.) If the ban is LSQv2-family-only, its "set-wide" wording overreaches. **Operative site:** the ban statement vs the four keyed sites.

#### M-51 — Operative sections still drive the twice-superseded `wb_wake_seqnum` wakeup; if both wake paths fire, dependents wake twice
- **Files:** `WriteBack_Block_Spec.md:155`, `:693`; `IQ_Block_Spec.md:67`, `:142` (supersession notices) vs `WriteBack_Block_Spec.md:411–412`, `:438–440`, `:533`, `:542`, `:782`, `:850`, `:879`, `:939` (still driven); `IQ_Block_Spec.md:870–878` (§5.6 "Completion Handling (`wb_wake_seqnum` from WriteBack)" describes the ADR 0009 model as current); `IEW_Block_Spec.md:139` ("FUPool completions route FUPool→WriteBack→IQ (… WriteBack CAMs its in-flight table — ADR 0009)").
- **Analysis:** The notices are correct and mutually consistent, but the operative pseudocode, filter tables, timing tables, and data-flow diagrams were never converted. If an implementation follows both the notices (FU/LSQ fires `fu_real_complete`) and the operative sections (WriteBack fires `wb_wake_seqnum`), each completion wakes dependents twice and decrements `wbOutstanding` twice. The one path needing care in the merge: FUPool-bypass squashed completions (WB §3.1) — the merged model must state that FUPool fires `fu_real_complete` for bypassed squashed instructions too, or the squashed wake chain breaks. See merge R-C1. (→ D-T5.)

#### M-52 — ReadOperand's vector operand set needs 5 register reads; `MaxSrcRegs` is stated as 3–4 and sizes the read arrays
- **Files:** `ReadOperand_Block_Spec.md` §1.4/§3.5 (five operands: `base_vaddr`, `stride`, `idx_operand`, `vma_mask`, `old_vd`) vs `:782` ("`MaxSrcRegs` | compile-time (3–4, ISA-dependent)"), `:50–54` (`rf_read_req_valid[MaxWidth × MaxSrcRegs]`, `rf_read_data[MaxWidth × MaxSrcRegs]`), `:803` ("`assert(MaxSrcRegs >= max_src_regs_for_any_phased_category)`").
- **Analysis:** Five vector operands cannot ride arrays sized by `MaxSrcRegs ≤ 4`. The RO:803 assert saves the design only if `max_src_regs_for_any_phased_category = 5` for vector ops — which contradicts the "(3–4)" parenthetical. **Operative site:** §3.5 read arrays.

#### M-53 — Block §6.4a step 5 says the zero-participation store's `sta_done ∧ residency ∧ check-complete` "hold"; §8 says `sta_done` never sets
- **Files:** `LSQv2_Block_Spec.md:578` ("`sta_done` ∧ residency ∧ check-complete **hold** because `retire_ready` excludes it from its candidate set") vs `:709` ("zero cflows: no `write_addr`, hence **`sta_done` never sets**").
- **Analysis:** A conjunction with a false conjunct is false — :578's "the conjunction holds" cannot be true if :709's "never sets" is true. The correct mechanism is :578's own exclusion reading (the frontier passes the entry because it is not a candidate, not because its conjuncts hold). If an implementer builds :578 literally (gate requires `sta_done`), the zero-participation store never retires and the ROB head wedges. Verified by coordinator sample V7: both sentences confirmed verbatim; the defect is the word "hold" vs "never sets" — :578 itself names the exclusion mechanism, so this is a wording/logic hazard on a load-bearing gate, not a missing mechanism. (→ D-T7.)

#### M-54 — Two load-bearing parameters have no value in the set (owed gap, flagged by the spec itself)
- **Files:** `LSQv2_Block_Spec.md:315` ("`fu_real_complete`: `vec[W]` … (W = `iq_completion_port_width`, parameter, **value TBD**)"); `IQ_Block_Spec.md:632` (same TBD); `IQ_Block_Spec.md:1290` (`VectorLsIqSize` … "This spec gives it **no numeric default of its own**").
- **Analysis:** Without `iq_completion_port_width`, the `fu_real_complete` vector width is unbuildable (it also sets the kill-compensation drain rate, Block:315). Without `VectorLsIqSize`, `LsInstEntries = ceil((VectorLsIqSize + NSQSize)/2)` (Block:72) cannot be evaluated. Both are explicitly owed to the architect; no value is invented here. (→ D-T11.)

**Store / vector path (M-55 – M-56)**

#### M-55 — MergeBuffer arbitration key uses raw ascending `entry_id`, wrong across ID wrap
- **Files:** `LSQv2_MergeBuffer_SubBlock_Spec.md:99` (§3.2 #6: "oldest `(rob_idx, entry_id)` first — ascending `entry_id` breaks the tie").
- **Analysis:** Raw ascending comparison breaks across ID wrap (e.g. IDs 500 vs 10): "older always wins" is false across wrap, and the progress/starvation argument loses its oldest-first premise. Contrast: PSQ §3.8 `is_not_before`, StoreSet §3.4 #1 wrap-aware `is_after`. Bound: values still correct (per-uop independent) — ordering/fairness, not data. **Operative site:** MB §3.2 #6 arbitration. Verified by coordinator sample V4.

#### M-56 — Squash membership stated as raw `≥` on `rob_idx` in two copies; wrap treatment unspecified
- **Files:** `LSQv2_MergeBuffer_SubBlock_Spec.md:103`, `LSQv2_StoreUnit_SubBlock_Spec.md:259` (`test_redirect_key.py`) — raw `≥` — vs `LSQv2_StoreSetCL_SubBlock_Spec.md` (wrap-aware `is_after`). Copies DRIFT on wrap treatment. (→ D-S5.)

**ADR 0043 (M-57 – M-60)**

#### M-57 — §20 G-44 asserts encode the SUPERSEDED `¬isCacheable` gate
- **Files:** `0043-...md:338` (G-44: `asserts: head-authorization => isCacheable; NC => ROB head`; body (iii): "gating only `¬isCacheable` passes") vs `LSQv2_LoadQueueReplay_SubBlock_Spec.md:23` (operative: IO/device-only head-gated selection, plain NC does NOT wait; `head-authorization` 0× in LRQ).
- **Analysis:** The asserts encode the superseded gate (corrected 2026-10-17: IO/device-only). The spec is correct; the ADR asserts are stale. **Operative site:** the G-44 `asserts:` line. Verified by coordinator sample V6.

#### M-58 — §20 G-52 per-lane predicates fail in the ADR's named callee Homes
- **Files:** `0043-...md:354` (G-52: `write_addr => lane`, `alloc_tlb_txn => lane`). The real rule lives at `LSQv2_Block_Spec.md:301` (`alloc_tlb_txn` per STA lane) and `:811` (`write_addr` per STA lane); Block §8 is NOT in G-52's Homes. (`fu_real_complete => vec` passes.) **Operative site:** G-52 Homes list.

#### M-59 — §20 G-34 asserts `pass-less kill` — phrase occurs 0× in the spec
- **Files:** `0043-...md:318` (G-34: `pass-less kill`). The spec says "kill with NO pass (¬scheduled ∧ ¬pass_in_flight)" (LRQ:231). Rule present, token unused — the assert cannot be verified by the gate as written. **Operative site:** G-34 `asserts:` line.

#### M-60 — Two ring-distance assert bounds coexist: `< VSQSize/2` vs `< VSQSize`
- **Files:** `0043-...md:169` (§14 R4 AMENDMENT: `< VSQSize/2`) vs `:284` (§20 G-18/G-18a: `< VSQSize`, prior form "could not stand"). The R4 text still states `< VSQSize/2` with no strike marker. Two bounds for the same quantity, both live. **Operative site:** §14 R4 text.

### 3.3 MINOR (46)

Condensed entries: each still carries severity, file:line, quote, analysis, operative-site evidence.

| ID | File:line | Quote / defect | Operative site |
|---|---|---|---|
| m-01 | Commit §3.4:361 vs §5.4:678 | Drained formula drift (`iq_has_ready` undefined in one copy) | §5.4 formula (→ D-T7) |
| m-02 | PhysRegFile §5 | Wide-read width `MaxDataWidth` vs per-class widths | Wide-read port |
| m-03 | PhysRegFile §6.5 | `setRegSquash` confusing MUSTs + "undefined" behavior | `setRegSquash` contract |
| m-04 | IEWControl bundle / Commit wording | Breaker `kind=breaker`: no field in IEWControl bundle; Commit wording reverses signal direction | Breaker transport |
| m-05 | Commit §1.2/§3.7 | Undefined terms: P8, `sres`, `rob_peek`, `_next_resolve_stale_drop` | Use sites |
| m-06 | Dispatch §3.1 | Unblocking pseudocode uses `dis_num_inst` without init | Unblocking loop |
| m-07 | Dispatch / Rename | `iew_block` entry-pulse-only; skid overflow unspecified | `iew_block` consumer |
| m-08 | O3_Execution §2–§3 | O3 retains eliminated MemDepUnit / monolithic text as live-looking normative text (companion to M-48, different file) | O3 §2–§3 |
| m-09 | Commit §1.1 | `bc_done_seqnum` vs `bc_rename_commit_seqnum`: two per-commit seqNums to Rename (see merge R-F5) | Rename interface |
| m-10 | RAW:94, RAR:89 | `same-cycle-cancel` undefined but load-bearing | Cancel checks |
| m-11 | DTLBProbe §3.3 vs §3.4 | `translate_result` can be sent twice for one miss-recovery (probe path + DTLB path) | Miss-recovery send |
| m-12 | LRQ / LoadUnit | L1-probe "needs timeout" unspecified | Probe path |
| m-13 | LoadUnit §3.3 | Conflates miss arm with `translate_result` (wording-only) | §3.3 wording |
| m-14 | RAR §5 | `rar_full` threshold `2 × LoadPorts`: twice what the rationale requires (over-conservative) | `rar_full` threshold |
| m-15 | LoadUnit / RAR | `VLoadPorts` has no value or relation | Port counts |
| m-16 | LoadUnit / LQCore | Latency-name drift `L1_LAT`/`L2_LAT` vs `L1_HIT_LAT`/`L2_HIT_LAT` (alias never stated) (→ D-L16) | Latency params |
| m-17 | DTLBProbe §3.4 | Fault-arm `memory_type` value unspecified | Fault arm |
| m-18 | RAW §7 vs LoadUnit §1.3 | Visibility condition: two fact-name decompositions; home outside set UNVERIFIABLE (→ D-L6) | Visibility def |
| m-19 | RAW P0 | Uses `¬flushed[i]`; no `flushed` field exists | P0 staging |
| m-20 | LRQ / LoadUnit | `vl_eff` used, never defined | Use sites |
| m-21 | DTLBProbe §3 | Probe-group widths (3+2=5) do not account for 7-request census (vector-STA + entry-driven re-translation unassigned) | Probe census |
| m-22 | LRQ breaker (iii) | Equates VLQ head with `ld_wb_ptr`, but in-set `ld_wb_ptr` is the dequeue frontier; VLQ outside set UNVERIFIABLE | Breaker (iii) |
| m-23 | FUPool §1.7:168, §1.8:174 | Drain handshake half-specified, optional both ends (`ic_drain` "until released", no release signal; `fu_drained` optional) | Drain handshake |
| m-24 | FUPool :382 vs :384 | Pending-buffer widths: two unreconciled bases (`pending_alloc[IssueWidth_c]` vs `pending_compute[MaxWidth]`; relation unstated) | Pending buffers |
| m-25 | MDU §2.8 vs StoreSetCL §2 | `storeList` capacity differs (`IQSize` vs `SQSize`) (v1 pair) | `storeList` decl |
| m-26 | LSQ:103 vs FUPool §5.1 | v1 `ro_inst_executed` v1-internally contradictory (LSQ:103 DELETED vs FUPool still emits) | v1 emit site |
| m-27 | SQStoreCL | `store_writeback` uses retired FSM name `committed` | Writeback path |
| m-28 | LSQv2 (targeted grep) | v1 `non_spec` / `sc_released` / barrier-SN sets SUPERSEDED with no v2 counterpart found — open supersession question | Supersession gap |
| m-29 | ReadOperand §3.7 vs §3.5 vs §3.4/§5.1 | NoNeedFU check claimed at top of `lsq_handoff`; §3.5 code has none; gate order differs §3.4 vs §5.1 (predicate-false NOP gets `forwardOldRegs` under one order, skips it under the other) (→ D-T15) | `lsq_handoff` |
| m-30 | WriteBack §2.4:329 | `wbCycle` both "advances on completion accept" and "reset at the start of each cycle" | §2.4 table |
| m-31 | Block:578/:657/:709 | "1a's trigger (b)" has no antecedent in the Block spec (shared clarity defect, all three copies) | Free triggers |
| m-32 | Block:72/:255 + ADR:303 | "ADR §302" citation — no ADR numbered §302 exists (ADRs are 4-digit); likely a typo for an ADR 0043 section or §20 ruling. Merged: Block F14 + ADR C4 are the same token | Citation |
| m-33 | ROB:150–161 vs WriteBack §3.2 | ROB lists `wb_rob_update` members (`size`, `set_can_commit`, `misc_reg_val`, `effective_addr`) WriteBack never drives; no producer named in set | `wb_rob_update` |
| m-34 | Block §6.4/§0/§3.6, WB:155, RO, IQ:1012, Block §6.1/§6.2, Parent §1.2b | Self-containment group (UNVERIFIABLE from the spec): participation formula cited from LoadUnit §3.1a #1; I17 gate rows in LRQ §3.2; `data_ready` in PSQ §3.8; `bypass_query` hazard resolution in PhysRegFile §6.4 (ReadOperand never mentions it); NACK-arrival timing in LoadUnit §3.8; `commit_loads`/`commit_stores` drivers in Commit; Parent W-row census exhaustiveness vs callee sub-blocks; gem5 C++ line numbers + ADR cites as provenance, not checkable evidence | Cited homes |
| m-35 | ROB:51 vs :531 | ROB squash-walk state `rob_squash_walk_start_seqnum` (seqnum name) vs P7 position-keyed comparison — stale name invites seqnum-keyed implementation of a position-keyed walk | Walk state |
| m-36 | MergeBuffer :75 vs :94/:97 | `complete_pending` "set on alloc edge" contradicts exec-context precondition (`has_exec_context` False at `alloc_slot`) | `complete_pending` |
| m-37 | PSQ:225 | `uop_drained` vec width `N` never defined ("up to N `vsq_id`s (bound = PSQ pop rate)") (→ D-A12) | `uop_drained` |
| m-38 | StoreSet:215/:238 | `StoreSetClearThreshold` named, never valued in set (value lives in Block §2.2 outside set — UNVERIFIABLE) | Clear threshold |
| m-39 | StoreUnit / PSQ / Parent W19 | Zero-participation credit-release carrier (Parent W19) outside set UNVERIFIABLE; two in-set descriptions don't name the same call (`set_executed` vs PSQ parent fan-out row W19) | Credit release |
| m-40 | VLQ:123 | Retire assert "holds trivially" leg rests on ROB behavior outside set UNVERIFIABLE | §3.5 assert |
| m-41 | VectorLSQ §2 | `LsInstEntries = ceil((VectorLsIqSize + NSQSize)/2)` — inputs in Block §2.2 outside set; `/2` unexplained in-set UNVERIFIABLE (companion to M-54, different defect: missing derivation vs missing value) | `LsInstEntries` |
| m-42 | ADR:299 (G-25) | Asserts fail literal/case (`promote-oldest` => `standing`, `test_orb.py` => `straddl`); spec has standing rule in evict-youngest bullet (PSQ:237), `STRADDLING-HEAD` uppercase (PSQ:329) | G-25 asserts |
| m-43 | ADR (G-29) | `!state_next_tag` fails literally because spec retains the token inside struck/tombstone text (DTLB:8/:102/:235) — Gate 4 naive grep cannot distinguish struck from live | G-29 asserts |
| m-44 | ADR (G-31) | `!line_idx` fails literally; PSQ 9× all struck | G-31 asserts |
| m-45 | ADR (G-38) | `!boundary_vsq_id` fails literally; VSQ/PSQ all struck supersessions | G-38 asserts |
| m-46 | ADR:117 vs :340 | §11 entry-unit early-compensation rule has no amendment marker for §20 G-45 vector re-base | §11 rule |

### 3.4 NOTE (7)

| ID | File:line | Note |
|---|---|---|
| n-01 | O3_Execution §5 | Select "no pending broadcast wakeup" condition undefined (informational; no operative site depends on it in the set) |
| n-02 | Load path (all) | Struck-text tombstones thorough but create live/struck confusion hazard (operative sections readable only by skipping struck paragraphs stating the opposite rule) |
| n-03 | TestbenchInjection §6 | `translate_result` 8-field form contradicts v1, matches LSQv2 — clean supersession (informational, no defect) |
| n-04 | Block:315, §6.6, §7 | Status-labeling traps (not behavioral): G-34 rule labeled "(overturned)" while stating the live replacement; §6.6 frozen-port signature still reads `ic_squash(squashed_num, tid, boundary_pos)` after `boundary_pos`'s meaning was struck; §7 Gate-2 acceptance `unresolved=0` alongside "W19b is UNRESOLVED" (bullet disclaims, so labeling trap, not contradiction) |
| n-05 | Store path | `is_frag1` split resolved, not a contradiction — initial STA-pair carries line index; entry-driven retry/drain present 0 (responses matched by `tlb_hint` + epoch, never tag) |
| n-06 | PSQ §3.8 | Settled-test soundness rests on one StoreUnit clause (`executed ∧ ¬sta_done ∧ link list empty` sound because StoreUnit §3.5 #3: vector `executed` fires only when STA landed) — cross-file load-bearing dependency, pin it |
| n-07 | ADR (G-58) | `IQ_WAKE_SELECT_CYCLES` => `merged` passes in IQ:1302; LoadUnit 0 occurrences — demonstrates the §20 G-47 hole (assert unscoped, passes under union semantics) |

### 3.5 Verified-closed supersession records (8 — not defects)

The v1-supersession pass confirmed these as CLEARLY SUPERSEDED / retained-with-new-form. Listed so the supersession audit is complete, not as findings: S4 v1 StoreSet `issue_store` → LSQv2 StoreSet dispatch-time `alloc_store`; S5 `check_inst`/`violation`/`squash` superseded in form, retained in function with re-keyed signatures; S6 v1 parent `up_squash_walk` → LSQv2 Parent wholesale + MARK-AND-DRAIN; S7 v1 `canWB` superseded in setter/mechanism, retained as name; S8 v1 SQStore split-store model → two ordinary cflows, `is_frag1` = line index; S9 v1 `commit_stores(youngest_seqnum)` seqnum walk → ROB-keyed; S10 v1 `violation_signal` payload (no `kind`) superseded; S11 v1 TLBI retained in shape, extended with epoch (no defect). Least-closed items remain open as M-37, M-38, m-28.

---

## 4. Duplication

### 4(a) Duplicated SPECIFICATION TEXT (same rule in N places — agree or drift?)

89 distinct duplication groups after reconciling cross-pass overlaps (raw 95 groups − 6 double-counts: zero-participation counted by 3 passes, nuke by 2, `write_addr` by 2, `is_frag1` by 2, squash-range by 2). Of the 89: **56 AGREE, 33 DRIFT**. Group keys: `T` = core, `C` = commit/dispatch neighbors, `L` = load path, `S` = store/vector path, `E` = FUPool/v1, `A` = ADR. DRIFT groups point to the finding that carries the operative analysis.

**AGREE (55):** T1 seqnum ban (notices agree; operative drifts — M-50) · T2 `WAKE_LEAD = 3` · T5 `wb_wake_seqnum` notices (operative drifts — M-51) · T6 CAM elimination notices (operative drifts — B-09) · T8 frontier-consumer split (refinement, not contradiction) · T10 NACK-gated read · T11 `fu_real_complete` vec form (same TBD — M-54) · T12 bundle bound · T13 `sq_empty` · C2 squash-range · C3 FIP carried · C4 skid walk · C5 squash split · C8 squash latency · C12 per-class WritePorts · C14 trap latency · C15 SRE cancel test · C17 `ic_squash` consumer list · C19 scoreboard lifecycle · C20 no-bypass · C21 `bc_done_seqnum` · C23 `iew_has_stores_to_wb` · L1 generation width · L2 scheduled/pass_in_flight · L3 kill_cflow · L4 tlb_hint · L5 TLBI mark · L7 nuke · L8 is_frag1 roles · L9 one-cflow-one-entry · L10 match-site-only · L11 stale resolves/releases · L12 mark ranges · L13 FL-2 · L14 write_resolved_addr · L15 rar_reg DELETED · L17 L1 probe · L18 memory_type · L19 C_FF · L20 C_SMF · S1 zero-participation store (mechanism) · S3 is_frag1 split (after scoping) · S4 write_addr per-cflow · S6 participation formula · S7 credit conservation · S8 `sq_phys_idx` = VSQ id · S9 retire facts · E5 TLBI stale filter · E6 Snoop ReExec · E8 violation sticky+ack · E9 FUPool `N+opLatency` · E12 checkInst lookup shape · E14 TB epoch echo · E15 TB frontier set FIVE · A2 nuke · A3 zero-participation · A4 sta_done · A5 write_addr · A6 vec principle · A7 epoch · A11 ORBSize.

**DRIFT (33):**
- T3 IEW 3 vs 2 cycles (→ M-49) · T4 WB 3 vs IEW 2 (→ M-49) · T7 zero-participation `sta_done` phrase (→ M-53) · T9 `squashed`/`isSquashed` consequences (→ M-45) · T14 IEW superseded model (→ M-48, B-09, M-51) · T15 NoNeedFU gate (→ m-29) · T16 `wb_sb_set` on vector path (→ M-45).
- C1 non-spec/fault guard (→ M-03) · C6 StoreSet violation forward (→ M-05) · C7 drained formula (→ m-01) · C9 MemDepUnit elimination vs retained text (→ m-08) · C10 monolithic elimination vs retained text (→ m-08) · C11 `sb_setReg`/`rf_write` notices agree with each other, DRIFT vs normative tables (→ M-09) · C16 dispatch atomicity (→ M-06) · C18 Scoreboard `getReg` bypass agrees, DRIFTS vs commit priority (→ M-10) · C22 Dispatch NOP (→ M-08).
- L6 visibility fact names (→ m-18) · L16 `L1_LAT` alias (→ m-16).
- S2 StoreSet predictor sizes (AGREE on valued sizes, DRIFT vs the file's own "citation not local copy" rule) · S5 squash range form (AGREE on shape, DRIFT on wrap treatment — → M-56).
- E1 squashed-bypass done signal · E2 `fu_or_lsq_done_idx` elimination vs operative calls (→ M-37) · E3 `canWB` walk key · E4 `squash ∩ canWB = ∅` forms · E7 split tags + `completed` timing (→ B-08, M-41) · E10 div-by-zero (→ M-32) · E11 MDU vs StoreSet training (→ B-07, M-34) · E13 dependents broadcast un-stall condition (→ M-38).
- A1 credit return (marked supersession chain, but VSQ-computes sentence survives unstruck in-body) · A8 ring-distance (unmarked — → M-60) · A9 `is_frag1`/`line_idx` (marked) · A10 below-vstart skip (marked) · A12 `uop_drained` arity (unmarked for singular→vec change — → m-37).
- C13 canonical Phase-C order: AGREE among copies, but stale under ADR 0033 (→ M-09).

**Pattern:** 15 of the 33 DRIFT groups are "supersession notice AGREES, operative copy DRIFTS" — the same failure mode as B-09/M-51. The duplication problem in this spec is rarely that two copies disagree in isolation; it is that the *corrected* copy and the *operative* copy disagree, and the operative copy is the one an implementer builds from.

### 4(b) Redundant FUNCTIONALITY (two mechanisms, same job — merge candidates)

22 merge candidates (after deduplicating one: the StoreSet-training redundancy was found independently by two passes as G1-R2 and G4-R2 and is counted once as R-F2). Each states the concrete merge and what breaks. Rejected merges (11, examined and kept separate) follow.

| ID | Two mechanisms | Merge proposal | What breaks if merged naively |
|---|---|---|---|
| R-F1 | Two squash-boundary mechanisms: IEWControl seqnum `>` rule vs Commit SRE/range rule | Keep Commit's; delete IEWControl's seqnum rule; IEWControl consumes Commit's boundary | IEWControl's consumers lose their boundary until rewired (see B-03) |
| R-F2 | Two StoreSet-training paths: IEWControl→IQ forward vs LSQ-internal/direct | Delete the IEWControl→IQ forward; keep LSQ-internal training only (see M-05) | Training for violations whose signal path runs through IEWControl must be re-routed |
| R-F3 | Two non-spec release paths: `bc_non_spec_seqnum` vs `nonSpecInstReady` | Single named path (which one is UNVERIFIABLE from this set — needs a ruling on the true producer) | Choosing wrong orphans the other path's consumers |
| R-F4 | Two retry/re-execution owners: IEWControl unified retry vs O3 "LSQ owns" | Single owner (UNVERIFIABLE from this set — needs a ruling) | Re-execution state owned twice → double re-execution or lost re-execution |
| R-F5 | Two per-commit seqNum wires to Rename: `bc_done_seqnum` vs `bc_rename_commit_seqnum` | Rename consumes `bc_done_seqnum` alone; needs the squash/commit qualification rule | Rename loses the commit-qualification distinction |
| R-C1 | Two wakeup transports: `wb_wake_seqnum` (WB §3.2/§3.3; IQ §5.6) vs `fu_real_complete` (Block:315; IQ:632; IQ §6.1a) | Delete the WB wake path per the ADR 0028/0033 notices; state the FUPool-bypass-fire obligation explicitly (see M-51) | Squashed wake chain breaks unless FUPool fires `fu_real_complete` for bypassed squashed instructions (WB §3.1) |
| R-C2 | Two completion models in WB: in-flight CAM + pending WB queue (WB §2.1/§2.2) vs WBInfo bundle + per-thread counter (WB:82/244; RO:127) | ADR 0025 is the merge ruling: metadata rides the bundle, drain uses the counter (see B-09) | Phase C loses `dest_phys_reg`/`dest_count`/`flags`/`op_latency` unless those fields ride `fu_complete`/`lsq_execute_resp` |
| R-L1 | RAR `rar_p0[]` vs RAW `nuke_pipe.p0[]` staging arrays | One shared staging-queue primitive in LQSupport | Per-queue staging discipline differences must be parameterized, not lost |
| R-L2 | LRQ `scheduled` + `pass_in_flight` | Single in-flight bit with two setters, one clearer | The two setters' distinct clear conditions must survive as one clear rule |
| R-L3 | DTLB `state_in_flight` + `state_pending_pa` | One record with an optional staged-PA field | The pending-PA state must remain distinguishable from in-flight-without-PA |
| R-L4 | Scalar shift-register mechanism in two files: LoadUnit §3.8 + LQCore §3.13 | Delete LQCore as mechanism home; LoadUnit §3.8 alone (see M-27) | Nothing — LQCore §3.13 says "do not implement" |
| R-S1 | MB `entry_id` stale filter vs VLQ G-48 hold | Keep the hold as the single soundness mechanism; filter defense-in-depth only | Removing the hold (instead of the filter) loses soundness |
| R-S2 | VLQ per-entry `retired` bit vs `state_retire_pos` watermark | Watermark is the single retire record; bit is record-only/test-only | Nothing gates on the bit — verify before deleting |
| R-S3 | MB `done` bit vs slot free | Delete `done` — slot frees in the same pass it fires; `done` never read on a live slot | Verify no test-only reader depends on `done` |
| R-G1 | MDU `dependInsts` list vs SQ `dependents` bit-vector | Keep the SQ vector only; delete the MDU mechanism | MDU-side consumers of the list must be re-pointed |
| R-G3 | `ro_inst_executed` vs `fu_complete_valid` | Delete `ro_inst_executed` | v1 FUPool emit site (m-26) must be removed with it |
| R-G4 | Barrier ordering: barrier-SN CAMs vs SQ barrier placeholders | Keep placeholders only | CAM-side barrier checks must be re-expressed as placeholder checks |
| R-G5 | SQStore `store_writeback` legacy vs `up_once_writeback_stores` engine | Delete legacy — it bypasses the `canWB` gate + TSO | Legacy-only callers must move to the engine |
| R-A1 | ADR §20 G-3 folds into G-23 | Clear-at-admission as the general doctrine; G-3 becomes an instance | None identified |
| R-A2 | ADR §20 G-27 + G-28 | One admission rule (`avail − its_takes` term inside G-27) | None identified |
| R-A3 | ADR §20 G-11/G-16 + G-48 | One lifetime rule: no id/slot recyclable until every echo landed/matched-or-dropped | None identified |
| R-A4 | ADR §20 M3 placeholder trigger folds into G-21 | M3 becomes an instance of G-21 | None identified |

**Examined, DO NOT MERGE (11):** main Scoreboard vs IQ shadow + `wb_wake_seqnum` (different consumers/timing); `isSquashed` (§3.3 filter) vs `squashed` (§3.4 member) (different skip sets by design); `visibility` vs `retire_ready` frontiers (different escapes); `tlb_hint` routing vs `epoch` validity (routing vs era); MergeBuffer slot vs VLQ entry (completion state vs order ledger); `fromIQ_squashed` vs `ic_squash` (complementary squash paths); eager-free vs lazy bypass (complementary); `freeFU` vs self-clear (partitioned by FU type); `stamp_epoch` override vs DUT `tlbi_inv` construction (different test obligations); three `vsq_id` re-keys (distinct payloads); three vec rulings (distinct calls).

---

## 5. Counts reconciled

| Quantity | Count | Reconciliation |
|---|---|---|
| Spec files in scope | 49 (28,385 lines) + ADR 0043 (402) = 50 files, 28,787 lines | Directory enumerated; no subfolders |
| Files deep-read | 35 (34 spec + ADR) | 7 core + 7 load + 7 store/vector + 6 commit/dispatch neighbors + 7 FUPool/v1 + ADR |
| Lines deep-read | 18,036 (17,634 spec + 402 ADR) | Sum of per-pass line counts |
| Files mention-swept (grep only) | 15 (10,751 lines) | BAC, BAC_CL_v2, BPredUnit, BPredUnit_CL_v2, Decode, Fetch, FTQ, FTQ Delta, Frontend, ICache, FreeList, O3_Control, Rename, RenameMap, _TEMPLATE; 17,634 + 10,751 = 28,385 ✓ |
| Statements/rules checked | ~2,280 + 68 ADR assert predicates | 750 + 450 + 280 + 600 + 200 statements; 68 predicates (61 pass, 7 form-mismatch) |
| **Findings total** | **122** | 9 + 60 + 46 + 7 (below) |
| BLOCKER | 9 | B-01–B-09 |
| MAJOR | 60 | M-01–M-60 |
| MINOR | 46 | m-01–m-46 (incl. merged Block-F14 + ADR-C4 as m-32) |
| NOTE | 7 | n-01–n-07 |
| Verified-closed supersession records | 8 | §3.5 (not defects) |
| Duplicated spec-text groups (distinct) | 89 (56 AGREE, 33 DRIFT) | Raw 95 − 6 cross-pass double-counts (see §4(a)); the AGREE list in §4(a) names 61 copies + C13 (AGREE-but-stale); merging the 6 duplicate copies (S1, A3, A2, A5, L8, L12) gives 55 + C13 = 56 distinct AGREE |
| Redundant-functionality merge candidates | 22 | Raw 23 − 1 (StoreSet-training counted once) |
| Examined, do-not-merge | 11 | §4(b) list |

**Deduplication log (same defect, one issue):** (1) "ADR §302" — Block F14 + ADR C4 → m-32. (2) StoreSet-training redundancy — G1-R2 + G4-R2 → R-F2. (3) Text-group overlaps — zero-participation (3 passes), nuke (2), `write_addr` (2), `is_frag1` (2), squash-range (2) → counted once each in the 89. All other cross-pass overlaps were checked and kept separate because they are distinct defects (e.g. G-44 asserts stale vs first-pass head-gate bypass; FUPool missing direct-signal producer vs WriteBack still driving the old path; `VectorLsIqSize` missing value vs `LsInstEntries` missing derivation; O3 retained monolithic text vs IEW stale phased section).

**Coordinator verification sample (8 findings checked directly against spec text):** V1 B-01 PhysRegFile §6.2 vs §6.4 — CONFIRMED. V2 B-09 WB CAM notices + operative `inflight_table.CAM(seqnum)` at :348/:553 — CONFIRMED. V3 B-04 DTLB tag-only response vs hint-keyed tables — CONFIRMED (core claim). V4 M-55 MB arbitration — CONFIRMED. V5 B-06 FUPool `fu_real_complete` — CONFIRMED (all 3 mentions are inside supersession banners, none operative). V6 M-57 G-44 asserts — CONFIRMED. V7 M-53 zero-participation `sta_done` — CONFIRMED with nuance (§6.4a itself names the exclusion mechanism; the defect is the word "hold" vs "never sets" on a load-bearing gate). V8 M-19 IEWControl DEPRECATED banner — CONFIRMED.

---

## 6. What the review did NOT cover

- **The 15 mention-swept files were not deep-read.** The sweep establishes only that no swept file states an LSQv2 interface rule contradicting the LSQv2 spec *as far as grep establishes*. Ten swept files contain no LSQ mention at all (BAC, BAC_CL_v2, BPredUnit, Decode, FTQ, FTQ Delta, Frontend, ICache, FreeList, RenameMap); five contain only cross-refs/occupancy/capacity (BPredUnit_CL_v2, Fetch, O3_Control, Rename, _TEMPLATE). Rename's `LQSize/SQSize = 32/32` capacity claim is UNVERIFIABLE from the reviewed set.
- **ADR 0043 was sampled, not fully audited.** 25 of the §20 rulings' asserts were sampled (G-23, G-25, G-27, G-29–G-31, G-33–G-35, G-38, G-41–G-43, G-45, G-46, G-48, G-50, G-52, G-54, G-55, G-58, G-61–G-63). NOT covered: all other rulings' asserts (incl. §20 G-24, G-26, G-28, G-32, G-36, G-37, G-39, G-40, G-47, G-49, G-51, G-53, G-56, G-57, G-59, G-60; §12–§19 Homes-only; §20 M1–M6 + id-less; §20 G-1…G-22). Homes completeness was NOT verified beyond the assert predicates.
- **No code, no other ADRs, no prior reviews.** The review did not check the spec against the PyO3 implementation, against any ADR other than 0043 (ADRs 0022/0025/0028/0033/0041/0042 are cited in the spec but were not read — their conclusions are taken as restated in the spec), or against any prior review. Claims depending on those sources are marked UNVERIFIABLE from the spec.
- **Gate tools were not run.** This review is a text review; it does not report gate (census) status.
- **UNVERIFIABLE items carried forward (need a source outside spec + ADR):** the true producer of `iew_to_commit`/`ic_*` if IEWControl is deprecated; `rob_entry(anchor)`, ROB entry format, `VSQSize`/`VLQSize`; LSQParentCL §3.2, LRQ §3.3/§3.9, Block §3.1/§3.5(d), breaker `kind` transport; `route_to_cluster`/IQ clustering; Rename-side `iew_block` pulse behavior; `nonSpecInstReady` vs `bc_non_spec_seqnum` decision; LSQ re-execution ownership; Rename 32/32 vs LSQv2; WriteBack §1.5 vs §3.2 `rf_write` interpretation; the `iq_completion_port_width` and `VectorLsIqSize` values (owed to the architect — not invented here); `StoreSetClearThreshold` value; `expected_data` producer; `state_tlb_walk_epoch` producer; the `bypass_query` interface.
