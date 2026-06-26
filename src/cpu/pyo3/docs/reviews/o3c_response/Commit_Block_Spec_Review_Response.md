# Commit Block — Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3c/Commit_Block_Spec_Review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/Commit_Block_Spec.md`
> Evidence base: gem5 C++ (`src/cpu/o3/commit.cc`, `src/cpu/o3/commit.hh`), gem5 reference spec (`src/cpu/pyo3/docs/block_spec_gem5/Commit_Block_Spec.md`), sibling CL specs (`ROB_Block_Spec.md`, `Rename_Block_Spec.md`, `O3_Control_Spec.md`), implementation context (`src/cpu/pyo3/docs/changes/o3_control/CONTEXT.md`).

## Verdict

**ACCEPT WITH FIXES.** The CL Commit spec is well-structured and faithfully captures the
core commit pipeline, the four-squash-source priority chain, the `freeingInProgress` drain
protocol, and the `emptyROB` four-way conjunction. The review is rigorous and almost every
finding is **valid** when checked against the gem5 C++ source and the gem5 reference spec.
Two findings are **BLOCKER** cross-block ownership contradictions (`youngestSeqNum`,
`trapSquash`/`tcSquash` state omission); six are **MAJOR** internal defects (phase-ordering
reversal, `avoidQuiesceLiveLock` inverted condition, trap-latency arithmetic,
`all_threads_rob_empty_guard` approximation, `bc_rob_empty` synthesis constraints,
`fip_fifo` overflow); and six are **MAJOR cross-block** signal-set/ownership mismatches that
cannot be unilaterally resolved here. The CONTEXT.md already records implementation decisions
that contradict the spec (`bc_serialize_after_active` simplified, `tcSquash` unreachable,
multi-instruction commit limited to 1, FIP min reservation not enforced, interrupt/drain
unimplemented) — these are called out below so the spec can be reconciled with the chosen
implementation path. Concrete spec-change wording is proposed for every internal issue; the
cross-block conflicts are flagged for main-agent arbitration with a concrete recommendation
each.

---

## Issue-by-Issue Analysis

### Issue 1: `getInsts()` / Rename→ROB insert path moved out of Commit not stated (§1.1, MAJOR)
- **Review claim**: In gem5 Commit owns `getInsts()` which pulls instructions from Rename and
  inserts them into the ROB, updating `youngestSeqNum[tid]` at `commit.cc:1318`. The CL spec
  silently drops this responsibility without stating that Rename→ROB insertion is now direct.
- **Validity**: **Valid.** Evidence: `commit.cc:1318` (`youngestSeqNum[tid] = inst->seqNum`)
  sits inside `Commit::getInsts()`, confirming Commit owns insertion in gem5. The CL spec §1.1
  states only that "Instruction completion is written directly into the ROB by the writeback
  path" and §1.2 has no `fromRename` port — but never states the Rename→ROB insert path has
  moved. The ROB spec §1.1 (`rename_to_rob`, "Rename asserts the request and the ROB returns
  an acknowledge") and §1.2 confirm the direct Rename→ROB interface exists. A reader could
  infer the gem5 path is still in effect.
- **HW adaptation assessment**: Moving `getInsts()` out of Commit is a correct and
  HW-motivated decomposition — insertion is a structural ROB operation and does not belong in
  the commit control block. The deviation just needs to be stated, not reversed.
- **Recommendation**: **ACCEPT WITH FIX.** Add an explicit deviation note to §1 intro or §1.1.
- **Proposed spec change**: After the §1.1 header, insert:
  > **Deviation from gem5:** gem5's `Commit::getInsts()` (which pulls instructions from
  > Rename, inserts them into the ROB, and updates `youngestSeqNum`) is **removed** from this
  > block. Rename→ROB insertion is a direct combinational interface defined in
  > `ROB_Block_Spec.md` §1.1; the ROB owns `youngest_seqnum[tid]` (see §1.2 input
  > `rob_youngest_seqnum`). The `iew_to_commit` bus below carries only squash/redirect
  > information; instruction completion is written directly into the ROB by the writeback path.

### Issue 2: `markCompletedInsts()` removal only implicit (§1.1, MINOR)
- **Review claim**: §1.1 says completion is written directly into the ROB by the writeback path
  but never names the gem5 function being replaced (`markCompletedInsts()` at `commit.cc:1327`).
- **Validity**: **Valid.** Evidence: `commit.cc:628-631` calls `markCompletedInsts()` from
  `tick()` after `commit()`; the function body at `commit.cc:1328` grabs completed insts from
  the IEW IQ and marks them in the ROB. The CL spec replaces this with the WB→ROB direct
  update path (ROB spec §1.7 `wb_rob_update_*`), but does not name the removed function.
- **HW adaptation assessment**: WB→ROB direct update is a correct HW refinement (eliminates
  the IQ→Commit→ROB round-trip). Naming the replaced function aids traceability.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Append to the §1.1 note:
  > gem5's `Commit::markCompletedInsts()` (pulling completed insts from the IEW IQ and
  > marking them complete in the ROB, `commit.cc:1328`) is **removed**; completion is written
  > directly into the ROB via the `wb_rob_update_*` interface (`ROB_Block_Spec.md` §1.7).

### Issue 3: TC squash interface missing (§1.1 / §2.1 / §3.7, MAJOR)
- **Review claim**: §3.7 lists `tcSquash[tid]` in the priority chain and §2.1 lists
  `noSquashFromTC[tid]`, but no input port exists for an external agent to request a TC squash
  (gem5 `generateTCEvent()` at `commit.cc:494`). Either define a `tc_squash_req` input or
  state TC squashes are out of scope.
- **Validity**: **Valid.** Evidence: `commit.cc:494-499` (`generateTCEvent` sets
  `tcSquash[tid] = true`); `commit.cc:773` consumes `tcSquash[tid]` in the priority chain.
  The CL spec §3.7 priority chain references `tcSquash[tid]` (step 2) and §2.1 references
  `noSquashFromTC[tid]`, but §1.x defines no port that sets them. **CONTEXT.md (Known Gap #4)**
  already records: *"tcSquash trigger (Spec 3.7): No TC-write interface exists;
  `_state_tc_squash` never set True. Branch is unreachable."* So the implementation has
  already decided TC squashes are out of scope, but the spec still references the state and
  the priority-chain slot.
- **HW adaptation assessment**: TC squashes (external ThreadContext writes, e.g., debugger
  single-step) are a simulation/Full-System feature that has no clean hardware equivalent
  (there is no external agent that rewrites the register file mid-pipeline in real silicon).
  Dropping the interface is the right HW call; the spec must be reconciled to match.
- **Recommendation**: **ACCEPT WITH FIX.** State TC squashes are out of scope and remove the
  dangling references (or, alternatively, keep `noSquashFromTC` as a trap-critical-section
  guard only and drop `tcSquash` from the priority chain). Since CONTEXT.md has already
  committed to the out-of-scope path, the spec should follow.
- **Proposed spec change**: In §1 (interfaces), add a scope note:
  > **TC squash out of scope:** gem5's `generateTCEvent()` / `tcSquash[tid]` path
  > (`commit.cc:494`) requires an external ThreadContext write interface that has no
  > hardware equivalent. TC squash is **out of scope** for this CL model. The `tcSquash[tid]`
  > slot is removed from the §3.7 priority chain. `noSquashFromTC[tid]` is retained **only** as
  > a trap-critical-section guard (asserted around `cpu_trap()` in §3.6), not as a TC-squash
  > suppressor. (Implementation gap recorded in CONTEXT.md Known Gap #4.)

### Issue 4: Thread-exit handling on trapSquash omitted (§1.1, MINOR)
- **Review claim**: `commit.cc:771-772` schedules `scheduleThreadExitEvent(tid)` when a thread
  is exiting during `trapSquash`. The CL spec does not address thread exit/removal.
- **Validity**: **Valid.** Evidence: `commit.cc:771-772` calls `cpu->scheduleThreadExitEvent(tid)`
  inside the `trapSquash` branch. The CL spec §3.6/§3.7 do not mention thread exit.
- **HW adaptation assessment**: Thread exit is a simulation/OS-layer concern (thread
  deallocation); in real hardware, a thread "exiting" is a context flush, not a structural
  removal. Omission is reasonable for a CL model, but a one-line scope note prevents the
  reader assuming the gem5 path applies.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Append to the §3.4 scope note:
  > Thread-exit handling (`scheduleThreadExitEvent` at `commit.cc:772`) is a simulation/OS-layer
  > concern and is out of scope; a "thread exit" in hardware is a context flush, handled by the
  > drain/quiesce path (§3.12), not a structural block removal.

### Issue 5: Single-thread SMT bypass not mentioned (§2.4, MINOR)
- **Review claim**: `getCommittingThread()` (`commit.cc:1428-1470`) bypasses arbitration when
  `numThreads == 1`. §2.4 does not mention this.
- **Validity**: **Valid.** Evidence: `commit.cc:1430` (`if (numThreads > 1)` — the single-thread
  path returns the sole thread directly). The CL spec §2.4 describes the two policies without
  noting the bypass.
- **HW adaptation assessment**: The bypass is a trivial gate-level optimization (skip the
  priority mux when `numThreads == 1`). Worth a one-line note for implementers.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Append to §2.4:
  > When `MaxThreads == 1`, the arbiter is bypassed and the sole thread is selected directly
  > (matches `commit.cc:1430`).

### Issue 6: Eligible commit states not enumerated (§2.4, MINOR)
- **Review claim**: C++ only commits from threads in `Running`, `Idle`, or `FetchTrapPending`
  (`commit.cc:1440-1442`). The CL spec merges `Idle` into `Running` and drops `FetchTrapPending`
  (dead code) but never states only `Running` threads are commit-eligible.
- **Validity**: **Valid.** Evidence: `commit.cc:1440-1442`, `:1463-1465`, `:1482-1484`,
  `:1508-1511` all gate commit eligibility on
  `commitStatus == Running || Idle || FetchTrapPending`. The CL spec §6.1 merges `Idle` into
  `Running` and §6.1 note confirms `FetchTrapPending` is dropped as dead code — so the
  effective gate is "`Running` only" — but §2.4 does not state this.
- **HW adaptation assessment**: Correct simplification (gem5's `Idle` is a pre-start state
  that is functionally `Running` for commit; `FetchTrapPending` is dead code per the gem5
  reference §2.8). The simplification just needs to be stated.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Append to §2.4 (after the exiting-thread-priority sentence):
  > Only threads in the `Running` state are commit-eligible. (gem5 also permits `Idle` and
  > `FetchTrapPending`; `Idle` is merged into `Running` per §6.1, and `FetchTrapPending` is
  > dropped as dead code per the gem5 reference §2.8.)

### Issue 7: Missing ROB→Commit signals from O3_Control §2.4 / ROB §1.6 (§1.2, MAJOR — CROSS-BLOCK)
- **Review claim**: §1.2 omits `rob_head_valid_per_thread`, `rob_head_ready_per_thread`,
  `rob_retire_count_actual`, `rob_can_commit`, `rob_entries_changed`, and
  `rob_clear_can_commit_seqnum` — all defined in O3_Control §2.4 and/or ROB §1.6.
- **Validity**: **Valid.** Evidence:
  - `ROB_Block_Spec.md` §1.6 defines `rob_head_valid_per_thread[MaxThreads]` (line 93),
    `rob_head_ready_per_thread[MaxThreads]` (line 94), `rob_can_commit` (line 95),
    `rob_retire_count_actual` (line 97), `rob_entries_changed[MaxThreads]` (line 102),
    `rob_youngest_seqnum[MaxThreads]` (line 103).
  - `ROB_Block_Spec.md` §1.5 defines `rob_clear_can_commit_seqnum` (line 82).
  - `O3_Control_Spec.md` §2.4 (ROB → Commit outputs table) lists `rob_head_valid_per_thread`,
    `rob_head_ready_per_thread`, `rob_retire_count_actual`, `rob_entries_changed`.
  - CL §1.2 has only the scalar `rob_head_valid`/`rob_head_ready` and `rob_retire_count`
    (Commit's *request*, not the *actual* retire count), and lacks the per-thread arrays, the
    OR-reduction quick-check, the entries-changed pulse, and the clear-can-commit seqnum.
- **HW adaptation assessment**: The per-thread head-valid/ready arrays are **required** for
  the §2.4 `OldestReady` SMT policy (it scans all threads' heads by seqNum). Without them the
  policy is unimplementable. `rob_can_commit` is a useful quick-check to short-circuit the
  arbiter. `rob_entries_changed` is the correct source for `bc_used_rob` (see Issue 16).
  `rob_retire_count_actual` is needed for accurate commit accounting. `rob_clear_can_commit_seqnum`
  is debug/consistency (MINOR).
- **Recommendation**: **ACCEPT WITH FIX — CROSS-BLOCK, FLAGGED FOR MAIN-AGENT ARBITRATION.**
  The ROB and O3_Control specs already define these signals; the Commit spec must consume them.
  See Cross-Block Conflicts §2.
- **Proposed spec change**: See Cross-Block Conflicts §2.

### Issue 8: `bc_done_seqnum` consumer list incomplete (§1.6, MAJOR — CROSS-BLOCK)
- **Review claim**: §1.6 lists `bc_done_seqnum` under "To Fetch / BAC" only. Per gem5 reference
  §3.5.1 and O3_Control §5.3, it is also consumed by IEW (store-writeback trigger) and Rename
  (history reclamation).
- **Validity**: **Valid.** Evidence:
  - `O3_Control_Spec.md` §5.3 backward-bus table lists `doneSeqNum` consumers as **Rename, IEW**
    (and the §5.3 intro says "Commit" is the source).
  - gem5 C++ drives `toIEW->commitInfo[tid].doneSeqNum` at `commit.cc:521`, `:823`, `:1013`
    (commit, IEW-squash, and normal-commit paths) — confirming IEW is a consumer.
  - The gem5 reference §3.5.1 documents the store-commit triggering semantics: advancement past
    a store's seqNum permits the LSQ to commit the store to memory.
  - CL §1.6 lists `bc_done_seqnum` only in the "To Fetch / BAC" table (line 98); the "To IEW / IQ"
    table (lines 118-125) does not include it.
- **HW adaptation assessment**: `bc_done_seqnum` is a broadcast signal. Listing it under one
  consumer group only is misleading. The IEW store-commit trigger is load-bearing for memory
  ordering and must be called out.
- **Recommendation**: **ACCEPT WITH FIX — CROSS-BLOCK, FLAGGED FOR MAIN-AGENT ARBITRATION.**
  See Cross-Block Conflicts §4.
- **Proposed spec change**: See Cross-Block Conflicts §4.

### Issue 9: `cmt_thread_select` not mentioned (§1.2, MINOR)
- **Review claim**: gem5 reference §3.7 lists `cmt_thread_select` (internal SMT select). The CL
  spec does not mention it.
- **Validity**: **Valid.** The internal select register is implementation detail; mentioning it
  aids completeness.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Add a row to §2.4 or a note below it:
  > The selected thread is latched in an internal `cmt_thread_select` register for the duration
  > of the `commitInsts()` loop. The latch is combinational (selected inside `commitInsts()`,
  matching `commit.cc`'s `getCommittingThread()` call at `commit.cc:923`).

### Issue 10: `bc_squash` unified vs split signals note (§1.2, MINOR)
- **Review claim**: §1.6 splits the squash broadcast into `bc_rename_squash`, `bc_iew_squash`,
  `bc_decode_squash`. gem5 drives all three from the single `CommitComm.squash` field. A note
  that all three are sourced from the same Commit flag would prevent independent firing.
- **Validity**: **Valid.** Evidence: gem5 `CommitComm.squash` is a single field broadcast on the
  time buffer; each stage reads its own copy. Splitting into three named signals is a clean HW
  refinement (explicit fanout), but they must be driven together.
- **HW adaptation assessment**: The split is fine; the note prevents a subtle bug (one consumer
  missing a squash).
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Add a note under §1.6 (above "To Fetch / BAC"):
  > **Squash fanout:** `bc_rename_squash`, `bc_iew_squash`, and `bc_decode_squash` are all
  > sourced from the same internal Commit squash flag (gem5 `CommitComm.squash`). They must
  > fire simultaneously for a given `tid`; they are split into three named signals only for
  > explicit fanout — never assert one without the others.

### Issue 11: `trapSquash`/`tcSquash` not in state tables (§2.1/§2.2, BLOCKER)
- **Review claim**: §2.1 and §2.2 omit `trapSquash[tid]` and `tcSquash[tid]`, yet §3.6 and §3.7
  reference them.
- **Validity**: **Valid.** Evidence:
  - `commit.cc:139-140` declares `trapSquash[tid] = false; tcSquash[tid] = false;` at construction.
  - `commit.cc:314-315` resets them in `clearStates()`.
  - `commit.cc:386-387` resets them in `takeOverFrom()`.
  - `commit.cc:101` (`processTrapEvent`) sets `trapSquash[tid] = true`.
  - `commit.cc:499` (`generateTCEvent`) sets `tcSquash[tid] = true`.
  - `commit.cc:549` clears `trapSquash[tid] = false` in `squashFromTrap`.
  - `commit.cc:568` clears `tcSquash[tid] = false` in `squashFromTC`.
  - The CL spec §3.6 (`trapSquash[tid] = 1` from `processTrapEvent`) and §3.7 (priority chain
    listing `trapSquash[tid]` then `tcSquash[tid]`) both reference them, but §2.1 has no row.
  - §8 (Reset) also omits them.
- **HW adaptation assessment**: These are real per-thread state bits with defined producers and
  consumers. Their omission from the state table is a spec completeness defect, not a design
  choice.
- **Note on `tcSquash`**: Per Issue 3 / CONTEXT.md Gap #4, TC squash is out of scope. If the
  spec adopts the Issue 3 fix (drop `tcSquash` from the priority chain), then only `trapSquash`
  needs to be added to §2.1. If `tcSquash` is retained for documentation, it must still be
  listed with reset value 0 and a "currently unreachable (no TC-write interface)" note.
- **Recommendation**: **ACCEPT WITH FIX (BLOCKER).** Add `trapSquash[tid]` to §2.1. Resolve
  `tcSquash` per Issue 3.
- **Proposed spec change**: Add to §2.1 table (and to §8 Reset):
  | `trapSquash[tid]` | 1 | Set by `processTrapEvent` after `trapLatency`; consumed and cleared by `squashFromTrap` in §3.7 |
  
  And (if retained) add `tcSquash[tid]` with note: *"Set by `generateTCEvent` (out of scope,
  no TC-write interface; see §1 scope note). Reset value 0."*
  
  Add to §8 Reset table: `trapSquash[tid]` → 0 (and `tcSquash[tid]` → 0 if retained).

### Issue 12: `youngestSeqNum` ownership contradiction (§2.1 vs ROB §1.6 vs O3_Control §2.4, BLOCKER — CROSS-BLOCK)
- **Review claim**: §2.1 lists `youngestSeqNum[tid]` as Commit state, but ROB §1.6 defines
  `rob_youngest_seqnum[MaxThreads]` as a ROB output that "replaces Commit's internal
  `youngestSeqNum`." Direct contradiction.
- **Validity**: **Valid.** Evidence:
  - CL §2.1 line 165: `youngestSeqNum[tid]` listed as Commit per-thread state.
  - ROB §1.6 line 103: `rob_youngest_seqnum[MaxThreads]` — "Per-thread sequence number of the
    most recently inserted instruction; **replaces Commit's internal `youngestSeqNum`**."
  - ROB §2.1 line 138: `youngest_seqnum[tid]` is ROB per-thread state, updated at insert
    (ROB §3.1 line 226: `youngest_seqnum[tid] = rob_insert_inst[i].seqnum`).
  - O3_Control §2.4 lists `rob_youngest_seqnum` in the ROB → Commit outputs table.
  - gem5 C++ (`commit.cc:1318`) writes `youngestSeqNum[tid] = inst->seqNum` inside
    `Commit::getInsts()` — but `getInsts()` is **removed** in the CL model (Issue 1), so the
    gem5 writer no longer exists in Commit. The remaining C++ writers are `commit.cc:515`
    (`squashAll` empty-ROB fallback → `lastCommitedSeqNum`) and `commit.cc:818` (IEW squash →
    `squashed_inst`); both are Commit-initiated squash events.
- **HW adaptation assessment**: Since the CL model moves insertion to the ROB (Rename→ROB
  direct), the ROB is the natural owner of the "youngest inserted seqnum" — it already tracks
  this at insert time (ROB §3.1 line 226). Commit should **consume** `rob_youngest_seqnum`
  rather than maintain a duplicate. The squash-boundary updates (`commit.cc:515`, `:818`) are
  Commit-initiated and flow back to the ROB via `rob_squash_seqnum`; the ROB should update its
  `youngest_seqnum` to the squash boundary on squash (so `rob_youngest_seqnum` stays consistent
  post-squash). The empty-ROB fallback (`commit.cc:515` → `lastCommitedSeqNum`) is already
  covered by Commit's `lastCommitedSeqNum[tid]` (CL §2.1 line 166), which Commit passes back as
  `rob_squash_seqnum` when the ROB is empty.
- **Recommendation**: **FLAG-FOR-ARBITRATION (BLOCKER).** Recommend the ROB-owns model
  (Option A): drop `youngestSeqNum[tid]` from CL §2.1; add `rob_youngest_seqnum[MaxThreads]` to
  CL §1.2 as a ROB → Commit input. The ROB spec and O3_Control §2.4 already specify this —
  only the Commit spec needs updating. See Cross-Block Conflicts §1.
- **Proposed spec change**: See Cross-Block Conflicts §1.

### Issue 13: `canHandleInterrupts` scope ambiguous (§2.2, MINOR)
- **Review claim**: §2.2 lists `canHandleInterrupts[MaxThreads]` (per-thread). C++ only updates
  it for `tid == 0` (`commit.cc:1015-1016`); it is a global variable. The spec should state this
  is the per-thread SMT extension.
- **Validity**: **Valid.** Evidence: `commit.cc:1015-1016`: `if (tid == 0)
  canHandleInterrupts = !head_inst->isDelayedCommit();` — guarded by `tid == 0`, confirming
  gem5 treats it as thread-0-only global. The gem5 reference §2.10 documents this as an optional
  SMT extension.
- **HW adaptation assessment**: The per-thread SMT extension is the correct HW generalization
  (each thread's interrupt eligibility is independent). The spec should note the gem5
  limitation and that single-thread designs collapse to one bit.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Append to the `canHandleInterrupts` row in §2.2:
  > Per-thread SMT extension. gem5 updates this only for `tid == 0` as a global
  > (`commit.cc:1015-1016`); this spec generalizes to per-thread for SMT. Single-thread designs
  > may collapse to a single bit. (See gem5 reference §2.10.)
  
  **CONTEXT.md note**: Known Gap #7 records `canHandleInterrupts` is hardcoded `True` in the
  implementation (does not check `isDelayedCommit()`). The spec is correct; the implementation
  gap should be tracked separately.

### Issue 14: `interrupt[MaxThreads]` per-thread vs global (§2.2, MINOR)
- **Review claim**: §2.2 lists `interrupt[MaxThreads]`. C++ has it as a single global `Fault`.
- **Validity**: **Valid.** Same as Issue 13 — gem5 is thread-0-only; the spec generalizes.
- **Recommendation**: **ACCEPT (minor wording).** Combine with Issue 13 into one SMT-extension
  note.
- **Proposed spec change**: Append to the `interrupt` row in §2.2:
  > Per-thread SMT extension (gem5 is thread-0-only global; see gem5 reference §2.10).

### Issue 15: `_status` / `_nextStatus` omitted (§2.2, MINOR)
- **Review claim**: CPU deschedule activity flag — simulation-only. Omission acceptable; a
  one-line note helps.
- **Validity**: **Valid.** Evidence: `commit.cc:602-603` (`_nextStatus = Inactive`) and
  `:665` (`updateStatus()`) are gem5 simulation scheduling artifacts with no HW equivalent.
- **HW adaptation assessment**: Correctly omitted; a one-line note prevents confusion.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Append to §2.2:
  > CPU deschedule activity tracking (`_status` / `_nextStatus`, `commit.cc:602-665`) is
  > simulation-only and omitted.

### Issue 16: Per-cycle phase ordering reversed vs C++ (§3.1 / §4.1, MAJOR)
- **Review claim**: §3.1 lists `processSquashSources()` BEFORE `continueROBSquash()`. C++
  `tick()` does the opposite: lines 615-626 advance existing `ROBSquashing` walks first
  (`rob->doSquash(tid)`), then line 629 calls `commit()` which processes new squash sources.
- **Validity**: **Valid.** Evidence (direct read of `commit.cc:600-666`):
  - Lines 610-627: `for (tid : *activeThreads)` — if `commitStatus[tid] == ROBSquashing` and
    `!rob->isDoneSquashing(tid)`, call `rob->doSquash(tid)` (advance the **existing** walk).
    This is `continueROBSquash()`.
  - Line 629: `commit()` — which processes **new** squash sources (`commit.cc:763-781` priority
    chain: trap > TC > squashAfter > IEW) and then `commitInsts()`.
  
  The CL spec §3.1 pseudocode reverses these: `processSquashSources()` (new) then
  `continueROBSquash()` (existing). The §4.1 timing table Phase 1 ("Squash source priority
  check and ROB squash continue") is ambiguous but consistent with the §3.1 order.
- **HW adaptation assessment**: The reversal is **not benign**. If a thread is already in
  `ROBSquashing` and a new `trapSquash` arrives in the same cycle:
  - C++ order: the old walk advances one step (marking one more entry squashed — work that is
    discarded when the new squash supersedes it), then the new walk is initiated (does not
    advance until the next tick).
  - CL order: the new walk is initiated (replacing the old), then `continueROBSquash()`
    advances the new walk one step in the **same** cycle — a one-cycle acceleration of squash
    walk progress relative to gem5.
  
  This changes the squash-walk completion timing and thus the `rob_squash_done` →
  `Running` transition latency. Either match the C++ order or explicitly justify the deviation.
- **Recommendation**: **ACCEPT WITH FIX.** Match the C++ order.
- **Proposed spec change**: Rewrite §3.1 pseudocode:
  ```
  tick():
    clear per-cycle flags (committedStores, checkEmptyROB, ...)
    propagateInterrupt()                       # optional full-system
    continueROBSquash()                        # advance EXISTING ROBSquashing walks first
    processSquashSources()                     # then initiate NEW squashes: trap > TC > squashAfter > IEW
    if not all threads in ROBSquashing:
        commitInsts()
    broadcastBackwardBus()
  ```
  And update §4.1 Phase 1 to: "Continue existing ROB squash walks (`rob->doSquash`), then
  initiate new squashes (trap > TC > squashAfter > IEW priority). Combinational / registered
  state."

### Issue 17: `avoidQuiesceLiveLock` trigger condition inverted (§3.4 step 9, MAJOR)
- **Review claim**: §3.4 step 9 says "If `avoidQuiesceLiveLock[tid]` is set, **no interrupt is
  pending**, and the instruction reaches an interrupt-enable boundary, call `squashAfter(...)`."
  The C++ requires `cpu->checkInterrupts(0)` to be **true** while the local `interrupt` latch
  is empty.
- **Validity**: **Valid.** Evidence (`commit.cc:1090-1092`, exact text):
  ```c
  if (!interrupt && avoidQuiesceLiveLock &&
      onInstBoundary && cpu->checkInterrupts(0))
      squashAfter(tid, head_inst);
  ```
  The condition is: (a) local `interrupt` latch is **empty** (`!interrupt`), (b)
  `avoidQuiesceLiveLock` is set, (c) at an instruction boundary, (d) **the interrupt
  controller currently reports a pending interrupt** (`cpu->checkInterrupts(0)` is true).
  
  The live-lock scenario: an interrupt was previously captured then cleared (e.g., by an HTM
  transaction or a masking change at `commit.cc:676`, `:932`), setting
  `avoidQuiesceLiveLock = true`. On the next instruction boundary, the local `interrupt` latch
  is empty (so the normal `handleInterrupt()` path at `commit.cc:683` does not fire because
  `interrupt` is NoFault), but the interrupt controller still has a pending interrupt. Without
  the `squashAfter`, the pipeline would keep committing without ever taking the interrupt — a
  live-lock. The `squashAfter` forces a drain so `handleInterrupt()` can fire on the drained
  pipeline.
  
  The CL spec's "no interrupt is pending" phrasing is ambiguous and reads as the opposite
  ("interrupt controller has no interrupt"), which would never trigger.
- **HW adaptation assessment**: The condition is subtle but correct in gem5. The spec wording
  must be precise.
- **Recommendation**: **ACCEPT WITH FIX.** Rewrite step 9 to match the C++ exactly.
- **Proposed spec change**: Replace §3.4 step 9's second bullet with:
  > - If `avoidQuiesceLiveLock[tid]` is set, **the local `interrupt[tid]` latch is empty**
  >   (`!interrupt[tid].valid`), **and the interrupt controller currently reports a pending
  >   interrupt** (`int_controller_pending[tid]` is true), and the instruction is at an
  >   interrupt-enable boundary (`onInstBoundary`): call `squashAfter(tid, head_inst)`. This
  >   breaks the live-lock where an interrupt was captured-then-cleared (setting
  >   `avoidQuiesceLiveLock`) but the controller still has it pending; without the forced
  >   drain, `handleInterrupt()` would never fire because the local latch is empty.
  >   (`commit.cc:1090-1092`.)

### Issue 18: Trap latency in §4.2 arithmetically wrong (§4.2, MAJOR)
- **Review claim**: The trap-latency row says "`trapLatency + 2` cycles | 1 cycle IEW→Commit +
  `trapLatency` + 1 cycle to process `trapSquash`." The "1 cycle IEW→Commit" term does not
  apply: the fault is written to the ROB head by the WB→ROB path, not the `iew_to_commit`
  forward bus (which §1.1 says carries only squash/redirect info). The correct latency from
  fault detection at the ROB head to backward-bus squash is `trapLatency + 1`.
- **Validity**: **Valid.** Evidence:
  - CL §1.1 (line 22): "Carries only squash/redirect information. Instruction completion is
    written directly into the ROB by the writeback path." So the fault reaches the ROB head
    via `wb_rob_update_fault` (ROB §1.7 line 116), not the `iew_to_commit` bus.
  - `commit.cc:468-477` (`generateTrapEvent`): schedules `processTrapEvent` after `trapLatency`
    cycles (`Cycles latency = ... : trapLatency`).
  - `commit.cc:97-101` (`processTrapEvent`): sets `trapSquash[tid] = true`.
  - The next `commit()` call (next tick) processes `trapSquash` → `squashFromTrap` → backward
    bus (`commit.cc:541-552`).
  
  Timing chain (from fault detection at ROB head):
  - Cycle N: Commit reads faulting head, calls `cpu_trap()`, `generateTrapEvent` scheduled
    for cycle N+`trapLatency`.
  - Cycle N+`trapLatency`: `processTrapEvent` fires, sets `trapSquash[tid] = 1`.
  - Cycle N+`trapLatency+1`: `commit()` processes `trapSquash` → `squashFromTrap` → backward
    bus broadcast.
  
  Total: `trapLatency + 1` cycles from fault detection at the ROB head. The "1 cycle
  IEW→Commit" term is spurious (the fault does not travel on that bus).
  
  If the spec intends to count from WB writing the fault (one cycle earlier, per §4.2
  "WB → `canCommit` visible in ROB | 1 cycle (default)"), a separate row should be added for
  that +1.
- **HW adaptation assessment**: The arithmetic is simply wrong relative to the spec's own §1.1
  statement. No design choice involved.
- **Recommendation**: **ACCEPT WITH FIX.** Fix the row and optionally add a WB-row.
- **Proposed spec change**: Replace the §4.2 trap-latency row with:
  | Trap detection (fault at ROB head) → backward bus squash | `trapLatency + 1` cycles | Cycle N: fault detected at ROB head, `generateTrapEvent` scheduled; cycle N+`trapLatency`: `processTrapEvent` sets `trapSquash`; cycle N+`trapLatency+1`: `squashFromTrap` → backward bus. |
  And add a separate row:
  | WB writes fault → fault visible at ROB head | 1 cycle (default) | Registered WB→ROB update (§4.2 last row). Fault travels on `wb_rob_update_fault`, not `iew_to_commit`. |

### Issue 19: `all_threads_rob_empty_guard` under-specified (§3.11, MAJOR)
- **Review claim**: §3.11 defines the guard as "every thread's ROB is structurally empty
  (`rob_is_empty[*]`) and no stores are pending writeback." C++ uses `cpu->instList.empty()`,
  a global list of all in-flight instructions across all stages — not just the ROB.
- **Validity**: **Valid.** Evidence: `commit.cc:683` (`if (canHandleInterrupts &&
  cpu->instList.empty())`) and `:717` (debug print using `cpu->instList.empty()`).
  `cpu->instList` is the global `InstList` holding every DynInst from fetch through commit
  (Rename skid buffer, decode queues, IQ, LSQ, ROB). The CL guard (`rob_is_empty[*]` + no
  stores pending) checks only the ROB and store-WB, missing IQ/LSQ/skid-buffer in-flight
  instructions. An interrupt could fire while instructions are still executing in the IQ/LSQ.
- **HW adaptation assessment**: `cpu->instList.empty()` is a gem5 simulation artifact (a
  linked list of all live DynInsts). A direct HW equivalent would require OR-reducing empty
  flags from every pipeline stage. The CL approximation is a deliberate simplification, but
  it has a real correctness consequence: an interrupt taken while IQ/LSQ/skid-buffer
  instructions are in flight would not have a fully quiesced pipeline. Two options:
  (a) document the deviation and accept the consequence (interrupts may be taken slightly
  early — generally benign because the trap squash flushes younger instructions anyway, but
  semantically different from gem5); or (b) expand the guard.
- **Recommendation**: **ACCEPT WITH FIX.** Recommend Option (b) (expand the guard) for
  correctness, with a note that single-thread/simple-pipeline designs may collapse the
  additional flags. If the implementation chooses (a), document it as a deviation in the spec.
- **Proposed spec change**: Replace the §3.11 guard definition with:
  > `all_threads_rob_empty_guard` is true when **every** thread is fully quiesced:
  > `rob_is_empty[*]` AND `iq_empty[*]` AND `lsq_empty[*]` AND `rename_skid_empty[*]` AND
  > `!iew_has_stores_to_wb[*]` AND `!committedStores[*]`. This matches gem5's
  > `cpu->instList.empty()` (`commit.cc:683`), which is the global list of all in-flight
  > instructions across all stages. The `iq_empty`/`lsq_empty`/`rename_skid_empty` inputs are
  > sourced from the IEW and Rename blocks (cross-reference: IEW spec, Rename spec §1.1).
  >
  > **Deviation alternative (simplified guard):** A CL model that does not have visibility
  > into IQ/LSQ/skid-buffer occupancy may approximate the guard as `rob_is_empty[*]` AND
  > `!iew_has_stores_to_wb[*]` AND `!committedStores[*]`. This is a deliberate deviation:
  > an interrupt may be taken while instructions are still in flight in the IQ/LSQ/skid
  > buffer. The subsequent trap squash flushes them, so the architectural state is correct,
  > but the timing differs from gem5. If this alternative is used, it must be documented here
  > and tracked.
  
  **CONTEXT.md note**: Known Gap #2 records interrupt handling is unimplemented. The guard
  choice should be made now so the implementation can follow.

### Issue 20: `bc_serialize_after_active` detection-window mitigation missing (§1.6, MAJOR — CROSS-BLOCK)
- **Review claim**: §1.6 defines the signal as "`SerializeAfter` instruction is at ROB head."
  The gem5 reference §3.5.4 documents a correctness-critical detection window: between the
  `SerializeAfter` instruction's IQ dispatch and its arrival at the ROB head, younger
  instructions in the IQ could issue before the serialization constraint is enforced. The
  required mitigation is a `rob_insert_is_serialize_after[InsertWidth]` signal from Rename to
  IQ.
- **Validity**: **Valid.** Evidence (gem5 reference §3.5.4, lines 2401-2411): the
  `rob_insert_is_serialize_after[InsertWidth]` signal is asserted at ROB insert time (same
  cycle as Rename inserts the instruction) so the IQ can immediately hold younger
  instructions. The Commit-produced `bc_serialize_after_active` only fires when the
  `SerializeAfter` instruction reaches the ROB head — leaving a window. The gem5 reference
  §3.5.4 (line 2401-2406) and the resolution note (line 3382) confirm this is a required
  mitigation. The CL spec §1.6 omits both the window discussion and the mitigation signal.
- **HW adaptation assessment**: This is a real correctness gap. An implementer following the CL
  spec alone would produce incorrect serialization behavior. The `rob_insert_is_serialize_after`
  signal is owned by the Rename→IQ interface (its definition belongs in the Rename/IQ specs),
  but the Commit spec must call out the dependency.
- **CONTEXT.md note**: Known Gap #10 records `bc_serialize_after_active` is "never asserted
  (commented as simplified)" in the implementation. So the implementation has already
  simplified this away, but the spec should still document the full design (and note the
  implementation gap) so the gap is visible.
- **Recommendation**: **ACCEPT WITH FIX — CROSS-BLOCK, FLAGGED FOR MAIN-AGENT ARBITRATION.**
  The Commit spec should add a note referencing the mitigation signal (defined in Rename/IQ
  specs). See Cross-Block Conflicts §5.
- **Proposed spec change**: See Cross-Block Conflicts §5.

### Issue 21: `bc_rob_empty` synthesis constraints missing (§3.9, MAJOR)
- **Review claim**: §3.9 describes the four-way conjunction but omits the implementation
  detail from gem5 reference §2.7: `checkEmptyROB[tid]` is set and evaluated combinationally
  within the same cycle (set at `commit.cc:875`, evaluated at `commit.cc:886-888`, cleared at
  `commit.cc:888`). This requires a `keep_combinational` synthesis directive and a
  `set_max_delay` constraint. Consumer-latch requirements (Rename `rob_empty_latched`, IEW
  `rob_empty_seen`) are also absent.
- **Validity**: **Valid.** Evidence (direct read of `commit.cc:868-893`):
  - Line 868-875: within the per-thread loop in `commit()`, if `changedROBNumEntries[tid]` is
    true and `rob->isEmpty(tid)`, set `checkEmptyROB[tid] = true`.
  - Line 886-888: in the **same** loop iteration (same cycle, same combinational block), if
    `checkEmptyROB[tid] && rob->isEmpty(tid) && !iewStage->hasStoresToWB(tid) &&
    !committedStores[tid]`, clear `checkEmptyROB[tid] = false` and drive `emptyROB = true`.
  - So `checkEmptyROB` is set AND evaluated AND cleared within one `commit()` call — a
    combinational set-and-evaluate path.
  - gem5 reference §2.7 (lines 823-840) documents the `keep_combinational` directive and
    `set_max_delay = clock_period / 2` constraint.
  - gem5 reference §2.7 (lines 949-956) documents the `hasStoresToWB_prev[tid]` register and
    the `stores_wb_falling_edge` formula:
    ```
    stores_wb_falling_edge[tid] = hasStoresToWB_prev[tid] && !iew_has_stores_to_wb[tid]
    checkEmptyROB[tid] = (changedROBNumEntries[tid] && rob->isEmpty(tid))
                         || (stores_wb_falling_edge[tid] && rob->isEmpty(tid) && !committedStores[tid])
    ```
  - CL §3.9 mentions "on the falling edge of `iew_has_stores_to_wb[tid]`" (line 346) but does
    not show the register or the formula, and omits the synthesis constraints entirely.
- **HW adaptation assessment**: Without the synthesis constraint, an RTL implementer would
  naturally pipeline-register `checkEmptyROB`, which would clear it before the four-way
  conjunction evaluates — silently breaking `bc_rob_empty` permanently. The consumer-latch
  requirements (Rename must latch `bc_rob_empty` into `rob_empty_latched`; IEW into
  `rob_empty_seen`) are needed because `bc_rob_empty` is a single-cycle pulse.
- **Recommendation**: **ACCEPT WITH FIX.** Add the synthesis constraints, the falling-edge
  formula, and the consumer-latch requirements to §3.9.
- **Proposed spec change**: Append to §3.9:
  > **Implementation constraints (from gem5 reference §2.7):**
  >
  > 1. **Combinational set-and-evaluate.** `checkEmptyROB[tid]` is set, evaluated, and cleared
  >    within the same cycle (set at `commit.cc:875`, evaluated at `commit.cc:886-888`,
  >    cleared at `commit.cc:888`). An RTL implementer must NOT insert a pipeline register on
  >    this path. Apply a `keep_combinational` synthesis directive (e.g.,
  >    `(* keep = "true" *)` on the combinational net) to prevent the tool from breaking the
  >    path.
  >
  > 2. **Timing constraint.** Apply `set_max_delay = clock_period / 2` on the
  >    `checkEmptyROB → bc_rob_empty` path. The combinational pulse (≈4 gate delays: 2 for the
  >    set AND plus 2 for the four-way conjunction) must complete within half the clock period.
  >
  > 3. **Falling-edge re-evaluation.** Implement with a 1-bit register
  >    `hasStoresToWB_prev[tid]` latching the previous cycle's `iew_has_stores_to_wb[tid]`:
  >    ```
  >    stores_wb_falling_edge[tid] = hasStoresToWB_prev[tid] && !iew_has_stores_to_wb[tid]
  >    checkEmptyROB[tid] = (changedROBNumEntries[tid] && rob_is_empty[tid])
  >                         || (stores_wb_falling_edge[tid] && rob_is_empty[tid] && !committedStores[tid])
  >    ```
  >    This re-evaluates the four-way conjunction when the store-WB blocking condition clears,
  >    even without a new ROB entry change.
  >
  > 4. **Consumer-latch requirements.** Because `bc_rob_empty` is a single-cycle pulse,
  >    consumers must latch it:
  >    - Rename: latch into `rob_empty_latched[tid]` (consumed for SerializeBefore drain).
  >    - IEW: latch into `rob_empty_seen[tid]` (consumed for trap/interrupt quiescence).

### Issue 22: `hasStoresToWB` falling-edge re-evaluation under-specified (§3.9, MINOR)
- **Review claim**: §3.9 mentions the falling edge but does not show the implementation.
- **Validity**: **Valid.** Subsumed by Issue 21's proposed fix (point 3).
- **Recommendation**: **ACCEPT (merged into Issue 21).**

### Issue 23: `bc_done_seqnum` dual semantics not noted (§1.6, MINOR)
- **Review claim**: §3.4 step 5 sets it to `head_inst.seqNum` on commit; §3.7 sets it to
  `squashed_inst` on squash. Both are correct (`commit.cc:1013`, `commit.cc:823`). The dual
  semantics should be noted in §1.6.
- **Validity**: **Valid.** Evidence: `commit.cc:1013` (`toIEW->commitInfo[tid].doneSeqNum =
  head_inst->seqNum` on commit) and `commit.cc:823` (`toIEW->commitInfo[tid].doneSeqNum =
  squashed_inst` on IEW squash). The §1.6 description ("Latest retired or squashed seqNum") is
  terse and does not distinguish.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Expand the §1.6 `bc_done_seqnum` description to:
  > Latest retired **or squashed** seqNum. On normal commit (§3.4 step 5): set to
  > `head_inst.seqNum` (`commit.cc:1013`). On IEW squash (§3.7): set to `squashed_inst`, the
  > squash boundary (`commit.cc:823`). Consumers (Fetch/BAC, IEW, Rename) treat the value as
  > "all instructions with seqNum ≤ `bc_done_seqnum` are no longer in flight."

### Issue 24: `commitHead` return-case table omits squashed-head case (§3.3, MINOR)
- **Review claim**: The table has 4 rows; the squashed-head case is handled in §3.2 step 6
  before `commitHead` is called, but the table should note this.
- **Validity**: **Valid.** §3.2 step 6 retires squashed heads silently before `commitHead`,
  so the table correctly excludes it — but a reader landing on §3.3 would not know.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Add a note above the §3.3 table:
  > Squashed-head entries are retired silently in §3.2 step 6, before `commitHead()` is
  > invoked; this table covers only the non-squashed cases.

### Issue 25: `avoidQuiesceLiveLock` in wrong table (§2.2, MINOR)
- **Review claim**: §2.2 (Global State) lists `avoidQuiesceLiveLock[MaxThreads]`, but it is
  per-thread.
- **Validity**: **Valid.** The `[MaxThreads]` width and the per-thread semantics
  (`commit.cc:677`, `:712`, `:933` all set/clear `avoidQuiesceLiveLock` in a per-thread
  context — though gem5 itself uses a global; see Issue 13/14). It belongs in §2.1.
- **Recommendation**: **ACCEPT (minor wording).** Move to §2.1.
- **Proposed spec change**: Move the `avoidQuiesceLiveLock[MaxThreads]` row from §2.2 to §2.1.

### Issue 26: `bc_used_rob` source ambiguous (§1.6 / §2.1, MAJOR — CROSS-BLOCK)
- **Review claim**: §1.6 describes `bc_used_rob` as "ROB entry count changed this cycle" but
  §1.2 does not list `rob_entries_changed[MaxThreads]` as an input. §2.1 lists
  `changedROBNumEntries[tid]` as Commit-internal. O3_Control §2.4 says `rob_entries_changed`
  drives `bc_used_rob`. If Commit derives it internally, it will miss Rename-only insertions.
- **Validity**: **Valid.** Evidence:
  - C++ `changedROBNumEntries[tid]` is set by Commit at `commit.cc:518` (squashAll),
    `:821` (IEW squash), and reset at `:429` (`updateStatus`). In gem5, Commit's `getInsts()`
    also touches ROB entries — but `getInsts()` is **removed** in the CL model (Issue 1).
  - Therefore, in the CL model, Commit's `changedROBNumEntries` would fire only on
    Commit-initiated retires/squashes, **not** on Rename-initiated inserts. `bc_used_rob`
    would not fire when Rename inserts without Commit retiring — a real inconsistency.
  - ROB §1.6 line 102 defines `rob_entries_changed[MaxThreads]` as "One-cycle pulse when
    `count[tid]` changes (insert **or** retire); drives `bc_used_rob`." This covers both
    insert and retire.
  - O3_Control §2.4 lists `rob_entries_changed` as a ROB → Commit output driving `bc_used_rob`.
  - CL §2.1 line 171 lists `changedROBNumEntries[tid]` as Commit-internal state.
- **HW adaptation assessment**: The ROB is the correct source — it sees both inserts (from
  Rename) and retires (from Commit). Commit's internal `changedROBNumEntries` is a gem5
  artifact of `getInsts()` living in Commit; with `getInsts()` removed, the internal copy is
  incomplete.
- **Recommendation**: **ACCEPT WITH FIX — CROSS-BLOCK, FLAGGED FOR MAIN-AGENT ARBITRATION.**
  Source `bc_used_rob` from the ROB's `rob_entries_changed` input (add to §1.2); drop
  `changedROBNumEntries[tid]` from §2.1 (it becomes a passthrough). See Cross-Block Conflicts
  §3.
- **Proposed spec change**: See Cross-Block Conflicts §3.

### Issue 27: `fip_fifo` overflow / worst-case depth missing (§2.3 / §3.10, MAJOR)
- **Review claim**: §2.3 says depth is `ROBSize × MaxDestRegs`. gem5 reference §2.9 notes the
  absolute worst case is `2 × ROBSize × MaxDestRegs` for back-to-back full-ROB squashes with
  no drain progress between them. The CL spec does not address overflow.
- **Validity**: **Valid.** Evidence (gem5 reference §2.9, line 1125): *"the absolute
  worst-case buffer depth is `2 × ROBSize × MaxDestRegs` entries per thread. This scenario is
  extremely unlikely (requires two back-to-back full-ROB squashes with no drain progress
  between them), and a hardware implementation may choose to size the buffer at
  `ROBSize × MaxDestRegs`."* The CL spec §2.3 picks the 1× size without justifying the
  deviation or defining overflow behavior.
- **HW adaptation assessment**: 1× sizing is a reasonable area trade-off, but the spec must
  (a) state the 2× worst case, (b) define overflow behavior (stall the Rename walk via
  `cmt_fip_full`), and (c) reference the drain-starvation resolution options (gem5 reference
  §2.9 documents three: minimum reservation, starvation counter, proof-of-no-starvation).
- **CONTEXT.md note**: Known Gap #11 records "FIP min reservation (Spec 3.10): No
  `MaxDestRegs` minimum reservation when budget is zero." So the implementation does not
  enforce the §3.10 reservation; the spec should track this.
- **Recommendation**: **ACCEPT WITH FIX.** Add the 2× worst case, the overflow signal
  (`cmt_fip_full` — see Issue 28), and the three drain-starvation options.
- **Proposed spec change**: Replace §2.3 "Depth" row and add overflow text:
  > | Depth | `ROBSize × MaxDestRegs` (nominal); `2 × ROBSize × MaxDestRegs` (absolute worst
  > case — back-to-back full-ROB squashes with no drain progress, per gem5 reference §2.9) |
  >
  > **Overflow handling:** If the FIFO is full when Rename attempts to push (`cmt_fip_full`
  > asserted, §1.5), Rename must stall its squash walk until space frees. A hardware
  > implementation that sizes the FIFO at the nominal `ROBSize × MaxDestRegs` (1×) must
  > implement `cmt_fip_full` backpressure; one sized at 2× may elide it (overflow is
  > structurally impossible). The recommended default is 1× + backpressure.
  >
  > **Drain-starvation resolution (gem5 reference §2.9):** When commit-time frees consume
  > all `N_free` slots, the FIP drain could starve. Three options:
  > 1. **Minimum drain reservation** (recommended default): reserve `MaxDestRegs` slots for
  >    FIP drain when the FIFO is non-empty. Deterministic forward progress.
  > 2. **Starvation counter**: per-thread counter; if FIP drain is starved for
  >    `ROBSize / MaxWidth` cycles, force-reserve slots. Avoids permanent port reservation.
  > 3. **Proof-of-no-starvation**: argue analytically that commit-time frees and FIP drain
  >    cannot both be sustained indefinitely (suitable for restricted ISA profiles).
  >
  > **Implementation gap (CONTEXT.md #11):** The current CL model does not enforce the
  > `MaxDestRegs` minimum reservation (option 1). Track as a known gap.

### Issue 28: `cmt_fip_full` output missing from §1.5 (§4, MAJOR — CROSS-BLOCK)
- **Review claim**: Rename §1.8 lists `cmt_fip_full` as a Commit → Rename signal ("FIP buffer
  full — stall walk"). CL Commit §1.5 does not define it.
- **Validity**: **Valid.** Evidence:
  - `Rename_Block_Spec.md` §1.8 (line 171): `cmt_fip_full | 1 | FIP buffer full — stall walk`.
  - CL §1.5 (`Rename → Commit: freeingInProgress Population`) defines only
    `cmt_fip_write_valid`, `cmt_fip_write_phys_reg`, `cmt_fip_write_thread` — no
    `cmt_fip_full` output back to Rename.
  - Without backpressure, Rename cannot know to stall its ROB squash walk when the FIP FIFO is
    full, leading to dropped entries.
- **HW adaptation assessment**: A FIFO needs backpressure. This is a clear interface
  omission.
- **Recommendation**: **ACCEPT WITH FIX — CROSS-BLOCK, FLAGGED FOR MAIN-AGENT ARBITRATION.**
  Add `cmt_fip_full` to §1.5. See Cross-Block Conflicts §6.
- **Proposed spec change**: See Cross-Block Conflicts §6.

### Issue 29: Multi-cycle trap handling extension omitted (§3.6, MINOR)
- **Review claim**: §3.6 assumes `cpu_trap()` is atomic within one cycle. gem5 reference §2.3.2
  defines an optional `trap_state[tid]` / `trap_update_done[tid]` FSM for multi-cycle ISA
  state updates.
- **Validity**: **Valid.** Evidence (gem5 reference §2.3.2, lines 195-218): the optional FSM
  with `trap_state` (Idle/Updating/Waiting) and `trap_update_done` handles multi-cycle ISA
  updates (TLB walks, CSR side effects). The CL spec §3.6 step 2 ("Execute `cpu_trap(tid,
  fault)` to update ISA state") assumes single-cycle atomicity.
- **HW adaptation assessment**: Real hardware (especially with hardware page-table walks or
  multi-cycle CSR updates) will need this. The spec should at least reference it as an
  extension point.
- **Recommendation**: **ACCEPT (minor wording).** Add an extension-point note.
- **Proposed spec change**: Append to §3.6:
  > **Multi-cycle trap extension (optional, per gem5 reference §2.3.2):** If `cpu_trap()`
  > cannot complete in one cycle (e.g., TLB walk, multi-cycle CSR update), introduce a
  > `trap_state[tid]` FSM (`Idle` → `Updating` → `Waiting`) with a `trap_update_done[tid]`
  > handshake from the ISA layer. `processTrapEvent` is scheduled only after
  > `trap_update_done` asserts, so `trapLatency` is measured from ISA-update completion. In
  > the default single-cycle configuration, `trap_update_done` is combinational and the FSM
  > collapses to the §3.6 flow above.

### Issue 30: `rob_find_inst` CAM latency assumption unstated (§3.7, MINOR)
- **Review claim**: §3.7 uses `rob_find_inst(tid, squashed_inst)` combinationally to drive
  `bc_squash_inst` in the same cycle. gem5 reference §3.2.1 notes this requires a CAM-based
  ROB; an SRAM-based ROB would need a wait state.
- **Validity**: **Valid.** Evidence (gem5 reference §3.2.1, lines 539-545): *"With a
  CAM-based ROB, this is combinational and fits within the same cycle. With an SRAM-based ROB,
  this lookup may require an additional cycle, delaying the backward bus broadcast."* The CL
  spec §3.7 (line 323) uses `rob_find_inst` combinationally without stating the assumption.
  The ROB spec §3.7 line 399 says "Find by seqnum | 0 cycles (direct index/CAM) or 1 cycle
  (SRAM index array)."
- **HW adaptation assessment**: The CAM assumption is consistent with the ROB spec's stated
  0-cycle find latency. The Commit spec should state it.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Add to §3.7 (or §1.2):
  > **Latency assumption:** `rob_find_inst` is combinational (0-cycle), requiring a CAM-based
  > ROB (ROB spec §3.7, §4.1). An SRAM-based ROB with a 1-cycle find would delay
  > `bc_squash_inst` by one cycle; the spec assumes the CAM path.

### Issue 31: SMT arbiter timing unspecified (§2.4, MINOR)
- **Review claim**: §2.4 does not state whether `cmt_thread_select` is registered or
  combinational. C++ implies combinational.
- **Validity**: **Valid.** Evidence: `commit.cc:923` calls `getCommittingThread()` inside
  `commitInsts()`, which runs within `commit()` — combinational selection.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Append to §2.4 (covered by Issue 9's `cmt_thread_select` note):
  > `cmt_thread_select` is combinational (selected inside `commitInsts()`, matching
  > `commit.cc:923`).

### Issue 32: `syscallRetryLatency` source unclear (§7, MINOR)
- **Review claim**: §7 lists `syscallRetryLatency` default 10000 as a Commit-local constant.
  It is a CPU parameter (`cpu->syscallRetryLatency` at `commit.cc:477`).
- **Validity**: **Valid.** Evidence: `commit.cc:477` (`Cycles latency = ... :
  cpu->syscallRetryLatency`) — sourced from the CPU, not Commit.
- **CONTEXT.md note**: Known Gap #9 records "syscallRetryLatency (Spec 3.6): Not used; single
  trapLatency only." So the implementation uses only `trapLatency`; the spec should clarify the
  parameter is CPU-sourced.
- **Recommendation**: **ACCEPT (minor wording).**
- **Proposed spec change**: Update the §7 `syscallRetryLatency` row:
  > | `syscallRetryLatency` | 10000 (CPU-sourced) | Latency for `SyscallRetryFault`. Sourced
  >    from the CPU (`cpu->syscallRetryLatency`, `commit.cc:477`), not a Commit-local
  >    constant. The current CL model uses a single `trapLatency` only (CONTEXT.md #9). |

### Issue 33: HTM scope omission (§3.4, OK)
- **Review claim**: HTM scope note is explicit and clean.
- **Validity**: **Valid (OK).** No change needed.

### Issue 34: `FetchTrapPending` dropped (§6.1, OK)
- **Review claim**: §6.1 lists 4 states; gem5 has 6 (incl. `Idle`, `FetchTrapPending`).
  `FetchTrapPending` is dead code; `Idle` merged into `Running`. Good.
- **Validity**: **Valid (OK).** Evidence: gem5 reference §2.8 confirms `FetchTrapPending` is
  dead code. No change needed.

### Issue 35: `freeingInProgress` / direct Commit→FreeList / `cmt_map_is_commit` consistency (§3.2, OK)
- **Review claim**: Multiple §3.2 items marked OK (freeingInProgress protocol, direct
  Commit→FreeList, `bc_rename_commit_seqnum`/`bc_rename_squash_seqnum` mutual exclusivity,
  `cmt_fip_write_*`, `cmt_map_is_commit`).
- **Validity**: **Valid (OK).** Cross-checked against O3_Control §3.4/§3.5/§5.3 and Rename §1.8.
  No change needed.

### Issue 36: Squash priority / guards / `bc_squash_inst` correctness (§2, OK)
- **Review claim**: Squash priority order, IEW squash guard, `squashAll` fallback,
  non-speculative/fault guards, `bc_squash_inst` NULL-for-trap/TC — all match C++.
- **Validity**: **Valid (OK).** Cross-checked against `commit.cc:763-781`, `:786-836`,
  `:509-510`, `:1133`, `:1189`, `:532`, `:581`, `:835-836`. No change needed.

---

## Cross-Block Conflicts (flagged for main-agent arbitration)

### Conflict 1: `youngestSeqNum` ownership (BLOCKER)
- **Commit view (CL §2.1 line 165)**: `youngestSeqNum[tid]` is Commit per-thread state.
- **ROB view (ROB §1.6 line 103, §2.1 line 138, §3.1 line 226)**: `rob_youngest_seqnum[MaxThreads]`
  is a ROB output, updated at insert, that "replaces Commit's internal `youngestSeqNum`."
- **O3_Control view (§2.4)**: lists `rob_youngest_seqnum` in the ROB → Commit outputs table
  (implicit: ROB owns it).
- **gem5 C++**: Commit writes `youngestSeqNum[tid]` in three places — `commit.cc:1318`
  (`getInsts()` on insert), `:515` (`squashAll` empty-ROB fallback), `:818` (IEW squash). In
  the CL model, `getInsts()` is removed (Issue 1), so the insert-writer moves to the ROB. The
  two squash-boundary writers (`:515`, `:818`) are Commit-initiated.
- **HW-friendliness analysis**:
  - **Option A (ROB owns; Commit consumes `rob_youngest_seqnum`):** The ROB already tracks
    `youngest_seqnum` at insert (ROB §3.1 line 226). On Commit-initiated squash, Commit drives
    `rob_squash_seqnum`; the ROB updates its `youngest_seqnum` to that boundary (squashed
    entries are no longer "valid youngest"). When the ROB is empty, Commit falls back to
    `lastCommitedSeqNum[tid]` (already in §2.1) and passes it as `rob_squash_seqnum` so the ROB
    stays consistent. **Pros**: single source of truth; the ROB sees both inserts and squashes;
    no duplicate state; matches the ROB spec and O3_Control §2.4 as written. **Cons**: the ROB
    must update `youngest_seqnum` on squash (small additional ROB logic).
  - **Option B (Commit owns; ROB/IQ sends insertion seqnums to Commit):** Commit maintains
    `youngestSeqNum` and the ROB/Rename must forward each inserted seqnum to Commit via a new
    port. **Pros**: matches gem5 C++ literally. **Cons**: introduces a new Rename/ROB→Commit
    port solely for this; duplicates state the ROB already tracks; contradicts the ROB spec and
    O3_Control §2.4 as written.
- **Recommendation**: **Option A (ROB owns).** It matches the ROB spec and O3_Control §2.4 as
  already written, requires edits only to the Commit spec, and avoids duplicate state.
- **Proposed Commit spec change** (to be applied by main agent after arbitration):
  1. **CL §2.1**: Remove the `youngestSeqNum[tid]` row.
  2. **CL §1.2**: Add a row: `rob_youngest_seqnum[MaxThreads] | SeqNumWidth × MaxThreads | ROB → Commit | Per-thread youngest valid seqNum (sourced from ROB insert tracking; replaces gem5's Commit-internal youngestSeqNum)`.
  3. **CL §3.7**: Replace `youngestSeqNum[tid]` reads with `rob_youngest_seqnum[tid]`. The
     empty-ROB fallback (`commit.cc:515`) uses `lastCommitedSeqNum[tid]` (already in §2.1) and
     passes it as `rob_squash_seqnum` so the ROB updates consistently.
  4. **CL §8 Reset**: Remove `youngestSeqNum[tid]` (the ROB resets its own `youngest_seqnum`
     per ROB §6.3).
- **Owner**: Main-agent arbitration (edits to Commit spec; ROB and O3_Control specs already
  specify Option A).

### Conflict 2: Missing ROB→Commit signals (MAJOR)
- **Commit view (CL §1.2)**: lists only scalar `rob_head_valid`/`rob_head_ready`,
  `rob_head_inst`, `rob_free_entries[MaxThreads]`, `rob_is_empty[MaxThreads]`,
  `rob_squash_done[MaxThreads]`.
- **ROB view (§1.6)**: defines `rob_head_valid_per_thread[MaxThreads]`,
  `rob_head_ready_per_thread[MaxThreads]`, `rob_can_commit`, `rob_retire_count_actual`,
  `rob_entries_changed[MaxThreads]`, `rob_youngest_seqnum[MaxThreads]`.
- **O3_Control view (§2.4)**: lists `rob_head_valid_per_thread`, `rob_head_ready_per_thread`,
  `rob_retire_count_actual`, `rob_entries_changed` (and `rob_youngest_seqnum` per Conflict 1).
- **gem5 C++**: `getCommittingThread()` (`commit.cc:1428-1470`) iterates threads for the
  `OldestReady` policy — needs per-thread head status. `rob_retire_count_actual` maps to
  `rob_retire_ack`/actual retired count.
- **HW-friendliness analysis**: The per-thread arrays are required for the §2.4 `OldestReady`
  SMT policy (it must scan all threads' heads by seqNum). The scalar `rob_head_valid`/
  `rob_head_ready` in CL §1.2 serve only the single-selected-thread case; the per-thread
  arrays are needed for arbitration. `rob_can_commit` (OR-reduction) is a useful quick-check.
  `rob_entries_changed` is the correct `bc_used_rob` source (Conflict 3).
- **Recommendation**: **Add the missing signals to CL §1.2**, aligning with the ROB and
  O3_Control specs (which already define them). This is additive — no contradiction to resolve.
- **Proposed Commit spec change** (to be applied by main agent):
  Add to §1.2 table:
  | `rob_head_valid_per_thread[MaxThreads]` | MaxThreads | ROB → Commit | Per-thread head-exists (for SMT arbitration) |
  | `rob_head_ready_per_thread[MaxThreads]` | MaxThreads | ROB → Commit | Per-thread head-ready (for `OldestReady` policy) |
  | `rob_can_commit` | 1 | ROB → Commit | OR-reduction of `rob_head_ready_per_thread`; quick-check to short-circuit arbitration |
  | `rob_retire_count_actual` | log2(commitWidth+1) | ROB → Commit | Number of entries actually retired (may be < `rob_retire_count`) |
  | `rob_entries_changed[MaxThreads]` | MaxThreads | ROB → Commit | One-cycle pulse when `count[tid]` changes (insert or retire); drives `bc_used_rob` (Conflict 3) |
  | `rob_youngest_seqnum[MaxThreads]` | SeqNumWidth × MaxThreads | ROB → Commit | Per-thread youngest valid seqNum (Conflict 1) |
  | `rob_clear_can_commit_seqnum` | SeqNumWidth | Commit → ROB | SeqNum of head entry being cleared (debug/consistency; ROB §1.5) |
- **Owner**: Main-agent arbitration (additive edit to Commit §1.2; ROB and O3_Control already
  specify these).

### Conflict 3: `bc_used_rob` source (MAJOR)
- **Commit view (CL §2.1 line 171)**: `changedROBNumEntries[tid]` is Commit-internal state;
  §1.6 line 114 says `bc_used_rob` = "ROB entry count changed this cycle" (no source named).
- **O3_Control view (§2.4)**: `rob_entries_changed` (ROB output) drives `bc_used_rob`.
- **ROB view (§1.6 line 102)**: `rob_entries_changed[MaxThreads]` — "One-cycle pulse when
  `count[tid]` changes (insert or retire); drives `bc_used_rob`."
- **gem5 C++**: `changedROBNumEntries[tid]` is set by Commit at `commit.cc:518` (squashAll),
  `:821` (IEW squash). In gem5, `getInsts()` (in Commit) also touches ROB entries, so the
  internal flag catches inserts indirectly. In the CL model, `getInsts()` is removed — so the
  internal flag misses Rename-only inserts.
- **HW-friendliness analysis**: The ROB's `rob_entries_changed` is the correct source — it
  observes both inserts (Rename) and retires/squashes (Commit). Commit's internal
  `changedROBNumEntries` is a gem5 artifact that becomes incomplete when `getInsts()` moves
  out.
- **Recommendation**: **Source `bc_used_rob` from `rob_entries_changed` (ROB input).** Drop
  `changedROBNumEntries[tid]` from CL §2.1 (it becomes a passthrough wire from
  `rob_entries_changed`).
- **Proposed Commit spec change** (to be applied by main agent):
  1. **CL §1.2**: Add `rob_entries_changed[MaxThreads]` (per Conflict 2).
  2. **CL §2.1**: Remove `changedROBNumEntries[tid]` (or relabel as "passthrough from
     `rob_entries_changed`; not independently maintained").
  3. **CL §1.6**: Update `bc_used_rob` description to "Sourced from `rob_entries_changed`
     (ROB input); pulses when any thread's ROB entry count changes (insert or retire)."
- **Owner**: Main-agent arbitration (Commit §1.2/§1.6/§2.1 edits; ROB and O3_Control already
  specify this).

### Conflict 4: `bc_done_seqnum` consumer scope (MAJOR)
- **Commit view (CL §1.6)**: `bc_done_seqnum` listed under "To Fetch / BAC" only.
- **O3_Control view (§5.3)**: `doneSeqNum` consumers = Rename, IEW.
- **gem5 C++**: `toIEW->commitInfo[tid].doneSeqNum` driven at `commit.cc:521`, `:823`, `:1013`
  (IEW is a consumer); Fetch via `toFetch`. Rename consumes it for history reclamation
  (per O3_Control §5.3).
- **HW-friendliness analysis**: `bc_done_seqnum` is a broadcast. Listing it under one consumer
  group is misleading. The IEW store-commit trigger is load-bearing (store seqNum ≤
  `bc_done_seqnum` permits LSQ store writeback to memory). This must be documented in the
  Commit spec, not buried in the gem5 reference.
- **Recommendation**: **Move `bc_done_seqnum` to a "broadcast" group** in §1.6 (or list it
  under both "To Fetch / BAC" and "To IEW / IQ" with cross-references), and expand the
  description to name all consumers and the IEW store-commit trigger.
- **Proposed Commit spec change** (to be applied by main agent):
  1. **CL §1.6**: Move `bc_done_seqnum` out of the "To Fetch / BAC" sub-table into a new
     "Broadcast (Fetch/BAC, IEW, Rename)" sub-table, or add it to "To IEW / IQ" as well.
  2. Expand the description: "Latest retired or squashed seqNum, broadcast to Fetch/BAC
     (redirect), IEW (store-commit trigger: advancement past a store's seqNum permits LSQ
     store writeback to memory — `commit.cc:521,823,1013`), and Rename (history reclamation /
     checkpoint trimming). See O3_Control §5.3."
- **Owner**: Main-agent arbitration (Commit §1.6 edit; aligns with O3_Control §5.3 as written).

### Conflict 5: `bc_serialize_after_active` detection-window mitigation signal (MAJOR)
- **Commit view (CL §1.6 line 125)**: `bc_serialize_after_active[MaxThreads]` = "SerializeAfter
  instruction is at ROB head." No detection-window discussion; no mitigation signal.
- **gem5 reference (§3.5.4, lines 2401-2411)**: documents the detection window (between IQ
  dispatch and ROB-head arrival) and the required `rob_insert_is_serialize_after[InsertWidth]`
  mitigation from Rename to IQ (asserted at ROB insert time).
- **Rename/IQ specs**: The `rob_insert_is_serialize_after` signal definition belongs in the
  Rename and IQ specs (it is a Rename→IQ signal, not a Commit signal). The Commit spec must
  cross-reference it.
- **CONTEXT.md (Gap #10)**: `bc_serialize_after_active` is "never asserted (commented as
  simplified)" in the implementation.
- **HW-friendliness analysis**: The detection window is a real correctness gap (younger
  instructions could issue before serialization is enforced). The `rob_insert_is_serialize_after`
  signal closes it by asserting at insert time. The Commit spec need not define the signal
  (it's in the Rename/IQ domain) but must call out the dependency and the window.
- **Recommendation**: **Add a cross-reference note to CL §1.6** documenting the detection
  window and pointing to the `rob_insert_is_serialize_after` mitigation (defined in the
  Rename/IQ specs). Flag the implementation gap.
- **Proposed Commit spec change** (to be applied by main agent; the Rename/IQ spec edits are
  separate):
  Append to the `bc_serialize_after_active` row in §1.6:
  > **Detection window (gem5 reference §3.5.4):** This signal fires only when the
  > `SerializeAfter` instruction reaches the ROB head. Between its IQ dispatch and ROB-head
  > arrival, younger instructions in the IQ could issue before serialization is enforced. The
  > required mitigation is a `rob_insert_is_serialize_after[InsertWidth]` signal from Rename
  > to IQ (asserted at ROB insert time, same cycle as Rename inserts the instruction), defined
  > in the Rename and IQ specs. The Commit-produced `bc_serialize_after_active` serves as the
  > ROB-head confirmation; the mitigation signal is the early assertion.
  >
  > **Implementation gap (CONTEXT.md #10):** The current CL model never asserts
  > `bc_serialize_after_active` (simplified). Track as a known gap; the detection-window
  > mitigation is also unimplemented.
- **Owner**: Main-agent arbitration (Commit §1.6 note + cross-references to Rename/IQ specs;
  the `rob_insert_is_serialize_after` definition in Rename/IQ specs is a separate edit).

### Conflict 6: `cmt_fip_full` output (MAJOR)
- **Commit view (CL §1.5)**: defines `cmt_fip_write_valid`, `cmt_fip_write_phys_reg`,
  `cmt_fip_write_thread` — no `cmt_fip_full` output.
- **Rename view (§1.8 line 171)**: `cmt_fip_full | 1 | FIP buffer full — stall walk`.
- **gem5 C++**: gem5 uses an unbounded `std::list` for `freeingInProgress`, so there is no
  backpressure signal — the CL model must add one because the FIFO is bounded.
- **HW-friendliness analysis**: A bounded FIFO needs backpressure. Rename's squash walk must
  stall when the FIFO is full, or entries are dropped. `cmt_fip_full` is the correct signal.
- **Recommendation**: **Add `cmt_fip_full` to CL §1.5** as a Commit → Rename output.
- **Proposed Commit spec change** (to be applied by main agent):
  Add to §1.5 table:
  | `cmt_fip_full` | 1 | Commit → Rename | FIP FIFO full; Rename must stall its squash walk this cycle. Asserted when `fip_fifo[tid]` occupancy + incoming `cmt_fip_write_valid` count exceeds depth. (Matches Rename §1.8.) |
- **Owner**: Main-agent arbitration (Commit §1.5 edit; Rename §1.8 already expects it).

---

## Action Items Summary

| # | Review Action Item | Severity | Verdict | Owner |
|---|--------------------|----------|---------|-------|
| 1 | Resolve `youngestSeqNum` ownership | BLOCKER | **FLAG-FOR-ARBITRATION** — recommend ROB owns (Option A); Commit drops `youngestSeqNum`, consumes `rob_youngest_seqnum` | Main-agent (Commit §1.2/§2.1/§3.7/§8) |
| 2 | Add `trapSquash`/`tcSquash` to §2.1 state table | BLOCKER | **ACCEPT WITH FIX** — add `trapSquash` (reset 0); resolve `tcSquash` per Issue 3 (out of scope) | Commit §2.1/§8 |
| 3 | Fix §3.1 phase ordering (continueROBSquash before processSquashSources) | MAJOR | **ACCEPT WITH FIX** — match C++ order (`commit.cc:610-629`) | Commit §3.1/§4.1 |
| 4 | Fix §3.4 step 9 `avoidQuiesceLiveLock` condition | MAJOR | **ACCEPT WITH FIX** — local `interrupt` empty AND `int_controller_pending` true (`commit.cc:1090-1092`) | Commit §3.4 |
| 5 | Fix §4.2 trap-latency row | MAJOR | **ACCEPT WITH FIX** — `trapLatency + 1` (remove spurious "1 cycle IEW→Commit"); add WB→fault row | Commit §4.2 |
| 6 | Define TC squash interface or scope it out | MAJOR | **ACCEPT WITH FIX** — scope out (CONTEXT.md #4 already decided); remove `tcSquash` from priority chain | Commit §1/§3.7 |
| 7 | Add missing ROB→Commit signals to §1.2 | MAJOR | **FLAG-FOR-ARBITRATION** — additive; align with ROB §1.6 / O3_Control §2.4 | Main-agent (Commit §1.2) |
| 8 | Add `bc_done_seqnum` consumers (IEW, Rename) | MAJOR | **FLAG-FOR-ARBITRATION** — move to broadcast group; document IEW store-commit trigger | Main-agent (Commit §1.6) |
| 9 | Add `cmt_fip_full` to §1.5 | MAJOR | **FLAG-FOR-ARBITRATION** — add Commit→Rename backpressure (Rename §1.8 expects it) | Main-agent (Commit §1.5) |
| 10 | Add `bc_serialize_after_active` detection-window mitigation | MAJOR | **FLAG-FOR-ARBITRATION** — cross-reference `rob_insert_is_serialize_after` (Rename/IQ specs); note CONTEXT.md #10 | Main-agent (Commit §1.6 + Rename/IQ) |
| 11 | Add `bc_rob_empty` synthesis constraints to §3.9 | MAJOR | **ACCEPT WITH FIX** — `keep_combinational`, `set_max_delay`, `hasStoresToWB_prev` formula, consumer latches | Commit §3.9 |
| 12 | Clarify `all_threads_rob_empty_guard` in §3.11 | MAJOR | **ACCEPT WITH FIX** — expand to `iq_empty`/`lsq_empty`/`rename_skid_empty` OR document deviation | Commit §3.11 |
| 13 | Resolve `bc_used_rob` source | MAJOR | **FLAG-FOR-ARBITRATION** — source from `rob_entries_changed` (ROB input); drop internal `changedROBNumEntries` | Main-agent (Commit §1.2/§1.6/§2.1) |
| 14 | Add `fip_fifo` overflow handling to §2.3/§3.10 | MAJOR | **ACCEPT WITH FIX** — 2× worst case, `cmt_fip_full` backpressure, three drain-starvation options | Commit §2.3/§3.10 |
| 15 | State `getInsts()`/`markCompletedInsts()` removal | MINOR | **ACCEPT WITH FIX** — add deviation note (Issue 1 + 2) | Commit §1.1 |
| 16 | State only `Running` threads commit-eligible; note single-thread bypass | MINOR | **ACCEPT WITH FIX** (Issue 5 + 6) | Commit §2.4 |
| 17 | Add `bc_done_seqnum` dual semantics to §1.6 | MINOR | **ACCEPT WITH FIX** (Issue 23) | Commit §1.6 |
| 18 | Clarify `canHandleInterrupts`/`interrupt` SMT extension | MINOR | **ACCEPT WITH FIX** (Issue 13 + 14) | Commit §2.2 |
| 19 | Add `rob_find_inst` CAM latency assumption | MINOR | **ACCEPT WITH FIX** (Issue 30) | Commit §3.7/§1.2 |
| 20 | State SMT arbiter timing; clarify `syscallRetryLatency` source | MINOR | **ACCEPT WITH FIX** (Issue 31 + 32) | Commit §2.4/§7 |
| 21 | Move `avoidQuiesceLiveLock` to §2.1 | MINOR | **ACCEPT WITH FIX** (Issue 25) | Commit §2.1/§2.2 |
| 22 | Add squashed-head case note to §3.3 table | MINOR | **ACCEPT WITH FIX** (Issue 24) | Commit §3.3 |
| — | Add `rob_clear_can_commit_seqnum` to §1.2 | MINOR | **ACCEPT WITH FIX** (Issue 7) — folded into Conflict 2 | Commit §1.2 |
| — | Add `cmt_thread_select` mention | MINOR | **ACCEPT WITH FIX** (Issue 9) | Commit §2.4 |
| — | Add `bc_squash` unified-fanout note | MINOR | **ACCEPT WITH FIX** (Issue 10) | Commit §1.6 |
| — | Add `_status`/`_nextStatus` omission note | MINOR | **ACCEPT WITH FIX** (Issue 15) | Commit §2.2 |
| — | Add thread-exit scope note | MINOR | **ACCEPT WITH FIX** (Issue 4) | Commit §3.4 |
| — | Add multi-cycle trap extension point | MINOR | **ACCEPT WITH FIX** (Issue 29) | Commit §3.6 |
| — | Add `hasStoresToWB` falling-edge formula | MINOR | **ACCEPT WITH FIX** (merged into Issue 21) | Commit §3.9 |

**Aggregate:** Of the 22 review action items plus additional findings, **6 are
flagged-for-arbitration** cross-block conflicts (Conflict 1 = Action 1; Conflict 2 = Action 7;
Conflict 3 = Action 13; Conflict 4 = Action 8; Conflict 5 = Action 10; Conflict 6 = Action 9)
that require main-agent resolution because they touch multiple specs or involve ownership
decisions. All others are **ACCEPT WITH FIX** — they are internal to the Commit spec and have
concrete proposed wording above. No review finding was found **invalid**; every claim
validated against the gem5 C++ source, the gem5 reference spec, and/or the sibling CL specs.
Two BLOCKERs (`youngestSeqNum` ownership, `trapSquash`/`tcSquash` state omission) must be
resolved before RTL/CL implementation.
