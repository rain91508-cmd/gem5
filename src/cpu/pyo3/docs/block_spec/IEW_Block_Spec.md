# IEW (Issue / Execute / Writeback) Block Specification

## 1. Block Overview

The IEW block is the fourth pipeline stage of the O3 CPU, positioned between
Rename and Commit. It encompasses four logically distinct sub-stages that
operate within a single block:

| Sub-stage | Function | Key Structures |
|-----------|----------|----------------|
| **Dispatch** | Receives renamed instructions from Rename, routes them to the IQ and/or LSQ based on instruction type | Skid Buffer, IQ, LSQ |
| **Issue (IQ)** | Schedules ready instructions, allocates functional units, drives FU completion counters | IQ, FUPool, Scoreboard |
| **Execute** | Dispatches instructions to FUs for ALU/control ops; delegates memory ops to the LSQ. Supports both monolithic `inst->execute()` and three-phase phased execution (Section 2.3.X) | FUPool, LSQ |
| **Writeback** | Updates Scoreboard, wakes dependents in IQ, writes results to PhysRegFile, updates ROB completion status, detects branch mispredicts and memory violations, initiates squashes | PhysRegFile, Scoreboard, IQ, ROB |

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
   Scoreboard set      Async WB (LdWritebackEvent)
   IQ wakeDependents   → instToCommit → checkMispredict
   PhysRegFile write
   ROB update (wb_rob_update)  ← ROB entries allocated by Rename (deviation #3)
   Squash detection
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

| Instruction Type | IQ Insertion | LSQ Insertion | IQ Insert Qualifier | `setCanCommit()` | gem5 Function |
|-----------------|--------------|---------------|---------------------|-------------------|---------------|
| **Non-memory op** | Yes (normal) | — | `00` (normal) | — | `instQueue.insert(inst)` |
| **Load** | Yes (normal) | Yes (LQ) | `00` (normal) | — | `ldstQueue.insertLoad()` + `instQueue.insert()` |
| **Store** | Yes (normal) | Yes (SQ) | `00` (normal) | — | `ldstQueue.insertStore()` + `instQueue.insert()` |
| **Store conditional** | Yes (non-spec) | Yes (SQ) | `01` (non-speculative) | Yes | `ldstQueue.insertStore()` + `instQueue.insertNonSpec()` |
| **Atomic (AMO)** | Yes (non-spec) | Yes (SQ) | `01` (non-speculative) | Yes | `ldstQueue.insertStore()` + `instQueue.insertNonSpec()` |
| **Barrier (read/write)** | Yes (barrier) | — | `10` (barrier) | Yes | `instQueue.insertBarrier()` |
| **Non-speculative non-mem** | Yes (non-spec) | — | `01` (non-speculative) | Yes | `instQueue.insertNonSpec(inst)` |
| **NOP** | No (bypass) | — | — | Yes | `setIssued(); setExecuted(); setCanCommit(); instQueue.recordProducer(inst)` ([iew.cc:1050-1062](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1050-L1062)) |

> **NOP bypass semantics (gem5 behavior):** NOPs have `numDestRegs() == 0`, so
> `recordProducer()` — which internally calls `addToProducers()` (confirmed at
> [inst_queue.hh:307-310](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L307-L310)) —
> never executes the `addToProducers()` loop body (the loop iterates over
> `numDestRegs()` at [inst_queue.cc:1509](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1509),
> which is zero for NOPs). NOPs are marked issued/executed/can-commit
> immediately at dispatch and never enter the IQ or the writeback path. See
> [iew.cc:1050-1062](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1050-L1062).
> Because `numDestRegs() == 0`, NOPs bypass both IQ insertion (no scheduling
> needed) and the `writebackInsts()` path (no destination register to mark
> ready via `scoreboard->setReg()`, no dependents to wake). The Scoreboard
> does not receive a `setReg` for NOPs — their destination registers were
> never marked busy by Rename in the first place (NOPs have no physical
> destination registers).

> **`setCanCommit()` at dispatch time (non-speculative instructions):**
> Store conditionals, atomics, barriers, and non-speculative non-memory ops
> have `setCanCommit()` called at dispatch time
> ([iew.cc:1035](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1035) for store
> conditionals,
> [iew.cc:1047](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1047) for barriers,
> [iew.cc:1073](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1073) for
> non-speculative non-memory ops). This is critical for correct commit
> scheduling: these instructions are inserted into the IQ as non-speculative
> (qualifier `01` or `10`) and are not scheduled until Commit triggers them
> via `bc_non_spec_seqnum` (Section 2.9). Without `setCanCommit()` at
> dispatch, the ROB would not recognize these instructions as commit-eligible
> when they reach the head, and Commit would never assert
> `bc_non_spec_seqnum` to schedule them — resulting in deadlock. The
> `setCanCommit()` flag at dispatch does **not** mean the instruction has
> executed; it means the instruction is eligible for commit processing once it
> reaches the ROB head. Commit still waits for the instruction to complete
> execution before actually committing it.
>
> **Signal path for dispatch-time `setCanCommit()`:** Since ROB insertion
> happens at Rename time (deviation #3, Section 7), the dispatch-time
> `setCanCommit()` for non-speculative instructions is communicated to the
> ROB via the Rename→ROB `rob_insert_set_can_commit[InsertWidth]` signal
> (top-level spec Section 3.3.4), not via `wb_rob_update_set_can_commit`.
> **No additional IEW→Rename or IEW→ROB signal is required** — Rename already
> has the instruction type information (isAtomic, isStoreConditional, isBarrier,
> isNop, isNonSpeculative) at the time of ROB insertion and can assert
> `rob_insert_set_can_commit` for non-speculative instruction types and
> `rob_insert_set_executed` for NOPs during the insert operation. In gem5,
> `setCanCommit()` is called at IEW dispatch time because ROB insertion happens
> at Commit; in this hardware design, the equivalent flag is set at Rename
> during ROB insertion. The `wb_rob_update_set_can_commit` signal
> (Section 3.11) is used **only** for writeback-phase assertions — it updates
> the ROB when an instruction completes execution. These are two distinct signal
> paths with different timing: insert-time (combinational with Rename→ROB
> insert) vs. writeback-time (combinational with WB→ROB update). See ROB block
> spec Section 2.2 for the interaction between insert-time and WB-time flags.
>
> **`INSERT_FLAG_LATENCY` timing parameter:** The ROB block spec defines the
> `INSERT_FLAG_LATENCY` design parameter (ROB block spec Section 6) that
> controls whether the `rob_insert_set_can_commit` / `rob_insert_set_executed`
> flags are available at insert time or delayed by one cycle. Two implementation
> approaches exist:
>
> | Approach | Signal Path | Critical Path | `INSERT_FLAG_LATENCY` |
> |----------|-------------|---------------|----------------------|
> | **(A) Rename-driven flags** (this spec) | Rename decodes instruction type → asserts `rob_insert_set_can_commit` at insert | Rename type decode (~100 ps) + flag computation (~20-30 ps) + ROB SRAM write (~50 ps) = **~170-180 ps** | N/A (no IEW→Rename feedback) |
> | **(B) IEW-driven flags** (ROB spec §2.2) | IEW evaluates type at dispatch → combinational feedback to Rename → Rename asserts flags at insert | IEW type decode (~100 ps) + IEW→Rename feedback (~50-100 ps) + Rename insert valid (~20 ps) + ROB SRAM write (~50 ps) = **~220-270 ps** | 0 (combinational) or 1 (pipelined) |
>
> Approach (A) eliminates the IEW→Rename combinational feedback path entirely,
> reducing the critical path by ~50-90 ps. This is the approach described in
> this spec. Approach (B) preserves gem5's dispatch-time type evaluation and is
> documented in the ROB block spec with the `INSERT_FLAG_LATENCY` parameter.
> For designs targeting >1.5 GHz (cycle time <667 ps), Approach (A) is
> recommended; if Approach (B) is used, `INSERT_FLAG_LATENCY = 1` should be the
> default for designs targeting >1.5 GHz (the >2 GHz threshold in the ROB spec
> is optimistic — the three-stage combinational path at ~220-270 ps leaves
> insufficient margin in a 500 ps cycle). When `INSERT_FLAG_LATENCY = 1`, NOPs
> are inserted with `can_commit = 0` and `executed = 0`, and the flags are
> updated via the WB→ROB update port in the next cycle; estimated IPC impact is
> ~1% (engineering estimate, not validated against workload data). See ROB block
> spec Section 2.2 for the full `INSERT_FLAG_LATENCY = 1` pipelined fallback
> protocol.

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
> clears the state otherwise. **The following HTM aspects are explicitly out of
> scope for this spec and are not modeled by any interface signal:**
> - HTM transaction abort, rollback, and nesting logic
> - The `setLastRetiredHtmUid()` interface
>   ([iew.hh:238-241](file:///home/cp/gem5/src/cpu/o3/iew.hh#L238-L241))
> - Any hardware signals for HTM state propagation between blocks
>
> Only the dispatch-time `htmDepth`/`htmUid` metadata tagging is noted here for
> completeness. A hardware implementation supporting HTM must define additional
> signals for transaction state management beyond what this spec provides.

#### 2.1.1 Dispatch Stall Conditions

Dispatch blocks (asserts `bc_iew_block[tid]`) when any of the following
conditions are true. The table consolidates both the `checkStall()` function
and the inline checks within `dispatchInsts()`:

| # | Condition | Checked In | gem5 Function | Effect |
|---|-----------|------------|---------------|--------|
| 1 | IQ full | `checkStall(tid)` | `instQueue.isFull(tid)` ([iew.cc:709](file:///home/cp/gem5/src/cpu/o3/iew.cc#L709)) | Block dispatch |
| 2 | LQ full (for loads) | `dispatchInsts()` inline | `ldstQueue.lqFull(tid)` ([iew.cc:958-960](file:///home/cp/gem5/src/cpu/o3/iew.cc#L958-L960)) | Block dispatch |
| 3 | SQ full (for stores, atomics) | `dispatchInsts()` inline | `ldstQueue.sqFull(tid)` ([iew.cc:958-960](file:///home/cp/gem5/src/cpu/o3/iew.cc#L958-L960)) | Block dispatch |
| 4 | Dispatch bandwidth exceeded | `dispatchInsts()` inline | `dis_num_inst >= dispatchWidth` ([iew.cc:1100-1104](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1100-L1104)) | Block dispatch |
| 5 | ROB squashing | `checkStall(tid)` | `fromCommit->commitInfo[tid].robSquashing` ([iew.cc:714](file:///home/cp/gem5/src/cpu/o3/iew.cc#L714)) | Force Squashing state |

> **HW note on consolidation:** In gem5, conditions 1 and 5 are checked in
> `checkStall(tid)` ([iew.cc:702-715](file:///home/cp/gem5/src/cpu/o3/iew.cc#L702-L715)),
> while conditions 2–4 are checked inline within `dispatchInsts()`. A hardware
> implementation may consolidate all five checks into a single stall comparator
> for clarity, evaluating them simultaneously at the start of the dispatch cycle.
>
> **`isFull()` overload note:** The IQ provides three `isFull()` overloads:
> `isFull()` (global), `isFull(tid)` (per-thread, used in `checkStall()` at
> [iew.cc:709](file:///home/cp/gem5/src/cpu/o3/iew.cc#L709)), and
> `isFull(const DynInstPtr &inst)` (per-instruction-type, used in
> `dispatchInsts()` at [iew.cc:942](file:///home/cp/gem5/src/cpu/o3/iew.cc#L942)).
> The per-instruction-type variant checks whether the IQ has capacity for a
> specific OpClass, accounting for shared FU resource constraints. In a hardware
> implementation, the per-thread check is sufficient for the stall condition
> since the dispatch-level check must be conservative; the per-instruction-type
> check provides a finer-grained early-out within the dispatch loop.

When blocked, the current cycle's incoming instructions are moved into the skid
buffer (Section 2.7). When the stall clears, dispatch transitions to
`Unblocking` and drains the skid buffer before accepting new instructions from
Rename.

**SMT dispatch arbitration:** In gem5, `IEW::tick()` iterates over
`activeThreads` in list order ([iew.cc:1448](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1448)),
processing each thread's dispatch independently. Dispatch bandwidth
(`dispatchWidth`) is **per-thread**, not shared — each thread can dispatch up
to `dispatchWidth` instructions per cycle. There is no explicit round-robin or
age-based arbitration between threads at dispatch time.

> **SMT dispatch arbitration for HW (mandatory):** A hardware implementation
> must define an explicit SMT dispatch arbitration policy as a design-time
> parameter. Two bandwidth models are supported:
>
> **Per-thread bandwidth model** (matches gem5): Each thread has its own
> `dispatchWidth` budget. No inter-thread arbitration is needed. This is
> simpler but can waste bandwidth when one thread has fewer than
> `dispatchWidth` ready instructions while another thread is stalled.
>
> **Shared bandwidth model** (recommended for HW): Total dispatch bandwidth
> across all threads is `dispatchWidth`. An explicit arbiter selects which
> threads dispatch each cycle. The mandatory default policy is **oldest-first**
> (dispatch the thread with the oldest pending instruction first), which
> naturally prioritizes critical-path instructions and prevents starvation.
> Alternative policies include **round-robin** (rotating priority each cycle,
> provides fairness without age-tracking overhead) and **iteration-order**
> (matches gem5's `activeThreads` list order, simplest but can starve threads).
> If a shared bandwidth model is used, an explicit arbiter is required.
>
> The per-thread bandwidth model is a design decision that may not match
> typical SMT hardware — most production SMT designs use shared dispatch
> bandwidth with fair arbitration. A hardware implementation should clearly
> document which model is used.

**Dispatch atomicity:** When an instruction requires insertion into both the IQ
and the LSQ (loads, stores, atomics), both insertions must succeed in the same
cycle or neither proceeds. In gem5, the stall checks (IQ full, LQ/SQ full) are
evaluated **before** any insertion
([iew.cc:942-974](file:///home/cp/gem5/src/cpu/o3/iew.cc#L942-L974)): if
either structure is full, `block(tid)` is called and the instruction remains in
the dispatch queue for retry on the next cycle. Partial insertion (IQ succeeds,
LSQ full) never occurs. A hardware implementation must replicate this
check-before-insert ordering to maintain atomicity.

> **Atomic dispatch handshake for `iq_insert_ack` / `lsq_insert_ack`:** The
> pre-check (`!isFull()` for IQ, `!lqFull()`/`!sqFull()` for LSQ) guarantees
> that both insertions will succeed before either is attempted. Therefore,
> `iq_insert_ack[i] = 0` or `lsq_insert_ack = 0` should never occur for a
> valid instruction that passed the pre-check. If a hardware implementation
> uses a different insertion model (e.g., speculative insert with rollback),
> then if either `iq_insert_ack` or `lsq_insert_ack` is NACKed, both
> insertions must be rolled back and the instruction must remain in the
> dispatch queue for retry; `block(tid)` is asserted to prevent further
> dispatch until the structural hazard clears.
>
> **Defensive NACK handling:** A robust hardware implementation should handle
> the "pre-check passes but insertion fails" case defensively, even though it
> should never occur with check-before-insert ordering. The recommended
> defensive protocol is:
>
> 1. **Detection:** After asserting the insert request, sample
>    `iq_insert_ack[i]` and `lsq_insert_ack` on the response. A NACK is
>    `iq_insert_ack[i] = 0` for an IQ insertion or `lsq_insert_ack = 0` for
>    an LSQ insertion.
> 2. **Rollback:** If any NACK is detected, both IQ and LSQ insertions for
>    that instruction are invalidated. The IQ/LSQ must deallocate the
>    erroneously allocated entry in the same cycle (CAM by seqnum or
>    invalidate the most-recently-allocated entry pointer).
> 3. **Retry:** The instruction remains at the head of the dispatch queue and
>    is retried on the next cycle. The dispatch counter
>    (`toRename->iewInfo[tid].dispatched`) is **not** incremented for the
>    failed dispatch.
> 4. **Stall:** `block(tid)` is asserted to prevent further dispatch on this
>    thread until the structural hazard clears and the retry succeeds.
> 5. **Fatal alternative:** If the implementation guarantees check-before-insert
>    atomicity (matching gem5's behavior), a NACK after a passing pre-check
>    indicates a design error. In this case, asserting a fatal error is
>    acceptable instead of rollback — the NACK path is unreachable by
>    construction.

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
- **Arbitration priority:** When `dispatchStatus[tid] == Unblocking`, the skid
  buffer has **strict priority** over new Rename inputs. Dispatch reads
  exclusively from `skidBuffer[tid]` ([iew.cc:885-887](file:///home/cp/gem5/src/cpu/o3/iew.cc#L885-L887));
  new Rename inputs are pushed into the skid buffer via `skidInsert()` and will
  be dispatched in FIFO order after all older skid buffer entries have been
  drained. There is no round-robin arbitration between skid buffer and Rename
  inputs — the skid buffer always drains first.
- The buffer drains when empty — dispatch returns to `Running` and signals
  `bc_iew_unblock[tid]`.
- On **squash**: the skid buffer is cleared entirely. Each popped instruction
  is counted as dispatched for Rename's accounting: `dispatched++` for every
  instruction, `dispatchedToLQ++` for loads, `dispatchedToSQ++` for
  stores/atomics
  ([iew.cc:455-467](file:///home/cp/gem5/src/cpu/o3/iew.cc#L455-L467)).
  This ensures Rename's `instsInProgress`/`loadsInProgress`/`storesInProgress`
  counters remain consistent even though the instructions were never actually
  dispatched to the IQ/LSQ.

> **Skid buffer hardware implementation:** The skid buffer maps to a
> per-thread circular FIFO SRAM with depth `skidBufferMax = (renameToIEWDelay + 1) * renameWidth`.
> The SRAM requires 1 write port (from Rename input via `skidInsert()`) and
> 1 read port (to dispatch via `dispatchInsts()`). Since dispatch reads from
> either the skid buffer or the Rename input (never both simultaneously),
> the read port can be time-multiplexed. The maximum size is bounded and
> known at design time — for typical parameters (renameToIEWDelay=1,
> renameWidth=8), the depth is 16 entries. On squash, the entire buffer is
> invalidated in one cycle (clear valid bits rather than popping entries).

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

#### 2.3.2 FU Completion Consumption in executeInsts()

FU completion events are managed by the **IQ**, not directly by IEW. The flow:

1. **FU issues** → IQ records operation latency and schedules a `FUCompletion`
   event at `curTick() + op_latency - 1`. Multi-cycle operations increment
   the IQ's `wbOutstanding` counter.
2. **FU completion event fires** → `processFUCompletion()` at
   [inst_queue.cc:822-843](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L822-L843)
   marks the FU as complete. For non-pipelined FUs with `fu_complete_free_fu = 1`,
   the FU is freed at completion. Pipelined FUs were freed at issue time.
3. **IQ scheduling** → `scheduleReadyInsts()` (called from IEW::tick() Phase 4)
   places ready instructions onto the `issueToExecuteQueue`. FU-completed
   instructions appear here after their ready bits are set.
4. **executeInsts() reads from `fromIssue`** → The IEW wire reads at
   `-issueToExecuteDelay`. Instructions that became ready due to FU completion
   flow into `executeInsts()` via this pipeline register.

> **Key insight:** `executeInsts()` does NOT directly consume FU completion
> events. The IQ mediates all FU completions through its internal ready
> queues. From IEW's perspective, FU completions appear as instructions
> emerging from `fromIssue` in a subsequent cycle after the completion event
> fires (next cycle if IQ_WAKE_SELECT_CYCLES=1, or after the pipeline register
> delay).

**Multi-cycle execution pipeline detail:**

The IQ **holds** the instruction throughout its execution — the instruction is
not "handed off" to the FU. The IQ tracks the instruction's state internally
and uses the `FUCompletion` event mechanism to know when execution finishes.
The detailed lifecycle for a multi-cycle operation:

```
Cycle N (Issue):
  IQ selects instruction → FU allocated → FUCompletion event scheduled
  at curTick() + op_latency - 1 → wbOutstanding incremented
  → instruction placed on iq_to_exec pipeline register

Cycle N+D (Execute, D = issueToExecuteDelay):
  executeInsts() reads instruction from fromIssue
  → inst->execute() called (for non-mem ops; result computed)
  → instToCommit() places instruction in writeback pipeline register
  → writebackInsts() processes the instruction

Meanwhile, at Cycle N + op_latency - 1 (FU completion):
  FUCompletion event fires → processFUCompletion()
  → wbOutstanding decremented
  → FU freed (if non-pipelined)
  → instruction added to instsToExecute list
  → appears in next scheduleReadyInsts() call
```

For single-cycle operations (`op_latency = 1`), the `FUCompletion` event fires
at `curTick() + 0` (same cycle), and the instruction flows through the
iq_to_exec pipeline register to `executeInsts()` in the next cycle.

**fu_complete_valid routing:** The `fu_complete_valid` signal from the FUPool
(Section 3.7) is consumed **only by the IQ** — it is not routed to the
writeback stage. The IQ uses `fu_complete_valid` to:
1. Decrement `wbOutstanding` (tracking in-flight multi-cycle operations)
2. Free the FU (if non-pipelined, via `fu_pool->freeUnitNextCycle()`)
3. Add the completed instruction to the `instsToExecute` list, making it
   eligible for `scheduleReadyInsts()`

The instruction then flows through the normal issue→execute→writeback path:
`scheduleReadyInsts()` → `iq_to_exec` → `executeInsts()` → `instToCommit()`
→ `writebackInsts()`. The writeback stage has no direct connection to
`fu_complete_valid` — it sees the instruction only after it has traversed the
full issue→execute→writeback pipeline.

> **wbOutstanding counter:** The IQ maintains a `wbOutstanding` counter that
> tracks the number of multi-cycle operations currently in flight. This counter
> is incremented at issue time and decremented at FU completion time. It is used
> by the IQ to determine when all outstanding operations have completed, which
> affects the IQ's drain/squash logic. A hardware implementation must maintain
> this counter as part of the IQ's state.

#### 2.3.3 Execute Stage

The Execute sub-stage reads instructions from the `iq_to_exec` pipeline register
(`fromIssue` wire at offset `-issueToExecuteDelay`) and processes them:

> **Architectural role:** The Execute sub-stage is a **controller/orchestrator**,
> not a datapath block. It does not contain arithmetic logic or data paths — the
> actual computation happens in: (1) `inst->execute()` which invokes the ISA
> executor (a separate functional unit in hardware), (2) the LSQ for memory
> operations, and (3) the FUPool's dedicated functional units for multi-cycle
> operations. The Execute stage's role is to route each instruction to the
> correct execution target, handle faults and predicates, detect mispredicts and
> violations, and place completed instructions into the writeback pipeline
> register. A hardware implementation should treat Execute as a dispatch mux and
> result-collection network, not as a monolithic execution unit.
>
> **`inst->execute()` HW decomposition:** In gem5, `inst->execute()` is an
> atomic function call that reads source registers, performs the operation, and
> writes the result to the destination register — all within a single function
> call, modeling zero-latency execution. For hardware, this must be decomposed
> into three distinct phases: (a) **source register read** from PhysRegFile via
> `rf_read_*` signals (Section 3.10), (b) **FU computation** — the result is
> available after the FU's operation latency (tracked by `FUCompletion` events
> in the IQ, Section 2.3.2), and (c) **destination register write** to
> PhysRegFile via `rf_write_*` signals in the writeback stage (Section 2.4.4).
> See Section 2.4.4 for the complete Read→Compute→Write timing diagram and
> WAR hazard analysis.
>
> **Phased Execution Model:** The IEW block also supports an alternative
> three-phase execution decomposition (Section 2.3.X) that separates operand
> read (Phase A), computation (Phase B), and result write (Phase C). This model
> maps naturally to the IEW pipeline: Phase A uses the `rf_read_*` interface,
> Phase B performs pure computation via `inst.compute()`, and Phase C uses the
> `rf_write_*` interface. LSU instructions require an additional Phase B2 for
> memory access, handled by the LSQ. The phased execution model provides
> finer-grained control and enables hardware optimizations while maintaining
> compatibility with the monolithic `inst->execute()` path via a fallback
> mechanism for incompatible instruction categories.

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

**Software prefetch fault suppression:** After a load executes, if the
instruction is a data prefetch (`inst->isDataPrefetch()`) or instruction
prefetch (`inst->isInstPrefetch()`), any fault is explicitly cleared
(`inst->fault = NoFault` at [iew.cc:1225-1227](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1225-L1227)).
Prefetch instructions are performance hints — faults on them must not be
raised to the architectural state. A hardware implementation must detect
prefetch instructions in the Execute stage and clear any fault before
placing the instruction into the writeback pipeline register, preventing
the fault from reaching Commit.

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
   writeback pipeline register for writeback processing
4. Calls `iewStage->checkMisprediction(inst)` to detect load-value-dependent
   branch mispredicts (Section 2.5)
5. Calls `iewStage->activityThisCycle()` to ensure the CPU ticks

This path is **asynchronous** with respect to `IEW::tick()` — it can fire in
any cycle when the D-cache response arrives, not just during Phase 4.
See LSQ block spec Section 2.4 for the complete `LdWritebackEvent` lifecycle
and D-cache response handling.

> **Async writeback port conflict:** `wbNumInst` is reset to 0 at three
> locations each cycle (see the consolidated reference in Section 4.6.1).
> The end-of-`executeInsts()` reset is the one relevant to
> async load writebacks — after synchronous writeback processing completes,
> `wbNumInst` is reset so that async load writeback events (Section 2.3.7)
> can correctly place instructions into the writeback pipeline register
> starting at slot 0. If multiple D-cache responses arrive in the same cycle
> (e.g., two loads completing simultaneously), each `LdWritebackEvent` fires
> sequentially within that cycle, and `instToCommit()` increments `wbNumInst`
> for each. However, if the total number of async writebacks exceeds `wbWidth`,
> the overflow mechanism (Section 2.4.3) defers excess instructions to a future
> cycle. A hardware implementation must ensure that the `instToCommit()` slot
> allocation is atomic across all async events firing in the same cycle, or
> serialize multiple async writebacks across consecutive cycles.

### 2.3.X Phased Execution Model

The IEW block supports a three-phase execution decomposition for RISC-V instructions,
enabling finer-grained pipeline control and improved hardware utilization. This model
is an alternative to the traditional monolithic `inst->execute()` approach.

### 2.3.X.1 Architecture Overview

```
                    ┌─────────────────────┐
                    │  execute_phased()   │  ← Central dispatcher
                    │  (PyISA backend)    │
                    └─────────┬───────────┘
                              │
         ┌────────────────────┼────────────────────┐
         ▼                    ▼                    ▼
   Phase A              Phase B               Phase C
   read_operands()      inst.compute()        write_results()
   xc → Operands        Operands → Result     xc ← Result
                              │
                    ┌─────────┴─────────┐
                    │  Phase B2 (LSU)    │
                    │  mem_access()      │
                    │  EA → read/write   │
                    └───────────────────┘
```

**Phase A (Read Operands):** Reads register values from the execution context (`xc`).
Maps instruction category to operand reader functions. No side effects.

**Phase B (Compute):** Pure computation with no `xc` dependency. Takes typed `Operands`
dataclass, performs the operation, returns a `Result` dataclass. For LSU instructions,
Phase B computes only the effective address (EA).

**Phase B2 (Memory Access - LSU only):** Performs actual memory access using the EA
from Phase B. Returns the final result for Phase C.

**Phase C (Write Results):** Writes the result back to `xc` (registers, NPC, CSRs).
Maps instruction category to writer functions.

### 2.3.X.2 IEW Integration with Phased Execution

The IEW Execute stage integrates with phased execution through the following flow:

```
Cycle N   (Issue):      IQ issues instruction → rf_read_req_valid asserted
                        Source registers read from PhysRegFile

Cycle N+RF (Execute):   rf_read_data available → Phase A (operands ready)
                        ↓
                        Phase B: inst.compute(operands) → compute_result
                        ↓
                        If LSU: Phase B2 (mem_access) → final_result
                        ↓
                        Phase C: write_results() → rf_write_data
                        ↓
                        instToCommit() → writeback pipeline register

Cycle N+RF+1 (Writeback): writebackInsts() → Scoreboard update, IQ wakeup
```

**Key integration points:**

1. **Phase A maps to Register Read:** The existing `rf_read_*` interface (Section 3.10)
   provides the source operand values that Phase A would read from `xc`. The phased
   execution model uses the PhysRegFile read data as the operand source.

2. **Phase B in Execute Stage:** The `inst->execute()` call in `executeInsts()` is
   replaced or augmented by `execute_phased()` for compatible instructions. The
   compute phase is pure (no `xc` references) and operates on the operands from
   Phase A.

3. **Phase B2 for LSU Instructions:** LSU instructions split memory access across
   Phase B (EA computation) and Phase B2 (actual memory access). The LSQ interface
   (Section 3.8) handles the B2 phase for loads and stores.

4. **Phase C maps to Writeback:** The existing writeback stage (Section 2.4) handles
   Phase C by writing results to the PhysRegFile (`rf_write_*`) and updating the
   Scoreboard.

### 2.3.X.3 Instruction Categories and Dispatch

Each instruction has a `category` attribute that determines its execution path:

**Compatible Categories (true phased execution):**

| Category | Description | Phase A Reader | Phase C Writer |
|----------|-------------|----------------|----------------|
| `INT_ALU_RR` | Integer ALU reg-reg | `_read_int_alu_rr` | `_write_int_1d` |
| `INT_ALU_RI` | Integer ALU reg-imm | `_read_int_alu_ri` | `_write_int_1d` |
| `LUI_AUIPC` | LUI, AUIPC | `_read_lui_auipc` | `_write_int_1d` |
| `BRANCH` | Conditional branches | `_read_branch` | `_write_branch` |
| `JUMP_*` | JAL, JALR, C.J, C.JR | `_read_jump_*` | `_write_jump_*` |
| `FPU_*` | Floating-point ops | `_read_fpu_*` | `_write_float_1d` |
| `LSU_INT_LOAD` | Integer load | `_read_lsu_int_load` | `_write_lsu_int_load` |
| `LSU_INT_STORE` | Integer store | `_read_lsu_int_store` | `_write_lsu_int_store` |
| `LSU_FLOAT_LOAD` | Float load | `_read_lsu_float_load` | `_write_lsu_float_load` |
| `LSU_FLOAT_STORE` | Float store | `_read_lsu_float_store` | `_write_lsu_float_store` |

**Incompatible Categories (fallback to monolithic execute):**

| Category | Description | Why Impure |
|----------|-------------|------------|
| `CSR` | CSR read/write | Calls `xc.read_csr()`, `xc.write_csr()` |
| `SYSTEM_PRIV` | ECALL, EBREAK, MRET, SRET, WFI | Calls `xc.do_ecall()`, `xc.do_mret()` |
| `SYSTEM_FENCE` | FENCE | Calls `xc.do_fence()` |
| `SYSTEM_FENCE_I` | FENCE.I | Calls `xc.do_fence_i()` |
| `LSU_ATOMIC` | AMO operations | Calls `xc.atomic_rmw()` |
| `LSU_LR_SC` | LR/SC | Calls `xc.load_reserved()`, `xc.store_conditional()` |
| `ZCMP_*` | Zcmp extension | Multi-register operations |
| `PSEUDO_OP` | M5Op | gem5 pseudo-instruction |
| `VEC_*` | Vector instructions | Vector stubs, not yet implemented |

**Dispatch decision:**
```python
def execute_phased(inst, xc, trace_data=None):
    cat = getattr(inst, 'category', None)

    # Fallback for incompatible categories
    if cat is None or cat not in _PHASED_COMPATIBLE_CATEGORIES:
        inst.execute(xc, trace_data)  # Monolithic fallback
        return None

    # Three-phase execution
    operands = _PHASE_A_DISPATCH[cat](inst, xc)       # Phase A
    compute_result = inst.compute(operands)            # Phase B
    if cat in _PHASE_B2_DISPATCH:                      # Phase B2 (LSU)
        result = _PHASE_B2_DISPATCH[cat](xc, compute_result, inst)
    else:
        result = compute_result
    _PHASE_C_DISPATCH[cat](inst, xc, result)           # Phase C
```

### 2.3.X.4 LSU Special Case: Phase B + B2

LSU instructions require special handling due to memory access:

**Loads:**
- **Phase B (compute):** Computes effective address (EA) only. Returns `LsuEaResult(eff_addr=EA)`.
- **Phase B2 (mem_access):** Performs actual `xc.mem_read()` using the EA from Phase B.
  Returns `LsuIntLoadResult(result_0=data)` for integer loads or `LsuFloatLoadResult`
  for float loads.
- **Phase C:** Writes the loaded data to the destination register.

**Stores:**
- **Phase B (compute):** Computes effective address (EA) and captures store data.
  Returns `LsuStoreComputeResult(eff_addr=EA, store_data=...)`.
- **Phase B2 (mem_access):** Performs actual `xc.mem_write()` using the EA and store data.
  Returns `LsuIntStoreResult()` (empty) or `LsuFloatStoreResult()`.
- **Phase C:** No register write (stores have no destination register).

**IEW-LSQ Interface for Phase B2:**

The IEW Execute stage delegates Phase B2 to the LSQ via the existing `lsq_execute_*`
interface (Section 3.8):

| Signal | Phase Usage |
|--------|-------------|
| `lsq_execute_req_valid` | Initiates Phase B2 (memory access) |
| `lsq_execute_is_load` | Distinguishes load (1) from store (0) |
| `lsq_execute_inst` | Carries instruction + EA from Phase B |
| `lsq_execute_resp_valid` | Phase B2 complete (async for loads) |
| `lsq_execute_result` | Load data result from Phase B2 |

### 2.3.X.5 Fallback Mechanism

For incompatible categories, the phased execution model falls back to the
monolithic `inst.execute(xc)` approach:

**Fallback triggers:**
1. Instruction has no `category` attribute (`cat is None`)
2. Category is not in `_PHASED_COMPATIBLE_CATEGORIES`
3. Exception during phased execution (defensive fallback)

**Fallback behavior:**
- The monolithic `execute()` method performs read→compute→write in a single call
- The instruction proceeds through the normal IEW writeback path
- No change to IEW pipeline timing or interface

**Hardware implications:**
- Both phased and monolithic execution paths must be supported simultaneously
- The dispatch decision (phased vs. monolithic) is made per-instruction at execute time
- No IEW structural changes required — the fallback uses existing `inst->execute()` paths

### 2.3.X.6 Interface Changes for Phased Execution

The phased execution model requires minimal IEW interface changes:

**No changes required:**
- `iq_to_exec` interface (Section 3.2) — same instruction bundle
- `iew_to_commit` interface (Section 3.3) — same squash/redirect signals
- `wb_rob_update_*` interface (Section 3.11) — same ROB update signals
- `rf_read_*` and `rf_write_*` interfaces (Section 3.10) — same register file access

**New internal signals (IEW-internal, not block-level interfaces):**

| Signal | Description |
|--------|-------------|
| `inst_category` | Instruction category from decoder (embedded in `ie_insts` bundle) |
| `phased_compatible` | Flag indicating if instruction supports phased execution |
| `phase_b2_pending` | LSU instructions awaiting Phase B2 completion |

**Category field in instruction bundle:**
The `iq_to_exec` bundle (`ie_insts`) should include the instruction's `category`
field to enable the phased execution dispatcher to select the appropriate path.

### 2.3.8 Store Conditional Execution Flow

Store conditionals (LL/SC) follow a distinct execution path that spans
dispatch, non-speculative scheduling, LSQ execution, and asynchronous
writeback. The complete flow:

1. **Dispatch:** Inserted into both the SQ (`ldstQueue.insertStore()`) and the
   IQ as non-speculative (`instQueue.insertNonSpec()`, qualifier `01`). The IQ
   does not register source dependency edges — the instruction waits for
   `bc_non_spec_seqnum` from Commit
   ([iew.cc:1030-1037](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1030-L1037)).

2. **Non-speculative scheduling:** When the store conditional reaches the ROB
   head, Commit asserts `bc_non_spec_seqnum`. The IQ schedules the instruction
   via `scheduleNonSpec()`, making it eligible for issue
   ([iew.cc:1510-1511](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1510-L1511)).

3. **Execute (address computation):** The IQ issues the instruction through
   `iq_to_exec`. `executeInsts()` calls `ldstQueue.executeStore(inst)`, which
   computes the effective address and sets `canWB = true` on the SQ entry
   ([lsq_unit.cc:727-733](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L727-L733)).
   The store conditional is **not** marked `setExecuted()` at this point — the
   condition check has not yet occurred
   ([iew.cc:1242-1251](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1242-L1251)).

4. **Store writeback (condition check):** During `writebackStores()`, the LSQ
   processes the store conditional's D-cache writeback. The ISA's
   `handleLockedWrite()` determines success/failure
   ([lsq_unit.cc:886-893](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L886-L893)):
   - **Success:** The store proceeds to D-cache normally. The store
     conditional's result (success indicator) is written to the destination
     register when the D-cache response arrives via the normal store
     writeback path.
   - **Failure:** The LSQ schedules a `WritebackEvent` for the next cycle
     (`curTick() + 1`), which calls `LSQUnit::writeback()` →
     `inst->setExecuted()` → `instToCommit()` → `checkMisprediction()`
     ([lsq_unit.cc:896-911](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L896-L911)).
     The failed store conditional's result (failure indicator) is written to
     the destination register through the same `writeback()` path used by
     loads.

5. **Writeback:** The instruction reaches `writebackInsts()` via the writeback
   pipeline register, where it is processed normally: wake dependents, update
   scoreboard, update ROB.

> **Key insight — LSQ→IQ communication for store conditionals:** The store
> conditional's success/failure is **not** communicated back to the IQ for
> rescheduling. The IQ's role ends at step 2 — once the instruction is
> scheduled and issued, the IQ does not track the store conditional's outcome.
> The success/failure result is written to the destination register through the
> LSQ's writeback path (step 4), and the IQ is notified of completion via the
> normal `wakeDependents()` mechanism in `writebackInsts()`. This is different
> from the non-speculative scheduling trigger, which comes from Commit via
> `bc_non_spec_seqnum` — the IQ does not receive a separate signal from the
> LSQ about store conditional outcomes.

> **SC success/failure and the D-cache response path:** For a successful store
> conditional, the D-cache response arrives via `recvTimingResp()`, which
> triggers `writeback()` (same async path as loads, Section 2.3.7). For a
> failed store conditional, the `WritebackEvent` fires in the next cycle. Both
> paths converge on `LSQUnit::writeback()` → `instToCommit()` →
> `writebackInsts()`.

### 2.4 Writeback

The Writeback sub-stage processes completed instructions from the head of the
writeback pipeline register (the `toCommit` wire at offset 0). Instructions are
placed into the writeback pipeline register by `instToCommit()` during execute (Section 2.4.3).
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
| `inst->isSquashed()` | Skip — instruction was squashed after being placed in the writeback pipeline register |
| `!inst->isExecuted()` | Skip — instruction has not completed execution (e.g., strictly ordered loads waiting for commit) |
| `inst->getFault() != NoFault` | Skip — faulting instructions do not produce valid results; their destination registers must not be marked ready |

Only instructions passing all three checks proceed to wake dependents, update
the scoreboard, and update the ROB. Filtered instructions still occupy a
writeback pipeline register slot but are silently dropped.

> **HW note on writeback filter slot compaction:** Filtered instructions
> consume a writeback pipeline register slot without producing useful work,
> wasting writeback bandwidth. A hardware implementation may compact the
> writeback pipeline register by shifting valid (non-filtered) instructions
> into contiguous slots, reclaiming filtered slots for other completing
> instructions. This increases effective writeback throughput at the cost of
> a per-slot compaction mux. Without compaction, the worst-case effective
> writeback bandwidth is `wbWidth - (number of filtered instructions)`, which
> may be significantly less than `wbWidth` during squash-heavy workloads.

#### 2.4.3 Multi-Cycle Writeback and instToCommit Timing

The `instToCommit()` function
([iew.cc:593-618](file:///home/cp/gem5/src/cpu/o3/iew.cc#L593-L618))
places completed instructions into the writeback pipeline register. It uses two
counters — `wbCycle` (cycle offset) and `wbNumInst` (slot within cycle) — to
find a free write port. If all `wbWidth` slots in the current cycle are
occupied, `wbCycle` is incremented and the instruction is scheduled for a
future writeback pipeline register slot. This means:

- Instructions whose writeback fits within the current cycle's bandwidth are
  processed by `writebackInsts()` in the **same** `tick()` invocation (Phase 4
  calls `executeInsts()` → `instToCommit()`, then `writebackInsts()` reads from
  the same writeback pipeline register wire).
- Instructions that overflow the current cycle's bandwidth are deferred to a
  future cycle, adding writeback latency.

**Writeback arbitration policy:** In gem5, `instToCommit()` assigns writeback
slots in **FIFO order** — the first instruction to call `instToCommit()` gets
the first available slot. There is no age-based (oldest-first) arbitration
among competing writebacks. When multiple long-latency operations complete
simultaneously (e.g., two multi-cycle FU completions or two async load
writebacks in the same cycle), they are placed into the writeback pipeline
register in the order `instToCommit()` is called, which corresponds to the
IQ's issue order (oldest-first within the IQ's age-ordered ready queues) for
synchronous completions, and D-cache response arrival order for async load
writebacks.

> **Writeback arbitration policy for HW (mandatory):** A hardware implementation
> must define an explicit writeback arbitration policy via the
> `WritebackArbitrationPolicy` design parameter (Section 6). **`oldest_first`**
> (age-based, oldest seqNum first) is the **mandatory default** for production
> hardware — it provides bounded worst-case writeback latency proportional to
> the number of in-flight instructions and reduces starvation risk for
> critical-path instructions. **`fifo`** (issue-order, matching gem5 behavior)
> is available as a gem5-compatibility option but is **not recommended for
> production hardware** because it can cause unbounded worst-case writeback
> latency for older instructions when younger instructions continuously
> complete ahead of them. Any policy that can cause indefinite starvation of
> an instruction is unacceptable.

**Pending writeback queue:** When writeback bandwidth is exceeded, excess
instructions occupy future slots in the writeback pipeline register (via the
`wbCycle` offset). In gem5, this is not a separate queue structure — the
`TimeBuffer<IEWStruct>` itself serves as the pending writeback buffer, with
`wbCycle` indexing into future time slots. A hardware implementation may
choose to implement a dedicated pending writeback queue with age-ordered
arbitration instead of the time-buffer-indexed approach, which would provide
more flexible writeback scheduling at the cost of additional comparator
logic.

> **Recommended hardware structure for the pending writeback queue:** The
> `wbCycle`/`wbNumInst` mechanism in gem5 maps to a circular buffer in
> hardware with the following structure:
>
> | Element | Description |
> |---------|-------------|
> | **Storage** | `PendingWBQueueDepth` entries, each `wbWidth × DynInstWidth` wide |
> | **Write pointer** | `wbCycle * wbWidth + wbNumInst` — advanced by `instToCommit()` |
> | **Read pointer** | Advances by `wbWidth` each cycle — `writebackInsts()` reads the head entry |
> | **Full condition** | Write pointer + 1 == Read pointer (mod `PendingWBQueueDepth` × `wbWidth`) |
> | **Empty condition** | Write pointer == Read pointer |
>
> When the queue is full, execute stalls — no new `instToCommit()` calls are
> accepted until `writebackInsts()` drains entries. The read pointer advances
> once per cycle (at Phase 4), consuming up to `wbWidth` entries. The write
> pointer advances per `instToCommit()` call. This structure replaces the
> gem5 `TimeBuffer<IEWStruct>` indexed by `wbCycle`/`wbNumInst` with an
> explicit bounded queue that has clear full/empty semantics.

The `wbNumInst` counter is reset to 0 at three points each cycle (see the
consolidated reference in Section 4.6.1 for all reset locations with code
references). The end-of-`executeInsts()` reset ensures that asynchronous load
writeback events (Section 2.3.7) can correctly place instructions into the
writeback pipeline register outside of Phase 4.

> **`PendingWBQueueDepth` sizing formula:** The pending writeback queue must
> accommodate the worst-case number of instructions that complete execution but
> cannot be written back in the current cycle. The conservative bound is:
>
> ```
> PendingWBQueueDepth ≥ MaxWidth + MaxAsyncWritebacksPerCycle
> ```
>
> Where `MaxWidth` covers the worst case of all issue-width instructions
> completing in the same cycle (synchronous completions from `executeInsts()`
> plus any deferred instructions from prior cycles), and
> `MaxAsyncWritebacksPerCycle` covers asynchronous load writebacks from D-cache
> responses. A simpler but more conservative formula is
> `MaxWidth + wbWidth + 1`, which adds a full cycle's writeback bandwidth as
> margin. For typical parameters (MaxWidth=8, wbWidth=8,
> MaxAsyncWritebacksPerCycle=1), the minimum depth is 9 and the conservative
> depth is 17. The default value of `wbWidth * 2` (Section 6) is sufficient
> when `wbWidth ≥ MaxWidth` and `MaxAsyncWritebacksPerCycle = 1`, but should be
> increased if `MaxWidth > wbWidth` or multiple D-cache response ports are used.

> **`wbCycle` overflow bound:** The `wbCycle` counter indexes into the
> `TimeBuffer<IEWStruct>` to find a free writeback slot. Its maximum value is
> bounded by the TimeBuffer depth parameter. In gem5, the TimeBuffer depth is
> set to `iewToCommitDelay + 1` (default: 2), which limits `wbCycle` to
> values 0–1. If all slots across all TimeBuffer entries are occupied
> (extremely unlikely given `wbWidth` × buffer_depth ≥ typical completion
> rates), `instToCommit()` would loop indefinitely — this is a gem5
> simplification. A hardware implementation should define a bounded pending
> writeback queue (e.g., `PendingWBQueueDepth` entries) and stall execute if
> the queue is full, preventing unbounded `wbCycle` growth. **Hardware must
> assert (raise a fatal error) if `wbCycle` exceeds `PendingWBQueueDepth`**,
> as this indicates a structural hazard that the stall mechanism failed to
> prevent. In gem5, the `TimeBuffer` provides implicit bounds-checking via
> `assert(size() >= 0)` in the wire accessor; hardware requires an explicit
> bound check.

Instructions are marked ready for commit when they are placed into the
writeback pipeline register by `instToCommit()`. The `writebackInsts()` function processes them
by waking dependents and updating the scoreboard; the ROB update via
`wb_rob_update_*` signals marks them as completed in the ROB. Commit sees the
instruction as commit-ready after the ROB update — this occurs in the same
cycle for same-cycle writeback, or in a future cycle for overflow writeback.

**Writeback fanout timing:** A single completing instruction triggers four
simultaneous writes within the writeback phase. The following diagram shows the
phase relationships within a single cycle:

```
Writeback Phase (single cycle):
  ┌─────────────────────────────────────────────────────────────────┐
  │ 1. wakeDependents()  →  iq_wakeup_valid  →  IQ CAM match       │
  │    (sets consumer ready bits in IQ dependency graph)             │
  │                                                                 │
  │ 2. scoreboard->setReg()  →  wb_sb_set_req_valid                 │
  │    (marks physical register as ready; gated by pinnedWrites==0)  │
  │                                                                 │
  │ 3. wb_rob_update_*  →  ROB write port                           │
  │    (writes completion status, results, fault, branch resolution) │
  │                                                                 │
  │ 4. rf_write_*  →  PhysRegFile write port                        │
  │    (writes destination register data)                            │
  └─────────────────────────────────────────────────────────────────┘

Ordering constraint: wakeDependents (1) must complete before
scheduleReadyInsts() in the same tick() so that woken dependents are
visible to the IQ selector. Scoreboard update (2) must also complete
before scheduleReadyInsts() so that newly-ready IQ entries match the
Scoreboard state. ROB update (3) and PhysRegFile write (4) are not on
the critical wakeup-select path.
```

#### 2.4.4 PhysRegFile Read→Compute→Write Timing

The PhysRegFile data path spans three pipeline stages:

```
Cycle N     (Issue):     IQ issues instruction → rf_read_req_valid asserted
                         Source physical registers are read from the RF.
                         (Result available after RF_READ_LATENCY cycles.)

Cycle N+RF  (Execute):   rf_read_data received → inst->execute() called
                         Source operand values consumed, destination computed.
                         instToCommit() places instruction in writeback pipeline register.

Cycle N+RF+1 (Writeback): writebackInsts() → rf_write_req_valid asserted
                         Destination data written to PhysRegFile.
                         Scoreboard updated, dependents woken.
```

**Key timing constraints:**

| Phase | Signal | Latency | Description |
|-------|--------|---------|-------------|
| Read | `rf_read_req_valid` → `rf_read_data` | `RF_READ_LATENCY` cycles | Register file read ports are registered; data available after read latency |
| Compute | `inst->execute()` | Variable (op-specific) | Execution latency is modeled by FU completion event scheduling, not by physical RF read delay |
| Write | `rf_write_req_valid` | Writeback cycle | Destination register written in writeback cycle; data available to next dependent read in the **same cycle** via forwarding/bypass |

**Hazard: write-after-read (WAR) on same-cycle write→read:**

The PhysRegFile must support **write-before-read** bypass: if a writeback
instruction writes to physical register P in the same cycle that a newly
issued instruction reads from P, the read port must return the **newly
written** value (bypass), not the stale value. This is a standard
register file design requirement for out-of-order pipelines.

> **Forwarding/bypass network specification:** The write→read bypass is
> implemented as a forwarding mux on each PhysRegFile read port. When a
> read request for physical register P arrives in the same cycle that a
> writeback writes to P, the read port's output mux selects the writeback
> data instead of the stored value. This requires: (1) a comparator per
> read port that matches the read address against all active write addresses
> in the same cycle, and (2) a priority mux that selects the **most recent**
> write when multiple writebacks target the same register (which should not
> occur per the same-register double-write invariant, but the mux must handle
> it gracefully). The bypass is combinational — it does not add pipeline
> latency. For multi-cycle operations, the bypass is not needed because the
> write occurs in a later cycle than the read (the IQ's `issueToExecuteDelay`
> pipeline register separates them). The bypass is only needed for
> back-to-back dependent instructions where the producer's writeback and the
> consumer's read occur in the same cycle (when `IQ_WAKE_SELECT_CYCLES=1`).

**gem5 modeling:** gem5 models zero-latency PhysRegFile access. Source
operands are read inside `inst->execute()` (via `inst->readIntRegOperand()`,
etc.), which directly accesses the PhysRegFile's flat `RegFile` arrays
([regfile.hh:86-108](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L86-L108)).
This is a combinational model — no read latency is modeled. In hardware,
`RF_READ_LATENCY` typically ranges from 0 (combinational read, common in
synthesized designs) to 1 (registered read, GPU-style). The IU→RF→IEW
critical path is analysis-dependent.

> **Timing impact of `RF_READ_LATENCY = 1`:** When the PhysRegFile has
> registered read ports (`RF_READ_LATENCY = 1`), the Issue→Execute→Writeback
> pipeline adds one cycle between Issue and Execute for the register read:
>
> ```
> RF_READ_LATENCY = 0 (default, combinational read):
>   Cycle N   (Issue):     IQ issues → rf_read_req_valid → rf_read_data (same cycle)
>   Cycle N+1 (Execute):   inst->execute() → instToCommit()
>   Cycle N+2 (Writeback): wakeDependents → scoreboard setReg → rf_write
>
> RF_READ_LATENCY = 1 (registered read):
>   Cycle N   (Issue):     IQ issues → rf_read_req_valid
>   Cycle N+1 (RF Read):  rf_read_data available (registered read latency)
>   Cycle N+2 (Execute):   inst->execute() → instToCommit()
>   Cycle N+3 (Writeback): wakeDependents → scoreboard setReg → rf_write
> ```
>
> With `RF_READ_LATENCY = 1`, the back-to-back dependent issue latency
> increases by 1 cycle: a consumer instruction cannot issue until the cycle
> after the producer's writeback (instead of the same cycle as the producer's
> writeback when `RF_READ_LATENCY = 0`). This directly impacts the
> wakeup-select critical path — the IQ must account for the additional read
> latency when scheduling dependent instructions. The `issueToExecuteDelay`
> parameter should be increased to at least 2 when `RF_READ_LATENCY = 1`
> to accommodate the registered read pipeline stage.

**Write port contention:** The PhysRegFile has `WritebackWidth` write ports
(Section 3.10). If `wbWidth` instructions complete in the same cycle, each
uses one write port. Multi-destination instructions (e.g., ARM vector ops
with `MaxDestRegs > 1`) consume one write port per destination register,
which may exceed the per-cycle write bandwidth. The `instToCommit()` overflow
mechanism (Section 2.4.3) handles this by deferring excess writes to future
cycles.

**Same-register double-write invariant:** No two writeback slots in the same
cycle may target the same physical register. The IEW writeback stage relies on
the IQ select logic to prevent same-destination instructions from being issued
in the same issue group — this is the primary enforcement mechanism. As a
safety net, if two completing instructions nonetheless write to the same
physical register in the same cycle, the writeback stage must defer one write
to the next cycle. See the PhysRegFile block spec Section 3.5 for the full
invariant specification and enforcement strategies.

### 2.5 Branch Mispredict Detection

During Execute, after each non-squashed, non-memory-not-yet-executed instruction,
the IEW checks for misprediction ([iew.cc:1286-1311](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1286-L1311)):

> **Note on parallel mispredict detection paths:** Branch mispredicts can be
> detected at two points in the pipeline: (1) **Decode** — direct branches
> with computable targets can be resolved at decode time (see Decode block spec
> Section 5.4), and (2) **IEW Execute** — all branches (direct and indirect)
> are resolved after execution. Decode-originated squashes reach IEW via the
> backward bus (`bc_iew_squash`), while IEW-originated squashes are written to
> `iew_to_commit` and propagate via Commit. The two paths are independent —
> a Decode-detected mispredict may arrive at IEW in the same cycle that IEW
> detects a different mispredict, in which case the standard squash priority
> rules apply (Section 2.10).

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
     - Write `ic_next_pc[tid] = advancePC(inst->pcState())` — the **redirect target** (correct PC to fetch from), not the mispredicted PC. In gem5, this is implemented as `set(toCommit->pc[tid], inst->pcState())` followed by `inst->staticInst->advancePC(*toCommit->pc[tid])` ([iew.cc:485-486](file:///home/cp/gem5/src/cpu/o3/iew.cc#L485-L486)). The `advancePC()` advances past the branch to the correct fall-through or taken target.
     - Write `ic_branch_taken[tid] = inst->pcState().branching()`
     - Write `ic_mispredict_inst[tid] = inst` (valid because `ic_squash_is_mispredict = 1`)
     - Write `ic_include_squash_inst[tid] = false`
   - Notify `ppMispredict` probe point

**Squash priority and comparison operators:** Two squash-generating paths exist,
each using a different comparison to decide whether to overwrite an existing
pending squash:

| Squash Type | Comparison | Overwrite Condition | `includeSquashInst` | `squashIsMispredict` |
|-------------|-----------|--------------------|--------------------|----------------------|
| Branch mispredict (`squashDueToBranch`) | `inst->seqNum < squashedSeqNum` (strict) | New squash point is **strictly older** | `false` | `1` (mispredict) |
| Memory violation (`squashDueToMemOrder`) | `inst->seqNum <= squashedSeqNum` (non-strict) | New squash point is **older or equal** | `true` | `0` (violation) |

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

> **Mispredict information flow to BPU:** IEW does not send a dedicated
> mispredict signal to the branch predictor. Mispredict information flows
> through the existing squash interface: IEW → `iew_to_commit` → Commit →
> backward bus → BAC → BPU. BAC derives the squash type (corrective vs. simple)
> from `bc_mispredict_inst` and calls the appropriate BPU squash overload.
> See BPredUnit block spec Section 2.5.0 for the complete mispredict
> information flow path and BAC block spec Section 2.2 for the squash type
> derivation logic.

> **`fetchRedirect[tid]` multi-squash behavior:** The `fetchRedirect[tid]`
> flag is explicitly cleared to `false` at the start of `executeInsts()` every
> cycle ([iew.cc:1144](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1144)). This
> means that within a single cycle, only one squash direction can be recorded
> per thread — the first squash (synchronous or async) to set
> `fetchRedirect[tid] = true` wins, and subsequent squashes in the same cycle
> can only override it if they target an older instruction (per the guard
> condition). For the async path specifically: if `checkMisprediction()` fires
> asynchronously (via `LdWritebackEvent`) in a cycle where
> `executeInsts()` has not yet run, the async path sets
> `fetchRedirect[tid] = true`. When `executeInsts()` later runs in the same
> cycle, it first clears `fetchRedirect[tid]` to `false`, then processes
> synchronous mispredicts which may re-set it. The net effect is that the
> synchronous path's result takes precedence if it fires in the same cycle,
> because the clearing at the start of `executeInsts()` resets the flag before
> synchronous checks. However, the async path's `instToCommit()` write is not
> undone — the instruction is still placed in the writeback pipeline register.
> See Section 4.6.5 for the full squash-async-writeback priority analysis.
>
> **HW implementation note on async-synchronous priority:** The synchronous
> squash priority over async writeback is enforced by the phase ordering
> within `IEW::tick()` — async events fire before Phase 4, but
> `executeInsts()` resets `fetchRedirect[tid]` at its start, effectively
> giving synchronous checks a clean slate. No explicit arbitration logic
> beyond the guard condition and the phase-ordered clear is needed in
> hardware. The guard condition (`!fetchRedirect[tid] || !toCommit->squash[tid]
> || toCommit->squashedSeqNum[tid] > inst->seqNum`) handles the case where
> the synchronous path has already set the flag, allowing only older
> squashes to override.

**Two call sites — synchronous vs. asynchronous:**

`checkMisprediction()` is invoked from two distinct paths, creating a
load-vs-non-load asymmetry in mispredict detection timing:

| Call Site | Timing | Path | Trigger |
|-----------|--------|------|---------|
| `executeInsts()` via `checkMisprediction(inst)` | Synchronous (Phase 4) | Non-memory branch mispredicts | After `inst->execute()` in the execute loop ([iew.cc:1288](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1288)) |
| `LSQUnit::writeback()` via `iewStage->checkMisprediction(inst)` | **Asynchronous** (any cycle) | Load-value-dependent branch mispredicts | After D-cache response arrives, `LdWritebackEvent` fires, `writeback()` calls `checkMisprediction()` ([lsq_unit.cc:1148](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1148)) |

**Hardware implications of async path:**

1. **The async path fires outside of `IEW::tick()` Phase 4.** The
   `LdWritebackEvent` is scheduled by `recvTimingResp()` when the D-cache
   response arrives, which can be in any cycle. This means `checkMisprediction()`
   can write squash signals to `iew_to_commit` at any time, not just during the
   scheduled Phase 4 window.

2. **Race condition with synchronous squashes:** The async path uses the same
   `fetchRedirect[tid]` guard and `toCommit` wire as the synchronous path. If
   a synchronous branch mispredict has already been written to `toCommit` in
   the same cycle, the async path's `checkMisprediction()` guard
   (`!fetchRedirect[tid] || !toCommit->squash[tid] || toCommit->squashedSeqNum[tid] > inst->seqNum`)
   prevents overwriting it unless the load is older.

3. **`wbNumInst` reset:** The `wbNumInst` counter is reset to 0 at three
   points each cycle (see the consolidated reference in Section 4.6.1).
   The end-of-`executeInsts()` reset specifically ensures async load writebacks
   can use `instToCommit()` to place instructions into the writeback pipeline
   register without conflicting with Phase 4 writeback slot allocation.

4. **Activity wakeup:** The async path calls `iewStage->activityThisCycle()`
   to ensure the CPU ticks if the IEW stage is currently idle, preventing
   deadlock where a load writeback would go unprocessed because the CPU is
   descheduled.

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
     - Write `ic_mispredict_inst[tid]` = don't-care (because `ic_squash_is_mispredict = 0`)
     - Write `ic_include_squash_inst[tid] = true` (must include the violator)

**Squash discrimination:** `ic_squash_is_mispredict = 1` signals a branch
mispredict; `ic_squash_is_mispredict = 0` signals a memory ordering violation.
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
See Section 2.5 for the canonical squash priority ordering table.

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
the writeback loop. See LSQ block spec Section 2.6 for the complete store
writeback state machine and TSO enforcement.

> **`LsqWritebackEvent` vs. `LdWritebackEvent`:** The store writeback path
> uses a distinct `LsqWritebackEvent` (or `WritebackEvent` in the LSQ code)
> that fires when a store conditional fails or when a store writeback D-cache
> response arrives. This is different from the `LdWritebackEvent` used for
> async load writeback (Section 2.3.7). The key asymmetry: load writeback is
> triggered by D-cache response to a load request, while store writeback is
> triggered by the commit-driven `writebackStores()` loop (Phase 5) and by
> store conditional failure events. See LSQ block spec Section 2.6 for the
> complete `LsqWritebackEvent` lifecycle.

**Store writeback timing diagram:**

```
Cycle N:     commitStores(doneSeqNum, tid)
             → SQ entries marked committed (canWB = true was set at execute)
             → updateLSQNextCycle = true

Cycle N+1:   writebackStores() [Phase 5, uses leftover bandwidth]
             → For each committed store with canWB=true and !storeInFlight:
                ├── lsq_writeback_req asserted
                ├── Store packet sent to D-cache port
                └── storeInFlight = true (TSO: only one store in flight)

Cycle N+1+D: D-cache response (recvTimingResp)
             → storeInFlight = false
             → Next committed store eligible for writeback in next cycle
```

**Store writeback signals (Section 3.3.8):**

| Signal | Description |
|--------|-------------|
| `lsq_writeback_req` | Writeback request to LSQ |
| `lsq_writeback_req_to_dcache` | Store packet to D-cache port |
| `lsq_writeback_addr` | Store address |
| `lsq_writeback_data` | Store data |
| `lsq_writeback_size` | Store size |

> **Store writeback bandwidth:** In gem5, `writebackStores()` iterates until
> all committed stores are written back or D-cache blocks — the bandwidth is
> effectively unbounded. A hardware implementation needs a fixed per-cycle
> store writeback bandwidth limit (`StoreWritebackWidth`), which should be
> added to the design parameters (Section 6). When the store writeback queue
> exceeds `StoreWritebackWidth` entries, excess stores wait for the next cycle.
> Under TSO, the practical bandwidth is 1 store per cycle (due to the
> `storeInFlight` constraint), so `StoreWritebackWidth = 1` is the minimum.

### 2.8 Memory Replay/Retry Paths

Five distinct paths handle memory instruction failures. Four routes resolve
within the IQ; the fifth (deferred translation) involves the page table walker.

| Path | gem5 Method | Condition | Effect |
|------|-------------|-----------|--------|
| **Reschedule** | `rescheduleMemInst()` | Partial store-to-load forwarding; strictly-ordered load not at commit head | Mark for later re-issue, NOT immediately rescheduled |
| **Replay** | `replayMemInst()` | Blocking store completes; strictly-ordered load cleared at commit | Move all rescheduled instructions onto ready list |
| **Retry** | `retryMemInst()` | D-cache NAK, cache NOT blocked | Push onto retry list for next cycle |
| **Block** | `blockMemInst()` | D-cache NAK, cache IS blocked | Blocked until `cacheUnblocked()` |
| **Defer (translation)** | `deferMemInst()` | `isTranslationDelayed() && fault == NoFault` — hardware page table walk in progress | Hold in IQ until translation completes; re-issues via `iq_deferred_mem_valid` |

#### 2.8.1 Interaction with the Execute Loop

Memory replay/retry paths interact with `executeInsts()` and the IQ scheduling
loop as follows:

**Reschedule → Replay protocol (two-phase):**

1. **Phase 1 — Reschedule:** When `executeInsts()` encounters a load that
   requires partial store-to-load forwarding or is a strictly-ordered load not
   at the commit head, `rescheduleMemInst()` is called. The IQ marks the
   instruction as "rescheduled" — it is NOT placed on the IQ ready list.
   On the next cycle, `scheduleReadyInsts()` will skip it.

2. **Phase 2 — Replay:** When the blocking condition clears (a blocking store
   completes, or a strictly-ordered load is cleared at commit by
   `replayMemInst(load)` at [iew.cc:1506](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1506)),
   **all** previously rescheduled instructions are moved onto the IQ ready list.
   They become eligible for selection in the next `scheduleReadyInsts()` call.

**Retry path:**

- When D-cache returns a NAK (retry) for a cache that is NOT currently
  blocked, `retryMemInst()` pushes the instruction onto the IQ's retry list.
- In the next cycle, `scheduleReadyInsts()` picks it up from the retry list
  and re-issues it to execute. The instruction re-enters `executeInsts()` via
  the `iq_to_exec` pipeline register.

**Block → CacheUnblocked path:**

- When D-cache returns a NAK for a cache that IS currently blocked (the
  `blocked` flag is already set), `blockMemInst()` blocks the instruction
  indefinitely. The IQ tracks it as "blocked."
- When `cacheUnblocked()` is called (D-cache retry callback), the IQ moves
  the blocked instruction to its ready list. It appears on the
  `iq_blocked_mem_valid` signal and is scheduled in the next cycle.

**Defer (translation) path:**

- When `isTranslationDelayed()` is true and `fault == NoFault`, it means a
  hardware page table walk is in progress. `deferMemInst()` holds the
  instruction in the IQ without execution.
- Once the translation completes (page walker fills the TLB), the instruction
  becomes "deferred-ready" and appears on `iq_deferred_mem_valid`. It is
  re-inserted into `executeInsts()` at the same point in the loop where it
  was deferred — this direct re-entry (bypassing `scheduleReadyInsts()`)
  is necessary because the instruction was already issued and selected by
  the IQ; it only needs to re-execute, not re-enter the wakeup-select-issue
  pipeline. Re-entering via `scheduleReadyInsts()` would require the
  instruction to be re-inserted into the IQ's ready queues and re-selected,
  adding unnecessary latency and consuming issue bandwidth.

**Execute loop impact:**

All memory replay/retry paths except the deferred translation path flow
through `scheduleReadyInsts()` (Phase 4). The IQ's ready queues
(age-ordered, per op-class) merge rescheduled, replayed, retried, and
blocked instructions alongside newly-woken instructions. There is no
priority distinction — the age-ordered arbiter selects the oldest ready
instructions regardless of how they became ready.

**Store writeback retry:**

Stores in the writeback path have their own retry mechanism. When a store
writeback packet receives a NAK (`recvTimingResp` with retry),
`writebackBlockedStore()` is called. On `recvRetry()` → `cacheUnblocked()`,
the stored packet is retried. If the retry succeeds (`isSent()`),
`storePostSend()` advances the `storeWBIt` iterator. This path is
independent of the IQ-based replay/retry paths above — it operates within
the LSQ's store writeback loop (Phase 5). See
[lsq_unit.cc:802-809](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L802-L809)
and [lsq_unit.cc:1297-1303](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1297-L1303).

#### 2.8.2 Memory Replay Path — Signal Mapping

| Replay Path | gem5 Method | Triggering Signal (IEW→IQ/MDU) | Re-activation Signal (IQ→IEW or MDU→IQ) | Re-entry Point |
|-------------|-------------|-------------------------------|------------------------------------------|----------------|
| **Reschedule** | `rescheduleMemInst()` | `mdu_reschedule_req` (IQ→MemDepUnit) | `mdu_replay_req` (IQ→MemDepUnit, triggered by commit or store completion) | IQ ready list via `scheduleReadyInsts()` |
| **Replay** | `replayMemInst()` | `mdu_replay_req` (IQ→MemDepUnit) | All rescheduled instructions moved to ready list | IQ ready list via `scheduleReadyInsts()` |
| **Retry** | `retryMemInst()` | None (IQ-internal: push onto retry list) | IQ retry list → ready list next cycle | IQ ready list via `scheduleReadyInsts()` |
| **Block** | `blockMemInst()` | None (IQ-internal: mark as blocked) | `iq_blocked_mem_valid` / `iq_blocked_mem_inst` (IQ→IEW, when cache unblocks) | IQ ready list via `scheduleReadyInsts()` |
| **Defer** | `deferMemInst()` | None (IQ-internal: hold for translation) | `iq_deferred_mem_valid` / `iq_deferred_mem_inst` (IQ→IEW, when translation completes) | Re-inserted into `executeInsts()` at deferral point |

> **Key distinction:** Reschedule and Replay operate through the MemDepUnit
> interface (`mdu_*` signals) and are driven by store-completion or commit
> events. Retry and Block are IQ-internal mechanisms driven by D-cache NAK
> responses. Defer is driven by the page table walker completing a translation.
> All five paths eventually converge on the IQ's age-ordered ready list and
re-enter execution via `scheduleReadyInsts()` (except Defer, which re-enters
`executeInsts()` directly). See IQ block spec Section 2.5 for the IQ-internal
ready list management and dependency tracking.

#### 2.8.3 Memory Replay State Diagram

The following state diagram shows the transitions between memory instruction
states within the IQ. All states are IQ-internal; the IEW observes state
transitions only through the signals listed in Section 2.8.2.

```
                        ┌─────────────────────────────────────────────┐
                        │                                             │
                        v                                             │
                  ┌───────────┐                                      │
                  │  Ready    │◄─────────────────────────────────────┤
                  │ (eligible │                                      │
                  │  for      │◄─────┐              ┌──────────┐    │
                  │  select)  │      │              │ Blocked  │    │
                  └─────┬─────┘      │              │(cache    │    │
                        │            │              │ blocked) │    │
                   issue &          │              └────┬─────┘    │
                   execute          │  cacheUnblocked() │          │
                        │            │     (from D-cache │          │
                        v            │      retry cb)   │          │
                  ┌───────────┐      │                   │          │
            ┌────►│ Executing │      │                   │          │
            │     │ (in       │      │                   │          │
            │     │  execute- │      │                   │          │
            │     │  Insts()) │      │                   │          │
            │     └─────┬─────┘      │                   │          │
            │           │            │                   │          │
            │     ┌─────┴────────────┴───────────────────┘          │
            │     │      Failure paths from executeInsts()          │
            │     │                                                 │
            │     ├── Partial forwarding / strictly-ordered load    │
            │     │   not at commit head                            │
            │     │         │                                       │
            │     │         v                                       │
            │     │   ┌────────────┐   store completes /           │
            │     │   │Rescheduled │───strictly-ordered load───────┘
            │     │   │ (waiting   │   cleared at commit
            │     │   │  for      │        │            (replayMemInst)
            │     │   │  replay)  │◄───────┘
            │     │   └────────────┘
            │     │
            │     ├── D-cache NAK, cache NOT blocked
            │     │         │
            │     │         v
            │     │   ┌────────────┐
            │     │   │ Retry      │───next cycle───► Ready
            │     │   │ (pending   │   (scheduleReadyInsts)
            │     │   │  re-issue) │
            │     │   └────────────┘
            │     │
            │     ├── D-cache NAK, cache IS blocked
            │     │         │
            │     │         v
            │     │   ┌────────────┐   cacheUnblocked()───► Ready
            │     │   │ Blocked    │   (iq_blocked_mem_valid)
            │     │   │ (waiting   │
            │     │   │  for cache)│
            │     │   └────────────┘
            │     │
            │     └── Translation delayed (page walk in progress)
            │               │
            │               v
            │         ┌────────────┐   translation complete──► Ready
            │         │ Deferred   │   (iq_deferred_mem_valid)
            │         │ (waiting   │       │
            │         │  for TLB)  │◄──────┘
            │         └────────────┘  (re-enters executeInsts()
            │                          at deferral point, NOT via
            │                          scheduleReadyInsts)
            │
            └── Success: load data received / store addr computed
                  │
                  v
            ┌───────────┐
            │ Completed │──► writebackInsts() ──► Ready (woken dependents)
            │ (executed)│
            └───────────┘
```

**State transition summary:**

| From State | To State | Trigger | Re-entry Mechanism |
|-----------|----------|---------|-------------------|
| Ready | Executing | IQ selects and issues instruction | `scheduleReadyInsts()` → `iq_to_exec` |
| Executing | Completed | Successful execution (ALU/CTRL) or load D-cache response | `instToCommit()` → `writebackInsts()` |
| Executing | Rescheduled | Partial forwarding or strictly-ordered load not at commit head | `rescheduleMemInst()` — waits for `replayMemInst()` |
| Executing | Retry | D-cache NAK, cache not blocked | `retryMemInst()` — re-enters Ready next cycle |
| Executing | Blocked | D-cache NAK, cache is blocked | `blockMemInst()` — waits for `cacheUnblocked()` |
| Executing | Deferred | `isTranslationDelayed() && fault == NoFault` | `deferMemInst()` — waits for TLB fill |
| Rescheduled | Ready | `replayMemInst()` called (store completes or commit clears strictly-ordered load) | `scheduleReadyInsts()` |
| Retry | Ready | Next cycle (automatic) | `scheduleReadyInsts()` |
| Blocked | Ready | `cacheUnblocked()` (D-cache retry callback) | `scheduleReadyInsts()` via `iq_blocked_mem_valid` |
| Deferred | Ready | Translation completes (TLB fill) | Re-enters `executeInsts()` directly via `iq_deferred_mem_valid` |
| Completed | (terminal) | Instruction processed by writeback | Dependents woken via `wakeDependents()` |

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

> **Scheduling timing:** `scheduleNonSpec()` is called in Phase 5 of
> `IEW::tick()` ([iew.cc:1510-1511](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1510-L1511)),
> after `commitStores()`/`commitLoads()`. The instruction becomes eligible for
> `scheduleReadyInsts()` in the **next** cycle — it is not issued in the same
> cycle that `bc_non_spec_seqnum` arrives. This is because `scheduleReadyInsts()`
> runs in Phase 4 (before the Phase 5 commit-driven updates), so the
> newly-scheduled non-speculative instruction will be picked up by the IQ's
> ready list in the following cycle's `scheduleReadyInsts()` call.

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

> **Squash priority canonical reference:** The overall priority ordering for
> simultaneous squashes in the same cycle is defined in Section 2.5 (Branch
> Mispredict Detection). Memory ordering violation (highest, `<=` comparison)
> takes precedence over branch mispredict (`<` comparison) at the same seqNum.
> This priority is applied in both `squashDueToBranch()` and
> `squashDueToMemOrder()` at [iew.cc:496-519](file:///home/cp/gem5/src/cpu/o3/iew.cc#L496-L519).

#### 2.10.1 Squash Fan-Out Timing

When a squash is triggered (either IEW-originated via `squashDueToBranch()` /
`squashDueToMemOrder()`, or Commit-originated via `bc_iew_squash[tid]`), the
squash signal fans out to multiple structures within the same cycle. The
following diagram shows the complete fan-out and its timing:

```
Squash Source                    Fan-Out Targets                     Timing
─────────────                    ──────────────                      ──────

IEW-originated squash:
  squashDueToBranch() ──┐
  squashDueToMemOrder()─┤
                        │    ┌─► iew_to_commit (ic_squash) ──► Commit  [1 cycle registered]
                        ├───┤
                        │    └─► (Commit re-drives on backward bus ──► BAC/Fetch)  [+1 cycle]
                        │
                        │    ┌─► instQueue.squash(tid) ──► IQ invalidate   [combinational]
                        │    │                              └─► FUPool eager-free  [combinational, via IQ]
                        │    │
Commit-originated squash:│    ├─► ldstQueue.squash(doneSeqNum, tid) ──► LSQ invalidate  [combinational]
  bc_iew_squash[tid] ───┤    │
                        │    ├─► skidBuffer[tid] clear ──► drain + count  [combinational]
                        │    │
                        │    ├─► emptyRenameInsts(tid) ──► drain Rename inputs  [combinational]
                        │    │
                        │    └─► toRename->iewUnblock[tid] = true ──► Rename  [combinational]
                        │         (if dispatch was Blocked/Unblocking)

Ongoing robSquashing phase:
  bc_iew_rob_squashing[tid] ──► dispatchStatus = Squashing  [combinational]
                                emptyRenameInsts(tid) each cycle  [combinational]
                                (Execute/Writeback NOT gated — squashed insts
                                 handled individually via isSquashed() checks)
```

**Key timing observations:**

| Fan-Out Target | Latency from Squash Detection | Signal Path |
|---------------|-------------------------------|-------------|
| IQ invalidation | Same cycle (combinational) | `instQueue.squash(tid)` ([iew.cc:443](file:///home/cp/gem5/src/cpu/o3/iew.cc#L443)) |
| FUPool eager-free | Same cycle (combinational, via IQ) | `instQueue.squash()` internally frees busy FUs for squashed thread |
| LSQ invalidation | Same cycle (combinational) | `ldstQueue.squash(doneSeqNum, tid)` ([iew.cc:446](file:///home/cp/gem5/src/cpu/o3/iew.cc#L446)) |
| Skid buffer clear | Same cycle (combinational) | `skidBuffer[tid]` drain loop ([iew.cc:455-467](file:///home/cp/gem5/src/cpu/o3/iew.cc#L455-L467)) |
| Rename drain | Same cycle (combinational) | `emptyRenameInsts(tid)` ([iew.cc:469](file:///home/cp/gem5/src/cpu/o3/iew.cc#L469)) |
| Rename unblock | Same cycle (combinational) | `toRename->iewUnblock[tid]` ([iew.cc:732](file:///home/cp/gem5/src/cpu/o3/iew.cc#L732)) |
| Commit (IEW-originated) | 1 cycle (registered) | `iew_to_commit` (`ic_squash`) |
| BAC/Fetch (IEW-originated) | 2 cycles (two-hop registered) | IEW→Commit→BAC; reducible to 1 cycle with combinational backward bus |

> **FUPool squash fan-out detail:** The IQ's `squash(tid)` method
> ([inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc))
> iterates over all IQ entries for the squashed thread and marks them invalid.
> For any entry that had an FU allocated (busy FU with a pending
> `FUCompletion` event), the IQ cancels the completion event and frees the FU.
> This is the eager-free squash policy described in Section 3.7. The FUPool
> does not receive a separate squash signal from IEW — all FU cleanup is
> mediated through the IQ.

### 2.11 SerializeAfter Handling (`bc_serialize_after_active`)

The `bc_serialize_after_active[tid]` signal is a hardware deviation from gem5's
`SerializeBefore` conversion approach. It is produced by Commit and consumed by
the IQ, routed through the backward bus that passes through the IEW block.

**Signal semantics:**

| Property | Value |
|----------|-------|
| **Producer** | Commit (asserted when a `SerializeAfter` instruction is at the ROB head but not yet committed) |
| **Consumer** | IQ (gates younger instruction scheduling) |
| **Assertion** | Combinational in the cycle when the `SerializeAfter` instruction first becomes the ROB head |
| **Deassertion** | In the same cycle that the `SerializeAfter` instruction commits |
| **Routing** | Via backward bus through IEW (Commit → IEW → IQ) |

> **IEW is a transparent pass-through for `bc_serialize_after_active`:** IEW
> does not consume this signal — it has no IEW-internal state affected by it.
> The signal is routed from Commit to IQ via the backward bus wiring that
> passes through the IEW block. No IEW-internal registration, buffering, or
> arbitration is required. A hardware implementation should wire this signal
> directly from the backward bus input to the IQ's `bc_serialize_after_active`
> input.

**IQ gating mechanism:**

When `bc_serialize_after_active[tid]` is asserted, the IQ holds all younger
instructions (those with `seqNum > SerializeAfter_inst.seqNum`) in a
not-ready state — they are not eligible for scheduling by
`scheduleReadyInsts()`, even if their source operands are ready. This
effectively serializes the pipeline: no instruction younger than the
serializing instruction may issue until the serializing instruction commits
and the signal is deasserted.

**Dispatch interaction:** Dispatch is NOT directly gated by
`bc_serialize_after_active`. Younger instructions may still be dispatched
into the IQ (subject to normal stall conditions), but they will not be
scheduled for issue until the signal deasserts. This is distinct from gem5's
approach where Rename converts `SerializeAfter` into `SerializeBefore` on the
next instruction at [rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465),
which prevents dispatch entirely.

**Comparison with gem5:**

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Mechanism | Rename marks next instruction as `SerializeBefore` via `serializeAfter()` | Commit asserts `bc_serialize_after_active` signal; IQ holds younger instructions |
| Dispatch gating | Yes (via `SerializeBefore` → `SerializeStall` at Rename) | No (younger instructions enter IQ but are held not-ready) |
| Edge case: empty inst_list | `serializeOnNextInst[tid]` flag at Rename | Signal remains asserted until commit, naturally handles the gap |
| Recovery | Rename clears `serializeOnNextInst` on next instruction | Signal deasserts on commit; IQ immediately releases held instructions |

> **Known timing window:** There is a gap between when a `SerializeAfter`
> instruction reaches the ROB head (triggering `bc_serialize_after_active`)
> and when the IQ actually gates younger instructions. Instructions issued
> during this gap may execute out of serial order. In gem5, this gap is closed
> by Rename's `serializeOnNextInst` flag, which prevents dispatch of the next
> instruction immediately. A hardware implementation may choose to detect
> `SerializeAfter` at dispatch time (in Rename or IEW) to close this window,
> at the cost of earlier pipeline stalling.
>
> **Severity assessment:** For ISAs with strict serialization semantics
> (e.g., ARM ISB/DSB, RISC-V FENCE), this timing window may be a
> correctness concern — the ISA may require that no younger instruction
> executes until the serializing instruction commits. For ISAs where
> serialization is primarily a performance hint (e.g., x86 SFENCE/LFENCE
> with weaker ordering), the window is a performance concern but not a
> correctness violation. A hardware implementation targeting strict
> serialization ISAs should close this window by detecting `SerializeAfter`
> at dispatch time and stalling dispatch until the signal deasserts.

See top-level spec Section 2.5 for the HW implementation note on `SerializeAfter`,
Commit block spec Section 7.2 for signal production details, and IQ block spec
Section 3.3 for signal consumption details.

### 2.12 Interrupt and TLB Invalidation Handling

**Interrupt handling:** Interrupts are handled by Commit's `propagateInterrupt()`
([commit.cc:722-743](file:///home/cp/gem5/src/cpu/o3/commit.cc#L722-L743)).
When an interrupt is pending, Commit sets `interruptPending = true` on the
backward bus to IEW. This signal is forwarded to Fetch, which stalls until it
sees a non-privileged-mode PC. IEW does not directly gate dispatch or execute
on `interruptPending` — the pipeline continues processing in-flight instructions.
The interrupt takes effect when Fetch stops supplying new instructions and the
pipeline drains to Commit, where the interrupt is serviced.

> **`interruptPending` pass-through:** `interruptPending` is produced by Commit
> and consumed by Fetch; IEW is not a consumer and does not need to forward it.
> The signal travels on the backward control bus independently of IEW logic.
> IEW neither gates on it nor modifies it.

**TLB shootdown / ASID invalidation:** The gem5 O3 model does not have an
explicit TLB shootdown mechanism in the IEW stage. TLB invalidation events
are handled by the DTLB and page table walker. In-flight memory instructions
that encounter a stale TLB entry will fault and be deferred via the translation
delay path (Section 2.8). The page table walker refills the TLB, and the
deferred instruction is re-issued via `iq_deferred_mem_valid`. A hardware
implementation that supports TLB shootdown or ASID invalidation must ensure
that: (1) in-flight D-cache requests using stale translations are either
cancelled or their responses are discarded, and (2) the LSQ re-drives
translation for any affected loads/stores after the TLB is updated.

---

## 3. Interfaces

### 3.1 Forward Interface: Rename → IEW (`rename_to_iew`)

Read via `fromRename` wire at time buffer offset `-renameToIEWDelay`.

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `ri_valid[MaxWidth]` | MaxWidth | Registered (arrives `renameToIEWDelay` cycles after Rename output) | Per-instruction valid signals |
| `ri_insts[MaxWidth]` | DynInstWidth each | Registered | Renamed instructions (with physical regs resolved) |
| `ri_size` | log2(MaxWidth+1) | Registered | Number of valid instructions this cycle. **Optional** — derivable as `popcount(ri_valid[])`. Retained for interface consistency with the top-level spec (Section 3.1.5); a hardware implementation may derive this from the valid bit vector instead of carrying it as a separate signal, analogous to `iq_insert_size` (Section 3.5). |

> **`ri_insts` DynInstWidth decomposition:** The `ri_insts` bundle carries
> 14 sub-fields per instruction, including `ri_inst_seqnum`, `ri_inst_tid`,
> `ri_inst_pc`, `ri_inst_phys_dest_reg[MaxDestRegs]`,
> `ri_inst_phys_src_reg[MaxSrcRegs]`, `ri_inst_src_ready[MaxSrcRegs]`,
> `ri_inst_is_nop`, and others. See top-level spec Section 3.4.3 for the
> complete per-field breakdown. A hardware implementation should prune this
> bundle to only the fields consumed by IEW dispatch routing logic.

> **gem5:** `TimeBuffer<RenameStruct>` accessed via `renameQueue->getWire(-renameToIEWDelay)`.
> The `ri_` prefix matches the top-level spec Section 3.1.5 naming
> convention (`ri_valid` / `ri_insts` / `ri_size`).

> **Dead code note:** The `fromIEW` TimeBuffer wire is allocated in the Decode
> block but never read — the `iewToDecodeDelay` parameter should be omitted
> from hardware interface definitions. See Decode block spec Section 7.1.

> **`sortInsts()` precondition:** The `sortInsts()` function
> ([iew.cc:781-791](file:///home/cp/gem5/src/cpu/o3/iew.cc#L781-L791))
> demultiplexes `fromRename` inputs into per-thread `insts[tid]` queues. A
> debug-only assertion at [iew.cc:784-787](file:///home/cp/gem5/src/cpu/o3/iew.cc#L784-L787)
> requires that all `insts[tid]` queues are empty at the start of the cycle.
> This precondition is guaranteed by the dispatch logic: every cycle, either
> `dispatchInsts(tid)` consumes all entries from `insts[tid]`, or
> `emptyRenameInsts(tid)` drains them (during squash). A hardware
> implementation must ensure that no per-thread instruction queue retains
> entries across cycle boundaries — any leftover instructions from a previous
> cycle indicate a dispatch stall or squash handling bug.

### 3.2 Forward Interface: IQ → Execute (`iq_to_exec`)

Registered pipeline stage — instructions written in cycle N are available to
Execute in cycle N+1 (or after `issueToExecuteDelay` cycles).

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `ie_valid[MaxWidth]` | MaxWidth | Registered (arrives `issueToExecuteDelay` cycles after issue) | Per-instruction valid signals |
| `ie_insts[MaxWidth]` | DynInstWidth | Registered | Issued instructions ready for execution |
| `ie_size` | log2(MaxWidth+1) | Registered | Number of issued instructions |

> **`ie_insts` DynInstWidth decomposition:** The `ie_insts` bundle carries
> 12 sub-fields per instruction, including `iqis_seqnum`, `iqis_tid`,
> `iqis_op_class`, `iqis_fu_idx`, `iqis_phys_src_reg[MaxSrcRegs]`,
> `iqis_phys_dest_reg[MaxDestRegs]`, `iqis_is_mem_ref`, `iqis_is_load`,
> `iqis_is_store`, `iqis_static_opcode`, and others. See top-level spec
> Section 3.4.9 for the complete per-field breakdown.

> **gem5:** `TimeBuffer<IssueStruct> issueToExecQueue` with `backComSize` and
> `forwardComSize` parameters.

> **`issueToExecuteDelay > 1` pipeline register:** With the default value of
> 1, `iq_to_exec` is a single-entry pipeline register — instructions written
> in cycle N are available to Execute in cycle N+1. If `issueToExecuteDelay`
> is increased (e.g., for timing relaxation), `iq_to_exec` becomes a
> multi-entry shift register with `issueToExecuteDelay` entries. Instructions
> issued in cycle N emerge at Execute in cycle N + `issueToExecuteDelay`. The
> IQ must account for this additional latency when scheduling back-to-back
> dependent instructions — the `FUCompletion` event scheduling already
> incorporates `issueToExecuteDelay` into its timing calculation.
>
> **Pipeline register timing for `issueToExecuteDelay > 1`:**
>
> ```
> issueToExecuteDelay = 1 (default):
>   Cycle N:   IQ issues inst → writes to issueToExecQueue[0]
>   Cycle N+1: Execute reads from fromIssue (= issueToExecQueue[-1])
>
> issueToExecuteDelay = 2:
>   Cycle N:   IQ issues inst → writes to issueToExecQueue[0]
>   Cycle N+1: inst in issueToExecQueue[1] (shifted by advance)
>   Cycle N+2: Execute reads from fromIssue (= issueToExecQueue[-2])
>
> issueToExecuteDelay = 3:
>   Cycle N:   IQ issues inst → writes to issueToExecQueue[0]
>   Cycle N+1: inst in issueToExecQueue[1]
>   Cycle N+2: inst in issueToExecQueue[2]
>   Cycle N+3: Execute reads from fromIssue (= issueToExecQueue[-3])
> ```
>
> The `fromIssue` wire reads at offset `-issueToExecuteDelay`
> ([iew.cc:110-111](file:///home/cp/gem5/src/cpu/o3/iew.cc#L110-L111)),
> so increasing the delay adds pipeline register stages between IQ output and
> Execute input. Each additional stage adds 1 cycle of issue-to-execute
> latency but decouples IQ scheduling from Execute timing, relaxing the
> critical path.

### 3.3 Forward Interface: IEW → Commit (`iew_to_commit`)

Carries **only squash and redirect signals** (instruction bundle removed — see Section 2.4).

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `ic_squash[MaxThreads]` | MaxThreads | Registered (arrives `iewToCommitDelay` after IEW output) | Squash request flag |
| `ic_squash_is_mispredict[MaxThreads]` | MaxThreads | Registered | Squash type: 1 = branch mispredict, 0 = memory violation. Required hardware encoding replacing the null-pointer convention on `ic_mispredict_inst`. |
| `ic_mispredict_inst[MaxThreads]` | BranchInfoWidth | Registered | Instruction that mispredicted (valid only when `ic_squash_is_mispredict = 1`; don't-care when 0) |

> **`ic_mispredict_inst` encoding:** `BranchInfoWidth` is a narrower bundle
> than full `DynInstWidth`, carrying only the fields needed for squash
> discrimination and redirect: `seqnum`, `tid`, `pc`, `branchType`,
> `predictedTarget`, and `branchTaken`. See top-level spec Section 3.4.5 for
> the complete per-field breakdown. For hardware, the null-pointer convention
> (`ic_mispredict_inst == null` for memory violation) must be replaced with an
> explicit `ic_squash_is_mispredict[MaxThreads]` 1-bit flag (1 = branch
> mispredict, 0 = memory violation). This is the **required** hardware
> encoding — it eliminates null-detection logic, makes the squash type
> unambiguous on the interface, and avoids the need for a special all-zeros
> bit pattern. The `ic_mispredict_inst` signal is valid only when
> `ic_squash_is_mispredict = 1`; when `ic_squash_is_mispredict = 0`, the
> `ic_mispredict_inst` fields are don't-care.
>
> **Top-level spec consistency note [RESOLVED]:** The top-level spec Section 3.1.7
> previously did not include `ic_squash_is_mispredict` and used the
> null-pointer convention on `ic_mispredict_inst`. Both issues have been resolved:
> `ic_squash_is_mispredict` and the updated `ic_mispredict_inst` semantics are
> now included in the top-level spec Section 3.1.7.

> **`ic_next_pc` per-squash-type semantics:**
>
> | Squash Type | `ic_next_pc` Value | Derivation |
> |-------------|-------------------|------------|
> | Branch mispredict | `advancePC(inst->pcState())` — redirect target (correct PC) | `set(toCommit->pc[tid], inst->pcState())` + `advancePC()` at [iew.cc:485-486](file:///home/cp/gem5/src/cpu/o3/iew.cc#L485-L486) |
> | Memory violation | `inst->pcState()` of violator (no advancePC) | `set(toCommit->pc[tid], inst->pcState())` at [iew.cc:512](file:///home/cp/gem5/src/cpu/o3/iew.cc#L512) |
| `ic_next_pc[MaxThreads]` | PCStateWidth | Registered | **Redirect target** — the correct PC to fetch from after the branch. For branch mispredicts: set to `inst->pcState()` (the mispredicted branch's resolved PC state) with `advancePC()` applied, yielding the fall-through or taken target. For memory violations: set to `inst->pcState()` of the violator (no advancePC). This is **not** the mispredicted PC — it is the PC that Fetch should redirect to. See Section 2.5 for the generation logic. |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | Registered | Squash all younger than this seqNum. For branch mispredict: the mispredicted branch's seqNum. For memory violation: the violator load's seqNum (sourced from `lsq_store_violator_seqnum`, Section 3.8). |
| `ic_include_squash_inst[MaxThreads]` | MaxThreads | Registered | Include the squash-causing instruction (true for memory violations, false for branch mispredicts) |
| `ic_branch_taken[MaxThreads]` | MaxThreads | Registered | Actual branch direction (valid only when `ic_squash_is_mispredict = 1`) |

> **gem5:** TimeBuffer<IEWStruct> with `iewToCommitDelay = 1`.
> Fields `branchMispredict` and `mispredPC` in `IEWStruct` are dead code —
> omitted from this spec.
>
> **Cross-references for squash signal flow:** The squash signals defined here
> are described from three perspectives: (1) this section defines the
> interface signals and their encoding; (2) Section 2.10.1 describes the
> complete squash fan-out timing from IEW to all targets; (3) Section 4.4
> describes the end-to-end squash latency from IEW to Fetch redirect.

### 3.4 Backward Control Bus Signals (IEW section)

Produced by IEW (self-generated) or by Commit (consumed by IEW and Rename).
Signal source is indicated in the "gem5 Origin" column.

| Signal | Width | Timing | Description | gem5 Origin |
|--------|-------|--------|-------------|-------------|
| `bc_iew_block[MaxThreads]` | MaxThreads | Combinational (self-generated within IEW) | Block IEW dispatch (self-generated by IEW when internal resources are full). **Preferred HW name:** `iew_block` — this is a dedicated IEW→Rename point-to-point wire, not a shared backward bus signal (see naming note below). | `TimeStruct.iewBlock` |
| `bc_iew_unblock[MaxThreads]` | MaxThreads | Combinational (self-generated within IEW) | Unblock IEW dispatch (self-generated by IEW when resources free up). **Preferred HW name:** `iew_unblock` — same rationale as `iew_block`. | `TimeStruct.iewUnblock` |
| `bc_iew_squash[MaxThreads]` | MaxThreads | Registered (arrives `commitToIEWDelay` cycles after Commit output) | Squash signal for IEW (from Commit) | `CommitComm.squash` |
| `bc_iew_rob_squashing[MaxThreads]` | MaxThreads | Registered (held high for multiple cycles) | ROB is in squash mode — forces dispatch into `Squashing` state (suppresses new dispatch, drains Rename inputs via `emptyRenameInsts()`). Does NOT gate execute/writeback (Phase 4) in gem5 — squashed instructions are handled individually via `inst->isSquashed()` checks. Set by Commit when ROB squash is in progress; deasserted when squash walk completes. **Note:** Only Rename and IEW consume `robSquashing` — Fetch and Decode do not (despite the gem5 comment `*F, D, R, I` at comm.hh:208). See Decode block spec Section 4.4. | `CommitComm.robSquashing` |
| `bc_iew_has_stores_to_wb[MaxThreads]` | MaxThreads | Combinational (dedicated wire) | LSQ has stores pending writeback (dedicated IEW→Commit wire, not bus-routed). **Preferred HW name:** `iew_has_stores_to_wb` — see naming note below. | `IEW::hasStoresToWB()` cross-stage call |
| `bc_non_spec_seqnum[MaxThreads]` | SeqNumWidth | Registered (arrives `commitToIEWDelay` cycles after Commit output) | Non-speculative instruction scheduling trigger | `CommitComm.nonSpecSeqNum` |
| `bc_strictly_ordered_load[MaxThreads]` | StrictOrderedLoadWidth | Registered | Strictly ordered load to replay | `CommitComm.strictlyOrderedLoad` |
| `bc_strictly_ordered[MaxThreads]` | MaxThreads | Registered | Strictly ordered flag | `CommitComm.strictlyOrdered` |
| `bc_iq_count[MaxThreads]` | log2(IQSize+1) | Combinational | IQ occupancy count (for Fetch/SMT policy). Sourced from `instQueue.getCount(tid)` ([iew.cc:1517](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1517)). Consumed by Fetch's `IQCount` SMT policy — see Fetch block spec Section 2.10. | `IewComm.iqCount` |
| `bc_ldstq_count[MaxThreads]` | log2(LSQSize+1) | Combinational | LSQ occupancy count (for Fetch/SMT policy). **Signal origin:** `ldstQueue.getCount(tid)` ([iew.cc:1518](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1518)) — the LSQ's internal occupancy counter, written into `IewComm` for Fetch consumption. Although this signal appears on the IEW→Fetch output, the data source is the LSQ, not IEW-internal state. Consumed by Fetch's `LSQCount` SMT policy — see Fetch block spec Section 2.10. | `IewComm.ldstqCount` |
| `bc_iq_dispatched[MaxThreads]` | log2(MaxWidth+1) | Combinational | Number of instructions dispatched this cycle (for Rename's `instsInProgress` tracking — see [rename.cc:469](file:///home/cp/gem5/src/cpu/o3/rename.cc#L469)) | `IewComm.dispatched` |
| `bc_dispatched_to_lq[MaxThreads]` | log2(MaxWidth+1) | Combinational | Number of loads dispatched to LQ this cycle (for Rename's `loadsInProgress` tracking — see [rename.cc:470](file:///home/cp/gem5/src/cpu/o3/rename.cc#L470)) | `IewComm.dispatchedToLQ` |
| `bc_dispatched_to_sq[MaxThreads]` | log2(MaxWidth+1) | Combinational | Number of stores dispatched to SQ this cycle (for Rename's `storesInProgress` tracking — see [rename.cc:471](file:///home/cp/gem5/src/cpu/o3/rename.cc#L471)) | `IewComm.dispatchedToSQ` |
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) | Combinational | Available IQ entries (for Rename's structural hazard check) | `IewComm.freeIQEntries` |
| `bc_free_lq_entries[MaxThreads]` | log2(LQSize+1) | Combinational | Available LQ entries (for Rename's structural hazard check) | `IewComm.freeLQEntries` |
| `bc_free_sq_entries[MaxThreads]` | log2(SQSize+1) | Combinational | Available SQ entries (for Rename's structural hazard check) | `IewComm.freeSQEntries` |
| `bc_used_iq[MaxThreads]` | MaxThreads | Combinational | IQ was used this cycle (Rename should re-read free entries) | `IewComm.usedIQ` |
| `bc_used_lsq[MaxThreads]` | MaxThreads | Combinational | LSQ was used this cycle (Rename should re-read free entries) | `IewComm.usedLSQ` |
| `bc_serialize_after_active[MaxThreads]` | MaxThreads | Combinational (Commit → IQ, routed via backward bus) | A `SerializeAfter` instruction is in-flight but not yet committed. IQ must hold younger instructions in not-ready state until deasserted. Produced by Commit, consumed by IQ. See Section 2.11 for the gating mechanism and top-level spec Section 2.5 for the HW implementation note on `SerializeAfter`. | Commit (new signal, no gem5 equivalent — gem5 handles this via `SerializeBefore` conversion at [rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465)) |

> **HW Design Note on `bc_iew_block`/`bc_iew_unblock` routing:** In gem5,
> these signals are self-generated by IEW and written to the backward bus
> (`TimeBuffer<TimeStruct>`) via the `toRename` wire at offset 0
> ([iew.cc:527-531](file:///home/cp/gem5/src/cpu/o3/iew.cc#L527-L531),
> [iew.cc:548-553](file:///home/cp/gem5/src/cpu/o3/iew.cc#L548-L553)).
> They are point-to-point signals (IEW→Rename only) that do not need to
> traverse the full backward bus depth. A hardware implementation should use
> **dedicated direct wires** from IEW to Rename rather than routing through
> the shared backward bus, since: (1) these signals are combinational
> (same-cycle) and must reach Rename without pipeline delay; (2) they carry
> no information useful to other stages on the backward bus; (3) dedicated
> wires avoid bus contention and simplify timing closure. Note that Fetch
> does NOT consume these signals for stall control — Fetch only reads
> IEW-originated signals for SMT fetch policy arbitration (`bc_iq_count`,
> `bc_ldstq_count`). See Fetch block spec Section 3.6.

> **HW Design Note on `bc_iew_has_stores_to_wb`:** In gem5, this is a
> cross-stage pointer call `iewStage->hasStoresToWB(tid)`, not a TimeBuffer
> signal. In hardware, this must be a dedicated IEW→Commit wire since it is a
> real-time status signal needed for cycle-by-cycle commit decisions. The `bc_`
> prefix is retained for naming consistency with other backward bus signals,
> but this signal is **not routed through the shared backward bus** — it is a
> point-to-point dedicated wire from IEW to Commit. The preferred name
> `iew_has_stores_to_wb` (without the `bc_` prefix) is used in the Commit
> block spec and the top-level spec; the two names refer to the same signal.
> **Naming resolution:** A hardware implementation should adopt
> `iew_has_stores_to_wb` consistently across all specs and interface
> definitions, dropping the `bc_` prefix for signals that are dedicated
> point-to-point wires rather than shared backward bus signals. This applies
> to `iew_has_stores_to_wb`, `bc_iew_block`, and `bc_iew_unblock` — all
> three are dedicated wires that do not traverse the shared backward bus.

### 3.5 IEW → IQ Interface (insert / commit / wake)

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `iq_insert_valid[MaxWidth]` | MaxWidth | Dispatch cycle | Per-slot insert valid. Up to `MaxWidth` instructions may be inserted per cycle. |
| `iq_insert_inst[MaxWidth]` | DynInstWidth each | Dispatch cycle | Per-slot instruction to insert |
| `iq_insert_qualifier[MaxWidth]` | 2 each | Dispatch cycle | Per-slot insert type: `00` = normal, `01` = non-speculative, `10` = barrier |
| `iq_insert_size` | log2(MaxWidth+1) | Dispatch cycle | Number of valid insert slots this cycle |
| `iq_wakeup_valid[MaxWidth]` | MaxWidth | Writeback cycle | Per-slot wakeup valid. Up to `MaxWidth` producers may complete per cycle. |
| `iq_wakeup_inst[MaxWidth]` | DynInstWidth each | Writeback cycle | Per-slot completed (producer) instruction |
| `iq_commit_seqnum` | SeqNumWidth | Commit cycle (delayed by `commitToIEWDelay`) | Commit all instructions up to this seqNum |
| `iq_commit_thread` | ThreadIdWidth | Commit cycle (delayed by `commitToIEWDelay`) | Thread to commit for |
| `iq_non_spec_seqnum` | SeqNumWidth | Commit cycle | Non-speculative scheduling trigger (from backward bus) |
| `iq_non_spec_thread` | ThreadIdWidth | Commit cycle | Thread for non-speculative scheduling |

> **`iq_insert_inst` DynInstWidth decomposition:** The `iq_insert_inst` bundle
> carries 12 sub-fields per instruction, including `iqii_seqnum`, `iqii_tid`,
> `iqii_op_class`, `iqii_num_srcs`, `iqii_num_dests`,
> `iqii_phys_src_reg[MaxSrcRegs]`, `iqii_phys_dest_reg[MaxDestRegs]`,
> `iqii_src_ready[MaxSrcRegs]`, `iqii_is_mem_ref`, `iqii_is_load`,
> `iqii_is_store`, `iqii_pc`. See top-level spec Section 3.4.7 for the
> complete per-field breakdown.
>
> **`iq_wakeup_inst` DynInstWidth decomposition:** The `iq_wakeup_inst` bundle
> carries 4 sub-fields per instruction: `iqwu_seqnum`, `iqwu_tid`,
> `iqwu_num_dests`, `iqwu_phys_dest_reg[MaxDestRegs]`. See top-level spec
> Section 3.4.8 for the complete per-field breakdown.

### 3.6 IQ → IEW Interface (response / issue / status)

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `iq_insert_full` | 1 | Dispatch cycle (combinational) | IQ is full (insertion rejected) |
| `iq_insert_ack[MaxWidth]` | MaxWidth | Dispatch cycle (combinational) | Per-slot insertion acknowledged (1 bit per slot). In gem5, IQ insertion methods (`insert()`, `insertNonSpec()`, `insertBarrier()`) do not return an explicit acknowledgment — success is implied by the `!isFull()` pre-check. In hardware, this signal provides per-slot confirmation that the insertion was accepted, enabling the dispatch logic to track which instructions were successfully inserted vs. deferred due to structural hazards. |
| `iq_issue_valid[MaxWidth]` | MaxWidth | Issue cycle | Per-slot issue valid |
| `iq_issue_insts[MaxWidth]` | DynInstWidth each | Issue cycle | Per-slot issued instructions |
| `iq_issue_size` | log2(MaxWidth+1) | Issue cycle | Number of issued instructions |
| `iq_wake_count` | log2(IQSize+1) | Writeback cycle | Total number of dependents woken across all completing producers |
| `iq_free_entries` | log2(IQSize+1) | Every cycle (combinational) | Available IQ entries |
| `iq_has_ready` | 1 | Every cycle (combinational) | Has at least one ready instruction |
| `iq_deferred_mem_valid` | 1 | Issue cycle | Deferred memory instruction ready (translation completed) |
| `iq_deferred_mem_inst` | DynInstWidth | Issue cycle | Deferred mem instruction |
| `iq_blocked_mem_valid` | 1 | Issue cycle | Blocked memory instruction ready (cache unblocked) |
| `iq_blocked_mem_inst` | DynInstWidth | Issue cycle | Blocked mem instruction |

### 3.7 IQ → FUPool Interface

| Signal | Width | Timing | Direction | Description |
|--------|-------|--------|-----------|-------------|
| `fu_alloc_req_valid` | 1 | Issue cycle (combinational) | IQ→FUPool | Request functional unit |
| `fu_alloc_op_class` | OpClassWidth | Issue cycle (combinational) | IQ→FUPool | Operation class needed |
| `fu_alloc_inst_seqnum` | SeqNumWidth | Issue cycle (combinational) | IQ→FUPool | Sequence number of the requesting instruction. Stored in the FUPool's per-FU `completionSeqNum` register at allocation time for later completion signaling. |
| `fu_free_req_valid` | 1 | Writeback/completion cycle | IQ→FUPool | Free a functional unit |
| `fu_free_fu_idx` | FUIdxWidth | Writeback/completion cycle | IQ→FUPool | FU index to free |
| `fu_squash_valid` | 1 | Squash cycle (combinational) | IQ→FUPool | Pipeline squash — cancel in-flight FU operations and free all busy FUs. Derived from backward bus `bc_iew_squash[tid]`. |
| `fu_squash_seqnum` | SeqNumWidth | Squash cycle (combinational) | IQ→FUPool | Squash all instructions younger than this sequence number. The FUPool compares against `completionSeqNum[fu_idx]` for each active FU. |
| `fu_alloc_resp_valid` | 1 | Issue cycle (combinational) | FUPool→IQ | Allocation result valid |
| `fu_alloc_fu_idx` | FUIdxWidth | Issue cycle (combinational) | FUPool→IQ | Allocated FU index |
| `fu_alloc_no_capable` | 1 | Issue cycle (combinational) | FUPool→IQ | No FU provides this capability |
| `fu_alloc_busy` | 1 | Issue cycle (combinational) | FUPool→IQ | All capable FUs are busy |
| `fu_op_latency` | LatencyWidth | Issue cycle (combinational) | FUPool→IQ | Operation latency for allocated FU |
| `fu_alloc_fu_pipelined` | 1 | Issue cycle (combinational) | FUPool→IQ | Per-FU pipelined flag |
| `fu_complete_valid` | 1 | Completion cycle (registered, `FUCompletion` event) | FUPool→IQ | FU operation completed |
| `fu_complete_fu_idx` | FUIdxWidth | Completion cycle | FUPool→IQ | Index of completed FU |
| `fu_complete_inst_seqnum` | SeqNumWidth | Completion cycle | FUPool→IQ | Sequence number of completed instruction |
| `fu_complete_free_fu` | 1 | Completion cycle | FUPool→IQ | Indicative: 1 = per-FU non-pipelined (FUPool frees on completion), 0 = per-FU pipelined (already freed at issue) |

> **Note on `fu_alloc_no_need` removal:** The `NoNeedFU` condition (`opClass == No_OpClass`) is checked by the IQ **before** sending an allocation request to the FUPool. The IQ skips the `fu_alloc_req_valid` assertion entirely for instructions with `opClass == No_OpClass` ([inst_queue.cc:919](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L919)). The `fu_alloc_no_need` signal has been removed from the FUPool→IQ interface. See FUPool block spec Sections 2.6 and 3.2, and IQ block spec Section 3.3.
>
> **Note on `fu_free_next_cycle` removal:** The `fu_free_next_cycle` signal has been removed from the IQ→FUPool interface. In gem5, this signal was functionally constant (`1`) because all `fu_free_req_valid` requests are processed at end-of-cycle via `processFreeUnits()` — there is no scenario where a free request is deferred to the next cycle. Pipelined FUs are freed at issue time (via the per-FU `fu_alloc_fu_pipelined` flag), and non-pipelined FUs are freed at completion time (via `fu_complete_free_fu`). See FUPool block spec Sections 2.6 and 3.2, and top-level spec Section 3.3.7.

> **Note on FUPool squash signals:** The `fu_squash_valid` and `fu_squash_seqnum` signals implement an **eager-free** squash policy: when asserted, all in-flight FU operations for instructions younger than `fu_squash_seqnum` are cancelled immediately, completion counters are cleared, and busy flags are released. This differs from gem5's lazy-free behavior where squashed `FUCompletion` events still fire and FUs are freed lazily. The `fu_squash_valid` signal is derived from the backward bus `bc_iew_squash[tid]` — it is asserted combinationally when Commit signals a squash. See FUPool block spec Sections 3.4 and 7.8, and top-level spec Section 3.3.7 for the complete signal definition.

### 3.8 IEW/Dispatch → LSQ Interface

#### 3.8.1 IEW → LSQ (insert / execute / commit)

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `lsq_insert_load_valid` | 1 | Dispatch cycle | Insert load into LQ |
| `lsq_insert_load_inst` | DynInstWidth | Dispatch cycle | Load instruction |
| `lsq_insert_store_valid` | 1 | Dispatch cycle | Insert store into SQ |
| `lsq_insert_store_inst` | DynInstWidth | Dispatch cycle | Store instruction |
| `lsq_insert_is_atomic` | 1 | Dispatch cycle | Atomic (non-spec store) |
| `lsq_insert_is_store_cond` | 1 | Dispatch cycle | Store conditional (non-spec store) |
| `lsq_execute_req_valid` | 1 | Execute cycle | Request load/store execution |
| `lsq_execute_is_load` | 1 | Execute cycle | 1=Load, 0=Store |
| `lsq_execute_inst` | DynInstWidth | Execute cycle | Instruction to execute |
| `lsq_commit_load_seqnum` | SeqNumWidth | Commit cycle (delayed by `commitToIEWDelay`) | Commit loads up to this seqNum |
| `lsq_commit_store_seqnum` | SeqNumWidth | Commit cycle (delayed by `commitToIEWDelay`) | Commit stores up to this seqNum |
| `lsq_writeback_req` | 1 | Writeback cycle (≥1 cycle after commit) | Request store writeback to D-cache |

> **Store writeback bandwidth enforcement:** The `StoreWritebackWidth`
> design parameter (Section 6) limits the number of stores written back to
> D-cache per cycle. When more stores are ready than `StoreWritebackWidth`,
> excess stores wait for the next cycle. Under TSO, `storeInFlight` constrains
> this to 1 store per cycle regardless. The LSQ block spec Section 2.6
> defines the store writeback state machine that enforces this bandwidth limit.
> A `lsq_writeback_credit` signal (credit-based flow control from the D-cache
> side) may be added if the D-cache has limited store ports; see LSQ block
> spec Section 3.3 for the complete signal definition.

> **`lsq_insert_load_inst` / `lsq_insert_store_inst` DynInstWidth decomposition:**
> These bundles carry 9 sub-fields per instruction, including `lsqii_seqnum`,
> `lsqii_tid`, `lsqii_pc`, `lsqii_is_load`, `lsqii_eff_addr`,
> `lsqii_mem_size`, `lsqii_mem_req_flags`, `lsqii_mem_data`,
> `lsqii_is_atomic`. See top-level spec Section 3.4.11 for the complete
> per-field breakdown.
>
> **`lsq_execute_inst` DynInstWidth decomposition:** This bundle carries
> 10 sub-fields per instruction, including `lsqei_seqnum`, `lsqei_tid`,
> `lsqei_is_load`, `lsqei_eff_addr`, `lsqei_mem_size`, `lsqei_lq_idx`,
> `lsqei_sq_idx`, `lsqei_is_atomic`. See top-level spec Section 3.4.12 for
> the complete per-field breakdown.

#### 3.8.2 LSQ → IEW (response / status / violation)

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `lsq_insert_full` | 1 | Dispatch cycle (combinational) | LSQ full (insertion rejected) |
| `lsq_insert_ack` | 1 | Dispatch cycle (combinational) | Insertion acknowledged. In gem5, LSQ insertion methods (`insertLoad()`, `insertStore()`) do not return an explicit acknowledgment — success is implied by the `!lqFull()`/`!sqFull()` pre-check. In hardware, this signal confirms the insertion was accepted, enabling the dispatch logic to track successful LSQ insertions for atomic IQ+LSQ dispatch (Section 2.1). |
| `lsq_execute_resp_valid` | 1 | Loads: `DCACHE_HIT_CYCLES` after req; Stores: same-cycle; Forwarding: same-cycle | Execute result valid |
| `lsq_execute_resp_is_load` | 1 | Matches `lsq_execute_resp_valid` | Response is for load (1) or store (0) |
| `lsq_execute_fault` | FaultWidth | Matches `lsq_execute_resp_valid` | Fault from memory access |
| `lsq_execute_result` | DataWidth | Matches `lsq_execute_resp_valid` | Load result data (loads and AMOs only) |
| `lsq_free_lq_entries` | log2(LQSize+1) | Every cycle (combinational) | Available LQ entries |
| `lsq_free_sq_entries` | log2(SQSize+1) | Every cycle (combinational) | Available SQ entries |
| `lsq_store_violation` | 1 | Execute cycle (one-shot) | Memory ordering violation detected |
| `lsq_store_violator_seqnum` | SeqNumWidth | Valid when `lsq_store_violation = 1` | Sequence number of the violating load instruction. Calling `getMemDepViolator()` clears the violation flag, so this signal is valid for exactly one cycle per violation event. |
| `lsq_forwarding_data` | DataWidth | Matches `lsq_execute_resp_valid` (combinational for SQ hit) | Store-to-load forwarded data |
| `lsq_forwarding_valid` | 1 | Matches `lsq_execute_resp_valid` (combinational for SQ hit) | Forwarding data is valid |

> **Execute response timing:** For loads, `lsq_execute_resp_valid` is asserted
> `DCACHE_HIT_CYCLES` cycles after the request (registered, via D-cache
> `recvTimingResp`). The full async writeback path is described in
> Section 2.3.7. For stores, the response is combinational (same cycle —
> stores only compute effective address). Store-to-load forwarding (SQ hit) is
> also combinational.

#### 3.8.3 LSQ → D-Cache / DTLB Interface Signals (cross-reference)

The following signals are internal to the LSQ block and connect the LSQ to
the D-cache and DTLB subsystems. They are listed here for cross-reference but
are defined in the LSQ and top-level specs.

**LSQ → D-Cache:**

| Signal | Width | Defined In | Description |
|--------|-------|-----------|-------------|
| `dcache_req_valid` | 1 | LSQ Block Spec §3.3 | D-cache request valid |
| `dcache_req_addr` | AddrWidth | LSQ Block Spec §3.3 | Physical memory address |
| `dcache_req_is_load` | 1 | LSQ Block Spec §3.3 | 1=Load, 0=Store |
| `dcache_req_data` | DataWidth | LSQ Block Spec §3.3 | Store data |
| `dcache_req_size` | SizeWidth | LSQ Block Spec §3.3 | Access size |
| `dcache_resp_valid` | 1 | LSQ Block Spec §3.3 | Response valid |
| `dcache_resp_data` | DataWidth | LSQ Block Spec §3.3 | Load data |
| `dcache_resp_fault` | FaultWidth | LSQ Block Spec §3.3 | Fault encountered |

**LSQ → DTLB:**

| Signal | Width | Defined In | Description |
|--------|-------|-----------|-------------|
| `dtlb_req_valid` | 1 | LSQ Block Spec §3.4 | Translation request |
| `dtlb_req_vaddr` | AddrWidth | LSQ Block Spec §3.4 | Virtual address |
| `dtlb_resp_valid` | 1 | LSQ Block Spec §3.4 | Translation complete |
| `dtlb_resp_paddr` | AddrWidth | LSQ Block Spec §3.4 | Physical address |

**IQ → MemDepUnit (violation notification):**

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `mdu_violation_valid` | 1 | Execute cycle (one-shot, same cycle as `lsq_store_violation`) | Memory ordering violation for StoreSet predictor training. IEW asserts this via `instQueue.violation(inst, violator)` at [iew.cc:1334](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1334). It is independent of the squash path — the MemDepUnit updates its prediction tables without affecting pipeline state. |
| `mdu_violation_store_inst` | DynInstWidth | Matches `mdu_violation_valid` | Store that caused the violation |
| `mdu_violation_load_inst` | DynInstWidth | Matches `mdu_violation_valid` | Load that was violated |

> **Violation notification dual path:** When a memory ordering violation is
> detected, IEW takes two simultaneous actions:
> 1. **Squash path**: `lsq_store_violation` triggers `squashDueToMemOrder()`
>    (see Section 2.6), writing squash signals to `iew_to_commit`.
> 2. **Predictor training path**: `mdu_violation_valid` forwards the
>    {store, violating-load} pair to the MemDepUnit's StoreSet predictor via
>    `instQueue.violation(inst, violator)`. This is a combinational side-channel
>    that does not affect pipeline state — the MemDepUnit uses it to avoid
>    future violations by delaying the load.

### 3.9 IEW/Writeback → Scoreboard Interface

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `wb_sb_set_req_valid` | `wbWidth × MaxDestRegs` | Writeback cycle (combinational) | Mark register as ready. Assert per-instruction per-destination when all writeback preconditions are met AND `pinnedWritesToComplete == 0`. The pinned-writes counter is internal to the IEW writeback logic — the Scoreboard does not receive it. See Section 2.4 for the gating flow. |
| `wb_sb_set_phys_reg` | `wbWidth × MaxDestRegs × PhysRegIdWidth` | Writeback cycle (combinational) | Physical register to set ready |

> **Width note — scalar vs. vectorized Scoreboard interface:** The IEW block
> spec previously defined `wb_sb_set_req_valid` as width 1 (scalar, per-slot
> semantics) and `wb_sb_set_phys_reg` as width `PhysRegIdWidth`. These have
> been updated to **vectorized** widths (`wbWidth × MaxDestRegs` and
> `wbWidth × MaxDestRegs × PhysRegIdWidth`) to match the Scoreboard block
> spec §3.7 and the physical interface where all destination registers of
> all writeback instructions are presented simultaneously. The scalar
> convention described per-slot semantics; the vectorized convention
> represents the full physical bundle.

> **Design decision — pinned-writes tracking approach:** The pinned-writes
> counter is tracked **IEW-internally** (approach (a)) — the check
> `pinnedWritesToComplete == 0` is performed before asserting
> `wb_sb_set_req_valid`, matching gem5 C++ behavior at
> [iew.cc:1416](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1416). This is the
> **required** approach per the Scoreboard block spec §3.7, which states:
> "The Scoreboard only receives the gated `wb_sb_set_req_valid` signal —
> the pinned-writes counter is not part of the Scoreboard interface."
> Approach (b) (passing `wb_sb_set_pinned_writes_remaining` to the
> Scoreboard for internal tracking) is **not recommended** — it adds
> per-register counter state to the Scoreboard, increasing area and
> complexity. Both block specs must use approach (a) consistently. The
> `wb_sb_set_pinned_writes_remaining` signal has been **removed** from this
> interface; hardware implementations that previously referenced it should
> use approach (a) instead.

> **Note on gem5 behavior:** In gem5, the pinned-write counter is
> decremented in `wakeDependents()`
> ([inst_queue.cc:1127](file:///home/cpu/gem5/src/cpu/o3/inst_queue.cc#L1127)),
> which is called by the IQ/IEW — not by the Scoreboard. Keeping the counter
> in the IEW writeback logic avoids the need for the Scoreboard to maintain
> per-register pinned-write state and simplifies the Scoreboard to a simple
> ready/busy bit array.

**Scoreboard write port arbitration priority** (Section 3.3.10):
1. **Rename squash recovery `setReg`** (highest) — restores correct architectural state
2. **Rename `unsetReg`** — marks destination register as busy at allocation
3. **Writeback `setReg`** (this interface) — marks register ready after execution

When squash recovery and writeback attempt to write the same entry in the same
cycle, squash recovery must take priority — a concurrent writeback from a
squashed instruction would be stale and incorrect. See the Scoreboard block spec
Section 2.5 for the full arbitration pseudocode.

### 3.10 Execute → PhysRegFile Interface

> **Port-width note:** The PhysRegFile block spec defines read and write ports
> on a **per-source-operand** basis: `rf_read_req_valid[MaxWidth × MaxSrcRegs]`
> and `rf_write_req_valid[WritebackWidth]`. The IEW→PhysRegFile interface below
> shows the consolidated logical interface seen from the IEW side; within the
> PhysRegFile, each source operand of each issuing instruction uses one read
> port, and each completing instruction uses one write port. See
> [PhysRegFile_Block_Spec.md](file:///home/cp/gem5/src/cpu/pyo3/docs/PhysRegFile_Block_Spec.md)
> Section 3 for the full per-operand decomposition.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rf_read_req_valid[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × 1 | Exec→RF | Execute cycle (registered via `iq_to_exec`) | Read request per source operand |
| `rf_read_phys_reg[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × PhysRegIdWidth | Exec→RF | Execute cycle | Physical register to read per source operand |
| `rf_read_reg_class[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × RegClassWidth | Exec→RF | Execute cycle | Register class per source operand (e.g., IntReg, FloatReg, VecReg). Used by the PhysRegFile to dispatch the read to the correct sub-file's read port, enabling class-level port banking. See top-level spec Section 3.3.11 and PhysRegFile block spec Section 3 for the per-operand decomposition. |
| `rf_read_ready` | 1 | RF→Exec | Combinational | Read port ready (backpressure). When deasserted, the Execute stage must stall register read requests. See top-level spec Section 3.3.11. |
| `rf_read_data[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × DataWidth | RF→Exec | `RF_READ_LATENCY` cycles after request | Register data values |
| `rf_write_req_valid[WritebackWidth]` | WritebackWidth × 1 | WB→RF | Writeback cycle | Per-writeback-slot write request valid |
| `rf_write_phys_reg[WritebackWidth]` | WritebackWidth × PhysRegIdWidth | WB→RF | Writeback cycle | Destination physical register per slot |
| `rf_write_data[WritebackWidth]` | WritebackWidth × DataWidth | WB→RF | Writeback cycle | Data to write per slot |
| `rf_write_reg_class[WritebackWidth]` | WritebackWidth × RegClassWidth | WB→RF | Writeback cycle | Register class per slot (e.g., IntReg, FloatReg, VecReg). Used by the PhysRegFile to dispatch the write to the correct sub-file — the physical register file is partitioned into class-specific sub-files (integer, floating-point, vector), each with independent write ports. The `rf_write_reg_class` field routes each write to the appropriate sub-file's write port, enabling class-level port banking. Without this field, the PhysRegFile would need a unified cross-bar from all writeback slots to all sub-files. See PhysRegFile block spec Section 3.5 for the sub-file partitioning and port arbitration details. |

> **PhysRegFile read port bandwidth requirements for `inst->execute()`
> decomposition:** The `rf_read_req_valid[MaxWidth × MaxSrcRegs]` array
> represents the total logical read port demand. For full parallel execution of
> `MaxWidth` instructions, each with up to `MaxSrcRegs` source operands, the
> PhysRegFile must support `MaxWidth × MaxSrcRegs` simultaneous reads. For
> typical parameters (MaxWidth=8, MaxSrcRegs=3), this is 24 read ports — far
> exceeding what a monolithic SRAM can provide. Hardware implementations must
> reduce port count through: (1) **register class banking** — partition the
> PhysRegFile into class-specific sub-files (integer, floating-point, vector),
> each with independent read ports, using `rf_read_reg_class` to route requests;
> (2) **issue-width throttling** — limit the number of instructions that read
> from the same sub-file per cycle; (3) **time-multiplexed reads** — when
> `RF_READ_LATENCY > 0`, read ports can be shared across cycles. A recommended
> read port allocation for a 4-wide machine: 8 integer read ports (4
> instructions × 2 typical int src regs), 4 FP read ports (2 FP instructions ×
> 2 typical FP src regs), and 4 vector read ports. The `rf_read_ready`
> backpressure signal must be asserted when all read ports for a given register
> class are occupied, stalling the corresponding issue slots.

> **Register file port banking:** The `rf_read_req_valid[MaxWidth × MaxSrcRegs]`
> array represents logical requests that must be arbitrated by the register
> file's physical port structure (typically 2–4 read ports per bank).
> The `rf_write_reg_class` signal routes each write to the correct sub-file,
> enabling independent write port sizing per sub-file. A recommended write
> port allocation is `WritebackWidth` ports distributed across sub-files
> based on instruction mix: e.g., for a 4-wide machine with 70% integer,
> 20% FP, 10% vector, allocate 3 integer write ports, 1 FP write port,
> and 1 shared FP/vector write port. The PhysRegFile block spec Section 3.5
> provides the full sub-file partitioning and port arbitration details.

> **Wide register multi-beat signals:** The top-level spec Section 3.3.11
> defines additional signals for wide register (vector, predicate, matrix)
> support: `rf_write_wide_*` (Writeback → PhysRegFile) and `rf_read_wide_*`
> (PhysRegFile → Execute). These signals are used when
> `WIDE_REGISTER_MODE = MULTI_BEAT`, carrying wide register data over
> multiple beats on the `DataWidth` bus. The PhysRegFile block spec
> Sections 2.3, 3.4, and 3.5 define the multi-beat protocol, and Section 7
> defines the `WIDE_REGISTER_MODE`/`WideBeats` parameters. A hardware
> implementation supporting wide registers must include these signals; they
> are omitted from the table above for brevity since scalar-only
> implementations do not require them.

### 3.11 WB → ROB Interface

Up to `MaxWidth` completions per cycle (Section 3.3.22).

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `wb_rob_update_valid[MaxWidth]` | MaxWidth | Writeback cycle | Per-instruction valid signals |
| `wb_rob_update_seqnum[MaxWidth]` | SeqNumWidth | Writeback cycle | ROB entry to update (sequence number) |
| `wb_rob_update_dest_reg[MaxWidth][MaxDestRegs]` | PhysRegIdWidth | Writeback cycle | Destination physical register indices |
| `wb_rob_update_result[MaxWidth][MaxDestRegs]` | RegDataWidth | Writeback cycle | Execution result data |
| `wb_rob_update_fault[MaxWidth]` | FaultWidth | Writeback cycle | Fault encountered (0 = no fault) |
| `wb_rob_update_set_completed[MaxWidth]` | 1 | Writeback cycle | Mark execution-complete (`setExecuted()`) |
| `wb_rob_update_set_can_commit[MaxWidth]` | 1 | Writeback cycle | Mark commit-ready (`setCanCommit()`). **Writeback-phase only** — this signal updates the ROB when an instruction completes execution. For dispatch-time `setCanCommit()` (non-speculative instructions and NOPs), use the Rename→ROB `rob_insert_set_can_commit` signal instead (see Section 2.1 and top-level spec Section 3.3.4). |
| `wb_rob_update_branch_taken[MaxWidth]` | 1 | Writeback cycle | Actual branch direction (resolved at execute) |
| `wb_rob_update_branch_mispredict[MaxWidth]` | 1 | Writeback cycle | Branch mispredict detected |
| `wb_rob_update_effective_addr[MaxWidth]` | AddrWidth | Writeback cycle | Effective address for load/store |
| `wb_rob_update_misc_reg_val[MaxWidth][MaxMiscRegs]` | DataWidth × MaxMiscRegs | Writeback cycle | Misc register destination values (gem5: `inst->destMiscRegVal[i]`). Written to ROB entry `dest_misc_reg_val[]` for commit-time `updateMiscRegs()` ([commit.cc:1025](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1025)). Most instructions have 0 or 1 misc dest regs; see ROB block spec Section 8 for the sparse SRAM storage recommendation. |
| `wb_rob_update_misc_reg_idx[MaxWidth][MaxMiscRegs]` | RegIdWidth | Writeback cycle | Misc register destination indices (gem5: `inst->destMiscRegIdx[i]`). Identifies which misc register each value corresponds to. Used by Commit to dispatch `updateMiscRegs()` to the correct CSR. **Top-level spec consistency note [RESOLVED]:** The top-level spec Section 3.3.22 previously did not include this signal; it has since been added. Both specs are now consistent. |
| `wb_rob_update_size` | log2(MaxWidth+1) | Writeback cycle | Number of valid updates this cycle. **Optional** — derivable from `popcount(wb_rob_update_valid[])`, consistent with `ri_size` and `ie_size`. Retained for interface consistency; a hardware implementation may derive this from the valid bit vector instead. |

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
    │                                    For HW, consider replacing this
    │                                    gate with !robSquashing to save
    │                                    energy during squash — see
    │                                    Section 5.2 for details.]
    ├── executeInsts()                      [Process FU completions, branch
    │                                       mispredict, memory violations;
    │                                       fills writeback pipeline register
    │                                       for writeback]
    ├── writebackInsts()                    [Read writeback pipeline register:
    │                                       wake dependents, set Scoreboard]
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
| `issueToExecuteDelay` | Parameter (default: 1) | Pipeline register delay Issue→Execute (`iq_to_exec`). Default 1 cycle from [BaseO3CPU.py:116](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L116). Decouples IQ scheduling from Execute; increasing relaxes IQ→Execute timing at the cost of issue-to-execute latency. |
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

> **Critical path reference:** The wakeup→select path is the tightest critical
> path in the O3 pipeline. See the top-level spec Section 5.6 for the full
> critical path analysis. The `IQ_WAKE_SELECT_CYCLES` parameter directly
> controls whether this path is combined (1 cycle, tighter timing) or pipelined
> (2 cycles, relaxed timing at the cost of 1 additional cycle of
> wake-to-issue latency).

### 4.4 Squash Latency

In gem5, IEW-originated squashes follow a two-hop registered path:
1. **IEW → Commit:** via `iew_to_commit` (1 cycle, `iewToCommitDelay=1`)
2. **Commit → BAC:** via backward control bus (1 cycle)

Total: **2 cycles** from mispredict detection to fetch redirect.

**This spec's recommendation:** Backward squash signals should be
**combinational (same-cycle)**, reducing latency to **1 cycle**. An optional
direct IEW→BAC bypass can achieve **0 cycles** at the cost of additional wiring.

> **Cross-reference:** The BAC block spec Section 5.4 provides detailed
> redirect latency analysis from the BAC/FTQ perspective, confirming the
> 2-cycle total latency with combinational backward bus (1 for IEW→Commit
> forward register + 1 for `Squashing`→`Running` transition). The FTQ block
> spec Section 4.3.1 documents the cycle-accurate squash recovery protocol
> from IEW-originated Commit squash.

### 4.5 Memory Load Path Timing

The load execution path spans multiple cycles and crosses the IEW/LSQ/D-cache
boundary. The unified timing diagram below shows the end-to-end flow:

```
Cycle N       (Issue):      IQ selects load → FU alloc → iq_to_exec pipeline register
Cycle N+D     (Execute):    fromIssue read → ldstQueue.executeLoad(inst)
                            → D-cache timing request sent
Cycle N+D+L   (D-cache):   recvTimingResp() → LdWritebackEvent scheduled
Cycle N+D+L+1 (Async WB):  LdWritebackEvent fires → LSQUnit::writeback()
                            → instToCommit(inst) [wbNumInst=0, slot 0]
                            → checkMisprediction(inst)
                            → activityThisCycle()
Cycle N+D+L+2 (Writeback): writebackInsts() processes inst from WB pipeline register
                            → wakeDependents() → scoreboard->setReg()
                            → wb_rob_update_* → ROB
Cycle N+D+L+3 (Schedule):  Woken dependents eligible for IQ select
                            (if IQ_WAKE_SELECT_CYCLES=1, select in same cycle)

Where: D = issueToExecuteDelay, L = DCACHE_HIT_CYCLES
```

**Key timing constraints:**

| Phase | Latency | Signal | Description |
|-------|---------|--------|-------------|
| Issue → Execute | `issueToExecuteDelay` | `ie_valid` | Pipeline register delay |
| Execute → D-cache resp | `DCACHE_HIT_CYCLES` | `lsq_execute_resp_valid` | D-cache hit latency (timing access) |
| D-cache resp → Async WB | 1 cycle (event scheduling) | `LdWritebackEvent` | Event fires in next cycle |
| Async WB → Writeback | 1 cycle (iewToCommitDelay) | WB pipeline register | `instToCommit()` → `writebackInsts()` |
| Writeback → Wake | 0 cycles (same cycle, if IQ_WAKE_SELECT_CYCLES=1) | `iq_wakeup_valid` | CAM match + select in same cycle |

**Mispredict detection on load path:** If the async writeback detects a
load-value-dependent mispredict (Section 2.5, async path), the squash signal
is written to `iew_to_commit` in the same cycle as the async writeback. The
total mispredict-to-redirect latency is then: async WB cycle + `iewToCommitDelay`
(1 cycle) + backward bus (1 cycle) = **2 cycles after D-cache response**.

### 4.6 Timing Constraints and Edge Behavior

This section enumerates explicit timing constraints and edge behaviors that
a hardware implementation must satisfy.

#### 4.6.1 Phase Ordering Within a Cycle

The six phases of `IEW::tick()` (Section 4.1) execute sequentially within a
single cycle. The following constraints derive from this ordering:

| Constraint | Rationale |
|-----------|-----------|
| Dispatch (Phase 3) must complete before execute (Phase 4) begins | Instructions dispatched this cycle may be ready to issue immediately; the IQ's ready queue must be fully populated before `scheduleReadyInsts()` |
| `executeInsts()` must complete before `writebackInsts()` | Same-cycle writeback requires `instToCommit()` to have filled the writeback pipeline register |
| `writebackInsts()` must complete before `scheduleReadyInsts()` | Woken dependents must be visible to the IQ selector in the current cycle (when `IQ_WAKE_SELECT_CYCLES=1`) |
| `scheduleReadyInsts()` must complete before `issueToExecQueue.advance()` | The pipeline register advance commits the issue results for the next cycle |

**Consolidated `wbNumInst` reset reference:** The `wbNumInst` counter is reset
to 0 at three points each cycle, each serving a distinct purpose:

| Reset Point | C++ Location | Purpose | Context |
|-------------|-------------|---------|---------|
| Start of `tick()` | [iew.cc:1432](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1432) | Initialize for new cycle | Ensures clean state at the beginning of each tick |
| Start of `executeInsts()` | [iew.cc:1140](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1140) | Prepare for synchronous writeback | Allows `instToCommit()` to place synchronous completions starting at slot 0 |
| End of `executeInsts()` | [iew.cc:1375](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1375) | Prepare for async writeback | After synchronous writeback processing completes, resets so async load writeback events (Section 2.3.7) can place instructions starting at slot 0 |

#### 4.6.2 Combinational vs. Registered Signal Classification

| Signal Category | Timing | Examples |
|----------------|--------|----------|
| **Forward pipeline registers** | Registered (parameterized delay) | `ri_*` (renameToIEWDelay), `ie_*` (issueToExecuteDelay), `ic_*` (iewToCommitDelay=1) |
| **Self-generated control signals** | Combinational | `bc_iew_block`, `bc_iew_unblock` |
| **Backward bus Commit→IEW** | Registered (commitToIEWDelay) in gem5; **combinational recommended for HW** (see Section 4.4) | `bc_iew_squash`, `bc_non_spec_seqnum` |
| **Occupancy/status signals** | Combinational | `bc_iq_count`, `bc_free_iq_entries`, `bc_iew_has_stores_to_wb` |
| **Dispatch output signals** | Combinational (dispatch cycle) | `iq_insert_*`, `lsq_insert_*` |
| **Wakeup/scheduling signals** | Combinational (writeback/issue cycle) | `iq_wakeup_*`, `iq_issue_*` |

#### 4.6.3 One-Shot Signal Requirements

Several signals are valid for exactly one cycle and must be consumed
immediately:

| Signal | One-Shot Trigger | Consequence of Missed Consumption |
|--------|------------------|-----------------------------------|
| `lsq_store_violation` | `checkViolations()` detects a violation; flag is cleared when `getMemDepViolator()` is called | Violator identity lost; memory ordering violation silently dropped |
| `lsq_store_violator_seqnum` | Valid only when `lsq_store_violation = 1` | Cannot identify which load was violated; squash point is undefined |
| `mdu_violation_valid` | Same cycle as `lsq_store_violation` | StoreSet predictor misses a training opportunity; future violations possible |
| `bc_non_spec_seqnum` | Asserted for 1 cycle when a non-speculative instruction reaches commit head | Non-speculative instruction remains unscheduled; pipeline deadlock |
| `bc_strictly_ordered_load` | Asserted for 1 cycle when strictly-ordered load is cleared at commit | Load not replayed; pipeline stalls indefinitely |
| `fetchRedirect[tid]` | Set true when a squash signal is written; explicitly cleared to `false` at the start of `executeInsts()` every cycle ([iew.cc:1144](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1144)) | Multiple squashes for the same thread in the same cycle are suppressed |

#### 4.6.4 Multi-Cycle Stretched Signals

| Signal | Hold Duration | Consumer |
|--------|--------------|----------|
| `bc_iew_rob_squashing[tid]` | Held high for `O(SquashDepth / SquashWidth)` cycles during ROB walkback | IEW dispatch state machine |
| `bc_iew_squash[tid]` | One-shot per squash event; may re-assert if a new squash arrives during `robSquashing` | IEW squash handler |
| `bc_iew_block[tid]` | Held high as long as dispatch is blocked | Rename |
| `bc_iew_unblock[tid]` | Asserted for 1 cycle when skid buffer drains | Rename |

#### 4.6.5 Async Event -- Synchronous State Conflict

The LSQ's `LdWritebackEvent` (Section 2.3.7) fires asynchronously and
interacts with synchronous IEW state:

1. **`toCommit` wire write:** Async events write directly to `toCommit->insts[wbNumInst]`
   via `instToCommit()`. The `wbNumInst` counter is reset to 0 at three points
   each cycle (see the consolidated reference in Section 4.6.1);
   after the end-of-`executeInsts()` reset, the write targets slot 0.
   This is safe because same-cycle writebacks were already processed in Phase 4.
   The end-of-`executeInsts()` reset (L1375) serves as a **"prepare for async"
   reset**: it ensures the writeback pending queue is drained of synchronous
   entries before any async load writeback event fires, so that async events
   can correctly place instructions starting at slot 0. Hardware must ensure
   that the writeback pending queue is fully drained before the next `tick()`
   begins — any remaining entries indicate a writeback bandwidth hazard.

2. **`checkMisprediction()` guard:** The async call uses the same `fetchRedirect[tid]`
   and `toCommit->squash[tid]` guards as the synchronous path (Section 2.5).
   A hardware implementation must ensure these signals are stable or atomically
   read-modified-written across both paths.

3. **Activity notification:** `activityThisCycle()` is called in both paths to
   ensure the CPU does not deschedule while async work is pending.

4. **Squash-async-writeback priority rule:** When a synchronous squash (from
   `executeInsts()` in Phase 4) and an asynchronous writeback (from
   `LdWritebackEvent`) fire in the same cycle, the synchronous squash takes
   priority for `toCommit->squash[]` and `fetchRedirect[]` writes. The async
   writeback's `checkMisprediction()` is suppressed if `fetchRedirect[tid]`
   is already set by the synchronous path. This is consistent with the guard
   condition `!fetchRedirect[tid] || !toCommit->squash[tid] ||
   toCommit->squashedSeqNum[tid] > inst->seqNum` — if the synchronous path
   has already set `fetchRedirect[tid] = true`, the async path will not
   overwrite it unless the async instruction is older (smaller seqNum).

5. **Async writeback bandwidth bound:** The maximum number of asynchronous
   load writebacks that can fire in the same cycle is bounded by the D-cache
   response port count. A hardware implementation should define a design
   parameter `MaxAsyncWritebacksPerCycle` (typically 1 or equal to the number
   of D-cache response ports). If the number of simultaneous D-cache responses
   exceeds this bound, excess responses are serialized across consecutive
   cycles. This parameter bounds the `instToCommit()` slot consumption by
   async events, preventing unbounded writeback pipeline register writes
   outside of Phase 4.

6. **Async writeback arbitration mechanism:** When multiple D-cache responses
   arrive in the same cycle (e.g., two loads completing simultaneously), the
   `LdWritebackEvent` callbacks fire sequentially within that cycle. Each
   callback calls `instToCommit()`, which increments `wbNumInst` for each
   instruction placed into the writeback pipeline register. In gem5, the
   ordering of these callbacks is determined by the event scheduling order
   (FIFO by D-cache response arrival). For hardware, the arbitration policy
   is governed by `WritebackArbitrationPolicy` (Section 6):
   - **`fifo`**: D-cache responses are processed in arrival order (matches
     gem5 behavior). Each response port is serviced in a fixed priority
     order (e.g., port 0 first, then port 1).
   - **`oldest_first`**: Among D-cache responses arriving in the same cycle,
     the one with the oldest seqNum is processed first. This requires a
     seqNum comparator across all active D-cache response ports, adding
     area but reducing worst-case writeback latency for older instructions.
   The `instToCommit()` slot allocation must be **atomic** across all async
   events firing in the same cycle — once an async writeback claims a slot,
   no other async writeback may claim the same slot. This is naturally
   guaranteed by the sequential callback model in gem5; a hardware
   implementation must ensure mutual exclusion on the `wbNumInst` counter
   (e.g., via a priority arbiter that grants one async writeback at a time).

> **Preferred async writeback serialization approach:** For hardware
> implementations, **serialization across consecutive cycles** is the preferred
> approach when multiple D-cache responses arrive simultaneously. This matches
> gem5's sequential event callback model and is simpler to implement: a priority
> arbiter selects one async writeback per cycle (oldest-first or FIFO), and
> excess responses are held in a response buffer until the next cycle. The
> alternative — atomic allocation where all async writebacks claim slots in the
> same cycle — requires a wider `wbNumInst` incrementor and more complex slot
> allocation logic, but may reduce writeback latency for the second and
> subsequent responses by one cycle. Serialization is recommended as the default
> because: (1) it naturally bounds `instToCommit()` slot consumption to
> `MaxAsyncWritebacksPerCycle` per cycle, (2) it avoids the need for a
> multi-port writeback pipeline register, and (3) the latency impact is
> typically negligible since D-cache responses are already variable-latency.

#### 4.6.6 Interface Handshake Requirements

All request-response interfaces must follow a valid/ack handshake protocol:

| Interface | Request Signal | Acknowledge/Response | Protocol |
|-----------|---------------|---------------------|----------|
| FU Allocation | `fu_alloc_req_valid` | `fu_alloc_resp_valid` | Request→Response same cycle (combinational) |
| IQ Insert | `iq_insert_valid[N]` | `iq_insert_full` (inverse: 0 = accepted) | Request valid + not full → accepted same cycle |
| LSQ Execute | `lsq_execute_req_valid` | `lsq_execute_resp_valid` | Load: registered (DCACHE_HIT_CYCLES delay); Store: combinational; Forwarding: combinational |
| Scoreboard Set | `wb_sb_set_req_valid` | Implicit (write accepted same cycle) | Combinational write; must coexist with Rename ports (see port arbitration, Section 3.9) |
| PhysRegFile Read | `rf_read_req_valid` | `rf_read_data` (after `RF_READ_LATENCY`) | Registered read; same-cycle bypass required for write→read forwarding |
| PhysRegFile Write | `rf_write_req_valid` | Implicit (write accepted same cycle) | Combinational write; multi-dest instructions consume multiple ports |

---

## 5. State Machines

### 5.1 IEW Thread Dispatch States

The dispatch sub-stage maintains per-thread state (`dispatchStatus[tid]`,
declared as `StageStatus dispatchStatus[MaxThreads]` at
[iew.hh:115](file:///home/cp/gem5/src/cpu/o3/iew.hh#L115)).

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
>
> **HW design note — replacing the no-op gate:** A hardware implementation
> may replace the no-op `exeStatus != Squashing` gate with a meaningful
> `!robSquashing` gate on Phase 4 (Execute + Writeback). When
> `bc_iew_rob_squashing[tid]` is asserted, all in-flight instructions for
> that thread will eventually be squashed, so executing them wastes energy.
> Gating Phase 4 on `!robSquashing` avoids processing instructions that will
> be squashed, reducing energy consumption. However, this is a **deviation
> from gem5 behavior** — gem5 continues to execute and writeback instructions
> during `robSquashing`, relying on individual `isSquashed()` checks. A
> hardware implementation that gates Phase 4 must ensure that any
> instructions already in the execute pipeline (between IQ issue and
> writeback) are properly drained or cancelled, and that FU completion
> events for squashed instructions are handled correctly (the IQ's
> `wbOutstanding` counter must still be decremented).

The `exeStatus` transitions:
- **Running → Idle**: When `!instQueue.hasReadyInsts() && !ldstQueue.willWB() && !any_unblocking` — no ready instructions, no stores to write back, and no thread is unblocking its dispatch
- **Idle → Running**: When `instQueue.hasReadyInsts() || ldstQueue.willWB() || any_unblocking` — any of these conditions indicates pending activity

These transitions are evaluated in `updateStatus()` at the end of each `tick()`
([iew.cc:667-698](file:///home/cp/gem5/src/cpu/o3/iew.cc#L667-L698)). The
`any_unblocking` condition prevents the IEW from going inactive while a thread
is still draining its skid buffer, which would cause the CPU to deschedule and
miss the drain.

### 5.3 Internal Tick State Variables

Two boolean flags track cross-phase state within `IEW::tick()`:

| Variable | Initial Value | Set True | Set False | Purpose |
|----------|--------------|----------|-----------|---------|
| `updatedQueues` | `false` (start of `tick()`, [iew.cc:1436](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1436)) | When instructions are dispatched, issued, or executed ([iew.cc:1367](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1367), [iew.cc:1109](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1109)) | Start of next `tick()` | Gates free-entry broadcast to Rename/Fetch. When `true`, IQ/LQ/SQ free entry counts are broadcast on the backward bus in Phase 5. |
| `updateLSQNextCycle` | `false` (construction, [iew.cc:124](file:///home/cp/gem5/src/cpu/o3/iew.cc#L124)) | When `commitStores()`/`commitLoads()` processes a `doneSeqNum` ([iew.cc:1498](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1498)) | When free entries are broadcast ([iew.cc:1474](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1474)); also at `takeOverFrom()` ([iew.cc:430](file:///home/cp/gem5/src/cpu/o3/iew.cc#L430)) | Ensures LSQ free-entry counts are broadcast on the cycle **after** a commit changes LSQ occupancy. Without this, Rename might see stale LQ/SQ counts and dispatch into a full LSQ. The flag persists across cycle boundaries — if set in cycle N, it forces a broadcast in cycle N+1 even if `updatedQueues` is false and `exeStatus` is Idle. |

> **`wbStatus` (dead code):** The C++ declaration `StageStatus wbStatus` at
> [iew.hh:119](file:///home/cp/gem5/src/cpu/o3/iew.hh#L119) is initialized to
> `Idle` ([iew.cc:108](file:///home/cp/gem5/src/cpu/o3/iew.cc#L108),
> [iew.cc:414](file:///home/cp/gem5/src/cpu/o3/iew.cc#L414)) but never read or
> modified elsewhere. It is dead code — the execute/writeback status is
> effectively tracked by `exeStatus` (Section 5.2). A hardware implementation
> does not need to implement `wbStatus`.

> **Broadcast gating logic:** The free-entry broadcast in Phase 5 is gated by
> `updatedQueues || exeStatus == Running || updateLSQNextCycle`
> ([iew.cc:1472](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1472)). When any of
> these conditions is true, `exeStatus` is reset to `Idle` and free entries are
> broadcast. This ensures that even if no new instructions were processed this
> cycle (`updatedQueues == false`), a pending LSQ update
> (`updateLSQNextCycle == true`) from the previous cycle's commit still triggers
> a broadcast.

### 5.4 IEW Overall Status

| Status | Condition |
|--------|-----------|
| **Active** | Any thread has ready instructions, stores pending WB, or is unblocking |
| **Inactive** | No internal activity across all threads (CPU may deschedule) |

### 5.5 Store Writeback State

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
| `StoreWritebackWidth` | design | 1 (minimum under TSO) | Maximum stores written back to D-cache per cycle. In gem5, `writebackStores()` is unbounded; hardware requires a fixed limit. Under TSO, `storeInFlight` constrains this to 1. |
| `PendingWBQueueDepth` | design | `wbWidth * 2` (recommended) | Depth of the bounded pending writeback queue. When the writeback pipeline register is full (all `wbWidth` slots occupied across `wbCycle` entries), excess instructions are buffered in this queue. If the queue is also full, execute stalls. In gem5, the `TimeBuffer<IEWStruct>` serves this role with depth `iewToCommitDelay + 1` (default 2), but hardware should use a dedicated queue with an explicit depth bound to prevent unbounded `wbCycle` growth (Section 2.4.3). |
| `WritebackArbitrationPolicy` | design | `oldest_first` | Writeback arbitration policy when multiple instructions compete for writeback bandwidth. **`oldest_first`** (mandatory default) = age-based arbitration (oldest seqNum first — provides bounded worst-case writeback latency, reduces starvation risk); **`fifo`** (gem5-compatibility option) = FIFO order (first instruction to call `instToCommit()` gets the first slot — can cause unbounded worst-case latency for older instructions). Any policy that can cause indefinite starvation of an instruction is unacceptable. See Section 2.4.3 for the writeback arbitration analysis. |
| `SMTDispatchBandwidthModel` | design | `shared` | SMT dispatch bandwidth model. **`shared`** (recommended) = total `dispatchWidth` across all threads with explicit arbiter; **`per_thread`** (matches gem5) = each thread gets its own `dispatchWidth` budget, no inter-thread arbitration needed. |
| `SMTDispatchArbiterPolicy` | design | `oldest_first` | SMT dispatch arbiter policy (used only when `SMTDispatchBandwidthModel = shared`). **`oldest_first`** (mandatory default) = dispatch thread with oldest pending instruction first; `round_robin` = rotating priority each cycle; `iteration_order` = fixed thread order (matches gem5, can starve threads). See Section 2.1 for the SMT dispatch arbitration analysis. |
| `MaxAsyncWritebacksPerCycle` | design | 1 (or equal to D-cache response ports) | Maximum number of asynchronous load writebacks (`LdWritebackEvent`) that can fire in the same cycle. Bounds the `instToCommit()` slot consumption by async events outside of Phase 4 (Section 4.6.5). Excess D-cache responses are serialized across consecutive cycles. |
| `INSERT_FLAG_LATENCY` | design | 0 | Latency of the `rob_insert_set_can_commit` / `rob_insert_set_executed` flag path at ROB insert time. **0** = Rename drives flags directly at insert (this spec's approach — no IEW→Rename feedback, critical path ~170-180 ps); **1** = IEW writes flags via WB→ROB update port in cycle after insert (pipelined fallback, adds 1 cycle NOP commit latency, ~1% IPC impact). Fully defined in ROB block spec Section 6. See Section 2.1 for the timing analysis and approach comparison. |
| `renameToIEWDelay` | runtime | — | Pipeline register delay Rename→IEW |
| `issueToExecuteDelay` | runtime | Default: **1** (from [BaseO3CPU.py:116](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L116)) | Pipeline register delay Issue→Execute (`iq_to_exec`). With the default value of 1, an instruction issued in cycle N is available to Execute in cycle N+1. This delay decouples IQ scheduling from Execute, allowing the IQ to speculatively schedule back-to-back instructions without waiting for execution confirmation. Increasing this value adds issue-to-execute latency but can relax the IQ→Execute timing path. |
| `commitToIEWDelay` | runtime | — | Pipeline register delay Commit→IEW (backward bus) |
| `iewToCommitDelay` | fixed | 1 | Pipeline register delay IEW→Commit |
| `IQ_WAKE_SELECT_CYCLES` | design | 1 | Wakeup+select cycles: 1 (combined) or 2 (pipelined) |
| `DCACHE_HIT_CYCLES` | design | — | D-cache load hit latency |
| `RF_READ_LATENCY` | design | 0 or 1 | PhysRegFile read latency. With 0, register reads are combinational (same cycle as Execute); with 1, reads are registered (result available in the next cycle). Affects the Execute→compute→writeback timing path — see Section 2.4.4 for the timing diagram showing the impact of `RF_READ_LATENCY = 1` on the Issue→Execute→Writeback pipeline and the wakeup-select critical path. When `RF_READ_LATENCY = 1`, `issueToExecuteDelay` should be increased to at least 2. |
| `IQSize` | runtime | — | Instruction Queue capacity |
| `LQSize` | runtime | — | Load Queue capacity |
| `SQSize` | runtime | — | Store Queue capacity |
| `SquashWidth` | design | — | Entries invalidated per cycle during squash |
| `MaxThreads` | compile-time | — | Maximum hardware thread count |
| `MaxDestRegs` | compile-time | — | Maximum destination registers per instruction |
| `MaxPinnedWrites` | compile-time | — | Maximum pinned write count per instruction |
| `MaxMiscRegs` | compile-time | — | Maximum misc (CSR) destination registers per instruction. Used by `wb_rob_update_misc_reg_val[MaxWidth][MaxMiscRegs]` and `wb_rob_update_misc_reg_idx[MaxWidth][MaxMiscRegs]` (Section 3.11). Most instructions have 0 or 1 misc dest regs; see ROB block spec Section 8 for the sparse SRAM storage recommendation. |
| `UsePhasedExecution` | design | `true` | Enable three-phase execution decomposition (Phase A: read_operands, Phase B: compute, Phase C: write_results). When enabled, compatible instructions use the phased path via `execute_phased()`; incompatible categories fall back to monolithic `inst.execute()`. When disabled, all instructions use the monolithic path. See Section 2.3.X for the phased execution model. |
| `PhasedCompatibleCategories` | design | See Section 2.3.X | Set of instruction categories that support true phased execution. Instructions with categories in this set use the three-phase path; all others fall back to monolithic execute. Default includes: INT_ALU_RR, INT_ALU_RI, LUI_AUIPC, BRANCH, JUMP_*, FPU_*, LSU_INT_LOAD, LSU_INT_STORE, LSU_FLOAT_LOAD, LSU_FLOAT_STORE. |
| `PhasedPhaseB2Categories` | design | LSU_* categories | Set of instruction categories that require Phase B2 (memory access) in addition to Phase B. For these categories, Phase B computes the effective address and Phase B2 performs the actual memory access via the LSQ. Default includes all LSU_* categories. |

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
| 3 | **ROB insertion via Rename, not Commit** | Commit reads `renameQueue` to insert into ROB (`commit.cc:1314`) | Rename inserts directly into ROB | Top-level spec Section 2.6, Rename block spec |
| 4 | **`bc_iew_block`/`bc_iew_unblock` dedicated wires** | Routed through shared `TimeBuffer<TimeStruct>` backward bus | Dedicated IEW→Rename direct wires | Section 3.2.1 |
| 5 | **`bc_iew_has_stores_to_wb` dedicated wire** | Cross-stage pointer call `iewStage->hasStoresToWB(tid)` | Dedicated IEW→Commit wire | Section 3.2.1 |
| 6 | **IQ insert qualifier encoding** | Separate `insert()`, `insertNonSpec()`, `insertBarrier()` methods | Single `iq_insert_valid` + 2-bit `iq_insert_qualifier` | Section 3.3.5 |
| 7 | **Dead code fields omitted** | `IEWStruct.branchMispredict[MaxThreads]` and `IEWStruct.mispredPC[MaxThreads]` declared but never set to meaningful values | Omitted from `iew_to_commit` | Section 3.1.7 |
| 8 | **Squash latency reduction** | 2 cycles (iew_to_commit register + backward bus register) | 1 cycle recommended (backward bus combinational); 0 cycle optional (direct IEW→BAC bypass) | Section 3.1.7 |
| 9 | **LSQ violator seqnum signal** | Violator identity obtained via `getMemDepViolator()` cross-stage pointer call returning a `DynInstPtr` | Explicit `lsq_store_violator_seqnum` signal on LSQ→IEW interface | Section 3.8 |
| 10 | **IEW→Rename accounting signals** | Dispatched counts and free-entry counts communicated via shared `IewComm` struct in `TimeBuffer<TimeStruct>` | Explicit `bc_iq_dispatched`, `bc_dispatched_to_lq/sq`, `bc_free_iq/lq/sq_entries`, `bc_used_iq/lsq` signals | Section 3.4 |
| 11 | **`bc_serialize_after_active` signal** | Rename converts `SerializeAfter` into `SerializeBefore` on the next instruction via `serializeAfter()` | Direct Commit→IQ signal; IQ holds younger instructions until deasserted | Section 2.11 |
| 12 | **`fu_alloc_no_need` removed** | FUPool returns `NoNeedFU` for instructions with `opClass == No_OpClass` | IQ pre-checks `opClass == No_OpClass` and skips FU allocation request entirely | Section 3.7 |
| 13 | **FUPool eager-free squash** | Squashed `FUCompletion` events still fire; FUs freed lazily | `fu_squash_valid`/`fu_squash_seqnum` cancel in-flight FU operations immediately | Section 3.7 |
| 14 | **`wbStatus` dead code** | `StageStatus wbStatus` at [iew.hh:119](file:///home/cp/gem5/src/cpu/o3/iew.hh#L119) initialized to `Idle` but never read or modified | Omitted — execute/writeback status tracked by `exeStatus` | Section 5.3 |
| 15 | **`toFetch` wire dead code** | `TimeBuffer<TimeStruct>::wire toFetch` at [iew.hh:307](file:///home/cp/gem5/src/cpu/o3/iew.hh#L307) declared and assigned but never written to in `iew.cc` | Omitted — IEW does not produce signals for Fetch directly | — |
| 16 | **`exeStatus != Squashing` no-op gate** | `if (exeStatus != Squashing)` at [iew.cc:1455](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1455) gates Phase 4, but `exeStatus` is only ever `Running` or `Idle` | Gate is a no-op; squashed instructions handled individually via `isSquashed()` checks | Section 5.2 |
| 17 | **`StartSquash`/`ThreadStatusMax` enum sentinels** | `StageStatus` enum at [iew.hh:100-109](file:///home/cp/gem5/src/cpu/o3/iew.hh#L100-L109) includes `StartSquash` (never assigned) and `ThreadStatusMax` (statistics-only) | Omitted from hardware — no pipeline control function | — |
| 18 | **Probe points simulation-only** | `ppDispatch`, `ppMispredict`, `ppExecute`, `ppToCommit` at [iew.hh:122-127](file:///home/cp/gem5/src/cpu/o3/iew.hh#L122-L127) are simulation infrastructure | Omitted from hardware — no functional role | — |
| 19 | **`wroteToTimeBuffer` flag redundancy** | `bool wroteToTimeBuffer` at [iew.hh:352](file:///home/cp/gem5/src/cpu/o3/iew.hh#L352) tracks activity for CPU descheduling; functionally redundant with `updatedQueues` | Hardware can derive activity from `updatedQueues` alone | Section 5.3 |
| 20 | **`fu_free_next_cycle` signal removed** | `fu_free_next_cycle` was functionally constant (`1`) — all free requests processed at end-of-cycle via `processFreeUnits()` | Omitted from IQ→FUPool interface; pipelined FUs freed at issue time, non-pipelined at completion time | Section 3.7 |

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
|         │  │  Phased: Phase A/B/C (Section 2.3.X) OR Monolithic: inst->execute() │                  |
|         │  │  Load:    LSQ executeLoad → D-cache      │                  |
|         │  │  Store:   LSQ executeStore → (addr calc) │                  |
|         │  │                                          │                  |
|         │  │  Branch mispredict → squashDueToBranch   │                  |
|         │  │  Memory violation → squashDueToMemOrder  │                  |
|         │  │  Predicated: forwardOldRegs() if !pred   │                  |
|         │  │  Pre-exec fault: skip execute()          │                  |
|         │  └──────────────────┬───────────────────────┘                  |
|         │                     │                                          |
|         │  WB pipeline register │ (registered: iewToCommitDelay=1)         |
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

---

## 9. Review Issue Resolutions

This section documents the review issues that were validated against the C++ source code and the changes made to address them.

### DS Review Issues

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **IEW-S1**: Writeback bandwidth under pressure from multi-cycle execution. Need writeback arbitration (age-based, oldest-first) and buffering (pending writeback queue). | **Partially validated.** The writeback overflow mechanism (`instToCommit()` with `wbCycle`/`wbNumInst`) already handles bandwidth pressure (Section 2.4.3). However, gem5 uses FIFO ordering, not age-based arbitration. Age-based arbitration is a valid hardware design enhancement but not a bug in the spec. | Added **writeback arbitration policy** and **pending writeback queue** paragraphs to Section 2.4.3, clarifying that gem5 uses FIFO order and noting age-based arbitration as a design enhancement opportunity. |
| **IEW-S2**: Store conditional special handling not fully specified. How is store conditional success/failure communicated from LSQ back to IQ for scheduling? | **Validated.** The store conditional flow spans dispatch, non-speculative scheduling, LSQ execution, and async writeback, but was not documented as a cohesive flow. The key insight — that success/failure is NOT communicated back to the IQ — was missing. | Added new Section **2.3.8 (Store Conditional Execution Flow)** documenting the complete 5-step lifecycle and explicitly clarifying that the LSQ does not signal the IQ about success/failure; completion is communicated through the normal writeback path. |
| **IEW-M1**: iewBlock/iewUnblock self-generation mechanism — should clarify whether this uses backward bus or direct IEW-internal signal path. | **Validated.** The existing HW Design Note mentioned dedicated wires but did not explain the gem5 implementation (backward bus via `toRename` wire). | Enhanced the **HW Design Note** in Section 3.4 to explicitly document the gem5 implementation (backward bus `TimeBuffer<TimeStruct>` via `toRename` wire at offset 0) and provide three reasons for the HW recommendation of dedicated direct wires. |
| **IEW-M2**: iq_to_exec interface listed in top-level spec Section 3.1.8 but IEW spec's dispatch routing includes IQ→LSQ interactions not listed as separate interface. | **Not validated.** The dispatch routing to IQ and LSQ is already documented via `iq_insert_*` (Section 3.5) and `lsq_insert_*` (Section 3.8). The `iq_to_exec` interface is for the issue→execute pipeline, not the dispatch path. There is no missing "IQ→LSQ" interface — dispatch sends to both independently. | No change. |
| **IEW-M3**: Dispatch routing logic described in prose with bullet list. Truth table format would be more hardware-friendly. | **Not validated.** The dispatch routing is already in table format (Section 2.1) with columns for Instruction Type, IQ Insertion, LSQ Insertion, IQ Insert Qualifier, and gem5 Function. | No change. |

### GLM Review Issues

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **IEW-S1**: ic_next_pc signal semantics ambiguous. Is it the redirect target (correct PC) or the mispredicted PC? | **Validated.** The spec described `ic_next_pc` as "Corrected PC state after mispredict" and "inst->pcState() (advanced past the branch)" but did not explicitly define it as the redirect target vs. the mispredicted PC. The C++ code confirms it is the redirect target: `set(toCommit->pc[tid], inst->pcState())` followed by `advancePC()` ([iew.cc:485-486](file:///home/cp/gem5/src/cpu/o3/iew.cc#L485-L486)). | Updated the `ic_next_pc` description in the `iew_to_commit` interface table (Section 3.3) to explicitly define it as the **redirect target** with per-squash-type semantics. Updated Section 2.5 to show `advancePC(inst->pcState())` with code reference and explicit statement that this is not the mispredicted PC. |
| **IEW-S2**: Multi-cycle execution pipeline detail insufficient. Does IQ hold instruction until completion or is it handed off to FU? How is fu_complete_valid routed back to writeback? | **Validated.** Section 2.3.2 documented the FU completion flow at a high level but did not answer the specific questions: (a) the IQ holds the instruction (not handed off to FU), (b) `fu_complete_valid` is consumed only by the IQ, not routed to writeback. | Added **multi-cycle execution pipeline detail** subsection to Section 2.3.2 with: (1) explicit statement that IQ holds the instruction, (2) lifecycle diagram for multi-cycle operations, (3) `fu_complete_valid` routing explanation showing it goes only to IQ, (4) `wbOutstanding` counter documentation. |
| **IEW-M1**: HTM tracking at dispatch mentioned but not fully specified. If not targeted, should be noted as out of scope. | **Not validated.** The spec already explicitly marks HTM as out of scope in Section 2.1 with a detailed blockquote listing what is out of scope and what is noted for completeness. | No change. |
| **IEW-M2**: IEW→Scoreboard writeback interface signals not listed in top-level spec's interface signal bundle section. | **Not validated.** The `wb_sb_set_req_valid` and `wb_sb_set_phys_reg` signals ARE listed in the top-level spec Section 3.3.10 (IEW/Writeback → Scoreboard Interface). | No change. |

### Kimi Review Issues

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **ROB insertion deviation** should be consistently reflected in all specs. | **Partially validated.** The deviation is already documented in Section 7 (gem5 Deviations Summary) as deviation #3, but the reference "Section 2.6" was incorrect — Section 2.6 in the IEW spec covers Memory Ordering Violation Handling, not ROB insertion. | Fixed the reference in deviation #3 from "Section 2.6" to "Top-level spec Section 2.6, Rename block spec" to correctly point to where ROB insertion is defined. |
| **Multi-cycle execution pipeline** needs more detail. | **Validated.** Same as GLM IEW-S2. | Same change as GLM IEW-S2 — added multi-cycle execution pipeline detail to Section 2.3.2. |

### CP Review Issues

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **CP-C1** [Critical]: `wbNumInst` reset location reference incorrect — spec cites only L1375, but actual resets occur at L1140, L1375, and L1432. | **Validated.** All three reset locations confirmed in iew.cc: L1140 (start of `executeInsts()`), L1375 (end of `executeInsts()`, with comment about async writeback), L1432 (start of `tick()`). The L1375 reference was correct for the async writeback context but incomplete — the other two resets were not documented. | Updated all four references to `wbNumInst` reset (Sections 2.3.7, 2.4.3, 2.5, and 4.6.5) to cite all three locations with line numbers and explain the role of each reset. |
| **CP-C2** [Critical]: `setCanCommit()` for atomics/barriers at dispatch time not documented — at iew.cc:1047 and iew.cc:1073, `setCanCommit()` is called for atomics and barriers at dispatch. Without it, these instructions would deadlock at commit. | **Validated.** `setCanCommit()` is called at dispatch for: store conditionals (L1035), barriers (L1047), non-speculative non-memory ops (L1073), and NOPs (L1056). This is essential for non-speculative instructions because they are inserted into the IQ with qualifier `01`/`10` and are not scheduled until Commit triggers `bc_non_spec_seqnum`. Without `setCanCommit()`, the ROB would never recognize them as commit-eligible, and Commit would never trigger their scheduling — causing deadlock. | Added `setCanCommit()` column to the dispatch routing table (Section 2.1). Added detailed blockquote note explaining the semantics, rationale, deadlock scenario, and hardware interface mapping (`wb_rob_update_set_can_commit` at dispatch time). |
| **CP-M1** [Medium]: `fetchRedirect[tid]` is explicitly cleared to `false` every cycle at iew.cc:1144, contradicting the spec's statement that it is "never explicitly cleared." | **Validated.** At iew.cc:1144, `fetchRedirect[tid] = false` is executed for all active threads at the start of `executeInsts()` every cycle. The spec's Section 4.6.3 stated "never explicitly cleared (reset per-thread on new execution)" which was incorrect. | Updated Section 4.6.3 one-shot signal table to state that `fetchRedirect[tid]` is "explicitly cleared to `false` at the start of `executeInsts()` every cycle" with code reference to iew.cc:1144. |

### Round 2 Review Issues (DS / GLM / Kimi)

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **DS-R2-1**: `rob_insert_ack` signal alignment with top-level spec verified. | **Already verified.** The `rob_insert_ack` signal is defined in the top-level spec Section 3.3.1 and is not an IEW-internal signal — it is produced by the ROB and consumed by Rename. No IEW spec change needed. | No change. |
| **DS-R2-2**: FUPool signals previously missing have been addressed. | **Partially validated.** Some FUPool signals were added in prior reviews, but `fu_alloc_inst_seqnum`, `fu_squash_valid`, and `fu_squash_seqnum` were still missing from Section 3.7. These signals are present in the top-level spec Section 3.4.4 but absent from the IEW block spec. | Added `fu_alloc_inst_seqnum`, `fu_squash_valid`, and `fu_squash_seqnum` to Section 3.7 (IQ → FUPool Interface). Added note on FUPool squash signals explaining the eager-free policy and derivation from `bc_iew_squash[tid]`. |
| **GLM-R2-S1**: Missing FUPool signals (`fu_alloc_inst_seqnum`, `fu_squash_valid`, `fu_squash_seqnum`) in Section 3.7. | **Validated.** All three signals are defined in the top-level spec Section 3.4.4 but absent from the IEW block spec's FUPool interface table. `fu_alloc_inst_seqnum` is needed for the FUPool to track which instruction owns each FU for completion signaling. `fu_squash_valid`/`fu_squash_seqnum` are needed for eager-free squash policy. | Same as DS-R2-2. |
| **GLM-R2-S2**: `iq_insert_ack` inconsistency between block spec and top-level spec. | **Validated.** The top-level spec Section 3.4.6 defines `iq_insert_ack[MaxWidth]` (per-slot insertion acknowledged), but the IEW block spec Section 3.6 only has `iq_insert_full` (global full flag). In gem5, IQ insertion methods don't return explicit acknowledgment — success is implied by the `!isFull()` pre-check. In hardware, per-slot acknowledgment is needed for dispatch tracking. | Added `iq_insert_ack[MaxWidth]` to Section 3.6 with description explaining the gem5 vs. hardware difference. |
| **GLM-R2-L1**: `isFull(inst)` vs `isFull(tid)` reference inaccuracy in Section 2.1.1. | **Validated.** The spec's stall condition table (Section 2.1.1) listed `instQueue.isFull(inst)` at iew.cc:702 for condition 1 (IQ full). However, iew.cc:702 is the `checkStall()` function which actually calls `instQueue.isFull(tid)` at iew.cc:709. The `isFull(inst)` variant (per-instruction-type, checking OpClass capacity) is used in `dispatchInsts()` at iew.cc:942. The reference was incorrect. | Fixed the reference in Section 2.1.1 from `instQueue.isFull(inst)` at iew.cc:702 to `instQueue.isFull(tid)` at iew.cc:709. Added `isFull()` overload note explaining the three variants and their usage contexts. |
| **GLM-R2-L2**: Undocumented `wbStatus`/`updateLSQNextCycle` internal state. | **Validated.** `updateLSQNextCycle` is a boolean flag used in `IEW::tick()` ([iew.cc:124,430,1472,1474,1498](file:///home/cp/gem5/src/cpu/o3/iew.cc)) to ensure LSQ free-entry counts are broadcast on the cycle after a commit changes LSQ occupancy. It was not documented anywhere in the spec. `wbStatus` is dead code (initialized to `Idle`, never read or modified) — also not documented. | Added new Section **5.3 (Internal Tick State Variables)** documenting `updatedQueues` and `updateLSQNextCycle` with set/clear conditions and purpose. Added note documenting `wbStatus` as dead code. Added note on broadcast gating logic. Renumbered Sections 5.3→5.4, 5.4→5.5. |
| **GLM-R2-L3**: `lsq_insert_ack` inconsistency between block spec and top-level spec. | **Validated.** The top-level spec Section 3.4.9 defines `lsq_insert_ack` (insertion acknowledged), but the IEW block spec Section 3.8.2 only has `lsq_insert_full`. Same pattern as `iq_insert_ack` — gem5 uses implicit acknowledgment via pre-checks, but hardware needs explicit acknowledgment. | Added `lsq_insert_ack` to Section 3.8.2 with description explaining the gem5 vs. hardware difference and its role in atomic IQ+LSQ dispatch. |
| **GLM-R2-L4**: Misleading PhysRegFile write timing in the overview table/diagram. | **Validated.** The overview table (Section 1) listed "Writes results to PhysRegFile" as the first action of Writeback, implying PhysRegFile write is the primary function. The diagram showed "PhysRegFile write" only under the D-Cache response path (loads), when in fact PhysRegFile writes occur for ALL completing instructions in WB. The ordering was also misleading — Scoreboard update and IQ wakeup are on the critical path, while PhysRegFile write is not. | Reordered the Writeback description in the overview table to list Scoreboard update and IQ wakeup before PhysRegFile write. Fixed the diagram to show PhysRegFile write and ROB update under the WB path (left column), and async WB under the D-Cache response path (right column). |
| **GLM-R2-L5**: Misplaced NOP cross-reference — the dispatch routing table's NOP row only mentions `instQueue.recordProducer(inst)` but the code does more (`setIssued()`, `setExecuted()`, `setCanCommit()`). | **Validated.** The NOP row's "gem5 Function" column listed only `instQueue.recordProducer()` with the qualifier "(effectively no-op for NOPs)", but the actual code at iew.cc:1050-1062 also calls `setIssued()`, `setExecuted()`, and `setCanCommit()`. The incomplete description could mislead implementers into thinking NOPs only call `recordProducer()`. | Updated the NOP row's "gem5 Function" column to list all four function calls: `setIssued(); setExecuted(); setCanCommit(); instQueue.recordProducer(inst)` with the code reference iew.cc:1050-1062. |
| **Kimi-R2-1**: One-shot signal inconsistency — `fetchRedirect` stated as never explicitly cleared, but gem5 clears it at cycle start. | **Already fixed.** This was addressed in the CP review (CP-M1). The current spec correctly states that `fetchRedirect[tid]` is "explicitly cleared to `false` at the start of `executeInsts()` every cycle" with code reference to iew.cc:1144. | No change. |
| **Kimi-R2-2**: Incomplete cross-references in some sections. | **Partially validated.** Several sections reference concepts from other block specs without explicit cross-references: Section 2.3.7 (async load writeback) mentions `LdWritebackEvent` without referencing the LSQ block spec; Section 2.7 (store writeback) mentions TSO constraints without referencing the LSQ block spec; Section 2.8 (memory replay) mentions IQ ready list management without referencing the IQ block spec. | Added cross-references: LSQ block spec Section 2.4 for `LdWritebackEvent` lifecycle (Section 2.3.7), LSQ block spec Section 2.6 for store writeback state machine (Section 2.7), IQ block spec Section 2.5 for ready list management (Section 2.8). |
| **Kimi-R2-3**: `rf_write_reg_class` role not fully detailed — description only says "for multi-class RF dispatch" without explaining what this means or why it's needed. | **Validated.** The `rf_write_reg_class` signal description in Section 3.10 was too terse ("for multi-class RF dispatch"). In hardware, the PhysRegFile is partitioned into class-specific sub-files (integer, floating-point, vector), and `rf_write_reg_class` routes each write to the correct sub-file's write port. Without this explanation, a hardware implementer would not understand the signal's purpose. | Expanded the `rf_write_reg_class` description in Section 3.10 to explain: (1) the register class examples (IntReg, FloatReg, VecReg), (2) the PhysRegFile sub-file partitioning, (3) how the field routes writes to the correct sub-file port, (4) the cross-bar avoidance benefit, and (5) a cross-reference to PhysRegFile block spec Section 3.5. |

### Round 3 Review Issues (DS / GLM / Kimi / MM)

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **DS-R3-1**: Writeback overflow handling under multi-cycle FU completions — FIFO ordering may delay critical-path instructions. | **Already addressed.** Section 2.4.3 already documents the writeback arbitration policy (FIFO in gem5) and notes age-based arbitration as a design enhancement. The `instToCommit()` overflow mechanism with `wbCycle`/`wbNumInst` counters is fully documented. | No change. |
| **DS-R3-2**: Async writeback port conflict resolution — atomicity requirement non-trivial when multiple D-cache responses arrive in the same cycle. | **Already addressed.** Section 2.3.7 already documents the async writeback port conflict, including the `wbNumInst` three-reset-point mechanism and the requirement for atomic slot allocation or serialization across async events. | No change. |
| **DS-R3-3**: PhysRegFile write port contention for multi-destination instructions. | **Already addressed.** Section 2.4.4 already documents write port contention for multi-destination instructions and the `instToCommit()` overflow mechanism for handling it. | No change. |
| **GLM-R3-S1**: `ic_next_pc` semantics ambiguous — is it the redirect target (correct PC) or the mispredicted PC? Per-squash-type semantics differ. | **Already addressed.** Section 3.3 already defines `ic_next_pc` as the "Redirect target" with detailed per-squash-type semantics and code reference to `advancePC()` at [iew.cc:485-486](file:///home/cp/gem5/src/cpu/o3/iew.cc#L485-L486). | No change. |
| **GLM-R3-S2**: HTM support omitted — no guidance for HTM-targeting implementations. | **Already addressed.** Section 2.1 already marks HTM as explicitly out of scope with a detailed blockquote listing what is out of scope and what is noted for completeness. | No change. |
| **GLM-R3-S3**: TLB shootdown/ASID invalidation — no interface signals defined for stale translation handling. | **Already addressed.** Section 2.12 already documents TLB shootdown/ASID invalidation handling, including the deferred translation path and requirements for hardware implementations. | No change. |
| **GLM-R3-S4**: SerializeAfter timing window — gap between `bc_serialize_after_active` assertion and IQ gating. | **Already addressed.** Section 2.11 already documents the "Known timing window" with detailed explanation of the gap and mitigation options. | No change. |
| **GLM-R3-S5**: Writeback arbitration — gem5 uses FIFO; no age-based arbitration specified. | **Already addressed.** Section 2.4.3 already documents the FIFO arbitration policy and notes age-based arbitration as a design enhancement. | No change. |
| **GLM-R3-D1**: `exeStatus` never enters `Squashing` despite C++ enum having that value. | **Already addressed.** Section 5.2 already documents that `exeStatus` is only ever `Running` or `Idle`, and that the `Squashing` value is never assigned. | No change. |
| **GLM-R3-D2**: `wbStatus` is dead code. | **Already addressed.** Section 5.3 already documents `wbStatus` as dead code. | No change. |
| **MM-R3-1**: IEW is a super-block — hardware teams may prefer decomposition into parent IEW with IQ and LSQ as child blocks. | **Not a spec defect.** The spec organizes content by sub-stage (Dispatch, Issue, Execute, Writeback) with clear section boundaries. Decomposition into separate block specs for IQ and LSQ is a documentation structure decision, not a correctness issue. The IQ and LSQ already have their own dedicated block specs. | No change. |
| **MM-R3-2**: Execute stage is a thin orchestrator — spec should emphasize the datapath view that IEW is essentially a controller, not a datapath block. | **Validated.** The Execute stage's `executeInsts()` is indeed a thin orchestrator that routes instructions to execution targets (ISA executor, LSQ, FUPool). The spec did not explicitly state this architectural role, which could mislead hardware implementers into designing a monolithic execution unit. | Added **architectural role note** to Section 2.3.3 (Execute Stage) explicitly stating that Execute is a controller/orchestrator, not a datapath block, and listing the three actual computation targets. |
| **MM-R3-3**: Squash fan-out to Rename, IQ, LSQ, and FUPool should be described explicitly in timing diagrams. | **Validated.** Section 2.10 described squash handling steps but did not show the complete fan-out with timing. The C++ code confirms that `IEW::squash()` fans out to: IQ (`instQueue.squash(tid)` at [iew.cc:443](file:///home/cp/gem5/src/cpu/o3/iew.cc#L443)), LSQ (`ldstQueue.squash()` at [iew.cc:446](file:///home/cp/gem5/src/cpu/o3/iew.cc#L446)), skid buffer clear, Rename drain/unblock, and FUPool (via IQ's eager-free). The fan-out to FUPool is mediated through the IQ, not a direct IEW→FUPool signal. | Added new Section **2.10.1 (Squash Fan-Out Timing)** with: (1) ASCII diagram showing complete fan-out from both IEW-originated and Commit-originated squashes, (2) timing table listing each fan-out target with latency and C++ code reference, (3) note on FUPool squash fan-out detail explaining IQ mediation. |
| **MM-R3-4**: Memory replay paths described as separate IQ methods but could benefit from a state diagram showing the four-way memory-failure path more clearly. | **Validated.** Section 2.8 describes the five memory replay/retry paths in prose and tables, but lacks a visual state diagram. The C++ code confirms the state transitions: Executing → Rescheduled/Retry/Blocked/Deferred on failure, each with distinct re-entry mechanisms. A state diagram makes the transitions and convergence points clearer for hardware implementers. | Added new Section **2.8.3 (Memory Replay State Diagram)** with: (1) ASCII state diagram showing all states (Ready, Executing, Rescheduled, Retry, Blocked, Deferred, Completed) and transitions, (2) state transition summary table with From/To/Trigger/Re-entry columns. |
| **MM-R3-5**: `recordProducer()` for NOPs is an exception — hardware could simplify by always performing producer-registration in IQ insert. | **Not a spec defect.** The spec correctly documents the NOP bypass semantics in Section 2.1, including the fact that `recordProducer()` is effectively a no-op for NOPs. The suggestion to always perform producer-registration and skip only for NOPs is a valid hardware design simplification but does not represent a spec inaccuracy or gap. | No change. |
| **MM-R3-6**: IEW spec doesn't enumerate IQ's `deferred_mem`/`blocked_mem` signals in its own Interface Interactions table, but top-level spec does. | **Already addressed.** Section 3.6 (IQ → IEW Interface) already lists `iq_deferred_mem_valid`, `iq_deferred_mem_inst`, `iq_blocked_mem_valid`, and `iq_blocked_mem_inst`. | No change. |
| **MM-R3-7**: `bc_ldstq_count[tid]` sourced from LSQ but written into `IewComm` for Fetch — signal origin should be explicitly attributed. | **Validated.** The C++ code at [iew.cc:1518](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1518) shows `toFetch->iewInfo[tid].ldstqCount = ldstQueue.getCount(tid)`. The signal originates from the LSQ's occupancy counter, not IEW-internal state. The spec's Section 3.4 listed `bc_ldstq_count` without attributing the data source, which could mislead implementers about the signal's origin. | Updated `bc_ldstq_count` and `bc_iq_count` descriptions in Section 3.4 to explicitly attribute signal origins (`ldstQueue.getCount(tid)` and `instQueue.getCount(tid)`) with code references. |
| **Kimi-R3-1**: Spec was reviewed in prior sessions and found adequate. | **Confirmed.** The Kimi review gave an APPROVED verdict with no specific issues. | No change. |

### Round 4 Review Issues (DS / GLM / Kimi / MM)

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **Kimi-C1**: `wb_rob_update_misc_reg_val` missing from WB→ROB interface table (Section 3.11). Top-level spec Section 3.3.22 and ROB block spec include this field for commit-time `updateMiscRegs()`. | **Validated.** The C++ code at `dyn_inst.hh:212,218` shows `_destMiscRegVal` and `_destMiscRegIdx` vectors populated by `setMiscReg()`, and `commit.cc:1025` calls `updateMiscRegs()`. The top-level spec Section 3.3.22 includes `wb_rob_update_misc_reg_val[MaxWidth][MaxMiscRegs]`. The IEW block spec Section 3.11 was missing both `wb_rob_update_misc_reg_val` and `wb_rob_update_misc_reg_idx`. | Added `wb_rob_update_misc_reg_val[MaxWidth][MaxMiscRegs]` and `wb_rob_update_misc_reg_idx[MaxWidth][MaxMiscRegs]` to the WB→ROB interface table (Section 3.11) with descriptions, code references, and cross-reference to ROB block spec Section 8 sparse SRAM recommendation. |
| **Kimi-C2**: Atomic IQ+LSQ dispatch handshake not fully specified — what happens if IQ acks but LSQ nacks? | **Validated.** The C++ code at iew.cc:942-974 checks IQ full and LSQ full BEFORE any insertion, guaranteeing both succeed. The spec documented the atomicity requirement but did not specify `iq_insert_ack`/`lsq_insert_ack` interaction semantics. | Added **atomic dispatch handshake** blockquote to Section 2.1, explaining that the pre-check guarantees both acks succeed, and specifying rollback behavior for speculative-insert hardware implementations. |
| **Kimi-M1**: `bc_serialize_after_active` pass-through ambiguity — IEW listed as signal location but consumer is IQ. | **Validated.** The C++ code has no equivalent signal (it's a new hardware deviation). The spec listed the signal in Section 3.4 but did not explicitly state IEW's role. | Added **transparent pass-through** blockquote to Section 2.11, explicitly stating IEW does not consume the signal and no IEW-internal state is affected. |
| **Kimi-M2**: `bc_non_spec_seqnum` scheduling timing unclear — when can IQ schedule the non-speculative instruction? | **Validated.** The C++ code at iew.cc:1510-1511 shows `scheduleNonSpec()` is called in Phase 5, after `scheduleReadyInsts()` in Phase 4. The instruction is eligible for issue in the next cycle. | Added **scheduling timing** blockquote to Section 2.9, clarifying that the instruction becomes eligible for `scheduleReadyInsts()` in the next cycle with Phase ordering rationale. |
| **Kimi-M3**: Store writeback timing diagram missing. Section 2.7 describes one-cycle delay but lacks cycle diagram. | **Validated.** The C++ code at iew.cc:1480,1494 shows `writebackStores()` before `commitStores()`, with `updateLSQNextCycle` bridging the cycle boundary. A cycle diagram makes the pipeline delay explicit. | Added **store writeback timing diagram** to Section 2.7 showing the commit→writeback→D-cache response pipeline across three cycles. |
| **Kimi-M4**: Interrupt pass-through not explicit — does IEW forward `interruptPending`? | **Validated.** The C++ code shows `interruptPending` is written by Commit to the backward bus and consumed by Fetch; IEW is not a consumer. The spec Section 2.12 said IEW doesn't gate on it but didn't state the pass-through behavior. | Added **`interruptPending` pass-through** blockquote to Section 2.12, explicitly stating IEW is neither a consumer nor a forwarder of the signal. |
| **Kimi-L1**: `ic_next_pc` per-squash-type semantics should be tabulated. | **Validated.** The C++ code at iew.cc:485-486 (branch) and iew.cc:512 (memory violation) shows different `ic_next_pc` derivations. The spec Section 3.3 describes this in prose but a table is clearer for hardware implementers. | Added **`ic_next_pc` per-squash-type semantics** table to Section 3.3 showing branch mispredict vs. memory violation derivations with code references. |
| **Kimi-L2**: Overview diagram doesn't show ROB entry allocation point. | **Validated.** The diagram shows "ROB update (wb_rob_update)" under Writeback but doesn't indicate where ROB entries originate. Since deviation #3 moves ROB insertion to Rename, this is a common confusion point. | Added annotation "← ROB entries allocated by Rename (deviation #3)" to the overview diagram in Section 1. |
| **GLM-R1**: `BranchInfoWidth` encoding for `ic_mispredict_inst` not defined. | **Validated.** The spec uses `BranchInfoWidth` as a type but does not define its field composition. The top-level spec Section 3.4.5 provides the breakdown. | Added **`ic_mispredict_inst` encoding** blockquote to Section 3.3, defining `BranchInfoWidth` fields and cross-referencing top-level spec Section 3.4.5. |
| **GLM-R7**: `ic_mispredict_inst` null encoding not specified for hardware. | **Validated.** The null-pointer convention is a software concept that needs a hardware encoding. Two options are viable: all-zeros (seqnum=0 is invalid) or an explicit flag. | Added null encoding options to the **`ic_mispredict_inst` encoding** blockquote in Section 3.3, recommending an explicit `ic_squash_is_mispredict` flag for hardware clarity. |
| **DS-R1**: `StoreWritebackWidth` parameter missing — gem5's `writebackStores()` is unbounded. | **Validated.** The C++ code at iew.cc:1480 shows `writebackStores()` iterates without a per-cycle limit. Hardware needs a fixed bandwidth. Under TSO, the `storeInFlight` constraint effectively limits to 1 store per cycle. | Added **store writeback bandwidth** blockquote to Section 2.7 and `StoreWritebackWidth` parameter to Section 6 (Design Parameters). |
| **GLM-R9**: `wbCycle`/`wbNumInst` overflow bounds not specified. | **Validated.** The C++ code at iew.cc:605-611 shows `instToCommit()` loops until a free slot is found, with no bound check. The TimeBuffer depth provides an implicit bound. Hardware needs an explicit bound and stall mechanism. | Added **`wbCycle` overflow bound** blockquote to Section 2.4.3, documenting the gem5 TimeBuffer depth bound and recommending a bounded pending writeback queue with execute stall for hardware. |
| **DS-R3**: `wbStatus` dead code — should be removed from hardware interface. | **Already addressed.** Section 5.3 already documents `wbStatus` as dead code with the note "A hardware implementation does not need to implement `wbStatus`." | No change. |
| **DS-R4**: `exeStatus != Squashing` gate is a no-op in gem5. | **Already addressed.** Section 4.1 (Phase 4 comment) and Section 5.2 already document that `exeStatus` is only ever `Running` or `Idle`, making the `Squashing` guard a no-op. | No change. |
| **GLM-R5/R6**: `iq_insert_ack`/`lsq_insert_ack` NACK semantics undefined. | **Validated.** Same as Kimi-C2 — the spec added these signals but did not define NACK behavior. | Addressed by the same **atomic dispatch handshake** blockquote added for Kimi-C2. |
| **GLM-R3**: Async writeback port conflict resolution — arbitration policy for simultaneous D-cache responses. | **Already addressed.** Section 2.3.7 already documents the async writeback port conflict and the `wbNumInst` reset mechanism. The spec notes that arbitration is FIFO (D-cache response arrival order) and that age-based arbitration is a design enhancement. | No change. |
| **GLM-R4**: Squash signal flow described in three places — should consolidate. | **Not a functional gap.** The three descriptions serve different contexts: Section 2.10.1 (squash fan-out timing), Section 4.4 (squash latency), and top-level spec Section 3.1.7 (interface definition). Consolidation would reduce context-specific clarity. | No change. |
| **GLM-R8**: `bc_iew_has_stores_to_wb` naming convention inconsistency. | **Not a functional gap.** The `bc_` prefix is retained for naming consistency with other backward bus signals. The spec already notes this is a dedicated wire, not bus-routed. | No change. |
| **GLM-R11**: Consider adding dedicated `ic_squash_type` signal. | **Partially addressed.** The `ic_mispredict_inst` encoding blockquote added for GLM-R7 recommends an explicit `ic_squash_is_mispredict` flag as the preferred hardware encoding, which serves the same purpose as a dedicated squash type signal. | No additional change. |
| **Kimi-M5**: Redundant `wbNumInst` reset descriptions in four sections. | **Not a functional gap.** Each section provides the reset information in its specific context (async writeback, multi-cycle writeback, branch mispredict, timing constraints). Consolidation would force readers to cross-reference, reducing readability. | No change. |
| **Kimi-L3**: `wbOutstanding` counter explanation overlaps with IQ block spec. | **Not a functional gap.** The IEW spec already defers to the IQ block spec for internal IQ mechanics. The `wbOutstanding` explanation in Section 2.3.2 provides IEW-specific context (how FU completions flow through the IEW pipeline) that is not duplicated in the IQ spec. | No change. |

### Round 5 Review Issues (DS/GLM §9 Required Spec Updates)

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **DS-9.1/GLM-9.1**: `fu_alloc_no_need` still present in interface definition file `iq_fu_pool_ifc.py:FUPoolToIQResp` (line 57). Block spec §7.12 and Section 3.7 say it is removed. | **Validated.** The Python interface definition file `iq_fu_pool_ifc.py` still contains `fu_alloc_no_need: bool = False`. The block spec correctly documents the removal. This is an interface definition file inconsistency, not a spec error. | No spec change needed. The interface definition file should be updated to remove `fu_alloc_no_need`. |
| **DS-9.2/GLM-9.2**: `ic_squash_is_mispredict` not in interface definition file `iew_commit_ifc.py:IEWToCommitReq`. Block spec Section 3.3 defines this signal. | **Validated.** The Python interface definition file `iew_commit_ifc.py` does not include `ic_squash_is_mispredict`. The block spec correctly defines it. This is an interface definition file inconsistency. | No spec change needed. The interface definition file should be updated to add `ic_squash_is_mispredict`. |
| **DS-9.3/GLM-9.3**: `lsq_store_violator_seqnum` not in interface definition file `iew_lsq_ifc.py:LSQToIEWResp`. Block spec Section 3.8.2 defines this signal. | **Validated.** The Python interface definition file `iew_lsq_ifc.py` does not include `lsq_store_violator_seqnum`. The block spec correctly defines it. This is an interface definition file inconsistency. | No spec change needed. The interface definition file should be updated to add `lsq_store_violator_seqnum`. |
| **DS-9.4/GLM-9.4**: `wb_sb_set_pinned_writes_remaining` in interface definition file `wb_scoreboard_ifc.py:WBToScoreboardReq` but not documented in block spec Section 3.9. | **Validated.** The Python interface definition file includes `wb_sb_set_pinned_writes_remaining: int = 0`. The block spec Section 3.9 previously stated "The pinned-writes counter is internal to the IEW writeback logic — the Scoreboard does not receive it." The two approaches are functionally equivalent: (1) IEW-internal tracking with `pinnedWritesToComplete == 0` gate before `wb_sb_set_req_valid`, or (2) Scoreboard-internal tracking with `wb_sb_set_pinned_writes_remaining` signal. | **Round 9:** Added `wb_sb_set_pinned_writes_remaining` signal to Section 3.9 with description explaining both design approaches and noting that a hardware implementation may choose either. **(Superseded by cross-block consistency fix):** Signal has been **removed** from Section 3.9. Approach (a) (IEW-internal tracking) is now the **required** approach, consistent with the Scoreboard block spec §3.7 which states the pinned-writes counter is not part of the Scoreboard interface. Both block specs now consistently use approach (a). The interface definition file `wb_scoreboard_ifc.py` should also be updated to remove `wb_sb_set_pinned_writes_remaining`. |
| **DS-9.5/GLM-9.5**: `fu_squash_valid`/`fu_squash_seqnum` not in interface definition file `iq_fu_pool_ifc.py:IQFUPoolReq`. Block spec Section 3.7 defines these signals. | **Validated.** The Python interface definition file does not include these signals. The block spec correctly defines them. This is an interface definition file inconsistency. | No spec change needed. The interface definition file should be updated to add `fu_squash_valid` and `fu_squash_seqnum`. |
| **DS-9.6/GLM-9.6**: Dispatch `setCanCommit()` signal path ambiguity — does IEW drive `rob_insert_set_can_commit` directly or communicate back to Rename? | **Validated.** The previous spec wording implied IEW must signal Rename or the ROB. However, since Rename processes the instruction before IEW and already has the instruction type information (isAtomic, isStoreConditional, isBarrier, isNop, isNonSpeculative), Rename can set `rob_insert_set_can_commit` during ROB insertion without any additional signal from IEW. No IEW→Rename or IEW→ROB signal is required. | Updated the **Signal path for dispatch-time `setCanCommit()`** note in Section 2.1 to explicitly state that no additional IEW→Rename or IEW→ROB signal is required, and explain why Rename already has the information. |
| **DS-9.7/GLM-9.7**: `sortInsts()` precondition not documented — `insts[tid]` queues must be empty at start of cycle. | **Validated.** The debug-only assertion at [iew.cc:784-787](file:///home/cp/gem5/src/cpu/o3/iew.cc#L784-L787) requires `insts[tid].empty()`. This precondition is guaranteed by the dispatch logic (every cycle, either `dispatchInsts()` or `emptyRenameInsts()` drains the queues). | Added **`sortInsts()` precondition** note to Section 3.1 documenting the empty-queue requirement and its guarantee mechanism. |
| **DS-9.8/GLM-9.8**: `bc_iew_has_stores_to_wb` naming consistency — `bc_` prefix retained but preferred name is `iew_has_stores_to_wb`. | **Not a functional gap.** The spec already documents this in Section 3.4 with a HW Design Note explaining the naming convention. The `backward_ctrl_ifc.py` uses `bc_iew_has_stores_to_wb`, consistent with the spec. | No change. |
| **DS-9.9/GLM-9.9**: `fu_alloc_inst_seqnum` not in interface definition file `iq_fu_pool_ifc.py:IQFUPoolReq`. Block spec Section 3.7 defines this signal. | **Validated.** The Python interface definition file does not include this signal. The block spec correctly defines it. This is an interface definition file inconsistency. | No spec change needed. The interface definition file should be updated to add `fu_alloc_inst_seqnum`. |
| **GLM-7.15**: `toFetch` wire dead code — declared and assigned but never written to. | **Validated.** `TimeBuffer<TimeStruct>::wire toFetch` at [iew.hh:307](file:///home/cp/gem5/src/cpu/o3/iew.hh#L307) is assigned at [iew.cc:329](file:///home/cp/gem5/src/cpu/o3/iew.cc#L329) but never written to in `iew.cc`. IEW does not produce signals for Fetch directly. | Added deviation #15 to Section 7 documenting `toFetch` wire as dead code. |
| **GLM-7.17**: `StartSquash`/`ThreadStatusMax` enum sentinels never used for pipeline control. | **Validated.** `StartSquash` is never assigned; `ThreadStatusMax` is statistics-only. | Added deviation #17 to Section 7 documenting these as dead code. |
| **GLM-7.18**: Probe points (`ppDispatch`, `ppMispredict`, `ppExecute`, `ppToCommit`) are simulation-only. | **Validated.** These are declared at [iew.hh:122-127](file:///home/cp/gem5/src/cpu/o3/iew.hh#L122-L127) and notified at various points but have no functional role in hardware. | Added deviation #18 to Section 7 documenting probes as simulation-only. |
| **GLM-7.19**: `wroteToTimeBuffer` flag functionally redundant with `updatedQueues`. | **Validated.** `wroteToTimeBuffer` at [iew.hh:352](file:///home/cp/gem5/src/cpu/o3/iew.hh#L352) is set in multiple places and read once at [iew.cc:1546](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1546) for `activityThisCycle()`. Hardware can derive activity from `updatedQueues` alone. | Added deviation #19 to Section 7 documenting the redundancy. |
| **GLM-7.20**: `sortInsts()` debug-only assertion precondition. | **Validated.** Same as DS-9.7. | Addressed by the same **`sortInsts()` precondition** note added to Section 3.1. |
| **Missing `RF_READ_LATENCY` parameter**: Referenced in Section 3.10 timing column but not defined in Section 6. | **Validated.** The PhysRegFile interface (Section 3.10) references `RF_READ_LATENCY` but the Design Parameters table (Section 6) did not include it. | Added `RF_READ_LATENCY` parameter to Section 6 with description. |
| **Missing `MaxMiscRegs` parameter**: Referenced in Section 3.11 `wb_rob_update_misc_reg_val[MaxWidth][MaxMiscRegs]` but not defined in Section 6. | **Validated.** The WB→ROB interface (Section 3.11) uses `MaxMiscRegs` in signal widths but the Design Parameters table (Section 6) did not include it. | Added `MaxMiscRegs` parameter to Section 6 with description. |

### Round 6 Review Issues (DS/GLM/Kimi)

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **IEW-M1** (DS/GLM): Writeback arbitration policy not specified for hardware — spec documents FIFO and age-based options but lacks an explicit design parameter. | **Validated.** The C++ code at iew.cc:593-618 (`instToCommit()`) assigns writeback slots in FIFO order with no age-based arbitration. The spec documented the options but did not provide a concrete design parameter for hardware implementers to select a policy. | Added `WritebackArbitrationPolicy` design parameter to Section 6 with `fifo` and `oldest_first` options. Updated Section 2.4.3 to reference the new parameter. |
| **IEW-M2** (DS/GLM): Async writeback port contention resolution not detailed — spec mentions atomicity but doesn't specify the arbitration mechanism for simultaneous D-cache responses. | **Validated.** In gem5, `LdWritebackEvent` callbacks fire sequentially (FIFO by event scheduling order), naturally providing mutual exclusion on `wbNumInst`. Hardware needs an explicit arbitration mechanism since async events may arrive simultaneously on multiple D-cache response ports. | Added **async writeback arbitration mechanism** (item 6) to Section 4.6.5, specifying `fifo` and `oldest_first` arbitration policies governed by `WritebackArbitrationPolicy`, and the requirement for mutual exclusion on `wbNumInst`. |
| **IEW-L2** (DS/GLM): `wb_sb_set_pinned_writes_remaining` approach selection — spec documents both IEW-internal and Scoreboard-internal approaches but doesn't recommend one. | **Validated.** The C++ code at iew.cc:1409-1417 shows the IEW writeback logic checks `getNumPinnedWritesToComplete() == 0` before calling `scoreboard->setReg()`. The pinned-write counter is decremented in `wakeDependents()` at inst_queue.cc:1127, which is called by the IQ/IEW — not the Scoreboard. The IEW-internal approach is simpler and more natural for hardware. | Added **recommended approach for hardware** blockquote to Section 3.9, recommending IEW-internal tracking for simplicity and consistency with gem5's behavior, with rationale. |

### Round 7 Review Issues (DS/GLM/Kimi)

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **IEW-DS1**: `instToCommit()` overflow bound — hardware must assert if `wbCycle` exceeds `PendingWBQueueDepth`. The C++ `while` loop at iew.cc:605 has no bound check; the TimeBuffer provides implicit bounds. | **Validated.** The C++ code at iew.cc:605-611 shows `instToCommit()` loops until a free slot is found with no explicit bound check. The `TimeBuffer` depth provides an implicit bound via `assert(size() >= 0)` in the wire accessor. Hardware requires an explicit bound check and assertion. | Added **hardware assertion requirement** to the `wbCycle` overflow bound note in Section 2.4.3: hardware must assert if `wbCycle` exceeds `PendingWBQueueDepth`, and the gem5 TimeBuffer provides implicit bounds-checking that hardware must replicate explicitly. |
| **IEW-DS2**: `ri_size` field is derivable from `ri_valid[]` as `popcount`, analogous to `iq_insert_size`. The top-level spec Section 3.1.5 already notes this, but the block spec does not. | **Validated.** The top-level spec Section 3.1.5 states `ri_size` is "Optional — derivable as `popcount(ri_valid[])`." The C++ code at iew.cc:783 uses `fromRename->size` to bound the `sortInsts()` loop, but hardware can derive this from the valid bit vector. The block spec Section 3.1 did not include this note. | Updated `ri_size` description in Section 3.1 signal table to note that it is optional and derivable as `popcount(ri_valid[])`, with cross-reference to `iq_insert_size` (Section 3.5) and top-level spec Section 3.1.5. |
| **IEW-DS3**: End-of-`executeInsts()` `wbNumInst` reset should be explicitly identified as a "prepare for async" reset. Hardware must ensure the writeback pending queue is drained before the next `tick()` begins. | **Validated.** The C++ code at iew.cc:1372-1375 resets `wbNumInst = 0` with the comment "Need to reset this in case a writeback event needs to write into the iew queue." The spec documents the three reset points but does not explicitly identify the L1375 reset's purpose as preparing for async writeback events. | Added **"prepare for async" reset** clarification to Section 4.6.5 item 1, explicitly identifying the end-of-`executeInsts()` reset as preparing the writeback pipeline register for async load writeback events, and adding the hardware requirement that the pending queue must be drained before the next tick. |
| **IEW-DS4**: `issueToExecuteDelay > 1` pipeline register behavior described in prose but lacks a timing diagram for the multi-cycle case. | **Validated.** The C++ code at iew.cc:110-111 wires `fromIssue` at offset `-issueToExecuteDelay`. The spec Section 3.2 describes the multi-entry shift register behavior but does not provide a timing diagram showing how instructions flow through the pipeline registers when `issueToExecuteDelay > 1`. | Added **pipeline register timing diagram** to Section 3.2 showing the instruction flow for `issueToExecuteDelay = 1, 2, 3`, with code reference to iew.cc:110-111. |
| **IEW-DS5**: SMT dispatch arbitration policy not specified. The C++ code iterates `activeThreads` in list order with per-thread `dispatchWidth`. | **Validated.** The C++ code at iew.cc:1448 iterates `activeThreads` in list order, processing each thread independently with per-thread `dispatchWidth`. There is no explicit round-robin or age-based arbitration. The spec did not document the SMT dispatch arbitration policy or note it as a design-time parameter. | Added **SMT dispatch arbitration** paragraph to Section 2.1.1, documenting the gem5 iteration-order policy, noting that `dispatchWidth` is per-thread, and specifying alternative policies (round-robin, oldest-first) as design-time parameters. |
| **IEW-DS6**: Writeback pending queue hardware structure not concretely specified. The `wbCycle`/`wbNumInst` mechanism maps to a circular buffer in hardware. | **Validated.** The C++ code at iew.cc:605-611 uses `wbCycle`/`wbNumInst` to index into a `TimeBuffer<IEWStruct>`, which maps to a circular buffer in hardware. The spec recommended a `PendingWBQueueDepth` parameter but did not describe the concrete hardware structure (write/read pointers, full/empty conditions). | Added **recommended hardware structure** blockquote to Section 2.4.3, describing the circular buffer with write pointer (`wbCycle * wbWidth + wbNumInst`), read pointer (advances by `wbWidth` per cycle), full/empty conditions, and stall semantics. |
| **GLM-M1**: Execute stage datapath decomposition could be more explicit about hardware sub-blocks. | **Not validated as a spec gap.** Section 2.3.3 already explicitly states that Execute is a "controller/orchestrator, not a datapath block" and lists the three actual computation targets. The IQ and FUPool block specs cover FU internals. No additional decomposition is needed in the IEW spec. | No change. |
| **GLM-M4**: Dispatch routing table could add descriptive names next to qualifier codes. | **Already addressed.** The dispatch routing table (Section 2.1) already includes descriptive names next to each qualifier code: `00 (normal)`, `01 (non-speculative)`, `10 (barrier)`. | No change. |
| **Kimi-M3**: SMT dispatch arbitration policy not specified. | **Validated.** Same as IEW-DS5. | Same change as IEW-DS5. |
| **Kimi-M2**: Writeback pending queue hardware structure not concretely specified. | **Validated.** Same as IEW-DS6. | Same change as IEW-DS6. |

### Round 8 Review Issues (DS/GLM/Kimi)

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **GLM-7.3-3**: `rf_read_reg_class` and `rf_read_ready` not in block spec Section 3.10. Top-level spec Section 3.3.11 defines these signals. | **Already addressed.** Both signals are present in the current block spec Section 3.10 table (added in a prior round). | No change. |
| **GLM-7.3-4**: Wide register multi-beat signals (`rf_write_wide_*`, `rf_read_wide_*`) not in block spec Section 3.10. Top-level spec Section 3.3.11 defines these for `WIDE_REGISTER_MODE = MULTI_BEAT`. | **Validated.** The top-level spec Section 3.3.11 defines `rf_write_wide_valid/beat/data/last` (Writeback → PhysRegFile) and `rf_read_wide_valid/beat/data/last` (PhysRegFile → Execute) for wide register multi-beat transfers. The block spec Section 3.10 did not reference these signals. | Added **wide register multi-beat signals** blockquote to Section 3.10, referencing the top-level spec Section 3.3.11 definitions and PhysRegFile block spec for the multi-beat protocol. Noted that these are omitted from the table for brevity since scalar-only implementations do not require them. |
| **Kimi-8.2-1**: SMT dispatch arbitration — spec documents options but doesn't recommend one. | **Validated.** The spec documented iteration-order, round-robin, and oldest-first policies but did not provide a hardware recommendation. | Added **SMT dispatch arbitration recommendation** blockquote to Section 2.1.1, recommending iteration-order for initial implementations and oldest-first for production hardware with rationale. |
| **Kimi-8.2-2**: Writeback arbitration policy — spec documents `WritebackArbitrationPolicy` parameter but doesn't explicitly recommend `oldest_first` for hardware. | **Validated.** The spec noted `oldest_first` as "recommended for performance" but did not provide a concrete rationale for why it should be the default for production hardware. | Enhanced the **minimum writeback arbitration policy** note in Section 2.4.3 to explicitly recommend `oldest_first` as the default for production hardware, with rationale: bounded worst-case writeback latency vs. FIFO's potential for unbounded latency. |
| **Kimi-8.2-3**: `fetchRedirect[tid]` async-synchronous priority — spec documents the priority but doesn't note that it's enforced by phase ordering, requiring no explicit arbitration logic. | **Validated.** The spec correctly documents that `fetchRedirect[tid]` is cleared at the start of `executeInsts()` and that the synchronous path takes precedence, but does not note the hardware implementation implication: no explicit arbitration logic is needed beyond the guard condition and the phase-ordered clear. | Added **HW implementation note on async-synchronous priority** to Section 2.5, explaining that the priority is enforced by phase ordering and no explicit arbitration logic is needed beyond the guard condition. |
| **GLM-7.3-1**: `ic_squash_is_mispredict` not in top-level spec Section 3.1.7. | **Resolved.** The top-level spec Section 3.1.7 now includes `ic_squash_is_mispredict` and updated `ic_mispredict_inst` semantics. Both specs are consistent. |
| **GLM-7.3-2**: `wb_rob_update_misc_reg_idx` not in top-level spec Section 3.3.22. | **Resolved.** The top-level spec Section 3.3.22 now includes `wb_rob_update_misc_reg_idx`. Both specs are consistent. |
| **Kimi-8.1**: Python interface definition files inconsistent with block spec. | **Validated.** The following interface definition files are inconsistent: `iq_fu_pool_ifc.py` (missing `fu_alloc_inst_seqnum`, `fu_squash_valid`, `fu_squash_seqnum`; has stale `fu_alloc_no_need`), `iew_commit_ifc.py` (missing `ic_squash_is_mispredict`), `iew_lsq_ifc.py` (missing `lsq_store_violator_seqnum`). These are interface definition file issues, not spec issues. The spec is the source of truth. | No spec change needed. The interface definition files should be updated to match the spec. |
| **GLM-8.1**: Redundancy — `wbNumInst` reset described in four sections, squash signal flow in multiple places, `*_size` optionality notes repeated. | **Not a functional gap.** Each description serves a different context. Consolidation would reduce context-specific clarity and force cross-referencing. | No change. |
| **GLM-8.2**: Clarity improvements — quick-reference signal summary table, consolidated timing reference, signal naming convention section, DynInstWidth inline summaries. | **Not a functional gap.** These are usability improvements that would add significant length to an already comprehensive spec. The existing cross-references to the top-level spec's DynInstWidth breakdowns (Sections 3.4.3, 3.4.5, 3.4.7–3.4.12) are sufficient for hardware implementers who have the top-level spec available. | No change. |

### Round 9 Review Issues (DS/GLM/Kimi)

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **L1** (DS): NOP `recordProducer()` mechanism — spec says NOPs bypass IQ insertion but `recordProducer()` is still called. Need to clarify that `recordProducer()` → `addToProducers()` iterates over `numDestRegs()` which is 0 for NOPs, making it a no-op. | **Validated.** `recordProducer()` at [inst_queue.hh:307-310](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L307-L310) calls `addToProducers()` internally. `addToProducers()` at [inst_queue.cc:1509](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1509) iterates over `numDestRegs()`, which is 0 for NOPs, so the loop body never executes. | Updated the NOP bypass semantics blockquote in Section 2.1 to explicitly state that `recordProducer()` calls `addToProducers()` internally and explain why it is a no-op for NOPs. |
| **M1** (DS): Writeback arbitration policy should be mandated as `oldest_first` for production HW, not just "recommended." | **Validated.** The C++ code at iew.cc:593-618 uses FIFO ordering with no age-based arbitration. FIFO can cause unbounded worst-case writeback latency for older instructions. `oldest_first` provides bounded worst-case latency. | Updated Section 2.4.3 to mandate `oldest_first` as the mandatory default for production HW, with `fifo` as gem5-compatibility option only. Changed from "recommended" to "mandatory default" language. |
| **M2** (DS): SMT dispatch arbitration — gem5 iterates `activeThreads` in list order with per-thread bandwidth. HW needs explicit arbitration with shared bandwidth model. | **Validated.** The C++ code at iew.cc:1448 iterates `activeThreads` in list order with per-thread `dispatchWidth`. No explicit arbitration exists. | Rewrote Section 2.1 to mandate explicit SMT dispatch arbitration with two bandwidth models (per-thread and shared), with `oldest_first` as mandatory default for shared model. Added `SMTDispatchBandwidthModel` and `SMTDispatchArbiterPolicy` design parameters to Section 6. |
| **M3** (DS): `exeStatus != Squashing` no-op gate in Phase 4 — `exeStatus` is never set to `Squashing`, making the gate a no-op. HW should consider replacing with `!robSquashing` for energy savings. | **Validated.** `exeStatus` is only set to `Running` (iew.cc:107,413,1364) or `Idle` (iew.cc:1473), never `Squashing`. The `if (exeStatus != Squashing)` gate at iew.cc:1455 is a no-op. | Added detailed HW design note in Section 5.2 about replacing the no-op gate with `!robSquashing` for energy savings, including caveats about FU completion handling. Updated Section 4.1 Phase 4 comment to reference the new HW design note. |
| **M4** (DS): `RF_READ_LATENCY=1` timing impact on wakeup-select critical path not documented. | **Validated.** With registered read ports, the Issue→Execute→Writeback pipeline adds one cycle between Issue and Execute. The `issueToExecuteDelay` should be increased to at least 2. | Added detailed timing diagram in Section 2.4.4 showing the pipeline impact when `RF_READ_LATENCY=1`, including recommendation to increase `issueToExecuteDelay` to at least 2. Updated `RF_READ_LATENCY` parameter description in Section 6 with cross-reference. |
| **M5** (DS): `bc_iew_has_stores_to_wb` naming inconsistency — `bc_` prefix implies backward bus routing but this is a dedicated point-to-point wire. | **Validated.** The signal is a dedicated IEW→Commit wire, not bus-routed. The `bc_` prefix is misleading for hardware implementers. | Added naming resolution in Section 3.4 recommending `iew_has_stores_to_wb` consistently, applying to all dedicated point-to-point wires (`iew_has_stores_to_wb`, `bc_iew_block`, `bc_iew_unblock`). |
| **M6** (DS): Writeback filter wastes bandwidth on filtered slots — HW could compact valid instructions into contiguous slots. | **Validated.** Filtered instructions (squashed, not-executed, faulting) consume writeback pipeline register slots without producing useful work. | Added HW note in Section 2.4.2 about compacting filtered writeback slots to reclaim bandwidth, including worst-case analysis. |
| **L3** (DS): `wb_rob_update_size` is derivable from `popcount(wb_rob_update_valid[])` — should be marked as optional. | **Validated.** The signal width is `log2(MaxWidth+1)` and can be derived from the valid bit vector, consistent with `ri_size` and `ie_size`. | Marked `wb_rob_update_size` as optional/derivable in Section 3.11. |
| **L6** (DS): Deferred instructions re-enter `executeInsts()` directly instead of via `scheduleReadyInsts()` — rationale not documented. | **Validated.** The deferred instruction was already issued and selected by the IQ; it only needs to re-execute, not re-enter the wakeup-select-issue pipeline. Re-entering via `scheduleReadyInsts()` would add unnecessary latency and consume issue bandwidth. | Added explanation in Section 2.8 for why deferred instructions re-enter `executeInsts()` directly. |
| **L7** (DS): SerializeAfter timing window severity depends on ISA — strict vs. weak serialization semantics. | **Validated.** ARM ISB/DSB and RISC-V FENCE require strict serialization (correctness concern), while x86 SFENCE/LFENCE with weaker ordering is a performance concern only. | Added ISA-specific severity assessment in Section 2.11 for strict vs. weak serialization semantics. |
| **L8** (DS): PhysRegFile write port sizing guidance missing — how many write ports per sub-file? | **Validated.** The spec documents `rf_write_reg_class` for sub-file routing but does not provide guidance on how many write ports to allocate per sub-file. | Added recommended write port allocation guidance in Section 3.10 based on instruction mix (e.g., 3 integer, 1 FP, 1 shared FP/vector for a 4-wide machine). |
| **GLM-L2**: Skid buffer HW implementation not specified — SRAM structure, port count, sizing. | **Validated.** The spec documented the skid buffer as a per-thread FIFO queue but did not describe the hardware implementation (circular FIFO SRAM, port count, sizing). | Added HW implementation note in Section 2.2 describing circular FIFO SRAM with 1 write port, 1 read port (time-multiplexed), and sizing for typical parameters. |

### Round 10 Review Issues (DS/GLM/Kimi)

| Issue | Validated | Change Made |
|-------|-----------|-------------|
| **DS-H1**: `PendingWBQueueDepth` sizing formula not documented. Conservative bound of `MaxWidth + wbWidth + 1` should be specified. | **Validated.** The C++ code at iew.cc:605-611 shows `instToCommit()` loops until a free slot is found, with no bound check. The TimeBuffer depth provides an implicit bound in gem5, but hardware needs an explicit formula. The worst case occurs when `MaxWidth` instructions complete in Phase 4 and `MaxAsyncWritebacksPerCycle` async writebacks fire simultaneously, all competing for `wbWidth` writeback slots. | Added `PendingWBQueueDepth` sizing formula blockquote to Section 2.4.3 with formula `PendingWBQueueDepth ≥ MaxWidth + MaxAsyncWritebacksPerCycle` and conservative formula `MaxWidth + wbWidth + 1`. |
| **DS-C2**: Async writeback port conflict — preferred serialization approach not explicitly stated. | **Validated.** The C++ code at iew.cc:1432 resets `wbNumInst` at the start of each tick, and iew.cc:1140/1375 reset it at other points. Multiple async writebacks firing in the same cycle must be serialized to prevent `wbNumInst` overflow. | Added "Preferred async writeback serialization approach" blockquote to Section 4.6.5, recommending serialization across consecutive cycles as the default approach. |
| **DS-M4**: PhysRegFile read port bandwidth requirements not quantified for `inst->execute()` decomposition. | **Validated.** The `inst->execute()` Read→Compute→Write decomposition requires `MaxWidth × MaxSrcRegs` total logical read ports for full parallel execution. The spec documented the decomposition but did not quantify the port requirements. | Added PhysRegFile read port bandwidth requirements blockquote to Section 3.10, quantifying `MaxWidth × MaxSrcRegs` total logical read ports and recommending banking strategies. |
| **GLM-5/Kimi**: `wbNumInst` reset points scattered across four sections — consolidated reference needed. | **Validated.** The three reset points are at iew.cc:1432 (tick start), iew.cc:1140 (executeInsts start), and iew.cc:1375 (executeInsts end after branch mispredict). Each was documented separately in different sections. | Added consolidated `wbNumInst` reset reference table to Section 4.6.1, listing all three reset points with code references and purposes. |
| **DS-C3**: `INSERT_FLAG_LATENCY` timing path — critical path length not quantified for combinational IEW→Rename feedback; default for ≥2 GHz not documented. | **Validated.** The ROB block spec defines `INSERT_FLAG_LATENCY` (0/1) for the IEW→Rename combinational feedback path. The IEW spec's approach (Rename-driven flags) eliminates this feedback path, reducing the critical path to ~170-180 ps vs. ~220-270 ps for the IEW-driven approach. The >2 GHz threshold in the ROB spec is optimistic for the IEW-driven approach. | Added `INSERT_FLAG_LATENCY` timing parameter note to Section 2.1 with critical path budget table comparing Rename-driven (this spec) vs. IEW-driven (ROB spec) approaches. Added `INSERT_FLAG_LATENCY` parameter to Section 6 (Design Parameters). Recommended >1.5 GHz threshold for `INSERT_FLAG_LATENCY = 1` if IEW-driven approach is used. |
| **DS-M3**: `iq_insert_ack`/`lsq_insert_ack` behavior when pre-check passes but insertion fails not fully specified — defensive design needs explicit handling. | **Validated.** The C++ code at iew.cc:942-974 guarantees both insertions succeed via pre-check, so NACK after a passing pre-check should never occur. However, hardware implementations using speculative insert with rollback need explicit NACK handling. | Added "Defensive NACK handling" blockquote to Section 2.1, specifying the 5-step defensive protocol: detection, rollback, retry, stall, and fatal alternative. |
