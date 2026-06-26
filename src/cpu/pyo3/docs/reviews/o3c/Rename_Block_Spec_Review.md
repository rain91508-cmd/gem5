# Rename Block Spec — Review

> **Spec under review:** `block_spec_cl/Rename_Block_Spec.md`
> **gem5 reference:** `block_spec_gem5/Rename_Block_Spec.md`, `src/cpu/o3/rename.{hh,cc}`
> **Upper-level spec:** `block_spec_cl/O3_Control_Spec.md`

## Summary

**PASS WITH MINOR ISSUES.** The CL spec is a well-structured, appropriately concise
distillation of the gem5 Rename stage. It correctly preserves the load-bearing
hardware deviations from the gem5 reference (ROB-owned history, Rename-driven ROB
insert, Commit-owned FIP drain, `bc_serialize_after_active` eliminating
`serializeOnNextInst`, per-thread `resumeSerialize`/`resumeUnblocking`, half-cycle
ROB boundary), and the FSM/phase ordering is sound. The main themes of the findings
are: (1) a handful of cross-spec signal-definition mismatches where Rename consumes
or produces signals that sibling CL specs do not define (`cmt_fip_full`,
`rmap_bypass_stall`, `rmap_set_thread`); (2) state-table / reset-table coverage gaps
for the LSQ shadow counters and cached free-entry state needed by the non-bypass
path; (3) one cross-block ownership inconsistency in the squash-abort path (Rename
"clears freeingInProgress" that Commit owns); and (4) several under-specified
behaviours (per-instruction `canRename()` mechanism, `bc_rename_rob_squashing`
gating, partial-insert semantics, walk back-pressure vs ROB's "must accept every
beat"). None of these are blockers, but the cross-spec signal mismatches and the
FIP-abort ownership issue should be resolved before RTL/CL implementation.

## 1. Coverage

### 1.1 Functionality

- **LSQ in-flight shadow counters missing from state.** Section 2.1 lists only
  `instsInProgress[tid]` (and marks it optional). The gem5 C++ source
  (`rename.hh:383-388`) and the gem5 reference spec (Section 2.13, 2.15) also
  maintain `loadsInProgress[tid]` and `storesInProgress[tid]`, which are required
  for the LQ/SQ capacity formulas when the combinational write-bypass readback is
  unavailable (gem5 reference Section 2.6.3/2.6.4). The CL spec's own Section 3.2
  shadow-counter note (line 339) only mentions `instsInProgress` and gestures at
  `loadsInProgress`/`storesInProgress` ("are maintained similarly") without
  declaring them as state. They should be added to the Section 2.1 table (marked
  optional, conditional on the bypass mode). [MAJOR]

- **`bc_rename_rob_squashing` role is under-specified.** The signal is listed as
  consumed in Section 1.9 (line 181), but Section 3.8 (Squash Recovery) never states
  that it gates new-instruction processing for the squashed thread during the
  multi-cycle walk. The gem5 reference spec (Section 3.7.5 point 4) and the C++
  `checkSignalsAndUpdate()` logic make this gating explicit. The CL spec should
  add a sentence in Section 3.8 stating that while `bc_rename_rob_squashing[tid]`
  is asserted, Rename must not process new instructions for that thread (the walk
  completion drives the state transition). [MINOR]

- **Per-instruction `canRename()` mechanism is ambiguous.** Section 1.3 (line 78)
  defines `rmap_can_rename_result` as "True if sufficient free registers exist for
  the **first instruction**" (i.e., the `canRenamePreCheck()` semantics). However,
  the rename loop in Section 3.2 (line 296) calls `renameMap.canRename(inst)` as a
  **per-instruction** check inside the loop. The interface does not define a
  distinct signal for the per-instruction check, and the gem5 reference (Section 2.8)
  makes the pre-check vs per-instruction distinction explicit. The CL spec should
  clarify how the per-instruction check is evaluated (e.g., re-evaluating
  `rmap_can_rename_result` for each instruction's dest classes after accounting for
  same-cycle allocations via the bypass write buffer). [MINOR]

- **Cached free-entry / emptyROB state not in Section 2.1.** `freeEntries[tid]`
  (ROB/IQ/LQ/SQ cached counts) and `emptyROB[tid]` are present in the gem5 C++
  (`rename.hh:409,415`) and are needed when the backward bus does not provide
  combinational readback. The CL spec assumes combinational readback as the default
  (Section 3.1 prerequisite) but offers the shadow-counter fallback; the cached
  `freeEntries`/`emptyROB` state is part of that fallback and should be listed
  (marked optional). [MINOR]

- **Drain handling not mentioned.** The gem5 C++ provides `isDrained()` /
  `drainSanityCheck()` (`rename.hh:182-186`, `rename.cc:341-370`), and the CL
  Commit spec (Section 3.12) defines the drain protocol. The CL Rename spec does
  not state Rename's drain precondition (queues empty, status Idle/Running, no
  in-flight). At minimum a one-line cross-reference to the Commit drain owner and
  Rename's drain-ready condition would help. [MINOR]

- **Interrupt handling.** Interrupts are owned by Commit (CL Commit spec Section
  3.11). The gem5 reference Rename spec does not handle interrupts in Rename
  either, so this is not a gap per se — but a one-line note that Rename plays no
  role in interrupt handling (consistent with the gem5 reference) would prevent
  implementer confusion. [MINOR]

- **Checkpoint save trigger conditions not stated.** Section 3.9 describes the
  save/restore handshake but does not list the trigger conditions (every branch,
  `SquashCheckpointInterval` boundary, serialization points) that the gem5
  reference spec Section 2.11 enumerates. For an optional feature this is
  acceptable, but a brief trigger list would aid implementation. [MINOR]

- **Source/dest rename, checkpoint create/restore, squash history recovery,
  FIP population, scoreboard/RenameMap/FreeList/ROB interactions** are all
  covered. The `SerializeBefore`/`SerializeAfter`/store-conditional handling and
  the WAW-on-misc-reg path are covered and match the C++ source ordering
  (`rename.cc:700-742`). No gaps in these core flows.

### 1.2 Interfaces

- **`cmt_fip_full` is consumed by Rename (Section 1.8, line 171) but NOT defined
  in the CL Commit spec's FIP population interface (Commit spec Section 1.5, lines
  79-87).** The gem5 reference spec (Section 3.6, line 2090) does define
  `cmt_fip_full` as a back-pressure signal, and the CL Rename spec relies on it
  ("FIP buffer full — stall walk"). The CL Commit spec Section 2.3 / 3.10 describes
  a streaming drain with a "minimum reservation" but no explicit full/back-pressure
  output. Either the Commit spec must add `cmt_fip_full` to its Section 1.5
  interface, or the Rename spec must replace it with a Rename-internal staging
  buffer + walk-stall mechanism. This is a blocking cross-spec inconsistency for
  implementation. [MAJOR]

- **`rmap_bypass_stall` (RenameMap → Rename) is defined in the RenameMap spec
  (Section 2.1, line 78) but absent from the CL Rename spec's RenameMap interface
  (Section 1.3).** The RenameMap spec states this signal forces Rename to "hold the
  current rename bundle for one cycle" when the bypass write buffer is full — a
  stall condition that directly affects the Rename rename loop. Its omission from
  the Rename spec's consumed-signal list means an implementer following only the
  Rename spec would miss this back-pressure path. [MAJOR]

- **`rmap_free_entries[NumRegClasses_renameable]` is defined in the RenameMap spec
  (Section 2.1, line 77) but not listed in CL Rename Section 1.3** (only the
  aggregated `rmap_can_rename_result` is listed). This is likely an intentional
  simplification, but the gem5 reference (Section 2.8, 3.3.2) treats
  `rmap_free_entries` as the authoritative per-class signal and notes it enables a
  stronger `canRenameBundle()` pre-scan. The Rename spec should at least reference
  it as an optional signal for the bundle-check optimisation. [MINOR]

- **`rmap_set_thread` is defined in CL Rename Section 1.3 (line 82) but NOT in the
  RenameMap spec's Commit/Rename request interface (RenameMap Section 2.1).** The
  RenameMap spec's `rmap_set_*` request table omits the thread selector, yet
  `setEntry` during squash recovery must target a specific per-thread speculative
  map. Either the RenameMap spec must add `rmap_set_thread`, or both specs must
  document that the thread is implied by a per-thread RenameMap instantiation.
  [MINOR]

- **`fl_ckpt_*` checkpoint signals referenced but not in any Rename interface
  table.** Section 3.9 (lines 457-458) references `fl_ckpt_save_valid`,
  `fl_ckpt_restore_valid`, `fl_ckpt_restore_done`, which are properly defined in
  the FreeList spec (Section 2.1, lines 81-85). However, the CL Rename spec's
  FreeList interface table (Section 1.4) only lists `fl_alloc_*` signals and
  omits the checkpoint interface. The checkpoint interface should either be added
  to Section 1.4 (marked optional) or Section 1.4 should explicitly state it
  covers only the allocation sub-interface and defer checkpoint signals to
  Section 3.9. [MINOR]

- **Checkpoint signal naming diverges from the gem5 reference.** The CL specs use
  `rmap_checkpoint_save_ack`/`rmap_checkpoint_restore_ack` while the gem5 reference
  uses `rmap_ckpt_save_done`/`rmap_ckpt_restore_done`. The CL Rename and CL
  RenameMap specs are internally consistent with each other (both use
  `rmap_checkpoint_*`), so this is a divergence from the reference naming only,
  not a CL-internal defect. No action required unless naming uniformity with the
  gem5 reference is desired. [MINOR]

- **Forward/backward bus, ROB insert, scoreboard, and squash-walk interfaces are
  covered** and width-consistent with the ROB spec (Section 1.2-1.4) and the
  O3_Control_Spec. The `rob_squash_walk_*` field set matches the ROB spec
  verbatim. No gaps in these.

### 1.3 States

- **Section 2.1 state table omits several gem5 state variables.** Missing:
  `loadsInProgress[tid]`, `storesInProgress[tid]`, `freeEntries[tid]`,
  `emptyROB[tid]`, `freeingInProgress[tid]`, `serializeOnNextInst[tid]`. Of these,
  the LSQ shadow counters and `freeEntries`/`emptyROB` are functionally needed for
  the non-bypass path (see 1.1); `freeingInProgress` is owned by Commit in this
  design so its omission from Rename state is arguably correct but should be
  stated explicitly ("Commit-owned, not Rename state — see Section 1.8");
  `serializeOnNextInst` is intentionally eliminated (Section 3.6 note) and should
  be listed as "eliminated" for traceability. [MAJOR for the LSQ/freeEntries
  omissions; MINOR for the documentation-only omissions]

- **Reset table (Section 6.4) is incomplete.** It omits reset values for
  `freeEntries[tid]`, `emptyROB[tid]`, `freeingInProgress[tid]` (Commit-owned, but
  Rename's view should be cleared on thread reset), and the eliminated
  `serializeOnNextInst`. The gem5 reference Section 2.17 gives a complete reset
  sequence. [MINOR]

- **`resumeSerialize`/`resumeUnblocking` are correctly per-thread.** Section 2.1
  lists them as `resumeSerialize[tid]`/`resumeUnblocking[tid]`, matching the gem5
  reference's documented SMT-safety deviation (gem5 reference Section 2.13; the
  gem5 C++ uses scalar `bool` at `rename.hh:457,461`). This is correct and a good
  catch over the C++ source. No issue.

- **FSM states match.** The CL FSM (Section 6) correctly omits gem5's dead
  `StartSquash` state (marked "Not Used" in `rename.cc:74`). The remaining six
  states and transitions are consistent with the C++ `checkSignalsAndUpdate()` and
  `rename()` logic. No issue.

## 2. Control / Data Flow Correctness

- **[MAJOR] Squash-abort "clear freeingInProgress" violates Commit ownership.**
  Section 3.8 (line 453) states that on a new squash during the walk, Rename should
  "clear `freeingInProgress` entries accumulated for this thread." However, per
  Section 1.8 and the CL Commit spec (Section 1.5, 2.3), the FIP buffer is owned
  by **Commit** — Rename only populates it via `cmt_fip_write_*`. Rename cannot
  directly clear Commit's FIFO. The gem5 reference (Section 2.12) notes this
  ownership split explicitly and states the drain is Commit-internal. The CL spec
  must either (a) define a `cmt_fip_clear` request from Rename to Commit for the
  abort case, or (b) specify that on abort the partially-written FIP entries are
  drained normally by Commit (since the new squash will repopulate). Option (b) is
  simpler and matches the gem5 reference's "drain on squash complete" model, but
  the spec must say so.

- **[MINOR] Walk direction not restated in Section 3.8 pseudocode.** Section 1.7
  (line 160) correctly specifies "tail → squash point (youngest to oldest)" with
  the last-write-wins rationale, matching the gem5 reference Section 2.11 and the
  C++ `doSquash()` `historyBuffer` iteration direction. However, the Section 3.8
  recovery pseudocode (lines 434-445) iterates "for each walked entry with seqNum >
  squash_seq_num" without restating the direction. Since direction is
  correctness-critical for the `rmap_set_req` last-write-wins property, it should
  be restated in or immediately above the pseudocode block.

- **[MINOR] Partial-insert / partial-rename semantics not stated.** Section 3.2's
  loop (lines 326-330) handles `rob_insert_ack` deassertion by pushing the
  instruction back and breaking, and per-instruction `canRename()` failure (line
  297) similarly breaks after earlier instructions are already renamed/inserted.
  The gem5 reference (Section 2.8 "Partial rename handling") explicitly states that
  earlier-in-the-cycle renamed instructions are committed to the pipeline with no
  rollback. The CL spec should add a one-line note that partial rename/insert
  progress is retained (no rollback), to prevent an implementer from adding
  erroneous rollback logic.

- **[MINOR] `rob_insert_ack` partial-bundle behaviour.** The ROB spec (Section 1.2,
  line 32) says `rob_insert_ack` is "De-asserted if the slot is not requested or
  the ROB is full." The CL Rename loop treats a deasserted ack as a structural
  hazard and breaks. This is consistent, but the spec does not address the case
  where the ROB reports `rob_free_entries >= N` at the bundle start but then
  deasserts acks for later slots (e.g., due to SMT partitioning). The behaviour
  (break and retry next cycle) is implied but should be confirmed against the ROB
  spec's SMT free-entry policy.

- **[MINOR] FSM table vs Section 3.6 SerializeStall exit condition mismatch.**
  Section 3.6 (line 392) gives the exit condition as "`bc_rob_empty[tid]` is true
  (with write-bypass) or `bc_rob_empty[tid] && instsInProgress[tid]==0` otherwise."
  The FSM transition table (Section 6.3, line 599) lists only "`bc_rob_empty` true"
  as the exit condition, omitting the `instsInProgress==0` clause for the non-bypass
  case. The table should carry the full condition or cross-reference Section 3.6.

- **[Correct] WAW / serialize ordering matches C++.** Section 3.2's loop calls
  `handleMiscRegWaW` (line 304) before the `serializeBefore` check (line 307),
  gated on `!inst.isSerializeAfter`, matching `rename.cc:700-702`. The
  `TempSerializeBefore` handling (line 310, not marking `serializeHandled`) matches
  `rename.cc:717-722`. No issue.

- **[Correct] Source-before-dest ordering.** Section 3.4 note (line 368) and the
  Section 3.2 loop call order (`renameSrcRegs` then `renameDestRegs`, lines
  322-323) match `rename.cc:744-746`. No issue.

- **[Correct] Squash queue-clear ordering.** Section 3.8 marks decode instructions
  squashed (step 3) then clears `insts`/`skidBuffer` (step 4) before the walk,
  matching `rename.cc:406-422`. No issue.

## 3. Internal & Cross-Spec Consistency

### 3.1 Internal Consistency

- **[MINOR] Bypass-mode selector parameter absent.** Section 2.1 marks
  `instsInProgress` as "used only if occupancy bypass is unavailable," and Section
  3.1 / 3.2 make the bypass assumption a prerequisite. However, Section 7
  (Design Parameters) has no parameter selecting bypass vs non-bypass mode (e.g.,
  `CombinationalOccupancyReadback = true`). An implementer cannot tell from the
  parameter table alone which path is mandated. Add a boolean parameter.

- **[MINOR] `fl_ckpt_*` referenced in Section 3.9 but absent from Section 1.4.**
  See 1.2. The FreeList interface table should either include the optional
  checkpoint signals or explicitly scope itself to the allocation interface.

- **[MINOR] Section 1.9 `bc_rename_serialize_stall` marked "(optional)"** is
  consistent with Section 6.2/6.3 (which do not depend on it) and with the gem5
  reference's optional classification. No contradiction, but the O3_Control_Spec
  does not mention this signal at all — see 3.2.

- **No internal contradictions found** in the FSM, phase ordering, or data-flow
  diagrams (Sections 5.1-5.3). The three data-flow diagrams are consistent with
  the pseudocode in Section 3.

### 3.2 Consistency with O3_Control_Spec

- **[MAJOR] `cmt_fip_full` not defined in O3_Control_Spec or CL Commit spec.**
  The O3_Control_Spec Section 3.4 describes the FIP populate/drain ownership model
  ("Rename populates via `cmt_fip_write_*`", "Commit drains via `cmt_fl_free_req`")
  but does not define `cmt_fip_full`. The CL Rename spec (Section 1.8) depends on
  it for walk back-pressure. Same root cause as 1.2; the O3_Control_Spec's
  backward-bus / inter-block signal inventory should include `cmt_fip_full` or the
  Rename spec should drop it in favour of a Rename-internal staging buffer.

- **[MINOR] Scoreboard signal naming differs in abstraction.** The O3_Control_Spec
  Section 5.1 refers to the Rename→Scoreboard interface as `rename_sb_req` (for
  `unsetReg`). The CL Rename spec uses the detailed `sb_unset_req_valid` /
  `sb_unset_phys_reg` / `sb_rename_query_*` names. This is a high-level vs detailed
  naming difference, not a contradiction, but a mapping note in the CL Rename spec
  would help cross-reference readers.

- **[MINOR] `bc_rename_serialize_stall` absent from O3_Control_Spec.** The CL
  Rename spec Section 1.9 produces this optional signal, but the O3_Control_Spec
  Section 5.3 backward-bus table does not list it. Since it is optional and the
  O3_Control_Spec is a higher-level document, this may be acceptable, but for
  completeness the upper-level spec should acknowledge the optional
  distinguisher signal.

- **[Correct] Squash workflow alignment.** O3_Control_Spec Section 3.4 Stage 1
  ("Rename undoes mappings and records squashed registers (immediate)") and Stage 3
  ("Commit frees registers after ROB finishes (delayed)") match the CL Rename spec
  Section 3.8 and Section 1.8 ownership model exactly. No inconsistency.

- **[Correct] Backward-bus signal names and directions** for
  `bc_rename_squash`/`bc_rename_squash_seqnum`/`bc_rename_commit_seqnum`/
  `bc_free_rob_entries`/`bc_rob_empty`/`bc_used_rob` match the CL Commit spec
  Section 1.6 and the O3_Control_Spec. No mismatch.

## 4. Hardware Implementation Friendliness

- **[MINOR] `queue.push_front()` on a "circular FIFO" is a software-ism.** Section
  2.1 types `insts[tid]` and `skidBuffer[tid]` as "circular FIFO," but the rename
  loop (Section 3.2 lines 297, 328) and SerializeStall resume (Section 3.6 step 5)
  use `push_front`. A circular FIFO supports push_back/pop_front; `push_front`
  requires deque semantics or a head-pointer manipulation. The gem5 C++ uses
  `std::deque` (`rename.hh:85`) precisely for this. The spec should either type
  these as "deque" or describe the head-insert mechanism (e.g., a 1-entry bypass
  register in front of the FIFO).

- **[MINOR] FIP clear-on-abort mechanism unspecified.** Beyond the ownership issue
  in 2, the spec does not define *how* the RenameMap's speculative bypass write
  buffer is cleared on abort ("clear any speculative rename-map write buffer," line
  453). The RenameMap spec (Section 3.3) says the buffer "is cleared every cycle
  after the SRAM write takes effect," so on abort the buffer would self-flush —
  but the spec should state this explicitly rather than leave it implied.

- **[MINOR] FIP buffer sizing does not mention the streaming-drain optimisation.**
  Section 7 sets `FreeInProgressBufDepth = ROBSize × 2` (e.g., 512 entries). The
  gem5 reference (Section 2.12) recommends a small FIFO with back-pressure
  (`2 × SquashWidth × MaxDestRegs`) as the area-efficient default, with the large
  buffer as the fallback. The CL spec should mention the streaming-drain
  alternative since `ROBSize × 2` is a substantial SRAM.

- **[MINOR] `FreeInProgressDrainWidth` is defined but its enforcement is not.**
  Section 7 defines `FreeInProgressDrainWidth` (min drain slots/cycle), and the
  CL Commit spec Section 3.10 mentions a `MaxDestRegs` minimum reservation, but
  neither spec states which block enforces the guarantee (FreeList port
  arbitration, Commit-side arbiter, or a dedicated drain port). The gem5 reference
  Section 2.12 mandates this as a correctness requirement for bounded drain
  latency. The CL specs should state the enforcer.

- **[MINOR] Walk back-pressure vs ROB "must accept every beat" tension.** The ROB
  spec Section 1.4 (line 50) states "Rename is stalled during recovery and **must
  accept every beat**." The CL Rename spec's `cmt_fip_full` (Section 1.8) implies
  the walk can be stalled when the FIP buffer is full. These are in tension: if
  FIP is full, Rename cannot accept the beat, contradicting the ROB spec. The gem5
  reference (Section 3.6) resolves this by having the ROB walk stall on
  `cmt_fip_full`. The CL ROB spec's "must accept every beat" should be qualified
  with "unless `cmt_fip_full` is asserted" (or the back-pressure should be moved
  into the ROB walk controller).

- **[Correct] Half-cycle boundary is well-specified.** Section 1.6, 4.1, and 4.3
  clearly mandate the half-cycle ROB insert/read boundary as the required default,
  with registered insertion as a documented opt-in. This matches the gem5
  reference Section 3.7.1. Good.

- **[Correct] Reset/initialisation is present** (Section 6.4) though incomplete
  (see 1.3). The init ordering cross-reference to FreeList/RenameMap is absent but
  can be inferred; the gem5 reference Section 2.17 gives the full ordering if
  needed.

## 5. Conciseness & Clarity

- **[Good] Dead/legacy interfaces correctly omitted.** `stalls[tid].commit` (dead
  in gem5, per `rename.hh:421` and the gem5 reference Section 2.13),
  `serializeOnNextInst` (eliminated by `bc_serialize_after_active`),
  `rename_to_commit` (superseded by direct ROB insert), and `removeFromHistory()`
  (replaced by Commit-owned reclamation) are all correctly omitted or explicitly
  noted as eliminated. The spec is lean.

- **[Good] Change-history commentary is appropriately absent.** The gem5
  reference's "[RESOLVED]" notes, review-issue cross-references, and extensive
  rationale blocks are trimmed to the essential. The CL spec keeps the
  load-bearing deviations (ROB-owned history, Commit-owned FIP drain,
  `bc_serialize_after_active`) and drops the rest.

- **[MINOR] `rmap_can_rename_result` description could cross-reference the loop.**
  Section 1.3 (line 78) describes it as "for the first instruction," which is
  correct for `canRenamePreCheck()`, but a reader of Section 3.2's per-instruction
  `canRename(inst)` call will be confused. A parenthetical "(pre-check; the
  per-instruction check inside the loop re-evaluates per-class availability after
  same-cycle allocations)" would clarify.

- **[MINOR] Section 3.5 WAW references `isAlwaysReady()` without definition.** The
  term is load-bearing (it distinguishes serializing from non-serializing
  fixed-mapping misc regs) but is only defined in the Scoreboard spec. A one-line
  footnote pointing to the Scoreboard spec would help, matching the gem5
  reference's cross-reference style.

- **[Good] Parameter table (Section 7) is complete and well-annotated**, including
  the optional checkpoint parameters and the FIP drain-width guarantee. The
  `MaxCheckpoints` note tying it to FreeList `NumCheckpoints` for atomic save is a
  useful correctness hint.

- **No redundant or duplicated information** was found. The three data-flow
  diagrams (Section 5) complement rather than repeat the pseudocode (Section 3).

## Action Items

1. **[MAJOR]** Add `cmt_fip_full` to the CL Commit spec Section 1.5 FIP interface
   (and to the O3_Control_Spec inter-block signal inventory), OR replace Rename's
   reliance on it with a Rename-internal staging buffer + walk-stall mechanism.
   Resolve the direction chosen across all three specs.

2. **[MAJOR]** Add `rmap_bypass_stall` to the CL Rename spec Section 1.3 consumed
   signals (RenameMap → Rename), and describe its effect on the rename loop (hold
   bundle for one cycle when the bypass write buffer is full).

3. **[MAJOR]** Fix Section 3.8 squash-abort: remove "clear `freeingInProgress`
   entries accumulated for this thread" (Commit-owned, Rename cannot clear it).
   Replace with either a `cmt_fip_clear` request signal or a statement that
   partially-written FIP entries are drained by Commit on the new squash's
   completion.

4. **[MAJOR]** Add `loadsInProgress[tid]`, `storesInProgress[tid]`,
   `freeEntries[tid]`, and `emptyROB[tid]` to the Section 2.1 state table, marked
   optional/conditional on the non-bypass path; add corresponding reset values to
   Section 6.4.

5. **[MINOR]** State in Section 3.8 that `bc_rename_rob_squashing[tid]` gates new
   instruction processing for the squashed thread during the walk.

6. **[MINOR]** Clarify the per-instruction `canRename()` mechanism in Section 3.2
   (how it relates to `rmap_can_rename_result` and same-cycle allocation
   accounting via the bypass write buffer).

7. **[MINOR]** Add a `CombinationalOccupancyReadback` boolean parameter to Section
   7 selecting bypass vs non-bypass (shadow-counter) mode.

8. **[MINOR]** Reconcile the ROB spec's "must accept every beat" with Rename's
   `cmt_fip_full` walk back-pressure (qualify the ROB statement or move
   back-pressure into the ROB walk controller).

9. **[MINOR]** Add `rmap_set_thread` to the RenameMap spec Section 2.1 request
   table (or document that thread is implied by per-thread instantiation).

10. **[MINOR]** Add the optional `fl_ckpt_*` checkpoint signals to Section 1.4 (or
    explicitly scope Section 1.4 to the allocation interface and forward-reference
    Section 3.9).

11. **[MINOR]** Restate the walk direction (tail → squash point) in Section 3.8
    pseudocode; add a one-line partial-rename/partial-insert no-rollback note to
    Section 3.2.

12. **[MINOR]** Reconcile the FSM table (Section 6.3) SerializeStall exit
    condition with Section 3.6 (include the `instsInProgress==0` non-bypass
    clause).

13. **[MINOR]** Mention the streaming-drain-with-back-pressure FIP sizing
    alternative in Section 7 and state which block enforces
    `FreeInProgressDrainWidth`.

14. **[MINOR]** Type `insts`/`skidBuffer` as deque (or describe the head-insert
    mechanism) to remove the `push_front`-on-FIFO software-ism.
