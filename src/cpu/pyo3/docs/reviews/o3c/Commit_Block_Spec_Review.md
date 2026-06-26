# Commit Block Spec — Review

> **Spec under review:** `block_spec_cl/Commit_Block_Spec.md`
> **gem5 reference:** `block_spec_gem5/Commit_Block_Spec.md`, `src/cpu/o3/commit.{hh,cc}`
> **Upper-level spec:** `block_spec_cl/O3_Control_Spec.md`

## Summary

**NEEDS REVISION.** The spec is well-structured and concisely captures the core
commit pipeline, the four squash sources, the `freeingInProgress` drain protocol,
and the `emptyROB` four-way conjunction. However, it contains several MAJOR
defects that will cause incorrect hardware behavior or block implementation:
(1) `youngestSeqNum` ownership contradicts the ROB/O3_Control specs; (2) the
per-cycle phase ordering is reversed relative to the C++ source (`tick()` walks
existing squashes before `commit()` processes new squash sources, not the other
way around); (3) the trap-latency row in §4.2 is arithmetically wrong; (4) the
`avoidQuiesceLiveLock` trigger condition is inverted versus the C++ logic;
(5) the `bc_serialize_after_active` detection-window mitigation is omitted;
(6) `all_threads_rob_empty_guard` is an under-specified approximation of
`cpu->instList.empty()`; and (7) several ROB→Commit signals defined in
`O3_Control_Spec.md` §2.4 and the ROB spec §1.6 are missing from §1.2. These
must be resolved before RTL/CL implementation.

## 1. Coverage

### 1.1 Functionality

- **`getInsts()` / Rename→ROB insert path moved out of Commit is not stated.**
  In gem5 (`commit.cc:1294`), Commit owns `getInsts()` which pulls instructions
  from Rename and inserts them into the ROB (and updates
  `youngestSeqNum[tid] = inst->seqNum` at `commit.cc:1318`). The CL spec
  silently drops this responsibility (no `fromRename` port in §1) without
  stating that Rename→ROB insertion is now direct (per `ROB_Block_Spec.md` §1.1
  and `O3_Control_Spec.md` §3.1). The deviation should be stated explicitly so
  the reader does not infer the gem5 path is still in effect. [MAJOR]

- **`markCompletedInsts()` removal is only implicit.** §1.1 says "Instruction
  completion is written directly into the ROB by the writeback path," but
  never names the gem5 function (`markCompletedInsts()` at `commit.cc:1327`)
  that is being replaced by the `wb_rob_update_*` interface. State this
  explicitly. [MINOR]

- **TC (ThreadContext) squash interface is missing.** §3.7 lists `tcSquash[tid]`
  in the priority chain and §2.1 lists `noSquashFromTC[tid]`, but no interface
  signal exists for an external agent to request a TC squash (the gem5
  `generateTCEvent()` path at `commit.cc:494`). Either define a
  `tc_squash_req`/`tc_squash_thread` input port or explicitly state TC squashes
  are out of scope for the CL hardware model. As written, the spec references a
  state variable with no defined producer. [MAJOR]

- **Thread-exit handling on trapSquash is omitted.** The C++ source at
  `commit.cc:771-772` schedules `scheduleThreadExitEvent(tid)` when a thread is
  exiting during `trapSquash`. The CL spec does not address thread
  exit/removal. If out of scope, state so; otherwise it affects the
  `clearStates()` / warm-reset path. [MINOR]

- **Single-thread SMT bypass not mentioned.** `getCommittingThread()` in the
  C++ source (`commit.cc:1459-1470`) bypasses arbitration when
  `numThreads == 1`. §2.4 (SMT arbiter) does not mention this. [MINOR]

- **Eligible commit states not enumerated.** The C++ source
  (`commit.cc:1440-1442`) only commits from threads in `Running`, `Idle`, or
  `FetchTrapPending`. The CL spec merges `Idle` into `Running` and drops
  `FetchTrapPending` (dead code), but never states that only `Running` threads
  are commit-eligible. §2.4 should make this explicit. [MINOR]

- **HTM scope omission is explicit and clean** (§3.4 scope note). Good. [OK]

### 1.2 Interfaces

- **Missing ROB → Commit signals defined in `O3_Control_Spec.md` §2.4 and
  `ROB_Block_Spec.md` §1.6:**
  - `rob_head_valid_per_thread[MaxThreads]` / `rob_head_ready_per_thread[MaxThreads]`
    — required for SMT commit arbitration (OldestReady scans all threads' heads).
    §2.4 describes the OldestReady policy but has no per-thread head input to
    implement it.
  - `rob_retire_count_actual` (log2(commitWidth+1)) — present in O3_Control §2.4
    and ROB §1.6; omitted from CL §1.2.
  - `rob_can_commit` (OR-reduction quick-check) — present in ROB §1.6; omitted.
  - `rob_entries_changed[MaxThreads]` — O3_Control §2.4 says this drives
    `bc_used_rob`; CL §1.2 omits it and §2.1 instead lists
    `changedROBNumEntries[tid]` as Commit-internal state. Pick one ownership
    model and align with the ROB spec. [MAJOR]

- **`rob_clear_can_commit_seqnum` missing.** `ROB_Block_Spec.md` §1.5 lists
  this for debug/consistency; CL §1.2 only has `rob_clear_can_commit_req` and
  `rob_clear_can_commit_thread`. [MINOR]

- **`bc_done_seqnum` consumer list is incomplete.** §1.6 lists it under
  "To Fetch / BAC" only. Per the gem5 reference (§3.5.1) and
  `O3_Control_Spec.md` §5.3, it is also consumed by **IEW** (store-writeback
  trigger via `doneSeqNum` advancement) and **Rename** (history reclamation).
  The IEW store-commit triggering mechanism is load-bearing for memory
  ordering and should be called out here, not buried in the gem5 reference.
  [MAJOR]

- **`cmt_thread_select[MaxThreads]` (internal SMT select) is not mentioned.**
  The gem5 reference §3.7 lists it. It is internal, but the spec should mention
  it exists for implementation completeness. [MINOR]

- **`bc_squash` unified signal vs split signals.** §1.6 splits the squash
  broadcast into `bc_rename_squash`, `bc_iew_squash`, `bc_decode_squash`. The
  gem5 source drives all three from the single `CommitComm.squash` field. This
  is fine, but a note that all three are sourced from the same Commit flag
  would prevent an implementer from thinking they can fire independently.
  [MINOR]

### 1.3 States

- **`trapSquash[tid]` and `tcSquash[tid]` are not in the state tables.** §2.1
  (per-thread state) and §2.2 (global state) omit both, yet §3.6 and §3.7
  reference them (`trapSquash[tid] = 1` from `processTrapEvent`; `tcSquash[tid]`
  in the priority chain). They must be listed with reset value 0. [MAJOR]

- **`youngestSeqNum[tid]` is listed as Commit state (§2.1) but the ROB spec
  §1.6 defines `rob_youngest_seqnum[MaxThreads]` as a ROB output that
  "replaces Commit's internal `youngestSeqNum`."** This is a direct
  contradiction. Either: (a) Commit owns it and the ROB spec is wrong, or
  (b) the ROB owns it and CL §2.1 should drop it and list
  `rob_youngest_seqnum` as an input in §1.2. The C++ source
  (`commit.cc:1318`) shows it is written by Commit's `getInsts()` on ROB
  insertion — but `getInsts()` is removed in the CL model, so the writer moves
  to Rename/ROB. This must be resolved across all three specs. [BLOCKER]

- **`canHandleInterrupts` scope is ambiguous.** §2.2 lists it as
  `[MaxThreads]` (per-thread, SMT-extended). §3.4 step 7 writes
  `canHandleInterrupts[tid] = !head_inst.isDelayedCommit()`. The C++ source
  (`commit.cc:1015-1016`) only updates it for `tid == 0` (global variable). The
  spec should explicitly state it is implementing the per-thread SMT extension
  (per gem5 reference §2.10) and that single-thread designs may collapse it to
  a single bit. [MINOR]

- **`interrupt[MaxThreads]` per-thread vs `interrupt` global.** §2.2 lists
  `interrupt[MaxThreads]`. The C++ source has it as a single global `Fault`.
  The gem5 reference §2.10 documents this as an optional SMT extension. The
  CL spec should note the deviation. [MINOR]

- **`_status` / `_nextStatus` (Active/Inactive) omitted.** This is the CPU
  deschedule activity flag — simulation-only. Omission is acceptable but a
  one-line note ("CPU deschedule activity tracking is simulation-only and
  omitted") would help. [MINOR]

- **`FetchTrapPending` state dropped.** §6.1 lists 4 states; the C++ enum has
  6 (including `Idle`, `FetchTrapPending`). The gem5 reference §2.8 confirms
  `FetchTrapPending` is dead code. Merging `Idle` into `Running` is explicit
  in §6.1. Good. [OK]

## 2. Control / Data Flow Correctness

- **Per-cycle phase ordering is reversed versus the C++ source.** §3.1 lists
  `processSquashSources()` BEFORE `continueROBSquash()`. The C++ `tick()`
  (`commit.cc:600-666`) does the opposite: lines 615-626 advance **existing**
  `ROBSquashing` walks first (calling `rob->doSquash()`), then line 629 calls
  `commit()` which processes **new** squash sources (trap/TC/squashAfter/IEW).
  This reversal is not benign: if a thread is already in `ROBSquashing` and a
  new `trapSquash` arrives in the same cycle, the C++ order advances the old
  walk one step (wasted) then initiates the new walk (which does not advance
  until next tick); the CL spec order would initiate the new walk and then
  immediately advance it in the same cycle via `continueROBSquash()` — a
  one-cycle timing difference in squash walk progress. Either match the C++
  order or explicitly justify the deviation. [MAJOR]

- **`avoidQuiesceLiveLock` trigger condition is inverted.** §3.4 step 9 says
  "If `avoidQuiesceLiveLock[tid]` is set, **no interrupt is pending**, and the
  instruction reaches an interrupt-enable boundary, call `squashAfter(...)`."
  The C++ source (`commit.cc:1090-1092`) is:
  `if (!interrupt && avoidQuiesceLiveLock && onInstBoundary && cpu->checkInterrupts(0)) squashAfter(tid, head_inst);`
  The condition requires `cpu->checkInterrupts(0)` to be **true** (the
  interrupt controller DOES have a pending interrupt) while the local
  `interrupt` latch is empty (it was previously cleared by a masking change).
  The CL spec's "no interrupt is pending" phrasing is ambiguous and could be
  read as "interrupt controller has no interrupt," which is the opposite of
  the actual logic. Rewrite to: "the local `interrupt[tid]` latch is empty
  AND the interrupt controller currently reports a pending interrupt." [MAJOR]

- **Trap latency in §4.2 is arithmetically wrong.** The table row says
  "Trap detection → backward bus squash | `trapLatency + 2` cycles | 1 cycle
  IEW→Commit + `trapLatency` + 1 cycle to process `trapSquash`." The "1 cycle
  IEW→Commit" term does not apply: the fault is written to the ROB head by the
  WB→ROB path, not carried on the `iew_to_commit` forward bus (which §1.1
  states carries "only squash/redirect information"). The correct latency from
  fault detection at the ROB head to backward-bus squash is `trapLatency + 1`
  cycles (cycle N: fault detected, `generateTrapEvent` scheduled; cycle
  N+trapLatency: `processTrapEvent` fires, sets `trapSquash`; cycle
  N+trapLatency+1: `commit()` calls `squashFromTrap` → backward bus). If the
  intent is to count from WB writing the fault, add a separate row. [MAJOR]

- **`all_threads_rob_empty_guard` is an under-specified approximation.** §3.11
  defines it as "every thread's ROB is structurally empty (`rob_is_empty[*]`)
  and no stores are pending writeback." The C++ source (`commit.cc:683`) uses
  `cpu->instList.empty()`, which is a **global** list of all in-flight
  instructions across all stages (Rename skid buffer, decode queues, IQ, LSQ,
  ROB) — not just the ROB. The CL approximation would allow an interrupt to
  fire while instructions are still in flight in IQ/LSQ/skid buffers, which
  gem5 does not permit. Either: (a) state this is a deliberate deviation and
  document the consequences, or (b) define the guard as the conjunction of
  `rob_is_empty[*]` AND `iq_empty[*]` AND `lsq_empty[*]` AND
  `rename_skid_empty[*]`. [MAJOR]

- **`bc_serialize_after_active` detection-window mitigation is missing.** §1.6
  defines the signal as "`SerializeAfter` instruction is at ROB head." The
  gem5 reference §3.5.4 documents a correctness-critical detection window:
  between the `SerializeAfter` instruction's IQ dispatch and its arrival at
  the ROB head, younger instructions in the IQ could issue before the
  serialization constraint is enforced. The required mitigation is a
  `rob_insert_is_serialize_after[InsertWidth]` signal from Rename to IQ
  (asserted at ROB insert time). The CL spec does not mention this signal or
  the detection window. An implementer following the CL spec would produce
  incorrect serialization behavior. [MAJOR]

- **`bc_rob_empty` half-cycle / synthesis constraints are missing.** §3.9
  describes the four-way conjunction but omits the critical implementation
  detail from the gem5 reference §2.7: `checkEmptyROB[tid]` is set and
  evaluated **combinationally within the same cycle** (set at `commit.cc:875`,
  evaluated at `commit.cc:886-888`, cleared at `commit.cc:888`). This requires
  a synthesis keep-combinational directive and a `set_max_delay` constraint on
  the `checkEmptyROB → bc_rob_empty` path. Without this, an RTL implementer
  may insert a pipeline register, breaking `bc_rob_empty` permanently. The
  consumer-latching requirement (Rename's `rob_empty_latched`, IEW's
  `rob_empty_seen`) is also absent. [MAJOR]

- **`hasStoresToWB` falling-edge re-evaluation is under-specified.** §3.9
  mentions "on the falling edge of `iew_has_stores_to_wb[tid]`" but does not
  show the implementation (1-bit `hasStoresToWB_prev[tid]` register and the
  combinational `stores_wb_falling_edge` expression). The gem5 reference §2.7
  provides the explicit formula. Include it. [MINOR]

- **`bc_done_seqnum` value during squash is correct but the spec does not
  distinguish commit-vs-squash semantics.** §3.4 step 5 sets it to
  `head_inst.seqNum` on commit; §3.7 sets it to `squashed_inst` on squash.
  Both are correct per C++ (`commit.cc:1013` and `commit.cc:823`). The
  dual semantics should be noted in §1.6's signal description. [MINOR]

- **IEW squash guard and `bc_squash_inst` for all IEW squashes are correct.**
  §3.7 matches `commit.cc:786-836` exactly, including `rob_find_inst` for
  both mispredicts and memory violations. [OK]

- **`squashAll` fallback to `lastCommitedSeqNum` is correct.** §3.7 matches
  `commit.cc:509-510`. [OK]

- **Squash priority order (trap > TC > squashAfter > IEW) is correct.** §3.7
  matches `commit.cc:763-781`. [OK]

- **Non-speculative and fault guards are correct.** §3.3 and §3.6 match
  `commit.cc:1133` and `commit.cc:1189`. [OK]

- **`bc_squash_inst` NULL for trap/TC, non-NULL for squashAfter/IEW is
  correct.** §3.7 matches `commit.cc:532,581,835-836`. [OK]

## 3. Internal & Cross-Spec Consistency

### 3.1 Internal Consistency

- **`youngestSeqNum[tid]` ownership contradiction.** §2.1 lists it as
  Commit-internal state, but the CL spec never defines an input port that
  updates it on ROB insertion (the gem5 `getInsts()` path that writes it at
  `commit.cc:1318` is removed). The ROB spec §1.6 defines
  `rob_youngest_seqnum[MaxThreads]` as a ROB output that "replaces Commit's
  internal `youngestSeqNum`." The CL spec must either drop `youngestSeqNum`
  from §2.1 and consume `rob_youngest_seqnum` in §1.2, or reconcile with the
  ROB spec. [BLOCKER]

- **`bc_used_rob` source is ambiguous.** §1.6 describes it as "ROB entry count
  changed this cycle" but does not list `rob_entries_changed[MaxThreads]` as an
  input. §2.1 lists `changedROBNumEntries[tid]` as Commit-internal. The
  O3_Control §2.4 says `rob_entries_changed` drives `bc_used_rob`. Reconcile:
  if Commit derives it internally (from retire/squash events it initiates), it
  will miss ROB-insertion events driven by Rename — so `bc_used_rob` would not
  fire when Rename inserts without Commit retiring. This is a real
  inconsistency. [MAJOR]

- **`fip_fifo` worst-case depth and overflow handling is missing.** §2.3 says
  depth is `ROBSize × MaxDestRegs`. The gem5 reference §2.9 notes the absolute
  worst case is `2 × ROBSize × MaxDestRegs` for back-to-back full-ROB squashes
  with no drain progress between them. The CL spec does not address overflow
  (stall the pipeline, or size for 2×). §3.10 mentions a `MaxDestRegs`
  reservation but no overflow detection. [MAJOR]

- **`commitHead` return-case table (§3.3) omits the squashed-head case.** The
  table has 4 rows (non-spec, fault-guard-not-met, fault-guard-met, normal).
  The squashed-head case (retire silently, continue loop) is handled in §3.2
  step 6 before `commitHead` is called, but the table should either include it
  or note it is handled upstream of `commitHead`. [MINOR]

- **§2.2 lists `avoidQuiesceLiveLock[MaxThreads]` under "Global State"** even
  though it is per-thread. Either move to §2.1 (per-thread) or clarify. [MINOR]

### 3.2 Consistency with O3_Control_Spec

- **ROB→Commit signal set mismatch.** `O3_Control_Spec.md` §2.4 (ROB → Commit
  outputs table) lists `rob_head_valid_per_thread`, `rob_head_ready_per_thread`,
  `rob_retire_count_actual`, `rob_entries_changed` — none of which appear in CL
  §1.2. These are required inputs for the SMT arbiter (§2.4 OldestReady needs
  per-thread head-ready) and for `bc_used_rob` generation. [MAJOR]

- **`youngestSeqNum` ownership mismatch with O3_Control.** O3_Control §2.4
  lists `rob_youngest_seqnum[MaxThreads]` as a ROB output; CL §2.1 lists
  `youngestSeqNum[tid]` as Commit state. [BLOCKER]

- **`freeingInProgress` protocol is consistent.** CL §1.5, §2.3, §3.10 match
  O3_Control §3.4 (Stage 1: Rename populates via `cmt_fip_write_*`; Stage 3:
  Commit drains via `cmt_fl_free_*` when `!squash_in_progress`). [OK]

- **Direct Commit→FreeList path is consistent.** CL §1.4 note matches
  O3_Control §3.5. [OK]

- **`bc_rename_commit_seqnum` / `bc_rename_squash_seqnum` mutual exclusivity is
  consistent.** CL §1.6 matches O3_Control §5.3 and Rename §1.9. [OK]

- **`bc_done_seqnum` consumer scope is inconsistent.** O3_Control §5.3 says
  Rename and IEW consume `doneSeqNum`; CL §1.6 lists it only under Fetch/BAC.
  [MAJOR]

- **`cmt_fip_write_*` interface is consistent.** CL §1.5 matches Rename §1.8
  and O3_Control §3.4. `N_fip = SquashWidth × MaxDestRegs` matches across all
  three specs. [OK]

- **`cmt_map_is_commit` global qualifier is consistent.** CL §1.3 matches
  O3_Control §3.3.13 and the gem5 reference §3 (interface design note). [OK]

## 4. Hardware Implementation Friendliness

- **`bc_rob_empty` combinational set-and-evaluate path is not flagged as a
  synthesis constraint.** See §2 finding above. The spec must add: (a) the
  `checkEmptyROB` set-and-evaluate is combinational within one cycle; (b) a
  `keep_combinational` synthesis directive is required; (c) consumer-latch
  register requirements (Rename `rob_empty_latched`, IEW `rob_empty_seen`).
  Without these, RTL will silently break `bc_rob_empty`. [MAJOR]

- **`bc_serialize_after_active` detection window is not addressed.** See §2
  finding. The `rob_insert_is_serialize_after[InsertWidth]` mitigation signal
  from Rename to IQ must be referenced (its definition belongs in the
  Rename/IQ specs, but the Commit spec must call out the dependency).
  [MAJOR]

- **`fip_fifo` depth and overflow handling is under-specified.** See §3.1.
  Need: (1) worst-case depth analysis (1× vs 2× ROBSize×MaxDestRegs); (2)
  overflow behavior (stall Rename walk via `cmt_fip_full` — note: Rename §1.8
  defines `cmt_fip_full` but CL Commit §1.5 does not list it as an output!);
  (3) the three drain-starvation resolution options from gem5 reference §2.9.
  [MAJOR]

- **`cmt_fip_full` output is missing from §1.5.** Rename §1.8 lists
  `cmt_fip_full` as a Commit → Rename signal ("FIP buffer full — stall walk").
  CL Commit §1.5 does not define it. An implementer cannot stall the ROB walk
  without this backpressure signal. [MAJOR]

- **Multi-cycle trap handling extension is omitted.** §3.6 assumes
  `cpu_trap()` is atomic within one cycle. The gem5 reference §2.3.2 defines
  an optional `trap_state[tid]` / `trap_update_done[tid]` FSM for multi-cycle
  ISA state updates. The CL spec should at least reference this as an
  extension point, since real hardware (TLB walks, CSR side effects) will need
  it. [MINOR]

- **`rob_find_inst` latency assumption is unstated.** §3.7 uses
  `rob_find_inst(tid, squashed_inst)` combinationally to drive `bc_squash_inst`
  in the same cycle. The gem5 reference §3.2.1 notes this requires a CAM-based
  ROB; an SRAM-based ROB would need a wait state. The CL spec should state the
  CAM assumption or define the multi-cycle fallback. [MINOR]

- **SMT arbiter timing (registered vs combinational) is unspecified.** §2.4
  does not state whether `cmt_thread_select` is registered or combinational.
  The C++ source implies combinational (selected inside `commitInsts()`). State
  this. [MINOR]

- **Reset and initialization table (§8) is good.** Covers all per-thread and
  global state, including `fip_fifo[tid] = empty` and `startupStage()`
  broadcast. The merge of `Idle` into `Running` is explicit. [OK]

- **`freeingInProgress` drain priority and reservation (§3.10) is
  implementable** — commit-time frees first, FIP drain fills remaining slots,
  `MaxDestRegs` reservation when FIP non-empty. The formula is concrete.
  [OK]

- **Slot notation `N_commit`, `N_free`, `N_fip` (§1.0) is clear and
  unambiguous.** [OK]

## 5. Conciseness & Clarity

- **§1.4 note about the indirect Rename path is useful** — clarifies the
  deviation without excessive detail. [OK]

- **§3.4 scope note (HTM, simulation bookkeeping omitted) is concise and
  appropriate.** [OK]

- **The spec is significantly more concise than the gem5 reference** — it
  omits C++ source line references, probe-point discussion, statistics, and
  checker interactions. This is appropriate for a CL implementation spec.
  [OK]

- **§4.2 latency table is misleading** (see §2 finding). The "1 cycle
  IEW→Commit" term in the trap-latency row is incorrect and obscures the
  actual timing. [MAJOR — also a clarity issue]

- **`bc_done_seqnum` description in §1.6 ("Latest retired or squashed seqNum")
  is too terse.** It should mention the IEW store-commit trigger semantics
  (advancement past a store's seqNum permits D-cache writeback), since this is
  the only signal IEW uses to know a store has committed. [MINOR]

- **`bc_used_rob` description ("ROB entry count changed this cycle") does not
  say what drives it.** An implementer cannot determine whether to source it
  from `changedROBNumEntries` (Commit-internal) or `rob_entries_changed` (ROB
  input). [MINOR]

- **§2.4 SMT arbiter table is clear.** The two policies and the exiting-thread
  priority are well-stated. [OK]

- **§6 FSM transition table is clear and complete** for the 4 states. [OK]

- **§7 design parameters table is clear.** Note: `syscallRetryLatency` default
  10000 is a CPU parameter (`cpu->syscallRetryLatency` at `commit.cc:477`),
  not a Commit-local constant — clarify it is sourced from the CPU. [MINOR]

- **No legacy/dead interfaces detected.** The spec does not carry gem5-isms
  like `FetchTrapPending`, `ppCommit` probe points, or `updateComInstStats`.
  [OK]

- **No change-history or commentary clutter.** [OK]

## Action Items

1. **[BLOCKER]** Resolve `youngestSeqNum` ownership: either (a) remove it from
   CL §2.1 and consume `rob_youngest_seqnum[MaxThreads]` from the ROB (add to
   §1.2), aligning with `ROB_Block_Spec.md` §1.6 and `O3_Control_Spec.md` §2.4;
   or (b) update the ROB and O3_Control specs to defer ownership to Commit and
   define a Rename→Commit or ROB→Commit port that updates it on insertion.
   Document the chosen model in all three specs.

2. **[BLOCKER]** Add `trapSquash[tid]` and `tcSquash[tid]` to the §2.1 state
   table with reset value 0.

3. **[MAJOR]** Fix §3.1 phase ordering to match the C++ source:
   `continueROBSquash()` (advance existing walks) must run BEFORE
   `processSquashSources()` (initiate new squashes), or explicitly justify the
   reversal and document the changed squash-walk timing.

4. **[MAJOR]** Fix §3.4 step 9 `avoidQuiesceLiveLock` condition: the local
   `interrupt[tid]` latch must be empty AND the interrupt controller must
   currently report a pending interrupt (`cpu->checkInterrupts`). The current
   "no interrupt is pending" phrasing is wrong.

5. **[MAJOR]** Fix §4.2 trap-latency row: remove the spurious "1 cycle
   IEW→Commit" term. The latency from fault detection at the ROB head to
   backward-bus squash is `trapLatency + 1` cycles. Add a separate row for
   WB→fault-visible if needed.

6. **[MAJOR]** Define the TC squash interface in §1 (e.g., a
   `tc_squash_req`/`tc_squash_thread` input) or explicitly state TC squashes
   are out of scope for the CL hardware model and remove `tcSquash[tid]` /
   `noSquashFromTC[tid]` references.

7. **[MAJOR]** Add the missing ROB→Commit signals to §1.2:
   `rob_head_valid_per_thread`, `rob_head_ready_per_thread`,
   `rob_retire_count_actual`, `rob_can_commit`, `rob_entries_changed`, and
   `rob_clear_can_commit_seqnum`. Align with `O3_Control_Spec.md` §2.4 and
   `ROB_Block_Spec.md` §1.6.

8. **[MAJOR]** Add `bc_done_seqnum` consumers: list IEW (store-commit trigger)
   and Rename (history reclamation) in §1.6, not just Fetch/BAC. Describe the
   store-writeback triggering mechanism.

9. **[MAJOR]** Add `cmt_fip_full` to §1.5 as a Commit → Rename output (matches
   `Rename_Block_Spec.md` §1.8). Without it, the ROB squash walk cannot be
   back-pressured when the FIP FIFO is full.

10. **[MAJOR]** Add the `bc_serialize_after_active` detection-window mitigation:
    reference the `rob_insert_is_serialize_after[InsertWidth]` signal from
    Rename to IQ (defined in Rename/IQ specs) and document the window between
    IQ dispatch and ROB-head arrival.

11. **[MAJOR]** Add `bc_rob_empty` implementation constraints to §3.9:
    (a) `checkEmptyROB` set-and-evaluate is combinational within one cycle;
    (b) synthesis `keep_combinational` / `set_max_delay` directive required;
    (c) consumer-latch register requirements (Rename `rob_empty_latched`, IEW
    `rob_empty_seen`); (d) the `hasStoresToWB_prev[tid]` register and
    `stores_wb_falling_edge` formula.

12. **[MAJOR]** Clarify `all_threads_rob_empty_guard` in §3.11: either (a)
    state it is a deliberate deviation from `cpu->instList.empty()` and
    document that in-flight IQ/LSQ/skid-buffer instructions are not checked, or
    (b) expand the guard to include `iq_empty[*]`, `lsq_empty[*]`,
    `rename_skid_empty[*]`.

13. **[MAJOR]** Resolve `bc_used_rob` source: either (a) source it from the
    ROB's `rob_entries_changed` input (add to §1.2), or (b) document that
    Commit derives it internally and explain how Rename-only insertions (no
    Commit retire) are surfaced on `bc_used_rob`.

14. **[MAJOR]** Add `fip_fifo` overflow handling to §2.3 and §3.10: (a)
    worst-case depth analysis (1× vs 2× `ROBSize × MaxDestRegs`); (b) overflow
    behavior (stall via `cmt_fip_full`); (c) the three drain-starvation
    options (minimum reservation, starvation counter, proof-of-no-starvation).

15. **[MINOR]** Add explicit statement that Rename→ROB insertion (`getInsts()`)
    is moved out of Commit to a direct Rename→ROB interface (per ROB spec
    §1.1), and that `markCompletedInsts()` is replaced by the WB→ROB direct
    update path.

16. **[MINOR]** State that only `Running` threads are commit-eligible (§2.4),
    and note the single-thread SMT bypass.

17. **[MINOR]** Add `bc_done_seqnum` dual semantics (commit seqNum vs squash
    boundary seqNum) to §1.6 signal description.

18. **[MINOR]** Clarify `canHandleInterrupts` and `interrupt` are per-thread
    SMT extensions (gem5 is thread-0-only global); single-thread designs may
    collapse to 1 bit.

19. **[MINOR]** Add the `rob_find_inst` CAM-vs-SRAM latency assumption to §3.7
    or §1.2.

20. **[MINOR]** State SMT arbiter timing (combinational `cmt_thread_select`),
    and note `syscallRetryLatency` is a CPU parameter (not Commit-local).

21. **[MINOR]** Move `avoidQuiesceLiveLock` from §2.2 (Global State) to §2.1
    (Per-Thread State), or clarify the table grouping.

22. **[MINOR]** Add the squashed-head case to the §3.3 `commitHead` return-case
    table (or note it is handled upstream in §3.2 step 6).
