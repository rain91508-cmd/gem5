# ROB CL Block Specification — Review Report

**Spec under review:** `block_spec_cl/ROB_Block_Spec.md`
**References:**
- `block_spec_gem5/ROB_Block_Spec.md` (gem5 hardware spec)
- `block_spec_cl/O3_Control_Spec.md` (upper-level control spec)
- `src/cpu/o3/rob.hh`, `src/cpu/o3/rob.cc` (gem5 C++ reference)

**Review date:** 2026-06-28

---

## 1. Executive Summary

The CL ROB specification is a well-structured cycle-level model of a reorder buffer for an out-of-order CPU. It covers the essential operations (insert, head read, retire, WB update, squash invalidation walk, recovery walk, free-entry query) and defines clear interfaces to Rename, Commit, Writeback, and Frontend. **This review reflects a checkpoint-based recovery model** in which the CL spec is required to implement multiple rename-map checkpoints per thread (this is mandatory for CL, NOT deferred to RTL).

**Key architectural choices in the CL spec (checkpoint-based recovery):**

1. **Recovery uses forward replay, NOT backward undo.** When a squash occurs, the rename map is restored in three phases:
   - **Phase 1 — Checkpoint restore:** `spec_map = snapshot` taken at `ckpt_seqNum`.
   - **Phase 2 — Forward replay (oldest→youngest):** walk SURVIVING entries (`ckpt_seqNum < seqNum <= SQ`) from oldest to youngest, streaming `arch_reg` + `newPhysReg` to Rename for `setEntry(arch, newPhysReg)`. Direction MATTERS — youngest surviving rename must win.
   - **Phase 3 — Free collection + invalidation (any direction):** walk SQUASHED entries (`seqNum > SQ`), streaming `newPhysReg` for FIP push and marking `is_squashed=1`. Direction does NOT matter.
   Phases 2 and 3 access **disjoint ROB regions** — there is no same-address conflict between them.

2. **ROB does NOT store `prevPhysReg`.** The checkpoint scheme makes `prevPhysReg` derivable from the rename map snapshot (Commit reads `arch_map[arch]` before update; forward replay uses `newPhysReg` only; free collection uses `newPhysReg` only; scoreboard uses `newPhysReg` only). The ROB entry must REPLACE `prev_phys_reg` with a 1-bit `allocated_new` flag per destination, set at rename (`newPhysReg != prevPhysReg ? 1 : 0`), used during free collection to skip pinned-register-reuse entries.

3. **The ROB must support TWO separate walks** (forward replay + free collection) with different start points, different directions, and accessing disjoint entries. The previously-described single "youngest→oldest" walk is obsolete for the checkpoint scheme.

4. **`head_ptr`/`tail_ptr`/`count` are NOT modified during squash** — squashed entries remain in the circular buffer and drain through normal retirement at the head. This matches gem5 C++ behavior (entries are marked squashed but not removed from `instList[]` until `retireHead()` erases them).

5. **Invalidation walk direction does NOT matter.** The invalidation walk touches only squashed entries; the forward replay walk touches only surviving entries; they access disjoint ROB regions. The previous "half-cycle SRAM scheduling" argument (which assumed both walks accessed the same entries) is INVALID for the checkpoint scheme.

**Overall assessment:** The spec is functionally close to gem5 C++ behavior for the drain-through squash model, but its recovery walk description is based on an obsolete backward-undo design. The spec MUST be revised to describe: (a) checkpoint storage and management, (b) forward replay over surviving entries, (c) free collection over squashed entries, (d) removal of `prev_phys_reg` from the ROB entry and the recovery walk interface, (e) addition of `allocated_new` flag, (f) two separate walks with disjoint regions. Several issues remain — most notably the missing `walk_in_progress[tid]` state variable and an inconsistency with O3_Control_Spec §3.4 that must be resolved.

---

## 2. Coverage Analysis

### 2.1 Circular Buffer Organization

- **Per-thread circular SRAM ring buffer**: Covered in §2.1 with `head_ptr[tid]`, `tail_ptr[tid]`, `count[tid]`, `maxEntries[tid]`.
- **Modular arithmetic**: `mod ROBSize` used consistently for pointer wrap-around.
- **Full/empty disambiguation**: `count[tid]` disambiguates empty (`count==0`) from full (`count==maxEntries[tid]`), matching the standard circular buffer pattern.
- **SMT addressing**: Partitioned and Dynamic index formulas provided (§2.1).

### 2.2 Insertion at Tail

- Covered in §3.1 with per-slot ack, flag initialization (`is_squashed=0`, `is_executed`/`can_commit` from insert flags), pointer advancement, and count increment.
- **`allocated_new` flag set at rename**: For each destination, `allocated_new = (newPhysReg != prevPhysReg) ? 1 : 0`. This must be set during insert/rename and stored in the entry. (REQUIRED UPDATE — see Issue C3.)
- `youngest_seqnum` update on insert: Covered (§3.1, §3.5.1).
- Insert bandwidth (`InsertWidth`): Specified.
- Per-thread full check for insert: Covered (including Dynamic policy global sum check).

### 2.3 Retirement at Head

- Head read (combinational): §3.2.
- Multi-instruction retire loop (up to `commitWidth`): §3.2.
- Squashed entry drain: §3.2 explicitly handles `is_squashed` entries (drain without architectural effect).
- Head pointer advance and count decrement: Covered.
- **Commit prevPhysReg derivation**: prevPhysReg is derived from `arch_map[arch]` (read BEFORE update), NOT from the ROB. This is consistent with the checkpoint scheme where the ROB no longer stores `prev_phys_reg`.

### 2.4 Squash Invalidation Walk (Phase 3, Free-Collection Half)

- Initiation (one-cycle pulse, `ROBSquashing` state): §3.5.
- Multi-cycle walk over SQUASHED entries (`seqNum > SQ`): §3.5.
- **Direction: ANY** — the invalidation walk is purely a marking operation (`is_squashed=1`). Direction does not matter for correctness. The previous claim that direction mattered for SRAM port co-scheduling with the recovery walk is INVALID for the checkpoint scheme because the two walks access disjoint ROB regions.
- `SquashWidth` bandwidth limit: §3.5.
- Termination conditions (seqnum threshold, head reached): §3.5.
- Empty-ROB fast path: §3.5.
- Thread-exiting override (squash all in one cycle): §3.5, matching gem5 `rob.cc:325-328`.
- Field preservation (only `is_squashed`/`can_commit` modified): §3.5.

### 2.5 Recovery Walk (Phase 2, Forward Replay)

- Walk initiation from Rename: §1.3, §3.6.
- Streaming response with `SquashWidth` entries per cycle: §1.4, §3.6.
- **Register mapping fields provided**: `arch_reg`, `newPhysReg` (REQUIRED UPDATE — remove `prev_phys_reg` and add `allocated_new`; see Issue C3).
- **Walk range**: `ckpt_seqNum < seqNum <= SQ` (the SURVIVING entries between the checkpoint and the squash point).
- **Walk direction: OLDEST→YOUNGEST** (forward replay). Direction MATTERS because multiple surviving instructions may rename the same arch reg; the youngest surviving rename must win. (REQUIRED UPDATE — see Issue C2.)
- **Walk start**: `ckpt_seqNum + 1` (the oldest surviving entry after the checkpoint), NOT the tail.
- Completion signal (`rob_squash_walk_done`): §1.4, §3.6.
- Abort on superseding squash: §3.6.
- Back-pressure support (`cmt_fip_full` stall): §1.4, §4.1 (ADR 0002 extension).

### 2.6 Checkpoint Management (NEW — required for CL)

- **Multiple checkpoints per thread**: REQUIRED for the CL model. Checkpoints are NOT optional and NOT deferred to RTL.
- **Checkpoint save timing**: pre-rename capture — the checkpoint captures rename-map state BEFORE the trigger instruction's destination registers are renamed. `ckpt_seqNum` = trigger instruction's seqNum.
- **Checkpoint save condition (branch confidence)**: For conditional branches, checkpoint save is SKIPPED if `fe_branch_confidence_high[tid]` is asserted by Frontend — UNLESS the interval counter or serialization trigger forces a save. The ROB must store checkpoint-related metadata (including `ckpt_seqNum`) so the forward replay walk can be bounded.
- **Checkpoint restore**: On squash, the rename map is restored from the most-recent checkpoint snapshot (`spec_map = snapshot`), then forward replay fills in surviving entries.
- **Forward replay range**: entries with `seqNum > ckpt_seqNum AND seqNum <= SQ`.

### 2.7 Other Operations

- **WB update** (associative by seqnum, mark complete, store fault/misc values, discard updates to squashed entries): §3.3.
- **Clear canCommit** (non-speculative scheduling at head): §3.4.
- **Find by seqnum**: §3.7.
- **Free-entry query** (per SMT policy): §3.8.
- **FSM with Idle/Running/ROBSquashing states**: §6.
- **Reset initialization**: §6.3.
- **Thread activation/deactivation (resetEntries)**: §6.4.
- **youngest_seqnum ownership and update scenarios**: §3.5.1 (ADR 0001).
- **SRAM port schedule and bandwidth**: §4.2.

### 2.8 Coverage Verdict

The spec covers circular buffer mechanics, tail insertion, head retirement, and squash invalidation walks. **However, the recovery walk description is based on the obsolete backward-undo model and must be rewritten** to describe forward replay over surviving entries plus free collection over squashed entries. **Checkpoint management is entirely missing** and must be added (storage, save timing, save conditions with `fe_branch_confidence_high`, restore on squash). The ROB entry format and recovery walk interface must be updated to remove `prev_phys_reg` and add `allocated_new`.

---

## 3. Correctness Analysis

### 3.1 Recovery Walk: Forward Replay (Oldest→Youngest) is Correct

With checkpoints, recovery is a FORWARD REPLAY, not a backward undo. After the checkpoint snapshot is restored to the rename map (`spec_map = snapshot`), the surviving entries (those with `ckpt_seqNum < seqNum <= SQ`) must be replayed in OLDEST→YOUNGEST order so that the youngest surviving rename wins for any arch reg renamed multiple times in the surviving region.

**Mathematical verification:** Consider the surviving region (between checkpoint and squash point) with three instructions A (oldest, seq=ck+1), B (seq=ck+2), C (youngest surviving, seq=ck+3=SQ) all writing the same architectural register `r1`:

- After checkpoint restore: `map[r1] = Pckpt`
- A.new = P1, B.new = P2, C.new = P3 (each instruction's `newPhysReg`)

Forward replay calls `setEntry(r1, newPhysReg)` for each:

| Order | Operations | Final map[r1] |
|-------|-----------|---------------|
| **Oldest→youngest (A,B,C) — CORRECT** | setEntry(r1,P1) → P1; setEntry(r1,P2) → P2; setEntry(r1,P3) → P3 | **P3 ✓** (youngest surviving rename wins) |
| Youngest→oldest (C,B,A) — WRONG | setEntry(r1,P3) → P3; setEntry(r1,P2) → P2; setEntry(r1,P1) → P1 | P1 ✗ (oldest surviving rename incorrectly wins) |

The forward replay (oldest→youngest) is **correct** for the checkpoint scheme. Note that this is the OPPOSITE direction from the previous backward-undo scheme (which walked youngest→oldest applying `setEntry(arch, prevPhysReg)`). The previous §3.1 proof praised the youngest→oldest walk as mathematically correct for backward undo — that proof is **OBSOLETE** under the checkpoint scheme.

### 3.2 Free Collection Walk: Direction Does NOT Matter

The free collection walk (Phase 3) processes SQUASHED entries (`seqNum > SQ`), pushing their `newPhysReg` to the FIP and marking `is_squashed=1`. This walk:
- Uses ONLY `newPhysReg` (no `prevPhysReg` needed).
- Pushes physical registers to the FIP — order does NOT affect correctness because FIP is a set of registers to free, not an ordered restore.
- Marks `is_squashed=1` — a pure marking operation, order-independent.

Therefore the free collection walk can proceed in ANY direction (oldest→youngest or youngest→oldest). The previous claim that direction mattered for SRAM port co-scheduling with the recovery walk is **INVALID** because the free collection walk (squashed entries) and the forward replay walk (surviving entries) access DISJOINT ROB regions — there is NO same-address conflict between them.

### 3.3 Disjoint Regions: No Same-Address Conflict Between Walks

The two recovery walks partition the ROB cleanly:

| Region | Entries | Walk | Direction |
|--------|---------|------|-----------|
| Surviving | `ckpt_seqNum < seqNum <= SQ` | Forward replay (Phase 2) | Oldest→youngest (REQUIRED) |
| Squashed | `seqNum > SQ` | Free collection + invalidation (Phase 3) | Any direction |

Because the regions are disjoint:
- There is NO same-address conflict between the forward replay walk and the free collection walk.
- The "half-cycle SRAM scheduling" argument (which assumed both walks accessed the same entries in the same cycle) is INVALID for the checkpoint scheme.
- The two walks MAY proceed simultaneously (if port budget allows) or sequentially (if port-limited) — correctness is preserved either way.

### 3.4 Squash Invalidation Field Updates

- **Fields written** (Phase 3): `is_squashed=1`, `can_commit=1` — matches gem5 C++ `setSquashed()` + `setCanCommit()` (`rob.cc:343-345`).
- **Termination**: Stops when `seqnum <= SQ` or head is reached.
- **Head pointer unchanged**: Matches gem5 C++ (entries not erased from `instList[]` during squash, only marked; erased later via `retireHead()`).
- **Direction**: Any (see §3.2). The previous youngest→oldest requirement is no longer necessary.

### 3.5 Tail Pointer / Count Not Modified During Squash

The spec (§3.5) explicitly states: `head_ptr[tid]`, `tail_ptr[tid]`, and `count[tid]` are not changed during squash. Squashed entries remain and drain through retirement.

This **matches gem5 C++**: `doSquash()` does not modify `threadEntries[tid]` or erase entries from `instList[tid]`; it only calls `setSquashed()`/`setCanCommit()`. The `threadEntries` count is decremented only in `retireHead()` (`rob.cc:249`).

Trade-off: The drain-through approach is simpler (no tail pointer arithmetic at squash completion, no need to count squashed entries during the walk) but means squashed entries occupy ROB slots until they drain at commit bandwidth. The commit-width drain delay is typically small (a few cycles).

### 3.6 ROB Entry Format: No prevPhysReg, Use allocated_new

In the checkpoint scheme, `prevPhysReg` is NEVER needed from the ROB:
- **Commit**: prevPhysReg derived from `arch_map[arch]` (read before update), NOT from ROB.
- **Forward replay**: uses `newPhysReg` only (applies `setEntry(arch, newPhysReg)`).
- **Free collection**: uses `newPhysReg` only (push to FIP).
- **Scoreboard**: uses `newPhysReg` only.

Therefore `prev_phys_reg` MUST be REMOVED from the ROB entry format. It must be REPLACED with a 1-bit `allocated_new` flag per destination, set at rename:

```
allocated_new = (newPhysReg != prevPhysReg) ? 1 : 0
```

This flag is used during free collection to skip entries whose destination did NOT allocate a new physical register (pinned-register reuse case — the same physical reg is reused, so it must NOT be freed).

### 3.7 WB Update Handling

- **Discard updates to squashed entries**: §3.3 states "If the target entry already has `is_squashed == 1`, the update is discarded." Correct — writebacks for squashed instructions should not modify ROB state.
- **WB update latency**: 1 cycle (Pure Pending-Process Pattern, ADR 0004) — a valid CL modeling choice.
- **Write priority**: Squash invalidation > WB update > clear canCommit > insert (§4.2) — correct.

### 3.8 Insert Ack Combinational vs. Registered Update

§3.1: ack is combinational based on pre-update count; state updates are registered (Pure Pending-Process Pattern: 1-cycle latency). Correct for a clocked hardware model.

### 3.9 Empty-ROB Squash Fast Path

§3.5 asserts `rob_squash_done[tid] = 1` immediately when `count[tid] == 0`. Matches gem5 C++ `squash()` early return on `isEmpty(tid)` (`rob.cc:456-462`).

### 3.10 Clear CanCommit

§3.4 correctly targets the head entry directly (`entry = rob_entry[head_ptr[tid]]`), bypassing associative lookup. Matches gem5 `commit.cc:1145`.

### 3.11 Correctness Verdict

The drain-through squash model and field updates are correct relative to gem5 C++. **However, the recovery walk design is OBSOLETE** — it describes a single youngest→oldest backward-undo walk applying `setEntry(arch, prevPhysReg)`, which is incompatible with the mandatory checkpoint scheme. The spec MUST be revised to:
1. Describe forward replay (oldest→youngest) over surviving entries, applying `setEntry(arch, newPhysReg)`.
2. Describe free collection (any direction) over squashed entries, pushing `newPhysReg` to FIP.
3. Remove `prev_phys_reg` from the entry and the walk interface; add `allocated_new`.
4. Add checkpoint storage, save timing (pre-rename capture), and save conditions (`fe_branch_confidence_high`).

---

## 4. Consistency Analysis

### 4.1 Internal Consistency

**Strengths:**
- Pointer arithmetic consistently uses `mod ROBSize`.
- Empty/full conditions are consistently defined using `count[tid]`.
- The FSM transition table (§6.2) matches the behavioral descriptions in §3.
- Per-thread state variables (§2.1) are consistently used throughout.
- Squash invalidation field preservation invariant is stated and relied upon consistently.

**Issues:**

1. **Missing `walk_in_progress[tid]` state variable** (Critical): §3.6 references `walk_in_progress[tid]` in the abort generation logic, but this 1-bit per-thread flag is not declared in §2.1. With TWO separate walks (forward replay + free collection), the ROB needs to track whether each walk is in progress. This remains a critical issue under the checkpoint scheme — possibly two flags (`replay_walk_in_progress`, `free_walk_in_progress`) or a single flag if walks are sequential.

2. **Missing checkpoint storage and metadata** (Critical): The spec does not declare checkpoint storage (e.g., `ckpt_seqNum[tid]`, checkpoint rename-map snapshots) in §2.1. Since checkpoints are MANDATORY for CL, this must be added.

3. **`rob_squash_done` pulse vs. level ambiguity** (Minor): §3.5 sets `rob_squash_done[tid] = 1` when squash completes, and the FSM transitions back to `Running`, but the spec never specifies when `rob_squash_done` is de-asserted. Should be clarified.

4. **`squashed_seqnum[tid]` reset value**: Reset to 0 (§6.3). Valid sequence numbers should start at 1.

5. **Walk start description misleading**: §1.3 describes the walk start in terms of the obsolete backward-undo model. Must be updated to describe the forward replay walk starting at `ckpt_seqNum + 1` (oldest surviving entry) and the free collection walk starting at `tail - 1` (youngest squashed entry).

### 4.2 Consistency with O3_Control_Spec.md

**Signals check:** The O3_Control_Spec §2.4 lists ROB→Commit outputs that are present in the CL spec §1.6. The CL spec's additions (`rob_can_commit`, `rob_retire_ack`, `rob_find_inst`, `rob_youngest_seqnum[MaxThreads]`) are reasonable.

**Inconsistencies:**

1. **Walk direction mismatch with O3_Control_Spec** (Major — STILL an issue): O3_Control_Spec §3.4 states: *"Rename walks the ROB from the squash point toward the tail. For every instruction with seqNum > squashedSeqNum..."* This describes an older→younger walk starting from the squash point, which was the backward-undo model. With the new forward replay model, O3_Control_Spec §3.4 MUST be updated to describe:
   - **Forward replay** (oldest→youngest) for SURVIVING instructions (`ckpt_seqNum < seqNum <= SQ`), applying `setEntry(arch, newPhysReg)`.
   - **Free collection** (any direction) for SQUASHED instructions (`seqNum > SQ`), pushing `newPhysReg` to FIP and marking `is_squashed=1`.

   The previous review's claim that the CL ROB's youngest→oldest walk was authoritative and O3_Control_Spec should be updated to "youngest→oldest" is now OBSOLETE. Both specs must be updated to the forward replay model.

2. **Backward bus signal derivation** (consistent): CL §1.6 correctly states `bc_rob_squashing` is derived by Commit from `rob_status[tid] == ROBSquashing`.

3. **FIP lifecycle cross-reference** (consistent): CL §5.2 and §1.4 reference the `freeingInProgress` protocol, matching O3_Control_Spec §3.4.

### 4.3 Head/Tail Pointer Management

- **Insert**: `tail_ptr` advances by `InsertWidth` slots; `count` increments. Correct.
- **Retire**: `head_ptr` advances by retired entries; `count` decrements. Correct.
- **Squash**: Neither `head_ptr` nor `tail_ptr` moves; `count` stays the same. Correct for the drain-through model.
- **Empty/full disambiguation**: `count == 0` for empty, `count == maxEntries` for full. Consistent.
- **Head valid/ready**: Combinational from `head_ptr` entry and `count > 0`. Correct.

### 4.4 Walk Directions Summary (Updated for Checkpoint Scheme)

| Walk | Region | Direction | Start | Termination |
|------|--------|-----------|-------|-------------|
| **Forward replay** (Phase 2) | Surviving (`ckpt_seqNum < seqNum <= SQ`) | Oldest → youngest (REQUIRED) | `ckpt_seqNum + 1` (oldest surviving) | `seqnum > SQ` exhausted (then `replay_walk_done=1`) |
| **Free collection + invalidation** (Phase 3) | Squashed (`seqNum > SQ`) | ANY direction | `tail - 1` (youngest squashed) — recommended | `seqnum <= SQ` reached |

The two walks access **disjoint ROB regions**. There is NO same-address conflict between them. The previous "same-direction dual walks with field preservation and half-cycle scheduling" design is OBSOLETE — under the checkpoint scheme:
- The forward replay walk reads `arch_reg` + `newPhysReg` from surviving entries.
- The free collection walk reads `newPhysReg` from squashed entries and writes `is_squashed=1`.
- The two walks NEVER touch the same entry, so half-cycle scheduling between them is unnecessary.

### 4.5 Consistency Verdict

The spec is internally consistent for buffer mechanics, but the recovery walk description is **obsolete and inconsistent** with the mandatory checkpoint scheme. Critical missing items: `walk_in_progress[tid]` (or two walk-in-progress flags), checkpoint storage/metadata, `allocated_new` flag in entries, and the two-walk interface. The O3_Control_Spec walk direction inconsistency remains an issue and must be updated to the forward replay model.

---

## 5. Hardware-Friendliness

### 5.1 Strengths

- **SRAM port specification** (§4.2): Clearly defines minimum 2R/3W port configuration with port consumers and bandwidth.
- **Bandwidth parameters**: `InsertWidth`, `commitWidth`, `SquashWidth`, `MaxWidth` are all parameterized.
- **Per-cycle operation table** (§4.1): Latency of each operation is clearly specified.
- **Write priority arbitration** (§4.2): Explicit priority for conflicting entries.
- **Modular pointer arithmetic**: Natural for hardware implementation.
- **No global scans**: Per-thread head/ready signals + OR-reduction replace gem5's `updateHead()`/`updateTail()` scans.
- **Disjoint walk regions simplify port scheduling**: Since forward replay and free collection access disjoint entries, the two walks can proceed simultaneously without port conflicts on the same addresses. This is a hardware-friendliness ADVANTAGE of the checkpoint scheme over the previous same-direction dual-walk design.
- **No CAM required for forward replay walk start**: The forward replay walk starts at `ckpt_seqNum + 1`, which can be derived from a stored checkpoint slot index (no seqnum-to-slot CAM needed if the checkpoint stores its slot index).

### 5.2 Concerns

1. **Checkpoint storage cost**: Multiple checkpoints per thread require storing rename-map snapshots. This is a non-trivial SRAM cost but is MANDATORY for the CL model. The spec should describe the checkpoint storage structure and count.

2. **`fe_branch_confidence_high[tid]` interface**: The ROB must receive this signal from Frontend and use it to gate checkpoint saves for conditional branches. The interface must be added to §1.x.

3. **Seqnum-to-slot lookup for WB update and Find**: §3.3 and §3.7 still require associative lookup by seqnum for WB updates and find operations. A choice should be specified.

4. **WB update multi-entry write bandwidth**: §4.2 says write port 2 handles "up to `MaxWidth + 1` entries/cycle". For large `MaxWidth`, this requires multi-banked SRAM or a wide write port.

5. **Dynamic SMT addressing**: Under Dynamic policy, per-thread pointers may alias in address space. Masked by `MaxThreads = 1` (CONTEXT.md item 1).

6. **Round-robin arbitration for Dynamic SMT inserts**: Unimplemented since `MaxThreads = 1`.

### 5.3 Hardware-Friendliness Verdict

The spec is well-suited for cycle-level hardware modeling with the Pure Pending-Process Pattern. The disjoint-region property of the two recovery walks is a hardware-friendliness advantage — no half-cycle scheduling is needed between them. The main new hardware cost is checkpoint storage, which is mandatory. The `fe_branch_confidence_high` interface must be added.

---

## 6. Conciseness

### 6.1 Bloat/Unnecessary Content

The CL spec is significantly more concise than the gem5 block spec. However, some sections contain verbose design rationale:

1. **§1.2 Per-thread-vector convention**: Could be condensed.
2. **§2.3 SMT Sharing Policies**: Round-robin rotation explanation is detailed but unimplemented.
3. **§3.5.1 youngest_seqnum update scenarios**: Important for correctness; justified given ADR 0001.
4. **§4.2 SRAM Port Schedule**: The half-cycle schedule discussion is now LARGELY OBSOLETE for the recovery walk (since the two walks access disjoint regions). The half-cycle schedule is only relevant for WB-update vs. clear-canCommit time-multiplexing, NOT for inter-walk conflict resolution. Should be revised to remove the obsolete "same-direction dual walk" co-scheduling argument.
5. **No change history or legacy functions**: Appropriately absent.

### 6.2 Missing Conciseness Issues

The spec does not contain legacy functions, change logs, or unnecessary information for CL implementation. The verbose design rationale in some sections has been appropriately trimmed.

### 6.3 Conciseness Verdict

The spec is acceptably concise. The §4.2 half-cycle SRAM schedule discussion should be revised to remove the obsolete same-direction dual-walk co-scheduling argument — only the WB-vs-clearCanCommit time-multiplexing portion remains relevant.

---

## 7. Checkpoint/Squash Cooperation

### 7.1 Squash Initiation

- **Interface**: `rob_squash_req` (one-cycle pulse), `rob_squash_seqnum`, `rob_squash_thread` (§1.5). Clean squash-source-agnostic interface.
- **Squash validation**: The invariant `squashedSeqNum <= youngestSeqNum` from gem5 `commit.cc:788` is maintained.
- **Empty ROB fast path**: Correctly asserts `rob_squash_done[tid] = 1` immediately.

### 7.2 Three-Phase Recovery (NEW — Checkpoint Scheme)

With checkpoints, recovery proceeds in three phases:

**Phase 1 — Checkpoint restore:**
- The rename map is restored from the most-recent checkpoint snapshot: `spec_map = snapshot`.
- `ckpt_seqNum` is the seqNum of the trigger instruction whose pre-rename state was captured.

**Phase 2 — Forward replay (oldest→youngest):**
- Walk SURVIVING entries: `ckpt_seqNum < seqNum <= SQ`.
- Start: `ckpt_seqNum + 1` (oldest surviving entry).
- Direction: OLDEST→YOUNGEST (REQUIRED — youngest surviving rename wins).
- For each entry, stream to Rename: `arch_reg`, `newPhysReg`, `seqNum`, `num_dests`, `allocated_new[]`.
- Rename applies `setEntry(arch, newPhysReg)` for each destination where `allocated_new == 1`.
- Completion: `replay_walk_done`.

**Phase 3 — Free collection + invalidation (any direction):**
- Walk SQUASHED entries: `seqNum > SQ`.
- Start: `tail - 1` (youngest squashed entry) — recommended but any start point works.
- Direction: ANY (order does not matter — FIP is a set, marking is order-independent).
- For each entry, stream to FIP: `newPhysReg` (for each destination where `allocated_new == 1`).
- Mark `is_squashed=1` on each entry.
- Completion: `free_walk_done`.

**Disjoint regions**: Phases 2 and 3 access disjoint ROB regions — NO same-address conflict.

### 7.3 Instruction Sequence Numbers and Walk Interface (UPDATED)

The forward replay walk provides:
- `rob_squash_walk_seqnum[i]`: Sequence number of the surviving instruction.
- `rob_squash_walk_arch_reg[i][]`: Architectural destination register IDs (for `setEntry(archReg, newPhysReg)`).
- `rob_squash_walk_new_phys_reg[i][]`: Allocated physical register (the new mapping to apply).
- `rob_squash_walk_num_dests[i]`: Number of destination registers.
- `rob_squash_walk_allocated_new[i][]`: 1-bit per destination — whether a new physical register was allocated (skip if 0).

**REMOVED**: `rob_squash_walk_prev_phys_reg[i][]` — NOT needed in the checkpoint scheme.

The free collection walk provides:
- `rob_squash_walk_new_phys_reg[i][]`: Physical register to free (push to FIP).
- `rob_squash_walk_allocated_new[i][]`: 1-bit per destination — skip if 0 (pinned-register reuse).

### 7.4 Multi-Cycle Recovery Walks

- **Streaming response**: Single request pulse, multi-cycle streaming response with up to `SquashWidth` entries per cycle.
- **`rob_squash_walk_done`**: Asserted in the same cycle as the last valid beat.
- **Back-pressure via `cmt_fip_full`**: The ROB holds the walk pointer stable when Commit's FIP FIFO is full (§1.4, ADR 0002). Applies to the free collection walk (Phase 3); the forward replay walk (Phase 2) is not FIP-limited (it streams to Rename, not FIP).
- **Oldest→youngest order for forward replay**: Correctly restores the rename map (see §3.1).

### 7.5 Field Preservation During Concurrent Walks

The invariant that invalidation (Phase 3) only modifies `is_squashed` and `can_commit`, preserving register mapping fields (`newPhysReg`, `arch_reg`, `allocated_new`) for the free collection walk, is correct. Since Phase 2 (forward replay) and Phase 3 (free collection) access DISJOINT regions, there is no field-preservation hazard between them.

### 7.6 Abort on Superseding Squash

- `rob_squash_walk_abort` is asserted for one cycle when a new squash arrives during an active walk (§3.6).
- Both walks (forward replay + free collection) must be abortable.
- `walk_in_progress[tid]` (or two flags) must be reset on abort.
- Rename discards partial data and begins consuming from the next cycle.

### 7.7 young_seqnum Update on Squash

- §3.5.1 correctly specifies that Commit's squash-time update to `youngest_seqnum` takes priority over insert-time update in the conflict cycle.
- The invariant `squashedSeqNum <= youngestSeqnum` is maintained.

### 7.8 Checkpoint Save Conditions (NEW)

- **Pre-rename capture**: The checkpoint captures rename-map state BEFORE the trigger instruction's destination registers are renamed. `ckpt_seqNum` = trigger instruction's seqNum.
- **Branch confidence gating**: For conditional branches, checkpoint save is SKIPPED if `fe_branch_confidence_high[tid]` is asserted by Frontend — UNLESS:
  - The interval counter triggers a save, OR
  - Serialization triggers a save.
- **Forward replay range bound**: The forward replay walk (Phase 2) is bounded by `ckpt_seqNum` (lower bound) and `SQ` (upper bound). The ROB must store `ckpt_seqNum` so the walk knows where to start.

### 7.9 Missing: Rename Initiation Synchronization

The spec should specify when Rename issues the forward replay walk request relative to Commit's `rob_squash_req`. The gem5 block spec (§2.7.5) states both are issued in the same cycle Commit detects the squash.

### 7.10 Missing: Empty-ROB Recovery Walk Immediate Done

When the ROB is empty (empty fast path in §3.5), there are no entries to walk. The spec should specify that `rob_squash_walk_done` is asserted immediately, or that Rename must not issue a walk request when `rob_is_empty[tid]` is observed.

### 7.11 Checkpoint/Squash Verdict

The checkpoint scheme requires a fundamental redesign of the recovery walk: forward replay (oldest→youngest) over surviving entries plus free collection (any direction) over squashed entries. The two walks access disjoint regions, eliminating the previous same-address conflict concern. The spec MUST add checkpoint storage, the `fe_branch_confidence_high` interface, the `allocated_new` flag, remove `prev_phys_reg`, and describe the two-walk recovery flow. The `walk_in_progress[tid]` state variable remains critical.

---

## 8. Issues Found

### Critical (must fix before implementation)

| ID | Issue | Location | Description |
|----|-------|----------|-------------|
| C1 | **Missing `walk_in_progress[tid]` state variable** | §2.1, §3.6 | The abort generation logic references `walk_in_progress[tid]`, but this 1-bit per-thread flag is not declared in §2.1. With TWO separate walks (forward replay + free collection), the ROB must track whether each walk is in progress. Add either two flags (`replay_walk_in_progress`, `free_walk_in_progress`) or a single flag if walks are sequential. Set on walk start, cleared on completion or abort. |
| C2 | **Recovery walk design is OBSOLETE — must use forward replay, not backward undo** | §3.6, §1.3, §1.4 | The spec describes a single youngest→oldest backward-undo walk applying `setEntry(arch, prevPhysReg)`. This is incompatible with the MANDATORY checkpoint scheme. Recovery must be: (Phase 1) checkpoint restore, (Phase 2) forward replay oldest→youngest over surviving entries (`ckpt_seqNum < seqNum <= SQ`) applying `setEntry(arch, newPhysReg)`, (Phase 3) free collection any direction over squashed entries (`seqNum > SQ`) pushing `newPhysReg` to FIP and marking `is_squashed=1`. The previous §3.1 proof praising youngest→oldest for backward undo is OBSOLETE. |
| C3 | **ROB entry must NOT store `prev_phys_reg` — replace with `allocated_new` flag** | §2.2, §1.4, §3.6 | In the checkpoint scheme, `prevPhysReg` is NEVER needed from the ROB (Commit derives it from `arch_map[arch]` before update; forward replay uses `newPhysReg` only; free collection uses `newPhysReg` only; scoreboard uses `newPhysReg` only). REMOVE `prev_phys_reg` from the ROB entry format. REPLACE with a 1-bit `allocated_new` flag per destination, set at rename (`newPhysReg != prevPhysReg ? 1 : 0`), used during free collection to skip pinned-register-reuse entries. |
| C4 | **ROB recovery walk interface must remove `prev_phys_reg` and add `allocated_new`** | §1.4, §3.6 | The recovery walk interface currently includes `rob_squash_walk_prev_phys_reg[i][]`. This MUST be REMOVED. The interface MUST ADD `rob_squash_walk_allocated_new[i][]` (1-bit per destination, indicates whether a new physical register was allocated). KEEP: `rob_squash_walk_new_phys_reg[i][]`, `rob_squash_walk_arch_reg[i][]`, `rob_squash_walk_seqnum[i]`, `rob_squash_walk_num_dests[i]`. |
| C5 | **ROB must support TWO separate walks (forward replay + free collection) accessing disjoint regions** | §3.5, §3.6, §6.2 | The spec describes a single recovery walk. With checkpoints, the ROB must support TWO separate walks: (1) Forward replay walk starting at `ckpt_seqNum + 1` (oldest surviving entry), walking OLDEST→YOUNGEST to SQ, streaming surviving entries' mapping data to Rename. (2) Free collection walk starting at `tail - 1` (youngest squashed entry), walking to SQ (any direction), streaming squashed entries' `newPhysReg` for FIP push and marking `is_squashed=1`. These walks have DIFFERENT start points, DIFFERENT directions, and access DIFFERENT entries (disjoint regions). The ROB must support both (simultaneously if port budget allows, or sequentially if port-limited). |
| C6 | **Checkpoint management entirely missing — MANDATORY for CL, NOT deferred to RTL** | §2.1, §3.x | The spec contains NO checkpoint storage, save timing, save conditions, or restore logic. Checkpoints are MANDATORY for the CL model (NOT optional, NOT deferred to RTL). Must add: (a) checkpoint storage structure (per-thread, multiple checkpoints), (b) save timing — pre-rename capture (`ckpt_seqNum` = trigger instruction's seqNum), (c) save conditions — `fe_branch_confidence_high[tid]` gating for conditional branches (skip if high confidence, unless interval counter or serialization triggers), (d) restore on squash (`spec_map = snapshot`), (e) `ckpt_seqNum` storage to bound the forward replay range. |
| C7 | **Recovery walk direction mismatch vs. O3_Control_Spec (STILL an issue)** | §3.6 vs. O3 §3.4 | O3_Control_Spec §3.4 states "Rename walks the ROB from the squash point toward the tail" — the obsolete backward-undo description. With the new forward replay model, O3_Control_Spec §3.4 MUST be updated to describe: (a) forward replay (oldest→youngest) for surviving instructions (`ckpt_seqNum < seqNum <= SQ`), applying `setEntry(arch, newPhysReg)`; (b) free collection (any direction) for squashed instructions (`seqNum > SQ`), pushing `newPhysReg` to FIP and marking `is_squashed=1`. The previous review's claim that the CL ROB's youngest→oldest walk was authoritative is OBSOLETE — both specs must move to the forward replay model. |

### Major (should fix before implementation)

| ID | Issue | Location | Description |
|----|-------|----------|-------------|
| M1 | **§1.3 walk start description contradicts new model** | §1.3 | §1.3 describes the walk start in terms of the obsolete backward-undo model. Must be updated: forward replay walk starts at `ckpt_seqNum + 1` (oldest surviving entry) and walks oldest→youngest to SQ; free collection walk starts at `tail - 1` (youngest squashed entry) and walks to SQ in any direction. |
| M2 | **No specification of recovery walk request synchronization** | §1.3, §3.6 | The spec does not state when Rename should issue `rob_squash_walk_req` relative to Commit's `rob_squash_req`. Should specify that Rename issues the walk request in the cycle after observing the squash initiation (or same cycle per gem5 spec §2.7.5), and that the ROB accepts the walk request while in `ROBSquashing` state. |
| M3 | **Empty-ROB recovery walk completion not specified** | §3.5, §3.6 | When `count[tid] == 0` (empty fast path), `rob_squash_done[tid] = 1` is asserted immediately, but there is no specification for what happens if Rename issues `rob_squash_walk_req`. The ROB should immediately assert `rob_squash_walk_done` (combinational) or the spec should state that Rename must not issue a walk when the ROB is empty. |
| M4 | **Dynamic SMT addressing incorrect for multi-thread** | §2.1 | Under Dynamic policy, per-thread pointers may alias in a shared address space. Requires a free-slot allocator/bitmap. Masked by `MaxThreads = 1` (CONTEXT.md item 1). |
| M5 | **`fe_branch_confidence_high[tid]` interface not declared** | §1.x, §2.1 | The ROB must receive `fe_branch_confidence_high[tid]` from Frontend to gate checkpoint saves for conditional branches. This signal is not declared in the spec's interface section. Must be added. |
| M6 | **Half-cycle SRAM scheduling argument is OBSOLETE for inter-walk conflict** | §4.2, §4.4 | The previous "same-direction dual walks with half-cycle scheduling" argument assumed both walks accessed the same entries in the same cycle. Under the checkpoint scheme, the forward replay walk (surviving entries) and free collection walk (squashed entries) access DISJOINT regions — there is NO same-address conflict. The half-cycle schedule discussion should be revised to remove the obsolete inter-walk co-scheduling argument; only the WB-vs-clearCanCommit time-multiplexing portion remains relevant. |

### Minor (should address for clarity/completeness)

| ID | Issue | Location | Description |
|----|-------|----------|-------------|
| m1 | **`rob_squash_done` pulse vs. level not specified** | §1.6, §3.5, §6.3 | Should be clarified as a one-cycle registered pulse and added to the reset table. |
| m2 | **`rob_retire_ack` always asserted** | §3.2 | Should clarify if ack means "request processed" (always 1) or "at least one instruction retired" (only 1 when retired > 0). |
| m3 | **`squashed_seqnum[tid]` reset to 0** | §6.3 | Valid sequence numbers should start at 1 to avoid ambiguity. |
| m4 | **`serialize_after` entry field not in gem5 ROB spec** | §2.2 | A valid CL addition; should be noted. |
| m5 | **FSM: new squash during ROBSquashing resets both walk iterators** | §6.2 | Should explicitly state that both `replay_walk_ptr` and `free_walk_ptr` are re-initialized on a superseding squash, in addition to `squash_it[tid]` and `squashed_seqnum[tid]`. |
| m6 | **Half-cycle SRAM schedule not used in CL model** | §4.2 | The half-cycle port schedule is RTL reference; the CL model uses the Pure Pending-Process Pattern. Should mark §4.2 as RTL reference / non-normative for CL implementation. |
| m7 | **`is_executed` flag usage not described in ROB spec** | §2.2, §3.2 | A brief cross-reference to Commit_Block_Spec would improve clarity. |
| m8 | **Checkpoint count not specified** | §2.1 (new) | The number of checkpoints per thread should be specified (e.g., 2–4 typical for branch-prediction-driven checkpointing). |

---

## 9. Recommendations

### Immediate (before CL implementation)

1. **Add `walk_in_progress[tid]`** to §2.1. With two walks, add either two flags (`replay_walk_in_progress`, `free_walk_in_progress`) or a single flag if walks are sequential. Define set/clear conditions.

2. **Rewrite §3.6 recovery walk** to describe the three-phase recovery: (Phase 1) checkpoint restore, (Phase 2) forward replay oldest→youngest over surviving entries (`ckpt_seqNum < seqNum <= SQ`) applying `setEntry(arch, newPhysReg)`, (Phase 3) free collection any direction over squashed entries (`seqNum > SQ`) pushing `newPhysReg` to FIP and marking `is_squashed=1`. Remove the obsolete youngest→oldest backward-undo description and the §3.1 proof that praised it.

3. **Remove `prev_phys_reg` from the ROB entry format** (§2.2) and **replace with `allocated_new`** (1-bit per destination, set at rename: `newPhysReg != prevPhysReg ? 1 : 0`). Update §3.6 to use `allocated_new` during free collection to skip pinned-register-reuse entries.

4. **Update the recovery walk interface** (§1.4, §3.6): REMOVE `rob_squash_walk_prev_phys_reg[i][]`; ADD `rob_squash_walk_allocated_new[i][]`; KEEP `rob_squash_walk_new_phys_reg[i][]`, `rob_squash_walk_arch_reg[i][]`, `rob_squash_walk_seqnum[i]`, `rob_squash_walk_num_dests[i]`.

5. **Add checkpoint management** (§2.1, new §3.x): storage structure (per-thread, multiple checkpoints), save timing (pre-rename capture, `ckpt_seqNum` = trigger seqNum), save conditions (`fe_branch_confidence_high[tid]` gating for conditional branches, with interval counter and serialization overrides), restore on squash (`spec_map = snapshot`), and `ckpt_seqNum` storage to bound the forward replay range. Checkpoints are MANDATORY for CL.

6. **Add `fe_branch_confidence_high[tid]`** to the ROB's input interface (§1.x) and describe its use in gating checkpoint saves.

7. **Update §1.3 walk description** to state that the forward replay walk starts at `ckpt_seqNum + 1` (oldest surviving entry) and walks oldest→youngest to SQ, while the free collection walk starts at `tail - 1` (youngest squashed entry) and walks to SQ in any direction.

8. **Correct O3_Control_Spec §3.4** to describe the forward replay model: forward replay (oldest→youngest) for surviving instructions, free collection (any direction) for squashed instructions. The previous "from the squash point toward the tail" description is OBSOLETE.

9. **Add empty-ROB recovery walk handling**: Specify that the ROB combinatorially asserts `rob_squash_walk_done = 1` when `count[tid] == 0`, or that Rename must not issue a walk when the ROB is empty.

10. **Add walk initiation synchronization**: Specify that Rename issues `rob_squash_walk_req` in the cycle after observing `rob_squash_req` (or same cycle per gem5 spec §2.7.5).

### Short-term (for clarity)

11. **Clarify `rob_squash_done` semantics**: Specify as a one-cycle registered pulse asserted on the `ROBSquashing → Running` transition cycle. Add to §6.3 reset table.

12. **Clarify `rob_retire_ack` semantics**: State that ack is asserted whenever a retire request is accepted/processed, even if zero instructions are retired.

13. **Add walk iterator reset for superseding squash**: Explicitly state that when a new `rob_squash_req` arrives during `ROBSquashing`, both `replay_walk_ptr` and `free_walk_ptr` are re-initialized, and `squashed_seqnum[tid]` is updated.

14. **Revise §4.2 half-cycle SRAM schedule**: Remove the obsolete "same-direction dual walk" inter-walk co-scheduling argument. The forward replay and free collection walks access DISJOINT regions — no inter-walk conflict. Retain only the WB-vs-clearCanCommit time-multiplexing discussion. Mark §4.2 as RTL reference / non-normative for CL.

### Long-term (for multi-thread and RTL)

15. **Address Dynamic SMT addressing**: When `MaxThreads > 1` is targeted, replace per-thread independent ring pointers with a free-slot bitmap allocator or a unified program-order ROB ring.

16. **Specify checkpoint count and eviction policy**: Define the number of checkpoints per thread (e.g., 2–4) and the eviction policy when checkpoints are exhausted.

17. **Specify seqnum lookup for WB/Find**: For the CL model, note that seqnum-to-slot lookup can be a linear scan within the `@update` block, or a direct index computation when seqnum monotonicity allows it.

---

## 10. Conclusion

The CL ROB specification provides a solid foundation for cycle-level modeling of a hardware reorder buffer, with correct drain-through squash semantics and clear interfaces. **However, the recovery walk design is based on an OBSOLETE backward-undo model and must be fundamentally revised for the mandatory checkpoint scheme.**

The required revisions are substantial:
1. **Checkpoint management must be added** — checkpoints are MANDATORY for CL, not optional, not deferred to RTL. The spec must describe storage, pre-rename save timing, `fe_branch_confidence_high` gating, and restore on squash.
2. **Recovery must use forward replay** (oldest→youngest over surviving entries, applying `setEntry(arch, newPhysReg)`) plus free collection (any direction over squashed entries, pushing `newPhysReg` to FIP). The previous youngest→oldest backward-undo walk and its mathematical justification are OBSOLETE.
3. **`prev_phys_reg` must be REMOVED** from the ROB entry and the walk interface; `allocated_new` (1-bit per destination) must be ADDED.
4. **Two separate walks** (forward replay + free collection) accessing DISJOINT regions must be supported. The "same-direction dual walks with half-cycle scheduling" argument is INVALID for the checkpoint scheme.
5. **`walk_in_progress[tid]`** (or two flags) must be declared — this remains a critical issue.
6. **O3_Control_Spec §3.4** must be updated to the forward replay model.

With these revisions, the spec will be suitable as the basis for a PyMTL3 CL implementation of the ROB using the Pure Pending-Process Pattern with checkpoint-based recovery.
