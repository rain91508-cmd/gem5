# O3C Review Resolutions — Spec Change Inventory (2026-06-25)

> **Source reviews:** `docs/reviews/o3c/{Commit,FreeList,ROB,RenameMap,Rename}_Block_Spec_Review.md`
> **Sub-agent responses:** `docs/reviews/o3c_response/*_Block_Spec_Review_Response.md`
> **ADRs:** `adr/0001`–`adr/0004` (hard-to-reverse decisions)
> **CONTEXT.md:** "O3C Review Resolutions (2026-06-25)" subsection under "Key Design Decisions"
>
> **Scope:** This file enumerates the concrete section-level edits required per CL block spec to reconcile the specs with the resolutions. It is the authoritative spec-change inventory referenced from CONTEXT.md and the ADRs. Implementation-gap tracking (CONTEXT.md Known Gaps) is called out where the spec describes intended RTL behavior the impl does not yet provide; those gaps are **not** spec changes.

**Verdict summary:** All 5 sub-agents returned **ACCEPT WITH FIXES**. Of the ~110 review action items across the 5 blocks, every claim was validated against gem5 C++ / gem5 ref / sibling CL specs. 6 hard-to-decide cross-block conflicts were resolved via 4 ADRs (see ADR cross-reference table at the end). No review finding was rejected as invalid; the only correction issued was to the FreeList review's false claim that "gem5 ref §2.8.1 has the same `NumPhysRegs[c] - 1` text" (gem5 ref §2.8.1 contains no such text — the bug is unique to the CL spec).

---

## 1. Commit Block Spec Changes

> Source: `docs/reviews/o3c_response/Commit_Block_Spec_Review_Response.md` (Issues 1–36, Conflicts 1–6)

### 1.1 Internal Fixes (ACCEPT WITH FIX — Commit-only edits)

#### §1.1 — State `getInsts()`/`markCompletedInsts()` removal
- **Deviation note:** Insert after §1.1 header. State that gem5's `Commit::getInsts()` (pulls instructions from Rename, inserts into ROB, updates `youngestSeqNum` at `commit.cc:1318`) is **removed**; Rename→ROB insertion is direct (`ROB_Block_Spec.md` §1.1); ROB owns `rob_youngest_seqnum`. The `iew_to_commit` bus carries only squash/redirect info.
- **Append:** `Commit::markCompletedInsts()` (pulling completed insts from the IEW IQ and marking them complete in the ROB, `commit.cc:1328`) is **removed**; completion is written directly into the ROB via the `wb_rob_update_*` interface (`ROB_Block_Spec.md` §1.7).

#### §1 / §3.7 — TC squash out of scope
- **Scope note:** TC squash (`generateTCEvent()` / `tcSquash[tid]`, `commit.cc:494`) requires an external ThreadContext write interface with no HW equivalent. **Out of scope.** Remove `tcSquash[tid]` from the §3.7 priority chain. Retain `noSquashFromTC[tid]` **only** as a trap-critical-section guard (asserted around `cpu_trap()` in §3.6), not as a TC-squash suppressor. (CONTEXT.md Known Gap #4.)

#### §2.1 / §8 — Add `trapSquash` to state table (BLOCKER)
- **Add row:** `| trapSquash[tid] | 1 | Set by processTrapEvent after trapLatency; consumed and cleared by squashFromTrap in §3.7 |` (reset value 0).
- **Add to §8 Reset:** `trapSquash[tid]` → 0.
- **Optional (if `tcSquash` retained for documentation):** Add `tcSquash[tid]` with note *"Set by `generateTCEvent` (out of scope, no TC-write interface; see §1 scope note). Reset value 0."*

#### §3.1 / §4.1 — Fix phase ordering (MAJOR)
- **Pseudocode rewrite:** Match the C++ order (`commit.cc:610-629`):
  ```
  tick():
    clear per-cycle flags (committedStores, checkEmptyROB, ...)
    propagateInterrupt()                       # optional full-system
    continueROBSquash()                        # advance EXISTING ROBSquashing walks first
    processSquashSources()                     # then NEW squashes: trap > TC > squashAfter > IEW
    if not all threads in ROBSquashing:
        commitInsts()
    broadcastBackwardBus()
  ```
- **§4.1 Phase 1:** Update to "Continue existing ROB squash walks (`rob->doSquash`), then initiate new squashes (trap > TC > squashAfter > IEW priority)."

#### §3.4 step 9 — Fix `avoidQuiesceLiveLock` condition (MAJOR)
- **Replace** the "no interrupt is pending" phrasing with the C++ condition (`commit.cc:1090-1092`):
  > If `avoidQuiesceLiveLock[tid]` is set, **the local `interrupt[tid]` latch is empty** (`!interrupt[tid].valid`), **and the interrupt controller currently reports a pending interrupt** (`int_controller_pending[tid]` is true), and the instruction is at an interrupt-enable boundary (`onInstBoundary`): call `squashAfter(tid, head_inst)`.

#### §4.2 — Fix trap-latency arithmetic (MAJOR)
- **Replace** the trap-latency row:
  > | Trap detection (fault at ROB head) → backward bus squash | `trapLatency + 1` cycles | Cycle N: fault detected at ROB head, `generateTrapEvent` scheduled; cycle N+`trapLatency`: `processTrapEvent` sets `trapSquash`; cycle N+`trapLatency+1`: `squashFromTrap` → backward bus. |
- **Add row:** WB writes fault → fault visible at ROB head: 1 cycle (default), via `wb_rob_update_fault` (not `iew_to_commit`).

#### §3.9 — Add `bc_rob_empty` synthesis constraints (MAJOR)
- **Append:** `keep_combinational` synthesis directive on `checkEmptyROB → bc_rob_empty` path; `set_max_delay = clock_period / 2`.
- **Add:** `hasStoresToWB_prev[tid]` register and falling-edge formula:
  ```
  stores_wb_falling_edge[tid] = hasStoresToWB_prev[tid] && !iew_has_stores_to_wb[tid]
  checkEmptyROB[tid] = (changedROBNumEntries[tid] && rob_is_empty[tid])
                       || (stores_wb_falling_edge[tid] && rob_is_empty[tid] && !committedStores[tid])
  ```
- **Add:** Consumer-latch requirements (Rename `rob_empty_latched[tid]`; IEW `rob_empty_seen[tid]`).

#### §3.11 — Clarify `all_threads_rob_empty_guard` (MAJOR)
- **Replace** with: `all_threads_rob_empty_guard = rob_is_empty[*] AND iq_empty[*] AND lsq_empty[*] AND rename_skid_empty[*] AND !iew_has_stores_to_wb[*] AND !committedStores[*]` (matches gem5 `cpu->instList.empty()` at `commit.cc:683`).
- **Document deviation alternative:** If CL has no visibility into IQ/LSQ/skid, approximate as `rob_is_empty[*] AND !iew_has_stores_to_wb[*] AND !committedStores[*]` and note the interrupt-may-fire-early consequence (architecturally safe due to trap squash).

#### §2.3 / §3.10 — FIP buffer sizing + overflow handling (MAJOR — ADR 0002)
- **§2.3 depth:** Replace `ROBSize × MaxDestRegs` with `2 × SquashWidth × MaxDestRegs` (streaming-drain with back-pressure).
- **§3.10:** Remove the imperative `MaxDestRegs` reservation; downgrade to advisory. State strict priority (commit-time frees first, FIP drain fills leftover).
- **Overflow handling:** `cmt_fip_full` (see §1.5 below) back-pressures the ROB walk.
- (CONTEXT.md Known Gap #11 resolved — strict priority adopted.)

#### §1.6 — `bc_done_seqnum` dual semantics + consumer list (MINOR + cross-block)
- **Description expand:** "Latest retired **or squashed** seqNum. On normal commit (§3.4 step 5): set to `head_inst.seqNum` (`commit.cc:1013`). On IEW squash (§3.7): set to `squashed_inst` (`commit.cc:823`)."
- **Move to broadcast group:** List `bc_done_seqnum` under both "To Fetch / BAC" (redirect) and "To IEW / IQ" (store-commit trigger: advancement past a store's seqNum permits LSQ store writeback to memory) and "To Rename" (history reclamation / checkpoint trimming). See O3_Control §5.3.

#### §1.6 — `bc_serialize_after_active` detection-window mitigation (MAJOR — CROSS-BLOCK)
- **Append note:** Document the detection window between IQ dispatch and ROB-head arrival; cross-reference the `rob_insert_is_serialize_after[InsertWidth]` mitigation signal defined in the Rename/IQ specs. Note CONTEXT.md Known Gap #10 (`bc_serialize_after_active` never asserted in impl).

#### §2.4 — SMT arbiter clarifications (MINOR)
- **Append:** Single-thread bypass when `MaxThreads == 1` (matches `commit.cc:1430`).
- **Append:** Only `Running` threads are commit-eligible. (gem5 also permits `Idle` and `FetchTrapPending`; `Idle` merged into `Running` per §6.1; `FetchTrapPending` dropped as dead code per gem5 ref §2.8.)
- **Append:** `cmt_thread_select` is combinational (selected inside `commitInsts()`, matching `commit.cc:923`).

#### §2.2 — SMT extension clarifications (MINOR)
- **Append to `canHandleInterrupts` row:** Per-thread SMT extension. gem5 updates this only for `tid == 0` as a global (`commit.cc:1015-1016`); this spec generalizes to per-thread. (CONTEXT.md Known Gap #7 — impl hardcodes `True`.)
- **Append to `interrupt` row:** Per-thread SMT extension (gem5 is thread-0-only global; see gem5 ref §2.10).
- **Append:** CPU deschedule activity tracking (`_status`/`_nextStatus`, `commit.cc:602-665`) is simulation-only and omitted.

#### §2.1 / §2.2 — Move `avoidQuiesceLiveLock` (MINOR)
- Move `avoidQuiesceLiveLock[MaxThreads]` from §2.2 (Global State) to §2.1 (Per-Thread State). It is per-thread.

#### §1.6 — `bc_squash` unified fanout note (MINOR)
- **Add note:** `bc_rename_squash`, `bc_iew_squash`, `bc_decode_squash` are all sourced from the same internal Commit squash flag (gem5 `CommitComm.squash`). Must fire simultaneously for a given `tid`.

#### §3.3 — Squashed-head case note (MINOR)
- **Add note above table:** Squashed-head entries are retired silently in §3.2 step 6 before `commitHead()` is invoked; this table covers only non-squashed cases.

#### §3.7 — `rob_find_inst` CAM latency assumption (MINOR)
- **Add:** `rob_find_inst` is combinational (0-cycle), requiring a CAM-based ROB (ROB spec §3.7, §4.1). SRAM-based ROB with 1-cycle find would delay `bc_squash_inst` by one cycle.

#### §3.6 — Multi-cycle trap extension point (MINOR)
- **Append:** Optional `trap_state[tid]` FSM (`Idle` → `Updating` → `Waiting`) + `trap_update_done` handshake for multi-cycle ISA updates (gem5 ref §2.3.2). Default: single-cycle (`trap_update_done` combinational).

#### §3.4 — Thread-exit scope note (MINOR)
- **Append:** Thread-exit handling (`scheduleThreadExitEvent`, `commit.cc:772`) is a simulation/OS-layer concern; out of scope. A "thread exit" in HW is a context flush handled by the drain/quiesce path (§3.12).

#### §7 — `syscallRetryLatency` source (MINOR)
- **Update row:** `syscallRetryLatency` is CPU-sourced (`cpu->syscallRetryLatency`, `commit.cc:477`), not a Commit-local constant. Current CL model uses a single `trapLatency` only (CONTEXT.md Known Gap #9).

### 1.2 Cross-Block Resolutions (require coordinated edits per ADRs)

| ADR | Spec edit | Resolution |
|-----|-----------|------------|
| **ADR 0001** | **Commit §2.1**: Remove `youngestSeqNum[tid]` row. **Commit §1.2**: Add `rob_youngest_seqnum[MaxThreads]` input row. **Commit §3.7**: Replace `youngestSeqNum[tid]` reads with `rob_youngest_seqnum[tid]`. **Commit §8 Reset**: Remove `youngestSeqNum[tid]`. | ROB owns `youngest_seqnum` (single source of truth). |
| **ADR 0002** | **Commit §1.5**: Add `cmt_fip_full` output row (Commit → Rename). **Commit §2.3**: FIP FIFO depth → `2 × SquashWidth × MaxDestRegs`. **Commit §3.10**: Strict priority, no reservation. | Small FIFO + back-pressure. |
| (Cross-block additions) | **Commit §1.2**: Add `rob_head_valid_per_thread[MaxThreads]`, `rob_head_ready_per_thread[MaxThreads]`, `rob_can_commit`, `rob_retire_count_actual`, `rob_entries_changed[MaxThreads]`, `rob_youngest_seqnum[MaxThreads]`, `rob_clear_can_commit_seqnum`. Aligns with ROB §1.6 + O3_Control §2.4. | Additive — no contradiction. |
| (Cross-block additions) | **Commit §1.5**: Add `cmt_fip_full` (per ADR 0002). Matches Rename §1.8. | Back-pressure defined. |
| (Cross-block additions) | **Commit §1.6**: `bc_used_rob` sourced from `rob_entries_changed` (ROB input). Remove `changedROBNumEntries[tid]` from §2.1. | ROB is correct source. |

---

## 2. FreeList Block Spec Changes

> Source: `docs/reviews/o3c_response/FreeList_Block_Spec_Review_Response.md` (Issues 1–20, Conflicts 1–6)

### 2.1 Internal Fixes (ACCEPT WITH FIX — FreeList-only edits)

#### §4.5 — Fix `tail[c]` reset value (BLOCKER)
- **Replace** `tail[c] = NumPhysRegs[c] - 1` with `tail[c] = NumPhysRegs[c]` (i.e. `NumPhysRegs[c] % depth[c]`). The reset load writes register `i` to FIFO storage index `i` for `i = 0..NumPhysRegs[c]-1` using the same write-then-advance convention as §4.2 `addReg`; `tail` therefore points at the next free slot (index `NumPhysRegs[c]`), consistent with §4.2 push + §4.1 read-then-advance pop. Verified against `free_list.hh:83` `push()` + `regfile.cc:154` `addRegs`.
- (CONTEXT.md Known Gap #20 resolved — spec fixed to `N`; impl also needs fix from `tail=0` to `N`.)

#### §2.5 (new) — SMT considerations (MAJOR)
- **Add:** Per-class FIFOs are **shared** across all hardware threads (matches gem5 `UnifiedFreeList`, `free_list.hh:132`). No thread arbitration in FreeList — Rename multiplexes per-thread requests (round-robin recommended). `fl_alloc_empty[]`/`fl_alloc_count[]` reflect global per-class availability. A thread may lose a register to another thread in the same cycle — Rename must re-check `fl_alloc_empty[]` each cycle and handle the race (lost allocation deasserts `fl_alloc_resp_valid[i]`). Per-thread FIP buffers and `squash_in_progress[]` live in Commit.

#### §6.4 (new) — Superseding-squash FIP behavior (MAJOR)
- **Add:** When a new squash supersedes a prior in-progress squash for `tid`, the `freeingInProgress[tid]` buffer **must be cleared** before the new ROB walk begins (both Phase 2 and Phase 3 prior-state cases). Clearing is combinational and precedes the 1-cycle checkpoint restore. Enforces §8 constraint 7 invariant ("FIP buffer is empty before the new walk begins"). FreeList is not involved in FIP clearing (buffer lives in Commit).

#### §4.2 — Combinational bypass as permitted optimization (MINOR)
- **Replace** "no combinational bypass" with: "no combinational bypass is provided by default. An optional combinational bypass from `cmt_fl_free_*` to `fl_alloc_resp_*` (same-cycle freed register directly to same-cycle allocation of same class) is a permitted performance optimization; see gem5 ref §4.2 for trade-off (mux + per-class popcount on allocation critical path)."

#### §4.2 — Zero/locked register handling (MINOR)
- **Append:** Guard G1 (`newPhysReg != prevPhysReg`) naturally handles zero/constant registers (RISC-V `x0`, mapped to a fixed physical register at init) and initial architectural mappings. (See gem5 ref §2.12.)

#### §3.1 — Checkpoint wrap-around rationale (MINOR)
- **Append:** Depth oversized by `MaxPushesBetweenCheckpoints` to prevent wrap-around corruption of checkpointed entries. After a checkpoint, pushes advance `tail` and may wrap, overwriting SRAM positions valid at checkpoint time. Sizing guarantees the tail cannot wrap past the checkpoint's head within one interval. Pointer widths must address the full oversized depth: `ceil(log2(FreeListDepth[c]))`.

#### §3.2 / §4.5 — Add `ckpt_valid` (MINOR)
- **Add to §3.2 table:** `ckpt_valid[slot] | 1-bit × NumCheckpoints | Slot occupied flag.`
- **Update §4.5 item 3:** "`ckpt_valid[slot] = 0` for all slots (all checkpoint storage invalidated); `ckpt_head/tail/count` are zeroed."

#### §3.1 / §7 — Pointer widths + `write_ports_per_class` (MINOR)
- **§3.1:** `head[c]`/`tail[c]` Type → `Pointer (ceil(log2(FreeListDepth[c])) bits)`; `count[c]` → `Counter (ceil(log2(FreeListDepth[c]+1)) bits)`.
- **§7:** Add `write_ports_per_class | Per-class FIFO write ports during reset | 1–W (W = parallel load ports per class)`.

#### §7 — `PhysRegIdWidth` clarification (MINOR)
- **Split** into:
  - `PhysRegIndexWidth = ceil(log2(max(NumPhysRegs[c])))` — per-class index width.
  - `PhysRegIdWidth = RegClassWidth + PhysRegIndexWidth` — full physical register ID wire (class field + index field), carried on `fl_alloc_resp_phys_reg[]` and `cmt_fl_free_phys_reg[]`. Reclamation path decodes `classValue()` from the class field of this wire.

#### §4.4 — Mark restore assignments as registered (MINOR)
- Change to `head[c] <= ckpt_head[c][slot]` (etc.) or add comment `// registered: committed at next clock edge; fl_ckpt_restore_done asserted next cycle`.

#### §5.3 — Split timing table (MINOR — ADR 0003)
- Split into:
  - **5.3a Checkpoint Save:** N — Rename asserts `fl_ckpt_save_valid`/`fl_ckpt_save_id`; FreeList captures head/tail/count via registered save (per ADR 0003).
  - **5.3b Checkpoint Restore:** N — Rename asserts `fl_ckpt_restore_valid`/`fl_ckpt_restore_id`; N+1 — FreeList restores head/tail/count registers, `fl_ckpt_restore_done` asserted; N+1 — restored registers available for allocation (per CONTEXT item 21, impl makes registers available at N+1; align spec to N+1, dropping the extra N+2 cycle).

#### §6.3 — Fix cross-reference (MINOR)
- Change "(via `cmt_fip_write_*` interface; see O3_Control_Spec.md Section 3.4)" to "(via `cmt_fip_write_*` interface; see `Rename_Block_Spec.md` §1.8 and `Commit_Block_Spec.md` §1.5 for the signal definition; `O3_Control_Spec.md` §3.4 describes the high-level flow using `freeingInProgress.push()` notation)."

#### §4.1 — Per-class port serialization (MINOR)
- **Replace** the truncation sentence with: "When per-class allocation demand exceeds available read ports, **Rename** is responsible for truncating the bundle (cumulative-demand algorithm). FreeList performs no truncation — it responds to whatever `fl_alloc_req_*` it receives, limited only by `count[c]`."

#### §4.5 — Parallel per-class reset load (MINOR)
- **Append:** All classes loaded **in parallel** during reset (each class has independent write port/bank); reset duration is `max_c(ceil(NumPhysRegs[c] / write_ports_per_class))` cycles. Pipeline must remain stalled until reset completes.

### 2.2 Cross-Block Resolutions (per ADRs)

| ADR | Spec edit | Resolution |
|-----|-----------|------------|
| (Cross-block additions) | **FreeList §2.2**: `fl_alloc_empty[]`/`fl_alloc_count[]` width → `NumRegClasses` (8 bits, Misc slot 7 always-zero/always-false). Matches gem5 + Rename spec. | Align to 8 bits. |
| (Cross-block additions) | **FreeList §2.4**: `ceil(log2(NumCheckpoints))` (3 bits for N=8). Parameter name `NumCheckpoints`. Drops undefined `+1` sentinel. | Standardize checkpoint ID width. |
| (Cross-block additions) | **FreeList §2.4**: Add note that checkpoint slot IDs are **globally unique** across all threads (no `[tid]` dimension in §3.2). `ckpt_tid[slot]` recorded as metadata in RenameMap (RenameMap §3.4) for traceability only. | Globally-unique slot IDs. |
| **ADR 0002** | **FreeList §8 constraint 8**: Update to reference streaming-drain-with-back-pressure model as recommended default; note strict priority. | Small FIFO + strict priority. |
| **ADR 0003** | **FreeList §4.3**: Save changed from combinational to registered (1-cycle). **FreeList §2.4**: Add note that Rename is stalled during save for atomicity. **FreeList §5.3**: Split save/restore tables; align restore to N+1. **FreeList §2.4**: Optionally add `fl_ckpt_save_done` for symmetry. | Registered save + Rename stall. |
| (Cross-block additions) | **FreeList §2.4 / RenameMap §3.4**: Each block owns its own checkpoint state — FreeList stores `ckpt_head/tail/count`; RenameMap stores `ckpt_map` + `ckpt_seqNum` + `ckpt_tid` + `ckpt_valid`. Addressed by common slot ID. | Each block owns its checkpoint. |
| (Cross-block additions) | **FreeList §2.4**: Naming convention `_ckpt_` infix + `_done` verb (FreeList already aligned). | Naming harmonized. |

---

## 3. ROB Block Spec Changes

> Source: `docs/reviews/o3c_response/ROB_Block_Spec_Review_Response.md` (Issues 1–12, A/B/C surfaced, Conflicts 1–3)

### 3.1 Internal Fixes (ACCEPT WITH FIX — ROB-only edits)

#### §3.5.1 (new) — `youngest_seqnum` update on squash (MAJOR)
- **Add new subsection** after §3.5 specifying the dual-writer arbitration: when `rob_squash_req` is asserted, the ROB overrides the insert-time update of `youngest_seqnum[tid]` with the value Commit drives on `rob_squash_seqnum`.
- **Update scenarios table:**
  | # | Scenario | Trigger | Value written | Priority |
  |---|----------|---------|---------------|----------|
  | 1 | ROB insert | `rob_insert_req_valid` | `rob_insert_inst[i].seqnum` | Lowest |
  | 2 | IEW squash | `rob_squash_req` (IEW-initiated) | `rob_squash_seqnum` | Highest |
  | 3 | `squashAll` | `rob_squash_req` (thread exit/reset) | `lastCommitedSeqNum[tid]` (driven by Commit on `rob_squash_seqnum`) | Highest |
- **Update §1.6:** "Per-thread sequence number of the most recently inserted (or squash-updated) instruction; replaces Commit's internal `youngestSeqNum`. Updated on insert (§3.1) and on `rob_squash_req` (§3.5.1)."
- (ADR 0001 — ROB owns `youngest_seqnum`.)

#### §4.2 — Add SRAM port-count specification (MAJOR)
- **Add port-count table:**
  | Port | Consumer | Direction | Bandwidth |
  |------|----------|-----------|-----------|
  | Read port 1 | Commit head read | Read | 1 entry/cycle |
  | Read port 2 | Recovery walk | Read | Up to `SquashWidth` entries/cycle |
  | Write port 1 | Rename insert | Write | Up to `InsertWidth` entries/cycle |
  | Write port 2 | WB update + Commit clear canCommit | Write | Up to `MaxWidth + 1` entries/cycle (time-multiplexed) |
  | Write port 3 | Squash invalidation | Write | Up to `SquashWidth` entries/cycle |
- Minimum 2R/3W (or 2R/2W with half-cycle multiplexing).

#### §6.3 — Add `walk_ptr` / `squash_it` reset values (MINOR)
- Add rows:
  - `walk_ptr[tid]` | 0 (don't-care while `rob_status == Idle`; initialized for determinism)
  - `squash_it[tid]` | 0 (don't-care while `rob_status == Idle`; initialized for determinism)

#### §3.5 — Thread-exiting squash override (MINOR)
- **Add note:** When `bc_thread_exiting[tid]` is asserted, per-cycle walk count is overridden to `count[tid]` — all remaining live entries squashed in a single cycle, bypassing `SquashWidth` (matches `rob.cc:325-328`). Override applies only to the squash invalidation walk, not the recovery walk.
- **Add to §1.5:** `bc_thread_exiting[MaxThreads]` input.

#### §6.4 (new) — Thread activation/deactivation reset (MINOR)
- **Add subsection:** When active thread set changes, ROB recomputes `maxEntries[tid]` per §2.3 without invalidating existing entries. Dynamic: `maxEntries[tid] = ROBSize`. Partitioned: `ROBSize / numActiveThreads`. Threshold: single-thread expands to `ROBSize`; multi-thread contracts to `smtROBThreshold`. (CONTEXT.md item 1 — masked by `MaxThreads=1`.)

#### §3.6 — Same-direction walk correctness argument (MINOR)
- **Add paragraph:** Both squash invalidation walk (§3.5) and recovery walk (§3.6) proceed youngest→oldest (same direction). Correctness relies on: (i) **field preservation** — invalidation walk only modifies `is_squashed` and `can_commit`; register-mapping fields are never overwritten; (ii) **half-cycle schedule** — invalidation writes in first half-cycle (write port 3), recovery reads in second half-cycle (read port 2).

#### §3.6 — Specify `rob_squash_walk_abort` generation logic (MINOR)
- **Replace** the abort sentence with: ROB asserts `rob_squash_walk_abort` for one cycle when `rob_squash_req && walk_in_progress[tid]`. In abort cycle: `rob_squash_walk_done` → 0; `rob_squash_walk_valid[]` → 0; `walk_ptr[tid]` re-initialized to `(tail_ptr[tid] - 1) mod ROBSize` using the *new* `tail_ptr`. New walk begins in the cycle following abort. Rename must discard partially-processed walk data upon observing `rob_squash_walk_abort`.

#### §1.5 / §1.6 — Source-agnostic note + `bc_rob_squashing` cross-reference (MINOR)
- **Add to §1.5:** Squash-source agnostic — all squash types (branch mispredict, memory violation, fault/trap, TC-write, `SquashAfter`) arrive via same `rob_squash_req` interface. ROB does not distinguish sources.
- **Add to §1.6:** `bc_rob_squashing` derivation — Commit translates `rob_status[tid] == ROBSquashing` into `bc_rename_rob_squashing[tid]` and `bc_iew_rob_squashing[tid]`. ROB does not drive `bc_*` directly.

#### §1.6 — Distinguish `rob_is_empty` from `bc_rob_empty`; `rob_squash_ack` vs `rob_squash_done` naming (MINOR)
- **Add:** `rob_is_empty[tid]` (structural, `count[tid] == 0`) is distinct from `bc_rob_empty` (Commit's four-way conjunction including store-WB guards — see Commit §3.6).
- **Add:** Naming note — gem5 block spec uses `rob_squash_ack` (1-bit); this spec uses `rob_squash_done[MaxThreads]` (per-thread vector) to match O3_Control §2.4 + Commit §1.2.

#### §7 / §5.2 — Cross-references to checkpointing, FIP, Commit drain (MINOR)
- **§7 add:** `SquashCheckpointInterval` parameter (top-level spec); rename-map checkpointing mandatory for `ROBSize > 64`; ROB walk recovery bounded by this interval. ROB does not implement checkpointing — only walk-based recovery.
- **§5.2 add:** FIP lifecycle cross-reference — `rob_squash_walk_new_phys_reg` values pushed by Rename into Commit's `freeingInProgress` FIFO via `cmt_fip_write_*`. Commit drains FIFO to FreeList via `cmt_fl_free_req_*` (three-phase protocol). ROB's responsibility ends at populating `rob_squash_walk_new_phys_reg`.

#### §2.3 / §3.6 — Round-robin rotation + seqnum monotonicity (MINOR)
- **§2.3 add:** Round-robin priority pointer must rotate *every cycle* (not only on insert cycles) to prevent priority starvation. (CONTEXT.md item 1 — not implemented, masked by `MaxThreads=1`.)
- **§3.6 add:** Seqnum monotonicity precondition — walk's `seqnum <= start_seqnum` termination test relies on seqnums being strictly monotonic within each thread's live ROB range.

### 3.2 Cross-Block Resolutions (per ADRs)

| ADR | Spec edit | Resolution |
|-----|-----------|------------|
| (Cross-block additions) | **ROB §1.2**: Add note that `rob_is_full[MaxThreads]` and `rob_is_empty[MaxThreads]` are per-thread vectors consumed by Commit; scalar visible to Rename (Rename §1.6) is projected bit `rob_is_full[rob_insert_thread]` (matches §3.8 convention for `rob_free_entries`). | Per-thread vector + projection. |
| **ADR 0001** | **ROB §1.6/§3.1**: Add Commit-driven write path for IEW-squash and `squashAll` scenarios (see §3.5.1 addendum above). | ROB owns `youngest_seqnum`. |
| **ADR 0002** | **ROB §1.4**: Qualify "must accept every beat" with "unless `cmt_fip_full` is asserted." **ROB §4.1**: Qualify deterministic walk latency with "+ stall cycles when `cmt_fip_full` asserted." | Small FIFO + back-pressure. |
| **ADR 0004** | **ROB §4.1**: Replace 0-cycle two-phase SRAM claim with 1-cycle WB→commit latency (Pure Pending-Process Pattern). **ROB §4.2**: Update two-phase schedule description — half-cycle write/read split is across cycle boundary, not same-cycle. | Align spec to 1-cycle impl. |

---

## 4. RenameMap Block Spec Changes

> Source: `docs/reviews/o3c_response/RenameMap_Block_Spec_Review_Response.md` (Issues 1–43, Conflicts 1–8)

### 4.1 Internal Fixes (ACCEPT WITH FIX — RenameMap-only edits)

#### §2.2 — Remove `rmap_arch_verify_fail` (MAJOR)
- **Remove** `rmap_arch_verify_fail[MaxThreads]` row from §2.2 (no producer; CONTEXT.md item 15 confirms not implemented).
- **Add note to §3.2 (Architectural Map):** "Architectural map verification (deferred RTL feature): A background diagnostic scan comparing speculative map's committed-prefix entries against the architectural map (per gem5 ref §2.8, with `ArchVerifyStealInterval` cycle-stealing) is not implemented in the CL model (CONTEXT.md item 15). The `rmap_arch_verify_fail` fault signal and scan logic are deferred to the RTL derivation. The architectural map is still maintained (updated at commit) so the verification scan can be added without spec changes."

#### §4.8 (new) — Checkpoint save triggers (MAJOR, deferred)
- **Add subsection §4.8 "Checkpoint Save Triggers (optional, deferred to RTL)":**
  > A checkpoint save is triggered when any of the following is met (per gem5 ref §2.9):
  > 1. A **conditional branch** instruction is renamed.
  > 2. An **indirect branch** instruction is renamed.
  > 3. An **interval counter** reaches `SquashCheckpointInterval` instructions since the last checkpoint (bounds worst-case recovery latency in long straight-line code). The interval counter resets to zero after each checkpoint save.
  >
  > **Slot-exhaustion policy:** When all `NumCheckpoints` slots are occupied and a new save is triggered, the oldest checkpoint (lowest `ckpt_seqNum`) is overwritten. The `rmap_ckpt_overflow` signal pulses for one cycle.
  >
  > **Implementation note (CONTEXT.md item 17):** In the current PyMTL3 CL model, RenameCL never initiates checkpoint save/restore — there is no branch/interval boundary detection. Sub-component support exists but is unused. Checkpoint-based squash recovery is a deferred RTL feature; the ROB-walk fallback (§4.6) is the active recovery path.

#### §2.3 — Add atomic capture statement (MINOR)
- **Append:** "Rename asserts `rmap_ckpt_save_valid` (to RenameMap) and `fl_ckpt_save_valid` (to FreeList) in the **same cycle**, with the same slot ID, to ensure atomic capture of both structures. The restore pair is similarly asserted simultaneously. See gem5 ref §2.9."

#### §3.3 / §8 — Add SRAM write priority (MINOR)
- **Append to §3.3 or add to §8:** "SRAM write priority (same-cycle conflicting writes to the same `arch_reg`): (1) Commit `setEntry()` (via `cmt_map_*`, `cmt_map_is_commit` asserted) has highest priority — a concurrent `rename()` write to the same `arch_reg` is discarded and Rename stalls/retries. (2) Squash recovery `setEntry()` (via `rmap_set_*`) never conflicts with `rename()` (Rename is stalled during squash) or with Commit `setEntry()` (a squash stalls the pipeline, preventing Commit). See gem5 ref §4.1."

#### §3.5 (new) — Wiring dependencies + constants (MINOR)
- **Add §3.5 "Wiring Dependencies":**
  | Dependency | Target | Description | C++ Source |
  |------------|--------|-------------|------------|
  | `regFile` | PhysRegFile | Used for `lookup()` of `MiscRegClass` (`getMiscRegId`) and reset initialization (`getInitPhysReg`). In CL: method-based reference; in RTL: read port into PhysRegFile's misc-reg-id array (compile-time constant table). | `rename_map.hh:179` |
- **Add Constants table:**
  | Constant | Value | Description | C++ Source |
  |----------|-------|-------------|------------|
  | `invalidPhysRegId` | All-zeros sentinel | Returned by `lookup()` for `InvalidRegClass` registers. | `rename_map.hh:173` |

#### §3.3 — Bypass write buffer depth formula (MINOR)
- **Append:** RTL buffer depth (per class): `max(MaxWidth × MaxDestRegs + MaxDestRegs, RmapSquashWidth × MaxDestRegs)`. Two terms correspond to mutually exclusive modes (normal rename+commit vs. squash recovery). E.g., `MaxWidth=8, MaxDestRegs=2, RmapSquashWidth=8` → 18 entries/class. See gem5 ref §2.3.1.

#### §4.2 — `pinned` sticky flag cross-reference (MINOR)
- **Append:** `pinned` sticky flag (1 bit per `PhysRegId`, set when `numPinnedWrites` first set non-zero, never cleared, used during squash recovery) is stored in PhysRegFile metadata, not in RenameMap SRAM. (CONTEXT.md item 14 — pin-counter array exists but is never incremented/decremented; dead code. Spec describes intended RTL behavior.)

#### §4.5 — Cross-reference `canRenameBundle()` (MINOR)
- **Append:** The cumulative per-bundle capacity check (`canRenameBundle()`) is performed by the Rename stage using `rmap_free_entries[]` signals; see `Rename_Block_Spec.md` §3.2. RenameMap only provides per-class free counts.

#### §4.6 — Cross-reference `cmt_fip_write_*` (MINOR)
- **Append to §4.6 step 3:** "Drive `cmt_fip_write(newPhysReg)` to populate Commit's `freeingInProgress` buffer (see `Rename_Block_Spec.md` §1.8 and `Commit_Block_Spec.md` §1.5 for the `cmt_fip_write_*` interface; this is a Rename→Commit signal, not a RenameMap signal)."

#### §7 — `RmapSquashWidth < SquashWidth` skid buffer (MINOR)
- **Append:** When `RmapSquashWidth < SquashWidth`, Rename must buffer excess ROB walk entries in a skid buffer of depth `ceil(SquashWidth / RmapSquashWidth) × (SeqNumWidth + log2(MaxDestRegs+1) × (RegIdWidth + 2 × PhysRegIdWidth))` bits and process them over subsequent cycles. See gem5 ref §3.3.1.

#### §4.7 — Reset bypass clear (MINOR)
- **Add to §4.7 reset pseudocode:**
  ```
  // Clear bypass write buffer (all per-class entries invalidated)
  for c in 0..NumRegClasses_renameable-1:
      bypass_buffer[c].clear_all_entries()
  ```
- **Add line:** "The bypass write buffer (§3.3) is cleared on reset to prevent stale entries from forwarding incorrect mappings."

#### §5 — Checkpoint save during ongoing renames (MINOR)
- **Append to §5:** "CL model: In the PyMTL3 CL model the map is updated immediately (bypass is implicit), so the checkpoint snapshot captures the post-rename state atomically at end-of-cycle — no snapshot buffer or rename stall is needed. The multi-cycle save consistency analysis (snapshot-buffer vs. stall-rename vs. accept-inconsistency) in gem5 ref §2.9 applies to the RTL target."

#### §8 Constraint 2 — Commit/squash mutual exclusion implementation note (MINOR)
- **Append:** "Implementation note (CONTEXT.md item 25): In the current PyMTL3 CL model this mutual exclusion is not enforced at the interface — both `rmap_set_*` and `cmt_map_*` can be called in the same cycle without error. The CL model relies on the caller (Commit/Rename) to honor the exclusion. The RTL implementation should add an assertion or arbiter."

#### §2.2 — Commit setEntry vectorization note (MINOR)
- **Append:** (CONTEXT.md item 16 — implementation is single-slot, not `N_commit = commitWidth × MaxDestRegs` as spec declares. Spec is correct; impl deviates.)

#### §3.4 — Checkpoint metadata implementation note (MINOR)
- **Append:** (CONTEXT.md item 18 — `ckpt_seqNum`, `ckpt_tid`, `ckpt_valid` not stored in implementation. Spec is correct; impl deviates.)

#### §8 Constraint 1 — Class match invariant implementation note (MINOR)
- **Append:** (CONTEXT.md item 24 — class match invariant not enforced. Spec is correct; impl deviates.)

### 4.2 Cross-Block Resolutions (per ADRs)

| ADR | Spec edit | Resolution |
|-----|-----------|------------|
| (Cross-block additions) | **RenameMap §2.3**: Rename `rmap_checkpoint_*` → `rmap_ckpt_*`; `_save_ack` → `_save_done`; `_restore_ack` → `_restore_done`. | `_ckpt_` + `_done` convention. |
| (Cross-block additions) | **RenameMap §2.3**: All `log2(MaxCheckpoints+1)` → `ceil(log2(NumCheckpoints))`. **RenameMap §7**: `MaxCheckpoints` → `NumCheckpoints`. | Standardize checkpoint ID width + name. |
| (Cross-block additions) | **RenameMap §3.4**: Remove `ckpt_freeList_head/tail/count` (duplicate). Keep `ckpt_map`, `ckpt_seqNum`, `ckpt_tid`, `ckpt_valid`. | Each block owns its checkpoint state. |
| **ADR 0003** | **RenameMap §2.3**: Confirm `rmap_ckpt_save_ack` → `rmap_ckpt_save_done` per naming convention. | Registered save naming. |
| (Cross-block additions) | **RenameMap §2.1**: Add `rmap_set_thread | ThreadIdWidth | Rename → RenameMap | Combinational | Thread ID for the set operation (selects which per-thread speculative map to update during squash recovery)`. | Add missing thread signal. |

---

## 5. Rename Block Spec Changes

> Source: `docs/reviews/o3c_response/Rename_Block_Spec_Review_Response.md` (Issues 1.1–5.b, Conflicts 1–8)

### 5.1 Internal Fixes (ACCEPT WITH FIX — Rename-only edits)

#### §2.1 — Add LSQ shadow counters + cached state (MAJOR + MINOR)
- **Add to §2.1** (after `instsInProgress` row):
  - `loadsInProgress[tid] | log2(LQSize+1) | Shadow count of loads renamed but not yet reflected in LQ free-entry count (used only if occupancy bypass is unavailable) |`
  - `storesInProgress[tid] | log2(SQSize+1) | Shadow count of stores/atomics renamed but not yet reflected in SQ free-entry count (used only if occupancy bypass is unavailable) |`
  - `freeEntries[tid] | struct {log2(ROBSize+1), log2(IQSize+1), log2(LQSize+1), log2(SQSize+1)} | Cached free-entry counts for ROB/IQ/LQ/SQ (used only if combinational occupancy readback is unavailable; updated from `bc_free_*_entries` when `bc_used_*` is asserted) |`
  - `emptyROB[tid] | 1 | Cached ROB-empty flag (used only if combinational readback is unavailable; updated from `bc_rob_empty` when `bc_used_rob` is asserted) |`
  - `freeingInProgress[tid] | — | **Commit-owned, not Rename state** (see §1.8 and Commit spec §2.3). Listed for traceability — gem5 ref §2.13 has it as Rename state, this spec moves it to Commit. |`
  - `serializeOnNextInst[tid] | — | **Eliminated** by `bc_serialize_after_active` (Commit → IQ; see §3.6 note and gem5 ref §2.7.2). |`
- **Tighten §3.2 line 339:** "`loadsInProgress[tid]`/`storesInProgress[tid]` (declared in §2.1) are maintained similarly for LSQ capacity, decremented by `bc_dispatched_to_lq[tid]`/`bc_dispatched_to_sq[tid]`."

#### §6.4 — Reset values for new state (MINOR)
- **Add rows:**
  - `loadsInProgress[tid]` | 0
  - `storesInProgress[tid]` | 0
  - `freeEntries[tid]` | `{0, 0, 0, 0}` (will be repopulated from `bc_free_*_entries` on first `bc_used_*` assertion)
  - `emptyROB[tid]` | false (will be repopulated from `bc_rob_empty` on first `bc_used_rob` assertion)
  - `serializeOnNextInst[tid]` | — (eliminated; see §2.1)
  - `freeingInProgress[tid]` (Commit-owned) | empty (Commit's reset; Rename does not reset)

#### §1.9 / §3.8 — `bc_rename_rob_squashing` role (MINOR)
- **Replace** §1.9 description: "ROB squash walk in progress; drives the `Squashing` state transition (§6.2). New-instruction processing is gated by the FSM `Squashing` state, not by a direct test of this signal in the rename loop."
- **Add to §3.8:** "While `renameStatus[tid] == Squashing`, the rename loop is skipped (see §6.2); new instructions for this thread accumulate in `insts[tid]` / `skidBuffer[tid]` and are processed after the walk completes."

#### §1.3 — `rmap_can_rename_result` mechanism clarification (MINOR)
- **Append to `rmap_can_rename_result` Description:** "(pre-check; the per-instruction `canRename(inst)` call inside the loop (§3.2 line 296) re-evaluates per-class availability after same-cycle allocations, using the same RenameMap bypass write buffer that handles intra-bundle source-lookup visibility — see §1.3 intra-bundle note and RenameMap spec §3.3)."

#### §1.3 — Optional `rmap_free_entries` reference (MINOR)
- **Add after `rmap_can_rename_result` row:**
  - `rmap_free_entries[NumRegClasses_renameable] (optional) | log2(NumPhysRegs+1) × NumRegClasses_renameable | RenameMap → Rename | Per-class free physical register count (pass-through from FreeList). Optional; enables a stronger `canRenameBundle()` pre-scan. Not used by the default `canRenamePreCheck()` path. See gem5 ref §2.8. |`

#### §3.1 / §7 — `CombinationalOccupancyReadback` parameter (MINOR)
- **Add to §7:**
  - `CombinationalOccupancyReadback | true | If true, backward bus provides same-cycle occupancy readback with write-bypass (§3.1 prerequisite satisfied); shadow counters unused. If false, Rename maintains shadow counters and §3.6 SerializeStall exit condition includes `instsInProgress==0` clause. |`

#### §1.4 — Checkpoint interface cross-reference (MINOR)
- **Append after table:** "Checkpoint interface (optional): The `fl_ckpt_save_valid` / `fl_ckpt_save_id` / `fl_ckpt_restore_valid` / `fl_ckpt_restore_id` / `fl_ckpt_restore_done` signals are defined in FreeList spec §2.4 and used by §3.9 of this spec. They are omitted from the table above (which covers only the allocation sub-interface) for brevity; see FreeList spec §2.4 for full definitions and §3.9 here for the save/restore protocol."

#### §3.8 — Restate walk direction + FIP clear mechanism (MINOR)
- **Add above the `for each walked entry` block:**
  ```
  // Walk direction: tail → squash point (youngest to oldest), per §1.7.
  // This ensures the final `rmap_set_req` for each architectural register
  // carries the correct pre-squash `prev_phys_reg` (last-write-wins).
  ```
- **Replace** "clear any speculative rename-map write buffer" with: "clear any speculative rename-map write buffer (the RenameMap bypass write buffer self-flushes every cycle after the SRAM write takes effect — see RenameMap spec §3.3 — so on abort the buffer is empty by the next cycle without explicit action; if using the speculative write buffer approach of gem5 ref §3.7.5, explicitly invalidate the buffer entries on abort)."

#### §3.2 — Partial rename/insert no-rollback note (MINOR)
- **Add after rename loop:**
  > **Partial rename/insert is retained (no rollback):** If `canRename(inst)` fails for a later instruction in the bundle (line 296) or `rob_insert_ack` is deasserted (line 327), the earlier instructions already renamed and inserted in this cycle are **committed** to the pipeline (written to `rename_to_iew` and the ROB). The failing instruction is pushed back to the front of the queue and retried next cycle. There is no mid-cycle rollback. Matches gem5 ref §2.8 "Partial rename handling" and `rename.cc:625-770`.

#### §3.2 — `rob_insert_ack` partial-bundle comment (MINOR)
- **Add comment after `rob_insert_ack` check:**
  ```
  // Note: under Dynamic SMT, `rob_free_entries` at bundle start may be
  // sufficient for N inserts, but a same-cycle insert from another thread
  // can deassert `rob_insert_ack` for later slots. The per-slot ack is
  // authoritative; break-and-retry-next-cycle is the correct response.
  // See ROB spec §3.1 (Dynamic policy: `sum(count[tid']) == ROBSize`).
  ```

#### §6.3 — SerializeStall exit condition (MINOR)
- **Change** SerializeStall exit condition cell to: "`bc_rob_empty` true (with write-bypass); or `bc_rob_empty && instsInProgress==0` (non-bypass — see §3.6) | Running / Unblocking | Re-queue serializing instruction |"

#### §3.5 — `isAlwaysReady()` cross-reference (MINOR)
- **Add after pseudocode:**
  > `isAlwaysReady()` definition: See Scoreboard spec §2.3. A physical register is "always ready" if its class is a serializing fixed-mapping class (e.g., most misc registers on x86/RISC-V) — the Scoreboard short-circuits all reads/writes on these registers. (Implementation gap: see CONTEXT.md item 13 — `handleMiscRegWaW` not implemented in the CL model.)

#### §3.11 (new) — Drain handling (MINOR)
- **Add subsection:**
  > Drain is owned by Commit (see Commit spec §3.12). Rename's drain-ready condition: `insts[tid]` and `skidBuffer[tid]` empty for all threads, `renameStatus[tid] ∈ {Idle, Running}`, no active squash walk. When Commit initiates a drain-time `squashAfter`, Rename handles the resulting squash via the normal §3.8 path. (Implementation gap: see CONTEXT.md item 3 — drain interface not yet wired.)

#### §3.10 / §3.12 (new) — Interrupt handling (MINOR)
- **Add note:** "Interrupt handling: Owned by Commit (Commit spec §3.11). Rename plays no role in interrupt detection or processing; an interrupt-driven squash reaches Rename via the normal `bc_rename_squash` path (§3.8)."

#### §3.9 — Checkpoint save trigger list (MINOR, deferred)
- **Add after "Save" bullet:**
  > **Checkpoint save triggers (when enabled):**
  > - Every branch instruction (or any instruction that may cause a misprediction).
  > - Every `SquashCheckpointInterval` instructions (bounds worst-case gap walk distance).
  > - Serialization points (when Rename enters `SerializeStall` — ROB is draining, known-good state).
  >
  > The checkpoint captures the architectural state **before** the trigger instruction's destination registers are renamed. See gem5 ref §2.11 for `SkipUnconditional`/`SkipLowConfidence` policies. (Implementation gap: see CONTEXT.md item 17 — checkpoint initiation not implemented in the CL model.)

#### §2.1 — `insts`/`skidBuffer` type (MINOR)
- **Change** Type cells from "circular FIFO" to "deque (or circular FIFO with 1-entry head-bypass register)".
- **Add note:** `push_front` support required. Implement as: (a) deque (matching gem5 `std::deque` at `rename.hh:85`); or (b) circular FIFO with 1-entry head-bypass register (push_front is rare — only on `canRename` failure, `rob_insert_ack` failure, and SerializeStall resume, so option (b) is the area-efficient HW default).

#### §1.5 — Scoreboard signal mapping note (MINOR)
- **Add header note:** "Mapping to O3_Control_Spec: The parent spec §5.1 refers to this interface collectively as `rename_sb_req`. The detailed signals below (`sb_unset_req_valid`, `sb_rename_query_*`, `sq_sb_set_req_*`) are the RTL-level decomposition."

### 5.2 Cross-Block Resolutions (per ADRs)

| ADR | Spec edit | Resolution |
|-----|-----------|------------|
| (Cross-block additions) | **Rename §1.3**: Add `rmap_bypass_stall` + `rmap_free_entries` rows. Matches RenameMap §2.1. | Add missing consumed signals. |
| (Cross-block additions) | **Rename §1.3**: `rmap_checkpoint_*` → `rmap_ckpt_*`; `_save_ack` → `_save_done`; `_restore_ack` → `_restore_done`. Also fix `rmap_checkpoint_id` → `rmap_ckpt_id` (line 84). | `_ckpt_` + `_done` convention. |
| (Cross-block additions) | **Rename §1.3 / §7**: `log2(MaxCheckpoints+1)` → `ceil(log2(NumCheckpoints))`. `MaxCheckpoints` → `NumCheckpoints`. | Standardize checkpoint ID width + name. |
| (Cross-block additions) | **Rename §1.3**: `N_squash` fixed to `RmapSquashWidth × MaxDestRegs` (was `SquashWidth × MaxDestRegs`). `rob_squash_walk_*` signals use separate `N_walk = SquashWidth × MaxDestRegs`. | RenameMap is correct; Rename fixed. |
| (Cross-block additions) | **Rename §1.6**: Clarify `rob_is_full` / `rob_is_empty` scalar is per-thread bit selected by `rob_insert_thread` (see ROB spec §1.2/§3.8). | Per-thread vector + projection. |
| **ADR 0002** | **Rename §7**: `FreeInProgressBufDepth` row updated with streaming-drain alternative (`2 × SquashWidth × MaxDestRegs` with back-pressure via `cmt_fip_full`). | Small FIFO + back-pressure. |
| **ADR 0002** | **Rename §1.8**: Confirm `cmt_fip_full` consumption (already correct). | Back-pressure defined. |
| (Cross-block additions) | **Rename §3.8**: Remove "clear `freeingInProgress` entries accumulated for this thread" — Commit autonomously clears FIP on superseding squash (Commit §3.10). | Commit owns FIP clear. |
| **ADR 0003** | **Rename §3.9**: Document the stall condition during checkpoint save. | Registered save + Rename stall. |

---

## 6. Deferred RTL Features

The following features are documented in the specs (describing intended RTL behavior) but are **not implemented** in the current PyMTL3 CL model. Implementation gaps are tracked in CONTEXT.md Known Gaps; the spec changes above add CONTEXT.md-acknowledging notes rather than removing the spec text.

| Feature | Spec location | CONTEXT.md gap | Resolution |
|---------|---------------|----------------|------------|
| TC squash (`generateTCEvent` / `tcSquash`) | Commit §1, §3.7 | #4 | Out of scope; spec updated to remove from priority chain |
| Drain handling (`cpu_drain_req` / `cpu_drain_resume`) | Commit §3.12, Rename §3.11 (new) | #3, #2 | Spec correct; impl gap tracked |
| Interrupt handling | Commit §3.11 | #2 | Spec correct; impl gap tracked |
| `bc_serialize_after_active` | Commit §1.6 | #10 | Spec correct; detection-window mitigation cross-referenced |
| `canHandleInterrupts` per-thread | Commit §2.2 | #7 | Spec correct (per-thread SMT extension); impl hardcodes `True` |
| `syscallRetryLatency` | Commit §7 | #9 | Spec correct (CPU-sourced); impl uses single `trapLatency` |
| FIP min reservation (`MaxDestRegs`) | Commit §3.10 | #11 (RESOLVED) | Strict priority adopted; reservation removed |
| Reset `tail[c]` value | FreeList §4.5 | #20 (RESOLVED) | Spec fixed to `NumPhysRegs[c]`; impl also needs fix |
| Checkpoint timing (restore N+2) | FreeList §5.3 | #21 (RESOLVED) | Spec aligned to N+1 |
| `fl_alloc_count` accessor-only | FreeList §2.2 | #19 | Spec-vs-impl gap tracked separately |
| Pin counters (`numPinnedWrites`, `pinned`) | RenameMap §4.2 | #14 | Dead code; spec describes intended RTL |
| Architectural map verification scan (`rmap_arch_verify_fail`) | RenameMap §2.2 | #15 | Signal removed; scan deferred to RTL |
| Commit setEntry vectorization (`N_commit`) | RenameMap §2.2 | #16 | Spec correct; impl single-slot |
| Checkpoint metadata (`ckpt_seqNum`/`ckpt_tid`/`ckpt_valid`) | RenameMap §3.4 | #18 | Spec correct; impl deviates |
| Checkpoint initiation by RenameCL | RenameMap §4.8 (new), Rename §3.9 | #17 | Deferred RTL feature; sub-component support exists |
| Class match invariant | RenameMap §8 Constraint 1 | #24 | Spec correct; impl not enforced |
| Commit/squash mutual exclusion | RenameMap §8 Constraint 2 | #25 | Spec correct; impl not enforced |
| `bc_rename_serialize_stall` | Rename §1.9 | #22 | Optional; spec correct |
| `bc_rename_block`/`bc_rename_unblock` bridge injection | O3_Control §5.3 | #27 | Implementation bug — bridge does not inject |
| Dynamic SMT same-cycle arbitration | ROB §2.3 | #1 | Masked by `MaxThreads=1`; spec correct |
| WAW hazard detection (`handleMiscRegWaW`) | Rename §3.5 | #13 | Spec correct; impl not implemented |

---

## 7. ADR Cross-Reference

| ADR | Title | Decision | Resolved CONTEXT.md gaps |
|-----|-------|----------|---------------------------|
| `adr/0001-rob-owns-youngest-seqnum.md` | ROB Owns `youngest_seqnum` (Not Commit) | Option A: ROB owns `rob_youngest_seqnum[MaxThreads]`; Commit consumes as input | — |
| `adr/0002-fip-buffer-sizing-and-walk-backpressure.md` | FIP Buffer Sizing and Walk Back-pressure | Option B: Small FIFO (`2 × SquashWidth × MaxDestRegs`) + `cmt_fip_full` back-pressure + strict priority | #11 (FIP min reservation) |
| `adr/0003-checkpoint-save-atomicity-via-rename-stall.md` | Checkpoint Save Atomicity via Registered FreeList Save + Rename Stall | Option A: Registered 1-cycle FreeList save + Rename stall during save; restore aligned to N+1 | #21 (checkpoint timing) |
| `adr/0004-rob-wb-to-commit-latency-1cycle.md` | ROB WB→Commit Eligibility Latency = 1 Cycle | Option A: Align spec to 1-cycle (Pure Pending-Process Pattern) | — |

---

## 8. Naming Conventions Adopted

| Convention | Applied to | Rationale |
|------------|------------|-----------|
| `_ckpt_` infix | All checkpoint signals across FreeList, RenameMap, Rename | Matches gem5 ref + FreeList (already aligned) |
| `_done` verb | All checkpoint completion signals (`_save_done`, `_restore_done`) | Reflects multi-cycle operations; gem5 ref convention |
| `NumCheckpoints` parameter name | All checkpoint-related parameters across all 3 specs | Matches gem5 ref + FreeList (already aligned) |
| `ceil(log2(NumCheckpoints))` slot ID width | All checkpoint slot IDs across all 3 specs | Drops undefined `+1` sentinel; matches gem5 ref + FreeList |
| Globally-unique checkpoint slot IDs | FreeList §3.2 (no `[tid]` dimension); `ckpt_tid[slot]` recorded as metadata in RenameMap §3.4 | Matches gem5 ref §5.4 layout; minimizes storage |
| Each block owns its own checkpoint state | FreeList stores `ckpt_head/tail/count`; RenameMap stores `ckpt_map` + `ckpt_seqNum` + `ckpt_tid` + `ckpt_valid` | Modular encapsulation; matches CL family's decomposition |
| `NumRegClasses` (8 bits) width | `fl_alloc_empty[]`/`fl_alloc_count[]` across FreeList, Rename, RenameMap | Matches gem5 + Rename spec; Misc slot 7 always-zero/always-false |

---

## 9. Cross-Block Signal Additions Summary

### Commit §1.2 (ROB → Commit inputs, added)
- `rob_head_valid_per_thread[MaxThreads]` | MaxThreads | Per-thread head-exists (for SMT arbitration)
- `rob_head_ready_per_thread[MaxThreads]` | MaxThreads | Per-thread head-ready (for `OldestReady` policy)
- `rob_can_commit` | 1 | OR-reduction of `rob_head_ready_per_thread`; quick-check to short-circuit arbitration
- `rob_retire_count_actual` | log2(commitWidth+1) | Number of entries actually retired (may be < `rob_retire_count`)
- `rob_entries_changed[MaxThreads]` | MaxThreads | One-cycle pulse when `count[tid]` changes (insert or retire); drives `bc_used_rob`
- `rob_youngest_seqnum[MaxThreads]` | SeqNumWidth × MaxThreads | Per-thread youngest valid seqNum (per ADR 0001)
- `rob_clear_can_commit_seqnum` | SeqNumWidth | SeqNum of head entry being cleared (debug/consistency; ROB §1.5)

### Commit §1.5 (Commit → Rename output, added per ADR 0002)
- `cmt_fip_full` | 1 | FIP FIFO full; Rename must stall its squash walk this cycle

### RenameMap §2.1 (Rename → RenameMap request, added)
- `rmap_set_thread` | ThreadIdWidth | Thread ID for squash `setEntry` (selects per-thread speculative map)

### Rename §1.3 (RenameMap → Rename consumed signals, added)
- `rmap_bypass_stall` | 1 | Asserted when bypass write buffer cannot accept all pending writes; Rename holds bundle
- `rmap_free_entries[NumRegClasses_renameable]` (optional) | log2(NumPhysRegs+1) × NumRegClasses_renameable | Per-class free count

---

## 10. Validation Evidence

All review claims were validated against:
- **gem5 C++ source**: `commit.cc`, `commit.hh`, `rob.cc`, `rob.hh`, `rename.cc`, `rename.hh`, `rename_map.cc`, `rename_map.hh`, `free_list.hh`, `free_list.cc`, `regfile.cc`
- **gem5 reference spec**: `block_spec_gem5/{Commit,ROB,Rename,RenameMap,FreeList}_Block_Spec.md`
- **Sibling CL specs**: cross-referenced for signal definitions and ownership
- **O3_Control_Spec.md**: parent spec for inter-block signal inventory
- **CONTEXT.md**: implementation gaps (items 1–27) and "Key Design Decisions"

**No review finding was rejected as invalid.** One factual correction was issued: the FreeList review's claim that "gem5 ref §2.8.1 has the same `NumPhysRegs[c] - 1` text" is false — gem5 ref §2.8.1 contains no such text (it only states `count[c] = NumPhysRegs[c]`); the `tail[c] = NumPhysRegs[c] - 1` bug is unique to the CL spec.

---

*End of spec-change inventory. For hard-to-reverse decisions, see `adr/0001`–`adr/0004`. For implementation gap tracking, see CONTEXT.md "Known Gaps." For resolved terms and ownership decisions, see CONTEXT.md "O3C Review Resolutions (2026-06-25)."*
