# ROB Block — Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3c/ROB_Block_Spec_Review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/ROB_Block_Spec.md`
> Evidence base: gem5 C++ (`src/cpu/o3/rob.cc`, `rob.hh`, `commit.cc`), gem5 block spec (`src/cpu/pyo3/docs/block_spec_gem5/ROB_Block_Spec.md`), sibling CL specs (Rename, RenameMap, FreeList, Commit), parent `O3_Control_Spec.md`, implementation context `docs/changes/o3_control/CONTEXT.md`.

## Verdict

**ACCEPT WITH FIXES.** The CL ROB spec is a faithful, appropriately concise cycle-level
description that correctly follows gem5 C++ behavior in several places where the
gem5 *block* spec diverges — most notably the `doSquash()` write-only-`status`/`can_commit`
semantics with `tail_ptr`/`count` left unchanged (§3.5, validated against
`rob.cc:300-382`), the `clear canCommit` head-pointer short-circuit (§3.4), and the
empty-ROB squash fast path (§3.5, validated against `rob.cc:456-462`). All twelve review
action items are addressed below; **three are MAJOR** — Issue 1 (`rob_youngest_seqnum`
squash/`squashAll` write path MISSING), Issue 2 (SRAM port count MISSING), and
Issue 3 (`rob_is_full`/`rob_is_empty` width mismatch with Rename spec, CROSS-BLOCK) —
plus an additional **CROSS-BLOCK BLOCKER** discovered during validation: the
`rob_youngest_seqnum` *ownership* contradiction between this spec (which says it
"replaces Commit's internal `youngestSeqNum`") and `Commit_Block_Spec.md` §2.1
(which still lists `youngestSeqNum[tid]` as Commit state). The CONTEXT.md records a
related implementation gap: the ROB CL uses the **Pure Pending-Process Pattern**
(`@update_ff` applies writes directly), giving **1-cycle WB→commit latency**, not
the 0-cycle same-cycle latency that §4.1 of this spec advertises. The spec must be
updated to match the implementation choice (or the implementation gap tracked).

All other findings are MINOR/NIT and cleanly resolvable within the ROB spec, with
concrete proposed edits below. The CL spec follows gem5 C++ over the gem5 block spec
in the cases the review flags (squash `tail_ptr`/`count`, walk direction); these
choices are validated against the C++ evidence and **should be retained**.

---

## Issue-by-Issue Analysis

### Issue 1 — `rob_youngest_seqnum` squash/`squashAll` update path MISSING [MAJOR]

- **Review claim**: §1.6 (line 103) and §3.1 (line 226) describe `youngest_seqnum`
  being updated only on insert. The gem5 reference documents two additional update
  scenarios: IEW squash (set to `squashed_inst`) and `squashAll()` reset (set to
  `lastCommitedSeqNum`). The CL spec gives Commit no interface to write this
  register. After a squash the squashed entries remain in the ROB draining through
  retire, so `youngest_seqnum` stays stale, breaking the squash-validation invariant
  (`squashedSeqNum <= youngestSeqNum`, `commit.cc:788`) cited at line 103.
- **Validity**: **Valid.** C++ evidence:
  - `commit.cc:1318` — insert-time update by Commit (`youngestSeqNum[tid] = inst->seqNum`).
  - `commit.cc:818` — IEW-squash update by Commit (`youngestSeqNum[tid] = squashed_inst`).
  - `commit.cc:515` — `squashAll()` reset (`youngestSeqNum[tid] = lastCommitedSeqNum[tid]`).
  - `commit.cc:788` — validation `fromIEW->squashedSeqNum[tid] <= youngestSeqNum[tid]`.
  The CL spec moves ownership to the ROB (because Rename inserts directly), but
  only specifies the insert-time update. The other two writers are missing. After
  any IEW squash or `squashAll`, the ROB-owned `youngest_seqnum` would point at a
  squashed (or already-retired) entry, and the next IEW squash's age validation
  would compare against a stale value.
- **HW adaptation assessment**: Moving `youngestSeqNum` ownership from Commit to
  the ROB is a **legitimate** hardware-adaptation — since Rename inserts directly
  (no Commit indirection), the ROB is the natural owner of the live-ROB youngest.
  The gem5 *block* spec already documents the dual-writer arbitration
  (`rob_squash_req` priority over insert in the conflict cycle, lines 114-128 of
  the gem5 spec). This arbitration is HW-friendly: a single write-enable mux in
  front of the `youngest_seqnum` register, selected by `rob_squash_req`.
- **Recommendation**: **ACCEPT WITH FIX.** Add a §3.5 addendum specifying the two
  additional update scenarios with dual-writer arbitration, mirroring the gem5
  block spec's table (lines 120-128 of the gem5 spec).
- **Proposed spec change**: Insert a new subsection after §3.5 (Squash) —
  "§3.5.1 `youngest_seqnum` Update on Squash":

  > When `rob_squash_req` is asserted, the ROB overrides the insert-time update
  > of `youngest_seqnum[tid]` with the value Commit drives on
  > `rob_squash_seqnum`. The dual-writer arbitration rule is:
  > **Commit's squash-time update takes priority over the ROB's insert-time
  > update in the same cycle.** Since `rob_squash_req` stalls Rename (via
  > `bc_rob_squashing`), no insert occurs during active squash processing, so
  > the dual-writer conflict window is the single cycle when squash is initiated
  > while an insert is also in flight; in that cycle the squash update wins
  > because the inserted instruction will be squashed anyway.
  >
  > **Update scenarios:**
  >
  > | # | Scenario | Trigger | Value written | Priority |
  > |---|----------|---------|---------------|----------|
  > | 1 | ROB insert | `rob_insert_req_valid` | `rob_insert_inst[i].seqnum` | Lowest |
  > | 2 | IEW squash | `rob_squash_req` (IEW-initiated) | `rob_squash_seqnum` (squash-causing inst's seqnum) | Highest |
  > | 3 | `squashAll` | `rob_squash_req` (thread exit/reset) | `lastCommitedSeqNum[tid]` (driven by Commit on `rob_squash_seqnum`) | Highest |
  >
  > Scenarios 2 and 3 both arrive via `rob_squash_req`; Commit drives the
  > appropriate seqnum on `rob_squash_seqnum` for each case. The invariant
  > `squashedSeqNum <= youngestSeqNum` (gem5 `commit.cc:788`) must hold after
  > every update.

  Also update §1.6 (line 103) to: *"Per-thread sequence number of the most
  recently inserted (or squash-updated) instruction; replaces Commit's internal
  `youngestSeqNum`. Updated on insert (§3.1) and on `rob_squash_req` (§3.5.1)."*

### Issue 2 — SRAM port count not specified [MAJOR]

- **Review claim**: §4.2 gives a two-phase write/read schedule and write priority,
  but never states the minimum port count (gem5 §2.11 specifies 2R/3W minimum, or
  2R/2W with half-cycle multiplexing, with a per-port assignment table).
- **Validity**: **Valid.** §4.2 (lines 401-408) lists phase contents and write
  priority but no port count. For RTL implementers the port count is a primary
  architectural decision and must be in the spec.
- **HW adaptation assessment**: The gem5 block spec's port table (lines 754-764
  of the gem5 spec) is well-formed and HW-friendly; the CL spec should adopt it
  verbatim (with the CL-naming adjustments: `rob_squash_done` instead of
  `rob_squash_ack`). The three-stream worst case (insert + WB + squash
  invalidation) requires 3W in the active-squash cycle; with half-cycle
  multiplexing, 2W suffices in steady state.
- **Recommendation**: **ACCEPT WITH FIX.** Add a port-count table to §4.2.
- **Proposed spec change**: Insert into §4.2 after the existing phase table:

  > **Minimum SRAM ports: 2R/3W** (or 2R/2W with half-cycle time-multiplexing).
  >
  > | Port | Consumer | Direction | Bandwidth |
  > |------|----------|-----------|-----------|
  > | Read port 1 | Commit head read | Read | 1 entry/cycle (head pointer) |
  > | Read port 2 | Recovery walk | Read | Up to `SquashWidth` entries/cycle |
  > | Write port 1 | Rename insert | Write | Up to `InsertWidth` entries/cycle |
  > | Write port 2 | WB update + Commit clear canCommit | Write | Up to `MaxWidth + 1` entries/cycle (time-multiplexed: WB first half-cycle, clear canCommit second half-cycle if needed) |
  > | Write port 3 | Squash invalidation | Write | Up to `SquashWidth` entries/cycle |
  >
  > A minimum 2R/3W configuration supports all agents without time-multiplexing.
  > With the half-cycle schedule above, 2R/2W is sufficient by sharing write port
  > 2 between WB update and squash invalidation across half-cycle phases. The
  > three-stream worst case (insert + WB + squash) is conservative because Rename
  > is stalled during active squash (`bc_rob_squashing`), so `InsertWidth = 0`
  > after the squash-initiation cycle.

### Issue 3 — `rob_is_full`/`rob_is_empty` width mismatch with Rename CL spec [MAJOR — CROSS-BLOCK]

- **Review claim**: This spec §1.2 (lines 35-36) defines both as per-thread
  vectors `rob_is_full[MaxThreads]` / `rob_is_empty[MaxThreads]` with width
  `MaxThreads`. The sibling `Rename_Block_Spec.md` §1.6 (lines 139-140) declares
  the same signals as scalar (`rob_is_full | 1`, `rob_is_empty | 1`). One of the
  two must change.
- **Validity**: **Valid.** Verified:
  - CL ROB §1.2 line 35-36: `rob_is_full[MaxThreads]` / `rob_is_empty[MaxThreads]`.
  - CL ROB §1.2 line 34: scalar `rob_free_entries` returned to Rename (also a
    mismatch with the per-thread `rob_free_entries[MaxThreads]` exposed to
    Commit at §1.6 line 100).
  - CL Rename §1.6 lines 138-140: scalar `rob_free_entries`, `rob_is_full | 1`,
    `rob_is_empty | 1`.
  - CL `O3_Control_Spec.md` §2.4 (lines 188-191): per-thread vector
    (`rob_squash_done[MaxThreads]`, `rob_free_entries[MaxThreads]`,
    `rob_is_empty[MaxThreads]`, `rob_entries_changed[MaxThreads]`).
  - CL `Commit_Block_Spec.md` §1.2 (lines 54-55): per-thread vector
    (`rob_free_entries[MaxThreads]`, `rob_is_empty[MaxThreads]`).
- **HW adaptation assessment**: The per-thread-vector form is correct. The
  Commit-side consumer (Commit selects one thread per cycle for commit
  arbitration) needs per-thread visibility to evaluate SMT arbitration
  (`rob_head_valid_per_thread`, `rob_is_empty[MaxThreads]`). The Rename-side
  consumer only needs the bit for its own current thread
  (`rob_is_full[rob_insert_thread]`), so Rename observes a *projection* of the
  per-thread vector. The CL ROB spec already says so for the scalar
  `rob_free_entries` (§3.8: "The scalar `rob_free_entries` returned to Rename is
  `rob_free_entries[rob_insert_thread]`"). The same projection convention
  applies to `rob_is_full` / `rob_is_empty`.
- **Recommendation**: **FLAG FOR MAIN-AGENT ARBITRATION.** Both specs are
  individually defensible (Commit-side needs the vector; Rename-side needs the
  scalar). The cleanest resolution is to **keep the ROB spec's per-thread vector
  form** (matches `O3_Control_Spec` and `Commit_Block_Spec`) and **add an
  explicit note in the ROB spec** that the scalar visible to Rename is the
  projected bit. The Rename spec should be updated to either (a) consume the
  per-thread vector and project internally, or (b) explicitly note that the
  scalar it sees is `rob_is_full[rob_insert_thread]` from the ROB spec's
  per-thread vector. Recommend (b) — it preserves the existing Rename interface
  while resolving the contradiction.
- **Proposed spec change** (ROB side): Add to §1.2:
  > **Note on per-thread-vector convention.** `rob_is_full[MaxThreads]` and
  > `rob_is_empty[MaxThreads]` are per-thread vectors consumed by Commit (which
  > performs SMT thread selection). The scalar `rob_is_full` / `rob_is_empty`
  > observed by Rename (Rename_Block_Spec §1.6) is the projected bit
  > `rob_is_full[rob_insert_thread]` / `rob_is_empty[rob_insert_thread]`,
  > following the same convention as the scalar `rob_free_entries` (§3.8).
  > Rename's scalar declaration is a projection, not a divergence.

  See Cross-Block Conflicts §1.

### Issue 4 — `walk_ptr[tid]` and `squash_it[tid]` reset values MISSING [MINOR]

- **Review claim**: §6.3 (reset table, lines 483-492) lists reset values for
  `head_ptr`, `tail_ptr`, `count`, `maxEntries`, `rob_status`,
  `done_squashing`, `squashed_seqnum`, `youngest_seqnum` but omits `walk_ptr[tid]`
  and `squash_it[tid]` (declared at §2.1 lines 142-143).
- **Validity**: **Valid.** The §6.3 reset table at lines 483-492 indeed omits
  both. The gem5 reference (block spec §2.1) clears `squashIt` on reset
  (`rob.cc:109`: `squashIt[tid] = instList[tid].end();`). For the CL SRAM model,
  the iterator values are don't-care while `rob_status == Idle`, but they
  should be initialized to a safe value (0) for RTL determinism.
- **HW adaptation assessment**: Trivial. Iterators are only meaningful while
  `rob_status == ROBSquashing` (for `squash_it`) or while a walk is in progress
  (for `walk_ptr`). Resetting to 0 is safe and deterministic.
- **Recommendation**: **ACCEPT WITH FIX.**
- **Proposed spec change**: Add two rows to the §6.3 reset table:
  > `walk_ptr[tid]` | 0 (don't-care while `rob_status == Idle`; initialized for determinism)
  > `squash_it[tid]` | 0 (don't-care while `rob_status == Idle`; initialized for determinism)

### Issue 5 — Thread-exiting squash override MISSING [MINOR]

- **Review claim**: `rob.cc:325-328` bypasses `squashWidth` when
  `cpu->isThreadExiting(tid)`, squashing all remaining entries in a single
  cycle. §3.5 and §7 (`SquashWidth` parameter) do not mention this override.
- **Validity**: **Valid.** Verified `rob.cc:325-328`:
  ```
  if (cpu->isThreadExiting(tid))
  {
      numInstsToSquash = numEntries;
  }
  ```
  The CL §3.5 per-cycle walk is hard-coded to `SquashWidth-1`; the override is
  not described.
- **HW adaptation assessment**: Legitimate C++ behavior that needs spec
  coverage. The HW implementation is straightforward: when
  `bc_thread_exiting[tid]` is asserted (Commit-side input), override the per-cycle
  walk count to `count[tid]` (the entire thread's live entries). This is a
  thread-tear-down fast path.
- **Recommendation**: **ACCEPT WITH FIX.**
- **Proposed spec change**: Add a note at the end of §3.5:
  > **Thread-exiting override.** When Commit signals that thread `tid` is
  > exiting (`bc_thread_exiting[tid]`), the per-cycle walk count is overridden
  > to `count[tid]` — all remaining live entries are squashed in a single
  > cycle, bypassing `SquashWidth`. This matches `rob.cc:325-328`
  > (`if (cpu->isThreadExiting(tid)) numInstsToSquash = numEntries;`). The
  > override only applies to the squash invalidation walk, not to the recovery
  > walk (Rename still consumes at `SquashWidth`).

  Also add `bc_thread_exiting[MaxThreads]` to the §1.5 Commit→ROB request table.

### Issue 6 — `resetEntries()` recomputation on thread activation/deactivation MISSING [MINOR]

- **Review claim**: The gem5 spec §2.9 and `rob.cc:149-163` recompute
  `maxEntries[tid]` when the active thread set changes (Partitioned re-partitions;
  Threshold expands a single active thread to full `ROBSize`). The CL §2.3 and
  §6.3 (reset table) only cover power-on reset; SMT thread bring-up/teardown is
  unspecified.
- **Validity**: **Valid.** Verified `rob.cc:149-163`:
  ```
  void ROB::resetEntries() {
      if (robPolicy != SMTQueuePolicy::Dynamic || numThreads > 1) {
          ...
  ```
  This re-partitions `maxEntries[tid]` without invalidating entries — purely a
  capacity-cap update. CL §6.3 reset table covers power-on reset only.
- **HW adaptation assessment**: The CONTEXT.md item 1 ("Dynamic SMT same-cycle
  arbitration not implemented, masked by MaxThreads=1") notes that SMT dynamics
  are not implemented, so the gap is currently masked. But the spec should still
  document the C++ behavior for future implementation.
- **Recommendation**: **ACCEPT WITH FIX.**
- **Proposed spec change**: Add a §6.4 subsection (or augment §2.3):
  > **§6.4 Thread Activation/Deactivation Reset.** When the active thread set
  > changes, the ROB recomputes `maxEntries[tid]` per §2.3 without
  > invalidating existing entries — only the per-thread capacity caps change.
  > If `count[tid]` exceeds the new `maxEntries[tid]`, no new inserts are
  > permitted until `count[tid]` drops below the new cap. This matches
  > `rob.cc:149-163` (`resetEntries()` recomputes `maxEntries[]` without
  > modifying `instList[]`).
  >
  > - **Dynamic**: `maxEntries[tid] = ROBSize` regardless of active thread count.
  > - **Partitioned**: `maxEntries[tid] = ROBSize / numActiveThreads`.
  > - **Threshold**: single active thread expands to `ROBSize`; multi-thread
  >   contracts to `smtROBThreshold`.

### Issue 7 — Same-direction invalidation+recovery walks ordering argument not explicit [MINOR]

- **Review claim**: Both the squash invalidation walk (§3.5, `squash_it` from
  `tail-1`, decrementing) and the recovery walk (§3.6, `walk_ptr` from `tail-1`,
  decrementing) proceed youngest→oldest — the *same* direction. The spec never
  explicitly states that both walks may target the same entry in the same cycle
  and that correctness relies on (i) field preservation + (ii) the half-cycle
  write/read split. This is the load-bearing correctness guarantee.
- **Validity**: **Valid.** §3.5 (line 331) says "the invalidation walk only
  modifies `is_squashed` and `can_commit`... register-mapping fields are
  preserved for the concurrent recovery walk (§3.6)" — this is field
  preservation (i). §4.2 puts invalidation writes in the first half-cycle and
  recovery reads in the second — this is the half-cycle split (ii). But the
  spec does not explicitly state that *both* walks may target the same entry
  *in the same cycle* in the same-direction design. The gem5 block spec walks
  in opposite directions (invalidation tail→head, recovery squash-pt→tail),
  which avoids same-entry-same-cycle by construction; the CL design's
  same-direction choice removes that natural avoidance and makes (i)+(ii)
  load-bearing.
- **HW adaptation assessment**: The same-direction design is functionally
  correct (validated against `Rename::doSquash()` which walks youngest→oldest).
  The correctness argument is solid; it just needs to be stated.
- **Recommendation**: **ACCEPT WITH FIX.**
- **Proposed spec change**: Add a paragraph at the end of §3.6:
  > **Same-direction walk correctness.** Both the squash invalidation walk
  > (§3.5) and the recovery walk (§3.6) proceed youngest→oldest (same
  > direction). Both walks may target the same entry in the same cycle.
  > Correctness relies on two independent properties:
  > (i) **Field preservation** — the invalidation walk only modifies
  > `is_squashed` and `can_commit`; the register-mapping fields
  > (`prev_phys_reg`, `phys_dest_reg`, `flat_dest_reg`) read by the recovery
  > walk are never overwritten (§3.5 line 331).
  > (ii) **Half-cycle schedule** — invalidation writes occur in the first
  > half-cycle (write port 3), recovery reads occur in the second half-cycle
  > (read port 2) (§4.2). The recovery walk therefore reads the *post-invalidation*
  > `is_squashed`/`can_commit` and the *unmodified* register-mapping fields in
  > the same cycle the entry is invalidated. The combination is safe because
  > the recovery walk only consumes the register-mapping fields, not the
  > invalidated flags.

### Issue 8 — `rob_squash_walk_abort` generation logic under-specified [MINOR]

- **Review claim**: §1.4 (line 61) and §3.6 (line 364) mention the abort pulse,
  and the FSM (§6.2 line 477) says a new squash restarts the walk. But the spec
  does not state (a) the exact generation condition
  (`rob_squash_req && walk_in_progress[tid]`), (b) that in the abort cycle
  `rob_squash_walk_done` is de-asserted, and (c) that `rob_squash_walk_valid[]`
  is de-asserted (no valid data in the abort cycle).
- **Validity**: **Valid.** §3.6 line 364 says only: *"If a new squash request
  arrives while a walk is active, `rob_squash_walk_abort` pulses for one cycle
  and the walk restarts from the new tail."* The generation condition and the
  data-bus quiescence in the abort cycle are not stated. The gem5 block spec
  (§2.7.5, line 496 of the gem5 spec) does state this explicitly.
- **HW adaptation assessment**: The generation logic is straightforward; the
  spec just needs to pin it down for the RTL implementer.
- **Recommendation**: **ACCEPT WITH FIX.**
- **Proposed spec change**: Replace the §3.6 abort sentence (line 364) with:
  > **Abort generation.** The ROB asserts `rob_squash_walk_abort` for one cycle
  > when `rob_squash_req && walk_in_progress[tid]` (a new squash arrives while
  > a recovery walk is active). In the abort cycle:
  > - `rob_squash_walk_done` is driven to 0 (de-asserted).
  > - `rob_squash_walk_valid[]` is driven to 0 (no walk data is valid in the
  >   abort cycle).
  > - `walk_ptr[tid]` is re-initialized to `(tail_ptr[tid] - 1) mod ROBSize`
  >   using the *new* `tail_ptr` (which has not been modified by the just-started
  >   invalidation walk — see §3.5).
  >
  > The new walk begins in the cycle following the abort. Rename must discard
  > any partially-processed walk data upon observing `rob_squash_walk_abort`.

### Issue 9 — Squash-source-agnostic note + `bc_rob_squashing` cross-reference MISSING [MINOR]

- **Review claim**: The gem5 spec §2.7.1 notes the ROB is source-agnostic
  (branch-mispredict, memory-violation, fault, TC-write, `SquashAfter` all
  arrive via the same `rob_squash_req`). The CL §1.5/3.5 does not state this.
  Separately, `O3_Control_Spec` and `Commit_Block_Spec` use
  `bc_rob_squashing[tid]` (Commit's backward-bus squash-in-progress signal,
  produced from `rob_squash_done`/`rob_status`), but the CL ROB spec never
  mentions it.
- **Validity**: **Valid.** Confirmed against `O3_Control_Spec.md` §1.6 (line 111
  of Commit spec): `bc_rename_rob_squashing[MaxThreads]` is produced by Commit.
  `Commit_Block_Spec.md` §1.6 (line 111) confirms. The ROB spec is silent on
  this translation.
- **HW adaptation assessment**: The ROB correctly owns `rob_status` and
  `rob_squash_done`; Commit translates these into `bc_rob_squashing` for the
  backward bus. The translation is out-of-scope for the ROB spec but a
  cross-reference improves traceability. The source-agnostic note is also
  valuable: it prevents an implementer from expecting distinct squash-type
  inputs (e.g., separate `rob_trap_squash`, `rob_branch_squash`).
- **Recommendation**: **ACCEPT WITH FIX.**
- **Proposed spec change**: Add to §1.5:
  > **Squash-source agnostic.** All squash types (branch mispredict, memory
  > violation, fault/trap, TC-write, `SquashAfter`) arrive via the same
  > `rob_squash_req` interface. The ROB does not distinguish between squash
  > sources — it only processes `rob_squash_seqnum` and `rob_squash_thread`.
  > Commit drives the appropriate seqnum value depending on the source.

  Add to §1.6 (after the existing notes):
  > **`bc_rob_squashing` derivation.** Commit translates
  > `rob_status[tid] == ROBSquashing` (or `!rob_squash_done[tid]`) into the
  > backward-bus `bc_rename_rob_squashing[tid]` and `bc_iew_rob_squashing[tid]`
  > signals (see `O3_Control_Spec.md` §1.6 and `Commit_Block_Spec.md` §1.6).
  > The ROB does not drive `bc_*` signals directly.

### Issue 10 — `rob_is_empty` vs `bc_rob_empty`; `rob_squash_ack` vs `rob_squash_done` [MINOR]

- **Review claim**: The gem5 spec §2.10 distinguishes structural `rob_is_empty[tid]`
  (`count==0`) from Commit's `bc_rob_empty` (four-way conjunction including
  store-WB guards). The CL ROB spec only defines `rob_is_empty` and does not warn
  against conflating it with `bc_rob_empty`. Separately, the gem5 spec uses
  `rob_squash_ack` (1-bit); the CL spec uses `rob_squash_done[MaxThreads]`
  (§1.6 line 98). The CL naming is correct (matches `O3_Control_Spec` and
  `Commit_Block_Spec`); a note would help cross-readers.
- **Validity**: **Valid.** Verified:
  - CL `Commit_Block_Spec.md` §1.6 (line 113): `bc_rob_empty[MaxThreads]` is a
    "single-cycle pulse: four-way conjunction (Section 3.6)" — confirms the
    distinction.
  - CL ROB §1.6 (line 98): `rob_squash_done[MaxThreads]` (per-thread vector),
    matching `O3_Control_Spec.md` §2.4 (line 188) and `Commit_Block_Spec.md`
    §1.2 (line 56).
- **HW adaptation assessment**: Both gaps are documentation-only.
- **Recommendation**: **ACCEPT WITH FIX.**
- **Proposed spec change**: Add to §1.6 (after `rob_is_empty` row):
  > **Do not confuse `rob_is_empty[tid]` (structural, `count[tid] == 0`) with
  > `bc_rob_empty`** (Commit's four-way conjunction including store-WB
  > completion and `committedStores` — see `Commit_Block_Spec.md` §3.6). The
  > ROB only exposes the structural signal; the store-aware empty is a Commit
  > derivation.

  Add to §1.6 (after `rob_squash_done` row):
  > **Naming note.** The gem5 block spec uses `rob_squash_ack` (1-bit). This
  > spec uses `rob_squash_done[MaxThreads]` (per-thread vector) to match
  > `O3_Control_Spec.md` §2.4 and `Commit_Block_Spec.md` §1.2; the two are
  > semantically equivalent (per-thread squash completion).

### Issue 11 — Cross-references to checkpointing, FIP, and Commit drain MISSING [MINOR]

- **Review claim**: §7 has no `SquashCheckpointInterval` parameter and no
  cross-reference to the top-level spec's checkpointing requirement (mandatory
  for `ROBSize > 64`). The spec also does not cross-reference the Rename spec's
  per-entry FIP-write protocol (`cmt_fip_write_*`, Rename §1.8) or the Commit
  spec's three-phase FIP drain (Commit §2.3 / FreeList §2.5).
- **Validity**: **Valid.** The gem5 block spec §2.8.3 (lines 594-596)
  documents `SquashCheckpointInterval` and the ROB's role in bounding walk
  distance. The CL §7 has no such parameter. The FIP lifecycle is referenced
  in §5.2 (line 439) but without a cross-reference pointer.
- **HW adaptation assessment**: Checkpointing is owned by Rename (per the gem5
  block spec §2.8.3 line 596: "The ROB does **not** implement checkpointing
  logic"). But the ROB spec should anchor the recovery-walk latency
  assumptions in §4.1 to the checkpoint interval.
- **Recommendation**: **ACCEPT WITH FIX.**
- **Proposed spec change**: Add to §7:
  > | `SquashCheckpointInterval` | — (top-level spec) | Maximum walk distance
  >   for `ROBSize > 64`. Per top-level spec §5.1, rename-map checkpointing is
  >   mandatory for `ROBSize > 64`; the ROB walk recovery (§3.6) is bounded by
  >   this interval. The ROB does not implement checkpointing — only the
  >   walk-based recovery that complements it. See Rename spec for checkpoint
  >   creation/storage. |

  Add to §5.2 (after the existing flow):
  > **FIP lifecycle cross-reference.** The `rob_squash_walk_new_phys_reg`
  > values are pushed by Rename into Commit's `freeingInProgress` FIFO via
  > `cmt_fip_write_*` (Rename_Block_Spec §1.8). Commit drains the FIFO to the
  > FreeList via `cmt_fl_free_req_*` using the three-phase protocol
  > (Commit_Block_Spec §2.3; FreeList_Block_Spec §2.5). The ROB's
  > responsibility ends at populating `rob_squash_walk_new_phys_reg`; it does
  > not interact with the FIP FIFO directly.

### Issue 12 — Round-robin rotation requirement + seqnum monotonicity precondition [MINOR]

- **Review claim**: §2.3 (line 203) says "arbitrated round-robin; an empty
  thread requesting insertion takes priority." The gem5 spec §2.9.1 adds that
  the round-robin pointer must rotate *every cycle* (not only on insert
  cycles) to prevent priority starvation. Separately, §3.6 uses
  `seqnum <= start_seqnum` for walk termination, implicitly assuming seqnum
  monotonicity within the live ROB range; this should be stated as a precondition.
- **Validity**: **Valid.**
  - The round-robin rotation requirement is missing. The CONTEXT.md item 1
    notes "Dynamic SMT same-cycle arbitration not implemented, masked by
    MaxThreads=1", so this is currently masked but should be specified for
    future implementation.
  - §3.6 line 351: `if rob_entry[walk_ptr[tid]].seqnum <= rob_squash_walk_start_seqnum`.
    This relies on seqnums being monotonically assigned within each thread's
    ROB slice. The gem5 C++ uses the same comparison (`rob.cc:333`:
    `(*squashIt[tid])->seqNum > squashedSeqNum[tid]`), so the precondition
    holds in gem5 — but the CL spec should state it.
- **HW adaptation assessment**: Both are documentation gaps, not correctness
  gaps (the C++ relies on the same precondition).
- **Recommendation**: **ACCEPT WITH FIX.**
- **Proposed spec change**: Add to §2.3 (after line 203):
  > **Round-robin pointer rotation.** Under `Dynamic` policy, the round-robin
  > priority pointer must rotate *every cycle*, not only on insert cycles.
  > Rotating only on insert cycles allows a thread that is consistently blocked
  > (e.g., waiting for a squash to complete) to be starved by another thread
  > that always inserts when the pointer happens to favor it. Unconditional
  > rotation gives each thread a fair turn at the highest priority over a
  > `numThreads`-cycle window, even during cycles when no inserts are possible.
  > (CONTEXT.md item 1: this arbitration is not implemented in the current
  > CL model; masked by `MaxThreads = 1`.)

  Add to §3.6 (before the per-cycle streaming response):
  > **Seqnum monotonicity precondition.** The walk's `seqnum <= start_seqnum`
  > termination test (line 351) relies on sequence numbers being strictly
  > monotonic within each thread's live ROB range. This holds because seqnums
  > are assigned at fetch in program order and the ROB preserves program order
  > per thread. After a squash, the surviving range `[head_ptr .. tail_ptr-1]`
  > remains monotonic because the squash removes a suffix (youngest entries) and
  > preserves the prefix.

### Additional Validated Items (no spec change required)

The following review findings were validated and judged correct; no spec change
is needed (only confirmation is recorded here for traceability):

- **Squash `tail_ptr`/`count` non-update — CORRECT [INFO]** (review §2).
  §3.5 (lines 331-333) keeps `tail_ptr`/`count` unchanged during squash and
  drains squashed entries through retire, matching `rob.cc:300-382`
  (`doSquash()` only calls `setSquashed()`/`setCanCommit()` at
  `rob.cc:343-345`; `threadEntries` is decremented only in `retireHead()` at
  `rob.cc:249`). The gem5 *block* spec's claim that `tail_ptr`/`count` are
  updated at squash completion is the block spec's own hardware optimization,
  not C++ behavior; the CL spec correctly follows the C++.

- **Recovery walk direction (youngest→oldest) — CORRECT [INFO]** (review §2).
  §3.6 walks from `(tail_ptr-1)` backward, matching `Rename::doSquash()` in
  gem5. The gem5 block spec walks older→newer; both are functionally
  equivalent because no agent reads the speculative map during recovery
  (validated against the gem5 block spec §2.8.3 line 555).

- **Empty-ROB squash fast path — CORRECT [INFO]** (review §2). §3.5 lines
  299-300 assert `rob_squash_done[tid] = 1` immediately when `count[tid] == 0`,
  matching `rob.cc:456-462` (`squash()` returns early when `isEmpty(tid)`).

- **`clear canCommit` head_ptr short-circuit — CORRECT [INFO]** (review §2).
  §3.4 line 288 uses `rob_entry[head_ptr[tid]]` directly, matching the gem5
  spec §2.6.3 (GLM-4 resolution).

- **Squashed entry drain consuming commit bandwidth — CORRECT [INFO]**
  (review §2). §3.2 retire loop (lines 254-265) retires squashed entries
  within the same `commitWidth`-bounded loop, matching `commit.cc:961`.

- **`done_squashing[tid]` reset to 1 — CORRECT [INFO]** (review §1.3). §6.3
  sets `done_squashing[tid] ← 1` on reset, matching `rob.cc:111`
  (`doneSquashing[tid] = true`). The reset-to-true is subtle and the spec
  gets it right.

- **Internally consistent [INFO]** (review §3.1). No contradictions found.
  The `status` field being derived (§2.2 line 181) is a deliberate,
  consistent choice.

- **`rob_squash_walk_start_seqnum` semantics — CONSISTENT [INFO]** (review
  §3.1). §1.3 line 46 ("begins at the first entry with `seqnum >
  start_seqnum`") and §3.6 line 351 (terminates when `seqnum <=
  rob_squash_walk_start_seqnum`) are mutually consistent.

- **`rob_squash_done[MaxThreads]` / `rob_entries_changed[MaxThreads]` /
  `rob_free_entries[MaxThreads]` — CONSISTENT with `O3_Control_Spec` [INFO]**
  (review §3.2).

- **Conciseness, deviation notes, Section 5 data flows, parameter table —
  APPROPRIATE [INFO]** (review §5). The ~523-line condensation from the gem5
  block spec's ~1600+ lines is well-judged; the two deviation notes (§3.5
  lines 332-333, §3.6 line 366) are brief and directly cite C++ line numbers.

- **No legacy/dead interfaces [INFO]** (review §5). The CL spec correctly
  omits the gem5 spec's `rob_clear_can_commit_ack` (which gem5 documents as
  "retained for documentation only").

### Additional Issues Surfaced During Validation

#### A. WB→Commit latency mismatch with CONTEXT.md [MAJOR — Spec-vs-Implementation]

- **Finding**: §4.1 (line 396) states: *"WB update → commit eligibility | 0 cycles
  (same-cycle) | Requires two-phase SRAM schedule: WB writes in first
  half-cycle, Commit reads in second half-cycle"*. §4.2 reinforces this with
  the two-phase SRAM schedule. However, `CONTEXT.md` records that the actual
  implementation uses the **Pure Pending-Process Pattern**: `@update_ff`
  applies WB updates directly to `state_*`, giving **1-cycle** WB→commit
  latency (not 0-cycle). This matches `Commit_Block_Spec.md` §4.2 ("1 cycle
  default") and is a conscious simplification from the two-phase SRAM timing.
- **Validity**: **Valid.** The CONTEXT.md is unambiguous: "WB → commit
  eligibility latency: 1 cycle (not 0-cycle same-cycle as ROB spec Section 4.1
  suggests)."
- **HW adaptation assessment**: The 1-cycle latency is a legitimate CL
  simplification (avoids the half-cycle SRAM schedule that would require
  split-phase clocking). The spec simply does not match the implementation
  choice.
- **Recommendation**: **ACCEPT WITH FIX.** Update §4.1 to match the
  implementation. Either:
  - (a) **Update the spec to match the implementation**: change §4.1
    `WB update → commit eligibility` latency to "1 cycle (default CL
    model)" and remove the half-cycle schedule language from §4.2 (or
    relegate it to an RTL follow-on note), OR
  - (b) **Track the gap as a known implementation deviation**: keep the
    spec's 0-cycle ideal and add a note pointing to CONTEXT.md item 1.
  Recommend (a) — the spec should describe the implemented behavior.

  Note: this is not in the review's action items but is a real spec-vs-impl
  gap surfaced by reading CONTEXT.md. The task brief explicitly directs:
  *"the spec may need to be updated to match the implementation choice, or
  the implementation gap may need to be tracked."*

#### B. `rob_youngest_seqnum` ownership cross-block contradiction [BLOCKER — CROSS-BLOCK]

- **Finding**: §1.6 (line 103) says `rob_youngest_seqnum[MaxThreads]`
  "replaces Commit's internal `youngestSeqNum`". But
  `Commit_Block_Spec.md` §2.1 (line 165) still lists `youngestSeqNum[tid]` as
  Commit state ("Youngest valid instruction in ROB"). The two specs disagree
  on ownership. This is independent of Issue 1 (which is about the *write path*
  for the squash scenarios): even if Issue 1 is fixed with a Commit-driven
  write to the ROB-owned register, the Commit spec still declares
  `youngestSeqNum[tid]` as its own state, creating a duplicate-state
  contradiction.
- **Validity**: **Valid — BLOCKER cross-spec contradiction.**
  - CL ROB §1.6 line 103: "replaces Commit's internal `youngestSeqNum`".
  - CL Commit §2.1 line 165: `youngestSeqNum[tid] | SeqNumWidth | Youngest
    valid instruction in ROB`.
- **HW adaptation assessment**: The ROB-ownership model (CL ROB spec) is more
  HW-friendly: it eliminates a redundant state copy and makes the ROB the
  single source of truth for the live-ROB youngest seqnum. Commit reads it
  via `rob_youngest_seqnum[tid]` for the `commit.cc:788` validation. The
  Commit-ownership model (gem5 C++) requires Commit to maintain a separate
  register that mirrors the ROB's youngest entry — a redundant state that
  can drift. The CL ROB spec's deviation is correct.
- **Recommendation**: **FLAG FOR MAIN-AGENT ARBITRATION.** Recommend the
  Commit spec §2.1 be updated to remove `youngestSeqNum[tid]` from Commit
  state and replace its usages with reads of `rob_youngest_seqnum[tid]`.
  This requires editing the Commit spec; not unilaterally resolvable from
  the ROB spec. See Cross-Block Conflicts §2.

---

## Cross-Block Conflicts (flagged for main-agent arbitration)

### Conflict 1 — `rob_is_full` / `rob_is_empty` / `rob_free_entries` width convention (ROB vs Rename)

- **ROB spec view** (`block_spec_cl/ROB_Block_Spec.md` §1.2, §1.6):
  `rob_is_full[MaxThreads]`, `rob_is_empty[MaxThreads]`,
  `rob_free_entries[MaxThreads]` (Commit-side) and a scalar
  `rob_free_entries` (Rename-side, projected via §3.8).
- **Rename spec view** (`block_spec_cl/Rename_Block_Spec.md` §1.6, lines
  138-140): scalar `rob_free_entries`, `rob_is_full | 1`, `rob_is_empty | 1`.
- **`O3_Control_Spec.md` §2.4 view**: per-thread vector (matches ROB spec).
- **`Commit_Block_Spec.md` §1.2 view**: per-thread vector (matches ROB spec).
- **gem5 C++ behavior**: gem5 uses a scalar `numFreeEntries(tid)` returned by
  `ROB::numFreeEntries(tid)` (`rob.cc:295-297`); Commit does not maintain a
  per-thread vector. There is no "right answer" from gem5 — the C++ is
  per-call scalar, the CL design generalizes to per-thread vector for SMT
  commit arbitration.
- **HW-friendliness analysis**:
  - **Per-thread vector (ROB/Commit/O3_Control view)**: Commit-side commit
    arbitration needs to evaluate all threads' head/empty/free status
    simultaneously for SMT thread selection. The vector form gives Commit
    single-cycle visibility into all threads without per-thread sequential
    queries. **Pros**: (a) single-cycle SMT arbitration, (b) matches the
    backward-bus convention (`bc_free_rob_entries[MaxThreads]`,
    `bc_rob_empty[MaxThreads]`), (c) consistent with `O3_Control_Spec`.
    **Cons**: (a) wider bundle to/from the ROB (`MaxThreads ×` width).
  - **Scalar (Rename view)**: Rename only inserts for one thread per cycle
    (`rob_insert_thread`), so it only needs the bit/count for that thread.
    The scalar form is the minimal interface. **Pros**: (a) minimal wiring
    to Rename. **Cons**: (a) diverges from the per-thread-vector convention
    used everywhere else, (b) creates the apparent contradiction flagged by
    the review.
- **Recommendation**: **Keep the ROB spec's per-thread-vector form** (it
  matches `O3_Control_Spec` and `Commit_Block_Spec`, and supports SMT commit
  arbitration). Update the **Rename spec §1.6** to either (a) consume the
  per-thread vector and project internally, or (b) explicitly note that the
  scalar `rob_is_full` / `rob_is_empty` / `rob_free_entries` it observes is
  `rob_is_full[rob_insert_thread]` etc. from the ROB's per-thread vector.
  Recommend (b) — preserves the existing Rename interface, resolves the
  contradiction. The ROB spec's §3.8 projection note should be extended to
  cover `rob_is_full` and `rob_is_empty` (it currently only covers
  `rob_free_entries`).
- **Owner**: Main-agent arbitration (Rename spec edit; ROB spec note is
  proposed in Issue 3 above).

### Conflict 2 — `rob_youngest_seqnum` ownership (ROB vs Commit)

- **ROB spec view** (`block_spec_cl/ROB_Block_Spec.md` §1.6 line 103):
  `rob_youngest_seqnum[MaxThreads]` is an ROB output that *"replaces
  Commit's internal `youngestSeqNum`"*. The ROB is the sole owner.
- **Commit spec view** (`block_spec_cl/Commit_Block_Spec.md` §2.1 line 165):
  `youngestSeqNum[tid] | SeqNumWidth | Youngest valid instruction in ROB` is
  listed as Commit's per-thread state.
- **gem5 C++ behavior**: `youngestSeqNum[tid]` is owned by **Commit**
  (`commit.hh:428`, updated at `commit.cc:1318`, `:818`, `:515`; read for
  validation at `commit.cc:788`). The ROB has no `youngestSeqNum` member.
- **HW-friendliness analysis**:
  - **ROB-ownership (CL ROB view)**: Since the CL model has Rename inserting
    directly into the ROB (no Commit indirection, per §3.1 line 226 and the
    gem5 spec §2.2 line 163), the ROB is the natural owner — it sees every
    insert and can update `youngest_seqnum` in the same cycle without a
    cross-stage round-trip. **Pros**: (a) single source of truth (no
    duplicate state that can drift), (b) insert-time update is local to the
    ROB, (c) Commit reads via `rob_youngest_seqnum[tid]` for the
    `commit.cc:788`-equivalent validation. **Cons**: (a) requires a
    Commit-driven write path for the squash/squashAll scenarios (Issue 1),
    (b) diverges from gem5 C++ ownership.
  - **Commit-ownership (gem5 C++ / CL Commit view)**: Commit owns
    `youngestSeqNum[tid]` and updates it on insert (via `getInsts()`), on IEW
    squash, and on `squashAll`. **Pros**: (a) matches gem5 C++ exactly, (b)
    Commit has full control of the validation invariant. **Cons**: (a)
    requires Commit to maintain a redundant copy of state that the ROB
    already tracks (every insert is observed by both), (b) the CL model's
    direct Rename→ROB insert path means Commit's insert-time update would
    require a separate Commit-side observation of inserts (an extra
    interface).
- **Recommendation**: **The CL ROB spec's ROB-ownership model is more
  HW-friendly** (matches the direct-Rename-insert architecture; avoids
  duplicate state). Recommend:
  1. **Keep the ROB spec's `rob_youngest_seqnum` ownership** (§1.6 line 103).
  2. **Add the squash/`squashAll` write path** (Issue 1 proposed spec change)
     so the ROB-owned register is correctly updated on all three scenarios.
  3. **Update the Commit spec §2.1** to remove `youngestSeqNum[tid]` from
     Commit state and replace its usages with reads of
     `rob_youngest_seqnum[tid]`. This is a Commit-spec edit; not unilaterally
     resolvable from the ROB spec.
- **Owner**: Main-agent arbitration (Commit spec §2.1 edit; ROB spec edit
  proposed in Issue 1 above).

### Conflict 3 — `rob_squash_walk_*` back-pressure vs ROB "must accept every beat" vs `cmt_fip_full`

- **ROB spec view** (`block_spec_cl/ROB_Block_Spec.md` §1.4 line 50): *"Streaming
  multi-cycle response. Rename is stalled during recovery and must accept every
  beat."* No back-pressure interface is defined on the walk response.
- **Rename spec view** (`block_spec_cl/Rename_Block_Spec.md` §1.8 line 171):
  `cmt_fip_full | 1 | FIP buffer full — stall walk`. This implies Rename can
  assert back-pressure on the walk if its downstream FIP buffer fills.
- **Commit spec view** (`block_spec_cl/Commit_Block_Spec.md` §2.3):
  `fip_fifo[tid]` depth is `ROBSize × MaxDestRegs` (worst case = full ROB
  walk).
- **Analysis**: The FIP FIFO is sized to absorb a worst-case full-ROB walk
  (`ROBSize × MaxDestRegs` ≥ the maximum number of dest regs the walk can
  produce). Therefore, in normal operation `cmt_fip_full` is **never asserted
  during a walk** — the FIFO has capacity for the entire walk output. The
  `cmt_fip_full` signal exists as a defensive back-pressure mechanism for
  non-walk FIP writes (e.g., rename-time FIP pushes during normal operation
  if any) or for mis-sized FIFOs. But the *existence* of `cmt_fip_full` as a
  "stall walk" input to the ROB contradicts the ROB spec's "must accept every
  beat" claim.
- **HW-friendliness analysis**:
  - **ROB "must accept every beat" (no back-pressure)**: Simplest ROB design —
    the walk autonomously advances `walk_ptr` every cycle and drives the
    response bus. **Pros**: (a) simplest ROB FSM, (b) deterministic walk
    latency `ceil(num_squashed / SquashWidth)`. **Cons**: (a) requires the
    consumer (Rename + FIP FIFO) to be sized for the worst-case walk, (b)
    data loss if the consumer cannot keep up.
  - **Back-pressure (Rename-driven `cmt_fip_full` → ROB stall)**: More
    flexible — the ROB pauses `walk_ptr` when the consumer is full. **Pros**:
    (a) decouples ROB from FIP FIFO sizing, (b) allows smaller FIP FIFOs.
    **Cons**: (a) more complex ROB walk FSM (must hold `walk_ptr` and
    `rob_squash_walk_valid[]` stable across the stall cycle), (b) breaks the
    deterministic latency assumption in §4.1.
- **Recommendation**: **FLAG FOR MAIN-AGENT ARBITRATION.** The two specs are
  individually defensible but contradict each other on whether the walk is
  back-pressurable. Concrete recommendation:
  1. **Adopt the ROB "must accept every beat" model** (no back-pressure).
     This is the simpler design and matches the gem5 block spec §2.8.1 line
     527 ("Back-pressure is not supported. Rename must consume walk data
     every cycle it is presented.").
  2. **Size the FIP FIFO to `ROBSize × MaxDestRegs`** (already what the
     Commit spec §2.3 specifies) so the no-back-pressure guarantee holds.
  3. **Update the Rename spec §1.8** to clarify that `cmt_fip_full` is a
     defensive signal for non-walk FIP writes; during a recovery walk,
     `cmt_fip_full` is never asserted because the FIFO is sized for the
     worst-case walk. (Or, if back-pressure is desired, update the ROB spec
     §1.4 to define a `rob_squash_walk_stall` input and a stalled-walk FSM
     state — but this is more invasive.)
- **Owner**: Main-agent arbitration (Rename spec §1.8 clarification + Commit
  spec §2.3 sizing confirmation; ROB spec unchanged if Option 1 is chosen).

---

## Action Items Summary

| # | Severity | Action | Verdict | Owner |
|---|----------|--------|----------|-------|
| 1 | MAJOR | Add `rob_youngest_seqnum` Commit-driven write path for IEW-squash and `squashAll` (dual-writer arbitration) | ACCEPT WITH FIX | ROB spec (§3.5.1 addendum + §1.6 note) |
| 2 | MAJOR | Add SRAM port-count specification (2R/3W min, or 2R/2W with half-cycle multiplexing) with per-port assignment table | ACCEPT WITH FIX | ROB spec (§4.2 addendum) |
| 3 | MAJOR | Reconcile `rob_is_full` / `rob_is_empty` width mismatch with Rename spec | FLAG-FOR-ARBITRATION | Main-agent (Rename spec §1.6 + ROB spec §1.2 note; recommendation: keep ROB per-thread vector, project for Rename) |
| 4 | MINOR | Add `walk_ptr[tid]` / `squash_it[tid]` reset values | ACCEPT WITH FIX | ROB spec (§6.3 reset table) |
| 5 | MINOR | Document thread-exiting squash override (`SquashWidth` bypass, `rob.cc:325-328`) | ACCEPT WITH FIX | ROB spec (§3.5 addendum + §1.5 `bc_thread_exiting` input) |
| 6 | MINOR | Document `resetEntries()` recomputation on thread activation/deactivation (`rob.cc:149-163`) | ACCEPT WITH FIX | ROB spec (§6.4 addendum) |
| 7 | MINOR | Make same-direction walk correctness argument explicit (field preservation + half-cycle split) | ACCEPT WITH FIX | ROB spec (§3.6 addendum) |
| 8 | MINOR | Specify `rob_squash_walk_abort` generation logic (`rob_squash_req && walk_in_progress[tid]`) + data-bus quiescence | ACCEPT WITH FIX | ROB spec (§3.6 abort paragraph) |
| 9 | MINOR | Add squash-source-agnostic note + `bc_rob_squashing` derivation cross-reference | ACCEPT WITH FIX | ROB spec (§1.5 + §1.6 notes) |
| 10 | MINOR | Distinguish `rob_is_empty` (structural) from `bc_rob_empty` (Commit's 4-way); note `rob_squash_ack` (gem5) vs `rob_squash_done` (CL) naming | ACCEPT WITH FIX | ROB spec (§1.6 notes) |
| 11 | MINOR | Add cross-references to `SquashCheckpointInterval`, Rename FIP-write protocol, Commit three-phase FIP drain | ACCEPT WITH FIX | ROB spec (§7 + §5.2 addenda) |
| 12 | MINOR | State round-robin pointer rotation requirement (every cycle, not only on insert) + seqnum monotonicity precondition | ACCEPT WITH FIX | ROB spec (§2.3 + §3.6 addenda) |
| A (surfaced) | MAJOR | WB→commit latency: §4.1 says 0-cycle (two-phase SRAM); CONTEXT.md says implementation is 1-cycle (Pure Pending-Process Pattern) | ACCEPT WITH FIX | ROB spec (§4.1 + §4.2 update to match implementation, OR add deviation note pointing to CONTEXT.md) |
| B (surfaced) | BLOCKER | `rob_youngest_seqnum` ownership: ROB spec says it replaces Commit's `youngestSeqNum`; Commit spec §2.1 still lists `youngestSeqNum[tid]` as Commit state | FLAG-FOR-ARBITRATION | Main-agent (Commit spec §2.1 edit; recommendation: remove `youngestSeqNum` from Commit state, use `rob_youngest_seqnum[tid]` reads) |
| C (surfaced) | CROSS-BLOCK | `rob_squash_walk_*` back-pressure: ROB spec says "must accept every beat"; Rename spec §1.8 has `cmt_fip_full` "stall walk" | FLAG-FOR-ARBITRATION | Main-agent (Rename spec §1.8 + Commit spec §2.3; recommendation: adopt no-back-pressure model, size FIP FIFO to `ROBSize × MaxDestRegs` for worst-case walk) |

**Aggregate**: 12 of the 12 review action items are addressed (10 ACCEPT WITH
FIX, 2 FLAG-FOR-ARBITRATION). Three additional issues surfaced during validation:
one MAJOR spec-vs-implementation gap (A: WB→commit latency), one BLOCKER
cross-block ownership contradiction (B: `rob_youngest_seqnum` ownership), and one
CROSS-BLOCK back-pressure contradiction (C: walk back-pressure vs
`cmt_fip_full`). The three CROSS-BLOCK/FLAG-FOR-ARBITRATION items (3, B, C)
require main-agent coordination across the ROB, Rename, and Commit specs; the
remaining items are cleanly resolvable within the ROB spec with the proposed
edits above.
