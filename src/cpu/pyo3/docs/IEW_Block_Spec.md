# IEW (Issue / Execute / Writeback) Block Specification

## 1. Block Overview

The IEW block is the fourth pipeline stage of the O3 CPU, positioned between
Rename and Commit. It encompasses four logically distinct sub-stages that
operate within a single block:

| Sub-stage | Function | Key Structures |
|-----------|----------|----------------|
| **Dispatch** | Receives renamed instructions from Rename, routes them to the IQ and/or LSQ based on instruction type | Skid Buffer, IQ, LSQ |
| **Issue (IQ)** | Schedules ready instructions, allocates functional units, drives FU completion counters | IQ, FUPool, Scoreboard |
| **Execute** | Dispatches instructions to FUs for ALU/control ops; delegates memory ops to the LSQ | FUPool, LSQ |
| **Writeback** | Writes results to PhysRegFile, updates Scoreboard, wakes dependents in IQ, detects branch mispredicts and memory violations, initiates squashes | PhysRegFile, Scoreboard, IQ, ROB |

```
                        +-----------+
  from Rename --------->| Dispatch  |----+---> IQ (insert)
  (renameQueue)         | (routing) |    +---> LSQ (insert)
                        +-----------+    |
                                         v
                        +-----------+   +---+
  FU complete --------->|  Execute  |-->| IQ|--> FU alloc
  (fu_complete_valid)   |           |   +---+
                        +-----+-----+
                              |
            +-----------------+------------------+
            |                 |                  |
        ALU/CTRL ops     Load ops           Store ops
        (FU exec)       (LSQ execLoad)     (LSQ execStore)
            |                 |                  |
            v                 v                  v
        +---+---+      +-----+-----+      +-----+-----+
        |  WB   |      |  D-Cache  |      |  (addr    |
        |       |      |  response |      |  compute) |
        +---+---+      +-----+-----+      +-----------+
            |                 |
            v                 v
   Scoreboard set      ROB update (wb_rob_update)
   IQ wakeDependents   PhysRegFile write
   ROB completion      Squash detection
```

### 1.1 Relationship to Top-Level Spec

This block spec is derived from the top-level architecture specification
([HW_Friendly_O3_Architecture_Spec.md](file:///home/cp/gem5/src/cpu/pyo3/docs/HW_Friendly_O3_Architecture_Spec.md))
and the gem5 C++ implementation
([iew.hh](file:///home/cp/gem5/src/cpu/o3/iew.hh),
[iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc)).
Section numbers below (e.g., "Section 3.3.5") refer to the top-level spec.

---

## 2. Detailed Functionality

### 2.1 Dispatch Routing

The dispatch logic reads renamed instructions from the `renameQueue` TimeBuffer
(via the `fromRename` wire at offset `-renameToIEWDelay`) and routes each
instruction to one or more internal structures based on its type. The routing
decision is exclusive: the first matching type in the table below determines
the routing; an instruction matches exactly one row.

For each instruction entering dispatch:

| Instruction Type | IQ Insertion | LSQ Insertion | IQ Insert Qualifier | gem5 Function |
|-----------------|--------------|---------------|---------------------|---------------|
| **Non-memory op** | Yes (`iq_insert_valid`) | — | `00` (normal) | `instQueue.insert(inst)` |
| **Load** | Yes | Yes (LQ) | `00` (normal) | `ldstQueue.insertLoad()` + `instQueue.insert()` |
| **Store** | Yes | Yes (SQ) | `00` (normal) | `ldstQueue.insertStore()` + `instQueue.insert()` |
| **Store conditional** | Yes | Yes (SQ) | `01` (non-speculative) | `ldstQueue.insertStore()` + `instQueue.insertNonSpec()` |
| **Atomic (AMO)** | Yes | Yes (SQ) | `01` (non-speculative) | `ldstQueue.insertStore()` + `instQueue.insertNonSpec()` |
| **Barrier (read/write)** | Yes | — | `10` (barrier) | `instQueue.insertBarrier()` |
| **Non-speculative non-mem** | Yes | — | `01` (non-speculative) | `instQueue.insertNonSpec(inst)` |
| **NOP** | No (bypass) | — | — | `instQueue.recordProducer()` (effectively no-op for NOPs) |

> **NOP bypass semantics (gem5 behavior):** NOPs have `numDestRegs() == 0`, so
> `recordProducer()` never executes the `addToProducers()` loop. NOPs are
> marked issued/executed/can-commit immediately at dispatch and never enter the
> IQ or the writeback path. See
> [iew.cc:1050-1062](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1050-L1062).

> **`iq_insert_qualifier` encoding (Section 3.3.5):** `00` = normal speculative,
> `01` = non-speculative (no source dependency edges registered; waits for
> `iq_non_spec_seqnum` from commit), `10` = barrier (superset of non-speculative:
> also triggers `mdu_insert_barrier_req` in the MemDepUnit). `11` = reserved.
> Non-speculative inserts skip `addToDependents()` — they only call
> `addToProducers()` (destination register tracking) and wait for an explicit
> commit trigger.

> **HTM (Hardware Transactional Memory):** The gem5 C++ implementation tracks
> HTM transactional state at dispatch
> ([iew.cc:978-987](file:///home/cp/gem5/src/cpu/o3/iew.cc#L978-L987)),
> setting `htmDepth` and `htmUid` on instructions within a transaction, and
> clears the state otherwise. HTM handling (transaction abort, rollback,
> nesting) is out of scope for this spec; only the dispatch-time state tagging
> is noted here for completeness.

#### 2.1.1 Dispatch Stall Conditions

Dispatch blocks (asserts `bc_iew_block[tid]`) when any of:

1. **IQ full** — `instQueue.isFull(tid)` returns true
2. **LQ full** — `ldstQueue.lqFull(tid)` returns true (for loads)
3. **SQ full** — `ldstQueue.sqFull(tid)` returns true (for stores, atomics)
4. **Dispatch bandwidth exceeded** — More instructions available than
   `dispatchWidth`
5. **ROB squashing** — `fromCommit->commitInfo[tid].robSquashing` is true

> **HW note on stall check ordering:** In gem5, `checkStall(tid)`
> ([iew.cc:702-715](file:///home/cp/gem5/src/cpu/o3/iew.cc#L702-L715)) only
> checks conditions 1 and 5 (IQ full and robSquashing). Conditions 2–4 (LQ/SQ
> full, bandwidth exceeded) are checked inline within `dispatchInsts()`
> ([iew.cc:942-974](file:///home/cp/gem5/src/cpu/o3/iew.cc#L942-L974),
> [iew.cc:1100-1104](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1100-L1104)).
> A hardware implementation may consolidate all five checks into a single stall
> comparator for clarity.

When blocked, the current cycle's incoming instructions are moved into the skid
buffer (Section 2.7). When the stall clears, dispatch transitions to
`Unblocking` and drains the skid buffer before accepting new instructions from
Rename.

**Block/unblock signal guards:**

| Signal | Guard Condition | Rationale |
|--------|----------------|-----------|
| `bc_iew_block[tid]` | Asserted only when `dispatchStatus[tid]` is neither `Blocked` nor `Unblocking` | Prevents redundant block signals when already blocked. See [iew.cc:527-531](file:///home/cp/gem5/src/cpu/o3/iew.cc#L527-L531). |
| `bc_iew_unblock[tid]` | Asserted only when the skid buffer is empty | Ensures all buffered instructions have been dispatched before releasing Rename. See [iew.cc:548-553](file:///home/cp/gem5/src/cpu/o3/iew.cc#L548-L553). |

When dispatch transitions from `Unblocking` back to `Blocked` (skid-buffer
drain hit a full IQ/LSQ), `bc_iew_unblock[tid]` is explicitly cleared to
`false` ([iew.cc:951](file:///home/cp/gem5/src/cpu/o3/iew.cc#L951),
[iew.cc:970](file:///home/cp/gem5/src/cpu/o3/iew.cc#L970)) to avoid
prematurely releasing Rename.

#### 2.1.2 Squashed Instruction Handling

Instructions that arrive already squashed (`inst->isSquashed()`) are skipped
at dispatch — they are not inserted into the IQ or LSQ. The dispatch counters
(`toRename->iewInfo[tid].dispatched++`, `.dispatchedToLQ++`,
`.dispatchedToSQ++`) are still incremented so Rename can reclaim the rename
bandwidth ([iew.cc:920-938](file:///home/cp/gem5/src/cpu/o3/iew.cc#L920-L938)).

### 2.2 Skid Buffer

The skid buffer absorbs instructions when dispatch is blocked, ensuring no
instructions from Rename are lost.

| Property | Value |
|----------|-------|
| **Type** | Per-thread FIFO queue (`std::queue<DynInstPtr>`) |
| **Max size** | `(renameToIEWDelay + 1) * renameWidth` |
| **Purpose** | Bridge the pipeline register latency between Rename→IEW when IEW stalls |

**Behavior:**
- On **block**: all instructions in `insts[tid]` (from Rename) are moved to
  `skidBuffer[tid]` via `skidInsert()` ([iew.cc:620-639](file:///home/cp/gem5/src/cpu/o3/iew.cc#L620-L639)).
- On **unblock**: dispatch reads from `skidBuffer[tid]` instead of `insts[tid]`.
  New instructions from Rename are also pushed into the skid buffer during
  unblocking, preventing starvation.
- The buffer drains when empty — dispatch returns to `Running` and signals
  `bc_iew_unblock[tid]`.
- On **squash**: the skid buffer is cleared entirely. Each popped instruction
  is counted as dispatched (for Rename's accounting).

### 2.3 Issue and Execute

#### 2.3.1 IQ Issue Logic

The IQ schedules ready instructions each cycle. The scheduling process:

1. **Wakeup** (CAM match): When a producer instruction completes writeback, the
   IQ's wakeup CAM matches the producer's destination physical register against
   all consumer source register entries, setting their ready bits.
2. **Select** (age-ordered arbiter): Per op-class priority arbiters select the
   oldest ready instructions, up to `issueWidth` per cycle.
3. **FU allocation**: For each selected instruction, the IQ requests an FU from
   the FUPool via `fu_alloc_req_valid` / `fu_alloc_op_class`. The FUPool
   returns `fu_alloc_fu_idx` and `fu_op_latency`.
4. **Issue to execute**: The instruction is placed on the `iq_to_exec` pipeline
   register (`ie_valid`, `ie_insts`, `ie_size` — see Section 3.1.8). It arrives
   at Execute `issueToExecuteDelay` cycles later.

> **Wakeup-select timing (Section 3.3.5):** Controlled by design parameter
> `IQ_WAKE_SELECT_CYCLES`:
> - **1** (default): Combined wakeup+select in same cycle. gem5 models this
>   where `writebackInsts()` → `wakeDependents()` and `scheduleReadyInsts()`
>   are called sequentially within the same `IEW::tick()`.
> - **2**: Pipelined wakeup in cycle N, select in cycle N+1. Adds 1 cycle of
>   issue latency but relaxes critical path.

#### 2.3.2 FU Completion

FUs signal completion via the `fu_complete_valid` / `fu_complete_fu_idx` /
`fu_complete_inst_seqnum` signals (Section 3.3.7). Completion semantics depend
on FU type:

| FU Type | Completion Behavior | FU Free Timing |
|---------|-------------------|----------------|
| **Pipelined** | Can accept new ops every cycle | Freed at issue time via `fu_free_next_cycle` |
| **Non-pipelined** | Must wait for operation to finish | Freed at completion (`fu_complete_free_fu = 1`) |

A per-FU **completion counter** decrements each cycle from `fu_op_latency`. When
it reaches zero, the `fu_complete_valid` signal is asserted.

#### 2.3.3 Execute Stage

The Execute sub-stage reads instructions from the `iq_to_exec` pipeline register
(`fromIssue` wire at offset `-issueToExecuteDelay`) and processes them:

**Non-memory instructions:**
- `inst->execute()` is called (reads source registers, performs the operation,
  writes the result to the destination register — all within a single function
  call, modeling zero-latency execution)
- Instruction is marked `setExecuted()` and sent to writeback via `instToCommit()`

**Memory instructions:**
- **Loads**: Delegated to LSQ via `lsq_execute_req_valid` with
  `lsq_execute_is_load = 1`. The LSQ performs store-to-load forwarding check,
  then accesses D-cache. Response arrives `DCACHE_HIT_CYCLES` cycles later via
  `lsq_execute_resp_valid`.
- **Stores**: Delegated to LSQ via `lsq_execute_req_valid` with
  `lsq_execute_is_load = 0`. The LSQ computes the effective address. The store
  waits for commit before D-cache writeback.
- **Atomics (AMOs)**: Treated as stores for execution (`ldstQueue.executeStore()`).
  Produce a load-like result (previous memory value) that must be written to the
  destination register.

**Delayed translation:** If `inst->isTranslationDelayed()` and `fault == NoFault`,
the instruction is deferred via `instQueue.deferMemInst(inst)` — a hardware page
table walk is in progress.

#### 2.3.4 Pre-Execution Fault Handling

If a non-memory instruction already carries a fault before execution (e.g., a
fault generated during ITLB translation), `inst->execute()` is **skipped** to
preserve the fault. The instruction is still marked `setExecuted()` and sent to
commit via `instToCommit()` so that Commit can handle the fault
([iew.cc:1265-1273](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1265-L1273)).
Executing the instruction would overwrite the fault with `NoFault`, losing it.

#### 2.3.5 Predicated Instruction Writeback

When a non-memory instruction has a false predicate
(`!inst->readPredicate()`), the computed result must **not** be committed to
the architectural state. After `inst->execute()`, if the predicate is false,
`inst->forwardOldRegs()` is called, which restores the original (pre-rename)
physical register values as the destination — effectively making the
instruction a no-op in terms of register state
([iew.cc:1267-1268](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1267-L1268)).
The same pattern applies to memory instructions: loads and stores with a false
predicate call `forwardOldRegs()` and are marked executed without completing
their memory access
([lsq_unit.cc:648-654](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L648-L654),
[lsq_unit.cc:700-703](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L700-L703)).

#### 2.3.6 Store Early Completion

Non-conditional stores that either fault or have a false predicate are marked
`setExecuted()` and sent to commit immediately via `instToCommit()` at
execute time
([iew.cc:1242-1251](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1242-L1251)).
These stores have completed their address computation but have not written to
D-cache — that occurs later via the store writeback path (Section 2.7).
Store conditionals are **not** marked executed here; they wait for their
writeback event from the LSQ.

#### 2.3.7 Asynchronous Load Writeback

Loads access the D-cache via a timing (non-blocking) request. The response
arrives asynchronously via `recvTimingResp()`, which schedules a
`LdWritebackEvent`. When this event fires, `LSQUnit::writeback()` is called
([lsq_unit.cc:1100-1159](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1100-L1159)),
which:

1. Marks the instruction `setExecuted()`
2. Calls `inst->completeAcc(pkt)` to copy load data into the destination
   register (skipped if a fault is pending, to avoid overwriting it)
3. Calls `iewStage->instToCommit(inst)` to place the instruction into the
   `iewQueue` for writeback processing
4. Calls `iewStage->checkMisprediction(inst)` to detect load-value-dependent
   branch mispredicts (Section 2.5)
5. Calls `iewStage->activityThisCycle()` to ensure the CPU ticks

This path is **asynchronous** with respect to `IEW::tick()` — it can fire in
any cycle when the D-cache response arrives, not just during Phase 4.

### 2.4 Writeback

The Writeback sub-stage processes completed instructions from the head of the
`iewQueue` TimeBuffer (the `toCommit` wire at offset 0). Instructions are
placed into the iewQueue by `instToCommit()` during execute (Section 2.4.3).
For each instruction (up to `wbWidth` per cycle):

1. **Wake dependents** — Calls `instQueue.wakeDependents(inst)`, which triggers
   CAM matches in the IQ's dependency graph, setting consumer source operands
   as ready.
2. **Update Scoreboard** — For each destination register where
   `getNumPinnedWritesToComplete() == 0`, calls `scoreboard->setReg()` via
   `wb_sb_set_req_valid`. The pinned-write counter ensures multi-register
   destination instructions only mark readiness when the **last** write completes.
3. **Update ROB** — Via `wb_rob_update_*` signals (Section 3.3.22), writes
   completion status, results, faults, and branch resolution data directly into
   the ROB.

> **gem5 Deviation — instruction bundle removed from iew_to_commit (Section 3.1.7):**
> In gem5, `IEWStruct` carries a full `insts[MaxWidth]` array that Commit uses
> to call `setCanCommit()` on completed instructions. In this hardware-friendly
> design, writeback results are written **directly into the ROB** via the
> `wb_rob_update_*` interface, eliminating the instruction bundle from
> `iew_to_commit`. The `iew_to_commit` interface carries **only squash signals**.

> **gem5 Deviation — WB→ROB direct update (Section 3.3.22):**
> In gem5, writeback communicates result status via shared `DynInstPtr` (pointer
> sharing makes `setExecuted()`/`setCanCommit()` immediately visible to the ROB).
> In hardware, the ROB is a monolithic register file requiring an explicit write
> interface. The `wb_rob_update_*` signals provide this interface.

#### 2.4.1 Pinned-Writes Flow

The pinned-write mechanism handles multi-register destination instructions
(e.g., ARM vector operations):

1. At dispatch, the IQ's `addToProducers()` sets the pinned-write counter to the
   number of destination registers.
2. In `wakeDependents()`, the counter is **decremented** per destination register
   ([inst_queue.cc:1127](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1127)).
3. In writeback, `scoreboard->setReg()` is called only when the counter reaches
   zero for a given destination register.

> **Timing dependency:** `wakeDependents()` must execute before the Scoreboard
> update check in the same cycle. If wakeup and Scoreboard are in different
> clock domains, the writeback logic must maintain a local copy of the
> pinned-write counter.

#### 2.4.2 Writeback Filter

Not all instructions reaching the writeback stage are processed. The writeback
logic applies a three-way filter
([iew.cc:1405](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1405)):

| Condition | Effect |
|-----------|--------|
| `inst->isSquashed()` | Skip — instruction was squashed after being placed in the iewQueue |
| `!inst->isExecuted()` | Skip — instruction has not completed execution (e.g., strictly ordered loads waiting for commit) |
| `inst->getFault() != NoFault` | Skip — faulting instructions do not produce valid results; their destination registers must not be marked ready |

Only instructions passing all three checks proceed to wake dependents, update
the scoreboard, and update the ROB. Filtered instructions still occupy an
`iewQueue` slot but are silently dropped.

#### 2.4.3 Multi-Cycle Writeback and instToCommit Timing

The `instToCommit()` function
([iew.cc:593-618](file:///home/cp/gem5/src/cpu/o3/iew.cc#L593-L618))
places completed instructions into the `iewQueue` TimeBuffer. It uses two
counters — `wbCycle` (cycle offset) and `wbNumInst` (slot within cycle) — to
find a free write port. If all `wbWidth` slots in the current cycle are
occupied, `wbCycle` is incremented and the instruction is scheduled for a
future iewQueue slot. This means:

- Instructions whose writeback fits within the current cycle's bandwidth are
  processed by `writebackInsts()` in the **same** `tick()` invocation (Phase 4
  calls `executeInsts()` → `instToCommit()`, then `writebackInsts()` reads from
  the same iewQueue wire).
- Instructions that overflow the current cycle's bandwidth are deferred to a
  future cycle, adding writeback latency.

The `wbNumInst` counter is reset to 0 at the end of `executeInsts()`
([iew.cc:1375](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1375)) so that
asynchronous load writeback events (Section 2.3.7) can correctly place
instructions into the iewQueue outside of Phase 4.

Instructions are marked ready for commit when they are placed into the
`iewQueue` by `instToCommit()`. The `writebackInsts()` function processes them
by waking dependents and updating the scoreboard; the ROB update via
`wb_rob_update_*` signals marks them as completed in the ROB. Commit sees the
instruction as commit-ready after the ROB update — this occurs in the same
cycle for same-cycle writeback, or in a future cycle for overflow writeback.

### 2.5 Branch Mispredict Detection

During Execute, after each non-squashed, non-memory-not-yet-executed instruction,
the IEW checks for misprediction ([iew.cc:1286-1311](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1286-L1311)):

The outer guard `!fetchRedirect[tid] || !toCommit->squash[tid] || toCommit->squashedSeqNum[tid] > inst->seqNum`
ensures that a new squash is generated only if no redirect has been requested this
cycle, or if the existing squash targets a younger instruction and should be
overridden by this older one.

1. If `inst->mispredicted()` and the instruction is not a load that hasn't
   executed yet:
   - Set `fetchRedirect[tid] = true`
   - Call `squashDueToBranch(inst, tid)`:
     - Write `ic_squash[tid] = true` to `iew_to_commit`
     - Write `ic_squash_seqnum[tid] = inst->seqNum`
     - Write `ic_next_pc[tid] = inst->pcState()` (advanced past the branch)
     - Write `ic_branch_taken[tid] = inst->pcState().branching()`
     - Write `ic_mispredict_inst[tid] = inst` (non-null = branch mispredict)
     - Write `ic_include_squash_inst[tid] = false`
   - Notify `ppMispredict` probe point

**Squash priority and comparison operators:** Two squash-generating paths exist,
each using a different comparison to decide whether to overwrite an existing
pending squash:

| Squash Type | Comparison | Overwrite Condition | `includeSquashInst` | `mispredictInst` |
|-------------|-----------|--------------------|--------------------|-------------------|
| Branch mispredict (`squashDueToBranch`) | `inst->seqNum < squashedSeqNum` (strict) | New squash point is **strictly older** | `false` | `inst` (non-null) |
| Memory violation (`squashDueToMemOrder`) | `inst->seqNum <= squashedSeqNum` (non-strict) | New squash point is **older or equal** | `true` | `NULL` |

The non-strict `<=` in the memory violation path ensures that if a branch
mispredict and a memory violation are detected at the **same** instruction
(`inst->seqNum == squashedSeqNum`) in the same cycle, the memory violation
**overwrites** the branch mispredict. This is correct because the memory
violation requires the violator itself to be included in the squash
(`includeSquashInst = true`), while the branch mispredict does not — excluding
the violator would leave the offending load in the pipeline
([iew.cc:496-519](file:///home/cp/gem5/src/cpu/o3/iew.cc#L496-L519)).

When no squash is already pending (`!toCommit->squash[tid]`), both paths
unconditionally write their squash signals.

**Overall priority ordering for simultaneous squashes in the same cycle:**

1. **Memory ordering violation** (highest) — uses `<=`, always wins ties
2. **Branch mispredict** — uses `<`, loses ties at same seqNum
3. **Older squash point wins** — for two squashes of the same type, the one
   targeting the oldest (smallest seqNum) instruction takes precedence

**Load-value-dependent misprediction:** Detected separately via
`checkMisprediction()` ([iew.cc:1595-1625](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1595-L1625)),
called from `LSQUnit::writeback()` when a load completes and its data changes
the outcome of a dependent branch.

### 2.6 Memory Ordering Violation Handling

After executing each memory instruction, IEW checks for store-to-load ordering
violations ([iew.cc:1318-1340](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1318-L1340)).
The check occurs inside the `executeInsts()` loop, after each memory instruction
is processed. The violation flag is per-thread and is cleared when
`getMemDepViolator()` is called, so it is valid for exactly one consumption
per violation event.

1. If `ldstQueue.violation(tid)` is true:
   - Get the violator: `ldstQueue.getMemDepViolator(tid)` — this also clears
     the violation flag. The violator's sequence number is communicated to IEW
     via the `lsq_store_violator_seqnum` signal (Section 3.8).
   - Set `fetchRedirect[tid] = true`
   - Notify the IQ: `instQueue.violation(inst, violator)`
   - Call `squashDueToMemOrder(violator, tid)`:
     - Write `ic_squash[tid] = true`
     - Write `ic_squash_seqnum[tid] = violator->seqNum`
     - Write `ic_mispredict_inst[tid] = NULL` (null = memory violation, not branch)
     - Write `ic_include_squash_inst[tid] = true` (must include the violator)

**Squash discrimination:** `ic_mispredict_inst != null` signals a branch
mispredict; `ic_mispredict_inst == null` signals a memory ordering violation.
Commit uses this to distinguish squash types and apply the correct recovery.

**Memory violation vs. branch mispredict priority:** If both are detected in
the same cycle, the memory violation takes precedence due to its non-strict
`<=` comparison (Section 2.5). The memory violation requires the violator
itself to be included in the squash (`includeSquashInst = true`), while a
branch mispredict does not (`includeSquashInst = false`). A branch mispredict
at the same seqNum as an existing memory violation squash will **not**
overwrite it because the branch path uses strict `<`, which is false for equal
seqNums
([iew.cc:496-519](file:///home/cp/gem5/src/cpu/o3/iew.cc#L496-L519)).

### 2.7 Store Writeback

Committed stores are written back to D-cache via the LSQ's store writeback path.
The writeback flow within `IEW::tick()`:

1. `ldstQueue.writebackStores()` — Called at [iew.cc:1480](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1480)
   **before** `commitStores()`, using "leftover bandwidth" from the current tick.
2. `ldstQueue.commitStores(doneSeqNum, tid)` — Called at
   [iew.cc:1494](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1494), marks stores as
   committed in the SQ.

**Pipeline delay:** Stores committed in cycle N are not written back to D-cache
until cycle N+1 at the earliest.

**TSO constraint:** Under TSO (Total Store Order), at most one store may be
in-flight to D-cache at a time. A `storeInFlight` boolean (per LSQ unit) gates
the writeback loop.

**Store writeback signals (Section 3.3.8):**

| Signal | Description |
|--------|-------------|
| `lsq_writeback_req` | Writeback request to LSQ |
| `lsq_writeback_req_to_dcache` | Store packet to D-cache port |
| `lsq_writeback_addr` | Store address |
| `lsq_writeback_data` | Store data |
| `lsq_writeback_size` | Store size |

### 2.8 Memory Replay/Retry Paths

Four distinct paths handle memory instruction failures:

| Path | gem5 Method | Condition | Effect |
|------|-------------|-----------|--------|
| **Reschedule** | `rescheduleMemInst()` | Partial store-to-load forwarding; strictly-ordered load not at commit head | Mark for later re-issue, NOT immediately rescheduled |
| **Replay** | `replayMemInst()` | Blocking store completes; strictly-ordered load cleared at commit | Move all rescheduled instructions onto ready list |
| **Retry** | `retryMemInst()` | D-cache NAK, cache NOT blocked | Push onto retry list for next cycle |
| **Block** | `blockMemInst()` | D-cache NAK, cache IS blocked | Blocked until `cacheUnblocked()` |

### 2.9 Non-Speculative Instruction Scheduling

Non-speculative instructions (atomics, store conditionals, barriers,
non-speculative non-memory ops) are held in the IQ and not scheduled until
commit explicitly triggers them:

1. At dispatch: inserted with `iq_insert_qualifier = 01` (or `10` for barriers).
   Source dependency edges are NOT registered (`addToDependents()` skipped).
2. At commit: the backward bus signal `bc_non_spec_seqnum[tid]` triggers
   `instQueue.scheduleNonSpec(seqNum)` ([iew.cc:1510-1511](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1510-L1511)).
3. The guard condition for `bc_non_spec_seqnum` assertion (Section 3.2.1):
   - No instructions have been committed yet this cycle (`inst_num == 0`)
   - No stores pending writeback (`!iewStage->hasStoresToWB(tid)`)

The second condition ensures memory ordering correctness — non-speculative
instructions must not execute until all prior stores have completed writeback.

### 2.10 Squash Handling Within IEW

When a squash signal arrives via the backward bus (`bc_iew_squash[tid]`):

1. **IQ squash:** `instQueue.squash(tid)` invalidates all entries younger than
   `squashedSeqNum`.
2. **LSQ squash:** `ldstQueue.squash(doneSeqNum, tid)` walks LQ and SQ at
   `SquashWidth` entries per cycle, invalidating entries younger than the squash
   point. In-flight D-cache requests from squashed loads are cancelled or
   responses discarded. LL/SC reservations younger than the squash point are
   cleared.
3. **Skid buffer:** Cleared entirely. Each instruction is counted as dispatched
   for Rename accounting.
4. **Rename instructions:** `emptyRenameInsts(tid)` drains remaining Rename
   inputs.
5. **Block/unblock:** If dispatch was Blocked or Unblocking, signal
   `bc_iew_unblock[tid]` to release Rename.

> **Ongoing `robSquashing` phase:** After the initial squash (steps 1-5 above),
> Commit holds `bc_iew_rob_squashing[tid]` high for multiple cycles while the
> ROB walks back to the squash point. During this phase, dispatch remains in
> `Squashing` state: `checkSignalsAndUpdate(tid)` calls `emptyRenameInsts(tid)`
> each cycle to drain incoming Rename inputs (counting them as dispatched), and
> dispatch rejects all instructions. The execute/writeback path (Phase 4)
> continues processing — squashed instructions reaching Execute are marked
> `setExecuted()`/`setCanCommit()` individually. Only when `robSquashing`
> deasserts AND no stall condition exists does IEW return to `Running`.

---

## 3. Interfaces

### 3.1 Forward Interface: Rename → IEW (`renameQueue`)

Read via `fromRename` wire at time buffer offset `-renameToIEWDelay`.

| Signal | Width | Description |
|--------|-------|-------------|
| `rc_size` | log2(MaxWidth+1) | Number of renamed instructions this cycle |
| `rc_insts[MaxWidth]` | DynInstWidth | Renamed instructions |

> **gem5:** `TimeBuffer<RenameStruct>` accessed via `renameQueue->getWire(-renameToIEWDelay)`.

### 3.2 Forward Interface: IQ → Execute (`iq_to_exec`)

Registered pipeline stage — instructions written in cycle N are available to
Execute in cycle N+1 (or after `issueToExecuteDelay` cycles).

| Signal | Width | Description |
|--------|-------|-------------|
| `ie_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `ie_insts[MaxWidth]` | DynInstWidth | Issued instructions ready for execution |
| `ie_size` | log2(MaxWidth+1) | Number of issued instructions |

> **gem5:** `TimeBuffer<IssueStruct> issueToExecQueue` with `backComSize` and
> `forwardComSize` parameters.

### 3.3 Forward Interface: IEW → Commit (`iew_to_commit`)

Carries **only squash signals** (instruction bundle removed — see Section 2.4).

| Signal | Width | Description |
|--------|-------|-------------|
| `ic_squash[MaxThreads]` | MaxThreads | Squash request flag |
| `ic_mispredict_inst[MaxThreads]` | BranchInfoWidth | Instruction that mispredicted (non-null = branch mispredict; null = memory violation) |
| `ic_next_pc[MaxThreads]` | PCStateWidth | Corrected PC state after mispredict |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | Squash all younger than this seqNum. For branch mispredict: the mispredicted branch's seqNum. For memory violation: the violator load's seqNum (sourced from `lsq_store_violator_seqnum`, Section 3.8). |
| `ic_include_squash_inst[MaxThreads]` | MaxThreads | Include the squash-causing instruction (true for memory violations, false for branch mispredicts) |
| `ic_branch_taken[MaxThreads]` | MaxThreads | Actual branch direction (valid only when `ic_mispredict_inst != null`) |

> **gem5:** `TimeBuffer<IEWStruct> iewQueue` with `iewToCommitDelay = 1`.
> Fields `branchMispredict` and `mispredPC` in `IEWStruct` are dead code —
> omitted from this spec.

### 3.4 Backward Control Bus Signals (IEW section)

Produced by IEW (self-generated) or by Commit (consumed by IEW and Rename).
Signal source is indicated in the "gem5 Origin" column.

| Signal | Width | Description | gem5 Origin |
|--------|-------|-------------|-------------|
| `bc_iew_block[MaxThreads]` | MaxThreads | Block IEW dispatch (self-generated by IEW when internal resources are full) | `TimeStruct.iewBlock` |
| `bc_iew_unblock[MaxThreads]` | MaxThreads | Unblock IEW dispatch (self-generated by IEW when resources free up) | `TimeStruct.iewUnblock` |
| `bc_iew_squash[MaxThreads]` | MaxThreads | Squash signal for IEW (from Commit) | `CommitComm.squash` |
| `bc_iew_rob_squashing[MaxThreads]` | MaxThreads | ROB is in squash mode — forces dispatch into `Squashing` state (suppresses new dispatch, drains Rename inputs via `emptyRenameInsts()`). Does NOT gate execute/writeback (Phase 4) in gem5 — squashed instructions are handled individually via `inst->isSquashed()` checks. Set by Commit when ROB squash is in progress; deasserted when squash walk completes. | `CommitComm.robSquashing` |
| `bc_iew_has_stores_to_wb[MaxThreads]` | MaxThreads | LSQ has stores pending writeback (dedicated IEW→Commit wire, not bus-routed) | `IEW::hasStoresToWB()` cross-stage call |
| `bc_non_spec_seqnum[MaxThreads]` | SeqNumWidth | Non-speculative instruction scheduling trigger | `CommitComm.nonSpecSeqNum` |
| `bc_strictly_ordered_load[MaxThreads]` | StrictOrderedLoadWidth | Strictly ordered load to replay | `CommitComm.strictlyOrderedLoad` |
| `bc_strictly_ordered[MaxThreads]` | MaxThreads | Strictly ordered flag | `CommitComm.strictlyOrdered` |
| `bc_iq_count[MaxThreads]` | log2(IQSize+1) | IQ occupancy count (for Fetch/SMT policy) | `IewComm.iqCount` |
| `bc_ldstq_count[MaxThreads]` | log2(LSQSize+1) | LSQ occupancy count (for Fetch/SMT policy) | `IewComm.ldstqCount` |
| `bc_iq_dispatched[MaxThreads]` | log2(MaxWidth+1) | Number of instructions dispatched this cycle (for Rename's `instsInProgress` tracking — see [rename.cc:469](file:///home/cp/gem5/src/cpu/o3/rename.cc#L469)) | `IewComm.dispatched` |
| `bc_dispatched_to_lq[MaxThreads]` | log2(MaxWidth+1) | Number of loads dispatched to LQ this cycle (for Rename's `loadsInProgress` tracking — see [rename.cc:470](file:///home/cp/gem5/src/cpu/o3/rename.cc#L470)) | `IewComm.dispatchedToLQ` |
| `bc_dispatched_to_sq[MaxThreads]` | log2(MaxWidth+1) | Number of stores dispatched to SQ this cycle (for Rename's `storesInProgress` tracking — see [rename.cc:471](file:///home/cp/gem5/src/cpu/o3/rename.cc#L471)) | `IewComm.dispatchedToSQ` |
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) | Available IQ entries (for Rename's structural hazard check) | `IewComm.freeIQEntries` |
| `bc_free_lq_entries[MaxThreads]` | log2(LQSize+1) | Available LQ entries (for Rename's structural hazard check) | `IewComm.freeLQEntries` |
| `bc_free_sq_entries[MaxThreads]` | log2(SQSize+1) | Available SQ entries (for Rename's structural hazard check) | `IewComm.freeSQEntries` |
| `bc_used_iq[MaxThreads]` | MaxThreads | IQ was used this cycle (Rename should re-read free entries) | `IewComm.usedIQ` |
| `bc_used_lsq[MaxThreads]` | MaxThreads | LSQ was used this cycle (Rename should re-read free entries) | `IewComm.usedLSQ` |

> **HW Design Note on `bc_iew_block`/`bc_iew_unblock` routing:** These are
> point-to-point signals (IEW→Rename). A hardware implementation should use
> dedicated direct wires rather than routing through the shared backward bus.

> **HW Design Note on `bc_iew_has_stores_to_wb`:** In gem5, this is a
> cross-stage pointer call `iewStage->hasStoresToWB(tid)`, not a TimeBuffer
> signal. In hardware, this must be a dedicated IEW→Commit wire since it is a
> real-time status signal needed for cycle-by-cycle commit decisions.

### 3.5 IEW → IQ Interface (insert / commit / wake)

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_valid` | 1 | Insert instruction into IQ |
| `iq_insert_inst` | DynInstWidth | Instruction to insert |
| `iq_insert_qualifier` | 2 | Insert type: `00` = normal, `01` = non-speculative, `10` = barrier |
| `iq_wakeup_valid` | 1 | Wake up dependents (asserted from writeback path) |
| `iq_wakeup_inst` | DynInstWidth | Completed (producer) instruction |
| `iq_commit_seqnum` | SeqNumWidth | Commit all instructions up to this seqNum |
| `iq_commit_thread` | ThreadIdWidth | Thread to commit for |
| `iq_non_spec_seqnum` | SeqNumWidth | Non-speculative scheduling trigger (from backward bus) |
| `iq_non_spec_thread` | ThreadIdWidth | Thread for non-speculative scheduling |

### 3.6 IQ → IEW Interface (response / issue / status)

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_ack` | 1 | Insertion acknowledged |
| `iq_insert_full` | 1 | IQ is full (insertion rejected) |
| `iq_issue_valid[MaxWidth]` | MaxWidth | Instructions issued this cycle |
| `iq_issue_insts[MaxWidth]` | DynInstWidth | Issued instructions |
| `iq_issue_size` | log2(MaxWidth+1) | Number of issued instructions |
| `iq_wake_count` | log2(MaxWidth+1) | Number of dependents woken |
| `iq_free_entries` | log2(IQSize+1) | Available IQ entries |
| `iq_has_ready` | 1 | Has at least one ready instruction |
| `iq_deferred_mem_valid` | 1 | Deferred memory instruction ready |
| `iq_deferred_mem_inst` | DynInstWidth | Deferred mem instruction |
| `iq_blocked_mem_valid` | 1 | Blocked memory instruction ready |
| `iq_blocked_mem_inst` | DynInstWidth | Blocked mem instruction |

### 3.7 IQ → FUPool Interface

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_alloc_req_valid` | 1 | IQ→FUPool | Request functional unit |
| `fu_alloc_op_class` | OpClassWidth | IQ→FUPool | Operation class needed |
| `fu_free_req_valid` | 1 | IQ→FUPool | Free a functional unit |
| `fu_free_fu_idx` | FUIdxWidth | IQ→FUPool | FU index to free |
| `fu_free_next_cycle` | 1 | IQ→FUPool | Free starting next cycle (pipelined FU) |
| `fu_alloc_resp_valid` | 1 | FUPool→IQ | Allocation result valid |
| `fu_alloc_fu_idx` | FUIdxWidth | FUPool→IQ | Allocated FU index |
| `fu_alloc_no_need` | 1 | FUPool→IQ | Instruction does not need an FU |
| `fu_alloc_no_capable` | 1 | FUPool→IQ | No FU provides this capability |
| `fu_alloc_busy` | 1 | FUPool→IQ | All capable FUs are busy |
| `fu_op_latency` | LatencyWidth | FUPool→IQ | Operation latency for allocated FU |
| `fu_op_pipelined` | 1 | FUPool→IQ | FU is pipelined |
| `fu_complete_valid` | 1 | FUPool→IQ | FU operation completed |
| `fu_complete_fu_idx` | FUIdxWidth | FUPool→IQ | Index of completed FU |
| `fu_complete_inst_seqnum` | SeqNumWidth | FUPool→IQ | Sequence number of completed instruction |
| `fu_complete_free_fu` | 1 | FUPool→IQ | Free FU on completion (1 = non-pipelined) |

### 3.8 IEW/Dispatch → LSQ Interface

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `lsq_insert_load_valid` | 1 | IEW→LSQ | Insert load into LQ |
| `lsq_insert_load_inst` | DynInstWidth | IEW→LSQ | Load instruction |
| `lsq_insert_store_valid` | 1 | IEW→LSQ | Insert store into SQ |
| `lsq_insert_store_inst` | DynInstWidth | IEW→LSQ | Store instruction |
| `lsq_insert_is_atomic` | 1 | IEW→LSQ | Atomic (non-spec store) |
| `lsq_insert_is_store_cond` | 1 | IEW→LSQ | Store conditional (non-spec store) |
| `lsq_execute_req_valid` | 1 | IEW→LSQ | Request load/store execution |
| `lsq_execute_is_load` | 1 | IEW→LSQ | 1=Load, 0=Store |
| `lsq_execute_inst` | DynInstWidth | IEW→LSQ | Instruction to execute |
| `lsq_commit_load_seqnum` | SeqNumWidth | IEW→LSQ | Commit loads up to this seqNum |
| `lsq_commit_store_seqnum` | SeqNumWidth | IEW→LSQ | Commit stores up to this seqNum |
| `lsq_writeback_req` | 1 | IEW→LSQ | Request store writeback to D-cache |
| `lsq_insert_ack` | 1 | LSQ→IEW | Insertion acknowledged |
| `lsq_insert_full` | 1 | LSQ→IEW | LSQ full (insertion rejected) |
| `lsq_execute_resp_valid` | 1 | LSQ→IEW | Execute result valid |
| `lsq_execute_resp_is_load` | 1 | LSQ→IEW | Response is for load (1) or store (0) |
| `lsq_execute_fault` | FaultWidth | LSQ→IEW | Fault from memory access |
| `lsq_execute_result` | DataWidth | LSQ→IEW | Load result data (loads and AMOs only) |
| `lsq_free_lq_entries` | log2(LQSize+1) | LSQ→IEW | Available LQ entries |
| `lsq_free_sq_entries` | log2(SQSize+1) | LSQ→IEW | Available SQ entries |
| `lsq_store_violation` | 1 | LSQ→IEW | Memory ordering violation detected |
| `lsq_store_violator_seqnum` | SeqNumWidth | LSQ→IEW | Sequence number of the violating load instruction (valid when `lsq_store_violation` is asserted). Calling `getMemDepViolator()` clears the violation flag, so this signal is valid for exactly one cycle per violation event. |
| `lsq_forwarding_data` | DataWidth | LSQ→IEW | Store-to-load forwarded data |
| `lsq_forwarding_valid` | 1 | LSQ→IEW | Forwarding data is valid |
| `lsq_writeback_req_to_dcache` | 1 | LSQ→D-Cache | Store writeback packet |
| `lsq_writeback_addr` | AddrWidth | LSQ→D-Cache | Store address |
| `lsq_writeback_data` | DataWidth | LSQ→D-Cache | Store data |
| `lsq_writeback_size` | SizeWidth | LSQ→D-Cache | Store size |

> **Execute response timing:** For loads, `lsq_execute_resp_valid` is asserted
> `DCACHE_HIT_CYCLES` cycles after the request (registered, via D-cache
> `recvTimingResp`). The full async writeback path is described in
> Section 2.3.7. For stores, the response is combinational (same cycle —
> stores only compute effective address). Store-to-load forwarding (SQ hit) is
> also combinational.

### 3.9 IEW/Writeback → Scoreboard Interface

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_sb_set_req_valid` | 1 | Mark register as ready (assert only when `pinnedWritesToComplete == 0`) |
| `wb_sb_set_phys_reg` | PhysRegIdWidth | Physical register to set ready |
| `wb_sb_set_pinned_writes_remaining` | log2(MaxPinnedWrites+1) | Number of pinned writes still pending (0 = safe to set ready) |

**Scoreboard write port arbitration priority** (Section 3.3.10):
1. **Rename squash recovery `setReg`** (highest) — restores correct architectural state
2. **Rename `unsetReg`** — marks destination register as busy at allocation
3. **Writeback `setReg`** (this interface) — marks register ready after execution

When squash recovery and writeback attempt to write the same entry in the same
cycle, squash recovery must take priority — a concurrent writeback from a
squashed instruction would be stale and incorrect.

### 3.10 Execute → PhysRegFile Interface

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_read_req_valid[MaxWidth]` | MaxWidth | Exec→RF | Read request per source operand |
| `rf_read_phys_reg[MaxWidth]` | PhysRegIdWidth | Exec→RF | Physical register to read |
| `rf_read_data[MaxWidth]` | DataWidth | RF→Exec | Register data values |
| `rf_write_req_valid` | 1 | Exec→RF | Write request valid |
| `rf_write_phys_reg` | PhysRegIdWidth | Exec→RF | Destination physical register |
| `rf_write_data` | DataWidth | Exec→RF | Data to write |
| `rf_write_reg_class` | RegClassWidth | Exec→RF | Register class (for multi-class RF) |

> **Register file port banking:** The `rf_read_req_valid[MaxWidth]` array
> represents logical requests that must be arbitrated by the register file's
> physical port structure (typically 2–4 read ports per bank).

### 3.11 WB → ROB Interface

Up to `MaxWidth` completions per cycle (Section 3.3.22).

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_rob_update_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `wb_rob_update_seqnum[MaxWidth]` | SeqNumWidth | ROB entry to update (sequence number) |
| `wb_rob_update_dest_reg[MaxWidth][MaxDestRegs]` | PhysRegIdWidth | Destination physical register indices |
| `wb_rob_update_result[MaxWidth][MaxDestRegs]` | RegDataWidth | Execution result data |
| `wb_rob_update_fault[MaxWidth]` | FaultWidth | Fault encountered (0 = no fault) |
| `wb_rob_update_set_completed[MaxWidth]` | 1 | Mark execution-complete (`setExecuted()`) |
| `wb_rob_update_set_can_commit[MaxWidth]` | 1 | Mark commit-ready (`setCanCommit()`) |
| `wb_rob_update_branch_taken[MaxWidth]` | 1 | Actual branch direction (resolved at execute) |
| `wb_rob_update_branch_mispredict[MaxWidth]` | 1 | Branch mispredict detected |
| `wb_rob_update_effective_addr[MaxWidth]` | AddrWidth | Effective address for load/store |
| `wb_rob_update_size` | log2(MaxWidth+1) | Number of valid updates this cycle |

---

## 4. Timing

### 4.1 Per-Cycle Tick Ordering

The `IEW::tick()` method ([iew.cc:1429-1550](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1429-L1550))
executes the following operations in order within a single cycle:

```
Cycle N:
  Phase 1: Preparation
    ├── wbNumInst = 0, wbCycle = 0
    ├── wroteToTimeBuffer = false, updatedQueues = false
    └── ldstQueue.tick()                    [LSQ housekeeping]

  Phase 2: FU Processing
    ├── sortInsts()                         [Demux Rename inputs by thread]
    └── fuPool->processFreeUnits()          [Free FUs marked last cycle]

  Phase 3: Dispatch (per thread)
    ├── checkSignalsAndUpdate(tid)          [Check squash/stall from Commit]
    └── dispatch(tid)                       [Route to IQ/LSQ, manage skid]

  Phase 4: Execute + Writeback
    │                                   [Gated by exeStatus != Squashing at
    │                                    iew.cc:1455. In gem5, exeStatus is
    │                                    never set to Squashing (only
    │                                    Running/Idle), so this gate is a
    │                                    no-op. Squashed instructions are
    │                                    handled individually within
    │                                    executeInsts() and writebackInsts()
    │                                    via inst->isSquashed() checks.
    │                                    See Section 5.2 for details.]
    ├── executeInsts()                      [Process FU completions, branch
    │                                       mispredict, memory violations;
    │                                       fills iewQueue for writeback]
    ├── writebackInsts()                    [Read iewQueue: wake dependents,
    │                                       set Scoreboard]
    ├── instQueue.scheduleReadyInsts()      [Schedule for NEXT cycle execution]
    └── issueToExecQueue.advance()          [Advance pipeline register]

  Phase 5: Commit-driven updates (per thread)
    ├── ldstQueue.writebackStores()         [Store D-cache writeback]
    ├── ldstQueue.commitStores(doneSeqNum)  [Mark stores committed]
    ├── ldstQueue.commitLoads(doneSeqNum)   [Mark loads committed]
    ├── instQueue.commit(doneSeqNum)        [Notify IQ of committed range]
    ├── instQueue.scheduleNonSpec()         [If nonSpecSeqNum set]
    └── broadcast free IQ/LQ/SQ entries    [to Rename and Fetch]

  Phase 6: Status update
    └── updateStatus()                      [Active/Inactive transition]
```

### 4.2 Key Pipeline Latencies

| Latency | Value | Description |
|---------|-------|-------------|
| `renameToIEWDelay` | Parameter | Pipeline register delay Rename→IEW |
| `issueToExecuteDelay` | Parameter | Pipeline register delay Issue→Execute (`iq_to_exec`) |
| `commitToIEWDelay` | Parameter | Pipeline register delay Commit→IEW (backward bus) |
| `iewToCommitDelay` | 1 (fixed) | Pipeline register delay IEW→Commit (`iew_to_commit`) |
| `IQ_WAKE_SELECT_CYCLES` | 1 or 2 | Wakeup+select combined (1) or pipelined (2) |
| `DCACHE_HIT_CYCLES` | Parameter | D-cache load hit latency |
| `renameToFetchDelay` | Parameter | Backward bus depth (gem5 parameter controlling `TimeBuffer` sizing for backward control bus). Contributes to IEW→Fetch squash latency: in gem5, squash path = `iewToCommitDelay` (1 cycle, forward) + backward bus depth (typically 1 cycle, registered). Total: 2 cycles. See Section 4.4. |

### 4.3 Wakeup-Select Critical Path

The wakeup-select path is the most timing-critical path within IEW:

```
Cycle N (IQ_WAKE_SELECT_CYCLES=1):
  ┌─────────────────────────────────────────────────────────────────┐
  │  Writeback: wakeDependents() → CAM match → set ready bits      │
  │                        ↓                                        │
  │  Select: age-ordered arbiter on updated ready bits              │
  │                        ↓                                        │
  │  FU alloc: fu_alloc_req → fu_alloc_resp                        │
  │                        ↓                                        │
  │  Issue: place on iq_to_exec pipeline register                  │
  └─────────────────────────────────────────────────────────────────┘

Cycle N+1 (if IQ_WAKE_SELECT_CYCLES=2):
  ┌───────────────────────┐   ┌────────────────────────────────────┐
  │ Wakeup (Cycle N):     │   │ Select (Cycle N+1):                │
  │ CAM match → ready bits│──→│ Arbiter → FU alloc → Issue         │
  └───────────────────────┘   └────────────────────────────────────┘
```

When `IQ_WAKE_SELECT_CYCLES=2`, woken dependents are eligible for selection in
the **next** cycle, adding 1 cycle of issue latency for wake-and-issue
sequences. The gem5 implementation uses `IQ_WAKE_SELECT_CYCLES=1`
([iew.cc:1455-1463](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1455-L1463)).

### 4.4 Squash Latency

In gem5, IEW-originated squashes follow a two-hop registered path:
1. **IEW → Commit:** via `iew_to_commit` (1 cycle, `iewToCommitDelay=1`)
2. **Commit → BAC:** via backward control bus (1 cycle)

Total: **2 cycles** from mispredict detection to fetch redirect.

**This spec's recommendation:** Backward squash signals should be
**combinational (same-cycle)**, reducing latency to **1 cycle**. An optional
direct IEW→BAC bypass can achieve **0 cycles** at the cost of additional wiring.

---

## 5. State Machines

### 5.1 IEW Thread Dispatch States

The dispatch sub-stage maintains per-thread state (`dispatchStatus[tid]`).

```
                  ┌──────────────┐
        ┌────────│   Running    │◄──────────────────────┐
        │        └──────┬───────┘                        │
        │               │ stall detected                 │
        │               v                                │
        │        ┌──────────────┐    stall clears        │
        │        │   Blocked    │──────────────────────►  │
        │        └──────┬───────┘                        │
        │               │                                │
        │               v                                │
        │        ┌──────────────┐    skid buffer empty   │
        │        │  Unblocking  │────────────────────────┘
        │        └──────────────┘
        │
  squash│          ┌──────────────┐    squash deasserted
        └─────────►│  Squashing   │─────────────────────┐
                   │              │◄──┐                 │
                   └──────┬───────┘   │                 │
                          │           │ robSquashing    │
                          │           │ (stays high)    v
                          │           └────────── ┌──────────────┐
                          │  squash deasserted    │   Blocked    │
                          │  + stall persists     │ (if stall)   │
                          │  ───────────────────►└──────────────┘
                          │
                          │ squash deasserted
                          │ + no stall
                          v
                   ┌──────────────┐
                   │   Running    │
                   └──────────────┘

        ┌──────────────┐
        │    Idle      │──── instructions arrive ───► Running
        └──────────────┘
```

> **Note on `squash` vs `robSquashing`:** Two distinct squash-related signals
> arrive from Commit via the backward bus:
> - `bc_iew_squash[tid]` (one-shot): triggers the initial squash action
>   (`IEW::squash(tid)` — clears IQ/LSQ/skid buffer) and transitions dispatch
>   to `Squashing`.
> - `bc_iew_rob_squashing[tid]` (held high during ROB walk): keeps dispatch in
>   `Squashing`, and drains Rename inputs via `emptyRenameInsts()`. The
>   `robSquashing` signal stays asserted for multiple cycles while the ROB walks
>   back to the squash point. Note: execute/writeback (Phase 4) is NOT gated
>   by `robSquashing` in gem5 — squashed instructions are handled individually
>   via `inst->isSquashed()` checks within `executeInsts()` and
>   `writebackInsts()`.
>
> Both signals must be deasserted before IEW returns to `Running`.

> **Destination register handling during squash:** IEW does **not** clear
> destination registers in the physical register file or unset them in the
> scoreboard during squash. That is Rename's responsibility via its squash
> recovery path (triggered by `bc_rename_squash`). IEW's squash actions are
> limited to: (1) invalidating IQ entries, (2) invalidating LSQ entries,
> (3) clearing the skid buffer, and (4) draining Rename inputs. Squashed
> instructions that have already reached the writeback stage are filtered out
> by the writeback filter (Section 2.4.2) — they do not update the scoreboard
> or wake dependents. Only the **current instruction's** destination registers
> are affected by squash recovery at Rename, not all in-flight instructions;
> Rename walks its own history buffer to restore the correct architectural
> mapping.

| State | Entry Condition | Actions | Exit Condition |
|-------|----------------|---------|----------------|
| **Running** | Default; stall cleared | Dispatch from `insts[tid]` (Rename inputs) | Stall or squash |
| **Blocked** | IQ full, LSQ full, or bandwidth exceeded | Move Rename inputs to skid buffer; assert `bc_iew_block[tid]` | Stall clears → Unblocking |
| **Unblocking** | Blocked state, stall cleared | Dispatch from `skidBuffer[tid]`; buffer new Rename inputs | Skid buffer empty → Running |
| **Squashing** | `bc_iew_squash` (initial) or `bc_iew_rob_squashing` (held) | Clear IQ/LSQ entries younger than squash point; clear skid buffer; drain Rename inputs | Both deasserted + no stall → Running; both deasserted + stall → Blocked |
| **Idle** | No instructions to dispatch and no internal activity | No dispatch; wait for incoming instructions | Instructions arrive from Rename → Running ([iew.cc:1106-1110](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1106-L1110)) |

> **Idle → Running transition:** When `dispatchStatus[tid] == Idle` and
> `dispatchInsts()` processes at least one instruction (`dis_num_inst > 0`),
> the status transitions to `Running` and `updatedQueues` is set to true
> ([iew.cc:1106-1110](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1106-L1110)).
> The `Idle` state is distinct from `Running` only in that it indicates no
> prior dispatch activity this cycle; both states allow dispatch to proceed
> normally (see [iew.cc:854-855](file:///home/cp/gem5/src/cpu/o3/iew.cc#L854-L855)).

### 5.2 Execute/Writeback Sub-Stage Status

| Status | Description |
|--------|-------------|
| **Running** | Instructions are being processed |
| **Idle** | No internal activity (no ready IQ instructions, no stores to WB) |

> **Note on gem5's `StageStatus` enum:** The C++ `StageStatus` enum at
> [iew.hh:100-109](file:///home/cp/gem5/src/cpu/o3/iew.hh#L100-L109) includes
> `StartSquash`, `Squashing`, `Blocked`, and `Unblocking` values. However,
> `exeStatus` is only ever set to `Running` or `Idle` — the `Squashing` value
> is never assigned. The Phase 4 gate `if (exeStatus != Squashing)` at
> [iew.cc:1455](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1455) is therefore
> a no-op. Squashed instructions reaching the Execute stage are handled
> individually: in `executeInsts()`, squashed instructions are marked
> `setExecuted()`/`setCanCommit()` and skipped
> ([iew.cc:1169-1184](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1169-L1184));
> in `writebackInsts()`, squashed instructions are excluded from wakeup
> and Scoreboard updates ([iew.cc:1405](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1405)).

The `exeStatus` transitions:
- **Running → Idle**: When `!instQueue.hasReadyInsts() && !ldstQueue.willWB() && !any_unblocking` — no ready instructions, no stores to write back, and no thread is unblocking its dispatch
- **Idle → Running**: When `instQueue.hasReadyInsts() || ldstQueue.willWB() || any_unblocking` — any of these conditions indicates pending activity

These transitions are evaluated in `updateStatus()` at the end of each `tick()`
([iew.cc:667-698](file:///home/cp/gem5/src/cpu/o3/iew.cc#L667-L698)). The
`any_unblocking` condition prevents the IEW from going inactive while a thread
is still draining its skid buffer, which would cause the CPU to deschedule and
miss the drain.

### 5.3 IEW Overall Status

| Status | Condition |
|--------|-----------|
| **Active** | Any thread has ready instructions, stores pending WB, or is unblocking |
| **Inactive** | No internal activity across all threads (CPU may deschedule) |

### 5.4 Store Writeback State

The LSQ's store writeback pipeline has an implicit state tracked by
`storeInFlight` per LSQ unit:

| State | Meaning | Transition |
|-------|---------|------------|
| **Idle** | No store in flight to D-cache | `lsq_writeback_req` asserted → InFlight |
| **InFlight** | Store packet sent to D-cache, awaiting response | D-cache response (`recvTimingResp`) → Idle |

Under TSO, the `storeInFlight` flag gates the `writebackStores()` loop:
stores cannot be written back while another store is in flight.

---

## 6. Design Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `MaxWidth` | compile-time | Defined in `limits.hh` | Maximum pipeline width; `dispatchWidth`, `issueWidth`, `wbWidth` must be ≤ `MaxWidth` |
| `dispatchWidth` | runtime | — | Maximum instructions dispatched per cycle |
| `issueWidth` | runtime | — | Maximum instructions issued per cycle |
| `wbWidth` | runtime | — | Maximum instructions written back per cycle |
| `renameToIEWDelay` | runtime | — | Pipeline register delay Rename→IEW |
| `issueToExecuteDelay` | runtime | — | Pipeline register delay Issue→Execute |
| `commitToIEWDelay` | runtime | — | Pipeline register delay Commit→IEW (backward bus) |
| `iewToCommitDelay` | fixed | 1 | Pipeline register delay IEW→Commit |
| `IQ_WAKE_SELECT_CYCLES` | design | 1 | Wakeup+select cycles: 1 (combined) or 2 (pipelined) |
| `DCACHE_HIT_CYCLES` | design | — | D-cache load hit latency |
| `IQSize` | runtime | — | Instruction Queue capacity |
| `LQSize` | runtime | — | Load Queue capacity |
| `SQSize` | runtime | — | Store Queue capacity |
| `SquashWidth` | design | — | Entries invalidated per cycle during squash |
| `MaxThreads` | compile-time | — | Maximum hardware thread count |
| `MaxDestRegs` | compile-time | — | Maximum destination registers per instruction |
| `MaxPinnedWrites` | compile-time | — | Maximum pinned write count per instruction |

### 6.1 Skid Buffer Sizing

```
skidBufferMax = (renameToIEWDelay + 1) * renameWidth
```

This ensures the skid buffer can absorb all instructions that may arrive from
Rename during the worst-case stall duration (pipeline register latency + 1 for
the current cycle's instructions).

### 6.2 Validation Constraints

```cpp
assert(dispatchWidth <= MaxWidth);
assert(issueWidth   <= MaxWidth);
assert(wbWidth      <= MaxWidth);
```

These are checked at construction time ([iew.cc:93-104](file:///home/cp/gem5/src/cpu/o3/iew.cc#L93-L104)).

---

## 7. gem5 Deviations Summary

| # | Deviation | gem5 Behavior | This Spec | Reference |
|---|-----------|---------------|-----------|-----------|
| 1 | **Instruction bundle removed from iew_to_commit** | `IEWStruct.insts[MaxWidth]` carries DynInstPtr objects; Commit reads to call `setCanCommit()` | Bundle eliminated; completion status sent via `wb_rob_update_*` direct ROB write | Section 3.1.7 |
| 2 | **WB→ROB direct update** | Shared `DynInstPtr` pointer sharing makes `setExecuted()`/`setCanCommit()` immediately visible | Explicit `wb_rob_update_*` write interface to ROB | Section 3.3.22 |
| 3 | **ROB insertion via Rename, not Commit** | Commit reads `renameQueue` to insert into ROB (`commit.cc:1314`) | Rename inserts directly into ROB | Section 2.6 |
| 4 | **`bc_iew_block`/`bc_iew_unblock` dedicated wires** | Routed through shared `TimeBuffer<TimeStruct>` backward bus | Dedicated IEW→Rename direct wires | Section 3.2.1 |
| 5 | **`bc_iew_has_stores_to_wb` dedicated wire** | Cross-stage pointer call `iewStage->hasStoresToWB(tid)` | Dedicated IEW→Commit wire | Section 3.2.1 |
| 6 | **IQ insert qualifier encoding** | Separate `insert()`, `insertNonSpec()`, `insertBarrier()` methods | Single `iq_insert_valid` + 2-bit `iq_insert_qualifier` | Section 3.3.5 |
| 7 | **Dead code fields omitted** | `IEWStruct.branchMispredict[MaxThreads]` and `IEWStruct.mispredPC[MaxThreads]` declared but never set to meaningful values | Omitted from `iew_to_commit` | Section 3.1.7 |
| 8 | **Squash latency reduction** | 2 cycles (iew_to_commit register + backward bus register) | 1 cycle recommended (backward bus combinational); 0 cycle optional (direct IEW→BAC bypass) | Section 3.1.7 |
| 9 | **LSQ violator seqnum signal** | Violator identity obtained via `getMemDepViolator()` cross-stage pointer call returning a `DynInstPtr` | Explicit `lsq_store_violator_seqnum` signal on LSQ→IEW interface | Section 3.8 |
| 10 | **IEW→Rename accounting signals** | Dispatched counts and free-entry counts communicated via shared `IewComm` struct in `TimeBuffer<TimeStruct>` | Explicit `bc_iq_dispatched`, `bc_dispatched_to_lq/sq`, `bc_free_iq/lq/sq_entries`, `bc_used_iq/lsq` signals | Section 3.4 |

---

## 8. Internal Block Diagram

```
+===========================================================================+
|                           IEW Block                                        |
|                                                                           |
|  ┌─────────────┐                                                          |
|  │  Skid       │  Per-thread FIFO, size =                                |
|  │  Buffer     │  (renameToIEWDelay+1)*renameWidth                       |
|  └──────┬──────┘                                                          |
|         │ (drain on unblock)                                              |
|         v                                                                 |
|  ┌─────────────┐   iq_insert_*    ┌───────────────────────────────┐       |
|  │  Dispatch   │─────────────────►│         IQ (Scheduler)        │       |
|  │  (routing)  │   lsq_insert_*   │                               │       |
|  └──────┬──────┘─────────────────►│  ┌──────────┐  ┌───────────┐ │       |
|         │                         │  │ DepGraph  │  │regScore-  │ │       |
|         │ fromRename              │  │ (wakeup   │  │board      │ │       |
|         │ (renameQueue)           │  │  CAM)     │  │(shadow)   │ │       |
|         │                         │  └──────────┘  └───────────┘ │       |
|         │                         │  ┌──────────┐                │       |
|         │                         │  │ Select   │                │       |
|         │                         │  │ (arbiter)│                │       |
|         │                         │  └────┬─────┘                │       |
|         │                         │       │ iq_issue_*           │       |
|         │                         │       │                      │       |
|         │                         └───────┼──────────────────────┘       |
|         │                                 │                              |
|         │                    iq_to_exec   │ (registered:                  |
|         │                    (pipeline)    │  issueToExecuteDelay)         |
|         │                                 v                              |
|         │  ┌──────────────────────────────────────────┐                  |
|         │  │            Execute                        │                  |
|         │  │                                          │                  |
|         │  │  Non-mem: inst->execute() → instToCommit │                  |
|         │  │  Load:    LSQ executeLoad → D-cache      │                  |
|         │  │  Store:   LSQ executeStore → (addr calc) │                  |
|         │  │                                          │                  |
|         │  │  Branch mispredict → squashDueToBranch   │                  |
|         │  │  Memory violation → squashDueToMemOrder  │                  |
|         │  │  Predicated: forwardOldRegs() if !pred   │                  |
|         │  │  Pre-exec fault: skip execute()          │                  |
|         │  └──────────────────┬───────────────────────┘                  |
|         │                     │                                          |
|         │         iewQueue    │ (registered: iewToCommitDelay=1)         |
|         │                     v                                          |
|         │  ┌──────────────────────────────────────────┐                  |
|         │  │          Writeback                        │                  |
|         │  │                                          │                  |
|         │  │  wakeDependents() → IQ wakeup CAM       │                  |
|         │  │  scoreboard->setReg()                    │                  |
|         │  │  wb_rob_update_* → ROB                   │                  |
|         │  │  rf_write_* → PhysRegFile                │                  |
|         │  │  WB filter: squash/exec/fault check      │                  |
|         │  └──────────────────────────────────────────┘                  |
|         │                                                                 |
|  ┌──────┴──────────────────────────────────────────────┐                  |
|  │         Backward Bus Signals (to Rename/Fetch)       │                  |
|  │  bc_iew_block / bc_iew_unblock (dedicated wires)    │                  |
|  │  bc_iq_dispatched / bc_dispatched_to_lq / sq        │                  |
|  │  bc_free_iq/lq/sq_entries (occupancy)               │                  |
|  │  bc_iq_count / bc_ldstq_count (occupancy)           │                  |
|  └─────────────────────────────────────────────────────┘                  |
|                                                                           |
|  Sub-structures:                                                          |
|  ┌─────────┐  ┌──────────┐  ┌──────────────┐  ┌───────────────┐          |
|  │  FUPool │  │ PhysReg  │  │ Scoreboard   │  │    LSQ        │          |
|  │         │  │ File     │  │ (write port) │  │  (LQ + SQ)    │          |
|  └─────────┘  └──────────┘  └──────────────┘  └───────┬───────┘          |
|                                                        │                  |
|                                                        v                  |
|                                                   ┌──────────┐           |
|                                                   │ D-Cache  │           |
|                                                   └────┬─────┘           |
|                                                        │                  |
|                                          async resp (LdWritebackEvent)    |
|                                          → instToCommit → checkMispredict |
+===========================================================================+
```
