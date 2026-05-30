# FUPool — Block-Level Specification

**Block:** FUPool (Functional Unit Pool)
**Scope:** Functional unit allocation, tracking, and completion for the O3 CPU pipeline
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.11, 3.3.7)

---

## 1. Block Overview

The FUPool manages a set of functional units (FUs) with heterogeneous op-class capabilities. It provides three core operations to the IQ (Instruction Queue):

- **`getUnit(opClass)`** — Allocate a free FU that supports the requested operation class. Returns the FU index on success, or an error code (`NoNeedFU`, `NoCapableFU`, `NoFreeFU`) on failure. Driven by the IQ during instruction issue.
- **`freeUnitNextCycle(fu_idx)`** — Schedule an FU for release at the end of the current cycle. Used for pipelined FUs (freed at issue time) and for 1-cycle-latency operations.
- **Completion notification** — For multi-cycle non-pipelined FUs, the FUPool emits a `fu_complete_valid` signal when the operation latency elapses, along with an implicit FU free.

The block is organized as:
- A **capability matrix** (`OpClass × FU instances`) defining which FUs support which operation classes.
- **Per-op-class circular queues** (`FUIdxQueue`) for round-robin FU selection.
- A **per-FU busy vector** tracking allocation status.
- A **free-pending list** (`unitsToBeFreed`) for end-of-cycle FU release.

The FUPool is **thread-agnostic** — it serves a single global pool shared across all hardware threads. Thread arbitration is implicitly determined by the IQ's age-based scheduling order.

---

## 2. Detailed Functionality

### 2.1 FU Capability Matrix

Each FU instance is characterized by a set of `(OpClass, opLatency, pipelined)` tuples. The capability matrix is a 2D structure:

```
capability[FU_idx][OpClass] → { supported: bool, opLatency: Cycles, pipelined: bool }
```

At construction time, the matrix is built from the `FUDesc` / `OpDesc` parameter objects:

```
for each FUDesc in FUList:
    for each OpDesc in FUDesc.opDescList:
        capability[fu_idx][OpDesc.opClass] = { true, OpDesc.opLat, OpDesc.pipelined }
```

Additionally, two **pool-level** summary arrays are maintained:

| Array | Type | Description |
|-------|------|-------------|
| `maxOpLatencies[Num_OpClasses]` | `Cycles` | Maximum op latency across all FUs for each op class. Used by IQ to schedule FUCompletion events. |
| `pipelined[Num_OpClasses]` | `bool` | `true` if **all** FUs for this op class are pipelined; `false` if **any** FU is non-pipelined. Conservative: if any instance is non-pipelined, the op class is marked non-pipelined. |

A **pool-level capability bitvector** (`capabilityList`) records which op classes have at least one FU:

```
capabilityList[opClass] = 1  iff  ∃ FU_idx : capability[FU_idx][opClass].supported
```

### 2.2 FU Allocation — `getUnit(opClass)`

The allocation algorithm uses a **per-op-class circular queue** (`FUIdxQueue`) for round-robin selection:

```
function getUnit(opClass) → int:
    if !capabilityList[opClass]:
        return NoCapableFU                          // No FU supports this op class

    fu_idx ← fuPerCapList[opClass].getFU()          // Peek next candidate from circular queue
    start_idx ← fu_idx

    while unitBusy[fu_idx]:                         // Skip busy FUs
        fu_idx ← fuPerCapList[opClass].getFU()      // Advance circular queue
        if fu_idx == start_idx:                     // Wrapped around — all FUs busy
            return NoFreeFU

    unitBusy[fu_idx] ← true                        // Mark FU as busy
    return fu_idx
```

**Round-robin fairness:** The `FUIdxQueue` advances its internal pointer on every `getFU()` call, even for busy FUs. This ensures that over time, all FUs of the same capability are used evenly. After an FU is allocated, it moves to the end of the queue, leaving previously-free FUs near the head for the next allocation.

**Combinational latency:** Allocation is a single-cycle combinational operation. The circular queue pointer advance, busy-bit check, and busy-bit set all complete within one clock cycle.

### 2.3 FU Status Tracking

Each FU has a single-bit busy flag:

```
unitBusy[0..numFU-1] : bool
```

| State | Set when | Cleared when |
|-------|----------|-------------|
| `busy = false` (free) | Initial state; after `processFreeUnits()` | — |
| `busy = true` (allocated) | `getUnit()` returns a valid FU index | `processFreeUnits()` at end of cycle (for FUs in `unitsToBeFreed`) |

**Critical invariant:** `unitBusy[fu_idx]` must be `true` when `freeUnitNextCycle(fu_idx)` is called. The assertion `assert(unitBusy[fu_idx])` enforces this.

### 2.4 Pipelined vs Non-Pipelined FUs

The `pipelined` property per `(FU, OpClass)` pair determines when the FU becomes available again:

| Property | Pipelined (`pipelined = true`) | Non-Pipelined (`pipelined = false`) |
|----------|-------------------------------|-------------------------------------|
| New op acceptance | Every cycle (FU is a pipeline) | Only after current op completes |
| FU free timing | At issue time via `freeUnitNextCycle()` | At completion time via `FUCompletion::process()` with `freeFU = true` |
| Occupancy duration | 1 cycle (busy in issue cycle, free next cycle) | `opLatency` cycles (busy from issue until completion) |

> **Note on pipelined FU occupancy:** The "1 cycle" occupancy for pipelined FUs refers to the **busy duration** (how long `unitBusy[fu_idx]` remains true), not the operation latency. A pipelined FU with `opLatency = 3` is busy for only 1 cycle (freed at issue via `freeUnitNextCycle()`), but the operation still takes 3 cycles to produce its result. The FU can accept a new operation every cycle because it is internally pipelined — each stage processes a different operation.
| Throughput | 1 op/cycle (after pipeline fills) | 1 op / `opLatency` cycles |

**Example:** A pipelined integer ALU with `opLatency = 1` can accept a new instruction every cycle. A non-pipelined divider with `opLatency = 12` blocks the FU for 12 cycles.

**Pool-level pipelined flag:** `pipelined[opClass]` is `false` if **any** FU providing that op class is non-pipelined. This is a conservative approximation — the IQ uses this flag to determine the `fu_complete_free_fu` semantics. In practice, each FU instance tracks its own pipelined property, and the `fu_complete_free_fu` signal is per-instance.

### 2.5 FU Completion — Latency Countdown

In gem5, `FUCompletion` is an `Event` scheduled at `curTick() + opLatency` cycles. In hardware, this maps to a **per-FU completion counter**:

```
completionCounter[FU_idx] : unsigned  // Remaining cycles until completion
completionActive[FU_idx]  : bool      // Counter is counting down
completionSeqNum[FU_idx]  : SeqNum    // Sequence number of the instruction using this FU
```

**Counter lifecycle:**

| Cycle | Event | Counter State |
|-------|-------|---------------|
| Issue (cycle N) | IQ allocates FU, starts counter | `completionCounter[fu] ← opLatency - 1` (scheduled at `clockEdge(opLatency - 1)` in gem5) |
| Cycles N+1..N+L-1 | Counter decrements each cycle | `completionCounter[fu]--` |
| Completion (cycle N+L-1) | Counter reaches 0 | Assert `fu_complete_valid`, output `fu_complete_fu_idx`, `fu_complete_inst_seqnum` |

> **gem5 scheduling note:** In gem5, the FUCompletion event is scheduled at `cpu->clockEdge(Cycles(op_latency - 1))` ([inst_queue.cc:962-963](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L962)), which is `(op_latency - 1)` cycles after the current edge. This means the event fires at the **beginning** of cycle `N + op_latency - 1`, effectively `op_latency - 1` cycles after issue. In hardware, the counter starts at `op_latency - 1` and fires when it reaches 0, matching this timing.

**For 1-cycle operations:** No counter is needed. The instruction is immediately placed in `instsToExecute` in the same cycle as issue, and the FU is freed via `freeUnitNextCycle()`.

### 2.6 `NoNeedFU` / `NoCapableFU` / `NoFreeFU` Conditions

The `getUnit()` return value encodes three distinct failure modes:

| Constant | Value | Condition | Semantics | IQ Behavior |
|----------|-------|-----------|-----------|-------------|
| `NoNeedFU` | -3 | `opClass == No_OpClass` | Instruction does not need an FU (e.g., NOP, register move bypass) | IQ skips FU allocation entirely; instruction goes directly to execution. Checked **before** calling `getUnit()`. |
| `NoCapableFU` | -2 | `!capabilityList[opClass]` | No FU in the pool provides this capability | IQ marks instruction with `setNoCapableFU()`. If the instruction is not squashed before commit, a fault is triggered. |
| `NoFreeFU` | -1 | All FUs for `opClass` are busy | FU exists but none available | IQ stalls issue for this op class this cycle. Instruction remains in the ready list for retry next cycle. |

**Priority of checks in IQ issue flow:**

```
if opClass == No_OpClass:
    idx ← NoNeedFU
else:
    idx ← getUnit(opClass)

if idx > NoFreeFU || idx == NoNeedFU || idx == NoCapableFU:
    // Proceed to schedule for execution
else:
    // idx == NoFreeFU: stall this op class, try next cycle
```

### 2.7 Per-FU Completion Counters — Multi-FU Tracking

When `IssueWidth > 1`, multiple FUs may be issuing and completing in the same cycle. The FUPool must support:

- **Multiple simultaneous allocations:** Up to `IssueWidth` `getUnit()` calls per cycle, potentially for different op classes. Each call is independent and modifies the `unitBusy` vector and `FUIdxQueue` pointers.
- **Multiple simultaneous completions:** Up to `numFU` counters may reach 0 in the same cycle. The completion output interface must be able to convey multiple completions per cycle (see Section 3.4 for the multi-completion output encoding).
- **Free + re-allocate in same cycle:** A pipelined FU freed via `freeUnitNextCycle()` in cycle N is actually freed in `processFreeUnits()` at the **end** of cycle N. This means the FU is **not** available for re-allocation until cycle N+1.

### 2.8 `FUCompletion::freeFU` Flag Semantics

The `freeFU` flag (carried by the completion event in gem5, encoded as `fu_complete_free_fu` in hardware) determines the FU's lifetime management:

| FU Type | `freeFU` Value | FU Free Timing | Rationale |
|---------|---------------|---------------|-----------|
| Pipelined, multi-cycle | `0` (false) | Freed at issue via `freeUnitNextCycle()` | Pipelined FUs accept new ops every cycle; freeing at issue allows back-to-back allocations |
| Non-pipelined, multi-cycle | `1` (true) | Freed at completion via `processFUCompletion()` | Non-pipelined FUs block until op finishes; freeing at completion prevents premature re-allocation |
| Any, 1-cycle | N/A | Freed at issue via `freeUnitNextCycle()` | 1-cycle ops complete in the same cycle; no `FUCompletion` event is created |

**Hardware encoding:** The `fu_complete_free_fu` signal is asserted when a non-pipelined multi-cycle FU completes. The IQ uses this signal to decide whether to also issue a `fu_free_req_valid` in the same cycle as the completion, or whether the FU was already freed at issue time.

**Implicit free for non-pipelined FUs:** In gem5, `processFUCompletion()` at [inst_queue.cc:833-835](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L833) calls `fu_pool->freeUnitNextCycle(fu_idx)` when `fu_pool != nullptr` (i.e., when `freeFU` was set). In hardware, the FUPool itself frees the FU upon emitting the completion signal for non-pipelined units, eliminating the need for a separate `fu_free_req` from the IQ. The `fu_complete_free_fu` signal serves as documentation of this implicit behavior.

---

## 3. Interfaces

All interfaces are defined in the parent spec (Section 3.3.7). This section consolidates and annotates them from the FUPool perspective.

### 3.1 IQ → FUPool: Allocation Request

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fu_alloc_req_valid` | 1 | IQ → FUPool | Combinational | Request FU allocation |
| `fu_alloc_op_class` | `OpClassWidth` | IQ → FUPool | Combinational | Operation class needed (index into `capabilityList`) |

**Multi-issue:** For `IssueWidth > 1`, this interface is replicated `IssueWidth` times (or time-multiplexed across cycles). Each allocation request is independent.

### 3.2 FUPool → IQ: Allocation Response

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fu_alloc_resp_valid` | 1 | FUPool → IQ | Combinational | Allocation result is valid (same cycle as request) |
| `fu_alloc_fu_idx` | `FUIdxWidth` | FUPool → IQ | Combinational | Index of allocated FU (valid when `fu_alloc_resp_valid && !fu_alloc_no_capable && !fu_alloc_busy`) |
| `fu_alloc_no_capable` | 1 | FUPool → IQ | Combinational | No FU in the pool provides this capability (`NoCapableFU`) |
| `fu_alloc_busy` | 1 | FUPool → IQ | Combinational | FU exists but all instances are busy (`NoFreeFU`) |
| `fu_op_latency` | `LatencyWidth` | FUPool → IQ | Combinational | Operation latency for the allocated FU's op class (`maxOpLatencies[opClass]`). Valid when allocation succeeds. |
| `fu_op_pipelined` | 1 | FUPool → IQ | Combinational | Whether the allocated FU is pipelined. Valid when allocation succeeds. Used by IQ to set `FUCompletion::freeFU`. |

**Response encoding (mutually exclusive conditions):**

| `fu_alloc_resp_valid` | `fu_alloc_no_capable` | `fu_alloc_busy` | `fu_alloc_fu_idx` | Meaning |
|----------------------|----------------------|-----------------|-------------------|---------|
| 1 | 1 | 0 | don't care | No capable FU in pool |
| 1 | 0 | 1 | don't care | All capable FUs busy |
| 1 | 0 | 0 | valid FU index | Allocation successful |
| 0 | don't care | don't care | don't care | No request this cycle |

> **Note on `NoNeedFU`:** The `NoNeedFU` condition (`opClass == No_OpClass`) is determined by the IQ before sending an allocation request — the FUPool never generates this response. The IQ skips the FU allocation request entirely for instructions that don't need an FU (see Section 2.6).

### 3.3 IQ → FUPool: Free Request

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fu_free_req_valid` | 1 | IQ → FUPool | Combinational | Request FU release |
| `fu_free_fu_idx` | `FUIdxWidth` | IQ → FUPool | Combinational | Index of FU to free |
| `fu_free_next_cycle` | 1 | IQ → FUPool | Combinational | Always `1` — frees at end of current cycle. (In gem5, `freeUnitNextCycle()` always defers to end-of-cycle via `processFreeUnits()`. The parent spec Section 3.3.7 lists this as a separate signal with description "Free starting next cycle (pipelined)", implying it could be deasserted for non-pipelined frees. This spec simplifies: all frees are deferred to end-of-cycle, and non-pipelined FU frees are handled internally by the FUPool upon completion, not via this signal — see Section 2.8.) |

**When the IQ issues `fu_free_req_valid`:**

| Scenario | `fu_free_req_valid` | `fu_free_fu_idx` | Triggered by |
|----------|--------------------|--------------------|-------------|
| Pipelined FU issued | 1 | allocated FU index | IQ issue logic, same cycle as allocation |
| 1-cycle op FU issued | 1 | allocated FU index | IQ issue logic, same cycle as allocation |
| Non-pipelined FU completion | 0 | — | FUPool handles internally via `fu_complete_free_fu` |

### 3.4 FUPool → IQ: FU Completion Output

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fu_complete_valid` | 1 | FUPool → IQ | Combinational | FU operation completed (latency counter reached 0) |
| `fu_complete_fu_idx` | `FUIdxWidth` | FUPool → IQ | Combinational | Index of completed FU |
| `fu_complete_inst_seqnum` | `SeqNumWidth` | FUPool → IQ | Combinational | Sequence number of completed instruction |
| `fu_complete_free_fu` | 1 | FUPool → IQ | Combinational | `1` = non-pipelined FU, IQ should handle freeing (or FUPool frees implicitly); `0` = pipelined FU, already freed at issue |

**Multi-completion:** When `IssueWidth > 1` or multiple FUs complete in the same cycle, the completion output must support multiple completions. Options:

1. **Replicated interface:** `fu_complete_valid[MaxCompletions]`, `fu_complete_fu_idx[MaxCompletions]`, etc. where `MaxCompletions = numFU` (worst case: all counters reach 0 simultaneously). Practical bound: `MaxCompletions = IssueWidth` (at most `IssueWidth` FUs can be issued per cycle, so at most `IssueWidth` can complete per cycle for 1-cycle-latency ops; for longer latencies, simultaneous completion of unrelated instructions is possible but the IQ processes one completion at a time from the `instsToExecute` list).

2. **Single-completion with backpressure:** Assert `fu_complete_valid` for one completion per cycle. If multiple completions are pending, serialize them across cycles. The IQ must tolerate multi-cycle completion latency.

**Recommended approach:** Option 2 (single-completion with serialization) for simplicity. The `instsToExecute` list in gem5 is a FIFO that accepts completions at any rate and drains at `IssueWidth` per cycle.

### 3.5 gem5 Function Call Mapping

**`fuPool->getUnit(opClass)` → returns `fu_idx`**

Source: [fu_pool.hh:178](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L178), [fu_pool.cc:165](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L165)

Called from `InstructionQueue::scheduleReadyInsts()` at [inst_queue.cc:920](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L920).

**`fuPool->freeUnitNextCycle(fu_idx)`**

Source: [fu_pool.hh:181](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L181), [fu_pool.cc:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L193)

Called from:
- IQ issue for pipelined FUs at [inst_queue.cc:944](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L944) and [inst_queue.cc:971](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L971)
- `processFUCompletion()` for non-pipelined FUs at [inst_queue.cc:835](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L835)

**`fuPool->processFreeUnits()` — end-of-cycle free**

Source: [fu_pool.cc:200](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L200)

Called once per cycle by the IEW stage to release all FUs scheduled for freeing.

**`fuPool->getOpLatency(opClass)` → returns `Cycles`**

Source: [fu_pool.hh:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L193)

Returns `maxOpLatencies[capability]`. Used by IQ to schedule `FUCompletion` events.

**`fuPool->isPipelined(opClass)` → returns `bool`**

Source: [fu_pool.hh:198](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L198)

Returns `pipelined[capability]`. Used by IQ to determine `FUCompletion::setFreeFU()`.

---

## 4. Timing

### 4.1 Allocation Path (IQ → FUPool → IQ)

| Event | Cycle | Notes |
|-------|-------|-------|
| IQ asserts `fu_alloc_req_valid` + `fu_alloc_op_class` | N | Combinational request |
| FUPool responds `fu_alloc_fu_idx` / `fu_alloc_busy` / `fu_alloc_no_capable` | N | Combinational response (same cycle) |
| FUPool sets `unitBusy[fu_idx] ← true` | N | Same cycle as allocation |
| IQ uses `fu_alloc_fu_idx` to tag instruction with FU index | N | IQ records FU index for later freeing or completion tracking |
| IQ issues `fu_free_req_valid` for pipelined/1-cycle FUs | N | Same cycle as allocation — frees FU at end of cycle |
| IQ schedules `FUCompletion` event for multi-cycle FUs | N | Event fires at `clockEdge(opLatency - 1)` |

**Allocation is a same-cycle combinational operation.** The circular queue traversal, busy-bit check, and busy-bit set all complete within one clock cycle.

### 4.2 FU Operation Latency (Multi-Cycle)

| Event | Cycle | Notes |
|-------|-------|-------|
| FU allocated, completion counter loaded | N | `completionCounter[fu] ← opLatency - 1` |
| Counter decrements | N+1, N+2, ... | `completionCounter[fu]--` each cycle |
| Counter reaches 0 | N + opLatency - 1 | Assert `fu_complete_valid`, output `fu_complete_fu_idx`, `fu_complete_inst_seqnum` |
| For non-pipelined: FU freed | N + opLatency - 1 | `unitBusy[fu] ← false` (via internal `processFreeUnits()` triggered by completion) |
| For pipelined: FU already free | N (issue cycle) | Freed via `fu_free_req_valid` at issue time |

### 4.3 End-of-Cycle FU Release (`processFreeUnits`)

| Event | Cycle | Notes |
|-------|-------|-------|
| IQ asserts `fu_free_req_valid` for pipelined/1-cycle FU | N | FU added to `unitsToBeFreed` list |
| `processFreeUnits()` executes | N (end of cycle) | All FUs in `unitsToBeFreed` have `unitBusy` cleared |
| FU available for re-allocation | N+1 | Next cycle's `getUnit()` can find this FU free |

**Key timing constraint:** An FU freed in cycle N via `freeUnitNextCycle()` is **not** available for re-allocation until cycle N+1. This is because `processFreeUnits()` runs at the end of cycle N (after all issue/allocation logic).

### 4.4 Timing Summary Table

| Interface | Signal Group | Timing | Rationale |
|-----------|-------------|--------|-----------|
| IQ → FUPool | `fu_alloc_req_*` | Combinational (same-cycle) | Circular queue read + busy-bit check is a simple combinational path |
| FUPool → IQ | `fu_alloc_resp_*`, `fu_op_*` | Combinational (same-cycle) | Must provide FU index and latency in same cycle as request |
| IQ → FUPool | `fu_free_req_*` | Combinational (same-cycle) | Append to `unitsToBeFreed` list; actual free deferred to `processFreeUnits()` |
| FUPool → IQ | `fu_complete_*` | Combinational (same cycle as counter reaches 0) | Completion counter zero-detect is combinational; output asserted in same cycle |

---

## 5. Data Structures

### 5.1 FU Capability Matrix

```
capabilityMatrix[numFU][Num_OpClasses]:
    Per-(FU, OpClass) entry:
        supported : bool
        opLatency : Cycles
        pipelined : bool
```

This is a **read-only** structure after construction. It is indexed by `(fu_idx, opClass)` to look up the latency and pipelined property of a specific FU for a specific op class.

### 5.2 Per-Op-Class Circular Queues (`FUIdxQueue`)

```
FUIdxQueue[Num_OpClasses]:
    Each queue:
        funcUnitsIdx : vector<int>   // Fixed list of FU indices with this capability
        idx          : int           // Current head pointer (advances on each getFU())
        size         : int           // Number of FUs in this queue
```

**Operations:**

| Operation | Latency | Description |
|-----------|---------|-------------|
| `addFU(fu_idx)` | O(1) | Append FU index to queue (construction only) |
| `getFU()` | O(1) | Return FU at current head, advance head (circular) |

**Key property:** `getFU()` does **not** check `unitBusy`. The caller (`getUnit()`) is responsible for iterating until a free FU is found or the queue wraps around.

### 5.3 Per-FU State

```
unitBusy[0..numFU-1] : bool
    Set on allocation (getUnit), cleared on end-of-cycle free (processFreeUnits)

unitsToBeFreed : vector<int>
    List of FU indices to free at end of current cycle
    Populated by freeUnitNextCycle(), drained by processFreeUnits()
```

### 5.4 Pool-Level Summary Arrays

```
maxOpLatencies[0..Num_OpClasses-1] : Cycles
    Maximum op latency across all FUs for each op class
    Read-only after construction

pipelined[0..Num_OpClasses-1] : bool
    false if any FU for this op class is non-pipelined
    Read-only after construction

capabilityList : bitset<Num_OpClasses>
    Bit i = 1 iff at least one FU supports OpClass i
    Read-only after construction
```

### 5.5 Per-FU Completion State (Hardware Addition)

In hardware, the FUPool must maintain per-FU completion counters (not present in gem5's event-driven model):

```
completionCounter[0..numFU-1] : unsigned<LatencyWidth>
    Remaining cycles until operation completion
    Loaded with (opLatency - 1) at issue, decremented each cycle

completionActive[0..numFU-1] : bool
    true while counter is counting down (FU is executing a multi-cycle op)

completionSeqNum[0..numFU-1] : unsigned<SeqNumWidth>
    Sequence number of the instruction using this FU
    Set at issue, output on completion
```

### 5.6 Internal State Summary

| State Element | Type | Depth | Width | Read Ports | Write Ports |
|--------------|------|-------|-------|------------|-------------|
| `capabilityMatrix` | ROM (read-only after init) | `numFU × Num_OpClasses` | 1 + `LatencyWidth` + 1 | `IssueWidth` (parallel allocation lookups) | 0 (static) |
| `capabilityList` | Register (read-only after init) | `Num_OpClasses` | 1 | `IssueWidth` | 0 (static) |
| `maxOpLatencies` | Register (read-only after init) | `Num_OpClasses` | `LatencyWidth` | `IssueWidth` | 0 (static) |
| `pipelined` | Register (read-only after init) | `Num_OpClasses` | 1 | `IssueWidth` | 0 (static) |
| `fuPerCapList[c].idx` | Register | `Num_OpClasses` | `log2(numFU)` | `IssueWidth` | `IssueWidth` (advanced on each `getFU()`) |
| `unitBusy` | Register file | `numFU` | 1 | `IssueWidth` (busy check in `getUnit()`) | `IssueWidth` (set on alloc) + `numFU` (clear on free) |
| `unitsToBeFreed` | FIFO | `numFU` (worst case) | `FUIdxWidth` | 1 (drain in `processFreeUnits()`) | `IssueWidth` (enqueue from `freeUnitNextCycle()`) |
| `completionCounter` | Register file | `numFU` | `LatencyWidth` | `numFU` (decrement + zero check) | `IssueWidth` (load at issue) + `numFU` (decrement) |
| `completionActive` | Register file | `numFU` | 1 | `numFU` | `IssueWidth` (set at issue) + `numFU` (clear at completion) |
| `completionSeqNum` | Register file | `numFU` | `SeqNumWidth` | 1 (output on completion) | `IssueWidth` (set at issue) |

---

## 6. Design Parameters

| Parameter | Description | Typical Value | Defined In |
|-----------|-------------|---------------|------------|
| `NumFUs` | Total number of FU instances in the pool | 8–32 | CPU configuration (`FUList` parameter) |
| `Num_OpClasses` | Number of operation classes | ISA-dependent (gem5 ARM: ~80) | Parent spec Section 5.7; [op_class.hh](file:///home/cp/gem5/src/cpu/op_class.hh) |
| `OpClassWidth` | Bit width of op class selector | `ceil(log2(Num_OpClasses))` | Parent spec Section 3.3.7 |
| `FUIdxWidth` | Bit width of FU index | `ceil(log2(NumFUs))` | Parent spec Section 3.3.7 |
| `LatencyWidth` | Bit width of operation latency counter | `ceil(log2(max(opLatency)))` — typically 4–6 bits | Parent spec Section 3.3.7 |
| `IssueWidth` | Maximum instructions issued per cycle (drives parallel allocation) | 2–4 | Parent spec Section 5.7 |
| `maxOpLatencies[c]` | Per-op-class maximum operation latency | 1–32 cycles (typical) | Derived from `FUList` configuration |
| `pipelined[c]` | Per-op-class pipelined flag | `true` for ALUs, `false` for dividers | Derived from `FUList` configuration |
| `SeqNumWidth` | Sequence number bit width | 48–64 | Parent spec Section 5.7 |

**Per-FU configuration (from `FUDesc` / `OpDesc`):**

| Parameter | Description | Example |
|-----------|-------------|---------|
| `FUDesc.count` | Number of identical FU instances | 2 (e.g., 2 integer ALUs) |
| `OpDesc.opClass` | Operation class supported | `IntAlu`, `FloatMult`, `MemRead` |
| `OpDesc.opLat` | Operation latency in cycles | 1 (ALU), 3 (mult), 12 (div) |
| `OpDesc.pipelined` | Whether the FU is pipelined | `true` (ALU), `false` (div) |

---

## 7. gem5 Deviations

### 7.1 Event-Based Completion → Counter-Based in Hardware

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Completion mechanism | `FUCompletion` event scheduled via `cpu->schedule()` at `clockEdge(opLatency - 1)` | Per-FU completion counter that decrements each cycle |
| Event storage | Heap-allocated `Event` object (auto-deleted after firing) | Fixed register file (`completionCounter[numFU]`) |
| Multi-completion handling | Multiple events may fire in the same tick; processed sequentially by the event queue | Multiple counters may reach 0 simultaneously; serialized via single-completion output or replicated interface |
| Memory overhead | `O(outstanding_ops)` event objects | `O(numFU)` counter registers (fixed, deterministic) |
| Timing accuracy | Exact (event-driven simulation) | Cycle-accurate counter-based (equivalent behavior) |

### 7.2 Circular Queue vs Free/Busy List Separation

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| FU selection | `FUIdxQueue` (circular queue per op class, [fu_pool.cc:66-74](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L66)) | Same circular queue mechanism — directly translatable to hardware |
| Free/busy tracking | `unitBusy` vector checked during circular queue iteration | Same `unitBusy` vector — combinational check during allocation |
| Fairness | Round-robin via circular queue pointer advancement | Same — hardware circular pointer register per op class |

### 7.3 `processFreeUnits()` Deferred Free

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Free mechanism | `unitsToBeFreed` vector, drained by `processFreeUnits()` at end of tick | Same — `unitsToBeFreed` FIFO drained at end of cycle |
| Free ordering | LIFO (`back()`/`pop_back()` at [fu_pool.cc:202-204](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L204)) | FIFO — hardware uses FIFO for deterministic freeing order. Functionally equivalent since all FUs in the list are freed unconditionally; order does not affect correctness. |
| Free timing | End of IEW tick (after all issue/allocation logic) | End of cycle (after all allocation logic completes) |
| Re-allocation latency | FU freed in cycle N is available in cycle N+1 | Same — 1-cycle deferral |

### 7.4 `NoNeedFU` Pre-Check

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| NOP handling | IQ checks `op_class == No_OpClass` **before** calling `getUnit()` ([inst_queue.cc:912-919](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L912)) | `NoNeedFU` is determined by the IQ, not the FUPool. The FUPool only generates `NoCapableFU` and `NoFreeFU`; the `fu_alloc_no_need` signal has been removed from the FUPool→IQ interface (see Section 3.2 note). |

### 7.5 Thread-Agnostic Design

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Thread awareness | `FUPool` has no thread state — `getUnit()` is thread-agnostic ([fu_pool.hh:75](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L75)) | Same — FUPool is globally shared, no per-thread partitioning |
| Thread arbitration | Implicit via IQ's age-based scheduling order | Same — IQ selects oldest ready instruction across all threads |

### 7.6 `maxOpLatencies` Conservative Approximation

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Latency reporting | `maxOpLatencies[opClass]` — maximum across all FUs for that op class ([fu_pool.cc:124-125](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L124)) | Same — reports worst-case latency. IQ uses this to schedule `FUCompletion` events. A FU with shorter latency for the same op class will be freed early if non-pipelined, or freed at issue if pipelined. |
| Per-FU latency | Each `FuncUnit` stores per-opClass latency in `opLatencies[opClass]` ([func_unit.hh:102](file:///home/cp/gem5/src/cpu/func_unit.hh#L102)) | Hardware must use per-FU latency for the completion counter, not the pool-level maximum. The pool-level `maxOpLatencies` is only used by the IQ for scheduling decisions. The FUPool loads the completion counter from `capabilityMatrix[fu_idx][opClass].opLatency` (the per-FU, per-opClass latency) at issue time, which may be shorter than `maxOpLatencies[opClass]`. This means a non-pipelined FU with a shorter-than-maximum latency will complete and be freed earlier than the IQ's worst-case schedule expects — the IQ must handle early completions gracefully (the `fu_complete_valid` signal simply fires sooner). |

> **Note on `fu_op_latency` vs completion counter latency:** The `fu_op_latency` output signal (Section 3.2) returns `maxOpLatencies[opClass]` for the IQ's use in scheduling. The FUPool's internal completion counter uses the actual per-FU latency from `capabilityMatrix[fu_idx][opClass].opLatency`, which may differ. This is a deliberate improvement over gem5, where `maxOpLatencies` is used for both scheduling and the FUCompletion event timing — meaning gem5 may hold non-pipelined FUs busy longer than necessary if the allocated FU has a shorter latency than the pool maximum.

---

## 8. Functional Correctness Constraints

1. **No double-allocation:** An FU must not be allocated to two instructions simultaneously. The `unitBusy[fu_idx]` flag prevents this — `getUnit()` only returns FUs where `unitBusy == false`, and sets `unitBusy ← true` before returning.

2. **No premature free:** An FU must not be freed while an operation is still in progress. For pipelined FUs, this is guaranteed by freeing at issue time (the FU pipeline accepts the operation immediately). For non-pipelined FUs, this is guaranteed by freeing only upon `FUCompletion` (counter reaches 0).

3. **No free without allocation:** `freeUnitNextCycle(fu_idx)` asserts `unitBusy[fu_idx] == true`. Calling it on an already-free FU is a fatal error.

4. **Round-robin liveness:** The circular queue must eventually serve all FUs of a given capability. The `getUnit()` loop terminates when the queue wraps around to `start_idx`, guaranteeing bounded iteration (`O(numFUs_for_opClass)` iterations worst case).

5. **Completion counter monotonicity:** Once loaded, a completion counter must decrement every cycle until it reaches 0. It must not be reloaded or cleared except by the completion event (counter == 0) or by a pipeline squash (see constraint 7).

6. **Pool-level capability consistency:** `capabilityList[opClass]` must be `1` if and only if at least one FU in `fuPerCapList[opClass]` has the capability. This is set during construction and is immutable.

7. **Squash handling:** When a pipeline squash occurs (`bc_*_squash` asserted on the backward bus), all in-flight FU operations must be cancelled:
   - All `completionActive` flags must be cleared.
   - All `unitBusy` flags must be cleared (all FUs freed).
   - The `unitsToBeFreed` list must be flushed.
   - `fu_complete_valid` must not be asserted for squashed instructions.
   - This is an **eager free** policy that differs from gem5's **lazy free** behavior. In gem5, the IQ's `resetState()` at [inst_queue.cc:491-528](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L491) clears IQ-internal state (ready lists, dependency graph) but does **not** directly clear FUPool state. Instead, FUCompletion events for squashed instructions still fire at their scheduled time, and non-pipelined FUs are freed lazily via `freeUnitNextCycle()` when the completion event processes. The eager free policy is more hardware-friendly: it releases FU resources immediately on squash rather than waiting for completion counters to elapse, and avoids the need to track which in-flight operations belong to squashed instructions.

8. **Thread isolation (SMT):** The FUPool is globally shared — no per-thread state exists. Thread isolation is enforced by the IQ, which ensures that only non-squashed instructions issue FUs. The FUPool itself is agnostic to thread identity.

9. **`maxOpLatencies` accuracy:** For each op class `c`, `maxOpLatencies[c]` must equal `max(FU.opLatency(c) for FU in pool where FU.supports(c))`. If this invariant is violated, the IQ's `FUCompletion` scheduling will be incorrect — either too early (data not ready) or too late (wasted cycles).
