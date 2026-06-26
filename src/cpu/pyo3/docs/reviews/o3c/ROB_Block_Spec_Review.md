# ROB Block Spec — Review

> **Spec under review:** `block_spec_cl/ROB_Block_Spec.md`
> **gem5 reference:** `block_spec_gem5/ROB_Block_Spec.md`, `src/cpu/o3/rob.{hh,cc}`
> **Upper-level spec:** `block_spec_cl/O3_Control_Spec.md`

## Summary

**PASS WITH MINOR ISSUES.** The CL ROB spec is a clean, appropriately concise
cycle-level description that correctly captures the core ROB semantics
(per-thread circular SRAM, insert/retire/squash/walk, SMT policies, two-phase
SRAM schedule). It matches the actual `rob.cc` behavior in several places where
the gem5 *block* spec diverges — most notably the squash `tail_ptr`/`count`
non-update during `doSquash()` (Section 3.5 note is accurate against
`rob.cc:300-382`) and the head-pointer short-circuit for `clear canCommit`
(Section 3.4). However, there are three issues that should be addressed before
freezing the spec for RTL: (1) a correctness gap in `rob_youngest_seqnum`
updates on squash / `squashAll` (no mechanism for Commit to update it), (2) a
missing SRAM port-count specification (only a half-phase schedule is given,
with no minimum 2R/3W or 2R/2W statement), and (3) a width mismatch with the
sibling Rename spec on `rob_is_full` / `rob_is_empty` (per-thread vector here,
scalar there). Several smaller coverage gaps (thread-exit squash override,
`resetEntries()` on thread change, checkpointing cross-reference) are also
flagged.

## 1. Coverage

### 1.1 Functionality

- **`rob_youngest_seqnum` squash/`squashAll` update path — MISSING [MAJOR].**
  Section 1.6 (line 103) and Section 3.1 (line 226) describe `youngest_seqnum`
  being updated only on insert. The gem5 reference (Section 2.2 of the gem5
  block spec, with C++ refs `commit.cc:818` and `commit.cc:515`) documents two
  additional update scenarios: (2) on IEW squash it is set to the
  squash-causing instruction's seqnum, and (3) on `squashAll()` it is reset to
  `lastCommitedSeqNum`. The CL spec gives Commit no interface to write this
  register — `rob_squash_seqnum` (Section 1.5) is the squash *boundary*, not
  the new youngest value. After a squash the squashed entries remain in the
  ROB draining through retire, so `youngest_seqnum` stays stale (pointing at a
  squashed/invalid entry). This breaks the squash-validation invariant
  (`squashedSeqNum <= youngestSeqNum`, `commit.cc:788`) that the spec itself
  cites at line 103. The spec must either (a) add a Commit-driven write path
  for `youngest_seqnum` with dual-writer arbitration (as the gem5 block spec
  does), or (b) define `youngest_seqnum` as derived from the youngest
  *non-squashed* entry and specify how that is computed.

- **Thread-exiting squash override — MISSING [MINOR].** `rob.cc:325-328`
  bypasses `squashWidth` when `cpu->isThreadExiting(tid)`, squashing all
  remaining entries in a single cycle. The CL spec Section 3.5 and Section 7
  (`SquashWidth` parameter, line 506) do not mention this override. For
  thread-exit / drain correctness this fast path should be documented.

- **`resetEntries()` on thread activation/deactivation — MISSING [MINOR].**
  The gem5 spec Section 2.9 and `rob.cc:149-163` recompute `maxEntries[tid]`
  when the active thread set changes (Partitioned re-partitions; Threshold
  expands a single active thread to full `ROBSize`). The CL spec Section 2.3
  and Section 6.3 (reset table) do not describe this dynamic recomputation —
  Section 6.3 only covers power-on reset. SMT thread bring-up/teardown
  behavior is unspecified.

- **Squash source aggregation note — MISSING [MINOR].** The gem5 spec
  Section 2.7.1 notes the ROB is source-agnostic: branch-mispredict,
  memory-violation, fault, TC-write, and `SquashAfter` squashes all arrive via
  the same `rob_squash_req` interface. The CL spec Section 1.5 / 3.5 does not
  state this. A one-line note would prevent an implementer from expecting
  distinct squash-type inputs.

- **`SquashCheckpointInterval` / per-branch checkpointing — MISSING [MINOR].**
  The gem5 spec Section 6 makes checkpointing mandatory for `ROBSize > 64` and
  documents the ROB's role in bounding walk distance. The CL spec Section 7
  has no `SquashCheckpointInterval` parameter and no cross-reference to the
  top-level spec's checkpointing requirement. Even if checkpointing is owned
  by Rename, the ROB spec should cross-reference it because it bounds the
  recovery-walk latency assumed in Section 4.1.

- **`freeingInProgress` (FIP) interaction — COVERED at data-flow level
  [MINOR].** Section 1.4 carries `rob_squash_walk_new_phys_reg` and Section
  5.2 shows Rename pushing `new_phys_reg` to `freeingInProgress` and Commit
  draining it. This is sufficient for the ROB's role (it only *provides* the
  walk data). However, the spec does not cross-reference the Rename spec's
  per-entry FIP-write protocol (`cmt_fip_write_*`, Rename spec Section 1.8) or
  the Commit spec's three-phase FIP drain (Commit spec Section 2.3). A
  cross-reference pointer would aid the implementer.

- **Interrupt / serialization at ROB head — PARTIALLY COVERED [MINOR].**
  Section 2.2 stores `serialize_after` and notes Commit uses it for
  `bc_serialize_after_active`. Interrupt-safe-head detection is a Commit
  responsibility and is correctly out of scope for the ROB, but the spec does
  not note that the head's `robhi_status`/fault fields feed Commit's
  interrupt-eligibility check. Acceptable, but a one-line note would help.

- **All other core functionality — COVERED.** Insert, head read, retire
  (including squashed-drain), WB update, clear canCommit, squash invalidation
  walk, recovery walk, find-by-seqnum, free-entry query, SMT partitioning, and
  full/empty conditions are all present and correct.

### 1.2 Interfaces

- **`rob_is_full` / `rob_is_empty` width inconsistency with Rename spec
  [MAJOR].** This spec Section 1.2 (lines 35-36) defines both as per-thread
  vectors `rob_is_full[MaxThreads]` / `rob_is_empty[MaxThreads]` (width
  `MaxThreads`), with Rename selecting its thread's bit. The sibling
  `Rename_Block_Spec.md` Section 1.6 (lines 139-140) declares the *same*
  signals as scalar (`rob_is_full | 1`, `rob_is_empty | 1`). One of the two
  specs must change. The CL ROB spec is consistent with `O3_Control_Spec.md`
  Section 2.4 (per-thread vectors), so the Rename spec is the outlier — but
  the ROB spec should explicitly note the per-thread-vector convention and
  that the scalar seen by Rename is `rob_is_full[rob_insert_thread]`.

- **`rob_squash_ack` vs `rob_squash_done` naming [MINOR].** The gem5 block
  spec uses `rob_squash_ack` (1-bit, Section 3.6). The CL spec uses
  `rob_squash_done[MaxThreads]` (Section 1.6, line 98). The CL naming is
  consistent with `O3_Control_Spec.md` (line 188) and `Commit_Block_Spec.md`
  (line 56), so it is the correct CL convention — but the spec should note
  the rename vs the gem5 reference to avoid confusion when cross-reading.

- **`rob_free_entries` width: per-thread vector vs scalar [MINOR].** This
  spec exposes `rob_free_entries[MaxThreads]` to Commit (Section 1.6, line
  100) and a scalar `rob_free_entries` to Rename (Section 1.2, line 34). The
  gem5 block spec uses a scalar in both directions (Section 3.2 / 3.6). The
  CL convention is internally consistent (matches `O3_Control_Spec.md`
  Section 2.4) but differs from the gem5 reference; a note would help.

- **`rob_head_inst` sub-fields not enumerated [MINOR].** Section 1.6 (line
  90) says only "Maps to top-spec `robhi_*` bundle, including `robhi_status`".
  The gem5 spec Section 4.1 enumerates all `robhi_*` fields. Deferring to the
  top spec is acceptable for a CL model, but the spec should at least list the
  load-bearing fields (`robhi_status`, `robhi_can_commit`, `robhi_fault`,
  `robhi_seqnum`, `robhi_prev_phys_reg`, `robhi_phys_dest_reg`) so an
  implementer does not have to chase the top spec.

- **Squash handshake constraints not explicit [MINOR].** Section 3.5 and the
  FSM (Section 6.2, line 477) describe restart-on-new-squash, which matches
  `rob.cc` (unconditional reset of `squashIt`/`squashedSeqNum`). But the spec
  does not state the request/ack timing relationship (`rob_squash_done`
  asserted `ceil(num_squashed/SquashWidth)` cycles after `rob_squash_req`,
  same-cycle only for the empty-ROB fast path) as explicitly as the gem5 spec
  Section 2.7.4. The timing is implicit in Section 4.1 but should be stated
  with the interface.

- **All other interfaces — COVERED.** Insert req/resp, squash walk req/resp
  (including `rob_squash_walk_abort`), Commit read/retire/squash/find/clear,
  and the WB update bus are all present with widths and directions.

### 1.3 States

- **`walk_ptr[tid]` and `squash_it[tid]` reset values — MISSING [MINOR].**
  Section 6.3 (reset table, lines 483-492) lists reset values for
  `head_ptr`, `tail_ptr`, `count`, `maxEntries`, `rob_status`,
  `done_squashing`, `squashed_seqnum`, `youngest_seqnum` — but omits
  `walk_ptr[tid]` and `squash_it[tid]` (both declared in Section 2.1, lines
  142-143). The gem5 spec Section 2.1 reset note clears `squashIt`. These
  should be reset to 0 (or marked "don't-care while `rob_status == Idle`").

- **`done_squashing[tid]` reset to 1 — CORRECT.** Section 6.3 sets
  `done_squashing[tid] ← 1` on reset, matching `rob.cc:111`
  (`doneSquashing[tid] = true`). Good — this is a subtle point (reset to
  *true*, not false) and the spec gets it right.

- **All other state — COVERED.** Per-thread pointers, counts, FSM state,
  squash iterators, and `youngest_seqnum` are all declared in Section 2.1.

## 2. Control / Data Flow Correctness

- **Squash `tail_ptr`/`count` non-update — CORRECT [INFO].** Section 3.5
  keeps `tail_ptr`/`count` unchanged during squash and drains squashed
  entries through retire. The note at lines 332-333 correctly states this
  matches `rob.cc` (`doSquash()` only calls `setSquashed()`/`setCanCommit()`
  at `rob.cc:343-345`; `threadEntries` is decremented only in
  `retireHead()` at `rob.cc:249`). The gem5 *block* spec's claim that
  `tail_ptr`/`count` are updated at squash completion is the block spec's own
  hardware optimization, not C++ behavior. The CL spec is correct here.

- **Recovery walk direction (youngest→oldest) — CORRECT but under-justified
  [MINOR].** Section 3.6 walks from `(tail_ptr-1)` backward, i.e.
  youngest→oldest, and the note at line 366 correctly states this matches
  `Rename::doSquash()` in gem5. The gem5 *block* spec instead walks
  older→newer; both are functionally equivalent because no agent reads the
  speculative map during recovery. The note is accurate. However, the spec
  does not state the termination *correctness* requirement: because the walk
  uses a `seqnum <= start_seqnum` comparison (line 351) rather than a pointer
  comparison, it implicitly assumes seqnums are monotonic within the live ROB
  range. This holds in normal operation but should be stated as a precondition.

- **Same-direction invalidation + recovery walks — CORRECT but unstated
  ordering [MINOR].** Both the squash invalidation walk (Section 3.5,
  `squash_it` from `tail-1`, decrementing) and the recovery walk (Section
  3.6, `walk_ptr` from `tail-1`, decrementing) proceed youngest→oldest — the
  *same* direction. This differs from the gem5 block spec, where they go in
  opposite directions. The CL spec is safe because (a) Section 3.5 (line 331)
  states the invalidation walk only modifies `is_squashed`/`can_commit` and
  preserves register-mapping fields, and (b) the two-phase schedule
  (Section 4.2) puts invalidation writes in the first half-cycle and recovery
  reads in the second. But the spec never explicitly states that *both walks
  may target the same entry in the same cycle* and that correctness relies on
  (i) field preservation + (ii) the half-cycle write/read split. This
  ordering argument should be made explicit, since it is the load-bearing
  correctness guarantee for the same-direction design.

- **Empty-ROB squash fast path — CORRECT.** Section 3.5 (lines 299-300)
  asserts `rob_squash_done[tid] = 1` immediately when `count[tid] == 0`,
  matching `rob.cc:456-462` (`squash()` returns early when `isEmpty(tid)`).

- **`clear canCommit` head_ptr short-circuit — CORRECT.** Section 3.4 (line
  288) uses `rob_entry[head_ptr[tid]]` directly rather than an associative
  lookup. This matches the mandated optimization in the gem5 spec Section
  2.6.3 (GLM-4 resolution). Good — the CL spec gets this right where a naive
  reading of the interface (which carries `rob_clear_can_commit_seqnum`)
  might suggest a CAM lookup.

- **Squashed entry drain consuming commit bandwidth — CORRECT.** Section 3.2
  retire loop (lines 254-265) retires squashed entries (`is_squashed` branch,
  line 255) within the same `commitWidth`-bounded loop, matching gem5's
  commit loop where squashed entries count against bandwidth.

- **`rob_squash_walk_abort` generation — UNDER-SPECIFIED [MINOR].** Section
  1.4 (line 61) and Section 3.6 (line 364) mention the abort pulse, and the
  FSM (Section 6.2, line 477) says a new squash restarts the walk. But the
  spec does not state that in the abort cycle `rob_squash_walk_done` is
  de-asserted and `rob_squash_walk_valid[]` is de-asserted (no valid data in
  the abort cycle), nor the exact generation condition
  (`rob_squash_req && walk_in_progress[tid]`). The gem5 spec Section 2.7.5
  specifies this; the CL spec should add it.

## 3. Internal & Cross-Spec Consistency

### 3.1 Internal Consistency

- **Internally consistent.** No contradictions found between Sections 1-7.
  The `status` field being "derived" (Section 2.2, line 181) rather than
  independently stored is a deliberate, internally consistent choice — the
  FSM (Section 6.1) and the squash walk (Section 3.5) only ever modify
  `is_squashed`/`can_commit`, from which `status` is derived, so there is no
  state-divergence risk.

- **`rob_squash_walk_start_seqnum` semantics — consistent.** Section 1.3
  (line 46) says the walk "begins at the first entry with `seqnum >
  start_seqnum`", and Section 3.6 (line 351) terminates when
  `seqnum <= rob_squash_walk_start_seqnum`. Consistent.

### 3.2 Consistency with O3_Control_Spec

- **`rob_squash_done[MaxThreads]` — CONSISTENT.** CL ROB spec Section 1.6
  (line 98) matches `O3_Control_Spec.md` Section 2.4 (line 188) and
  `Commit_Block_Spec.md` Section 1.2 (line 56). Good.

- **`rob_entries_changed[MaxThreads]` — CONSISTENT.** CL ROB spec Section 1.6
  (line 102) matches `O3_Control_Spec.md` Section 2.4. The note that it
  drives `bc_used_rob` is consistent with `Commit_Block_Spec.md` Section 1.6
  (line 114).

- **`rob_free_entries[MaxThreads]` — CONSISTENT.** CL ROB spec Section 1.6
  (line 100) matches `O3_Control_Spec.md` Section 2.4 (per-thread vector).

- **`bc_rob_squashing` relationship — NOT DOCUMENTED [MINOR].** The
  `O3_Control_Spec` and `Commit_Block_Spec` (lines 328, 437) use
  `bc_rob_squashing[tid]` as the backward-bus squash-in-progress signal,
  produced by Commit from the ROB's `rob_squash_done`/`rob_status`. The CL
  ROB spec never mentions `bc_rob_squashing` or that Commit translates
  `rob_status == ROBSquashing` into it. A one-line note in Section 1.6 or
  Section 6 would close the loop for the implementer.

- **`rob_is_empty` vs `bc_rob_empty` — NOT distinguished [MINOR].** The
  gem5 spec Section 2.10 carefully distinguishes the structural
  `rob_is_empty[tid]` (`count==0`) from Commit's `bc_rob_empty` (four-way
  conjunction including store-WB guards). The CL ROB spec only defines
  `rob_is_empty`; it does not warn against conflating it with `bc_rob_empty`.
  Since `bc_rob_empty` is Commit's signal, this is mostly out of scope, but a
  one-line "do not confuse with `bc_rob_empty`" note (as the gem5 spec has)
  would prevent a common implementation error.

## 4. Hardware Implementation Friendliness

- **SRAM port count not specified [MAJOR].** Section 4.2 gives a two-phase
  write/read schedule and a write-priority ordering, but never states the
  *minimum port count* (the gem5 spec Section 2.11 specifies 2R/3W minimum,
  or 2R/2W with half-cycle time-multiplexing, with a per-port assignment
  table). For an RTL implementer the port count is a primary architectural
  decision. The spec should add a port table mapping: read port 1 → Commit
  head read, read port 2 → recovery walk, write port 1 → Rename insert,
  write port 2 → WB update + clear canCommit (time-multiplexed), write port
  3 → squash invalidation.

- **WB→ROB associative lookup approaches not detailed [MINOR].** Section 3.3
  (line 269) mentions "direct index computation or CAM lookup" and sets
  `WB_ROB_LOOKUP_LATENCY = 0`. For a CL model with latency 0 this is
  sufficient, but the spec gives no guidance on the three approaches
  (direct-index, CAM, SRAM index array) and their area/timing trade-offs,
  nor the sharing of lookup hardware across WB-update / find / clear-canCommit.
  The `WB_ROB_LOOKUP_LATENCY` parameter (Section 7, line 514) is listed but
  its only allowed value in the CL model is 0. Acceptable for CL; flag for
  RTL follow-on.

- **Recovery-walk response bus bandwidth not quantified [MINOR].** The
  `rob_squash_walk_*` response (Section 1.4) carries
  `SquashWidth × MaxDestRegs` entries of `arch_reg`/`prev_phys_reg`/`new_phys_reg`
  per cycle — for typical parameters this is ~1.6 Kbits/cycle (per the gem5
  spec Section 3.4). The CL spec lists `WALK_DEST_SERIALIZATION = 1`
  (Section 7, line 515) but does not explain that this serializes dest regs
  to reduce bus width at `MaxDestRegs×` latency cost. A note would help the
  implementer size the walk bus.

- **Dynamic SMT round-robin rotation requirement not stated [MINOR].**
  Section 2.3 (line 203) says "arbitrated round-robin; an empty thread
  requesting insertion takes priority." The gem5 spec Section 2.9.1 adds that
    the round-robin pointer must rotate *every cycle* (not only on insert
  cycles) to prevent priority starvation. This requirement is not in the CL
  spec.

- **SMT SRAM bank conflict handling not addressed [MINOR].** Section 2.1
    acknowledges that "a real RTL implementation may instead use per-thread
  SRAM banks" but does not discuss bank-conflict resolution for the Dynamic
  policy (where multiple threads may hit the same bank). The gem5 spec
  Section 2.9.1/2.11 covers this. For a CL model the logical indexing is
  sufficient, but the spec should note that RTL banking requires conflict
  arbitration.

- **Reset / initialization — mostly complete.** Section 6.3 covers the main
  state elements (with the `walk_ptr`/`squash_it` omission noted in 1.3).
  The statement that "SRAM contents need not be zeroed" (line 494) is
  correct and hardware-friendly.

- **No software-isms.** The spec correctly avoids linked lists, dynamic
  structures, and pointers — all state is fixed-width registers/SRAM with
  integer indices. Good.

## 5. Conciseness & Clarity

- **Appropriately concise.** The CL spec is ~523 lines vs the gem5 block
  spec's ~1600+ lines. The condensation is well-judged: it retains all
  load-bearing pseudocode and signal tables while dropping the gem5 spec's
  extensive change-history commentary, review-issue-resolution log, and
  repeated cross-references. This is the right level for a CL implementation
  spec.

- **Deviation notes are useful, not bloat.** The two "Note on gem5 block
  spec variant" (Section 3.5, lines 332-333) and "Note on walk direction"
  (Section 3.6, line 366) blocks are brief and directly justify deviations
  from the gem5 reference with C++ line references. They should be retained.

- **Section 5 (Major Data Flows) — clear and valuable.** The three flow
  diagrams (normal operation, squash recovery, non-speculative scheduling)
  crisply capture the cross-block interactions. Good.

- **Parameter table (Section 7) — clean.** Defaults and ranges are
  sensible. Minor: `commitWidth` (lowercase `c`) vs `InsertWidth` /
  `SquashWidth` (capitalized) is a minor style inconsistency.

- **No legacy/dead interfaces.** The spec does not carry the gem5 spec's
  `rob_clear_can_commit_ack` "retained for documentation only" row — it
  simply omits the unimplemented ack, which is cleaner.

## Action Items

1. **[MAJOR]** Add a Commit-driven write path (or a defined derivation rule)
   for `rob_youngest_seqnum` covering IEW-squash update (set to
   `rob_squash_seqnum`) and `squashAll` reset (set to `lastCommitedSeqNum`),
   with dual-writer arbitration if the register remains ROB-owned. Currently
   only insert-time updates are specified (Section 1.6, 3.1), leaving the
   register stale after any squash and breaking the squash-validation
   invariant cited at line 103.

2. **[MAJOR]** Add an explicit SRAM port-count specification to Section 4
   (minimum 2R/3W, or 2R/2W with half-cycle multiplexing) with a per-port
   assignment table mapping each agent (insert, WB update, clear canCommit,
   squash invalidation, head read, recovery walk) to its port. The half-cycle
   schedule in Section 4.2 is necessary but not sufficient for RTL.

3. **[MAJOR]** Reconcile the `rob_is_full` / `rob_is_empty` width mismatch
   with `Rename_Block_Spec.md` Section 1.6 (scalar `1` there vs
   `[MaxThreads]` here). Either update the Rename spec to the per-thread
   vector, or add an explicit note in this spec that Rename observes the
   scalar `rob_is_full[rob_insert_thread]` projection. The CL ROB spec's
   per-thread-vector form is correct (matches `O3_Control_Spec.md`).

4. **[MINOR]** Add `walk_ptr[tid]` and `squash_it[tid]` reset values to the
   Section 6.3 reset table (reset to 0, or mark don't-care while
   `rob_status == Idle`).

5. **[MINOR]** Document the thread-exiting squash override (`SquashWidth`
   bypass, single-cycle full squash) in Section 3.5 / Section 7, referencing
   `rob.cc:325-328`.

6. **[MINOR]** Document `resetEntries()` recomputation of `maxEntries[tid]`
   on thread activation/deactivation in Section 2.3 or Section 6.3,
   referencing `rob.cc:149-163`.

7. **[MINOR]** Add an explicit ordering argument to Section 3.5/3.6 stating
   that the same-direction (youngest→oldest) invalidation and recovery walks
   are safe because (a) invalidation preserves register-mapping fields and
   (b) the two-phase schedule separates invalidation writes (first half) from
   recovery reads (second half). This is the load-bearing correctness
   guarantee and is currently only implicit.

8. **[MINOR]** Specify `rob_squash_walk_abort` generation logic
   (`rob_squash_req && walk_in_progress[tid]`) and state that in the abort
   cycle `rob_squash_walk_done` and `rob_squash_walk_valid[]` are
   de-asserted (no valid data in the abort cycle).

9. **[MINOR]** Add a one-line note that the ROB is squash-source-agnostic
   (all squash types arrive via `rob_squash_req`), and a note relating
   `rob_status`/`rob_squash_done` to Commit's `bc_rob_squashing` backward-bus
   signal.

10. **[MINOR]** Distinguish `rob_is_empty` (structural) from `bc_rob_empty`
    (Commit's four-way conjunction) with a one-line "do not confuse" note,
    and note the `rob_squash_ack` (gem5) vs `rob_squash_done` (CL) naming
    difference for cross-readers.

11. **[MINOR]** Add a cross-reference to the top-level spec's
    `SquashCheckpointInterval` requirement (mandatory for `ROBSize > 64`)
    and to the Rename spec's FIP-write protocol (`cmt_fip_write_*`) and the
    Commit spec's three-phase FIP drain, so the recovery-walk latency
    assumptions and FIP lifecycle are anchored.

12. **[MINOR]** State the round-robin pointer rotation requirement for
    Dynamic SMT (rotate every cycle, not only on insert) and the seqnum
    monotonicity precondition for the recovery walk's `seqnum`-based
    termination.
