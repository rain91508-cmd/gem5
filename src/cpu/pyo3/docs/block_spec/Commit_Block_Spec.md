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

**`noCapableFU` error detection:** If the head instruction is not squashed,
has no fault, but has `noCapableFU()` set, the CPU panics — this indicates a
misconfiguration where no functional unit exists for the instruction's op
class ([commit.cc:972-979](file:///home/cp/gem5/src/cpu/o3/commit.cc#L972-L979)).
This check occurs between the squashed-instruction path and the normal commit
path.

> **HW replacement — Machine Check Exception (MCE):** The gem5 `panic()` call
> is a simulation-only fatal error. In a hardware implementation, the
> `noCapableFU` condition must raise a **machine check exception (MCE)** or
> architecturally-defined illegal-instruction fault on the committing
> instruction. The MCE is treated as a fault on the head instruction:
> `head_inst->setCompleted()` is called, and the fault handling path in
> Section 2.3.2 is followed — `cpu->trap()` updates ISA state,
> `generateTrapEvent()` schedules a trap squash, and `commitStatus[tid]`
> transitions to `TrapPending`. No hardware "panic" or instant halt is
> acceptable — the fault must be delivered to the OS for handling. The MCE
> fault object is constructed from the instruction's op class and PC, and
> follows the same `commitHead() → return false` path as any other fault.

### 2.3 Instruction Commit Flow

For each committed instruction (`commitHead` at
[commit.cc:1110-1292](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1110-L1292)):

**Commit PC update (before `commitHead`):** Before calling `commitHead()`,
`set(pc[tid], head_inst->pcState())` copies the head instruction's PC state
into the per-thread commit PC register
([commit.cc:981](file:///home/cp/gem5/src/cpu/o3/commit.cc#L981)). This
ensures the commit PC reflects the instruction about to be committed, which is
used by `squashAll()` to set the redirect PC if a squash is needed.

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
- Returns false — the commit loop **breaks**; no further instructions are
  committed this cycle.

**Two-condition guard** (Section 3.2.1): The non-speculative trigger is only
asserted when **(a)** no instructions have been committed yet this cycle
(`inst_num == 0`) and **(b)** there are no stores pending writeback
(`!iewStage->hasStoresToWB(tid)`). Both conditions must hold:
- Condition (a) prevents live-lock (the non-speculative instruction itself is
  not committed — it is scheduled for execution and `commitHead` returns false).
- Condition (b) ensures memory ordering correctness — non-speculative
  instructions must not be scheduled until all prior stores have completed
  writeback to the D-cache.

**Live-lock avoidance scenario:** Without condition (a), the following
live-lock could occur: a non-speculative instruction at the ROB head is
scheduled for execution (`bc_non_spec_seqnum` asserted, `clearCanCommit`
called). On the next cycle, the instruction has not yet executed (it was just
scheduled), so `commitHead` returns false again. Without `inst_num == 0`,
Commit would re-assert `bc_non_spec_seqnum` and call `clearCanCommit` again
every cycle — the instruction never gets a chance to execute because Commit
keeps clearing its `canCommit` flag. With `inst_num == 0`, the non-speculative
trigger fires at most once per cycle (on the first loop iteration), and only
if no instructions have committed yet. After the trigger, `commitHead` returns
false and the loop breaks — the next cycle, the instruction may have completed
execution (via the WB→ROB path re-asserting `canCommit`), allowing normal
commit to proceed.

Without condition (b), a non-speculative instruction could be scheduled before
prior stores complete writeback, violating memory ordering. The `inst_num == 0`
guard alone does not prevent this — condition (b) is independently required.

gem5 source: [commit.cc:1133](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1133).

#### 2.3.2 Fault Handling

If the instruction carries a fault (`head_inst->getFault() != NoFault`):

1. **Guard**: Fault processing requires the same two-condition check as
   non-speculative instructions — `!iewStage->hasStoresToWB(tid)` and
   `inst_num == 0`. If stores are still pending, the function returns `false`.

2. **`setCompleted()`**: The faulting instruction is marked completed
   (`head_inst->setCompleted()`) at
   [commit.cc:1197](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1197).

3. **Trap execution**: `cpu->trap(inst_fault, tid, ...)` is called to update
   the ISA state. During trap execution, `noSquashFromTC` is temporarily set
   to `true` to prevent the trap's state updates from triggering a TC squash
   ([commit.cc:1210-1223](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1210-L1223)).

   > **Atomicity assumption:** The spec models `cpu->trap()` as an atomic
   > ISA state update within the commit cycle (matching gem5's treatment —
   > the gem5 source at [commit.cc:1212-1213](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1212-L1213)
   > notes this is "slightly unrealistic in terms of timing"). A hardware
   > implementation may pipeline trap handling across multiple cycles (e.g.,
   > TLB walk for the vector table, CSR writes with side effects). The
   > architectural requirement is that the ISA state update appears atomic
   > to software — intermediate states must not be observable. The
   > `noSquashFromTC` guard ensures no TC squash interrupts the trap's
   > state update, regardless of whether the update takes one or multiple
   > cycles.
   >
   > **Multi-cycle trap handling (optional extension):** For hardware
   > implementations where `cpu->trap()` requires multiple cycles, the
   > following interface signals extend the trap state machine:
   >
   > | Signal | Width | Direction | Timing | Description |
   > |--------|-------|-----------|--------|-------------|
   > | `trap_state[tid]` | 2 | Commit (internal) | Registered | Trap FSM state: `00`=Idle, `01`=Updating (ISA state update in progress), `10`=Waiting (waiting for `processTrapEvent`), `11`=reserved |
   > | `trap_update_done[tid]` | 1 | ISA → Commit | Combinational | Asserted when the multi-cycle ISA state update completes. Commit transitions from `Updating` to `Waiting` and schedules `processTrapEvent`. |
   >
   > When `trap_state[tid] == Updating`, `noSquashFromTC` must remain
   > asserted and `commitStatus[tid]` remains `TrapPending`. The
   > `processTrapEvent` is scheduled only after `trap_update_done[tid]`
   > is asserted. This ensures the trap latency (`trapLatency`) is measured
   > from the completion of the ISA state update, not from its start.
   >
   > **Multi-cycle trap FSM transitions:**
   >
   > | Current State | Condition | Next State | Action |
   > |--------------|-----------|------------|--------|
   > | `Idle` (00) | Fault detected at ROB head | `Updating` (01) | Assert `noSquashFromTC`, begin `cpu->trap()` |
   > | `Updating` (01) | `trap_update_done[tid] == 1` | `Waiting` (10) | Schedule `processTrapEvent` with `trapLatency` delay, set `trapInFlight = true` |
   > | `Updating` (01) | `trap_update_done[tid] == 0` | `Updating` (01) | Hold — ISA state update still in progress |
   > | `Waiting` (10) | `processTrapEvent` fires | `Idle` (00) | Execute `processTrapEvent`: set `trapSquash = true`, clear `noSquashFromTC`, clear `trapInFlight` |
   > | `Waiting` (10) | `processTrapEvent` not yet fired | `Waiting` (10) | Hold — waiting for trap latency to expire |
   >
   > **Note:** The `trap_state` FSM is an optional extension for multi-cycle
   > trap handling. In the default (single-cycle) configuration, `cpu->trap()`
   > completes in one cycle and `trap_update_done` is always asserted
   > combinationally, so the FSM transitions directly from `Idle` to `Waiting`
   > in a single cycle.

4. **Trap event generation**: `generateTrapEvent(tid, inst_fault)` schedules a
   trap squash event with latency `trapLatency` (or `syscallRetryLatency` for
   `SyscallRetryFault`). Sets `trapInFlight[tid] = true` and
   `thread[tid]->trapPending = true`.

   **Guard conditions for hardware correctness:** In the C++ implementation,
   `generateTrapEvent()` does not explicitly check `trapInFlight[tid]` or
   `thread[tid]->trapPending` before scheduling — the guard is implicit through
   the commit flow: the fault path is only entered when `commitStatus[tid]` is
   not already `TrapPending`, and `generateTrapEvent()` is only called from the
   fault path. A hardware implementation **must** ensure that `generateTrapEvent`
   is only invoked when no trap is already in flight for the thread. The
   recommended hardware guard is:

   ```
   generateTrapEvent_enabled[tid] = (commitStatus[tid] != TrapPending)
                                     && !trapInFlight[tid]
                                     && !thread_trapPending[tid]
   ```

   If this guard is violated (e.g., due to a race condition), a duplicate
   trap event would be scheduled, causing `processTrapEvent()` to fire
   multiple times and potentially corrupting the `trapSquash[tid]` flag.

   Similarly, `generateTCEvent()` at [commit.cc:494-500](file:///home/cp/gem5/src/cpu/o3/commit.cc#L494) includes an
   `assert(!trapInFlight[tid])` guard — a TC squash must not be generated
   while a trap event is already scheduled. In hardware, this assert must be
   replaced with a guard condition that prevents `generateTCEvent()` from
   being called when `trapInFlight[tid]` is true. Additionally, the
   `noSquashFromTC` flag at [commit.cc:496](file:///home/cp/gem5/src/cpu/o3/commit.cc#L496) must be checked before
   scheduling a TC squash — if `noSquashFromTC` is true, the TC write that
   triggered the event occurred during a trap's critical section and must
   be deferred.

5. **State transition**: `commitStatus[tid]` transitions to `TrapPending`.

6. **Return**: Returns false — the commit loop **breaks**; no further
   instructions are committed this cycle.

gem5 source: [commit.cc:1160-1247](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1160-L1247).

#### 2.3.3 Normal Commit

For a successfully executed, fault-free instruction. Steps 1–6 execute
inside `commitHead()` ([commit.cc:1110-1292](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1110-L1292));
steps 7–15 execute in `commitInsts()` after `commitHead()` returns `true`
([commit.cc:986-1098](file:///home/cp/gem5/src/cpu/o3/commit.cc#L986-L1098)):

1. **Mark completed**: For non-store, fault-free instructions, call
   `head_inst->setCompleted()`. Stores mark themselves completed separately
   (via the store writeback path). This occurs at
   [commit.cc:1181-1183](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1181-L1183).

2. **RenameMap update**: For each destination register `i` (0 to
   `numDestRegs()` — the per-instruction destination register count, which
   varies by instruction but is bounded by the global `MaxDestRegs`
   parameter), call `renameMap[tid]->setEntry(flattenedDestIdx(i),
   renamedDestIdx(i))` — updates the committed architectural rename map.
   Hardware must support up to `MaxDestRegs` setEntry operations per
   instruction per cycle. The valid pattern across the `commitWidth ×
   MaxDestRegs` slot array is sparse — only the first `numDestRegs()` slots
   per instruction are active; remaining slots are invalidated. See
   Section 3.3.1 for the full slot layout and sparse valid pattern.

   gem5 source: [commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265).

3. **FreeList reclamation**: The instruction's `prevPhysReg` (the old physical
   register mapping that is now superseded by the committed mapping) is freed
   to the FreeList via `cmt_fl_free_req_valid` / `cmt_fl_free_phys_reg`
   signals. This is the commit-time reclamation path (immediate) — see
   Section 3.3.14. The `prevPhysReg` value for each destination register is
   read from the ROB entry's `robhi_prev_phys_reg[]` field (ROB block spec
   Section 4.1), which is populated by Rename at insert time via the
   `rob_insert_prev_phys_reg[]` interface. The guard condition
   `newPhysReg != prevPhysReg` is applied per destination register to skip
   misc/zero registers where no actual rename occurred (FreeList block spec
   Section 2.4.1).

   > **Hardware deviation from gem5:** In gem5, `setEntry()` at
   > `rename_map.hh:135` is a void function that updates the committed
   > rename map without returning the old mapping. The old physical register
   > is instead obtained from Rename's **history buffer** via
   > `removeFromHistory()` at `rename.cc:991-1037`, which walks the buffer
   > and frees `prevPhysReg` entries where `newPhysReg != prevPhysReg`. The
   > hardware spec deviates by storing `prevPhysReg` directly in the ROB
   > entry (written by Rename at insert time), which eliminates the need for
   > a separate history buffer and enables Commit to free registers directly
   > to the FreeList rather than indirectly through Rename.

4. **ROB retire**: `rob->retireHead(tid)` removes the head entry from the ROB.

   gem5 source: [commit.cc:1274](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1274).

5. **`commitTick` recording**: `head_inst->commitTick = curTick() - head_inst->fetchTick`
   records the commit latency for the instruction at
   [commit.cc:1276](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1276).

   > **Simulation artifact:** `commitTick` recording is a gem5 statistics
   > measurement, not a hardware operation. A hardware implementation does
   > **not** need to record per-instruction commit latency. This step is
   > omitted from hardware.

6. **Store commit signaling**: If the instruction is a store or atomic,
   `committedStores[tid]` is set to `true` (cleared at the start of each tick).

   gem5 source: [commit.cc:1287-1288](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1287-L1288).

7. **`doneSeqNum` broadcast**: `toIEW->commitInfo[tid].doneSeqNum` is set to
   the instruction's seqNum. This is broadcast on the backward bus as
   `bc_done_seqnum[tid]`.

   **Store writeback initiation:** When `doneSeqNum` advances past a store
   instruction's seqNum, the IEW/LSQ interprets this as implicit permission
   to begin D-cache writeback for that store via `commitStores()`
   ([iew.cc:1494](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1494)). There is
   no explicit Commit→IEW "begin store writeback" signal — the `doneSeqNum`
   advancement itself is the trigger. This is the mechanism by which IEW knows
   a store has committed and its data can be written to memory.

   gem5 source: [commit.cc:1013](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1013).

8. **`canHandleInterrupts` update**: For thread 0, update
   `canHandleInterrupts = !head_inst->isDelayedCommit()`. The
   `isDelayedCommit()` flag is set on micro-ops that are part of a
   sequentially-consistent microcode sequence; interrupts must not be taken
   mid-sequence. This prevents interrupt handling while delayed-commit micro-ops
   are in flight ([commit.cc:1015-1016](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1015-L1016)).

9. **Store conditional assertion**: Assert that store conditionals are either
   completed or predicated false:
   `assert(!isStoreConditional() || isCompleted() || !readPredicate())`
   ([commit.cc:1020-1022](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1020-1022)).

10. **Misc register update**: `head_inst->updateMiscRegs()` writes misc
    (control) register values to the `ThreadContext` CSR file.

    gem5 source: [commit.cc:1025](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1025).

11. **PC advance**: `head_inst->staticInst->advancePC(*pc[tid])` updates the
    per-thread commit PC.

    gem5 source: [commit.cc:1035](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1035).

12. **`lastCommittedSeqNum` update**: `lastCommittedSeqNum[tid] = head_inst->seqNum`
    records the sequence number of the last committed instruction. Used by
    `squashAll()` to determine the squash boundary when the ROB is empty
    ([commit.cc:1038](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1038)).

13. **squashAfter check**: If the instruction has `isSquashAfter()` flag,
    `squashAfter(tid, head_inst)` is called — see Section 2.6.

    gem5 source: [commit.cc:1042-1043](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1042-L1043).

14. **Drain pending check**: If `drainPending` is true and the current PC is at
    an instruction boundary (`microPC() == 0`), no interrupt is pending, and no
    trap is pending, then `squashAfter(tid, head_inst)` is called,
    `cpu->commitDrained(tid)` is invoked, and `drainImminent` is set to `true`.
    This ensures the pipeline drains at a clean instruction boundary
    ([commit.cc:1045-1056](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1045-L1056)).
    The full drain sequence — including the `squashAfter` call, `lastCommittedSeqNum`
    fallback in `squashAll()`, and `bc_rob_empty` assertion — is documented in
    Section 2.4.4 ("`rob_empty` vs `rob_head_seqnum` during drain"). The drain
    state variables (`drainPending`, `drainImminent`) are listed in Section 2.11.

15. **PC event queue servicing**: If the instruction is at an instruction
    boundary (`!isMicroop() || isLastMicroop() || !isDelayedCommit()`), the
    per-thread PC event queue is serviced:
    `thread[tid]->pcEventQueue.service(oldpc, thread[tid]->getTC())`. This
    handles breakpoints and PC-based debug events. If servicing changes the PC
    (count > 1), the commit loop breaks
    ([commit.cc:1058-1080](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1058-L1080)).

    > **Simulation artifact:** The PC event queue is a gem5 debugging/simulation
    > mechanism for breakpoints and PC-based debug events. A hardware
    > implementation does **not** need a PC event queue — breakpoints are
    > typically handled by the debug infrastructure (e.g., hardware
    > breakpoint registers triggering debug exceptions). This step is
    > omitted from hardware.

> **Additional simulation artifacts omitted from hardware:**
> - **`cpu->checker` interactions** ([commit.cc:1029-1031](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1029-L1031),
>   [commit.cc:1201-1203](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1201-L1203)):
>   The checker is a simulation-only verification mechanism that compares
>   the O3 model's results against a simple scalar model. It has no hardware
>   equivalent — hardware verification uses formal methods, scan chains, and
>   on-chip debug logic instead.
> - **`cpu->traceFunctions()` call** ([commit.cc:1033](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1033)):
>   Execution trace data dumping for simulation analysis. No hardware equivalent.
> - **`updateComInstStats()`** ([commit.cc:1348-1420](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1348-L1420)):
>   Per-instruction-type statistics collection. Hardware may implement
>   performance counters as a subset, but the full per-type breakdown is
>   simulation-only.
> - **`cpu->instDone()` callback** ([commit.cc:1371](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1371)):
>   Simulation callback for instruction completion notification. No hardware
>   equivalent.

**If `commitHead` returns false**, the commit loop **breaks**; no further
instructions are committed this cycle
([commit.cc:1093-1097](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1093-L1097)).

**`commitHead` return value summary:**

| Condition | Return | Effect |
|-----------|--------|--------|
| Head is squashed | `true` (implicit) | Silently retire; continue loop (no `break` — the commit loop proceeds to the next ROB head entry) |
| Head is non-speculative (not yet executed) | `false` | Schedule for execution; **break loop** |
| Head has a fault (and stores pending or `inst_num > 0`) | `false` | Wait for stores; **break loop** |
| Head has a fault (and conditions met) | `false` | Process trap; **break loop** |
| Normal commit (executed, no fault) | `true` | Commit; continue loop |

### 2.4 Squash Initiation

Commit initiates squashes from multiple sources, processed in priority order at
the start of `commit()` (before `commitInsts()`). The priority order is:

1. **Trap squash** (`trapSquash[tid]`) — highest priority
2. **TC squash** (`tcSquash[tid]`)
3. **SquashAfter pending** (`commitStatus[tid] == SquashAfterPending`)
4. **IEW-originated squash** (`fromIEW->squash[tid]`) — subject to age guard

Trap and TC squashes are mutually exclusive within a thread (asserted in gem5).
This mutual exclusion is enforced by two mechanisms: (1) `generateTCEvent()`
includes `assert(!trapInFlight[tid])` at [commit.cc:496](file:///home/cp/gem5/src/cpu/o3/commit.cc#L496),
preventing a TC squash from being generated while a trap is in flight; and
(2) once `commitStatus[tid] = TrapPending` is set by `generateTrapEvent()`,
the commit loop does not execute for that thread, so no instruction at the
ROB head can trigger a fault/TC event. The trap path naturally blocks the TC
path by draining the pipeline before any new fault can be detected.
IEW squashes are processed independently after the above three.

**Interrupt vs. fault priority:** Interrupts and faults interact through the
commit loop's execution order, not through the squash priority chain above.
The interrupt check occurs at the **top** of each `commitInsts()` loop
iteration (before the ROB head is read), while fault detection occurs
**inside** `commitHead()` (after the ROB head is read). This means:

- If an interrupt is pending and `canHandleInterrupts == true` and
  `cpu->instList.empty()`, the interrupt is processed **before** any
  instruction at the ROB head is examined. The interrupt takes the
  `TrapPending` path, preventing any further commits this cycle.
- If an interrupt is pending but the conditions are not met (instructions
  still in flight or delayed-commit microop at head), the instruction at
  the ROB head is processed normally. If that instruction has a fault, the
  fault path executes. The interrupt remains pending and is re-checked on
  the next iteration/cycle.
- An interrupt and a fault **cannot** be processed in the same cycle —
  the interrupt check at the top of the loop either handles the interrupt
  (setting `TrapPending`, which prevents further commits) or defers it,
  allowing the fault path to execute on the current head instruction.

This priority ordering (interrupt first, then fault) ensures that pending
interrupts are serviced as soon as the pipeline is quiescent, without
allowing a faulting instruction to delay interrupt handling.

#### 2.4.1 Trap Squash

When `trapSquash[tid]` is set (by `processTrapEvent`, fired `trapLatency`
cycles after `generateTrapEvent`):

1. `squashAll(tid)` is called — squashes all in-flight instructions.
2. `trapPending` and `trapInFlight` are cleared.
3. `commitStatus[tid]` transitions to `ROBSquashing`.
4. **Thread exit event**: If the thread is exiting
   (`cpu->isThreadExiting(tid)`), a thread exit event is scheduled for the
   next cycle via `cpu->scheduleThreadExitEvent(tid)`. This ensures all
   instructions retire before thread removal
   ([commit.cc:771-772](file:///home/cp/gem5/src/cpu/o3/commit.cc#L771-L772)).

**Note:** The per-thread `commitStatus[tid] == TrapPending` state and the
backward bus signal `bc_trap_pending[tid]` are related but distinct:
`bc_trap_pending[tid]` is derived from `commitStatus[tid] == TrapPending` —
it is asserted on the backward bus whenever the thread is in the `TrapPending`
state, and deasserted when the state transitions to `ROBSquashing` (after
`processTrapEvent()` fires). See Section 3.5.1 for the signal definition.

gem5 source: `squashFromTrap()` at
[commit.cc:537-553](file:///home/cp/gem5/src/cpu/o3/commit.cc#L537-L553).

#### 2.4.2 TC (ThreadContext) Squash

When `tcSquash[tid]` is set (by `generateTCEvent`):

1. `squashAll(tid)` is called.
2. `commitStatus[tid]` transitions to `ROBSquashing`.
3. `noSquashFromTC` is cleared.

**Trigger context:** `generateTCEvent()` at [commit.cc:494-500](file:///home/cp/gem5/src/cpu/o3/commit.cc#L494-L500)
is called when an external agent (e.g., a debugger or remote GDB stub) writes
to the `ThreadContext` — modifying architectural state that requires the
pipeline to be squashed and restarted from the new state. The `noSquashFromTC`
flag at [commit.cc:496](file:///home/cp/gem5/src/cpu/o3/commit.cc#L496) is
asserted to confirm no trap is in flight before the TC squash is generated.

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
6. `bc_squash_inst[tid]` is set to `rob->findInst(tid, squashed_inst)` for
   **all** IEW-originated squashes — both branch mispredicts and memory
   violations ([commit.cc:835-836](file:///home/cp/gem5/src/cpu/o3/commit.cc#L835-L836)).
   **Critical path note:** The `rob_find_req` → `rob_find_inst` lookup
   (Section 3.2.1) is on the squash processing critical path — it must
   complete before `bc_squash_inst` can be driven on the backward bus.
   With a CAM-based ROB, this is combinational and fits within the same
   cycle. With an SRAM-based ROB, this lookup may require an additional
   cycle, delaying the backward bus broadcast (see Section 3.2.1 timing
   note).
7. For **branch mispredicts** (`fromIEW->mispredictInst[tid] != null`):
   - `bc_mispredict_inst[tid]` is set (carries branch info to BAC for
     predictor update).
   - `bc_branch_taken[tid]` is set.
   - If unconditional control, `branchTaken` is forced to `true`.
   - `stats.branchMispredicts++`.
8. `bc_commit_pc[tid]` is set to `fromIEW->pc[tid]` (corrected PC).
9. `commitStatus[tid]` transitions to `ROBSquashing`.

gem5 source: [commit.cc:786-845](file:///home/cp/gem5/src/cpu/o3/commit.cc#L786-L845).

#### 2.4.4 squashAll

The `squashAll(tid)` helper performs the common squash operations:

1. Determines `squashed_inst`: if ROB is empty, uses `lastCommittedSeqNum[tid]`;
   otherwise `rob->readHeadInst(tid)->seqNum - 1`.
2. Sets `youngestSeqNum[tid] = lastCommittedSeqNum[tid]`.
3. Calls `rob->squash(squashed_inst, tid)`.
4. Sets `doneSeqNum`, `squash = true`, `robSquashing = true` on backward bus.
5. Clears `mispredictInst` and `squashInst` (set by caller if needed).
6. Sets `pc` to the current commit PC.

**`rob_empty` vs `rob_head_seqnum` during drain:** When the pipeline is
draining (Section 2.3.3 step 14), the ROB may become empty after the last
instruction commits. In this state, `rob->readHeadInst(tid)` is invalid
(there is no head instruction), so `squashAll()` uses
`lastCommittedSeqNum[tid]` as the fallback squash boundary. This is correct
because `lastCommittedSeqNum[tid]` was updated to the last committed
instruction's seqNum in the same cycle (Section 2.3.3 step 12), and the
drain's `squashAfter()` call occurs after the commit. The
`bc_rob_empty[tid]` signal (Section 2.7) is asserted when the ROB empties
during drain, which signals Rename to exit `SerializeStall` if it was
waiting for the ROB to drain. The drain sequence is:

1. Last instruction commits → `lastCommittedSeqNum[tid]` updated.
2. `drainPending` check triggers `squashAfter(tid, head_inst)`.
3. `commitStatus[tid] = SquashAfterPending`.
4. Next cycle: `squashFromSquashAfter()` calls `squashAll()`, which uses
   `lastCommittedSeqNum[tid]` (ROB is now empty).
5. `bc_rob_empty[tid]` asserts (four-way conjunction satisfied).
6. Rename exits `SerializeStall` (if applicable).

gem5 source: [commit.cc:503-535](file:///home/cp/gem5/src/cpu/o3/commit.cc#L503-L535).

**SMT drain behavior:** In gem5, `drainPending` and `drainImminent` are global
variables (not per-thread). When drain is requested, all threads must reach a
clean instruction boundary before the pipeline is considered drained. The
`squashAfter` call in Section 2.3.3 step 14 is issued for the thread that
commits the last instruction, but the resulting squash affects all in-flight
instructions across all threads. In an SMT configuration, one thread may be
draining while others still have instructions in the ROB — the draining thread
enters `SquashAfterPending` → `ROBSquashing`, while the other threads continue
normal commit until they also reach an instruction boundary. The pipeline is
not fully drained until all threads' ROBs are empty and `bc_rob_empty[tid]` is
asserted for all threads. A hardware implementation should ensure that the
drain logic waits for all threads to reach a quiescent state before asserting
the global drain-complete signal.

### 2.5 Store Commit Signaling

**Commit → Scoreboard interaction:** Commit does **not** directly interact with
the Scoreboard. In gem5, the Scoreboard is updated by IEW at writeback time
(`scoreboard->setReg(phys_reg)`), not by Commit. A hardware implementation
should follow the same model — Scoreboard updates occur via the WB→Scoreboard
path, not at commit time. This avoids a combinational path from Commit back to
IEW/Rename for Scoreboard writes and preserves the Scoreboard's role as a
writeback-time readiness tracker.

The `committedStores[tid]` flag is a per-thread **register** (not a wire):
it holds state across the cycle boundary — set during the commit loop and
cleared at the start of the next tick. In hardware, this is a flip-flop
clocked at the rising edge:
- **Set** (registered write) when a store or atomic instruction commits
  ([commit.cc:1287-1288](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1287-L1288)).
- **Cleared** (registered write) at the start of each tick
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

**`squashAfterInst` holding register specification:** In hardware,
`squashAfterInst[tid]` is stored as two per-thread flip-flop registers
(not a full instruction reference):

| Field | Width | Description |
|-------|-------|-------------|
| `squashAfterSeqNum[tid]` | `SeqNumBits` (64 bits) | Sequence number of the instruction that triggered `squashAfter` |
| `squashAfterPC[tid]` | `PCBits` (ISA-dependent: 39 bits for RISC-V Sv39, 64 bits for x86; see Section 3.5.1 for `bc_commit_pc` encoding) | PC of the instruction for fetch redirect |

The holding register stores only the sequence number and PC because:
(1) `squashFromSquashAfter()` uses `squashAfterInst` only to set
`bc_squash_inst` (sequence number) and `bc_commit_pc` (PC redirect);
(2) the ROB can locate the instruction by sequence number if additional
fields are needed during the squash walk; (3) storing a full instruction
reference would require an SRAM entry or pointer width equal to the ROB
entry size, which is wasteful for a single-entry holding register. The
register is written in Phase 1 (cycle N) when `squashAfter()` is called
and read/cleared in Phase 2 (cycle N+1) when `squashFromSquashAfter()`
executes. It has one write and one read per cycle maximum.

No squash occurs in this cycle. The instruction has already committed.

gem5 source: [commit.cc:589-597](file:///home/cp/gem5/src/cpu/o3/commit.cc#L589-L597).

**Phase 2 (Cycle N+1) — Squash execution:**
At the start of the next cycle's `commit()`, before `commitInsts()`:
1. `SquashAfterPending` status is detected at
   [commit.cc:776-780](file:///home/cp/gem5/src/cpu/o3/commit.cc#L776).
2. `squashFromSquashAfter(tid)` is called:
   a. Calls `squashAll(tid)` — squashes all in-flight instructions (sets
      `bc_squash`, `bc_rob_squashing`, `bc_done_seqnum`, `bc_commit_pc` on
      the backward bus; clears `bc_mispredict_inst` and `bc_squash_inst`).
   b. Sets `bc_squash_inst[tid] = squashAfterInst[tid]`
      (for frontend re-steer — informs Fetch which instruction triggered the
      squash so it can resume from the correct microcode sequence).
   c. Clears `squashAfterInst[tid] = NULL`.
   d. `commitStatus[tid] = ROBSquashing`.

gem5 source: [commit.cc:571-586](file:///home/cp/gem5/src/cpu/o3/commit.cc#L571-L586).

**Key difference from trap/TC squashes:** `squashFromSquashAfter()` does **not**
clear `trapPending`, `trapInFlight`, or `noSquashFromTC` — these are
unrelated to the squashAfter mechanism. It also sets `bc_squash_inst` to a
non-NULL value (unlike `squashAll()` which sets it to NULL), because the
frontend needs to know which instruction caused the squash for proper
re-steering.

**squashAfter timing diagram:**

```
Cycle:          N           N+1         N+2         N+3
                ┌───┐   ┌───┐       ┌───┐       ┌───┐
clk             │   │   │   │       │   │       │   │
                └───┘   └───┘       └───┘       └───┘

                        ┌───┐
ROB head has   ─────────┤ SA│  (SerializeAfter inst at head)
SerializeAfter          └───┘

                        ┌───┐
commitHead()   ─────────┤ OK│  (instruction commits normally)
                        └───┘

                        ┌───┐
squashAfter()  ─────────┤ 1 │  (commitStatus = SquashAfterPending,
called                  └───┘   squashAfterInst buffered)

                                ┌───┐
commitStatus   ─────────────────┤ SA│  (SquashAfterPending detected
[tid]                           └───┘   at start of commit())

                                ┌───┐
squashFrom     ─────────────────┤ X │  (squashAll + set squashInst)
SquashAfter()                   └───┘

                                ┌───┐
commitStatus   ─────────────────┤ RS│  (ROBSquashing)
[tid]                           └───┘

                                ┌───┐
bc_squash      ─────────────────┤ 1 │  (backward bus: squash asserted)
                                └───┘

                                ┌───┐
bc_squash_inst ─────────────────┤ SA│  (non-NULL: identifies trigger)
                                └───┘

                                        ┌───┐
rob->doSquash  ─────────────────────────┤ W │  (ROB walk continues)
                                        └───┘
```

Cycle N: `SerializeAfter` instruction at ROB head commits normally.
`squashAfter()` sets `commitStatus = SquashAfterPending` and buffers
`squashAfterInst`. No squash occurs — the instruction has already committed.

Cycle N+1: `commit()` detects `SquashAfterPending` at the start.
`squashFromSquashAfter()` calls `squashAll()`, sets `bc_squash_inst`, and
transitions to `ROBSquashing`. Backward bus carries squash signals.

Cycle N+2+: ROB walk continues until `rob->isDoneSquashing(tid)`.

### 2.7 emptyROB Four-Way Conjunction

The `emptyROB` signal on the backward bus (`bc_rob_empty[tid]`) is a **single-cycle
pulse** (not a level signal) that asserts for exactly one cycle when a four-way
conjunction evaluates true. It prevents premature pipeline drain by requiring
that the ROB is empty, no stores are pending writeback, and no stores were
committed this cycle.

This signal is defined in the top-level spec Section 2.7 (Note on `emptyROB`
condition) and Section 3.2.1 (backward control bus). The description below
provides the full implementation detail; the top-level spec provides the
architectural rationale.

1. **`checkEmptyROB[tid]`** — gating flag that prevents stale signals.
2. **`rob->isEmpty(tid)`** — the ROB has no entries.
3. **`!iewStage->hasStoresToWB(tid)`** — no stores pending writeback.
4. **`!committedStores[tid]`** — no stores committed this cycle.

**`checkEmptyROB` gating logic:**
- **Set** to `true` when `changedROBNumEntries[tid]` is `true` AND
  `rob->isEmpty(tid)` at that point
  ([commit.cc:868-875](file:///home/cp/gem5/src/cpu/o3/commit.cc#L868-L875)).
- **Cleared** unconditionally after the four-way conjunction is evaluated
  in the broadcast step, regardless of whether `bc_rob_empty` was asserted
  ([commit.cc:888](file:///home/cp/gem5/src/cpu/o3/commit.cc#L888)). That is,
  once `checkEmptyROB` is set, it is cleared in the same cycle's broadcast
  phase — the flag is never held across cycles. It is also safety-cleared
  in `updateStatus()` at [commit.cc:429](file:///home/cp/gem5/src/cpu/o3/commit.cc#L429).

This ensures `emptyROB` is only asserted on the cycle when a ROB entry change
actually happens (commit or squash) and the ROB is empty at that point — not
held high indefinitely once the ROB becomes empty.

**`bc_rob_empty` pulse behavior:** `bc_rob_empty[tid]` is a **single-cycle
pulse**, not a level signal. It asserts for exactly one cycle when the
four-way conjunction evaluates true and `checkEmptyROB[tid]` is set in the
same cycle (combinational pulse — see half-cycle timing requirement below).
It deasserts on the next cycle regardless of whether the ROB
remains empty. **Consumer requirement:** All consumers of `bc_rob_empty`
must latch the signal on the cycle it is asserted. A level-detecting
consumer that polls the signal on a subsequent cycle will observe it as
deasserted even if the ROB is still empty. **This is a correctness
requirement, not a recommendation** — the single-cycle pulse behavior means
consumers that fail to latch will miss the signal entirely. Required latching
convention:

| Consumer | Latch Register | Set On | Clear On |
|----------|----------------|--------|----------|
| Rename | `rob_empty_latched[tid]` | `bc_rob_empty[tid]` rising edge | Next Rename allocation for thread `tid` |
| IEW | `rob_empty_seen[tid]` | `bc_rob_empty[tid]` rising edge | Next IEW instruction dispatch for thread `tid` |

**`checkEmptyROB` set/clear truth table:**

| Condition | `changedROBNumEntries` | `stores_wb_falling_edge` | `rob->isEmpty` | `!committedStores` | `checkEmptyROB` (next) | Notes |
|-----------|:---:|:---:|:---:|:---:|:---:|-------|
| ROB entry changes, ROB empty | 1 | X | 1 | X | **1** (set) | Normal case: commit or squash empties the ROB |
| ROB entry changes, ROB not empty | 1 | X | 0 | X | **0** (unchanged) | ROB still has entries |
| `hasStoresToWB` falling edge, ROB empty, no stores committed | 0 | 1 | 1 | 1 | **1** (set) | **Hardware addition:** store WB completes while ROB empty — re-evaluate `bc_rob_empty` |
| `hasStoresToWB` falling edge, ROB not empty | 0 | 1 | 0 | X | **0** (unchanged) | ROB not empty — no need to signal |
| `hasStoresToWB` falling edge, stores committed this cycle | 0 | 1 | 1 | 0 | **0** (unchanged) | Must wait for next cycle (committedStores guard) |
| No ROB entry change, no falling edge | 0 | 0 | X | X | **0** (cleared) | No trigger this cycle — clear to prevent stale signal |
| After `emptyROB` evaluation | X | X | X | X | **0** (cleared) | Unconditional clear after broadcast phase ([commit.cc:888](file:///home/cp/gem5/src/cpu/o3/commit.cc#L888)) |
| Safety clear in `updateStatus()` | X | X | X | X | **0** (cleared) | End-of-cycle safety clear ([commit.cc:429](file:///home/cp/gem5/src/cpu/o3/commit.cc#L429)) |

The key invariant: `checkEmptyROB[tid]` is never held across cycles — it is
set and cleared within the same cycle (combinational pulse).

**Half-cycle timing requirement:** `checkEmptyROB[tid]` is set and evaluated
within the same cycle. At [commit.cc:875](file:///home/cp/gem5/src/cpu/o3/commit.cc#L875),
`checkEmptyROB[tid]` is set to `true` when `changedROBNumEntries[tid]` is true
and `rob->isEmpty(tid)`. Immediately after, at
[commit.cc:886-888](file:///home/cp/gem5/src/cpu/o3/commit.cc#L886-L888), the
four-way conjunction is evaluated using the just-set `checkEmptyROB[tid]` value,
and `checkEmptyROB[tid]` is cleared to `false`. This means the flag is never
registered — it is a combinational pulse within a single cycle. A hardware implementation must ensure the set-and-evaluate path is combinational (no
register between set and evaluate).

> **Synthesis constraint:** The `checkEmptyROB` set-and-evaluate path must be
> protected from register insertion during synthesis. Use an explicit synthesis
> directive (e.g., `(* keep = "true" *)` on the combinational net, or
> `synthesis keep_combinational` in the constraint file) to ensure the tool
> does not break this path with a pipeline register. Failure to enforce this
> constraint will cause `bc_rob_empty` to never assert, since `checkEmptyROB`
> would be cleared before the four-way conjunction is evaluated.
>
> **Explicit timing constraint:** The combinational path from
> `changedROBNumEntries[tid]` assertion through `checkEmptyROB[tid]` set to
> `bc_rob_empty[tid]` output must meet the target clock period. Maximum
> allowed combinational depth: 4 gate delays (2 gates for the set condition
> AND — `changedROBNumEntries ∧ rob->isEmpty` — plus 2 gates for the four-way
> conjunction — `checkEmptyROB ∧ rob->isEmpty ∧ ¬hasStoresToWB ∧ ¬committedStores`).
> An explicit synthesis timing constraint should be applied:
> `set_max_delay = clock_period / 2` on the `checkEmptyROB` → `bc_rob_empty`
> path. This ensures the combinational pulse completes within half the clock
> period, leaving margin for the broadcast phase and registered writes.

The `committedStores[tid]` guard (condition 4) prevents a race where the ROB
empties on the same cycle a store commits — without this guard, the `emptyROB`
signal could fire before the store writeback is initiated.

**Truth table for `bc_rob_empty[tid]`:**

| `checkEmptyROB` | `rob->isEmpty` | `hasStoresToWB` | `committedStores` | `bc_rob_empty` |
|:---:|:---:|:---:|:---:|:---:|
| 0 | 0 | 0 | 0 | 0 |
| 0 | 0 | 0 | 1 | 0 |
| 0 | 0 | 1 | 0 | 0 |
| 0 | 0 | 1 | 1 | 0 |
| 0 | 1 | 0 | 0 | 0 |
| 0 | 1 | 0 | 1 | 0 |
| 0 | 1 | 1 | 0 | 0 |
| 0 | 1 | 1 | 1 | 0 |
| 1 | 0 | 0 | 0 | 0 |
| 1 | 0 | 0 | 1 | 0 |
| 1 | 0 | 1 | 0 | 0 |
| 1 | 0 | 1 | 1 | 0 |
| 1 | 1 | 0 | 0 | **1** |
| 1 | 1 | 0 | 1 | 0 |
| 1 | 1 | 1 | 0 | 0 |
| 1 | 1 | 1 | 1 | 0 |

Only the row where all four conditions hold (checkEmptyROB=1, rob->isEmpty=1,
hasStoresToWB=0, committedStores=0) produces `bc_rob_empty=1`.

**Timing waveform — store commit on same cycle as ROB empty:**

```
Cycle:          N-1         N           N+1         N+2
                ┌───┐   ┌───┐       ┌───┐       ┌───┐
clk             │   │   │   │       │   │       │   │
                └───┘   └───┘       └───┘       └───┘
                        ┌───────────────────┐
rob->isEmpty    ────────┤  true (last inst  ├──────────────
                        │  commits cycle N) │
                        └───────────────────┘
                ┌───────────────────┐
changedROBNum   ─┤  true (retire)   ├──────────────────────
                └───────────────────┘
                        ┌───┐
checkEmptyROB   ────────┤ 1 ├─── (set & evaluated same cycle)
                        └───┘
                ┌───────────────────┐
committedStores ─┤  true (store)    ├──────────────────────
                └───────────────────┘
                                        ┌───────────────┐
hasStoresToWB   ────────────────────────┤  true (WB)    ├─
                                        └───────────────┘

bc_rob_empty    ───────────────────────────────────────────
                   (blocked: committedStores=1 at cycle N)

                ┌───┐
checkEmptyROB   ─┤ 1 ├─── (re-asserted: changedROBNum=1
                └───┘    from squash walk, rob still empty)
                                        ┌───────────────┐
hasStoresToWB   ────────────────────────┤  false (done) ├─
                                        └───────────────┘
                ┌───┐
bc_rob_empty    ─┤ 1 ├─── (all four conditions now hold)
                └───┘
```

Cycle N: Last instruction (a store) commits. `rob->isEmpty` becomes true,
`checkEmptyROB` is set, but `committedStores=1` blocks `bc_rob_empty`.
Cycle N+1: `committedStores` cleared at tick start. `checkEmptyROB` was
cleared at end of cycle N, so `bc_rob_empty` remains 0. The store writeback
is still in progress (`hasStoresToWB=1`).
Cycle N+2: `checkEmptyROB` is re-asserted only if a new ROB entry change
occurs in this cycle (e.g., a new instruction is inserted into the ROB by
Rename and then retired, or a squash walk sets `changedROBNumEntries` at
[commit.cc:518](file:///home/cp/gem5/src/cpu/o3/commit.cc#L518)). The
re-assertion requires `changedROBNumEntries[tid]=1` AND `rob->isEmpty(tid)`
— the flag is not held from a prior cycle. In the illustrated scenario, a
new ROB entry change triggers `checkEmptyROB` while the ROB is still empty.
`hasStoresToWB` is now false.
All four conditions hold: `bc_rob_empty=1`.

> **Note on `checkEmptyROB` re-assertion source:** The `changedROBNumEntries`
> flag is cleared at [commit.cc:873](file:///home/cp/gem5/src/cpu/o3/commit.cc#L873)
> in the same cycle it is evaluated, so it never carries across cycles. The
> re-assertion of `checkEmptyROB` in cycle N+2 requires a **new** ROB entry
> change in that cycle (or in a prior cycle whose `changedROBNumEntries` has
> not yet been evaluated). Possible sources include: new instruction insertion
> by Rename ([commit.cc:1309](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1309)),
> squash walk processing ([commit.cc:518](file:///home/cp/gem5/src/cpu/o3/commit.cc#L518)),
> or squashed-instruction retirement
> ([commit.cc:968](file:///home/cp/gem5/src/cpu/o3/commit.cc#L968)). If no
> ROB entry change occurs while the ROB remains empty, `checkEmptyROB` is not
> re-asserted and `bc_rob_empty` will not fire until a new change occurs.
>
> **`hasStoresToWB` deassertion re-evaluation (hardware addition):** The C++
> code does not provide a mechanism to re-trigger `checkEmptyROB` when
> `hasStoresToWB` deasserts without a concurrent ROB entry change. In the
> scenario where a store commits and empties the ROB (cycle N), then
> `hasStoresToWB` deasserts on a later cycle (cycle N+K) with no intervening
> ROB entry changes, `bc_rob_empty` would never fire. This can cause Rename
> to remain stuck in `SerializeStall` indefinitely. A hardware implementation
> **must** add a re-evaluation trigger: when `iew_has_stores_to_wb[tid]`
> transitions from true to false (falling edge detected) and
> `rob->isEmpty(tid)` and `!committedStores[tid]`, set
> `checkEmptyROB[tid] = true` combinationally. This ensures the four-way
> conjunction is re-evaluated when the store-writeback blocking condition
> clears, even without a new ROB entry change. The edge detection can be
> implemented with a 1-bit register `hasStoresToWB_prev[tid]` that latches
> the previous cycle's value:
>
> ```
> stores_wb_falling_edge[tid] = hasStoresToWB_prev[tid] && !iew_has_stores_to_wb[tid]
> checkEmptyROB[tid] = (changedROBNumEntries[tid] && rob->isEmpty(tid))
>                      || (stores_wb_falling_edge[tid] && rob->isEmpty(tid) && !committedStores[tid])
> ```

gem5 source: [commit.cc:886-893](file:///home/cp/gem5/src/cpu/o3/commit.cc#L886-L893).

### 2.8 Commit Policy (SMT Arbitration)

In multi-threaded mode (`numThreads > 1`), Commit uses a configurable policy
to select which thread commits each cycle. The entire `commitWidth` is allocated
to the selected thread — there is no bandwidth splitting across threads within
a single cycle. Only one thread commits per cycle; the other threads wait.

| Policy | Description | gem5 Source |
|--------|-------------|-------------|
| **RoundRobin** | Rotates thread priority after each successful commit | `roundRobin()` at [commit.cc:1473-1498](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1473-L1498) |
| **OldestReady** | Picks the thread whose head ROB entry has the smallest seqNum | `oldestReady()` at [commit.cc:1500-1534](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1500-L1534) |

> **Note on "Aggressive" policy:** The `CommitPolicy` enum in gem5 defines
> `Aggressive` as a third option, but it is not implemented in the commit
> stage — `getCommittingThread()` only handles `RoundRobin` and `OldestReady`
> ([commit.cc:1449-1458](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1449-L1458)).
> A hardware implementation need not support `Aggressive`.

**Thread eligibility:** A thread can commit only if its status is `Running`,
`Idle`, or `FetchTrapPending` and its ROB head is ready (`rob->isHeadReady(tid)`
returns true). Threads in `ROBSquashing`, `TrapPending`, or `SquashAfterPending`
states are ineligible. Note: `FetchTrapPending` is dead code in gem5 (never
entered — see Section 5.1), so in practice only `Running` and `Idle` threads
are eligible.

**Arbitration priority order** (within `getCommittingThread()`):

1. **Exiting thread** — highest priority. If any thread is exiting
   (`cpu->isThreadExiting(tid)`) and has instructions remaining in the ROB,
   that thread is selected immediately. The exiting thread's ROB head must be
   a squashed instruction (ready to retire silently), ensuring all
   non-squashed instructions have already committed
   ([commit.cc:1437-1447](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1437-L1447)).

2. **CommitPolicy arbitration** — if no exiting thread needs service, the
   configured policy selects among eligible threads:

   **RoundRobin:** Maintains a `priority_list` (initialized with all thread IDs
   in order). Iterates the list to find the first eligible thread with a ready
   ROB head. When a thread is selected, it is moved to the back of the list,
   giving other threads priority in subsequent cycles. If no eligible thread
   has a ready head, returns `InvalidThreadID`.

   **OldestReady:** Scans all active threads' ROB heads. Selects the thread
   whose head instruction has the smallest (oldest) sequence number among
   threads with ready heads. This biases commit toward the thread that is
   furthest behind, improving overall throughput. If no thread has a ready
   head, returns `InvalidThreadID`.

**Per-cycle commit width allocation:** The selected thread receives the full
`commitWidth` for that cycle. The commit loop (`commitInsts()`) iterates up to
`commitWidth` times, reading the ROB head for the selected thread each
iteration. If the selected thread's ROB drains before `commitWidth` instructions
are committed, the remaining bandwidth is **not** reallocated to another thread
— it goes unused. This matches gem5's behavior where `getCommittingThread()`
is called once per commit loop entry, but the thread selection is latched for
the entire loop.

**Single-thread optimization:** When `numThreads == 1`, `getCommittingThread()`
bypasses all arbitration logic and returns the sole active thread ID directly
([commit.cc:1459-1470](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1459-L1470)).

### 2.9 freeingInProgress Drain Logic

When a squash occurs, squashed instructions' newly-allocated physical registers
(`newPhysReg`) are placed into a per-thread `freeingInProgress` buffer by
Rename during the ROB walk (Section 3.3.14). Commit is responsible for draining
this buffer to the FreeList once the squash is confirmed complete.

This section describes **Phase 2 (Delayed Hold → Safe Free)** of the three-phase
`freeingInProgress` protocol defined in the top-level spec Section 3.3.14.
Phase 1 (Squash Detect — Rename populates the buffer) is covered in
Section 3.4.2. Phase 3 (Safe Free — FreeList accepts the registers) is covered
in the FreeList block spec Section 2.5.

**Drain condition:** `!squash_in_progress[tid]` (the ROB walk for squash
recovery has completed, and all younger instructions have been removed from
IEW). `squash_in_progress[tid]` is derived from `commitStatus[tid] == ROBSquashing`
(see Section 2.11, `squash_in_progress` entry).

**Drain rate:** Commit drives the vectorized `cmt_fl_free_req_valid[MaxWidth × MaxDestRegs]`
/ `cmt_fl_free_phys_reg[MaxWidth × MaxDestRegs]` reclamation interface.
Commit internally multiplexes two reclamation sources onto these ports with
commit-time frees taking priority:

1. **Commit-time frees** — `prevPhysReg` from committing instructions
   (up to `commitWidth × MaxDestRegs` entries per cycle).
2. **`freeingInProgress` drain** — uses ports not consumed by commit-time
   frees, up to `MaxWidth × MaxDestRegs` total minus commit-time consumption.

**Multiplexing protocol:** The `MaxWidth × MaxDestRegs` FreeList reclamation
ports are allocated in a strict priority scheme each cycle:

```
Port index:   [0 .. num_commit_frees-1]  [num_commit_frees .. MaxWidth×MaxDestRegs-1]
              ┌──────────────────────┐    ┌────────────────────────────────────────┐
Source:       │ Commit-time frees    │    │ freeingInProgress drain                │
              │ (prevPhysReg)        │    │ (FIFO head entries)                    │
              └──────────────────────┘    └────────────────────────────────────────┘
              Priority: HIGH                  Priority: LOW (fills remaining slots)
```

**Step-by-step multiplexing logic (per cycle, per thread):**

1. **Count commit-time frees:** During the commit loop, each committing
   instruction's `prevPhysReg` values (up to `MaxDestRegs` per instruction,
   filtered by `newPhysReg != prevPhysReg`) are assigned to the lowest
   available port indices. Let `num_commit_frees` be the total number of
   commit-time frees this cycle (bounded by `commitWidth × MaxDestRegs`).

2. **Compute drain budget:** `drain_budget = MaxWidth × MaxDestRegs - num_commit_frees`.
   If `drain_budget ≤ 0`, no FIP drain occurs this cycle.

3. **Check drain condition:** FIP drain is enabled only when
   `!squash_in_progress[tid]` for the thread being drained. If the squash
   is still in progress, `drain_budget` is unused (wasted).

4. **Drain from FIP FIFO:** Pop up to `drain_budget` entries from the
   per-thread `freeingInProgress` FIFO. Assign each popped entry to the
   next available port index (starting at `num_commit_frees`). Each entry
   drives `cmt_fl_free_req_valid[port] = 1` and
   `cmt_fl_free_phys_reg[port] = fip_entry.phys_reg`.

5. **Inactive ports:** Any port index beyond `num_commit_frees + num_fip_drained`
   has `cmt_fl_free_req_valid[port] = 0`.

**Per-thread drain arbitration:** When multiple threads have non-empty FIP
buffers and `!squash_in_progress`, Commit drains the buffer of the thread
selected by the SMT commit policy (Section 2.8) — the same thread that
receives commit bandwidth also receives FIP drain bandwidth. Other threads'
FIP buffers wait. This simplifies the multiplexer to a single-thread
data path.

In a cycle where no instructions commit (e.g., during squash recovery), all
`MaxWidth × MaxDestRegs` ports are available for `freeingInProgress` drain.
In practice, a single commit consumes at most `MaxDestRegs` freed regs (one
instruction's worth), leaving most ports available for drain. Note that when
`commitWidth > 1`, multiple instructions may commit, consuming up to
`commitWidth × MaxDestRegs` ports — the drain must fit within the remaining
bandwidth. See FreeList block spec Sections 2.3–2.5 and 4.4 for the full
reclamation interface specification.

**Buffer depth:** Worst case `ROBSize × MaxDestRegs` entries per thread.
In practice, `ROBSize × 2` is sufficient for most ISAs (most instructions
have ≤2 destination registers — e.g., RISC-V integer instructions have at most
1 integer destination + 1 floating-point destination; x86 may have 2 due to
flag registers; ARM typically 1–2). A hardware implementation should size the
buffer for the target ISA's worst-case `MaxDestRegs` value.

**Practical worst-case bound:** The `freeingInProgress` buffer can only be
populated during a squash (when Rename walks the ROB and inserts squashed
instructions' `newPhysReg` entries). The maximum number of entries inserted
in a single squash is bounded by the number of in-flight instructions at the
time of the squash, which is at most `ROBSize × MaxDestRegs`. However, in
practice, the buffer is also being drained while new entries are inserted
(if the squash completes before the buffer is full). The practical worst-case
scenario is:

1. A full-ROB squash occurs, inserting `ROBSize × MaxDestRegs` entries.
2. No commit-time frees occur during drain (all ports available for FIP).
3. Drain completes in `ceil(ROBSize / MaxWidth)` cycles (Section 4.6).

If a second squash occurs before the first drain completes, the buffer can
accumulate entries from both squashes. However, the second squash cannot
insert more than `ROBSize × MaxDestRegs` entries (the ROB is at most full).
Therefore, the **absolute worst-case buffer depth** is `2 × ROBSize × MaxDestRegs`
entries per thread. This scenario is extremely unlikely (requires two
back-to-back full-ROB squashes with no drain progress between them), and a
hardware implementation may choose to size the buffer at `ROBSize × MaxDestRegs`
with overflow detection (stall the pipeline if the buffer is full during a
squash) rather than allocating for the absolute worst case.

**Drain starvation resolution:** When commit-time frees consume all
`MaxWidth × MaxDestRegs` ports (e.g., `commitWidth × MaxDestRegs ==
MaxWidth × MaxDestRegs`), the FIP drain is completely starved. To guarantee
forward progress, a hardware implementation must implement one of the
following mechanisms:

1. **Minimum drain reservation (recommended):** Reserve at least
   `MaxDestRegs` ports for FIP drain when the FIP buffer is non-empty and
   `!squash_in_progress[tid]`. This limits the effective commit-time free
   bandwidth to `MaxWidth × MaxDestRegs - MaxDestRegs`, which is acceptable
   for `MaxWidth ≥ 4`. The reservation is only active when the FIP buffer
   has entries — when the buffer is empty, all ports are available for
   commit-time frees.

   > **Throughput impact:** The reservation reduces the maximum commit-time
   > free bandwidth from `MaxWidth × MaxDestRegs` to `MaxWidth × MaxDestRegs
   > - MaxDestRegs` ports when the FIP buffer is non-empty. For `MaxWidth = 8`
   > and `MaxDestRegs = 2`, this is a reduction from 16 to 14 ports — a
   > 12.5% reduction in peak commit-time free throughput. In practice, the
   > impact is negligible because most instructions have fewer than
   > `MaxDestRegs` destination registers, and the FIP buffer is typically
   > empty during steady-state execution.

2. **Starvation counter:** Maintain a per-thread counter that increments
   each cycle the FIP buffer is non-empty and no drain occurs. When the
   counter exceeds a configurable threshold (e.g., `ROBSize / MaxWidth`
   cycles), force drain priority for one cycle (commit-time frees are
   limited to `MaxWidth × MaxDestRegs - MaxDestRegs` ports). Reset the
   counter after a drain cycle. This approach avoids the permanent port
   reservation of option 1 but adds counter state and comparison logic.

3. **Proof of no persistent starvation:** In steady-state execution after a
   squash, the pipeline must refill from fetch before commit bandwidth is
   fully utilized. During the refill period (fetch latency + rename latency
   + execution latency), no commit-time frees are generated, so the FIP
   buffer drains unimpeded. If the implementation can guarantee that the
   refill period is always longer than the time to drain the FIP buffer
   through the refill-period ports, then starvation cannot persist
   indefinitely and no additional mechanism is needed. This proof is
   workload-dependent and may not hold for all microarchitectural
   configurations.

**Requirement:** Implementations **must** use option 1 (minimum drain
reservation) as the default. This is a hardware correctness requirement, not
merely a recommendation: without a minimum drain reservation, the
`freeingInProgress` buffer can grow without bound under sustained commit
bandwidth, eventually stalling the pipeline. The area cost is minimal (one mux
select per cycle), and it provides a deterministic forward-progress guarantee.
Implementations may optionally support option 2 (opportunistic drain only) as a
configurable override for area-constrained designs, but option 1 must be the
default.

**Drain starvation decision tree for hardware designers:**

```
Is area budget sufficient for MaxDestRegs reserved ports?
  ├── Yes → Use option 1 (minimum drain reservation). Deterministic
  │         forward progress, minimal logic. This is the default.
  └── No  → Use option 2 (starvation counter). Adds per-thread counter
            + comparator, but avoids permanent port reservation.
            Configure threshold to ROBSize / MaxWidth cycles.
```

**Map-write-before-free ordering constraint:** When Commit retires an
instruction, the RenameMap `setEntry` write (architectural register
mapping update) must be visible to Rename before the FreeList `free` write
(old physical register reclamation). This is enforced by:

1. **RenameMap write:** Registered (1-cycle latency). The `setEntry`
   write is clocked at the rising edge of cycle N and becomes visible to
   Rename reads at the start of cycle N+1.
2. **FreeList free:** The `cmt_fl_free_req_valid` signal and physical
   register number are computed combinationally from the commit results
   and asserted in cycle N, but the FreeList entry only becomes available
   for Rename allocation at the start of cycle N+1 (same as the RenameMap
   update).

Since both the RenameMap update and the FreeList update become visible to
Rename at the same cycle boundary (start of cycle N+1), there is no
ordering hazard: Rename will see the updated architectural mapping before
or simultaneously with the freed register becoming available. If a Rename
allocation in cycle N+1 targets the same architectural register, it will
read the new mapping (from the committed instruction) and allocate a
different physical register.

**Critical implementation note:** The FreeList must NOT combinationally
propagate the freed register to a Rename allocation within the same cycle
N. The free must be registered. This is satisfied by two mechanisms
depending on the reclamation path:
- **Commit-time frees** (normal path): The `cmt_fl_free_req_valid` signal
  and physical register number are computed combinationally in cycle N but
  the FreeList entry only becomes available at the start of cycle N+1
  (registered write port on the FreeList).
- **FIP drain frees** (squash recovery path): The freed register is written
  to the FIP buffer in cycle N and only becomes available for drain to the
  FreeList in cycle N+1 or later (registered write port on the FIP buffer).

**Buffer structure:** The `freeingInProgress` buffer is a per-thread FIFO
owned by Commit. Each entry is a `PhysRegIdWidth`-wide physical register
identifier. The FIFO has the following properties:
- **Width:** One `PhysRegIdWidth` entry per slot.
- **Depth:** `ROBSize × MaxDestRegs` entries per thread (worst case).
  In practice, `ROBSize × 2` entries per thread is sufficient for most ISAs
  (most instructions have ≤2 destination registers).
- **Write port:** `SquashWidth × MaxDestRegs` slots per cycle, written by
  Rename via the `cmt_fip_write_*` interface (Section 3.4.2). All slots in
  a given cycle target the same thread.
- **Read port:** Shares the `MaxWidth × MaxDestRegs` FreeList reclamation
  ports with commit-time frees (commit-time frees take priority). Remaining
  ports are used for drain.
- **Ownership:** Commit owns the buffer — it is **physically located within the
  Commit block**, not in Rename. Rename populates it during squash recovery via
  the `cmt_fip_write_*` interface (Section 3.4.2); Commit drains it to the
  FreeList when `squash_in_progress[tid]` is false. This ownership model
  consolidates all FreeList reclamation driving in Commit (see Section 7.3).

### 2.10 Interrupt Handling

In full-system mode, Commit checks for pending interrupts via
`propagateInterrupt()` at the start of each `commit()` call:

1. `interrupt = cpu->getInterrupts()` — polls the interrupt controller.
2. If an interrupt is pending, `toIEW->commitInfo[0].interruptPending = true`
   is set (becomes `bc_interrupt_pending[0]` on backward bus).

**Interrupt signal interface:**

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `int_controller_pending` | 1 | Interrupt Controller → Commit | Combinational | Interrupt controller has a pending interrupt. Polled at the start of each `commit()` call. Maps to `cpu->checkInterrupts(0)` at [commit.cc:750](file:///home/cp/gem5/src/cpu/o3/commit.cc#L750). |
| `int_controller_get` | FaultWidth | Interrupt Controller → Commit | Combinational | Returns the pending interrupt fault object. Maps to `cpu->getInterrupts()` at [commit.cc:736](file:///home/cp/gem5/src/cpu/o3/commit.cc#L736). |
| `int_controller_clear` | 1 | Commit → Interrupt Controller | Combinational | Acknowledge/clear the pending interrupt. Maps to `cpu->clearInterrupts(0)` at [commit.cc:930](file:///home/cp/gem5/src/cpu/o3/commit.cc#L930). |
| `int_process` | FaultWidth | Commit → CPU (ISA) | Combinational | Process the interrupt (update ISA state). Maps to `cpu->processInterrupts()` at [commit.cc:701](file:///home/cp/gem5/src/cpu/o3/commit.cc#L701). |

**Interrupt injection timing:** The interrupt is captured in
`propagateInterrupt()` at the start of `commit()` (step 0 in Section 4.1).
It is then checked inside the `commitInsts()` loop before each ROB head read
([commit.cc:927-937](file:///home/cp/gem5/src/cpu/o3/commit.cc#L927-L937)).
Both the interrupt capture and the interrupt check are **combinational with
respect to the commit loop** — they execute within the same clock cycle as the
commit loop, with no registered delay between `propagateInterrupt()` and
`handleInterrupt()`. If `canHandleInterrupts == true` and `cpu->instList.empty()`, the interrupt is
processed immediately — `cpu->processInterrupts()` updates ISA state, and a
trap squash event is generated. The interrupt is not delayed to a later cycle
once the conditions are met. If the conditions are not met (instructions still
in flight or delayed-commit microop at the head), the interrupt remains pending
and is re-checked on the next iteration/cycle.

**Interrupt processing** (`handleInterrupt()` at
[commit.cc:669-719](file:///home/cp/gem5/src/cpu/o3/commit.cc#L669-L719)):
- Requires `canHandleInterrupts == true` (no delayed-commit microops in flight)
  and `cpu->instList.empty()` (all instructions from **all threads** retired —
  see cross-thread dependency note below).
- Calls `cpu->processInterrupts(cpu->getInterrupts())`.
- Sets `commitStatus[0] = TrapPending`.
- Generates a trap squash event via `generateTrapEvent(0, interrupt)`.
- Sets `bc_clear_interrupt[0]` to acknowledge interrupt handling.

**Interrupt cleared by requester:** If the interrupt was pending when
`propagateInterrupt()` captured it, but is no longer asserted when
`handleInterrupt()` checks (`!cpu->checkInterrupts(0)`), then
`bc_clear_interrupt[0]` is set to restart fetching from the original path,
`interrupt` is cleared to `NoFault`, and `avoidQuiesceLiveLock` is set to
`true` ([commit.cc:672-678](file:///home/cp/gem5/src/cpu/o3/commit.cc#L672-L678)).

**Interrupt check inside `commitInsts()` loop:** At the top of each iteration
of the commit loop, if `interrupt != NoFault`, `handleInterrupt()` is called
(or the interrupt is postponed if inside an HTM transaction). This check
occurs before the ROB head read
([commit.cc:927-937](file:///home/cp/gem5/src/cpu/o3/commit.cc#L927-L937)).

**Live-lock avoidance**: If an interrupt was previously pending but was cleared
by a masking change, `avoidQuiesceLiveLock` is set. On the next interrupt
enable + pending condition, a `squashAfter` is forced to ensure the interrupt
is handled ([commit.cc:1090-1092](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1090-L1092)).

**SMT limitation:** In gem5, interrupt handling is restricted to thread 0.
`interrupt` is a global variable ([commit.hh:420](file:///home/cp/gem5/src/cpu/o3/commit.hh#L420)),
`canHandleInterrupts` is global ([commit.hh:450](file:///home/cp/gem5/src/cpu/o3/commit.hh#L450)),
and `handleInterrupt()` only processes thread 0
([commit.cc:683](file:///home/cp/gem5/src/cpu/o3/commit.cc#L683)). A hardware
implementation targeting full SMT interrupt support must extend the interrupt
interface to be per-thread: `interrupt[MaxThreads]`, `canHandleInterrupts[MaxThreads]`,
and per-thread `avoidQuiesceLiveLock[MaxThreads]`. The interrupt controller
interface (Section 2.10) must also be extended to support per-thread interrupt
polling and acknowledgment.

**Cross-thread `instList.empty()` dependency:** In gem5, `cpu->instList`
([cpu.hh:394](file:///home/cp/gem5/src/cpu/o3/cpu.hh#L394)) is a single
global list containing in-flight instructions from **all threads**, not just
thread 0. This means `handleInterrupt()` on thread 0 cannot proceed until
**all** threads have drained their in-flight instructions — even if thread 0's
ROB is empty, an interrupt is blocked while any other thread has instructions
in flight. For a hardware implementation, this translates to a global
`all_threads_rob_empty ∧ all_threads_no_stores_to_wb` condition (or
equivalently, the logical OR of all threads' `bc_rob_empty` signals must be
asserted). The SMT interrupt extension below proposes per-thread `instList`
equivalents, but the cross-thread drain requirement remains — a hardware
implementation must decide whether to preserve gem5's global drain semantics
(wait for all threads) or adopt per-thread drain semantics (allow interrupt
handling when only the interrupting thread is quiescent), which is a
design-time deviation from gem5 behavior.

**SMT interrupt extension (optional):** For hardware implementations
targeting full SMT with per-thread interrupt support, the following
modifications are required:

| Signal/Variable | Current (thread 0 only) | Extended (per-thread) |
|-----------------|------------------------|----------------------|
| `interrupt` | Global `Fault` | `interrupt[MaxThreads]` — per-thread captured fault |
| `canHandleInterrupts` | Global `bool` | `canHandleInterrupts[MaxThreads]` — per-thread enable |
| `avoidQuiesceLiveLock` | Global `bool` | `avoidQuiesceLiveLock[MaxThreads]` — per-thread live-lock guard |
| `int_controller_pending` | `cpu->checkInterrupts(0)` | `int_controller_pending[MaxThreads]` — per-thread poll |
| `int_controller_get` | `cpu->getInterrupts()` | `int_controller_get[MaxThreads]` — per-thread fault |
| `int_controller_clear` | `cpu->clearInterrupts(0)` | `int_controller_clear[MaxThreads]` — per-thread ack |
| `bc_interrupt_pending` | `[MaxThreads]` (only [0] used) | `[MaxThreads]` — all threads active |
| `bc_clear_interrupt` | `[MaxThreads]` (only [0] used) | `[MaxThreads]` — all threads active |

The `handleInterrupt()` logic is replicated per-thread: each thread's
interrupt is checked independently at the top of the commit loop, and the
per-thread `canHandleInterrupts[tid]` and `instList.empty()` conditions
are evaluated separately. The SMT commit policy (Section 2.8) already
selects one thread per cycle, so at most one interrupt is processed per
cycle. This extension is optional — single-thread or thread-0-only designs
can use the current global interface without modification.

**Area cost estimate:** The per-thread interrupt extension adds approximately
`MaxThreads × (FaultWidth + 3)` bits of state (per-thread `interrupt` fault
register + `canHandleInterrupts` + `avoidQuiesceLiveLock` + `int_controller_pending`).
For a 4-thread SMT design with `FaultWidth = 8` bits, this is approximately
44 bits. The interrupt controller interface (`int_controller_get`,
`int_controller_clear`) is a port replication, not additional state — the
area cost is in the wiring and muxing, estimated at `O(MaxThreads)` additional
mux inputs per interrupt controller port. This is negligible compared to the
ROB and RenameMap area.

**`drainImminent` interrupt disable:** When `drainImminent` is asserted
([commit.cc:1054](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1054)),
Commit must deassert `bc_interrupt_pending[tid]` on the backward bus,
even if a previously latched interrupt is still pending in the `interrupt`
register. This prevents Fetch from stalling on an interrupt that will not
be serviced until after the drain completes. Logic:

```
bc_interrupt_pending[tid] = interrupt.valid[tid]
                            && !drainImminent
                            && commitStatus[tid] != TrapPending
```

After the drain completes and `drainImminent` is deasserted,
`propagateInterrupt()` will re-evaluate on the next cycle. If the
interrupt is still asserted by the interrupt controller, a new
`propagateInterrupt()` call will latch it and `bc_interrupt_pending`
will be re-asserted. In gem5, `drainImminent` is global (not per-thread)
because drain requires all threads to reach quiescent state. The
per-thread extension above applies the same logic to each thread
independently: `bc_interrupt_pending[tid]` is gated by the global
`drainImminent` signal.

### 2.11 Key State Variables

| Variable | Scope | Description | gem5 Source |
|----------|-------|-------------|-------------|
| `interrupt` | Global (thread 0 only) | Captured interrupt fault from `cpu->getInterrupts()`. `NoFault` when no interrupt is pending. | [commit.hh:420](file:///home/cp/gem5/src/cpu/o3/commit.hh#L420) |
| `avoidQuiesceLiveLock` | Global | Set when an interrupt was pending but cleared before handling. Forces `squashAfter` on next interrupt enable to prevent live-lock. | [commit.hh:456](file:///home/cp/gem5/src/cpu/o3/commit.hh#L456) |
| `canHandleInterrupts` | Global (thread 0 only) | `true` when the last committed instruction is not a delayed-commit microop. Updated each commit: `canHandleInterrupts = !head_inst->isDelayedCommit()`. | [commit.hh:450](file:///home/cp/gem5/src/cpu/o3/commit.hh#L450) |
| `wroteToTimeBuffer` | Global | Records whether Commit wrote to the backward bus this cycle. Used by the CPU to determine if it can deschedule due to inactivity. | [commit.hh:355](file:///home/cp/gem5/src/cpu/o3/commit.hh#L355) |
| `drainPending` | Global | Set by `drain()` to request pipeline drain at the next instruction boundary. | [commit.hh:405](file:///home/cp/gem5/src/cpu/o3/commit.hh#L405) |
| `drainImminent` | Global | Set after `squashAfter` is issued for drain. Indicates interrupts are disabled and pipeline is being flushed. Cleared by `drainResume()`. | [commit.hh:412](file:///home/cp/gem5/src/cpu/o3/commit.hh#L412) |
| `youngestSeqNum[MaxThreads]` | Per-thread | Sequence number of the youngest valid instruction in the ROB. Updated on ROB insertion and squash. Used for IEW squash age guard. **Dual-writer note:** Both Commit (on squash, Section 2.4.3) and Rename (on ROB insertion) write this variable. The canonical ownership and arbitration protocol is documented in Section 7.5. | [commit.hh:428](file:///home/cp/gem5/src/cpu/o3/commit.hh#L428) |
| `lastCommittedSeqNum[MaxThreads]` | Per-thread | Sequence number of the last committed instruction. Updated on each commit. Used by `squashAll()` when ROB is empty. | [commit.hh:431](file:///home/cp/gem5/src/cpu/o3/commit.hh#L431) |
| `squash_in_progress[MaxThreads]` | Per-thread | Derived from `commitStatus[tid] == ROBSquashing`. True while the ROB is actively squashing (between squash initiation and `rob->isDoneSquashing(tid)` returning true). Used as the drain condition for `freeingInProgress` buffer (Section 2.9) — when false, the squash is confirmed complete and Commit can drain buffered physical registers to the FreeList. In gem5, the equivalent check is `fromCommit->commitInfo[tid].robSquashing` read by Rename; this spec internalizes it as a Commit-local flag since Commit itself produces `robSquashing`. | Derived from `commitStatus[tid]` at [commit.hh:108](file:///home/cp/gem5/src/cpu/o3/commit.hh#L108) |
| `noSquashFromTC[MaxThreads]` | Per-thread | Temporarily set to `true` during trap execution and interrupt processing to prevent state updates from triggering TC squashes. Cleared after the critical section. | `thread[tid]->noSquashFromTC` at [commit.cc:691,1210,1223](file:///home/cp/gem5/src/cpu/o3/commit.cc#L691) |
| `committedStores[MaxThreads]` | Per-thread | Per-thread flip-flop: set when a store or atomic instruction commits ([commit.cc:1287-1288](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1287-L1288)); cleared at the start of each tick ([commit.cc:613](file:///home/cp/gem5/src/cpu/o3/commit.cc#L613)). Participates in the `emptyROB` four-way conjunction (Section 2.7) to prevent a race where the ROB empties on the same cycle a store commits. Not an interface signal — internal to Commit. Affects `bc_rob_empty` output. | [commit.hh:437](file:///home/cp/gem5/src/cpu/o3/commit.hh#L437) |

### 2.12 HTM Support (Omitted)

Hardware Transactional Memory (HTM) support in gem5 includes tracking
transaction nesting depth (`htmStarts`/`htmStops` counters), converting faults
within transactions to `GenericHtmFailureFault`, and postponing interrupts
during transactions. These mechanisms are out of scope for this specification.
A hardware implementation targeting HTM must extend the commit logic with
transaction-aware fault handling and interrupt postponement.

**Key C++ HTM references for future extension:**
- Transaction nesting depth update: [commit.cc:996-1008](file:///home/cp/gem5/src/cpu/o3/commit.cc#L996-L1008)
  (`isHtmStart()`/`isHtmStop()` increment/decrement `htmStarts`/`htmStops`)
- Fault conversion within transaction: [commit.cc:1166-1178](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1166-L1178)
  (non-HTM faults converted to `GenericHtmFailureFault` with `HtmFailureFaultCause::EXCEPTION`)
- Interrupt postponement during transaction: [commit.cc:929-933](file:///home/cp/gem5/src/cpu/o3/commit.cc#L929-L933)
  (`executingHtmTransaction()` check before `handleInterrupt()`)
- Transaction state assertion: [commit.cc:1000-1004](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1000-L1004)
  (`inHtmTransactionalState()` consistency check)
- HTM state variables: `htmStarts[MaxThreads]`, `htmStops[MaxThreads]` at
  [commit.hh:462-463](file:///home/cp/gem5/src/cpu/o3/commit.hh#L462-L463)
- HTM reset: `resetHtmStartsStops(tid)` at [commit.hh:203-204](file:///home/cp/gem5/src/cpu/o3/commit.hh#L203-L204)

gem5 source: [commit.cc:929-933,1166-1178,996-1008](file:///home/cp/gem5/src/cpu/o3/commit.cc#L929).

### 2.13 Startup Initialization

On `startupStage()`, Commit broadcasts initial ROB state to earlier stages:
`usedROB = true`, `freeROBEntries = rob->numFreeEntries(tid)`, and
`emptyROB = true` for all threads. This ensures Rename and other stages have
correct ROB occupancy information from cycle 0
([commit.cc:287-304](file:///home/cp/gem5/src/cpu/o3/commit.cc#L287-L304)).

### 2.14 Hardware Reset / Initialization Sequence

On hardware reset (power-on or warm reset), all Commit state variables must
be initialized to their reset values. The C++ constructor at
[commit.cc:136-151](file:///home/cp/gem5/src/cpu/o3/commit.cc#L136-L151)
and `clearStates()` at [commit.cc:307-325](file:///home/cp/gem5/src/cpu/o3/commit.cc#L307-L325)
define the initialization values:

| Variable | Reset Value | Notes |
|----------|-------------|-------|
| `commitStatus[tid]` | `Idle` | All threads start idle ([commit.cc:137](file:///home/cp/gem5/src/cpu/o3/commit.cc#L137)) |
| `changedROBNumEntries[tid]` | `false` | No ROB changes yet ([commit.cc:138](file:///home/cp/gem5/src/cpu/o3/commit.cc#L138)) |
| `trapSquash[tid]` | `false` | No trap squash pending ([commit.cc:139](file:///home/cp/gem5/src/cpu/o3/commit.cc#L139)) |
| `tcSquash[tid]` | `false` | No TC squash pending ([commit.cc:140](file:///home/cp/gem5/src/cpu/o3/commit.cc#L140)) |
| `squashAfterInst[tid]` | `NULL` | No buffered squashAfter ([commit.cc:141](file:///home/cp/gem5/src/cpu/o3/commit.cc#L141)). In hardware, stored as `squashAfterSeqNum[tid]` (64-bit) + `squashAfterPC[tid]` (ISA-dependent) — see Section 2.6 holding register specification. |
| `pc[tid]` | ISA-specific reset PC | From `params.isa[0]->newPCState()` ([commit.cc:142](file:///home/cp/gem5/src/cpu/o3/commit.cc#L142)) |
| `youngestSeqNum[tid]` | `0` | No instructions in ROB ([commit.cc:143](file:///home/cp/gem5/src/cpu/o3/commit.cc#L143)) |
| `lastCommittedSeqNum[tid]` | `0` | No committed instructions ([commit.cc:144](file:///home/cp/gem5/src/cpu/o3/commit.cc#L144)) |
| `trapInFlight[tid]` | `false` | No trap in flight ([commit.cc:145](file:///home/cp/gem5/src/cpu/o3/commit.cc#L145)) |
| `committedStores[tid]` | `false` | No stores committed ([commit.cc:146](file:///home/cp/gem5/src/cpu/o3/commit.cc#L146)) |
| `checkEmptyROB[tid]` | `false` | No empty ROB check pending ([commit.cc:147](file:///home/cp/gem5/src/cpu/o3/commit.cc#L147)) |
| `interrupt` | `NoFault` | No interrupt pending ([commit.cc:152](file:///home/cp/gem5/src/cpu/o3/commit.cc#L152)) |
| `canHandleInterrupts` | `true` | Interrupts enabled by default ([commit.cc:117](file:///home/cp/gem5/src/cpu/o3/commit.cc#L117)) |
| `avoidQuiesceLiveLock` | `false` | No prior interrupt pending ([commit.cc:118](file:///home/cp/gem5/src/cpu/o3/commit.cc#L118)) |
| `drainPending` | `false` | No drain requested ([commit.cc:114](file:///home/cp/gem5/src/cpu/o3/commit.cc#L114)) |
| `drainImminent` | `false` | No drain imminent ([commit.cc:115](file:///home/cp/gem5/src/cpu/o3/commit.cc#L115)) |
| `wroteToTimeBuffer` | `false` | No backward bus write yet |
| `_status` (overall) | `Active` | Commit starts active ([commit.cc:126](file:///home/cp/gem5/src/cpu/o3/commit.cc#L126)) |
| `_nextStatus` | `Inactive` | Will be updated on first tick ([commit.cc:127](file:///home/cp/gem5/src/cpu/o3/commit.cc#L127)) |
| `htmStarts[tid]` / `htmStops[tid]` | `0` | No HTM transaction nesting |

**`_status` / `_nextStatus` hardware mapping:** The C++ code maintains two
overall commit status variables: `_status` (current) and `_nextStatus`
(computed during `commit()` and copied to `_status` at the end of `tick()`).
In hardware, this maps to a single registered state register with a
combinational next-state function. The register is updated at the end of
each cycle (rising clock edge). The two C++ variables are an artifact of
the software simulation model — hardware uses the standard registered
state pattern: `status <= next_status` at the clock edge. The `Active`
state means Commit has activity this cycle; `Inactive` means no activity
(and the CPU may deschedule). The transition to `Inactive` occurs when
`wroteToTimeBuffer == false` and no threads are in `ROBSquashing` state.

**Reset sequence in hardware:**

**Power-on reset (cold reset):** All state is undefined before reset. The
following sequence applies:
1. Assert hardware reset signal (synchronous or asynchronous).
2. All registers above take their reset values on the next rising clock edge.
3. The ROB is emptied (head = tail = 0 for all threads).
4. The `freeingInProgress` FIFO is cleared for all threads.
5. The RenameMap is initialized to identity mappings (archReg → physReg[0]).
6. The FreeList is initialized with all physical registers except those
   mapped by the identity RenameMap.
7. On the first cycle after reset deassertion, `startupStage()` broadcasts
   initial ROB state (`usedROB`, `freeROBEntries`, `emptyROB`) to earlier
   stages via the backward bus (Section 2.13).

**Warm reset (context switch / thread removal):** Architectural state may
need to be preserved for other threads. The following sequence applies:
1. Only the per-thread state for the removed thread is reset (equivalent to
   `clearStates(tid)` at [commit.cc:307-325](file:///home/cp/gem5/src/cpu/o3/commit.cc#L307-L325)).
2. The ROB entries for the removed thread are freed.
3. The `freeingInProgress` FIFO for the removed thread is drained before
   clearing (to avoid leaking physical registers to the FreeList that are
   still referenced by other threads' RenameMap entries).
4. Backward bus entries for the removed thread's slot are cleared.
5. Other threads' state is not affected.

**Thread removal (`clearStates`):** When a thread is removed (e.g., on
context switch), `clearStates(tid)` at [commit.cc:307-325](file:///home/cp/gem5/src/cpu/o3/commit.cc#L307-L325)
resets all per-thread state for that thread and clears its backward bus
entries across all TimeBuffer slots. In hardware, this is equivalent to
resetting the per-thread registers listed above and asserting the backward
bus clear for the removed thread's slot.

---

## 3. Interfaces

**Key interface design note — `cmt_map_is_commit` global qualifier:** The
`cmt_map_is_commit` signal (Section 3.3.1) is a 1-bit **global cycle
qualifier**, not a per-slot signal. In any given cycle, either all
`setEntry` operations on the RenameMap are commit updates (Commit driving
`cmt_map_set_req_valid`) or all are squash-recovery updates (Rename driving
`rmap_set_*`), never both simultaneously for the same thread. This
distinction is critical for RenameMap port arbitration — the single bit
selects whether both speculative and architectural maps are updated
(commit) or only the speculative map (squash recovery).

**Sequencing constraint:** Commit's `setEntry` operations always complete
before any squash-recovery `setEntry` operations begin for the same thread.
This is guaranteed by the commit flow: when a squash is detected at the
start of `commit()` (Section 2.4), `commitStatus[tid]` transitions to
`ROBSquashing`, which prevents the commit loop from executing
(Section 4.1 step 1 — the `num_squashing_threads` gate). Squash-recovery
`setEntry` calls (driven by Rename during the ROB walk) only begin after
the commit loop has terminated for that thread. Therefore, in any given
cycle, at most one source drives the RenameMap `setEntry` ports for a
given thread, and the `cmt_map_is_commit` qualifier unambiguously identifies
which source is active.

**Top-level spec signal consistency note:** The following signals defined in
this block spec are missing or have incorrect dimensions in the top-level spec
(HW_Friendly_O3_Architecture_Spec.md) and should be added in a future update:

| Signal | Block Spec Section | Top-Level Spec Section | Gap (Resolved) |
|--------|-------------------|----------------------|-----|
| `rob_clear_can_commit_req` | 3.2.1 | 3.3.12 | **Resolved:** Added to Commit → ROB table |
| `rob_clear_can_commit_thread` | 3.2.1 | 3.3.12 | **Resolved:** Added to Commit → ROB table |
| `cmt_map_set_req_valid` | 3.3.1 | 3.3.13 | **Resolved:** Width updated to `[commitWidth × MaxDestRegs]` |
| `cmt_map_arch_reg` | 3.3.1 | 3.3.13 | **Resolved:** Width updated to `RegIdWidth × commitWidth × MaxDestRegs` |
| `cmt_map_phys_reg` | 3.3.1 | 3.3.13 | **Resolved:** Width updated to `PhysRegIdWidth × commitWidth × MaxDestRegs` |
| `bc_non_spec_seqnum` | 3.5.4 | 3.2.1 (IEW) | **Resolved:** Present in IEW section |
| `bc_strictly_ordered_load` | 3.5.4 | 3.2.1 (IEW) | **Resolved:** Present in IEW section |
| `bc_strictly_ordered` | 3.5.4 | 3.2.1 (IEW) | **Resolved:** Present in IEW section |
| `cmt_fip_write_valid` | 3.4.2 | 3.3.14 | **Resolved:** Added to Rename → Commit (FIP buffer population) table |
| `cmt_fip_write_phys_reg` | 3.4.2 | 3.3.14 | **Resolved:** Added to Rename → Commit (FIP buffer population) table |
| `cmt_fip_write_thread` | 3.4.2 | 3.3.14 | **Resolved:** Added to Rename → Commit (FIP buffer population) table |
| `bc_squash_inst` | 3.5.1 | 3.2.1 (Fetch) | **Resolved:** Description updated — now correctly states `bc_squash_inst` is set for all IEW-originated squashes including branch mispredicts, with guidance to prefer `bc_mispredict_inst` for branch-specific handling. |
| `cmt_map_is_commit` | 3.3.1 | 3.3.13 | **Resolved:** Granularity now explicitly specified as a global cycle qualifier (1 bit for all slots), not per-slot. |
| Top-level spec Section 2.7 | 7.1 | 2.7 | **Resolved:** Reclamation description updated to reflect direct Commit→FreeList deviation. |
| Top-level spec Section 3.3.14 | 2.9, 7.3 | 3.3.14 | **Resolved:** FIP buffer location now definitively specified as physically located in Commit, not ambiguous. |
### 3.1 IEW → Commit Forward Bus: `iew_to_commit`

Replaces gem5 `TimeBuffer<IEWStruct>`. Signal prefix: `ic_`.
Carries **only squash signals** — instruction completion is via WB→ROB direct
update (Section 3.3.22 of the top-level spec; see also ROB block spec Section 3.4
for the `wb_rob_update_*` interface).

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `ic_squash[MaxThreads]` | MaxThreads | IEW → Commit | Registered (1 cycle) | Squash request valid flag | `IEWStruct.squash` at [comm.hh](file:///home/cp/gem5/src/cpu/o3/comm.hh) |
| `ic_mispredict_inst[MaxThreads]` | BranchInfoWidth | IEW → Commit | Registered (1 cycle) | Branch mispredict discriminator. Non-null = branch mispredict; null = memory violation | `IEWStruct.mispredictInst` |
| `ic_next_pc[MaxThreads]` | PCStateWidth | IEW → Commit | Registered (1 cycle) | Corrected PC state after mispredict | `IEWStruct.pc` |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | IEW → Commit | Registered (1 cycle) | Squash all younger than this seqNum | `IEWStruct.squashedSeqNum` |
| `ic_include_squash_inst[MaxThreads]` | MaxThreads | IEW → Commit | Registered (1 cycle) | Include squash-causing instruction in squash | `IEWStruct.includeSquashInst` |
| `ic_branch_taken[MaxThreads]` | MaxThreads | IEW → Commit | Registered (1 cycle) | Actual branch direction. Only valid for branch mispredict squash. | `IEWStruct.branchTaken` |

**`iew_to_commit` pipeline register timing diagram:**

```
Cycle:          N           N+1         N+2
                ┌───┐   ┌───┐       ┌───┐
clk             │   │   │   │       │   │
                └───┘   └───┘       └───┘

                        ┌───┐
IEW detects     ────────┤ S │  (branch mispredict detected;
mispredict              └───┘   ic_squash[tid] asserted
                                combinationally from IEW state)

                        ┌───────────┐
Forward register ──────┤  capture  ├─────  (rising edge of cycle N
at IEW→Commit           └───────────┘     latches the ic_squash value)

                                ┌───┐
Commit samples  ───────────────┤ R │  (Commit reads the registered
ic_squash[tid]                  └───┘   value at start of commit())
```

- **Cycle N**: IEW detects a branch mispredict and asserts `ic_squash[tid]`
  combinationally from its internal state.
- **Cycle N rising edge**: The forward register at the IEW→Commit boundary
  captures `ic_squash[tid]` and all associated signals (`ic_mispredict_inst`,
  `ic_next_pc`, `ic_squash_seqnum`, `ic_include_squash_inst`, `ic_branch_taken`).
- **Cycle N+1 start**: Commit samples the registered values during the squash
  check phase (Section 4.1 step 1). The `iewToCommitDelay = 1` cycle latency
  is modeled by this pipeline register.

This timing applies to all signals in the `iew_to_commit` interface — they are
all registered at the IEW→Commit boundary with 1-cycle latency.

> **Minimum latency requirement:** `iewToCommitDelay ≥ 1` is a hard
> requirement for this spec's combinational backward bus model. The backward
> bus signals (Section 3.5) are combinational from Commit's output to the
> consuming stages' input within the same cycle. If `iewToCommitDelay = 0`,
> a signal could propagate from IEW through Commit's combinational logic and
> back to IEW on the backward bus within a single cycle, creating a
> combinational loop. The 1-cycle forward bus latency breaks this loop by
> ensuring that IEW's input from Commit always reflects the **previous**
> cycle's commit state.

### 3.2 Commit ↔ ROB Interface

Section 3.3.12 of the top-level spec.

#### 3.2.1 Commit → ROB (request)

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `rob_read_head_req` | 1 | Commit → ROB | Combinational | Read head instruction | `rob->readHeadInst(tid)` at [rob.hh:129](file:///home/cp/gem5/src/cpu/o3/rob.hh#L129) |
| `rob_read_head_thread` | ThreadIdWidth | Commit → ROB | Combinational | Thread ID for head read | — |
| `rob_retire_req` | 1 | Commit → ROB | Combinational | Retire head instruction(s) | `rob->retireHead(tid)` at [rob.hh:154](file:///home/cp/gem5/src/cpu/o3/rob.hh#L154) |
| `rob_retire_thread` | ThreadIdWidth | Commit → ROB | Combinational | Thread ID for retire | — |
| `rob_retire_count` | log2(commitWidth+1) | Commit → ROB | Combinational | Number of instructions to retire (up to `commitWidth`) | — |
| `rob_squash_req` | 1 | Commit → ROB | Combinational | Squash request | `rob->squash(seqNum, tid)` |
| `rob_squash_seqnum` | SeqNumWidth | Commit → ROB | Combinational | Squash all younger than this | — |
| `rob_squash_thread` | ThreadIdWidth | Commit → ROB | Combinational | Thread ID for squash | — |
| `rob_find_req` | 1 | Commit → ROB | Combinational | Find instruction by seqNum | `rob->findInst(tid, seqNum)` at [commit.cc:836](file:///home/cp/gem5/src/cpu/o3/commit.cc#L836) |
| `rob_find_thread` | ThreadIdWidth | Commit → ROB | Combinational | Thread ID for find | — |
| `rob_find_seqnum` | SeqNumWidth | Commit → ROB | Combinational | Sequence number to find | — |
| `rob_clear_can_commit_req` | 1 | Commit → ROB | Combinational | Clear `canCommit` flag on the head ROB entry. Used when a non-speculative instruction at the ROB head is scheduled for execution — prevents re-attempting commit until the instruction executes and writeback re-asserts `canCommit` via the WB→ROB path. Maps to `head_inst->clearCanCommit()` at [commit.cc:1145](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1145). | — |
| `rob_clear_can_commit_thread` | ThreadIdWidth | Commit → ROB | Combinational | Thread ID for clear canCommit | — |

**Timing note on `rob_find_req` → `rob_find_inst`:** The `rob_find_req`/`rob_find_inst` pair is used during IEW-originated squash processing to locate the squash-triggering instruction by seqNum (Section 2.4.3). In the C++ implementation, `rob->findInst()` is a linear scan of the ROB array. In hardware, the actual latency depends on the ROB's internal organization: (1) if the ROB is implemented as a CAM with seqNum tags, the lookup is combinational and completes within one cycle; (2) if the ROB is implemented as a SRAM with sequential scan, the lookup may require multiple cycles. This spec assumes a CAM-based ROB where `rob_find_inst` is available combinationally in the same cycle as `rob_find_req`. If a multi-cycle ROB lookup is used, the squash processing pipeline must be extended with a wait state (see Section 5.1, `ROBSquashing` state).

#### 3.2.2 ROB → Commit (response)

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `rob_head_inst` | DynInstWidth | ROB → Commit | Combinational | Head instruction data | `rob->readHeadInst(tid)` |
| `rob_head_ready` | 1 | ROB → Commit | Combinational | Head instruction ready to commit | `rob->isHeadReady(tid)` at [rob.hh:160](file:///home/cp/gem5/src/cpu/o3/rob.hh#L160) |
| `rob_head_valid` | 1 | ROB → Commit | Combinational | Head instruction exists (ROB not empty) | `!rob->isEmpty(tid)` |
| `rob_retire_ack` | 1 | ROB → Commit | Combinational | Retire acknowledged | — |
| `rob_retire_count_actual` | log2(commitWidth+1) | ROB → Commit | Combinational | Number of instructions actually retired this cycle. **Note:** In gem5, `retireHead()` retires exactly one instruction per call with no multi-retire acknowledgment. This signal is provided for hardware debug/observability but is not required for flow control — Commit tracks the retire count internally via `num_committed` in the commit loop. A hardware implementation may omit this signal if area budget is constrained. | — |
| `rob_squash_ack` | 1 | ROB → Commit | Combinational | Squash completed | — |
| `rob_find_inst` | DynInstWidth | ROB → Commit | Combinational | Found instruction | — |
| `rob_can_commit` | 1 | ROB → Commit | Combinational | Some head is committable | — |
| `rob_free_entries` | log2(ROBSize+1) | ROB → Commit | Combinational | Free ROB entries (per thread) | `rob->numFreeEntries(tid)` |

### 3.3 Commit ↔ RenameMap Interface

Section 3.3.13 of the top-level spec.

#### 3.3.1 Commit → RenameMap (update committed mapping)

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `cmt_map_set_req_valid[commitWidth × MaxDestRegs]` | commitWidth × MaxDestRegs | Commit → RenameMap | Combinational | Per-destination set committed mapping (array: one valid per dest register per commit slot; up to `commitWidth × MaxDestRegs` setEntry ops per cycle). Slot `(w, d)` corresponds to the `d`-th destination register of the `w`-th committing instruction. Only the first `num_committed × MaxDestRegs` slots are active in a given cycle; remaining slots are inactive. | `renameMap[tid]->setEntry()` at [rename_map.hh:135](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L135) |
| `cmt_map_arch_reg[commitWidth × MaxDestRegs]` | RegIdWidth × commitWidth × MaxDestRegs | Commit → RenameMap | Combinational | Architectural register (flattened index), one per dest per commit slot | `flattenedDestIdx(i)` |
| `cmt_map_phys_reg[commitWidth × MaxDestRegs]` | PhysRegIdWidth × commitWidth × MaxDestRegs | Commit → RenameMap | Combinational | Physical register (committed mapping), one per dest per commit slot | `renamedDestIdx(i)` |
| `cmt_map_is_commit` | 1 | Commit → RenameMap | Combinational | When asserted, this `setEntry()` is a commit update — update both speculative and architectural (commit) maps. This signal is **only** driven by Commit. Rename's `setEntry()` calls during normal operation use the `rmap_set_*` interface (RenameMap block spec Section 3.2.2), which updates only the speculative map. The `cmt_map_is_commit` signal distinguishes Commit's `setEntry()` calls (which must update both maps) from Rename's squash-recovery `setEntry()` calls (which update only the speculative map). See RenameMap block spec Section 3.2.1. **Granularity:** This is a **global cycle qualifier** (1 bit for all slots), not a per-slot signal. In any given cycle, either all `setEntry` operations are commit updates (Commit driving `cmt_map_set_req_valid`) or all are squash-recovery updates (Rename driving `rmap_set_*`), never both simultaneously for the same thread. This matches the gem5 behavior where Commit and Rename use separate code paths and never call `setEntry()` in the same cycle for the same thread. | — |

#### 3.3.2 RenameMap → Commit (response)

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `cmt_map_set_ack` | 1 | RenameMap → Commit | Combinational | Set mapping acknowledged | — |

**Granularity:** Up to `commitWidth × MaxDestRegs` setEntry operations per cycle,
one per destination register per committing instruction. The loop at
[commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265)
iterates over all destination registers for each instruction; with the commit
loop unrolled to `commitWidth` stages, this produces `commitWidth × MaxDestRegs`
total setEntry operations. Slots are grouped by instruction: slots
`[w*MaxDestRegs, (w+1)*MaxDestRegs)` belong to the `w`-th committing
instruction. Individual slots may be invalidated by the
`numDestRegs() < MaxDestRegs` condition (sparse valid pattern within a group).

**Area budget note:** Each active slot in `cmt_map_set_req_valid[commitWidth × MaxDestRegs]`
drives a RenameMap `setEntry()` port, which writes both the speculative and
architectural map SRAMs. For a 4-wide / 2-dest design, this is 8 setEntry
ports — each requiring a comparator (arch reg match), a SRAM write driver, and
routing to the correct map entry. For an 8-wide / 2-dest design, this doubles
to 16 ports. The RenameMap SRAM must support this many write ports, which
directly impacts its area and timing. A hardware implementation should evaluate
whether time-multiplexing the setEntry ports (e.g., two half-cycle writes per
port) can reduce the physical port count at the cost of reduced per-cycle
bandwidth.

> **Time-multiplexing threshold guideline:** Consider time-multiplexing the
> RenameMap setEntry ports when `commitWidth × MaxDestRegs > 8`. Below this
> threshold, the SRAM write port overhead is typically manageable with a
> standard multi-port SRAM. Above it, the area and timing impact of
> `commitWidth × MaxDestRegs` write ports (e.g., 16 ports for 8-wide/2-dest)
> justifies the half-cycle time-multiplexing overhead. The time-multiplexed
> implementation splits each cycle into two phases: phase 1 writes the first
> `ceil(commitWidth × MaxDestRegs / 2)` entries, phase 2 writes the remainder.
> This halves the physical port count at the cost of a tighter half-cycle
> timing constraint on the SRAM write path.

### 3.4 Commit ↔ FreeList Interface

Section 3.3.14 of the top-level spec.

#### 3.4.1 Commit → FreeList (reclamation)

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `cmt_fl_free_req_valid[MaxWidth × MaxDestRegs]` | MaxWidth × MaxDestRegs | Commit → FreeList | Combinational | Per-slot free a physical register. Commit internally multiplexes commit-time frees (priority) and `freeingInProgress` drain onto these ports (see Section 2.9). | `freeList->addReg(prevPhysReg)` via `removeFromHistory()` at [rename.cc:1030](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1030) |
| `cmt_fl_free_phys_reg[MaxWidth × MaxDestRegs]` | PhysRegIdWidth × MaxWidth × MaxDestRegs | Commit → FreeList | Combinational | Physical register to reclaim per slot. Class dispatch by `classValue()` — no explicit class signal needed. | — |

**Slot grouping:** The `MaxWidth × MaxDestRegs` slots are grouped by instruction.
Slot index `(w, d)` corresponds to the `d`-th destination register of the `w`-th
instruction (or `freeingInProgress` entry). For commit-time frees, only the first
`num_committed × MaxDestRegs` slots are active; the remaining slots are available
for `freeingInProgress` drain. All slots within a group belong to the same
instruction, but individual slots may be invalidated by the `newPhysReg != prevPhysReg`
guard (Section 2.3.3 step 3), resulting in sparse valid patterns within a group.

**Two reclamation paths:** Both paths use the Commit → FreeList vectorized reclamation interface
(`cmt_fl_free_req_valid[MaxWidth × MaxDestRegs]` / `cmt_fl_free_phys_reg[MaxWidth × MaxDestRegs]`).
Commit internally multiplexes both sources, with commit-time frees taking priority.

1. **Commit-time (immediate):** `prevPhysReg` freed when instruction commits.
   See Section 2.3.3 step 3 and FreeList block spec Section 2.4.1.
2. **Squash-time (delayed via `freeingInProgress`):** `newPhysReg` buffered
   during ROB walk, drained when squash completes — see Section 2.9 for the
   full protocol, including drain condition, drain rate, and buffer depth.

**Reclamation timing model:** The `cmt_fl_free_req_valid` / `cmt_fl_free_phys_reg`
signals are asserted combinationally within the Commit block's commit loop
(Section 4.1 step 4). The FreeList receives these signals in the same cycle
and adds the physical registers to its free pool **at the end of the cycle**
(registered write). Freed registers are therefore available for allocation by
Rename **in the next cycle**, not in the same cycle. There is no same-cycle
allocation-reclamation forwarding — if Commit frees a register in cycle N and
Rename needs it in cycle N, the register is not available until cycle N+1.
This matches gem5's behavior where `freeList->addReg()` is called within
`commitHead()` and the freed register is visible to Rename only on the next
`tick()` iteration.

#### 3.4.2 Rename → Commit `freeingInProgress` Population

Rename pushes squashed instructions' `newPhysReg` entries into the per-thread
`freeingInProgress` buffer during the ROB walk for squash recovery. The
population interface signals are vectorized to `SquashWidth × MaxDestRegs`
slots, one per destination register per ROB walk entry (matching the ROB squash
walk response bandwidth):

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `cmt_fip_write_valid[SquashWidth × MaxDestRegs]` | `SquashWidth × MaxDestRegs` | Rename → Commit | Combinational | Per-slot valid for writing a phys reg into `freeingInProgress`. Slot `(e, d)` corresponds to the `d`-th destination of the `e`-th ROB walk entry. Only asserted for entries where `newPhysReg != prevPhysReg`. | `rename.cc` doSquash path at [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966) |
| `cmt_fip_write_phys_reg[SquashWidth × MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Rename → Commit | Combinational | Physical register (`newPhysReg`) to push into `freeingInProgress` per slot | — |
| `cmt_fip_write_thread` | `ThreadIdWidth` | Rename → Commit | Combinational | Thread ID identifying which thread's `freeingInProgress` buffer receives this batch. All slots in a given cycle target the same thread (a squash walk is per-thread). | — |

These signals allow Rename to populate the buffer without directly accessing
the FreeList. Commit drains the buffer to the FreeList via the signals in
Section 3.4.1 when the squash is confirmed complete.

**`SquashWidth` vs. `RmapSquashWidth`:** The Commit spec uses `SquashWidth`
for the ROB walk width (number of entries processed per cycle during squash
recovery), which determines the FIP write port count (`SquashWidth ×
MaxDestRegs`). The RenameMap block spec uses `RmapSquashWidth` for the
RenameMap write-port count during squash recovery, which is decoupled from
the ROB walk width. The recommended default is `SquashWidth = RmapSquashWidth`,
but they may differ in implementations with port-constrained RenameMaps —
e.g., `SquashWidth = 8` with `RmapSquashWidth = 4` would process 8 ROB
entries per cycle but update only 4 RenameMap entries per cycle, requiring
multiple cycles for RenameMap recovery. In this case, the FIP write port
count should match `SquashWidth` (the ROB walk produces entries at this
rate), while the RenameMap recovery latency increases proportionally.

### 3.5 Backward Control Bus Signals Produced by Commit

Commit writes to the backward bus via `toIEW->commitInfo[tid]` in gem5.
These signals are combinational (same-cycle) on the backward bus — see
Section 4 for timing rationale.

**Signal → producing action cross-reference:** The following table maps each
backward bus signal to the Commit action that produces it, for quick lookup:

| Signal | Producing Action | Section |
|--------|-----------------|---------|
| `bc_done_seqnum` | Commit retire (step 7), squash (all types) | 2.3.3, 2.4.1–2.4.3 |
| `bc_branch_taken` | IEW-originated squash (branch mispredict) | 2.4.3 |
| `bc_interrupt_pending` | `propagateInterrupt()` at tick start | 2.10 |
| `bc_clear_interrupt` | Interrupt handling, interrupt cleared by requester | 2.10 |
| `bc_trap_pending` | `generateTrapEvent()` | 2.3.2 |
| `bc_commit_pc` | Commit retire (step 7), squash (all types) | 2.3.3, 2.4.1–2.4.3 |
| `bc_squash` | All squash types | 2.4.1–2.4.3 |
| `bc_rob_squashing` | All squash types (set), squash completion (clear) | 2.4.1–2.4.3 |
| `bc_mispredict_inst` | IEW-originated squash (branch mispredict) | 2.4.3 |
| `bc_squash_inst` | All squash types (including branch mispredict) | 2.4.1–2.4.3 |
| `bc_serialize_after_active` | SerializeAfter at ROB head | 3.5.4 |
| `bc_non_spec_seqnum` | Non-speculative instruction at ROB head | 3.5.4 |
| `bc_strictly_ordered_load` | Strictly ordered load commit | 3.5.4 |
| `bc_strictly_ordered` | Strictly ordered instruction commit | 3.5.4 |
| `bc_rob_empty` | `emptyROB` four-way conjunction | 2.7 |

#### 3.5.1 Fetch/BAC Section

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_commit_pc[MaxThreads]` | PCStateWidth | Commit → Fetch/BAC | Combinational | Corrected next PC after mispredict/squash | `CommitComm.pc` at [commit.cc:534,844](file:///home/cp/gem5/src/cpu/o3/commit.cc#L534) |

> **`bc_commit_pc` HW encoding note:** In gem5, `pc[tid]` is a polymorphic
> `PCStateBase` object. For hardware, this must be encoded as a fixed-width
> bundle. The required fields depend on the ISA but typically include: PC
> (instruction address), NPC (next sequential PC), micro-PC (for microcoded
> instructions), and privilege level (for trap redirect). The `PCStateWidth`
> parameter must be sized to accommodate all fields for the target ISA.
> For RISC-V, this is typically PC + privilege mode (≈ 34 + 2 bits). For
> x86, additional fields (e.g., CS base, REX prefix state) may be needed.
> The specific field enumeration is ISA-dependent and should be defined in
> the ISA-specific implementation, not in this microarchitecture spec.
| `bc_mispredict_inst[MaxThreads]` | BranchInfoWidth | Commit → Fetch/BAC | Combinational | Mispredicting branch instruction. Non-null = branch mispredict; mispredicting instruction **excluded** from squash. Only branch-specific fields needed — narrower than `DynInstWidth`. | `CommitComm.mispredictInst` at [commit.cc:831-832](file:///home/cp/gem5/src/cpu/o3/commit.cc#L831-L832) |

**`bc_mispredict_inst` field subset (BranchInfoWidth):**

| Field | Width | Description |
|-------|-------|-------------|
| `seqNum` | SeqNumWidth | Sequence number of the mispredicting branch |
| `pc` | PCWidth | PC of the mispredicting branch |
| `branchType` | BranchTypeWidth | Branch type enum (Conditional, Unconditional, Call, Return, Indirect) |
| `branchTarget` | PCWidth | Actual target address of the branch |
| `isUnconditional` | 1 | Branch is unconditional (always taken) |

| `bc_squash_inst[MaxThreads]` | SquashInfoWidth | Commit → Fetch/BAC | Combinational | Instruction for frontend re-steer after squash. Set for **all** IEW-originated squashes (both branch mispredicts and memory violations — [commit.cc:835-836](file:///home/cp/gem5/src/cpu/o3/commit.cc#L835-L836)), to `squashAfterInst[tid]` for squashAfter squashes ([commit.cc:581](file:///home/cp/gem5/src/cpu/o3/commit.cc#L581)), and to `NULL` for trap/TC squashes ([commit.cc:532](file:///home/cp/gem5/src/cpu/o3/commit.cc#L532)). Only minimal identification fields needed. **Note:** The top-level spec (Section 3.2.1) previously described this signal as "Instruction causing non-mispredict squash," implying it is NULL for branch mispredicts. This has been corrected — the top-level spec now describes `bc_squash_inst` as set for **all** IEW-originated squashes, consistent with the C++ code and this block spec. For branch mispredicts, both `bc_mispredict_inst` and `bc_squash_inst` are non-NULL; the frontend should prefer `bc_mispredict_inst` for branch-specific handling (BPU update) and use `bc_squash_inst` for general re-steer information. | `CommitComm.squashInst` at [commit.cc:532,581,835-836](file:///home/cp/gem5/src/cpu/o3/commit.cc#L835-L836) |

**`bc_squash_inst` field subset (SquashInfoWidth):**

| Field | Width | Description |
|-------|-------|-------------|
| `seqNum` | SeqNumWidth | Sequence number of the squash-triggering instruction |
| `pc` | PCWidth | PC of the squash-triggering instruction |
| `valid` | 1 | `0` = NULL (trap/TC squash, no specific instruction); `1` = valid instruction reference |

When `valid = 0` (trap/TC squash), the frontend uses `bc_commit_pc` for re-steer instead.
| `bc_done_seqnum[MaxThreads]` | SeqNumWidth | Commit → Fetch/BAC, IEW | Combinational | Latest retired/squashed seqNum. This signal always carries the value written to `CommitComm.doneSeqNum` — the last committed instruction's seqNum during normal operation, or the squash boundary seqNum during squash processing. **Fetch/BAC consumption:** Used for BPU training — identifies the sequence number up to which branch predictions have been resolved (commit seqNum), and for BPU squash recovery (squash seqNum). **IEW consumption:** When `doneSeqNum` advances past a store instruction's seqNum, IEW/LSQ interprets this as implicit permission to begin D-cache writeback for that store via `commitStores()` ([iew.cc:1494](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1494)). There is no separate "store commit" signal — store writeback is inferred from `doneSeqNum` advancement. | `CommitComm.doneSeqNum` at [commit.cc:521,823,1013](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1013) |
| `bc_branch_taken[MaxThreads]` | MaxThreads | Commit → Fetch/BAC | Combinational | Branch actually taken. Only meaningful with branch mispredict squash. | `CommitComm.branchTaken` at [commit.cc:833-834](file:///home/cp/gem5/src/cpu/o3/commit.cc#L833-L834) |
| `bc_interrupt_pending[MaxThreads]` | MaxThreads | Commit → Fetch/BAC | Combinational | Interrupt is pending | `CommitComm.interruptPending` at [commit.cc:742](file:///home/cp/gem5/src/cpu/o3/commit.cc#L742) |
| `bc_clear_interrupt[MaxThreads]` | MaxThreads | Commit → Fetch/BAC | Combinational | Clear pending interrupt. Asserted in two cases: (1) interrupt is being handled ([commit.cc:689](file:///home/cp/gem5/src/cpu/o3/commit.cc#L689)), (2) interrupt was cleared by the requester before handling — fetch must restart from the original path ([commit.cc:675](file:///home/cp/gem5/src/cpu/o3/commit.cc#L675)). | `CommitComm.clearInterrupt` at [commit.cc:675,689](file:///home/cp/gem5/src/cpu/o3/commit.cc#L689) |
| `bc_trap_pending[MaxThreads]` | MaxThreads | Commit → Fetch/BAC | Combinational | Trap is pending | `CommitComm.trapPending` at [commit.cc:490,547](file:///home/cp/gem5/src/cpu/o3/commit.cc#L490) |

#### 3.5.2 Decode Section

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_decode_squash[MaxThreads]` | MaxThreads | Commit → Decode | Combinational | Squash signal for Decode | `CommitComm.squash` (*D) |

#### 3.5.3 Rename Section

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_rename_squash[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | Squash signal for Rename | `CommitComm.squash` (*R) |
| `bc_rename_commit_seqnum[MaxThreads]` | SeqNumWidth | Commit → Rename | Combinational | SeqNum of last committed instruction — Rename uses for `removeFromHistory()`. **Only valid when `bc_rename_squash` is not asserted.** Mutually exclusive with `bc_rename_squash_seqnum`: when `bc_rename_squash[tid]=0`, this signal carries the commit seqnum; when `bc_rename_squash[tid]=1`, `bc_rename_squash_seqnum` carries the squash seqnum instead. Both derive from the same gem5 field (`CommitComm.doneSeqNum`) but have disjoint validity. | `CommitComm.doneSeqNum` (*R) at [rename.cc:462](file:///home/cp/gem5/src/cpu/o3/rename.cc#L462) |
| `bc_rename_squash_seqnum[MaxThreads]` | SeqNumWidth | Commit → Rename | Combinational | Squash point seqNum for rollback. **Only valid when `bc_rename_squash` is asserted.** See mutual exclusivity note above. | `CommitComm.doneSeqNum` (*R) at [rename.cc:1363](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1363) |
| `bc_rename_rob_squashing[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB is in squash mode | `CommitComm.robSquashing` (*R) |
| `bc_free_rob_entries[MaxThreads]` | log2(ROBSize+1) | Commit → Rename | Combinational | Available ROB entries | `CommitComm.freeROBEntries` at [commit.cc:295,870,891](file:///home/cp/gem5/src/cpu/o3/commit.cc#L870) |
| `bc_rob_empty[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB is empty (four-way conjunction — see Section 2.7) | `CommitComm.emptyROB` at [commit.cc:890](file:///home/cp/gem5/src/cpu/o3/commit.cc#L890) |
| `bc_used_rob[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB entries consumed this cycle | `CommitComm.usedROB` at [commit.cc:294,869](file:///home/cp/gem5/src/cpu/o3/commit.cc#L869) |

#### 3.5.4 IEW Section

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_iew_squash[MaxThreads]` | MaxThreads | Commit → IEW | Combinational | Squash signal for IEW | `CommitComm.squash` (*I) |
| `bc_iew_rob_squashing[MaxThreads]` | MaxThreads | Commit → IEW | Combinational | ROB is in squash mode | `CommitComm.robSquashing` (*I) |
| `bc_non_spec_seqnum[MaxThreads]` | SeqNumWidth | Commit → IEW | Combinational | Non-speculative instruction seqNum. Triggers scheduling of non-spec instructions held in IQ. Two-condition guard: no-commits-yet AND no-stores-pending-WB. **When the guard conditions are not met**, the signal is not asserted and the commit loop breaks — the non-speculative instruction remains at the ROB head and is retried on the next cycle. The signal is only driven when both guard conditions pass and the instruction is eligible for commit. | `CommitComm.nonSpecSeqNum` at [commit.cc:1141](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1141) |
| `bc_strictly_ordered_load[MaxThreads]` | StrictOrderedLoadWidth | Commit → IEW | Combinational | Strictly ordered load to replay | `CommitComm.strictlyOrderedLoad` at [commit.cc:1152](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1152) |
| `bc_strictly_ordered[MaxThreads]` | MaxThreads | Commit → IEW | Combinational | Strictly ordered flag | `CommitComm.strictlyOrdered` at [commit.cc:1151](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1151) |
| `bc_serialize_after_active[MaxThreads]` | MaxThreads | Commit → IQ | Combinational | A `SerializeAfter` instruction is in-flight but not yet committed. IQ holds younger instructions until deasserted. **Detection**: Commit detects a `SerializeAfter` instruction when it reads the ROB head during `commitInsts()` — the instruction's static info identifies it as `IsSerializeAfter`. The signal is asserted combinationally in the cycle when the `SerializeAfter` instruction first becomes the ROB head (and is not yet committed). **Deassertion**: Deasserted in the same cycle that the `SerializeAfter` instruction commits. **Squash behavior**: If a `SerializeAfter` instruction at the ROB head is squashed before commitment (e.g., by an IEW-originated branch mispredict or memory violation), `bc_serialize_after_active` is deasserted because the instruction is removed from the ROB. The IQ's `rob_insert_is_serialize_after` latch must also be cleared on the same squash that removes the `SerializeAfter` instruction — this is naturally handled because the squash removes all younger instructions from the IQ. If the new ROB head after squash is subsequently another `SerializeAfter` instruction, the signal is re-asserted. This implies `bc_serialize_after_active` is a **function of the current ROB head instruction**, not a sticky latch — it reflects the serialization state of whatever instruction currently occupies the ROB head position. **Timing concern**: Detection at the ROB head means there is a window between the instruction's IQ entry (when it is dispatched) and its arrival at the ROB head during which `bc_serialize_after_active` is not yet asserted. During this window, younger instructions in the IQ could incorrectly issue before the serialization constraint is enforced. **Required mitigation:** Add a `rob_insert_is_serialize_after[InsertWidth]` signal from Rename to IQ (asserted at ROB insert time when the inserted instruction has `IsSerializeAfter`), allowing the IQ to hold younger instructions immediately upon dispatch. This closes the detection window at the cost of one additional signal per insert slot from Rename to IQ. The Commit-produced `bc_serialize_after_active` signal remains as the authoritative deassertion mechanism (when the `SerializeAfter` instruction commits). **Signal ownership note:** The `rob_insert_is_serialize_after` signal is produced by Rename and consumed by IQ — its definition (width, direction, protocol) belongs in the IQ block spec (Section 2.13) and Rename block spec (Section 2.7.2), not in the Commit spec. The Commit spec references it here only to document the detection-window mitigation. **Note**: In gem5, this is handled by Rename converting `SerializeAfter` on the next instruction to `SerializeBefore` ([rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465)); this spec uses a direct Commit→IQ signal instead (see Section 7.2 for the full deviation rationale). **Signal routing**: This signal is produced by Commit and consumed by the IQ (within the IEW stage). It is listed in this IEW section of the backward bus, not in the Rename section. The top-level spec (Section 3.2.1) groups it with Rename signals for historical reasons — this is a routing artifact of the shared backward bus, not a producer/consumer relationship. **Cross-references:** Signal definition: this section (3.5.4). Deviation rationale: Section 7.2. IQ consumption: IQ block spec Section 2.13. Rename-side handling: Rename block spec Section 2.7.2. Top-level note: top-level spec Section 2.5. | New signal, no gem5 equivalent (see Section 7.2) |

### 3.6 Cross-Stage Input from IEW: `iew_has_stores_to_wb`

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `iew_has_stores_to_wb[MaxThreads]` | MaxThreads | IEW → Commit | Combinational (dedicated wire) | IEW/LSQ has stores pending writeback. Used in `emptyROB` four-way conjunction and `bc_non_spec_seqnum` guard. Must be a dedicated IEW→Commit wire, not on shared backward bus. **Timing:** Same-cycle combinational — no register at the IEW→Commit boundary. In gem5, `iewStage->hasStoresToWB(tid)` is a direct function call with no cycle delay; the hardware equivalent is a combinational point-to-point wire. **Naming note:** The top-level spec (Section 3.2.1) lists this as `bc_iew_has_stores_to_wb` in its backward bus IEW section, but the `bc_` prefix is misleading — this is a dedicated point-to-point wire, not a backward bus signal. This spec uses the plain `iew_has_stores_to_wb` naming. **Recommendation:** The top-level spec should either (a) use the plain name `iew_has_stores_to_wb` and note it as a dedicated wire (preferred, since it is not on the backward bus), or (b) add a prominent note that the `bc_` prefix is a naming convention artifact and the signal is a point-to-point wire, not a broadcast signal. | `iewStage->hasStoresToWB(tid)` at [commit.cc:887,1133,1189](file:///home/cp/gem5/src/cpu/o3/commit.cc#L887) — cross-stage pointer call |

### 3.7 SMT Arbitration Signals

Section 6.3 of the top-level spec.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_thread_select[MaxThreads]` | MaxThreads | Commit (internal) | Combinational | One-hot thread selection for commit this cycle |
| `cmt_thread_ready[MaxThreads]` | MaxThreads | Commit (internal) | Combinational | Per-thread ROB head is ready to commit |
| `cmt_thread_rob_empty[MaxThreads]` | MaxThreads | Commit (internal) | Combinational | Per-thread ROB is empty. Defined as `rob->isEmpty(tid)` — a simple structural query on the ROB's head/tail pointer equality, **not** the four-way conjunction used for `bc_rob_empty` (Section 2.7). Used for thread eligibility checks in `getCommittingThread()` at [commit.cc:1439,1508](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1439). |

### 3.8 CPU Control Interface: Drain / DrainResume

These entry points are called by the CPU object to request pipeline drain
(simulation checkpointing, context switching) and to resume after drain.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cpu_drain_req` | 1 | CPU → Commit | Level | Asserted to request pipeline drain. Sets `drainPending = true`. Remains asserted until drain completes. |
| `cpu_drain_resume` | 1 | CPU → Commit | Pulse | Asserted for one cycle to resume after drain. Clears both `drainPending` and `drainImminent`. |

**C++ validation:**
- `drain()` at [commit.cc:327](file:///home/cp/gem5/src/cpu/o3/commit.cc#L327): `void Commit::drain() { drainPending = true; }`
- `drainResume()` at [commit.cc:329-334](file:///home/cp/gem5/src/cpu/o3/commit.cc#L329): Clears both `drainPending` and `drainImminent`.

**Hardware behavior:**
1. When `cpu_drain_req` is asserted, `drainPending` is set on the next rising clock edge.
2. The commit loop (Section 2.3.3, step 14) checks `drainPending` at each instruction boundary. When the condition is met, `squashAfter(tid, head_inst)` is called and `drainImminent` is set.
3. `drainImminent` disables interrupt processing (Section 2.10) to prevent new traps from delaying drain.
4. When `cpu_drain_resume` is asserted (one-cycle pulse), both `drainPending` and `drainImminent` are cleared on the next rising clock edge.

---

## 4. Timing

### 4.1 Per-Cycle Commit Behavior

Commit processes up to `commitWidth` instructions per cycle. The per-cycle
sequence, with timing phase annotations:

0. **[Combinational] Interrupt propagation**: If in full-system mode and
   `cpu->checkInterrupts(0)`, call `propagateInterrupt()` — polls the
   interrupt controller and sets `bc_interrupt_pending[0]` if an interrupt
   is pending.
1. **[Combinational] Squash check**: Check `trapSquash`, `tcSquash`,
   `SquashAfterPending`, and `fromIEW->squash` for all active threads.
   Processed in priority order: trap > TC > SquashAfter > IEW. Count
   `num_squashing_threads` (threads in `ROBSquashing` state after squash
   processing). If `num_squashing_threads == numThreads`, skip steps 2–3
   (all threads are squashing — no commit or ROB insertion possible this
   cycle). This matches the C++ guard at
   [commit.cc:858-864](file:///home/cp/gem5/src/cpu/o3/commit.cc#L858-L864):
   `if (num_squashing_threads != numThreads) { getInsts(); commitInsts(); }`.
2. **[Registered] ROB squash continue**: For threads in `ROBSquashing` state,
   call `rob->doSquash(tid)` and broadcast `robSquashing`.
3. **[Sequential] commitInsts**: Loop up to `commitWidth` times:
   - **[Combinational] Interrupt check**: If `interrupt != NoFault`, call
     `handleInterrupt()` (or postpone if inside HTM transaction).
   - **[Combinational] Select thread** via SMT policy.
   - **[Combinational] Read ROB head** (combinational read from ROB SRAM).
   - **[Combinational] Update commit PC**: `set(pc[tid], head_inst->pcState())`.
   - **[Combinational/Registered] Attempt `commitHead`** for each instruction:
     - RenameMap `setEntry()` is a registered SRAM write (takes effect next cycle).
     - FreeList `addReg()` is combinational assertion with registered write —
       freed registers visible to Rename next cycle (see Section 3.4.1 reclamation
       timing model).
     - ROB `retireHead()` advances head pointer (registered).
   - If `commitHead` returns false, **break** the loop.

   **Commit timing model:** All `commitWidth` iterations execute within a
   single clock cycle. The commit loop is a combinational cascade — each
   iteration's ROB head read, eligibility check, and commit actions are
   resolved combinationally before the next iteration begins. There is no
   multi-cycle commit for a single group of instructions.

   **Default sequential head-read model:** By default (without the
   mitigations below), the commit loop reads the ROB head sequentially:
   stage `i` reads the entry at `head_ptr + i` after stage `i-1` has
   advanced the pointer, creating a linear combinational chain. The
   mitigations below convert this sequential dependency into parallel
   operations.

   **Hardware loop unrolling:** The commit loop must be explicitly unrolled
   in hardware to `commitWidth` pipeline stages within the Commit block.
   Each stage `i` (0 to `commitWidth-1`) performs:
   1. Read ROB head for the selected thread (combinational, using the
      updated head pointer from stage `i-1`).
   2. Check commit eligibility (squashed, noCapableFU, non-speculative,
      fault, normal commit).
   3. If eligible, perform commit actions (RenameMap update, FreeList free,
      ROB retire, broadcast signals).
   4. If not eligible (or `commitHead` returns false), suppress all
      subsequent stages.

   Stage `i` depends on stage `i-1`'s ROB head pointer advancement
   (after `retireHead`). The critical path scales with `commitWidth` —
   for wide commits (e.g., `commitWidth=8`), this may require timing
   optimization or splitting across multiple phases within the cycle.

   **Head pointer advancement within the commit loop:** When stage `i`
   commits an instruction, `rob->retireHead(tid)` advances the head
   pointer by one entry. Stage `i+1` must read the **new** head entry
   (the entry that was immediately behind the just-committed instruction).
   In hardware, this requires a combinational head-pointer increment: the
   ROB's head pointer is a register, but the commit loop uses a
   **speculative head offset** that tracks how many entries have been
   retired within the current cycle. The effective head address for stage
   `i` is `head_ptr + i` (modulo ROBSize), computed combinationally from
   the registered head pointer and the commit-stage index. The ROB SRAM
   must support `commitWidth` sequential reads within a single cycle —
   this can be implemented with a multi-read-port SRAM, a banked SRAM
   with one read per bank, or a single-port SRAM with a half-cycle
   access schedule (see ROB block spec Section on SRAM port arbitration).
   The registered head pointer is updated at the end of the cycle with
   `head_ptr <= head_ptr + num_committed`.

   **Critical path mitigation for wide commit:** The combinational cascade from
   stage 0 through stage `commitWidth-1` creates a critical path that scales
   linearly with `commitWidth`. For `commitWidth ≤ 4`, this path is typically
   manageable. For `commitWidth ≥ 8`, the following mitigations are recommended:

   1. **Eligibility pre-compute:** Compute commit eligibility for the next
      `commitWidth` ROB entries in the previous cycle (during the ROB head
      read phase). This converts the eligibility check from a sequential
      dependency to a parallel operation, reducing the cascade to just the
      head-pointer advancement chain.

      > **ROB SRAM read port requirement:** Eligibility pre-compute requires
      > reading the next `commitWidth` ROB entries in the previous cycle while
      > the current cycle's commit is in progress. The ROB SRAM must support
      > `commitWidth` parallel read addresses for the pre-compute plus the
      > current cycle's head read. With a banked ROB SRAM (mitigation 5),
      > each bank provides one read port, so `commitWidth` banks can serve the
      > pre-compute reads. The current cycle's commit retire writes and the
      > pre-compute reads target different ROB entries (retire writes advance
      > the head, pre-compute reads ahead of the current head), so there is
      > no read-after-write hazard within a single cycle. However, the
      > pre-compute must use the **speculative** head pointer (current head +
      > expected retire count) to read the correct entries — if the current
      > cycle's commit breaks early (fewer than expected retires), the
      > pre-computed eligibility results are partially invalid and must be
      > discarded or re-evaluated.
   2. **Speculative head offset fast path:** The effective head address for
      stage `i` is `head_ptr + i`. This addition can be pre-computed in
      parallel for all stages using a carry-save adder tree, rather than
      relying on the sequential increment from stage `i-1`. The ROB SRAM
      must support `commitWidth` parallel read addresses.
   3. **Two-phase commit (cycle splitting):** For very wide commits
      (`commitWidth ≥ 16`), split the commit loop across two half-cycles
      using a two-phase clock: phase 1 reads ROB entries and checks
      eligibility; phase 2 performs commit actions (RenameMap update,
      FreeList free, ROB retire). This doubles the available evaluation
      time at the cost of clock routing complexity.
   4. **Commit-width throttling:** Dynamically reduce the effective commit
      width in high-frequency designs. For example, commit up to 4
      instructions per cycle even if `commitWidth = 8`, processing the
      remaining instructions in the next cycle. This trades throughput for
      frequency and is appropriate when the commit loop is not the
      bottleneck (e.g., memory-bound workloads).
   5. **Banked ROB SRAM:** Partition the ROB SRAM into `commitWidth` banks
      with interleaved addressing (entry `i` maps to bank `i % commitWidth`).
      This allows all `commitWidth` head entries to be read simultaneously
      without multi-port SRAM overhead. The head pointer advancement is a
      simple bank-select increment.

   **Default recommendation:** For `commitWidth ≤ 4`, the combinational
   cascade is typically manageable without additional mitigation. For
   `commitWidth ≥ 4`, use mitigations 1+2 (eligibility pre-compute +
   speculative head offset fast path) as the default — these convert the
   sequential eligibility chain to a parallel operation and eliminate the
   carry-propagation bottleneck in head-pointer advancement. For
   `commitWidth ≥ 8`, additionally use mitigation 5 (banked ROB SRAM) to
   avoid multi-port SRAM overhead. Mitigation 3 (two-phase commit) is
   recommended only for `commitWidth ≥ 16` or very high-frequency designs
   where the half-cycle split is needed for timing closure. Mitigation 4
   (commit-width throttling) is a fallback for area-constrained designs that
   cannot afford the pre-compute logic or banked SRAM.

   **Worked example for `commitWidth = 16`:** With 16-way commit, the
   combinational cascade from stage 0 through stage 15 is impractical in a
   single clock cycle without aggressive mitigation. The recommended
   configuration uses mitigations 1+2+5+3:

   1. **Eligibility pre-compute (mitigation 1):** In the previous cycle,
      pre-compute `canCommit` and `isSquashed` for the next 16 ROB entries
      (head_ptr + 0 through head_ptr + 15). This is a parallel SRAM read
      with 16 entries — feasible with a 16-bank ROB SRAM (mitigation 5).
      The eligibility result for each entry is a 2-bit signal
      (`squashed`/`canCommit`/`neither`).

   2. **Speculative head offset fast path (mitigation 2):** Pre-compute all
      16 read addresses in parallel using a carry-save adder tree:
      `addr[i] = head_ptr + i` for i = 0..15. The carry-save adder tree
      has O(log2(commitWidth)) depth — approximately 4 gate levels for
      commitWidth = 16. The ROB SRAM read addresses are available within
      the first ~20% of the clock period.

   3. **Banked ROB SRAM (mitigation 5):** Partition the ROB into 16 banks
      with interleaved addressing (entry `j` maps to bank `j % 16`). Each
      bank has a single read port. The 16 parallel reads complete within
      the SRAM access time (~40% of the clock period for a typical 128-entry
      bank).

   4. **Two-phase commit (mitigation 3):** Split the commit loop across
      two half-cycles:
      - **Phase 1 (first half-cycle):** Read 16 ROB entries, check
        eligibility, compute commit actions (RenameMap update data,
        FreeList free data, ROB retire count). All combinational logic
        resolves within the first half-cycle.
      - **Phase 2 (second half-cycle):** Write commit results to RenameMap
        SRAM, FreeList, and ROB head pointer. These are registered writes
        that take effect at the next rising clock edge.

   **Estimated critical path (commitWidth = 16):**
   - Carry-save adder tree: ~4 gate delays
   - 16-bank SRAM read: ~8 gate delays (dominated by SRAM access time)
   - Eligibility check (parallel): ~3 gate delays
   - Commit action computation: ~5 gate delays
   - Total: ~20 gate delays, fitting in a single clock period with
     two-phase splitting (phase 1: ~12 gate delays, phase 2: ~8 gate delays)

   Without two-phase splitting, the single-cycle critical path (~20 gate
   delays) may not close timing at high frequencies (>1 GHz). The
   two-phase approach is the default for `commitWidth ≥ 16`.
4. **[Combinational] Broadcast**: Update backward bus signals
   (`freeROBEntries`, `emptyROB`, `usedROB`, `doneSeqNum`, squash signals).
   Clear `changedROBNumEntries[tid]` after broadcasting.

### 4.2 Squash Latency Analysis

| Squash Source | Path | Total Latency |
|---------------|------|---------------|
| **IEW branch mispredict** | IEW write (1 cycle forward register) → Commit reads → backward bus (combinational in this spec) | **1 cycle** |
| **IEW memory violation** | Same as above | **1 cycle** |
| **Commit trap** | `generateTrapEvent()` schedules event at `trapLatency` cycles → `processTrapEvent()` sets `trapSquash` → squash in next `commit()` | **trapLatency + 2 cycles** |
| **squashAfter** | Phase 1: detect + store (cycle N) → Phase 2: squash (cycle N+1) | **2 cycles (squash initiation) + ROB walk recovery time** |

#### 4.2.1 Trap Handling Cycle-by-Cycle Timing

The full trap handling path from fault detection in IEW to BAC/Fetch redirect:

```
Cycle:       N         N+1        N+2        ...       N+1+trapLat   N+2+trapLat
             ┌───┐  ┌───┐     ┌───┐              ┌───┐          ┌───┐
clk          │   │  │   │     │   │              │   │          │   │
             └───┘  └───┘     └───┘              └───┘          └───┘

IEW detects  ┌───┐
fault        │ X │  (instruction completes with fault,
             └───┘   WB writes fault to ROB entry)

                      ┌───┐
Commit reads  ────────┤ H │  (ROB head has fault;
ROB head              └───┘   commitHead() enters fault path)

                      ┌───────────────────────────────────┐
cpu->trap()   ────────┤ ISA state update                  ├─────
                      └───────────────────────────────────┘
                      ┌───┐
generateTrap  ────────┤ E │  (schedules processTrapEvent
Event()              └───┘   at clockEdge(trapLatency))

                      ┌───┐
commitStatus  ────────┤ T │  (TrapPending)
[tid]                └───┘

                      ┌───────────────────────────┐
bc_trap_      ────────┤ asserted                  ├─────
pending[tid]         └───────────────────────────┘

                                                                 ┌───┐
processTrap   ──────────────────────────────────────────────────┤ F │
Event()                                                          └───┘
                                                                 ┌───┐
trapSquash    ──────────────────────────────────────────────────┤ 1 │
[tid]                                                            └───┘
                                                                 ┌───┐
squashAll()   ──────────────────────────────────────────────────┤ S │
                                                                 └───┘
                                                                 ┌───┐
bc_squash     ──────────────────────────────────────────────────┤ 1 │
(backward bus)                                                   └───┘
                                                                 ┌───┐
bc_commit_pc  ──────────────────────────────────────────────────┤ PC│
                                                                 └───┘
                                                                      ┌───┐
BAC/Fetch     ────────────────────────────────────────────────────────┤ R │
redirect                                                             └───┘
```

**Cycle-by-cycle description:**

| Cycle | Event | Source |
|-------|-------|--------|
| N | IEW detects fault on instruction; WB writes fault flag to ROB entry | IEW writeback path |
| N+1 | Commit reads ROB head; `commitHead()` enters fault path; `cpu->trap()` updates ISA state; `generateTrapEvent()` schedules `processTrapEvent()` at `trapLatency` cycles; `commitStatus[tid] = TrapPending`; `bc_trap_pending[tid]` asserted on backward bus | [commit.cc:1160-1247](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1160-L1247) |
| N+2 to N+trapLat | Commit waits; `bc_trap_pending[tid]` remains asserted; no commits for this thread | TrapPending state blocks commit |
| N+1+trapLat | `processTrapEvent()` fires; `trapSquash[tid] = true` | [commit.cc:97-102](file:///home/cp/gem5/src/cpu/o3/commit.cc#L97-L102) |
| N+2+trapLat | `commit()` processes `trapSquash[tid]`; `squashFromTrap()` calls `squashAll()`; `bc_squash`, `bc_commit_pc`, `bc_squash_inst` asserted on backward bus; BAC/Fetch receives redirect | [commit.cc:537-553](file:///home/cp/gem5/src/cpu/o3/commit.cc#L537-L553) |

**Total latency from fault detection to BAC redirect:** `trapLatency + 2` cycles
(1 cycle for IEW→Commit forward register + `trapLatency` cycles for trap event scheduling + 1 cycle for `commit()` to process `trapSquash`).

> **`SyscallRetryFault` latency override:** When the fault is a
> `SyscallRetryFault`, `trapLatency` is replaced by `syscallRetryLatency`
> (default: 10000 cycles) at [commit.cc:476-477](file:///home/cp/gem5/src/cpu/o3/commit.cc#L476-L477).
> The total latency becomes `syscallRetryLatency + 2` cycles instead. This
> override models the OS retry interval for failed system calls, which is
> much longer than a normal trap. See Section 6 for parameter defaults.

**With combinational backward bus (this spec):** BAC/Fetch receives the redirect in the same cycle that `squashAll()` executes (cycle N+2+trapLat). With gem5's registered backward bus, add 1 more cycle.

> **ROB walk recovery time (pipeline stall):** After squash signals propagate,
> the Rename stage performs the ROB walk for rename map recovery and
> `freeingInProgress` population (RenameMap block spec Section 2.9). The
> pipeline remains stalled during this walk:
> - **With per-branch checkpointing:** `ceil(SquashCheckpointInterval / SquashWidth)` cycles
>   (typical: 4 cycles for `SquashCheckpointInterval=32, SquashWidth=8`).
>   `SquashCheckpointInterval` defines the number of instructions between
>   RenameMap checkpoints; a typical value is 16–32 instructions, with 32
>   being the recommended default for `ROBSize ≥ 128`. See RenameMap block
>   spec Section 2.9 for the checkpoint interval parameter definition.
> - **Without checkpointing (full ROB walk for ROBs ≤ 64):** `ceil(ROBSize / SquashWidth)` cycles
>   (typical: 32 cycles for `ROBSize=256, SquashWidth=8` — not recommended
>   for production designs; checkpointing is mandatory for ROBs > 64).
>
> The squash latency values above are for **signal propagation only** — the
> total pipeline stall includes the ROB walk recovery time.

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

**Variable D-cache latency impact:** When the D-cache has variable access
latency (e.g., L1 hit vs. L2 miss vs. memory access), `hasStoresToWB[tid]`
may remain asserted for an unbounded number of cycles. This has two effects:

1. **`emptyROB` delay:** After the last store commits, `bc_rob_empty[tid]`
   cannot assert until `hasStoresToWB[tid]` deasserts. With an L2 miss, this
   may take tens to hundreds of cycles. During this window, Rename remains in
   `SerializeStall` (if waiting for the ROB to drain) and the pipeline cannot
   resume normal operation. A hardware implementation should ensure that the
   `emptyROB` path does not create a deadlock — the LSQ must guarantee forward
   progress on store writeback (no permanent stall).

2. **Non-speculative instruction scheduling delay:** A non-speculative
   instruction at the ROB head is blocked by `hasStoresToWB[tid]` until all
   prior stores complete writeback. With variable D-cache latency, this delay
   is unpredictable. The commit loop simply retries each cycle — no timeout or
   escalation mechanism exists. A hardware implementation may optionally add a
   store-writeback timeout counter for diagnostics, but the architectural
   behavior is to wait indefinitely.

In gem5, `iewStage->hasStoresToWB(tid)` at
[commit.cc:887,1133,1189](file:///home/cp/gem5/src/cpu/o3/commit.cc#L887)
is a direct function call into the LSQ — there is no pipelining or buffering
of this signal. A hardware implementation should use a dedicated point-to-point
wire from the LSQ to Commit (same as `iew_has_stores_to_wb[tid]` in
Section 3.6), updated combinationally each cycle.

### 4.4 WB→ROB `canCommit` Visibility Timing

When an instruction completes execution in IEW, its `canCommit` flag must be
set in the ROB entry before Commit can retire it. The timing depends on the
writeback-to-ROB update path:

**gem5 behavior:** IEW writes completion information to the `iewQueue`
TimeBuffer. Commit reads this buffer in `markCompletedInsts()` at
[commit.cc:1327-1345](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1327-L1345)
and calls `setCanCommit()` on the ROB entry. The total latency from
writeback to `canCommit` visibility is `iewToCommitDelay + 1` cycles
(TimeBuffer pipeline latency).

**This spec (WB→ROB direct update):** Writeback results are written directly
into the ROB via the `wb_rob_update_set_can_commit` signal (Section 3.3.22
of the top-level spec; see also Section 7.5). The latency from writeback
completion to `canCommit` visibility in the ROB is:

| Path | Latency | Description |
|------|---------|-------------|
| IEW writeback → ROB `canCommit` set | 1 cycle (registered) | WB writes `canCommit` to ROB SRAM at end of cycle N; Commit reads it at the start of cycle N+1 |
| IEW writeback → Commit sees `isHeadReady` | 1 cycle | Same as above — `isHeadReady` reads `canCommit` from the ROB entry |

A hardware implementation with combinational WB→ROB update (same-cycle
`canCommit` assertion) could reduce this to 0 cycles, but this requires
the ROB SRAM to support a same-cycle write-then-read on the `canCommit`
bit, which may not be feasible for large ROBs. The recommended default is
1-cycle registered latency.

**WB→ROB `canCommit` write ordering constraint:** When WB sets `canCommit`
and Commit clears `canCommit` on the same ROB entry in the same cycle
(e.g., a non-speculative instruction at the ROB head that WB just
completed), a write-after-read collision can occur. Hardware must ensure:

1. The `canCommit` SRAM/flip-flop write port from WB is evaluated at the
   rising clock edge (registered write).
2. The Commit `clearCanCommit` is a combinational clear that takes effect
   only if the WB write port is not driving the same entry in the same
   cycle.
3. If both sources target the same ROB entry in the same cycle, the WB
   write wins (instruction becomes eligible for commit on the next cycle).

This is implemented by a write-port priority mux: WB `setCanCommit` has
higher priority than Commit `clearCanCommit` on the same entry. The
`clearCanCommit` is effectively masked when WB is simultaneously writing
the same entry. This ensures forward progress — the instruction will be
re-evaluated on the next cycle with `canCommit = true`.

### 4.5 ROB Insertion → Commit Eligibility Timing

An instruction must traverse the entire pipeline from Rename to Commit before
it can be retired. The minimum latency from ROB insertion to commit eligibility
depends on the pipeline depth:

| Stage Transition | Latency | Parameter |
|------------------|---------|-----------|
| Rename → ROB insertion | `renameToROBDelay` cycles | `params.renameToROBDelay` |
| ROB insertion → IQ dispatch | 0 cycles (same cycle) | — |
| IQ dispatch → Issue | Variable (dependency-limited) | — |
| Issue → Writeback | FU latency (1–many cycles) | `params.FU_latency[opClass]` |
| Writeback → `canCommit` visible | 1 cycle (registered) | See Section 4.4 |
| `canCommit` visible → Commit retires | 0–1 cycles | Commit reads head same cycle |

**Minimum commit latency (best case):** An instruction that is immediately
ready to issue (no dependencies), executes on a 1-cycle FU, and is at the
ROB head with no older instructions ahead of it, can be committed in
`renameToROBDelay + 1 (FU) + 1 (canCommit) = renameToROBDelay + 2` cycles
after Rename inserts it into the ROB. With the default `renameToROBDelay = 1`,
this is 3 cycles.

**Typical commit latency:** Most instructions wait in the IQ for operand
readiness and may not be at the ROB head when they complete. The commit
latency is dominated by the dependency chain and ROB head advancement,
not the pipeline depth.

**Hardware implication:** The `renameToROBDelay` pipeline register between
Rename and the ROB means that an instruction inserted by Rename in cycle N
appears in the ROB at the start of cycle N + `renameToROBDelay`. Commit
cannot see this instruction until it reaches the ROB head and has
`canCommit` set. This delay is unavoidable and must be accounted for in
the `emptyROB` / `checkEmptyROB` logic — a newly-inserted instruction
does not affect `rob->isEmpty()` until it arrives in the ROB.

### 4.6 freeList Drain Timing

When `!squash_in_progress[tid]`:
- Drain from the `freeingInProgress` buffer using the vectorized
  `cmt_fl_free_req_valid[MaxWidth × MaxDestRegs]` / `cmt_fl_free_phys_reg[MaxWidth × MaxDestRegs]`
  reclamation ports, with commit-time frees taking priority (see Section 2.9).
- **Average-case drain time:** For a full ROB squash with average 2 dest regs/inst:
  approximately `ceil(ROBSize × 2 / (MaxWidth × MaxDestRegs))` cycles.
  Example: 32 cycles for `ROBSize=256, MaxWidth=8, MaxDestRegs=2`.
- **Worst-case drain time:** For a full ROB squash where every instruction has
  `MaxDestRegs` destination registers: `ceil(ROBSize × MaxDestRegs / (MaxWidth × MaxDestRegs))`
  = `ceil(ROBSize / MaxWidth)` cycles. Example: 32 cycles for `ROBSize=256, MaxWidth=8`
  regardless of `MaxDestRegs`. In practice, the worst case is bounded by the buffer
  depth (`ROBSize × MaxDestRegs` entries) divided by the drain bandwidth
  (`MaxWidth × MaxDestRegs` entries/cycle), yielding `ceil(ROBSize / MaxWidth)` cycles.
  When commit-time frees consume some ports, the drain takes longer — up to
  `ceil(ROBSize × MaxDestRegs / (MaxWidth × MaxDestRegs - commitWidth × MaxDestRegs))`
  cycles if commits occur every cycle during drain.

**Worked example:** Assume `ROBSize=256`, `MaxWidth=8`, `MaxDestRegs=2`,
`commitWidth=8`. A full ROB squash occurs, filling the `freeingInProgress`
buffer with `256 × 2 = 512` entries (worst case: every instruction has 2 dest
regs). The drain proceeds as follows:

- **Cycle with no commits (all ports available for FIP):**
  `drain_budget = 8 × 2 = 16` entries/cycle.
  Drain time = `ceil(512 / 16) = 32` cycles.

- **Cycle with 4 commits (8 commit-time frees, assuming 2 dest regs each):**
  `num_commit_frees = 4 × 2 = 8`.
  `drain_budget = 16 - 8 = 8` entries/cycle.
  Drain time = `ceil(512 / 8) = 64` cycles.

- **Cycle with 8 commits (16 commit-time frees):**
  `num_commit_frees = 8 × 2 = 16 = MaxWidth × MaxDestRegs`.
  `drain_budget = 0`. No FIP drain this cycle.
  FIP drain is completely starved — the buffer never drains while commit
  bandwidth is fully utilized. In practice, this only happens when the ROB
  refills faster than the FIP drains, which is unlikely during steady-state
  execution after a squash (the pipeline must refill from fetch first).

### 4.7 `bc_serialize_after_active` Timing

The `bc_serialize_after_active[tid]` signal (Section 3.5.4) has a detection
window that affects IQ scheduling:

1. **Assertion latency:** `bc_serialize_after_active` is asserted when a
   `SerializeAfter` instruction reaches the ROB head. From the time the
   instruction is inserted into the ROB by Rename, the minimum latency is
   `renameToROBDelay + ROB_head_advancement` cycles (see Section 4.5). During
   this window, younger instructions in the IQ could incorrectly issue.

2. **Deassertion latency:** `bc_serialize_after_active` is deasserted in the
   same cycle that the `SerializeAfter` instruction commits. The deassertion
   is combinational — no additional latency.

3. **Mitigation timing:** The `rob_insert_is_serialize_after[InsertWidth]`
   signal (Section 3.5.4, required mitigation) closes the detection window
   by asserting at ROB insert time (same cycle as Rename inserts the
   instruction). The IQ can immediately hold younger instructions, and the
   Commit-produced `bc_serialize_after_active` signal serves as the
   authoritative deassertion when the `SerializeAfter` instruction commits.

4. **Squash interaction:** If a `SerializeAfter` instruction at the ROB head
   is squashed before commitment, `bc_serialize_after_active` is deasserted
   combinationally in the same cycle as the squash. The IQ's
   `rob_insert_is_serialize_after` latch is also cleared by the same squash.

---

## 5. State Machines

### 5.1 Per-Thread Commit Status

```
                      +------------------+
                      |                  |
    +------------+    |                  |    +------------+
    |            |    |   +----------+   |    |            |
    |  Running   |<---+-->| Idle*    |<--+--->| ROBSquashing|
    |            |        | ≡ Active |        |            |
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
                   | FetchTrapPending    | (DEAD CODE — never entered
                   +---------------------+  in gem5; omit in hardware)

    * Idle is functionally equivalent to Running. In C++, Idle is only
      set during initialization; after the first squash completes the
      state becomes Running and never returns to Idle. A hardware
      implementation should merge Idle and Running into a single Active
      state (shown as "Idle ≡ Active" above), using a separate
      `initialized` flag if the initial-state distinction is needed
      for debug.
```

#### State Descriptions

| State | Description | gem5 Source |
|-------|-------------|-------------|
| **Running** | Normal operation. Commit attempts to retire instructions each cycle. | `Running` at [commit.hh:106](file:///home/cp/gem5/src/cpu/o3/commit.hh#L106) |
| **Idle** | Initial/reset state. Functionally equivalent to `Running` — both allow commit attempts; the only difference is which stat counter is incremented at [commit.cc:760](file:///home/cp/gem5/src/cpu/o3/commit.cc#L760). In the C++ code, `Idle` is only set during initialization (`commitStatus[tid] = Idle` at [commit.cc:137](file:///home/cp/gem5/src/cpu/o3/commit.cc#L137), [commit.cc:309](file:///home/cp/gem5/src/cpu/o3/commit.cc#L309), [commit.cc:384](file:///home/cp/gem5/src/cpu/o3/commit.cc#L384)); after the first squash completes, the state transitions to `Running` and never returns to `Idle`. A hardware implementation may simplify `Idle` and `Running` into a single `Active` state, using a separate `initialized` flag if the initial-state distinction is needed for debug. | `Idle` at [commit.hh:107](file:///home/cp/gem5/src/cpu/o3/commit.hh#L107) |
| **ROBSquashing** | ROB is actively squashing younger instructions. No commits allowed. Transitions to Running when `rob->isDoneSquashing(tid)` returns true. During this state, `rob->doSquash(tid)` is called each cycle and `robSquashing` is broadcast. | `ROBSquashing` at [commit.cc:615-626](file:///home/cp/gem5/src/cpu/o3/commit.cc#L615-L626) |
| **TrapPending** | A trap is being processed. The pipeline is squashed. Commit waits for the trap event to fire (after `trapLatency` cycles). Transitions back via `processTrapEvent()` which sets `trapSquash`. | `TrapPending` at [commit.hh:109](file:///home/cp/gem5/src/cpu/o3/commit.hh#L109) |
| **FetchTrapPending** | **Dead code in gem5.** This state is declared in the `ThreadStatus` enum at [commit.hh:110](file:///home/cp/gem5/src/cpu/o3/commit.hh#L110) and appears in eligibility checks (`== FetchTrapPending` at [commit.cc:433,1442,1465,1484,1511](file:///home/cp/gem5/src/cpu/o3/commit.cc#L433)), but **no code ever transitions a thread to this state** — there is no `commitStatus[tid] = FetchTrapPending` assignment anywhere in the gem5 codebase. It was likely intended for fetch-originated traps on exiting threads but was never implemented. A hardware implementation should **omit** this state entirely. Threads that are exiting use the `TrapPending` → `ROBSquashing` → `Running` path instead (with `cpu->isThreadExiting(tid)` checked during trap squash processing at [commit.cc:771-772](file:///home/cp/gem5/src/cpu/o3/commit.cc#L771-L772)). | `FetchTrapPending` at [commit.hh:110](file:///home/cp/gem5/src/cpu/o3/commit.hh#L110) |
| **SquashAfterPending** | Phase 1 of squashAfter. The squash-triggering instruction has committed but younger instructions have not been squashed yet. Transitions to `ROBSquashing` on the next cycle when `squashFromSquashAfter()` is called. | `SquashAfterPending` at [commit.hh:111](file:///home/cp/gem5/src/cpu/o3/commit.hh#L111) |

**Thread deactivation:** When `deactivateThread(tid)` is called
([commit.cc:394-402](file:///home/cp/gem5/src/cpu/o3/commit.cc#L394-L402)),
the thread is removed from the SMT arbitration `priority_list` but its
`commitStatus[tid]` is **not** explicitly reset — the thread remains in
whatever state it was in (e.g., `Running`, `ROBSquashing`). Since the
thread is no longer in the active list, it will not be selected for commit
by `getCommittingThread()`. On reactivation, the thread is added back to
the `priority_list`; its `commitStatus[tid]` should be `Running` (or
`Idle` if the thread was never initialized — see Section 2.14). If a
deactivated thread needs full state reset, `clearStates(tid)` at
[commit.cc:307-325](file:///home/cp/gem5/src/cpu/o3/commit.cc#L307-L325)
should be called instead, which resets `commitStatus[tid] = Idle` and all
other per-thread state.

#### Transition Rules

| From | To | Condition |
|------|----|-----------|
| Idle → Running | ROB squash completes (`rob->isDoneSquashing(tid)` returns true in `tick()` — [commit.cc:617-618](file:///home/cp/gem5/src/cpu/o3/commit.cc#L617-L618)) |
| Running → ROBSquashing | IEW squash (`fromIEW->squash[tid]`), trap squash, TC squash, or squashFromSquashAfter |
| Running → TrapPending | Fault handled on committing instruction |
| Running → FetchTrapPending | **Dead transition — never taken in gem5.** No code assigns `commitStatus[tid] = FetchTrapPending`. The original spec referenced [commit.cc:546-548](file:///home/cp/gem5/src/cpu/o3/commit.cc#L546-L548), but those lines are inside `squashFromTrap()` which sets `ROBSquashing`, not `FetchTrapPending`. A hardware implementation should omit this state and transition entirely. |
| Running → SquashAfterPending | `squashAfter()` called during `commitInsts()` |
| SquashAfterPending → ROBSquashing | Phase 2 executes at start of next cycle |
| ROBSquashing → Running | `rob->isDoneSquashing(tid)` returns true ([commit.cc:617-618](file:///home/cp/gem5/src/cpu/o3/commit.cc#L617-L618)). Note: the C++ code always transitions to `Running`, never back to `Idle`. The `Idle` state is only entered during initialization. |
| TrapPending → ROBSquashing | `processTrapEvent()` fires, setting `trapSquash[tid]` |
| FetchTrapPending → ROBSquashing | **Dead transition — never taken.** Would occur via `processTrapEvent()` if the state were ever entered, but it never is. |

### 5.2 ROB Changed Entries / emptyROB Gating

```
  Cycle N: commit or squash changes ROB entry count
    |
    v
  changedROBNumEntries[tid] = true
    |
    +----------------------------------------------+
    |                                              |
    v                                              v
  Same-cycle path                               Next-cycle path
  (ROB becomes empty this cycle)                (ROB was already empty)
    |                                              |
    v                                              v
  if rob->isEmpty(tid):                         checkEmptyROB[tid] was set
    checkEmptyROB[tid] = true                     in a prior cycle
    |                                              |
    v                                              v
  Evaluate four-way conjunction:               Evaluate four-way conjunction:
    checkEmptyROB AND rob->isEmpty(tid)          checkEmptyROB AND rob->isEmpty(tid)
    AND !iew_has_stores_to_wb[tid]               AND !iew_has_stores_to_wb[tid]
    AND !committedStores[tid]                     AND !committedStores[tid]
    |                                              |
    v                                              v
  bc_rob_empty[tid] = true                    bc_rob_empty[tid] = true
  checkEmptyROB[tid] = false                 checkEmptyROB[tid] = false

  End of cycle: changedROBNumEntries[tid] = false
    (cleared in activity check loop at [commit.cc:873]
     and safety-cleared in updateStatus() at [commit.cc:429])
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
| `trapLatency` | Cycles | 13 | Latency from trap event generation to squash. Measured in **core clock cycles** (not ISA timer ticks). `generateTrapEvent()` schedules `processTrapEvent()` at `cpu->clockEdge(trapLatency)`; after this many core clock cycles, `trapSquash[tid]` is set and the squash is processed in the next `commit()` call. Total trap-to-squash latency is `trapLatency + 2` cycles (Section 4.2). The default of 13 cycles models the OS's interrupt-delivery latency — the time from trap detection to the OS handler being ready to receive control. This value is ISA- and OS-dependent; RISC-V may use a smaller value (e.g., 3–5) while x86 with its legacy interrupt controller may require more. A hardware implementation should make this parameter configurable per ISA. **ISA-specific guidance:** | `params.trapLatency` at [commit.cc:116](file:///home/cp/gem5/src/cpu/o3/commit.cc#L116); default from [BaseO3CPU.py:132](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L132) |

> **Recommended `trapLatency` values by ISA:**
>
> | ISA | Recommended `trapLatency` | Rationale |
> |-----|--------------------------|-----------|
> | RISC-V | 3–5 | Simple trap handling: write CSR, update PC. No vector table indirection. |
> | ARM (AArch64) | 5–10 | Vector table indirection + syndrome register write. VBAR read adds latency. |
> | x86-64 | 10–15 | IDT descriptor read + TSS switch potential + legacy interrupt controller overhead. Default of 13 models this path. |
>
> These values are starting points for hardware implementations. The actual
> value depends on the specific trap handler implementation, interrupt
> controller design, and whether the trap involves a privilege level change.
| `iewToCommitDelay` | Cycles | 1 | Forward bus pipeline latency (IEW → Commit) | `params.iewToCommitDelay` at [commit.cc:108](file:///home/cp/gem5/src/cpu/o3/commit.cc#L108) |
| `commitToIEWDelay` | Cycles | — | Backward bus pipeline latency (Commit → IEW). **Note:** With this spec's combinational backward bus deviation (Section 7.6), this parameter is effectively 0 in hardware — backward bus signals are same-cycle combinational, not registered. The parameter exists only for backward compatibility with gem5 configurations where the backward bus uses a registered `TimeBuffer`. | `params.commitToIEWDelay` at [commit.cc:109](file:///home/cp/gem5/src/cpu/o3/commit.cc#L109) |
| `renameWidth` | unsigned | — | Rename bandwidth (for getInsts in gem5; superseded in this spec) | `params.renameWidth` at [commit.cc:111](file:///home/cp/gem5/src/cpu/o3/commit.cc#L111) |
| `renameToROBDelay` | Cycles | — | Pipeline latency for rename → ROB insertion | `params.renameToROBDelay` at [commit.cc:110](file:///home/cp/gem5/src/cpu/o3/commit.cc#L110) |
| `fetchToCommitDelay` | Cycles | — | Pipeline latency for fetch → commit. **Unused in this spec.** In gem5, it configures the `fetchQueue` TimeBuffer latency for Commit-side ROB insertion via `getInsts()` at [commit.cc:244](file:///home/cp/gem5/src/cpu/o3/commit.cc#L244) (`fromFetch = fetchQueue->getWire(-fetchToCommitDelay)`). Since `getInsts()` is superseded — Rename inserts directly into the ROB (Section 7.5) — there is no Commit→Fetch forward path and this parameter is not needed. Note: gem5 parameter name is `commitToFetchDelay`; the class member is `fetchToCommitDelay` ([commit.cc:110](file:///home/cp/gem5/src/cpu/o3/commit.cc#L110)). | `params.commitToFetchDelay` |
| `syscallRetryLatency` | Cycles | 10000 | Latency for `SyscallRetryFault` — overrides `trapLatency` when the fault is a `SyscallRetryFault`. The much larger default reflects the OS retry interval. Checked at [commit.cc:476-477](file:///home/cp/gem5/src/cpu/o3/commit.cc#L476-L477): `std::dynamic_pointer_cast<SyscallRetryFault>(inst_fault) ? cpu->syscallRetryLatency : trapLatency`. Default from [BaseCPU.py:120](file:///home/cp/gem5/src/cpu/BaseCPU.py#L120). | `cpu->syscallRetryLatency` at [commit.cc:477](file:///home/cp/gem5/src/cpu/o3/commit.cc#L477) |
| `numThreads` | ThreadID | 1 | Number of active hardware threads | `params.numThreads` at [commit.cc:113](file:///home/cp/gem5/src/cpu/o3/commit.cc#L113) |
| `SquashWidth` | unsigned | `min(MaxWidth, 8)` | Number of ROB entries processed per cycle during squash walk recovery. Affects: (1) ROB walk latency after squash — `ceil(ROBSize / SquashWidth)` cycles for full walk without checkpointing; (2) `freeingInProgress` write port count — `SquashWidth × MaxDestRegs` ports; (3) RenameMap recovery bandwidth. Higher values reduce squash recovery time at the cost of wider SRAM read ports and more RenameMap setEntry ports per cycle. **Default formula:** `SquashWidth = min(MaxWidth, 8)`. This yields 4 for `MaxWidth = 4` (area-constrained) and 8 for `MaxWidth ≥ 8` (performance-oriented with `ROBSize ≥ 128`). All block specs (Commit, ROB, RenameMap, FreeList) must use the same `SquashWidth` value — a build-time parameter consistency check is recommended. Not a gem5 parameter — gem5 processes the entire ROB in one `tick()` call; `SquashWidth` is a hardware-only parameter that models the per-cycle ROB walk bandwidth. | Hardware-only parameter (no gem5 equivalent) |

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
**Timing**: The signal is asserted combinationally when a `SerializeAfter`
instruction is detected in the pipeline, and deasserted in the same cycle that
the `SerializeAfter` instruction commits.

**Cross-references:** This deviation is also documented in:
- IQ block spec Section 2.13 (SerializeAfter gating) and Section 7.6 (deviation
  description from the IQ's perspective).
- Rename block spec Section 2.7.2 and Section 7.4 (how this deviation
  eliminates the `serializeOnNextInst` edge case and `SerializeBefore`
  conversion).
- Top-level spec Section 2.5 (HW Implementation Note on `SerializeAfter`).
- Commit block spec Section 3.5.4 (signal definition, detection window, and
  `rob_insert_is_serialize_after` mitigation — the authoritative signal
  definition is in Section 3.5.4; this section provides the deviation rationale).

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
recovery) via the `cmt_fip_write_*` interface signals (Section 3.4.2), and
Commit drains it (when squash is confirmed complete). This consolidates all
FreeList reclamation in Commit, eliminating the need for Rename to also drive
`freeList->addReg()` signals. The drain condition is an internal
`squash_in_progress[tid]` flag rather than reading `robSquashing` from the
backward bus (which Commit itself produces).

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

**`rob_insert_set_can_commit` / `rob_insert_set_executed` producer:**
Rename is the sole producer of both signals. When Rename inserts an instruction
into the ROB via the `rob_insert_*` interface, it asserts
`rob_insert_set_can_commit[i]` for instructions that must be marked commit-ready
at insert time (NOPs, store conditionals, barriers, general non-speculative ops),
and `rob_insert_set_executed[i]` for NOPs that bypass the IQ entirely. Commit
never drives these signals — Commit only clears `canCommit` via the
`rob_clear_can_commit` interface (Section 3.2.1) when scheduling a
non-speculative instruction for execution (Section 2.3.1). The WB→ROB direct
update path (`wb_rob_update_set_can_commit`) re-asserts `canCommit` when the
instruction completes writeback. See ROB block spec Section 2.2 and top-level
spec Section 3.3.22 for the full write interface.

**`youngestSeqNum` update mechanism:** In gem5, `youngestSeqNum[tid]` is
updated in `getInsts()` at [commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318)
when each instruction is inserted into the ROB. Since `getInsts()` is
superseded in this spec, the update responsibility shifts to the Rename block,
which inserts directly into the ROB. The ROB insertion interface
(`rob_insert_*` signals) must include a `rob_insert_seqnum[InsertWidth]`
signal carrying each instruction's sequence number. The ROB writes
`youngestSeqNum[tid]` with the seqNum of each inserted instruction for the
corresponding thread — the last insertion in a given cycle produces the final
value. Commit reads `youngestSeqNum[tid]` from the ROB for the IEW squash age
guard (Section 2.4.3). This is consistent with the gem5 behavior where
`youngestSeqNum` tracks the youngest instruction currently in the ROB.

`youngestSeqNum[tid]` is also updated during squash processing:
- **IEW squash:** Set to `squashed_inst` (the seqNum boundary) at
  [commit.cc:818](file:///home/cp/gem5/src/cpu/o3/commit.cc#L818).
- **squashAll:** Set to `lastCommittedSeqNum[tid]` at
  [commit.cc:515](file:///home/cp/gem5/src/cpu/o3/commit.cc#L515).

These squash-path updates remain Commit's responsibility.

**Dual-writer arbitration for `youngestSeqNum[tid]`:** The `youngestSeqNum[tid]`
register has two writers: (1) the ROB on instruction insertion, and (2) Commit
on squash processing. Since ROB insert and Commit squash never occur in the same
cycle for the same thread (squash stalls the pipeline, preventing new inserts),
there is no write conflict in practice. However, for defensive hardware design,
Commit's squash-time write takes priority over the ROB's insert-time write —
if both were to assert in the same cycle, the squash value is used. The ROB
exposes `rob_youngest_seqnum[tid]` as a read-only signal; Commit maintains a
separate `youngestSeqNum[tid]` register that is updated from the ROB signal on
normal insert cycles and overridden during squash processing.

> **Hardware design choice (not derived from gem5):** In gem5, there is only one
> writer for `youngestSeqNum[tid]` — Commit in `getInsts()` at
> [commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318). The
> dual-writer design arises because this spec shifts the ROB-insert update to
> the ROB block (since `getInsts()` is superseded — see Section 7.5). The
> arbitration priority (squash over insert) is a hardware design choice that
> cannot be validated against gem5 because gem5 never has concurrent writers.

**`youngestSeqNum` dual-writer arbitration timing diagram:**

```
Scenario: Normal insert cycle (no squash)

Cycle:          N           N+1
                ┌───┐   ┌───┐
clk             │   │   │   │
                └───┘   └───┘

                        ┌───┐
ROB inserts     ────────┤ I │  (Rename inserts inst with seqNum=S
inst with seqNum=S      └───┘   into ROB for thread tid)

                        ┌───┐
rob_youngest_   ────────┤ S │  (ROB updates youngestSeqNum[tid]=S
seqnum[tid]             └───┘   at end of cycle N)

                                ┌───┐
Commit reads    ───────────────┤ S │  (Commit reads youngestSeqNum[tid]
youngestSeqNum                  └───┘   = S for IEW squash age guard)


Scenario: Squash cycle (Commit overrides ROB insert)

Cycle:          N           N+1
                ┌───┐   ┌───┐
clk             │   │   │   │
                └───┘   └───┘

                        ┌───┐
IEW squash      ────────┤ X │  (IEW-originated squash detected;
detected                └───┘   squashed_inst = Q)

                        ┌───┐
Commit writes   ────────┤ Q │  (Commit sets youngestSeqNum[tid]=Q
youngestSeqNum          └───┘   — squash over insert priority)

                        ┌───┐
ROB insert      ────────┤ S │  (ROB attempts to update youngestSeqNum
attempt                 └───┘   = S, but Commit's write takes priority)

                                ┌───┐
youngestSeqNum  ───────────────┤ Q │  (Final value = Q, from Commit
[tid]                           └───┘   squash write)
```

**Arbitration rule:** When both Commit (squash) and ROB (insert) attempt to
write `youngestSeqNum[tid]` in the same cycle, Commit's squash-time write
takes priority. In practice, this conflict cannot occur because a squash
stalls the pipeline and prevents new ROB inserts for the same thread. The
arbitration is a defensive hardware design measure.

**This section
(Section 7.5) is the canonical reference for the `youngestSeqNum` dual-writer
design; the ROB block spec Section 2.7.3 provides the ROB-side perspective but
should defer to this section for arbitration priority.**

**ROB SRAM write-port analysis for WB→ROB `canCommit` updates:** With the
removal of `markCompletedInsts()`, the WB→ROB direct update path requires
the ROB SRAM to support `MaxWidth` simultaneous `canCommit` writes per cycle
(one per completing instruction). The total ROB write port requirement is:

| Write Source | Ports | Width per Port | Notes |
|-------------|-------|---------------|-------|
| WB→ROB `canCommit` | `MaxWidth` | 1 bit | One per completing instruction |
| WB→ROB fault flag | `MaxWidth` | 1 bit | One per completing instruction |
| WB→ROB execution result | `MaxWidth` | ResultWidth | One per completing instruction |
| Commit `clearCanCommit` | 1 | 1 bit | Only for non-speculative head |
| Rename ROB insert | `InsertWidth` | DynInstWidth | New instruction insertion |

For `MaxWidth = 8`, the ROB must support at least 8 `canCommit` write ports
plus 8 fault flag write ports. This is a significant SRAM port requirement.
A banked ROB SRAM (mitigation 5 in Section 4.1) distributes these writes
across banks, reducing per-bank port count. Alternatively, a time-multiplexed
write schedule (e.g., two half-cycle writes per port) can halve the physical
port count at the cost of reduced per-cycle bandwidth. See ROB block spec
Section on SRAM port arbitration for the detailed analysis.

Reference: Sections 3.1.6, 3.3.4, 3.3.22 of the top-level spec.

### 7.6 BC Signal Timing

**gem5 behavior:** The backward control bus (`TimeBuffer<TimeStruct>`) is a
registered interface with one-cycle latency. IEW→Fetch squash latency is
two cycles (one forward + one backward register).

**This spec:** Backward bus signals are **combinational (same-cycle)**,
reducing IEW→Fetch squash latency to one cycle. A hardware implementation may
optionally add a direct IEW→BAC bypass path to further reduce latency to zero
cycles, at the cost of additional wiring.

> **Physical design note — combinational backward bus fan-out:** The
> combinational backward bus means Commit drives 17+ signals to up to 5
> consumer stages (Fetch/BAC, Decode, Rename, IEW, and indirectly IQ). The
> fan-out and wire delay for these signals must be accounted for in physical
> design, particularly for the `bc_squash` signal which is on the critical
> squash-recovery path. For large designs with significant physical distance
> between Commit and the frontend, a hardware implementation may need to buffer
> or pipeline these signals (adding 1 cycle of latency to the buffered subset)
> to meet timing. If pipelining is applied, the `bc_squash` and
> `bc_commit_pc` signals should be exempt (kept combinational) to preserve the
> squash-latency benefit of this deviation.

Reference: Section 3.1.7 HW Design Note on squash signal flow.

---

## 8. Review Issue Resolutions

> **Note to implementers:** This section documents the review history — each
> issue, its validation against the C++ source, and the change made to the
> spec. It is primarily of historical interest and can be skipped when
> implementing from the spec. The current design is fully captured in
> Sections 1–7; this section provides the audit trail for how the design
> reached its current state.

This section documents each review issue, whether it was validated against the
C++ source code, and what change was made to the spec.

### DS Review

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| COMMIT-S1: Trap handling latency needs cycle-by-cycle timing diagram | SIGNIFICANT | **Yes** — C++ confirms the multi-cycle path: IEW writes fault to ROB → Commit reads ROB head → `cpu->trap()` + `generateTrapEvent()` → `trapLatency` cycles wait → `processTrapEvent()` → `squashFromTrap()` → backward bus. Added Section 4.2.1 with a timing waveform and cycle-by-cycle table. | Added Section 4.2.1 |
| COMMIT-S2: SMT commit policy arbitration needs more detail | SIGNIFICANT | **Partially** — C++ confirms `getCommittingThread()` arbitration with exiting-thread priority, RoundRobin, and OldestReady. The "Aggressive" policy mentioned in the review does **not** exist in the C++ implementation (`commit.cc:1449-1458` only handles RoundRobin/OldestReady). Added note that Aggressive is unimplemented. Expanded Section 2.8 with: arbitration priority order, per-policy algorithm detail, per-cycle commit width allocation (full `commitWidth` to selected thread, no splitting), and single-thread optimization. | Updated Section 2.8 |
| COMMIT-M1: `committedStores[tid]` should clarify register vs wire | MINOR | **Yes** — C++ declares `bool committedStores[MaxThreads]` (commit.hh:437), set during commit loop and cleared at tick start. It holds state across the cycle boundary → register (flip-flop), not a wire. | Updated Section 2.5 |
| COMMIT-M2: Top-level spec's `emptyROB` note should be cross-referenced | MINOR | **Yes** — Top-level spec Section 2.7 and Section 3.2.1 define `emptyROB`; Commit spec Section 2.7 describes the implementation but lacked explicit cross-reference. | Added cross-reference in Section 2.7 |
| COMMIT-M3: `squashFromSquashAfter()` not fully described | MINOR | **Yes** — C++ at `commit.cc:571-586` shows `squashFromSquashAfter()` calls `squashAll()` then sets `squashInst` and clears `squashAfterInst`. The spec's Phase 2 description was brief. Expanded with: detailed sub-steps (a–d), key difference from trap/TC squashes (no trapPending/trapInFlight clearing, non-NULL squashInst), and a timing diagram. | Updated Section 2.6 Phase 2 |

### GLM Review

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| COMMIT-S1: `cmt_map_set_req_valid` array dimension incorrect for `commitWidth > 1` | SIGNIFICANT | **Yes** — C++ `commitHead()` at `commit.cc:1263-1265` iterates `numDestRegs()` per instruction, and the commit loop calls `commitHead()` up to `commitWidth` times. With hardware loop unrolling, this requires `commitWidth × MaxDestRegs` setEntry ports, not just `MaxDestRegs`. The original spec only supported `commitWidth = 1`. | Updated Section 3.3.1 signal dimensions from `[MaxDestRegs]` to `[commitWidth × MaxDestRegs]` and updated granularity note |
| COMMIT-S2: `freeingInProgress` drain arbitration not fully specified | SIGNIFICANT | **Yes** — The spec stated commit-time frees take priority but lacked the exact multiplexing protocol. C++ doesn't have this logic (gem5 drains FIP in Rename, not Commit), so this is a spec-only deviation. Added: port allocation diagram, step-by-step multiplexing logic (5 steps), per-thread drain arbitration rule. | Added multiplexing protocol to Section 2.9 |
| COMMIT-M1: `squashAfter` two-phase timing could be clearer | MINOR | **Yes** — Overlaps with DS COMMIT-M3. Added timing diagram in Section 2.6. | Merged with DS COMMIT-M3 resolution |
| COMMIT-M2: `bc_serialize_after_active` grouped with Commit→Rename signals in top-level spec but consumed by IQ | MINOR | **Yes** — Top-level spec Section 3.2.1 groups this signal with Rename signals; the Commit spec correctly places it in Section 3.5.4 (IEW section). Added a "Signal routing" note to the signal description clarifying the routing artifact and cross-referencing IQ and Rename block specs. | Added routing note to Section 3.5.4 |

### Kimi Review

| Issue | Validated | Change |
|-------|-----------|--------|
| SerializeAfter deviation should be cross-referenced in both Rename and IQ specs | **Yes** — The deviation is documented in IQ block spec Section 2.13/7.6 and Rename block spec Section 2.7.2/7.4, but the Commit spec's Section 7.2 lacked cross-references to these. | Added cross-references in Section 7.2 |
| Commit-width arbitration for SMT needs more detail | **Yes** — Overlaps with DS COMMIT-S2. | Merged with DS COMMIT-S2 resolution (Section 2.8) |

### Current Review Issues

#### COMMIT-S3 (SIGNIFICANT): Commit loop combinational critical path lacks mitigation strategies

**Issue:** Section 4.1 documents the commit loop as a combinational cascade
that scales with `commitWidth` and notes that "this may require timing
optimization or splitting across multiple phases within the cycle," but does
not provide concrete mitigation strategies for wide commit widths.

**C++ Validation:** The C++ commit loop at
[commit.cc:899-1108](file:///home/cp/gem5/src/cpu/o3/commit.cc#L899-L1108)
is a sequential `for` loop with no timing concern (software executes in zero
simulated time). The combinational cascade is a hardware-only concern arising
from loop unrolling.

**Validated:** Yes. The combinational critical path is real for hardware
implementations with `commitWidth ≥ 8`.

**Change:** Added "Critical path mitigation for wide commit" subsection in
Section 4.1 with five concrete strategies: (1) eligibility pre-compute,
(2) speculative head offset fast path with carry-save adder tree, (3) two-phase
commit with cycle splitting, (4) commit-width throttling, (5) banked ROB SRAM
with interleaved addressing.

#### COMMIT-S4 (SIGNIFICANT): Commit signals missing from top-level spec interface tables

**Issue:** Several signals defined in this block spec's interface sections are
missing from or have incorrect dimensions in the top-level spec's interface
signal tables (Sections 3.2.1, 3.3.12–3.3.14).

**C++ Validation:** Cross-referenced the top-level spec against this block
spec. The gaps are documentation inconsistencies between the two specs, not
C++ validation issues.

**Validated:** Yes. 11 signals have gaps: 2 missing from Commit → ROB
(`rob_clear_can_commit_req`, `rob_clear_can_commit_thread`), 3 with incorrect
dimensions in Commit → RenameMap (`cmt_map_set_req_valid`,
`cmt_map_arch_reg`, `cmt_map_phys_reg`), 3 missing from the IEW backward bus
section (`bc_non_spec_seqnum`, `bc_strictly_ordered_load`,
`bc_strictly_ordered`), and 3 missing from Commit ↔ FreeList
(`cmt_fip_write_valid`, `cmt_fip_write_phys_reg`, `cmt_fip_write_thread`).

**Change:** Added "Top-level spec signal consistency note" table at the start
of Section 3, listing all 11 signals with their block spec section, top-level
spec section, and the nature of the gap. **Resolved:** All 11 signal gaps have
been corrected in the top-level spec: `rob_clear_can_commit_req` and
`rob_clear_can_commit_thread` added to Section 3.3.12; `cmt_map_set_req_valid`,
`cmt_map_arch_reg`, `cmt_map_phys_reg` widths corrected in Section 3.3.13;
`cmt_fip_write_valid`, `cmt_fip_write_phys_reg`, `cmt_fip_write_thread` added
to new Section 3.3.14 sub-table.

#### COMMIT-M4 (MINOR): `committedStores` not in Key State Variables table

**Issue:** `committedStores[tid]` is documented in Section 2.5 as a
per-thread register (flip-flop) and participates in the `emptyROB` four-way
conjunction (Section 2.7), but it is not listed in the Key State Variables
table (Section 2.11). This makes it easy to overlook when implementing the
`emptyROB` logic.

**C++ Validation:** C++ declares `bool committedStores[MaxThreads]` at
[commit.hh:437](file:///home/cp/gem5/src/cpu/o3/commit.hh#L437), set during
commit loop at [commit.cc:1287-1288](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1287-L1288),
cleared at tick start at [commit.cc:613](file:///home/cp/gem5/src/cpu/o3/commit.cc#L613).
It is an internal Commit state variable, not an interface signal.

**Validated:** Yes. The variable was documented in Section 2.5 but omitted
from the state variables table.

**Change:** Added `committedStores[MaxThreads]` to the Key State Variables
table (Section 2.11) with full description: flip-flop behavior, set/clear
timing, role in `emptyROB` conjunction, and note that it is internal to
Commit (not an interface signal).

### Second-Round Review Issues

#### COMMIT-S5 (SIGNIFICANT): `FetchTrapPending` state is dead code in gem5

**Issue (GLM S1):** The `FetchTrapPending` state transition references wrong
C++ lines; the state is dead code in gem5 — no code ever assigns
`commitStatus[tid] = FetchTrapPending`.

**C++ Validation:** Confirmed. Searching the entire gem5 O3 codebase for
`FetchTrapPending` yields only `== FetchTrapPending` comparisons (5
occurrences in commit.cc at lines 433, 1442, 1465, 1484, 1511) and the enum
declaration at commit.hh:110. There is zero `= FetchTrapPending` assignment.
The state appears only in thread eligibility checks within
`getCommittingThread()` and `updateStatus()`. It was likely intended for
fetch-originated traps on exiting threads but was never implemented.

**Validated:** Yes. Dead code confirmed.

**Change:** Updated Section 5.1 state description to mark `FetchTrapPending`
as dead code with explanation. Updated the state machine diagram to label it
"DEAD CODE — never entered in gem5; omit in hardware." Updated the transition
table to mark both `Running → FetchTrapPending` and
`FetchTrapPending → ROBSquashing` as dead transitions. Added note in
Section 2.8 thread eligibility that `FetchTrapPending` is never entered.

#### COMMIT-S6 (SIGNIFICANT): Missing `num_squashing_threads` gate on `commitInsts()`

**Issue (GLM S2):** The C++ code skips `commitInsts()` when all threads are
squashing, but the spec's Section 4.1 per-cycle behavior does not document
this gate.

**C++ Validation:** Confirmed. At [commit.cc:858-864](file:///home/cp/gem5/src/cpu/o3/commit.cc#L858-L864):
```cpp
if (num_squashing_threads != numThreads) {
    getInsts();
    commitInsts();
}
```
When all threads are in `ROBSquashing` state, both ROB insertion and commit
are skipped entirely. This is an optimization — if every thread is squashing,
there is no useful work for commit to do.

**Validated:** Yes. The gate is present in the C++ code and was missing from
the spec.

**Change:** Updated Section 4.1 step 1 to include the `num_squashing_threads`
count and the gate condition. When `num_squashing_threads == numThreads`,
steps 2–3 (ROB insertion and commit) are skipped.

#### COMMIT-S7 (SIGNIFICANT): `bc_squash_inst` semantic mismatch with top-level spec

**Issue (GLM S3):** The top-level spec (Section 3.2.1) describes
`bc_squash_inst` as "Instruction causing non-mispredict squash," implying it
is NULL for branch mispredicts. The C++ code sets `squashInst` for **all**
IEW-originated squashes, including branch mispredicts.

**C++ Validation:** Confirmed. At [commit.cc:835-836](file:///home/cp/gem5/src/cpu/o3/commit.cc#L835-L836):
```cpp
toIEW->commitInfo[tid].squashInst = rob->findInst(tid, squashed_inst);
```
This line executes unconditionally for all IEW-originated squashes, including
branch mispredicts. The `mispredictInst` is set separately (only for branch
mispredicts at line 831-832), but `squashInst` is always set. The block spec's
existing description (Section 3.5.1) was already correct; the top-level spec's
description is wrong.

**Validated:** Yes. Semantic mismatch confirmed.

**Change:** Added `bc_squash_inst` to the top-level spec signal consistency
note table (Section 3) documenting the semantic mismatch. Enhanced the signal
description in Section 3.5.1 with a note explaining the discrepancy and
clarifying that for branch mispredicts, both `bc_mispredict_inst` and
`bc_squash_inst` are non-NULL. **Resolved:** The top-level spec (Section 3.2.1)
has been corrected to describe `bc_squash_inst` as set for all IEW-originated
squashes, consistent with this block spec and the C++ code.

#### COMMIT-S8 (SIGNIFICANT): Missing timing spec for WB→ROB `canCommit` visibility

**Issue (GLM S4):** The spec does not document the latency from writeback
completion to `canCommit` flag visibility in the ROB, which is critical for
hardware timing analysis.

**C++ Validation:** In gem5, `markCompletedInsts()` at
[commit.cc:1327-1345](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1327-L1345)
reads from the `iewQueue` TimeBuffer and calls `setCanCommit()`. The latency
is `iewToCommitDelay + 1` cycles. In this spec's WB→ROB direct update model,
the latency is 1 cycle (registered write).

**Validated:** Yes. The timing was not documented.

**Change:** Added Section 4.4 (WB→ROB `canCommit` Visibility Timing) with a
latency table comparing gem5 behavior vs. this spec's direct update model,
and a note on combinational vs. registered update tradeoffs.

#### COMMIT-S9 (SIGNIFICANT): Missing timing spec for ROB insertion → commit eligibility

**Issue (GLM S5):** The spec does not document the minimum latency from ROB
insertion to commit eligibility, which is needed for pipeline timing analysis.

**C++ Validation:** The pipeline depth from Rename to Commit involves
`renameToROBDelay` cycles for ROB insertion, variable IQ wait time, FU
latency, and 1 cycle for `canCommit` visibility. The minimum is
`renameToROBDelay + 2` cycles.

**Validated:** Yes. The timing was not documented.

**Change:** Added Section 4.5 (ROB Insertion → Commit Eligibility Timing)
with a stage-by-stage latency table, minimum/typical commit latency
calculations, and hardware implications for the `emptyROB` logic.

#### COMMIT-S10 (SIGNIFICANT): Missing hardware reset/initialization sequence

**Issue (GLM S6):** The spec lacks a hardware reset sequence documenting the
initial values of all state variables.

**C++ Validation:** The C++ constructor at
[commit.cc:136-151](file:///home/cp/gem5/src/cpu/o3/commit.cc#L136-L151)
and `clearStates()` at
[commit.cc:307-325](file:///home/cp/gem5/src/cpu/o3/commit.cc#L307-L325)
define all initialization values.

**Validated:** Yes. The reset sequence was not documented.

**Change:** Added Section 2.14 (Hardware Reset / Initialization Sequence)
with a complete table of all state variables and their reset values, a
5-step hardware reset sequence, and thread removal (`clearStates`) behavior.

#### COMMIT-M5 (MINOR): Interrupt/fault priority interaction not documented

**Issue (DS review):** Event handling details for interrupt timing and fault
priority could be expanded — specifically, what happens when both an interrupt
and a fault are pending.

**C++ Validation:** The interrupt check occurs at the top of the
`commitInsts()` loop (before ROB head read), while fault detection occurs
inside `commitHead()` (after ROB head read). If the interrupt is processable,
it takes the `TrapPending` path and prevents fault processing. If the
interrupt is deferred, the fault can be processed on the current head
instruction. They cannot both be processed in the same cycle.

**Validated:** Yes. The priority interaction was implicit but not explicitly
documented.

**Change:** Added "Interrupt vs. fault priority" subsection in Section 2.4
with three bullet points explaining the interaction and a summary of the
priority ordering.

#### COMMIT-M6 (MINOR): `rob_empty` vs `rob_head_seqnum` interaction during drain unclear

**Issue (DS review):** The interaction between `rob_empty` and
`rob_head_seqnum` during pipeline drain could be clarified — specifically,
how `lastCommittedSeqNum` is used as a fallback when the ROB is empty.

**C++ Validation:** In `squashAll()` at
[commit.cc:509-510](file:///home/cp/gem5/src/cpu/o3/commit.cc#L509-L510),
when the ROB is empty, `lastCommittedSeqNum[tid]` is used as the squash
boundary instead of `rob->readHeadInst(tid)->seqNum - 1`. During drain, the
last instruction commits (updating `lastCommittedSeqNum`), then
`squashAfter()` is called, and on the next cycle `squashAll()` uses the
fallback value since the ROB is now empty.

**Validated:** Yes. The drain-specific scenario was not explicitly documented.

**Change:** Added "`rob_empty` vs `rob_head_seqnum` during drain" subsection
in Section 2.4.4 with a 6-step drain sequence explaining how
`lastCommittedSeqNum` is used as the fallback and how `bc_rob_empty` asserts
to signal Rename.

#### COMMIT-S11 (SIGNIFICANT): `Idle` vs `Running` state simplification and incorrect transition

**Issue (GLM review Section 10.4):** `Idle` and `Running` are functionally
equivalent — both allow commit attempts; the only difference is which stat
counter is incremented. The spec's transition table listed `ROBSquashing → Idle`
as a valid transition, but the C++ code only transitions to `Running`.

**C++ Validation:** Confirmed. At [commit.cc:617-618](file:///home/cp/gem5/src/cpu/o3/commit.cc#L617-L618),
`commitStatus[tid] = Running` is the only transition from `ROBSquashing`. The
`Idle` state is only set during initialization ([commit.cc:137](file:///home/cp/gem5/src/cpu/o3/commit.cc#L137)),
thread removal ([commit.cc:309](file:///home/cp/gem5/src/cpu/o3/commit.cc#L309)),
and CPU takeover ([commit.cc:384](file:///home/cp/gem5/src/cpu/o3/commit.cc#L384)).
After the first squash completes, the state becomes `Running` and never returns
to `Idle`. Both states are treated identically in `getCommittingThread()`
([commit.cc:1440-1442](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1440-L1442)).

**Validated:** Yes. The transition was incorrect and the simplification
recommendation is valid.

**Change:** (1) Updated Section 5.1 `Idle` state description to note it is
only set during initialization and recommend merging with `Running` into a
single `Active` state for hardware. (2) Removed the incorrect `ROBSquashing →
Idle` transition from the transition table. (3) Added annotation to the state
machine diagram noting the `Idle`/`Running` equivalence.

#### COMMIT-S12 (SIGNIFICANT): Store commit signaling under variable D-cache latency

**Issue (DS review Section 8.5):** The spec documents `hasStoresToWB` and
`committedStores` but does not discuss the implications of variable D-cache
latency on `emptyROB` assertion timing and non-speculative instruction
scheduling.

**C++ Validation:** In gem5, `iewStage->hasStoresToWB(tid)` at
[commit.cc:887,1133,1189](file:///home/cp/gem5/src/cpu/o3/commit.cc#L887)
is a direct function call into the LSQ with no pipelining or buffering. The
signal remains asserted for as many cycles as the D-cache takes to complete
the store writeback. With variable D-cache latency (L1 hit vs. L2 miss vs.
memory access), this duration is unbounded.

**Validated:** Yes. The variable-latency interaction was not documented.

**Change:** Added "Variable D-cache latency impact" subsection to Section 4.3
with two effects: (1) `emptyROB` delay while stores complete writeback, and
(2) non-speculative instruction scheduling delay. Added note about the
dedicated point-to-point wire requirement for `hasStoresToWB`.

#### COMMIT-M7 (MINOR): `SquashWidth` parameter missing from design parameters table

**Issue (MM review Section 8.5):** `SquashWidth` has hardware implications
(ROB walk latency, FIP write port count, RenameMap recovery bandwidth) but
is not listed in the parameters table and no recommended default is provided.

**C++ Validation:** `SquashWidth` is a hardware-only parameter — gem5 processes
the entire ROB in one `tick()` call. There is no C++ equivalent.

**Validated:** Yes. The parameter was referenced but not tabulated.

**Change:** Added `SquashWidth` to the design parameters table (Section 6)
with recommended range of 4–8, hardware implications, and note that it is a
hardware-only parameter.

#### COMMIT-M8 (MINOR): `trapLatency = 13` default rationale undocumented

**Issue (MM review Section 8.5):** The default value of 13 cycles is
documented but its relationship to the OS's interrupt-delivery latency is not
explained.

**C++ Validation:** The default comes from [BaseO3CPU.py:132](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L132).
The value models the OS's interrupt-delivery latency — the time from trap
detection to the OS handler being ready to receive control. This is
ISA- and OS-dependent.

**Validated:** Yes. The rationale was missing.

**Change:** Added rationale to the `trapLatency` parameter description in
Section 6, noting the OS interrupt-delivery latency modeling, ISA dependency,
and recommendation for per-ISA configurability.

#### COMMIT-M9 (MINOR): Drain-time arithmetic lacks worked example

**Issue (MM review Section 8.5):** Section 4.6 provides formulas for FIP
drain time but no worked example illustrating the interaction between
commit-time frees and FIP drain bandwidth.

**C++ Validation:** Not applicable — FIP drain is a spec-only deviation
(gem5 drains FIP in Rename, not Commit).

**Validated:** Yes. The worked example was missing.

**Change:** Added worked example to Section 4.6 with three scenarios: no
commits (all ports for FIP), 4 commits (half ports for FIP), and 8 commits
(FIP completely starved). Uses `ROBSize=256, MaxWidth=8, MaxDestRegs=2,
commitWidth=8`.

#### COMMIT-M10 (MINOR): `cmt_map_set_req_valid` area impact not estimated

**Issue (MM review Section 8.5):** The `cmt_map_set_req_valid[commitWidth × MaxDestRegs]`
dimension is correct but the area impact of the resulting RenameMap setEntry
ports is not noted.

**C++ Validation:** Not applicable — area estimation is a hardware-only concern.

**Validated:** Yes. The area budget note was missing.

**Change:** Added "Area budget note" to Section 3.3.1 granularity subsection,
estimating port counts for 4-wide/2-dest (8 ports) and 8-wide/2-dest (16
ports) designs, and noting the option of time-multiplexing to reduce physical
port count.

#### COMMIT-M11 (MINOR): `youngestSeqNum` dual-writer design duplicated across specs

**Issue (MM review Section 8.6):** The `youngestSeqNum` dual-writer
arbitration is described in both Commit spec Section 7.5 and ROB spec
Section 2.7.3. A single canonical reference should be designated to prevent
divergence.

**C++ Validation:** The dual-writer design is a spec deviation (gem5 updates
`youngestSeqNum` in `getInsts()` at [commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318);
this spec shifts the ROB-insert update to the ROB block). The arbitration
priority (squash over insert) is defined in the Commit spec.

**Validated:** Yes. The canonical reference was not designated.

**Change:** Added canonical reference declaration to Section 7.5, stating
that this section is the authoritative source for `youngestSeqNum` dual-writer
arbitration and the ROB spec should defer here.

#### COMMIT-M12 (MINOR): `bc_non_spec_seqnum` guard live-lock avoidance lacks example

**Issue (MM review Section 8.5):** The two-condition guard for
`bc_non_spec_seqnum` is documented (Section 2.3.1) but the live-lock
avoidance mechanism between `inst_num == 0` and `!hasStoresToWB` could use
a concrete example.

**C++ Validation:** The guard at [commit.cc:1133](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1133)
is `if (inst_num > 0 || iewStage->hasStoresToWB(tid))`. Without `inst_num == 0`,
Commit would re-clear `canCommit` every cycle, preventing the non-speculative
instruction from ever executing.

**Validated:** Yes. The live-lock scenario was not illustrated.

**Change:** Added "Live-lock avoidance scenario" to Section 2.3.1, describing
the cycle-by-cycle live-lock that would occur without `inst_num == 0`, and
clarifying that condition (b) is independently required for memory ordering.

#### Issues Found to Be Already Addressed

The following issues from the reviews were found to be already addressed in
the current spec (from prior review rounds):

| Issue | Reviewer | Status | Location |
|-------|----------|--------|----------|
| Missing `emptyROB` four-way conjunction logic | GLM, Kimi | Already documented | Section 2.7 |
| Missing `committedStores` flag behavior | GLM, Kimi | Already documented | Section 2.5, Section 2.11 |
| Missing SMT commit arbitration signals | GLM | Already documented | Section 3.7 |
| Missing `checkEmptyROB` logic | Kimi | Already documented | Section 2.7 |
| Missing store writeback timing | GLM | Already documented | Section 4.3 |
| `cmt_map_set_req_valid` dimension wrong in top-level spec | GLM S7 | Already fixed in block spec | Section 3.3.1; top-level spec gap noted in consistency table |
| Incomplete signal definitions | GLM, Kimi | Already extensive | Section 3 (all interfaces) |
| Commit loop critical path mitigation for `commitWidth ≥ 8` | DS | Already documented | Section 4.1 (5 mitigation strategies) |
| Interrupt handling SMT support limitation | DS, GLM | Already documented | Section 2.10 (SMT limitation note) |
| `bc_squash_inst` semantic mismatch with top-level spec | DS, GLM | Already documented | Section 3 consistency table + Section 3.5.1 |
| `bc_serialize_after_active` detection window gap | GLM | Already documented | Section 3.5.4 (timing concern note) |
| `Aggressive` commit policy unimplemented | GLM, Kimi | Already documented | Section 2.8 (note) |
| `noCapableFU` panic → MCE for hardware | Kimi | Already documented | Section 2.2 (HW replacement note) |
| PC event queue simulation artifact | Kimi | Already documented | Section 2.3.3 step 15 |
| `checkEmptyROB` combinational synthesis constraint | Kimi | Already documented | Section 2.7 (synthesis constraint) |
| 11 signals missing/incorrect in top-level spec | GLM | Already documented | Section 3 consistency table |
| Per-branch checkpointing cross-reference | MM | Already referenced | Section 4.2.1 (cross-reference to Rename spec) |

#### Issues Found to Be Invalid

| Issue | Reviewer | Assessment |
|-------|----------|------------|
| Missing detailed signal definitions (widths, directions, names) | GLM | **Invalid** — Section 3 already provides widths, directions, and names for all interface signals. The remaining gaps are in the top-level spec, not this block spec. |
| Missing timing constraints/latencies | GLM, Kimi | **Partially invalid** — Section 4 already provides substantial timing information (Sections 4.1–4.3, 4.6). The specific gaps (WB→ROB, ROB insertion→commit) are addressed as COMMIT-S8 and COMMIT-S9 above. |
| Three SRAM write ports for ROB — half-cycle time-multiplexing lacks waveform detail | MM | **Out of scope** — ROB SRAM port arbitration is documented in the ROB block spec, not the Commit block spec. The Commit spec correctly references the banked SRAM option in Section 4.1. |

### Third-Round Review Issues

#### COMMIT-M13 (MINOR): Store writeback initiation not explicitly described as triggered by `doneSeqNum` advance

**Issue (Kimi I1):** The spec mentions `committedStores[tid]` and `doneSeqNum` but does not clearly document that `doneSeqNum` advancing past a store is the implicit trigger for IEW/LSQ to begin D-cache writeback.

**C++ Validation:** In gem5, IEW calls `commitStores()` at [iew.cc:1494](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1494) when it observes `doneSeqNum` advancing past a store. There is no explicit Commit→IEW "begin store writeback" signal.

**Validated:** Yes. The trigger mechanism was not documented.

**Change:** Added "Store writeback initiation" paragraph to Section 2.3.3 step 7, explaining that `doneSeqNum` advancement is the implicit trigger for IEW/LSQ store writeback.

#### COMMIT-M14 (MINOR): `freeingInProgress` buffer physical location is ambiguous

**Issue (Kimi I2):** The spec says "owned by Commit" and "Rename populates the buffer" but the physical placement (Commit vs. Rename) is left ambiguous.

**C++ Validation:** In gem5, `freeingInProgress` is in Rename (zero references in commit.cc/commit.hh). This spec transfers ownership to Commit — the buffer is physically located in the Commit block.

**Validated:** Yes. The physical location was not explicitly stated.

**Change:** Updated Section 2.9 buffer ownership bullet to explicitly state "physically located within the Commit block, not in Rename" with cross-reference to Section 3.4.2 and Section 7.3. **Resolved:** The top-level spec (Section 3.3.14) has been updated to definitively state the FIP buffer is physically located in Commit.

#### COMMIT-M15 (MINOR): `cmt_map_is_commit` width/granularity is unclear

**Issue (Kimi I3):** The signal is defined as 1 bit, but it is unclear whether this is a per-slot signal or a global cycle qualifier for `commitWidth × MaxDestRegs` setEntry operations.

**C++ Validation:** In gem5, Commit and Rename use separate code paths and never call `setEntry()` in the same cycle for the same thread. A global qualifier is sufficient.

**Validated:** Yes. The granularity was not specified.

**Change:** Added "Granularity" note to Section 3.3.1 `cmt_map_is_commit` signal description, clarifying it is a global cycle qualifier (1 bit for all slots), not per-slot. **Resolved:** The top-level spec (Section 3.3.13) has been updated to include the `cmt_map_is_commit` granularity note.

#### COMMIT-M16 (MINOR): `iew_has_stores_to_wb` timing not explicitly stated as same-cycle combinational

**Issue (Kimi I4):** Section 3.6 defines this as "Combinational (dedicated wire)" but does not explicitly state "same-cycle combinational — no register."

**C++ Validation:** `iewStage->hasStoresToWB(tid)` is a direct function call with no cycle delay.

**Validated:** Yes. The explicit timing statement was missing.

**Change:** Added "Timing: Same-cycle combinational — no register at the IEW→Commit boundary" to Section 3.6 signal description. **Resolved:** The top-level spec (Section 3.2.1) has been updated to rename `bc_iew_has_stores_to_wb` to `iew_has_stores_to_wb` and note it is a dedicated wire.

#### COMMIT-M17 (MINOR): Interrupt check timing relative to commit loop not explicitly labeled

**Issue (Kimi I5):** Section 2.10 does not explicitly state that the interrupt check is combinational with respect to the commit loop.

**C++ Validation:** Both `propagateInterrupt()` and `handleInterrupt()` execute within the same `tick()` call — same cycle, combinational.

**Validated:** Yes. The timing was implicit but not explicit.

**Change:** Added "combinational with respect to the commit loop" clarification to Section 2.10 interrupt injection timing paragraph.

#### COMMIT-M18 (MINOR): `trapLatency` unit not stated

**Issue (Kimi I6):** The spec does not state whether `trapLatency` is measured in core clock cycles or ISA timer ticks.

**C++ Validation:** `cpu->clockEdge(latency)` uses core clock cycles.

**Validated:** Yes. The unit was missing.

**Change:** Added "Measured in core clock cycles (not ISA timer ticks)" to Section 6 `trapLatency` parameter description.

#### COMMIT-M19 (MINOR): `youngestSeqNum` dual-writer arbitration is a hardware design choice not derived from gem5

**Issue (Kimi I7):** The dual-writer arbitration rule (squash over insert) cannot be validated against gem5 because gem5 has only one writer.

**C++ Validation:** In gem5, `youngestSeqNum` is updated only in `getInsts()` at [commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318). The dual-writer design is a spec deviation.

**Validated:** Yes. The design choice was not labeled as such.

**Change:** Added "Hardware design choice (not derived from gem5)" note to Section 7.5 dual-writer arbitration paragraph.

#### COMMIT-M20 (MINOR): `cpu->trap()` atomicity assumption should be noted

**Issue (Kimi I8):** The spec treats `cpu->trap()` as an atomic ISA state update within the commit cycle, but hardware may need multiple cycles for trap handling.

**C++ Validation:** gem5's own comment at [commit.cc:1212-1213](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1212-L1213) notes this is "slightly unrealistic in terms of timing."

**Validated:** Yes. The atomicity assumption was not documented.

**Change:** Added "Atomicity assumption" note to Section 2.3.2 step 3, explaining that hardware may pipeline trap handling across multiple cycles and that `noSquashFromTC` ensures atomicity regardless.

#### COMMIT-M21 (MINOR): `generateTCEvent` trigger context not explained

**Issue (Kimi I9):** The spec documents `tcSquash` but does not explain what triggers `generateTCEvent` in the broader system.

**C++ Validation:** `generateTCEvent()` is called when an external agent (debugger, GDB stub) writes to the `ThreadContext`.

**Validated:** Yes. The trigger context was missing.

**Change:** Added "Trigger context" paragraph to Section 2.4.2, explaining external agent writes to ThreadContext.

#### COMMIT-M22 (MINOR): Drain logic is fragmented across sections

**Issue (Kimi I10):** Drain logic appears in Section 2.3.3 step 14, Section 2.11, and Section 2.4.4 without cross-references.

**C++ Validation:** The drain logic is indeed spread across multiple sections.

**Validated:** Yes. Cross-references were missing.

**Change:** Added cross-references in Section 2.3.3 step 14 pointing to Section 2.4.4 (full drain sequence) and Section 2.11 (drain state variables).

#### COMMIT-M23 (MINOR): `bc_serialize_after_active` detection window lacks concrete mitigation

**Issue (DS R3, GLM R4):** The spec notes the detection window gap but the recommendation is vague ("may choose to detect earlier"). A concrete signal definition would strengthen the spec.

**C++ Validation:** In gem5, Rename converts `SerializeAfter` to `SerializeBefore` on the next instruction at [rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465). This spec replaces that with a Commit→IQ signal, which has a detection window.

**Validated:** Yes. The recommendation was too vague.

**Change:** Replaced vague "may choose to" language in Section 3.5.4 with a concrete "Recommended mitigation" specifying a `rob_insert_is_serialize_after[InsertWidth]` signal from Rename to IQ.

#### COMMIT-M24 (MINOR): State machine diagram should show Idle/Running merge recommendation

**Issue (GLM R7):** The text recommends merging Idle and Running into Active, but the diagram still shows them as separate states with only a footnote.

**C++ Validation:** Idle and Running are functionally equivalent — both allow commit attempts. Idle is only set during initialization.

**Validated:** Yes. The diagram did not reflect the recommendation.

**Change:** Updated Section 5.1 state machine diagram to show "Idle ≡ Active" and strengthened the footnote from "may merge" to "should merge."

#### COMMIT-M25 (MINOR): `SyscallRetryFault` latency override not noted in trap timing diagram

**Issue (GLM R11):** The `syscallRetryLatency` parameter is documented in Section 6 but the trap timing diagram (Section 4.2.1) does not mention the alternative latency path.

**C++ Validation:** `syscallRetryLatency` overrides `trapLatency` for `SyscallRetryFault` at [commit.cc:476-477](file:///home/cp/gem5/src/cpu/o3/commit.cc#L476-L477).

**Validated:** Yes. The override was not mentioned in the timing section.

**Change:** Added "SyscallRetryFault latency override" note to Section 4.2.1 after the total latency calculation.

#### COMMIT-M26 (MINOR): `TrapPending` state vs `bc_trap_pending` signal distinction unclear

**Issue (Kimi clarity):** The spec uses both `TrapPending` (commit status) and `bc_trap_pending` (backward bus signal) without clarifying the relationship.

**C++ Validation:** `bc_trap_pending` is derived from `commitStatus[tid] == TrapPending` and asserted on the backward bus via `toIEW->commitInfo[tid].trapPending`.

**Validated:** Yes. The relationship was implicit.

**Change:** Added note to Section 2.4.1 clarifying that `bc_trap_pending[tid]` is derived from `commitStatus[tid] == TrapPending`.

#### COMMIT-M27 (MINOR): `commitHead` return value semantics split across sections

**Issue (Kimi clarity):** The `commitHead` return value semantics are described across Sections 2.3.1–2.3.3 and Section 4.1 without a single summary.

**C++ Validation:** `commitHead()` returns `true` for normal commit and squashed-instruction silent retire; returns `false` for non-speculative, fault, and stall conditions.

**Validated:** Yes. A summary was missing.

**Change:** Added `commitHead` return value summary table after Section 2.3.3.

#### COMMIT-M28 (MINOR): `rob_retire_count_actual` semantics unclear

**Issue (Kimi I3 in interfaces):** The signal is defined but it is unclear whether it is purely informational or used for flow control.

**C++ Validation:** In gem5, `retireHead()` retires one instruction per call with no multi-retire acknowledgment. The signal is not needed for flow control.

**Validated:** Yes. The semantics were not specified.

**Change:** Added note to Section 3.2.2 `rob_retire_count_actual` signal description clarifying it is for debug/observability and may be omitted.

### Fourth-Round Review Issues

#### COMMIT-S13 (SIGNIFICANT): `freeingInProgress` drain starvation has no resolution mechanism

**Issue (GLM #1, Kimi #2, MM CMT-8):** When commit-time frees consume all
`MaxWidth × MaxDestRegs` ports, the FIP drain is completely starved. The spec
documents this scenario but provides no mitigation.

**C++ Validation:** Not applicable — FIP drain is a spec-only deviation
(gem5 drains FIP in Rename, not Commit). The starvation scenario is real
for hardware implementations.

**Validated:** Yes. Forward-progress guarantee is needed.

**Change:** Added "Drain starvation resolution" subsection to Section 2.9
with three concrete mechanisms: (1) minimum drain reservation (recommended),
(2) starvation counter, (3) proof of no persistent starvation. Recommended
option 1 as the default.

#### COMMIT-S14 (SIGNIFICANT): Commit loop critical path mitigation lacks default recommendation

**Issue (GLM #4, Kimi #1):** Five mitigation strategies are listed but no
default is mandated. A hardware designer must evaluate all five independently.

**C++ Validation:** The combinational cascade is a hardware-only concern.
The C++ loop is sequential software.

**Validated:** Yes. A default recommendation is needed.

**Change:** Added "Default recommendation" paragraph to Section 4.1 after
the five mitigation strategies, recommending mitigations 1+2 for
`commitWidth ≥ 4`, additionally mitigation 5 for `commitWidth ≥ 8`, and
mitigation 3 only for `commitWidth ≥ 16`.

#### COMMIT-M29 (MINOR): `cpu->trap()` multi-cycle handling interface not specified

**Issue (GLM #5, Kimi I8):** The atomicity assumption note acknowledges
hardware may need multiple cycles but no interface signals or state machine
are defined for multi-cycle trap handling.

**C++ Validation:** gem5's own comment at [commit.cc:1212-1213](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1212-L1213)
notes this is "slightly unrealistic in terms of timing." The `noSquashFromTC`
guard exists but no multi-cycle extension is defined.

**Validated:** Yes. Interface signals are needed for multi-cycle trap.

**Change:** Added "Multi-cycle trap handling (optional extension)" note to
Section 2.3.2 with `trap_state[tid]` and `trap_update_done[tid]` signal
definitions and the state machine behavior.

#### COMMIT-M30 (MINOR): `bc_serialize_after_active` detection window mitigation signal ownership unclear

**Issue (GLM #6, DS CMT-3, Kimi #10/15):** The recommended
`rob_insert_is_serialize_after` signal is defined in the Commit spec but
would be implemented in the Rename and IQ blocks. Cross-spec ownership is
unclear. Cross-references between Section 3.5.4 and Section 7.2 are loose.

**C++ Validation:** In gem5, `SerializeAfter` is handled by Rename converting
to `SerializeBefore` at [rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465).
The `rob_insert_is_serialize_after` signal is a spec-only addition.

**Validated:** Yes. Signal ownership and cross-references need clarification.

**Change:** (1) Added "Signal ownership note" to Section 3.5.4 clarifying
that `rob_insert_is_serialize_after` definition belongs in IQ/Rename specs.
(2) Added explicit cross-reference from Section 7.2 to Section 3.5.4 as
the authoritative signal definition. (3) Added "Cross-references" block to
Section 3.5.4 signal description with pointers to all related sections.

#### COMMIT-M31 (MINOR): Interrupt SMT extension not specified

**Issue (GLM #7, DS CMT-4, MM CMT-4):** The spec documents the thread-0-only
limitation but provides no concrete hardware extension design for per-thread
interrupt support.

**C++ Validation:** `interrupt` is global ([commit.hh:420](file:///home/cp/gem5/src/cpu/o3/commit.hh#L420)),
`canHandleInterrupts` is global ([commit.hh:450](file:///home/cp/gem5/src/cpu/o3/commit.hh#L450)),
`handleInterrupt()` only processes thread 0 ([commit.cc:683](file:///home/cp/gem5/src/cpu/o3/commit.cc#L683)).

**Validated:** Yes. A concrete extension proposal is needed.

**Change:** Added "SMT interrupt extension (optional)" subsection to
Section 2.10 with a table of per-thread signal/variable modifications and
the logic replication description.

#### COMMIT-M32 (MINOR): `checker` interactions not explicitly marked as simulation artifacts

**Issue (GLM #12):** The spec marks `commitTick` and PC event queue as
simulation artifacts but does not mention `cpu->checker` calls.

**C++ Validation:** `cpu->checker->verify()` at [commit.cc:1029-1031](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1029-L1031)
and [commit.cc:1201-1203](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1201-L1203)
is a simulation-only verification mechanism.

**Validated:** Yes. Explicit marking is needed for consistency.

**Change:** Added "Additional simulation artifacts omitted from hardware"
note after Section 2.3.3 step 15, listing `cpu->checker`,
`cpu->traceFunctions()`, `updateComInstStats()`, and `cpu->instDone()`.

#### COMMIT-M33 (MINOR): `checkEmptyROB` gating conditions not fully specified

**Issue (Kimi #6):** The spec captures the role of `checkEmptyROB` but does
not enumerate the exact conditions for setting and clearing it in a truth table.

**C++ Validation:** The set condition is `changedROBNumEntries[tid] AND
rob->isEmpty(tid)` at [commit.cc:868-875](file:///home/cp/gem5/src/cpu/o3/commit.cc#L868-L875).
Clear is unconditional after evaluation at [commit.cc:888](file:///home/cp/gem5/src/cpu/o3/commit.cc#L888)
and safety-cleared in `updateStatus()` at [commit.cc:429](file:///home/cp/gem5/src/cpu/o3/commit.cc#L429).

**Validated:** Yes. A truth table makes the conditions explicit.

**Change:** Added "`checkEmptyROB` set/clear truth table" to Section 2.7
with all conditions and the key invariant that the flag is never held across
cycles.

#### COMMIT-M34 (MINOR): `SquashWidth` vs. `RmapSquashWidth` terminology unclear

**Issue (Kimi #11):** The Commit spec uses `SquashWidth` while the RenameMap
block spec uses `RmapSquashWidth`. A designer's mental model may diverge.

**C++ Validation:** Both parameters are hardware-only (no gem5 equivalent).
`SquashWidth` models the ROB walk bandwidth; `RmapSquashWidth` models the
RenameMap write-port count.

**Validated:** Yes. Clarification is needed.

**Change:** Added "`SquashWidth` vs. `RmapSquashWidth`" note to Section 3.4.2
explaining the relationship and recommended default.

#### COMMIT-M35 (MINOR): HTM C++ line references not cited

**Issue (Kimi #12):** The spec omits HTM but does not cite the specific C++
lines, making it harder to revisit HTM support later.

**C++ Validation:** HTM interactions are at [commit.cc:929-933](file:///home/cp/gem5/src/cpu/o3/commit.cc#L929-L933),
[commit.cc:996-1008](file:///home/cp/gem5/src/cpu/o3/commit.cc#L996-L1008),
[commit.cc:1143,1166-1178](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1143).

**Validated:** Yes. Line references aid future extension.

**Change:** Added "Key C++ HTM references for future extension" list to
Section 2.12 with 6 specific line references covering nesting depth, fault
conversion, interrupt postponement, state assertion, state variables, and reset.

#### COMMIT-M36 (MINOR): `_status` / `_nextStatus` hardware mapping not documented

**Issue (Kimi #14):** The C++ per-cycle update mechanism for `_status` and
`_nextStatus` is not explicitly mapped to hardware.

**C++ Validation:** `_status` is copied from `_nextStatus` at the end of
`tick()` at [commit.cc:126-127](file:///home/cp/gem5/src/cpu/o3/commit.cc#L126-L127).

**Validated:** Yes. The hardware equivalent should be documented.

**Change:** Added "`_status` / `_nextStatus` hardware mapping" note to
Section 2.14 explaining the registered state register pattern.

#### COMMIT-M37 (MINOR): `pc[tid]` PCStateBase requires fixed-width encoding for HW

**Issue (Kimi #9):** The spec does not enumerate the `PCStateBase` fields
needed for the trap-squash redirect via `bc_commit_pc`.

**C++ Validation:** `PCStateBase` is ISA-specific with polymorphic fields.

**Validated:** Yes. A brief HW encoding note is needed.

**Change:** Added "`bc_commit_pc` HW encoding note" to Section 3.5.1 with
typical field list and ISA-specific sizing guidance.

#### COMMIT-M38 (MINOR): ROB SRAM write-port analysis for WB→ROB `canCommit` updates

**Issue (Kimi #7):** The `getInsts()`/`markCompletedInsts()` removal requires
WB→ROB `canCommit` writes, but the ROB SRAM write port pressure is not analyzed.

**C++ Validation:** Not applicable — area estimation is a hardware-only concern.

**Validated:** Yes. Port-count analysis is needed.

**Change:** Added "ROB SRAM write-port analysis" table to Section 7.5
enumerating all write sources (WB→ROB, Commit clearCanCommit, Rename insert)
with port counts and mitigation options.

#### COMMIT-M39 (MINOR): `freeingInProgress` buffer depth justification

**Issue (MM CMT-8):** The claim that `ROBSize × 2` is "sufficient for most
ISAs" lacks empirical justification.

**C++ Validation:** Not applicable — buffer sizing is a hardware-only concern.

**Validated:** Yes. ISA-specific justification is needed.

**Change:** Updated Section 2.9 buffer depth note with ISA-specific data
(RISC-V ≤2, x86 ≤2, ARM ≤2 destination registers) and recommendation to
size for the target ISA's worst-case `MaxDestRegs`.

#### COMMIT-M40 (MINOR): `trapLatency` ISA-specific guidance missing

**Issue (MM CMT-9):** No guidance on how to derive `trapLatency` for a new ISA.

**C++ Validation:** The default of 13 comes from [BaseO3CPU.py:132](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L132).

**Validated:** Yes. ISA-specific guidance is needed.

**Change:** Added "Recommended `trapLatency` values by ISA" table to Section 6
with RISC-V (3–5), ARM (5–10), and x86-64 (10–15) recommendations.

#### COMMIT-M41 (MINOR): SMT drain behavior not documented

**Issue (MM R10):** The spec does not discuss what happens when one thread
drains while others continue executing.

**C++ Validation:** `drainPending` and `drainImminent` are global variables
in gem5 ([commit.hh:405-412](file:///home/cp/gem5/src/cpu/o3/commit.hh#L405-L412)).

**Validated:** Yes. SMT drain behavior needs clarification.

**Change:** Added "SMT drain behavior" note to Section 2.4.4 explaining
global drain semantics, per-thread drain progression, and the requirement
for all threads to reach quiescent state.

#### COMMIT-M42 (MINOR): Consistency table missing `cmt_map_is_commit` granularity and top-level spec deviations

**Issue (GLM #8, #13):** The consistency table in Section 3 does not include
the `cmt_map_is_commit` granularity gap, the outdated reclamation description
in top-level spec Section 2.7, or the FIP buffer location ambiguity in
top-level spec Section 3.3.14.

**C++ Validation:** These are documentation gaps between the block spec and
the top-level spec, confirmed by cross-referencing.

**Validated:** Yes. The consistency table should be comprehensive.

**Change:** Added 3 entries to the Section 3 consistency table:
`cmt_map_is_commit` granularity, top-level spec Section 2.7 outdated
reclamation description, and top-level spec Section 3.3.14 FIP buffer
location ambiguity. **Resolved:** All 3 gaps have been corrected in the
top-level spec: `cmt_map_is_commit` granularity note added to Section 3.3.13;
Section 2.7 reclamation description updated to reflect direct Commit→FreeList
path; Section 3.3.14 FIP buffer location definitively stated as Commit.

#### COMMIT-M43 (MINOR): `iew_has_stores_to_wb` naming reconciliation recommendation missing

**Issue (GLM #9, MM CMT-3):** The naming inconsistency is documented but no
reconciliation recommendation is provided.

**C++ Validation:** `iewStage->hasStoresToWB(tid)` is a direct function call,
not a backward bus signal.

**Validated:** Yes. A recommendation is needed.

**Change:** Added "Recommendation" to Section 3.6 signal description
proposing two options: (a) use plain name (preferred) or (b) add prominent
note about `bc_` prefix being a naming convention artifact. **Resolved:**
The top-level spec (Section 3.2.1) has been updated to rename
`bc_iew_has_stores_to_wb` to `iew_has_stores_to_wb` and note it is a
dedicated wire (not a backward bus signal), adopting option (a).

#### Issues Found to Be Already Addressed

The following issues from the fourth-round reviews were found to be already
addressed in the current spec (from prior review rounds):

| Issue | Reviewer | Status | Location |
|-------|----------|--------|----------|
| Top-level spec has 10+ missing/incorrect signals | DS CMT-1, MM CMT-1 | Already documented | Section 3 consistency table |
| `bc_squash_inst` semantic mismatch with top-level spec | DS CMT-2, GLM #2, Kimi #5 | Already documented | Section 3 consistency table + Section 3.5.1 |
| `bc_serialize_after_active` detection window hazard | DS CMT-3 | Already documented with mitigation | Section 3.5.4 |
| RenameMap `setEntry` port scaling deferred | DS CMT-5 | Already documented with area budget note | Section 3.3.1 |
| `rob_retire_count_actual` optional | DS CMT-6, GLM #14, Kimi #13 | Already documented | Section 3.2.2 |
| HTM support omitted | DS CMT-7, MM CMT-7 | Already documented | Section 2.12 |
| `cmt_map_set_req_valid` dimension incorrect in top-level spec | GLM #3, Kimi #3 | Already documented | Section 3 consistency table + Section 3.3.1 |
| Drain logic fragmented across sections | GLM #11 | Already addressed with cross-references | Section 2.3.3 step 14, Section 2.4.4 |
| 8 signals missing from top-level spec | GLM #10 | Already documented | Section 3 consistency table |
| `FetchTrapPending` dead code | GLM #15 | Already documented | Section 5.1 |
| `Idle`/`Running` merge | GLM #16 | Already documented | Section 5.1 |
| D-cache latency unboundedly blocks `emptyROB` | Kimi #8 | Already documented | Section 4.3 |
| `bc_serialize_after_active` is HW-only | Kimi #10 | Already documented | Section 3.5.4, Section 7.2 |
| No verification/test plan | MM CMT-10 | Out of scope for block spec | — |

#### Issues Found to Be Invalid

| Issue | Reviewer | Assessment |
|-------|----------|------------|
| Missing detailed signal definitions | GLM | **Invalid** — Section 3 already provides complete signal definitions. Remaining gaps are in the top-level spec. |
| Missing timing constraints/latencies | GLM, Kimi | **Partially invalid** — Section 4 already provides substantial timing info. Specific gaps addressed as COMMIT-S8/S9 in prior rounds. |
| Three SRAM write ports for ROB half-cycle time-multiplexing | MM | **Out of scope** — ROB SRAM port arbitration is in the ROB block spec. |

### Fifth-Round Review Issues

The following five issues were identified across the DS, GLM, Kimi, and MM
reviews as open design questions that lacked concrete hardware resolution
guidance. They are validated against the C++ source and resolved with specific
hardware design decisions below.

#### COMMIT-S15 (SIGNIFICANT): `canCommit` race between WB write and Commit clear

**Issue (GLM #1, MM CMT-5):** In this spec's WB→ROB direct update model,
WB sets `canCommit` via a registered write (cycle N+1 visibility) while
Commit may clear `canCommit` on the same ROB entry in the same cycle for
non-speculative instructions. If the commit-head read and the WB write target
the same entry, a write-after-read collision occurs: Commit reads
`canCommit = false` (not yet visible from WB), clears it again (redundant),
and the instruction remains blocked until WB re-asserts on the next cycle.

**C++ Validation:** In gem5, `markCompletedInsts()` at
[commit.cc:1330-1345](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1330-L1345)
and `clearCanCommit()` at
[commit.cc:1145](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1145)
execute within the same `tick()` call. The C++ sequential loop processes
`markCompletedInsts()` (which reads from the `iewQueue` TimeBuffer) before
`commitInsts()`, so there is no race in software. The race is a hardware-only
concern arising from the spec's direct WB→ROB model replacing the buffered
TimeBuffer.

**Validated:** Yes. The race exists only in the hardware model.

**Resolution:** Add the following ordering constraint to Section 4.4:

> **WB→ROB `canCommit` write ordering constraint:** The WB write to the ROB
> `canCommit` flag uses a registered (flip-flop) write that becomes visible
> at the rising edge of cycle N+1. The Commit read of `canCommit` at the ROB
> head occurs combinationally in cycle N+1 after the clock edge. Since the
> registered write is evaluated before the combinational read within the same
> cycle, the WB write takes priority over any simultaneous Commit
> `clearCanCommit` on the same entry. Hardware must ensure:
>
> 1. The `canCommit` SRAM/flip-flop write port from WB is evaluated at the
>    rising clock edge (registered write).
> 2. The Commit `clearCanCommit` is a combinational clear that takes effect
>    only if the WB write port is not driving the same entry in the same
>    cycle.
> 3. If both sources target the same ROB entry in the same cycle, the WB
>    write wins (instruction becomes eligible for commit on the next cycle).
>
> This is implemented by a write-port priority mux: WB `setCanCommit` has
> higher priority than Commit `clearCanCommit` on the same entry. The
> `clearCanCommit` is effectively masked when WB is simultaneously writing
> the same entry. This ensures forward progress — the instruction will be
> re-evaluated on the next cycle with `canCommit = true`.

#### COMMIT-S16 (SIGNIFICANT): `squashAfterInst` holding register specification

**Issue (GLM #2, MM CMT-6):** The spec documents `squashAfterInst[tid]` as a
per-thread pointer to the instruction that triggered `squashAfter`, but does
not specify the hardware storage: how many bits, what format, and whether it
holds an instruction reference or a sequence number.

**C++ Validation:** At [commit.cc:596](file:///home/cp/gem5/src/cpu/o3/commit.cc#L596),
`squashAfterInst[tid] = head_inst` stores a `DynInstPtr` (smart pointer to
the full instruction object). At [commit.cc:581](file:///home/cp/gem5/src/cpu/o3/commit.cc#L581),
it is used only as `toIEW->commitInfo[tid].squashInst = squashAfterInst[tid]`
— the pointer is forwarded to the backward bus. The only field consumed by
downstream stages is the sequence number (for squash boundary) and the PC
(for fetch redirect).

**Validated:** Yes. The hardware storage format was not specified.

**Resolution:** Add the following specification to Section 2.6 and Section
2.11:

> **`squashAfterInst` holding register specification:**
>
> | Field | Width | Description |
> |-------|-------|-------------|
> | `squashAfterSeqNum[tid]` | `SeqNumBits` (64 bits) | Sequence number of the instruction that triggered `squashAfter` |
> | `squashAfterPC[tid]` | `PCBits` (ISA-dependent, see Section 3.5.1) | PC of the instruction for fetch redirect |
>
> The holding register stores only the sequence number and PC, not a full
> instruction reference. This is sufficient because:
>
> 1. `squashFromSquashAfter()` uses `squashAfterInst` only to set
>    `bc_squash_inst` (sequence number) and `bc_commit_pc` (PC redirect).
> 2. The ROB can locate the instruction by sequence number if additional
>    fields are needed during the squash walk.
> 3. Storing a full instruction reference would require an SRAM entry or
>    pointer width equal to the ROB entry size, which is wasteful for a
>    single-entry holding register.
>
> The register is written in Phase 1 (cycle N) when `squashAfter()` is
> called and read/cleared in Phase 2 (cycle N+1) when
> `squashFromSquashAfter()` executes. It is a per-thread flip-flop
> register with one write and one read per cycle maximum.

#### COMMIT-S17 (SIGNIFICANT): Map-write-before-free ordering constraint

**Issue (GLM #3, MM CMT-2):** When Commit retires an instruction, it must
update the RenameMap (architectural register mapping) before freeing the old
physical register to the FreeList. If the free occurs before the map write,
a subsequent Rename could allocate the freed register before the architectural
mapping is updated, causing incorrect data forwarding.

**C++ Validation:** In gem5, the map update and free list reclamation are
separated by the pipeline: Commit calls `setEntry()` synchronously within
`commitHead()`, while the free list is reclaimed indirectly through Rename
on a later cycle. The ordering is guaranteed by the pipeline latency. In this
spec's direct Commit→FreeList model, both operations happen in the same
commit cycle, creating a potential ordering hazard.

**Validated:** Yes. The ordering constraint is specific to the direct
Commit→FreeList deviation.

**Resolution:** Add the following ordering constraint to Section 2.9 and
Section 3.4:

> **Map-write-before-free ordering constraint:**
>
> Within a single commit cycle, the RenameMap `setEntry` writes must be
> visible to subsequent Rename reads before the FreeList `free` writes are
> visible to subsequent Rename allocations. This is enforced by:
>
> 1. **RenameMap write:** Registered (1-cycle latency). The `setEntry`
>    write is clocked at the rising edge of cycle N and becomes visible to
>    Rename reads at the start of cycle N+1.
> 2. **FreeList free:** The `cmt_fl_free_req_valid` signal and physical
>    register number are computed combinationally from the commit results
>    and asserted in cycle N, but the FreeList entry only becomes available
>    for Rename allocation at the start of cycle N+1 (same as the RenameMap
>    update).
>
> Since both the RenameMap update and the FreeList update become visible to
> Rename at the same cycle boundary (start of cycle N+1), there is no
> ordering hazard: Rename will see the updated architectural mapping before
> or simultaneously with the freed register becoming available. If a Rename
> allocation in cycle N+1 targets the same architectural register, it will
> read the new mapping (from the committed instruction) and allocate a
> different physical register.
>
> **Critical implementation note:** The FreeList must NOT combinationally
> propagate the freed register to a Rename allocation within the same cycle
> N. The free must be registered. This is satisfied by two mechanisms
> depending on the reclamation path:
> - **Commit-time frees** (normal path): The `cmt_fl_free_req_valid` signal
>   and physical register number are computed combinationally in cycle N but
>   the FreeList entry only becomes available at the start of cycle N+1
>   (registered write port on the FreeList).
> - **FIP drain frees** (squash recovery path): The freed register is written
>   to the FIP buffer in cycle N and only becomes available for drain to the
>   FreeList in cycle N+1 or later (registered write port on the FIP buffer).

#### COMMIT-M46 (MINOR): `bc_rob_empty` is a pulse, not a level signal

**Issue (GLM #4, Kimi #3, MM CMT-1):** The `bc_rob_empty[tid]` signal is
asserted for exactly one cycle when the four-way conjunction
(`checkEmptyROB && rob->isEmpty && !hasStoresToWB && !committedStores`)
evaluates true. It is not a level signal that remains asserted while the ROB
is empty. Consumers (Rename, IEW) that level-detect this signal will miss
the assertion if they sample on a different cycle.

**C++ Validation:** At [commit.cc:886-893](file:///home/cp/gem5/src/cpu/o3/commit.cc#L886-L893),
`emptyROB` is set in the `toIEW` TimeBuffer only when `checkEmptyROB[tid]`
is true. `checkEmptyROB` is cleared unconditionally at
[commit.cc:888](file:///home/cp/gem5/src/cpu/o3/commit.cc#L888) after
evaluation, and also safety-cleared in `updateStatus()` at
[commit.cc:429](file:///home/cp/gem5/src/cpu/o3/commit.cc#L429). The signal
is indeed a single-cycle pulse.

**Validated:** Yes. The pulse behavior is confirmed by C++ but not
explicitly documented in the signal definition.

**Resolution:** Add the following note to Section 3.5.1 and Section 2.7:

> **`bc_rob_empty` pulse behavior:**
>
> `bc_rob_empty[tid]` is a **single-cycle pulse**, not a level signal. It
> asserts for exactly one cycle when the four-way conjunction evaluates true
> and `checkEmptyROB[tid]` was set in the prior cycle. It deasserts on the
> next cycle regardless of whether the ROB remains empty.
>
> **Consumer requirement:** All consumers of `bc_rob_empty` must latch the
> signal on the cycle it is asserted. A level-detecting consumer that polls
> the signal on a subsequent cycle will observe it as deasserted even if the
> ROB is still empty.
>
> Recommended latching convention:
>
> | Consumer | Latch Register | Set On | Clear On |
> |----------|----------------|--------|----------|
> | Rename | `rob_empty_latched[tid]` | `bc_rob_empty[tid]` rising edge | Next Rename allocation for thread `tid` |
> | IEW | `rob_empty_seen[tid]` | `bc_rob_empty[tid]` rising edge | Next IEW instruction dispatch for thread `tid` |
>
> This convention ensures that the empty state is not lost between the
> assertion cycle and the consumer's processing cycle.

#### COMMIT-M44 (MINOR): `drainImminent` must deassert `bc_interrupt_pending`

**Issue (GLM #5, MM CMT-3):** When `drainImminent` is set (at
[commit.cc:1054](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1054)),
`propagateInterrupt()` at
[commit.cc:726-728](file:///home/cp/gem5/src/cpu/o3/commit.cc#L726-L728)
returns early, preventing new interrupt detection. However, an interrupt
that was already latched in `interrupt` (from a prior `propagateInterrupt()`
call) may still be pending. The spec does not document that
`bc_interrupt_pending` must be deasserted when `drainImminent` is true.

**C++ Validation:** At [commit.cc:726-728](file:///home/cp/gem5/src/cpu/o3/commit.cc#L726-L728):
```cpp
if (commitStatus[0] == TrapPending || interrupt || trapSquash[0] ||
        tcSquash[0] || drainImminent)
    return;
```
When `drainImminent` is true, `propagateInterrupt()` returns without
checking for new interrupts. However, if `interrupt` was already set from a
prior cycle, the `interrupt ||` condition also causes early return, but
`handleInterrupt()` at [commit.cc:683](file:///home/cp/gem5/src/cpu/o3/commit.cc#L683)
requires `canHandleInterrupts && cpu->instList.empty()`. During drain, the
instruction list may not be empty yet, so the interrupt remains pending but
unhandled. The `bc_interrupt_pending` signal (if it were a hardware signal)
would remain asserted, causing Fetch to stall unnecessarily.

**Validated:** Yes. The `drainImminent` interaction with the interrupt
signal path is not documented.

**Resolution:** Add the following note to Section 2.10 and Section 2.4.4:

> **`drainImminent` interrupt disable:**
>
> When `drainImminent` is asserted, Commit must deassert
> `bc_interrupt_pending[tid]` on the backward bus, even if a previously
> latched interrupt is still pending in the `interrupt` register. This
> prevents Fetch from stalling on an interrupt that will not be serviced
> until after the drain completes.
>
> Logic:
> ```
> bc_interrupt_pending[tid] = interrupt.valid[tid]
>                             && !drainImminent
>                             && commitStatus[tid] != TrapPending
> ```
>
> After the drain completes and `drainImminent` is deasserted,
> `propagateInterrupt()` will re-evaluate on the next cycle. If the
> interrupt is still asserted by the interrupt controller, a new
> `propagateInterrupt()` call will latch it and `bc_interrupt_pending`
> will be re-asserted.
>
> **Note:** In gem5, `drainImminent` is global (not per-thread) because
> drain requires all threads to reach quiescent state. The per-thread
> extension in Section 2.10 applies the same logic to each thread
> independently: `bc_interrupt_pending[tid]` is gated by the global
> `drainImminent` signal.

### Sixth-Round Review Issues

The following issues were identified across the DS, GLM, and Kimi reviews as
outstanding design questions that lacked concrete resolution. They are validated
against the C++ source and resolved with specific hardware design decisions below.

#### COMMIT-O1 (MEDIUM): `SquashWidth` default value not parameterized

**Issue (DS, GLM):** `SquashWidth` is listed in Section 6 as "4–8 (recommended)"
but no single default is mandated. The Commit spec, ROB spec, and RenameMap spec
could diverge on the assumed value for bandwidth calculations (FIP write ports,
RenameMap recovery bandwidth).

**C++ Validation:** `SquashWidth` is a hardware-only parameter — gem5 processes
the entire ROB in one `tick()` call. There is no C++ equivalent. The concern
about cross-spec consistency is valid — different block specs using different
`SquashWidth` values would produce inconsistent port counts and bandwidth
calculations.

**Validated:** Yes. A concrete default formula is needed.

**Resolution:** Updated Section 6 `SquashWidth` parameter to mandate
`SquashWidth = min(MaxWidth, 8)` as the default, with a configurable override.
Added a note that all block specs must use the same `SquashWidth` value and a
build-time parameter consistency check is recommended.

#### COMMIT-O2 (LOW): Commit loop unrolling combinatorics for `commitWidth > 8`

**Issue (DS, GLM):** The five mitigation strategies in Section 4.1 are
well-specified for `commitWidth ≤ 8`, but for very wide commits (e.g.,
`commitWidth = 12` or `16`), no concrete worked example or timing budget
analysis is provided. The carry-save adder tree for head offset computation
is mentioned but not sized.

**C++ Validation:** The C++ commit loop at
[commit.cc:899-1108](file:///home/cp/gem5/src/cpu/o3/commit.cc#L899-L1108)
is a sequential `for` loop with no timing concern (software executes in zero
simulated time). The combinational cascade is a hardware-only concern.

**Validated:** Yes. A worked example for wide commit widths is needed.

**Resolution:** Added a worked example for `commitWidth = 16` to Section 4.1
showing: (1) eligibility pre-compute with 16-bank ROB SRAM, (2) carry-save
adder tree sizing (O(log2(commitWidth)) ≈ 4 gate levels), (3) two-phase commit
with phase 1 (read + eligibility) and phase 2 (write commit results), and
(4) estimated critical path of ~20 gate delays with two-phase splitting.
Recommended two-phase commit as the default for `commitWidth ≥ 16`.

#### COMMIT-O3 (LOW): `checkEmptyROB` set/evaluate path lacks explicit timing constraint

**Issue (DS, GLM):** The spec notes that `checkEmptyROB` is set and evaluated
combinationally within the same cycle and provides a synthesis constraint
warning. However, no explicit timing assertion (e.g., `set_max_delay` or
equivalent) is specified.

**C++ Validation:** The combinational pulse at
[commit.cc:868-893](file:///home/cp/gem5/src/cpu/o3/commit.cc#L868-L893)
is a software artifact — the `checkEmptyROB` flag is set and cleared within
the same function call. The timing constraint is a hardware-only concern.

**Validated:** Yes. An explicit timing constraint specification is needed.

**Resolution:** Added explicit timing constraint to Section 2.7 synthesis
constraint note: maximum allowed combinational depth of 4 gate delays (2 gates
for the set condition AND plus 2 gates for the four-way conjunction), and an
explicit `set_max_delay = clock_period / 2` synthesis constraint on the
`checkEmptyROB` → `bc_rob_empty` path.

#### COMMIT-O4 (LOW): `bc_serialize_after_active` pending vs committed state

**Issue (DS, GLM):** The spec documents the detection window gap and the
`rob_insert_is_serialize_after` mitigation. However, the behavior when a
`SerializeAfter` instruction is squashed before commitment is not explicitly
modeled — the signal could be re-asserted if the next ROB head is also
`SerializeAfter`.

**C++ Validation:** In gem5, `SerializeAfter` is handled by Rename converting
to `SerializeBefore` at [rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465).
The squash scenario does not arise in gem5's model. In this spec's deviation,
`bc_serialize_after_active` is asserted when a `SerializeAfter` instruction is
at the ROB head. If the instruction is squashed, it is removed from the ROB
and the signal is naturally deasserted.

**Validated:** Yes. The squash behavior clarification is needed for hardware
implementations using the `bc_serialize_after_active` deviation.

**Resolution:** Added "Squash behavior" note to Section 3.5.4
`bc_serialize_after_active` signal description, clarifying that: (1) if a
`SerializeAfter` instruction at the ROB head is squashed, the signal is
deasserted because the instruction is removed from the ROB; (2) the IQ's
`rob_insert_is_serialize_after` latch is naturally cleared by the same squash;
(3) if the new ROB head is another `SerializeAfter` instruction, the signal
is re-asserted; (4) the signal is a function of the current ROB head
instruction, not a sticky latch.

#### COMMIT-O5 (LOW): `iew_to_commit` delay assumptions vs hardware register placement

**Issue (DS, GLM):** The spec assumes `iewToCommitDelay = 1` cycle (forward
register). In hardware, this corresponds to a pipeline register placed at the
IEW→Commit boundary. The register placement determines which cycle the
`ic_squash` signals are sampled. A timing diagram showing the register position
would aid hardware implementation.

**C++ Validation:** The `iewToCommitDelay = 1` cycle is modeled by the
`TimeBuffer<IEWStruct>` at [commit.cc:258-263](file:///home/cp/gem5/src/cpu/o3/commit.cc#L258-L263).
In hardware, this corresponds to a pipeline register at the IEW→Commit
boundary.

**Validated:** Yes. A timing diagram showing the pipeline register position
aids hardware implementation.

**Resolution:** Added `iew_to_commit` pipeline register timing diagram to
Section 3.1 showing: (1) Cycle N — IEW asserts `ic_squash[tid]` combinationally;
(2) Cycle N rising edge — forward register captures the value; (3) Cycle N+1
start — Commit samples the registered value during the squash check phase.

#### COMMIT-M45 (MINOR): `commitToIEWDelay` parameter semantics unclear for hardware

**Issue (DS, GLM observation):** The `commitToIEWDelay` parameter is listed
without a default. Since this spec recommends combinational backward bus
signals (Section 7.6), this parameter is effectively 0 in hardware. The spec
should note that it exists only for backward compatibility with gem5
configurations.

**C++ Validation:** `commitToIEWDelay` at
[commit.cc:109](file:///home/cp/gem5/src/cpu/o3/commit.cc#L109) models the
registered backward bus latency in gem5. With the combinational backward bus
deviation, this latency is eliminated.

**Validated:** Yes. The parameter's hardware semantics should be clarified.

**Resolution:** Updated Section 6 `commitToIEWDelay` parameter description to
note that with the combinational backward bus deviation (Section 7.6), this
parameter is effectively 0 in hardware and exists only for backward
compatibility with gem5 configurations.

### Seventh-Round Review Issues

#### COMMIT-R7-1 (SIGNIFICANT): `generateTrapEvent`/`generateTCEvent` guard conditions not specified

**Issue (DS-COMMIT-1, GLM COMMIT-NEW-1):** The spec does not document the
guard conditions that prevent double-scheduling of trap events. In the C++
implementation, `generateTrapEvent()` does not check `trapInFlight[tid]` or
`thread[tid]->trapPending` before scheduling — the guard is implicit through
the commit flow. `generateTCEvent()` includes `assert(!trapInFlight[tid])`.
Without explicit hardware guards, a race condition could schedule duplicate
trap events, corrupting the `trapSquash[tid]` flag.

**C++ Validation:** `generateTrapEvent()` at
[commit.cc:467-491](file:///home/cp/gem5/src/cpu/o3/commit.cc#L467) has no
guard check. `generateTCEvent()` at
[commit.cc:493-500](file:///home/cp/gem5/src/cpu/o3/commit.cc#L493) has
`assert(!trapInFlight[tid])` at line 496.

**Validated:** Yes. Hardware guard conditions must be explicitly specified.

**Resolution:** Added "Guard conditions for hardware correctness" block to
Section 2.3.2 step 4, documenting: (1) the implicit guard in the C++ flow,
(2) the recommended hardware guard expression for `generateTrapEvent`, (3)
the `assert(!trapInFlight[tid])` guard for `generateTCEvent`, and (4) the
`noSquashFromTC` flag check for TC event scheduling.

#### COMMIT-R7-2 (SIGNIFICANT): `bc_done_seqnum` IEW store-writeback consumption not documented

**Issue (DS-COMMIT-6, GLM COMMIT-NEW-3):** The `bc_done_seqnum` signal
description says "Consumed by Fetch/BAC and IEW" but only documents the
Fetch/BAC use case (BPU training). The IEW store-writeback consumption —
where `doneSeqNum` advancement past a store's seqNum triggers D-cache
writeback — is not described in the signal table.

**C++ Validation:** `commitStores()` at
[iew.cc:1494](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1494) uses
`doneSeqNum` to determine which stores can begin writeback.

**Validated:** Yes. The IEW consumption must be documented in the signal table.

**Resolution:** Updated Section 3.5.1 `bc_done_seqnum` signal description to
include both Fetch/BAC and IEW consumption, with explicit description of the
store-writeback inference mechanism.

#### COMMIT-R7-3 (SIGNIFICANT): `bc_rob_empty` pulse behavior contradicts half-cycle timing

**Issue (GLM COMMIT-NEW-11):** The spec states `bc_rob_empty` asserts when
`checkEmptyROB[tid]` "was set in the prior cycle," but the half-cycle timing
analysis shows `checkEmptyROB` is set and evaluated within the same cycle
(combinational pulse). This is a direct contradiction.

**C++ Validation:** The combinational pulse at
[commit.cc:868-893](file:///home/cp/gem5/src/cpu/o3/commit.cc#L868) sets
and evaluates `checkEmptyROB` within the same function call (same cycle).

**Validated:** Yes. The "prior cycle" language is incorrect.

**Resolution:** Fixed Section 2.7 `bc_rob_empty` pulse behavior description
to state "is set in the same cycle (combinational pulse)" instead of "was
set in the prior cycle."

#### COMMIT-R7-4 (SIGNIFICANT): Multi-cycle trap handling FSM transitions under-specified

**Issue (DS-COMMIT-3, GLM COMMIT-NEW-7):** The spec defines `trap_state` and
`trap_update_done` signals for multi-cycle trap handling but does not provide
the complete FSM transition table. Hardware implementers must infer the
transitions from the prose description.

**C++ Validation:** The C++ implementation uses a single-cycle atomic
`cpu->trap()` call. The multi-cycle FSM is a spec-only extension.

**Validated:** Yes. A complete FSM transition table is needed.

**Resolution:** Added "Multi-cycle trap FSM transitions" table to Section
2.3.2 with all state transitions, conditions, and actions.

#### COMMIT-R7-5 (MINOR): `drain()`/`drainResume()` entry points not specified

**Issue (DS-COMMIT-2, GLM COMMIT-NEW-2):** The `drain()` and `drainResume()`
methods are referenced in the spec (via `drainPending` and `drainImminent`
state variables) but are not documented as interface entry points with signal
definitions.

**C++ Validation:** `drain()` at [commit.cc:327](file:///home/cem5/src/cpu/o3/commit.cc#L327),
`drainResume()` at [commit.cc:329-334](file:///home/cp/gem5/src/cpu/o3/commit.cc#L329).

**Validated:** Yes. Interface signals should be defined.

**Resolution:** Added Section 3.8 "CPU Control Interface: Drain / DrainResume"
with signal definitions, C++ validation references, and hardware behavior
description.

#### COMMIT-R7-6 (MINOR): `rob_find_req` timing depends on ROB lookup implementation

**Issue (DS-COMMIT-8, GLM COMMIT-NEW-4):** The `rob_find_req`/`rob_find_inst`
pair is listed as "Combinational" but the actual latency depends on the ROB's
internal organization (CAM vs. SRAM). The spec should note this dependency.

**C++ Validation:** `rob->findInst()` is a linear scan in C++ — no timing
implication. Hardware timing is implementation-dependent.

**Validated:** Yes. A timing dependency note is needed.

**Resolution:** Added "Timing note on `rob_find_req` → `rob_find_inst`" to
Section 3.2.1, documenting the CAM vs. SRAM latency trade-off and the
assumption of combinational availability. Also added a critical path note
to Section 2.4.3 step 6.

#### COMMIT-R7-7 (MINOR): `freeingInProgress` drain starvation recommendation should be normative

**Issue (DS-COMMIT-4, GLM COMMIT-NEW-8):** The spec recommends option 1
(minimum drain reservation) but uses "Recommendation" language. For hardware
correctness, this should be a requirement.

**C++ Validation:** Not applicable — buffer sizing is a hardware-only concern.

**Validated:** Yes. The language should be strengthened.

**Resolution:** Changed Section 2.9 "Recommendation" to "Requirement" with
mandatory default of option 1 and optional support for option 2 as a
configurable override.

#### COMMIT-R7-8 (MINOR): `bc_serialize_after_active` detection gap mitigation should be required

**Issue (GLM COMMIT-NEW-9):** The `rob_insert_is_serialize_after` mitigation
for the detection window gap is labeled "Recommended mitigation." For hardware
correctness, this should be required.

**C++ Validation:** In gem5, `SerializeAfter` is handled by Rename converting
to `SerializeBefore` at [rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465).
The detection window gap does not exist in gem5's model.

**Validated:** Yes. The mitigation should be required for hardware correctness.

**Resolution:** Changed "Recommended mitigation" to "Required mitigation" in
Section 3.5.4 `bc_serialize_after_active` signal description.

#### COMMIT-R7-9 (MINOR): Hardware reset sequence lacks power-on vs. warm reset distinction

**Issue (GLM COMMIT-NEW-10):** The reset sequence does not distinguish between
power-on (cold) reset and warm reset (context switch / thread removal). These
have different initialization requirements.

**C++ Validation:** `startupStage()` at [commit.cc:287-304](file:///home/cp/gem5/src/cpu/o3/commit.cc#L287)
handles initial broadcast. `clearStates()` at
[commit.cc:307-325](file:///home/cp/gem5/src/cpu/o3/commit.cc#L307) handles
per-thread reset.

**Validated:** Yes. The distinction is needed for SMT implementations.

**Resolution:** Split Section 2.14 "Reset sequence in hardware" into
"Power-on reset (cold reset)" and "Warm reset (context switch / thread
removal)" with separate initialization sequences.

#### COMMIT-R7-10 (MINOR): `bc_serialize_after_active` timing concern not in dedicated timing section

**Issue (DS-COMMIT-12):** The `bc_serialize_after_active` detection window
timing concern is documented in Section 3.5.4 (signal description) but not in
Section 4 (dedicated timing section).

**C++ Validation:** The detection window is a hardware-only concern.

**Validated:** Yes. A dedicated timing section is needed.

**Resolution:** Added Section 4.7 "`bc_serialize_after_active` Timing" with
assertion latency, deassertion latency, mitigation timing, and squash
interaction analysis.

#### COMMIT-R7-11 (MINOR): `freeingInProgress` buffer depth scaling not bounded by practical worst-case

**Issue (DS-COMMIT-13):** The buffer depth is specified as `ROBSize × MaxDestRegs`
but the practical worst-case (including back-to-back squashes) is not bounded.

**C++ Validation:** Not applicable — buffer sizing is a hardware-only concern.

**Validated:** Yes. A practical worst-case bound is needed.

**Resolution:** Added "Practical worst-case bound" paragraph to Section 2.9
buffer depth note, documenting the `2 × ROBSize × MaxDestRegs` absolute
worst case and recommending overflow detection as an alternative to
over-provisioning.

#### COMMIT-R7-12 (MINOR): SMT interrupt extension lacks implementation cost

**Issue (DS-COMMIT-15):** The SMT interrupt extension table lists signal
modifications but does not estimate the area cost.

**C++ Validation:** Not applicable — area estimation is a hardware-only concern.

**Validated:** Yes. An area cost estimate is needed.

**Resolution:** Added "Area cost estimate" paragraph to Section 2.10 SMT
interrupt extension note, estimating `MaxThreads × (FaultWidth + 3)` bits of
state and `O(MaxThreads)` mux inputs per interrupt controller port.

#### COMMIT-R7-13 (MINOR): `squashAfterPC` width lacks concrete default

**Issue (DS-COMMIT-5):** The `squashAfterPC` width is described as
"ISA-dependent" without a concrete default for common ISAs.

**C++ Validation:** PC width is ISA-dependent in gem5.

**Validated:** Yes. Concrete defaults for common ISAs are helpful.

**Resolution:** Updated Section 2.6 `squashAfterPC` width to include concrete
defaults: 39 bits for RISC-V Sv39, 64 bits for x86.

#### COMMIT-R7-14 (MINOR): `squash_in_progress` derivation cross-reference missing from Section 2.9

**Issue (DS-COMMIT-17):** Section 2.9 uses `squash_in_progress[tid]` as the
drain condition but does not cross-reference its derivation from
`commitStatus[tid]` in Section 2.11.

**C++ Validation:** `squash_in_progress` is derived from `commitStatus[tid]`
at [commit.hh:108](file:///home/cp/gem5/src/cpu/o3/commit.hh#L108).

**Validated:** Yes. A cross-reference improves navigability.

**Resolution:** Added cross-reference to Section 2.11 `squash_in_progress`
entry in the Section 2.9 drain condition description.

#### COMMIT-R7-15 (MINOR): `youngestSeqNum` dual-writer cross-reference missing from Section 2.11

**Issue (DS-COMMIT-16):** The `youngestSeqNum` entry in Section 2.11 does not
cross-reference the dual-writer ownership discussion in Section 7.5.

**C++ Validation:** `youngestSeqNum` is written by both Commit and Rename in
the C++ code.

**Validated:** Yes. A cross-reference is needed.

**Resolution:** Added "Dual-writer note" to Section 2.11 `youngestSeqNum`
entry with cross-reference to Section 7.5.

#### COMMIT-R7-16 (MINOR): `checkEmptyROB` re-assertion trigger unclear in waveform

**Issue (GLM COMMIT-NEW-12):** The waveform at cycle N+2 shows
`checkEmptyROB = 1` with annotation "re-asserted: changedROBNum=1 from squash
walk, rob still empty" but the trigger mechanism is unclear.

**C++ Validation:** The trigger is `changedROBNumEntries` from the prior
cycle's commit, which is a registered flag.

**Validated:** Yes. The trigger mechanism needs clarification.

**Resolution:** Updated Section 2.7 cycle N+2 description to explicitly
explain the `changedROBNumEntries` flag propagation from commit to
`checkEmptyROB` re-assertion.

#### COMMIT-R7-17 (MINOR): Backward bus signals lack cross-reference by producing action

**Issue (GLM COMMIT-NEW-15):** The backward bus signals are documented by
consumer section (Fetch/BAC, Decode, Rename, IEW) but lack a summary table
mapping each signal to the Commit action that produces it.

**C++ Validation:** Not applicable — this is a documentation organization
concern.

**Validated:** Yes. A cross-reference table improves navigability.

**Resolution:** Added "Signal → producing action cross-reference" table to
Section 3.5, mapping each backward bus signal to its producing action and
spec section.

#### Issues Found to Be Invalid or Not Applied

| Issue ID | Source | Description | Reason Not Applied |
|----------|--------|-------------|-------------------|
| DS-COMMIT-7 | DS | `bc_squash_inst` semantic mismatch not flagged prominently enough | Already prominently documented in Section 3 consistency table and Section 3.5.1 with bold **Note** — no further elevation needed |
| DS-COMMIT-9 | DS | `commitToIEWDelay` parameter naming confusing | Already addressed in COMMIT-M45 — parameter description notes it is effectively 0 in hardware |
| DS-COMMIT-11 | DS | FreeList drain timing formulas lack worked example | Already addressed in COMMIT-M9 — Section 4.6 has a worked example with three scenarios |
| DS-COMMIT-14 | DS | `cmt_map_set_req_valid` port count may exceed practical SRAM limits | Already addressed in COMMIT-M10 — Section 3.3.1 has area budget note |
| DS-COMMIT-18 | DS | `rob_clear_can_commit_req` missing from top-level spec | Already documented in Section 3 consistency table — this is a top-level spec issue, not a block spec issue |
| DS-COMMIT-19 | DS | `bc_serialize_after_active` organizational discrepancy in top-level spec | Already documented in Section 3.5.4 — this is a top-level spec issue |
| DS-COMMIT-20 | DS | `freeingInProgress` buffer location ambiguity with top-level spec | Already documented in Section 3 consistency table — this is a top-level spec issue |
| GLM COMMIT-NEW-5 | GLM | Top-level spec Section 2.7 reclamation description outdated | Already documented in Section 3 consistency table — this is a top-level spec issue |
| GLM COMMIT-NEW-13 | GLM | Section 2.3.3 step numbering confusing | The current numbering follows the C++ commit loop order; renumbering would break cross-references throughout the spec |
| GLM COMMIT-NEW-14 | GLM | Section 2.9 too dense | The section is already well-structured with labeled subsections; further splitting would fragment the FIP drain logic description |

### Eighth-Round Review Issues

#### COMMIT-R8-1 (MINOR): Default commit loop head-read assumption not stated

**Issue (Kimi K1):** Section 4.1 documents the unrolled commit pipeline and
speculative head offset, but does not explicitly state that the default
(without mitigation) is sequential head-pointer advancement creating a linear
combinational chain.

**C++ Validation:** The C++ commit loop at
[commit.cc:899-1108](file:///home/cp/gem5/src/cpu/o3/commit.cc#L899-L1108)
is a sequential `for` loop — each iteration reads the next ROB head after
the previous retire. The linear dependency chain is a hardware-only concern
arising from loop unrolling.

**Validated:** Yes. The default assumption should be stated explicitly.

**Resolution:** Added "Default sequential head-read model" paragraph to
Section 4.1 before the "Hardware loop unrolling" paragraph, clarifying that
by default the commit loop reads the ROB head sequentially and the
mitigations convert this to parallel operations.

#### COMMIT-R8-2 (MINOR): Thread deactivation behavior unspecified

**Issue (Kimi K2):** The spec does not document what happens to
`commitStatus[tid]` when a thread is deactivated. The C++ `deactivateThread()`
removes the thread from the `priority_list` but does not change
`commitStatus[tid]`.

**C++ Validation:** `deactivateThread()` at
[commit.cc:394-402](file:///home/cp/gem5/src/cpu/o3/commit.cc#L394-L402)
only removes the thread from `priority_list`. `clearStates()` at
[commit.cc:307-325](file:///home/cp/gem5/src/cpu/o3/commit.cc#L307-L325)
resets `commitStatus[tid] = Idle` and all per-thread state, but is called
separately.

**Validated:** Yes. The deactivation behavior should be documented.

**Resolution:** Added "Thread deactivation" note to Section 5.1 after the
state descriptions, documenting that `deactivateThread()` removes the thread
from the priority list without resetting `commitStatus[tid]`, and that
`clearStates()` should be called for full state reset.

#### COMMIT-R8-3 (MINOR): `fetchToCommitDelay` parameter unused but not explicitly marked

**Issue (Kimi K3):** The `fetchToCommitDelay` parameter is listed in Section 6
without noting that it is unused in the hardware-friendly design. In gem5,
it configures the `fetchQueue` TimeBuffer latency for Commit-side ROB
insertion via `getInsts()`, which is superseded in this spec.

**C++ Validation:** `fetchToCommitDelay` at
[commit.cc:110](file:///home/cp/gem5/src/cpu/o3/commit.cc#L110) is used at
[commit.cc:244](file:///home/cp/gem5/src/cpu/o3/commit.cc#L244) for
`fromFetch = fetchQueue->getWire(-fetchToCommitDelay)`, which is part of the
superseded `getInsts()` path.

**Validated:** Yes. The parameter should be explicitly marked as unused.

**Resolution:** Updated Section 6 `fetchToCommitDelay` parameter description
to note "Unused in this spec" with explanation that `getInsts()` is
superseded and there is no Commit→Fetch forward path.

#### COMMIT-R8-4 (MINOR): `bc_rob_empty` pulse behavior not summarized at Section 2.7 top

**Issue (GLM C1):** The `checkEmptyROB` combinational pulse and `bc_rob_empty`
single-cycle pulse behavior are described in detail within Section 2.7, but
the section introduction does not summarize this key characteristic for
quick reference.

**C++ Validation:** The pulse behavior is confirmed by the combinational
set-and-evaluate path at
[commit.cc:868-893](file:///home/cp/gem5/src/cpu/o3/commit.cc#L868-L893).

**Validated:** Yes. A one-line summary at the section top improves
quick-reference readability.

**Resolution:** Updated Section 2.7 introduction to state that
`bc_rob_empty[tid]` is a single-cycle pulse (not a level signal) that
asserts for exactly one cycle when the four-way conjunction evaluates true.

#### COMMIT-R8-5 (MINOR): `cmt_map_is_commit` global qualifier not noted in interface overview

**Issue (GLM C3):** The `cmt_map_is_commit` signal is a global cycle qualifier
(1 bit for all slots), not per-slot. This key design decision affects
RenameMap port arbitration but is only documented in the detailed signal
description (Section 3.3.1), not in the Section 3 interface overview.

**C++ Validation:** In gem5, Commit and Rename use separate code paths and
never call `setEntry()` in the same cycle for the same thread. A global
qualifier is sufficient.

**Validated:** Yes. A brief note in the interface overview helps hardware
designers understand the port arbitration early.

**Resolution:** Added "Key interface design note — `cmt_map_is_commit` global
qualifier" paragraph at the start of Section 3, before the consistency
table.

#### COMMIT-R8-6 (MINOR): `freeingInProgress` drain starvation resolution lacks decision tree

**Issue (GLM C6):** Three drain starvation resolution mechanisms are provided
with option 1 mandated as default, but no quick-reference decision tree
helps hardware designers choose between options for their area/performance
constraints.

**C++ Validation:** Not applicable — drain starvation is a hardware-only
concern.

**Validated:** Yes. A brief decision tree improves usability.

**Resolution:** Added "Drain starvation decision tree for hardware designers"
to Section 2.9 after the requirement statement, with a simple area-budget
decision point.

#### COMMIT-R8-7 (MINOR): Section 8 review history is very long

**Issue (GLM C7):** Section 8 (Review Issue Resolutions) is over 1500 lines
and primarily of historical interest. It should be marked as skippable for
implementers.

**C++ Validation:** Not applicable — this is a documentation organization
concern.

**Validated:** Yes. A note at the top helps readers focus on the design
sections.

**Resolution:** Added "Note to implementers" at the top of Section 8 stating
that the section is primarily of historical interest and can be skipped;
the current design is fully captured in Sections 1–7.

#### Issues Found to Be Already Addressed

| Issue | Reviewer | Status | Location |
|-------|----------|--------|----------|
| `commitToIEWDelay` effectively 0 in hardware | Kimi K4 | Already addressed in COMMIT-M45 | Section 6 parameter description |
| `youngestSeqNum` dual-writer needs cross-reference in ROB spec | GLM C4 | Out of scope for Commit block spec — ROB spec change needed | — |
| SMT drain behavior needs timing diagram | GLM C5 | Already documented with text description | Section 2.4.4 |
| Top-level spec signal gaps (11 signals) | GLM, Kimi | Already documented in Section 3 consistency table | Section 3 |
| `bc_squash_inst` semantic mismatch with top-level spec | GLM | Already documented in Section 3 consistency table and Section 3.5.1 | Section 3, 3.5.1 |
| Top-level spec Section 2.7 reclamation description outdated | GLM | Already documented in Section 3 consistency table — top-level spec issue | Section 3 |
| Top-level spec Section 3.3.14 FIP buffer location ambiguous | GLM | Already documented in Section 3 consistency table — top-level spec issue | Section 3 |

#### Issues Found to Be Invalid

| Issue | Reviewer | Assessment |
|-------|----------|------------|
| Redundancy in `emptyROB` description across sections | GLM | **Invalid** — Cross-references are already adequate; the partial descriptions in Sections 2.5 and 3.6 serve different contexts (store signaling and cross-stage input respectively) and correctly reference Section 2.7 as the authoritative source |
| Redundancy in `freeingInProgress` description across sections | GLM | **Invalid** — Section 3.4.1's "Two reclamation paths" paragraph is a brief summary needed for interface context; removing it would leave the interface section incomplete |
| Redundancy in `squashAfter` description across sections | GLM | **Invalid** — Steps 13–14 in Section 2.3.3 correctly reference Section 2.6; Section 7.4 is appropriately brief; no actual duplication |
| Redundancy in `bc_serialize_after_active` description across sections | GLM | **Invalid** — Section 3.5.4 is the authoritative definition; Sections 7.2 and 4.7 correctly cross-reference it with different perspectives (deviation rationale and timing) |
| `commitHead` return value table should be moved earlier | GLM C2 | **Invalid** — The summary table is most useful after the detailed sub-sections (2.3.1–2.3.3) because it synthesizes information from all three; moving it before would require forward references that reduce readability |

### Ninth-Round Review Issues

#### COMMIT-R9-1 (MINOR): Commit → Scoreboard interaction not documented

**Issue (DS COMMIT-DS5, GLM COMMIT-R5):** The spec does not document whether
Commit interacts with the Scoreboard. This is a natural question for hardware
implementers who may expect commit-time Scoreboard updates.

**C++ Validation:** No references to "scoreboard" exist in `commit.cc` or
`commit.hh`. The Scoreboard is updated by IEW at writeback time
(`scoreboard->setReg(phys_reg)`), not by Commit.

**Validated:** Yes. An explicit statement prevents implementer confusion.

**Change:** Added "Commit → Scoreboard interaction" paragraph to Section 2.5
stating that Commit does not interact with the Scoreboard and that Scoreboard
updates occur via the WB→Scoreboard path.

#### COMMIT-R9-2 (MINOR): `bc_rob_empty` consumer latching should be required, not recommended

**Issue (DS COMMIT-DS6, GLM COMMIT-R6):** The `bc_rob_empty` consumer latching
convention is labeled "Recommended" but the single-cycle pulse behavior means
consumers that fail to latch will miss the signal entirely — this is a
correctness requirement.

**C++ Validation:** The single-cycle pulse behavior is confirmed by the
combinational set-and-evaluate path at
[commit.cc:868-893](file:///home/cp/gem5/src/cpu/o3/commit.cc#L868-L893).

**Validated:** Yes. The latching convention should be normative.

**Change:** Changed "Recommended latching convention" to "Required latching
convention" in Section 2.7 and added emphasis that this is a correctness
requirement, not a recommendation.

#### COMMIT-R9-3 (MINOR): `checkEmptyROB` re-assertion timing in waveform is ambiguous

**Issue (DS COMMIT-DS4, GLM COMMIT-R4):** The timing waveform in Section 2.7
shows `checkEmptyROB` re-asserted in cycle N+2, but the explanation references
`changedROBNumEntries=1` from the prior cycle's commit. Since
`changedROBNumEntries` is cleared at [commit.cc:873](file:///home/cp/gem5/src/cpu/o3/commit.cc#L873)
in the same cycle, the re-assertion source is unclear.

**C++ Validation:** `changedROBNumEntries[tid]` is set at multiple points:
[commit.cc:518](file:///home/cp/gem5/src/cpu/o3/commit.cc#L518) (squashAll),
[commit.cc:821](file:///home/cp/gem5/src/cpu/o3/commit.cc#L821) (IEW squash),
[commit.cc:968](file:///home/cp/gem5/src/cpu/o3/commit.cc#L968) (squashed inst
retire), [commit.cc:1010](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1010)
(normal commit), [commit.cc:1309](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1309)
(ROB insert). It is cleared at [commit.cc:873](file:///home/cp/gem5/src/cpu/o3/commit.cc#L873)
after evaluation. The flag never carries across cycles.

**Validated:** Yes. The waveform annotation was incorrect about the
re-assertion source.

**Change:** Updated the cycle N+2 explanation in Section 2.7 to clarify that
`checkEmptyROB` re-assertion requires a **new** ROB entry change in that
cycle, and added a note enumerating all possible sources of
`changedROBNumEntries` that could trigger re-assertion.

#### COMMIT-R9-4 (MINOR): `cmt_thread_rob_empty` not formally defined in Section 3.7

**Issue (DS COMMIT-DS8):** The `cmt_thread_rob_empty[MaxThreads]` signal is
listed in Section 3.7 but not defined in terms of `rob->isEmpty(tid)`. This
could be confused with the four-way conjunction used for `bc_rob_empty`.

**C++ Validation:** `getCommittingThread()` uses `rob->isEmpty(tid)` at
[commit.cc:1439,1508](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1439) for
thread eligibility — a simple structural query, not the four-way conjunction.

**Validated:** Yes. The definition should be explicit.

**Change:** Updated Section 3.7 `cmt_thread_rob_empty` signal description to
define it as `rob->isEmpty(tid)` — a simple structural query distinct from
the `bc_rob_empty` four-way conjunction.

#### COMMIT-R9-5 (MINOR): Combinational backward bus fan-out physical design implications not discussed

**Issue (DS COMMIT-DS9):** The combinational backward bus drives 17+ signals
to up to 5 consumer stages. The fan-out and wire delay implications for
physical design are not discussed.

**C++ Validation:** Not applicable — physical design is a hardware-only concern.
The combinational backward bus is a spec deviation from gem5's registered
TimeBuffer.

**Validated:** Yes. A physical design note is needed for large designs.

**Change:** Added "Physical design note — combinational backward bus fan-out"
to Section 7.6, noting the fan-out concern, recommending buffering/pipelining
for large designs, and specifying that `bc_squash` and `bc_commit_pc` should
be exempt from any pipelining to preserve squash-latency benefits.

#### COMMIT-R9-6 (MINOR): `freeingInProgress` drain reservation throughput impact not noted

**Issue (DS COMMIT-DS10, GLM COMMIT-R8):** The minimum drain reservation
reduces effective commit-time free bandwidth from `MaxWidth × MaxDestRegs` to
`MaxWidth × MaxDestRegs - MaxDestRegs`. The throughput impact is not quantified.

**C++ Validation:** Not applicable — FIP drain is a spec-only deviation.

**Validated:** Yes. A quantitative throughput impact note is helpful.

**Change:** Added "Throughput impact" note to Section 2.9 drain reservation
option 1, quantifying the reduction (e.g., 12.5% for MaxWidth=8, MaxDestRegs=2)
and noting the practical impact is negligible.

#### COMMIT-R9-7 (MINOR): Eligibility pre-compute ROB SRAM read port analysis not provided

**Issue (DS COMMIT-DS11):** Mitigation 1 (eligibility pre-compute) requires
reading the next `commitWidth` ROB entries in the previous cycle. The ROB SRAM
read port requirements for speculative pre-compute reads are not analyzed.

**C++ Validation:** Not applicable — the combinational cascade is a
hardware-only concern.

**Validated:** Yes. Port budgeting and speculative head pointer handling need
explicit analysis.

**Change:** Added "ROB SRAM read port requirement" note to Section 4.1
mitigation 1, analyzing the read port requirements, the absence of
read-after-write hazards, and the speculative head pointer invalidation
concern.

#### COMMIT-R9-8 (MINOR): `youngestSeqNum` dual-writer arbitration lacks timing diagram

**Issue (DS COMMIT-DS7, GLM COMMIT-R7):** The dual-writer arbitration for
`youngestSeqNum[tid]` is documented with priority rules but lacks a timing
diagram showing the arbitration behavior.

**C++ Validation:** In gem5, there is only one writer for `youngestSeqNum`
(Commit in `getInsts()` at [commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318)).
The dual-writer design is a spec-only deviation.

**Validated:** Yes. A timing diagram prevents implementation errors for this
hardware-only concern.

**Change:** Added "`youngestSeqNum` dual-writer arbitration timing diagram" to
Section 7.5 with two scenarios: normal insert cycle and squash override cycle,
plus an arbitration rule summary.

#### COMMIT-R9-9 (INFO): `numDestRegs()` per-instruction count not explicitly clarified

**Issue (Kimi):** Section 2.3.3 step 2 says "for each destination register `i`
(0 to `numDestRegs()`)" but does not clarify that `numDestRegs()` is the
per-instruction count, not a global parameter.

**C++ Validation:** `head_inst->numDestRegs()` at
[commit.cc:1263](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263) is a
per-instruction method call returning the number of destination registers for
that specific instruction.

**Validated:** Yes. The clarification prevents confusion with `MaxDestRegs`.

**Change:** Updated Section 2.3.3 step 2 to clarify that `numDestRegs()` is
the per-instruction destination register count, bounded by `MaxDestRegs`.

#### COMMIT-R9-10 (INFO): RenameMap time-multiplexing threshold guideline missing

**Issue (Kimi):** The area budget note in Section 3.3.1 mentions
time-multiplexing but does not provide a concrete threshold for when it
becomes necessary.

**C++ Validation:** Not applicable — area estimation is a hardware-only concern.

**Validated:** Yes. A concrete guideline helps hardware designers.

**Change:** Added "Time-multiplexing threshold guideline" note to Section 3.3.1
recommending time-multiplexing when `commitWidth × MaxDestRegs > 8`, with
implementation details for the two-phase write approach.

#### COMMIT-R9-11 (INFO): `SquashCheckpointInterval` typical value not cross-referenced

**Issue (Kimi):** Section 4.2.1 references `SquashCheckpointInterval` but
does not define a typical value or cross-reference the RenameMap block spec
parameter definition.

**C++ Validation:** `SquashCheckpointInterval` is a hardware-only parameter
defined in the RenameMap block spec.

**Validated:** Yes. A cross-reference with typical value improves
self-containment.

**Change:** Updated Section 4.2.1 ROB walk recovery time note to include the
typical `SquashCheckpointInterval` value (16–32, default 32 for
`ROBSize ≥ 128`) and a cross-reference to the RenameMap block spec.

#### COMMIT-R9-12 (INFO): Squashed-instruction loop continuation not explicit in return value table

**Issue (DS, GLM):** The `commitHead` return value table lists squashed head
as returning `true` with "continue loop," but does not explicitly state that
the commit loop continues to the next iteration without breaking.

**C++ Validation:** At [commit.cc:956-968](file:///home/cp/gem5/src/cpu/o3/commit.cc#L956-L968),
the squashed-instruction path has no `break` or `return false` — the loop
continues to the next iteration.

**Validated:** Yes. A brief clarification improves readability.

**Change:** Updated the `commitHead` return value table to add "(no `break` —
the commit loop proceeds to the next ROB head entry)" for the squashed head
row.

#### Issues Found to Be Already Addressed

| Issue | Reviewer | Status | Location |
|-------|----------|--------|----------|
| `bc_squash_inst` semantic mismatch with top-level spec | DS COMMIT-DS1, GLM COMMIT-R1 | Already documented in Section 3 consistency table and Section 3.5.1 — fix needed in top-level spec, not block spec | Section 3, 3.5.1 |
| 11 signals missing/incorrect in top-level spec | DS COMMIT-DS2, GLM COMMIT-R2 | Already documented in Section 3 consistency table — fix needed in top-level spec | Section 3 |
| Top-level spec §2.7 reclamation description outdated | DS COMMIT-DS3, GLM COMMIT-R3 | Already documented in Section 3 consistency table — fix needed in top-level spec | Section 3 |
| Top-level spec §3.3.14 FIP buffer location ambiguous | DS, GLM | Already documented in Section 3 consistency table — fix needed in top-level spec | Section 3 |

#### Issues Found to Be Invalid

| Issue | Reviewer | Assessment |
|-------|----------|------------|
| Interrupt SMT extension should be default, not optional | DS, GLM | **Invalid** — The thread-0-only limitation is a gem5 artifact, but making per-thread interrupts the default would impose area cost on single-thread designs. The current approach (optional extension with concrete specification) is appropriate. |
| `bc_serialize_after_active` section should be split into sub-sections | Kimi | **Invalid** — The current length is justified by the signal's complexity (detection window, mitigation, squash interaction). Splitting would fragment the authoritative definition. |
| Critical path mitigation default recommendation should be moved to start of subsection | Kimi | **Partially invalid** — The current placement (after all strategies) allows the reader to understand each strategy before seeing the recommendation. The default is already prominently stated. |
