# Commit Block Specification

## 1. Block Overview

The Commit block is the final pipeline stage of the O3 CPU, positioned after
IEW. It is responsible for retiring instructions in program order from the ROB
head, maintaining precise exception state, updating architectural register
mappings, reclaiming physical registers, and initiating pipeline squashes for
traps, interrupts, and IEW-originated exceptions (branch mispredicts, memory
ordering violations).

| Property | Description |
|----------|-------------|
| **Pipeline position** | 6th stage (BAC → Fetch → Decode → Rename → IEW → **Commit**) |
| **Primary function** | In-order retirement, precise exceptions, architectural state commit |
| **Commit bandwidth** | Up to `commitWidth` instructions per cycle |
| **SMT support** | Thread arbitration via configurable `CommitPolicy` (RoundRobin / OldestReady) |

```
                  iew_to_commit                backward_control
  IEW  ---------> (squash only) ---------> Commit ---------> All Earlier Stages
                                                |
                  +------------------+    +-----+-----+    +---------------+
                  | ROB Head Read    |--->| commitHead |    | RenameMap     |
                  +------------------+    | (per inst) |    | setEntry()    |
                                          +-----+------+    +---------------+
                                                |
              +---------+---------+------+------+------+---------+
              |         |         |      |      |      |         |
         RenameMap  FreeList   ROB   MiscRegs  Store   Squash   emptyROB
         setEntry   addReg  retireHead  update  signal  logic   check
```

### 1.1 Relationship to Top-Level Spec

This block spec is derived from the top-level architecture specification
([HW_Friendly_O3_Architecture_Spec.md](file:///home/cp/gem5/src/cpu/pyo3/docs/HW_Friendly_O3_Architecture_Spec.md))
and the gem5 C++ implementation
([commit.hh](file:///home/cp/gem5/src/cpu/o3/commit.hh),
[commit.cc](file:///home/cp/gem5/src/cpu/o3/commit.cc)).
Section numbers below (e.g., "Section 3.3.12") refer to the top-level spec.

---

## 2. Detailed Functionality

### 2.1 ROB Head Reading

Each cycle, Commit reads the head instruction of each active thread from the
ROB via the `Commit ↔ ROB` interface (Section 3.3.12). The read is
combinational: `rob_read_head_req` is asserted for the selected thread, and
the ROB responds with `rob_head_inst`, `rob_head_ready`, and `rob_head_valid`
in the same cycle.

- `rob_head_valid` — the ROB is not empty for the queried thread.
- `rob_head_ready` — the head instruction has executed and is eligible to
  commit (`isHeadReady(tid)` maps to [rob.hh:160](file:///home/cp/gem5/src/cpu/o3/rob.hh#L160)).

gem5 source reference: `rob->readHeadInst(tid)` at
[commit.cc:944](file:///home/cp/gem5/src/cpu/o3/commit.cc#L944),
`rob->isHeadReady(tid)` at
[commit.cc:941](file:///home/cp/gem5/src/cpu/o3/commit.cc#L941).

### 2.2 Commit Eligibility Checking

Before an instruction can be committed, two conditions are checked:

1. **`canCommit`** — the instruction's ROB entry is not squashed and the
   instruction has executed (or was marked commit-ready at dispatch for
   non-speculative ops). This maps to `head_inst->isSquashed()` being false
   and `head_inst->readyToCommit()` being true.

2. **`isHeadReady`** — the ROB head is valid and the instruction is ready.
   In gem5, `rob->isHeadReady(tid)` checks that the ROB is not empty and the
   head instruction has `canCommit` set.

If the head instruction is squashed, it is retired silently (removed from the
ROB without architectural effect) at
[commit.cc:956-968](file:///home/cp/gem5/src/cpu/o3/commit.cc#L956-L968).

### 2.3 Instruction Commit Flow

For each committed instruction (`commitHead` at
[commit.cc:1110-1292](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1110-L1292)):

#### 2.3.1 Non-Speculative Instruction Handling

If the head instruction has not yet executed (`!head_inst->isExecuted()`), it
must be one of: non-speculative (any op class — `isNonSpeculative()` covers
both memory and non-memory ops), store conditional, read barrier, write
barrier, atomic, or strictly-ordered load
([commit.cc:1122-1125](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1122-L1125)). Commit signals the IEW stage to
schedule this instruction for execution:

- `bc_non_spec_seqnum[tid]` is set to the instruction's seqNum.
- `head_inst->clearCanCommit()` is called to prevent re-attempting commit
  until the instruction executes.
- For strictly-ordered loads, `bc_strictly_ordered[tid]` and
  `bc_strictly_ordered_load[tid]` are also set.
- The function returns `false` — no instruction is committed this cycle.

**Two-condition guard** (Section 3.2.1): The non-speculative trigger is only
asserted when **(a)** no instructions have been committed yet this cycle
(`inst_num == 0`) and **(b)** there are no stores pending writeback
(`!iewStage->hasStoresToWB(tid)`). Both conditions must hold:
- Condition (a) prevents live-lock (the non-speculative instruction itself is
  not committed — it is scheduled for execution and `commitHead` returns false).
- Condition (b) ensures memory ordering correctness — non-speculative
  instructions must not be scheduled until all prior stores have completed
  writeback to the D-cache.

gem5 source: [commit.cc:1133](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1133).

#### 2.3.2 Fault Handling

If the instruction carries a fault (`head_inst->getFault() != NoFault`):

1. **Guard**: Fault processing requires the same two-condition check as
   non-speculative instructions — `!iewStage->hasStoresToWB(tid)` and
   `inst_num == 0`. If stores are still pending, the function returns `false`.

2. **Trap execution**: `cpu->trap(inst_fault, tid, ...)` is called to update
   the ISA state.

3. **Trap event generation**: `generateTrapEvent(tid, inst_fault)` schedules a
   trap squash event with latency `trapLatency` (or `syscallRetryLatency` for
   `SyscallRetryFault`). Sets `trapInFlight[tid] = true` and
   `thread[tid]->trapPending = true`.

4. **State transition**: `commitStatus[tid]` transitions to `TrapPending`.

5. **Return**: `commitHead` returns `false` — no architectural commit occurs.

gem5 source: [commit.cc:1160-1247](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1160-L1247).

#### 2.3.3 Normal Commit

For a successfully executed, fault-free instruction. Steps 1–4 execute inside
`commitHead()` ([commit.cc:1110-1292](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1110-L1292));
steps 5–8 execute in `commitInsts()` after `commitHead()` returns `true`
([commit.cc:1013-1043](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1013-L1043)):

1. **RenameMap update**: For each destination register `i` (0 to
   `numDestRegs()`), call `renameMap[tid]->setEntry(flattenedDestIdx(i),
   renamedDestIdx(i))` — updates the committed architectural rename map.
   Hardware must support up to `MaxDestRegs` setEntry operations per cycle.

   gem5 source: [commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265).

2. **FreeList reclamation**: The instruction's `prevPhysReg` (the old physical
   register mapping that is now superseded by the committed mapping) is freed
   to the FreeList via `cmt_fl_free_req_valid` / `cmt_fl_free_phys_reg`
   signals. This is the commit-time reclamation path (immediate) — see
   Section 3.3.14.

3. **ROB retire**: `rob->retireHead(tid)` removes the head entry from the ROB.

   gem5 source: [commit.cc:1274](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1274).

4. **Store commit signaling**: If the instruction is a store or atomic,
   `committedStores[tid]` is set to `true` (cleared at the start of each tick).

   gem5 source: [commit.cc:1287-1288](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1287-L1288).

5. **`doneSeqNum` broadcast**: `toIEW->commitInfo[tid].doneSeqNum` is set to
   the instruction's seqNum. This is broadcast on the backward bus as
   `bc_done_seqnum[tid]`.

   gem5 source: [commit.cc:1013](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1013).

6. **Misc register update**: `head_inst->updateMiscRegs()` writes misc
   (control) register values to the `ThreadContext` CSR file.

   gem5 source: [commit.cc:1025](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1025).

7. **PC advance**: `head_inst->staticInst->advancePC(*pc[tid])` updates the
   per-thread commit PC.

   gem5 source: [commit.cc:1035](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1035).

8. **squashAfter check**: If the instruction has `isSquashAfter()` flag,
   `squashAfter(tid, head_inst)` is called — see Section 2.6.

   gem5 source: [commit.cc:1042-1043](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1042-L1043).

### 2.4 Squash Initiation

Commit initiates squashes from three sources, processed in priority order at
the start of `commit()` (before `commitInsts()`):

#### 2.4.1 Trap Squash

When `trapSquash[tid]` is set (by `processTrapEvent`, fired `trapLatency`
cycles after `generateTrapEvent`):

1. `squashAll(tid)` is called — squashes all in-flight instructions.
2. `trapPending` and `trapInFlight` are cleared.
3. `commitStatus[tid]` transitions to `ROBSquashing`.

gem5 source: `squashFromTrap()` at
[commit.cc:537-553](file:///home/cp/gem5/src/cpu/o3/commit.cc#L537-L553).

#### 2.4.2 TC (ThreadContext) Squash

When `tcSquash[tid]` is set (by `generateTCEvent`):

1. `squashAll(tid)` is called.
2. `commitStatus[tid]` transitions to `ROBSquashing`.

gem5 source: `squashFromTC()` at
[commit.cc:555-569](file:///home/cp/gem5/src/cpu/o3/commit.cc#L555-L569).

#### 2.4.3 IEW-Originated Squash (Branch Mispredict / Memory Violation)

When `fromIEW->squash[tid]` is asserted on the `iew_to_commit` forward bus
(Section 3.1.7):

**Guard conditions:**
- `commitStatus[tid] != TrapPending` — trap squashes have higher priority.
- `fromIEW->squashedSeqNum[tid] <= youngestSeqNum[tid]` — the squashing
  instruction must be older than or equal to the youngest valid instruction
  in the ROB, preventing younger squashes from overriding older ones.

gem5 source: [commit.cc:786-788](file:///home/cp/gem5/src/cpu/o3/commit.cc#L786-L788).

**Squash processing:**
1. `squashed_inst = fromIEW->squashedSeqNum[tid]`.
2. If `fromIEW->includeSquashInst[tid]`, decrement `squashed_inst` by 1
   (include the squashing instruction in the squash).
3. `youngestSeqNum[tid] = squashed_inst`.
4. `rob->squash(squashed_inst, tid)` — removes all younger entries.
5. `doneSeqNum`, `squash`, `robSquashing` signals are set on the backward bus.
6. `toIEW->commitInfo[tid].squashInst` is set to the instruction found at
   `rob->findInst(tid, squashed_inst)` — **unconditional**, set for both
   branch mispredicts and memory violations
   ([commit.cc:835-836](file:///home/cp/gem5/src/cpu/o3/commit.cc#L835-L836)).
7. For **branch mispredicts** (`fromIEW->mispredictInst[tid] != null`):
   - `toIEW->commitInfo[tid].mispredictInst` is set (carries branch info to
     BAC for predictor update — see `bc_mispredict_inst` on backward bus).
   - `toIEW->commitInfo[tid].branchTaken` is set.
   - If unconditional control, `branchTaken` is forced to `true`.
   - `stats.branchMispredicts++`.
8. `toIEW->commitInfo[tid].pc` is set to `fromIEW->pc[tid]` (corrected PC).
9. `commitStatus[tid]` transitions to `ROBSquashing`.

gem5 source: [commit.cc:786-845](file:///home/cp/gem5/src/cpu/o3/commit.cc#L786-L845).

#### 2.4.4 squashAll

The `squashAll(tid)` helper performs the common squash operations:

1. Determines `squashed_inst`: if ROB is empty, uses `lastCommitedSeqNum[tid]`;
   otherwise `rob->readHeadInst(tid)->seqNum - 1`.
2. Sets `youngestSeqNum[tid] = lastCommitedSeqNum[tid]`.
3. Calls `rob->squash(squashed_inst, tid)`.
4. Sets `doneSeqNum`, `squash = true`, `robSquashing = true` on backward bus.
5. Clears `mispredictInst` and `squashInst` (set by caller if needed).
6. Sets `pc` to the current commit PC.

gem5 source: [commit.cc:503-535](file:///home/cp/gem5/src/cpu/o3/commit.cc#L503-L535).

### 2.5 Store Commit Signaling

The `committedStores[tid]` flag is a per-thread register:
- **Set** when a store or atomic instruction commits
  ([commit.cc:1287-1288](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1287-L1288)).
- **Cleared** at the start of each tick
  ([commit.cc:613](file:///home/cp/gem5/src/cpu/o3/commit.cc#L613)).

This flag participates in the `emptyROB` four-way conjunction (Section 2.7)
to prevent a race where the ROB empties on the same cycle a store commits.

### 2.6 squashAfter Two-Phase Deferred Squash

Certain events (squashAfter flag, drain pending, quiesce live-lock avoidance)
require squashing younger instructions while still committing the current
instruction. Since Commit cannot commit and squash in the same cycle, a
two-phase mechanism is used:

**Phase 1 (Cycle N) — Detection and deferral:**
During `commitInsts()`, when a squash-triggering event is detected:
- `isSquashAfter()` flag ([commit.cc:1042-1043](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1042))
- Drain pending ([commit.cc:1052](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1052))
- Quiesce live-lock avoidance ([commit.cc:1092](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1092))

`squashAfter(tid, head_inst)` is called:
1. `commitStatus[tid] = SquashAfterPending`.
2. `squashAfterInst[tid] = head_inst` — buffered for Phase 2.

No squash occurs in this cycle. The instruction has already committed.

gem5 source: [commit.cc:589-597](file:///home/cp/gem5/src/cpu/o3/commit.cc#L589-L597).

**Phase 2 (Cycle N+1) — Squash execution:**
At the start of the next cycle's `commit()`, before `commitInsts()`:
1. `SquashAfterPending` status is detected at
   [commit.cc:776-780](file:///home/cp/gem5/src/cpu/o3/commit.cc#L776).
2. `squashFromSquashAfter(tid)` is called:
   - Calls `squashAll(tid)`.
   - Sets `toIEW->commitInfo[tid].squashInst = squashAfterInst[tid]`
     (for frontend re-steer).
   - Clears `squashAfterInst[tid] = NULL`.
   - `commitStatus[tid] = ROBSquashing`.

gem5 source: [commit.cc:571-586](file:///home/cp/gem5/src/cpu/o3/commit.cc#L571-L586).

### 2.7 emptyROB Four-Way Conjunction

The `emptyROB` signal on the backward bus (`bc_rob_empty[tid]`) is a four-way
conjunction that prevents premature pipeline drain. It is asserted **only**
when all four conditions hold:

1. **`checkEmptyROB[tid]`** — gating flag that prevents stale signals.
2. **`rob->isEmpty(tid)`** — the ROB has no entries.
3. **`!iewStage->hasStoresToWB(tid)`** — no stores pending writeback.
4. **`!committedStores[tid]`** — no stores committed this cycle.

**`checkEmptyROB` gating logic:**
- **Set** to `true` when `changedROBNumEntries[tid]` is `true` AND
  `rob->isEmpty(tid)` at that point
  ([commit.cc:868-875](file:///home/cp/gem5/src/cpu/o3/commit.cc#L868-L875)).
- **Cleared** after the empty condition is evaluated
  ([commit.cc:888](file:///home/cp/gem5/src/cpu/o3/commit.cc#L888)).

This ensures `emptyROB` is only asserted on the cycle when a ROB entry change
actually happens (commit or squash) and the ROB is empty at that point — not
held high indefinitely once the ROB becomes empty.

The `committedStores[tid]` guard (condition 4) prevents a race where the ROB
empties on the same cycle a store commits — without this guard, the `emptyROB`
signal could fire before the store writeback is initiated.

gem5 source: [commit.cc:886-893](file:///home/cp/gem5/src/cpu/o3/commit.cc#L886-L893).

### 2.8 Commit Policy (SMT Arbitration)

In multi-threaded mode (`numThreads > 1`), Commit uses a configurable policy
to select which thread commits each cycle:

| Policy | Description | gem5 Source |
|--------|-------------|-------------|
| **RoundRobin** | Rotates thread priority after each successful commit | `roundRobin()` at [commit.cc:1473-1498](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1473-L1498) |
| **OldestReady** | Picks the thread whose head ROB entry has the smallest seqNum | `oldestReady()` at [commit.cc:1500-1534](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1500-L1534) |

**Thread eligibility**: A thread can commit only if its status is `Running`,
`Idle`, or `FetchTrapPending` and its ROB head is ready.

**Exiting thread priority**: Threads that are exiting (`cpu->isThreadExiting`)
are given highest priority to ensure all their instructions retire before
thread removal ([commit.cc:1437-1447](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1437-L1447)).

### 2.9 freeingInProgress Drain Logic

When a squash occurs, squashed instructions' newly-allocated physical registers
(`newPhysReg`) are placed into a per-thread `freeingInProgress` buffer by
Rename during the ROB walk (Section 3.3.14). Commit is responsible for draining
this buffer to the FreeList once the squash is confirmed complete.

**Drain condition:** `!squash_in_progress[tid]` (the ROB walk for squash
recovery has completed, and all younger instructions have been removed from
IEW).

**Drain rate:** Up to `MaxDestRegs` entries per cycle (one commit's worth of
reclamation per cycle) via `cmt_fl_free_req_valid` / `cmt_fl_free_phys_reg`
signals.

**Buffer depth:** Worst case `ROBSize × MaxDestRegs` entries per thread.
In practice, `ROBSize × 2` is sufficient for most ISAs.

### 2.10 Interrupt Handling

In full-system mode, Commit checks for pending interrupts via
`propagateInterrupt()` at the start of each `commit()` call:

1. `interrupt = cpu->getInterrupts()` — polls the interrupt controller.
2. If an interrupt is pending, `toIEW->commitInfo[0].interruptPending = true`
   is set (becomes `bc_interrupt_pending[0]` on backward bus).

**Interrupt processing** (`handleInterrupt()` at
[commit.cc:669-719](file:///home/cp/gem5/src/cpu/o3/commit.cc#L669-L719)):
- Requires `canHandleInterrupts == true` (no delayed-commit microops in flight)
  and `cpu->instList.empty()` (all instructions retired).
- Calls `cpu->processInterrupts(cpu->getInterrupts())`.
- Sets `commitStatus[0] = TrapPending`.
- Generates a trap squash event via `generateTrapEvent(0, interrupt)`.
- Sets `bc_clear_interrupt[0]` to acknowledge interrupt handling.

**Live-lock avoidance**: If an interrupt was previously pending but was cleared
by a masking change, `avoidQuiesceLiveLock` is set. On the next interrupt
enable + pending condition, a `squashAfter` is forced to ensure the interrupt
is handled ([commit.cc:1090-1092](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1090-L1092)).

---

## 3. Interfaces

### 3.1 IEW → Commit Forward Bus: `iew_to_commit`

Replaces gem5 `TimeBuffer<IEWStruct>`. Signal prefix: `ic_`.
Carries **only squash signals** — instruction completion is via WB→ROB direct
update (Section 3.2.1 of top-level spec).

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `ic_squash[MaxThreads]` | MaxThreads | IEW → Commit | Registered (1 cycle) | Squash request valid flag | `IEWStruct.squash` at [comm.hh](file:///home/cp/gem5/src/cpu/o3/comm.hh) |
| `ic_mispredict_inst[MaxThreads]` | BranchInfoWidth | IEW → Commit | Registered (1 cycle) | Branch mispredict discriminator. Non-null = branch mispredict; null = memory violation | `IEWStruct.mispredictInst` |
| `ic_next_pc[MaxThreads]` | PCStateWidth | IEW → Commit | Registered (1 cycle) | Corrected PC state after mispredict | `IEWStruct.pc` |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | IEW → Commit | Registered (1 cycle) | Squash all younger than this seqNum | `IEWStruct.squashedSeqNum` |
| `ic_include_squash_inst[MaxThreads]` | MaxThreads | IEW → Commit | Registered (1 cycle) | Include squash-causing instruction in squash | `IEWStruct.includeSquashInst` |
| `ic_branch_taken[MaxThreads]` | MaxThreads | IEW → Commit | Registered (1 cycle) | Actual branch direction. Only valid for branch mispredict squash. | `IEWStruct.branchTaken` |

### 3.2 Commit ↔ ROB Interface

Section 3.3.12 of the top-level spec.

#### 3.2.1 Commit → ROB (request)

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `rob_read_head_req` | 1 | Commit → ROB | Combinational | Read head instruction | `rob->readHeadInst(tid)` at [rob.hh:129](file:///home/cp/gem5/src/cpu/o3/rob.hh#L129) |
| `rob_read_head_thread` | ThreadIdWidth | Commit → ROB | Combinational | Thread ID for head read | — |
| `rob_retire_req` | 1 | Commit → ROB | Combinational | Retire head instruction | `rob->retireHead(tid)` at [rob.hh:154](file:///home/cp/gem5/src/cpu/o3/rob.hh#L154) |
| `rob_retire_thread` | ThreadIdWidth | Commit → ROB | Combinational | Thread ID for retire | — |
| `rob_squash_req` | 1 | Commit → ROB | Combinational | Squash request | `rob->squash(seqNum, tid)` |
| `rob_squash_seqnum` | SeqNumWidth | Commit → ROB | Combinational | Squash all younger than this | — |
| `rob_squash_thread` | ThreadIdWidth | Commit → ROB | Combinational | Thread ID for squash | — |
| `rob_find_req` | 1 | Commit → ROB | Combinational | Find instruction by seqNum | `rob->findInst(tid, seqNum)` at [commit.cc:836](file:///home/cp/gem5/src/cpu/o3/commit.cc#L836) |
| `rob_find_thread` | ThreadIdWidth | Commit → ROB | Combinational | Thread ID for find | — |
| `rob_find_seqnum` | SeqNumWidth | Commit → ROB | Combinational | Sequence number to find | — |

#### 3.2.2 ROB → Commit (response)

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `rob_head_inst` | DynInstWidth | ROB → Commit | Combinational | Head instruction data | `rob->readHeadInst(tid)` |
| `rob_head_ready` | 1 | ROB → Commit | Combinational | Head instruction ready to commit | `rob->isHeadReady(tid)` at [rob.hh:160](file:///home/cp/gem5/src/cpu/o3/rob.hh#L160) |
| `rob_head_valid` | 1 | ROB → Commit | Combinational | Head instruction exists (ROB not empty) | `!rob->isEmpty(tid)` |
| `rob_retire_ack` | 1 | ROB → Commit | Combinational | Retire acknowledged | — |
| `rob_squash_ack` | 1 | ROB → Commit | Combinational | Squash completed | — |
| `rob_find_inst` | DynInstWidth | ROB → Commit | Combinational | Found instruction | — |
| `rob_can_commit` | 1 | ROB → Commit | Combinational | Some head is committable | — |
| `rob_free_entries` | log2(ROBSize+1) | ROB → Commit | Combinational | Free ROB entries (per thread) | `rob->numFreeEntries(tid)` |

### 3.3 Commit ↔ RenameMap Interface

Section 3.3.13 of the top-level spec.

#### 3.3.1 Commit → RenameMap (update committed mapping)

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `cmt_map_set_req_valid` | 1 | Commit → RenameMap | Combinational | Set committed mapping | `renameMap[tid]->setEntry()` at [rename_map.hh:135](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L135) |
| `cmt_map_arch_reg` | RegIdWidth | Commit → RenameMap | Combinational | Architectural register (flattened index) | `flattenedDestIdx(i)` |
| `cmt_map_phys_reg` | PhysRegIdWidth | Commit → RenameMap | Combinational | Physical register (committed mapping) | `renamedDestIdx(i)` |

#### 3.3.2 RenameMap → Commit (response)

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `cmt_map_set_ack` | 1 | RenameMap → Commit | Combinational | Set mapping acknowledged | — |

**Granularity:** Up to `MaxDestRegs` setEntry operations per cycle, one per
destination register of the committing instruction. The loop at
[commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265)
iterates over all destination registers.

### 3.4 Commit ↔ FreeList Interface

Section 3.3.14 of the top-level spec.

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `cmt_fl_free_req_valid` | 1 | Commit → FreeList | Combinational | Free a physical register | `freeList->addReg(prevPhysReg)` via `removeFromHistory()` at [rename.cc:1030](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1030) |
| `cmt_fl_free_phys_reg` | PhysRegIdWidth | Commit → FreeList | Combinational | Physical register to reclaim | — |

**Two reclamation paths:**
1. **Commit-time (immediate):** `prevPhysReg` freed when instruction commits.
2. **Squash-time (delayed via `freeingInProgress`):** `newPhysReg` buffered
   during ROB walk, drained when squash completes — see Section 2.9.

### 3.5 Backward Control Bus Signals Produced by Commit

Commit writes to the backward bus via `toIEW->commitInfo[tid]` in gem5.
These signals are combinational (same-cycle) on the backward bus — see
Section 4 for timing rationale.

#### 3.5.1 Fetch/BAC Section

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_commit_pc[MaxThreads]` | PCStateWidth | Commit → Fetch/BAC | Combinational | Corrected next PC after mispredict/squash | `CommitComm.pc` at [commit.cc:534,844](file:///home/cp/gem5/src/cpu/o3/commit.cc#L534) |
| `bc_mispredict_inst[MaxThreads]` | BranchInfoWidth | Commit → Fetch/BAC | Combinational | Mispredicting branch instruction (non-null = branch mispredict; mispredicting instruction **excluded** from squash). Only branch-specific fields needed — narrower than `DynInstWidth`. | `CommitComm.mispredictInst` at [commit.cc:831-832](file:///home/cp/gem5/src/cpu/o3/commit.cc#L831-L832) |
| `bc_squash_inst[MaxThreads]` | SquashInfoWidth | Commit → Fetch/BAC | Combinational | Instruction for frontend re-steer after squash. Set to `rob->findInst(tid, squashed_inst)` for **all IEW-originated squashes** (both branch mispredicts and memory violations — [commit.cc:835-836](file:///home/cp/gem5/src/cpu/o3/commit.cc#L835-L836)), to `squashAfterInst[tid]` for squashAfter squashes ([commit.cc:581](file:///home/cp/gem5/src/cpu/o3/commit.cc#L581)), and to `NULL` for trap/TC squashes ([commit.cc:532](file:///home/cp/gem5/src/cpu/o3/commit.cc#L532)). For branch mispredicts, `bc_mispredict_inst` carries the branch info; `bc_squash_inst` is still written but redundant. Only minimal identification fields needed. | `CommitComm.squashInst` at [commit.cc:532,581,835-836](file:///home/cp/gem5/src/cpu/o3/commit.cc#L835-L836) |
| `bc_done_seqnum[MaxThreads]` | SeqNumWidth | Commit → Fetch/BAC, IEW | Combinational | Latest retired/squashed seqNum. Consumed by Fetch (BAC for BPU training) and IEW. | `CommitComm.doneSeqNum` at [commit.cc:521,823,1013](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1013) |
| `bc_branch_taken[MaxThreads]` | MaxThreads | Commit → Fetch/BAC | Combinational | Branch actually taken. Only meaningful with branch mispredict squash. | `CommitComm.branchTaken` at [commit.cc:833-834](file:///home/cp/gem5/src/cpu/o3/commit.cc#L833-L834) |
| `bc_interrupt_pending[MaxThreads]` | MaxThreads | Commit → Fetch/BAC | Combinational | Interrupt is pending | `CommitComm.interruptPending` at [commit.cc:742](file:///home/cp/gem5/src/cpu/o3/commit.cc#L742) |
| `bc_clear_interrupt[MaxThreads]` | MaxThreads | Commit → Fetch/BAC | Combinational | Clear pending interrupt | `CommitComm.clearInterrupt` at [commit.cc:675,689](file:///home/cp/gem5/src/cpu/o3/commit.cc#L689) |
| `bc_trap_pending[MaxThreads]` | MaxThreads | Commit → Fetch/BAC | Combinational | Trap is pending | `CommitComm.trapPending` at [commit.cc:490,547](file:///home/cp/gem5/src/cpu/o3/commit.cc#L490) |

#### 3.5.2 Decode Section

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_decode_squash[MaxThreads]` | MaxThreads | Commit → Decode | Combinational | Squash signal for Decode | `CommitComm.squash` (*D) |

#### 3.5.3 Rename Section

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_rename_squash[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | Squash signal for Rename | `CommitComm.squash` (*R) |
| `bc_rename_commit_seqnum[MaxThreads]` | SeqNumWidth | Commit → Rename | Combinational | SeqNum of last committed instruction — Rename uses for `removeFromHistory()`. Only valid when `bc_rename_squash` is **not** asserted. | `CommitComm.doneSeqNum` (*R) at [rename.cc:462](file:///home/cp/gem5/src/cpu/o3/rename.cc#L462) |
| `bc_rename_squash_seqnum[MaxThreads]` | SeqNumWidth | Commit → Rename | Combinational | Squash point seqNum for rollback. Only valid when `bc_rename_squash` **is** asserted. | `CommitComm.doneSeqNum` (*R) at [rename.cc:1363](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1363) |
| `bc_rename_rob_squashing[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB is in squash mode | `CommitComm.robSquashing` (*R) |
| `bc_free_rob_entries[MaxThreads]` | log2(ROBSize+1) | Commit → Rename | Combinational | Available ROB entries | `CommitComm.freeROBEntries` at [commit.cc:295,870,891](file:///home/cp/gem5/src/cpu/o3/commit.cc#L870) |
| `bc_rob_empty[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB is empty (four-way conjunction — see Section 2.7) | `CommitComm.emptyROB` at [commit.cc:890](file:///home/cp/gem5/src/cpu/o3/commit.cc#L890) |
| `bc_used_rob[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB entries consumed this cycle | `CommitComm.usedROB` at [commit.cc:294,869](file:///home/cp/gem5/src/cpu/o3/commit.cc#L869) |

#### 3.5.4 IEW Section

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_iew_squash[MaxThreads]` | MaxThreads | Commit → IEW | Combinational | Squash signal for IEW | `CommitComm.squash` (*I) |
| `bc_iew_rob_squashing[MaxThreads]` | MaxThreads | Commit → IEW | Combinational | ROB is in squash mode | `CommitComm.robSquashing` (*I) |
| `bc_non_spec_seqnum[MaxThreads]` | SeqNumWidth | Commit → IEW | Combinational | Non-speculative instruction seqNum. Triggers scheduling of non-spec instructions held in IQ. Two-condition guard: no-commits-yet AND no-stores-pending-WB. | `CommitComm.nonSpecSeqNum` at [commit.cc:1141](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1141) |
| `bc_strictly_ordered_load[MaxThreads]` | StrictOrderedLoadWidth | Commit → IEW | Combinational | Strictly ordered load to replay | `CommitComm.strictlyOrderedLoad` at [commit.cc:1152](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1152) |
| `bc_strictly_ordered[MaxThreads]` | MaxThreads | Commit → IEW | Combinational | Strictly ordered flag | `CommitComm.strictlyOrdered` at [commit.cc:1151](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1151) |
| `bc_serialize_after_active[MaxThreads]` | MaxThreads | Commit → IQ | Combinational | A `SerializeAfter` instruction is in-flight but not yet committed. IQ holds younger instructions until deasserted. | New signal, no gem5 equivalent (see Section 6) |

### 3.6 Cross-Stage Input from IEW: `bc_iew_has_stores_to_wb`

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_iew_has_stores_to_wb[MaxThreads]` | MaxThreads | IEW → Commit | Combinational (dedicated wire) | IEW/LSQ has stores pending writeback. Used in `emptyROB` four-way conjunction and `bc_non_spec_seqnum` guard. Must be a dedicated IEW→Commit wire, not on shared backward bus. | `iewStage->hasStoresToWB(tid)` at [commit.cc:887,1133,1189](file:///home/cp/gem5/src/cpu/o3/commit.cc#L887) — cross-stage pointer call |

### 3.7 SMT Arbitration Signals

Section 6.3 of the top-level spec.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_thread_select[MaxThreads]` | MaxThreads | Commit (internal) | Combinational | One-hot thread selection for commit this cycle |
| `cmt_thread_ready[MaxThreads]` | MaxThreads | Commit (internal) | Combinational | Per-thread ROB head is ready to commit |
| `cmt_thread_rob_empty[MaxThreads]` | MaxThreads | Commit (internal) | Combinational | Per-thread ROB is empty |

---

## 4. Timing

### 4.1 Per-Cycle Commit Behavior

Commit processes up to `commitWidth` instructions per cycle. The per-cycle
sequence:

1. **Squash check** (combinational): Check `trapSquash`, `tcSquash`,
   `SquashAfterPending`, and `fromIEW->squash` for all active threads.
2. **ROB squash continue** (registered): For threads in `ROBSquashing` state,
   call `rob->doSquash(tid)` and broadcast `robSquashing`.
3. **getInsts** (superseded in this spec — see Section 3.1.6): In gem5, reads
   renamed instructions from `renameQueue` and inserts into ROB. In this spec,
   Rename inserts directly into ROB.
4. **commitInsts** (combinational): Loop up to `commitWidth` times:
   - Select thread via SMT policy.
   - Read ROB head (combinational).
   - Attempt `commitHead` for each instruction.
5. **markCompletedInsts** (superseded in this spec): In gem5, reads from
   `iewQueue` and calls `setCanCommit()`. In this spec, WB→ROB direct update
   handles completion.
6. **Broadcast** (combinational): Update backward bus signals
   (`freeROBEntries`, `emptyROB`, `usedROB`, `doneSeqNum`, squash signals).

### 4.2 Squash Latency Analysis

| Squash Source | Path | Total Latency |
|---------------|------|---------------|
| **IEW branch mispredict** | IEW write (1 cycle forward register) → Commit reads → backward bus (combinational in this spec) | **1 cycle** |
| **IEW memory violation** | Same as above | **1 cycle** |
| **Commit trap** | `generateTrapEvent()` schedules event at `trapLatency` cycles → `processTrapEvent()` sets `trapSquash` → squash in next `commit()` | **trapLatency + 1 cycles** |
| **squashAfter** | Phase 1: detect + store (cycle N) → Phase 2: squash (cycle N+1) | **2 cycles** |

> **gem5 vs. this spec:** In gem5, the backward bus is also registered (one
> cycle via `TimeBuffer`), so IEW→Fetch squash latency is **two cycles**. This
> spec recommends combinational backward bus signals, reducing to **one cycle**.

### 4.3 Store Writeback Timing Interaction

- `committedStores[tid]` is set in the same cycle a store commits and cleared
  at the start of the next tick. This prevents `emptyROB` from firing on the
  commit cycle.
- `iewStage->hasStoresToWB(tid)` is a real-time status signal from the LSQ.
  It remains asserted until the store data is written to the D-cache.
- The `bc_non_spec_seqnum` guard requires `!hasStoresToWB(tid)` — non-speculative
  instructions cannot be scheduled until all prior stores complete.

### 4.4 freeList Drain Timing

When `!squash_in_progress[tid]`:
- Drain up to `MaxDestRegs` entries per cycle from `freeingInProgress` buffer.
- Each drain issues one `cmt_fl_free_req_valid` / `cmt_fl_free_phys_reg` pair.
- For a full ROB squash with average 2 dest regs/inst: drain completes in
  approximately `ROBSize` cycles.

---

## 5. State Machines

### 5.1 Per-Thread Commit Status

```
                      +------------------+
                      |                  |
    +------------+    |                  |    +------------+
    |            |    |   +----------+   |    |            |
    |  Running   |<---+-->|  Idle    |<--+--->| ROBSquashing|
    |            |        |          |        |            |
    +-----+------+        +----+-----+        +-----+------+
          |                    |                     ^
          |                    v                     |
          |              +-----------+               |
          +------------->|  Trap     |---------------+
          |              |  Pending  |  (trap squash calls squashAll,
          |              +-----------+   sets ROBSquashing)
          |
          |        +---------------------+
          +------->| SquashAfterPending  |
                   |                     |  (Phase 1 of squashAfter)
                   +----------+----------+
                              |
                              v
                        (Phase 2: squashFromSquashAfter
                         calls squashAll, sets ROBSquashing)

                   +---------------------+
                   | FetchTrapPending    | (exiting threads only)
                   +---------------------+
```

#### State Descriptions

| State | Description | gem5 Source |
|-------|-------------|-------------|
| **Running** | Normal operation. Commit attempts to retire instructions each cycle. | `Running` at [commit.hh:106](file:///home/cp/gem5/src/cpu/o3/commit.hh#L106) |
| **Idle** | Initial/reset state. Transitions to `Running` when an ROB squash completes. The commit loop breaks when ROB head is not ready without changing `commitStatus` — the `Idle`/`Running` distinction is primarily used for statistics tracking. | `Idle` at [commit.hh:107](file:///home/cp/gem5/src/cpu/o3/commit.hh#L107) |
| **ROBSquashing** | ROB is actively squashing younger instructions. No commits allowed. Transitions to Running when `rob->isDoneSquashing(tid)` returns true. During this state, `rob->doSquash(tid)` is called each cycle and `robSquashing` is broadcast. | `ROBSquashing` at [commit.cc:615-626](file:///home/cp/gem5/src/cpu/o3/commit.cc#L615-L626) |
| **TrapPending** | A trap is being processed. The pipeline is squashed. Commit waits for the trap event to fire (after `trapLatency` cycles). Transitions back via `processTrapEvent()` which sets `trapSquash`. | `TrapPending` at [commit.hh:109](file:///home/cp/gem5/src/cpu/o3/commit.hh#L109) |
| **FetchTrapPending** | Similar to TrapPending but for fetch-originated traps. Used for exiting threads. | `FetchTrapPending` at [commit.hh:110](file:///home/cp/gem5/src/cpu/o3/commit.hh#L110) |
| **SquashAfterPending** | Phase 1 of squashAfter. The squash-triggering instruction has committed but younger instructions have not been squashed yet. Transitions to `ROBSquashing` on the next cycle when `squashFromSquashAfter()` is called. | `SquashAfterPending` at [commit.hh:111](file:///home/cp/gem5/src/cpu/o3/commit.hh#L111) |

#### Transition Rules

| From | To | Condition |
|------|----|-----------|
| Idle → Running | ROB squash completes (`rob->isDoneSquashing(tid)` returns true in `tick()` — [commit.cc:617-618](file:///home/cp/gem5/src/cpu/o3/commit.cc#L617-L618)) |
| Running → ROBSquashing | IEW squash (`fromIEW->squash[tid]`), trap squash, TC squash, or squashFromSquashAfter |
| Running → TrapPending | Fault handled on committing instruction |
| Running → SquashAfterPending | `squashAfter()` called during `commitInsts()` |
| SquashAfterPending → ROBSquashing | Phase 2 executes at start of next cycle |
| ROBSquashing → Running | `rob->isDoneSquashing(tid)` returns true |
| TrapPending → ROBSquashing | `processTrapEvent()` fires, setting `trapSquash[tid]` |

### 5.2 ROB Changed Entries / emptyROB Gating

```
  Cycle N: commit or squash
    |
    v
  changedROBNumEntries[tid] = true
    |
    v
  if rob->isEmpty(tid):
    checkEmptyROB[tid] = true
    |
    v
  Cycle N+1 (same cycle for combinational bus):
    |
    v
  if checkEmptyROB[tid] AND rob->isEmpty(tid) AND
     !hasStoresToWB(tid) AND !committedStores[tid]:
    |
    v
  bc_rob_empty[tid] = true
  checkEmptyROB[tid] = false    (auto-clear)
```

---

## 6. Design Parameters

| Parameter | Type | Default | Description | gem5 Source |
|-----------|------|---------|-------------|-------------|
| `commitWidth` | unsigned | 8 | Maximum instructions committed per cycle | `params.commitWidth` at [commit.cc:112](file:///home/cp/gem5/src/cpu/o3/commit.cc#L112) |
| `MaxWidth` | compile-time | 8 | Maximum pipeline width (commitWidth must not exceed this) | [limits.hh](file:///home/cp/gem5/src/cpu/o3/limits.hh) |
| `MaxThreads` | compile-time | — | Maximum thread count | [limits.hh](file:///home/cp/gem5/src/cpu/o3/limits.hh) |
| `ROBSize` | unsigned | — | ROB entries per thread (or total for Dynamic partitioning) | `params.numROBEntries` |
| `MaxDestRegs` | compile-time | — | Maximum destination registers per instruction | [limits.hh](file:///home/cp/gem5/src/cpu/o3/limits.hh) |
| `CommitPolicy` | enum | RoundRobin | SMT commit arbitration policy (RoundRobin / OldestReady) | `params.smtCommitPolicy` at [commit.cc:105](file:///home/cp/gem5/src/cpu/o3/commit.cc#L105) |
| `trapLatency` | Cycles | — | Latency from trap event generation to squash | `params.trapLatency` at [commit.cc:116](file:///home/cp/gem5/src/cpu/o3/commit.cc#L116) |
| `iewToCommitDelay` | Cycles | 1 | Forward bus pipeline latency (IEW → Commit) | `params.iewToCommitDelay` at [commit.cc:108](file:///home/cp/gem5/src/cpu/o3/commit.cc#L108) |
| `commitToIEWDelay` | Cycles | — | Backward bus pipeline latency (Commit → IEW) | `params.commitToIEWDelay` at [commit.cc:109](file:///home/cp/gem5/src/cpu/o3/commit.cc#L109) |
| `renameWidth` | unsigned | — | Rename bandwidth (for getInsts in gem5; superseded in this spec) | `params.renameWidth` at [commit.cc:111](file:///home/cp/gem5/src/cpu/o3/commit.cc#L111) |
| `renameToROBDelay` | Cycles | — | Pipeline latency for rename → ROB insertion | `params.renameToROBDelay` at [commit.cc:110](file:///home/cp/gem5/src/cpu/o3/commit.cc#L110) |
| `fetchToCommitDelay` | Cycles | — | Pipeline latency for fetch → commit (fetchQueue) | `params.commitToFetchDelay` at [commit.cc:110](file:///home/cp/gem5/src/cpu/o3/commit.cc#L110) |
| `syscallRetryLatency` | Cycles | — | Latency for SyscallRetryFault (overrides trapLatency) | `cpu->syscallRetryLatency` at [commit.cc:477](file:///home/cp/gem5/src/cpu/o3/commit.cc#L477) |
| `numThreads` | ThreadID | 1 | Number of active hardware threads | `params.numThreads` at [commit.cc:113](file:///home/cp/gem5/src/cpu/o3/commit.cc#L113) |

---

## 7. gem5 Deviations

### 7.1 Direct Commit → FreeList Freeing

**gem5 behavior:** Commit signals `doneSeqNum` to Rename via the backward bus.
Rename's `removeFromHistory()` walks its history buffer to reclaim old physical
registers back to FreeList via `freeList->addReg()`.

**This spec:** Commit directly frees registers to the FreeList via
`cmt_fl_free_req_valid` / `cmt_fl_free_phys_reg` signals. This eliminates the
Rename history buffer and the indirect reclamation path. The hardware must
ensure the old physical register is only freed after the committing
instruction's new mapping has been established in the commit rename map.

Reference: Section 3.3.14, `removeFromHistory()` at
[rename.cc:1030](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1030).

### 7.2 `bc_serialize_after_active` Signal

**gem5 behavior:** `SerializeAfter` is handled by converting it to a
`SerializeBefore` on the **next** instruction in Rename
([rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465)).
This stalls the entire pipeline in Rename via `SerializeStall`.

**This spec:** A dedicated `bc_serialize_after_active[tid]` signal from Commit
to IQ. When asserted, the IQ holds younger (non-speculative) instructions.
When the `SerializeAfter` instruction commits, the signal is deasserted and the
IQ releases held instructions. This avoids the `serializeOnNextInst` edge case
and allows younger instructions to remain in the IQ ready to issue immediately.

Reference: Section 2.5 HW Implementation Note on `SerializeAfter`.

### 7.3 freeingInProgress Ownership Model

**gem5 behavior:** Rename owns both populating and draining the
`freeingInProgress` buffer. Commit never touches it
(confirmed: zero references in `commit.cc` or `commit.hh`). Rename populates
during `doSquash()` at [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966)
and drains in `checkSignalsAndUpdate()` when
`!fromCommit->commitInfo[tid].robSquashing` at
[rename.cc:1366-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366-L1377).

**This spec:** Rename populates the buffer (during ROB walk for squash
recovery), and Commit drains it (when squash is confirmed complete). This
consolidates all FreeList reclamation in Commit, eliminating the need for
Rename to also drive `freeList->addReg()` signals. The drain condition is an
internal `squash_in_progress[tid]` flag rather than reading `robSquashing`
from the backward bus (which Commit itself produces).

Reference: Section 3.3.14 three-phase protocol.

### 7.4 squashAfter Mechanism

The `squashAfter` two-phase mechanism is functionally identical between gem5
and this spec — see Section 2.6 for the full description, including triggering
contexts (`isSquashAfter()`, drain pending, quiesce live-lock avoidance),
the two-phase protocol, and the `squashAfterInst` → `bc_squash_inst` path for
frontend re-steer.

### 7.5 getInsts / markCompletedInsts Superseded

**gem5 behavior:** `getInsts()` reads renamed instructions from the
`renameQueue` TimeBuffer and inserts them into the ROB via `rob->insertInst()`.
`markCompletedInsts()` reads from the `iewQueue` TimeBuffer and calls
`setCanCommit()` on completed instructions.

**This spec:** Both are superseded:
- Rename inserts directly into the ROB (Section 3.3.4).
- Writeback results are written directly into the ROB via the WB→ROB direct
  update path (`wb_rob_update_set_can_commit` signal, Section 3.3.22 of the
  top-level spec).

This eliminates the `fromRename` and `fromIEW` TimeBuffer wires that Commit
reads in gem5, as well as the `renameQueue` and `iewQueue` pointers.

Reference: Sections 3.1.6, 3.3.4, 3.3.22 of the top-level spec.

### 7.6 BC Signal Timing

**gem5 behavior:** The backward control bus (`TimeBuffer<TimeStruct>`) is a
registered interface with one-cycle latency. IEW→Fetch squash latency is
two cycles (one forward + one backward register).

**This spec:** Backward bus signals are **combinational (same-cycle)**,
reducing IEW→Fetch squash latency to one cycle. A hardware implementation may
optionally add a direct IEW→BAC bypass path to further reduce latency to zero
cycles, at the cost of additional wiring.

Reference: Section 3.1.7 HW Design Note on squash signal flow.
